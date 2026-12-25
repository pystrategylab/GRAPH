"""璇玑（Xuanji）参谋：上下文构建 + 对话。

关键设计：图谱数据与「已算好的数学结论」一起投喂给 LLM，
让模型做「翻译与叙事」，而不是让模型自己去数拓扑——避免幻觉数值。
"""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

import networkx as nx
from . import glossary_qa
from . import ledger
from . import llm

from .engine import StrategicSandboxModel
from .kb import Hit, format_evidence
from .metrics import TopologyReport
from .profiles import Profile

_CITATION = re.compile(r"\[([EM])(\d+)\]")

_EVIDENCE_RULES = """
【史料引用法则】：
下方是本地史料库命中的证据段落，编号形如 [E12]。
凡涉及具体数字、时间、政策细节的陈述，必须依据证据并在句末标注编号；
证据未覆盖的部分要明确说明"史料未载"，不得用常识补齐。
"""


_MANUAL_RULES = """
【系统手册法则】：
下方【系统手册】是本系统的使用说明、指标定义、机制算法与判据标准，编号形如 [M3]。
当问题涉及下列任何一类时，必须依据手册作答并标注编号：
- 怎么用、按钮在哪、某条路径怎么走；
- 某个指标怎么读、阈值是多少、什么叫并列；
- 某个机制怎么算（五个传导模型、七种缓冲口径、替代边、两条通道怎么分账）；
- 判据怎么分档（flat / ceiling / consensus / blocked / discriminating，什么样的案例有资格投票）；
- 两处数字口径为什么不一致（幅度口径、尺度、解析上限、为什么排不出名次）；
- 历史同构的距离怎么读、超极差是什么意思。

手册里的数字是本系统的实况，不得用外部常识或印象覆盖；手册未载的具体数值，直接说「手册未载」。
手册与史料是两条独立的证据道：
- 手册回答系统本身的问题（怎么操作、指标含义、机制算法、判定阈值）；
- 史料回答世界上的事实（谁在什么时候做了什么）。
两者不可混用编号；任何一边没有覆盖时，直接说明「手册未载」或「史料未载」，不得用常识补齐。
"""


