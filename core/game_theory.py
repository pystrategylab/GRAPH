"""多方策略博弈与动态选边均衡引擎（Multi-Actor Game Theory & Coalition Stability）。

定位（第 4 层模块，与 ``policy_advisor`` 平行，零循环依赖）：
    超越「两轮静态参数对撞」，将**发起方（Initiator）× 受压方（Target）× 关键第三方摇摆枢纽
    （Swing Actors：转口枢纽 / 替代供给国 / 摇摆盟友）**放进同一张确定性网络仿真博弈场：
      1. 每个策略组合的收益均由 ``StrategicSandboxModel``（含正向传导 + 金融/汇率/SWIFT +
         平行定向反向需求回流 ``feedback_cascade=True``）实时算得，绝不写死拍脑袋收益矩阵；
      2. 自动识别最多 3 个关键第三方摇摆主体，在 ``comply（配合制裁）/ hedge（骑墙观望）/
         arbitrage（趁机套利承接转单）`` 三种策略间基于自身净损益动态选边；
      3. 求解全部 **纯策略纳什均衡（Pure Nash Equilibria）** 与 **斯塔克尔伯格先手均衡
         （Stackelberg Leader Commitment）**；
      4. 扫描次级制裁威慑强度（0.0 → 1.0），测出每个摇摆方的**策略翻转临界点（Tipping Point）**
         与**制裁联盟稳固度**。
"""

from __future__ import annotations

import copy
import itertools
from dataclasses import dataclass
from typing import Any, Sequence

from . import cards as card_store
from . import cases as case_mod
from . import export_loss
from . import metrics
from .engine import StrategicSandboxModel
from .profiles import Profile

INITIATOR_MOVES: tuple[tuple[str, str], ...] = (
    ("calibrated", "精准克制（降级控制/不扩次级制裁）"),
    ("baseline", "基线施压（维持当前规则）"),
    ("secondary_enforce", "全面加码 + 次级制裁威慑（惩罚套利方）"),
)

TARGET_MOVES: tuple[tuple[str, str], ...] = (
    ("endure", "被动承受（不作额外对冲）"),
    ("shield", "韧性防御（国产替代 / 战略储备 / 多元分散）"),
    ("retaliate", "对等反制（加码反向需求回流）"),
)

SWING_MOVES: tuple[tuple[str, str], ...] = (
    ("comply", "配合制裁（切断转口/免次级风险）"),
    ("hedge", "骑墙观望（维持基线）"),
    ("arbitrage", "趁机套利（扩容转单/冒次级风险）"),
)

_MOVE_ZH = {
    **dict(INITIATOR_MOVES),
    **dict(TARGET_MOVES),
    **dict(SWING_MOVES),
}

_SHORT_ZH = {
    "calibrated": "精准克制",
    "baseline": "基线施压",
    "secondary_enforce": "全面加码+次级威慑",
    "endure": "被动承受",
    "shield": "韧性防御",
    "retaliate": "对等反制",
    "comply": "配合制裁",
    "hedge": "骑墙观望",
    "arbitrage": "趁机套利",
}

_MICRO_SHORT_ZH = {
    "calibrated": "温和竞争",
    "baseline": "基线条款施压",
    "secondary_enforce": "排他锁定+商业威慑",
    "endure": "被动承受",
    "shield": "企业护盾(二供+现金+去杠杆)",
    "retaliate": "订单/价格反击",
    "comply": "站队排他",
    "hedge": "骑墙双供",
    "arbitrage": "趁机抢单扩产",
}


def move_short_label(move_key: str, *, is_micro: bool = False) -> str:
    """按国家尺度/企业尺度返回对应策略短标签。"""
    table = _MICRO_SHORT_ZH if is_micro else _SHORT_ZH
    return table.get(move_key, _SHORT_ZH.get(move_key, move_key))


@dataclass(frozen=True)
class UtilityWeights:
    """可调多方效用权重（透明公开，不藏黑箱）。"""

    ini_pressure: float = 1.0
    ini_blowback: float = 0.8
    ini_collateral: float = 0.35
    tgt_damage: float = 1.0
    tgt_retaliate: float = 0.4
    swing_gain: float = 2.5
    swing_damage: float = 1.0
    swing_feedback: float = 0.6
    swing_comply_friction: float = 1.5
    secondary_enforcement_strength: float = 0.8
    ini_enforce_cost_scale: float = 1.0


UTILITY_PRESETS: dict[str, dict[str, Any]] = {
    "neutral": {
        "label": "⚖ 中性默认 (自损0.8 / 误伤0.35 / 守方反制0.4)",
        "short": "中性默认",
        "desc": "兼顾战略施压与商业自损，默认对称基准。",
        "ini_blowback": 0.8,
        "ini_collateral": 0.35,
        "tgt_retaliate": 0.4,
        "swing_gain": 2.5,
        "ini_enforce_cost_scale": 1.0,
    },
    "hawk": {
        "label": "🦅 极度鹰派 (自损0.3 / 误伤0.1 / 守方反制0.4)",
        "short": "极度鹰派",
        "desc": "发起方只求按死对手，大幅压低对本国丢单与盟友误伤的顾忌。",
        "ini_blowback": 0.3,
        "ini_collateral": 0.1,
        "tgt_retaliate": 0.4,
        "swing_gain": 2.5,
        "ini_enforce_cost_scale": 1.0,
    },
    "pragmatic": {
        "label": "💼 务实商业派 (自损1.2 / 误伤0.6 / 守方反制0.4)",
        "short": "务实商业派",
        "desc": "发起方高度在意本国企业丢单与盟友外交关系，避免杀敌一千自损八百。",
        "ini_blowback": 1.2,
        "ini_collateral": 0.6,
        "tgt_retaliate": 0.4,
        "swing_gain": 2.5,
        "ini_enforce_cost_scale": 1.0,
    },
    "hardline_target": {
        "label": "🛡 强硬反制守方 (自损0.8 / 误伤0.35 / 守方反制1.0)",
        "short": "强硬反制守方",
        "desc": "受压方把“让对手同等吃痛”的威慑价值提高至与自身防损同权。",
        "ini_blowback": 0.8,
        "ini_collateral": 0.35,
        "tgt_retaliate": 1.0,
        "swing_gain": 2.5,
        "ini_enforce_cost_scale": 1.0,
    },
}


