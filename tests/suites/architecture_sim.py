"""架构无环守卫、历史同构推演闭环与 1979 枢纽审计回归测试。"""

from __future__ import annotations

import ast
from pathlib import Path

from .shared import *  # noqa: F401,F403


def test_core_has_no_dependency_cycles() -> None:
    """AST 守卫：core/ 内部（含延迟导入）必须保持严格无环分层。"""
    core_dir = Path(__file__).resolve().parents[2] / "core"
    core_files = sorted(core_dir.glob("*.py"))
    all_core = {p.stem for p in core_files}
    deps_map: dict[str, list[str]] = {}
    for file_path in core_files:
        name = file_path.stem
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        deps: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    if node.module:
                        deps.add(node.module.split(".")[0])
                    else:
                        for alias in node.names:
                            if alias.name in all_core:
                                deps.add(alias.name)
                elif node.module:
                    if node.module == "core":
                        for alias in node.names:
                            if alias.name in all_core:
                                deps.add(alias.name)
                    elif node.module.startswith("core."):
                        deps.add(node.module.split(".")[1])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("core."):
                        deps.add(alias.name.split(".")[1])
        deps.discard(name)
        deps_map[name] = sorted(deps)

    cycles: list[str] = []
    seen: set[tuple[str, ...]] = set()

    def dfs(u: str, path: list[str]) -> None:
        for v in deps_map.get(u, []):
            if v in path:
                cyc = path[path.index(v) :] + [v]
                sig = tuple(sorted(cyc[:-1]))
                if sig not in seen:
                    seen.add(sig)
                    cycles.append(" -> ".join(cyc))
            else:
                dfs(v, path + [v])

    for mod in sorted(deps_map):
        dfs(mod, [mod])

    assert not cycles, f"core/ 出现循环依赖（违反分层契约）：{cycles}"


def test_analogue_sim_end_to_end() -> None:
    """以历史同构为基础的四段式推演闭环：定位、先验对照、判据与参谋上下文一致。"""
    from core import advisor, analogue_sim, cases as case_mod

    # 1) 2011 泰国洪灾：应有可引历史锚点且自动跑先验对照分支
    rep = analogue_sim.run_analogue_simulation("2011_thai_flood", model_key="expectation")
    assert rep.pool_n >= 5
    assert rep.anchors and rep.credible_anchors
    assert rep.prior_shifts, "泰国洪灾存在偏离同类的字段，应自动触发先验对照分支"
    assert rep.node_deltas and rep.prior_max_delta_pp > 0.0
    assert isinstance(rep.prior_robust, bool)
    md = analogue_sim.format_markdown(rep)
    assert "历史同构推演简报" in md
    assert "历史同类先验对照实验" in md

    ctx = analogue_sim.to_context_dict(rep)
    assert ctx["prior_counterfactual"]["robust"] is rep.prior_robust
    assert ctx["credible_anchors"]

    # 2) 2026 BIS 情景卡：事实闸必须默认拦截，且 advisor.decision_context 的 export_loss 不崩溃
    bis_rep = analogue_sim.run_analogue_simulation("2026_bis_remote_compute_rule", model_key="expectation")
    assert bis_rep.summary_status == "blocked"
    assert bis_rep.baseline_verdict["gate"] == "fact"
    assert bis_rep.export_losses, "BIS 卡应产出出口收入卫星账"

    all_cards, _ = card_store.load_cards(include_draft=True)
    bis_card = next(c for c in all_cards if c.key == "2026_bis_remote_compute_rule")
    bis_case = case_mod.card_to_case(bis_card)
    model = StrategicSandboxModel(
        bis_case.graph,
        bis_case.profile,
        shock_target=bis_case.epicenter,
        seed=0,
        transmission_key="expectation",
        step_days=bis_case.step_days,
    )
    model.run(bis_case.steps)
    decision = advisor.decision_context("2026_bis_remote_compute_rule", model)
    assert decision["export_loss"], "advisor.decision_context 应正确结算 export_loss 卫星账"
    assert "analogue_prior_check" in decision


def test_hub_audit_1979_compares_with_1973() -> None:
    """1979 多指标战略枢纽审计必须区分星型结构介数与供给能力，并与 1973 对照。"""
    from core import hub_audit

    comp = hub_audit.compare_1973_1979()
    s73, s79 = comp["1973"], comp["1979"]
    assert not s73["star_center"]
    assert s79["star_center"] == "IRN", "1979 卡片为伊朗星型构造，必须显式识别"
    assert s79["struct_top"] == "IRN"
    assert s79["supply_top"] == "SAU", "1979 供给第一仍是沙特而非伊朗"
    assert s79["sau_kbd"] > s73["sau_kbd"]
    assert s79["irn_kbd"] < s73["irn_kbd"]

    text = hub_audit.report_text_1979()
    assert "1973 vs 1979" in text
    assert "不代表客观战略枢纽" in text
    assert "不能把 1979 卡片中伊朗的结构介数说成" in text


