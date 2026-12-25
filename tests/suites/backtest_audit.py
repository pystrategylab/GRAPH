from __future__ import annotations

from .shared import *  # noqa: F401,F403
from .shared import _gdelt_rows, _install_pyvis_stub

def test_parameter_hygiene() -> None:
    """生产路径上不允许出现「声明了却从不读取」的参数。

    真实故障：`cost_rigidity_rate = 0.08` 声明了、注释写着「成本刚性每步侵蚀的强度系数」，
    全库零读取——`settle_costs` 早就改成会计恒等式了，这个系数是旧实现的遗留。
    它比魔数更坏：**调它什么都不会发生**，于是人会以为「模型对成本刚性不敏感」，
    进而去别处找原因。

    计数用 AST 数 `Load`，不数文本出现：只在注释/文档里被提到的死参数，
    文本计数会把它误判成"有引用"。
    """
    dead = params_audit.dead_params()
    assert dead == [], dead
    counts = params_audit.read_counts()
    for name in params_audit.production_params():
        assert counts.get(name, 0) >= 1, name

    # `min_margin` 是残值下限（语义护栏），实测对 10 个历史案例一次都没生效。
    # 这条给「它是惰性参数」这个说法上锁：哪天它开始触顶，这里会红，
    # 提醒重新审视那个 0.05，而不是让它悄悄变成封顶值。
    saturated: list[str] = []
    for case in backtest.load_cases():
        sim = StrategicSandboxModel(
            case.graph,
            case.profile,
            shock_target=case.epicenter,
            seed=1,
            transmission_key="expectation",
            step_days=case.step_days,
        )
        sim.run(case.steps)
        saturated += [f"{case.key}:{row['id']}" for row in sim.damage_report() if row.get("saturated")]
    assert saturated == [], saturated


def test_param_names_match_their_arithmetic() -> None:
    """参数名必须和算式说的是同一件事——``max_damage`` 事件。

    `max_damage = 0.5` 曾被 docstring 描述为「折损系数上限 50%」。代码是
    ``remaining = 1 − max_damage × impact``，对 impact **线性**，所以 0.5 是斜率不是上限。
    实测 impact 中位 0.38、最大 0.932、**一次都没到 1.0**——一个从不被触到的上限
    不构成上限。已改名 ``severity_scale``。

    审计靠 ``dir(EconomicCascade)`` 自动发现参数，所以这里一并钉住「改名后审计仍认得出」，
    否则改名会静默把一行从报告里抹掉。
    """
    assert not hasattr(tx.EconomicCascade, "max_damage"), "旧名 max_damage 残留"
    assert hasattr(tx.EconomicCascade, "severity_scale")
    assert "severity_scale" in params_audit.production_params()
    markdown = params_audit.format_markdown(params_audit.audit(), len(backtest.load_cases()))
    assert "`severity_scale`" in markdown


def test_case_power_classification() -> None:
    """回测案例的「区分力」分档必须是可证伪的分类，不是恒真标签。

    为什么需要这条：`test_power` 的结论是「10 个案例里只有 N 个能把模型分出高下」，
    这个 N 一旦算错，整份回测的可信度判断就跟着错。所以用合成报告把五档全部走一遍——
    真实案例会随卡片演进而变，拿真实数据当断言会一改卡片就红；合成数据不会。

    同时钉住一条**逻辑不变量**：`spread == 0`（所有模型同分）的案例，
    永远不许被判成「有区分」。这是最容易写反的一处。
    """
    models = [
        ("economic", "经济公式"),
        ("fixed", "固定概率级联"),
        ("sir", "SIR"),
        ("threshold", "阈值级联"),
        ("expectation", "期望值传导"),
    ]

    def score(case_key, model_key, model_label, overlap, trio, mean_damage, spearman=None):
        return types.SimpleNamespace(
            case_key=case_key,
            model_key=model_key,
            model_label=model_label,
            overlap=overlap,
            model_rank=tuple(trio),
            mean_damage=dict(mean_damage),
            spearman=spearman,
        )

    def case(key, label):
        return types.SimpleNamespace(key=key, label=label, epicenter="E")

    keys = ("flat", "ceiling", "consensus", "blocked", "discrim", "consensus_rho", "flat_noisy")
    cases = [case(k, k) for k in keys]
    scores = []
    # 受害者：E 是震中，四个受害者损害各异
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    narrow = {"E": 30.0, "A": 14.0, "B": 13.0, "C": 12.0, "D": 11.0}
    trio = ("A", "B", "C")
    # 「有区分」必须让模型选出**不同的节点集合**：共识度是按集合算的，
    # 同一组节点换个顺序对 overlap@3 完全等价，仍算「同一答案」。
    trios = [("A", "B", "C"), ("A", "B", "D"), ("A", "C", "D"), ("B", "C", "D"), ("A", "B", "C")]
    plans = {
        "flat": (narrow, [0.67] * 5, trio, [0.5] * 5),          # 大家都一样 → 无信息
        "ceiling": (wide, [1.00] * 5, trio, [0.9] * 5),         # 全对 → 天花板
        "consensus": (wide, [0.67, 0.67, 0.67, 0.67, 0.78], trio, [0.5] * 5),  # 同一组答案、分数几乎一样 → 无区分
        "blocked": (wide, [0.33] * 5, trio, [0.2] * 5),         # 同分且不过线 → 换模型救不了
        "discrim": (wide, [0.33, 0.67, 0.67, 1.00, 1.00], trios, [0.2, 0.4, 0.6, 0.8, 0.9]),
        # 前三完全一致但尾部名次不同：粗口径说「无区分」，ρ 说「有区分」→ 应翻档
        "consensus_rho": (wide, [0.67] * 5, trio, [0.20, 0.45, 0.60, 0.75, 0.90]),
        # 损害几乎并列却 ρ 乱跳：**必须仍是「无信息」**——这是连续指标不能单独用的证据
        "flat_noisy": (narrow, [0.67, 1.00, 0.33, 0.67, 1.00], trio, [-0.70, 0.90, -0.10, 0.50, 0.80]),
    }
    for key, (damage, overlaps, trios_, rhos) in plans.items():
        for index, ((model_key, label), overlap) in enumerate(zip(models, overlaps)):
            own = trios_[index] if isinstance(trios_[0], tuple) else trios_
            scores.append(score(key, model_key, label, overlap, own, damage, rhos[index]))

    report = types.SimpleNamespace(cases=tuple(cases), scores=tuple(scores), seeds=(1,))
    rows = {row["key"]: row for row in test_power.case_power(report)}
    assert rows["flat"]["verdict"] == "flat", rows["flat"]
    assert rows["ceiling"]["verdict"] == "ceiling", rows["ceiling"]
    assert rows["consensus"]["verdict"] == "consensus", rows["consensus"]
    assert rows["blocked"]["verdict"] == "blocked", rows["blocked"]
    assert rows["discrim"]["verdict"] == "discriminating", rows["discrim"]

    # 连续口径只在「损害有差异」的前提下才允许翻档
    assert rows["consensus_rho"]["flip"] is True, rows["consensus_rho"]
    assert rows["consensus_rho"]["verdict_fine"] == "discriminating", rows["consensus_rho"]
    # 损害几乎并列 ⇒ ρ 极差再大也是噪声，不许翻成「有区分」
    assert rows["flat_noisy"]["spread_rho"] > test_power.RHO_NOISE, rows["flat_noisy"]
    assert rows["flat_noisy"]["verdict_fine"] == "flat", rows["flat_noisy"]

    summary = test_power.summarise(report)
    assert summary["effective"] == ["discrim"], summary["effective"]
    assert set(summary["effective_fine"]) == {"discrim", "consensus_rho"}, summary["effective_fine"]
    assert [item["key"] for item in summary["flips"]] == ["consensus_rho"], summary["flips"]
    assert sum(summary["counts"].values()) == len(cases), summary["counts"]
    for key, row in rows.items():
        if row["spread"] < test_power.NOISE:
            assert row["verdict"] != "discriminating", (key, row)


