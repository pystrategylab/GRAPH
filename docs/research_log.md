
## Cycle 2026-12-17T10:54:16 — BASELINE_ONLY
- 选中：`fact-gate-hard`（P0 / engineering）
- 问题：草稿/反事实/证据缺口卡是否应默认禁止具名排名，而不是只出警告？
- 验收：CLI/UI 默认拒绝或显式 --allow-draft；测试覆盖；不降低现有 flat/scope/analogue 闸。
- 基线：cards=58，fact_gate={'counterfactual': 3, 'scenario': 4, 'draft': 7, 'evidence_gap': 4, 'stale': 0}，tests: 5 过 / 0 败，留一=39/51

## Cycle 2026-12-17T20:54:31 — BASELINE_ONLY
- 选中：`advisor-rules-star-and-no-hallucination`（P0 / engineering）
- 问题：璇玑提示词是否把星型介数、模型/种子口径、禁止编造不存在的 2.0 倍对抗放大写成硬规则？
- 验收：core/advisor.py 的 _SHARED_RULES 明确约束；用 1973 场景回归检查；测试或脚本断言存在。
- 基线：cards=58，fact_gate={'counterfactual': 3, 'scenario': 4, 'draft': 7, 'evidence_gap': 4, 'stale': 0}，tests: 6 过 / 0 败，留一=39/51

## Cycle 2026-12-17T20:54:31 — ACCEPTED fact-gate-hard（已直接落盘）
- 变更：`core/verdict.py` 新增 `fact_gate` 硬闸；`run_verdict.py` 默认屏蔽、`--allow-draft` 显式放行；`core/advisor.py`/`core/ui.py` 同步。
- 验证：`FINAL_OK`；BIS 卡默认 `flat`（gate=fact），`--allow-draft` 才输出名次。

## Cycle 2026-12-17T20:56:16 — BASELINE_ONLY
- 选中：`card-pharma-api`（P1 / data）
- 问题：美国医药 API/成品药进口依赖是否缺卡？
- 验收：新增 scenario/verified 卡；有 as_of/sources/evidence；角色可判；不伪造 ground truth。
- 基线：cards=58，fact_gate={'counterfactual': 3, 'scenario': 4, 'draft': 7, 'evidence_gap': 4, 'stale': 0}，tests: 7 过 / 0 败，留一=39/51

## Cycle 2026-12-17T20:56:17 — ACCEPTED advisor-rules-star-and-no-hallucination（已直接落盘）
- 变更：`core/advisor.py` `_SHARED_RULES` 增加星型介数/结构社区/模型口径/禁止编造机制规则；simulation 上下文补 `transmission_key/seed/step_days`。
- 验证：`FINAL_OK`（含 `test_advisor_rules_forbid_star_hub_and_hallucination`）。

## Cycle 2026-12-17T21:17:04 — BASELINE_ONLY
- 选中：`card-cobalt`（P1 / data）
- 问题：刚果金 2026-11-30 钴出口暂停是否缺卡？
- 验收：卡有来源与假设；作为情景卡而非史料；5 模型命中与角色可查。
- 基线：cards=59，fact_gate={'counterfactual': 3, 'scenario': 5, 'draft': 8, 'evidence_gap': 4, 'stale': 0}，tests: 8 过 / 0 败，留一=39/51

## Cycle 2026-12-17T21:17:05 — ACCEPTED card-pharma-api（已直接落盘）
- 变更：新增 `cards/2026_us_pharma_api_dependence.yaml`（draft/scenario，as_of、sources、evidence、calibration judgment）；`actor_role` 对无 ground_truth 情景卡按 actor.role 推断。
- 实跑：`run_verdict` 事实闸默认 flat（gate=fact 待测名次），美国 2.60% GDP（情景，非事实）；角色 USA=victim、CHN=epicenter、IND=beneficiary。
- 验证：`FINAL_OK`（含 `test_pharma_scenario_roles_and_fact_gate`）。

## Cycle 2026-12-17T21:40:18 — BASELINE_ONLY
- 选中：`hub-audit-1979`（P1 / research）
- 问题：1979 第二次石油危机是否存在与 1973 不同的结构/流量/政策枢纽结构？
- 验收：生成多指标审计并与 1973 对照；不把结构介数当客观枢纽。
- 基线：cards=60，fact_gate={'counterfactual': 3, 'scenario': 6, 'draft': 9, 'evidence_gap': 4, 'stale': 0}，tests: 9 过 / 0 败，留一=39/51

## Cycle 2026-12-17T21:40:18 — ACCEPTED card-cobalt（已直接落盘）
- 变更：新增 `cards/2026_drc_cobalt_suspension.yaml`（draft/scenario，as_of、sources、evidence、calibration）；`actor_role` 可判 COD=epicenter、CHN/USA=受害、AUS=受益。
- 实跑：事实闸拦截，flat（gate=fact）；中国 9.90 > 美国 2.10 > 德国 1.60 > 韩国 1.10 > 日本 1.00（情景，非事实）。
- 验证：`FINAL_OK`（含 `test_cobalt_scenario_roles_and_fact_gate`）。
