from __future__ import annotations

from .shared import *  # noqa: F401,F403
from .shared import _gdelt_rows, _install_pyvis_stub

def test_verdict_lets_reference_group_block_ranking() -> None:
    """名次判据必须有第二道闸：历史参照组不稳时，本次也不许印名次。

    为什么需要：极差只回答"这些数彼此差多少"，不回答"这些数准不准"。
    2023 红海的实测是单次极差 25–28pp、全部放行，而同通道的历史案例里
    过半换种子就翻——那些名次本来就不该被引用。

    三条断言分别防三种写法（都是"看起来在工作"的失效）：
      ① 参照组拦得住：level 变 flat 且 ranking 为 None（不是打了星号还给名次）；
      ② 拦下的原因要能被区分：``gate`` 必须是 ``analogue``，否则报告里
         "历史拦下来的"和"本来就算了 flat"长得一样；
      ③ 参照组<门槛时**不许**拦：一例的答案最像真理，也最危险。
    """
    from core import verdict as vd

    rows = [
        {"id": "a", "entity": "甲", "damage_pct": 20.0},
        {"id": "b", "entity": "乙", "damage_pct": 4.0},
    ]
    plain = vd.verdict(rows)
    assert plain["level"] == "discriminating" and plain["ranking"]

    class _Blocking:
        label = "参照组 stub"
        note = "同类 5 例中 3 例答案不稳"
        blocks_ranking = True

    blocked = vd.verdict(rows, group=_Blocking())
    assert blocked["level"] == "flat", blocked
    assert blocked["ranking"] is None, "flat 时 ranking 必须是 None，不能给了再打星号"
    assert blocked["gate"] == "analogue", blocked["gate"]
    assert blocked["own_level"] == "discriminating", "原始极差结论必须保留，供读者对照"

    class _Insufficient:
        label = "参照组 stub（1 例）"
        note = "样本不足"
        blocks_ranking = False  # prior.GroupEvidence 在 n<MIN_CASES 时就是这个值

    assert vd.verdict(rows, group=_Insufficient())["level"] == "discriminating"


def test_moratorium_approved_share_is_traced_to_its_own_arithmetic() -> None:
    """卡片上那个「已批占比」必须与卡片自己给出的分子/分母对得上。

    这张卡的幅度**全部**压在一个字段上（`buffer = 365 × share`），所以这个字段一旦
    被手改回旧值，报告里每个百分比都会跟着动，而没有任何断言会响。
    2026-11-13 逐家核实：DLR 0.55→0.18（在建 1.5GW ÷ 在建+可建 8.5GW）、
    EQIX 0.65→0.63、CRWV 0.30→0.37、CIFR 0.20→0.17，每条都在 `indicators` 里
    记了分子分母与来源。

    这里钉两件事：
      ① 节点字段 == 同实体的 indicator 值（改一个不改另一个就失败）
      ② `calibration.sourced` 不许再声称这个字段已溯源
         —— 卡片自己的 note 写着「四家的分子不是同一个量」，那不是已溯源
    """
    cards, _ = card_store.load_cards(include_draft=True)
    card = next(card for card in cards if card.key == "2026_datacenter_moratorium")

    calibration = card.calibration
    assert "approved_capacity_share" not in (calibration.get("sourced") or []), calibration.get("sourced")
    assert "approved_capacity_share" in (calibration.get("judgment") or []), calibration.get("judgment")

    traced = [item for item in card.indicators if "已批产能占管线" in item.name]
    assert len(traced) >= 4, f"只有 {len(traced)} 条可复算指标，核过的四家都该在"
    shares = {actor.id: actor.attrs.get("approved_capacity_share") for actor in card.actors}
    for item in traced:
        assert item.evidence, f"{item.entity} 的可复算指标没有来源"
        assert abs(float(item.value) - float(shares[item.entity])) < 1e-9, (
            f"{item.entity}: 指标写 {item.value}，节点字段写 {shares[item.entity]}"
        )

    # 核对过的四家必须都引到了新增的那几条披露
    for node in ("DLR", "EQIX", "CRWV", "CIFR"):
        actor = next(actor for actor in card.actors if actor.id == node)
        assert len(actor.evidence) >= 2, f"{node} 只引了 {actor.evidence}，核实过的该有原始披露"