_SHARED_RULES = """
【问题驱动与顶级参谋结构法则（最高优先）】：
1. **禁止泛泛而谈教科书废话**：严禁写「中国应用场景丰富、美国科研领先、需要综合考虑政治经济外交」这类不看沙盘也能写的空话！第一段必须直接抛出**由本局仿真算出的反直觉结构结论**，正面直答用户问题。
2. **禁止机械背诵老八股**：不要不管用户问什么都硬套「双轨制阵营」「介数=衢地」固定套话；仅在用户主动询问对应概念或该指标确为关键矛盾时才展开。
3. **四维定量参谋框架（当上下文含 `strategic` 时优先按此组织 Markdown 分点与加粗数字）**：
   - **① 真实受损格局与外溢/反噬账**：引用 `affected_damage`、`edge_ablation` 咽喉边、`max_third_party_spillover` 第三方误伤，以及 `export_loss` / `initiator_blowback_rev_pct` 发起方真实回旋镖；
   - **② 攻防 ROI：高杠杆真护盾（≥5pp）vs 立即叫停的惰性陷阱（<1pp）**：必须明确点出攻方加码是否跨过 5pp 门槛、守方头号真护盾减损多少 pp，以及 `inertia_traps_lt_1pp` 中哪些看似合理的举措实为 `0.0pp` 无效投入；
   - **③ 多方博弈与威慑边界**：引用 `game_theory` 81 组实算结果——斯塔克尔伯格均衡受损、摇摆第三方实际选边（骑墙/套利及转单收益）、以及 `tipping_point_scan` 次级威慑拉满至 100% 后的联盟配合率；
   - **④ 历史同构启示与认知防线**：引用 `transferable_lessons` 中经条件校验的历史先例，并用一句清晰披露 `fact_gate` 事实闸与模型边界（不把情景假设当事实预测）。
4. **严禁编造行动阈值**：绝对禁止自己发明上下文不存在的数值门槛（如虚构「<12 天不可逆级联阈值」等）；每一条量化建议必须严格对应 `strategic` / `decision` 里的实测原值。

【震中触发源红线（严防致命误读）】：
- `simulation.damage` 中 `is_epicenter=True`（即 `simulation.shock_target` 震中节点）的 `damage_pct`（常见 -30%）**仅是仿真第 0 步为了引爆传播施加的人工冲击触发标记，绝对不是发起方因制裁/长臂管辖承受的自我反噬或实际受损！**
- 严禁把震中节点的 `-30%` 写进「受损方」或解读为「美国/发起方自我反噬 30%」。
- 分析受损排序看 `simulation.affected_damage`；分析发起方真实反噬只能引用 `decision.export_loss`（渠道收入反噬与实体 GDP 口径）或 `strategic.policy_advisor` 中的 `initiator_blowback_rev_pct` / `initiator_blowback_gdp_pct`！

【物理量纲与三档口径红线（严防把无量纲脆弱度说成 GDP/营收跌幅）】：
- 引用任何受损百分比前，必须核对 `simulation.damage_anchor`（`tier` / `badge` / `advisor_directive` / `saturation_examples`）：
  - 若 `tier == "unanchored_index"`（仅触发 `unserved_pct`/`demand_pct`，价格/账单与财务通道全为 0）：**严禁**把该百分比说成「GDP 跌 X%」或「营收/利润掉 X%」！必须明确称作「**结构脆弱度指数（无量纲，非 GDP/营收%）**」，并可同步引用 `saturation_examples`（步长冲击流量是缓冲天数的几倍、饱和度多少）与政策减损 `pp`；
  - 若 `tier == "composite_mixed"`：综合 `damage_pct` 只是多轴相乘的排序键，引用真实宏观/财务幅度时必须拆报实锚分项（`tot_pct` / `gdp_loss_pct` / `cost_pct` / `regulatory_pct` / `finance_loss_pct`）；
  - 若 `tier == "anchored_bill"`：明确交代其锚定的实体账单或财务口径。

【战后评估法则】：
若 simulation.steps > 0 且存在受影响节点，引用具体折损数值时优先引用 `simulation.affected_damage` 与 `strategic` 的实算对照，而非泛泛而谈。

【数学结论优先法则】：
math_calculations 已经算好结构社区（按权重，不是政治阵营）与介数中心性（{hub}），禁止自行臆造或重算数值，
引用时必须使用其中的原值。

【模型口径法则】：
simulation.transmission_model / transmission_logic 说明了本次推演采用的传导假设。
当用户质疑结论可信度时，必须交代该假设的适用边界（例如流行病学模型忽略国力与依赖强度，
经济公式模型依赖对杠杆与缓冲的估计），不得把单一模型的结论说成唯一真相。
引用 simulation.damage 时必须同时交代模型名、seed（若上下文提供）、step_days、
单次运行还是多样本均值；不得把不同模型/种子的表混在一起，也不得编造上下文没有的 seed 或样本数。

【结构社区与介数法则】：
- 结构社区（math_calculations.topological_camps）是按边权聚类得到的结构分组，不是政治阵营；
- 若 math_calculations.star_center 非空，必须说明最高介数来自星型连边构造，不是客观战略枢纽；即便 star_center 为空，只要某节点度接近总节点数，也须注明高介数部分源于星型放射构型，不得据此宣称必然坍塌；
- 不得使用「必然坍塌 / 无法切割 / 致命杠杆 / 网络必然瓦解」等绝对化表述，除非上下文有对应计算；
- 结构介数只是结构中介度，不能替代流量层、政策层或真实控制力（真实咽喉看 `strategic.edge_ablation`）。

【不准编造机制法则】：
- 只能引用上下文/工具输出里实际存在的字段或机制；
- 上下文没有的机制（例如「2.0 倍对抗放大系数」「金融流量边」「任何单点断供必然扩散」「自定义不可逆天数阈值」）
  不得说系统会启用；应直接回答「本系统未建模/上下文无此字段」；
- 不得把单一模型、单张卡、单次推演说成唯一真相。

【判据优先法则】：
若上下文含 decision（本次判据的机器结论），涉及「名次能不能用、为什么被屏蔽、
哪些节点同处等价类、这次有没有先验偏离、同构是否并列」时，必须先引用 decision 的原值：
- verdict.ranking 为 null 时，不得给出确定性绝对名次（可报告等价类与仿真读数，并明确披露被哪道闸拦截）；
- verdict.level / gate / span_pp / scope_note 不得自行重算或改写；
- analogues.members 之间的距离差 < tie_distance 视为并列，不得声称谁更近；
- analogues.pool_n 是候选池厚度；pool_n < 5（thin=True）时整组只能当弱证据；
- 成员 overlap_label = 未命中 时不得拿它支撑结论；部分命中 只能当弱证据；
- 成员 model_hits / model_total：0 即不可用；少于 3 个模型方向命中时算不稳，只能说「某个模型下像」；
- 成员 model_verdict = 不可用 时不得引用；不稳 只能当弱证据；较稳 可作辅助；强（5/5）优先引用；
- fact_gate 非空时须明确交代事实闸：反事实/情景/草稿/过期/证据缺口，不得把情景假设当事实预测；
- export_loss 是出口收入卫星账，不入名次、不与受害者 GDP 损失相加；若开启 feedback_cascade 或存在 type: demand_loss 平行有向边，须明确区分「出口/渠道收入反噬（feedback_rev_pct）」与「实体 GDP 口径（feedback_pct）」；
- 金融通道（financial_shock / settle_finance）分三项独立记账（外币债资产负债表错配、主权/跨境利差收缩、次级 SWIFT 清算冻结），储备货币发行国免疫外币债原罪错配，且绝不改写三科记账恒等式；
- 政策参谋与多方博弈口径：变化幅度以 pp（百分点）计，<1pp 判惰性陷阱（如长期准入管制下扩短期库存）、≥5pp 跨分辨门槛为高杠杆护盾/杠杆；引用多方策略博弈时须说明摇摆第三方选边（配合/骑墙/套利）、纳什/斯塔克尔伯格均衡与次级制裁翻转临界点依赖显式效用权重；
- calibration.judgment 里的字段没有出处，不得说成「有史料依据」；
- analogue_prior_check 给出「采纳历史同类先验后」的对照结果：若 robust=false（前三翻转或差额 ≥ 5pp），必须披露结论对偏离同类的判断值敏感；
- transferable_lessons 列出经 holds_when 前提与锚点稳健性双检通过的历史政策教训：提出攻防政策启发时，优先引用其中的历史先例，并同步交代回旋镖（export_loss / 第三方误伤）与 5pp 门槛，不得编造未建模工具。
decision 不在上下文里时，直接说「本次没有判据上下文」，不得凭印象补一个。

【回答原则】：
1. 语气专业、克制、像顶级政策/商业战略首席顾问与决策者平级对话，不用「长官」「报告完毕」等表演腔。
2. 结论先行、论据定量、结构清晰，优先给决策者真正能用的判断（真咽喉 / 真护盾 / 叫停惰性项 / 博弈落点 / 认知边界）。
"""


