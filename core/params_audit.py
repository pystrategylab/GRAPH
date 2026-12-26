"""参数审计：哪些旋钮真的在决定结论。

为什么需要它：这个项目里散布着若干「看起来在调参、实际不承重」的常数。
它们比明显的魔数更危险——因为读代码的人会以为改它有用，然后**改完什么也没发生**，
于是误判成「模型对这个问题不敏感」，而不是「这个旋钮根本没接上」。

两层审计：

1. **传导层**（`audit`）—— 类属性上的常数，如 `severity_scale`。
     dead    —— 代码里从未被读取（注释和文档里出现不算）
     inert   —— 被读取了，但改动 ±50% 不改变任何案例的任何节点
     load    —— 会改变排序或幅度
     thin    —— 只动受益方，不动受害者排序

2. **档案层**（`audit_fields`）—— 节点字段，如 `asset_multiplier`。
   回测报告一直写「结构可算、标度不可算」，但这句话太笼统：到底是哪个字段的标度不可算？
   这一层把「十几个判断值都没依据」收敛成「哪几个真的在决定结论」。

静态判据用 AST 数 `Load` 上下文，而不是数文本出现次数：
一个只在注释里被提到的死参数，用文本计数会被误判为"有引用"。
"""

from __future__ import annotations

import ast
import copy
import math
from pathlib import Path
from typing import Any

from . import backtest_eval as bt
from . import derive
from . import transmission as tx
from .engine import StrategicSandboxModel
from .profiles import PROFILES

SOURCE = Path(tx.__file__)
BASE_CLASS = tx.EconomicCascade
#: 不是"可调参数"的类属性
NOT_PARAMS = {"key", "label", "description", "requires"}
#: 判定"有效改变"的阈值（百分点）
NOISE = 0.05