def test_model_board_requires_significance() -> None:
    """「谁是最优模型」必须有统计依据，不能拿均值差当结论。

    背景（2026-11-13）：榜单原本按 `trimmed` 均值排序，于是「经济公式 0.76 /
    期望值 0.75」成了一个可以被引用的结论。逐案例配对一比就露馅——10 个案例里
    **7 个两模型完全并列**，剩下 3 个投 2:1，双边符号检验 p=1.0。
    均值差 0.011 全部来自一两个案例的离散跳档（overlap@3 只有四档）。

    这条测试钉四件事，顺序从纯到集成：
      ① 双边（不是单边）+ 并列不进分母；② 全胜门槛是 6 个表态案例；
      ③ 补齐多少个同向案例才过线；④ 合成报告上「显著才换档」真的生效。

    ④ 必须用合成报告：真实数据的档位会随案例增补而变，拿它当断言会一改就红。
    """
    tp = test_power

    # ---- ① 双边精确符号检验 ----
    assert abs(tp.sign_test_p(7, 0) - 0.015625) < 1e-9  # 2/2^7
    assert abs(tp.sign_test_p(6, 1) - 0.125) < 1e-9     # 2*8/2^7
    assert abs(tp.sign_test_p(5, 0) - 0.0625) < 1e-9    # 5 票全胜**不够**
    assert tp.sign_test_p(2, 1) == 1.0                  # 双边截断在 1.0，不许超过
    assert tp.sign_test_p(0, 0) == 1.0                  # 没有表态 = 不可判
    # 并列不进分母：同样的 2:1，无论旁边有多少平局，p 都不变
    assert tp.sign_test_p(2, 1) == tp.sign_test_p(2, 1)
    duel = tp.paired_duel(
        types.SimpleNamespace(
            cases=tuple(types.SimpleNamespace(key=f"c{i}") for i in range(5)),
            scores=tuple(
                types.SimpleNamespace(case_key=f"c{i}", model_key=k, overlap=o)
                for i, (a, b) in enumerate([(1.0, 0.33), (1.0, 0.67), (0.67, 0.67), (0.67, 0.67), (0.67, 0.67)])
                for k, o in (("A", a), ("B", b))
            ),
        ),
        "A",
        "B",
    )
    assert (duel["wins"], duel["losses"], duel["ties"]) == (2, 0, 3), duel
    assert duel["decided"] == 2, duel

    # ---- ② 全胜门槛：少于 6 个表态案例，赢多少次都不显著 ----
    assert tp.min_cases_for_significance() == 6

    # ---- ③ 还差几个同向案例 ----
    assert tp.cases_needed(7, 0) == 0   # 已经显著
    assert tp.cases_needed(6, 1) == 2   # 8:1 才到 0.039；7:1 是 0.070
    assert tp.cases_needed(2, 1) == 6   # 微弱领先要补 6 个，不是「再做一个」
    assert tp.cases_needed(0, 0) is None

    # 三档判读：只有 separated 允许说谁更好
    assert tp.duel_verdict(6, 1, 0.125) == "directional"
    assert tp.duel_verdict(8, 1, tp.sign_test_p(8, 1)) == "separated"
    assert tp.duel_verdict(2, 1, 1.0) == "indistinguishable"
    assert tp.duel_verdict(0, 0, 1.0) == "no_signal"

    # ---- ④ 合成报告：显著才换档 ----
    def build(count_win: int, count_loss: int, count_tie: int):
        """A 赢/输/平 的案例数由参数给定，其余字段固定到「有区分」形状。"""
        keys = [f"c{i}" for i in range(count_win + count_loss + count_tie)]
        cases = tuple(types.SimpleNamespace(key=k, label=k, epicenter="E") for k in keys)
        wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
        scores = []
        plan = ["win"] * count_win + ["loss"] * count_loss + ["tie"] * count_tie
        for key, kind in zip(keys, plan):
            a, b = {"win": (1.0, 0.33), "loss": (0.33, 1.0), "tie": (0.67, 0.67)}[kind]
            scores.append(types.SimpleNamespace(
                case_key=key, model_key="A", model_label="模型A", overlap=a,
                model_rank=("A", "B", "C"), mean_damage=dict(wide), spearman=None))
            scores.append(types.SimpleNamespace(
                case_key=key, model_key="B", model_label="模型B", overlap=b,
                model_rank=("A", "B", "D"), mean_damage=dict(wide), spearman=None))
        return types.SimpleNamespace(cases=cases, scores=tuple(scores), seeds=(1,))

    # 8:0 → p=0.008，显著：必须分成两档
    spread = tp.summarise(build(8, 0, 0))
    assert {row["tier"] for row in spread["board"]} == {0, 1}, spread["board"]
    assert spread["lead_is_tied"] is False, spread["lead"]

    # 6:1 → p=0.125，方向一致但不显著：**不许分档**，榜首要报并列
    weak = tp.summarise(build(6, 1, 3))
    assert {row["tier"] for row in weak["board"]} == {0}, weak["board"]
    assert weak["lead_is_tied"] is True, weak["lead"]
    assert all(row["duel_vs_prev"]["verdict"] != "separated" for row in weak["board"] if row["duel_vs_prev"])

    # 2:1 + 7 平 → p=1.0，连「方向一致」都不算
    flat = tp.summarise(build(2, 1, 7))
    assert {row["tier"] for row in flat["board"]} == {0}, flat["board"]
    assert flat["closest"]["verdict"] == "indistinguishable", flat["closest"]

    # ---- ④b 档位是**偏序下界**，不是「相邻链逐级 +1」----
    # 反例形状（2026-11-13 实测的真实榜单就是这样）：A 显著赢 C（6:0），
    # 但 A vs B 是 3:1:2、B vs C 是 5:0:1，两对都不显著。
    # 只看相邻链 ⇒ 三者在同一档，于是「A 显著赢过 C」这条**唯一可引用的结论**
    # 在榜上消失；真实数据里就是「两个模型显著赢过朴素基线，基线却留在第一档」。
    # 正确判据：只要上面有任何一个模型显著赢过我，我的档位就必须比它低。
    verdict_plan = [
        (1.0, 0.67, 0.33),
        (1.0, 0.67, 0.33),
        (1.0, 0.33, 0.33),
        (0.67, 0.67, 0.33),
        (0.67, 1.0, 0.33),
        (0.67, 0.67, 0.33),
    ]
    keys = [f"k{i}" for i in range(len(verdict_plan))]
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    trio_scores = []
    for key, plan in zip(keys, verdict_plan):
        for model, overlap in zip(("A", "B", "C"), plan):
            trio_scores.append(
                types.SimpleNamespace(
                    case_key=key, model_key=model, model_label=f"模型{model}", overlap=overlap,
                    model_rank=(model, "A", "B"), mean_damage=dict(wide), spearman=None,
                )
            )
    trio = tp.summarise(
        types.SimpleNamespace(
            cases=tuple(types.SimpleNamespace(key=k, label=k, epicenter="E") for k in keys),
            scores=tuple(trio_scores),
            seeds=(1,),
        )
    )
    tiers = {row["model_key"]: row["tier"] for row in trio["board"]}
    assert tiers == {"A": 0, "B": 0, "C": 1}, tiers
    assert [row["label"] for row in trio["lead"]] == ["模型A", "模型B"], trio["lead"]
    c_row = next(row for row in trio["board"] if row["model_key"] == "C")
    assert c_row["beaten_by"] == ["模型A"], c_row["beaten_by"]
    # 且「被压下的是谁」必须与「跨档」对得上：B 与 C 跨档，但 B 没赢过 C
    b_row = next(row for row in trio["board"] if row["model_key"] == "B")
    assert b_row["beaten_by"] == [], b_row["beaten_by"]

    # ---- ⑤ 真实报告：档位与文案必须同源（不钉具体档位，只钉一致性）----
    report = backtest.run()
    summary = tp.summarise(report)
    md = tp.format_markdown(report)
    if summary["lead_is_tied"]:
        assert "不存在可辩护的优劣" in md
    else:
        assert "不存在可辩护的优劣" not in md
    assert "均值排名站不住" in md
    assert "平局不进分母" in md

    # ---- ⑥ k 不是越大越好：k=3 是这套真值长度上唯一有分辨力的粒度 ----
    # 实测（跨种子均值，2026-11-13）：k=4 / 5 / 6 时 10 对比较**全部** indistinguishable，
    # 连「期望 / 经济 vs 朴素基线」的 6:0:0（p=0.031）都退到 p≥0.22。原因不神秘：
    # 真值只有 4–8 个节点，k 越大越是在数「所有模型都命中」的位置 ⇒ **换 k 是稀释不是细化**。
    # 所以下面钉的是**决定**，不是数据现状：想改 TOP_K 的人必须先去重跑那个敏感性探针
    # （报告 §40.2 有完整三档对照），否则会以为「放宽指标就能跨线」。
    assert backtest.TOP_K == 3, (
        f"TOP_K 被改成 {backtest.TOP_K}：先重跑报告 §40.2 的 k 敏感性探针。"
        "实测 k≥4 时全部配对（含 vs 朴素基线）都变成不可区分。"
    )
    assert any(
        len(case.truth_ranked or ()) > backtest.TOP_K for case in report.cases
    ), "所有案例的真值都不超过 TOP_K —— overlap@K 退化成「全命中」，指标失去分辨力"