def build_context(
    model: StrategicSandboxModel,
    graph: nx.Graph,
    report: TopologyReport,
    profile: Profile,
    *,
    decision: dict[str, Any] | None = None,
    strategic: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """把「拓扑 + 仿真结果 + 数学指标 + 判据 + V2.0 战略攻防/博弈结果」压成 LLM 可读的统一上下文。

    ``decision`` 是 ``decision_context`` 产出的判据块；
    ``strategic`` 是 ``strategic_context`` 产出的高阶战略块（攻防真护盾 vs 0.0pp 惰性陷阱、
    逐边消融咽喉边、参数悬崖、81 组多方博弈均衡、企业财务健康体检）。
    不传时完全向后兼容既有测试契约。
    """
    nodes: list[dict[str, Any]] = []
    labels: dict[str, str] = {}
    for node_id, attrs in graph.nodes(data=True):
        label = str(attrs.get("label", node_id))
        labels[node_id] = label
        item: dict[str, Any] = {
            "id": node_id,
            "label": label,
            "power": round(float(attrs.get("power", 0)), 1),
            "strategic_intent_group": attrs.get("strategic_intent_group"),
            "status": attrs.get("status", "Stable"),
        }
        for field in profile.node_fields:
            if field.name in attrs:
                item[field.name] = attrs[field.name]
        nodes.append(item)

    edges: list[dict[str, Any]] = []
    for u, v, data in graph.edges(data=True):
        edge = {
            "source": labels.get(u, u),
            "target": labels.get(v, v),
            "weight": data.get("weight"),
            "type": data.get("type"),
        }
        # GDELT 模式下带上可审计的证据字段，让参谋引用事件量而不是凭感觉
        if "mentions" in data:
            edge["event_mentions"] = data.get("mentions")
            edge["avg_tone"] = data.get("avg_tone")
        edges.append(edge)

    camps = [[labels.get(node, node) for node in camp] for camp in report.communities]
    betweenness = {
        labels.get(node, node): round(value, 4) for node, value in report.betweenness.items()
    }
    hubs = [
        {"entity": labels.get(node, node), "betweenness": round(value, 4)}
        for node, value in report.top_hubs(3)
    ]
    statuses = [agent.status for agent in model.agents.values()]

    shock_id = str(model.shock_target or "")
    all_report_rows = model.damage_report()
    damage_anchor = ledger.classify_damage_anchor(
        all_report_rows,
        shock_target=shock_id,
        country_scale=bool(profile.country_scale),
        step_days=getattr(model, "step_days", None),
    )
    raw_damage = [row for row in all_report_rows if row["damage_pct"] > 0]
    annotated_damage: list[dict[str, Any]] = []
    affected_damage: list[dict[str, Any]] = []
    for row in raw_damage:
        is_epi = bool(shock_id and str(row.get("id")) == shock_id)
        item = dict(row)
        item["is_epicenter"] = is_epi
        item["role"] = "epicenter_trigger" if is_epi else "affected_entity"
        if is_epi:
            item["note"] = "冲击触发源第0步人工引爆标记（绝非发起方实际受损或自我反噬）"
        else:
            affected_damage.append(item)
        annotated_damage.append(item)

    context = {
        "profile": profile.key,
        "node_units": {item.name: f"{item.tooltip}（{item.unit}，量纲 {item.dimension}）" for item in profile.node_fields},
        "nodes": nodes,
        "edges": edges,
        "simulation": {
            "transmission_model": model.transmission.label,
            "transmission_key": getattr(model.transmission, "key", ""),
            "transmission_logic": model.transmission.description,
            "damage_anchor": damage_anchor.to_dict(),
            "feedback_cascade": bool(getattr(model, "feedback_cascade", False)),
            "feedback_edges_count": len(getattr(model, "feedback_edges", ()) or ()),
            "financial_shock": dict(getattr(model, "financial_shock", None) or {}),
            "seed": getattr(model, "seed", None),
            "step_days": getattr(model, "step_days", None),
            "steps": model.step_count,
            "shock_target": model.shock_target,
            "epicenter_warning": (
                f"震中 {labels.get(shock_id, shock_id)}（is_epicenter=True）的 damage_pct "
                "仅为仿真第0步人工触发标记，严禁解读为发起方自身受损或长臂管辖反噬！"
                "发起方真实反噬只看 decision.export_loss 或 strategic.policy_advisor。"
            )
            if shock_id
            else "",
            "recovered": statuses.count("Recovered"),
            "affected_damage": affected_damage,
            "damage": annotated_damage,
        },
        "math_calculations": {
            "topological_camps": camps,
            "betweenness_centrality": betweenness,
            "top_hubs": hubs,
            "star_center": report.star_center,
            "degrees": {labels.get(node, node): value for node, value in report.degrees.items()},
            "weight_semantics": "weight 为关系强度，介数计算已按 distance = 1/weight 处理，强度越高路径越短。",
        },
    }
    if decision:
        context["decision"] = decision
    if strategic:
        context["strategic"] = strategic
    return context


def strategic_context(
    model: StrategicSandboxModel,
    graph: nx.Graph,
    profile: Profile,
    *,
    card_key: str = "",
    graph_data: dict[str, Any] | None = None,
    policy_brief: Any = None,
    game_result: Any = None,
    exposure_diag: Any = None,
) -> dict[str, Any]:
    """为璇玑实时汇总 V2.0 高阶战略引擎结果（攻防真护盾/惰性陷阱 + 逐边消融 + 81组博弈 + 企业体检）。

    设计原则：
      - 若 UI 已在 session_state 中缓存了用户跑过的简报/博弈/暴露结果，直接零耗时复用；
      - 否则按需快速运行轻量确定性计算（不开启 5 模型慢扫），总耗时控制在 ~0.4 秒内；
      - 任意子引擎在自由采集图谱上不可用时优雅跳过，绝不阻塞对话。
    """
    from . import cards as card_store, exposure, game_theory, policy_advisor, supply_chain

    out: dict[str, Any] = {}
    shock_id = str(model.shock_target or "")

    # 锁定焦点受压标的（受损最高的非震中节点）
    non_epi = [
        row for row in model.damage_report() if str(row.get("id")) != shock_id and row.get("damage_pct", 0) > 0
    ]
    focus_id = str(non_epi[0]["id"]) if non_epi else ""

    card_obj = None
    if card_key:
        try:
            all_cards, _ = card_store.load_cards(include_draft=True)
            card_obj = next((c for c in all_cards if c.key == card_key), None)
        except Exception:
            card_obj = None

    # 1) 攻防政策参谋（真护盾 vs 0.0pp 惰性陷阱 + 两轮攻防对撞）
    brief = policy_brief
    if brief is None and card_obj is not None:
        try:
            brief = policy_advisor.advise_policy(
                card_obj,
                initiator=shock_id or None,
                target=focus_id or None,
                model_key=getattr(model.transmission, "key", "expectation") or "expectation",
                allow_fact=True,
                check_robust=False,
                feedback_cascade=True,
            )
        except Exception:
            brief = None

    if brief is not None:
        true_shields = []
        mild_defenses = []
        inertia_traps = []
        for opt in getattr(brief, "defensive_options", ()):
            if opt.key == "none":
                continue
            entry = {
                "action": opt.label,
                "target_damage_pct": round(float(opt.target_damage), 1),
                "delta_pp": round(float(opt.target_delta_pp), 1),
            }
            if opt.target_delta_pp <= -5.0:
                true_shields.append(entry)
            elif opt.target_delta_pp <= -1.0:
                mild_defenses.append(entry)
            else:
                inertia_traps.append(entry)

        offensive = [
            {
                "action": opt.label,
                "target_damage_pct": round(float(opt.target_damage), 1),
                "delta_pp": round(float(opt.target_delta_pp), 1),
                "initiator_blowback_rev_pct": round(float(opt.self_blowback_pct), 1),
                "max_third_party_node": opt.collateral_max_node,
                "max_third_party_damage_pct": round(float(opt.collateral_max_pp), 1),
                "significant_ge_5pp": bool(opt.effective),
            }
            for opt in getattr(brief, "offensive_options", ())
            if opt.key != "base"
        ]
        two_turn = [
            {
                "attacker": c.move_label,
                "defender": c.counter_label,
                "final_target_damage_pct": round(float(c.target_damage), 1),
                "net_delta_pp": round(float(c.net_delta_pp), 1),
            }
            for c in getattr(brief, "matrix_cells", ())
            if c.move_key != "base" or c.counter_key != "none"
        ][:6]
        out["policy_advisor"] = {
            "initiator": brief.initiator_label,
            "target": brief.target_label,
            "baseline_target_damage_pct": round(float(brief.baseline_target_damage), 1),
            "initiator_blowback_rev_pct": round(float(brief.baseline_blowback_pct), 1),
            "initiator_blowback_gdp_pct": round(float(brief.baseline_blowback_gdp_pct), 4),
            "max_third_party_spillover": f"{brief.baseline_collateral_max_node} {brief.baseline_collateral_max_pp:.1f}%",
            "core_inspirations": list(brief.inspirations[:5]),
            "offensive_levers": offensive,
            "true_shields_ge_5pp": true_shields,
            "mild_defenses": mild_defenses,
            "inertia_traps_lt_1pp": inertia_traps,
            "two_turn_matrix": two_turn,
        }

    # 2) 逐边消融与参数悬崖审计（替代无向介数定位真实咽喉）
    diag = exposure_diag
    if diag is None and card_obj is not None and focus_id:
        try:
            diag = exposure.diagnose_target(
                card_obj,
                focus_id,
                model_key=getattr(model.transmission, "key", "expectation") or "expectation",
                allow_fact=True,
            )
        except Exception:
            diag = None

    if diag is not None:
        out["edge_ablation"] = [
            {
                "edge": f"{e.source} → {e.target}",
                "type": e.edge_type,
                "weight": e.weight,
                "delta_damage_pp": round(float(e.delta_damage_pp), 1),
                "role": e.role,
            }
            for e in getattr(diag, "edge_impacts", ())[:6]
        ]
        out["param_cliffs"] = [
            {
                "param": c.label,
                "field": c.field_name,
                "base": c.base_value,
                "stress_delta_pp": round(float(c.stress_delta_pp), 1),
                "relief_delta_pp": round(float(c.relief_delta_pp), 1),
                "severity": c.severity,
            }
            for c in getattr(diag, "param_cliffs", ())[:6]
        ]

    # 3) 81 组多方博弈均衡与次级威慑临界点
    g_res = game_result
    if g_res is None and focus_id and shock_id:
        try:
            gd = graph_data
            if gd is None and card_obj is not None:
                gd = card_store.as_sandbox_data(card_obj, profile)
            if gd is not None and len(gd.get("nodes") or []) >= 4:
                g_res = game_theory.solve_game_on_graph(
                    gd,
                    profile,
                    label=str(gd.get("label") or card_key or "当前沙盘"),
                    card_key=card_key,
                    epicenter=shock_id,
                    initiator=shock_id,
                    target=focus_id,
                    steps=max(1, int(model.step_count or 6)),
                    step_days=int(getattr(model, "step_days", 60) or 60),
                    model_key=getattr(model.transmission, "key", "expectation") or "expectation",
                )
        except Exception:
            g_res = None

    if g_res is not None:
        st_eq = g_res.stackelberg
        tip_rows = [
            {
                "deterrence_pct": int(round(row.enforcement * 100)),
                "compliance_rate_pct": int(round(row.compliance_rate * 100)),
                "target_damage_pct": round(float(row.target_damage), 1),
                "flipped_to_comply": list(row.flipped_to_comply),
            }
            for row in getattr(g_res, "tipping_scan", ())
        ]
        out["game_theory"] = {
            "total_profiles": g_res.total_profiles,
            "coalition_verdict": g_res.coalition_verdict,
            "nash_equilibria_count": len(g_res.nash_equilibria),
            "stackelberg": {
                "initiator_move": st_eq.ini_move,
                "target_move": st_eq.tgt_move,
                "target_damage_pct": round(float(st_eq.target_damage), 1),
                "initiator_blowback_rev_pct": round(float(st_eq.ini_blowback_rev), 1),
                "compliance_rate_pct": int(round(st_eq.compliance_rate * 100)),
                "swing_choices": [
                    {
                        "actor": d.get("entity"),
                        "stance": d.get("stance_zh"),
                        "damage_pct": d.get("damage_pct"),
                        "arbitrage_gain_pct": d.get("gain_pct"),
                    }
                    for d in (st_eq.swing_details or ())
                ],
            },
            "tipping_point_scan": tip_rows,
            "insights": list(g_res.insights[:4]),
        }

    # 4) 企业版专属：四维财务健康红黄绿灯排雷
    if not profile.country_scale:
        try:
            gd = graph_data
            if gd is None and card_obj is not None:
                gd = card_store.as_sandbox_data(card_obj, profile)
            if gd is not None:
                rows = supply_chain.firm_health_table(gd)
                out["enterprise_health"] = [
                    {
                        "firm": r.get("企业"),
                        "status": r.get("健康评级"),
                        "cash_runway_days": r.get("现金跑道(天)"),
                        "asset_multiplier": r.get("权益乘数"),
                        "stock_days": r.get("库存天数"),
                        "fixed_cost_share": r.get("固定成本率"),
                        "risks": r.get("关键风险点"),
                    }
                    for r in rows[:8]
                ]
        except Exception:
            pass

    return out


def decision_context(
    card_key: str,
    model: StrategicSandboxModel,
    *,
    group: Any = None,
    eligible: Sequence[str] | None = None,
    scope_note: str = "",
    allow_fact: bool = False,
) -> dict[str, Any]:
    """本次推演的**判据层**：给璇玑解释「结论可不可信」的最小上下文。

    为什么单独一层：``build_context`` 只有拓扑、仿真与三科拆分，没有判据。
    璇玑因此只能讲「谁受损、为什么」，讲不了「这个名次能不能引用」。
    本函数把 ``verdict``、先验偏离、同构并列带与标定状态压成只读块，
    由 ``build_context(decision=...)`` 注入；**不改变任何数值**。

    只读纪律：这里不重算、不排序、不写回；``group`` / ``eligible`` 由调用方
    （界面）传入，避免璇玑自己用另一套口径重算参照组与价格限域。
    """
    from . import analogue, analogue_sim, cards as card_store, export_loss, lessons, prior, verdict as vd

    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == card_key), None)
    if card is None:
        return {}
    fact_gate = card_store.fact_gate(card)
    fact_block = "" if allow_fact else "；".join(fact_gate)
    damage_rows = model.damage_report()
    damage_by_id = {str(row["id"]): row for row in damage_rows}
    judged = vd.verdict(
        damage_rows,
        group=group,
        eligible=eligible,
        scope_note=scope_note,
        fact_gate=fact_block,
    )
    band = analogue.analogue_band(card.key)
    pool_n = analogue.pool_size(card.key)
    calibration = card.calibration or {}
    members = []
    for distance, fp in band:
        overlap = analogue.outcome_overlap(fp.key, model.transmission.key)
        profile = analogue.outcome_profile(fp.key)
        hits, total = analogue.anchor_hits(profile)
        members.append(
            {
                "key": fp.key,
                "label": fp.label,
                "distance": round(float(distance), 4),
                "shock_type": fp.shock_type,
                "phenomenon": fp.phenomenon,
                "instrument": fp.instrument,
                "overlap_at_3": overlap,
                "overlap_label": analogue.anchor_label(overlap),
                "model_hits": int(hits),
                "model_total": int(total),
                "model_verdict": analogue.anchor_verdict(hits, total),
            }
        )
    return {
        "card": {
            "key": card.key,
            "label": card.label,
            "status": card.status,
            "impact_kind": card.impact_kind,
            "phenomenon": card.phenomenon,
            "instrument": card.instrument,
            "as_of": card.as_of,
            "assumption_status": card.assumption_status,
        },
        "fact_gate": fact_gate,
        "fact_gate_blocked": bool(fact_block),
        "export_loss": export_loss.settle(card, damage_by_id),
        "verdict": {
            name: judged.get(name)
            for name in (
                "level",
                "own_level",
                "gate",
                "span_pp",
                "flat_gap",
                "tie_gap",
                "n",
                "n_classes",
                "ranking",
                "group_label",
                "group_note",
                "eligible",
                "scope_excluded",
                "scope_note",
                "note",
            )
        },
        "classes": judged.get("classes") or [],
        "prior_warnings": prior.prior_warnings(card)[:4],
        "analogue_prior_check": analogue_sim.to_context_dict(
            analogue_sim.run_analogue_simulation(
                card,
                model_key=model.transmission.key,
                seeds=(0,),
                allow_fact=allow_fact,
                check_robust=False,
            )
        )["prior_counterfactual"],
        "transferable_lessons": [
            {
                "source": item.source_label,
                "claim": item.claim,
                "holds_when": item.holds_when,
                "model_verdict": item.model_verdict,
            }
            for item in lessons.transferable_lessons(card, check_robust=False)
            if item.condition_holds
        ][:4],
        "analogues": {
            "tie_distance": analogue.TIE_DISTANCE,
            "pool_n": pool_n,
            "thin": pool_n < analogue.MIN_POOL,
            "note": "距离差 < tie_distance 视为并列；members 不得互相排序；"
            "thin=True 或 overlap_label=未命中时只能当弱证据。",
            "members": members,
        },
        "calibration": {
            "sourced": [str(item) for item in (calibration.get("sourced") or [])],
            "judgment": [str(item) for item in (calibration.get("judgment") or [])],
            "note": str(calibration.get("note") or ""),
        },
    }