def test_exposure_engine_end_to_end() -> None:
    """对象脆弱性与暴露分析：跨库画像、单卡边消融、悬崖参数与角色对齐必须全部工作。"""
    from core import exposure

    # 1) 单卡解剖：2026_iran_sanctions_relief 上的俄罗斯
    diag_rus = exposure.diagnose_target(
        "2026_iran_sanctions_relief", "RUS", model_key="expectation", allow_fact=True, check_robust=True
    )
    assert diag_rus.actor_role == "victim"
    assert diag_rus.damage_pct > 50.0
    assert any(e.role == "chokepoint_damage" for e in diag_rus.edge_impacts), diag_rus.edge_impacts
    assert any(p.severity == "cliff" for p in diag_rus.param_cliffs), diag_rus.param_cliffs
    md_diag = exposure.format_diagnosis_markdown(diag_rus)
    assert "关键依赖边消融" in md_diag and "保护参数悬崖" in md_diag

    # 2) 规则制定方隔离：2026_bis_remote_compute_rule 上的美国不能当受害者，应显出卫星账与角色错位提示
    diag_us_bis = exposure.diagnose_target(
        "2026_bis_remote_compute_rule", "USA", model_key="expectation", allow_fact=True, check_robust=True
    )
    assert diag_us_bis.actor_role == "epicenter"
    assert diag_us_bis.export_losses, "美国在 BIS 卡的真实暴露应体现在出口收入卫星账"

    # 3) 跨全库暴露雷达：美国跨历史卡与情景卡严格分离
    prof_us = exposure.profile_actor("USA", model_key="expectation", include_scenarios=True, check_robust=False)
    assert len(prof_us.historical_entries) >= 10
    assert len(prof_us.scenario_entries) >= 3
    md_prof = exposure.format_profile_markdown(prof_us)
    assert "跨全库对象防御性暴露雷达" in md_prof and "历史实证记录" in md_prof and "情景压力测试记录" in md_prof


def test_policy_advisor_end_to_end() -> None:
    """攻防双向政策参谋：两轮博弈矩阵、回旋镖披露、条件历史教训过滤与零环兼容。"""
    from core import advisor, cases as case_mod, policy_advisor

    # 1) 美伊解禁情景：攻防杠杆 + 两轮博弈矩阵 + 条件教训
    brief = policy_advisor.advise_policy(
        "2026_iran_sanctions_relief",
        target="RUS",
        stance="both",
        model_key="expectation",
        allow_fact=True,
        check_robust=True,
    )
    assert brief.initiator_id == "USA" and brief.target_id == "RUS"
    assert len(brief.offensive_options) >= 3
    assert len(brief.defensive_options) >= 3
    assert len(brief.matrix_cells) == len(brief.matrix_moves) * len(brief.matrix_counters)
    assert any(o.effective for o in brief.defensive_options), "守方应存在 ≥5pp 的高杠杆护盾"
    assert brief.usable_lessons, "应筛选出前提成立且锚点稳健的历史可迁移教训"
    assert all(item.usable for item in brief.usable_lessons)
    md = policy_advisor.format_markdown(brief)
    assert "攻防政策参谋启发简报" in md and "两轮博弈矩阵" in md and "历史可迁移政策教训" in md

    # 2) BIS 远程算力卡：默认开启定向反向需求回流级联，关闭时自动退回卫星账对照
    bis_brief = policy_advisor.advise_policy(
        "2026_bis_remote_compute_rule",
        target="CHN",
        stance="both",
        model_key="expectation",
        allow_fact=True,
        check_robust=True,
        feedback_cascade=True,
    )
    assert bis_brief.feedback_cascade is True and bis_brief.feedback_edge_count >= 1
    assert bis_brief.baseline_blowback_pct > 0, "BIS 卡发起方美国必须显示定向反向出口反噬"
    assert bis_brief.baseline_blowback_gdp_pct > 0
    assert any("定向反向需求回流" in c for c in bis_brief.cautions)

    bis_oneway = policy_advisor.advise_policy(
        "2026_bis_remote_compute_rule",
        target="CHN",
        stance="both",
        model_key="expectation",
        allow_fact=True,
        check_robust=False,
        feedback_cascade=False,
    )
    assert bis_oneway.feedback_cascade is False and bis_oneway.baseline_blowback_pct > 0
    assert any("卫星账" in c for c in bis_oneway.cautions)

    # 3) 自定义两轮推演（供 Streamlit 攻防政策推演室实时驱动）
    all_cards, _ = card_store.load_cards(include_draft=True)
    bis_card = next(c for c in all_cards if c.key == "2026_bis_remote_compute_rule")
    bis_case = case_mod.card_to_case(bis_card)
    custom = policy_advisor.simulate_custom_two_turn(
        bis_case.graph,
        bis_case.profile,
        epicenter=bis_case.epicenter,
        initiator="USA",
        target="CHN",
        steps=bis_case.steps,
        step_days=bis_case.step_days,
        model_key="expectation",
        feedback_cascade=True,
        control_scale=1.3,
        diversify_boost=0.5,
    )
    assert custom["feedback_edge_count"] == 1
    assert custom["after_offense"]["target_damage"] > custom["baseline"]["target_damage"]
    assert custom["after_counter"]["target_damage"] < custom["after_offense"]["target_damage"]
    assert custom["after_counter"]["initiator_blowback_rev"] > 0
    assert custom["oneway_after_counter"]["initiator_blowback_rev"] == 0.0
    assert custom["rows"]

    # 4) 璇玑 decision_context 已接入 transferable_lessons
    c_ir = next(c for c in all_cards if c.key == "2026_iran_sanctions_relief")
    case = case_mod.card_to_case(c_ir)
    m = StrategicSandboxModel(
        case.graph, case.profile, shock_target=case.epicenter, seed=0, transmission_key="expectation", step_days=case.step_days
    )
    m.run(case.steps)
    dec = advisor.decision_context("2026_iran_sanctions_relief", m)
    assert "transferable_lessons" in dec and dec["transferable_lessons"]