def preset_weights(
    preset_key: str = "neutral",
    *,
    secondary_enforcement_strength: float = 0.8,
) -> UtilityWeights:
    """按决策者性格预设构造透明可调的 UtilityWeights。"""
    p = UTILITY_PRESETS.get(preset_key) or UTILITY_PRESETS["neutral"]
    return UtilityWeights(
        ini_blowback=float(p["ini_blowback"]),
        ini_collateral=float(p["ini_collateral"]),
        tgt_retaliate=float(p["tgt_retaliate"]),
        swing_gain=float(p["swing_gain"]),
        secondary_enforcement_strength=float(secondary_enforcement_strength),
        ini_enforce_cost_scale=float(p.get("ini_enforce_cost_scale", 1.0)),
    )


@dataclass(frozen=True)
class ProfileOutcome:
    """单个多方策略组合的确定性仿真结果与各方效用。"""

    ini_move: str
    tgt_move: str
    swing_moves: tuple[tuple[str, str], ...]
    ini_utility: float
    tgt_utility: float
    swing_utilities: tuple[tuple[str, float], ...]
    target_damage: float
    ini_blowback_rev: float
    collateral_avg: float
    compliance_rate: float
    arbitrage_actors: tuple[str, ...]
    swing_details: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class TippingRow:
    """不同次级制裁威慑强度下，各方最优响应与联盟稳固度。"""

    enforcement: float
    ini_utility: float
    target_damage: float
    compliance_rate: float
    swing_choices: tuple[tuple[str, str], ...]
    flipped_to_comply: tuple[str, ...]


@dataclass(frozen=True)
class GameAnalysis:
    """完整多方策略博弈分析报告。"""

    label: str
    card_key: str
    initiator_id: str
    initiator_label: str
    target_id: str
    target_label: str
    swing_ids: tuple[str, ...]
    swing_labels: tuple[str, ...]
    model_key: str
    total_profiles: int
    nash_equilibria: tuple[ProfileOutcome, ...]
    stackelberg: ProfileOutcome
    baseline_outcome: ProfileOutcome
    tipping_scan: tuple[TippingRow, ...]
    coalition_verdict: str
    insights: tuple[str, ...]
    cautions: tuple[str, ...]
    profile_key: str = "macro"


def _resolve_card(card_or_key: card_store.Card | str) -> card_store.Card:
    if isinstance(card_or_key, card_store.Card):
        return card_or_key
    cards, _ = card_store.load_cards(include_draft=True)
    card = next((c for c in cards if c.key == str(card_or_key)), None)
    if card is None:
        raise KeyError(f"找不到卡片：{card_or_key}")
    return card


def identify_swing_actors(
    graph_data: dict[str, Any],
    profile: Profile,
    *,
    epicenter: str,
    initiator: str,
    target: str,
    steps: int = 6,
    step_days: int = 365,
    max_swings: int = 3,
) -> list[str]:
    """自动识别最具策略影响力的第三方摇摆主体（转口枢纽 / 替代供给 / 桥梁节点）。"""
    model = StrategicSandboxModel(
        graph_data,
        profile,
        shock_target=epicenter,
        seed=0,
        transmission_key="expectation",
        step_days=step_days,
        feedback_cascade=True,
    )
    model.run(steps)
    snap = model.snapshot()
    topo = metrics.analyze(snap)
    rows = {str(r["id"]): r for r in model.damage_report()}

    excluded = {initiator, target, epicenter}
    sub_touch: set[str] = set()
    bridge_touch: set[str] = set()
    neighbors_ini = set(model.neighbors(initiator))
    neighbors_tgt = set(model.neighbors(target))

    for edge in graph_data.get("edges") or []:
        s, t = str(edge.get("source") or ""), str(edge.get("target") or "")
        etype = str(edge.get("type") or "")
        if etype in ("substitute", "competition"):
            if s in (initiator, target) and t not in excluded:
                sub_touch.add(t)
            if t in (initiator, target) and s not in excluded:
                sub_touch.add(s)
    for nid in snap.nodes:
        if nid in excluded:
            continue
        if nid in neighbors_ini and nid in neighbors_tgt:
            bridge_touch.add(nid)

    scored: list[tuple[float, str]] = []
    for nid in snap.nodes:
        if nid in excluded:
            continue
        row = rows.get(nid) or {}
        score = 0.0
        if nid in sub_touch:
            score += 4.0
        if nid in bridge_touch:
            score += 3.0
        score += 3.0 * float(topo.betweenness.get(nid, 0.0))
        score += 0.05 * float(row.get("gain_total_pct", 0.0))
        score += 0.03 * float(row.get("damage_pct", 0.0))
        score += 0.04 * float(row.get("finance_loss_pct", 0.0))
        scored.append((score, nid))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [nid for _, nid in scored[: max(1, min(3, int(max_swings)))]]