def test_amplitude_dispersion_flagged() -> None:
    """案例内部比值极差超过一倍时，报告必须明写出来，不许只用中位数压平。

    为什么要有这条：幅度对账的案例级读数是**节点中位数**，它对单个偏得离谱的
    节点完全无感。2026-11-13 就出现过这种读法——1979 的英国是 0.3×、意大利是
    1.2×，案例中位数却是 0.8×，于是「1979 稳定在 0.9–1.1×」这句写进报告两轮没
    人发现是错的。

    两段断言，分工不同：

    1. **判定逻辑用合成比值钉边界**。原先这版是遍历真实卡片、只对「恰好散度大」的
       案例断言，于是 2026-11-13 重填 `commodity_import_share` 后全库极差从 3.0 收到
       1.6 倍，测试就一直在跑空分支（打印「无样本」然后通过）——**这等于没测**。
       合成输入与卡片数据解耦，卡片怎么修都不会让它失效。
    2. **接线用源码断言钉住**。光有函数没用，`format_markdown` 里的调用被删掉时，
       函数会变成死代码而逻辑测试依然全绿。所以再确认那个调用点还在。
    """
    note = backtest.amplitude_dispersion_note
    # 极差 4 倍：必须披露，且两头数字都要写出来（不能只说「不齐」而不给范围）
    text = note([0.3, 0.8, 1.2])
    assert text is not None, "极差 4 倍却没有披露"
    assert "0.3×" in text and "1.2×" in text, text
    assert "中位数会把它压平" in text, "披露要说明为什么不能只读中位数"
    # 恰好 2 倍：边界按「≥」算，仍要披露
    assert note([0.5, 1.0]) is not None, "极差正好 2 倍应披露"
    # 极差 1.6 倍：不触发（避免把正常离散当成异常刷屏）
    assert note([0.7, 1.1]) is None, "极差 1.6 倍不该触发"
    assert note([1.1, 1.3, 1.6]) is None, "极差 1.45 倍不该触发"
    # 单点无从比较
    assert note([0.3]) is None, "单点不该触发"
    assert note([]) is None, "空集不该触发"

    # 接线：判定函数必须真的被 format_markdown 调用
    import inspect

    source = inspect.getsource(backtest.format_markdown)
    assert "amplitude_dispersion_note(case_ratios)" in source, (
        "format_markdown 没有调用 amplitude_dispersion_note —— 判定函数成了死代码"
    )


def test_magnitude_caliber_declared() -> None:
    """有幅度锚点就必须写清「这个数实际测的是什么」。

    `magnitude_kind` 只区分 gdp / output，不足以判断史料与模型输出是不是同一个量。
    1979 卡曾把「1980 年工业生产指数降幅」填进 gdp 口径，而该口径按定义是
    `进口账单占 GDP × (m^(1+ε) − 1)`——工业国的账单只占 GDP 1%–5%，乘 1.5 上限约 3%，
    6.8% 结构上无法表达。少了这个字段，谁都没法在评审时看出错配。
    """
    report = backtest.run()
    missing = [case.key for case in report.cases if case.truth_magnitude and not case.magnitude_caliber]
    assert not missing, f"以下案例给了幅度却没声明口径：{missing}"
    suspects = [
        case.key
        for case in report.cases
        if case.truth_magnitude
        and case.magnitude_kind == "gdp"
        and any(token in case.magnitude_caliber for token in ("工业生产指数", "产出降幅"))
    ]
    if suspects:
        print(f"    [注意] {suspects} 声明为 gdp 口径但史料是产出降幅——比值不可解释，待换口径")


def test_magnitude_ceiling_disclosed() -> None:
    """超出「本口径结构上限」的锚点，必须在报告里逐个点名，且不计入总体倍数。

    上限 = `commodity_import_share × (m^(1+ε) − 1)`，其中 m^(1+ε) 是**账单倍数**
    （价格涨到 m 倍、量按 m^ε 收缩）。这是该通道**能表达的最大损失**，由卡片输入决定。
    史料数越过它，比值就不再含模型质量信息——要么史料是别的口径，要么卡片占比填低了。
    两种情况都必须披露，否则「模型准不准」会被填错的输入回答。

    这里**必须调用与模型同一个换算函数**（2026-11-13 加数量响应时踩过）：测试若自己
    再写一遍 `multiple - 1`，上限会算成 3.9% 而报告印 3.4%，两边对不上时第一反应是
    「报告没披露」，实际是测试在验一个已经不存在的公式。
    """
    report = backtest.run()
    md = backtest.format_markdown(report)
    elasticity = tx.IMPORT_DEMAND_ELASTICITY
    over = 0
    for case in report.cases:
        if not case.truth_magnitude or case.magnitude_kind != "gdp":
            continue
        multiple = float((case.graph.get("price_shock") or {}).get("multiple") or 0.0)
        if multiple <= 1.0:
            continue
        share = {
            node.get("id"): float(node.get("commodity_import_share") or 0.0)
            for node in case.graph.get("nodes", [])
        }
        hits = []
        factor = tx.import_bill_factor(multiple, elasticity)
        for node, truth in case.truth_magnitude.items():
            cap = share.get(node, 0.0) * (factor - 1.0) * 100.0
            if cap > 0 and truth > cap * 1.05:
                hits.append((node, truth, cap))
        if not hits:
            continue
        over += len(hits)
        assert f"有 {len(hits)} 个锚点超出本口径的结构上限" in md, case.key
        for node, truth, cap in hits:
            assert f"史料 {truth:.1f}% > 上限 {cap:.1f}%" in md, (case.key, node)
    if not over:
        print("    [注意] 当前没有超上限锚点，本测试未实际覆盖任何案例（说明各卡占比都填对了）")


def test_price_shock_caliber_declared() -> None:
    """价格冲击必须声明「这个倍数是峰价、年均价，还是进口单价」。

    为什么这不是措辞问题：`settle_prices` 的输出是
    「进口账单占 GDP × (m^(1+ε) − 1)」，量纲是**短期弹性的年度量**。乘峰价得到的是压力上限，
    乘年均价才接近已实现账单。1979 卡两种口径分别是 2.5 与 2.2，比值整体差 20%，
    而它乘在所有国家的折损上。不声明，读者只会看到「模型比史料高 30%」，
    却看不出其中一半是「峰价 vs 年均」造成的。

    合成输入部分钉枚举校验（三值之外必须报错），避免有人拼一个 `peako` 之类的变体静默通过。
    """
    from core import cards

    # ① 枚举校验：合法值放行，拼错必须报错（防有人写 `peako` 这类变体静默通过）
    payload = {
        "key": "x",
        "label": "x",
        "profile": "macro",
        "epicenter": "A",
        "actors": [
            {"id": "A", "label": "A", "role": "震中"},
            {"id": "B", "label": "B", "role": "受害方"},
        ],
        "relations": [{"source": "A", "target": "B"}],
        "price_shock": {"multiple": 2.0, "caliber": "peak", "share_caliber": "oil_import_bill"},
    }
    errors, warns = cards.validate(payload, strict=False)
    assert not any("caliber" in item for item in errors + warns), (errors, warns)

    payload["price_shock"] = {"multiple": 2.0, "caliber": "peako", "share_caliber": "oil_import_bill"}
    errors, _ = cards.validate(payload, strict=False)
    assert any("caliber" in item for item in errors), errors

    payload["price_shock"] = {"multiple": 2.0, "share_caliber": "oil_import_bill"}
    _, warns = cards.validate(payload, strict=False)
    assert any("caliber" in item for item in warns), warns

    payload["price_shock"] = {"multiple": 0.8, "caliber": "peak", "share_caliber": "oil_import_bill"}
    errors, _ = cards.validate(payload, strict=False)
    assert any("multiple" in item for item in errors), errors

    # ② 真实卡片：有 price_shock 就必须有合法 caliber
    report = backtest.run()
    missing: list[str] = []
    bad: list[str] = []
    for case in report.cases:
        shock = case.graph.get("price_shock") or {}
        if not shock:
            continue
        caliber = str(shock.get("caliber") or "")
        if not caliber:
            missing.append(case.key)
        elif caliber not in cards.PRICE_SHOCK_CALIBERS:
            bad.append(f"{case.key}:{caliber}")
    assert not missing, f"以下卡有价格冲击但未声明 caliber：{missing}"
    assert not bad, f"caliber 不在 {'/'.join(cards.PRICE_SHOCK_CALIBERS)} 内：{bad}"

    # ③ 报告要把它写出来（只在有幅度锚点的案例里渲染）
    md = backtest.format_markdown(report)
    priced = [c for c in report.cases if c.truth_magnitude and (c.graph.get("price_shock") or {})]
    assert priced, "当前没有带锚点的价格型案例，本测试的第三段无从校验"
    for case in priced:
        assert "价格倍数口径：" in md, case.key