def test_directed_demand_loss_coexists_with_forward_edge() -> None:
    """定向反向 demand_loss 平行通道：不覆盖正向边、不破三科恒等式、支持二阶传染与图谱渲染。"""
    import inspect

    from core import card_validation, cases as case_mod, ledger, ui
    from core.render import render_network_html
    from .shared import _install_pyvis_stub

    # 1) BIS 卡片：feedback_cascade=True 不覆盖 USA→CHN sanction，不降级中国 37.9%，且实时结算美国反噬
    all_cards, _ = card_store.load_cards(include_draft=True)
    bis = next(c for c in all_cards if c.key == "2026_bis_remote_compute_rule")
    case = case_mod.card_to_case(bis)

    m_off = StrategicSandboxModel(
        case.graph, case.profile, shock_target=case.epicenter, seed=0,
        transmission_key="expectation", step_days=case.step_days, feedback_cascade=False,
    )
    m_off.run(case.steps)
    r_off = {r["id"]: r for r in m_off.damage_report()}

    m_on = StrategicSandboxModel(
        case.graph, case.profile, shock_target=case.epicenter, seed=0,
        transmission_key="expectation", step_days=case.step_days, feedback_cascade=True,
    )
    m_on.run(case.steps)
    r_on = {r["id"]: r for r in m_on.damage_report()}

    ledger.check_model(m_off)
    ledger.check_model(m_on)
    assert m_on.graph.get_edge_data("USA", "CHN")["type"] == "sanction"
    assert len(m_on.feedback_edges) == 1
    assert r_off["CHN"]["damage_pct"] == r_on["CHN"]["damage_pct"]
    assert r_off["USA"]["feedback_rev_pct"] == 0.0
    assert r_on["USA"]["feedback_rev_pct"] > 10.0 and r_on["USA"]["feedback_pct"] > 0.0

    # 2) 四节点链：INI→TGT(sanction), TGT→INI(demand_loss), TGT→SUP(demand_loss), SUP→UP(trade)
    #    验证平行并存、幂等性（跨步不重复累乘）与二阶需求传染（SUP→UP）
    graph_chain = {
        "nodes": [
            {"id": "INI", "label": "发起国", "power": 90, "control": 60, "asset_multiplier": 1.5, "buffer_days": 90, "volatility": 0.2},
            {"id": "TGT", "label": "目标国", "power": 80, "control": 40, "asset_multiplier": 2.0, "buffer_days": 30, "volatility": 0.3},
            {"id": "SUP", "label": "上游供应商", "power": 70, "control": 50, "asset_multiplier": 2.0, "buffer_days": 30, "volatility": 0.3},
            {"id": "UP", "label": "二级原料厂", "power": 60, "control": 30, "asset_multiplier": 2.0, "buffer_days": 20, "volatility": 0.4},
        ],
        "edges": [
            {"source": "INI", "target": "TGT", "type": "sanction", "weight": 9},
            {"source": "TGT", "target": "INI", "type": "demand_loss", "weight": 8, "share": 0.4},
            {"source": "TGT", "target": "SUP", "type": "demand_loss", "weight": 8, "share": 0.6},
            {"source": "SUP", "target": "UP", "type": "trade", "weight": 9},
        ],
    }
    m_chain = StrategicSandboxModel(graph_chain, MACRO, shock_target="INI", seed=0, transmission_key="expectation")
    m_chain.run(6)
    ledger.check_model(m_chain)
    rc = {r["id"]: r for r in m_chain.damage_report()}
    assert m_chain.graph.get_edge_data("INI", "TGT")["type"] == "sanction"
    assert len(m_chain.feedback_edges) == 2
    assert rc["INI"]["feedback_rev_pct"] > 10.0
    assert rc["SUP"]["feedback_pct"] > 5.0 and rc["SUP"]["status"] == "Affected"
    assert rc["UP"]["damage_pct"] > 0.0, "二阶上游节点 UP 应通过 SUP 的需求回流被传染"

    # 幂等性守卫：孤立 demand_loss 节点（无上游反传）跑 2 步与跑 6 步读数稳定，不出现 (1-L)^t 累乘爆炸
    iso_graph = {
        "nodes": [
            {"id": "INI", "label": "发起", "power": 90, "control": 50, "asset_multiplier": 1.5, "buffer_days": 90, "volatility": 0.2},
            {"id": "TGT", "label": "目标", "power": 80, "control": 40, "asset_multiplier": 2.0, "buffer_days": 30, "volatility": 0.3},
            {"id": "EXP", "label": "出口商", "power": 70, "control": 30, "asset_multiplier": 1.5, "buffer_days": 60, "volatility": 0.2},
        ],
        "edges": [
            {"source": "INI", "target": "TGT", "type": "sanction", "weight": 8},
            {"source": "TGT", "target": "EXP", "type": "demand_loss", "weight": 8, "share": 0.5},
        ],
    }
    m_iso = StrategicSandboxModel(iso_graph, MACRO, shock_target="INI", seed=0, transmission_key="fixed")
    m_iso.run(2)
    dmg2 = {r["id"]: r for r in m_iso.damage_report()}["EXP"]["damage_pct"]
    tgt2 = {r["id"]: r for r in m_iso.damage_report()}["TGT"]["damage_pct"]
    m_iso.run(4)
    dmg6 = {r["id"]: r for r in m_iso.damage_report()}["EXP"]["damage_pct"]
    tgt6 = {r["id"]: r for r in m_iso.damage_report()}["TGT"]["damage_pct"]
    if tgt2 == tgt6 and tgt2 > 0:
        assert abs(dmg6 - dmg2) < 1e-6, f"feedback_loss 跨步重复累乘：{dmg2} -> {dmg6}"

    # 3) 卡片校验：sanction + demand_loss 并存不报覆盖警告；sanction + trade 仍报覆盖警告
    base_payload = {
        "key": "test_bidir",
        "label": "双向测试",
        "profile": "macro",
        "epicenter": "A",
        "steps": 6,
        "step_days": 365,
        "status": "draft",
        "actors": [
            {"id": "A", "label": "甲", "role": "发起", "power": 90},
            {"id": "B", "label": "乙", "role": "受压", "power": 80},
        ],
        "relations": [
            {"source": "A", "target": "B", "type": "sanction", "weight": 8},
            {"source": "B", "target": "A", "type": "demand_loss", "weight": 7, "share": 0.35},
        ],
    }
    errs_ok, warns_ok = card_validation.validate(base_payload, strict=False)
    assert not errs_ok, errs_ok
    assert not any("覆盖前写" in w for w in warns_ok), warns_ok

    dup_payload = copy.deepcopy(base_payload)
    dup_payload["relations"][1]["type"] = "trade"
    _, warns_dup = card_validation.validate(dup_payload, strict=False)
    assert any("覆盖前写" in w for w in warns_dup), warns_dup

    # 4) PyVis 渲染与 UI 推演室接线检查
    _install_pyvis_stub()
    snap = m_chain.snapshot()
    assert snap.graph.get("feedback_edges") and len(snap.graph["feedback_edges"]) == 2
    html = render_network_html(snap, analyze(snap), MACRO)
    assert isinstance(html, str) and len(html) > 0

    ui_src = inspect.getsource(ui)
    assert "feedback_cascade_toggle" in ui_src
    assert "攻防政策推演室" in ui_src
    assert "_render_policy_warroom" in ui_src


