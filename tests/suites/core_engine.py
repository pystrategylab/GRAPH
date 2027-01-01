from __future__ import annotations

from .shared import *  # noqa: F401,F403
from .shared import _gdelt_rows, _install_pyvis_stub, _normalize

def test_schemas() -> None:
    for profile in (GEOPOLITICS, MACRO, MICRO):
        schemas = build_schemas(profile)
        assert "strategic_intent_group" in schemas.node.model_fields
        assert set(schemas.relation_keys) == {relation.key for relation in profile.relations}
    assert "asset_multiplier" in build_schemas(MACRO).node.model_fields
    # 地缘版与宏观版共用国家口径字段
    assert "asset_multiplier" in build_schemas(GEOPOLITICS).node.model_fields
    assert "buffer_days" in build_schemas(GEOPOLITICS).node.model_fields


def test_normalize() -> None:
    dirty = {
        "nodes": [
            {"id": "US", "label": "美国", "power": 95.6, "asset_multiplier": 9.9, "buffer_days": -5, "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "CN", "label": "中国", "power": 88, "asset_multiplier": 2.0, "buffer_days": 90, "volatility": 0.2, "strategic_intent_group": 2},
            {"id": "US", "label": "重复节点", "power": 1, "strategic_intent_group": 1},
            {"id": "", "label": "空 id", "power": 1, "strategic_intent_group": 1},
            {"id": "TW", "label": "台积电", "power": 80, "asset_multiplier": 1.2, "buffer_days": 70, "volatility": 0.6, "strategic_intent_group": 1},
        ],
        "edges": [
            {"source": "US", "target": "CN", "weight": 12, "type": "sanction"},
            {"source": "CN", "target": "US", "weight": 9, "type": "trade"},
            {"source": "US", "target": "GHOST", "weight": 5, "type": "trade"},
            {"source": "US", "target": "US", "weight": 5, "type": "trade"},
            {"source": "CN", "target": "TW", "weight": 0, "type": "不存在的关系"},
        ],
        "analytical_summary": "  摘要  ",
    }
    clean = _normalize(dirty, MACRO)
    assert [node["id"] for node in clean["nodes"]] == ["US", "CN", "TW"]
    assert clean["nodes"][0]["power"] == 96  # 越界值收敛
    assert clean["nodes"][0]["asset_multiplier"] == 6.0 and clean["nodes"][0]["buffer_days"] == 0
    assert len(clean["edges"]) == 2  # 悬空边、自环、重复无向边被剔除
    assert clean["edges"][0]["weight"] == 10
    assert clean["edges"][1]["type"] == "sanction"  # 非法关系回落到默认值
    assert clean["analytical_summary"] == "摘要"


def test_engine() -> None:
    model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42)
    model.run(6)
    assert model.step_count == 6
    assert model.agents["TW"].status == "Crisis"
    assert abs(model.agents["TW"].power - 80 * 0.7) < 1e-6  # 震中只承受一次初始冲击

    rows = {row["id"]: row for row in model.damage_report()}
    assert rows["TW"]["damage_pct"] == 30.0
    assert max(row["damage_pct"] for row in model.damage_report()) < 55  # 不再出现重复受击归零
    assert rows["KR"]["damage_pct"] > 0  # 经中国二级传导受损，说明多跳有效

    # 同种子可复现
    left = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=7)
    right = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=7)
    left.run(5)
    right.run(5)
    assert [agent.power for agent in left.agents.values()] == [agent.power for agent in right.agents.values()]

    # 脏数据与不存在的震中不应中断
    broken = dict(SAMPLE, edges=SAMPLE["edges"] + [{"source": "US", "target": "NOPE", "weight": 3, "type": "trade"}])
    tolerant = StrategicSandboxModel(broken, GEOPOLITICS, shock_target="NOPE", seed=1)
    tolerant.run(3)
    assert tolerant.graph.number_of_edges() == 7
    assert tolerant.shock_active is False


def test_metrics() -> None:
    model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42)
    model.run(6)
    graph = model.snapshot()
    report = analyze(graph)
    assert report.communities and len(report.communities) == 2
    assert report.top_hubs(1)[0][0] == "TW"  # 强度=1/距离 后，枢纽确实是台积电

    legacy = nx.betweenness_centrality(graph, weight="weight")  # 旧实现：强度当距离
    assert legacy["TW"] < report.betweenness["TW"]

    empty = analyze(nx.Graph())
    assert empty.communities == () and empty.betweenness == {}


def test_render_and_context() -> None:
    _install_pyvis_stub()
    from core.advisor import build_context
    from core.render import render_network_html

    model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42)
    model.run(4)
    graph = model.snapshot()
    report = analyze(graph)

    assert render_network_html(graph, report, MACRO) == "<html>ok</html>"

    context = build_context(model, graph, report, MACRO)
    assert context["simulation"]["steps"] == 4
    assert context["simulation"]["shock_target"] == "TW"
    assert context["math_calculations"]["top_hubs"][0]["entity"] == "台积电"
    assert all("strategic_intent_group" in node for node in context["nodes"])


def test_transmission_models() -> None:
    assert {"fixed", "economic", "sir", "threshold"} <= set(tx.REGISTRY)

    for key in ("fixed", "economic", "sir", "threshold"):
        model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42, transmission_key=key)
        model.run(6)
        assert model.transmission.key == key, key
        assert model.agents["TW"].status == "Crisis"
        assert model.agents["TW"].power > 0

    # SIR 有康复期：跑够步数后必须出现 Recovered，且康复节点不再传播
    sir = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42, transmission_key="sir")
    sir.run(10)
    statuses = [agent.status for agent in sir.agents.values()]
    assert "Recovered" in statuses, statuses

    # 阈值级联是确定性的：同种子两次完全一致
    left = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=1, transmission_key="threshold")
    right = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=1, transmission_key="threshold")
    left.run(4)
    right.run(4)
    assert [a.power for a in left.agents.values()] == [a.power for a in right.agents.values()]

    # 三个档案都应具备完整的动力学字段，因此五个传导模型全部可选
    expected = {"fixed", "economic", "expectation", "sir", "threshold"}
    for current in (GEOPOLITICS, MACRO, MICRO):
        keys = {option.key for option in tx.available([f.name for f in current.node_fields])}
        assert keys == expected, (current.key, keys)
    # 期望值模型是「同台对照」的第五个，不夺默认位——否则回测四套基线的可比性就断了
    assert tx.DEFAULT_KEY == "economic", tx.DEFAULT_KEY


def test_expectation_determinism() -> None:
    """期望值模型必须**跨种子完全相同**，否则它治不了双峰。"""
    runs = [
        StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=seed, transmission_key="expectation")
        for seed in (1, 7, 42, 999)
    ]
    for sim in runs:
        sim.run(6)
    baseline = [round(a.power, 6) for a in runs[0].agents.values()]
    for sim in runs[1:]:
        assert [round(a.power, 6) for a in sim.agents.values()] == baseline

    # 对照：经济公式在同一批种子上应当给出不同结果（否则本测试没有证明力）
    seeds = tuple(range(1, 21))
    economic = [
        StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=seed, transmission_key="economic")
        for seed in seeds
    ]
    for sim in economic:
        sim.run(6)
    powers = {tuple(round(a.power, 6) for a in sim.agents.values()) for sim in economic}
    assert len(powers) > 1, powers

    # 期望值模型与「经济公式多种子均值」应当接近：两者只差随机性。
    #
    # ★ 但**双峰节点必须排除**：极差大到一定程度，说明这个节点的结局根本不是
    # 「一个值 ± 噪声」，而是「命中」与「不命中」两簇，此时 20 个种子的均值
    # 落在两簇中间，**它本身就不是任何一个结局**，拿它当基准去量期望值模型，
    # 量到的是「两簇之间的距离」，不是偏差。
    #
    # 实测（2026-11-13）：SAMPLE 上 KR 极差 27.9（其余节点都 < 1.1）。撤掉
    # `asset_multiplier` 之前极差 30.2、gap 2.4%；之后极差 27.9、gap 5.5%。
    # **双峰两边都成立**，只是损害变小后 gap 在相对量上被放大——所以这不是
    # 改动引入的退化，排除它也不会让真正的偏差过关。
    #
    # 判据用「极差 / 初始实力」而不是写死节点名：节点名会随样例图变化而失效。
    BIMODAL_SPREAD = 0.10
    worst = 0.0
    worst_node = ""
    compared = 0
    bimodal: list[tuple[str, float]] = []
    for node in economic[0].agents:
        base = economic[0].agents[node].initial_power or 1e-9
        vals = [sim.agents[node].power for sim in economic]
        spread = (max(vals) - min(vals)) / base
        if spread > BIMODAL_SPREAD:
            bimodal.append((node, spread))
            continue
        compared += 1
        mean_power = sum(vals) / len(vals)
        gap = abs(runs[0].agents[node].power - mean_power) / base
        if gap > worst:
            worst, worst_node = gap, node
    # 全跳过就等于没测：必须至少有一个节点真的被比过
    assert compared >= 3, f"可比节点只剩 {compared} 个，双峰排除过宽：{bimodal}"
    # 5% 的相对实力：不是精度指标，而是「同一套算式的两种读法不应讲出两个故事」
    assert worst < 0.05, (worst_node, worst, f"双峰已排除：{bimodal}")


def test_expectation_chain() -> None:
    """链式图上的两道守卫——SAMPLE 上抓不到的两处设计。

    实测：把「入场概率加权」或「同步更新」任一改坏，SAMPLE 的断言全绿。
    链式图上两者分别表现为「链尾偏 21pp」与「方差 0.02」，都远超阈值。
    """
    steps = 6

    def ratios(model_key: str, seed: int) -> dict[str, float]:
        sim = StrategicSandboxModel(CHAIN, MACRO, shock_target="E", seed=seed, transmission_key=model_key)
        sim.run(steps)
        return {n: sim.agents[n].power / (sim.agents[n].initial_power or 1.0) for n in sim.agents}

    # ① 同步更新：期望模型必须对种子完全不敏感（异步更新会让它差出 0.02）
    deterministic = [ratios("expectation", seed) for seed in (1, 7, 42, 999)]
    for node in deterministic[0]:
        seen = {round(run[node], 9) for run in deterministic}
        assert len(seen) == 1, (node, seen)

    # ② 入场概率加权：期望值要落在经济公式多种子均值附近。
    # 阈值 8% 取实测（正确实现 4.3pp）与变异（去掉加权后链尾 21.2pp）之间。
    economic = [ratios("economic", seed) for seed in range(1, 21)]
    for node in deterministic[0]:
        mean = sum(run[node] for run in economic) / len(economic)
        gap = abs(deterministic[0][node] - mean)
        assert gap < 0.08, (node, deterministic[0][node], mean)


def test_impact_has_no_hidden_probability_cap() -> None:
    """缓冲为 0 时 impact 必须能打到 1.0——不许有静默的概率上限。

    ``impact = hit / (buffer + hit)``，buffer = 0 ⇒ impact 恒为 1（hit > 0 时）。
    旧代码在这里写 ``probability = min(impact, 0.95)``：那是个**永远不生效的死上限**
    （实测 10 个案例 650 次 assess 调用零触发），而它真生效时会把「必定命中」
    悄悄压成「95% 命中」，且不留任何痕迹——属于「钳制掩盖建模问题」。

    这条是行为级断言：把 ``min(..., 0.95)`` 加回去，probability 会从 1.0 掉到 0.95，
    立即变红。同时钉住 ``remaining = 1 − severity_scale × impact`` 的形状——
    它是**斜率**不是上限，impact 打满时折损正好等于 ``severity_scale``。
    """
    graph = {
        "nodes": [
            {"id": "E", "label": "震中", "power": 85, "asset_multiplier": 2.0, "buffer_days": 30, "volatility": 0.2},
            {"id": "Z", "label": "零缓冲", "power": 80, "asset_multiplier": 2.0, "buffer_days": 0, "volatility": 0.2},
        ],
        "edges": [{"source": "E", "target": "Z", "weight": 10, "type": "trade"}],
    }
    sim = StrategicSandboxModel(graph, MACRO, shock_target="E", seed=1, transmission_key="economic", step_days=365)
    cascade = tx.EconomicCascade()
    probability, remaining = cascade.assess(sim, sim.agents["Z"], sim.agents["E"], 10.0, "trade")

    assert probability == 1.0, probability
    assert abs(remaining - (1.0 - cascade.severity_scale)) < 1e-9, remaining