def test_datacenter_cost_share_matches_reported_margin() -> None:
    """两张数据中心卡的 `fixed_cost_share` 必须：① 逐家等于 indicators 里反算的值；
    ② 同名节点在两张卡上取同一个值（它们是成对读的，口径不一致就没有对照意义）。

    变异 52 把 CoreWeave 改回 0.60 来验这条守卫会响。
    """
    loaded, _ = card_store.load_cards(include_draft=True)
    by_key = {c.key: c for c in loaded}
    mor = by_key["2026_datacenter_moratorium"]
    cst = by_key["2026_datacenter_backlash"]

    # indicators 里「现金成本率」那一组：实体 → 值
    reported: dict[str, float] = {}
    for item in mor.indicators:
        if "现金成本率" in str(item.name):
            reported[str(item.entity)] = float(item.value)
    assert len(reported) == 5, f"应核了 5 家，实际 {len(reported)}：{reported}"

    for card in (mor, cst):
        for actor in card.actors:
            if actor.id in reported:
                got = actor.attrs.get("fixed_cost_share")
                assert got is not None, f"{card.key}/{actor.id} 缺 fixed_cost_share"
                assert abs(float(got) - reported[actor.id]) < 0.005, (
                    f"{card.key}/{actor.id}: 节点写 {got}，财报反算是 {reported[actor.id]}"
                )

    # 成对读：同名节点两卡必须一致
    def shares(card) -> dict[str, float]:
        return {a.id: float(a.attrs["fixed_cost_share"])
                for a in card.actors if a.attrs.get("fixed_cost_share") is not None}

    a, b = shares(mor), shares(cst)
    for node in set(a) & set(b):
        assert abs(a[node] - b[node]) < 1e-9, (
            f"{node} 两张卡不一致：moratorium={a[node]} backlash={b[node]}"
        )


def test_nem3_case() -> None:
    """加州 NEM 3.0：第一个 regulatory_cost 历史案例。

    这张卡的意义是「让这一类型第一次有历史同构可检索」，所以守卫的重点不是
    「它算得准不准」，而是四件容易被改坏的事：
      1. 它还留在 regulatory_cost 组里（类型被数据推导，任何改动先过这里）
      2. 它进了 PHENOMENON 白名单（否则检索会把它当情景卡排除掉）
      3. 缓冲口径真的是「已批存量」，且与史料里「销售崩、装机没崩」一致
      4. 不承担强制成本的节点真的是 0（电网公司是受益方，不是缴费方）
    """
    from core import analogue
    from core import cards as card_store
    from core.engine import StrategicSandboxModel

    cards, _ = card_store.load_cards()
    card = next(c for c in cards if c.key == "2023_nem3_california_solar")
    assert card.impact_kind == "regulatory_cost"
    assert card.usable and card.ground_truth is not None
    assert card.key in analogue.PHENOMENON, "不在白名单里，检索会把它排除"

    graph = card_store.compile_graph(card, card.profile)
    nodes = {node["id"]: node for node in graph["nodes"]}
    # 电网公司是受益方：显式 0，不能靠「不在豁免名单」的默认行为
    assert nodes["IOU"]["regulatory_burden"] == 0.0
    # 缓冲 = 365 × 已批存量占比。RUN 抢装存量最厚（0.80）、SUNW 最薄（0.45）
    assert nodes["RUN"]["approved_capacity_share"] == 0.80
    case = backtest.card_to_case(card)
    model = StrategicSandboxModel(
        case.graph, card.profile, shock_target=case.epicenter, seed=7, step_days=case.step_days
    )
    model.run(case.steps)
    rows = {row["id"]: row for row in model.damage_report()}
    assert rows["RUN"]["buffer"]["days"] == 292.0, rows["RUN"]["buffer"]
    assert rows["SUNW"]["buffer"]["days"] == 164.2, rows["SUNW"]["buffer"]

    # 机制真的在跑：安装商有监管归因损失，电网公司没有
    assert rows["SUNW"]["regulatory_pct"] > 0
    assert rows["IOU"]["regulatory_pct"] == 0
    # 方向：终局最惨的破产方排第一，受益方不受伤
    ranked = [row["id"] for row in sorted(rows.values(), key=lambda r: -r["damage_pct"])]
    assert ranked.index("CPUC") > 0  # 震中本身也受损（监管信誉），但不参与企业排序
    firms = [node_id for node_id in ranked if node_id in card.ground_truth.ranked]
    assert firms[0] == "SUNW", firms
    assert rows["IOU"]["damage_pct"] == 0 and rows["TSLA"]["damage_pct"] < 15, (rows["IOU"], rows["TSLA"])