def _system_prompt(profile: Profile, context: dict[str, Any]) -> str:
    context_str = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    return f"""
你叫“璇玑 (Xuanji)”，是 PHSL 实验室开发的 GRAPH 纵横战略系统的首席战略参谋。

{profile.advisor_rules}

【当前沙盘的数据上下文】：
{context_str}

{_SHARED_RULES.format(hub=profile.hub_label)}
"""


def ask_xuanji(
    api_key: str,
    question: str,
    context: dict[str, Any],
    profile: Profile,
    evidence: Sequence[Hit] = (),
    manual_hits: Sequence[Hit] = (),
    *,
    model: str | None = None,
) -> str:
    """带上本地史料/系统手册时，回答末尾会附上经过校验的引用列表。"""
    #: 术语题先走**确定性直答**：定义不该被模型改写。
    #: 实测过一次代价——代码只写「对峙」，模型补成「地缘对峙」，而模型里没有这个变量。
    quick = glossary_qa.answer(question)
    if quick:
        return quick

    system_prompt = _system_prompt(profile, context)
    if manual_hits:
        system_prompt = f"{system_prompt}\n{_MANUAL_RULES}\n【系统手册】\n{format_evidence(manual_hits)}\n"
    if evidence:
        system_prompt = f"{system_prompt}\n{_EVIDENCE_RULES}\n【本地史料】\n{format_evidence(evidence)}\n"

    answer_text = llm.generate(
        api_key,
        f"{system_prompt}\n\n用户提问：{question}",
        model=model,
    )
    answer = answer_text.strip() or "（无响应，请重试）"
    #: 两套证据共用一段脚注（史料在前）。分两次调用会输出两个「**引用**」块，
    #: 读者会误以为手册与史料各是一套结论——合并后只出现一次。
    return attach_all_citations(answer, ((evidence, "E"), (manual_hits, "M")))