def test_substitution_reach_counts_only_victims() -> None:
    """替代边只传收益 ⇒ 只有**承接方在真值里**时才可能改变排序。

    背景（2026-11-13）：`settle_benefits` 给承接方发收益，而 `step_node` 与
    `expectation` 两条路径都以 `if polarity < 0: continue`（注释原文「替代边只传收益，
    不传损害」）跳过替代边。所以「我有替代货源 ⇒ 我受损更轻」这条现实机制**模型里没有**。

    于是「这个案例能不能让不同机制分出高下」有一个**结构前因**：替代边的承接方
    必须在真值受害者集合里。若替代边都通向集合之外（2018 的 CHN→VNM/MEX），
    这条机制对排序恒等于零影响——再多模型差异也无处体现。

    实测 10 个案例里只有 2023_nem3 满足（3 条替代边全部落在真值内），其余 9 个为 0。
    这是「5 个模型 7 个案例完全并列」的结构原因，与模型能力无关。

    合成输入钉机制，真实数据只钉「字段与判据同源」（不钉具体哪些案例有潜力——
    补一张卡就会变）。
    """
    def case(edges, truth):
        return types.SimpleNamespace(graph={"edges": edges}, truth_ranked=tuple(truth))

    # 承接方在真值内 → 计 1
    reach = test_power.substitution_reach(
        case([{"type": "substitute", "source": "X", "target": "A"}], ["A", "B"])
    )
    assert reach["into_truth"] == 1 and reach["substitutes"] == 1, reach
    assert reach["potential"] is False, "1 条不足以构成分叉潜力"

    # 承接方在真值外 → 计 0（这正是 2018 的形状：CHN→VNM/MEX）
    reach = test_power.substitution_reach(
        case([{"type": "substitute", "source": "CHN", "target": "VNM"}], ["CHN", "KOR"])
    )
    assert reach["into_truth"] == 0, reach

    # 显式 beneficiary 优先于 target：target 在真值里但承接方不是它 ⇒ 不计
    reach = test_power.substitution_reach(
        case([{"type": "substitute", "source": "X", "target": "A", "beneficiary": "Z"}], ["A", "B"])
    )
    assert reach["into_truth"] == 0, reach

    # polarity < 0 也算替代边（LLM 生成的图可能不给 type）
    reach = test_power.substitution_reach(
        case(
            [
                {"source": "X", "target": "A", "polarity": -1},
                {"source": "Y", "target": "B", "polarity": -1},
                {"type": "trade", "source": "Z", "target": "A", "polarity": 1},
            ],
            ["A", "B"],
        )
    )
    assert reach["substitutes"] == 2 and reach["into_truth"] == 2, reach
    assert reach["potential"] is True, reach

    # 无替代边：不算「有潜力」，也不许除零
    reach = test_power.substitution_reach(case([{"type": "trade", "source": "X", "target": "A"}], ["A"]))
    assert reach == {"substitutes": 0, "into_truth": 0, "reach_share": 0.0, "potential": False}, reach

    # 真实数据：字段必须齐，且 potential 与 into_truth 的判据一致（机制断言，不钉具体案例）
    for row in test_power.case_power(backtest.run()):
        for field in ("sub_reach", "sub_total", "sub_potential"):
            assert field in row, (row["key"], field)
        assert row["sub_potential"] == (row["sub_reach"] >= 2), row["key"]
        assert row["sub_reach"] <= row["sub_total"], row["key"]


def test_new_case_substitution_reaches_truth() -> None:
    """两张补建的卡的结构前提：替代边必须真的能把承接方推进真值排序里。

    这两张卡是按 §30.3 的事前标准建的（≥2 条替代边、承接方落在真值内、名次分散），
    建完的实测判读都是有区分。**判读会随代码改动变，结构前提不该变**——所以这里
    只钉结构：如果有人把某条 substitute 边的 target 改成真值之外的节点、或把它改成
    `regulation`，卡就退回「结构性死路」，而报告仍会照常打印一个看起来正常的分数。
    """
    from core import backtest as bt

    cases = {case.key: case for case in bt.load_cases()}
    for key in ("2013_eu_china_solar_undertaking", "2019_china_volume_procurement"):
        case = cases[key]
        reach = test_power.substitution_reach(case)
        assert reach["substitutes"] >= 2, (key, reach)
        assert reach["into_truth"] >= 2, (key, reach)
        assert reach["potential"] is True, (key, reach)

        # 承接方名次必须分散：全挤在尾部时，「把谁往前推」不会改变 overlap@3
        ranks = [
            case.truth_ranked.index(edge.get("beneficiary") or edge.get("target"))
            for edge in case.graph["edges"]
            if edge.get("type") == "substitute"
            and (edge.get("beneficiary") or edge.get("target")) in case.truth_ranked
        ]
        assert min(ranks) <= 2, (key, ranks)
        assert max(ranks) >= 3, (key, ranks)

        # 冲击类型由数据推导：准入/限价型不该被算成价格冲击（否则会去对账幅度）
        assert case.shock_type == "access", (key, case.shock_type)


def test_static_coordinates_do_not_need_simulation() -> None:
    """机制坐标必须能不跑仿真算出来，否则同构永远只能当推演的下游。

    2026-12-04 改造：``static_fingerprint`` 不建模型、不掷骰，五维全部来自卡片输入。
    三条断言各自钉一个**会静默失效**的点：

    ① 语义纯度：价格型卡的价格份额要接近 1。旧口径（分母含级联）给出 0.12–0.41，
       那不是"差一点"，是把"机制"和"传导强度"混成了一个数。
    ② 确定性与种子无关：静态坐标换种子必须一字不变。这条同时证明断言②不是恒真——
       仿真坐标在同一测试里必须**漂移**，否则说明种子没接上。
    ③ 无价格冲击就没有价格通道：15 张非价格型卡全为 0。若哪天 price_share 漏了
       判空、把"没这条通道"算成"有一点"，排名会被凭空改变。
    """
    from core import analogue, cards as card_store

    library, _ = card_store.load_cards(include_draft=False)
    library = [card for card in library if card.phenomenon and card.usable]
    assert library, "参照库为空：卡片目录没读出来"

    static = {card.key: analogue.static_fingerprint(card) for card in library}
    # ① 语义纯度
    for card in library:
        values = static[card.key].values
        if card.impact_kind == "price":
            assert values["price_share"] >= 0.9, (card.key, values)
        else:
            assert values["price_share"] == 0.0, (card.key, values)
        if card.impact_kind == "regulatory_cost":
            assert values["regulatory_share"] >= 0.9, (card.key, values)
        if card.impact_kind in ("physical", "access"):
            assert values["price_share"] + values["conflict_share"] + values["regulatory_share"] == 0.0

    # ② 静态坐标对**每一张**卡都必须不随重复计算变化
    for card in library:
        again = analogue.static_fingerprint(card)
        assert again.values == static[card.key].values, f"{card.key} 的静态坐标不稳定"

    # ② 的对照：种子必须真的接在引擎上。**不能用「第一张卡恰好会漂移」来证明**——
    # 2026-12-05 实测：签核后卡库从 20 张扩到 49 张，第一张卡换成了一张走确定性
    # 通道的 physical 案例，这条断言立刻变红。那不是回归，是测试本身依赖了文件顺序。
    # 所以改成在**引擎层**验证：同一张图、两个种子，结果必须不同。
    from core.engine import StrategicSandboxModel

    graph = {
        "nodes": [
            {"id": "A", "label": "甲", "power": 80, "control": 20},
            {"id": "B", "label": "乙", "power": 60, "asset_multiplier": 2.0, "buffer_days": 30, "volatility": 0.4},
            {"id": "C", "label": "丙", "power": 50, "asset_multiplier": 1.8, "buffer_days": 60, "volatility": 0.35},
        ],
        "edges": [
            {"source": "A", "target": "B", "type": "trade", "weight": 8, "buffer": "physical"},
            {"source": "B", "target": "C", "type": "trade", "weight": 6},
        ],
    }
    from core import profiles

    def _damage(seed: int) -> dict[str, float]:
        model = StrategicSandboxModel(
            graph, profiles.MACRO, shock_target="A", seed=seed, transmission_key="economic", step_days=60
        )
        model.run(4)
        return {row["id"]: row["damage_pct"] for row in model.damage_report()}

    seeds = [_damage(seed) for seed in range(6)]
    assert any(
        abs(seeds[0].get(node, 0.0) - other.get(node, 0.0)) > 1e-9
        for other in seeds[1:]
        for node in set(seeds[0]) | set(other)
    ), f"引擎的种子没有影响结果：逐边掷骰未生效 {seeds}"


def test_conflict_dimension_has_support() -> None:
    """对峙维度不能只有一例支撑——单例维度的极差由那一个点决定。

    这条守的是数据，不是逻辑：`test_conflict_channel` 已经用合成图证明了机制正确，
    但机制正确不等于这一维在**同构坐标里**有判据力。全库只有一例非零时，
    极差就是那一例的值，任何微小差异都会被归一到满格（见 `MIN_SPAN` 的注释）。

    2026-11-13 之前正是这个状态：`conflict_share` 全库只有 1979 年英国一处非零 0.029。
    补上 1973 年英国（NUM 加班禁令 → 三日报工作制）后有两例，极差升到 0.077。
    """
    from core import analogue

    fps = [fp for fp in analogue.fingerprints(include_scenario=False) if fp.key in analogue.PHENOMENON]
    holders = sorted(fp.key for fp in fps if fp.values["conflict_share"] > 0)
    assert len(holders) >= 2, f"对峙维度只有一例支撑：{holders}"
    # 两例之外还得真的分布开：极差不过闸的话，这一维会被 MIN_SPAN 整体跳过，
    # 那「有支撑」就是名义上的。跳过是允许的，但必须意识到它没在起作用。
    span = analogue.feature_ranges(fps)["conflict_share"]
    if span <= analogue.MIN_SPAN:
        # 不报错：数据可能确实还没补齐。但要把事实说出来，别让报告继续声称它承重。
        print(f"    [注意] conflict_share 极差 {span:.3f} ≤ MIN_SPAN，该维在当前库中被跳过")