def test_trade_data_builder_non_star_and_csv() -> None:
    """真实双边贸易数据底座：内置三矩阵与外部 CSV 均编译为非星型多跳草稿卡 + 平行 demand_loss 边。"""
    from core import ledger, trade_data

    matrices = trade_data.list_matrices()
    keys = {m["key"] for m in matrices}
    assert {"semiconductors_2024", "crude_oil_2024", "critical_minerals_2024"} <= keys

    for mkey, epi in (
        ("semiconductors_2024", "USA"),
        ("crude_oil_2024", "SAU"),
        ("critical_minerals_2024", "CHN"),
    ):
        mat = trade_data.load_trade_matrix(mkey)
        payload, audit = trade_data.build_card_from_trade(mat, epicenter=epi)
        assert payload["status"] == "draft" and "ground_truth" not in payload
        assert not audit["validation_errors"], audit["validation_errors"]
        assert not any("覆盖前写" in w for w in audit["validation_warnings"]), audit["validation_warnings"]
        assert audit["is_non_star"], f"{mkey} 出现星型中心：{audit['star_centers']}"
        assert audit["demand_loss_edges"] >= 10

        card_obj = card_store._card_from_payload(
            payload, None, tuple(audit["validation_errors"]), tuple(audit["validation_warnings"])
        )
        g = card_store.compile_graph(card_obj, MACRO)
        sim = StrategicSandboxModel(
            g, MACRO, shock_target=epi, seed=0, transmission_key="expectation", step_days=60, feedback_cascade=True
        )
        sim.run(6)
        ledger.check_model(sim)
        assert len(sim.feedback_edges) >= 10

    # 自定义双边贸易 CSV 导入测试（离线）
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / "comtrade_sample.csv"
        csv_path.write_text(
            "exporter,importer,value_usd_bn,note\n"
            "USA,TWN,18.0,EDA与设备\n"
            "TWN,CHN,45.0,代工晶圆\n"
            "JPN,TWN,15.0,光刻胶\n"
            "CHN,DEU,22.0,工业模组\n"
            "DEU,FRA,12.0,整车总成\n",
            encoding="utf-8",
        )
        csv_mat = trade_data.load_trade_matrix(csv_path)
        payload, audit = trade_data.build_card_from_trade(csv_mat, epicenter="USA", min_flow_usd_bn=1.0)
        assert not audit["validation_errors"], audit["validation_errors"]
        assert audit["is_non_star"] and audit["demand_loss_edges"] >= 3


def test_financial_fx_and_swift_channel() -> None:
    """金融、汇率、资本外流与次级 SWIFT 清算通道：老卡零漂移、储备货币免疫、三科账平。"""
    from core import cases as case_mod, ledger, params_audit

    # 1) 老历史卡（1973 石油危机）金融通道恒为 0，零漂移
    all_cards, errs = card_store.load_cards(include_draft=True)
    assert not errs, errs
    c73 = next(c for c in all_cards if c.key == "1973_oil_crisis")
    case73 = case_mod.card_to_case(c73)
    m73 = StrategicSandboxModel(
        case73.graph, case73.profile, shock_target=case73.epicenter, seed=0,
        transmission_key="expectation", step_days=case73.step_days,
    )
    m73.run(case73.steps)
    for row in m73.damage_report():
        assert row["finance_loss_pct"] == 0.0 and row["fx_depreciation_pct"] == 0.0 and row["spread_bps"] == 0.0

    # 2) 次级金融制裁情景卡：验证储备货币免疫、薄外储高外币债错配、次级 SWIFT 冻结与反向回流并存
    c_fin = next(c for c in all_cards if c.key == "2026_secondary_financial_sanctions")
    case_fin = case_mod.card_to_case(c_fin)
    m_fin = StrategicSandboxModel(
        case_fin.graph, case_fin.profile, shock_target=case_fin.epicenter, seed=0,
        transmission_key="expectation", step_days=case_fin.step_days, feedback_cascade=True,
    )
    m_fin.run(case_fin.steps)
    ledger.check_model(m_fin)
    rows = {r["id"]: r for r in m_fin.damage_report()}

    # 德国（储备货币区）免疫外币债错配，但承受来自土耳其的反向出口需求回流
    assert rows["DEU"]["finance_loss_pct"] == 0.0 and rows["DEU"]["fx_depreciation_pct"] == 0.0
    assert rows["DEU"]["feedback_rev_pct"] > 0.0
    # 阿根廷（薄外储高外币债）承受典型贬值 + 资产负债表错配 + 利差跳升
    assert rows["ARG"]["fx_depreciation_pct"] >= 15.0 and rows["ARG"]["fx_balance_pct"] >= 1.5
    assert rows["ARG"]["spread_bps"] >= 200.0
    # 土耳其与阿联酋（高 SWIFT 依赖开放枢纽）在次级清算冻结下承受显著金融损失
    assert rows["TUR"]["settlement_pct"] >= 5.0 and rows["TUR"]["finance_loss_pct"] >= 10.0
    assert rows["UAE"]["settlement_pct"] >= 5.0 and rows["UAE"]["finance_loss_pct"] >= 10.0
    # 生产参数审计零死参数
    assert params_audit.dead_params() == []


