"""名次判据：先问「分不分得开」，分不开就不许印名次。

## 这个模块要解决的问题

2026 霍尔木兹案例连续四轮把「谁第 1 / 跨几位 / 谁次之」写进报告，最后实测整表
极差 **0.90pp**、四个价格假设全部 ``flat`` ⇒ 那些名次全是在 1pp 里读数。
不是模型算错了，是**尺子的分辨率撑不起那句话**。

之前靠人工自律（「写完名次句之前先算极差」）。人工自律的问题是：它只在有人记得
的时候生效。所以这里把它做成机器判据——**``flat`` 时直接不产出名次**。

## 两个不同的阈值，别混用

* ``FLAT_GAP = 5pp``（``test_power``）：**案例层**信息门槛。整表极差过不了它，
  这个案例不携带国别信息。
* ``TIE_GAP = 0.5pp``（``params_audit``）：**显示层**并列带。两个数差不到它，
  不能声称有先后。

两边必须用同一个标准：拿 ``TIE_GAP`` 否掉印韩，就不能再用 0.2pp 肯定中国。

## ``flat`` 之后还能说什么

能说的只有**等价类**：把「差不到 TIE_GAP」的节点合成一类，报告「分成了几类」。
如果塌成 1 类，那就是「全体不可区分」——这不是含糊其辞，这是**机器可读的结论**：
本案例在 `power` 口径下对国别名次没有信息。

⚠️ 类是用**代表元**（类内最高值）比的，不做链式合并。因为「差 ≤ gap」不传递：
1.20 / 0.80 / 0.40 两两相邻都差 0.4，但首尾差 0.8 ⇒ 链式会把三者并成一类，
夸大「分不开」的程度。用代表元比对偏保守，宁可少合并。
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from .params_audit import TIE_GAP
from .test_power import FLAT_GAP

__all__ = [
    "TIE_GAP",
    "FLAT_GAP",
    "equivalence_classes",
    "deviation_ratios",
    "verdict",
    "format_verdict",
]


def equivalence_classes(
    rows: Sequence[dict[str, Any]],
    key: str = "damage_pct",
    gap: float = TIE_GAP,
) -> list[list[dict[str, Any]]]:
    """按「与类内代表元的差是否超过 gap」分组，返回从高到低的等价类。

    代表元取类内**最高**的一项：这保证类内任意成员与代表元的差 ≤ gap，
    且不会因为链式传递把整表并成一类。
    """
    ordered = sorted(rows, key=lambda row: -float(row.get(key) or 0.0))
    classes: list[list[dict[str, Any]]] = []
    for row in ordered:
        if classes:
            head = classes[-1][0]
            if float(head.get(key) or 0.0) - float(row.get(key) or 0.0) <= gap:
                classes[-1].append(row)
                continue
        classes.append([row])
    return classes


def deviation_ratios(
    rows: Sequence[dict[str, Any]],
    key: str = "damage_pct",
) -> dict[str, float]:
    """各节点相对**中位数**的倍数。

    ⚠️ **描述性指标，不是结论**。它无量纲、不需要外部锚点，看着很诱人，
    但它继承了同一个绝对误差：整表极差 0.9pp 时，「2 倍中位数」同样落在噪声里。
    返回值里带 ``noise_sensitive``，``flat`` 时必须一起读。
    """
    values = sorted(float(row.get(key) or 0.0) for row in rows)
    if not values:
        return {}
    mid = values[len(values) // 2] if len(values) % 2 else (values[len(values) // 2 - 1] + values[len(values) // 2]) / 2
    if mid <= 0:
        return {}
    return {str(row.get("id")): round(float(row.get(key) or 0.0) / mid, 2) for row in rows}


def verdict(
    rows: Iterable[dict[str, Any]],
    key: str = "damage_pct",
    *,
    victims_only: bool = True,
    flat_gap: float = FLAT_GAP,
    tie_gap: float = TIE_GAP,
    top: int = 3,
    group: Any | None = None,
    eligible: Iterable[str] | None = None,
    scope_note: str = "",
    fact_gate: str = "",
) -> dict[str, Any]:
    """给出这个案例**允许**说什么。

    返回 ``level``：

    * ``flat``：极差 < ``flat_gap`` ⇒ ``ranking`` 为 None，只给 ``classes``。
    * ``discriminating``：极差 ≥ ``flat_gap`` ⇒ 给 ``ranking``（仍附 ``classes``，
      因为跨类才允许声称先后）。

    ``group``（2026-12-04 新增，鸭子类型，见 ``prior.GroupEvidence``）是**历史参照组**。
    它带来第二道闸：即使本案例极差够大，只要同类案例历史上**自己也分不开**
    （``group.blocks_ranking``），本案例同样不印名次。

    为什么需要第二道闸：极差只回答"这些数彼此差多少"，不回答"这些数准不准"。
    2023 红海卡的实测是——单次极差 25–28pp 全部判 ``discriminating``，
    而它的节点里有四个是"要么被撞 31%、要么毫发无伤"的双峰；同一张卡的
    ``import_cover`` 口径还把储备货币发行国（美国）算成 28.8 天薄缓冲，
    于是"美国受损第一"被一路放行。历史参照组能拦住这一类：那个通道的
    四个同级案例自己也分不开。

    两道闸的分工必须写清，否则会被读成"重复保险"：

        ``flat_gap``  答"这一次算出来的数有没有差异"
        ``group``     答"这一类问题历史上给没给过稳定差异"
        ``eligible``  答"这些数里哪些有发票支撑"——只限制**范围**，不否决结论

    ``fact_gate``（2026-12-17 新增）是第四道闸：卡片是草稿/反事实/情景/证据缺口时，
    默认不印名次；调用方显式允许时才传空串放行。

    ``eligible``（2026-12-05 新增）是第三件事，性质与前两道闸不同：
    前两道是**否决**（不够格就不印名次），它是**限域**（只在有支撑的节点之间排）。
    来源是 ``cards.price_scope``：价格通道的国别次序由 ``commodity_import_share``
    决定，而该字段只有交出发票（账单金额 + GDP）的节点才是算出来的。

    为什么限域比否决更合适：一张价格卡里可能 2 个节点有账单、5 个是手填比值。
    整体否决会白白丢掉那 2 个真数据；整体放行又会让 5 个估计值混进名次。
    ⇒ 只在有支撑的子集里排序，并把被排除的节点点名。
    """
    pool = [row for row in rows if not victims_only or float(row.get(key) or 0.0) > 0.0]
    excluded: list[str] = []
    allowed_ids: list[str] = []
    if eligible is not None:
        allowed = {str(item) for item in eligible}
        allowed_ids = sorted(allowed)
        kept: list[dict[str, Any]] = []
        for row in pool:
            node_id = str(row.get("id") or row.get("entity") or "")
            if node_id in allowed:
                kept.append(row)
            else:
                excluded.append(node_id)
        pool = kept

    values = [float(row.get(key) or 0.0) for row in pool]
    span = max(values) - min(values) if values else 0.0
    classes = equivalence_classes(pool, key, tie_gap)
    own_level = "discriminating" if span >= flat_gap else "flat"
    gate = ""
    if not pool:
        #: 有支撑的节点一个都没有 ⇒ 本口径对这张卡给不出任何名次。
        gate = "scope"
    elif own_level == "flat":
        gate = "span"
    elif group is not None and bool(getattr(group, "blocks_ranking", False)):
        gate = "analogue"
    elif fact_gate:
        gate = "fact"

    level = "flat" if gate else "discriminating"
    if gate == "scope":
        note = (
            "本口径没有任何节点有账单支撑（{}）⇒ 价格排序整体不可引用；"
            "补账单（commodity_import_usd_bn + gdp_usd_tn）后才谈得上名次。".format(
                scope_note or "无"
            )
        )
    elif gate == "span":
        note = (
            "极差 {:.2f}pp < 门槛 {:g}pp ⇒ 本案例在该口径下不携带国别信息，"
            "名次已屏蔽；只能引用等价类结构。".format(span, flat_gap)
        )
    elif gate == "analogue":
        note = (
            "极差 {:.2f}pp ≥ 门槛 {:g}pp，但{}：同类问题历史上给不出稳定名次，"
            "本案例不印名次（先查口径，不要先信区分度）。".format(
                span, flat_gap, str(getattr(group, "note", "参照组不支持"))
            )
        )
    elif gate == "fact":
        note = (
            "事实闸拦截：{} ⇒ 本卡为草稿/反事实/情景/证据缺口，默认不印名次；"
            "需显式允许（如 CLI `--allow-draft`）才输出情景排序。".format(fact_gate)
        )
    else:
        note = "极差 {:.2f}pp ≥ 门槛 {:g}pp ⇒ 可声称跨类先后，跨类不等于可区分。".format(span, flat_gap)
        if excluded:
            note += "（名次只在 {} 个有账单支撑的节点之间成立，已排除 {} 个手填节点）".format(
                len(pool), len(excluded)
            )

    return {
        "level": level,
        #: 只看极差会得到的结论。留着它是为了让读者看见"第二道闸改了什么"——
        #: 只报最终 level 的话，"历史拦下来的"和"本来就算了 flat"长得一样。
        "own_level": own_level,
        "gate": gate,
        "span_pp": round(span, 2),
        "flat_gap": flat_gap,
        "tie_gap": tie_gap,
        "n": len(pool),
        "classes": classes,
        "n_classes": len(classes),
        #: ★ 这是本条判据的核心：flat 时**不产出**排名，不是产出了再打个星号。
        "ranking": (
            None
            if level == "flat"
            else [row.get("entity") or row.get("id") for row in pool[:top]]
        ),
        "deviation": deviation_ratios(pool, key) if pool else {},
        "group_label": str(getattr(group, "label", "")) if group is not None else "",
        "group_note": str(getattr(group, "note", "")) if group is not None else "",
        #: 被限域排除的节点。与 ``gate`` 分开：gate 说"不许印"，这里说"只在这些之间印"。
        "eligible": allowed_ids,
        "scope_excluded": excluded,
        "scope_note": scope_note,
        "fact_gate": fact_gate,
        "note": note,
    }


def format_verdict(result: dict[str, Any], key: str = "damage_pct") -> str:
    """把判据结果排成报告能直接贴的表。"""
    lines = [
        f"极差 {result['span_pp']:.2f}pp · 门槛 {result['flat_gap']:g}pp · 判 {result['level']}",
    ]
    if result.get("gate") == "analogue":
        lines.append(
            f"（极差本身够大，是**历史参照组**拦下来的：{result.get('group_note') or result.get('group_label')}）"
        )
    elif result.get("gate") == "scope":
        #: 不再把 ``scope_note`` 拼进来：调用方（如 run_verdict）已经在上一段
        #: 印过一遍「价格通道的适用范围」，重复会让读者以为有两处限制。
        lines.append("（没有节点交出账单：价格排序整体不可引用）")
    elif result.get("gate") == "span":
        lines.append("（极差未过门槛）")
    elif result.get("gate") == "fact":
        lines.append(f"（事实闸拦截：{result.get('fact_gate')}）")
    #: 只有"有可排序子集"时才列名单。否则这一行会印成「名次只在  之间成立」——
    #: 空名字的句子比不印更糟，读者会以为是模板坏了而不是没有子集。
    if result.get("scope_excluded") and len(result.get("eligible") or []) == 1:
        #: 只有一个节点有账单时说「只在 X 之间成立」是病句，而且会误导——
        #: 一个节点不构成任何次序。这种情况要说的是"排不了"，不是"范围窄"。
        lines.append(
            f"范围限制：只有 {result['eligible'][0]} 一个节点有账单，构不成次序；"
            f"已排除 {len(result['scope_excluded'])} 个无账单节点"
        )
    elif result.get("scope_excluded") and result.get("eligible"):
        lines.append(
            "范围限制：名次只在 "
            + "、".join(result["eligible"])
            + f" 之间成立；已排除 {len(result['scope_excluded'])} 个无账单节点"
        )
    elif result.get("scope_excluded"):
        lines.append(
            f"范围限制：{len(result['scope_excluded'])} 个节点全部无账单，没有可排序的子集"
        )
    lines.append("")
    if result["level"] == "flat":
        lines.append("名次：**已屏蔽**（不是没算，是不许印）")
    else:
        names = " > ".join(str(item) for item in result["ranking"] or [])
        lines.append(f"名次：{names}")
    lines.append(f"等价类：{result['n_classes']} 类（差 ≤ {result['tie_gap']:g}pp 视为同一类）")
    for index, group in enumerate(result["classes"], start=1):
        members = "、".join(
            f"{row.get('entity') or row.get('id')} {float(row.get(key) or 0.0):.2f}" for row in group
        )
        lines.append(f"  {index}. {members}")
    if result["n_classes"] == 1:
        lines.append("  ⇒ **全体不可区分**：本口径对本案例给不出国别差异。")
    return "\n".join(lines)