def _mutate_for_profile(
    base_graph: dict[str, Any],
    *,
    initiator: str,
    target: str,
    ini_move: str,
    tgt_move: str,
    swing_choices: Sequence[tuple[str, str]],
    enforcement_strength: float,
    is_micro: bool = False,
) -> tuple[dict[str, Any], int]:
    """按多方策略组合在内存副本上构造反事实图谱，返回 (图谱, 被次级制裁的套利方数)。"""
    g = copy.deepcopy(base_graph)
    nodes_by_id = {str(n["id"]): n for n in g.get("nodes") or []}
    edges = g.setdefault("edges", [])
    fb_edges = g.setdefault("feedback_edges", [])

    # 1) 发起方动作
    ini_node = nodes_by_id.get(initiator)
    if ini_node is not None:
        cur_ctrl = float(ini_node.get("control") or ini_node.get("power") or 50.0)
        if ini_move == "calibrated":
            ini_node["control"] = max(1.0, round(cur_ctrl * 0.75, 1))
        elif ini_move == "secondary_enforce":
            ini_node["control"] = min(100.0, round(cur_ctrl * 1.25, 1))

    # 2) 受压方动作
    tgt_node = nodes_by_id.get(target)
    if tgt_node is not None:
        if tgt_move == "shield":
            tgt_bufs = {
                str(e.get("buffer") or "")
                for e in edges
                if target in (str(e.get("source") or ""), str(e.get("target") or ""))
            }
            if float(tgt_node.get("self_sufficiency") or 0.0) > 0.0 and (
                "tech_substitution" in tgt_bufs or "physical" in tgt_bufs or not tgt_bufs
            ):
                tgt_node["self_sufficiency"] = min(
                    0.95, round(float(tgt_node["self_sufficiency"]) + 0.20, 3)
                )
            if float(tgt_node.get("stock_days") or 0.0) > 0.0 and (
                "physical" in tgt_bufs or "days_cover" in tgt_bufs
            ):
                tgt_node["stock_days"] = min(
                    365.0, round(float(tgt_node["stock_days"]) * 1.5, 1)
                )
            if float(tgt_node.get("export_markets") or 0) > 0:
                tgt_node["export_markets"] = min(40, int(round(float(tgt_node["export_markets"]) * 1.4)))
            if float(tgt_node.get("export_to_shock_share") or 0) > 0:
                tgt_node["export_to_shock_share"] = max(
                    0.05, round(float(tgt_node["export_to_shock_share"]) * 0.7, 3)
                )
            if float(tgt_node.get("fixed_cost_share") or 0) > 0.1:
                tgt_node["fixed_cost_share"] = max(
                    0.05, round(float(tgt_node["fixed_cost_share"]) * 0.75, 3)
                )
            if is_micro:
                if float(tgt_node.get("asset_multiplier") or 1.0) > 1.2:
                    tgt_node["asset_multiplier"] = max(
                        1.1, round(float(tgt_node["asset_multiplier"]) * 0.80, 2)
                    )
                if float(tgt_node.get("cash_usd_bn") or 0.0) > 0:
                    tgt_node["cash_usd_bn"] = round(float(tgt_node["cash_usd_bn"]) * 1.35, 3)
                if float(tgt_node.get("transit_import_share") or 0.0) > 0.35:
                    tgt_node["transit_import_share"] = max(
                        0.25, round(float(tgt_node["transit_import_share"]) * 0.70, 2)
                    )
        elif tgt_move == "retaliate":
            if float(tgt_node.get("fixed_cost_share") or 0) > 0.1:
                tgt_node["fixed_cost_share"] = max(
                    0.05, round(float(tgt_node["fixed_cost_share"]) * 0.85, 3)
                )
            # 强化或增设目标 → 发起方的定向反向需求反制通道
            boosted = False
            for fb in fb_edges:
                if str(fb.get("source")) == target and str(fb.get("target")) == initiator:
                    fb["share"] = min(0.95, round(float(fb.get("share") or 0.25) + 0.25, 3))
                    boosted = True
            for el in g.get("export_loss") or []:
                if str(el.get("source")) == target and str(el.get("target")) == initiator:
                    el["share"] = min(0.95, round(float(el.get("share") or 0.25) + 0.25, 3))
                    boosted = True
            if not boosted:
                fb_edges.append(
                    {
                        "source": target,
                        "target": initiator,
                        "type": "demand_loss",
                        "weight": 7.0,
                        "share": 0.30,
                        "note": "守方对等反制：定向市场准入/采购反噬",
                    }
                )

    # 3) 摇摆第三方动态选边（配合制裁 / 骑墙 / 趁机套利）
    sanctioned_swings = 0
    for sid, stance in swing_choices:
        pair_tgt = {sid, target}
        pair_ini = {sid, initiator}
        if stance == "comply":
            # 配合制裁：切断对目标的替代/转单边，弱化贸易边
            for e in edges:
                if {str(e.get("source")), str(e.get("target"))} == pair_tgt:
                    if str(e.get("type") or "") in ("substitute", "competition"):
                        e["embargo"] = True
                        e["weight"] = max(1.0, round(float(e.get("weight") or 5.0) * 0.25, 1))
                    else:
                        e["weight"] = max(1.0, round(float(e.get("weight") or 5.0) * 0.5, 1))
            # 配合制裁后移出次级金融制裁清单（免遭次级 SWIFT 冻结）
            fin = g.get("financial_shock")
            if isinstance(fin, dict) and isinstance(fin.get("targeted_actors"), list):
                fin["targeted_actors"] = [x for x in fin["targeted_actors"] if str(x).upper() != sid.upper()]
            # 弱化发起方对该配合方的制裁边
            for e in edges:
                if {str(e.get("source")), str(e.get("target"))} == pair_ini and str(e.get("type") or "") == "sanction":
                    e["weight"] = max(1.0, round(float(e.get("weight") or 5.0) * 0.3, 1))

        elif stance == "arbitrage":
            # 趁机套利：解除禁运、扩充对目标的替代承接或转口
            touched = False
            for e in edges:
                if {str(e.get("source")), str(e.get("target"))} == pair_tgt:
                    if str(e.get("type") or "") in ("substitute", "competition"):
                        e["embargo"] = False
                        e["weight"] = min(10.0, round(float(e.get("weight") or 5.0) * 1.45, 1))
                        e["rent"] = max(float(e.get("rent") or 0.0), 0.15)
                        touched = True
                    else:
                        e["type"] = "substitute"
                        e["semantics"] = "reroute"
                        e["polarity"] = -1
                        e["beneficiary"] = sid
                        e["embargo"] = False
                        e["weight"] = min(10.0, round(float(e.get("weight") or 5.0) * 1.25, 1))
                        e["rent"] = 0.12
                        touched = True
            if not touched:
                edges.append(
                    {
                        "source": target,
                        "target": sid,
                        "type": "substitute",
                        "semantics": "reroute",
                        "weight": 6.0,
                        "rent": 0.12,
                        "embargo": False,
                    }
                )
            # 若发起方采取全面次级制裁/商业排他威慑，则对套利/抢单方精准落锤
            if ini_move == "secondary_enforce" and enforcement_strength > 0.0:
                sanctioned_swings += 1
                sec_w = max(2.0, min(10.0, round(8.5 * enforcement_strength, 1)))
                s_node = nodes_by_id.get(sid) or {}
                if is_micro:
                    has_cash = float(s_node.get("cash_usd_bn") or 0.0) > 0 and float(s_node.get("daily_opex_usd_bn") or 0.0) > 0
                    punish_type = "capital_flow" if has_cash else "supply_chain"
                    punish_buf = "cash_runway" if has_cash else "physical"
                else:
                    punish_type = "sanction"
                    punish_buf = "market_access"
                has_ini_edge = False
                for e in edges:
                    if {str(e.get("source")), str(e.get("target"))} == pair_ini:
                        e["type"] = punish_type
                        e["buffer"] = punish_buf
                        e["weight"] = max(float(e.get("weight") or 0.0), sec_w)
                        has_ini_edge = True
                if not has_ini_edge:
                    edges.append(
                        {
                            "source": initiator,
                            "target": sid,
                            "type": punish_type,
                            "buffer": punish_buf,
                            "weight": sec_w,
                        }
                    )
                # 国家尺度叠加 SWIFT 清算冻结；企业尺度不套用 SWIFT
                if (not is_micro) and (float(s_node.get("swift_dependency") or 0.0) > 0.0 or g.get("financial_shock")):
                    fin = g.setdefault("financial_shock", {})
                    fin["swift_freeze"] = max(
                        float(fin.get("swift_freeze") or 0.0),
                        round(0.75 * enforcement_strength, 2),
                    )
                    tgt_list = list(fin.get("targeted_actors") or [])
                    if sid not in tgt_list:
                        tgt_list.append(sid)
                    fin["targeted_actors"] = tgt_list
                    if float(s_node.get("swift_dependency") or 0.0) <= 0.0:
                        s_node["swift_dependency"] = 0.65
                        s_node["financial_openness"] = max(float(s_node.get("financial_openness") or 0.0), 0.5)

    return g, sanctioned_swings