def test_multi_actor_game_theory_equilibrium_and_tipping() -> None:
    """多方策略博弈引擎：纯策略纳什/斯塔克尔伯格均衡、摇摆方临界点翻转与 UI 接线。"""
    import inspect

    from core import game_theory, trade_data, ui

    analysis = game_theory.analyze_card_game(
        "2026_secondary_financial_sanctions",
        target="RUS",
        swing_actors=["TUR", "UAE", "IND"],
        model_key="expectation",
    )
    assert analysis.total_profiles == 243
    assert analysis.stackelberg is not None
    assert len(analysis.tipping_scan) == 5
    # 次级威慑从 0% 抬升到 100% 时，联盟配合率显著跃升（高 SWIFT 枢纽 TUR/UAE 翻转配合）
    assert analysis.tipping_scan[-1].compliance_rate > analysis.tipping_scan[0].compliance_rate
    assert "TUR" in analysis.tipping_scan[-1].flipped_to_comply
    assert "UAE" in analysis.tipping_scan[-1].flipped_to_comply

    md = game_theory.format_markdown(analysis)
    assert "多方策略博弈与联盟稳固度分析" in md and "次级制裁威慑临界点扫描" in md
    ctx = game_theory.to_context_dict(analysis)
    assert ctx["stackelberg"]["compliance_rate"] == analysis.stackelberg.compliance_rate

    # 端到端串联：直接把 trade_data 编译出的半导体多跳图送入多方策略博弈求解
    mat = trade_data.load_trade_matrix("semiconductors_2024")
    payload, audit = trade_data.build_card_from_trade(mat, epicenter="USA", shock_mode="export_control")
    card_obj = card_store._card_from_payload(
        payload, None, tuple(audit["validation_errors"]), tuple(audit["validation_warnings"])
    )
    g = card_store.compile_graph(card_obj, MACRO)
    semi_game = game_theory.solve_game_on_graph(
        g, MACRO, label="半导体多跳博弈", epicenter="USA", target="CHN", max_swings=2
    )
    assert semi_game.total_profiles == 81 and len(semi_game.swing_ids) == 2

    ui_src = inspect.getsource(ui)
    assert "_render_trade_builder_panel" in ui_src
    assert "多方策略博弈与动态选边" in ui_src
    assert "金融、汇率与次级清算" in ui_src