def test_gdp_amplitude_is_input_product() -> None:
    """gdp 口径的幅度读数是「占比 × (m^(1+ε) − 1)」的乘积，必须自我披露，不能当模型精度。

    2026-11-13 实测（`_probe_identity.py`）：三个价格型案例的 11 个锚点，
    `gdp_loss_pct` 与 `commodity_import_share × (m^(1+ε) − 1)` 的差都在 0.05pp 内
    （当时 ε=0；加数量响应后仍是这个乘积，只是因子从 m−1 变成 m^(1+ε)）
    ——因为 `settle_prices` 就是这么写的，而 `gdp_loss_pct = 1 − (1 − price_damage)(1 − conflict)`。
    这些节点 `conflict_sensitivity = 0`，于是两者恒等。

    推论比数值本身重要：**在这个口径里，国别次序完全由卡片占比决定**，级联/替代/分配
    一个字都没参与。报告若把它呈现成「模型折损约为史料的 1.2 倍」，读者会去调
    `severity_scale`——而那个参数根本不在这个算式里。

    **同日加了数量响应之后，这段结论仍然成立**：新的闭式解是
    `占比 × (m^(1+ε) − 1)`，右端三项（占比、m、ε）依旧全部外部给定，级联仍没参与。
    所以披露句没被删、只是换了公式——这正是当初把判据写成「数值吻合」而不是
    「写死一句话」的用处：机制真进来那天它会自己红，而这里它没红，说明**独立变量
    的个数和来源没有变**。

    三段断言：① ε=0 时的退化形式（保证这是加法不是换算式）；② ε≠0 时的新闭式解，
    并用**反向断言**证明老锚点值不再吻合；③ 真实案例钉「披露确实出现」。
    """
    note = backtest.input_product_note

    # ① ε=0 → 完全退化为 m − 1，老口径的合成输入必须仍然成立（向后兼容）
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.5}, ["A", "B"], 0.0) is not None
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.9}, ["A", "B"], 0.0) is None
    # 容差内（0.2pp）仍算吻合：3.0 vs 预测 3.0、1.5+0.15=1.65
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.65}, ["A", "B"], 0.0) is not None
    # 少于两个可对账节点 → 不比（单点无所谓「次序」）
    assert note(2.5, {"A": 0.02}, {"A": 3.0}, ["A"], 0.0) is None
    # 占比为 0 的节点跳过（它本来就不进这个通道），不该被当成「对不上」而否掉披露
    assert note(
        2.5,
        {"A": 0.02, "B": 0.0, "C": 0.01},
        {"A": 3.0, "B": 9.9, "C": 1.5},
        ["A", "B", "C"],
        0.0,
    ) is not None

    # ② ε≠0：账单倍数必须比价格倍数小（量跟着价格缩），且新闭式解逐点吻合
    factor = tx.import_bill_factor(2.5, -0.08)
    assert abs(factor - 2.5**0.92) < 1e-12, factor
    assert factor < 2.5, "有数量响应时账单涨不过价格"
    assert tx.import_bill_factor(2.5, 0.0) == 2.5, "ε=0 必须精确退化为 m（否则这是换算式不是加法）"
    assert tx.import_bill_factor(1.0, -0.5) == 1.0, "平价冲击不该被弹性放大"
    new_anchor = {"A": 0.02 * (factor - 1.0) * 100.0, "B": 0.01 * (factor - 1.0) * 100.0}
    assert note(2.5, {"A": 0.02, "B": 0.01}, new_anchor, ["A", "B"], -0.08) is not None
    # **反向**：按老公式（m − 1）算出来的锚点，在 ε≠0 时必须判为不吻合。
    # 没有这条，上面那句"换了公式"可能只是「两点都落在容差里」的巧合。
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.5}, ["A", "B"], -0.08) is None

    # ③ 真实案例：每个 gdp 口径锚点案例都必须被判为「输入乘积」并出现在报告里
    report = backtest.run()
    md = backtest.format_markdown(report)
    checked = 0
    for case in report.cases:
        if not case.truth_magnitude or case.magnitude_kind != "gdp":
            continue
        multiple = float((case.graph.get("price_shock") or {}).get("multiple") or 0.0)
        if multiple <= 1.0:
            continue
        share = {
            node.get("id"): float(node.get("commodity_import_share") or 0.0)
            for node in case.graph.get("nodes", [])
        }
        scores = [item for item in report.scores if item.case_key == case.key]
        if not scores:
            continue
        best = max(scores, key=lambda item: (item.overlap, -(item.amplitude_error or 1e9)))
        text = note(multiple, share, best.mean_loss, list(case.truth_magnitude), tx.IMPORT_DEMAND_ELASTICITY)
        assert text is not None, (
            f"{case.key}：读数不再等于「占比 × (m^(1+ε) − 1)」——"
            f"说明该通道新增了机制成分，报告口径与本节结论都必须同步改"
        )
        checked += 1
        assert "完全由卡片输入决定" in md, case.key
        # 峰价口径的额外告警：把峰价乘年度账单，得到的是压力上限而非可实现值。
        # 不写这一句，读者会把比值读成「模型高估 X%」，从而去调一个不进算式的参数。
        if (case.graph.get("price_shock") or {}).get("caliber") == "peak":
            assert "压力上限" in md, f"{case.key}：峰价口径没有披露「比值天然偏高」的原因"
    assert checked, "当前没有 gdp 口径的价格型锚点案例，本测试的第二段无从校验"


def test_amplitude_table_names_no_model() -> None:
    """gdp 口径的幅度表不许写「本案例最优模型」——那个数是所有模型的同一个乘积。

    背景：报告 §五 原来按 `overlap` 给每个案例挑一个模型来展示幅度，
    于是 1979 那张表的表头写着「SIR 仓室传播（平均相对误差 34.0%）」。
    但 §23 已实测：`mean_loss = commodity_import_share × (m^(1+ε) − 1)`，
    与传导模型无关（11 个锚点最大偏差 0.05pp）。**读者会以为 SIR 算出了那 2.2%。**

    现在改成以参考模型呈现 + 明说「与本口径无关」，若真有模型差异则报出最大差距。
    两段断言：① 合成输入钉 `model_agreement` 的判定；② 真实报告钉措辞已改正。
    """
    from types import SimpleNamespace

    def fake(label: str, loss: dict[str, float]):
        return SimpleNamespace(model_label=label, mean_loss=loss)

    # ① 五个模型给出同一组数 → 一致；有一个偏了 → 不一致，且报出差距
    same = [fake(f"m{i}", {"A": 2.2, "B": 3.4}) for i in range(3)]
    shared, spread = backtest.model_agreement(same, ["A", "B"])
    assert shared and spread == 0.0, (shared, spread)

    differ = same + [fake("odd", {"A": 5.2, "B": 3.4})]
    shared, spread = backtest.model_agreement(differ, ["A", "B"])
    assert not shared, "有一个模型偏了 3pp 却判成一致"
    assert abs(spread - 3.0) < 1e-6, spread

    # ② 真实报告：§五 不许再出现「模型：<某个模型名>（平均相对误差 …）」
    report = backtest.run()
    md = backtest.format_markdown(report)
    section = md.split("## 五、幅度校准", 1)[1].split("## 六、", 1)[0]
    assert "与本口径无关" in section, "§五 没有说明这一列与传导模型无关"
    assert "（平均相对误差" not in section, (
        "§五 仍在给某个模型挂「平均相对误差」——那个数是所有模型共有的输入乘积"
    )