def test_geomap_selfcontained_and_complete() -> None:
    """沙盘地图四条底线：帧数、自包含、缺口披露、国家必有坐标。

    为什么这四条值得钉住：

    ① 帧数恒为 ``steps + 1``。帧 0 是「冲击前」，没有它读者分不清「本来就红」
       和「被打红的」。少一帧不会报错，只会让结论读反。
    ② 产物**不许出现任何外部地址**。这是「不接 Esri / OSM / 腾讯瓦片」的
       可执行版本——接底图最省事的路径就是贴一个 ``https://`` 瓦片 URL，
       而那一条 URL 同时踩合规与离线两个坑。断言比文档管用。
    ③ 未定位的节点必须**出现在产物里**，不能静默丢弃。丢一个点，读者看到的是
       「这个国家没受影响」，而事实是「我们不知道它在哪」。
    ④ 国家节点必须有首都坐标。公司/抽象节点允许缺，但国家缺就是数据缺口。
    """
    from core import geo_points, geomap

    # ① 合成场景：3 步 → 4 帧；帧 0 全零。
    # 坐标表用 ISO3（USA/CHN…），而 ``SAMPLE`` 用 ISO2——这不是笔误，是两个约定：
    # 引擎不关心 id 长什么样，地图才关心。所以这里单建一份，顺便钉住
    # 「id 与坐标表对不上时必须进 unmapped，不能静默落 (0,0)」。
    data = {
        "label": "地图冒烟",
        "nodes": [
            {"id": "USA", "label": "美国", "power": 95, "asset_multiplier": 2.0, "buffer_days": 90, "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "CHN", "label": "中国", "power": 88, "asset_multiplier": 2.5, "buffer_days": 85, "volatility": 0.2, "strategic_intent_group": 2},
            {"id": "NOWHERE", "label": "无坐标节点", "power": 40, "asset_multiplier": 1.5, "buffer_days": 30, "volatility": 0.2, "strategic_intent_group": 1},
        ],
        "edges": [{"source": "USA", "target": "CHN", "weight": 9, "type": "sanction"}],
    }
    scene = geomap.build_scene(data, GEOPOLITICS, shock="USA", steps=3, seed=7)
    assert len(scene.frames) == 4, f"帧数应为 steps+1，实际 {len(scene.frames)}"
    assert scene.frames[0].step == 0
    assert all(node.damage == 0.0 for node in scene.frames[0].nodes), "帧 0 不该有损害"
    assert scene.unmapped == ["NOWHERE"], scene.unmapped
    # 未定位的点绝不落在 (0, 0)——几内亚湾是一个真实位置，等于凭空造坐标
    assert all(not (abs(node.lat) < 1e-9 and abs(node.lon) < 1e-9) for frame in scene.frames for node in frame.nodes)

    page = geomap.render_html(scene)
    lowered = page.lower()
    # ② 自包含
    for token in ("http://", "https://", "//cdn", "arcgis", "openstreetmap", "map.qq.com"):
        assert token not in lowered, f"地图产物引用了外部资源：{token}"
    # ③ 缺口披露
    assert "NOWHERE" in page, "未定位节点没有出现在产物里"
    assert "未上图" in page, "未定位节点没有说明"

    # ④ 真实卡片：国家必有坐标；其余未定位的必须披露
    cards, _ = card_store.load_cards()
    assert cards, "卡片目录为空，无从校验"
    for key, real in geomap.scenes_from_cards(cards):
        rendered = geomap.render_html(real)
        for missing in real.unmapped:
            assert not geo_points.looks_like_country(missing), (
                f"{key}：国家节点 {missing} 没有首都坐标"
            )
            assert missing in rendered, f"{key}：未定位节点 {missing} 没有披露"


def test_buffer_kind_coverage() -> None:
    """七种缓冲口径里，**没有被检验过的必须登记在案**。

    现状：`cash_runway` 一次都没进过损害计算——它只映射到替代边（极性为负、
    传播时被 `step_node` 直接跳过）以及 `capital_flow` / `competition`
    （本库没有案例用这两种关系）。

    这不是靠读代码能看出来的，而是「口径名存在」与「口径被用到」的差别。
    把已知债务写进这里；**新增口径若也没被检验，这条会红**，
    逼着要么把它接上线，要么显式登记为债务。

    ★ 2026-11-13 的两次实测（都要记住，否则下一轮会重复走）：

    ① 先试过把 `trade` 边**整体**切到 `binding_import`。它确实被跑了（37 条边），
       但**跑的方式是错的**：2018 关税战卡的节点 `stock_days` 全是 0 ⇒ 一律走
       「仅金融」，美国被算成 17 天（外储 1200 亿 ÷ 月进口 2100 亿），于是该案例
       从「无区分」变成「有区分」。那是**用错口径换来的区分度**——关税战打的是
       市场准入，不是外汇不够。已收回成「只在卡片显式声明时使用」。

    ② 收回之后，`binding_import` 只出现在情景卡（`2026_hormuz_closure`）上，
       而 `buffer_coverage()` 只扫回测案例 ⇒ 它**从未进入任何被回测的损害计算**。
       所以它现在是一笔**登记在案的债务**，不是「已验证」。

    这一笔债务的性质要说清：它在霍尔木兹卡的六个进口国上**一次都没有 binding**
    （中国 70 天 vs 外储 365 天、印度 66 vs 353、韩国 130 vs 246、德美日因是储备
    货币国直接用物理）⇒ **它至今没有改变过任何一个数字**。
    这也是「加了机制」与「机制起了作用」的差别，两者必须分开陈述。
    """
    table = params_audit.buffer_coverage()
    known = {
        "import_cover",
        "cash_runway",
        "physical",
        "market_access",
        "tech_substitution",
        "approved_capacity",
        "approved_pipeline",
        "binding_import",
    }
    assert set(table) <= known, f"出现未登记的口径：{set(table) - known}"

    exercised = {kind for kind, row in table.items() if row["edges"] and row["fallback"] < row["edges"]}
    unexercised = known - exercised
    # binding_import 是债务：只用在情景卡，回测案例里一次没用到
    assert unexercised <= {"cash_runway", "approved_pipeline", "binding_import"}, unexercised

    # 债务要能区分「登记了但没接」与「接了却静默回落」。后者更糟：
    # 卡片声明了一个口径、节点给不出它的输入 ⇒ 引擎悄悄退回声明值，报告里只留一个
    # fallback。所以凡是**在卡片上被声明过**的口径，它的每条边的 target 都必须能算出值。
    #
    # 已知缺口登记在这里，**不因为「已知」就跳过检查**——只是不让它变成红灯。
    # 新出现的一律红。
    KNOWN_BUFFER_INPUT_GAPS = {
        # 7 条边声明 market_access，节点只有外储/月度进口（那是 import_cover 的输入）
        # ⇒ 缓冲一直回落成声明值。卡片 notes 自己承认了，但没有机器检查时看不出来。
        # 要修得先有「各国对欧出口占比」的实测数据，不是补个字段就行。
        ("2026_cbam_full_rollout", "market_access"),
    }
    loaded, _ = card_store.load_cards(include_draft=True)
    declared: dict[str, list[tuple[str, str]]] = {}
    for card in loaded:
        for relation in card.relations:
            if relation.buffer:
                declared.setdefault(relation.buffer, []).append((card.key, relation.target))
    unregistered: list[str] = []
    for kind, pairs in declared.items():
        if kind == "physical":
            # `physical` 的回落**是设计本身**：节点只声明 `buffer_days`
            # （"这家大概能撑 194 天"）而不填 `stock_days`，本来就该用声明值。
            # 实测：1973 卡的荷兰就是这种形态（`stock_days` 为空、`buffer_days: 194`）。
            # 要求它有 `stock_days` 等于要求「观测值」必填，那会把合法输入判成缺陷。
            continue
        for key, target in pairs:
            card = next(c for c in loaded if c.key == key)
            actor = next((a for a in card.actors if a.id == target), None)
            if actor is None:
                continue
            if derive.compute(kind, actor.attrs) is None:
                if (key, kind) in KNOWN_BUFFER_INPUT_GAPS:
                    continue
                unregistered.append(f"{key}/{target}: buffer={kind} 算不出输入")
    assert not unregistered, (
        "以下边声明了缓冲口径、节点却给不出输入（引擎会静默回落成声明值）：\n  "
        + "\n  ".join(sorted(set(unregistered)))
        + f"\n已知缺口（登记在 KNOWN_BUFFER_INPUT_GAPS）：{sorted(KNOWN_BUFFER_INPUT_GAPS)}"
    )

    # `binding_import` 至少要在情景卡上被真的声明过，否则这个口径就是死代码
    assert declared.get("binding_import"), (
        "没有任何卡片声明 buffer: binding_import —— 那它就是一段死代码，应当删除或接上线"
    )

    # `physical` 的回落必须看得见：库里仍有一批边回落成声明默认值。
    # 这条不钉具体数字（卡片会变），只钉「回落不是零」——否则回落机制一旦被改成静默，
    # 这张表会假装全绿。
    assert table["physical"]["fallback"] > 0


def test_compare() -> None:
    outcomes = run_comparison(SAMPLE, MACRO, "TW", 6, 42)
    assert len(outcomes) == 5
    assert {outcome.key for outcome in outcomes} == {"fixed", "economic", "expectation", "sir", "threshold"}
    assert all(0 <= outcome.max_damage <= 100 for outcome in outcomes)
    assert all(outcome.depth >= 1 for outcome in outcomes)

    again = run_comparison(SAMPLE, MACRO, "TW", 6, 42)
    assert [outcome.avg_damage for outcome in outcomes] == [outcome.avg_damage for outcome in again]
    assert verdict(outcomes)
    assert set(outcomes[0].as_row()) == {
        "传导模型", "受创节点", "已出清", "级联深度", "全网平均折损%", "最大折损%", "受损前三"
    }
    # 震中不参与"受损前三"（它按定义必然折损）
    assert all(name != "源" for name, _ in outcomes[0].top)


def test_accumulate_hits_is_off_by_default_and_effective_when_on() -> None:
    """「累计命中」开关：默认必须关，打开必须真的起作用，震中永不累计。

    背景（2026-11-19）：准入类的伤害被两处乘法封顶——`impact≈0.25`、
    每次只折 `0.5×impact`，而且**一命中就离场**（status→AFFECTED 后 step_node 直接 return），
    于是单节点上限只有 12.5%。修法是把「一步的流量撞几个月的存量缓冲」
    改成按窗口累计。实测四条验收线里两条不达标（准入 0.789<0.85、全库 0.745<0.80），
    因此**默认保持关闭**，开关留着以便日后重标后复测。

    这个测试钉三件事：
      1. 默认关闭 —— 否则「20 个案例的读数被静默改掉」；
      2. 打开后确实改变读数 —— 否则开关是死代码，下次重标会以为"改过了"；
      3. 震中（CRISIS）永不累计 —— 否则「谁在施压」会被算成「谁在挨打」。
    """
    from core import backtest as bt
    from core import transmission as tx
    from core.engine import StrategicSandboxModel

    assert tx.EconomicCascade.accumulate_hits is False, "累计命中默认必须是关闭的"

    case = next(c for c in bt.load_cases() if c.key == "2014_russia_food_ban")
    before = bt.evaluate_case(case, "economic", (7,))
    try:
        tx.EconomicCascade.accumulate_hits = True
        after = bt.evaluate_case(case, "economic", (7,))
        assert after.mean_damage != before.mean_damage, "打开开关后读数没变——开关是死代码"
    finally:
        tx.EconomicCascade.accumulate_hits = False

    # 震中判据：CRISIS 不参与累计，即使开关打开
    model = StrategicSandboxModel(
        case.graph, case.profile, shock_target=case.epicenter, seed=1,
        transmission_key="economic", step_days=case.step_days,
    )
    model.run(1)
    agent = model.agents[case.epicenter]
    try:
        tx.EconomicCascade.accumulate_hits = True
        assert model.transmission.can_take_damage(agent) is False, "震中被允许继续承受冲击"
    finally:
        tx.EconomicCascade.accumulate_hits = False


def test_dimensions() -> None:
    """参数四要素：量纲/单位必须在，且经济公式对缓冲单调、折损有上限。"""
    for profile in (GEOPOLITICS, MACRO, MICRO):
        names = {item.name for item in profile.node_fields}
        assert {"asset_multiplier", "buffer_days", "volatility"} <= names
        for item in profile.node_fields:
            assert item.unit and item.dimension, f"{profile.key}.{item.name} 缺少量纲或单位"
        multiplier = next(item for item in profile.node_fields if item.name == "asset_multiplier")
        assert multiplier.slider_min >= 1.0  # 权益乘数不可能小于 1

    def damage_with(buffer_days: int) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 200,
                 "volatility": 0.2, "strategic_intent_group": 1},
                {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.5, "buffer_days": buffer_days,
                 "volatility": 0.3, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "T", "weight": 10, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
        model.run(6)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    rich, poor = damage_with(300), damage_with(5)
    assert rich < poor, (rich, poor)
    assert 0 < poor <= 50.0, poor  # 折损上限 50%

    # 旧卡片字段名（leverage / inventory）可通过别名读取
    legacy = {
        "nodes": [{"id": "A", "label": "甲", "power": 90, "leverage": 2.4, "inventory": 45,
                   "volatility": 0.2, "strategic_intent_group": 1}],
        "edges": [],
    }
    agent = StrategicSandboxModel(legacy, MACRO, seed=1).agents["A"]
    assert agent.asset_multiplier == 2.4 and agent.buffer_days == 45
    assert agent.volatility == 0.2


def test_derivations() -> None:
    from core import derive

    # 物理口径 vs 金融口径：两者互不挪用
    observed = derive.compute("physical", {"stock_days": 45})
    assert observed and observed.basis == "observed" and observed.value == 45
    assert derive.compute("physical", {"stock_days": 0}) is None
    computed = derive.compute("import_cover", {"stock_days": 45, "reserves_usd_bn": 12.0, "monthly_import_usd_bn": 3.0})
    assert computed and computed.basis == "computed" and computed.value == 120.0
    assert "30 × 外储" in computed.formula
    assert derive.compute("import_cover", {}) is None
    assert derive.compute("cash_runway", {"cash_usd_bn": 30.0, "daily_opex_usd_bn": 1.0}).value == 30.0

    # 引擎：buffer_days 由输入计算，并留下计算记录
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 10,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.5,
             "reserves_usd_bn": 12.0, "monthly_import_usd_bn": 3.0,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "trade"}],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    agent = model.agents["T"]
    assert agent.buffer_days == 120  # 30 × 12 ÷ 3，覆盖了声明的 10 天
    assert agent.derivations["buffer_days"]["basis"] == "computed"
    assert agent.derivations["buffer_days"]["inputs"]["reserves_usd_bn"] == 12.0

    # 卡片：编译时同样计算，并把过程写进 provenance
    card = next(item for item in card_store.load_cards()[0] if item.key == "1973_oil_crisis")
    assert card.derivations
    graph = card_store.compile_graph(card, card.profile)
    assert graph["derivations"]
    jpn = next(node for node in graph["nodes"] if node["id"] == "JPN")
    # 2026-11-13：`trade` 边试过整体切到 `binding_import`（库存 vs 外储取小），
    # 后来收回了——因为它对 2018 关税战这类**非外汇冲击**是错的口径
    # （见 `test_buffer_kind_coverage` 的说明）。所以卡片级默认仍是 `import_cover`，
    # 这里断言的是「外储覆盖算得出来」，而不是「取小取到了哪个」。
    assert 100 <= jpn["buffer_days"] <= 130, jpn  # 30 × 12.2 ÷ 3.19 ≈ 115
    record = next(d for d in graph["derivations"] if d["entity"] == "JPN" and d["field"] == "buffer_days")
    assert record["basis"] == "computed", record
    assert record["inputs"]["reserves_usd_bn"] == 12.2, record
    sandbox = card_store.as_sandbox_data(card, card.profile)
    assert sandbox["provenance"]["derivations"]


