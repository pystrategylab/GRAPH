"""对象脆弱性与防御性暴露分析引擎（Entity Exposure & Resilience Stress Testing）。

设计目标（延续 ``docs/us_exposure_checklist.md`` 的防御性压力测试口径）：
    给定任意主体（国家 / 经济体 / 企业），系统不再只能「按事件排名次」，
    而是能**围绕单一对象**做两层机器可复核的脆弱性剖析：

    1. **跨全库暴露雷达（``profile_actor``）**
       扫描全库 51 张历史史料卡 + 全部情景卡中该主体（及其子主体如 ``USA_FARM``）
       出现过的记录，按「历史实证 / 情景压力测试」严格分离，分通道/现象统计
       受害率、角色分布（不把规则制定方/震中当受害者）、四道闸门状态与出口卫星账。

    2. **单卡深度弱点解剖（``diagnose_target``）**
       对某张卡片上的特定主体，执行四项确定性检验：
         ① 通道与记账归因（贸易条件 / 成本刚性 / 监管成本 / 买不到 / 出口卫星账）；
         ② 关键依赖边消融（逐条切断邻边重跑，实测哪条边贡献最大伤害或提供最大缓冲，
            不拿无向星型介数冒充咽喉）；
         ③ 参数悬崖与缓释杠杆扫描（对目标的缓冲/集中度/刚性字段做 ±50% 双向压力测试，
            按 ``FLAT_GAP = 5pp`` 区分真正的「悬崖弱点」与「惰性假弱点」）；
         ④ 角色匹配的历史同构锚点（同时检验锚点 5 模型稳健性与 ``actor_role`` 一致性，
            防止拿「美方管制他国」的案例去证明「美国自身受损」）。

伦理与认知边界：
    本模块只做**防御性暴露与韧性评估**（回答「哪条通道痛、哪个依赖最承重、补哪项缓冲最有效、
    历史依据够不够」），不输出进攻目标排序、打击工具选择或规避管制建议。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Sequence

from . import analogue
from . import cards as card_store
from . import cases as case_mod
from . import export_loss
from . import metrics
from . import prior
from . import transmission as tx
from . import verdict as vd
from .engine import StrategicSandboxModel
from .test_power import FLAT_GAP

#: 可做双向压力/韧性扫频的目标参数配置：
#:   (字段名, 中文标签, 恶化方向倍乘, 改善方向倍乘, 下限, 上限, 是否整数)
STRESS_SPECS: tuple[tuple[str, str, float, float, float, float, bool], ...] = (
    ("stock_days", "实物库存天数", 0.5, 1.5, 1.0, 365.0, True),
    ("buffer_days", "缓冲天数", 0.5, 1.5, 1.0, 365.0, True),
    ("cash_usd_bn", "企业现金及等价物储备", 0.5, 1.5, 0.05, 500.0, False),
    ("daily_opex_usd_bn", "日均运营支出（烧钱率）", 1.4, 0.7, 0.001, 20.0, False),
    ("asset_multiplier", "财务杠杆（权益乘数）", 1.4, 0.7, 1.0, 6.0, False),
    ("transit_import_share", "单一主供/通道集中度", 1.4, 0.6, 0.05, 1.0, False),
    ("export_markets", "主要出口/客户市场数", 0.5, 1.5, 2.0, 50.0, True),
    ("export_to_shock_share", "对受冲击市场/大客户占比", 1.5, 0.5, 0.01, 0.95, False),
    ("self_sufficiency", "国内/企业自研自给率", 0.5, 1.5, 0.0, 0.98, False),
    ("fixed_cost_share", "固定成本刚性占比", 1.3, 0.7, 0.0, 0.92, False),
    ("commodity_import_share", "大宗商品进口占 GDP 比", 1.5, 0.5, 0.0, 0.50, False),
    ("commodity_import_usd_bn", "大宗商品年度进口账单", 1.5, 0.5, 0.0, 5000.0, False),
    ("reserves_usd_bn", "外汇储备规模", 0.5, 1.5, 1.0, 10000.0, False),
    ("approved_capacity_share", "已批合规产能占比", 0.5, 1.5, 0.01, 0.99, False),
    ("regulatory_burden", "监管强制成本占比", 1.5, 0.5, 0.0, 0.60, False),
    ("geographic_risk", "地理邻近风险", 1.5, 0.5, 0.0, 0.98, False),
)

_ROLE_ZH = {
    "epicenter": "震中/规则制定方",
    "victim": "受害方",
    "beneficiary": "受益方",
    "third_party": "第三方/未进前三",
}


@dataclass(frozen=True)
class CardExposureEntry:
    """目标主体在单张卡片上的暴露摘要（跨全库雷达的一行）。"""

    card_key: str
    card_label: str
    is_historical: bool
    status: str
    assumption_status: str
    as_of: str
    impact_kind: str
    phenomenon: str
    instrument: str
    matched_actors: tuple[str, ...]
    role: str
    damage_pct: float
    tot_pct: float
    gain_total_pct: float
    household_pct: float | None
    verdict_level: str
    verdict_gate: str
    rank_in_card: int | None
    n_victims: int
    export_loss_rows: tuple[dict[str, Any], ...]
    credible_role_anchors: int
    total_band_anchors: int
    star_center: str


@dataclass(frozen=True)
class ActorExposureProfile:
    """目标主体跨全库的防御性暴露画像。"""

    actor_id: str
    model_key: str
    historical_entries: tuple[CardExposureEntry, ...]
    scenario_entries: tuple[CardExposureEntry, ...]
    channel_summary: tuple[dict[str, Any], ...]
    coverage_gaps: tuple[str, ...]
    weakest_channels: tuple[str, ...]


@dataclass(frozen=True)
class EdgeImpact:
    """切断单条关系边后对目标主体的实测影响（咽喉依赖消融）。"""

    source: str
    target: str
    edge_type: str
    weight: float
    polarity: int
    semantics: str
    delta_damage_pp: float  # 断边后伤害变化（负值 = 断边减轻伤害，即致伤咽喉边）
    delta_gain_pp: float  # 断边后收益变化（负值 = 断边失去缓冲/转单收益）
    role: str  # "chokepoint_damage" | "lifeline_relief" | "minor" | "inert"


@dataclass(frozen=True)
class ParamCliff:
    """单个保护/刚性参数的双向压力测试结果。"""

    field_name: str
    label: str
    base_value: float
    stressed_value: float
    relieved_value: float
    stress_delta_pp: float  # 恶化后的伤害增量（正值 = 伤害上升）
    relief_delta_pp: float  # 改善后的伤害变化（负值 = 伤害下降）
    severity: str  # "cliff" (>=5pp) | "moderate" (1-5pp) | "inert" (<1pp)


@dataclass(frozen=True)
class RoleAnchorCheck:
    """单卡同构并列带中，针对目标主体做过角色对齐检验的历史锚点。"""

    key: str
    label: str
    distance: float
    overlap_at_3: float | None
    model_hits: int | None
    model_total: int | None
    model_verdict: str
    actor_role_in_anchor: str
    role_matches: bool
    usable_for_actor: bool


@dataclass(frozen=True)
class TargetDiagnosis:
    """单卡 × 单对象的深度脆弱性与韧性解剖报告。"""

    card_key: str
    card_label: str
    actor_id: str
    actor_label: str
    actor_role: str
    model_key: str
    model_label: str
    fact_gate: tuple[str, ...]
    allow_fact: bool
    star_center: str
    verdict: dict[str, Any]
    rank_in_card: int | None
    damage_pct: float
    tot_pct: float
    cost_pct: float
    regulatory_pct: float
    unserved_pct: float
    demand_pct: float
    direct_pct: float
    household_pct: float | None
    gain_total_pct: float
    saturated: bool
    export_losses: tuple[dict[str, Any], ...]
    edge_impacts: tuple[EdgeImpact, ...]
    param_cliffs: tuple[ParamCliff, ...]
    role_anchors: tuple[RoleAnchorCheck, ...]
    key_findings: tuple[str, ...]
    blind_spots: tuple[str, ...]


def _resolve_card(card_or_key: card_store.Card | str) -> card_store.Card:
    if isinstance(card_or_key, card_store.Card):
        return card_or_key
    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == str(card_or_key)), None)
    if card is None:
        raise KeyError(f"找不到卡片：{card_or_key}")
    return card


def _matching_actor_ids(card: card_store.Card, actor_id: str) -> list[str]:
    """匹配卡片中的精确主体及其子主体（如 USA 匹配 USA / USA_FARM / USA_EXPORT）。"""
    needle = str(actor_id).strip().upper()
    if not needle:
        return []
    prefix = f"{needle}_"
    exact: list[str] = []
    subs: list[str] = []
    for actor in card.actors:
        aid = str(actor.id).upper()
        if aid == needle:
            exact.append(actor.id)
        elif aid.startswith(prefix):
            subs.append(actor.id)
    return exact + subs


def _run_model(
    case: case_mod.Case,
    graph: dict[str, Any],
    model_key: str,
    seeds: Sequence[int] = (0,),
) -> tuple[list[dict[str, Any]], str]:
    proto = tx.build(model_key)
    seed_seq = tuple(seeds) or (0,)
    run_seeds = seed_seq[:1] if getattr(proto, "deterministic", False) else seed_seq

    acc: dict[str, dict[str, list[float]]] = {}
    meta: dict[str, dict[str, Any]] = {}
    star_center = ""

    for idx, seed in enumerate(run_seeds):
        model = StrategicSandboxModel(
            graph,
            case.profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key=model_key,
            step_days=case.step_days,
        )
        if idx == 0:
            star_center = metrics.analyze(model.snapshot()).star_center or ""
        model.run(case.steps)
        for row in model.damage_report():
            nid = str(row["id"])
            meta.setdefault(
                nid,
                {"entity": str(row.get("entity") or nid), "saturated": False},
            )
            if row.get("saturated"):
                meta[nid]["saturated"] = True
            bucket = acc.setdefault(nid, {})
            for field_name in (
                "damage_pct",
                "tot_pct",
                "cost_pct",
                "regulatory_pct",
                "unserved_pct",
                "demand_pct",
                "direct_pct",
                "household_pct",
                "gain_total_pct",
                "gain_pct",
            ):
                val = row.get(field_name)
                if val is not None:
                    bucket.setdefault(field_name, []).append(float(val))

    rows: list[dict[str, Any]] = []
    for nid, fields in acc.items():
        item: dict[str, Any] = {
            "id": nid,
            "entity": meta[nid]["entity"],
            "saturated": meta[nid]["saturated"],
        }
        for field_name, vals in fields.items():
            item[field_name] = round(sum(vals) / len(vals), 2) if vals else 0.0
        rows.append(item)
    rows.sort(key=lambda r: (-float(r.get("damage_pct", 0.0)), r["id"]))
    return rows, star_center


def _pick_target_row(
    rows: Sequence[dict[str, Any]], matched_ids: Sequence[str], epicenter: str
) -> dict[str, Any] | None:
    """在匹配到的节点（含子主体）中选最具代表性的受害/核心节点。"""
    by_id = {str(r["id"]): r for r in rows}
    candidates = [by_id[mid] for mid in matched_ids if mid in by_id]
    if not candidates:
        return None
    non_epi = [c for c in candidates if c["id"] != epicenter]
    pool = non_epi or candidates
    return max(pool, key=lambda r: (float(r.get("damage_pct", 0.0)), float(r.get("gain_total_pct", 0.0))))


def _check_role_anchors(
    card: card_store.Card,
    actor_id: str,
    current_role: str,
    model_key: str,
    check_robust: bool,
) -> list[RoleAnchorCheck]:
    band = analogue.analogue_band(card.key)
    out: list[RoleAnchorCheck] = []
    for dist, fp in band:
        ov = analogue.outcome_overlap(fp.key, model_key)
        hits: int | None = None
        total: int | None = None
        m_verdict = "未检"
        if check_robust and ov is not None:
            prof = analogue.outcome_profile(fp.key)
            hits, total = analogue.anchor_hits(prof)
            m_verdict = analogue.anchor_verdict(hits, total)
        anchor_role = analogue.actor_role(fp.key, actor_id)
        role_matches = bool(current_role and anchor_role == current_role)
        credible = bool(
            ov is not None
            and ov >= case_mod.PASS_THRESHOLD
            and (hits is None or hits >= analogue.ANCHOR_MIN_HITS)
        )
        out.append(
            RoleAnchorCheck(
                key=fp.key,
                label=fp.label,
                distance=round(float(dist), 4),
                overlap_at_3=ov,
                model_hits=hits,
                model_total=total,
                model_verdict=m_verdict,
                actor_role_in_anchor=anchor_role,
                role_matches=role_matches,
                usable_for_actor=credible and role_matches,
            )
        )
    return out


def diagnose_target(
    card_or_key: card_store.Card | str,
    actor_id: str,
    *,
    model_key: str = "expectation",
    seeds: Sequence[int] = (0,),
    allow_fact: bool = False,
    check_robust: bool = True,
) -> TargetDiagnosis:
    """对单张卡片上的单个目标主体执行四维防御性弱点解剖。"""
    card = _resolve_card(card_or_key)
    matched = _matching_actor_ids(card, actor_id)
    if not matched:
        raise KeyError(f"卡片 {card.key} 中不存在主体 {actor_id}（现有：{[a.id for a in card.actors]}）")

    case = case_mod.card_to_case(card)
    proto = tx.build(model_key)
    base_rows, star_center = _run_model(case, case.graph, model_key, seeds=seeds)
    target_row = _pick_target_row(base_rows, matched, case.epicenter)
    assert target_row is not None
    target_id = str(target_row["id"])
    target_label = str(target_row["entity"])

    # 角色判定（卡片 ground_truth / actor.role 统一走 analogue.actor_role）
    role = analogue.actor_role(card.key, target_id)
    if role == "third_party" and target_id == card.epicenter:
        role = "epicenter"

    # 四道判据
    gate = tuple(card_store.fact_gate(card))
    fact_block = "" if allow_fact else "；".join(gate)
    scope = card_store.price_scope(card)
    eligible = scope["eligible"] if scope["mode"] != "na" else None
    scope_note = scope["note"] if scope["mode"] != "na" else ""
    evidence = prior.best_group(card.impact_kind, card.phenomenon, model_key=model_key)
    victims_only = [r for r in base_rows if r["id"] != case.epicenter]
    judged = vd.verdict(
        victims_only,
        group=evidence,
        eligible=eligible,
        scope_note=scope_note,
        fact_gate=fact_block,
    )

    victim_order = [
        str(r["id"])
        for r in victims_only
        if float(r.get("damage_pct", 0.0)) > 0.0
    ]
    rank_in_card = (victim_order.index(target_id) + 1) if target_id in victim_order else None

    base_dmg = float(target_row.get("damage_pct", 0.0))
    base_gain = float(target_row.get("gain_total_pct", target_row.get("gain_pct", 0.0)))

    # 出口收入卫星账（筛选涉及目标主体及其前缀的记录）
    by_id = {str(r["id"]): r for r in base_rows}
    all_exp = export_loss.settle(card, by_id)
    matched_set = set(matched) | {str(actor_id).upper()}
    actor_exp = tuple(
        row for row in all_exp if str(row.get("target", "")).upper() in matched_set
    )

    # ---- 维度 2：关键依赖边消融测试（逐条断边重跑）----
    edge_impacts: list[EdgeImpact] = []
    edges = list(case.graph.get("edges") or [])
    for idx, edge in enumerate(edges):
        src, dst = str(edge.get("source")), str(edge.get("target"))
        # 只消融与目标直连或连接目标一跳上游的边，保持 O(E) 极速与高解释性
        incident = target_id in (src, dst)
        if not incident:
            continue
        alt_graph = copy.deepcopy(case.graph)
        alt_graph["edges"] = [e for j, e in enumerate(edges) if j != idx]
        alt_rows, _ = _run_model(case, alt_graph, model_key, seeds=seeds)
        alt_row = next((r for r in alt_rows if r["id"] == target_id), {})
        d_dmg = round(float(alt_row.get("damage_pct", 0.0)) - base_dmg, 2)
        d_gain = round(
            float(alt_row.get("gain_total_pct", alt_row.get("gain_pct", 0.0))) - base_gain, 2
        )
        polarity = int(
            edge.get("polarity")
            or case.profile.relation_polarity(str(edge.get("type") or ""))
        )
        if d_dmg <= -FLAT_GAP:
            edge_role = "chokepoint_damage"
        elif d_gain <= -FLAT_GAP:
            edge_role = "lifeline_relief"
        elif abs(d_dmg) >= 0.5 or abs(d_gain) >= 0.5:
            edge_role = "minor"
        else:
            edge_role = "inert"
        edge_impacts.append(
            EdgeImpact(
                source=src,
                target=dst,
                edge_type=str(edge.get("type") or ""),
                weight=float(edge.get("weight") or 1.0),
                polarity=polarity,
                semantics=str(edge.get("semantics") or ""),
                delta_damage_pp=d_dmg,
                delta_gain_pp=d_gain,
                role=edge_role,
            )
        )
    edge_impacts.sort(key=lambda item: (item.delta_damage_pp, item.delta_gain_pp, -item.weight))

    # ---- 维度 3：保护变量悬崖与韧性杠杆扫频 ----
    node_dict = next((n for n in case.graph.get("nodes") or [] if str(n.get("id")) == target_id), {})
    param_cliffs: list[ParamCliff] = []
    for field_name, label, stress_mul, relief_mul, lo, hi, is_int in STRESS_SPECS:
        # 权益乘数只在企业尺度参与敞口计算；国家尺度跳过，避免产出噪音惰性项
        if field_name == "asset_multiplier" and getattr(case.profile, "country_scale", False):
            continue
        if field_name not in node_dict or node_dict[field_name] in (None, ""):
            continue
        try:
            base_val = float(node_dict[field_name])
        except (TypeError, ValueError):
            continue
        if base_val <= 0:
            continue

        def _clamp_val(val: float) -> float:
            clamped = min(max(val, lo), hi)
            return float(round(clamped)) if is_int else round(clamped, 4)

        stress_val = _clamp_val(base_val * stress_mul)
        relief_val = _clamp_val(base_val * relief_mul)

        def _eval_with(new_val: float) -> float:
            if abs(new_val - base_val) < 1e-9:
                return base_dmg
            alt_graph = copy.deepcopy(case.graph)
            for node in alt_graph.get("nodes") or []:
                if str(node.get("id")) == target_id:
                    node[field_name] = int(new_val) if is_int else new_val
                    break
            alt_rows, _ = _run_model(case, alt_graph, model_key, seeds=seeds)
            alt_row = next((r for r in alt_rows if r["id"] == target_id), {})
            return float(alt_row.get("damage_pct", 0.0))

        s_delta = round(_eval_with(stress_val) - base_dmg, 2)
        r_delta = round(_eval_with(relief_val) - base_dmg, 2)
        peak = max(abs(s_delta), abs(r_delta))
        if peak >= FLAT_GAP:
            sev = "cliff"
        elif peak >= 1.0:
            sev = "moderate"
        else:
            sev = "inert"
        param_cliffs.append(
            ParamCliff(
                field_name=field_name,
                label=label,
                base_value=round(base_val, 4),
                stressed_value=stress_val,
                relieved_value=relief_val,
                stress_delta_pp=s_delta,
                relief_delta_pp=r_delta,
                severity=sev,
            )
        )
    param_cliffs.sort(key=lambda item: (-max(abs(item.stress_delta_pp), abs(item.relief_delta_pp)), item.field_name))

    # ---- 维度 4：角色匹配的历史同构锚点 ----
    role_anchors = tuple(_check_role_anchors(card, target_id, role, model_key, check_robust))

    # ---- 自动汇总核心脆弱性发现与盲区 ----
    findings: list[str] = []
    blind_spots: list[str] = []

    if role == "epicenter":
        findings.append(
            f"{target_label} 在本卡为「{_ROLE_ZH[role]}」：30% 设施/直接折损属于冲击源标记，不代表被他国传导击伤。"
        )
        if actor_exp:
            findings.append(
                f"真正的反向暴露在出口收入卫星账：共 {len(actor_exp)} 条（最大收入损失 "
                f"{max(r['revenue_loss_pct'] for r in actor_exp):.2f}%），不入级联。"
            )
    else:
        channels_active: list[str] = []
        if float(target_row.get("tot_pct", 0.0)) >= 0.5:
            channels_active.append(f"贸易条件账单 {target_row['tot_pct']:.1f}%")
        if float(target_row.get("unserved_pct", 0.0)) >= 0.5:
            channels_active.append(f"买不到/实物准入缺口 {target_row['unserved_pct']:.1f}%")
        if float(target_row.get("cost_pct", 0.0)) >= 0.5:
            channels_active.append(f"固定成本刚性放大 {target_row['cost_pct']:.1f}%")
        if float(target_row.get("regulatory_pct", 0.0)) >= 0.5:
            channels_active.append(f"监管强制成本 {target_row['regulatory_pct']:.1f}%")
        ch_text = "、".join(channels_active) if channels_active else "极轻微/无显著通道触发"
        findings.append(f"综合损害 {base_dmg:.1f}%（主要驱动：{ch_text}）。")

    chokepoints = [e for e in edge_impacts if e.role == "chokepoint_damage"]
    if chokepoints:
        top_e = chokepoints[0]
        findings.append(
            f"最承重致伤依赖边：`{top_e.source}→{top_e.target}`（{top_e.edge_type}，权 {top_e.weight:g}），"
            f"切断后目标损害变化 {top_e.delta_damage_pp:+.1f}pp。"
        )
    lifelines = [e for e in edge_impacts if e.role == "lifeline_relief"]
    if lifelines:
        top_l = lifelines[0]
        findings.append(
            f"最关键缓冲/承接生命线：`{top_l.source}→{top_l.target}`，失去后收益变化 {top_l.delta_gain_pp:+.1f}pp。"
        )
    cliffs = [p for p in param_cliffs if p.severity == "cliff"]
    if cliffs:
        top_c = cliffs[0]
        findings.append(
            f"最大悬崖弱点/韧性杠杆：`{top_c.field_name}`（{top_c.label}，基线 {top_c.base_value:g}），"
            f"恶化至 {top_c.stressed_value:g} 损害 {top_c.stress_delta_pp:+.1f}pp，"
            f"改善至 {top_c.relieved_value:g} 损害 {top_c.relief_delta_pp:+.1f}pp。"
        )
    elif param_cliffs:
        findings.append("单一保护参数 ±50% 扰动下均未触及 5pp 悬崖（主要决定项在外部冲击强度或边结构）。")

    usable_anchors = [a for a in role_anchors if a.usable_for_actor]
    mismatched_strong = [
        a for a in role_anchors if not a.role_matches and (a.model_hits or 0) >= analogue.ANCHOR_MIN_HITS
    ]
    if usable_anchors:
        findings.append(
            f"历史同构支撑：并列带中有 {len(usable_anchors)}/{len(role_anchors)} 个「模型稳健 + 角色相符」锚点（如 {usable_anchors[0].label}）。"
        )
    else:
        blind_spots.append(
            f"并列带中暂无「模型 ≥3/5 且 {target_id} 角色同为 {role}」的历史锚点——本脆弱性结论缺乏同角色史料背书。"
        )
    if mismatched_strong:
        blind_spots.append(
            f"警惕角色错位锚点：{mismatched_strong[0].label} 虽 {mismatched_strong[0].model_hits}/{mismatched_strong[0].model_total} 强，"
            f"但 {target_id} 在其中是「{_ROLE_ZH.get(mismatched_strong[0].actor_role_in_anchor, mismatched_strong[0].actor_role_in_anchor)}」，不能直接套用。"
        )
    if star_center:
        blind_spots.append(f"卡片为星型拓扑（中心 `{star_center}`），未建二跳/间接供应链传导。")
    if target_row.get("saturated"):
        blind_spots.append("目标节点已触及利润率下限封顶（saturated=True），绝对值与同档排名失去分辨力。")
    if gate:
        blind_spots.append(f"事实闸提醒：{'；'.join(gate)}。")

    return TargetDiagnosis(
        card_key=card.key,
        card_label=card.label,
        actor_id=target_id,
        actor_label=target_label,
        actor_role=role,
        model_key=model_key,
        model_label=proto.label,
        fact_gate=gate,
        allow_fact=allow_fact,
        star_center=star_center,
        verdict=judged,
        rank_in_card=rank_in_card,
        damage_pct=round(base_dmg, 2),
        tot_pct=round(float(target_row.get("tot_pct", 0.0)), 2),
        cost_pct=round(float(target_row.get("cost_pct", 0.0)), 2),
        regulatory_pct=round(float(target_row.get("regulatory_pct", 0.0)), 2),
        unserved_pct=round(float(target_row.get("unserved_pct", 0.0)), 2),
        demand_pct=round(float(target_row.get("demand_pct", 0.0)), 2),
        direct_pct=round(float(target_row.get("direct_pct", 0.0)), 2),
        household_pct=(
            round(float(target_row["household_pct"]), 2)
            if target_row.get("household_pct") is not None
            else None
        ),
        gain_total_pct=round(base_gain, 2),
        saturated=bool(target_row.get("saturated")),
        export_losses=actor_exp,
        edge_impacts=tuple(edge_impacts),
        param_cliffs=tuple(param_cliffs),
        role_anchors=role_anchors,
        key_findings=tuple(findings),
        blind_spots=tuple(blind_spots),
    )


def profile_actor(
    actor_id: str,
    *,
    model_key: str = "expectation",
    include_scenarios: bool = True,
    allow_fact: bool = False,
    check_robust: bool = False,
) -> ActorExposureProfile:
    """扫描全库卡片，生成单一主体的跨事件防御性暴露画像。"""
    all_cards, _ = card_store.load_cards(include_draft=include_scenarios)
    hist_entries: list[CardExposureEntry] = []
    scen_entries: list[CardExposureEntry] = []

    for card in all_cards:
        matched = _matching_actor_ids(card, actor_id)
        if not matched:
            continue
        is_hist = bool(card.usable and card.ground_truth is not None)
        if not is_hist and not include_scenarios:
            continue

        case = case_mod.card_to_case(card)
        rows, star_center = _run_model(case, case.graph, model_key, seeds=(0,))
        target_row = _pick_target_row(rows, matched, case.epicenter)
        if target_row is None:
            continue
        target_id = str(target_row["id"])
        role = analogue.actor_role(card.key, target_id)
        if role == "third_party" and target_id == card.epicenter:
            role = "epicenter"

        gate = card_store.fact_gate(card)
        fact_block = "" if (allow_fact or is_hist) else "；".join(gate)
        scope = card_store.price_scope(card)
        eligible = scope["eligible"] if scope["mode"] != "na" else None
        evidence = prior.best_group(card.impact_kind, card.phenomenon, model_key=model_key)
        victims = [r for r in rows if r["id"] != case.epicenter]
        judged = vd.verdict(
            victims,
            group=evidence,
            eligible=eligible,
            scope_note=scope["note"] if scope["mode"] != "na" else "",
            fact_gate=fact_block,
        )
        v_ids = [str(r["id"]) for r in victims if float(r.get("damage_pct", 0.0)) > 0.0]
        rank = (v_ids.index(target_id) + 1) if target_id in v_ids else None

        by_id = {str(r["id"]): r for r in rows}
        matched_set = set(matched) | {str(actor_id).upper()}
        exp_rows = tuple(
            r for r in export_loss.settle(card, by_id) if str(r.get("target", "")).upper() in matched_set
        )
        anchors = _check_role_anchors(card, target_id, role, model_key, check_robust=check_robust)

        entry = CardExposureEntry(
            card_key=card.key,
            card_label=card.label,
            is_historical=is_hist,
            status=card.status,
            assumption_status=card.assumption_status,
            as_of=card.as_of,
            impact_kind=card.impact_kind,
            phenomenon=card.phenomenon or analogue.PHENOMENON.get(card.key, ""),
            instrument=card.instrument,
            matched_actors=tuple(matched),
            role=role,
            damage_pct=round(float(target_row.get("damage_pct", 0.0)), 2),
            tot_pct=round(float(target_row.get("tot_pct", 0.0)), 2),
            gain_total_pct=round(
                float(target_row.get("gain_total_pct", target_row.get("gain_pct", 0.0))), 2
            ),
            household_pct=(
                round(float(target_row["household_pct"]), 2)
                if target_row.get("household_pct") is not None
                else None
            ),
            verdict_level=str(judged.get("level") or "flat"),
            verdict_gate=str(judged.get("gate") or ""),
            rank_in_card=rank,
            n_victims=len(v_ids),
            export_loss_rows=exp_rows,
            credible_role_anchors=sum(1 for a in anchors if a.usable_for_actor),
            total_band_anchors=len(anchors),
            star_center=star_center,
        )
        (hist_entries if is_hist else scen_entries).append(entry)

    hist_entries.sort(key=lambda e: (e.role != "victim", -e.damage_pct, e.card_key))
    scen_entries.sort(key=lambda e: (e.role != "victim", -e.damage_pct, e.card_key))

    # 按通道汇总（只用历史卡算历史基线，避免情景卡污染）
    channels = ("price", "physical", "access", "regulatory_cost")
    ch_summary: list[dict[str, Any]] = []
    gaps: list[str] = []
    for ch in channels:
        h_ch = [e for e in hist_entries if e.impact_kind == ch]
        s_ch = [e for e in scen_entries if e.impact_kind == ch]
        v_h = [e for e in h_ch if e.role == "victim"]
        v_s = [e for e in s_ch if e.role == "victim"]
        avg_v = round(sum(e.damage_pct for e in v_h) / len(v_h), 1) if v_h else None
        max_v = round(max((e.damage_pct for e in v_h + v_s), default=0.0), 1) if (v_h or v_s) else None
        ch_summary.append(
            {
                "channel": ch,
                "label": case_mod.TYPE_TEXT.get(ch, ch),
                "historical_n": len(h_ch),
                "historical_victim_n": len(v_h),
                "scenario_n": len(s_ch),
                "scenario_victim_n": len(v_s),
                "avg_historical_victim_damage": avg_v,
                "max_victim_damage": max_v,
            }
        )
        if len(h_ch) == 0:
            gaps.append(f"「{case_mod.TYPE_TEXT.get(ch, ch)}」通道无该主体的已签核历史案例覆盖")
        elif len(v_h) == 0 and len(v_s) > 0:
            gaps.append(
                f"「{case_mod.TYPE_TEXT.get(ch, ch)}」通道仅在情景卡出现受害暴露，缺乏同角色历史实证"
            )

    weakest = [
        f"{row['label']}（历史受害 {row['historical_victim_n']}/{row['historical_n']}，"
        f"情景受害 {row['scenario_victim_n']}/{row['scenario_n']}，峰值 {row['max_victim_damage']:.1f}%）"
        for row in sorted(
            [r for r in ch_summary if (r["historical_victim_n"] + r["scenario_victim_n"]) > 0],
            key=lambda r: -(r["max_victim_damage"] or 0.0),
        )
    ]

    return ActorExposureProfile(
        actor_id=str(actor_id).upper(),
        model_key=model_key,
        historical_entries=tuple(hist_entries),
        scenario_entries=tuple(scen_entries),
        channel_summary=tuple(ch_summary),
        coverage_gaps=tuple(gaps),
        weakest_channels=tuple(weakest),
    )


def format_diagnosis_markdown(diag: TargetDiagnosis) -> str:
    """将单卡单对象深度解剖渲染为 Markdown。"""
    lines = [
        f"# 对象脆弱性与韧性解剖｜{diag.actor_label}（`{diag.actor_id}`）@ {diag.card_label}",
        "",
        "> 防御性暴露压力测试：只定位承重通道、依赖咽喉与韧性杠杆，不提供打击方案或规避建议。",
        "",
        f"- 卡片：`{diag.card_key}` · 模型：`{diag.model_label}`（`{diag.model_key}`）",
        f"- 主体角色：**{_ROLE_ZH.get(diag.actor_role, diag.actor_role)}** · "
        f"综合损害 **{diag.damage_pct:.1f}%** · 合成收益 **+{diag.gain_total_pct:.1f}%**"
        + (f" · 居民消费口径 **{diag.household_pct:.1f}%**" if diag.household_pct is not None else "")
        + (" · ⚠ 已触及利润率封顶" if diag.saturated else ""),
        f"- 判据状态：`{diag.verdict.get('level')}`（gate=`{diag.verdict.get('gate') or 'none'}`，"
        f"极差 {diag.verdict.get('span_pp', 0):.1f}pp）"
        + (
            f" · 情景受害位次：第 {diag.rank_in_card} 位"
            if diag.rank_in_card and diag.verdict.get("level") == "discriminating"
            else " · 名次已屏蔽（不引用绝对先后）"
        ),
        "",
        "## 一、核心诊断结论",
        "",
    ]
    for item in diag.key_findings:
        lines.append(f"- {item}")
    if diag.blind_spots:
        lines.append("")
        lines.append("### 边界与盲区")
        for item in diag.blind_spots:
            lines.append(f"- ⚠ {item}")

    lines += [
        "",
        "## 二、通道与记账拆分（不可相加，逐项读）",
        "",
        "| 贸易条件 `tot` | 固定成本放大 `cost` | 监管成本 `reg` | 买不到 `unserved` | 不买了 `demand` | 设施受损 `direct` |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| {diag.tot_pct:.1f}% | {diag.cost_pct:.1f}% | {diag.regulatory_pct:.1f}% | "
        f"{diag.unserved_pct:.1f}% | {diag.demand_pct:.1f}% | {diag.direct_pct:.1f}% |",
    ]
    if diag.export_losses:
        lines.append("")
        lines.append("**出口收入卫星账（不入级联）**：")
        for row in export_loss.format_rows(list(diag.export_losses)):
            lines.append(f"- {row.strip()}")

    lines += ["", "## 三、关键依赖边消融（逐条断边实测贡献，非无向介数）", ""]
    if diag.edge_impacts:
        lines.append("| 边 | 类型 | 权重 | 断边后损害变化 | 断边后收益变化 | 判读 |")
        lines.append("| --- | --- | ---: | ---: | ---: | --- |")
        role_txt = {
            "chokepoint_damage": "🔴 承重致伤咽喉",
            "lifeline_relief": "🟢 关键缓冲生命线",
            "minor": "🟡 次要影响",
            "inert": "⚪ 惰性边",
        }
        for e in diag.edge_impacts:
            lines.append(
                f"| `{e.source}→{e.target}` | {e.edge_type} | {e.weight:g} | "
                f"{e.delta_damage_pp:+.1f}pp | {e.delta_gain_pp:+.1f}pp | {role_txt.get(e.role, e.role)} |"
            )
    else:
        lines.append("无直接关联边。")

    lines += ["", "## 四、保护参数悬崖与韧性杠杆（±50% 单变量压力扫频）", ""]
    if diag.param_cliffs:
        lines.append("| 参数 | 基线值 | 恶化值 → 损害变化 | 改善值 → 损害变化 | 分级（门槛 5pp） |")
        lines.append("| --- | ---: | --- | --- | --- |")
        sev_txt = {"cliff": "🔴 悬崖弱点/高杠杆", "moderate": "🟡 中度敏感", "inert": "⚪ 惰性"}
        for p in diag.param_cliffs:
            lines.append(
                f"| `{p.field_name}`（{p.label}） | {p.base_value:g} | "
                f"{p.stressed_value:g}（{p.stress_delta_pp:+.1f}pp） | "
                f"{p.relieved_value:g}（{p.relief_delta_pp:+.1f}pp） | {sev_txt.get(p.severity, p.severity)} |"
            )
    else:
        lines.append("本节点无已填写的可扫频保护参数。")

    lines += ["", "## 五、同构并列带的角色对齐检验", ""]
    if diag.role_anchors:
        lines.append("| 历史锚点 | 距离 | 自身 overlap | 5 模型命中 | 锚点内角色 | 可用于本主体？ |")
        lines.append("| --- | ---: | ---: | --- | --- | --- |")
        for a in diag.role_anchors[:8]:
            ov = "—" if a.overlap_at_3 is None else f"{a.overlap_at_3:.2f}"
            mh = "—" if a.model_hits is None else f"{a.model_hits}/{a.model_total}（{a.model_verdict}）"
            use = "✅ 角色与模型双匹配" if a.usable_for_actor else ("⚠ 角色不符" if not a.role_matches else "⚠ 锚点不稳")
            lines.append(
                f"| {a.label} | {a.distance:.4f} | {ov} | {mh} | {_ROLE_ZH.get(a.actor_role_in_anchor, a.actor_role_in_anchor)} | {use} |"
            )
    else:
        lines.append("无同工具历史并列带。")

    return "\n".join(lines).rstrip() + "\n"


def format_profile_markdown(prof: ActorExposureProfile) -> str:
    """将跨全库主体暴露雷达渲染为 Markdown。"""
    lines = [
        f"# 跨全库对象防御性暴露雷达｜`{prof.actor_id}`",
        "",
        f"> 模型：`{prof.model_key}` · 历史史料卡命中 **{len(prof.historical_entries)}** 张 · "
        f"情景压力测试卡命中 **{len(prof.scenario_entries)}** 张（两者严格分离，不混算）。",
        "",
        "## 一、按冲击通道汇总",
        "",
        "| 通道 | 历史命中（受害） | 情景命中（受害） | 历史受害均值 | 全库受害峰值 |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for row in prof.channel_summary:
        avg_t = "—" if row["avg_historical_victim_damage"] is None else f"{row['avg_historical_victim_damage']:.1f}%"
        max_t = "—" if row["max_victim_damage"] is None else f"{row['max_victim_damage']:.1f}%"
        lines.append(
            f"| {row['label']} | {row['historical_n']}（受害 {row['historical_victim_n']}） | "
            f"{row['scenario_n']}（受害 {row['scenario_victim_n']}） | {avg_t} | {max_t} |"
        )
    if prof.weakest_channels:
        lines.append("")
        lines.append("**主要脆弱通道排序（按峰值暴露）**：")
        for item in prof.weakest_channels:
            lines.append(f"- {item}")
    if prof.coverage_gaps:
        lines.append("")
        lines.append("**库内覆盖缺口**：")
        for g in prof.coverage_gaps:
            lines.append(f"- ⚠ {g}")

    if prof.historical_entries:
        lines += [
            "",
            "## 二、历史实证记录（已签核史料卡）",
            "",
            "| 卡片 | 通道 / 现象 | 角色 | 损害% | 收益% | 判据 |",
            "| --- | --- | --- | ---: | ---: | --- |",
        ]
        for e in prof.historical_entries:
            gate = e.verdict_level if not e.verdict_gate else f"flat({e.verdict_gate})"
            lines.append(
                f"| `{e.card_key}` {e.card_label[:22]} | {e.impact_kind}/{e.phenomenon} | "
                f"{_ROLE_ZH.get(e.role, e.role)} | {e.damage_pct:.1f}% | +{e.gain_total_pct:.1f}% | {gate} |"
            )

    if prof.scenario_entries:
        lines += [
            "",
            "## 三、情景压力测试记录（草稿/反事实，不作事实结论）",
            "",
            "| 卡片 | 假设性质 | 通道 | 角色 | 损害% | 卫星账 | 判据 |",
            "| --- | --- | --- | --- | ---: | --- | --- |",
        ]
        for e in prof.scenario_entries:
            sat = (
                f"出口收入 -{max(r['revenue_loss_pct'] for r in e.export_loss_rows):.1f}%"
                if e.export_loss_rows
                else "—"
            )
            gate = e.verdict_level if not e.verdict_gate else f"flat({e.verdict_gate})"
            lines.append(
                f"| `{e.card_key}` {e.card_label[:20]} | {e.assumption_status} | {e.impact_kind} | "
                f"{_ROLE_ZH.get(e.role, e.role)} | {e.damage_pct:.1f}% | {sat} | {gate} |"
            )

    return "\n".join(lines).rstrip() + "\n"
