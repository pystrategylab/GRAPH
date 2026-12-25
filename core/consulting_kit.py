"""企业战略咨询一键交付引擎（Executive Consulting Deliverable Kit）。

定位（第 4 层模块，零循环依赖）：
    将 GRAPH 企业版的五大底层定量能力——
      ① 财务与供应链健康红黄绿灯体检（``supply_chain.firm_health_table``）
      ② 依赖边消融与参数悬崖审计（``exposure`` / 在线图谱实时消融）
      ③ 攻防杠杆 ROI 排序、惰性陷阱识别与 3×3 两轮矩阵（``policy_advisor``）
      ④ 多方商业排他博弈均衡与临界点扫描（``game_theory``）
      ⑤ 历史同构锚点与可迁移教训（``analogue_sim`` + ``lessons``）
    整合为可直接递交给**客户董事会 / CFO / 采购 VP / PE 投委会（IC）**的结构化咨询交付报告：
      - Markdown 版本（适合导入飞书/钉钉/Notion/Word 二次批注）；
      - 自包含零外链商务排版 HTML 版本（浏览器打开 ``Ctrl+P`` 即可导出董事会 PDF 交付件）。

内置 5 条高客单价 B2B 战略咨询商业赛道（``CONSULTING_TRACKS``），同时支持客户自有 ERP/BOM CSV
导入后的实时在线图谱一键出报告。
"""

from __future__ import annotations

import copy
import html
from dataclasses import dataclass
from datetime import date
from typing import Any, Sequence

from . import analogue_sim
from . import cards as card_store
from . import cases as case_mod
from . import exposure
from . import game_theory
from . import ledger
from . import policy_advisor
from . import profiles
from . import supply_chain
from .engine import StrategicSandboxModel
from .profiles import Profile
from .test_power import FLAT_GAP


@dataclass(frozen=True)
class ConsultingTrack:
    """一条可对外签约交付的 B2B 企业战略咨询标准赛道。"""

    key: str
    title: str
    buyer_persona: str
    pain_point: str
    deliverable_title: str
    default_card: str
    default_matrix: str
    default_target: str
    default_initiator: str
    typical_scope: str


CONSULTING_TRACKS: tuple[ConsultingTrack, ...] = (
    ConsultingTrack(
        key="outbound_tariff",
        title="出海建厂选址与关税 / 原产地穿透压测",
        buyer_persona="出海制造董事长 / 战略投资部 / 海外 CAPEX 投委会",
        pain_point="纠结重资产押注墨西哥 vs 东南亚组装 vs 欧洲本地化，担心 USMCA 复审与反规避把海外建厂变成沉没成本黑洞",
        deliverable_title="海外产能布局抗压与原产地穿透决策咨询报告",
        default_card="2026_outbound_mexico_vietnam_tariff",
        default_matrix="china_outbound_tariff_2026",
        default_target="MX_PLANT",
        default_initiator="US_USTR",
        typical_scope="制造出海 CAPEX 决策 / 全球供应链重构专项",
    ),
    ConsultingTrack(
        key="payment_cash_crunch",
        title="价格战与 180 天账期现金流极限压力测试",
        buyer_persona="上市公司 CFO / 资金管理部 / 董事会风控委员会",
        pain_point="行业内卷降价叠加上游现款、下游 180 天商票错配，急需量化「去杠杆 vs 扩授信 vs 砍重资产 vs 降库存」的真实救命优先级",
        deliverable_title="极端价格战与供应链账期挤兑生存防御报告",
        default_card="2026_ev_price_war_payment_squeeze",
        default_matrix="ev_battery_chain_2025",
        default_target="NIO",
        default_initiator="BYD",
        typical_scope="现金流安全垫与资产负债表防爆专项",
    ),
    ConsultingTrack(
        key="big_customer_ipo",
        title="大客户依赖砍单反噬与 IPO / 董秘持续经营压测",
        buyer_persona="专精特新拟 IPO 董秘 / 保荐投行 / 大客户占比 >50% 制造企业 CEO",
        pain_point="交易所 IPO 问询与董事会必考「单一超大客户砍单 30% 或产能外迁后企业是否触发持续经营危机」，传统文字答复缺乏定量审计底稿",
        deliverable_title="大客户集中度风险定量压力测试与韧性路线图",
        default_card="2026_big_customer_dependency_churn",
        default_matrix="apple_consumer_electronics_2025",
        default_target="LUXSHARE",
        default_initiator="AAPL",
        typical_scope="IPO 持续经营底稿 / 客户集中度治理专项",
    ),
    ConsultingTrack(
        key="supply_chokepoint_dd",
        title="硬科技供应链断链排雷与 PE / VC 投前商业尽调（CDD）",
        buyer_persona="PE / VC 投委会（IC）/ 产业并购基金 / 硬科技采购 VP",
        pain_point="财务尽调只看历史报表，无法预判标的在单一核心供应商断供或下游砍单回流下是否 90 天内资金链穿仓，也无法量化二供认证真实 ROI",
        deliverable_title="产业链结构性脆弱性独立尽调与二供 ROI 评估报告",
        default_card="2026_ai_gpu_supply_crunch",
        default_matrix="ai_datacenter_gpu_2025",
        default_target="CRWV",
        default_initiator="TSMC",
        typical_scope="投前商业与供应链尽调（CDD）/ 采购韧性专项",
    ),
    ConsultingTrack(
        key="regulatory_reshuffle",
        title="强监管 / 碳关税（CBAM）/ 准入洗牌与抄底策略",
        buyer_persona="对欧出口钢铝化工 / 数据中心 / 新能源与医药械战略发展部",
        pain_point="强制合规成本（CBAM 碳凭证 / 大负荷电价担保 / 集采）落地后，急需判断自身是「被重资产刚性洗出局」还是「借合规优势吃掉同行份额」",
        deliverable_title="强制合规与行业洗牌期竞争位势诊断报告",
        default_card="2026_datacenter_backlash",
        default_matrix="cbam_green_export_2026",
        default_target="CRWV",
        default_initiator="VA_SCC",
        typical_scope="ESG / CBAM / 行业强监管应对战略专项",
    ),
    ConsultingTrack(
        key="ai_capex_slowdown",
        title="AI 算力 CAPEX 减速与推理价格战产业链压测（光模块 / 液冷 / 算力租赁）",
        buyer_persona="光模块 / 服务器 / 液冷 / IDC 上市公司战略部 & 科技赛道 PE/VC 投委会",
        pain_point="北美云大厂资本开支哪怕只减速 20%，高集中度光模块与重资产算力租赁商是否会因杠杆与固定折旧刚性触发盈利/现金流悬崖",
        deliverable_title="AI 算力资本开支减速产业链抗压与护城河评估报告",
        default_card="2026_ai_capex_slowdown_optical_chain",
        default_matrix="ai_datacenter_gpu_2025",
        default_target="CRWV",
        default_initiator="HYPERSCALER",
        typical_scope="AI 算力硬科技投前尽调 / 产业链周期下行压测",
    ),
    ConsultingTrack(
        key="crossborder_t86",
        title="跨境电商取消 T86 小额免税与海外仓重资产切换现金流压测",
        buyer_persona="年营收 5–50 亿出海品牌/跨境大卖 CFO & 供应链 VP",
        pain_point="美国取消 800 美元免税后被迫从空运直邮轻资产切换至海运备货海外仓，急需量化关税合规费 vs 备货账期抽干现金跑道的真实死穴",
        deliverable_title="跨境电商 T86 政策切换与海外仓现金流极限压测报告",
        default_card="2026_crossborder_t86_overseas_warehouse",
        default_matrix="china_outbound_tariff_2026",
        default_target="MID_SELLER",
        default_initiator="US_CBP",
        typical_scope="跨境出海模式转型 / 现金流安全垫与海外仓节奏专项",
    ),
    ConsultingTrack(
        key="biopharma_cxo",
        title="中国医药 CXO / Biotech 出海脱钩与海外建厂减损评估",
        buyer_persona="国内 CXO 龙头 / 创新药 Biotech 董事会 & 医药一级市场基金",
        pain_point="美方生物安全法案落地倒计时下，需定量测算大药企切单周期反噬、龙沙/三星生物抢单边界与赴新加坡/欧洲建厂的真实减损 ROI",
        deliverable_title="医药 CXO 与创新药出海供应链脱钩压力测试报告",
        default_card="2026_biopharma_cxo_biosecure_decouple",
        default_matrix="apple_consumer_electronics_2025",
        default_target="WUXI_CXO",
        default_initiator="US_BIOSEC",
        typical_scope="生物医药出海合规 / 海外产能布局 ROI 与投委会压测",
    ),
)