def test_buffer_policy() -> None:
    """同一条边上，缓冲口径随关系类型切换：物理断供看库存，金融信用看外储。"""
    base = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 200,
             "stock_days": 5, "volatility": 0.2, "reserves_usd_bn": 120.0, "monthly_import_usd_bn": 20.0,
             "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 200,
             "stock_days": 5, "volatility": 0.3, "reserves_usd_bn": 120.0, "monthly_import_usd_bn": 20.0,
             "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "sanction"}],
    }

    def run_with(edge_type: str, stock_days: int, buffer_kind: str | None = None) -> dict:
        data = copy.deepcopy(base)
        data["nodes"][1]["stock_days"] = stock_days
        data["edges"][0]["type"] = edge_type
        if buffer_kind:
            data["edges"][0]["buffer"] = buffer_kind
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
        model.run(3)
        return model.agents["T"].buffer_used

    # 实物断供（边声明 physical）→ 用库存天数
    physical = run_with("sanction", 5, buffer_kind="physical")
    assert physical["kind"] == "physical" and physical["basis"] == "observed", physical
    assert physical["days"] == 5

    # 同盟（金融信用）→ 用外储覆盖 30 × 120 ÷ 20 = 180 天
    financial = run_with("alliance", 5)
    assert financial["kind"] == "import_cover" and financial["days"] == 180.0, financial

    # 没有库存数据 → 物理口径回落声明值，并把 basis 标为 fallback
    fallback = run_with("sanction", 0, buffer_kind="physical")
    assert fallback["kind"] == "physical" and fallback["basis"] == "fallback", fallback
    assert fallback["days"] == 180.0  # 声明值来自外储派生

    # 库存越低，物理缓冲越弱 → 折损更高
    def damage_for(stock_days: int) -> float:
        data = copy.deepcopy(base)
        data["nodes"][1]["stock_days"] = stock_days
        data["edges"][0]["buffer"] = "physical"
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
        model.run(3)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    assert damage_for(5) > damage_for(120)

    # 档案策略（不声明 buffer 时）：sanction 必须走 market_access，不是 physical。
    # 变异 ③ 把 profiles 里的 ("sanction", "market_access") 改成 physical 时，
    # 上面所有断言都不动（它们全部显式声明了 buffer）——2026-11-13 实测漏抓。
    policy = run_with("sanction", 5)
    assert policy["kind"] == "market_access", policy

    # 同上，但把 market_access 的两个输入填上，钉住它是「算出来的」而不是回落：
    # 30 × (1 − 0.50) × (6 − 1) × 0.12 = 9.0 天
    data = copy.deepcopy(base)
    data["nodes"][1].update({"export_markets": 6, "export_to_shock_share": 0.50})
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
    model.run(3)
    used = model.agents["T"].buffer_used
    assert used["kind"] == "market_access" and used["basis"] == "computed", used
    assert abs(used["days"] - 9.0) < 0.01, used


def test_access_buffer_uses_approved_pipeline() -> None:
    """准入型冲击可以、也必须用「已批容量」当缓冲。

    这个组合原先表达不了：`_derive_kind` 看到 `approved_capacity` 就判
    `regulatory_cost`，所以准入型只能退到 `market_access`——而它的公式
    （30×(1−占比)×(市场数−1)×0.12）是给国家级出口市场标定的，企业只有 3–60 个
    辖区 ⇒ 1–100 天，缓冲小于一步的节点直接顶到 `min_margin`、并列丢序
    （2026-11-13 实测：准入卡前两名并列 95%）。

    `approved_pipeline` 与 `approved_capacity` 公式相同，但映射到 `access`：
    **口径不等于类型**，收费与关掉市场用的是同一个物理量。
    """
    cards, _ = card_store.load_cards(include_draft=True)

    # 合成：把一张准入型卡的边换成 approved_pipeline，类型必须仍是 access。
    # 这证明「口径不等于类型」——同一个物理量（已批容量）被收费打是成本型，
    # 被关掉市场打才是准入型。（不能用 2026_datacenter_backlash 做源：它有卡片级
    # regulatory_cost，规则 1 会先命中，换成什么口径都还是 regulatory_cost。）
    source = next(card for card in cards if card.key.startswith("2019_china"))
    assert source.impact_kind == "access", source.impact_kind
    payload = copy.deepcopy(source.to_payload())
    for relation in payload["relations"]:
        if relation.get("buffer"):
            relation["buffer"] = "approved_pipeline"
    assert not card_store.validate(payload)[0], card_store.validate(payload)[0]
    switched = card_store._card_from_payload(payload, None, (), ())
    assert switched.impact_kind == "access", switched.impact_kind

    # 图上跑真实卡：缓冲必须是算出来的，不能回落声明值。
    # （2019 集采卡填的是 export_markets，没有 approved_capacity_share，
    #   换成这个口径会静默 fallback —— 那正是本轮要修的病，见卡片校验里的告警。）
    moratorium = next(card for card in cards if card.key == "2026_datacenter_moratorium")
    specs = {relation.buffer for relation in moratorium.relations if relation.buffer}
    assert specs == {"approved_pipeline"}, specs
    assert moratorium.impact_kind == "access", moratorium.impact_kind

    graph = card_store.compile_graph(moratorium, moratorium.profile)
    model = StrategicSandboxModel(
        graph, moratorium.profile, shock_target=moratorium.epicenter,
        seed=7, transmission_key="expectation", step_days=moratorium.step_days,
    )
    model.run(moratorium.steps)
    used = [agent.buffer_used for agent in model.agents.values() if agent.buffer_used]
    assert used, "没有任何节点被命中，这条守卫等于没测"
    assert all(item["kind"] == "approved_pipeline" for item in used), used
    assert all(item["basis"] == "computed" for item in used), used


def test_asset_multiplier_has_no_meaning_for_states() -> None:
    """国家没有「净资产」，权益乘数**不得**参与国家尺度的敞口计算。

    判据必须是「改值看结果」，不能是「读代码看见 country_scale」：
    `asset_multiplier` 仍然留在卡上（企业尺度还要用），所以 grep 不出它是死的。

    2026-11-13 之前它一律乘进 `exposure = depth × multiplier`，于是谁填的数大谁受损重：
    2026 霍尔木兹案例里中国靠 `asset_multiplier = 2.6`（全卡最高）从账单第 4 升到第 1，
    而真实宏观杠杆率最高的日本在卡上反而是最低的 2.2。撤掉后印度回到第 1。

    两个方向都要断言：国家尺度**必须不动**，企业尺度**必须动**。
    只断前面那条的话，把字段整个删掉也能过——而企业尺度上是该用它的。
    """
    def damage_by_scale(case_key: str, mult: float) -> dict[str, float]:
        case = next(c for c in backtest.load_cases() if c.key == case_key)
        graph = copy.deepcopy(case.graph)
        for node in graph["nodes"]:
            value = node.get("asset_multiplier")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                node["asset_multiplier"] = float(value) * mult
        sim = StrategicSandboxModel(
            graph, case.profile, shock_target=case.epicenter, seed=7,
            transmission_key="expectation", step_days=case.step_days,
        )
        sim.run(case.steps)
        return {row["id"]: round(row["damage_pct"], 9) for row in sim.damage_report()}

    # 国家尺度（1973 石油危机，macro）：乘数 ×0.5 与 ×1.5 结果必须逐字相同
    country_low = damage_by_scale("1973_oil_crisis", 0.5)
    country_high = damage_by_scale("1973_oil_crisis", 1.5)
    moved = {k: (country_low[k], country_high[k]) for k in country_low if country_low[k] != country_high[k]}
    assert not moved, f"国家尺度上 asset_multiplier 仍在影响结果：{moved}"

    # 企业尺度（2013 光伏，micro）：必须仍然生效，否则等于把字段删了
    firm_low = damage_by_scale("2013_eu_china_solar_undertaking", 0.5)
    firm_high = damage_by_scale("2013_eu_china_solar_undertaking", 1.5)
    assert firm_low != firm_high, (
        "企业尺度上 asset_multiplier 已经没有影响了 —— 权益乘数在企业上是有定义的，"
        "不能连它一起撤掉"
    )