def _evaluate_profile(
    base_graph: dict[str, Any],
    profile: Profile,
    *,
    epicenter: str,
    initiator: str,
    target: str,
    ini_move: str,
    tgt_move: str,
    swing_choices: tuple[tuple[str, str], ...],
    steps: int,
    step_days: int,
    model_key: str,
    weights: UtilityWeights,
    card: card_store.Card | None = None,
) -> ProfileOutcome:
    is_micro = not bool(getattr(profile, "country_scale", True))
    g, sanctioned_swings = _mutate_for_profile(
        base_graph,
        initiator=initiator,
        target=target,
        ini_move=ini_move,
        tgt_move=tgt_move,
        swing_choices=swing_choices,
        enforcement_strength=weights.secondary_enforcement_strength,
        is_micro=is_micro,
    )
    model = StrategicSandboxModel(
        g,
        profile,
        shock_target=epicenter,
        seed=0,
        transmission_key=model_key,
        step_days=step_days,
        feedback_cascade=True,
    )
    model.run(steps)
    rows = {str(r["id"]): r for r in model.damage_report()}

    tgt_row = rows.get(target) or {}
    ini_row = rows.get(initiator) or {}
    tgt_dmg = float(tgt_row.get("damage_pct", 0.0))
    ini_fb_rev = float(ini_row.get("feedback_rev_pct", 0.0))
    if ini_fb_rev <= 0.0 and card is not None and card.export_loss:
        exp_rows = export_loss.settle(card, rows)
        ini_fb_rev = max(
            (
                float(r.get("revenue_loss_pct") or 0.0)
                for r in exp_rows
                if str(r.get("target") or "").upper() == initiator.upper()
            ),
            default=0.0,
        )

    swing_set = {sid for sid, _ in swing_choices}
    bystanders = [
        float(r.get("damage_pct", 0.0))
        for nid, r in rows.items()
        if nid not in (initiator, target, epicenter)
    ]
    coll_avg = sum(bystanders) / len(bystanders) if bystanders else 0.0

    # 发起方效用：对目标压力 - 本方回流反噬 - 第三方误伤 - 执法外交成本
    raw_enforce_cost = (
        -1.5
        if ini_move == "calibrated"
        else (2.5 + 2.0 * sanctioned_swings if ini_move == "secondary_enforce" else 0.0)
    )
    enforce_cost = raw_enforce_cost * float(weights.ini_enforce_cost_scale)
    ini_u = round(
        weights.ini_pressure * tgt_dmg
        - weights.ini_blowback * ini_fb_rev
        - weights.ini_collateral * coll_avg
        - enforce_cost,
        2,
    )

    # 受压方效用：减少自身损害 + 施压方反噬威慑 - 政策调整成本
    tgt_cost = 0.0 if tgt_move == "endure" else (2.0 if tgt_move == "shield" else 3.5)
    tgt_u = round(
        -weights.tgt_damage * tgt_dmg + weights.tgt_retaliate * ini_fb_rev - tgt_cost,
        2,
    )

    # 各摇摆方效用：转单套利收益 - 自身总受损 - 需求回流反噬 - 配合制裁摩擦成本
    swing_utils: list[tuple[str, float]] = []
    swing_details: list[dict[str, Any]] = []
    comply_n = 0
    arb_actors: list[str] = []
    for sid, stance in swing_choices:
        s_row = rows.get(sid) or {}
        s_dmg = float(s_row.get("damage_pct", 0.0))
        s_gain = float(s_row.get("gain_total_pct", 0.0))
        s_fb = float(s_row.get("feedback_rev_pct", 0.0))
        s_fin = float(s_row.get("finance_loss_pct", 0.0))
        friction = weights.swing_comply_friction if stance == "comply" else 0.0
        # 若套利带来转单，加权套利边际净效用
        su = round(
            weights.swing_gain * s_gain
            - weights.swing_damage * s_dmg
            - weights.swing_feedback * s_fb
            - friction,
            2,
        )
        swing_utils.append((sid, su))
        if stance == "comply":
            comply_n += 1
        elif stance == "arbitrage":
            arb_actors.append(sid)
        swing_details.append(
            {
                "id": sid,
                "entity": str(s_row.get("entity") or sid),
                "stance": stance,
                "stance_zh": move_short_label(stance, is_micro=is_micro),
                "damage_pct": round(s_dmg, 1),
                "finance_pct": round(s_fin, 1),
                "gain_pct": round(s_gain, 1),
                "utility": su,
            }
        )

    comp_rate = round(comply_n / len(swing_choices), 3) if swing_choices else 1.0
    return ProfileOutcome(
        ini_move=ini_move,
        tgt_move=tgt_move,
        swing_moves=swing_choices,
        ini_utility=ini_u,
        tgt_utility=tgt_u,
        swing_utilities=tuple(swing_utils),
        target_damage=round(tgt_dmg, 2),
        ini_blowback_rev=round(ini_fb_rev, 2),
        collateral_avg=round(coll_avg, 2),
        compliance_rate=comp_rate,
        arbitrage_actors=tuple(arb_actors),
        swing_details=tuple(swing_details),
    )