def production_params() -> dict[str, tuple[type, float]]:
    """生产路径（economic 家族）上的数值型类属性。"""
    found: dict[str, tuple[type, float]] = {}
    for name in dir(BASE_CLASS):
        if name.startswith("_") or name in NOT_PARAMS:
            continue
        value = getattr(BASE_CLASS, name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            found[name] = (BASE_CLASS, float(value))
    return found


def read_counts() -> dict[str, int]:
    """统计每个参数在源码里被**读取**的次数（不含赋值、不含注释/文档）。"""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    counts: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            counts[node.attr] = counts.get(node.attr, 0) + 1
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            counts[node.id] = counts.get(node.id, 0) + 1
    return counts


def dead_params() -> list[str]:
    """声明了却从未被读取的参数名。"""
    counts = read_counts()
    return sorted(name for name in production_params() if counts.get(name, 0) == 0)


#: 「换人」与「并列换位」的分界（百分点）。见 ``ranking_immunity`` 的说明：
#: 换人处两名的损害差小于它时，第 3 名本来就没定，不构成「排序变了」。
#: 只用于给换位分类，绝不参与排序本身。
TIE_GAP = 0.5


def snapshot() -> dict[str, tuple[list[str], dict[str, float]]]:
    """每个案例 → (受害者排序, 全部节点 damage_pct)。

    用 ``expectation`` 模型：零种子方差，参数一改就只有参数在动。
    若用随机模型，±50% 带来的差异会与种子噪声混在一起，无法归因。
    """
    out: dict[str, tuple[list[str], dict[str, float]]] = {}
    for case in bt.load_cases():
        sim = StrategicSandboxModel(
            case.graph,
            PROFILES[case.profile_key],
            shock_target=case.epicenter,
            seed=1,
            transmission_key="expectation",
            step_days=case.step_days,
        )
        sim.run(case.steps)
        rows = sim.damage_report()
        victims = [row for row in rows if row["id"] != case.epicenter]
        order = [row["id"] for row in sorted(victims, key=lambda r: -r["damage_pct"])]
        out[case.key] = (order, {row["id"]: row["damage_pct"] for row in rows})
    return out


def audit(factors: tuple[float, ...] = (0.5, 1.5)) -> list[dict[str, Any]]:
    """逐参数 ±50% 扫一遍全部历史案例，返回审计行。"""

    base = snapshot()
    counts = read_counts()
    rows: list[dict[str, Any]] = []
    for name, (cls, value) in sorted(production_params().items()):
        reads = counts.get(name, 0)
        row: dict[str, Any] = {"name": name, "value": value, "reads": reads}
        if reads == 0:
            row.update(verdict="dead", shifts=0, worst=0.0, touched=0)
            rows.append(row)
            continue

        shifts = 0
        worst = 0.0
        touched = 0
        original = getattr(cls, name)
        try:
            for factor in factors:
                setattr(cls, name, original * factor)
                probe = snapshot()
                for key, (order, damage) in probe.items():
                    if order != base[key][0]:
                        shifts += 1
                    for node, current in damage.items():
                        delta = abs(current - base[key][1][node])
                        worst = max(worst, delta)
                        if delta > NOISE:
                            touched += 1
        finally:
            setattr(cls, name, original)

        if shifts or worst > 1.0:
            verdict = "load"
        elif touched:
            verdict = "thin"
        else:
            verdict = "inert"
        row.update(verdict=verdict, shifts=shifts, worst=worst, touched=touched)
        rows.append(row)
    return rows


# ---------------------------------------------------------------- 模块级常数


def production_module_params() -> dict[str, tuple[Any, float]]:
    """模块级数值常数：**不在类属性上，所以 ``audit()`` 扫不到**。

    为什么必须单独列：``market_access`` 的缓冲天数由
    ``derive.TRANSFER_EFFICIENCY``（0.12）决定，而它是**准入类全部五个案例的
    缓冲长度**——最承重的那类常数，却因为写在模块顶层而从未进过任何审计。
    这类"看不见的旋钮"比魔数更危险：改它有用，但审计表里查不到它。

    口径：只收 ``derive`` 里被公式直接读的数值常量，不把阈值型判据放进来
    （``MIN_SPAN`` 那类改的是口径，不是参数）。
    """
    return {
        "TRANSFER_EFFICIENCY": (derive, float(derive.TRANSFER_EFFICIENCY)),
        "APPROVED_CAPACITY_HORIZON_DAYS": (derive, float(derive.APPROVED_CAPACITY_HORIZON_DAYS)),
    }


def audit_module(factors: tuple[float, ...] = (0.5, 1.5)) -> list[dict[str, Any]]:
    """对模块级常数做与 ``audit()`` 同口径的 ±倍扫描。

    注意：``market_access`` 的缓冲是**编译期**算好写进节点的（``derive.compute``），
    所以必须让 ``snapshot()`` 重新编译卡片才看得见改动——它每次都调
    ``bt.load_cases()``，正好满足这一点。若哪天 snapshot 改成缓存图，
    这个函数会静默变成"扫了但没生效"，因此返回值里带 ``recompiled`` 供核对。
    """
    base = snapshot()
    rows: list[dict[str, Any]] = []
    for name, (module, value) in sorted(production_module_params().items()):
        shifts = 0
        worst = 0.0
        touched = 0
        original = getattr(module, name)
        try:
            for factor in factors:
                setattr(module, name, original * factor)
                probe = snapshot()
                for key, (order, damage) in probe.items():
                    if order != base[key][0]:
                        shifts += 1
                    for node, current in damage.items():
                        delta = abs(current - base[key][1][node])
                        worst = max(worst, delta)
                        if delta > NOISE:
                            touched += 1
        finally:
            setattr(module, name, original)
        if shifts or worst > 1.0:
            verdict = "load"
        elif touched:
            verdict = "thin"
        else:
            verdict = "inert"
        rows.append(
            {
                "name": name,
                "value": value,
                "reads": "—",
                "verdict": verdict,
                "shifts": shifts,
                "worst": worst,
                "touched": touched,
                "recompiled": True,
            }
        )
    return rows


def access_transfer_band(
    efficiencies: tuple[float, ...] = (0.03, 0.06, 0.12, 0.24, 0.36),
) -> list[dict[str, Any]]:
    """准入类案例在不同转移效率下的表现（2026-11-18）。

    为什么单独做这一节：``market_access`` 假设「一个市场丢掉后，可以在
    ``30 × (1−占比) × (市场数−1) × 0.12`` 天内转移完」。波兰苹果转向新市场
    用了两三年，而公式给的是 **1.9 个月**——这是准入类的系统性低估来源。

    本节不调参，只把区间摆出来：每个效率取 30 个种子，报告
    「平均受害者数 / 前三命中 / 空手种子的比例」。读者可以自己判断
    0.12 是保守还是激进，而不是只看到一个数。
    """
    cases = [case for case in bt.load_cases() if case.shock_type == "access"]
    original = derive.TRANSFER_EFFICIENCY
    out: list[dict[str, Any]] = []
    try:
        for efficiency in efficiencies:
            derive.TRANSFER_EFFICIENCY = efficiency
            per_case: list[dict[str, Any]] = []
            for case in cases:
                overlaps: list[float] = []
                victim_counts: list[int] = []
                for seed in range(30):
                    sim = StrategicSandboxModel(
                        case.graph,
                        PROFILES[case.profile_key],
                        shock_target=case.epicenter,
                        seed=seed,
                        transmission_key="economic",
                        step_days=case.step_days,
                    )
                    sim.run(case.steps)
                    rows = [row for row in sim.damage_report() if row["id"] != case.epicenter]
                    hit = [row for row in rows if row["damage_pct"] > 0]
                    victim_counts.append(len(hit))
                    ranked = [row["id"] for row in sorted(hit, key=lambda r: -r["damage_pct"])][:3]
                    overlaps.append(
                        len(set(ranked) & set(case.truth_ranked[:3])) / 3
                    )
                per_case.append(
                    {
                        "case": case.key,
                        "overlap": round(sum(overlaps) / len(overlaps), 2),
                        "victims": round(sum(victim_counts) / len(victim_counts), 1),
                        "empty": sum(1 for count in victim_counts if count == 0),
                    }
                )
            out.append({"efficiency": efficiency, "cases": per_case})
    finally:
        derive.TRANSFER_EFFICIENCY = original
    return out


# ---------------------------------------------------------------- 严重度斜率


def severity_band(multipliers: tuple[float, ...] = (0.7, 1.0, 1.3)) -> list[dict[str, Any]]:
    """把 ``severity_scale`` 按倍数扫一遍，量出「绝对幅度」到底有多不确定。

    为什么单独做这一节：参数审计只能告诉你它承重 20.9pp，但「承重」不等于「错了」。
    真正的结论是——**这个值没有任何外部锚点可对账**（它不从任何一次危机的观测里
    算出来，而是「冲击吃光缓冲 ⇒ 实力对半折」这句惯例）。所以单个百分比不可信，
    可信的是区间。把区间算出来摆进报告，读的人就没法只看中位数。

    倍数而非绝对值：这样报告里的「0.35 / 0.50 / 0.65」能直接读成「斜率 −30% / 基准 / +30%」。

    **必须分「全部节点」与「仅受害者」两个口径**：震中的折损由 ``shock_damage``
    一次性写死（0.7 ⇒ 30%），与 ``severity_scale`` 无关。若只看全部节点，
    那些「级联从没超过初始冲击」的案例会显示宽度 ≈ 0，看起来是稳健，
    实际含义是**这条通道在这些案例上压根没起作用**。两种读法完全相反，不能混。
    """
    cls = BASE_CLASS
    original = cls.severity_scale
    epicenters = {case.key: case.epicenter for case in bt.load_cases()}
    out: dict[str, dict[str, dict[str, float]]] = {}
    labels: list[float] = []
    order: list[str] = []
    try:
        for multiplier in multipliers:
            cls.severity_scale = original * multiplier
            labels.append(original * multiplier)
            for key, (_order, damage) in snapshot().items():
                if key not in out:
                    order.append(key)
                    out[key] = {}
                victims = [v for node, v in damage.items() if node != epicenters.get(key)]
                out[key][original * multiplier] = {
                    "all": round(max(damage.values(), default=0.0), 1),
                    "victim": round(max(victims, default=0.0), 1),
                }
    finally:
        cls.severity_scale = original
    return [{"key": key, "values": out[key]} for key in order]


def ranking_immunity(
    multipliers: tuple[float, ...] = (0.2, 0.5, 1.5, 2.0, 4.0),
) -> list[dict[str, Any]]:
    """把 ``severity_scale`` 按倍数扫一遍，看**前三名集合**在哪些倍数下会变。

    为什么单独量这一条：下面 §四 的结论原本只说「幅度不可读、排序可以」。但排序也是
    在这个无锚点上算出来的——**如果排序本身随它漂，那「只能读排序」还得再退一步**。

    2026-11-13 实测（10 个案例）：×0.5 / ×1.5 / ×2.0 三档，前三**集合**一个都没变，
    只有 1973 的第 2、3 名互换（ITA↔GBR，ρ 变、overlap 不变）；到 ×0.2 与 ×4.0
    才分别有 2 个与 1 个案例换人。当时那句收紧成：
    「排序在斜率的 4 倍区间内可信」——**该结论已于 2026-12-05 撤回**：

    ★ 2026-12-05 复测（49 个可回测案例）：**每一档都有真换人**——
      ×0.2 3 个、×0.5 1 个、×1.5 2 个、×2.0 3 个、×4.0 7 个。
    案例库扩容（10 → 49）后，"4 倍区间内免疫"不再成立。现在的结论是：
    **排序对这个无锚点斜率敏感，名次不能作为整体结论引用，
    必须逐案例标注敏感性（或只读等价类）。** 幅度一直不可信。

    为什么用「集合」而不是「序列」：排行榜用的是 `overlap@3`（集合交集），
    名次内部互换不影响它，只影响 ρ。两个指标要分开说，否则会把「ρ 动了一点」
    说成「排序不可信」。

    ★ 2026-11-13 第二次实测（撤掉国家 ``asset_multiplier`` 之后）：×0.5 档出现
    红海案例换人——第 3 名由 USA（0.5%）换成 ITA（0.2%）。但这不是「排序不可信」，
    而是**第 3 名本身就没定**：两个节点的损害只差 0.3pp，在 0.1pp 的显示精度上
    本来就分不开。原来把这种情况与「真换人」混在一个 ``set_changed`` 里，
    于是要么冤枉了模型（说排序不可信），要么逼着人放宽阈值（说换人也算免疫）。

    现在拆成两个指标，判据是**换人处两名的损害差**：:

        gap = |基准第 3 名的损害 − 探针第 3 名的损害|
        gap < TIE_GAP  ⇒ tie_swap   换的是并列名次，不构成信息
        gap ≥ TIE_GAP  ⇒ set_changed 真的换了人

    ``TIE_GAP = 0.5``（pp）不是随手取的：``damage_pct`` 在报告里按 1 位小数显示，
    ``test_power`` 的 ``flat`` 判据也是「受害者极差 < 5pp」，0.5pp 落在同一个
    「读不出来的量级」里。这个阈值**只用于给换位分类**，绝不参与排序本身。
    """
    cls = BASE_CLASS
    original = cls.severity_scale
    raw_base = snapshot()
    base = {key: order for key, (order, _damage) in raw_base.items()}
    base_damage = {key: dmg for key, (_order, dmg) in raw_base.items()}
    rows: list[dict[str, Any]] = []
    try:
        for multiplier in multipliers:
            cls.severity_scale = original * multiplier
            raw_probe = snapshot()
            probe = {key: order for key, (order, _damage) in raw_probe.items()}
            probe_damage = {key: dmg for key, (_order, dmg) in raw_probe.items()}
            set_changed: list[str] = []
            tie_swap: list[str] = []
            reordered: list[str] = []
            for key, before in base.items():
                after = probe.get(key, [])
                if set(before[:3]) != set(after[:3]):
                    # 换人处两名的损害差：太近就是并列，不是换人
                    third_before = before[2] if len(before) > 2 else ""
                    third_after = after[2] if len(after) > 2 else ""
                    gap = abs(
                        base_damage.get(key, {}).get(third_before, 0.0)
                        - probe_damage.get(key, {}).get(third_after, 0.0)
                    )
                    (tie_swap if gap < TIE_GAP else set_changed).append(key)
                elif before[:3] != after[:3]:
                    reordered.append(key)
            rows.append(
                {
                    "multiplier": multiplier,
                    "scale": original * multiplier,
                    "set_changed": set_changed,
                    "tie_swap": tie_swap,
                    "reordered": reordered,
                }
            )
    finally:
        cls.severity_scale = original
    return rows


def _times(multiplier: float) -> str:
    """倍数的显示：`2` → `×2.0`，`0.25` → `×0.25`（整数倍也带一位小数，避免 ×2 与 ×2.0 混用）。"""
    text = f"{multiplier:g}"
    if "." not in text:
        text += ".0"
    return f"×{text}"


def format_ranking_immunity_markdown(rows: list[dict[str, Any]]) -> str:
    """§四 末尾那段「排序对斜率的敏感性」。文本全部由实测值拼出，不写死结论。"""
    if not rows:
        return ""
    clean = [_times(row["multiplier"]) for row in rows if not row["set_changed"] and not row.get("tie_swap")]
    tied = [row for row in rows if row.get("tie_swap")]
    dirty = [row for row in rows if row["set_changed"]]
    only_reorder = [row for row in rows if row["reordered"] and not row["set_changed"]]
    immune = [row for row in rows if not row["set_changed"]]
    lines = ["", "**排序对严重度斜率的敏感性**（同一份数据、只改这个无依据的斜率）：", ""]
    if clean:
        lines.append(f"- {' / '.join(clean)}：**前三名集合一个案例都没变**。")
    for row in only_reorder:
        names = "、".join(f"`{key}`" for key in row["reordered"])
        lines.append(f"- {_times(row['multiplier'])}：{names} 的前三名**内部互换**（ρ 变，overlap 不变）。")
    for row in tied:
        detail = "、".join(f"`{key}`" for key in row["tie_swap"])
        lines.append(
            f"- {_times(row['multiplier'])}：{detail} 的第 3 名**并列换位**"
            f"（换人处两名差 < {TIE_GAP:g}pp，本来就没定，不构成信息）。"
        )
    for row in dirty:
        detail = "、".join(f"`{key}`" for key in row["set_changed"])
        lines.append(
            f"- {_times(row['multiplier'])}（斜率 = {row['scale']:.2f}）：{len(row['set_changed'])} 个案例"
            f"的前三**换人**（{detail}）。"
        )
    # 结论句由实测区间生成，不写死「4 倍」——档位表一变，写死的数字就成了假话
    if immune:
        span = sorted(row["multiplier"] for row in immune)
        lo, hi = span[0], span[-1]
        # 只有区间两端都在实测档位里，才敢说「区间内」；否则只能说「这几个档位上」
        contiguous = all(
            row["multiplier"] in span for row in rows if lo <= row["multiplier"] <= hi
        )
        if contiguous:
            claim = f"**在 ×{lo:g} 到 ×{hi:g} 之间，没有任何案例真的换人**"
        else:
            claim = f"**×{' / ×'.join(f'{m:g}' for m in span)} 这几档上，没有任何案例真的换人**"
        lines += [
            "",
            f"所以「只能读排序」这句可以收紧成：{claim}，幅度一直不可信。"
            + ("" if not tied else f"（{len(tied)} 个档位有并列换位，那是第 3 名本身没定，不是排序漂移。）"),
            "这不是说排序一定对（对不对要跟史料比，见回测报告），而是说"
            "**它至少不随这个无锚点漂**——评审时不会因为有人把 0.5 改成 1.0 就换一套名次。",
            "",
        ]
    else:
        lines += [
            "",
            "**⚠ 所有档位都有案例换人**：排序对这个无依据的斜率敏感，"
            "那么「排序可信」这句就不再成立；报告里的名次不能作为整体结论引用，"
            "必须逐案例标注敏感性（或只读等价类）。",
            "",
        ]
    return "\n".join(lines)


def format_band_markdown(
    band: list[dict[str, Any]],
    multipliers: tuple[float, ...] = (0.7, 1.0, 1.3),
    immunity: list[dict[str, Any]] | None = None,
) -> str:
    """§四 绝对幅度的区间。"""
    if not band:
        return "## 四、严重度斜率的幅度区间\n\n（无案例）\n"
    labels = list(band[0]["values"].keys())
    lines = [
        "## 四、绝对幅度到底有多不确定（`severity_scale` 的区间）",
        "",
        "**先说结论：任何单个百分比都不可当预测读。**",
        "",
        "`severity_scale` 是「冲击吃光缓冲时折损多少」的斜率，取 0.5。这个 0.5 不是从任何一次",
        "危机的观测数据里算出来的，而是「缓冲耗尽 ⇒ 实力对半折」这句惯例。它在参数审计里承重",
        "20.9pp（最大单点），但**「承重」不等于「错了」——它意味着所有绝对幅度整体乘在它上面**。",
        "",
        f"下面把斜率乘以 {'/'.join(f'{m:g}' for m in multipliers)}（即 −30% / 基准 / +30%），",
        "看每个案例的最大单一折损怎么变。同一份数据、同一个模型，只改这一个无依据的系数，",
        "幅度就能差出这么多——这就是为什么回测表里的百分比只能横向比排序，不能纵向当预测。",
        "（排序本身也受这个斜率影响，敏感性见本节末尾——不能假设排序天然免疫。）",
        "",
        "**两个口径分开列**：震中的折损由 `shock_damage` 一次性写死（0.7 ⇒ 30%），",
        "与本节这个斜率无关。所以「受害者列」才是级联真正承受的幅度；若只看全部节点，",
        "那些级联从未超过初始冲击的案例会显示宽度≈0，看着稳健，实际含义是**这条通道在",
        "它们身上压根没起作用**。",
        "",
        "| 案例 | " + " | ".join(f"受害者@{v:.2f}" for v in labels) + " | 弹性 | 判读 |",
        "| --- | " + " | ".join("---" for _ in labels) + " | --- | --- |",
    ]
    for row in band:
        victim = [row["values"][label]["victim"] for label in labels]
        every = [row["values"][label]["all"] for label in labels]
        v_width = max(victim) - min(victim)
        # 弹性 = Δln(幅度) / Δln(斜率)。=1 表示纯线性：这条通道只是「斜率 × 几何」，
        # 任何史料都只能反解出斜率，反解不出「几何对不对」——对这种案例无标定价值。
        lo, hi = victim[0], victim[-1]
        elasticity = (
            math.log(hi / lo) / math.log(labels[-1] / labels[0])
            if lo > 0 and hi > 0 and labels[0] > 0
            else 0.0
        )
        if max(victim) < 1.0:
            note = "级联近乎不发生"
        elif elasticity > 0.85:
            note = "近线性 ⇒ 无法标定斜率"
        elif elasticity < 0.35:
            note = "被其他通道主导"
        else:
            note = "部分非线性"
        if max(every) - min(every) < 1.0 and v_width > 5.0:
            note += "；震中压过级联"
        cells = " | ".join(f"{v:.1f}%" for v in victim)
        lines.append(f"| `{row['key']}` | {cells} | {elasticity:.2f} | {note} |")
    widths = [max(r["values"][label]["victim"] for label in labels) - min(r["values"][label]["victim"] for label in labels) for r in band]
    widths.sort()
    dead = [
        r["key"]
        for r in band
        if max(r["values"][label]["victim"] for label in labels) < 1.0
    ]
    linear = [
        r["key"]
        for r in band
        if (lambda v: v[0] > 0 and v[-1] > 0 and math.log(v[-1] / v[0]) / math.log(labels[-1] / labels[0]) > 0.85)(
            [r["values"][label]["victim"] for label in labels]
        )
    ]
    lines += [
        "",
        f"**受害者区间宽度：中位 {widths[len(widths) // 2]:.1f}pp、最大 {widths[-1]:.1f}pp。**",
        "也就是说，回测表里那些百分之几十的数字，在斜率 ±30% 下的合理读法是「几十个百分点，",
        "±一成」。**这不是给数字加根误差棒就完事**——它说明该系数需要外部锚点才能真正标定，",
        "而在拿到锚点之前，报告里唯一站得住的陈述是排序与相对差距。",
        "",
    ]
    if linear:
        lines += [
            f"**更要紧的是「弹性」这一列**：有 {len(linear)}/{len(band)} 个案例的弹性 > 0.85，"
            "即幅度近似**正比于斜率**（"
            + "、".join(f"`{k}`" for k in linear)
            + "）。",
            "",
            "这一条把「补锚点」的难度说清楚了：如果 `幅度 ≈ 斜率 × 几何`，那么**任何**单一观测",
            "都能被任意的斜率解释——史料说「损失 30%」，你只要把斜率调到 30%/几何 就拟合上了。",
            "这类案例对斜率**零标定价值**，它们只能检验几何（`hit`/`buffer` 的量纲），不能检验斜率。",
            "要标定斜率，需要**同一节点被多次击中**（折损连乘）或**多通道叠加**的案例；",
            "本库里只有 `2023_nem3_california_solar` 的弹性低到 0.19（被监管成本通道主导），",
            "而它主导的那条通道本身也还没标定过。",
            "",
        ]
    if dead:
        lines += [
            f"**有 {len(dead)} 个案例的受害者几乎不受这个斜率影响**："
            + "、".join(f"`{k}`" for k in dead)
            + "。",
            "这不能读成「这些案例很稳健」——它们的级联损害本来就接近零，",
            "幅度全由初始冲击与价格通道决定。要看它们，得看类型通道，不是这个斜率。",
            "",
        ]
    lines += [
        "**要补锚点，得从哪找？** 需要「冲击规模 ≈ 缓冲规模」的案例，且**同时**有",
        "① 冲击前的缓冲存量（库存天数/外储/现金）、② 冲击后的实力损失观测。",
        "注意价格型冲击（1973/1979）走的是 `settle_prices` 的贸易条件通道，**不经过这里**——",
        "所以它们对得上史料，并不能给这个斜率提供任何证据。这是上一轮「3 个价格型案例可对账」",
        "那句话的错误：那 3 个案例根本没走这条算式。",
        "",
    ]
    # 排序侧的免疫区间：幅度不可读，但「排序能不能读」要单独量。
    # 默认自己算（便于单测直接调 format_band_markdown），也可由调用方传入以免重复仿真。
    lines.append(format_ranking_immunity_markdown(immunity if immunity is not None else ranking_immunity()))
    return "\n".join(lines)


# ---------------------------------------------------------------- 档案层


def field_drivers(profile) -> dict[str, tuple[str, ...]]:
    """字段名 → 真正要扰动的原始键。

    `buffer_days` 是**派生字段**：卡片给了 `stock_days` / 现金 / 月度进口额就按公式算，
    只有输入缺失时才用声明值。所以直接改 `buffer_days` 的数字，大多数案例根本不会生效——
    那样测出来永远是「惰性」，而这惰性是测量方法造成的假象，不是模型的性质。
    """
    drivers: dict[str, tuple[str, ...]] = {}
    for field in profile.node_fields:
        if field.type not in ("float", "int"):
            continue
        keys = tuple(field.inputs) + (field.name,) + tuple(field.aliases)
        drivers[field.name] = tuple(dict.fromkeys(keys))
    return drivers


def _run(graph: dict[str, Any], profile, epicenter: str, steps: int, step_days: int):
    sim = StrategicSandboxModel(
        graph,
        profile,
        shock_target=epicenter,
        seed=1,
        transmission_key="expectation",
        step_days=step_days,
    )
    sim.run(steps)
    rows = sim.damage_report()
    victims = [row for row in rows if row["id"] != epicenter]
    order = [row["id"] for row in sorted(victims, key=lambda r: -r["damage_pct"])]
    return order, {row["id"]: row["damage_pct"] for row in rows}


def _scaled(graph: dict[str, Any], keys: tuple[str, ...], factor: float) -> dict[str, Any]:
    """按驱动键缩放。

    整数字段不能用 ×0.5 这类小数（`net_exporter` 是 0/1 开关，`stock_days` 是天数），
    一律取整——否则会出现「填了 0.5 个市场」这种模型里不存在的语义。
    """
    data = copy.deepcopy(graph)
    for node in data.get("nodes", []):
        for key in keys:
            value = node.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            scaled = value * factor
            node[key] = int(round(scaled)) if isinstance(value, int) else scaled
    return data


def audit_fields(factors: tuple[float, ...] = (0.5, 1.5)) -> list[dict[str, Any]]:
    """逐档案字段 ±50% 扫一遍全部历史案例。

    比传导层多三列：
        ``cases``    —— 该字段出现在多少个案例里；
        ``present``  —— 有多少个 (案例, 节点) 真的填了这个字段；
        ``nonzero``  —— 其中有多少个填的是**非零值**。

    `present > 0` 而 `nonzero == 0` 是单独一档：**字段接线了但从未通电**。
    这时按 ±50% 缩放是缩不动的（0×1.5 还是 0），测出来像「惰性」，
    但真实含义完全不同——不是「这个数不重要」，而是**这条机制一次都没被用上**。
    """
    cases = bt.load_cases()
    base = {case.key: _run(case.graph, case.profile, case.epicenter, case.steps, case.step_days) for case in cases}

    meta: dict[str, dict[str, Any]] = {}
    for case in cases:
        for name, keys in field_drivers(case.profile).items():
            field = next(f for f in case.profile.node_fields if f.name == name)
            entry = meta.setdefault(
                name,
                {"keys": keys, "cases": 0, "present": 0, "nonzero": 0, "derived_from": tuple(field.inputs)},
            )
            hit = 0
            live = 0
            for node in case.graph.get("nodes", []):
                values = [node[key] for key in keys if key in node]
                if not values:
                    continue
                hit += 1
                if any(isinstance(v, (int, float)) and not isinstance(v, bool) and v for v in values):
                    live += 1
            if hit:
                entry["cases"] += 1
                entry["present"] += hit
                entry["nonzero"] += live

    rows: list[dict[str, Any]] = []
    for name in sorted(meta):
        entry = meta[name]
        shifts = 0
        worst = 0.0
        touched = 0
        #: 按**尺度**分别记影响。同名字段可能在两种尺度上含义不同——最典型的是
        #: `asset_multiplier`（权益乘数）：企业有净资产，国家没有。2026-11-13 实测
        #: 它在 6 个企业案例上承重 9.5–22.1pp、在 6 个宏观案例上**精确为 0**。
        #: 只报全局 worst，读者会看到「22.1pp、排在承重第一梯队」，
        #: 于是「国家尺度已经不用它了」这条改动在报告里完全看不出来。
        worst_by_scale = {"国家": 0.0, "企业": 0.0}
        touched_by_scale = {"国家": 0, "企业": 0}
        for case in cases:
            scale = "国家" if case.profile.country_scale else "企业"
            keys = field_drivers(case.profile).get(name, entry["keys"])
            for factor in factors:
                graph = _scaled(case.graph, keys, factor)
                order, damage = _run(graph, case.profile, case.epicenter, case.steps, case.step_days)
                if order != base[case.key][0]:
                    shifts += 1
                for node, current in damage.items():
                    delta = abs(current - base[case.key][1][node])
                    worst = max(worst, delta)
                    worst_by_scale[scale] = max(worst_by_scale[scale], delta)
                    if delta > NOISE:
                        touched += 1
                        touched_by_scale[scale] += 1
        if entry["present"] == 0:
            verdict = "dormant"
        elif entry["nonzero"] == 0:
            verdict = "zero"
        elif shifts or worst > 1.0:
            verdict = "load"
        elif touched:
            verdict = "thin"
        else:
            verdict = "inert"
        rows.append(
            {
                "name": name,
                "cases": entry["cases"],
                "present": entry["present"],
                "nonzero": entry["nonzero"],
                "derived_from": entry["derived_from"],
                "shifts": shifts,
                "worst": worst,
                "touched": touched,
                "worst_country": worst_by_scale["国家"],
                "worst_enterprise": worst_by_scale["企业"],
                "touched_country": touched_by_scale["国家"],
                "touched_enterprise": touched_by_scale["企业"],
                "verdict": verdict,
            }
        )
    return rows


# ------------------------------------------------------------ 缓冲口径覆盖


def buffer_coverage() -> dict[str, dict[str, Any]]:
    """各缓冲口径在回测里到底被用到几次、能不能算出来。

    三种「看似接线、实际没通电」的情况必须分开数：
        选不中   —— 没有任何**传损害的边**用到这个口径（比如只映射到替代边，
                    而替代边极性为负、传播时被 `step_node` 直接跳过）
        选中但算不出 —— 口径选对了，但节点缺输入，`derive.compute` 返回 None，
                    静默回落到声明的 `buffer_days`（这是最危险的一种：
                    报告里仍写着口径名，实际算的是另一个数）
        算出     —— 真的用这个口径算了
    """
    from . import derive

    table: dict[str, dict[str, Any]] = {}
    for case in bt.load_cases():
        nodes = {node["id"]: node for node in case.graph.get("nodes", [])}
        for edge in case.graph.get("edges", []):
            edge_type = str(edge.get("type") or "")
            if case.profile.relation_polarity(edge_type) < 0:
                continue  # 替代边只传收益，不参与损害评估
            kind = str(edge.get("buffer") or case.profile.buffer_kind(edge_type))
            entry = table.setdefault(kind, {"edges": 0, "fallback": 0, "cases": set(), "fallback_cases": set()})
            entry["edges"] += 1
            entry["cases"].add(case.key)
            # 无向图两端都可能作为受害方被评估，但震中按定义不参与损害评估（它是 CRISIS），
            # 所以只把它之外的端点算进「能不能算出来」。
            # 只判「所有候选端点都算不出」才算回落——一端能算就说明口径本身是通的。
            candidates = [n for n in (edge.get("source"), edge.get("target")) if n in nodes and n != case.epicenter]
            if candidates and all(derive.compute(kind, nodes[nid]) is None for nid in candidates):
                entry["fallback"] += 1
                entry["fallback_cases"].add(case.key)
    return table


def format_buffer_markdown(table: dict[str, dict[str, Any]], case_count: int) -> str:
    known = (
        "import_cover", "cash_runway", "physical", "market_access", "tech_substitution",
        "approved_capacity", "approved_pipeline",
    )
    lines = [
        f"## 三、缓冲口径覆盖（{len(known)} 种口径里，回测真的检验了哪几种）",
        "",
        f"系统对外提供 {len(known)} 种缓冲口径。口径「存在」不等于「被检验过」："
        "如果它只映射到不传损害的边（如替代边极性为负、传播时直接跳过），"
        "或者节点缺少输入导致 `derive.compute` 返回 `None` 后静默回落，"
        "那么报告里写着这个口径名，算出来的其实是另一个数。",
        "",
        "| 口径 | 传损害的边 | 覆盖案例 | 算不出而回落的边 | 判定 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for kind in known + tuple(sorted(set(table) - set(known))):
        entry = table.get(kind)
        if not entry:
            lines.append(f"| `{kind}` | 0 | 0/{case_count} | — | **未被任何案例检验** |")
            continue
        if entry["fallback"] == entry["edges"]:
            verdict = "**每一条都回落了 —— 口径名与实际算式不符**"
        elif entry["fallback"]:
            verdict = f"部分回落（{len(entry['fallback_cases'])} 个案例受影响）"
        else:
            verdict = "可用"
        lines.append(
            f"| `{kind}` | {entry['edges']} | {len(entry['cases'])}/{case_count} | "
            f"{entry['fallback']} | {verdict} |"
        )
    lines.append("")
    lines.append(
        "读法：**「可用」才是被证据支持的口径**。"
        "「部分回落」意味着同一张表里两种算式混用，读数不可横向比较；"
        "「未被检验」不是错，但它没有资格出现在「已验证」的说法里。"
    )
    lines.append("")

    # 回落明细：哪个案例、哪条口径在偷偷用声明值
    detail: dict[str, list[str]] = {}
    for kind, entry in table.items():
        if entry["fallback"]:
            detail[kind] = sorted(entry["fallback_cases"])
    if detail:
        lines.append("### 回落明细")
        lines.append("")
        for kind, cases in sorted(detail.items()):
            entry = table[kind]
            lines.append(f"- `{kind}`：{entry['fallback']}/{entry['edges']} 条边回落 —— {'、'.join(cases)}")
        lines.append("")
        lines.append(
            "`physical` 的回落几乎全部来自同一个原因：卡片里写 `stock_days: 0`。"
            "而 `derive.physical` 把 0 当成**没有观测值**（只有 `> 0` 才认可），于是回落到声明的 "
            "`buffer_days`（默认 60 天）。"
            "问题在于数据里那个 0 有两种含义混在一起：一处是「真的没有库存」（如 1973 年的产油国，"
            "它们本来就不进口），另一处是「这个字段没填」。"
            "**代码一律按后者处理**——于是一个明确写着零库存的节点，会被悄悄配上 60 天缓冲。"
        )
        lines.append("")
        lines.append(
            "这不是本轮能改的：把 0 改判成「真实为零」会让那些案例的损害直接顶到最大，"
            "属于行为变更；正确做法是在数据层区分「缺省」与「零」（缺省用 null），"
            "在那之前至少要知道——**这些案例的 `physical` 口径名与实际算式不一致**。"
        )
        lines.append("")
    return "\n".join(lines)


VERDICT_TEXT = {
    "load": "承重（改变排序或幅度）",
    "thin": "轻薄（只动受益方，不动排序）",
    "inert": "惰性（改了完全不动）",
    "dead": "死参数（从未被读取）",
    "dormant": "未激活（没有案例填这个字段）",
    "zero": "填了但全为 0（机制未生效）",
}

#: 高优先门槛：幅度变化够大，或翻排序次数够多
HIGH_PRIORITY_PP = 10.0
HIGH_PRIORITY_SHIFTS = 3


def format_fields_markdown(rows: list[dict[str, Any]], case_count: int) -> str:
    lines = [
        "## 二、档案字段（「标度不可算」到底指哪几个）",
        "",
        "回测报告一直写「结构可算、标度不可算」。这句话太笼统：十几个节点字段都是人工估值，"
        "但**不是每个都在决定结论**。这一节把笼统的焦虑收敛成一张清单。",
        "",
        "扰动方式：对字段的**真正驱动键**乘以 0.5 / 1.5（整数字段取整），再跑全部历史案例。"
        "派生字段（如 `buffer_days`）必须扰动它的输入——"
        "直接改声明值在多数案例上根本不生效，那样测出来的「惰性」是测量假象。",
        "",
        "| 字段 | 案例 | 填写节点 | 非零节点 | 排序变化 | 最大幅度变化 | 判读 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    order = {"load": 0, "thin": 1, "inert": 2, "zero": 3, "dormant": 4}
    for row in sorted(rows, key=lambda r: (order[r["verdict"]], -r["worst"])):
        if row["verdict"] == "dormant":
            lines.append(f"| `{row['name']}` | 0/{case_count} | 0 | 0 | — | — | {VERDICT_TEXT['dormant']} |")
            continue
        if row["verdict"] == "zero":
            lines.append(
                f"| `{row['name']}` | {row['cases']}/{case_count} | {row['present']} | **0** | — | — | "
                f"{VERDICT_TEXT['zero']} |"
            )
            continue
        lines.append(
            f"| `{row['name']}` | {row['cases']}/{case_count} | {row['present']} | {row['nonzero']} | "
            f"{row['shifts']}/{case_count * 2} | {row['worst']:.1f}pp | {VERDICT_TEXT[row['verdict']]} |"
        )
    lines.append("")

    heavy = [r for r in rows if r["verdict"] == "load"]
    high = [
        r
        for r in heavy
        if r["worst"] >= HIGH_PRIORITY_PP or r["shifts"] >= HIGH_PRIORITY_SHIFTS
    ]
    low = [r for r in heavy if r not in high]
    thin = [r for r in rows if r["verdict"] == "thin"]
    inert = [r for r in rows if r["verdict"] == "inert"]
    zero = [r for r in rows if r["verdict"] == "zero"]
    dormant = [r for r in rows if r["verdict"] == "dormant"]

    lines.append(
        f"**高优先——必须补外部数据（{len(high)} 个）**："
        + ("、".join(f"`{r['name']}`（{r['worst']:.1f}pp）" for r in high) if high else "无")
    )
    lines.append("")
    # 只在一种尺度上生效的字段：不是笔误，是口径本来就只在那里成立。
    # 不单独写出来，读者会把「22.1pp、排承重第一梯队」读成「它在所有案例上都在决定结论」。
    asym = [
        r
        for r in rows
        if r.get("worst", 0.0) > 1.0
        and min(r.get("worst_country", 0.0), r.get("worst_enterprise", 0.0)) < 0.5
        and max(r.get("worst_country", 0.0), r.get("worst_enterprise", 0.0)) > 1.0
    ]
    if asym:
        lines.append("**只在一种尺度上生效（另一种尺度上精确为 0）**：")
        lines.append("")
        for r in asym:
            silent = "国家" if r["worst_country"] < r["worst_enterprise"] else "企业"
            lines.append(
                f"- `{r['name']}`：企业 {r['worst_enterprise']:.1f}pp / 国家 {r['worst_country']:.1f}pp"
                f" —— 在**{silent}尺度上不参与计算**。这不是漏改，是口径本身只在一种尺度上有定义；"
                f"上面「高优先」里的数字只对另一种尺度成立。"
            )
        lines.append("")
    if low:
        lines.append(
            f"**承重但幅度有限（{len(low)} 个）**："
            + "、".join(f"`{r['name']}`（{r['worst']:.1f}pp）" for r in low)
        )
        lines.append("")
    if thin:
        lines.append(f"**只动受益方（{len(thin)} 个）**：" + "、".join(f"`{r['name']}`" for r in thin))
        lines.append("")
    lines.append(
        f"**拍了也没关系（惰性 {len(inert)} 个）**："
        + ("、".join(f"`{r['name']}`" for r in inert) if inert else "无")
    )
    lines.append("")
    if zero:
        lines.append(
            f"**接线但从未通电（{len(zero)} 个）**："
            + "、".join(f"`{r['name']}`" for r in zero)
            + " —— 字段存在于卡片里，但所有节点填的都是 0，"
            "对应机制（现金跑道 / 市场准入等）在回测里一次都没生效，"
            "实际走的是回落口径。这不是「这个数不重要」，而是**这条通道没被检验过**。"
        )
        lines.append("")
    if dormant:
        lines.append(
            f"**完全未使用（{len(dormant)} 个）**："
            + "、".join(f"`{r['name']}`" for r in dormant)
            + " —— 没有任何历史案例填它。"
        )
        lines.append("")
    lines.append(
        "读法：**这张表才是「输入可信度」那一节的行动清单**。"
        "承重的字段去补外部数据；惰性的字段不必再纠结估值精度——"
        "写「判断值」三个字并不等于「结论悬空」。"
        "而「接线但从未通电」比前两者都值得注意：它意味着某个机制的回测证据是空的。"
    )
    lines.append("")
    lines.append(
        "附注：`buffer_days` 与它的输入（如 `stock_days`）会给出相同的敏感度——"
        "因为前者是后者的派生视图，两者扰动的是同一批原始键。读到同值属于预期，不是重复计数。"
    )
    lines.append("")
    return "\n".join(lines)


def format_markdown(rows: list[dict[str, Any]], case_count: int) -> str:
    lines = [
        "# 生产路径参数审计",
        "",
        "问题：哪些常数真的在决定结论？哪些只是「看起来能调」？",
        "",
        "判据：**静态**（源码里被读取几次，AST 数 `Load`，注释与文档不算）"
        # 案例数必须跟着实际扫的案例走：这里曾写死「10 个历史案例」，
        # 卡库涨到 12 张后表里的分母变成 24，标题还在说 10 ⇒ 读者会以为
        # 多出来的两组是 bug（2026-11-13 实测）。
        f"＋ **动态**（±50% 扫 {case_count} 个历史案例的全部节点，看排序与幅度动多少）。",
        "动态部分统一用 `expectation`（期望值传导）跑：它零种子方差，改了参数就只有参数在动。",
        "",
        "| 参数 | 当前值 | 代码读取 | 排序变化 | 最大幅度变化 | 受影响节点 | 判读 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        if row["verdict"] == "dead":
            lines.append(f"| `{row['name']}` | {row['value']:.4g} | **0** | — | — | — | {VERDICT_TEXT['dead']} |")
            continue
        lines.append(
            f"| `{row['name']}` | {row['value']:.4g} | {row['reads']} | "
            f"{row['shifts']}/{case_count * 2} | {row['worst']:.1f}pp | {row['touched']} | "
            f"{VERDICT_TEXT[row['verdict']]} |"
        )
    lines.append("")

    module_rows = audit_module()
    if module_rows:
        lines.append("### 1.1 模块级常数（上一张表扫不到的那一类）")
        lines.append("")
        lines.append(
            "上一张表只扫 `EconomicCascade` 的**类属性**。写在模块顶层的常数"
            "（如 `derive.TRANSFER_EFFICIENCY`）不在其中，却可能正是最承重的那个——"
            "它决定准入类全部案例的缓冲长度。这里补上同样的 ±倍扫描。"
        )
        lines.append("")
        lines.append("| 常数 | 当前值 | 排序变化 | 最大幅度变化 | 受影响节点 | 判读 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for row in module_rows:
            lines.append(
                f"| `{row['name']}` | {row['value']:.4g} | {row['shifts']}/{case_count * 2} | "
                f"{row['worst']:.1f}pp | {row['touched']} | {VERDICT_TEXT[row['verdict']]} |"
            )
        lines.append("")

    band = access_transfer_band()
    if band:
        lines.append("### 1.2 准入类的转移效率：0.12 到底偏保守还是偏激进")
        lines.append("")
        lines.append(
            "`market_access` 的核心假设是：一个市场丢掉后，可以在 "
            "`30 × (1−对冲击源占比) × (市场数−1) × 转移效率` 天内转移完。"
            "取 0.12 时，波兰（占比 0.45、24 个市场）得到约 **45 天**；"
            "而史实里它的苹果转向新市场用了两三年。**这是准入类的系统性低估来源。**"
        )
        lines.append("")
        lines.append("下表把区间摆出来，每个效率跑 30 个种子（模型仍用经济公式）：")
        lines.append("")
        header = "| 转移效率 | " + " | ".join(
            item["case"].replace("_", " ")[:14] for item in band[0]["cases"]
        ) + " |"
        lines.append(header)
        lines.append("| --- | " + " | ".join("---" for _ in band[0]["cases"]) + " |")
        for entry in band:
            cells = [
                f"{item['overlap']:.2f}（受害者 {item['victims']:.1f}，空手 {item['empty']}/30）"
                for item in entry["cases"]
            ]
            lines.append(f"| {entry['efficiency']:.2f} | " + " | ".join(cells) + " |")
        lines.append("")
        lines.append(
            "**怎么读**：括号里的「空手」= 30 次推演里有多少次给出「没有任何受害者」——"
            "这个数比 overlap 更能说明缓冲假设有多厚。若空手次数随效率上升明显下降，"
            "说明当前 0.12 把「找不到新市场」这件事系统性地说轻了。"
        )
        lines.append("")

    heavy = sorted([r for r in rows if r["verdict"] == "load"], key=lambda r: -r["worst"])
    dead = [r["name"] for r in rows if r["verdict"] == "dead"]
    inert = [r["name"] for r in rows if r["verdict"] == "inert"]
    thin = [r["name"] for r in rows if r["verdict"] == "thin"]

    lines.append(f"**承重 {len(heavy)} 个**：" + "、".join(f"`{r['name']}`（{r['worst']:.1f}pp）" for r in heavy))
    lines.append("")
    lines.append(f"**死参数 {len(dead)} 个**：" + ("、".join(f"`{n}`" for n in dead) if dead else "无"))
    lines.append("")
    lines.append(f"**惰性 {len(inert)} 个**：" + ("、".join(f"`{n}`" for n in inert) if inert else "无"))
    if thin:
        lines.append("")
        lines.append(f"**轻薄 {len(thin)} 个**：" + "、".join(f"`{n}`" for n in thin))
    lines.append("")

    lines.append("## 怎么读这张表")
    lines.append("")
    lines.append(
        "1. **只有「承重」才谈得上「这个值该定多少」**。其余参数无所谓依据，"
        "因为它们不改变任何结论——担心它们「拍得不准」是伪问题。"
    )
    lines.append(
        "2. **死参数必须删**，不是留着当文档。它的存在会让人误以为「调了会有反应」，"
        "调完发现没反应，于是怀疑模型不敏感——这是比缺参数更坏的故障。"
    )
    lines.append(
        "3. **惰性不等于设计错误**。`days_per_year` 是纯单位常数，可以解析证明它必然惰性："
        "`impact = rate·step_days / (rate·step_days + days)`，天数基准在分子分母同时约掉。"
        "而 `min_margin` 是**残值下限**（语义护栏），它惰性恰恰说明当前没有卡片陷入资不抵债——"
        "哪天它开始生效，`agent.saturated` 会把「这是封顶值」报出来。"
    )
    lines.append(
        "4. **`severity_scale` 承重 20.9pp，但它不是「上限」而是「斜率」**：实际折损 = "
        "`severity_scale × E`，E 中位 0.38 ⇒ 常见折损约 19%。名字曾叫 `max_damage`，"
        "让人以为「命中一次最多折损 50%」，而实测 E 从没超过 0.932——那个「上限」一次都没被触到。"
        "**这个 0.5 没有任何外部锚点可对账**，所以承重 20.9pp 的正确读法是："
        "所有绝对幅度都整体乘在它上面，只能读相对排序，不能读成某一年的百分比预测。"
    )
    lines.append(
        "5. **顺带删掉一个真死上限**：`assess` 里曾写 `probability = min(impact, 0.95)`，"
        "而 `impact = hit/(buffer+hit)` 由构造恒 ≤ 1，所以那句 `min` 永远返回 `impact`"
        "（实测 650 次 assess 零触发）。它的唯一作用是——当 impact 真逼近 1 时，"
        "把「必定命中」静默压成 95%。已改为断言，让越界暴露而不是被掩盖。"
    )
    lines.append("")
    return "\n".join(lines)
