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
#: ρ 极差低于这个值，连续口径也认为分不出来。
#: 0.10 是经验值：ρ 在 10 个节点上换一个位次大约动 0.1，小于这个量级的差异读不出方向。
RHO_NOISE = 0.10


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

        # ---- 连续指标复核：overlap@3 只有四档，撞档是常事 ----
        # ρ 是全节点秩相关，连续，能看到「前三一样但下面顺序不同」。
        # 但它**不能单独用**：`flat` 案例上 ρ 极差反而最大（红海 1.61），因为损害几乎并列时
        # 秩相关由舍入噪声决定——那不是区分力，是不稳定性。所以 `gap < FLAT_GAP` 一律否决。
        rhos = [getattr(item, "spearman", None) for item in items]
        rhos = [value for value in rhos if value is not None]
        spread_rho = round(max(rhos) - min(rhos), 2) if len(rhos) >= 2 else None
        if verdict == "flat":
            verdict_fine = "flat"
        elif spread_rho is not None and spread_rho < RHO_NOISE:
            verdict_fine = "consensus" if verdict == "discriminating" else verdict
        elif spread_rho is not None and spread_rho >= RHO_NOISE:
            verdict_fine = "discriminating"
        else:
            verdict_fine = verdict

        rows.append(
            {
                "key": key,
                "label": labels.get(key, key),
                "models": len(items),
                "spread": round(spread, 2),
                "consensus": round(consensus, 2),
                "modal_overlap": modal_overlap,
                # 参考模型对真值的得分。**与「区分力」是两件事**：一个案例可以完全
                # 分不出模型（所有人都一样）而所有模型都答对了，也可以区分力极强而
                # 所有人都答错。`flat` 只否定前者，不对后者表态。
                "truth_overlap": round(reference.overlap, 2),
                "gap": round(gap, 1),
                "active": active,
                "spread_rho": spread_rho,
                "verdict": verdict,
                "verdict_fine": verdict_fine,
                "flip": verdict != verdict_fine,
            }
        )
    order = {case.key: index for index, case in enumerate(report.cases)}
    rows.sort(key=lambda row: order.get(row["key"], 99))
    return rows


def summarise(report) -> dict[str, Any]:
    """有效案例数，以及「只在有区分力的案例上」的排行榜。

    给两份判定：粗口径（`overlap@3`，四档）与细口径（加 ρ 复核）。
    榜单**只按粗口径切**——细口径多出来的案例是弱区分，不该抬进头条。
    """
    rows = case_power(report)
    effective = {row["key"] for row in rows if row["verdict"] == "discriminating"}
    effective_fine = {row["key"] for row in rows if row["verdict_fine"] == "discriminating"}

    full: dict[str, list[float]] = {}
    trimmed: dict[str, list[float]] = {}
    trimmed_fine: dict[str, list[float]] = {}
    for score in report.scores:
        full.setdefault(score.model_key, []).append(score.overlap)
        if score.case_key in effective:
            trimmed.setdefault(score.model_key, []).append(score.overlap)
        if score.case_key in effective_fine:
            trimmed_fine.setdefault(score.model_key, []).append(score.overlap)

    def mean(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 2) if values else None

    labels = {score.model_key: score.model_label for score in report.scores}
    board = [
        {
            "model_key": key,
            "label": labels.get(key, key),
            "full": mean(values),
            "trimmed": mean(trimmed.get(key, [])),
            "trimmed_fine": mean(trimmed_fine.get(key, [])),
            "n_full": len(values),
            "n_trimmed": len(trimmed.get(key, [])),
            "n_fine": len(trimmed_fine.get(key, [])),
        }
        for key, values in full.items()
    ]
    board.sort(key=lambda row: (-(row["trimmed"] if row["trimmed"] is not None else -1), row["label"]))
    flips = [
        {"key": row["key"], "label": row["label"], "coarse": row["verdict"], "fine": row["verdict_fine"]}
        for row in rows
        if row["flip"]
    ]
    # 「分不出模型」与「答错了」是两件事。一个案例可以毫无区分力（所有模型同答案）
    # 而那个答案恰好是对的——红海就是这样：损害极差 2.7pp 判 flat，但参考模型
    # 的 overlap@3 是 0.67，前二命中真值（EGY、DEU）。把它单独拎出来，
    # 否则读者会从「无信息」直接读成「模型在这案例上什么都没做对」。
    flat_hit = [row["key"] for row in rows if row["verdict"] == "flat" and row["truth_overlap"] >= PASS]
    return {
        "cases": len(rows),
        "effective": sorted(effective),
        "effective_fine": sorted(effective_fine),
        "board": board,
        "flips": flips,
        "flat_hit": sorted(flat_hit),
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
        "| 案例 | 模型数 | overlap 极差 | ρ 极差 | 共识度 | 共识得分 | 方向命中 | 损害极差 | 有效节点 | 判读 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        rho = "—" if row["spread_rho"] is None else f"{row['spread_rho']:.2f}"
        label = VERDICT_TEXT[row["verdict"]]
        if row["flip"]:
            label += f" → 细口径：{VERDICT_TEXT[row['verdict_fine']]}"
        lines.append(
            f"| {row['label']} | {row['models']} | {row['spread']:.2f} | {rho} | {row['consensus']:.0%} | "
            f"{row['modal_overlap']:.2f} | {row['truth_overlap']:.2f} | {row['gap']:.1f}pp | "
            f"{row['active']} | {label} |"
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
        "它说的是「在这个指标上分不出来」，不是说「模型之间真的没有差别」。"
    )
    lines.append("")
    if summary["flat_hit"]:
        lines.append(
            "**注意「方向命中」这一列与「判读」正交。** 判读说的是**案例有没有区分力**，"
            "方向命中说的是**模型答得对不对**——一个案例可以毫无区分力而答案恰好正确。"
            "当前 "
            + "、".join(f"`{key}`" for key in summary["flat_hit"])
            + " 就是这种情况：受害者损害全部落在 5pp 以内（判读为「无信息」），"
            "但参考模型的 overlap@3 仍然过了命中线。把它们从「有效案例」里剔除是对的"
            "（它们无法比较模型优劣），但**不能读成「模型在这里错了」**。"
        )
        lines.append("")
    if summary["flips"]:
        lines.append(
            "**用连续指标 ρ 复核后，有 "
            f"{len(summary['flips'])} 个案例判定会变**（见上表「→ 细口径」）："
            + "、".join(f"`{item['key']}`" for item in summary["flips"])
            + "。这些案例的前三**完全相同**，但更靠后的名次不一样——"
            "`overlap@3` 看不见这一层，ρ 看得见。"
        )
        lines.append("")
        lines.append(
            "所以有效案例数在细口径下是 "
            f"**{len(summary['effective_fine'])}** 个。**但表里的榜单仍按粗口径（"
            f"{len(summary['effective'])} 个）切**：细口径多出来的那几个只是「弱区分」——"
            "它们在 top-3 上所有模型并列，差异完全落在无人关注的尾部名次上，"
            "不足以支撑「哪个机制更好」的结论。宁可少算，不要多算。"
        )
        lines.append("")
    lines.append(
        "**为什么 ρ 不能单独用**：在损害几乎并列的案例上，ρ 极差反而最大"
        "（红海受害者的损害只差 2.7pp，ρ 却从 −0.71 摆到 +0.90）。那不是区分力，是**不稳定性**——"
        "名次由舍入噪声决定时，秩相关会在正负之间乱跳。所以 `损害极差 < 5pp` 一律否决，"
        "不管连续指标怎么显示。**离散和连续两个口径必须一起看，任一单独用都会给出反向结论。**"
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