def test_xuanji_concept_kb_covers_all_modules() -> None:
    """璇玑引导概念知识库：覆盖全系统全部核心概念、口语别名、13 篇手册检索与 UI 内嵌面板。"""
    import inspect

    from core import glossary, glossary_qa, manual, ui

    cat = glossary_qa.catalog()
    assert len(cat) >= 80, f"全系统概念库数量偏少：{len(cat)}"
    required = (
        "pp（百分点）",
        "惰性陷阱",
        "高杠杆护盾",
        "三科记账",
        "四道名次闸",
        "事实闸",
        "依赖边消融",
        "参数悬崖",
        "历史可迁移教训",
        "双向需求回流",
        "金融与汇率通道",
        "外币债资产负债表错配",
        "储备货币免疫",
        "次级清算冻结",
        "攻防政策推演室",
        "多方策略博弈",
        "纯策略纳什均衡",
        "斯塔克尔伯格均衡",
        "次级制裁翻转临界点",
        "真实贸易矩阵建图",
        "结构脆弱度指数",
        "三档物理口径",
        "冲击缓冲饱和比",
        "震中触发标记",
        "璇玑模型档位",
        "全库卡容与工具族",
        "开源双协议",
    )
    for term in required:
        assert term in cat and term in glossary.TERMS, f"缺失核心概念：{term}"

    grouped = {n for _, names in glossary.GROUPS for n in names}
    assert set(cat) == set(glossary.TERMS) == grouped, (
        f"概念库与下拉分组未 100% 对齐：ungrouped={set(glossary.TERMS)-grouped}, extra_only={set(cat)-set(glossary.TERMS)}"
    )

    # 口语与英文缩写直答命中，且不误伤因果题或无关英文词
    assert glossary_qa.match("0pp是什么意思") == "pp（百分点）"
    assert glossary_qa.match("什么是惰性陷阱") == "惰性陷阱"
    assert glossary_qa.match("demand_loss 怎么理解") == "双向需求回流"
    assert glossary_qa.match("什么是斯塔克尔伯格均衡") == "斯塔克尔伯格均衡"
    assert glossary_qa.match("SWIFT 清算冻结啥意思") == "次级清算冻结"
    assert glossary_qa.match("什么是次级制裁临界点") == "次级制裁翻转临界点"
    assert glossary_qa.match("三档物理口径怎么区分") == "三档物理口径"
    assert glossary_qa.match("震中 -30% 是发起方自我反噬吗") == "震中触发标记"
    assert glossary_qa.match("利润率下限封顶 saturated 95%") == "饱和度"
    assert glossary_qa.match("璇玑怎么切换 qwen-max 模型") == "璇玑模型档位"
    assert glossary_qa.match("开源用的是什么协议") == "开源双协议"
    assert glossary_qa.match("全库有多少张历史卡") == "全库卡容与工具族"
    assert glossary_qa.match("what is apple") is None, "短英文别名 pp 不应误匹配 apple"
    assert glossary_qa.match("案例里德国为什么排第三") is None
    assert glossary_qa.match("分析当前结构社区的脆弱性") is None

    overview = glossary_qa.answer("这个系统有哪些概念？")
    assert overview and "全系统概念知识库" in overview and "多方策略博弈" in overview

    # 13 篇系统手册自动同步并可精准召回新增机制章节
    with tempfile.TemporaryDirectory() as tmp:
        tmp_db = Path(tmp) / "manual.sqlite3"
        stats = manual.stats(tmp_db)
        assert int(stats["documents"]) >= 13, stats
        for query, expect in (
            ("为什么会出现惰性陷阱", "惰性"),
            ("外币债资产负债表错配", "外币债"),
            ("斯塔克尔伯格先手均衡", "斯塔克尔伯格"),
            ("真实双边贸易矩阵一键建图", "非星型"),
        ):
            hits = manual.search(query, limit=3, path=tmp_db)
            assert hits and any(expect in h.body for h in hits), (query, [h.title for h in hits])

    ui_src = inspect.getsource(ui)
    assert "璇玑概念知识库" in ui_src
    assert "xuanji_kb_group" in ui_src
    assert "catalog_overview_markdown" in ui_src
    assert "发起方与受害方分账" in ui_src
    assert "冲击源（不计受害）" in ui_src
    assert "含结构性自伤" not in ui_src

    from core import geomap
    gm_src = inspect.getsource(geomap)
    assert "冲击触发源（不计入受害" in gm_src
    assert "不含冲击源" in gm_src

    from core import derive, policy_advisor, cards as card_mod
    d_tech = derive.compute("tech_substitution", {"self_sufficiency": 0.4})
    assert d_tech is not None and abs(d_tech.value - 36.0) < 1e-6
    all_cards, _ = card_mod.load_cards(include_draft=True)
    s6088 = next((c for c in all_cards if c.key == "2026_us_s6088_ecma_chip_act"), None)
    if s6088 is not None:
        pb = policy_advisor.advise_policy(s6088, target="CHN", initiator="USA")
        by_key = {o.key: o for o in pb.defensive_options}
        assert by_key["boost_self_sufficiency"].target_delta_pp <= -5.0, "芯片禁令下国产替代必须是高杠杆真护盾"
        assert abs(by_key["diversify_markets"].target_delta_pp) < 1.0, "芯片进口禁令下单纯扩出口市场应为惰性"
        assert abs(by_key["expand_stockpile"].target_delta_pp) < 1.0, "芯片永久封锁下囤短期库存应为惰性"

        # 1) 多方博弈守方 shield 必须与 tech_substitution 对齐（选出国产替代减损）
        from core import game_theory, multi_round, sensitivity

        ga = game_theory.analyze_card_game(
            s6088, initiator="USA", target="CHN", swing_actors=["NLD", "JPN", "KOR"]
        )
        assert ga.stackelberg.tgt_move == "shield", f"预期守方最优选 shield，实际为 {ga.stackelberg.tgt_move}"
        assert ga.stackelberg.target_damage <= 18.0, ga.stackelberg.target_damage

        # 2) 连环多回合状态继承兵棋（S.6088 -> 稀土反制）
        re_card = next((c for c in all_cards if c.key == "2026_us_s6088_rare_earth_counterstrike"), None)
        if re_card is not None:
            camp = multi_round.run_campaign([s6088, re_card], carryover_decay=0.5)
            assert len(camp.rounds) == 2
            by_actor = {s.actor_id: s for s in camp.actor_summaries}
            assert by_actor["NLD"].hit_rounds == 2 and by_actor["NLD"].carryover_amplification_pp > 0.0
            assert by_actor["USA"].total_satellite_usd_bn > by_actor["CHN"].total_satellite_usd_bn * 5.0

        # 3) ±20% 参数扰动误差带体检
        sr = sensitivity.audit_sensitivity(s6088, target="CHN", initiator="USA", perturbation=0.20, n_draws=24)
        assert sr.rank1_actor == "SGP" and sr.rank1_stability >= 0.80
        assert sr.spearman_mean >= 0.85
        lev_by_k = {l.key: l for l in sr.lever_bands}
        assert lev_by_k["boost_self_sufficiency"].effective_prob >= 0.90
        assert abs(lev_by_k["diversify_markets"].p90_delta_pp) < 1.0


def test_historical_library_expansion_coverage() -> None:
    """历史库精准补齐守卫：63 张历史卡中金融/关税/制裁限制/出口管制全部达 ≥5 例门槛，且 12 张新卡均非星型。"""
    from collections import Counter

    from core import analogue, backtest, cases as case_mod, ledger, metrics

    all_cards, probs = card_store.load_cards(include_draft=True)
    assert not probs, probs
    hist = [c for c in all_cards if c.usable and c.ground_truth]
    assert len(hist) >= 63, len(hist)

    inst_counts = Counter(c.instrument for c in hist)
    family_counts = Counter(
        analogue.instrument_family(c.instrument) for c in hist if c.instrument
    )
    for inst_name, floor in (
        ("financial_sanction", 5),
        ("tariff", 5),
        ("trade_restriction", 4),
        ("export_control", 7),
    ):
        assert inst_counts[inst_name] >= floor, (inst_name, inst_counts[inst_name])
    assert family_counts["trade_restriction"] >= 11, family_counts["trade_restriction"]

    new12 = (
        "1997_asian_financial_crisis",
        "2012_iran_swift_exclusion",
        "2018_turkey_lira_crisis",
        "2022_russia_swift_sanctions",
        "2022_fed_hike_em_squeeze",
        "1930_smoot_hawley_tariff",
        "2002_us_steel_tariffs",
        "2018_us_steel_aluminum_232",
        "2018_iran_jcpoa_withdrawal",
        "2020_china_australia_trade",
        "1987_us_japan_semiconductor_accord",
        "2019_huawei_entity_list",
    )
    by_k = {c.key: c for c in hist}
    for k in new12:
        c = by_k[k]
        assert not c.errors, (k, c.errors)
        assert any(r.type == "demand_loss" for r in c.relations), f"{k} 缺少平行 demand_loss 边"
        case = case_mod.card_to_case(c)
        m = StrategicSandboxModel(
            case.graph,
            case.profile,
            shock_target=case.epicenter,
            seed=0,
            transmission_key="expectation",
            step_days=case.step_days,
            feedback_cascade=True,
        )
        m.run(case.steps)
        ledger.check_model(m)
        assert not metrics.analyze(m.snapshot()).star_center, f"{k} 不应为星型拓扑"
        rows = m.damage_report()
        assert not any(r.get("saturated") for r in rows), f"{k} 不应触及利润率封顶"
        victims = [r["id"] for r in rows if r["id"] != case.epicenter]
        ov = backtest.overlap_at_k(victims[:3], list(c.ground_truth.ranked)[:3])
        assert ov >= 0.66, (k, ov, victims[:3], c.ground_truth.ranked[:3])

    # 2026 次级金融制裁情景卡现在应能直接检索到 5 例金融历史锚点池
    assert analogue.pool_size("2026_secondary_financial_sanctions") >= 5