def solve_game_on_graph(
    graph_data: dict[str, Any],
    profile: Profile,
    *,
    label: str = "当前沙盘",
    card_key: str = "",
    epicenter: str = "",
    initiator: str = "",
    target: str = "",
    swing_actors: Sequence[str] | None = None,
    max_swings: int = 2,
    steps: int = 6,
    step_days: int = 365,
    model_key: str = "expectation",
    weights: UtilityWeights | None = None,
    card: card_store.Card | None = None,
    run_tipping_scan: bool = True,
) -> GameAnalysis:
    """在任意图谱上执行完整多方策略博弈（纯策略纳什均衡 + 斯塔克尔伯格先手解 + 临界点扫描）。"""
    w = weights or UtilityWeights()
    nodes = graph_data.get("nodes") or []
    labels = {str(n["id"]): str(n.get("label") or n["id"]) for n in nodes if n.get("id")}
    node_ids = list(labels)
    if len(node_ids) < 2:
        raise ValueError("节点不足 2 个，无法展开多方策略博弈")

    epi = epicenter if epicenter in labels else node_ids[0]
    ini_id = initiator.strip().upper() if initiator else epi
    if ini_id not in labels:
        raise KeyError(f"图谱中不存在发起方 {ini_id}")

    if target:
        tgt_id = target.strip().upper()
        if tgt_id not in labels:
            raise KeyError(f"图谱中不存在目标方 {tgt_id}")
    else:
        probe = StrategicSandboxModel(
            graph_data, profile, shock_target=epi, seed=0, transmission_key=model_key,
            step_days=step_days, feedback_cascade=True,
        )
        probe.run(steps)
        victims = [
            r for r in probe.damage_report()
            if r["id"] not in (ini_id, epi) and float(r.get("damage_pct", 0.0)) > 0
        ]
        tgt_id = str(victims[0]["id"]) if victims else next(n for n in node_ids if n != ini_id)

    if swing_actors is not None:
        swings = [s.strip().upper() for s in swing_actors if s.strip().upper() in labels and s.strip().upper() not in (ini_id, tgt_id)][:3]
    else:
        swings = identify_swing_actors(
            graph_data, profile, epicenter=epi, initiator=ini_id, target=tgt_id,
            steps=steps, step_days=step_days, max_swings=max_swings,
        )

    ini_keys = [k for k, _ in INITIATOR_MOVES]
    tgt_keys = [k for k, _ in TARGET_MOVES]
    sw_keys = [k for k, _ in SWING_MOVES]

    # 穷举所有多方策略组合（2 个摇摆方 = 81 组合 ~0.08s；3 个摇摆方 = 243 组合 ~0.25s）
    outcomes: dict[tuple[str, str, tuple[str, ...]], ProfileOutcome] = {}
    for im in ini_keys:
        for tm in tgt_keys:
            for sw_combo in itertools.product(sw_keys, repeat=len(swings)):
                choices = tuple(zip(swings, sw_combo))
                out = _evaluate_profile(
                    graph_data,
                    profile,
                    epicenter=epi,
                    initiator=ini_id,
                    target=tgt_id,
                    ini_move=im,
                    tgt_move=tm,
                    swing_choices=choices,
                    steps=steps,
                    step_days=step_days,
                    model_key=model_key,
                    weights=w,
                    card=card,
                )
                outcomes[(im, tm, sw_combo)] = out

    # 1) 求解全部纯策略纳什均衡（任何单方偏离都无法严格增效）
    eps = 1e-6
    nash_list: list[ProfileOutcome] = []
    for key, out in outcomes.items():
        im, tm, sw_combo = key
        # 发起方是否想偏离
        if any(outcomes[(alt, tm, sw_combo)].ini_utility > out.ini_utility + eps for alt in ini_keys if alt != im):
            continue
        # 受压方是否想偏离
        if any(outcomes[(im, alt, sw_combo)].tgt_utility > out.tgt_utility + eps for alt in tgt_keys if alt != tm):
            continue
        # 任一摇摆方是否想偏离
        swing_dev = False
        for idx in range(len(swings)):
            cur_u = out.swing_utilities[idx][1]
            for alt in sw_keys:
                if alt == sw_combo[idx]:
                    continue
                alt_combo = sw_combo[:idx] + (alt,) + sw_combo[idx + 1 :]
                if outcomes[(im, tm, alt_combo)].swing_utilities[idx][1] > cur_u + eps:
                    swing_dev = True
                    break
            if swing_dev:
                break
        if not swing_dev:
            nash_list.append(out)

    # 2) 斯塔克尔伯格先手解：发起方先承诺 im，给定 im 后求解受压方+摇摆方的子博弈最优响应均衡
    def _subgame_equilibrium(im: str) -> ProfileOutcome:
        sub_nash: list[ProfileOutcome] = []
        for tm in tgt_keys:
            for sw_combo in itertools.product(sw_keys, repeat=len(swings)):
                out = outcomes[(im, tm, sw_combo)]
                if any(outcomes[(im, alt, sw_combo)].tgt_utility > out.tgt_utility + eps for alt in tgt_keys if alt != tm):
                    continue
                sdev = False
                for idx in range(len(swings)):
                    cur_u = out.swing_utilities[idx][1]
                    for alt in sw_keys:
                        if alt == sw_combo[idx]:
                            continue
                        alt_combo = sw_combo[:idx] + (alt,) + sw_combo[idx + 1 :]
                        if outcomes[(im, tm, alt_combo)].swing_utilities[idx][1] > cur_u + eps:
                            sdev = True
                            break
                    if sdev:
                        break
                if not sdev:
                    sub_nash.append(out)
        if sub_nash:
            return max(sub_nash, key=lambda o: (o.ini_utility, -o.collateral_avg))
        # 若子博弈无纯策略均衡，采用从 (shield, hedge...) 出发的迭代最优响应收束点
        cur_tm = "shield"
        cur_sw = tuple("hedge" for _ in swings)
        for _ in range(8):
            cur_tm = max(tgt_keys, key=lambda alt: outcomes[(im, alt, cur_sw)].tgt_utility)
            new_sw = list(cur_sw)
            for idx in range(len(swings)):
                new_sw[idx] = max(
                    sw_keys,
                    key=lambda alt: outcomes[(im, cur_tm, tuple(new_sw[:idx] + [alt] + new_sw[idx + 1 :]))].swing_utilities[idx][1],
                )
            if tuple(new_sw) == cur_sw:
                break
            cur_sw = tuple(new_sw)
        return outcomes[(im, cur_tm, cur_sw)]

    stack_candidates = [_subgame_equilibrium(im) for im in ini_keys]
    stackelberg = max(stack_candidates, key=lambda o: (o.ini_utility, o.target_damage))
    base_out = outcomes[("baseline", "endure", tuple("hedge" for _ in swings))]

    # 3) 次级制裁威慑临界点扫描（0.0 -> 1.0）：看第三方摇摆方在何强度下从套利翻向配合
    tipping_rows: list[TippingRow] = []
    if run_tipping_scan and swings:
        for level in (0.0, 0.25, 0.5, 0.75, 1.0):
            w_lvl = UtilityWeights(
                ini_pressure=w.ini_pressure,
                ini_blowback=w.ini_blowback,
                ini_collateral=w.ini_collateral,
                tgt_damage=w.tgt_damage,
                tgt_retaliate=w.tgt_retaliate,
                swing_gain=w.swing_gain,
                swing_damage=w.swing_damage,
                swing_feedback=w.swing_feedback,
                swing_comply_friction=w.swing_comply_friction,
                secondary_enforcement_strength=level,
                ini_enforce_cost_scale=w.ini_enforce_cost_scale,
            )
            # 在发起方 secondary_enforce + 受压方最优响应下求各摇摆方迭代最优选择
            cur_tm = stackelberg.tgt_move
            cur_sw = tuple("arbitrage" for _ in swings)
            eval_cache: dict[tuple[str, tuple[str, ...]], ProfileOutcome] = {}

            def _get(tm_k: str, sw_k: tuple[str, ...]) -> ProfileOutcome:
                ck = (tm_k, sw_k)
                if ck not in eval_cache:
                    eval_cache[ck] = _evaluate_profile(
                        graph_data, profile, epicenter=epi, initiator=ini_id, target=tgt_id,
                        ini_move="secondary_enforce" if level > 0 else "baseline",
                        tgt_move=tm_k, swing_choices=tuple(zip(swings, sw_k)),
                        steps=steps, step_days=step_days, model_key=model_key, weights=w_lvl, card=card,
                    )
                return eval_cache[ck]

            for _ in range(5):
                cur_tm = max(tgt_keys, key=lambda alt: _get(alt, cur_sw).tgt_utility)
                nxt = list(cur_sw)
                for idx in range(len(swings)):
                    nxt[idx] = max(
                        sw_keys,
                        key=lambda alt: _get(cur_tm, tuple(nxt[:idx] + [alt] + nxt[idx + 1 :])).swing_utilities[idx][1],
                    )
                if tuple(nxt) == cur_sw:
                    break
                cur_sw = tuple(nxt)
            final_o = _get(cur_tm, cur_sw)
            flipped = tuple(sid for sid, st_k in final_o.swing_moves if st_k == "comply")
            tipping_rows.append(
                TippingRow(
                    enforcement=level,
                    ini_utility=final_o.ini_utility,
                    target_damage=final_o.target_damage,
                    compliance_rate=final_o.compliance_rate,
                    swing_choices=final_o.swing_moves,
                    flipped_to_comply=flipped,
                )
            )

    # 4) 提炼战略洞察与联盟/排他稳固度判读（区分国家与企业尺度）
    is_micro = not bool(getattr(profile, "country_scale", True))
    m_lbl = lambda k: move_short_label(k, is_micro=is_micro)
    if stackelberg.compliance_rate >= 0.99:
        coalition_verdict = (
            "排他/站队生态高度稳固（关键供应链第三方在均衡下选择站队排他）"
            if is_micro
            else "联盟高度稳固（全部关键摇摆方在均衡下选择配合）"
        )
    elif stackelberg.arbitrage_actors:
        arb_names = "、".join(labels.get(a, a) for a in stackelberg.arbitrage_actors)
        coalition_verdict = (
            f"存在抢单/绕道漏水风险（均衡下 {arb_names} 倾向趁机抢单扩产）"
            if is_micro
            else f"存在套利漏水风险（均衡下 {arb_names} 倾向趁机承接转单）"
        )
    else:
        coalition_verdict = (
            "双供骑墙均衡（关键供应商/渠道商倾向维持双供观望，既不排他站队也不贸然抢单）"
            if is_micro
            else "中性骑墙均衡（关键第三方倾向维持现状、既不主动加码配合也不贸然套利）"
        )

    insights: list[str] = [
        f"【斯塔克尔伯格先手最优解】若 {labels[ini_id]} 先手承诺「{m_lbl(stackelberg.ini_move)}」，"
        f"{labels[tgt_id]} 最优应对为「{m_lbl(stackelberg.tgt_move)}」，"
        f"第三方摇摆选边为 {' / '.join(f'{labels.get(s, s)}={m_lbl(m)}' for s, m in stackelberg.swing_moves) or '无'}；"
        f"最终目标受损 **{stackelberg.target_damage:.1f}%**（基线 {base_out.target_damage:.1f}%），"
        f"发起方回流反噬 **-{stackelberg.ini_blowback_rev:.1f}%**，{'排他站队率' if is_micro else '联盟配合率'} **{stackelberg.compliance_rate:.0%}**。"
    ]
    if nash_list:
        eq0 = max(nash_list, key=lambda o: o.ini_utility)
        insights.append(
            f"【纳什均衡】共识别 **{len(nash_list)} 个纯策略纳什均衡**（无单方有动机偏离）；"
            f"代表均衡：发起方「{m_lbl(eq0.ini_move)}」× 守方「{m_lbl(eq0.tgt_move)}」× "
            f"{' / '.join(f'{s}={m_lbl(m)}' for s, m in eq0.swing_moves) or '无'}（目标受损 {eq0.target_damage:.1f}%）。"
        )
    else:
        insights.append(
            "【无纯策略纳什均衡】各方策略呈现动态循环（攻防与第三方套利反复拉锯），"
            "先手承诺能力（斯塔克尔伯格解）将决定最终博弈落点。"
        )
    if tipping_rows:
        first_flip = next((r for r in tipping_rows if r.compliance_rate > tipping_rows[0].compliance_rate), None)
        if first_flip is not None:
            insights.append(
                f"【{'商业排他威慑' if is_micro else '次级制裁'}翻转临界点】当威慑强度抬升至 **{first_flip.enforcement:.0%}** 时，"
                f"{'排他站队率' if is_micro else '联盟配合率'}由 {tipping_rows[0].compliance_rate:.0%} 跃升至 **{first_flip.compliance_rate:.0%}**"
                f"（转向配合方：{'、'.join(labels.get(x, x) for x in first_flip.flipped_to_comply)}）。"
            )
        else:
            insights.append(
                f"【临界点警告】即便{'排他条款/断供' if is_micro else '次级制裁'}威慑拉满至 100%，第三方摇摆方仍未新增翻转（配合率恒为 {tipping_rows[-1].compliance_rate:.0%}），"
                "说明单纯靠惩罚威慑不足以收口，需改用长协绑定/正向返利或直接卡上游源头。"
            )

    cautions = [
        "多方效用函数权重（压力/反噬/误伤/套利系数）为显式策略偏好假设，改变偏好权重会改变均衡选边；",
        (
            "所有底层损益读数均来自确定性企业供应链仿真，用于商业排雷与排他博弈启发，不构成商业财务预测。"
            if is_micro
            else "所有底层损益读数均来自确定性网络仿真，用于政策推演启发，不构成对现实外交决策的概率预测。"
        ),
    ]

    return GameAnalysis(
        label=label,
        card_key=card_key,
        initiator_id=ini_id,
        initiator_label=labels[ini_id],
        target_id=tgt_id,
        target_label=labels[tgt_id],
        swing_ids=tuple(swings),
        swing_labels=tuple(labels.get(s, s) for s in swings),
        model_key=model_key,
        total_profiles=len(outcomes),
        nash_equilibria=tuple(nash_list),
        stackelberg=stackelberg,
        baseline_outcome=base_out,
        tipping_scan=tuple(tipping_rows),
        coalition_verdict=coalition_verdict,
        insights=tuple(insights),
        cautions=tuple(cautions),
        profile_key=profile.key,
    )