def test_domestic_pass_through_discounts_the_bill_channel() -> None:
    """`domestic_pass_through` 必须真的折减账单通道，且**默认 1.0 不折减**。

    两件事都要钉。只钉「填 0.5 会变小」是不够的：一个把默认值改成 0.7 的实现同样能过，
    而它会**静默压掉全部 12 个史料案例的账单损失**——那些卡一张都没填这个字段。

    这个字段存在的理由是 2026 霍尔木兹的样本外检验：模型原来算的是「世界价格涨了多少」，
    而伤人的是「国内价格涨了多少」。中国发改委明示「对成品油价格实施调控，汽油价格
    远小于国际油价涨幅」，10 月 CPI 只有 0.7%；印度靠财政补贴吸收。
    """
    def price_damage(pass_through: float | None) -> float:
        node = {
            "id": "T", "label": "进口国", "power": 80, "control": 10,
            "asset_multiplier": 1.5, "buffer_days": 60, "volatility": 0.3,
            "commodity_import_share": 0.04, "strategic_intent_group": 2,
        }
        if pass_through is not None:
            node["domestic_pass_through"] = pass_through
        data = {
            "nodes": [node],
            "edges": [],
            "price_shock": {"multiple": 2.0, "caliber": "annual_avg"},
        }
        sim = StrategicSandboxModel(data, MACRO, shock_target="T", seed=1)
        # 只跑价格结算，不跑级联：要测的是这条通道本身，不是叠加后的结果
        sim.transmission.settle_prices(sim)
        return sim.agents["T"].price_damage

    full = price_damage(None)              # 不填 ⇒ 默认 1.0（完全传导）
    explicit_full = price_damage(1.0)      # 显式填 1.0 ⇒ 与不填逐字相同
    half = price_damage(0.5)

    assert full > 0.0, "价格通道没有产生损失，后续断言都没有意义"
    assert abs(full - explicit_full) < 1e-12, (
        f"默认值不是 1.0：不填={full}，显式填 1.0={explicit_full} —— "
        "默认值一旦偏离 1.0，没填这一列的历史案例会被静默改数"
    )
    assert abs(half - full * 0.5) < 1e-12, (
        f"传导率 0.5 没有把损失折半：full={full}，half={half}"
    )


def test_terms_of_trade_is_not_discounted_by_pass_through() -> None:
    """多付的钱不随国内传导率变小：压价换的是承担者，不是损失大小。

    这条守卫钉的是 2026-11-14 的一次口径修正。改之前 ``power`` 读的是
    ``price_damage = share × (bill−1) × pt``，等于说「中国把成品油零售价按住 ⇒
    国民损失降 60%」。**美元按世界价格付出去的分文不少**，压价只是把负担从居民
    转给财政（补贴）与炼厂（限价亏损）。旧口径下中国 1.21% 里有一半来自
    「把自己的价格伤害按住」，而财政那条通道模型压根没有 ⇒ 用缺失的通道换更低的读数。

    现在拆成两个量，各喂一根轴：

        terms_of_trade = share × (bill − 1)              ← 进 power（GDI 轴）
        price_damage   = terms_of_trade × pt             ← 只喂 CPI 轴

    **必须同时断言三件事**，少一件就抓不住方向相反的实现：
    ① `pt` 变了 `terms_of_trade` 逐字不变 ② `power` 也逐字不变（这是真正的靶子）
    ③ `price_damage` 跟着 `pt` 等比变（否则「拆开了」可能只是把 pt 丢掉了）
    """
    def settle(pass_through: float) -> tuple[float, float, float]:
        node = {
            "id": "T", "label": "进口国", "power": 80, "control": 10,
            "asset_multiplier": 1.5, "buffer_days": 60, "volatility": 0.3,
            "commodity_import_share": 0.04, "strategic_intent_group": 2,
            "domestic_pass_through": pass_through,
        }
        data = {
            "nodes": [node],
            "edges": [],
            "price_shock": {"multiple": 2.0, "caliber": "annual_avg"},
        }
        sim = StrategicSandboxModel(data, MACRO, shock_target="T", seed=1)
        sim.transmission.settle_prices(sim)
        agent = sim.agents["T"]
        return agent.terms_of_trade, agent.price_damage, agent.power

    tot_full, price_full, power_full = settle(1.0)
    tot_half, price_half, power_half = settle(0.25)

    assert tot_full > 0.0, "价格通道没有产生贸易条件损失，后续断言都没有意义"
    assert abs(tot_full - tot_half) < 1e-12, (
        f"国内传导率折减了「多付的钱」：pt=1.0 时 {tot_full}，pt=0.25 时 {tot_half} —— "
        "压价只改承担者（财政/炼厂），不改变按世界价格付出去的美元"
    )
    assert abs(power_full - power_half) < 1e-12, (
        f"国内传导率改动了 power：pt=1.0 时 {power_full}，pt=0.25 时 {power_half} —— "
        "power 必须读 terms_of_trade，读 price_damage 就是让缺失的财政通道冒充减损"
    )
    assert abs(price_half - tot_full * 0.25) < 1e-12, (
        f"传导率没有作用在价格轴上：pt=0.25 得到 {price_half}，应为 {tot_full * 0.25} —— "
        "拆开之后 pt 不能变成不生效"
    )


def test_binding_import_respects_reserve_currency() -> None:
    """储备货币发行国不适用「外储耗尽」这条约束。

    实测数据（2026）：美国外储 2520 亿美元、月进口 2830 亿 ⇒ 公式给出 27 天，
    **比它自己的战略储备 45 天还短**。若「两条约束取小」照算，美国会被判成比日本
    （190 天）更脆弱——荒谬的来源不是数据错，是口径不适用：美元付账，汇率会动，
    但不存在「外储见底付不出钱」这一天。

    同参数下把标记去掉，结论必须反过来（金融先到、天数更短）。只断前一半的话，
    一个「永远返回物理值」的实现也能过，而那等于把这个口径写死成 physical。
    """
    base = {
        "stock_days": 45,
        "reserves_usd_bn": 252,
        "monthly_import_usd_bn": 283,
    }
    issuer = derive.compute("binding_import", {**base, "reserve_currency_issuer": 1})
    assert issuer is not None
    assert issuer.value == 45, issuer.value
    assert issuer.inputs["finance_na"] == "reserve_currency", issuer.inputs
    assert "finance_days" not in issuer.inputs, issuer.inputs

    non_issuer = derive.compute("binding_import", {**base, "reserve_currency_issuer": 0})
    assert non_issuer is not None
    assert non_issuer.inputs["binding_constraint"] == "finance", non_issuer.inputs
    assert non_issuer.value < 45, non_issuer.value  # 252 ÷ 283 × 30 ≈ 27 天

    # 没有库存数据时，非储备货币国只能用金融口径（而不是返回 None 让上层回落）
    assert derive.compute("binding_import", {k: v for k, v in base.items() if k != "stock_days"}) is not None


def test_buffer_input_warning_only_flags_live_dimensions() -> None:
    """「声明了口径却算不出来」的告警必须只报真正的缺陷。

    这条告警的价值全在信噪比。首次实现时对**每个** relation 的两端都报，
    结果 1973 / 2013 / 2019 / 2026 四张卡各报一两条，全是噪声：
    震中节点（EC / NHSA / US_LOCAL）是冲击的**发出方**，本来就不需要缓冲；
    `physical` 的回落**是设计**（节点只写 `buffer_days`，不填库存观测）。
    一条每次都响、响的都是假事的告警，等价于没有——读的人会学会跳过它。
    """
    cards, _ = card_store.load_cards(include_draft=True)

    # ① physical：只给 buffer_days 是合法输入，删掉库存观测不该报警。
    base = copy.deepcopy(next(c for c in cards if c.key == "1973_oil_crisis").to_payload())
    for relation in base["relations"]:
        relation["buffer"] = "physical"
    for actor in base["actors"]:
        actor.pop("stock_days", None)
    _, warnings = card_store.validate(base)
    assert not [w for w in warnings if "buffer" in w], warnings

    # ② 震中（冲击发出方）缺口径输入不该报警——它没有缓冲是角色使然。
    other = copy.deepcopy(next(c for c in cards if c.key == "2026_datacenter_moratorium").to_payload())
    epicenter = other["epicenter"]
    assert any(r["source"] == epicenter for r in other["relations"]), "需要有以震中为源头的边才测得到"
    _, warnings = card_store.validate(other)
    assert not [w for w in warnings if "buffer" in w], warnings

    # ③ 受损方缺输入 ⇒ 必须报警，而且要点名是哪个节点。这是这条告警存在的唯一理由。
    victim = other["relations"][0]["target"]
    for actor in other["actors"]:
        if actor["id"] == victim:
            actor.pop("approved_capacity_share", None)
    _, warnings = card_store.validate(other)
    flagged = [w for w in warnings if "buffer" in w]
    assert flagged, "受损方缺输入却不报警，这条告警等于没写"
    assert victim in flagged[0] and "approved_pipeline" in flagged[0], flagged


def test_time_horizon() -> None:
    """时间尺度显式化：同一步数，步长越短 → 单次冲击折算的期间损失越小。"""
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 120,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 120,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "trade"}],
    }

    def damage_at(step_days: int) -> float:
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5, step_days=step_days)
        model.run(8)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    short, long = damage_at(30), damage_at(365)
    assert 0 < short < long <= 50, (short, long)
    # 步长写进模型，用于复现与展示
    assert StrategicSandboxModel(data, MACRO, seed=1, step_days=30).step_days == 30

    # 卡片声明的步长会一路传到回测案例
    oil = next(card for card in card_store.load_cards()[0] if card.key == "1973_oil_crisis")
    assert oil.step_days == 40
    assert backtest.card_to_case(oil).step_days == 40


def test_market_access_buffer() -> None:
    """关税型冲击看市场准入；边声明可覆盖档案默认策略。"""
    from core import derive

    wide = derive.compute("market_access", {"export_markets": 25, "export_to_shock_share": 0.05})
    narrow = derive.compute("market_access", {"export_markets": 8, "export_to_shock_share": 0.5})
    assert wide and narrow
    assert wide.value > narrow.value  # 市场越多、对冲击源依赖越低 → 缓冲越大
    assert derive.compute("market_access", {"export_markets": 0, "export_to_shock_share": 0.2}) is None
    assert derive.TRANSFER_EFFICIENCY > 0

    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 120,
             "stock_days": 10, "export_markets": 20, "export_to_shock_share": 0.5,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 120,
             "stock_days": 10, "export_markets": 20, "export_to_shock_share": 0.5,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "sanction"}],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    model.run(6)
    used = model.agents["T"].buffer_used
    assert used["kind"] == "market_access", used
    # 30 × (1-0.5) × (20-1) × 0.12 = 34.2 天
    assert abs(used["days"] - 34.2) < 0.5, used

    # 同一条边改成实物库存口径 → 用 stock_days
    physical = copy.deepcopy(data)
    physical["edges"][0]["buffer"] = "physical"
    model = StrategicSandboxModel(physical, MACRO, shock_target="S", seed=5)
    model.run(6)
    assert model.agents["T"].buffer_used["kind"] == "physical"
    assert model.agents["T"].buffer_used["days"] == 10

    # 非法口径在卡片校验阶段就被拒绝
    card_payload = copy.deepcopy(card_store.load_cards()[0][0].to_payload())
    card_payload["relations"][0]["buffer"] = "nonsense"
    assert any("buffer 非法" in issue for issue in card_store.validate(card_payload)[0])