def test_enterprise_edition_end_to_end() -> None:
    """企业版全栈回归：两套尺度卡池、regulation 缓冲修复、真实供应链矩阵与 CSV、现金跑道、企业攻防与商业排他博弈。"""
    from core import (
        cases as case_mod,
        channels,
        exposure,
        game_theory,
        glossary_qa,
        intel,
        ledger,
        manual,
        metrics,
        policy_advisor,
        supply_chain,
    )

    # 1) 两套入口彻底收敛：仅保留地缘宏观版 Graph.py 与企业版 Graph_Micro.py，移除多余 Graph_Macro.py
    repo_root = Path(__file__).resolve().parents[2]
    assert (repo_root / "Graph.py").exists() and (repo_root / "Graph_Micro.py").exists()
    assert not (repo_root / "Graph_Macro.py").exists(), "Graph_Macro.py 已合并至 Graph.py，不应保留多余入口"
    all_cards, probs = card_store.load_cards(include_draft=True)
    assert not probs, probs
    geo_keys = {c.key for c in all_cards if c.serves("geo")}
    macro_keys = {c.key for c in all_cards if c.serves("macro")}
    micro_keys = {c.key for c in all_cards if c.serves("micro")}
    assert geo_keys == macro_keys and len(geo_keys) >= 49
    assert not (geo_keys & micro_keys)
    assert len(micro_keys) >= 27

    # 2) 企业版 regulation 缓冲映射修复
    assert MICRO.buffer_kind("regulation") == "approved_capacity"
    assert MICRO.buffer_kind("capital_flow") == "cash_runway"

    # 3) 财报基线查询替换伪造样本
    catl_snap = intel.financial_snapshot_stub("宁德时代 (CATL)")
    assert "本地公开年报财务基线命中" in catl_snap and "供应商 A" not in catl_snap
    unknown_snap = intel.financial_snapshot_stub("未知测试企业XYZ")
    assert "本地财报基线未命中" in unknown_snap and "模拟财报数据 API" not in unknown_snap

    # 4) 内置 3 套企业多跳供应链矩阵 + CSV 解析编译
    listed = supply_chain.list_supply_chains()
    assert len(listed) >= 3
    for item in listed:
        mat = supply_chain.load_supply_chain(item["key"])
        payload, audit = supply_chain.build_card_from_supply_chain(mat)
        assert not audit["validation_errors"], (item["key"], audit["validation_errors"])
        assert audit["is_non_star"] is True, item["key"]
        assert audit["feedback_edges"] >= 5, (item["key"], audit)
        card_obj = card_store._card_from_payload(payload, None, (), ())
        graph = card_store.compile_graph(card_obj, MICRO)
        health = supply_chain.firm_health_table(graph)
        assert len(health) == audit["actors"]

    csv_sample = (
        "supplier,customer,annual_usd_bn,relation_type,note\n"
        "TSMC,NVDA,28.5,supply_chain,先进制程\n"
        "NVDA,FOXCONN,36.0,supply_chain,AI机柜\n"
        "NVDA,SMCI,13.5,capital_flow,账期约束\n"
        "FOXCONN,MSFT,28.0,supply_chain,云交付\n"
        "NVDA,AMD,7,competition,竞品替代\n"
    )
    csv_mat = supply_chain.parse_supply_chain_csv(csv_sample, name="unit_erp")
    csv_payload, csv_audit = supply_chain.build_card_from_supply_chain(csv_mat, shock_mode="credit_crunch")
    assert not csv_audit["validation_errors"], csv_audit["validation_errors"]
    assert csv_audit["is_non_star"] is True

    # 5) 2026 企业情景卡：cash_runway 实算、0 触顶、企业攻防杠杆与商业排他博弈全通电
    for key, tgt in (("2026_ai_gpu_supply_crunch", "CRWV"), ("2026_ev_price_war_payment_squeeze", "NIO")):
        card = next(c for c in all_cards if c.key == key)
        assert not card.errors, (key, card.errors)
        case = case_mod.card_to_case(card)
        cov = channels.audit_case(case, model_key="expectation")
        assert cov["cash_runway"] > 0, (key, cov)

        m = StrategicSandboxModel(
            case.graph,
            case.profile,
            shock_target=case.epicenter,
            seed=0,
            transmission_key="expectation",
            step_days=case.step_days,
            feedback_cascade=True,
        )
        m.run(case.steps)
        ledger.check_model(m)
        assert not metrics.analyze(m.snapshot()).star_center, key
        assert not any(r.get("saturated") for r in m.damage_report()), key

        diag = exposure.diagnose_target(card, tgt, allow_fact=True, check_robust=False)
        cliff_fields = {p.field_name for p in diag.param_cliffs}
        assert {"asset_multiplier", "cash_usd_bn", "daily_opex_usd_bn"} <= cliff_fields, cliff_fields

        brief = policy_advisor.advise_policy(card, target=tgt, allow_fact=True, check_robust=False)
        def_map = {o.key: o.target_delta_pp for o in brief.defensive_options}
        off_map = {o.key: o.target_delta_pp for o in brief.offensive_options}
        assert def_map["deleverage_balance_sheet"] <= -5.0, (key, def_map)
        assert def_map["extend_cash_runway"] <= -5.0, (key, def_map)
        assert off_map["squeeze_credit"] >= 5.0, (key, off_map)
        assert "squeeze_credit" not in def_map

        game_res = game_theory.analyze_card_game(card, target=tgt)
        assert game_res.profile_key == "micro"
        game_md = game_theory.format_markdown(game_res)
        assert "企业供应链排他博弈" in game_md and "商业排他威慑临界点" in game_md

    # 6) 璇玑概念库与手册第 14 章覆盖企业版概念
    for q in ("什么是两套尺度架构", "现金跑道是什么意思", "什么是商业排他博弈", "二供分流什么意思"):
        ans = glossary_qa.answer(q)
        assert ans and "误读" in ans, (q, ans)
    hits = manual.search("企业财务健康体检 现金跑道 商业排他博弈", limit=3)
    assert hits and any("14_" in str(h.source) or "企业版" in str(h.title) for h in hits), hits