TRACK_BY_KEY: dict[str, ConsultingTrack] = {t.key: t for t in CONSULTING_TRACKS}


@dataclass(frozen=True)
class ConsultingReport:
    """完整的企业级战略咨询可交付报告数据结构。"""

    track_key: str
    track_title: str
    client_name: str
    project_title: str
    generated_date: str
    card_key: str
    scenario_label: str
    initiator_id: str
    initiator_label: str
    target_id: str
    target_label: str
    model_key: str
    fact_gate: tuple[str, ...]
    baseline_target_damage: float
    baseline_target_fb_rev: float
    baseline_rows: tuple[dict[str, Any], ...]
    health_rows: tuple[dict[str, Any], ...]
    edge_impacts: tuple[dict[str, Any], ...]
    param_cliffs: tuple[dict[str, Any], ...]
    offensive_options: tuple[dict[str, Any], ...]
    defensive_options: tuple[dict[str, Any], ...]
    inert_traps: tuple[str, ...]
    matrix_rows: tuple[dict[str, Any], ...]
    game_summary: dict[str, Any]
    analogue_anchors: tuple[dict[str, Any], ...]
    usable_lessons: tuple[dict[str, Any], ...]
    executive_summary: tuple[str, ...]
    roadmap_30d: tuple[str, ...]
    roadmap_90d: tuple[str, ...]
    roadmap_180d: tuple[str, ...]
    stop_doing: tuple[str, ...]
    anchor_tier: str = ""
    anchor_badge: str = ""
    anchor_summary: str = ""