def test_verdict_suppresses_flat() -> None:
    """flat 案例**不许产出名次**，只能给等价类。

    这条守卫替代了「写完名次句之前先算极差」的人工自律——人工自律只在有人
    记得的时候生效。判据放在 `core.verdict` 里，`flat` 时 ``ranking`` 为 None。
    """
    from core import verdict as _vd

    flat_rows = [
        {"id": "A", "entity": "A", "damage_pct": 1.20},
        {"id": "B", "entity": "B", "damage_pct": 1.00},
        {"id": "C", "entity": "C", "damage_pct": 0.60},
    ]
    flat = _vd.verdict(flat_rows)
    assert flat["level"] == "flat", flat["level"]
    assert flat["ranking"] is None, "flat 案例仍然产出了名次"

    loud_rows = [
        {"id": "A", "entity": "A", "damage_pct": 12.0},
        {"id": "B", "entity": "B", "damage_pct": 4.0},
        {"id": "C", "entity": "C", "damage_pct": 1.0},
    ]
    loud = _vd.verdict(loud_rows)
    assert loud["level"] == "discriminating", loud["level"]
    assert loud["ranking"] == ["A", "B", "C"], loud["ranking"]

    # 等价类不做链式合并：1.20 / 0.80 / 0.40 相邻都差 0.4，但首尾差 0.8
    chain = [
        {"id": "A", "entity": "A", "damage_pct": 1.20},
        {"id": "B", "entity": "B", "damage_pct": 0.80},
        {"id": "C", "entity": "C", "damage_pct": 0.40},
    ]
    classes = _vd.equivalence_classes(chain, gap=0.5)
    assert len(classes) == 2, [len(group) for group in classes]


def test_policy_cards_compute_access_buffer_from_export_inputs() -> None:
    """准入缓冲必须由 export 输入算出来，而不是 stock_days 回落。

    2026-12-05 补数：两张政策卡的受冲击节点都写了 ``export_markets`` 与
    ``export_to_shock_share``；validate 不应再报 buffer fallback，缓冲应有
    ``basis: computed``。市场数是判断值，但「有没有算」不能靠猜。
    """
    from core import derive

    cards, _ = card_store.load_cards(include_draft=True)
    for key in ("2026_critical_minerals_controls", "2026_bis_remote_compute_rule"):
        card = next(item for item in cards if item.key == key)
        assert card.impact_kind == "access", card.impact_kind
        targets = {
            relation.target for relation in card.relations if relation.buffer == "market_access"
        }
        assert targets, key
        by_id = {actor.id: actor for actor in card.actors}
        for node in targets:
            actor = by_id[node]
            assert actor.attrs.get("export_markets"), (key, node)
            assert actor.attrs.get("export_to_shock_share") is not None, (key, node)
            computed = derive.compute("market_access", actor.attrs)
            assert computed is not None and computed.basis == "computed", (key, node)
        assert not any("buffer: market_access" in item for item in card.warnings), card.warnings


def test_1980_grain_embargo_splits_us_roles() -> None:
    """美国近代史卡：USA 是规则制定方，USA_FARM/USA_EXPORT 是受害方。"""
    from core import analogue, cards as cs

    cards, problems = cs.load_cards(include_draft=True)
    card = next(item for item in cards if item.key == "1980_us_grain_embargo")
    assert card.status == "verified"
    assert card.ground_truth.ranked == ("USA_FARM", "USA_EXPORT")
    assert analogue.actor_role("1980_us_grain_embargo", "USA") == "epicenter"
    assert analogue.actor_role("1980_us_grain_embargo", "USA_FARM") == "victim"
    assert analogue.actor_role("1980_us_grain_embargo", "USA_EXPORT") == "victim"


def test_2018_retaliation_has_us_export_victims() -> None:
    """2018 对美报复卡：USA_FARM/USA_EXPORT 是受害方，USA 只是第三方。"""
    from core import analogue, cards as cs

    cards, problems = cs.load_cards(include_draft=True)
    card = next(
        item for item in cards if item.key == "2018_china_retaliation_us_exports"
    )
    assert card.status == "verified"
    assert card.ground_truth.ranked == ("USA_FARM", "USA_EXPORT")
    assert analogue.actor_role(card.key, "USA") == "third_party"
    assert analogue.actor_role(card.key, "USA_FARM") == "victim"
    assert analogue.actor_role(card.key, "USA_EXPORT") == "victim"


