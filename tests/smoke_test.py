"""核心链路冒烟测试聚合入口（无需 pytest，支持按模块筛选与 --fast）。

    python tests/smoke_test.py                      # 全量运行（全部 148 条）
    python tests/smoke_test.py --fast               # 跳过含全库 bt.run() 的慢测试
    python tests/smoke_test.py --suite analogue     # 只跑指定子套件

测试已按领域拆入 ``tests/suites/``：
    core_engine      引擎、传导模型、指标、派生公式、记账、地图
    cards_kb         卡片校验、史料库、手册库、术语、GDELT、入库、阵营表
    analogue_prior   历史同构坐标、并列带、留一法、先验、经验一致性
    backtest_audit   回测、分辨力、参数承重审计、反事实、敏感性、分支对照
    gates_scenarios  事实闸、名次判据、枢纽审计、璇玑参谋与情景卡
    architecture_sim 无环分层 AST 守卫、历史同构推演闭环、1979 枢纽对照
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from suites import (  # noqa: E402
    analogue_prior,
    architecture_sim,
    backtest_audit,
    cards_kb,
    core_engine,
    gates_scenarios,
)
from suites.analogue_prior import *  # noqa: E402,F401,F403
from suites.architecture_sim import *  # noqa: E402,F401,F403
from suites.backtest_audit import *  # noqa: E402,F401,F403
from suites.cards_kb import *  # noqa: E402,F401,F403
from suites.core_engine import *  # noqa: E402,F401,F403
from suites.gates_scenarios import *  # noqa: E402,F401,F403
from suites.shared import CHAIN, SAMPLE  # noqa: E402,F401

SUITES = {
    "core": core_engine,
    "core_engine": core_engine,
    "cards": cards_kb,
    "cards_kb": cards_kb,
    "analogue": analogue_prior,
    "analogue_prior": analogue_prior,
    "backtest": backtest_audit,
    "backtest_audit": backtest_audit,
    "gates": gates_scenarios,
    "gates_scenarios": gates_scenarios,
    "arch": architecture_sim,
    "architecture_sim": architecture_sim,
}

ORDERED_TESTS: tuple[str, ...] = (
    "test_schemas",
    "test_normalize",
    "test_engine",
    "test_metrics",
    "test_render_and_context",
    "test_transmission_models",
    "test_expectation_determinism",
    "test_expectation_chain",
    "test_parameter_hygiene",
    "test_impact_has_no_hidden_probability_cap",
    "test_param_names_match_their_arithmetic",
    "test_case_power_classification",
    "test_model_board_requires_significance",
    "test_substitution_reach_counts_only_victims",
    "test_new_case_substitution_reaches_truth",
    "test_analogue_thin_dimension",
    "test_static_coordinates_do_not_need_simulation",
    "test_phenomenon_is_card_data_not_code",
    "test_draft_cards_never_enter_reference_pool",
    "test_calibration_is_checked_without_ground_truth",
    "test_settlement_separates_no_record_from_zero_record",
    "test_commodity_share_is_derived_from_bill",
    "test_price_ranking_is_limited_to_invoiced_nodes",
    "test_verdict_lets_reference_group_block_ranking",
    "test_leave_one_out_reports_whether_it_can_fail",
    "test_conflict_dimension_has_support",
    "test_conflict_magnitude_anchored",
    "test_amplitude_dispersion_flagged",
    "test_magnitude_caliber_declared",
    "test_magnitude_ceiling_disclosed",
    "test_price_shock_caliber_declared",
    "test_gdp_amplitude_is_input_product",
    "test_amplitude_table_names_no_model",
    "test_severity_scale_ranking_immunity",
    "test_geomap_selfcontained_and_complete",
    "test_buffer_kind_coverage",
    "test_compare",
    "test_gdelt_pipeline",
    "test_merge_attributes",
    "test_backtest",
    "test_holdout_split_and_coverage",
    "test_branch_compare_threshold",
    "test_module_level_params_are_audited",
    "test_accumulate_hits_is_off_by_default_and_effective_when_on",
    "test_card_time_scale_guard",
    "test_verdict_text_matches_tier_structure",
    "test_ingest_optional_pipeline",
    "test_ai_labels_do_not_invent_mechanisms",
    "test_geo_channels_off_by_default_and_bounded",
    "test_alignment_registry_is_sourced",
    "test_lessons_are_self_consistent",
    "test_embargo_is_honored_without_geo_channels",
    "test_repo_files_are_writable",
    "test_glossary_qa_covers_every_term_plainly",
    "test_coordinate_columns_have_tooltips",
    "test_diff_text_is_human_readable",
    "test_coordinate_guide_is_written_down",
    "test_glossary_sidebar_extends_coordinate_entries",
    "test_kb_refuses_when_terms_absent_and_skips_templates",
    "test_manual_docs_use_current_terminology",
    "test_kb_and_citations",
    "test_cards",
    "test_card_match",
    "test_dimensions",
    "test_derivations",
    "test_buffer_policy",
    "test_moratorium_approved_share_is_traced_to_its_own_arithmetic",
    "test_access_buffer_uses_approved_pipeline",
    "test_cost_share_is_a_cost_rate_not_a_margin",
    "test_datacenter_cost_share_matches_reported_margin",
    "test_cost_caliber_guards_the_direction_of_the_field",
    "test_asset_multiplier_has_no_meaning_for_states",
    "test_domestic_pass_through_discounts_the_bill_channel",
    "test_terms_of_trade_is_not_discounted_by_pass_through",
    "test_binding_import_respects_reserve_currency",
    "test_buffer_input_warning_only_flags_live_dimensions",
    "test_time_horizon",
    "test_market_access_buffer",
    "test_substitution",
    "test_scarcity_rent",
    "test_rent_decay",
    "test_net_import_cover",
    "test_geographic_risk",
    "test_power_anchor_and_rigidity",
    "test_mass_vs_control",
    "test_price_channel",
    "test_historical_analogue",
    "test_analogue_group_dimensions",
    "test_regulatory_cost",
    "test_nem3_case",
    "test_saturation_visibility",
    "test_counterfactual",
    "test_sensitivity",
    "test_conflict_channel",
    "test_net_exporter",
    "test_manual_kb",
    "test_manual_kb_sync",
    "test_ledger_identity",
    "test_verdict_suppresses_flat",
    "test_channel_counterexamples",
    "test_transit_share_denominator",
    "test_physical_channel_has_no_stock_depletion",
    "test_manual_chunks_and_recall",
    "test_scene_fingerprint_matches_card_fingerprint",
    "test_ai_analogue_declares_shock_source",
    "test_ai_analogue_skips_missing_dims",
    "test_ai_verdict_guards",
    "test_price_shock_share_caliber_declared",
    "test_aggregation_is_order_independent",
    "test_duel_excludes_non_discriminating_cases",
    "test_caliber_conflict_excluded_from_vote",
    "test_scenario_table_does_not_use_three_seeds",
    "test_prior_warnings_respects_role_and_caliber",
    "test_prior_adoption_is_explicit_and_bounded",
    "test_cross_type_candidates_are_research_only",
    "test_policy_cards_compute_access_buffer_from_export_inputs",
    "test_analogue_band_does_not_split_ties",
    "test_instrument_pool_prefers_same_tool",
    "test_outcome_overlap_is_the_candidates_own_fidelity",
    "test_outcome_overlap_uses_requested_model",
    "test_outcome_profile_reports_model_dependence",
    "test_anchor_verdict_threshold_is_explicit",
    "test_fact_gate_marks_counterfactual_and_evidence_gaps",
    "test_1980_grain_embargo_splits_us_roles",
    "test_2018_retaliation_has_us_export_victims",
    "test_hub_audit_is_layered_and_sensitive",
    "test_fact_gate_hard_blocks_ranking",
    "test_advisor_rules_forbid_star_hub_and_hallucination",
    "test_pharma_scenario_roles_and_fact_gate",
    "test_cobalt_scenario_roles_and_fact_gate",
    "test_actor_role_checks_us_role",
    "test_export_loss_satellite_is_separate",
    "test_duplicate_edge_pairs_are_warned",
    "test_hormuz_has_bill_backed_price_scope",
    "test_anchor_label_and_pool_size",
    "test_instrument_pool_audit_reports_thin_families",
    "test_decision_context_exposes_gates",
    "test_core_has_no_dependency_cycles",
    "test_analogue_sim_end_to_end",
    "test_hub_audit_1979_compares_with_1973",
    "test_exposure_engine_end_to_end",
    "test_policy_advisor_end_to_end",
    "test_directed_demand_loss_coexists_with_forward_edge",
    "test_trade_data_builder_non_star_and_csv",
    "test_financial_fx_and_swift_channel",
    "test_multi_actor_game_theory_equilibrium_and_tipping",
    "test_xuanji_concept_kb_covers_all_modules",
    "test_historical_library_expansion_coverage",
    "test_enterprise_edition_end_to_end",
    "test_consulting_deliverable_kit_end_to_end",
)

FAST = "--fast" in sys.argv[1:]


def _selected_tests(argv: list[str]) -> list[str]:
    if "--suite" in argv:
        idx = argv.index("--suite")
        if idx + 1 >= len(argv):
            raise SystemExit(f"--suite 需要套件名：{sorted(SUITES)}")
        key = argv[idx + 1]
        mod = SUITES.get(key)
        if mod is None:
            raise SystemExit(f"未知测试套件：{key}（可选：{sorted(SUITES)}）")
        mod_names = {
            name for name, obj in inspect.getmembers(mod, inspect.isfunction)
            if name.startswith("test_") and obj.__module__ == mod.__name__
        }
        return [name for name in ORDERED_TESTS if name in mod_names]
    return list(ORDERED_TESTS)


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    fast = "--fast" in args or FAST
    skipped: list[str] = []
    for name in _selected_tests(args):
        test = globals()[name]
        if fast and "bt.run(" in inspect.getsource(test):
            skipped.append(name)
            print(f"[skip] {name}（含全库回测，--fast 跳过）")
            continue
        test()
        print(f"[ok] {name}")
    if skipped:
        print(
            f"\n[fast] 已跳过 {len(skipped)} 条含全库回测的测试：{'、'.join(skipped)}\n"
            "       这些**未经验证**。发布前请跑一次不带 --fast 的全量。"
        )
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