def test_substitution() -> None:
    """替代边：一方受创时另一方获益，且替代边本身不传损害。"""
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 120,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "A", "label": "受损方", "power": 80, "asset_multiplier": 2.0, "buffer_days": 30,
             "volatility": 0.3, "strategic_intent_group": 2},
            {"id": "B", "label": "承接方", "power": 60, "asset_multiplier": 2.0, "buffer_days": 200,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [
            {"source": "S", "target": "A", "weight": 10, "type": "sanction"},
            {"source": "A", "target": "B", "weight": 8, "type": "substitute"},
        ],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    model.run(5)
    rows = {row["id"]: row for row in model.damage_report()}

    assert rows["A"]["damage_pct"] > 0, rows["A"]           # 依赖方受损
    assert rows["B"]["gain_pct"] > 0, rows["B"]             # 替代方获益
    assert rows["B"]["damage_pct"] == 0, rows["B"]          # 未被传染
    assert model.agents["B"].power > model.agents["B"].initial_power
    assert model.agents["B"].damage_factor == 1.0           # 替代边不传损害
    assert model.agents["B"].gain <= model.transmission.max_gain

    # 回测：受益方命中（2018 的越南/墨西哥、2022 的美挪卡、2023 的南非）
    report = backtest.run()
    scores = {score.case_key: score for score in report.scores if score.model_key == "economic"}
    assert scores["2018_trade_war"].benefit_overlap == 1.0, scores["2018_trade_war"].model_gainers
    assert set(scores["2018_trade_war"].model_gainers) == {"VNM", "MEX"}
    # 2022：三个替代供给方都应被判为受益（震中俄罗斯自己也会因涨价获益，排在其后）
    assert {"USA", "NOR", "QAT"} <= set(scores["2022_europe_energy"].model_gainers)
    assert scores["2022_europe_energy"].benefit_overlap == 1.0
    assert scores["2023_red_sea_shipping"].benefit_overlap == 1.0
    assert report.benefit_scores()


def test_scarcity_rent() -> None:
    """价格机制 + 时序：震中先受损，延迟若干步后靠涨价回补；替代边可带租金。"""
    data = {
        "nodes": [
            {"id": "S", "label": "产油国", "power": 58, "asset_multiplier": 1.0, "buffer_days": 300,
             "volatility": 0.5, "strategic_intent_group": 1},
            {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 30,
             "volatility": 0.4, "strategic_intent_group": 2},
            {"id": "B", "label": "同行供给方", "power": 60, "asset_multiplier": 1.2, "buffer_days": 280,
             "volatility": 0.5, "strategic_intent_group": 1},
        ],
        "edges": [
            {"source": "S", "target": "A", "weight": 10, "type": "trade"},
            {"source": "S", "target": "B", "weight": 6, "type": "substitute", "rent": 0.4},
        ],
        "epicenter_rent": {"after_steps": 2, "rate": 0.6},
    }
    early = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    early.run(1)
    assert early.agents["S"].gain == 0.0  # 窗口之前没有租金

    late = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    late.run(6)
    rent = late.agents["S"].gain
    assert rent > 0, late.agents["S"].gain
    # 震中受损但被租金回补：净损失小于 30% 的初始冲击
    shock_loss = 1 - late.agents["S"].power / late.agents["S"].initial_power
    assert 0 <= shock_loss < 0.3, shock_loss
    assert late.agents["S"].power > late.agents["S"].initial_power * 0.7

    # 替代边带 rent：同行供给方既抢份额也吃租金
    peer = late.agents["B"]
    assert peer.gain > 0
    volume_only = copy.deepcopy(data)
    volume_only["edges"][1].pop("rent")
    no_rent = StrategicSandboxModel(volume_only, MACRO, shock_target="S", seed=5)
    no_rent.run(6)
    assert peer.gain > no_rent.agents["B"].gain


def test_rent_decay() -> None:
    """「先亏、后赚、再回落」：租金在 decay_after 之后按几何衰减。"""
    base = {
        "nodes": [
            {"id": "S", "label": "供给方", "power": 70, "asset_multiplier": 1.2, "buffer_days": 200,
             "volatility": 0.4, "strategic_intent_group": 1},
            {"id": "A", "label": "需求方", "power": 90, "asset_multiplier": 2.0, "buffer_days": 25,
             "volatility": 0.4, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
        "epicenter_rent": {"after_steps": 1, "rate": 0.8, "decay_after": 3, "decay_rate": 0.5},
    }

    def gain_at(steps: int, data=None) -> float:
        model = StrategicSandboxModel(data or base, MACRO, shock_target="S", seed=5)
        model.run(steps)
        return model.agents["S"].gain

    peak = max(gain_at(steps) for steps in (2, 3))
    late = gain_at(8)
    assert peak > 0
    assert late < peak * 0.6, (late, peak)  # 衰减段生效

    # 不配 decay_after 时不衰减（收益只随下游损失变化）
    no_decay = copy.deepcopy(base)
    no_decay["epicenter_rent"] = {"after_steps": 1, "rate": 0.8}
    assert gain_at(8, no_decay) >= gain_at(3, no_decay) - 1e-9

    # 卡片校验：decay_after 不能早于 after_steps
    payload = copy.deepcopy(next(card for card in card_store.load_cards()[0] if card.epicenter_rent).to_payload())
    payload["epicenter_rent"]["decay_after"] = 0
    payload["epicenter_rent"]["after_steps"] = 2
    assert any("decay_after" in issue for issue in card_store.validate(payload)[0])


def test_net_import_cover() -> None:
    """转口经济体用净进口做分母，避免把"进来再出去"算成消耗。"""
    from core import derive

    gross = derive.compute("import_cover", {"reserves_usd_bn": 70.0, "monthly_import_usd_bn": 58.0})
    net = derive.compute(
        "import_cover",
        {"reserves_usd_bn": 70.0, "monthly_import_usd_bn": 58.0, "monthly_re_export_usd_bn": 30.0},
    )
    assert gross and net
    assert net.value > gross.value * 1.5  # 净进口 28 → 缓冲显著上升
    assert net.inputs["net_monthly_import_usd_bn"] == 28.0
    assert "再出口" in net.formula

    # 再出口给到与进口相等时，分母有下限保护，不会算出无穷大
    extreme = derive.compute(
        "import_cover",
        {"reserves_usd_bn": 70.0, "monthly_import_usd_bn": 58.0, "monthly_re_export_usd_bn": 58.0},
    )
    assert extreme and extreme.value <= 30 * 70 / (58 * 0.1)

    # 卡片里荷兰已按净进口重算
    nl = next(card for card in card_store.load_cards()[0] if card.key == "2022_europe_energy")
    actor = next(item for item in nl.actors if item.id == "NLD")
    assert actor.attrs.get("monthly_re_export_usd_bn") == 300.0
    assert actor.attrs["buffer_days"] > 300


def test_geographic_risk() -> None:
    """地理邻近风险放大同等冲击；默认 0 时行为不变。"""
    def damage_for(risk: float) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "源", "power": 90, "asset_multiplier": 1.5, "buffer_days": 150,
                 "volatility": 0.2, "strategic_intent_group": 1},
                {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 150,
                 "volatility": 0.3, "geographic_risk": risk, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "T", "weight": 9, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
        model.run(6)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    assert damage_for(0.0) > 0
    assert damage_for(0.5) > damage_for(0.0)
    assert damage_for(1.0) > damage_for(0.5)

    # 卡片里波兰的地缘风险已落盘（2022 案例的修正依据）
    poland = next(
        actor
        for card in card_store.load_cards()[0]
        if card.key == "2022_europe_energy"
        for actor in card.actors
        if actor.id == "POL"
    )
    assert poland.attrs["geographic_risk"] == 0.5


def test_mass_vs_control() -> None:
    """体量与控制力分离：小体量 + 高控制力同样能造成重创。"""
    def damage_with(control: int, mass: int = 50) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "卡口方", "power": mass, "control": control,
                 "asset_multiplier": 1.2, "buffer_days": 200, "volatility": 0.3,
                 "strategic_intent_group": 1},
                {"id": "A", "label": "依赖方", "power": 90, "asset_multiplier": 2.0,
                 "buffer_days": 60, "volatility": 0.3, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
        model.run(4)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "A")

    # 同样体量，控制力决定打击强度
    assert damage_with(60) > damage_with(10)
    # 体量小但控制力高 → 仍能打出可观伤害（1973 沙特、2011 瑞萨的情形）
    powerful_small = damage_with(60, mass=5)
    weak_large = damage_with(10, mass=95)
    assert powerful_small > weak_large, (powerful_small, weak_large)

    # 未声明 control 时沿用 power（向后兼容）
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 80, "asset_multiplier": 1.2, "buffer_days": 200,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "A", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 60,
             "volatility": 0.2, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "A", "weight": 8, "type": "trade"}],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
    assert model.agents["S"].control == 80