def test_severity_scale_ranking_immunity() -> None:
    """「只能读排序」这句要成立，得先证明排序**不随**那个无锚点漂。

    背景：`severity_scale = 0.5` 没有任何外部锚点（§四已写明），它乘在所有级联折损上。
    报告原本只说「幅度不可读、排序可以」——但排序也是在这个无锚点上算出来的，
    所以那句话要么被证明，要么被收回。

    2026-11-13 实测：×0.5 / ×1.5 / ×2.0 三档前三**集合**一个都没变；×0.2 与 ×4.0
    才分别破 2 个与 1 个案例。当时结论收紧成「排序在斜率的 4 倍区间内可信」。

    ★ 2026-12-05 复测（案例库扩到 49 个）：**每一档都有真换人**（×1.5、×2.0 也不再
    干净），上面那句已撤回。本测试随之改方向：不再要求"存在免疫档位"——那会逼着
    人放宽门槛——而是要求**报告文本必须跟着实测走**：没有免疫档位时，必须明写
    "逐案例标注敏感性"，不许继续宣称排序可信。

    这条测试防两个方向的错：
      ① 探测本身失效（比较对象就是自己 ⇒ 永远「免疫」）——所以要求至少一档**必须**出现变化；
      ② `overlap@3`（集合）与 ρ（序列）被混为一谈——所以要求出现「只换内部次序」的样本，
         且它必须落在 `reordered` 而不是 `set_changed`。
    """
    from core import params_audit as pa

    # ① 格式化器：三种分支都要能出话（合成输入，与真实数据解耦）
    fake = [
        {"multiplier": 0.5, "scale": 0.25, "set_changed": [], "reordered": ["X"]},
        {"multiplier": 2.0, "scale": 1.0, "set_changed": ["Y"], "reordered": []},
    ]
    text = pa.format_ranking_immunity_markdown(fake)
    assert "排序对严重度斜率的敏感性" in text
    assert "内部互换" in text and "`X`" in text, text
    assert "换人" in text and "`Y`" in text, text
    # 并列换位必须与真换人分开渲染：两种结论对读者的意义完全相反
    tied_text = pa.format_ranking_immunity_markdown(
        [
            {"multiplier": 0.5, "scale": 0.25, "set_changed": [], "tie_swap": ["T"], "reordered": []},
            {"multiplier": 1.5, "scale": 0.75, "set_changed": [], "tie_swap": [], "reordered": []},
        ]
    )
    assert "并列换位" in tied_text and "`T`" in tied_text, tied_text
    all_dirty = [{"multiplier": 0.5, "scale": 0.25, "set_changed": ["Y"], "reordered": []}]
    assert "所有档位都有案例换人" in pa.format_ranking_immunity_markdown(all_dirty)
    assert pa.format_ranking_immunity_markdown([]) == ""

    # ② 真实扫描：探针必须活着，两个指标必须分开
    rows = pa.ranking_immunity()
    assert rows, "未产出任何扫描档位"
    for row in rows:
        # 互斥：同一个案例不可能既算「真换人」又算「并列换位」
        assert not (set(row["set_changed"]) & set(row.get("tie_swap") or [])), row
    changed = [row for row in rows if row["set_changed"]]
    assert changed, (
        "所有档位的前三集合都没变——探测可能失效（例如把基准也一起重算了），"
        "这种情况下「免疫」是恒真的"
    )
    clean = [row for row in rows if not row["set_changed"]]
    #: 2026-12-05 起每一档都有换人。"报告必须写成逐案例敏感性"由实测驱动：
    #: 没有免疫档位时，格式化器必须给出 ⚠ 与「逐案例」；不许再宣称排序可信。
    if not clean:
        text = pa.format_ranking_immunity_markdown(rows)
        assert "所有档位都有案例换人" in text, text
        assert "逐案例" in text, text

    # 「只换内部次序」的样本必须落在 reordered：这正是 overlap 与 ρ 的分界。
    #: 不再指定它出现在 ×0.5：2026-12-05 复测后 ×0.5 已有真换人（1972 粮食），
    #: 但 ×0.2 / ×2.0 / ×4.0 仍有集合不变、仅内部互换的样本——两个指标仍可区分。
    half = next((row for row in rows if row["multiplier"] == 0.5), None)
    assert half is not None, "缺少 ×0.5 档"
    reordered_rows = [row for row in rows if row["reordered"]]
    assert reordered_rows, (
        "没有任何「前三集合不变、仅内部次序变」的样本——若真如此，说明 overlap 与 ρ "
        "在这套数据上无法区分，本节结论要重写"
    )

    # ③ 报告必须写出这一段（不是只算不印）。空 band 会提前 return，所以查接线而不是渲染。
    import inspect

    source = inspect.getsource(pa.format_band_markdown)
    assert "format_ranking_immunity_markdown(" in source, (
        "format_band_markdown 没有调用免疫区间段落 —— 算出来却没人印"
    )


def test_backtest() -> None:
    cases = backtest.load_cases()
    # 只钉下界与唯一性，不钉确切数目：补卡是常态，硬编码「10 个」会让每次补卡都撞一次
    # 断言，最后被顺手改成新数字——那样它就再也不能发现卡片被静默漏收。
    assert len(cases) >= 10, len(cases)
    assert len({case.key for case in cases}) == len(cases)
    for case in cases:
        node_ids = {node["id"] for node in case.graph["nodes"]}
        assert case.epicenter in node_ids
        assert set(case.truth_ranked) <= node_ids
        assert set(case.truth_beneficiaries) <= node_ids
        assert case.graph["edges"] and case.steps >= 1
        assert case.profile.key == case.profile_key

    # 指标自检
    assert backtest.overlap_at_k(["B", "C", "A"], ["A", "B", "C"]) == 1.0
    assert abs(backtest.overlap_at_k(["B", "X", "Y"], ["A", "B", "C"]) - 1 / 3) < 1e-9
    assert backtest.overlap_at_k(["X", "Y", "Z"], ["A", "B", "C"]) == 0.0
    assert abs(backtest.spearman({"A": 3, "B": 2, "C": 1}, ("A", "B", "C")) - 1.0) < 1e-9
    assert abs(backtest.spearman({"A": 1, "B": 2, "C": 3}, ("A", "B", "C")) + 1.0) < 1e-9

    report = backtest.run(cases, seeds=(7,))
    expected = sum(
        len(tx.available([field.name for field in case.profile.node_fields])) for case in cases
    )
    assert len(report.scores) == expected
    best = report.best_model()
    assert best and 0.0 <= best["平均 overlap@3"] <= 1.0
    assert report.verdict()

    markdown = backtest.format_markdown(report)
    assert "1973" in markdown and "已知框架缺陷" in markdown and "overlap@3" in markdown
    assert "1973" in backtest.format_text(report)

    # 分类表必须覆盖**每一个**已注册模型。这条守卫是为一个真实故障加的：
    # 短名曾写死在 by_shock_type 里，加进第五个模型后排行榜有它、分类表却没它，
    # 一个维度被静默漏算而无人察觉。
    type_rows = report.by_shock_type()
    registered = [tx.build(key).label.split("（")[0] for key in tx.REGISTRY]
    for model_key in tx.REGISTRY:
        label = tx.build(model_key).label.split("（")[0]
        assert any(label in row for row in type_rows), (model_key, type_rows[0].keys())
    assert len(registered) == len(set(registered)), registered  # 短名不能撞车


def test_holdout_split_and_coverage() -> None:
    """时间切分与覆盖门槛：钉住「切分只切片、不评分」与「样本不足不许当结论」。

    为什么必须钉这两件事：

    1. **切分一旦参与评分，报出来的数就不是同一个东西了**。切分是事后诊断，
       它只能解释「晚近案例上是否同样成立」；若为了好看改成「只跑留出集」，
       报告里的 0.77 就变成了另一个口径的数，而读者无从分辨。

    2. **覆盖门槛是判据，不是装饰**。把 ``MIN_CASES_PER_TYPE`` 调成 1，
       等于允许「一个案例支撑一整类结论」——那正是这个项目一直在防的事
       （同 ``analogue.MIN_SPAN``：样本撑不起的维度不该当判据）。
    """
    import inspect

    from core import backtest as bt

    cases = bt.load_cases()
    report = bt.run(cases, seeds=(7,))
    calibration, holdout = report.split()
    cal_keys = {case.key for case in calibration}
    hold_keys = {case.key for case in holdout}
    assert cal_keys | hold_keys == {case.key for case in cases}, "切分丢了案例"
    assert not (cal_keys & hold_keys), "切分不能重叠"
    assert all(case.year is not None for case in cases), "基准案例都应能抽出年份（key 前缀或 time_window）"

    # 分数与切分线无关：切分线只决定切片，不能影响任何评分字段
    left = bt.run(cases, seeds=(7,), holdout_from=2018)
    right = bt.run(cases, seeds=(7,), holdout_from=2021)
    assert [(s.case_key, s.model_key, s.overlap) for s in left.scores] == [
        (s.case_key, s.model_key, s.overlap) for s in right.scores
    ], "改切分线改变了评分——切分必须只是切片"
    assert left.split() != right.split(), "两条切分线给出了同一个切分，测试没有验证力"

    # 未设切分线时，不出这一节，判定函数也要返回 None（而不是编一个结论）
    off = bt.run(cases, seeds=(7,), holdout_from=None)
    assert bt.holdout_note(off) is None, "没做切分却给出了切分判定"
    assert "时间切分" not in bt.format_markdown(off), "没做切分却渲染了时间切分一节"
    assert "时间切分" in bt.format_markdown(left)

    # 接线：判定函数与覆盖表必须真的被 format_markdown 调用，否则只是死代码
    source = inspect.getsource(bt.format_markdown)
    assert "holdout_note(" in source, "format_markdown 没有调用 holdout_note —— 判定函数成了死代码"
    assert "coverage()" in source, "format_markdown 没有调用 coverage() —— 覆盖表成了死代码"

    assert bt.MIN_CASES_PER_TYPE >= 5, (
        f"覆盖门槛被降到 {bt.MIN_CASES_PER_TYPE}：3 个案例里 2:1 的胜负，双边符号检验 p=1.0，什么也证明不了"
    )
    assert bt.HOLDOUT_FLAT_GAP > 0
    for row in report.coverage():
        assert row["门槛"] == bt.MIN_CASES_PER_TYPE
        assert row["状态"] in ("够", "不足")


