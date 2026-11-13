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

2026-11-13 补的第二层：**案例有区分力 ≠ 模型能被排开。**
上面这一层只筛掉了「测不到模型」的案例，但筛完之后剩下的那 5 个里，逐案例一比
仍然大量并列——`overlap@3` 只有四档取值，五个模型撞在同一档是常事。
实测「经济公式 0.76 / 期望值 0.75」：10 个案例里 **7 个完全并列**，剩下 3 个投 2:1，
双边符号检验 p=1.0。所以均值排名不是结论，只是均值。
现在榜单按**配对胜负 + 符号检验**分档，同档内一律表述为「无法区分」——
`separated` 才允许说谁更好。这条判据比「谁分数高」严格得多，代价是当前
第一档 5 个模型并列（而这正是事实）。
"""

from __future__ import annotations

from collections import Counter
from math import comb
from typing import Any, Iterable, Sequence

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

#: 配对符号检验的显著性线
ALPHA = 0.05
#: 达不到 ALPHA、但方向一致且 p 低于这个值 → 只报「方向一致，未达显著」
WEAK_ALPHA = 0.20
#: 朴素基线：不建模的固定概率级联。任何传导模型要先胜过它，才有存在意义。
BASELINE_KEY = "fixed"


def sign_test_p(wins: int, losses: int) -> float:
    """双边精确符号检验（二项检验，p=0.5）。

    为什么需要它（2026-11-13）：榜单原本按均值排序，于是「经济公式 0.76 / 期望值
    0.75」被读成模型排序。但 `overlap@3` 只有四档取值，逐案例一比就发现 10 个案例里
    **7 个两模型完全并列**，剩下 3 个投 2:1。均值差 0.011 全部来自一两个案例的
    离散跳档，不是稳定优势。

    **并列（ties）不进分母**：两模型给出同一答案时，该案例对「谁更好」没有表态，
    算成 0.5 票等价于把「没测」当成「打平」，会让 p 虚低。

    双边而非单边：我们事先并不知道哪个模型更好（5 个机制之间没有任何先验排序），
    单边检验会把 p 砍半，等于偷偷用了「我猜的方向是对的」这条信息。
    """
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(max(wins, losses), n + 1)) / 2**n
    return min(1.0, 2.0 * tail)


def min_cases_for_significance(alpha: float = ALPHA) -> int:
    """全胜时需要多少个「表态」案例才能过显著性线。

    这是一个硬门槛，不是经验值：符号检验在 n 次全胜时 p = 2^(1−n)，
    n=5 → 0.0625，n=6 → 0.0313。所以**少于 6 个表态案例，无论赢多少次都不可能显著**。
    报告要写这句话，否则「补几个案例就好了」会被误读成补 1–2 个。
    """
    n = 1
    while sign_test_p(n, 0) >= alpha:
        n += 1
    return n


def duel_verdict(wins: int, losses: int, p: float) -> str:
    """把一次配对比较判成三档。只有第一档允许说「谁更好」。"""
    if wins + losses == 0:
        return "no_signal"
    if p < ALPHA:
        return "separated"
    if p < WEAK_ALPHA:
        return "directional"
    return "indistinguishable"


def cases_needed(wins: int, losses: int, alpha: float = ALPHA) -> int | None:
    """还要补几个**同向**案例，这对比较才能过显著性线。

    给的是一个可执行数字，而不是「再多做点案例」。它同时暴露一件容易忽略的事：
    从 6:1 到显著不是补 1 个，而是补 2 个（7:1 的 p 是 0.070，还差一点；8:1 才是 0.039）。
    返回 None 表示在当前 α 下加多少同向案例都不够（只发生在 n=0 时）。
    """
    if wins + losses == 0:
        return None
    for extra in range(0, 80):
        if wins + extra > losses and sign_test_p(wins + extra, losses) < alpha:
            return extra
    return None


def label_of_key(report, key: str) -> str:
    """模型短键 → 展示名。回测报告里两个同名键只取第一次出现的标签。"""
    for score in report.scores:
        if score.model_key == key:
            return score.model_label
    return key


def paired_duel(report, key_a: str, key_b: str, cases: Iterable[str] | None = None) -> dict[str, Any]:
    """两模型逐案例配对比较：谁在更多案例上重叠更高。

    用配对而不是比均值，是因为均值被**离散跳档**主导：`overlap@3` 只能在
    0 / 0.33 / 0.67 / 1 之间取值，一个案例翻一档就值 0.033 的均值差——正好等于
    「经济 vs 期望」的全部差距。配对比较问的是另一个问题：**在同一个案例上，
    谁赢的次数多**，且这些胜负是否多于抛硬币。
    """
    table: dict[tuple[str, str], float] = {}
    for score in report.scores:
        if score.overlap is None:
            continue
        table[(score.case_key, score.model_key)] = float(score.overlap)

    keys = [case.key for case in report.cases] if cases is None else list(cases)
    wins = losses = ties = 0
    detail: list[tuple[str, str]] = []
    for case_key in keys:
        left = table.get((case_key, key_a))
        right = table.get((case_key, key_b))
        if left is None or right is None:
            continue
        if abs(left - right) < 1e-9:
            ties += 1
            detail.append((case_key, "tie"))
        elif left > right:
            wins += 1
            detail.append((case_key, "win"))
        else:
            losses += 1
            detail.append((case_key, "loss"))
    p = sign_test_p(wins, losses)
    return {
        "a": key_a,
        "b": key_b,
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "decided": wins + losses,
        "p": p,
        "verdict": duel_verdict(wins, losses, p),
        "needed": cases_needed(wins, losses),
        "detail": detail,
    }


def substitution_reach(case) -> dict[str, Any]:
    """替代边有没有可能改变「受害者排序」。

    为什么需要单独算这一项（2026-11-13 实测）：`settle_benefits` 里替代边的语义是
    **只传收益、不传损害**（`step_node` 与 `expectation` 两条路径都写着
    ``if polarity < 0: continue  # 替代边只传收益，不传损害``）。所以
    「我有替代货源 ⇒ 我受损更轻」这条现实机制**在模型里并不存在**。

    这意味着一个案例要能让不同传导机制分出高下，替代边的**承接方**必须落在
    真值受害者集合里——只有「某个受害者因为承接了别人的订单而被往后推」，
    排序才会变。若替代边都通向真值集合之外（如 2018 的 CHN→VNM/MEX），
    这条机制对排序**恒等于零影响**，再多的模型差异也无处体现。

    实测：10 个案例里只有 2023_nem3 一家满足，其余 9 个的替代边要么不存在、
    要么两端都在真值之外。这就是「5 个模型 7 个案例完全并列」的结构原因——
    不是模型无能，是图里没有可用的分叉点。

    返回 ``into_truth``（承接方在真值中的条数）与 ``reach_share``；
    ``potential`` 只是在陈述结构条件，**不保证**该案例真的会分叉（还要看名次分散度）。
    """
    truth = set(getattr(case, "truth_ranked", ()) or ())
    edges = list((getattr(case, "graph", {}) or {}).get("edges", []))
    substitutes = [
        edge
        for edge in edges
        if edge.get("type") == "substitute" or int(edge.get("polarity", 1) or 1) < 0
    ]
    into_truth = 0
    for edge in substitutes:
        # 承接方：显式 beneficiary 优先，否则默认 target（与 engine 的 setdefault 一致）
        receiver = str(edge.get("beneficiary") or edge.get("target") or "")
        if receiver in truth:
            into_truth += 1
    return {
        "substitutes": len(substitutes),
        "into_truth": into_truth,
        "reach_share": round(into_truth / len(substitutes), 2) if substitutes else 0.0,
        "potential": into_truth >= 2,
    }


def case_power(report) -> list[dict[str, Any]]:
    """逐案例的区分力。纯读 ``BacktestReport``，不重跑仿真。"""
    labels = {case.key: case.label for case in report.cases}
    epicenters = {case.key: case.epicenter for case in report.cases}
    case_objs = {case.key: case for case in report.cases}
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

        reach = substitution_reach(case_objs[key])
        # 排序口径可比性：这是**卡片自认的冲突**，不是文字差异（详见 Case.ranking_comparable）。
        # 与「区分力」正交：一个案例可以极有区分力，但真值用的是另一把尺子——
        # 那样模型必输，而这一票负不含模型质量信息。
        case_obj = case_objs[key]
        comparable = bool(getattr(case_obj, "ranking_comparable", True))
        caliber = getattr(case_obj, "ranking_caliber", "") or ""
        rows.append(
            {
                "key": key,
                "label": labels.get(key, key),
                "models": len(items),
                "spread": round(spread, 2),
                "consensus": round(consensus, 2),
                "modal_overlap": modal_overlap,
                # 替代边可达性：决定这个案例**有没有可能**让不同机制分出高下。
                # 与「区分力」是两个层次：区分力是实测结果，可达性是结构前因。
                "sub_reach": reach["into_truth"],
                "sub_total": reach["substitutes"],
                "sub_potential": reach["potential"],
                # 卡片自认「排序口径与模型输出相反」⇒ 不参与配对检验
                "comparable": comparable,
                # declared = 写了口径但没自认冲突（可比，但读者该知道它不是模型的量）
                # undeclared = 连口径都没写（无从判断）
                "caliber_state": (
                    "excluded" if not comparable else ("declared" if caliber else "undeclared")
                ),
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
    # ---- 投票资格 = 有区分力 **且** 排序口径可比（2026-11-13 新增）----
    # 有区分力只保证「模型之间答案不同」，不保证「真值和模型在算同一个量」。
    # 1979 卡自己写着「按贸易条件日本第二重、按 CPI+失业日本最轻，两套口径一头一尾」，
    # 模型算前者、真值排后者 ⇒ 模型必输。那一票负是口径的产物，不是模型较差。
    comparable = {row["key"] for row in rows if row["comparable"]}
    excluded = sorted(effective - comparable)
    votable = sorted(effective & comparable)

    full: dict[str, list[float]] = {}
    trimmed: dict[str, list[float]] = {}
    trimmed_effective: dict[str, list[float]] = {}
    trimmed_fine: dict[str, list[float]] = {}
    for score in report.scores:
        full.setdefault(score.model_key, []).append(score.overlap)
        if score.case_key in effective:
            trimmed_effective.setdefault(score.model_key, []).append(score.overlap)
        if score.case_key in effective and score.case_key in comparable:
            trimmed.setdefault(score.model_key, []).append(score.overlap)
        if score.case_key in effective_fine and score.case_key in comparable:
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
            "trimmed_effective": mean(trimmed_effective.get(key, [])),
            "trimmed_fine": mean(trimmed_fine.get(key, [])),
            "n_full": len(values),
            "n_trimmed": len(trimmed.get(key, [])),
            "n_effective": len(trimmed_effective.get(key, [])),
            "n_fine": len(trimmed_fine.get(key, [])),
        }
        for key, values in full.items()
    ]
    board.sort(
        key=lambda row: (
            -(row["trimmed"] if row["trimmed"] is not None else -1),
            -(row["full"] if row["full"] is not None else -1),
            row["label"],
        )
    )

    # ---- 档位：只有「配对显著分开」才允许换档（2026-11-13 新增）----
    # 原来榜单是按均值排名，于是「0.76 比 0.75 好」成了一个可以被引用的结论。
    # 但均值差来自离散跳档，逐案例一比就有 7/10 并列。所以名次本身不是结论：
    # **同一档内的模型必须被表述为「无法区分」**，哪怕均值差 0.01。
    #
    # 主体用全 10 案例（票多），另在 effective（有区分力）上复算一遍作稳健性检查。
    # 两个口径都要写进报告——只报一个就成了「挑一个好看的数」。
    #
    # **2026-11-13 修正：档位、与基线的对照、以及「还要补几个案例」，一律改用
    # 有效案例（`effective`）。** 原来这三处用全部 10 个案例，于是无效案例也在投票：
    # 实测「经济 vs 基线」全案例 7 胜 1 负（p=0.070，建议补 1 个），
    # 只算 5 个有区分力的案例则是 4 胜 0 负 1 平（p=0.125，要补 2 个）。
    # 多出来的 3 个胜场里，2 个来自「所有模型同答案」（consensus/blocked）、
    # 1 个来自「损害极差 4.1pp」（flat）——那不是模型赢了，是舍入噪声抽到了这边。
    # 这和「把平局算成半票」是同一类错误，只是更隐蔽：平局至少还承认没表态。
    #
    # **再修一层（同日）：投票资格还要过「排序口径可比」。** 有效案例里如果有卡片
    # 自认「真值口径与模型口径会给出相反次序」，那它必输，这一票负是口径产物。
    # 于是 `effective` → `votable = effective ∩ comparable`，被剔除的案例单独列出来。
    #
    # **第三层修正（同日）：档位不能只沿相邻链切。** 原来 tier 只在「相邻两位显著分开」
    # 时 +1，于是出现这种情形：A 显著赢过 C，B 与 C 又分不开，而 A 与 B 相邻——
    # 结果 C 与 A 同档。实测就是这样：两个模型 6 胜 0 负显著赢过朴素基线（p=0.031），
    # 基线却仍留在第一档，因为链上紧邻它的是 SIR（2 胜 0 负 4 平，不显著）。
    # 正确的判据是**偏序**：只要上面有任何一个模型显著赢过我，我的档位就必须比它低。
    #
    # **第四层修正（同日）：偏序要按「显著关系」求不动点，不能按均值序扫描。**
    # 均值序扫描会产出非单调的档位（实测：档位 1 的基线排在档位 0 的阈值级联上面，
    # 因为阈值级联没被任何人显著压下，而基线被两个模型压下）。档位本身没错，
    # 错的是拿「均值序」当扫描轴。改法：先把**所有**两两配对的显著关系都算出来，
    # 再对「A 显著赢 B ⇒ tier[B] ≥ tier[A] + 1」做不动点迭代（与书写顺序无关），
    # 最后**按档位重排显示**。这样档位是真正的不动点，显示也不会自相矛盾。
    effective_keys = votable
    mean_order = [row["model_key"] for row in board]
    duels: dict[tuple[str, str], dict[str, Any]] = {}
    for index, left in enumerate(mean_order):
        for right in mean_order[index + 1 :]:
            duels[(left, right)] = paired_duel(report, left, right, effective_keys)
            duels[(right, left)] = paired_duel(report, right, left, effective_keys)
    # 方向必须显式判：`duel_verdict` 只看 p，反向那次（0 胜 6 负）也会返回
    # `separated`——那是「显著不同」，不是「后者优于前者」。若把它也算成一票
    # 「被压下」，档位会互相抬升到迭代上限。
    separated_over = {
        pair: duel["verdict"] == "separated" and duel["wins"] > duel["losses"]
        for pair, duel in duels.items()
    }

    tier_of = {key: 0 for key in mean_order}
    for _ in range(len(mean_order)):
        changed = False
        for (above, below), is_separated in separated_over.items():
            if is_separated and tier_of[below] < tier_of[above] + 1:
                tier_of[below] = tier_of[above] + 1
                changed = True
        if not changed:
            break

    for row in board:
        key = row["model_key"]
        row["tier"] = tier_of[key]
        # 档位是**下界**，不是等级。为了让读者能自己验证这一行，把「谁显著压下我」
        # 直接列出来——否则「跨档」会被读成「更好」，而 SIR 与基线根本分不开。
        row["beaten_by"] = [
            other["label"] for other in board if separated_over.get((other["model_key"], key), False)
        ]
    # 显示顺序：先档位，再均值。否则表里会出现「档位 1 的行在档位 2 上面」。
    board.sort(
        key=lambda row: (
            row["tier"],
            -(row["trimmed"] if row["trimmed"] is not None else -1),
            row["label"],
        )
    )

    for index, row in enumerate(board):
        if index:
            duel = duels.get((board[index - 1]["model_key"], row["model_key"])) or paired_duel(
                report, board[index - 1]["model_key"], row["model_key"], effective_keys
            )
            row["duel_vs_prev"] = duel
            # 全案例口径只作披露，不参与任何判定（票多但含噪声）
            row["duel_vs_prev_all"] = paired_duel(report, board[index - 1]["model_key"], row["model_key"])
            # 「均值高但配对输」= 辛普森式反转：名次由均值给出，胜负由配对数给出，
            # 两者方向相反时按均值报就是错的。这种情况必须显式告警，不能靠读者自己发现。
            row["inverted"] = duel["wins"] < duel["losses"]
        else:
            row["duel_vs_prev"] = None
            row["duel_vs_prev_all"] = None
            row["inverted"] = False
        row["duel_effective"] = (
            paired_duel(report, board[0]["model_key"], row["model_key"], effective_keys)
            if index
            else None
        )
        # 与朴素基线（`fixed`）的对照必须单列：相邻比较是链式的，而「模型是否胜过
        # 一个不建模的朴素级联」是唯一有先验意义的比较。它会因为名次相邻关系不同
        # 而在链上被跳过——实测就跳过了（链上是 SIR vs 基线，不是经济 vs 基线）。
        row["duel_vs_baseline"] = (
            None if row["model_key"] == BASELINE_KEY
            else paired_duel(report, row["model_key"], BASELINE_KEY, effective_keys)
        )
        row["duel_vs_baseline_all"] = (
            None if row["model_key"] == BASELINE_KEY
            else paired_duel(report, row["model_key"], BASELINE_KEY)
        )

    lead = [row for row in board if row["tier"] == 0]
    # 「最接近显著」的那一对：p 最小且方向为正。报告用它给出**可执行的补案例数**，
    # 否则「再多做点案例」是一句没人能验收的话。
    #
    # 已跨过门槛的配对**不参与**候选：它们会说「还得补 0 个」，读起来像 bug，
    # 而且会把真正需要补的那一对（p=0.0625 的 5 胜 0 负）盖住。
    # 候选必须取自**全部两两配对**，不能只看相邻与基线：实测「差一个案例」的那几对
    # 恰好都不相邻（两个模型 vs 阈值级联），只看链会把它们漏掉，报出一个更远的数字。
    proven = [
        duel for duel in duels.values()
        if duel["verdict"] == "separated" and duel["wins"] > duel["losses"]
    ]
    candidates = [
        duel
        for duel in duels.values()
        if duel["wins"] > duel["losses"] and duel["verdict"] != "separated"
    ]
    closest = min(candidates, key=lambda item: item["p"]) if candidates else None
    # 并列的「最接近」必须一起报：4 对同为 5 胜 0 负 1 平时，只报其中一对会让读者
    # 以为「补 1 个案例就能让这一对显著」，而实际是一次补卡同时抬升 4 对。
    closest_group = (
        [duel for duel in candidates if abs(duel["p"] - closest["p"]) < 1e-9] if closest else []
    )
    inverted = [
        {"label": row["label"], "below": label_of_key(report, row["duel_vs_prev"]["b"])}
        for row in board
        if row["inverted"]
    ]
    flips = [
        {"key": row["key"], "label": row["label"], "coarse": row["verdict"], "fine": row["verdict_fine"]}
        for row in rows
        if row["flip"]
    ]
    # 替代机制的可达性：有替代边 ≠ 机制能起作用（只传收益，承接方必须在真值里）
    sub_rows = [row for row in rows if row["sub_total"]]
    sub_dead = [row["key"] for row in sub_rows if row["sub_reach"] == 0]
    sub_alive = [row["key"] for row in sub_rows if row["sub_reach"] > 0]
    # 「分不出模型」与「答错了」是两件事。一个案例可以毫无区分力（所有模型同答案）
    # 而那个答案恰好是对的——红海就是这样：损害极差 2.7pp 判 flat，但参考模型
    # 的 overlap@3 是 0.67，前二命中真值（EGY、DEU）。把它单独拎出来，
    # 否则读者会从「无信息」直接读成「模型在这案例上什么都没做对」。
    flat_hit = [row["key"] for row in rows if row["verdict"] == "flat" and row["truth_overlap"] >= PASS]
    return {
        "cases": len(rows),
        "effective": sorted(effective),
        "effective_fine": sorted(effective_fine),
        # 真正能投票的案例：有区分力 **且** 排序口径可比
        "votable": votable,
        # 有区分力却因口径冲突被剔除的案例（1979 一个负票的来源）
        "excluded_cases": excluded,
        "caliber_undeclared": sorted(row["key"] for row in rows if row["caliber_state"] == "undeclared"),
        "board": board,
        "lead": lead,
        "lead_is_tied": len(lead) > 1,
        "closest": closest,
        "closest_group": [
            {
                "label_a": label_of_key(report, duel["a"]),
                "label_b": label_of_key(report, duel["b"]),
                "wins": duel["wins"],
                "losses": duel["losses"],
                "ties": duel["ties"],
                "p": duel["p"],
            }
            for duel in closest_group
        ],
        # 已跨过显著性门槛的配对（方向明确的那一半）。榜单之外唯一能直接引用的事实。
        "proven": [
            {
                "a": duel["a"],
                "b": duel["b"],
                "label_a": label_of_key(report, duel["a"]),
                "label_b": label_of_key(report, duel["b"]),
                "wins": duel["wins"],
                "losses": duel["losses"],
                "ties": duel["ties"],
                "p": duel["p"],
            }
            for duel in sorted(proven, key=lambda item: item["p"])
        ],
        "inverted": inverted,
        "min_cases": min_cases_for_significance(),
        "max_decided": max(
            (
                duel["decided"]
                for row in board
                for duel in (row["duel_vs_prev"], row["duel_vs_baseline"])
                if duel
            ),
            default=0,
        ),
        "flips": flips,
        "sub_dead": sorted(sub_dead),
        "sub_alive": sorted(sub_alive),
        "sub_cases": len(sub_rows),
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

DUEL_TEXT = {
    "separated": "显著分开",
    "directional": "同向但未达显著",
    "indistinguishable": "不可区分",
    "no_signal": "无可表态案例",
}


def format_markdown(report) -> str:
    rows = case_power(report)
    summary = summarise(report)
    counts = summary["counts"]
    closest = summary["closest"]
    if closest and closest["needed"] is not None:
        a_txt = label_of_key(report, closest["a"])
        b_txt = label_of_key(report, closest["b"])
        after_wins = closest["wins"] + closest["needed"]
        group = summary["closest_group"]
        head = (
            f"当前最接近显著的有 {len(group)} 对（p 都是 {closest['p']:.3f}），"
            f"其中一对是「{a_txt} vs {b_txt}」："
            if len(group) > 1
            else f"当前最接近显著的一对是「{a_txt} vs {b_txt}」："
        )
        gate = (
            head
            + f"{closest['wins']} 胜 {closest['losses']} 负 {closest['ties']} 平。"
            f"要在 α=0.05 上站住，还得补 "
            f"**{closest['needed']} 个同向案例且不能再输**"
            f"（{after_wins} 胜 {closest['losses']} 负 → "
            f"p={sign_test_p(after_wins, closest['losses']):.3f}）。"
            f"这个数字只在**有区分力的案例**上算——无效案例给出的胜负是舍入噪声，"
            f"把它们放进分母只会让「还要补几个」系统性偏小。"
        )
        if len(group) > 1:
            gate += (
                "注意这几对是**同一个分母**：补一个案例会同时抬升它们，"
                "所以「补 1 个」不是「补 1 个 × 4」，而是一次补卡解决四条比较。"
            )
        if summary["proven"]:
            gate += (
                f"（已跨过门槛的 {len(summary['proven'])} 对不参与这个计算——"
                "对它们说「还得补 0 个」既是废话，又会盖住真正卡在 5 胜 0 负的那几对。）"
            )
    elif summary["proven"]:
        gate = (
            "**所有正向配对都已跨过门槛**，不再有「差一个案例」的情形；"
            "下一步的提升不靠补同口径的案例，而靠换指标（`overlap@3` 只有四档，"
            "四档顶到天花板后加案例只是重复采样）。"
        )
    else:
        gate = "当前没有任何配对呈现正向差，谈不上补案例。"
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
        "| 案例 | 模型数 | overlap 极差 | ρ 极差 | 共识度 | 共识得分 | 方向命中 | 损害极差 | 有效节点 | 排序口径 | 判读 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        rho = "—" if row["spread_rho"] is None else f"{row['spread_rho']:.2f}"
        label = VERDICT_TEXT[row["verdict"]]
        if row["flip"]:
            label += f" → 细口径：{VERDICT_TEXT[row['verdict_fine']]}"
        caliber_txt = {
            "excluded": "**不可比**",
            "declared": "已声明（非模型量）",
            "undeclared": "未声明",
        }[row["caliber_state"]]
        lines.append(
            f"| {row['label']} | {row['models']} | {row['spread']:.2f} | {rho} | {row['consensus']:.0%} | "
            f"{row['modal_overlap']:.2f} | {row['truth_overlap']:.2f} | {row['gap']:.1f}pp | "
            f"{row['active']} | {caliber_txt} | {label} |"
        )
    lines.append("")
    if summary["excluded_cases"]:
        lines.append(
            "**「排序口径」这一列不是装饰。** "
            + "、".join(f"`{key}`" for key in summary["excluded_cases"])
            + " 的卡片自己写着：真值按 CPI + 衰退与失业排，模型算的是贸易条件损失，"
            "**「日本在两套口径里一头一尾」**。所以模型在这个案例上必输——"
            "那一票负是口径的产物，不含模型质量信息。这些案例**有区分力但不投票**："
            "已被从配对检验的分母里剔除。"
        )
        lines.append("")
    if summary["caliber_undeclared"]:
        lines.append(
            "另有 "
            f"{len(summary['caliber_undeclared'])} 个案例没写 `ranking_caliber`（"
            + "、".join(f"`{key}`" for key in summary["caliber_undeclared"])
            + "）。**「没声明」不等于「可比」**，只等于「暂时无从判断」——"
            "它们仍参与投票，但读者要知道这一层的未知量。"
        )
        lines.append("")
    if summary["sub_cases"]:
        dead = summary["sub_dead"]
        alive = summary["sub_alive"]
        lines.append(
            f"**替代边可达性**（上表「无区分」的结构前因，不是模型问题）："
            f"{summary['sub_cases']} 个案例带替代边，其中 {len(dead)} 个的承接方**全部落在真值集合之外**——"
            f"这些案例里替代机制对受害者排序**恒等于零影响**。"
        )
        lines.append("")
        lines.append(
            "原因是模型对替代边的语义：`settle_benefits` 只给**承接方**发收益，"
            "而 `step_node` 与 `expectation` 两条传导路径都以 `if polarity < 0: continue`"
            "（注释原文「替代边只传收益，不传损害」）跳过它。所以"
            "**「我有替代货源 ⇒ 我受损更轻」这条现实机制，在模型里并不存在**。"
            "要让一个案例能分出模型高下，替代边的承接方必须落在真值集合里——"
            "只有「某个受害者因为承接了别人的订单而被往后推」，排序才会动。"
        )
        lines.append("")
        if alive:
            lines.append(
                "当前唯一满足这一条的案例是 "
                + "、".join(f"`{key}`" for key in alive)
                + "。其余带替代边的案例（"
                + "、".join(f"`{key}`" for key in dead)
                + "）的替代边都通向真值之外，属于**结构性死路**：换任何传导机制都不会改排序。"
            )
        else:
            lines.append(
                "**当前没有任何案例满足这一条**——这意味着所有带替代边的案例都是结构性死路，"
                "补案例时应优先补「承接方在受害者集合内」的形态。"
            )
        lines.append("")
        lines.append(
            "> **补案例的选例标准（事前定，不许事后挑）**：候选图必须至少有 2 条替代边，"
            "且其承接方落在真值受害者集合内、名次分散（有的靠前有的靠后）。"
            "只有这种形状，`economic`（走替代收益）与 `threshold`（走阈值级联）才会给出不同前三。"
        )
        lines.append("")
    lines.append(
        f"**{summary['cases']} 个案例里，有区分力的只有 {len(summary['effective'])} 个**"
        f"（有区分 {counts.get('discriminating', 0)}、全体都对 {counts.get('ceiling', 0)}、"
        f"无区分 {counts.get('consensus', 0)}、同分且不过线 {counts.get('blocked', 0)}、"
        f"无信息 {counts.get('flat', 0)}）；**其中排序口径可比的只有 {len(summary['votable'])} 个**。"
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
    lines.append("只看**能投票**的案例（有区分力 **且** 排序口径可比），均值变成：")
    lines.append("")
    lines.append("| 档位 | 传导模型 | 全案例均值 | 仅可投票案例 | 案例数（全 → 投票） | 仅有效（含不可比） |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for row in summary["board"]:
        full = "—" if row["full"] is None else f"{row['full']:.2f}"
        trimmed = "—" if row["trimmed"] is None else f"{row['trimmed']:.2f}"
        eff = "—" if row["trimmed_effective"] is None else f"{row['trimmed_effective']:.2f}"
        lines.append(
            f"| {row['tier'] + 1} | {row['label']} | {full} | {trimmed} | "
            f"{row['n_full']} → {row['n_trimmed']} | {eff} |"
        )
    lines.append("")
    lines.append("**档位相同 = 不许说谁更好。** 这一列不是排版，是判据：见下节。")
    lines.append("")

    # ---- 配对比较：把「均值排名」换成「逐案例胜负 + 符号检验」 ----
    lines.append("### 12.1 均值排名站不住：多数案例是并列")
    lines.append("")
    lines.append(
        "`overlap@3` 只有四档取值（0 / 0.33 / 0.67 / 1），一个案例翻一档就值 0.033 的均值差。"
        "而「榜首」与「次席」的均值差常常小于这个数——也就是说它可能只是**一两个案例的离散跳档**，"
        "不是稳定优势。所以要比**逐案例配对胜负**，而不是比均值。"
    )
    lines.append("")
    lines.append("")
    lines.append(
        f"**下列配对只统计 {len(summary['votable'])} 个能投票的案例**"
        f"（有区分力 **且** 卡片没有自认排序口径冲突）。两层过滤都必要："
        "无效案例投票时，胜负由舍入噪声决定（「所有模型同答案」或「损害极差 4.1pp」），"
        "那不是模型赢了，是噪声抽到了这一边；口径不可比的案例投票时，"
        "模型必输（真值用的是另一把尺子），那一票负同样不含模型质量信息。全案例口径只作对照。"
    )
    lines.append("")
    if len(summary["votable"]) < summary["min_cases"]:
        lines.append(
            f"> **当前 {len(summary['votable'])} 个可投票案例 < 门槛 {summary['min_cases']} 个** ⇒ "
            f"按符号检验 p = 2^(1−n)，**任何配对在数学上都不可能达到显著**，"
            f"无论赢多少次。这不是「再补一点点」，而是分母本身不够——"
            f"要说出「哪个机制更好」，必须先把可投票案例补到 {summary['min_cases']} 个以上。"
        )
        lines.append("")
    lines.append("**全部两两配对（按 p 升序，只数能投票的案例）**")
    lines.append("")
    lines.append("| 配对 | 胜 | 负 | 平 | 表态数 | 双边 p | 判定 | 全案例 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    label_of = {row["model_key"]: row["label"] for row in summary["board"]}
    board_keys = [row["model_key"] for row in summary["board"]]
    pairs = []
    for position, left in enumerate(board_keys):
        for right in board_keys[position + 1 :]:
            duel = paired_duel(report, left, right, summary["votable"])
            duel["all"] = paired_duel(report, left, right)
            pairs.append(duel)
    # p 相同的按表态数降序：表态多的那个更能说明问题
    pairs.sort(key=lambda item: (item["p"], -item["decided"]))
    for duel in pairs:
        all_duel = duel["all"]
        lines.append(
            f"| {label_of.get(duel['a'], duel['a'])} vs {label_of.get(duel['b'], duel['b'])} "
            f"| {duel['wins']} | {duel['losses']} | {duel['ties']} | {duel['decided']} "
            f"| {duel['p']:.3f} | {DUEL_TEXT[duel['verdict']]} "
            f"| {all_duel['wins']}-{all_duel['losses']}-{all_duel['ties']} |"
        )
    lines.append("")
    lines.append(
        "**为什么不给「上一位 vs 下一位」的链式表**：链式表只能看出相邻关系，"
        "而结论往往来自**不相邻**的一对（实测：两个模型显著赢过朴素基线，"
        "而链上紧邻基线的却是 SIR，两个模型跟基线根本不挨着）。"
        "只报链，读者会以为「基线没被赢过」。"
    )
    lines.append("")
    lines.append("**与朴素基线的对照**（唯一有先验意义的比较——一个传导机制若赢不过不建模的固定级联，它的额外复杂度就没有兑现）：")
    lines.append("")
    lines.append("| 传导模型 vs 朴素基线 | 胜 | 负 | 平 | 表态数 | 双边 p | 判定 | 全案例 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in summary["board"]:
        duel = row["duel_vs_baseline"]
        if not duel:
            continue
        all_duel = row.get("duel_vs_baseline_all")
        all_txt = f"{all_duel['wins']}-{all_duel['losses']}-{all_duel['ties']}" if all_duel else "—"
        lines.append(
            f"| {row['label']} | {duel['wins']} | {duel['losses']} | {duel['ties']} "
            f"| {duel['decided']} | {duel['p']:.3f} | {DUEL_TEXT[duel['verdict']]} | {all_txt} |"
        )
    lines.append("")
    lines.append(
        "**三条读法，缺一条就会把这张表读反：**\n"
        "\n"
        "1. **平局不进分母。** 两模型给出同一答案时，这个案例对「谁更好」没有表态；"
        "算成 0.5 票等于把「没测到」当成「打平」，会让 p 虚低。所以上表的「表态数」"
        "远小于案例总数——那才是真正在投票的案例数。\n"
        "   **同理，没有区分力的案例不进分母**（更隐蔽的一类「没测到」）："
        "所有模型给同一组答案时，它俩的胜负由舍入噪声决定；两个模型都答错而分差 1pp 时，"
        "「谁赢」也是噪声。这类案例放进分母，等于让噪声投票。\n"
        f"2. **数学门槛**：符号检验在 n 次全胜时 p = 2^(1−n)（n=5 → 0.0625、n=6 → 0.0313），"
        f"所以**少于 {summary['min_cases']} 个表态案例，无论赢多少次都不可能显著**。" + gate + "\n"
        f"3. **未做多重比较校正。** {len(board_keys)} 个模型两两比是 "
        f"{len(board_keys) * (len(board_keys) - 1) // 2} 次检验，按 α=0.05 有约 "
        f"{(1 - 0.95 ** (len(board_keys) * (len(board_keys) - 1) // 2)):.0%} 概率"
        "至少撞出一次假阳性。所以这个 p 只能用来**否决**「A 优于 B」，不能用来**确立**它。"
        "要确立，得先固定比较对象（只跟基线比），而不是从榜上挑一对好看的。"
    )
    lines.append("")
    proven = summary["proven"]
    if proven:
        lines.append(
            f"**当前能证实的显著关系只有 {len(proven)} 条**："
            + "；".join(
                f"「{item['label_a']}」胜过「{item['label_b']}」"
                f"（{item['wins']} 胜 {item['losses']} 负 {item['ties']} 平，p={item['p']:.3f}）"
                for item in proven
            )
            + "。**除此之外，任何「某个模型更好」的说法都不成立**——包括榜首那个更高均值的模型，"
            "它与次席的配对比较没有跨过门槛。"
        )
        lines.append("")
    lines.append(
        "**档位怎么读（这一列最容易读反）**：档位是**下界**，不是等级。"
        "档位 0 = 没有任何模型显著赢过它；档位 k = 至少有一个模型显著赢过它，"
        "且那个模型自己不低于 k−1。所以**「跨档」只说明有人赢了它，不说明它比低一档的差**："
    )
    lines.append("")
    deeper = [row for row in summary["board"] if row["tier"] > 0]
    if deeper:
        for row in deeper:
            lines.append(
                f"- {row['label']}（档位 {row['tier'] + 1}）被 "
                + "、".join(row["beaten_by"])
                + " 显著压下；但它与**没有赢过它的模型**之间一律不可区分，"
                "所以不能拿档位反推「它比谁差」。"
            )
    else:
        lines.append("- 当前没有任何模型被显著压下，全部在同一档。")
    lines.append("")
    if summary["lead_is_tied"]:
        lead_trimmed = [row["trimmed"] for row in summary["lead"] if row["trimmed"] is not None]
        span = (
            f"（本例 {max(lead_trimmed):.2f} 到 {min(lead_trimmed):.2f}）"
            if len(lead_trimmed) >= 2
            else ""
        )
        lines.append(
            f"**当前结论：第一档有 {len(summary['lead'])} 个模型并列"
            f"（{'、'.join(row['label'] for row in summary['lead'])}）。** "
            "按上面的判据，它们之间**不存在可辩护的优劣**——"
            f"榜上的均值差{span}不构成结论，它是四档离散跳档的算术后果。"
        )
    else:
        lines.append(
            f"**当前结论：第一档只有 {summary['lead'][0]['label']}。** "
            "它与次席的配对比较达到了显著性，可以据此说它更好——"
            "但要连着上一条的「未做多重比较校正」一起读。"
        )
    lines.append("")
    if summary["inverted"]:
        lines.append(
            "**⚠ 均值名次与配对胜负相反**："
            + "、".join(f"「{item['label']}」" for item in summary["inverted"])
            + " 的均值更高，但逐案例配对是输的。这是辛普森式反转——均值被少数大差距案例拉高。"
            "遇到这种行，**必须按配对结果读，不能按均值名次读**。"
        )
        lines.append("")
    lines.append(
        "**怎么用这张表**：不要因为有效案例少就丢掉整个回测——「全体都对」的案例说明"
        "卡片本身刻画得对，那是有价值的证据。但它证明的是**卡片**，不是模型。"
        "反过来说，「全体都对」也可能是卡片太容易：如果受损排序直接由权重和边的关系类型决定，"
        "五个模型都会得到同一个答案，那这条案例测的是「拓扑读得对不对」。"
        "所以要说「哪个传导机制更好」，只能看**配对胜负是否显著**；要说「这个系统对不对」，"
        "看全案例均值。两个问题不能用同一个数字回答。"
    )
    lines.append("")
    return "\n".join(lines)