def test_price_channel() -> None:
    """价格通道 = 进口账单占 GDP × (账单倍数 − 1)；自给率与指数化都不该进入这个乘积。

    账单倍数 = m^(1+ε)，ε 是短边进口需求弹性（`import_demand_elasticity`）。
    ε 在这里**写成字面量 0.08** 而不是引用常量：这个数的唯一依据是文献区间
    （Cooper 2003 石油 −0.024…−0.109；Andersen et al. 2011 天然气工业 −0.06…−0.18），
    改它必须同时改注释与报告，所以让它在测试里也硬一次。
    """
    def run(share: float, indexation: float, multiple: float, self_suff: float = 0.0):
        data = {
            "nodes": [
                {"id": "S", "label": "出口国", "power": 60, "control": 30, "asset_multiplier": 1.0,
                 "buffer_days": 300, "volatility": 0.3, "strategic_intent_group": 1},
                {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 400,
                 "volatility": 0.2, "commodity_import_share": share, "indexation": indexation,
                 "self_sufficiency": self_suff, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
            "price_shock": {"multiple": multiple},
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
        model.run(2)
        return model.agents["A"]

    # 手算：1.5% × (4^0.92 − 1) = 5.37%。指数化只进通胀压力，不进 GDP 损失。
    expected = 0.015 * (4.0 ** (1 - 0.08) - 1)
    agent = run(0.015, 0.9, 4.0)
    assert abs(agent.price_damage - expected) < 1e-9, agent.price_damage
    assert abs(agent.inflation_pressure - expected * 0.9) < 1e-9
    assert abs(run(0.015, 0.0, 4.0).price_damage - expected) < 1e-9

    # 数量响应的方向：账单涨得比价格慢 ⇒ 损失严格小于「量一动不动」的旧口径
    assert expected < 0.015 * (4.0 - 1.0), "ε<0 必须让损失变小，否则符号错了"

    # 关键断言：自己产油也照样按世界价格付钱，自给率不能减免价格损失
    assert abs(run(0.015, 0.0, 4.0, self_suff=0.9).price_damage - expected) < 1e-9

    # 单调性
    assert run(0.02, 0.5, 4.0).price_damage > run(0.01, 0.5, 4.0).price_damage
    assert run(0.015, 0.5, 5.0).price_damage > run(0.015, 0.5, 3.0).price_damage
    # 价格没涨时通道关闭
    assert run(0.015, 0.9, 1.0).price_damage == 0.0


def test_regulatory_cost() -> None:
    """监管成本型冲击：类型由数据推导、机制真的生效、豁免真的豁免、零值维度不算同构。

    这组守卫针对的是「加了个标签但机制没跑」这种假修复——
    2026-11-12 在 2023 红海那张卡上踩过一次：改了 impact_kind 但坐标纹丝不动。
    """
    from core import analogue, backtest
    from core import cards as card_store
    from core.engine import StrategicSandboxModel

    cards, _ = card_store.load_cards()
    card = next(c for c in cards if c.key == "2026_datacenter_backlash")
    assert card.impact_kind == "regulatory_cost"
    assert card.regulatory_cost.get("burden") == 0.04

    graph = card_store.compile_graph(card, card.profile)
    nodes = {node["id"]: node for node in graph["nodes"]}
    # 卡片级默认值下发到每个项目节点；震中不交自己的费，豁免名单不承担
    assert nodes["DLR"]["regulatory_burden"] == 0.04
    assert "regulatory_burden" not in nodes["MSFT"], "豁免节点不该带强制成本"
    assert "regulatory_burden" not in nodes["VA_SCC"], "震中不该带强制成本"
    # 监管口径的缓冲来自「已批容量占比」，不是库存、现金或出口市场。
    # 断言「下发」本身，不钉具体数值：数值会被核实修正（2026-11-13 从 0.30 核到 0.37），
    # 硬编码会让每条输入修正都变成一次测试失败，久了就没人当真。
    declared = next(a for a in card.actors if a.id == "CRWV").attrs["approved_capacity_share"]
    assert nodes["CRWV"]["approved_capacity_share"] == declared
    # 2026-11-13 事实修正：设备商与独立发电商不是大负荷客户，不承担 GS-5 强制成本。
    # 这一条容易被「给全图统一下发 burden」的实现悄悄改回去，所以钉死在这里。
    assert nodes["GEV"]["regulatory_burden"] == 0.0, nodes["GEV"]
    assert nodes["CEG"]["regulatory_burden"] == 0.0, nodes["CEG"]

    case = backtest.card_to_case(card)
    model = StrategicSandboxModel(
        case.graph, card.profile, shock_target=case.epicenter, seed=7, step_days=case.step_days
    )
    model.run(case.steps)
    rows = {row["id"]: row for row in model.damage_report()}

    # 机制确实跑出来了：受损方有监管归因损失，豁免方为 0
    assert rows["DLR"]["regulatory_pct"] > 0, rows["DLR"]
    assert rows["MSFT"]["regulatory_pct"] == 0, rows["MSFT"]
    # 二跳受害方（设备商 / 发电商）只吃级联，不吃强制成本
    assert rows["GEV"]["regulatory_pct"] == 0, rows["GEV"]
    assert rows["CEG"]["regulatory_pct"] == 0, rows["CEG"]
    # 缓冲天数按新口径算出（0.30 × 365 = 109.5 天），不是回落的默认值
    # 钉公式（365 × 已批占比）与「真的算出来了」，不钉数值——同一个理由
    assert rows["CRWV"]["buffer"]["basis"] == "computed", rows["CRWV"]["buffer"]
    assert abs(rows["CRWV"]["buffer"]["days"] - 365 * declared) < 0.1, rows["CRWV"]["buffer"]
    # 没有价格冲击：价格通道必须整体为零，不能有一分钱漏到别的口径上
    assert all(row["price_pct"] == 0 for row in rows.values())

    # 回归：没有强制成本字段的案例，regulatory_pct 必须全为 0（新字段不得污染老案例）。
    # 判据从「排除 NEM 3.0 这一张」改成「排除所有带 regulatory_cost 的卡」：
    # 2026-11-14 补入四张监管成本史料卡（SOX / REACH / 杜宾 / GDPR）之后，
    # 写死排除名单的写法就失效了。**按键排除会每加一张卡就失效一次**，
    # 而那正是这类守卫最容易被「顺手改测试」改坏的地方。
    for old in (c for c in cards if c.usable and not c.regulatory_cost):
        old_case = backtest.card_to_case(old)
        m = StrategicSandboxModel(
            old_case.graph, old.profile, shock_target=old_case.epicenter, seed=7, step_days=old_case.step_days
        )
        m.run(old_case.steps)
        assert all(row["regulatory_pct"] == 0 for row in m.damage_report()), old.key

    # 规则 4 的本体在 _dim_diff 的三分支，而不是某句文案是否出现：
    #   ① 参照库该维整列为零（span=0）且双方都为零 → 跳过，不算同构
    #   ② 参照库该维有变化（span>0）且双方都为零 → 计入距离，差异为 0（两边都没这个机制，本来就像）
    #   ③ 一方为零一方非零 → 落在包围盒之外，记最大差异
    # 2026-11-13 补入加州 NEM 3.0 之后，监管维由 ① 变成 ②，这是数据变化不是逻辑变化。
    assert analogue._dim_diff(0.0, 0.0, 0.0) == (0.0, False)
    assert analogue._dim_diff(0.0, 0.0, 0.98) == (0.0, True)
    assert analogue._dim_diff(0.0, 0.98, 0.98) == (1.0, True)

    fps = analogue.fingerprints(include_scenario=False)
    spans = analogue.feature_ranges(fps)
    assert spans["regulatory_share"] > 0.5, spans  # 新案例让这一维活了
    # 历史配对里没有被误判成「监管同构」的：老案例的监管值全为 0，差异项里不该出现监管
    left = next(fp for fp in fps if fp.key == "2011_thai_flood")
    right = next(fp for fp in fps if fp.key == "2021_chip_shortage")
    same, diff = analogue.compare(left, right, spans)
    assert not any("监管" in item for item in diff), (same, diff)
    assert left.values["regulatory_share"] == 0 and right.values["regulatory_share"] == 0

    # 监管成本型现在有历史同类了：检索必须找到**监管成本**的历史案例，且只找到这一类。
    # 2026-11-14 补入四张合规成本史料卡之后，最近邻从「只可能是 NEM 3.0」
    # 变成「取决于机制坐标」——所以断言从钉死某个 key 改成钉住**类型与可比性**：
    # 写死 key 会让每补一张卡都回来改测试，而「改测试让它过」正是这类守卫最容易坏的地方。
    hits = analogue.analogue_for("2026_datacenter_backlash")
    assert hits, "监管成本型没有检索到任何历史同类"
    assert all(fp.shock_type == "regulatory_cost" for _, fp in hits), hits
    # 距离要小到「值得看」，但不能是 0——监管占比在库内相差数倍
    assert 0.02 < hits[0][0] < 0.35, hits[0][0]
    # 反向也要成立：从历史案例出发能找回这张情景卡所在的机制组
    nem = next(fp for fp in fps if fp.key == "2023_nem3_california_solar")
    assert nem.shock_type == "regulatory_cost"


def test_saturation_visibility() -> None:
    """通道饱和必须可观测：顶到 min_margin 的节点，其 damage 是封顶值而不是读数。

    为什么值得一条独立测试：2026-11-13 补 NEM 3.0 时差点把「出口补偿 −75%」直接
    当 burden 写进卡片。那样做的后果不是报错，而是**所有节点并列在同一个封顶值上**，
    报告照常给出排序——最典型的静默失效。这条测试钉住两个方向：
      · 用真实跌幅当 burden → 必须出现触顶标记
      · 按暴露折算后的 burden → 必须一个都不触顶
    """
    from core import backtest
    from core import cards as card_store
    from core.engine import StrategicSandboxModel

    cards, _ = card_store.load_cards()
    card = next(c for c in cards if c.key == "2023_nem3_california_solar")
    case = backtest.card_to_case(card)

    def run(burden: float) -> dict[str, dict]:
        graph = {"nodes": [], "edges": case.graph["edges"]}
        for node in case.graph["nodes"]:
            item = dict(node)
            if item["id"] != case.epicenter:
                item["regulatory_burden"] = burden
            graph["nodes"].append(item)
        model = StrategicSandboxModel(
            graph, card.profile, shock_target=case.epicenter, seed=7, step_days=case.step_days
        )
        model.run(case.steps)
        return {row["id"]: row for row in model.damage_report()}

    # ① 卡片实际用的折算值：没有一个节点触顶，排序可用
    folded = run(card.regulatory_cost["burden"])
    assert not any(row["saturated"] for row in folded.values()), [
        node for node, row in folded.items() if row["saturated"]
    ]

    # ② 若把真实跌幅直接当 burden（−75% 参与价值 / 或资产价值 −70~85%）
    raw = run(0.60)
    hit = [node for node, row in raw.items() if row["saturated"]]
    assert len(hit) >= 3, hit
    # 封顶的含义：触顶节点的伤害值彼此相等（都被压到 min_margin），排序失去分辨力
    capped = {round(raw[node]["damage_pct"], 6) for node in hit}
    assert len(capped) == 1, (hit, capped)
    # 而且这个封顶值远高于折算口径下的最高值——「报得更狠」不等于「算得更准」
    assert max(raw[node]["damage_pct"] for node in hit) > max(
        row["damage_pct"] for row in folded.values()
    )

    # ③ 回测汇总里也要能带出来（否则报告读的人看不到）
    score = backtest.evaluate_case(case, "economic", seeds=(7,))
    assert not score.saturated, score.saturated


def test_conflict_channel() -> None:
    """分配冲突通道：只在有事件标注且存在指数化缺口时产生额外损失。"""

    def run(indexation: float, sensitivity: float) -> tuple[float, float]:
        data = {
            "nodes": [
                {"id": "S", "label": "产油国", "power": 60, "control": 30, "asset_multiplier": 1.0,
                 "buffer_days": 300, "volatility": 0.3, "strategic_intent_group": 1},
                {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 200,
                 "volatility": 0.2, "commodity_import_share": 0.015, "indexation": indexation,
                 "conflict_sensitivity": sensitivity, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
            "price_shock": {"multiple": 4.0},
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
        model.run(2)
        agent = model.agents["A"]
        return agent.conflict_cost, agent.price_damage

    # 有事件标注 + 指数化只覆盖一部分 → 出现对峙成本
    cost, gap_base = run(indexation=0.2, sensitivity=0.9)
    assert 0 < cost <= 0.15, cost
    # 1.5% × (4^0.92 − 1) = 5.37% 账单增量；缺口 5.37%×0.8=4.3%；×0.9×2.0 → 7.7%，触顶 15%
    # （加数量响应前是 4.5%；这个数随 ε 走，所以从常量改成同源算式）
    assert abs(gap_base - 0.015 * (4.0 ** (1 - 0.08) - 1)) < 1e-9, gap_base

    # 完全指数化 → 没有诉求缺口 → 无对峙成本
    assert run(indexation=1.0, sensitivity=0.9)[0] == 0.0
    # 没有事件标注 → 通道关闭（默认行为不变）
    assert run(indexation=0.2, sensitivity=0.0)[0] == 0.0

    # 1979 英国已标注，其余为 0
    card = next(item for item in card_store.load_cards()[0] if item.key == "1979_second_oil_crisis")
    rated = {actor.id: actor.attrs.get("conflict_sensitivity", 0.0) for actor in card.actors}
    assert rated["GBR"] > 0.5 and all(value == 0 for key, value in rated.items() if key != "GBR")


def test_net_exporter() -> None:
    """净出口方跳过物理断供通道：只受价格影响，缓冲标记为 not_applicable。"""
    data = {
        "nodes": [
            {"id": "S", "label": "出口国", "power": 60, "control": 30, "asset_multiplier": 1.2,
             "stock_days": 90, "self_sufficiency": 1.0, "volatility": 0.3,
             "strategic_intent_group": 1},
            {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "stock_days": 90,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
    }

    # 未标记净出口方：会被物理断供伤害
    model = StrategicSandboxModel(copy.deepcopy(data), MACRO, shock_target="S", seed=3)
    model.run(4)
    assert model.agents["A"].damage_factor < 1.0

    # 标记后：物理通道直接跳过，只有价格通道（本例无 price_shock，故不受伤）
    marked = copy.deepcopy(data)
    marked["nodes"][1]["net_exporter"] = 1
    model = StrategicSandboxModel(marked, MACRO, shock_target="S", seed=3)
    model.run(4)
    assert model.agents["A"].damage_factor == 1.0
    assert model.agents["A"].buffer_used["kind"] == "not_applicable"
    assert model.agents["A"].buffer_used["basis"] == "net_exporter"

    # 情景卡：出口国已标注，进口国未标注
    scenario = next(c for c in card_store.load_cards(include_draft=True)[0] if c.key == "2026_hormuz_closure")
    flags = {actor.id: actor.attrs.get("net_exporter", 0) for actor in scenario.actors}
    assert flags["SAU"] == 1 and flags["QAT"] == 1
    assert flags["JPN"] == 0 and flags["IND"] == 0


def test_ledger_identity() -> None:
    """记账三科必须与总折损**精确**相等，且改归因不改总数。

    为什么必须测等式而不是测「三科有没有值」：账不平的时候，缺的那一笔在报告里
    长得和「没受损」一模一样（`unserved_pct` 显示 0.0）。实测踩过——去随机模型
    `expectation` 不走 `infect`，漏记后 CHN 残差 3.58e-3，而没有任何报错。
    """
    from core import backtest as _backtest
    from core import cards as _cards
    from core import ledger as _ledger
    from core.engine import StrategicSandboxModel

    store, _ = _cards.load_cards("cards", include_draft=True)
    card = next(c for c in store if c.key == "2026_hormuz_closure")
    case = _backtest.card_to_case(card)

    for model_key in ("economic", "expectation", "threshold", "fixed", "sir"):
        model = StrategicSandboxModel(
            case.graph, case.profile, shock_target=case.epicenter,
            seed=7, transmission_key=model_key, step_days=case.step_days,
        )
        model.run(case.steps)
        _ledger.check_model(model)  # 不平就抛

    # 归因只改科目、不改总数：把中国的 demand_response 拉满，总折损必须一字不动

    def run_with(share: float) -> tuple[float, float]:
        model = StrategicSandboxModel(
            case.graph, case.profile, shock_target=case.epicenter,
            seed=7, transmission_key="expectation", step_days=case.step_days,
        )
        if "CHN" in model.agents:
            model.agents["CHN"].demand_response = share
        model.run(case.steps)
        agent = model.agents["CHN"]
        return (1.0 - agent.damage_factor), agent.demand_destruction

    total_zero, destroyed_zero = run_with(0.0)
    total_full, destroyed_full = run_with(1.0)
    assert abs(total_zero - total_full) < 1e-9, "归因改变了总折损，违反契约"
    assert destroyed_zero == 0.0, destroyed_zero
    assert destroyed_full > 0.0, "demand_response 没有生效"
    assert abs(destroyed_full - total_full) < 1e-9, "拉满后应全部记为「不买了」"


def test_channel_counterexamples() -> None:
    """每条「已实现但库内从没触发」的口径，必须有一个**承重**的反例。

    这是「存在 ≠ 通电」的机器判据：装了消防喷淋而从不点火，你不知道它通不通水。
    实测两次栽在这上面（外储维度全取物理、`cash_runway` 一次没进过计算），
    而两次在报告里都长得像「这条通道很稳健」。
    """
    from core import channels as _ch

    for key in ("cash_runway", "import_cover"):
        result = _ch.probe(key)
        assert result["counts"], f"{key} 反例没有触发：{result['counts']}"
        assert result["load_bearing"], f"{key} 反例不承重：{result['baseline']} == {result['worse']}"


def test_transit_share_denominator() -> None:
    """``stock_days`` 的分母必须是「**经该通道**的进口」，不是「全部进口」。

    为什么这条要单独钉：分母错的时候，读数**看起来完全正常**（谁也没报错），
    只是把「对加拿大管道的依赖」当成了「对霍尔木兹的依赖」。它不改判据等级、
    不改等价类，所以任何「结论没变 ⇒ 大概没坏」的检查都抓不到它。

    四件事，缺一条这条守卫就等于没写：
      ① 不填时逐字退化成旧行为（12 个史料案例的读数不许动）；
      ② 填了 0.5 ⇒ 有效覆盖翻倍（机制真的在除）；
      ③ 折减后的上界**不是** 365 天（沿用旧上限会把低依赖国压成假并列）；
      ④ 端到端：同一张图里，低依赖国的物理缓冲必须真的更长 —— 这是
         「它承重」而不是「它存在」的判据。
    """
    from core import derive

    # ① 不填 = 全部进口走这条道 = 旧行为
    base = derive.compute("physical", {"stock_days": 45})
    assert base and base.value == 45.0, base
    assert base.inputs["transit_share_assumed"] is True, base.inputs
    assert "直接观测" in base.formula

    # ② 除以占比
    half = derive.compute("physical", {"stock_days": 45, "transit_import_share": 0.5})
    assert half and half.value == 90.0, half
    assert half.inputs["transit_share_assumed"] is False
    assert "÷" in half.formula

    # 下限钳制：填 0 不许让除法发散
    zero = derive.compute("physical", {"stock_days": 45, "transit_import_share": 0})
    assert zero and zero.value == derive.MAX_EFFECTIVE_DAYS, zero

    # ③ 上界必须高于库存上限，否则 0.02 与 0.04 会撞成并列
    low_a = derive.compute("physical", {"stock_days": 130, "transit_import_share": 0.02})
    low_b = derive.compute("physical", {"stock_days": 125, "transit_import_share": 0.04})
    assert low_a.value > derive.MAX_DAYS, low_a.value
    assert low_a.value != low_b.value, (low_a.value, low_b.value)

    # ④ 端到端：同一张图，只有 transit share 不同，低依赖国的缓冲必须更长
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 30,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "NEAR", "label": "高依赖", "power": 50, "asset_multiplier": 2.0, "buffer_days": 30,
             "stock_days": 30, "transit_import_share": 1.0, "volatility": 0.3,
             "strategic_intent_group": 2},
            {"id": "FAR", "label": "低依赖", "power": 50, "asset_multiplier": 2.0, "buffer_days": 30,
             "stock_days": 30, "transit_import_share": 0.05, "volatility": 0.3,
             "strategic_intent_group": 2},
        ],
        "edges": [
            {"source": "S", "target": "NEAR", "weight": 10, "type": "sanction", "buffer": "physical"},
            {"source": "S", "target": "FAR", "weight": 10, "type": "sanction", "buffer": "physical"},
        ],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
    model.run(3)
    near, far = model.agents["NEAR"], model.agents["FAR"]
    assert near.damage_factor < far.damage_factor, (near.damage_factor, far.damage_factor)


def test_physical_channel_has_no_stock_depletion() -> None:
    """**债务守卫**：物理通道缺两件东西，而且它们**互相掩盖**。

    ① `EconomicCascade.step_node` 第一行是 `if agent.status != STABLE: return`，
       节点一旦被感染就再也不进来 ⇒ **一生只被折损一次**，断供时长对它没有意义。
       最小图（库存 200 天、满额切断）：6 步 / 12 步 / 24 步**全是 5.16%**。
    ② `hit` 是压力指数（每步 ≈0.005 年流量）而不是「缺口天数」，
       `impact = hit/(hit+buffer)` 是光滑比值，**没有「库存用完了」这个台阶**。

    两条必须一起修，因为**单独修①会让模型变差**（实测）：
    把①放开、②不动，12 个史料案例平均 overlap@3 从 **0.773 掉到 0.699**，
    5 个案例退步（2021 芯片荒 0.89→0.44、2018 关税战 0.89→0.67），
    2 个判词降级（2011 东北、2021 芯片荒「方向命中」→「部分命中」）。
    原因很直白：没有耗尽机制时，每步都按同一个库存重新折一次 = 重复记账。

    ⇒ 修的顺序是**先给耗尽（累计库存），再放开累积**，反过来必错。
       见 `run_hit_caliber.py` 与 `_probe_freeze.py`。

    ★★ 修好任一条时本守卫都应当变红。那时要做的是把它改成断言
    「折损与 `max(0, 缺口−库存)/缺口` 同序」，而不是放宽数字。
    """
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "control": 15, "asset_multiplier": 1.5,
             "buffer_days": 30, "volatility": 0.2, "strategic_intent_group": 1},
            # 库存 200 天 = 日本/韩国/德国的量级；占比 1.0 ⇒ 有效覆盖仍 200 天
            {"id": "T", "label": "靶", "power": 50, "asset_multiplier": 2.0, "buffer_days": 30,
             "stock_days": 200, "transit_import_share": 1.0, "volatility": 0.4,
             "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 3, "type": "sanction", "buffer": "physical"}],
    }

    def loss_after(steps: int, key: str = "economic") -> float:
        model = StrategicSandboxModel(
            copy.deepcopy(data), MACRO, shock_target="S", seed=7, transmission_key=key
        )
        model.run(steps)
        return round((1.0 - model.agents["T"].damage_factor) * 100, 6)

    # ① 冻结：economic 里 6/12/24 步一模一样（拨动时长，它不动）
    six, twelve, twenty_four = loss_after(6), loss_after(12), loss_after(24)
    assert six == twelve == twenty_four, (
        f"economic 已不再冻结（6 步 {six}% / 24 步 {twenty_four}%）：机制被改过了，"
        "请按 docstring 把它改成与「缺口 vs 库存」同序的断言"
    )
    assert six > 0.5, f"折损只有 {six:.2f}%，量级变了——请同步本守卫"

    # ② 同一条边，expectation 会累积 ⇒ 两个模型的「差异」不止掷骰与更新顺序
    exp_six, exp_twenty_four = loss_after(6, "expectation"), loss_after(24, "expectation")
    assert exp_twenty_four > exp_six, (exp_six, exp_twenty_four)

    # ③ 真实短缺：6 个月 0 天、24 个月 520 天（占断供期 72%），模型全程个位数
    assert max(0.0, 6 * 30 - 200) == 0.0
    assert max(0.0, 24 * 30 - 200) == 520.0
    assert twenty_four < 30.0, f"24 步已给到 {twenty_four:.1f}%——开始看见悬崖了，请同步本守卫"


def test_llm_provider() -> None:
    """模型可切换：provider 决定默认模型名与密钥来源，切换不改调用方代码。"""
    import os

    from core import config

    original = {key: os.environ.get(key) for key in ("LLM_PROVIDER", "GRAPH_MODEL", "DASHSCOPE_API_KEY")}
    try:
        os.environ["LLM_PROVIDER"] = "qwen"
        os.environ.pop("GRAPH_MODEL", None)
        assert config.llm_provider() == "qwen"
        assert config.model_name().startswith("qwen")
        assert "dashscope" in config.llm_base_url()

        os.environ["LLM_PROVIDER"] = "gemini"
        assert config.llm_provider() == "gemini"
        assert config.model_name().startswith("gemini")

        # 显式指定的模型名优先于 provider 默认值
        os.environ["GRAPH_MODEL"] = "custom-model"
        assert config.model_name() == "custom-model"

        # 没有显式 provider 时，按「有没有 DashScope key」自动判断
        os.environ.pop("LLM_PROVIDER", None)
        os.environ["DASHSCOPE_API_KEY"] = "sk-test"
        assert config.llm_provider() == "qwen"
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # 适配层对外只暴露一个入口，四个调用点共用
    from core import llm

    assert callable(llm.generate)
    assert llm.provider_label() in ("千问（DashScope）", "Gemini")


def test_blocked_outlet_raises_damage_only_when_on() -> None:
    """补给线被封 → 受害方**损害**上升，且只在开关打开时发生。

    2026-11-22 之前，地缘通道只影响收益方（供给方拿不拿得到转单），
    对受害方的损害毫无作用——「替代边」在损害侧是隐形的。
    这条测试钉的是补上的那一半，同时钉住「默认关闭」：

      · 2014 俄禁令卡里，波兰的转单出口（BLR）被制裁封死；
      · 打开 geo_channels 后，它的有效冲击上浮，损害随之上升；
      · 关闭时读数必须一字不变（否则 20 个历史案例会被悄悄改写）。
    """
    from core import backtest as bt
    from core import transmission as tx
    from core.engine import StrategicSandboxModel

    case = next(c for c in bt.load_cases() if c.key == "2014_russia_food_ban")

    def poland_damage(geo: bool) -> float:
        old = tx.TransmissionModel.geo_channels
        tx.TransmissionModel.geo_channels = geo
        try:
            values = []
            for seed in range(5):
                model = StrategicSandboxModel(
                    case.graph, case.profile, shock_target=case.epicenter, seed=seed,
                    transmission_key="economic", step_days=case.step_days,
                )
                model.run(case.steps)
                row = next(r for r in model.damage_report() if r["id"] == "POL")
                values.append(float(row["damage_pct"]))
            return sum(values) / len(values)
        finally:
            tx.TransmissionModel.geo_channels = old

    closed, opened = poland_damage(False), poland_damage(True)
    assert opened > closed + 1.0, f"补给线封锁没有抬高损害：{closed} → {opened}"
    assert tx.TransmissionModel.geo_channels is False, "测试结束后开关必须复位"

    # 界面必须有这个开关，且必须带「不可混比」的提示——否则读者会拿去和旧数比。
    import inspect

    from core import ui

    page = inspect.getsource(ui)
    assert "geo_channels_toggle" in page, "界面没有地缘通道开关"
    assert "不可与关闭时混比" in page, "开关没有配套的可比性警告"

