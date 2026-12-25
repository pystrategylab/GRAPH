"""记账契约：一次折损必须能回答「这笔损失是什么性质」。

## 为什么需要这个模块

模型原来只有一个 ``damage_factor``，所有原因都乘在同一个数上。后果在 2026
霍尔木兹案例里暴露得非常具体：

* 中国原油进口 1–9 月 **−15.3%**、6 月单月 **−41.3%**，模型记成「产出损失」；
* 但真实的性质是**主动少买**（沙特 −47.3%、俄罗斯 +41.3%，总量是砍下去的），
  不是「买不到」。炼厂开工 −11.23pp 才是真正的产出损失。

两件事的政策含义完全相反：**买不到**要建储备、找替代货源；**不买了**是价格
在起作用、需求在做功。记成一个数，就永远分不清该修哪一头。

## 契约（三条）

1. **分科目，不分大小。** 任何一次折损必须同时满足::

       unserved_demand + demand_destruction + direct_damage == 1 − damage_factor

   ``direct_damage`` 是震中被打坏的设施产能——既不是买不到也不是不买了。
   三项相加必须**精确**等于总折损，不允许「大概」。

2. **归因不改数。** ``demand_response`` 只决定这笔损失记在哪个科目，
   不改变 ``damage_factor``、不改变 ``power``、不改变任何排序。
   要让「主动少买」不折产出，是**下一个契约**的事，需要真值支撑——
   先把它记清楚，比先给它定价重要。否则又会变成
   「用缺失的通道换一个更低的读数」，这是本项目反复吃过的坑。

3. **两边都要记。** 价格通道既记买方多付的钱（``terms_of_trade``），
   也记卖方多收的钱（``terms_of_trade_gain``）。只记一边的账，天然是错的。

## 为什么「只做归因」不是敷衍

如果现在就规定「主动少买不折产出」，中国的读数会立刻变好——**而这正是诱惑所在**。
问题是：拿什么证明「少买」没有代价？炼厂开工 −11.23pp 说明产出确实掉了。
在没有真值之前给它定一个折减比例，本质上是**用拍出来的系数换一个更漂亮的排名**。

所以这一版只做三件事：把科目分开、把等式钉住、把「有多少是主动的」变成一个
可以填、可以争议、可以被真值推翻的字段。定价留到有证据的时候。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

__all__ = [
    "LEDGER_TOLERANCE",
    "DamageAnchor",
    "split_of",
    "check_model",
    "format_ledger",
    "classify_damage_anchor",
]

#: 三项相加与总折损的允许误差。全程是 float 累加，给 1e-9 已经远宽于实际误差；
#: 放到 1e-6 会掩盖真正的漏记（一次小的 infect 大约就是 1e-3 量级）。
LEDGER_TOLERANCE = 1e-9


@dataclass(frozen=True)
class DamageAnchor:
    """当前推演读数的物理量纲与三档锚定分类。

    用于统一 UI、璇玑参谋与导出报告的口径声明，杜绝把无外部宏观锚点的
    ``unserved_pct``（冲击-缓冲饱和比 × 斜率 0.5）误读成 GDP 或营收跌幅。
    """

    tier: str  # "unanchored_index" | "anchored_bill" | "composite_mixed" | "none"
    badge: str
    short_badge: str
    metric_name: str
    anchored_channels: tuple[str, ...]
    unanchored_channels: tuple[str, ...]
    saturation_examples: tuple[str, ...]
    human_summary: str
    advisor_directive: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "badge": self.badge,
            "short_badge": self.short_badge,
            "metric_name": self.metric_name,
            "anchored_channels": list(self.anchored_channels),
            "unanchored_channels": list(self.unanchored_channels),
            "saturation_examples": list(self.saturation_examples),
            "human_summary": self.human_summary,
            "advisor_directive": self.advisor_directive,
        }


def _saturation_examples(
    rows: Sequence[dict[str, Any]],
    *,
    shock_target: str = "",
    step_days: int | float | None = None,
    limit: int = 2,
) -> tuple[str, ...]:
    """把无量纲折损翻译成人话物理量：步长窗口内冲击流量是缓冲天数的多少倍、饱和度多少。"""
    win_txt = f"{int(round(float(step_days)))} 天步长" if step_days and float(step_days) > 0 else "单步窗口"
    out: list[str] = []
    seen: set[str] = set()
    for row in rows:
        nid = str(row.get("id") or "")
        if shock_target and nid == str(shock_target):
            continue
        if float(row.get("damage_pct", 0.0) or 0.0) <= 0.05:
            continue
        buf = row.get("buffer")
        if not isinstance(buf, dict):
            continue
        days = buf.get("days")
        if days is None or float(days) <= 0:
            continue
        entity = str(row.get("entity") or nid)
        short_name = entity.split("（")[0].strip() or entity
        if short_name in seen:
            continue
        sat = buf.get("saturation")
        ratio = buf.get("hit_to_buffer")
        if sat is None or ratio is None:
            # 兼容不带新字段的缓存行：从 unserved_pct / severity_scale(0.5) 反推近似饱和度
            unserved = float(row.get("unserved_pct", 0.0) or 0.0)
            if 0.1 < unserved < 49.5:
                sat = min(max(unserved / 50.0, 0.0), 0.99)
                ratio = sat / max(1.0 - sat, 1e-6)
        if sat is not None and ratio is not None:
            out.append(
                f"{short_name}（{win_txt}冲击流量 ≈ {float(days):.1f} 天缓冲的 "
                f"{float(ratio):.1f} 倍，饱和度 {float(sat) * 100:.0f}%）"
            )
            seen.add(short_name)
        if len(out) >= limit:
            break
    return tuple(out)


def classify_damage_anchor(
    rows: Sequence[dict[str, Any]],
    *,
    shock_target: str = "",
    country_scale: bool = True,
    step_days: int | float | None = None,
) -> DamageAnchor:
    """按当前活跃传导通道，把损害读数归入三档物理口径并生成人话翻译。

    三档判据（排除震中第 0 步人工触发标记）：
      1. ``unanchored_index``：仅触发 ``unserved_pct`` / ``demand_pct`` 等冲击-缓冲比通道，
         实体账单与金融通道全为 0 → 无量纲结构脆弱度指数，严禁读成 GDP/营收跌幅；
      2. ``anchored_bill``：仅触发 ``tot_pct`` / ``cost_pct`` / ``regulatory_pct`` /
         ``conflict_pct`` / ``finance_loss_pct`` / ``feedback_pct`` → 实体账单/财务口径；
      3. ``composite_mixed``：实锚账单与无量纲缺口并存 → 复合排序键，不可相加，引用幅度须拆账。
    """
    shock_str = str(shock_target or "")
    affected = [
        r
        for r in rows
        if float(r.get("damage_pct", 0.0) or 0.0) > 0.05 and (not shock_str or str(r.get("id") or "") != shock_str)
    ]
    if not affected:
        return DamageAnchor(
            tier="none",
            badge="未触发传导（仅基线 / 震中标记）",
            short_badge="基线读数",
            metric_name="基线读数",
            anchored_channels=(),
            unanchored_channels=(),
            saturation_examples=(),
            human_summary="",
            advisor_directive="",
        )

    eps = 0.05
    anchored_specs = (
        ("tot_pct", "贸易条件账单 (tot_pct)"),
        ("cost_pct", "利润率/固定成本压缩 (cost_pct)"),
        ("regulatory_pct", "监管强制成本 (regulatory_pct)"),
        ("conflict_pct", "劳资停产损失 (conflict_pct)"),
        ("finance_loss_pct", "金融/汇率/清算通道 (finance_loss_pct)"),
        ("feedback_pct", "反向需求回流实体口径 (feedback_pct)"),
    )
    unanchored_specs = (
        ("unserved_pct", "准入/实物未满足缺口 (unserved_pct)"),
        ("demand_pct", "主动需求收缩归因 (demand_pct)"),
    )

    anchored_active = tuple(
        label for key, label in anchored_specs if any(float(r.get(key, 0.0) or 0.0) > eps for r in affected)
    )
    unanchored_active = tuple(
        label for key, label in unanchored_specs if any(float(r.get(key, 0.0) or 0.0) > eps for r in affected)
    )
    sat_examples = _saturation_examples(affected, shock_target=shock_str, step_days=step_days, limit=2)
    sat_clause = f"例如：{'；'.join(sat_examples)}。" if sat_examples else ""

    if unanchored_active and not anchored_active:
        non_unit = "非 GDP%" if country_scale else "非营收/利润%"
        unit_long = "真实 GDP 或营收跌幅" if country_scale else "真实营收或利润跌幅"
        return DamageAnchor(
            tier="unanchored_index",
            badge=f"结构脆弱度指数（无量纲 · {non_unit}）",
            short_badge=f"无量纲结构脆弱度 · {non_unit}",
            metric_name="结构脆弱度指数",
            anchored_channels=(),
            unanchored_channels=unanchored_active,
            saturation_examples=sat_examples,
            human_summary=(
                f"本情景仅触发{'、'.join(unanchored_active)}，价格/账单与实体财务损失通道均未激活（tot_pct = 0%）。"
                f"读数由「冲击-缓冲饱和比 E × 工程斜率 0.5」构成，属**无量纲结构脆弱度指数**，绝非{unit_long}。"
                f"{sat_clause}仅用于跨节点脆弱度排序、缓冲击穿判读与政策减损对比（pp）。"
            ),
            advisor_directive=(
                f"【强约束·物理量纲】当前情景属于 unanchored_index（结构脆弱度指数，无量纲，{non_unit}），"
                "所有非震中节点的 damage_pct / unserved_pct 均来自冲击-缓冲饱和比 E × 0.5，价格账单 tot_pct = 0%。"
                f"严禁把该百分比说成「{unit_long}」；引用时必须称作「结构脆弱度指数」或「准入受阻相对折损」，"
                "并可同时引用冲击/缓冲倍数与政策减损 pp。若需引用真实美元/GDP 反噬，只能引用卫星账 export_loss 或 feedback_pct。"
            ),
        )

    if anchored_active and not unanchored_active:
        if country_scale:
            badge = "实体账单口径（锚定 GDP / 真实支出%）"
            short = "实体账单口径 · 有物理锚"
            anchor_obj = "GDP / 真实贸易账单或产出占比"
        else:
            badge = "实体财务口径（锚定利润率 / 真实成本%）"
            short = "实体财务口径 · 有物理锚"
            anchor_obj = "企业利润率 / 强制合规与成本占比"
        return DamageAnchor(
            tier="anchored_bill",
            badge=badge,
            short_badge=short,
            metric_name="实体账单受损" if country_scale else "实体财务受损",
            anchored_channels=anchored_active,
            unanchored_channels=(),
            saturation_examples=(),
            human_summary=(
                f"本情景由实锚通道驱动（{'、'.join(anchored_active)}），读数锚定{anchor_obj}，"
                "可在同口径下与历史宏观统计或企业财报对照。"
            ),
            advisor_directive=(
                f"【物理量纲】当前情景属于 anchored_bill（{badge}），活跃通道：{'、'.join(anchored_active)}，"
                f"数值锚定{anchor_obj}，可按对应分项口径解读。"
            ),
        )

    # 混合通道（或仅有未知通道兜底）
    if anchored_active and unanchored_active:
        return DamageAnchor(
            tier="composite_mixed",
            badge="复合排序键（实锚账单 + 无量纲缺口 · 不可直接相加）",
            short_badge="复合排序键 · 拆账见明细",
            metric_name="复合受损排序键",
            anchored_channels=anchored_active,
            unanchored_channels=unanchored_active,
            saturation_examples=sat_examples,
            human_summary=(
                f"本情景同时触发实锚通道（{'、'.join(anchored_active)}）与无量纲缺口（{'、'.join(unanchored_active)}）。"
                f"总受损% 为多轴相乘的**复合排序键**，不等同于总 GDP 或营收跌幅；{sat_clause}"
                "引用真实宏观/财务损失幅度时，请单独读取对应的实体账单分项（如 tot_pct / gdp_loss_pct / cost_pct / regulatory_pct）。"
            ),
            advisor_directive=(
                "【强约束·物理量纲】当前情景属于 composite_mixed（实锚账单 + 无量纲缺口混合）。"
                "综合 damage_pct 只是多轴相乘的排序键，严禁把综合百分比直接说成「GDP/营收总跌幅」；"
                "引用实体幅度时必须拆报具体实锚分项（tot_pct / gdp_loss_pct / cost_pct / regulatory_pct / finance_loss_pct），"
                "引用 unserved_pct 时须说明其为无量纲缺口/脆弱度。"
            ),
        )

    # 极端兜底（例如 fixed/sir 朴素模型等只改 damage_factor 的无缓冲场景）
    return DamageAnchor(
        tier="unanchored_index",
        badge="相对传导折损指数（无量纲 · 非 GDP/营收%）",
        short_badge="无量纲相对折损指数",
        metric_name="相对折损指数",
        anchored_channels=(),
        unanchored_channels=("传播模型相对折损",),
        saturation_examples=sat_examples,
        human_summary="当前读数为无量纲网络传播相对折损指数，仅用于节点相对受波及程度对比，不代表真实 GDP 或营收跌幅。",
        advisor_directive="【强约束·物理量纲】当前读数为无量纲网络相对折损指数，严禁解读为真实 GDP 或营收跌幅。",
    )


def split_of(agent: Any) -> dict[str, float]:
    """把某个节点拆成三科 + 总折损，供报告与守卫共用同一套口径。"""
    unserved = float(getattr(agent, "unserved_demand", 0.0) or 0.0)
    destruction = float(getattr(agent, "demand_destruction", 0.0) or 0.0)
    direct = float(getattr(agent, "direct_damage", 0.0) or 0.0)
    total = max(0.0, 1.0 - float(getattr(agent, "damage_factor", 1.0)))
    return {
        "unserved_demand": unserved,
        "demand_destruction": destruction,
        "direct_damage": direct,
        "total": total,
        "residual": total - (unserved + destruction + direct),
    }


def check_model(model: Any) -> list[dict[str, float]]:
    """逐节点校验记账等式；任何一处不平就抛 AssertionError。

    故意抛异常而不是打警告：账不平意味着有一笔折损**没有归因**，
    而「没有归因」在报告里会长得和「没有受损」一模一样。
    """
    rows: list[dict[str, float]] = []
    for node_id, agent in model.agents.items():
        row = split_of(agent)
        row["id"] = node_id  # type: ignore[assignment]
        if abs(row["residual"]) > LEDGER_TOLERANCE:
            raise AssertionError(
                f"记账不平：{node_id} 总折损 {row['total']:.6f}，"
                f"三科合计 {row['unserved_demand'] + row['demand_destruction'] + row['direct_damage']:.6f}，"
                f"残差 {row['residual']:.2e}"
            )
        rows.append(row)
    return rows


def format_ledger(model: Any) -> str:
    """按「谁受损最多」列三科明细。三科都为零的节点不列（它没被这段冲击打到）。"""
    rows = [row for row in check_model(model) if row["total"] > 0]
    rows.sort(key=lambda row: -row["total"])
    if not rows:
        return "（无受损节点）"
    lines = [
        "节点             总折损   买不到   不买了   设施受损   主动少买占比",
        "-" * 68,
    ]
    for row in rows:
        attributable = row["unserved_demand"] + row["demand_destruction"]
        share = row["demand_destruction"] / attributable if attributable > 0 else 0.0
        label = model.graph.nodes[row["id"]].get("label", row["id"])
        lines.append(
            f"{label:<14}{row['total'] * 100:8.2f}{row['unserved_demand'] * 100:9.2f}"
            f"{row['demand_destruction'] * 100:9.2f}{row['direct_damage'] * 100:11.2f}"
            f"{share * 100:13.0f}%"
        )
    return "\n".join(lines)