def _live_ablation_and_cliffs(
    graph_data: dict[str, Any],
    profile: Profile,
    *,
    epicenter: str,
    target_id: str,
    steps: int,
    step_days: int,
    model_key: str,
    base_dmg: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """对任意内存图谱（如客户上传 CSV 编译图）执行边消融、悬崖扫频与企业防御杠杆评估。"""

    def _run_dmg(g: dict[str, Any]) -> dict[str, dict[str, Any]]:
        m = StrategicSandboxModel(
            g,
            profile,
            shock_target=epicenter,
            seed=0,
            transmission_key=model_key,
            step_days=step_days,
            feedback_cascade=True,
        )
        m.run(steps)
        return {str(r["id"]): r for r in m.damage_report()}

    # 1) 边消融
    edges = list(graph_data.get("edges") or [])
    edge_impacts: list[dict[str, Any]] = []
    for idx, e in enumerate(edges):
        src, dst = str(e.get("source")), str(e.get("target"))
        if target_id not in (src, dst):
            continue
        alt = copy.deepcopy(graph_data)
        alt["edges"] = [ed for i, ed in enumerate(edges) if i != idx]
        rows = _run_dmg(alt)
        d_dmg = round(float((rows.get(target_id) or {}).get("damage_pct", 0.0)) - base_dmg, 1)
        role = "chokepoint_damage" if d_dmg <= -FLAT_GAP else ("minor" if abs(d_dmg) >= 1.0 else "inert")
        edge_impacts.append(
            {
                "source": src,
                "target": dst,
                "edge_type": str(e.get("type") or ""),
                "weight": float(e.get("weight") or 1.0),
                "delta_damage_pp": d_dmg,
                "role": role,
            }
        )
    edge_impacts.sort(key=lambda x: (x["delta_damage_pp"], -x["weight"]))

    # 2) 参数悬崖
    node_dict = next((n for n in graph_data.get("nodes") or [] if str(n.get("id")) == target_id), {})
    cliffs: list[dict[str, Any]] = []
    for field_name, label, stress_mul, relief_mul, lo, hi, is_int in exposure.STRESS_SPECS:
        if field_name == "asset_multiplier" and profile.country_scale:
            continue
        raw_v = node_dict.get(field_name)
        if raw_v in (None, ""):
            continue
        try:
            bv = float(raw_v)
        except (TypeError, ValueError):
            continue
        if bv <= 0:
            continue

        def _cl(val: float) -> float:
            c = min(max(val, lo), hi)
            return float(round(c)) if is_int else round(c, 4)

        sv, rv = _cl(bv * stress_mul), _cl(bv * relief_mul)

        def _ev(nv: float) -> float:
            if abs(nv - bv) < 1e-9:
                return base_dmg
            alt = copy.deepcopy(graph_data)
            for n in alt.get("nodes") or []:
                if str(n.get("id")) == target_id:
                    n[field_name] = int(nv) if is_int else nv
                    break
            return float((_run_dmg(alt).get(target_id) or {}).get("damage_pct", 0.0))

        sd = round(_ev(sv) - base_dmg, 1)
        rd = round(_ev(rv) - base_dmg, 1)
        pk = max(abs(sd), abs(rd))
        sev = "cliff" if pk >= FLAT_GAP else ("moderate" if pk >= 1.0 else "inert")
        cliffs.append(
            {
                "field_name": field_name,
                "label": label,
                "base_value": round(bv, 4),
                "stressed_value": sv,
                "relieved_value": rv,
                "stress_delta_pp": sd,
                "relief_delta_pp": rd,
                "severity": sev,
            }
        )
    cliffs.sort(key=lambda x: (-max(abs(x["stress_delta_pp"]), abs(x["relief_delta_pp"])), x["field_name"]))

    # 3) 企业防御护盾速测（用于无卡片模式）
    def_specs = [
        ("reduce_rigidity", "压降固定成本刚性（fixed_cost_share ×0.7）", {"rigidity_cut": 0.30}),
        ("extend_cash_runway", "增厚现金跑道（现金储备 ×1.5）", {"cash_scale": 1.50}),
        ("deleverage_balance_sheet", "资产负债表去杠杆（权益乘数 ×0.72）", {"leverage_cut": 0.28}),
        ("diversify_markets", "多元化分散客户/市场池（市场扩张 +50%）", {"diversify_boost": 0.50}),
        ("boost_self_sufficiency", "提升核心环节自研/自产率（+0.20）", {"self_suff_add": 0.20}),
        ("dual_sourcing", "引入二供分流单源依赖（单源占比 ×0.6）", {"single_source_cut": 0.40}),
        ("expand_stockpile", "扩充安全库存（stock_days ×1.5）", {"stock_scale": 1.50}),
    ]
    def_opts: list[dict[str, Any]] = [
        {
            "key": "none",
            "label": "不作对冲（维持基线）",
            "target_damage": round(base_dmg, 1),
            "target_delta_pp": 0.0,
            "effective": False,
        }
    ]
    for dk, dlabel, kw in def_specs:
        sim = policy_advisor.simulate_custom_two_turn(
            graph_data,
            profile,
            epicenter=epicenter,
            initiator=epicenter,
            target=target_id,
            steps=steps,
            step_days=step_days,
            model_key=model_key,
            feedback_cascade=True,
            **kw,
        )
        td = float(sim["after_counter"]["target_damage"])
        dd = round(td - base_dmg, 1)
        def_opts.append(
            {
                "key": dk,
                "label": dlabel,
                "target_damage": round(td, 1),
                "target_delta_pp": dd,
                "effective": abs(dd) >= FLAT_GAP,
            }
        )
    return edge_impacts, cliffs, def_opts


def _build_roadmap(
    *,
    target_label: str,
    defensive_options: Sequence[dict[str, Any]],
    param_cliffs: Sequence[dict[str, Any]],
    edge_impacts: Sequence[dict[str, Any]],
    health_row: dict[str, Any] | None,
    game_summary: dict[str, Any],
) -> tuple[list[str], list[str], list[str], list[str]]:
    """根据定量仿真结果动态生成 30/90/180 天咨询行动路线图与「立即叫停清单」。"""
    r30: list[str] = []
    r90: list[str] = []
    r180: list[str] = []
    stop_doing: list[str] = []

    top_defs = sorted(
        [o for o in defensive_options if o["key"] != "none"],
        key=lambda o: o["target_delta_pp"],
    )
    high_shields = [o for o in top_defs if o["target_delta_pp"] <= -FLAT_GAP]
    inert_opts = [o for o in top_defs if abs(o["target_delta_pp"]) < 1.0]

    # 30 天止血动作：优先现金跑道、最承重咽喉边隔离与风险底线监控
    if health_row and "高危" in str(health_row.get("健康评级", "")):
        r30.append(
            f"【财务红灯急诊】{target_label} 当前体检评级为「{health_row['健康评级']}」"
            f"（{health_row.get('关键风险点', '')}），立即成立 CFO 牵头的现金流周度战时小组。"
        )
    chokepoints = [e for e in edge_impacts if e.get("role") == "chokepoint_damage"]
    if chokepoints:
        e0 = chokepoints[0]
        r30.append(
            f"【头号致伤咽喉止血】主风险集中在 `{e0['source']} → {e0['target']}`（{e0['edge_type']}，消融贡献 {e0['delta_damage_pp']:+.1f}pp），"
            "30 天内优先谈判该通道的账期上限、信用保险/保理贴现或应急豁免条款。"
        )
    cash_shield = next((o for o in high_shields if o["key"] == "extend_cash_runway"), None)
    if cash_shield:
        r30.append(
            f"【现金跑道优先扩容】实测「{cash_shield['label']}」可单招减损 **{cash_shield['target_delta_pp']:+.1f}pp**，"
            "立即锁定银团备用授信、加速应收保理回款并冻结非核心资本开支（压降日耗 ≥15%）。"
        )
    if not r30:
        r30.append(f"【基线监测立项】围绕 {target_label} 建立月度供应链敞口与现金跑道预警看板，设定红线触发机制。")

    # 90 天结构加固：固定成本弹性化、去杠杆、多元客户/二供
    for opt in high_shields:
        k = opt["key"]
        if k == "reduce_rigidity":
            r90.append(
                f"【压降固定成本刚性（{opt['target_delta_pp']:+.1f}pp）】推进重资产产线/基础设施合资出表、"
                "外包柔性制造与固定费用可变化改造，避免产能波动触发利润率雪崩。"
            )
        elif k == "deleverage_balance_sheet":
            r90.append(
                f"【资产负债表去杠杆（{opt['target_delta_pp']:+.1f}pp）】启动战略股权融资、债转股或非核心资产处置，"
                "压降权益乘数以直接削减企业尺度的外部冲击放大倍数。"
            )
        elif k == "diversify_markets":
            r90.append(
                f"【打破单一市场/大客户集中（{opt['target_delta_pp']:+.1f}pp）】设立非美/新客户拓展专项指标，"
                "将单一受冲击市场/客户占比压降至安全线以下，直接加厚准入缓冲。"
            )
        elif k == "dual_sourcing":
            r90.append(
                f"【核心二供认证与切量（{opt['target_delta_pp']:+.1f}pp）】完成至少 1 家合格二供导入并落实 30%–40% 分流配额，"
                "成倍拉长物理库存对断链通道的有效覆盖天数。"
            )
    if not r90:
        r90.append("【合同与价格传导机制改造】在核心上下游长协中嵌入关税/原材料价格联动与账期保护条款。")

    # 180 天护城河与生态博弈布局
    self_opt = next((o for o in high_shields if o["key"] == "boost_self_sufficiency"), None)
    if self_opt:
        r180.append(
            f"【核心部件自研/本地化率跃升（{self_opt['target_delta_pp']:+.1f}pp）】按 180 天里程碑推进关键模组自制或区域本地化配套，"
            "同步满足原产地穿透合规与降本双重目标。"
        )
    verdict = str(game_summary.get("coalition_verdict") or "")
    if verdict:
        r180.append(
            f"【生态博弈卡位】多方博弈判定「{verdict}」，建议用长期采购协议、技术标准绑定或联合合资锁定关键中立第三方，"
            "避免被对手排他条款孤立。"
        )
    cliffs = [c for c in param_cliffs if c.get("severity") == "cliff"]
    if cliffs:
        top_c = cliffs[0]
        r180.append(
            f"【红线审计制度化】将头号悬崖指标「{top_c['label']}」（当前 {top_c['base_value']:g}，恶化将导致 {top_c['stress_delta_pp']:+.1f}pp 跳变）"
            "纳入季度董事会 KPI 与并购/扩产前置否决条款。"
        )

    # 立即叫停的伪战略（< 1pp 惰性陷阱）
    for opt in inert_opts:
        stop_doing.append(
            f"【暂停/延后投入】「{opt['label']}」在当前冲击通道下实测减损仅 **{opt['target_delta_pp']:+.1f}pp**（属于惰性陷阱），"
            "切忌盲目砸现金做无效防御，预算应立即挪向上述高杠杆护盾。"
        )
    if not stop_doing:
        stop_doing.append("当前备选防御杠杆均对主通道有不同程度响应，无明显 0pp 惰性白忙活项，按减损幅度降序分配预算即可。")

    return r30, r90, r180, stop_doing


def generate_consulting_report(
    *,
    track_key: str = "outbound_tariff",
    client_name: str = "目标客户董事会 / 战略投资委员会",
    project_title: str = "",
    card_key: str = "",
    graph_data: dict[str, Any] | None = None,
    profile: Profile | None = None,
    initiator: str = "",
    target: str = "",
    swing_actors: Sequence[str] | None = None,
    steps: int = 6,
    step_days: int = 60,
    model_key: str = "expectation",
    check_robust: bool = False,
) -> ConsultingReport:
    """一键运行企业版全栈推演并装配《董事会 / 投委会战略咨询诊断报告》。"""
    track = TRACK_BY_KEY.get(track_key, CONSULTING_TRACKS[0])
    prof = profile or profiles.MICRO

    resolved_card: card_store.Card | None = None
    if graph_data is None:
        use_key = card_key or track.default_card
        all_cards, _ = card_store.load_cards(include_draft=True)
        resolved_card = next((c for c in all_cards if c.key == use_key), None)
        if resolved_card is None:
            # 若指定的不是卡片，尝试按供应链矩阵名即时编译
            mat = supply_chain.load_supply_chain(use_key)
            payload, _ = supply_chain.build_card_from_supply_chain(mat)
            resolved_card = card_store._card_from_payload(payload, None, (), ())
        case = case_mod.card_to_case(resolved_card)
        g_data = case.graph
        prof = case.profile
        epi = case.epicenter
        steps = case.steps
        step_days = case.step_days
        scen_label = resolved_card.label
        c_key = resolved_card.key
    else:
        g_data = copy.deepcopy(graph_data)
        c_key = card_key or str((g_data.get("provenance") or {}).get("card") or "")
        if c_key:
            all_cards, _ = card_store.load_cards(include_draft=True)
            resolved_card = next((c for c in all_cards if c.key == c_key), None)
        nodes_tmp = g_data.get("nodes") or []
        epi = initiator or (resolved_card.epicenter if resolved_card else (str(nodes_tmp[0]["id"]) if nodes_tmp else ""))
        scen_label = str(g_data.get("label") or (resolved_card.label if resolved_card else track.title))

    nodes = g_data.get("nodes") or []
    labels = {str(n["id"]): str(n.get("label") or n["id"]) for n in nodes if n.get("id")}
    ini_id = initiator.strip().upper() if initiator else epi
    if ini_id not in labels and labels:
        ini_id = next(iter(labels))

    # 1) 全局财务健康体检 + 基线仿真
    health_rows = supply_chain.firm_health_table(g_data)
    base_model = StrategicSandboxModel(
        g_data,
        prof,
        shock_target=epi,
        seed=0,
        transmission_key=model_key,
        step_days=step_days,
        feedback_cascade=True,
    )
    base_model.run(steps)
    base_rows = base_model.damage_report()

    tgt_id = target.strip().upper() if target else ""
    if tgt_id not in labels:
        if track.default_target in labels and track.default_target != ini_id:
            tgt_id = track.default_target
        else:
            victims = [r for r in base_rows if str(r["id"]) != ini_id]
            tgt_id = str(victims[0]["id"]) if victims else ini_id

    tgt_base_row = next((r for r in base_rows if str(r["id"]) == tgt_id), {})
    base_tgt_dmg = round(float(tgt_base_row.get("damage_pct", 0.0)), 1)
    base_tgt_fb = round(float(tgt_base_row.get("feedback_rev_pct", 0.0)), 1)

    # 2) 暴露诊断 + 攻防参谋 + 同构教训（有已加载卡片走完整卡片路径，纯上传 CSV 走在线图谱路径）
    edge_impacts: list[dict[str, Any]] = []
    param_cliffs: list[dict[str, Any]] = []
    off_options: list[dict[str, Any]] = []
    def_options: list[dict[str, Any]] = []
    matrix_rows: list[dict[str, Any]] = []
    analogue_anchors: list[dict[str, Any]] = []
    usable_lessons: list[dict[str, Any]] = []
    fact_gate: tuple[str, ...] = ("情景假设：不是事实预测；名次与幅度只回答「若假设成立」",)

    if resolved_card is not None and resolved_card.path is not None:
        diag = exposure.diagnose_target(
            resolved_card,
            tgt_id,
            model_key=model_key,
            allow_fact=True,
            check_robust=check_robust,
        )
        brief = policy_advisor.advise_policy(
            resolved_card,
            initiator=ini_id,
            target=tgt_id,
            stance="both",
            model_key=model_key,
            allow_fact=True,
            check_robust=check_robust,
            feedback_cascade=True,
        )
        asim = analogue_sim.run_analogue_simulation(
            resolved_card,
            model_key=model_key,
            allow_fact=True,
            check_robust=check_robust,
        )
        fact_gate = tuple(brief.fact_gate) or fact_gate
        edge_impacts = [
            {
                "source": e.source,
                "target": e.target,
                "edge_type": e.edge_type,
                "weight": e.weight,
                "delta_damage_pp": e.delta_damage_pp,
                "role": e.role,
            }
            for e in diag.edge_impacts
        ]
        param_cliffs = [
            {
                "field_name": p.field_name,
                "label": p.label,
                "base_value": p.base_value,
                "stressed_value": p.stressed_value,
                "relieved_value": p.relieved_value,
                "stress_delta_pp": p.stress_delta_pp,
                "relief_delta_pp": p.relief_delta_pp,
                "severity": p.severity,
            }
            for p in diag.param_cliffs
        ]
        off_options = [
            {
                "key": o.key,
                "label": o.label,
                "target_damage": o.target_damage,
                "target_delta_pp": o.target_delta_pp,
                "collateral_max_node": o.collateral_max_node,
                "collateral_max_pp": o.collateral_max_pp,
                "effective": o.effective,
            }
            for o in brief.offensive_options
        ]
        def_options = [
            {
                "key": o.key,
                "label": o.label,
                "target_damage": o.target_damage,
                "target_delta_pp": o.target_delta_pp,
                "effective": o.effective,
            }
            for o in brief.defensive_options
        ]
        matrix_rows = [
            {
                "move_label": cell.move_label,
                "counter_label": cell.counter_label,
                "target_damage": cell.target_damage,
                "net_delta_pp": cell.net_delta_pp,
                "collateral_max_node": cell.collateral_max_node,
                "collateral_max_pp": cell.collateral_max_pp,
            }
            for cell in brief.matrix_cells
        ]
        analogue_anchors = [
            {
                "key": a.key,
                "label": a.label,
                "distance": round(a.distance, 3),
                "model_hits": a.model_hits,
                "model_total": a.model_total,
                "verdict": a.model_verdict,
            }
            for a in (asim.credible_anchors or asim.anchors)[:4]
        ]
        usable_lessons = [
            {
                "source_label": l.source_label,
                "claim": l.claim,
                "holds_when": l.holds_when,
            }
            for l in brief.usable_lessons[:5]
        ]
    else:
        edge_impacts, param_cliffs, def_options = _live_ablation_and_cliffs(
            g_data,
            prof,
            epicenter=epi,
            target_id=tgt_id,
            steps=steps,
            step_days=step_days,
            model_key=model_key,
            base_dmg=base_tgt_dmg,
        )

    # 3) 多方商业排他博弈求解
    g_res = game_theory.solve_game_on_graph(
        g_data,
        prof,
        label=scen_label,
        card_key=c_key,
        epicenter=epi,
        initiator=ini_id,
        target=tgt_id,
        swing_actors=swing_actors,
        max_swings=2,
        steps=steps,
        step_days=step_days,
        model_key=model_key,
        card=resolved_card,
    )
    game_summary = {
        "coalition_verdict": g_res.coalition_verdict,
        "nash_count": len(g_res.nash_equilibria),
        "total_profiles": g_res.total_profiles,
        "swing_labels": list(g_res.swing_labels),
        "stackelberg_ini": game_theory.move_short_label(g_res.stackelberg.ini_move, is_micro=not prof.country_scale),
        "stackelberg_tgt": game_theory.move_short_label(g_res.stackelberg.tgt_move, is_micro=not prof.country_scale),
        "stackelberg_target_damage": g_res.stackelberg.target_damage,
        "stackelberg_compliance": g_res.stackelberg.compliance_rate,
        "swing_details": list(g_res.stackelberg.swing_details),
        "tipping_scan": [
            {
                "enforcement": r.enforcement,
                "compliance_rate": r.compliance_rate,
                "target_damage": r.target_damage,
                "ini_utility": r.ini_utility,
                "choices": " / ".join(
                    f"{sid}:{game_theory.move_short_label(st, is_micro=not prof.country_scale)}"
                    for sid, st in r.swing_choices
                ),
            }
            for r in g_res.tipping_scan
        ],
        "insights": list(g_res.insights),
    }

    # 4) 动态提炼高管摘要与 30/90/180 天路线图
    tgt_health = next((r for r in health_rows if r["id"] == tgt_id), None)
    inert_traps = tuple(o["label"] for o in def_options if o["key"] != "none" and abs(o["target_delta_pp"]) < 1.0)
    r30, r90, r180, stop_doing = _build_roadmap(
        target_label=labels.get(tgt_id, tgt_id),
        defensive_options=def_options,
        param_cliffs=param_cliffs,
        edge_impacts=edge_impacts,
        health_row=tgt_health,
        game_summary=game_summary,
    )

    best_def = min(
        (o for o in def_options if o["key"] != "none"),
        key=lambda o: o["target_delta_pp"],
        default=None,
    )
    anchor = ledger.classify_damage_anchor(
        base_rows,
        shock_target=epi,
        country_scale=bool(prof.country_scale),
        step_days=step_days,
    )
    dmg_phrase = (
        f"基线结构脆弱度指数 **{base_tgt_dmg:.1f}%**（无量纲，非营收/利润跌幅）"
        if anchor.tier == "unanchored_index"
        else f"基线综合受损 **{base_tgt_dmg:.1f}%**（{anchor.short_badge}）"
    )
    high_risk_names = [r["企业"] for r in health_rows if "高危" in str(r["健康评级"])]
    exec_sum: list[str] = [
        f"【焦点风险敞口】在「{scen_label}」压力情景下，焦点企业 **{labels.get(tgt_id, tgt_id)}** {dmg_phrase}"
        + (f"（叠加反向大客户营收回流 -{base_tgt_fb:.1f}%）" if base_tgt_fb > 0 else "")
        + f"；全链共识别 **{len(high_risk_names)} 家高危预警企业**（{'、'.join(high_risk_names[:3]) or '无'}）。"
    ]
    if best_def and best_def["target_delta_pp"] <= -FLAT_GAP:
        exec_sum.append(
            f"【头号高杠杆护盾】单招减损最强的战略举措为「{best_def['label']}」（可压低受损 **{best_def['target_delta_pp']:+.1f}pp**）；"
            + (
                f"同时排查出 {len(inert_traps)} 项 <1pp 惰性伪战略（如 {inert_traps[0]}），应立即叫停避免浪费现金。"
                if inert_traps
                else "其余备选举措请按减损幅度分阶段投入。"
            )
        )
    exec_sum.append(
        f"【生态博弈底牌】多方排他博弈（{g_res.total_profiles} 组实算）显示：{g_res.coalition_verdict}；"
        f"斯塔克尔伯格均衡下焦点企业通过「{game_summary['stackelberg_tgt']}」可将最终受损压降至 **{g_res.stackelberg.target_damage:.1f}%**。"
    )

    return ConsultingReport(
        track_key=track.key,
        track_title=track.title,
        client_name=client_name.strip() or "目标客户董事会",
        project_title=project_title.strip() or f"{track.deliverable_title}｜{labels.get(tgt_id, tgt_id)}",
        generated_date=date.today().isoformat(),
        card_key=c_key,
        scenario_label=scen_label,
        initiator_id=ini_id,
        initiator_label=labels.get(ini_id, ini_id),
        target_id=tgt_id,
        target_label=labels.get(tgt_id, tgt_id),
        model_key=model_key,
        fact_gate=fact_gate,
        baseline_target_damage=base_tgt_dmg,
        baseline_target_fb_rev=base_tgt_fb,
        baseline_rows=tuple(base_rows),
        health_rows=tuple(health_rows),
        edge_impacts=tuple(edge_impacts),
        param_cliffs=tuple(param_cliffs),
        offensive_options=tuple(off_options),
        defensive_options=tuple(def_options),
        inert_traps=inert_traps,
        matrix_rows=tuple(matrix_rows),
        game_summary=game_summary,
        analogue_anchors=tuple(analogue_anchors),
        usable_lessons=tuple(usable_lessons),
        executive_summary=tuple(exec_sum),
        roadmap_30d=tuple(r30),
        roadmap_90d=tuple(r90),
        roadmap_180d=tuple(r180),
        stop_doing=tuple(stop_doing),
        anchor_tier=anchor.tier,
        anchor_badge=anchor.badge,
        anchor_summary=anchor.human_summary,
    )


def format_markdown(rep: ConsultingReport) -> str:
    """渲染董事会 / 投委会级企业战略咨询 Markdown 交付报告。"""
    dmg_col = "脆弱度指数%" if rep.anchor_tier == "unanchored_index" else "基线受损%"
    anchor_md = (
        [f"> **物理量纲口径（{rep.anchor_badge}）**：{rep.anchor_summary}", ""]
        if rep.anchor_badge
        else []
    )
    lines = [
        f"# {rep.project_title}",
        "",
        f"- **委托方**：{rep.client_name}",
        f"- **咨询赛道**：{rep.track_title}",
        f"- **推演情景**：{rep.scenario_label}（施压源：`{rep.initiator_id}` · 焦点标的：`{rep.target_id}` · 模型：`{rep.model_key}`）",
        f"- **报告日期**：{rep.generated_date} · **工具底座**：GRAPH 纵横企业版确定性网络推演引擎",
        "",
        "> **方法论与事实闸披露**：" + "；".join(rep.fact_gate),
        "",
        *anchor_md,
        "## 执行摘要（Executive Summary）",
        "",
    ]
    for item in rep.executive_summary:
        lines.append(f"- {item}")

    lines += [
        "",
        "## 一、产业链财务健康排雷与基线受损格局",
        "",
        f"| 企业节点 | 健康评级 | 现金跑道(天) | 权益乘数 | 库存天数 | 固定成本率 | {dmg_col} | 反向回流% | 关键风险点 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    dmg_map = {str(r["id"]): r for r in rep.baseline_rows}
    for h in rep.health_rows:
        dr = dmg_map.get(h["id"]) or {}
        lines.append(
            f"| {h['企业']} | {h['健康评级']} | {h['现金跑道(天)']} | {h['权益乘数(倍)']}× | "
            f"{h['库存天数']} | {h['固定成本率']} | {float(dr.get('damage_pct', 0.0)):.1f}% | "
            f"{float(dr.get('feedback_rev_pct', 0.0)):.1f}% | {h['关键风险点']} |"
        )

    lines += [
        "",
        f"## 二、{rep.target_label} 致伤咽喉消融与参数悬崖审计",
        "",
        "### 2.1 关键依赖边消融（切断单边对目标受损的实测影响）",
        "",
        "| 关系边 | 类型 | 权重 | 断边后受损变化 | 诊断性质 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for e in rep.edge_impacts[:6]:
        role_zh = {"chokepoint_damage": "🔴 致伤咽喉边", "minor": "🟡 次要传导边", "inert": "⚪ 惰性边"}.get(
            e["role"], e["role"]
        )
        lines.append(
            f"| `{e['source']} → {e['target']}` | `{e['edge_type']}` | {e['weight']:g} | "
            f"**{e['delta_damage_pp']:+.1f}pp** | {role_zh} |"
        )

    lines += [
        "",
        "### 2.2 保护与脆弱参数 ±50% 悬崖扫频",
        "",
        "| 参数项 | 基线值 | 恶化端变化 | 改善端变化 | 评级 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for p in rep.param_cliffs[:8]:
        sev_zh = {"cliff": "🔴 悬崖软肋(≥5pp)", "moderate": "🟡 中等敏感", "inert": "⚪ 惰性(<1pp)"}.get(
            p["severity"], p["severity"]
        )
        lines.append(
            f"| {p['label']} (`{p['field_name']}`) | {p['base_value']:g} | "
            f"{p['stress_delta_pp']:+.1f}pp | **{p['relief_delta_pp']:+.1f}pp** | {sev_zh} |"
        )

    lines += [
        "",
        "## 三、防御战略 ROI 优先级（真护盾 vs 惰性陷阱）",
        "",
        "| 防御战略举措 | 实施后受损% | 相对基线变化 | 咨询判读 |",
        "| --- | ---: | ---: | --- |",
    ]
    for o in sorted(rep.defensive_options, key=lambda x: x["target_delta_pp"]):
        tag = (
            "✅ 高杠杆护盾(≥5pp)"
            if o["effective"]
            else ("基线对照" if o["key"] == "none" else ("⚪ 惰性陷阱(<1pp)" if abs(o["target_delta_pp"]) < 1.0 else "🟡 温和辅助"))
        )
        lines.append(f"| {o['label']} | {o['target_damage']:.1f}% | **{o['target_delta_pp']:+.1f}pp** | {tag} |")

    if rep.matrix_rows:
        lines += [
            "",
            "### 3.1 两轮动态攻防矩阵（对手加码 × 己方底牌对冲）",
            "",
            "| 第一拍：施压方动作 | 第二拍：己方应对 | 最终受损% | 相对基线净变 | 第三方最高误伤 |",
            "| --- | --- | ---: | ---: | --- |",
        ]
        for c in rep.matrix_rows:
            lines.append(
                f"| {c['move_label']} | {c['counter_label']} | {c['target_damage']:.1f}% | "
                f"**{c['net_delta_pp']:+.1f}pp** | {c['collateral_max_node']} ({c['collateral_max_pp']:.1f}%) |"
            )

    gs = rep.game_summary
    lines += [
        "",
        "## 四、多方商业排他博弈与生态稳固度",
        "",
        f"- **生态判读**：{gs['coalition_verdict']}",
        f"- **斯塔克尔伯格均衡**：发起方「{gs['stackelberg_ini']}」× 焦点企业「{gs['stackelberg_tgt']}」→ 最终受损 **{gs['stackelberg_target_damage']:.1f}%**（纯策略纳什均衡 {gs['nash_count']} 个，共穷举 {gs['total_profiles']} 组策略）",
        "",
    ]
    if gs.get("swing_details"):
        lines += [
            "| 关键第三方摇摆企业 | 均衡策略 | 总受损% | 抢单/转单收益% | 净效用 |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
        for sd in gs["swing_details"]:
            lines.append(
                f"| {sd['entity']} (`{sd['id']}`) | **{sd['stance_zh']}** | {sd['damage_pct']:.1f}% | "
                f"+{sd['gain_pct']:.1f}% | {sd['utility']:+.1f} |"
            )

    if rep.analogue_anchors or rep.usable_lessons:
        lines += ["", "## 五、历史同构锚点与可迁移管理教训", ""]
        for a in rep.analogue_anchors:
            v_txt = a.get("verdict") or "已检"
            if v_txt == "未检":
                v_txt = "快速模式（未跑 5 模型复核）"
            lines.append(
                f"- 历史锚点：《{a['label']}》（机制距离 `{a['distance']:.3f}` · 稳健度 {v_txt}）"
            )
        for l in rep.usable_lessons:
            lines.append(f"- 可迁移教训（《{l['source_label']}》）：{l['claim']}（适用前提：`{l['holds_when']}`）")

    lines += [
        "",
        "## 六、30 / 90 / 180 天董事会落地路线图与止损清单",
        "",
        "### 1. 0–30 天｜战时止血与底线锁定",
    ]
    for item in rep.roadmap_30d:
        lines.append(f"- {item}")
    lines += ["", "### 2. 30–90 天｜高杠杆护盾落地与结构加固"]
    for item in rep.roadmap_90d:
        lines.append(f"- {item}")
    lines += ["", "### 3. 90–180 天｜护城河重塑与生态博弈卡位"]
    for item in rep.roadmap_180d:
        lines.append(f"- {item}")
    lines += ["", "### 4. 立即叫停清单（防现金空转的惰性伪战略）"]
    for item in rep.stop_doing:
        lines.append(f"- {item}")

    return "\n".join(lines).rstrip() + "\n"


def format_html(rep: ConsultingReport) -> str:
    """渲染零外链、可直接浏览器 Ctrl+P 导出为商务 PDF 的独立 HTML 董事会咨询报告。"""
    esc = html.escape
    dmg_map = {str(r["id"]): r for r in rep.baseline_rows}
    high_cnt = sum(1 for h in rep.health_rows if "高危" in str(h["健康评级"]))
    best_def = min(
        (o for o in rep.defensive_options if o["key"] != "none"),
        key=lambda o: o["target_delta_pp"],
        default=None,
    )
    best_delta = f"{best_def['target_delta_pp']:+.1f}pp" if best_def else "0.0pp"

    health_trs = []
    for h in rep.health_rows:
        dr = dmg_map.get(h["id"]) or {}
        grade = str(h["健康评级"])
        cls = "badge-red" if "高危" in grade else ("badge-amber" if "承压" in grade else "badge-green")
        health_trs.append(
            f"<tr><td><strong>{esc(h['企业'])}</strong></td>"
            f"<td><span class='badge {cls}'>{esc(grade)}</span></td>"
            f"<td class='num'>{esc(str(h['现金跑道(天)']))}</td>"
            f"<td class='num'>{esc(str(h['权益乘数(倍)']))}×</td>"
            f"<td class='num'>{esc(str(h['固定成本率']))}</td>"
            f"<td class='num'><strong>{float(dr.get('damage_pct', 0.0)):.1f}%</strong></td>"
            f"<td class='num'>{float(dr.get('feedback_rev_pct', 0.0)):.1f}%</td>"
            f"<td>{esc(str(h['关键风险点']))}</td></tr>"
        )

    def_trs = []
    for o in sorted(rep.defensive_options, key=lambda x: x["target_delta_pp"]):
        if o["effective"]:
            b_html = "<span class='badge badge-green'>高杠杆护盾</span>"
        elif o["key"] == "none":
            b_html = "<span class='badge badge-gray'>基线对照</span>"
        elif abs(o["target_delta_pp"]) < 1.0:
            b_html = "<span class='badge badge-red'>惰性陷阱</span>"
        else:
            b_html = "<span class='badge badge-amber'>温和辅助</span>"
        def_trs.append(
            f"<tr><td>{esc(o['label'])}</td>"
            f"<td class='num'>{o['target_damage']:.1f}%</td>"
            f"<td class='num'><strong>{o['target_delta_pp']:+.1f}pp</strong></td>"
            f"<td>{b_html}</td></tr>"
        )

    edge_trs = []
    for e in rep.edge_impacts[:6]:
        edge_trs.append(
            f"<tr><td><code>{esc(e['source'])} → {esc(e['target'])}</code></td>"
            f"<td>{esc(e['edge_type'])}</td>"
            f"<td class='num'>{e['weight']:g}</td>"
            f"<td class='num'><strong>{e['delta_damage_pp']:+.1f}pp</strong></td></tr>"
        )

    matrix_html = ""
    if rep.matrix_rows:
        m_trs = "".join(
            f"<tr><td>{esc(c['move_label'])}</td><td>{esc(c['counter_label'])}</td>"
            f"<td class='num'>{c['target_damage']:.1f}%</td>"
            f"<td class='num'><strong>{c['net_delta_pp']:+.1f}pp</strong></td>"
            f"<td>{esc(c['collateral_max_node'])} ({c['collateral_max_pp']:.1f}%)</td></tr>"
            for c in rep.matrix_rows
        )
        matrix_html = (
            "<h3>两轮动态攻防矩阵（对手加码 × 己方底牌对冲）</h3>"
            "<table><thead><tr><th>施压方动作</th><th>己方对冲</th><th class='num'>最终受损</th>"
            "<th class='num'>相对基线</th><th>第三方最高误伤</th></tr></thead>"
            f"<tbody>{m_trs}</tbody></table>"
        )

    gs = rep.game_summary
    swing_trs = "".join(
        f"<tr><td>{esc(sd['entity'])} (<code>{esc(sd['id'])}</code>)</td>"
        f"<td><strong>{esc(sd['stance_zh'])}</strong></td>"
        f"<td class='num'>{sd['damage_pct']:.1f}%</td>"
        f"<td class='num'>+{sd['gain_pct']:.1f}%</td>"
        f"<td class='num'>{sd['utility']:+.1f}</td></tr>"
        for sd in (gs.get("swing_details") or [])
    )

    def _ul(items: Sequence[str]) -> str:
        return "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>"

    anchor_html = (
        f"<div class='anchor'><strong>物理量纲口径｜{esc(rep.anchor_badge)}：</strong>{esc(rep.anchor_summary)}</div>"
        if rep.anchor_badge
        else ""
    )
    kpi_base_lbl = "焦点标的基线脆弱度指数" if rep.anchor_tier == "unanchored_index" else "焦点标的基线受损"
    kpi_eq_lbl = "均衡后最优可控脆弱度" if rep.anchor_tier == "unanchored_index" else "均衡后最优可控受损"
    th_base_lbl = "基线脆弱度" if rep.anchor_tier == "unanchored_index" else "基线受损"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{esc(rep.project_title)}</title>
<style>
  :root {{ --navy:#0f2342; --accent:#1d5bd6; --bg:#f6f8fb; --card:#ffffff; --ink:#1f2937; --muted:#6b7280; --line:#e5e7eb; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:"Microsoft YaHei","PingFang SC",-apple-system,BlinkMacSystemFont,sans-serif; background:var(--bg); color:var(--ink); line-height:1.65; }}
  .wrap {{ max-width:980px; margin:24px auto; background:var(--card); box-shadow:0 8px 30px rgba(15,35,66,.08); border-radius:10px; overflow:hidden; }}
  .cover {{ background:linear-gradient(135deg,#0f2342,#1e3a6d); color:#fff; padding:34px 40px; }}
  .cover .eyebrow {{ font-size:12px; letter-spacing:1.4px; text-transform:uppercase; opacity:.82; }}
  .cover h1 {{ margin:10px 0 12px; font-size:26px; line-height:1.35; }}
  .cover .meta {{ font-size:13px; opacity:.9; display:flex; flex-wrap:wrap; gap:18px; }}
  .body {{ padding:28px 40px 40px; }}
  .gate {{ background:#fffbeb; border-left:4px solid #d97706; padding:10px 14px; font-size:13px; color:#92400e; margin-bottom:12px; border-radius:4px; }}
  .anchor {{ background:#eff6ff; border-left:4px solid #1d5bd6; padding:10px 14px; font-size:13px; color:#1e3a8a; margin-bottom:22px; border-radius:4px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:14px; margin:18px 0 26px; }}
  .kpi {{ background:#f8fafc; border:1px solid var(--line); border-radius:8px; padding:14px 16px; }}
  .kpi .k {{ font-size:12px; color:var(--muted); }}
  .kpi .v {{ font-size:22px; font-weight:700; color:var(--navy); margin-top:4px; }}
  h2 {{ font-size:18px; color:var(--navy); border-bottom:2px solid var(--navy); padding-bottom:6px; margin:28px 0 14px; page-break-after:avoid; }}
  h3 {{ font-size:15px; color:#1e3a6d; margin:18px 0 10px; page-break-after:avoid; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; margin:10px 0 18px; }}
  th, td {{ border:1px solid var(--line); padding:8px 10px; text-align:left; vertical-align:top; }}
  th {{ background:#f1f5f9; color:var(--navy); font-weight:600; }}
  td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:99px; font-size:12px; font-weight:600; }}
  .badge-red {{ background:#fee2e2; color:#991b1b; }}
  .badge-amber {{ background:#fef3c7; color:#92400e; }}
  .badge-green {{ background:#dcfce7; color:#166534; }}
  .badge-gray {{ background:#e5e7eb; color:#374151; }}
  .roadmap {{ display:grid; grid-template-columns:repeat(2,1fr); gap:16px; }}
  .phase {{ border:1px solid var(--line); border-radius:8px; padding:14px 16px; background:#fbfdff; }}
  .phase.stop {{ background:#fef2f2; border-color:#fecaca; }}
  .phase h4 {{ margin:0 0 8px; font-size:14px; color:var(--navy); }}
  .phase ul {{ margin:0; padding-left:18px; font-size:13px; }}
  .footer {{ border-top:1px solid var(--line); margin-top:28px; padding-top:14px; font-size:12px; color:var(--muted); display:flex; justify-content:space-between; }}
  @media print {{ body {{ background:#fff; }} .wrap {{ margin:0; box-shadow:none; border-radius:0; }} }}
</style>
</head>
<body>
<div class="wrap">
  <div class="cover">
    <div class="eyebrow">GRAPH 纵横 · 企业战略咨询定量交付报告</div>
    <h1>{esc(rep.project_title)}</h1>
    <div class="meta">
      <span>委托方：{esc(rep.client_name)}</span>
      <span>咨询赛道：{esc(rep.track_title)}</span>
      <span>焦点标的：{esc(rep.target_label)} ({esc(rep.target_id)})</span>
      <span>报告日期：{esc(rep.generated_date)}</span>
    </div>
  </div>
  <div class="body">
    <div class="gate"><strong>方法论与事实闸声明：</strong>{esc("；".join(rep.fact_gate))}</div>
    {anchor_html}
    <div class="kpis">
      <div class="kpi"><div class="k">{esc(kpi_base_lbl)}</div><div class="v">{rep.baseline_target_damage:.1f}%</div></div>
      <div class="kpi"><div class="k">头号高杠杆护盾减损</div><div class="v">{esc(best_delta)}</div></div>
      <div class="kpi"><div class="k">{esc(kpi_eq_lbl)}</div><div class="v">{gs['stackelberg_target_damage']:.1f}%</div></div>
      <div class="kpi"><div class="k">全链高危预警企业</div><div class="v">{high_cnt} / {len(rep.health_rows)} 家</div></div>
    </div>

    <h2>执行摘要（Executive Summary）</h2>
    {_ul(rep.executive_summary)}

    <h2>一、产业链财务健康排雷与基线受损格局</h2>
    <table>
      <thead><tr><th>企业节点</th><th>健康评级</th><th class="num">现金跑道(天)</th><th class="num">权益乘数</th><th class="num">固定成本率</th><th class="num">{esc(th_base_lbl)}</th><th class="num">反向回流</th><th>关键风险点</th></tr></thead>
      <tbody>{"".join(health_trs)}</tbody>
    </table>

    <h2>二、焦点企业致伤咽喉消融</h2>
    <table>
      <thead><tr><th>关键依赖边</th><th>通道类型</th><th class="num">权重</th><th class="num">断边后受损变化</th></tr></thead>
      <tbody>{"".join(edge_trs)}</tbody>
    </table>

    <h2>三、防御战略 ROI 优先级（真护盾 vs 惰性陷阱）</h2>
    <table>
      <thead><tr><th>战略举措</th><th class="num">实施后受损</th><th class="num">相对基线变化</th><th>咨询判读</th></tr></thead>
      <tbody>{"".join(def_trs)}</tbody>
    </table>
    {matrix_html}

    <h2>四、多方商业排他博弈与生态稳固度</h2>
    <p><strong>生态判读：</strong>{esc(gs['coalition_verdict'])}（共穷举 {gs['total_profiles']} 组策略，纯策略纳什均衡 {gs['nash_count']} 个）。</p>
    <table>
      <thead><tr><th>摇摆第三方企业</th><th>均衡选边</th><th class="num">总受损</th><th class="num">抢单/转单收益</th><th class="num">净效用</th></tr></thead>
      <tbody>{swing_trs}</tbody>
    </table>

    <h2>五、30 / 90 / 180 天董事会行动路线图与止损清单</h2>
    <div class="roadmap">
      <div class="phase"><h4>0–30 天｜战时止血与现金底线</h4>{_ul(rep.roadmap_30d)}</div>
      <div class="phase"><h4>30–90 天｜高杠杆护盾落地</h4>{_ul(rep.roadmap_90d)}</div>
      <div class="phase"><h4>90–180 天｜护城河与生态博弈</h4>{_ul(rep.roadmap_180d)}</div>
      <div class="phase stop"><h4>立即叫停清单（防白忙活惰性陷阱）</h4>{_ul(rep.stop_doing)}</div>
    </div>

    <div class="footer">
      <span>Generated by GRAPH Enterprise Edition · Deterministic Network Simulation</span>
      <span>浏览器按 Ctrl+P 即可无损导出董事会 PDF 交付件</span>
    </div>
  </div>
</div>
</body>
</html>
"""
