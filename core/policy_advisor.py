"""攻防双向政策参谋引擎（Policy Strategy Advisor）。

定位：以**历史同构 + 确定性传导仿真 + 两轮博弈对照**为基础，为宏观经贸、产业链、
能源与监管场景的**主动/攻势政策**与**防御/韧性政策**提供可审计、可证伪的启发思路。

核心四块：
  1. **历史可迁移教训（``core.lessons``）**
     只引用在当前局势下 ``holds_when == True`` 且来源锚点稳健（≥3/5）的历史成败经验，
     同时把前提不成立或锚点不稳的伪类比显式过滤出来。
  2. **主动/攻势政策杠杆库（含回旋镖与第三方误伤账）**
     围绕卡片已真实建模的政策工具（控制强度、咽喉边权重、转单禁运约束、价格/监管档位）
     逐项单变量仿真，同时报出「对目标效果」「本方出口收入卫星账反噬」「第三方最大误伤」。
  3. **防御/韧性政策杠杆库（区分真护盾与惰性白忙活）**
     围绕守方已真实建模的保护变量（买方池多元化、降低固定成本刚性、战略库存/外储、
     国内自给/合规产能）逐项仿真，按 5pp 门槛分出高杠杆护盾与惰性项。
  4. **两轮博弈矩阵（Move × Counter-Move）**
     将前 3 个攻方方案 × 前 3 个守方应对交叉重跑，识别「对手防不住的杠杆」、
     「无论攻方是否加码都有效的底牌护盾」以及「加码反被对冲且扩大反噬的陷阱区」。

纪律：不虚构未建模机制、不隐瞒回旋镖与误伤、草稿/情景卡一律保留事实闸披露。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from . import analogue_sim
from . import cards as card_store
from . import cases as case_mod
from . import export_loss
from . import exposure
from . import ledger
from . import lessons as lesson_mod
from . import transmission as tx
from .engine import StrategicSandboxModel
from .test_power import FLAT_GAP

Mutator = Callable[[dict[str, Any]], None]


@dataclass(frozen=True)
class PolicyOption:
    """单条主动或防御政策选项的确定性仿真评估。"""

    key: str
    side: str  # "offensive" | "defensive"
    label: str
    mechanism: str
    target_damage: float
    target_delta_pp: float  # 正 = 目标受损增加；负 = 目标受损减轻
    self_blowback_pct: float  # 发起方卫星账出口收入损失%（无卫星账则为 0）
    self_blowback_delta_pp: float
    collateral_max_node: str
    collateral_max_pp: float  # 除发起方与目标外的第三方最大受损%
    collateral_delta_pp: float  # 第三方平均受损相对基线变化
    saturated: bool
    effective: bool  # abs(target_delta_pp) >= FLAT_GAP


@dataclass(frozen=True)
class MatrixCell:
    """两轮博弈矩阵（第一拍攻方动作 × 第二拍守方对冲）的单个格子。"""

    move_key: str
    move_label: str
    counter_key: str
    counter_label: str
    target_damage: float
    net_delta_pp: float  # 相对「基线 × 不应对」的净变化
    self_blowback_pct: float
    collateral_max_node: str
    collateral_max_pp: float
    saturated: bool


@dataclass(frozen=True)
class PolicyBrief:
    """一份完整的攻防双向政策参谋启发简报。"""

    card_key: str
    card_label: str
    stance: str  # "both" | "offensive" | "defensive"
    initiator_id: str
    initiator_label: str
    target_id: str
    target_label: str
    model_key: str
    model_label: str
    fact_gate: tuple[str, ...]
    allow_fact: bool
    star_center: str
    baseline_target_damage: float
    baseline_blowback_pct: float
    baseline_collateral_max_node: str
    baseline_collateral_max_pp: float
    sim_status: str
    credible_anchor_count: int
    total_anchor_count: int
    usable_lessons: tuple[lesson_mod.TransferableLesson, ...]
    rejected_lessons: tuple[lesson_mod.TransferableLesson, ...]
    offensive_options: tuple[PolicyOption, ...]
    defensive_options: tuple[PolicyOption, ...]
    matrix_moves: tuple[str, ...]
    matrix_counters: tuple[str, ...]
    matrix_cells: tuple[MatrixCell, ...]
    inspirations: tuple[str, ...]
    cautions: tuple[str, ...]
    feedback_cascade: bool = True
    baseline_blowback_gdp_pct: float = 0.0
    feedback_edge_count: int = 0
    anchor_tier: str = ""
    anchor_badge: str = ""
    anchor_summary: str = ""


def _resolve_card(card_or_key: card_store.Card | str) -> card_store.Card:
    if isinstance(card_or_key, card_store.Card):
        return card_or_key
    cards, _ = card_store.load_cards(include_draft=True)
    card = next((c for c in cards if c.key == str(card_or_key)), None)
    if card is None:
        raise KeyError(f"找不到卡片：{card_or_key}")
    return card


def _eval_graph(
    card: card_store.Card,
    case: case_mod.Case,
    graph: dict[str, Any],
    initiator_id: str,
    target_id: str,
    model_key: str,
    seeds: Sequence[int] = (0,),
    feedback_cascade: bool = True,
) -> dict[str, Any]:
    proto = tx.build(model_key)
    seed_seq = tuple(seeds) or (0,)
    run_seeds = seed_seq[:1] if getattr(proto, "deterministic", False) else seed_seq

    acc_dmg: dict[str, list[float]] = {}
    acc_fb_rev: dict[str, list[float]] = {}
    acc_fb_gdp: dict[str, list[float]] = {}
    labels: dict[str, str] = {}
    sat_target = False
    fb_edge_count = 0

    for seed in run_seeds:
        model = StrategicSandboxModel(
            graph,
            case.profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key=model_key,
            step_days=case.step_days,
            feedback_cascade=feedback_cascade,
        )
        fb_edge_count = len(model.feedback_edges)
        model.run(case.steps)
        for row in model.damage_report():
            nid = str(row["id"])
            labels[nid] = str(row.get("entity") or nid)
            acc_dmg.setdefault(nid, []).append(float(row.get("damage_pct", 0.0)))
            acc_fb_rev.setdefault(nid, []).append(float(row.get("feedback_rev_pct", 0.0)))
            acc_fb_gdp.setdefault(nid, []).append(float(row.get("feedback_pct", 0.0)))
            if nid == target_id and row.get("saturated"):
                sat_target = True

    mean_dmg = {nid: sum(vals) / len(vals) for nid, vals in acc_dmg.items()}
    mean_fb_rev = {nid: sum(vals) / len(vals) for nid, vals in acc_fb_rev.items()}
    mean_fb_gdp = {nid: sum(vals) / len(vals) for nid, vals in acc_fb_gdp.items()}
    by_id = {nid: {"id": nid, "damage_pct": val} for nid, val in mean_dmg.items()}

    # 优先读取引擎定向反向回流实时账；关闭级联或无回流边时再退回卫星账
    live_rev = mean_fb_rev.get(initiator_id, 0.0)
    live_gdp = mean_fb_gdp.get(initiator_id, 0.0)
    if live_rev > 0.0 or live_gdp > 0.0:
        blowback = live_rev
        blowback_gdp = live_gdp
    else:
        exp_rows = export_loss.settle(card, by_id)
        blowback = max(
            (
                float(r.get("revenue_loss_pct") or 0.0)
                for r in exp_rows
                if str(r.get("target") or "").upper() == initiator_id.upper()
            ),
            default=0.0,
        )
        blowback_gdp = max(
            (
                float(r.get("gdp_loss_pct") or 0.0)
                for r in exp_rows
                if str(r.get("target") or "").upper() == initiator_id.upper()
                and r.get("gdp_loss_pct") is not None
            ),
            default=0.0,
        )

    # 第三方（非发起方、非目标）受损：防误伤盟友/旁观者
    bystanders = [
        (nid, val)
        for nid, val in mean_dmg.items()
        if nid not in (initiator_id, target_id, case.epicenter)
    ]
    if bystanders:
        max_nid, max_val = max(bystanders, key=lambda item: (item[1], item[0]))
        avg_bystander = sum(val for _, val in bystanders) / len(bystanders)
        max_label = labels.get(max_nid, max_nid)
    else:
        max_label, max_val, avg_bystander = "无", 0.0, 0.0

    return {
        "target_damage": round(mean_dmg.get(target_id, 0.0), 2),
        "blowback_pct": round(blowback, 2),
        "blowback_gdp_pct": round(blowback_gdp, 3),
        "collateral_max_node": max_label,
        "collateral_max_pp": round(max_val, 2),
        "collateral_avg_pp": round(avg_bystander, 2),
        "saturated": sat_target,
        "feedback_edge_count": fb_edge_count,
    }


def _build_offensive_levers(
    card: card_store.Card,
    case: case_mod.Case,
    initiator_id: str,
    target_id: str,
    diag: exposure.TargetDiagnosis,
) -> list[tuple[str, str, str, Mutator]]:
    """基于卡片真实存在的变量与边，生成主动/攻势政策选项（不编造机制）。"""
    levers: list[tuple[str, str, str, Mutator]] = [
        ("base", "维持基线施压", "卡片当前设定（对照组）", lambda g: None),
    ]

    nodes = {str(n["id"]): n for n in case.graph.get("nodes") or []}
    ini_node = nodes.get(initiator_id) or {}
    if float(ini_node.get("control") or 0.0) > 0:
        cur = float(ini_node["control"])
        hi = min(100.0, round(cur * 1.4, 1))
        lo = max(1.0, round(cur * 0.6, 1))
        if hi > cur:
            def _escalate(g: dict[str, Any], nid: str = initiator_id, val: float = hi) -> None:
                for n in g["nodes"]:
                    if str(n["id"]) == nid:
                        n["control"] = val
            levers.append((
                "escalate_control",
                f"升级核心控制力（control {cur:g}→{hi:g}）",
                "扩大覆盖品类/执法规制强度，测试边际效果与误伤代价",
                _escalate,
            ))
        if lo < cur:
            def _calibrate(g: dict[str, Any], nid: str = initiator_id, val: float = lo) -> None:
                for n in g["nodes"]:
                    if str(n["id"]) == nid:
                        n["control"] = val
            levers.append((
                "narrow_control",
                f"精准收窄强度（control {cur:g}→{lo:g}）",
                "降低广谱施压强度，检验能否保留目标压力同时压低反噬与误伤",
                _calibrate,
            ))

    # 针对实测最承重致伤边强化权重（若尚未满权 10）
    chokepoints = [e for e in diag.edge_impacts if e.role in ("chokepoint_damage", "minor") and e.delta_damage_pp < 0]
    if chokepoints:
        top_e = chokepoints[0]
        if top_e.weight < 10.0:
            def _tighten_edge(g: dict[str, Any], s: str = top_e.source, t: str = top_e.target) -> None:
                for e in g["edges"]:
                    if {str(e["source"]), str(e["target"])} == {s, t}:
                        e["weight"] = 10.0
            levers.append((
                "tighten_chokepoint",
                f"卡紧最承重咽喉边（{top_e.source}→{top_e.target} 权 {top_e.weight:g}→10）",
                "集中监管/通道约束在目标最敏感的传导边上",
                _tighten_edge,
            ))

    # 封堵目标关联的替代/转单边（二级制裁 / 转口许可约束）
    sub_edges = [
        e for e in case.graph.get("edges") or []
        if str(e.get("type") or "") in ("substitute", "competition")
        and target_id in (str(e.get("source")), str(e.get("target")))
    ]
    if sub_edges:
        def _block_reroute(g: dict[str, Any], tid: str = target_id) -> None:
            for e in g["edges"]:
                if str(e.get("type") or "") in ("substitute", "competition") and tid in (
                    str(e.get("source")),
                    str(e.get("target")),
                ):
                    e["embargo"] = True
                    e["weight"] = max(1.0, round(float(e.get("weight") or 5.0) * 0.3, 1))
        levers.append((
            "plug_transshipment",
            "封堵转单/替代逃逸路径（替代边加许可禁运）",
            "通过二级许可收紧目标的第三方替代承接通道，并观察对转口方的外溢",
            _block_reroute,
        ))

    # 若卡片有价格冲击，测试价格升档压力
    ps = case.graph.get("price_shock") or {}
    if float(ps.get("multiple") or 0.0) > 1.0:
        cur_m = float(ps["multiple"])
        hi_m = round(cur_m * 1.35, 2)
        def _price_up(g: dict[str, Any], val: float = hi_m) -> None:
            g.setdefault("price_shock", {})["multiple"] = val
        levers.append((
            "price_escalation",
            f"价格通道升档（multiple {cur_m:g}×→{hi_m:g}×）",
            "测试价格溢价升级对目标贸易条件与第三方通胀的联动外溢",
            _price_up,
        ))

    # 若目标有监管负担字段，测试加严合规门槛
    tgt_node = nodes.get(target_id) or {}
    if float(tgt_node.get("regulatory_burden") or 0.0) > 0.0:
        cur_rb = float(tgt_node["regulatory_burden"])
        hi_rb = min(0.6, round(cur_rb * 1.5, 4))
        def _reg_up(g: dict[str, Any], tid: str = target_id, val: float = hi_rb) -> None:
            for n in g["nodes"]:
                if str(n["id"]) == tid:
                    n["regulatory_burden"] = val
        levers.append((
            "raise_compliance",
            f"抬高合规门槛（regulatory_burden {cur_rb:g}→{hi_rb:g}）",
            "通过强制合规成本放大目标固定成本压力",
            _reg_up,
        ))

    # 企业尺度专属施压杠杆：若目标连有资金链/账期边（capital_flow），测试抽贷/拉长账期
    if not getattr(case.profile, "country_scale", False):
        cap_edges = [
            e for e in case.graph.get("edges") or []
            if str(e.get("type") or "") == "capital_flow"
            and target_id in (str(e.get("source")), str(e.get("target")))
        ]
        if cap_edges:
            def _squeeze_credit(g: dict[str, Any], tid: str = target_id) -> None:
                for e in g["edges"]:
                    if str(e.get("type") or "") == "capital_flow" and tid in (
                        str(e.get("source")),
                        str(e.get("target")),
                    ):
                        e["weight"] = 10.0
                        e["buffer"] = "cash_runway"
                for n in g["nodes"]:
                    if str(n["id"]) == tid and float(n.get("daily_opex_usd_bn") or 0.0) > 0:
                        n["daily_opex_usd_bn"] = round(float(n["daily_opex_usd_bn"]) * 1.3, 4)

            levers.append((
                "squeeze_credit",
                "收紧账期 / 抽贷压迫（capital_flow→10 & 日耗×1.3）",
                "在商业账期与商票承兑端施压，测试目标企业的现金跑道极限与产业链连锁违约外溢",
                _squeeze_credit,
            ))

    return levers


def _build_defensive_levers(
    case: case_mod.Case,
    target_id: str,
) -> list[tuple[str, str, str, Mutator]]:
    """基于目标节点真实存在的保护变量，生成防御/韧性对冲选项。"""
    levers: list[tuple[str, str, str, Mutator]] = [
        ("none", "不作对冲（维持基线）", "对照组：被动承受当前假设冲击", lambda g: None),
    ]
    nodes = {str(n["id"]): n for n in case.graph.get("nodes") or []}
    node = nodes.get(target_id) or {}

    if float(node.get("export_markets") or 0) > 0 or float(node.get("export_to_shock_share") or 0) > 0:
        cur_m = int(round(float(node.get("export_markets") or 6)))
        cur_s = float(node.get("export_to_shock_share") or 0.3)
        new_m = min(40, max(cur_m + 2, int(round(cur_m * 1.5))))
        new_s = max(0.05, round(cur_s * 0.7, 3))

        def _diversify(g: dict[str, Any], tid: str = target_id, nm: int = new_m, ns: float = new_s) -> None:
            for n in g["nodes"]:
                if str(n["id"]) == tid:
                    if "export_markets" in n:
                        n["export_markets"] = nm
                    if "export_to_shock_share" in n:
                        n["export_to_shock_share"] = ns

        levers.append((
            "diversify_markets",
            f"多元化分散市场（市场 {cur_m}→{new_m}，集中度 {cur_s:g}→{new_s:g}）",
            "扩宽替代买方池、压低单一受冲击市场依赖度，加厚 market_access 缓冲",
            _diversify,
        ))

    if float(node.get("fixed_cost_share") or 0) > 0.1:
        cur_fc = float(node["fixed_cost_share"])
        new_fc = max(0.05, round(cur_fc * 0.7, 3))

        def _flex_cost(g: dict[str, Any], tid: str = target_id, val: float = new_fc) -> None:
            for n in g["nodes"]:
                if str(n["id"]) == tid:
                    n["fixed_cost_share"] = val

        levers.append((
            "reduce_rigidity",
            f"压降固定成本/财政刚性（fixed_cost_share {cur_fc:g}→{new_fc:g}）",
            "通过财政缓冲、弹性产能或可变成本改造削弱亏损放大倍数",
            _flex_cost,
        ))

    if float(node.get("stock_days") or 0) > 0 or float(node.get("buffer_days") or 0) > 0:
        field_k = "stock_days" if float(node.get("stock_days") or 0) > 0 else "buffer_days"
        cur_d = int(round(float(node[field_k])))
        new_d = min(365, max(cur_d + 15, int(round(cur_d * 1.5))))

        def _stockpile(g: dict[str, Any], tid: str = target_id, fk: str = field_k, val: int = new_d) -> None:
            for n in g["nodes"]:
                if str(n["id"]) == tid:
                    n[fk] = val

        levers.append((
            "expand_stockpile",
            f"扩充战略储备（{field_k} {cur_d}→{new_d} 天）",
            "检验提高实物库存/缓冲天数在本通道下是真护盾还是惰性投入",
            _stockpile,
        ))

    if node.get("self_sufficiency") is not None and float(node.get("self_sufficiency") or 0) < 0.9:
        cur_ss = float(node.get("self_sufficiency") or 0)
        ss_caliber = str(node.get("self_sufficiency_caliber") or "")
        _ss_short = {
            "crude_oil": "原油",
            "energy_fuel": "综合能源",
            "refined_and_parts": "精炼与关键备件",
            "tech_supply": "关键技术/芯片",
            "food_grain": "主粮",
            "kinetic_facility": "本土抗毁产能",
            "judgment": "综合判断",
        }
        if ss_caliber == "kinetic_facility":
            # 物理护栏 1：本土设施直接遭动能轰炸时，现实中无法一键拉高国产替代，
            # 仅保守模拟分散地下化与战时抢修对本土留存供给的小幅托底（上限 0.85，步幅 +0.08）。
            if cur_ss < 0.85:
                new_ss = min(0.85, round(cur_ss + 0.08, 2))

                def _kinetic_harden(g: dict[str, Any], tid: str = target_id, val: float = new_ss) -> None:
                    for n in g["nodes"]:
                        if str(n["id"]) == tid:
                            n["self_sufficiency"] = val

                levers.append((
                    "boost_self_sufficiency",
                    f"分散地下化与战时产能抢修（本土抗毁留存 {cur_ss:g}→{new_ss:g}）",
                    "本土设施直接遭袭时无法凭空扩产，仅保守模拟隐蔽分散与战时抢修保住本土供给留存",
                    _kinetic_harden,
                ))
        else:
            # 物理护栏 2：高自给区（>=0.80）受 1/(1-ss) 分母非线性放大影响，收窄步幅防数学奇点误导。
            step = 0.05 if cur_ss >= 0.80 else 0.20
            cap = 0.90 if cur_ss >= 0.80 else 0.95
            new_ss = min(cap, round(cur_ss + step, 2))
            if new_ss > cur_ss:
                cal_tag = f"[{_ss_short[ss_caliber]}]" if ss_caliber in _ss_short else ""

                def _self_suff(g: dict[str, Any], tid: str = target_id, val: float = new_ss) -> None:
                    for n in g["nodes"]:
                        if str(n["id"]) == tid:
                            n["self_sufficiency"] = val

                levers.append((
                    "boost_self_sufficiency",
                    f"提升国内自给与本土替代{cal_tag}（self_sufficiency {cur_ss:g}→{new_ss:g}）",
                    "通过本土产能或回收替代缩小对外敞口"
                    + ("（已触发高自给分母放大护栏，步幅收窄至 +0.05）" if cur_ss >= 0.80 else ""),
                    _self_suff,
                ))

    if float(node.get("approved_capacity_share") or 0) > 0:
        cur_ac = float(node["approved_capacity_share"])
        new_ac = min(0.95, round(cur_ac * 1.35, 3))

        def _approved_cap(g: dict[str, Any], tid: str = target_id, val: float = new_ac) -> None:
            for n in g["nodes"]:
                if str(n["id"]) == tid:
                    n["approved_capacity_share"] = val

        levers.append((
            "expand_compliant_cap",
            f"提前扩充合规/已批产能（approved_capacity_share {cur_ac:g}→{new_ac:g}）",
            "加厚准入审批与监管合规缓冲",
            _approved_cap,
        ))

    # 企业尺度专属防御护盾：去杠杆、增厚现金跑道、二供分流
    if not getattr(case.profile, "country_scale", False):
        if float(node.get("asset_multiplier") or 1.0) > 1.3:
            cur_am = float(node["asset_multiplier"])
            new_am = max(1.1, round(cur_am * 0.72, 2))

            def _deleverage(g: dict[str, Any], tid: str = target_id, val: float = new_am) -> None:
                for n in g["nodes"]:
                    if str(n["id"]) == tid:
                        n["asset_multiplier"] = val

            levers.append((
                "deleverage_balance_sheet",
                f"资产负债表去杠杆（asset_multiplier {cur_am:g}x→{new_am:g}x）",
                "通过增资扩股/债转股/剥离重资产压降权益乘数，直接削弱企业尺度敞口放大倍数",
                _deleverage,
            ))

        if float(node.get("cash_usd_bn") or 0) > 0 and float(node.get("daily_opex_usd_bn") or 0) > 0:
            cur_cash = float(node["cash_usd_bn"])
            cur_opex = float(node["daily_opex_usd_bn"])
            new_cash = round(cur_cash * 1.5, 3)
            new_opex = max(0.001, round(cur_opex * 0.85, 4))
            cur_rw = round(cur_cash / cur_opex, 1)
            new_rw = round(new_cash / new_opex, 1)

            def _boost_runway(
                g: dict[str, Any],
                tid: str = target_id,
                nc: float = new_cash,
                no: float = new_opex,
            ) -> None:
                for n in g["nodes"]:
                    if str(n["id"]) == tid:
                        n["cash_usd_bn"] = nc
                        n["daily_opex_usd_bn"] = no

            levers.append((
                "extend_cash_runway",
                f"增厚现金跑道（现金×1.5 & 降耗×0.85，跑道 {cur_rw:g}→{new_rw:g} 天）",
                "提前锁定银团授信/发债并压缩非必要日耗，对冲账期拉长与现金流挤兑",
                _boost_runway,
            ))

        if float(node.get("transit_import_share") or 0) > 0.45:
            cur_ts = float(node["transit_import_share"])
            new_ts = max(0.25, round(cur_ts * 0.6, 2))

            def _dual_source(g: dict[str, Any], tid: str = target_id, val: float = new_ts) -> None:
                for n in g["nodes"]:
                    if str(n["id"]) == tid:
                        n["transit_import_share"] = val

            levers.append((
                "dual_sourcing",
                f"引入二供分流单源依赖（单源占比 {cur_ts:.0%}→{new_ts:.0%}）",
                "认证备用供应商分流单一主供份额，直接放大库存对该断裂通道的有效覆盖天数",
                _dual_source,
            ))

    if float(node.get("commodity_import_share") or 0) > 0 or float(node.get("commodity_import_usd_bn") or 0) > 0:
        fk = "commodity_import_usd_bn" if float(node.get("commodity_import_usd_bn") or 0) > 0 else "commodity_import_share"
        cur_imp = float(node[fk])
        new_imp = round(cur_imp * 0.7, 4)

        def _cut_import_dep(g: dict[str, Any], tid: str = target_id, key: str = fk, val: float = new_imp) -> None:
            for n in g["nodes"]:
                if str(n["id"]) == tid:
                    n[key] = val

        levers.append((
            "cut_commodity_dep",
            f"节能/替代压降商品进口敞口（{fk} ×0.7）",
            "缩小高价大宗商品账单占 GDP 比重（参考 1979 日本节能降耗路径）",
            _cut_import_dep,
        ))

    return levers


def advise_policy(
    card_or_key: card_store.Card | str,
    *,
    initiator: str = "",
    target: str = "",
    stance: str = "both",
    model_key: str = "expectation",
    seeds: Sequence[int] = (0,),
    allow_fact: bool = False,
    check_robust: bool = True,
    feedback_cascade: bool = True,
) -> PolicyBrief:
    """生成攻防双向政策启发简报（含历史可迁移教训、攻防杠杆排序与两轮博弈矩阵）。"""
    if stance not in ("both", "offensive", "defensive"):
        raise ValueError(f"stance 必须是 both/offensive/defensive 之一，收到 {stance}")

    card = _resolve_card(card_or_key)
    case = case_mod.card_to_case(card)
    proto = tx.build(model_key)

    # 先跑同构推演与基线，确定默认发起方与核心目标
    sim_rep = analogue_sim.run_analogue_simulation(
        card,
        model_key=model_key,
        seeds=seeds,
        allow_fact=allow_fact,
        check_robust=check_robust,
    )
    labels = card.labels()
    ini_id = initiator.strip().upper() if initiator else card.epicenter
    if ini_id not in labels:
        raise KeyError(f"卡片 {card.key} 中不存在发起方 {ini_id}")

    if target:
        tgt_id = target.strip().upper()
        if tgt_id not in labels:
            raise KeyError(f"卡片 {card.key} 中不存在目标方 {tgt_id}")
    else:
        victims = [
            r for r in sim_rep.baseline_rows
            if r["id"] != ini_id and r["id"] != card.epicenter and float(r.get("damage_pct", 0.0)) > 0
        ]
        if victims:
            tgt_id = str(victims[0]["id"])
        else:
            other = [a.id for a in card.actors if a.id != ini_id]
            tgt_id = other[0] if other else ini_id

    diag = exposure.diagnose_target(
        card, tgt_id, model_key=model_key, seeds=seeds, allow_fact=allow_fact, check_robust=check_robust
    )
    base_eval = _eval_graph(
        card, case, case.graph, ini_id, tgt_id, model_key, seeds=seeds, feedback_cascade=feedback_cascade
    )

    # ---- 1. 历史可迁移教训（前提成立 + 锚点稳健双筛） ----
    all_lessons = lesson_mod.transferable_lessons(card, check_robust=check_robust)
    usable_lessons = tuple(item for item in all_lessons if item.usable)
    rejected_lessons = tuple(item for item in all_lessons if not item.usable)

    # ---- 2. 主动/攻势杠杆评估 ----
    off_specs = _build_offensive_levers(card, case, ini_id, tgt_id, diag)
    off_options: list[PolicyOption] = []
    off_mutators: dict[str, tuple[str, Mutator]] = {}
    for key, label, mech, fn in off_specs:
        g = copy.deepcopy(case.graph)
        fn(g)
        ev = _eval_graph(
            card, case, g, ini_id, tgt_id, model_key, seeds=seeds, feedback_cascade=feedback_cascade
        )
        t_delta = round(ev["target_damage"] - base_eval["target_damage"], 2)
        b_delta = round(ev["blowback_pct"] - base_eval["blowback_pct"], 2)
        c_delta = round(ev["collateral_avg_pp"] - base_eval["collateral_avg_pp"], 2)
        off_options.append(
            PolicyOption(
                key=key,
                side="offensive",
                label=label,
                mechanism=mech,
                target_damage=ev["target_damage"],
                target_delta_pp=t_delta,
                self_blowback_pct=ev["blowback_pct"],
                self_blowback_delta_pp=b_delta,
                collateral_max_node=ev["collateral_max_node"],
                collateral_max_pp=ev["collateral_max_pp"],
                collateral_delta_pp=c_delta,
                saturated=ev["saturated"],
                effective=(key != "base" and abs(t_delta) >= FLAT_GAP),
            )
        )
        off_mutators[key] = (label, fn)

    # ---- 3. 防御/韧性杠杆评估 ----
    def_specs = _build_defensive_levers(case, tgt_id)
    def_options: list[PolicyOption] = []
    def_mutators: dict[str, tuple[str, Mutator]] = {}
    for key, label, mech, fn in def_specs:
        g = copy.deepcopy(case.graph)
        fn(g)
        ev = _eval_graph(
            card, case, g, ini_id, tgt_id, model_key, seeds=seeds, feedback_cascade=feedback_cascade
        )
        t_delta = round(ev["target_damage"] - base_eval["target_damage"], 2)
        b_delta = round(ev["blowback_pct"] - base_eval["blowback_pct"], 2)
        c_delta = round(ev["collateral_avg_pp"] - base_eval["collateral_avg_pp"], 2)
        def_options.append(
            PolicyOption(
                key=key,
                side="defensive",
                label=label,
                mechanism=mech,
                target_damage=ev["target_damage"],
                target_delta_pp=t_delta,
                self_blowback_pct=ev["blowback_pct"],
                self_blowback_delta_pp=b_delta,
                collateral_max_node=ev["collateral_max_node"],
                collateral_max_pp=ev["collateral_max_pp"],
                collateral_delta_pp=c_delta,
                saturated=ev["saturated"],
                effective=(key != "none" and t_delta <= -FLAT_GAP),
            )
        )
        def_mutators[key] = (label, fn)

    # ---- 4. 两轮博弈矩阵（前 3 攻方方案 × 前 3 守方对冲） ----
    non_base_off = sorted(
        [o for o in off_options if o.key != "base"],
        key=lambda o: (-abs(o.target_delta_pp), o.key),
    )
    chosen_moves = ["base"] + [o.key for o in non_base_off[:2]]

    non_base_def = sorted(
        [o for o in def_options if o.key != "none"],
        key=lambda o: (o.target_delta_pp, o.key),
    )
    chosen_counters = ["none"] + [o.key for o in non_base_def[:2]]

    matrix_cells: list[MatrixCell] = []
    for m_key in chosen_moves:
        m_label, m_fn = off_mutators[m_key]
        for c_key in chosen_counters:
            c_label, c_fn = def_mutators[c_key]
            g = copy.deepcopy(case.graph)
            m_fn(g)
            c_fn(g)
            ev = _eval_graph(
                card, case, g, ini_id, tgt_id, model_key, seeds=seeds, feedback_cascade=feedback_cascade
            )
            matrix_cells.append(
                MatrixCell(
                    move_key=m_key,
                    move_label=m_label,
                    counter_key=c_key,
                    counter_label=c_label,
                    target_damage=ev["target_damage"],
                    net_delta_pp=round(ev["target_damage"] - base_eval["target_damage"], 2),
                    self_blowback_pct=ev["blowback_pct"],
                    collateral_max_node=ev["collateral_max_node"],
                    collateral_max_pp=ev["collateral_max_pp"],
                    saturated=ev["saturated"],
                )
            )

    # ---- 5. 提炼攻防政策启发与红线警告 ----
    inspirations: list[str] = []
    cautions: list[str] = []

    best_off = max(
        (o for o in off_options if o.key != "base" and o.target_delta_pp > 0),
        key=lambda o: o.target_delta_pp,
        default=None,
    )
    if best_off and stance in ("both", "offensive"):
        if best_off.effective:
            inspirations.append(
                f"【主动/攻势启发】对 {labels[tgt_id]} 边际效应最大的杠杆是「{best_off.label}」"
                f"（目标损害 {best_off.target_delta_pp:+.1f}pp）；但需同步评估第三方最高误伤"
                f"（{best_off.collateral_max_node} {best_off.collateral_max_pp:.1f}%）"
                + (
                    f"与本方出口卫星账反噬（{best_off.self_blowback_pct:.1f}%，{best_off.self_blowback_delta_pp:+.1f}pp）。"
                    if best_off.self_blowback_pct > 0
                    else "。"
                )
            )
        else:
            inspirations.append(
                f"【主动/攻势启发】单项加码杠杆均未跨过 5pp 有效门槛（最大仅 {best_off.target_delta_pp:+.1f}pp）："
                "单纯提高既有通道强度边际收益有限，需评估结构性通道或跨工具协同。"
            )

    best_def = min(
        (o for o in def_options if o.key != "none"),
        key=lambda o: o.target_delta_pp,
        default=None,
    )
    inert_defs = [o for o in def_options if o.key != "none" and abs(o.target_delta_pp) < 1.0]
    if best_def and stance in ("both", "defensive"):
        if best_def.effective:
            inspirations.append(
                f"【防御/韧性启发】对 {labels[tgt_id]} 最高杠杆护盾是「{best_def.label}」"
                f"（单招压低损害 {best_def.target_delta_pp:+.1f}pp，跨过 5pp 显著门槛）。"
            )
        else:
            inspirations.append(
                f"【防御/韧性启发】单一内部保护变量调整幅度有限（最优项仅 {best_def.target_delta_pp:+.1f}pp），"
                "防御重点应转向外部替代通道建设或外交降级。"
            )
    if inert_defs and stance in ("both", "defensive"):
        names = "、".join(o.label.split("（")[0] for o in inert_defs)
        inspirations.append(
            f"【防白忙活提示】在本通道下「{names}」属于惰性防御（变化 < 1pp），投入资源优先级应排后。"
        )

    # 两轮博弈洞察：优先拿「最强加码攻势 × 最强守方护盾」对撞，看加码会不会被守方对冲掉
    if len(chosen_moves) >= 2 and len(chosen_counters) >= 2:
        escalate_moves = [
            o for o in off_options
            if o.key in chosen_moves and o.key != "base" and o.target_delta_pp > 0
        ]
        top_m = (
            max(escalate_moves, key=lambda o: o.target_delta_pp).key
            if escalate_moves
            else chosen_moves[1]
        )
        top_c = chosen_counters[1]
        cell_mc = next(
            (c for c in matrix_cells if c.move_key == top_m and c.counter_key == top_c),
            None,
        )
        if cell_mc is not None:
            if cell_mc.net_delta_pp <= -FLAT_GAP:
                inspirations.append(
                    f"【两轮博弈判断】守方护盾占优：即便发起方动用「{cell_mc.move_label.split('（')[0]}」，"
                    f"守方以「{cell_mc.counter_label.split('（')[0]}」对冲后，净损害仍比基线低 {abs(cell_mc.net_delta_pp):.1f}pp。"
                )
            elif cell_mc.net_delta_pp >= FLAT_GAP:
                inspirations.append(
                    f"【两轮博弈判断】攻势杠杆较难单点对冲：即使守方启用「{cell_mc.counter_label.split('（')[0]}」，"
                    f"目标净损害仍高于基线 {cell_mc.net_delta_pp:+.1f}pp，守方需多维度组合防线。"
                )
            else:
                inspirations.append(
                    f"【两轮博弈判断】进入相互抵消区：「{cell_mc.move_label.split('（')[0]}」与"
                    f"「{cell_mc.counter_label.split('（')[0]}」对撞后净差额仅 {cell_mc.net_delta_pp:+.1f}pp（<5pp 噪声带），"
                    "易演变为高成本内耗。"
                )

    if usable_lessons:
        inspirations.append(
            f"【历史同构启发】共有 {len(usable_lessons)} 条前提成立且锚点稳健的历史政策教训可直接参照"
            f"（如《{usable_lessons[0].source_label[:16]}》：{usable_lessons[0].claim}）。"
        )

    if sim_rep.fact_gate:
        cautions.append(f"事实闸提醒：{'；'.join(sim_rep.fact_gate)}（本简报用于政策启发，不作事实预测）。")
    if sim_rep.star_center:
        cautions.append(f"卡片为星型拓扑（中心 `{sim_rep.star_center}`），未覆盖二跳间接供应链反噬。")
    if base_eval["blowback_pct"] > 0:
        gdp_note = (
            f" / 折合实体口径 -{base_eval['blowback_gdp_pct']:.3f}%"
            if base_eval["blowback_gdp_pct"] > 0
            else ""
        )
        if feedback_cascade and base_eval["feedback_edge_count"] > 0:
            cautions.append(
                f"已启用定向反向需求回流通道（{base_eval['feedback_edge_count']} 条平行有向边，不覆盖正向边）："
                f"发起方出口/渠道收入反噬 -{base_eval['blowback_pct']:.1f}%{gdp_note}；"
                "若需捕捉更多盟友/上游厂商的二次反噬，可在卡片补充对应 `type: demand_loss` 有向边。"
            )
        else:
            cautions.append(
                f"发起方存在已登记出口收入卫星账反噬（基线 -{base_eval['blowback_pct']:.1f}%{gdp_note}），"
                "当前未开启双向需求回流级联（`feedback_cascade=False`），开启后可同步追踪二阶需求传染。"
            )
    anchor = ledger.classify_damage_anchor(
        sim_rep.baseline_rows,
        shock_target=str(card.epicenter or ini_id),
        country_scale=bool(getattr(case.profile, "country_scale", True)),
        step_days=getattr(case, "step_days", None),
    )
    if anchor.tier == "unanchored_index":
        cautions.append(f"物理量纲口径：{anchor.badge}——{anchor.human_summary}")

    if any(c.saturated for c in matrix_cells):
        cautions.append("两轮矩阵中部分高压组合触及利润率下限封顶（saturated），该格绝对值不再区分强弱。")

    tgt_node = next((n for n in case.graph.get("nodes") or [] if str(n.get("id")) == tgt_id), None) or {}
    tgt_ss_cal = str(tgt_node.get("self_sufficiency_caliber") or "")
    tgt_ss_val = float(tgt_node.get("self_sufficiency") or 0.0) if tgt_node.get("self_sufficiency") is not None else None
    if tgt_ss_cal == "kinetic_facility":
        cautions.append(
            f"自给率口径护栏：`{tgt_id}` 已标明 `self_sufficiency_caliber=kinetic_facility`（本土设施直接遭袭后的抗毁留存率），"
            "已禁用「一键拉高国产替代」模板，仅保留保守的分散隐蔽与战时抢修上限（+0.08）。"
        )
    elif tgt_ss_cal:
        cal_desc = card_store.SELF_SUFFICIENCY_CALIBERS.get(tgt_ss_cal, tgt_ss_cal)
        cautions.append(f"自给率口径声明：`{tgt_id}` 的 `self_sufficiency` 锚定为 `{tgt_ss_cal}`（{cal_desc}）。")
    if tgt_ss_val is not None and tgt_ss_val >= 0.80 and tgt_ss_cal != "kinetic_facility":
        cautions.append(
            f"高自给分母放大护栏：`{tgt_id}` 基线自给率已达 {tgt_ss_val:.0%}，"
            "受有效缓冲公式 `库存 ÷ (1 - 自给率)` 分母非线性放大影响，政策测试已自动收窄步幅至 +0.05（上限 0.90）。"
        )

    return PolicyBrief(
        card_key=card.key,
        card_label=card.label,
        stance=stance,
        initiator_id=ini_id,
        initiator_label=labels[ini_id],
        target_id=tgt_id,
        target_label=labels[tgt_id],
        model_key=model_key,
        model_label=proto.label,
        fact_gate=sim_rep.fact_gate,
        allow_fact=allow_fact,
        star_center=sim_rep.star_center or "",
        baseline_target_damage=base_eval["target_damage"],
        baseline_blowback_pct=base_eval["blowback_pct"],
        baseline_collateral_max_node=base_eval["collateral_max_node"],
        baseline_collateral_max_pp=base_eval["collateral_max_pp"],
        sim_status=sim_rep.summary_status,
        credible_anchor_count=len(sim_rep.credible_anchors),
        total_anchor_count=len(sim_rep.anchors),
        usable_lessons=usable_lessons,
        rejected_lessons=rejected_lessons,
        offensive_options=tuple(off_options),
        defensive_options=tuple(def_options),
        matrix_moves=tuple(chosen_moves),
        matrix_counters=tuple(chosen_counters),
        matrix_cells=tuple(matrix_cells),
        inspirations=tuple(inspirations),
        cautions=tuple(cautions),
        feedback_cascade=feedback_cascade,
        baseline_blowback_gdp_pct=base_eval["blowback_gdp_pct"],
        feedback_edge_count=base_eval["feedback_edge_count"],
        anchor_tier=anchor.tier,
        anchor_badge=anchor.badge,
        anchor_summary=anchor.human_summary,
    )


def simulate_custom_two_turn(
    graph_data: dict[str, Any],
    profile: Any,
    *,
    epicenter: str,
    initiator: str,
    target: str,
    steps: int = 6,
    step_days: int = 365,
    model_key: str = "expectation",
    seed: int = 0,
    feedback_cascade: bool = True,
    control_scale: float = 1.0,
    price_scale: float = 1.0,
    plug_transshipment: bool = False,
    diversify_boost: float = 0.0,
    rigidity_cut: float = 0.0,
    stock_scale: float = 1.0,
    self_suff_add: float = 0.0,
    leverage_cut: float = 0.0,
    cash_scale: float = 1.0,
    single_source_cut: float = 0.0,
) -> dict[str, Any]:
    """实时自定义两轮攻防沙盘推演（适用于任意卡片或用户手动修改后的内存图谱）。

    第一拍（攻方动作）：调整发起方 control、价格冲击倍数、封堵目标替代/转单边；
    第二拍（守方对冲）：多元市场分散、压降固定成本刚性、扩充战略储备、提升国内自给率。
    同步返回「基线」「仅第一拍」「第一拍+第二拍」以及「单向 vs 双向需求回流」对比表。
    """

    def _run_once(g: dict[str, Any], *, fb: bool) -> tuple[dict[str, dict[str, Any]], int]:
        m = StrategicSandboxModel(
            g,
            profile,
            shock_target=epicenter,
            seed=seed,
            transmission_key=model_key,
            step_days=step_days,
            feedback_cascade=fb,
        )
        m.run(steps)
        return {str(r["id"]): r for r in m.damage_report()}, len(m.feedback_edges)

    def _apply_offense(g: dict[str, Any]) -> None:
        if abs(control_scale - 1.0) > 1e-6:
            for n in g.get("nodes") or []:
                if str(n.get("id")) == initiator:
                    cur = float(n.get("control") or n.get("power") or 50.0)
                    n["control"] = max(1.0, min(100.0, round(cur * control_scale, 1)))
        if abs(price_scale - 1.0) > 1e-6:
            ps = g.get("price_shock")
            if isinstance(ps, dict) and float(ps.get("multiple") or 0.0) > 1.0:
                ps["multiple"] = max(1.05, round(float(ps["multiple"]) * price_scale, 2))
        if plug_transshipment:
            for e in g.get("edges") or []:
                if str(e.get("type") or "") in ("substitute", "competition") and target in (
                    str(e.get("source")),
                    str(e.get("target")),
                ):
                    e["embargo"] = True
                    e["weight"] = max(1.0, round(float(e.get("weight") or 5.0) * 0.3, 1))

    def _apply_defense(g: dict[str, Any]) -> None:
        for n in g.get("nodes") or []:
            if str(n.get("id")) != target:
                continue
            if diversify_boost > 0.0:
                if float(n.get("export_markets") or 0) > 0:
                    cur_m = int(round(float(n["export_markets"])))
                    n["export_markets"] = min(40, int(round(cur_m * (1.0 + diversify_boost))))
                if float(n.get("export_to_shock_share") or 0) > 0:
                    cur_s = float(n["export_to_shock_share"])
                    n["export_to_shock_share"] = max(0.05, round(cur_s * max(0.2, 1.0 - diversify_boost * 0.6), 3))
            if rigidity_cut > 0.0 and float(n.get("fixed_cost_share") or 0) > 0:
                n["fixed_cost_share"] = max(0.05, round(float(n["fixed_cost_share"]) * (1.0 - rigidity_cut), 3))
            if abs(stock_scale - 1.0) > 1e-6:
                fk = "stock_days" if float(n.get("stock_days") or 0) > 0 else "buffer_days"
                if float(n.get(fk) or 0) > 0:
                    n[fk] = min(365, max(1, int(round(float(n[fk]) * stock_scale))))
            if self_suff_add > 0.0 and n.get("self_sufficiency") is not None:
                n["self_sufficiency"] = min(0.95, round(float(n.get("self_sufficiency") or 0.0) + self_suff_add, 2))
            if leverage_cut > 0.0 and float(n.get("asset_multiplier") or 1.0) > 1.0:
                n["asset_multiplier"] = max(1.0, round(float(n["asset_multiplier"]) * (1.0 - leverage_cut), 2))
            if abs(cash_scale - 1.0) > 1e-6 and float(n.get("cash_usd_bn") or 0.0) > 0:
                n["cash_usd_bn"] = max(0.05, round(float(n["cash_usd_bn"]) * cash_scale, 3))
            if single_source_cut > 0.0 and float(n.get("transit_import_share") or 0.0) > 0:
                n["transit_import_share"] = max(
                    0.15, round(float(n["transit_import_share"]) * (1.0 - single_source_cut), 2)
                )

    base_graph = copy.deepcopy(graph_data)
    off_graph = copy.deepcopy(graph_data)
    _apply_offense(off_graph)
    both_graph = copy.deepcopy(off_graph)
    _apply_defense(both_graph)

    base_rows, fb_count = _run_once(base_graph, fb=feedback_cascade)
    off_rows, _ = _run_once(off_graph, fb=feedback_cascade)
    both_rows, _ = _run_once(both_graph, fb=feedback_cascade)
    oneway_both_rows, _ = _run_once(both_graph, fb=False)

    def _summarize(rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
        tgt = rows.get(target) or {}
        ini = rows.get(initiator) or {}
        bystanders = [
            r for nid, r in rows.items() if nid not in (initiator, target, epicenter)
        ]
        worst_by = max(bystanders, key=lambda r: (float(r.get("damage_pct", 0.0)), str(r["id"]))) if bystanders else None
        return {
            "target_damage": round(float(tgt.get("damage_pct", 0.0)), 2),
            "target_saturated": bool(tgt.get("saturated", False)),
            "initiator_blowback_rev": round(float(ini.get("feedback_rev_pct", 0.0)), 2),
            "initiator_blowback_gdp": round(float(ini.get("feedback_pct", 0.0)), 3),
            "collateral_max_node": str(worst_by["entity"]) if worst_by else "无",
            "collateral_max_pp": round(float(worst_by.get("damage_pct", 0.0)), 2) if worst_by else 0.0,
        }

    s_base = _summarize(base_rows)
    s_off = _summarize(off_rows)
    s_both = _summarize(both_rows)
    s_oneway = _summarize(oneway_both_rows)

    comparison_rows: list[dict[str, Any]] = []
    for nid, row in sorted(both_rows.items(), key=lambda kv: (-float(kv[1].get("damage_pct", 0.0)), kv[0])):
        b_dmg = float((base_rows.get(nid) or {}).get("damage_pct", 0.0))
        o_dmg = float((off_rows.get(nid) or {}).get("damage_pct", 0.0))
        f_dmg = float(row.get("damage_pct", 0.0))
        fb_rev = float(row.get("feedback_rev_pct", 0.0))
        fb_gdp = float(row.get("feedback_pct", 0.0))
        comparison_rows.append(
            {
                "实体": f"{row['entity']} ({nid})",
                "基线受损%": f"{b_dmg:.1f}%",
                "第一拍攻势后%": f"{o_dmg:.1f}%",
                "第二拍对冲后%": f"{f_dmg:.1f}%" + (" ⚠封顶" if row.get("saturated") else ""),
                "净变化": f"{f_dmg - b_dmg:+.1f}pp",
                "反向需求回流": (f"收入-{fb_rev:.1f}% / 实体-{fb_gdp:.2f}%" if (fb_rev > 0 or fb_gdp > 0) else "—"),
                "状态": str(row.get("status", "")),
            }
        )

    return {
        "feedback_cascade": feedback_cascade,
        "feedback_edge_count": fb_count,
        "baseline": s_base,
        "after_offense": s_off,
        "after_counter": s_both,
        "oneway_after_counter": s_oneway,
        "rows": comparison_rows,
    }


def to_context_dict(brief: PolicyBrief) -> dict[str, Any]:
    """压成 JSON 只读摘要，供璇玑参谋与 CLI ``--json`` 引用。"""
    return {
        "card_key": brief.card_key,
        "stance": brief.stance,
        "initiator": brief.initiator_id,
        "target": brief.target_id,
        "baseline_target_damage": brief.baseline_target_damage,
        "baseline_blowback_pct": brief.baseline_blowback_pct,
        "baseline_blowback_gdp_pct": brief.baseline_blowback_gdp_pct,
        "feedback_cascade": brief.feedback_cascade,
        "feedback_edge_count": brief.feedback_edge_count,
        "usable_lessons": [
            {
                "source": item.source_label,
                "claim": item.claim,
                "holds_when": item.holds_when,
                "model_verdict": item.model_verdict,
            }
            for item in brief.usable_lessons[:5]
        ],
        "effective_offensive": [
            {
                "label": o.label,
                "target_delta_pp": o.target_delta_pp,
                "blowback_pct": o.self_blowback_pct,
                "collateral_max": f"{o.collateral_max_node}:{o.collateral_max_pp}%",
            }
            for o in brief.offensive_options
            if o.effective
        ],
        "effective_defensive": [
            {"label": o.label, "target_delta_pp": o.target_delta_pp}
            for o in brief.defensive_options
            if o.effective
        ],
        "inspirations": list(brief.inspirations),
        "cautions": list(brief.cautions),
    }


def format_markdown(brief: PolicyBrief) -> str:
    """渲染攻防双向政策参谋启发简报。"""
    stance_zh = {"both": "攻防双视角 + 两轮博弈", "offensive": "主动/攻势视角", "defensive": "防御/韧性视角"}[brief.stance]
    metric_lbl = "结构脆弱度指数" if brief.anchor_tier == "unanchored_index" else "目标损害"
    anchor_line = (
        [f"- 物理量纲口径：**{brief.anchor_badge}** — {brief.anchor_summary}"]
        if brief.anchor_badge
        else []
    )
    lines = [
        f"# 攻防政策参谋启发简报｜{brief.card_label}",
        "",
        f"- 场景卡：`{brief.card_key}` · 视角：**{stance_zh}** · 模型：`{brief.model_label}` · "
        f"双向需求回流级联：**{'开启' if brief.feedback_cascade else '关闭'}**（{brief.feedback_edge_count} 条平行有向边）",
        f"- 焦点主体：发起/施压侧 `{brief.initiator_id}`（{brief.initiator_label}） ⇄ 焦点受压侧 `{brief.target_id}`（{brief.target_label}）",
        *anchor_line,
        f"- 基线读数：{metric_lbl} **{brief.baseline_target_damage:.1f}%** · 发起方反噬 **-{brief.baseline_blowback_pct:.1f}%**"
        + (f"（实体口径 -{brief.baseline_blowback_gdp_pct:.3f}%）" if brief.baseline_blowback_gdp_pct > 0 else "")
        + f" · 第三方最高外溢 **{brief.baseline_collateral_max_node} {brief.baseline_collateral_max_pp:.1f}%** · "
        f"同构可引锚点 **{brief.credible_anchor_count}/{brief.total_anchor_count}**",
        "",
        "## 一、核心政策启发",
        "",
    ]
    for item in brief.inspirations:
        lines.append(f"- {item}")
    if brief.cautions:
        lines += ["", "### 参谋红线与边界提醒"]
        for c in brief.cautions:
            lines.append(f"- ⚠ {c}")

    if brief.stance in ("both", "offensive"):
        blowback_col = (
            "发起方反噬(回流级联)"
            if brief.feedback_cascade and brief.feedback_edge_count > 0
            else "发起方反噬(卫星账)"
        )
        lines += [
            "",
            f"## 二、主动 / 攻势政策杠杆对照（对 `{brief.target_id}` 效果 vs 反噬与误伤）",
            "",
            f"| 政策选项 | 目标损害% | 相对基线 | {blowback_col} | 第三方最高误伤 | 有效性(≥5pp) |",
            "| --- | ---: | ---: | ---: | --- | --- |",
        ]
        for o in brief.offensive_options:
            eff = "✅ 显著" if o.effective else ("基线" if o.key == "base" else "⚪ <5pp")
            sat = " ⚠封顶" if o.saturated else ""
            lines.append(
                f"| {o.label} | {o.target_damage:.1f}%{sat} | {o.target_delta_pp:+.1f}pp | "
                f"-{o.self_blowback_pct:.1f}% ({o.self_blowback_delta_pp:+.1f}) | "
                f"{o.collateral_max_node} {o.collateral_max_pp:.1f}% | {eff} |"
            )

    if brief.stance in ("both", "defensive"):
        lines += [
            "",
            f"## 三、防御 / 韧性政策护盾对照（`{brief.target_id}` 减损效果与惰性排雷）",
            "",
            "| 防御选项 | 目标损害% | 相对基线减损 | 判读(≥5pp) | 机制说明 |",
            "| --- | ---: | ---: | --- | --- |",
        ]
        for o in brief.defensive_options:
            eff = "✅ 高杠杆护盾" if o.effective else ("基线" if o.key == "none" else ("⚪ 惰性(<1pp)" if abs(o.target_delta_pp) < 1.0 else "🟡 温和"))
            lines.append(
                f"| {o.label} | {o.target_damage:.1f}% | {o.target_delta_pp:+.1f}pp | {eff} | {o.mechanism} |"
            )

    lines += [
        "",
        "## 四、两轮博弈矩阵（第一拍攻方方案 × 第二拍守方对冲 → 目标最终损害% / 净变化）",
        "",
    ]
    cell_map = {(c.move_key, c.counter_key): c for c in brief.matrix_cells}
    col_labels = [
        next(c.counter_label.split("（")[0] for c in brief.matrix_cells if c.counter_key == ck)
        for ck in brief.matrix_counters
    ]
    lines.append("| 第一拍攻方 \\\\ 第二拍守方 | " + " | ".join(col_labels) + " |")
    lines.append("| --- | " + " | ".join("---:" for _ in col_labels) + " |")
    for mk in brief.matrix_moves:
        row_label = next(c.move_label.split("（")[0] for c in brief.matrix_cells if c.move_key == mk)
        vals = []
        for ck in brief.matrix_counters:
            cell = cell_map[(mk, ck)]
            sat = "⚠" if cell.saturated else ""
            vals.append(f"**{cell.target_damage:.1f}%**{sat}（{cell.net_delta_pp:+.1f}pp）")
        lines.append(f"| {row_label} | " + " | ".join(vals) + " |")

    lines += ["", "## 五、经条件校验的历史可迁移政策教训（`lessons.yaml`）", ""]
    if brief.usable_lessons:
        lines.append("### ✅ 可直接启发本局（前提成立 + 锚点 ≥3/5 稳健）")
        for item in brief.usable_lessons[:6]:
            mh = f"{item.model_hits}/{item.model_total} {item.model_verdict}" if item.model_hits is not None else "未检"
            lines.append(
                f"- **《{item.source_label[:20]}》**（d={item.distance:.3f} · {mh}）：{item.claim}（前提 `{item.holds_when}` 成立）"
            )
    else:
        lines.append("- 同机制历史池中暂无同时满足「前提成立 + 锚点 ≥3/5」的可迁移教训。")

    if brief.rejected_lessons:
        lines += ["", "### ⚠ 已过滤的伪类比教训（前提不成立或来源锚点不稳，勿盲搬）"]
        for item in brief.rejected_lessons[:4]:
            why = "前提不成立" if not item.condition_holds else f"锚点不稳({item.model_hits}/{item.model_total})"
            lines.append(f"- 《{item.source_label[:18]}》[{why}]：{item.claim}（`{item.holds_when}`）")

    return "\n".join(lines).rstrip() + "\n"