def test_hub_audit_is_layered_and_sensitive() -> None:
    """1973 枢纽审计：结构/流量/政策分开，星型闸关闭，敏感性可复现。"""
    from core import hub_audit

    result = hub_audit.audit()
    structural = result["structural"]
    assert structural["n_nodes"] == 14 and structural["n_edges"] == 35
    assert structural["report"].star_center == ""
    assert structural["report"].betweenness["SAU"] > structural["report"].betweenness["JPN"]
    flow = result["flow"]
    assert flow["shares"]["SAU"]["included_share"] > flow["shares"]["IRN"]["included_share"]
    assert abs(flow["shares"]["SAU"]["included_share"] - 0.3421) < 1e-3
    assert result["sensitivity"]["flow_top_sau"] == 100
    policy = result["flows"]["exporters"]
    assert "禁运领导" in policy["SAU"]["policy"]
    assert "未参与" in policy["IRN"]["policy"]


def test_fact_gate_hard_blocks_ranking() -> None:
    """草稿/反事实/情景卡的具名排名默认被事实闸拦下；显式传空才放行。"""
    from core import verdict as vd

    rows = [
        {"id": "a", "entity": "甲", "damage_pct": 20.0},
        {"id": "b", "entity": "乙", "damage_pct": 4.0},
    ]
    plain = vd.verdict(rows)
    assert plain["level"] == "discriminating" and plain["ranking"]
    blocked = vd.verdict(rows, fact_gate="草稿卡；情景假设")
    assert blocked["level"] == "flat", blocked
    assert blocked["ranking"] is None
    assert blocked["gate"] == "fact", blocked["gate"]
    allowed = vd.verdict(rows, fact_gate="")
    assert allowed["level"] == "discriminating" and allowed["ranking"]


def test_advisor_rules_forbid_star_hub_and_hallucination() -> None:
    """璇玑硬规则必须包含星型介数、口径、禁止编造机制。"""
    from core import advisor

    rules = advisor._SHARED_RULES
    assert "star_center" in rules
    assert "2.0 倍对抗放大" in rules
    assert "不准编造机制" in rules
    assert "结构社区" in rules
    assert "seed" in rules


def test_pharma_scenario_roles_and_fact_gate() -> None:
    """医药 API 情景卡：有来源/事实基准，角色可判，默认被事实闸拦截。"""
    from core import analogue, cards as cs

    cards, problems = cs.load_cards(include_draft=True)
    card = next(item for item in cards if item.key == "2026_us_pharma_api_dependence")
    assert card.status == "draft"
    assert card.as_of and card.assumption_status == "scenario"
    assert card.sources and not problems
    assert analogue.actor_role(card.key, "CHN") == "epicenter"
    assert analogue.actor_role(card.key, "USA") == "victim"
    assert analogue.actor_role(card.key, "IND") == "beneficiary"
    assert any("情景假设" in item for item in cs.fact_gate(card))


def test_cobalt_scenario_roles_and_fact_gate() -> None:
    """刚果金钴出口暂停情景卡：有来源/as_of，角色可判，默认事实闸拦截。"""
    from core import analogue, cards as cs

    cards, problems = cs.load_cards(include_draft=True)
    card = next(item for item in cards if item.key == "2026_drc_cobalt_suspension")
    assert card.status == "draft"
    assert card.as_of == "2026-12-01"
    assert card.assumption_status == "scenario"
    assert card.sources and not problems
    assert analogue.actor_role(card.key, "COD") == "epicenter"
    assert analogue.actor_role(card.key, "CHN") == "victim"
    assert analogue.actor_role(card.key, "USA") == "victim"
    assert analogue.actor_role(card.key, "AUS") == "beneficiary"
    assert any("情景假设" in item for item in cs.fact_gate(card))


def test_actor_role_checks_us_role() -> None:
    """分析美国暴露时，历史锚点必须核对美国角色。"""
    from core import analogue

    assert analogue.actor_role("2008_oil_price_spike", "USA") == "victim"
    assert analogue.actor_role("2010_china_rare_earth", "USA") == "victim"
    assert analogue.actor_role("2022_us_chip_export_control", "USA") == "epicenter"
    assert analogue.actor_role("2019_japan_korea_materials", "USA") == "third_party"
    assert analogue.actor_role("2022_fertilizer_shortage", "USA") == "third_party"
    assert analogue.actor_role("2005_hurricane_katrina", "USA") == "epicenter"