def test_consulting_deliverable_kit_end_to_end() -> None:
    """企业战略咨询一键交付引擎回归：8 大高客单价赛道、新增情景卡、物理口径分类与零外链 HTML 交付件。"""
    from core import (
        cases as case_mod,
        consulting_kit,
        glossary_qa,
        ledger,
        metrics,
        supply_chain,
    )

    assert len(consulting_kit.CONSULTING_TRACKS) == 8

    # 1) 新增商业咨询与地缘情景卡：非星型、0 触顶、账目严丝合缝、三档物理口径正常分类
    all_cards, probs = card_store.load_cards(include_draft=True)
    assert not probs, probs
    for key in (
        "2026_outbound_mexico_vietnam_tariff",
        "2026_big_customer_dependency_churn",
        "2026_global_tariff_origin_audit",
        "2026_taiwan_strait_gray_quarantine",
        "2026_boj_yen_carry_unwind",
        "2026_ai_capex_slowdown_optical_chain",
        "2026_crossborder_t86_overseas_warehouse",
        "2026_biopharma_cxo_biosecure_decouple",
    ):
        c = next(x for x in all_cards if x.key == key)
        assert not c.errors, (key, c.errors)
        case = case_mod.card_to_case(c)
        m = StrategicSandboxModel(
            case.graph,
            case.profile,
            shock_target=case.epicenter,
            seed=0,
            transmission_key="expectation",
            step_days=case.step_days,
            feedback_cascade=True,
        )
        m.run(case.steps)
        ledger.check_model(m)
        assert not metrics.analyze(m.snapshot()).star_center, key
        rows = m.damage_report()
        assert not any(r.get("saturated") for r in rows), key
        anchor = ledger.classify_damage_anchor(
            rows,
            shock_target=str(case.epicenter or ""),
            country_scale=bool(case.profile.country_scale),
            step_days=case.step_days,
        )
        assert anchor.tier in ("unanchored_index", "anchored_bill", "composite_mixed"), (key, anchor)

    # 2) 出海关税选址赛道一键生成完整董事会交付报告（Markdown + 零外链可打印 PDF HTML）
    rep = consulting_kit.generate_consulting_report(
        track_key="outbound_tariff",
        client_name="示例制造出海董事会",
        check_robust=False,
    )
    assert rep.target_id == "MX_PLANT"
    assert rep.baseline_target_damage > 30.0
    assert rep.executive_summary and rep.roadmap_30d and rep.roadmap_90d and rep.stop_doing
    md_text = consulting_kit.format_markdown(rep)
    assert "30 / 90 / 180 天董事会落地路线图" in md_text and "立即叫停清单" in md_text
    html_text = consulting_kit.format_html(rep)
    assert "<!DOCTYPE html>" in html_text and "示例制造出海董事会" in html_text
    assert "http://" not in html_text and "https://" not in html_text, "HTML 交付件不得引入任何外部 CDN 链接"

    # 3) 客户自定义 CSV 图谱（无卡片路径）也能一键出全套报告
    mat = supply_chain.load_supply_chain("cbam_green_export_2026")
    payload, audit = supply_chain.build_card_from_supply_chain(mat)
    assert not audit["validation_errors"] and audit["is_non_star"]
    card_obj = card_store._card_from_payload(payload, None, (), ())
    live_graph = card_store.compile_graph(card_obj, MICRO)
    live_rep = consulting_kit.generate_consulting_report(
        track_key="regulatory_reshuffle",
        client_name="某对欧钢铝出口集团",
        graph_data=live_graph,
        profile=MICRO,
        initiator="EU_CBAM_REG",
        target="HIGH_CARBON_EXP",
    )
    assert live_rep.target_id == "HIGH_CARBON_EXP"
    assert live_rep.edge_impacts and live_rep.defensive_options
    assert "某对欧钢铝出口集团" in consulting_kit.format_html(live_rep)

    # 4) 璇玑概念库覆盖咨询交付中心
    ans = glossary_qa.answer("什么是企业咨询交付中心")
    assert ans and "误读" in ans