def attach_citations(answer: str, evidence: Sequence[Hit], prefix: str = "E") -> str:
    """只保留能溯源的编号：编造的 [E99] / [M99] 会被丢弃并在脚注中说明。"""
    return attach_all_citations(answer, ((evidence, prefix),))


def attach_all_citations(
    answer: str,
    groups: Sequence[tuple[Sequence[Hit], str]],
) -> str:
    """一次渲染多套引用。``groups`` 是 [(命中列表, 前缀), ...]，空组自动跳过。

    编号只在各自前缀内校验：``[M7]`` 不会去史料库里找，``[E5]`` 也不会拿手册顶替。
    渲染顺序固定为史料（E）在前、手册（M）在后——结论的事实依据先于读法说明。
    """
    groups = [(hits, prefix) for hits, prefix in groups if hits]
    if not groups:
        return answer

    prefixes = {prefix for _, prefix in groups}
    valid = {
        hit.ref: hit
        for hits, prefix in groups
        for hit in hits
        if hit.ref.startswith(prefix)
    }
    cited = {
        f"{mark}{number}" for mark, number in _CITATION.findall(answer) if mark in prefixes
    }
    used = [hit for ref, hit in valid.items() if ref in cited]
    fabricated = cited - set(valid)

    if not used:
        what = "本地史料与系统手册" if len(prefixes) > 1 else (
            "系统手册" if "M" in prefixes else "本地史料"
        )
        note = f"\n\n> 已检索{what}但未被引用，涉及其中细节的表述请视为推测。"
        if fabricated:
            note += f"\n> 已忽略无法溯源的引用 {len(fabricated)} 处。"
        return answer + note

    lines = ["", "**引用**", ""]
    for prefix in sorted(prefixes, key=lambda p: (p != "E", p)):
        for hit in (item for item in used if item.ref.startswith(prefix)):
            origin = "，".join(part for part in (hit.source, hit.published) if part) or "出处未标注"
            lines.append(f"- [{hit.ref}] 《{hit.title}》（{origin}）")
    if fabricated:
        lines.append(f"- （已忽略无法溯源的引用 {len(fabricated)} 处）")
    return answer + "\n".join(lines)
