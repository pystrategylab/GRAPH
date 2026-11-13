"""审计回测本身：这 10 个案例到底检验了什么。

前几轮在做「参数承重审计」——哪些常数在决定结论。这一层把同一个问题往上抬一格：
**哪些案例在决定回测结论？**

动机来自一处刺眼的现象：`2023_nem3_california_solar` 上五个传导模型里有四个给出
**完全相同**的 overlap@3（0.67）和完全相同的受损前三。一个案例若所有模型都答一样，
它检验的是卡片本身（拓扑、权重、字段），**不是传导模型**。而排行榜把这 10 个案例
一视同仁地平均成「经济公式 0.76」，于是那些无区分力的案例在给所有模型同时加分或减分。

三类「看起来在检验、实际没检验」：

无信息（flat）      受害者损害几乎一样，排序由舍入噪声决定 —— 测的是浮点尾数
无区分（consensus） 所有模型给出同一组答案 —— 测的是卡片，不是模型
天花板（ceiling）   所有模型同一答案且都不对 —— 传导模型救不了，问题在图或权重

只有剩下的才是**有区分**的案例。有效案例数才是 0.76 这个平均数真正的话事人。
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from . import transmission as tx

#: 受害者损害极差低于这个值，排序就没有信息含量（百分点）
FLAT_GAP = 5.0
#: 模型里给出同一组前三的比例达到这个值，就算「共识」
CONSENSUS_SHARE = 0.8
#: 判定「都对」的 overlap 门槛（前三全中）
CEILING = 0.99
#: overlap@3 的差别小于这个值就算「测不出来」——它只有三档取值（0/0.33/0.67/1），
#: 任何非零差异都至少 0.33，所以这个阈值实际上就是「完全相等」
NOISE = 0.05
#: 回测的「方向命中」线（与 `backtest.PASS_THRESHOLD` 同源：前三命中两个及以上）
PASS = 0.66


def case_power(report) -> list[dict[str, Any]]:
    """逐案例的区分力。纯读 ``BacktestReport``，不重跑仿真。"""
    labels = {case.key: case.label for case in report.cases}
    epicenters = {case.key: case.epicenter for case in report.cases}
    buckets: dict[str, list] = {}
    for score in report.scores:
        buckets.setdefault(score.case_key, []).append(score)

    rows: list[dict[str, Any]] = []
    for key, items in buckets.items():
        overlaps = [item.overlap for item in items]
        spread = max(overlaps) - min(overlaps)
        # 「同一组答案」按集合比：顺序不同但集合相同，说明模型只是把同样三个节点
        # 换了换先后——对 overlap@3 而言完全等价，仍然是同一个答案。
        trios = Counter(frozenset(item.model_rank[:3]) for item in items)
        trio, hits = trios.most_common(1)[0]
        consensus = hits / len(items)

        # 幅度信息用**参考模型**来量，不跨模型混算：不同模型的 damage 口径不同。
        # 也刻意不用「列表里第一个」——那是注册表顺序，不是语义顺序；
        # 曾因此把朴素基线当成参考模型来报损害极差。
        epicenter = epicenters.get(key)
        reference = next((item for item in items if item.model_key == tx.DEFAULT_KEY), items[0])
        victims = [value for node, value in reference.mean_damage.items() if node != epicenter]
        gap = (max(victims) - min(victims)) if victims else 0.0
        active = sum(1 for value in victims if value >= 5.0)

        modal_overlap = round(sum(item.overlap for item in items if frozenset(item.model_rank[:3]) == trio) / hits, 2)

        if gap < FLAT_GAP:
            verdict = "flat"
        elif spread < NOISE and modal_overlap >= CEILING:
            verdict = "ceiling"
        elif spread < NOISE or consensus >= CONSENSUS_SHARE:
            # 所有人同分但都不过线：「无区分」还不够狠——这说明**换传导模型救不了这个案例**，
            # 问题在卡片（拓扑/权重/字段），不在机制。两者必须分开说，否则会被读成「模型不行」。
            verdict = "blocked" if modal_overlap < PASS else "consensus"
        else:
            verdict = "discriminating"

        rows.append(
            {
                "key": key,
                "label": labels.get(key, key),
                "models": len(items),
                "spread": round(spread, 2),
                "consensus": round(consensus, 2),
                "modal_overlap": modal_overlap,
                "gap": round(gap, 1),
                "active": active,
                "verdict": verdict,
            }
        )
    order = {case.key: index for index, case in enumerate(report.cases)}
    rows.sort(key=lambda row: order.get(row["key"], 99))
    return rows


def summarise(report) -> dict[str, Any]:
    """有效案例数，以及「只在有区分力的案例上」的排行榜。"""
    rows = case_power(report)
    effective = {row["key"] for row in rows if row["verdict"] == "discriminating"}

    full: dict[str, list[float]] = {}
    trimmed: dict[str, list[float]] = {}
    for score in report.scores:
        full.setdefault(score.model_key, []).append(score.overlap)
        if score.case_key in effective:
            trimmed.setdefault(score.model_key, []).append(score.overlap)

    def mean(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 2) if values else None

    labels = {score.model_key: score.model_label for score in report.scores}
    board = [
        {
            "model_key": key,
            "label": labels.get(key, key),
            "full": mean(values),
            "trimmed": mean(trimmed.get(key, [])),
            "n_full": len(values),
            "n_trimmed": len(trimmed.get(key, [])),
        }
        for key, values in full.items()
    ]
    board.sort(key=lambda row: (-(row["trimmed"] if row["trimmed"] is not None else -1), row["label"]))
    return {
        "cases": len(rows),
        "effective": sorted(effective),
        "board": board,
        "counts": dict(Counter(row["verdict"] for row in rows)),
    }


VERDICT_TEXT = {
    "flat": "无信息（受害者损害几乎一样）",
    "ceiling": "全体都对（案例有效，但不区分模型）",
    "consensus": "无区分（所有模型同一答案）",
    "blocked": "同分且不过线（换模型也救不了，问题在卡片）",
    "discriminating": "有区分",
}


def format_markdown(report) -> str:
    rows = case_power(report)
    summary = summarise(report)
    counts = summary["counts"]
    lines = [
        "## 十二、这些案例到底检验了什么（审计回测本身）",
        "",
        "前几节算的是「模型有多准」。这一节算的是**这些案例有没有能力把模型分出高下**——",
        "因为一个所有模型都答一样的案例，无论分数高低，都不构成对传导机制的检验。",
        "",
        "四类「看起来在检验、实际没检验」：",
        "",
        "- **无信息**：受害者损害极差 < 5pp，排序由舍入噪声决定；",
        "- **无区分**：≥80% 的模型给出同一组受损前三，测的是卡片（拓扑/权重/字段），不是模型；",
        "- **全体都对**：同一组答案且前三全中——案例有效，但天花板已经碰到，加不了分也扣不了分；",
        "- **同分且不过线**：所有模型同分且都判不过——这一类最要紧，它说明**换传导模型救不了"
        "这个案例**，问题在卡片，不在机制。",
        "",
        "| 案例 | 模型数 | overlap 极差 | 共识度 | 共识得分 | 损害极差 | 有效节点 | 判读 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['label']} | {row['models']} | {row['spread']:.2f} | {row['consensus']:.0%} | "
            f"{row['modal_overlap']:.2f} | {row['gap']:.1f}pp | {row['active']} | {VERDICT_TEXT[row['verdict']]} |"
        )
    lines.append("")
    lines.append(
        f"**{summary['cases']} 个案例里，有区分力的只有 {len(summary['effective'])} 个**"
        f"（有区分 {counts.get('discriminating', 0)}、全体都对 {counts.get('ceiling', 0)}、"
        f"无区分 {counts.get('consensus', 0)}、同分且不过线 {counts.get('blocked', 0)}、"
        f"无信息 {counts.get('flat', 0)}）。"
    )
    lines.append("")
    lines.append(
        "**这个数字得连着它的粗糙度一起读**：`overlap@3` 只有四档取值（0 / 0.33 / 0.67 / 1），"
        "五个模型撞在同一档上是常有的事。所以「无区分」是**筛查信号**，不是统计结论——"
        "它说的是「在这个指标上分不出来」，不是说「模型之间真的没有差别」。要分得更细，"
        "得换成连续的排序指标（ρ 或全体节点的秩相关），那是另一件事。"
    )
    lines.append("")
    lines.append("只看有区分力的案例，排行榜变成：")
    lines.append("")
    lines.append("| 传导模型 | 全案例均值 | 仅有效案例 | 案例数（全 → 有效） |")
    lines.append("| --- | --- | --- | --- |")
    for row in summary["board"]:
        full = "—" if row["full"] is None else f"{row['full']:.2f}"
        trimmed = "—" if row["trimmed"] is None else f"{row['trimmed']:.2f}"
        lines.append(f"| {row['label']} | {full} | {trimmed} | {row['n_full']} → {row['n_trimmed']} |")
    lines.append("")
    lines.append(
        "**怎么用这张表**：不要因为有效案例少就丢掉整个回测——「全体都对」的案例说明"
        "卡片本身刻画得对，那是有价值的证据。但它证明的是**卡片**，不是模型。"
        "反过来说，「全体都对」也可能是卡片太容易：如果受损排序直接由权重和边的关系类型决定，"
        "五个模型都会得到同一个答案，那这条案例测的是「拓扑读得对不对」。"
        "所以要说「哪个传导机制更好」，只能看「有区分」那一列；要说「这个系统对不对」，"
        "看全案例均值。两个问题不能用同一个数字回答。"
    )
    lines.append("")
    return "\n".join(lines)