def test_branch_compare_threshold() -> None:
    """分支对照：差额门槛必须与「无分辨力」判据同源，两分支必须同一批种子。

    这两点各自会以不同方式悄悄坏掉：
      1. 门槛被调小 → 种子噪声被写成「影响」；
      2. 两分支用不同种子 → 差额里混进抽样噪声，谁都解释不清。
    `test_power.FLAT_GAP` 是本库对「两个损害值是否真的不同」的唯一判据，
    分支对照必须复用它，不能自造一个更松的数。
    """
    import inspect

    import run_branch_compare as bc
    from core import test_power

    assert bc.FLAT_GAP == test_power.FLAT_GAP, (
        f"分支对照门槛 {bc.FLAT_GAP} 与 test_power.FLAT_GAP {test_power.FLAT_GAP} 不一致"
    )

    # 分支对照的「收益」必须用合成收益（承接/租金 × 涨价收益），与回测同口径。
    # 只读 gain_pct 时，纯出口国（2010 小麦卡的美国/澳/加）永远显示 0，
    # 2026-11-22 实测就出现「便利化对出口国毫无影响」的假结论。
    source = inspect.getsource(bc.run_branch)
    assert "gain_total_pct" in source, "分支对照仍只读 gain_pct：纯出口国会被漏掉"

    base = {"A": {"damage": 10.0, "gain": 1.0}, "B": {"damage": 5.0, "gain": 2.0}}
    alt = {"A": {"damage": 2.0, "gain": 1.0}, "B": {"damage": 5.5, "gain": 1.0}}
    rows = bc.compare(base, alt)
    assert [row["node"] for row in rows] == ["A", "B"], "应按差额绝对值排序"
    assert abs(rows[0]["delta_damage"] + 8.0) < 1e-9
    assert abs(rows[1]["delta_damage"] - 0.5) < 1e-9

    # 图级参数（price_shock / regulatory_cost）必须能被扰动：
    # 只改节点字段时，「封锁解除」这类分支改不动，因为损害全部来自卡片级参数
    graph = {"nodes": [{"id": "X", "power": 1}], "edges": [], "price_shock": {"multiple": 1.3}}
    bc._apply(graph, [("price_shock", "multiple", 1.0)], [])
    assert graph["price_shock"]["multiple"] == 1.0
    with_drop = {"nodes": [], "edges": [{"source": "A", "target": "B"}]}
    bc._apply(with_drop, [], [("A", "B")])
    assert with_drop["edges"] == []


def test_module_level_params_are_audited() -> None:
    """模块级常数必须进审计，否则「最承重的旋钮」可以永远不被扫到。

    2026-11-18 发现：`derive.TRANSFER_EFFICIENCY`（0.12）决定准入类**全部五个案例**
    的缓冲长度，却因为写在模块顶层而躲过了 `params_audit.audit()`（它只扫类属性）。
    这类漏洞的危险不是数字错，而是**审计表看起来完整**——读者会以为"该扫的都扫了"。

    这里钉两件事：① 注册表里确实有它；② 它被判成「承重」而不是「无影响」
    （若哪天判成 inert，说明扫描没生效，正是本测试要抓的静默失效）。
    """
    from core import params_audit as pa

    registered = pa.production_module_params()
    assert "TRANSFER_EFFICIENCY" in registered, f"模块级常数注册表缺项：{sorted(registered)}"
    rows = {row["name"]: row for row in pa.audit_module()}
    assert "TRANSFER_EFFICIENCY" in rows
    row = rows["TRANSFER_EFFICIENCY"]
    assert row["verdict"] in ("load", "thin"), (
        f"TRANSFER_EFFICIENCY 被判成 {row['verdict']}：扫描可能没重新编译卡片"
    )
    # 判据必须真的被报告引用：只定义不渲染 = 死代码
    import inspect

    source = inspect.getsource(pa.format_markdown)
    assert "audit_module(" in source, "format_markdown 没有调用 audit_module —— 审计成了死代码"
    assert "access_transfer_band(" in source, "format_markdown 没有调用 access_transfer_band"


def test_verdict_text_matches_tier_structure() -> None:
    """结论句不能写死「同属第一档」——档位变了它就成了假话。

    2026-11-17 把默认种子从 3 个扩到 30 个之后，期望值传导单独占据第一档
    并显著优于参考模型，但结论句里那句写死的「它与参考模型同属第一档、
    彼此未达显著」还在。**这是最坏的一类漂移**：数字全对，只有判决句是假的，
    而读者只会读判决句。

    这里钉的是**一致性**，不是某个名次：结论句的措辞必须与 `test_power`
    的档位结构相符，谁排第一都不影响这条断言成立。
    """
    from core import backtest as bt
    from core import test_power

    report = bt.run(seeds=bt.DEFAULT_SEEDS)
    summary = test_power.summarise(report)
    lead_labels = [row["label"] for row in summary["lead"]]
    text = report.verdict()
    assert report.by_model(), "排行榜为空，测试没有验证力"
    leader = report.by_model()[0]
    if len(lead_labels) == 1 and leader["传导模型"] == lead_labels[0]:
        assert "同属第一档" not in text, (
            f"榜首 {leader['传导模型']} 已单独占据第一档，结论句却仍说「同属第一档」：{text[:120]}"
        )
    if summary["lead_is_tied"]:
        assert "并列" in text or "同属第一档" in text, (
            f"第一档确实并列，结论句却没这么说：{text[:120]}"
        )


def test_cost_caliber_guards_the_direction_of_the_field() -> None:
    """`cost_caliber` 的三档处置：缺失放行 / margin 一律拒绝 / 偏窄偏宽只警告。

    为什么需要这条：口径枚举本身**不改变任何一个数字**，所以没有任何数值测试能
    发现它被绕过。两张数据中心卡把 Adj.EBITDA margin 填进 `fixed_cost_share`
    整整五个月，期间冒烟全绿、回测照跑——因为整条链路上没有一处检查
    「这个数是不是成本率」。数值测试只能钉住**已经填对的那几张卡**，
    机制测试才能钉住**下一张卡**。

    刻度本身也有信息：
      - 缺失 ⇒ 放行。存量 18 张卡全是判断值，逐个补齐前不该一片红；
        但一旦卡片把该字段列进 `calibration.sourced`（声称有出处），
        缺失就升级成 error（另见 `validate` 里的 sourced 联动检查）。
      - `ebitda_margin` ⇒ 拒绝。它不是一种口径，是「变量搞反」的书面记录。
      - `cogs_only` / `full_cost_incl_depreciation` ⇒ 合法但警告。
        偏窄/偏宽是可读的偏移，不是错误；但它们会系统性地把幅度压低
        （2019 集采：1−毛利率 0.20–0.34 vs 1−EBITDA率 0.62–0.80，差 40pp）
        或把重资产主体顶到 0.95 被 `settle_costs` 跳过。
    """
    from core import cards

    def build(caliber: str | None) -> dict:
        actor = {"id": "A", "label": "A", "role": "受害方", "fixed_cost_share": 0.45}
        if caliber is not None:
            actor["cost_caliber"] = caliber
        return {
            "key": "x",
            "label": "x",
            "profile": "macro",
            "epicenter": "B",
            "actors": [
                actor,
                {"id": "B", "label": "B", "role": "震中"},
            ],
            "relations": [{"source": "B", "target": "A"}],
        }

    def cal_errors(payload: dict) -> tuple[list[str], list[str]]:
        errors, warns = cards.validate(payload, strict=False)
        return [item for item in errors if "cost_caliber" in item or "EBITDA margin" in item], warns

    # ① 缺失不报警（存量形态）
    errors, _ = cal_errors(build(None))
    assert not errors, errors

    # ② 合法口径不报警
    for legit in ("cash_operating", "judgment"):
        errors, _ = cal_errors(build(legit))
        assert not errors, (legit, errors)

    # ③ 填反必须被拒 —— 这是本轮的核心错误，不能只靠人记得
    errors, _ = cal_errors(build("ebitda_margin"))
    assert len(errors) == 1 and "1 − 它" in errors[0], errors

    # ④ 拼错/自造口径必须报错，否则一个新词就能绕过整条校验
    errors, _ = cal_errors(build("cash_operation"))
    assert len(errors) == 1 and "只能是" in errors[0], errors

    # ⑤ 偏窄/偏宽是合法值，但必须带方向警告
    for biased in ("cogs_only", "full_cost_incl_depreciation"):
        errors, warns = cal_errors(build(biased))
        assert not errors, (biased, errors)
        assert any("cost_caliber" in item for item in warns), (biased, warns)

    # ⑥ 声称有出处却不写口径 ⇒ 升级为 error（过度声称）
    payload = build(None)
    payload["calibration"] = {"sourced": ["fixed_cost_share"]}
    errors, _ = cal_errors(payload)
    assert len(errors) == 1 and "cost_caliber" in errors[0], errors

    # ⑦ 提示词本身。`profiles` 里那句描述是**唯一**教人怎么填这个字段的地方，
    #    而它原来是「固定成本占比（0-1）。重资产……给 0.5 以上」——
    #    「占比」可读成「固定成本 ÷ 总成本」（差一倍），「0.5 以上」对重资产行业
    #    实际是 0.7–0.95。2019 集采七家全填 0.40–0.45 就是这个措辞的产物。
    #    退回旧措辞 = 下一张卡重新填错，所以这里钉语义锚点而不是整句。
    from core import profiles

    for profile_key in ("geo", "macro", "micro"):
        field = next(
            item
            for item in profiles.get(profile_key).node_fields
            if item.name == "fixed_cost_share"
        )
        assert "÷ 收入" in field.description, (profile_key, field.description)
        assert "EBITDA margin" in field.description, (profile_key, field.description)
        # 歧义措辞不能回来：它同时能被读成「÷ 总成本」
        assert "固定成本占比" not in field.description, (profile_key, field.description)