def analyze_card_game(
    card_or_key: card_store.Card | str,
    *,
    initiator: str = "",
    target: str = "",
    swing_actors: Sequence[str] | None = None,
    max_swings: int = 2,
    model_key: str = "expectation",
    weights: UtilityWeights | None = None,
) -> GameAnalysis:
    """对指定事件卡片执行多方策略博弈与动态选边均衡分析。"""
    card = _resolve_card(card_or_key)
    case = case_mod.card_to_case(card)
    return solve_game_on_graph(
        case.graph,
        case.profile,
        label=card.label,
        card_key=card.key,
        epicenter=case.epicenter,
        initiator=initiator or case.epicenter,
        target=target,
        swing_actors=swing_actors,
        max_swings=max_swings,
        steps=case.steps,
        step_days=case.step_days,
        model_key=model_key,
        weights=weights,
        card=card,
    )


def format_markdown(analysis: GameAnalysis) -> str:
    """渲染多方策略博弈与动态选边分析简报（自适应国家/企业两套术语）。"""
    is_micro = analysis.profile_key == "micro"
    m_lbl = lambda k: move_short_label(k, is_micro=is_micro)
    sw_text = "、".join(f"`{sid}`({lbl})" for sid, lbl in zip(analysis.swing_ids, analysis.swing_labels)) or "无"
    title_prefix = "企业供应链排他博弈与生态稳固度分析" if is_micro else "多方策略博弈与联盟稳固度分析"
    lines = [
        f"# {title_prefix}｜{analysis.label}",
        "",
        f"- 发起方：`{analysis.initiator_id}`（{analysis.initiator_label}） · "
        f"受压方：`{analysis.target_id}`（{analysis.target_label}） · 关键第三方摇摆方：{sw_text}",
        f"- 实测策略组合总数：**{analysis.total_profiles}**（全部由确定性仿真 + 双向需求回流实算）",
        f"- {'生态排他稳固度' if is_micro else '联盟稳固度'}判读：**{analysis.coalition_verdict}**",
        "",
        "## 一、核心博弈判断",
        "",
    ]
    for item in analysis.insights:
        lines.append(f"- {item}")

    st_o = analysis.stackelberg
    lines += [
        "",
        "## 二、斯塔克尔伯格先手均衡下的第三方选边明细",
        "",
        f"- 先手最优组合：发起方 **{m_lbl(st_o.ini_move)}** × 受压方 **{m_lbl(st_o.tgt_move)}** "
        f"→ 目标受损 **{st_o.target_damage:.1f}%** · 发起方反噬 **-{st_o.ini_blowback_rev:.1f}%** · 发起方效用 **{st_o.ini_utility:+.1f}**",
        "",
        "| 摇摆方 | 均衡策略 | 总受损% | 金融/清算冲击% | 转单套利收益% | 净效用 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in st_o.swing_details:
        lines.append(
            f"| {row['entity']} (`{row['id']}`) | **{row['stance_zh']}** | {row['damage_pct']:.1f}% | "
            f"{row['finance_pct']:.1f}% | +{row['gain_pct']:.1f}% | {row['utility']:+.1f} |"
        )

    if analysis.nash_equilibria:
        lines += [
            "",
            f"## 三、纯策略纳什均衡列表（共 {len(analysis.nash_equilibria)} 个）",
            "",
            f"| 发起方策略 | 受压方策略 | 摇摆方选边 | 目标受损% | 发起方反噬% | {'站队率' if is_micro else '联盟配合率'} | 发起方效用 |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: |",
        ]
        for eq in analysis.nash_equilibria[:6]:
            sw_s = " / ".join(f"{s}:{m_lbl(m)}" for s, m in eq.swing_moves) or "无"
            lines.append(
                f"| {m_lbl(eq.ini_move)} | {m_lbl(eq.tgt_move)} | {sw_s} | "
                f"{eq.target_damage:.1f}% | -{eq.ini_blowback_rev:.1f}% | {eq.compliance_rate:.0%} | {eq.ini_utility:+.1f} |"
            )

    if analysis.tipping_scan:
        lines += [
            "",
            f"## 四、{'商业排他威慑临界点扫描（Tipping-Point Audit）' if is_micro else '次级制裁威慑临界点扫描（Tipping-Point Audit）'}",
            "",
            f"| {'排他威慑强度' if is_micro else '次级威慑强度'} | 摇摆方最优响应 | {'排他站队率' if is_micro else '联盟配合率'} | 目标受损% | 发起方净效用 |",
            "| ---: | --- | ---: | ---: | ---: |",
        ]
        for row in analysis.tipping_scan:
            sw_s = " / ".join(f"{s}:{m_lbl(m)}" for s, m in row.swing_choices)
            lines.append(
                f"| {row.enforcement:.0%} | {sw_s} | **{row.compliance_rate:.0%}** | "
                f"{row.target_damage:.1f}% | {row.ini_utility:+.1f} |"
            )

    lines += ["", "### 边界说明"]
    for c in analysis.cautions:
        lines.append(f"- ⚠ {c}")
    return "\n".join(lines).rstrip() + "\n"


def to_context_dict(analysis: GameAnalysis) -> dict[str, Any]:
    """压成 JSON 摘要供 CLI ``--json`` 与璇玑参谋引用。"""
    return {
        "card_key": analysis.card_key,
        "initiator": analysis.initiator_id,
        "target": analysis.target_id,
        "swing_actors": list(analysis.swing_ids),
        "coalition_verdict": analysis.coalition_verdict,
        "nash_count": len(analysis.nash_equilibria),
        "stackelberg": {
            "initiator_move": analysis.stackelberg.ini_move,
            "target_move": analysis.stackelberg.tgt_move,
            "swing_moves": dict(analysis.stackelberg.swing_moves),
            "target_damage": analysis.stackelberg.target_damage,
            "ini_blowback_rev": analysis.stackelberg.ini_blowback_rev,
            "compliance_rate": analysis.stackelberg.compliance_rate,
            "ini_utility": analysis.stackelberg.ini_utility,
        },
        "tipping_scan": [
            {
                "enforcement": r.enforcement,
                "compliance_rate": r.compliance_rate,
                "swing_choices": dict(r.swing_choices),
                "target_damage": r.target_damage,
                "ini_utility": r.ini_utility,
            }
            for r in analysis.tipping_scan
        ],
        "insights": list(analysis.insights),
    }