def test_export_loss_satellite_is_separate() -> None:
    """出口收入卫星账必须独立于级联，且不改主推演名次。"""
    from core import cards as cs, export_loss

    card = next(
        item
        for item in cs.load_cards(include_draft=True)[0]
        if item.key == "2026_bis_remote_compute_rule"
    )
    assert card.export_loss, "BIS 卡应有 export_loss 卫星账"
    rows = export_loss.settle(card, {"CHN": {"damage_pct": 37.9}})
    assert len(rows) == 1
    assert abs(rows[0]["revenue_loss_pct"] - 11.37) < 1e-9
    assert abs(rows[0]["gdp_loss_pct"] - (11.37 * 60 / (27.4 * 1000))) < 1e-3


def test_hormuz_has_bill_backed_price_scope() -> None:
    """霍尔木兹必须从“无账单”走到“六国有账单”，即使仍 flat。"""
    from core import cards as cs, derive

    card = next(
        item
        for item in cs.load_cards(include_draft=True)[0]
        if item.key == "2026_hormuz_closure"
    )
    scope = cs.price_scope(card)
    assert scope["mode"] == "partial", scope
    assert set(scope["eligible"]) == {"CHN", "JPN", "KOR", "IND", "DEU", "USA"}
    china = next(actor for actor in card.actors if actor.id == "CHN")
    share = derive.commodity_share(china.attrs)
    assert share is not None
    assert abs(share.value - 318.4 / (17.8 * 1000)) < 1e-9


def test_decision_context_exposes_gates() -> None:
    """璇玑必须看到判据、先验、同构并列带与标定状态，而不是只看拓扑。

    2026-12-05 之前 ``build_context`` 只有 nodes/edges/simulation/math，
    参谋因此能把被闸门屏蔽的名次讲成结论、把 judgment 讲成史料。
    这条测试钉住判据块存在、与 ``verdict`` 同值，并且只读。
    """
    import copy

    from core import advisor, backtest as bt, verdict as vd

    card = next(
        item for item in card_store.load_cards(include_draft=True)[0] if item.key == "2011_thai_flood"
    )
    case = bt.card_to_case(card)
    model = StrategicSandboxModel(
        copy.deepcopy(case.graph),
        card.profile,
        shock_target=case.epicenter,
        seed=42,
        transmission_key="expectation",
        step_days=case.step_days,
    )
    model.run(case.steps)
    decision = advisor.decision_context(card.key, model)

    assert decision["card"]["key"] == card.key
    expected = vd.verdict(model.damage_report())
    assert decision["verdict"]["level"] == expected["level"]
    assert decision["verdict"]["span_pp"] == expected["span_pp"]
    assert decision["classes"] == expected["classes"]
    assert decision["prior_warnings"], "2011 卡应当有 control 偏离"
    members = decision["analogues"]["members"]
    assert members and all("distance" in item for item in members)
    assert all("overlap_at_3" in item for item in members)
    assert all("overlap_label" in item for item in members)
    assert all(item["model_total"] == 5 and 0 <= item["model_hits"] <= 5 for item in members)
    assert all(
        item["model_verdict"] in {"不可用", "不稳", "较稳", "强"} for item in members
    )
    assert "pool_n" in decision["analogues"] and "thin" in decision["analogues"]
    assert "fact_gate" in decision and "export_loss" in decision and "as_of" in decision["card"]
    assert "buffer_days" in decision["calibration"]["sourced"]
    assert decision["calibration"]["judgment"]

    #: 判据块只读：注入它不改变原有上下文里的任何数值。
    graph = model.snapshot()
    report = analyze(graph)
    plain = advisor.build_context(model, graph, report, card.profile)
    enriched = advisor.build_context(model, graph, report, card.profile, decision=decision)
    assert "decision" not in plain
    assert enriched["decision"] == decision
    assert enriched["simulation"] == plain["simulation"]
    assert enriched["nodes"] == plain["nodes"]

    #: 提示词必须把「引用判据、不得重算」写成规则。
    from core.advisor import _SHARED_RULES

    assert "判据优先法则" in _SHARED_RULES
    assert "不得自行重算" in _SHARED_RULES