def test_counterfactual() -> None:
    """反事实检验：改一个字段，模型反应方向必须符合经济学直觉。"""
    from core import counterfactual

    results = counterfactual.run_suite()
    assert len(results) >= 7, len(results)
    failed = [item.key for item in results if not item.passed]
    assert not failed, f"方向错误的检验：{failed}"
    assert "7/7" in counterfactual.summary(results)

    # 方向必须真的来自机制，而不是"不变"：每个扰动都要产生可观测的变化
    for item in results:
        assert abs(item.perturbed - item.baseline) > 1e-6, item.key


def test_sensitivity() -> None:
    """稳定性检验：判断值 ±30% 的扰动下，前三名的翻转率要可度量且有上界。"""
    from core import sensitivity

    results = sensitivity.run_suite()
    # 与 backtest.load_cases() 保持同源（不写死数目，只要求「每个案例都跑到了」）
    assert len(results) == len(backtest.load_cases()) >= 10
    for item in results:
        assert 0.0 <= item.stability <= 1.0
        assert len(item.baseline) == 3
        assert item.fields, item.case
        for entry in item.fields:
            assert entry.trials >= 1 and 0 <= entry.flips <= entry.trials

    # 判断值少、结构清晰的案例应当更稳
    by_case = {item.case: item for item in results}
    macro_2018 = next(item for key, item in by_case.items() if "中美贸易战" in key)
    assert macro_2018.stability >= 0.9, macro_2018.stability
    assert macro_2018.reportable
    assert "稳定性" in sensitivity.summary(results)

    # 这里原本断言「全部案例都可报排序」。那是**库的属性**，会随卡片修订漂移——
    # 2026-11-13 重填 1979 卡的 commodity_import_share 后，它的前三名在 ±30% 扰动下有
    # 一半会换人（美国 26.1 与法国 26.9 只差 0.8pp），稳定性掉到 0.5，这条就红了。
    # 断言库属性等于要求「数据永远好看」，而真正该钉的是**机制**：不可报的案例必须在报告里
    # 被点名，并给出候选集与触发字段。所以改成钉披露。
    weak = [(item.case, item.stability) for item in results if not item.reportable]
    report_md = backtest.format_markdown(backtest.run())
    for case_name, score in weak:
        assert case_name in report_md, case_name
        assert f"稳定性 {score:.0%}" in report_md, (case_name, score)
    # 但只要还有翻转，就必须能给出候选集与触发字段
    flipping = [item for item in results if item.stability < 0.99]
    assert flipping, "应至少有一个会翻转的案例"
    for item in flipping:
        candidates = item.candidates(0.5)
        assert candidates, item.case
        assert set(item.baseline) <= {node for node, _ in candidates}
        assert item.drivers, "有翻转的案例必须能指出是哪个字段触发"


def test_price_shock_share_caliber_declared() -> None:
    """`commodity_import_share` 必须声明分子口径（哪一种进口账单）。

    这个字段一直当「进口账单占 GDP」用，却没说账单里装的是什么。2026-11-13
    逐国核对 2022 卡才发现五个数不属于同一口径（意大利反推 273 亿，而它 2021
    年天然气进口约 220 亿、全能源净进口 430 亿），于是**越界不可判读**：
    史料超出上限，究竟是占比填低，还是史料锚的口径更宽？两种处置方向相反。

    三条断言：① 所有价格卡都声明了口径；② 删掉之后是 error 而不是 warning；
    ③ 口径未统一时，报告不许给出"二选一"的猜测，必须说不可判读。
    """
    from core import backtest

    cards, _ = card_store.load_cards(include_draft=True)
    priced = [card for card in cards if card.price_shock]
    assert priced, "没有任何价格冲击卡，本测试空转"

    for card in priced:
        caliber = str(card.price_shock.get("share_caliber") or "")
        assert caliber in card_store.SHARE_CALIBERS, f"{card.key} 的 share_caliber={caliber!r}"

    target = next(card for card in priced if card.key == "2022_europe_energy")
    payload = target.to_payload()
    payload["price_shock"].pop("share_caliber")
    errors, _ = card_store.validate(payload, strict=False)
    assert any("share_caliber" in item for item in errors), f"缺字段必须报错，实际 {errors}"

    report = backtest.format_markdown(backtest.run(backtest.load_cases()))
    assert "不可判读" in report, "口径未统一的越界必须写成不可判读"

    # 只用全文搜索不够：`SHARE_CALIBERS` 的中文说明本身就带「不可判读」四个字，
    # 报告里那句表格前的口径提示也会把它印出来。所以要直接钉纯函数。
    open_note = backtest.ceiling_note(
        [("意大利", 3.0, 2.6)], "unstated_estimate", "未声明口径的估计值"
    )
    assert "不可判读" in open_note and "先补口径" in open_note
    assert "要么史料不是同一口径" not in open_note, "口径未统一时不许给二选一，那是在逼读者猜"

    closed_note = backtest.ceiling_note(
        [("美国", 4.4, 3.9)], "oil_import_bill", "石油及成品油进口账单"
    )
    assert "要么史料不是同一口径" in closed_note
    assert "不可判读" not in closed_note


def test_aggregation_is_order_independent() -> None:
    """一个节点同时被多条边撞时，必须**合并成一次**折损，且与边的书写顺序无关。

    旧实现继承基类的「逐条掷骰、命中即停、return」，于是**谁先被遍历到**就由谁
    决定折损，而遍历顺序来自 networkx 的边插入序 = YAML 里 ``edges:`` 的次序。
    实测两条不等权边（9 与 2）仅交换书写顺序：44.4% vs 37.7%，差 6.7pp。
    书写顺序没有物理意义，所以这是缺陷而不是机制。

    这里钉住三件事，缺一条守卫就会变成「改了但没真改」：
      ① 三种书写顺序给出**完全相同**的折损（同一 seed，不需要统计）；
      ② 确实命中了（否则 ①③ 都在比 0，守卫是假绿）；
      ③ 三条边同时命中时只折**一次**，量级 ≈ severity_scale，而不是 1−0.5³。
    """
    VICTIM = {
        "label": "受害者",
        "power": 100.0,
        "control": 100.0,
        "asset_multiplier": 2.0,
        "volatility": 1.0,
        "stock_days": 1,
        "buffer_days": 1,
        "self_sufficiency": 0.0,
        "strategic_intent_group": 2,
    }
    SOURCE = dict(VICTIM, label="来源", stock_days=3650, buffer_days=3650, strategic_intent_group=1)

    def build(order: tuple[str, ...], weights: dict[str, float]) -> dict:
        nodes = [{"id": "V", **VICTIM}] + [{"id": aid, **SOURCE} for aid in order]
        edges = [
            {"source": aid, "target": "V", "weight": weights[aid], "type": "supply_chain"}
            for aid in order
        ]
        return {"nodes": nodes, "edges": edges}

    def damage(order: tuple[str, ...], weights: dict[str, float], seed: int = 7) -> float:
        model = StrategicSandboxModel(build(order, weights), MACRO, seed=seed)
        for aid in order:
            model.agents[aid].status = tx.CRISIS
        victim = model.agents["V"]
        model.transmission.step_node(model, victim)
        return 1.0 - victim.damage_factor

    weights = {"A0": 9.0, "A1": 5.0, "A2": 2.0}
    orders = [
        ("A0", "A1", "A2"),
        ("A2", "A0", "A1"),
        ("A1", "A2", "A0"),
    ]
    values = [damage(order, weights) for order in orders]

    assert values[0] > 0.01, f"没有命中，后面的断言都在比 0：{values}"
    for order, value in zip(orders[1:], values[1:]):
        assert abs(value - values[0]) < 1e-12, f"书写顺序 {order} 改变了结果：{values}"

    # 三条边各自 impact ≈ 1 ⇒ 合并后只折一次，量级应在 severity_scale（0.5）附近。
    # 若退化成「各边相乘」，这里会是 1 − 0.5³ = 0.875；若是「取第一条」，
    # 两次不同顺序的结果不会相等（上一条已否决）。
    assert 0.45 <= values[0] <= 0.55, f"多通道没有合并成一次：{values[0]:.4f}"


