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
) -> dict[str, Any]:
    """给出这个案例**允许**说什么。

    返回 ``level``：

    * ``flat``：极差 < ``flat_gap`` ⇒ ``ranking`` 为 None，只给 ``classes``。
    * ``discriminating``：极差 ≥ ``flat_gap`` ⇒ 给 ``ranking``（仍附 ``classes``，
      因为跨类才允许声称先后）。
    """
    pool = [row for row in rows if not victims_only or float(row.get(key) or 0.0) > 0.0]
    values = [float(row.get(key) or 0.0) for row in pool]
    span = max(values) - min(values) if values else 0.0
    classes = equivalence_classes(pool, key, tie_gap)
    level = "discriminating" if span >= flat_gap else "flat"
    return {
        "level": level,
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
        "note": (
            "极差 {:.2f}pp < 门槛 {:g}pp ⇒ 本案例在该口径下不携带国别信息，"
            "名次已屏蔽；只能引用等价类结构。".format(span, flat_gap)
            if level == "flat"
            else "极差 {:.2f}pp ≥ 门槛 {:g}pp ⇒ 可声称跨类先后，跨类不等于可区分。".format(span, flat_gap)
        ),
    }


def format_verdict(result: dict[str, Any], key: str = "damage_pct") -> str:
    """把判据结果排成报告能直接贴的表。"""
    lines = [
        f"极差 {result['span_pp']:.2f}pp · 门槛 {result['flat_gap']:g}pp · 判 {result['level']}",
        "",
    ]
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