def test_duel_excludes_non_discriminating_cases() -> None:
    """配对检验的分母只能装「有区分力」的案例。

    背景（2026-11-13）：档位、与基线的对照、以及「还要补几个案例」原本都用全部
    10 个案例。于是无效案例也在投票——实测「经济 vs 基线」全案例 7 胜 1 负
    （p=0.070，结论是「补 1 个」），只算 5 个有区分力的案例则是 4 胜 0 负 1 平
    （p=0.125，要补 2 个）。多出来的 3 个胜场里两个来自「所有模型同答案」、
    一个来自「损害极差 4.1pp」。那不是模型赢了，是舍入噪声抽到了这一边。

    这和「平局不进分母」是同一类错误，只是更隐蔽：平局至少还承认没表态，
    而一个 flat 案例会**明确地投一票**，看起来比平局更有信息量。

    合成输入钉机制：5 个案例里 3 个有区分力、2 个是 flat（损害极差 0.5pp），
    全部 5 个都让 A 赢。断言有效口径只数到 3 票。
    """
    tp = test_power
    plan = ["win", "win", "win", "dead", "dead"]
    keys = [f"c{i}" for i in range(len(plan))]
    cases = tuple(types.SimpleNamespace(key=k, label=k, epicenter="E") for k in keys)
    # 极差 34pp ⇒ 有区分力；极差 0.5pp ⇒ flat（< FLAT_GAP=5）
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    narrow = {"E": 30.0, "A": 30.5, "B": 30.2, "C": 30.1, "D": 30.0}

    scores = []
    for key, kind in zip(keys, plan):
        # 两种案例都是 A 赢 B——差别只在「这个案例有没有能力区分」
        damage = narrow if kind == "dead" else wide
        scores.append(
            types.SimpleNamespace(
                case_key=key, model_key="economic", model_label="经济", overlap=1.0,
                model_rank=("A", "B", "C"), mean_damage=dict(damage), spearman=0.9,
            )
        )
        scores.append(
            types.SimpleNamespace(
                case_key=key, model_key="fixed", model_label="基线", overlap=0.33,
                model_rank=("A", "B", "D"), mean_damage=dict(narrow), spearman=0.5,
            )
        )
    report = types.SimpleNamespace(cases=cases, scores=tuple(scores), seeds=(1,))

    summary = tp.summarise(report)
    assert len(summary["effective"]) == 3, summary["effective"]
    row = next(item for item in summary["board"] if item["model_key"] == "economic")

    # 有效口径：3 票；全案例口径：5 票（多出来的正是两个 flat 案例）
    assert row["duel_vs_baseline"]["wins"] == 3, row["duel_vs_baseline"]
    assert row["duel_vs_baseline_all"]["wins"] == 5, row["duel_vs_baseline_all"]
    assert row["duel_vs_baseline"]["decided"] < row["duel_vs_baseline_all"]["decided"]
    assert row["duel_vs_baseline"]["p"] > row["duel_vs_baseline_all"]["p"]

    # 判定必须用有效口径：3:0 的 p=0.25，不能因为「5:0」就报成接近显著
    assert row["duel_vs_baseline"]["verdict"] != "separated"
    assert row["duel_vs_baseline"]["verdict"] != "directional"

    # 文案里必须出现两个口径，不能只报好看的那个
    md = tp.format_markdown(report)
    assert "能投票" in md
    assert "全案例" in md


def test_caliber_conflict_excluded_from_vote() -> None:
    """卡自认「排序口径与模型输出相反」时，该案例有区分力也**不许投票**。

    背景（2026-11-13）：1979 卡的 `ranking_caliber` 原文写着「按贸易条件日本第二重、
    按 CPI + 失业日本最轻，日本在两套口径里一头一尾」。模型算的是贸易条件，
    真值排的是 CPI + 失业，所以模型在这个案例上**必然输**——那不是模型较差，
    是两把尺子在量不同的东西。可这张卡在 `overlap@3` 上还有区分力（ρ 极差 0.86），
    于是照常投了一票负，把「经济 vs 基线」从 4:0 拖成 4:0:1。

    合成输入钉机制：6 个案例全部有区分力，A 赢 5 个、输 1 个，而那 1 个正是
    `ranking_comparable=False`。断言投票口径只数 5 票且 0 负，全案例口径仍是 5:1。
    """
    tp = test_power
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    plan = ["win"] * 5 + ["loss"]
    keys = [f"c{i}" for i in range(len(plan))]
    cases = tuple(
        types.SimpleNamespace(
            key=k, label=k, epicenter="E",
            # 只有最后一个自认口径冲突
            ranking_comparable=(index < 5),
            ranking_caliber="贸易条件" if index < 5 else "CPI + 失业（与贸易条件不是同一个量）",
        )
        for index, k in enumerate(keys)
    )

    scores = []
    for key, kind in zip(keys, plan):
        a, b = (1.0, 0.33) if kind == "win" else (0.33, 1.0)
        scores.append(types.SimpleNamespace(
            case_key=key, model_key="economic", model_label="经济", overlap=a,
            model_rank=("A", "B", "C"), mean_damage=dict(wide), spearman=0.9))
        scores.append(types.SimpleNamespace(
            case_key=key, model_key="fixed", model_label="基线", overlap=b,
            model_rank=("A", "B", "D"), mean_damage=dict(wide), spearman=0.5))
    report = types.SimpleNamespace(cases=cases, scores=tuple(scores), seeds=(1,))

    summary = tp.summarise(report)
    assert len(summary["effective"]) == 6, summary["effective"]
    assert summary["excluded_cases"] == ["c5"], summary["excluded_cases"]
    assert summary["votable"] == sorted(keys[:5]), summary["votable"]

    row = next(item for item in summary["board"] if item["model_key"] == "economic")
    assert row["duel_vs_baseline"]["wins"] == 5, row["duel_vs_baseline"]
    assert row["duel_vs_baseline"]["losses"] == 0, row["duel_vs_baseline"]
    # 全案例口径必须仍然是 5 胜 1 负（披露用，不参与判定）
    assert row["duel_vs_baseline_all"]["losses"] == 1, row["duel_vs_baseline_all"]

    # 报告里必须点名被剔除的案例，否则读者看不出分母少了一个
    md = tp.format_markdown(report)
    assert "不可比" in md
    assert "`c5`" in md


def test_scenario_table_does_not_use_three_seeds() -> None:
    """情景卡的排序不能退回 3 个种子 —— 双峰卡会被单个高支种子拉到错误名次。

    背景（2026-11-14）：霍尔木兹卡在默认模型（逐边掷骰的 `economic`）下对「中国」是双峰的：
    30 个种子里 **22 个给 0.7%、8 个给 2.5%**，中间值不存在。情景表原来只抽 3 个种子
    （`DEFAULT_SEEDS = 7,42,2024`）取均值，其中 2024 恰好落在 2.5 那支 ⇒ 均值 1.3 把中国排到第 1；
    而逐种子投票是 18/30「韩国 > 印度 > 中国」，去随机模型给的也是韩 > 印 > 中。
    **同一张卡、同一份代码，只因为种子表少，榜首就换了人。**

    ⇒ 这里钉的是**机制**（情景卡必须用足够大且互不重复的种子集），不是某个具体名次：
    名次会随卡片与模型漂移，而「3 个种子 + 双峰 = 抽签」不会。
    """
    import inspect

    from core import backtest as bt

    seeds = tuple(inspect.signature(bt.scenario_rows).parameters["seeds"].default)
    assert len(seeds) >= 30, f"情景卡种子数退化到 {len(seeds)}，双峰分布下均值会被单支种子拉偏"
    # 2026-11-17：回测的默认种子集也从 3 个扩到 30 个（俄禁令卡实测单步命中率仅 ~15%，
    # 3 个种子下同一张卡能给出 1.00 / 0.33 / 0.00 三种 overlap）。
    # 原先这里钉的是「情景卡不能复用回测的 3 种子集」——那条断言在两边都扩到 30 之后
    # 已经失去意义，改为钉住**两侧都不得退回小样本**，这才是当初要防的事。
    assert len(bt.DEFAULT_SEEDS) >= 30, (
        f"回测默认种子数退化到 {len(bt.DEFAULT_SEEDS)}：随机级联下均值会变成抽签"
    )
    # 重复同一个种子加次数等于没加样本：30 个 7 号种子和 1 个没区别
    assert len(set(seeds)) == len(seeds), "情景卡种子必须互不重复"


def test_fact_gate_marks_counterfactual_and_evidence_gaps() -> None:
    """事实闸必须区分「史料/情景/反事实/草稿」，并报证据缺口。"""
    from datetime import date

    from core import cards as cs

    cards, _ = cs.load_cards(include_draft=True)
    by_key = {card.key: card for card in cards}
    today = date(2026, 12, 9)

    cbam = cs.fact_gate(by_key["2026_cbam_full_rollout"], today=today)
    assert any("反事实" in item for item in cbam), cbam
    assert any("证据缺口" in item for item in cbam), cbam
    assert by_key["2026_cbam_full_rollout"].assumption_status == "counterfactual"

    bis = cs.fact_gate(by_key["2026_bis_remote_compute_rule"], today=today)
    assert any("情景" in item for item in bis), bis

    historical = cs.fact_gate(by_key["2010_china_rare_earth"], today=today)
    assert not any("反事实" in item or "情景" in item for item in historical), historical

    assert by_key["2026_hormuz_closure"].as_of == "2026-12-07"

