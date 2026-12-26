"""状态继承连环多回合兵棋引擎（State-Carrying Multi-Round Campaign Wargame）。

定位（第 4 层模块，零循环依赖）：
    将多张关联情景卡（例如 Round 1 美国 S.6088 芯片锁喉 → Round 2 中方关键矿产与重稀土反制
    → 可选 Round 3 关税/金融次生升级）串联为**状态继承的连续兵棋**：
      1. 严格遵守「发起方/震中与受害方分账红线」：某回合的震中节点（-30% 触发标记）绝不计为该回合受害失血，
         其自身代价只计入独立回流/卫星账；
      2. 上一回合受损节点在回合间隔按 ``carryover_decay``（默认 0.50，即 50% 创伤延续、50% 局部缓释）
         把残余受损带入下一回合，实算**复利累计脆弱度（Compound Damage）**并等比例压缩其下一回合的
         储备/现金/市场缓冲余量；
      3. 同步汇总跨回合的独立卫星出口账（美元/GDP 敞口）与双向需求回流账，给出谁在连环博弈中遭遇
         「双杀」、谁具备跨回合韧性、哪一回合的边际升级失衡的战略判读。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Sequence

from . import cards as card_store
from . import cases as case_mod
from . import export_loss
from . import ledger
from .engine import StrategicSandboxModel


@dataclass(frozen=True)
class RoundActorSnapshot:
    """单个节点在某一回合内的独立读数与状态继承明细。"""

    actor_id: str
    entity: str
    is_epicenter: bool
    carryover_in_pct: float  # 上一回合带入的残余承压（%）
    standalone_damage_pct: float  # 不带入状态时本回合单独受创（%）
    round_damage_pct: float  # 带入状态后本回合实算受创（%）
    compound_damage_pct: float  # 截至本回合的跨回合复利累计脆弱度（%）
    round_fb_rev_pct: float  # 本回合反向渠道收入回流（%）
    round_fb_gdp_pct: float  # 本回合反向回流折合 GDP（%）
    satellite_usd_bn: float  # 本回合独立卫星账美元损失（正数表示损失额，单位：十亿美元）
    buffer_kind: str
    buffer_days: float | None


@dataclass(frozen=True)
class RoundResult:
    """连环兵棋中单个回合的完整推演结果。"""

    round_index: int
    card_key: str
    card_label: str
    epicenter: str
    anchor_badge: str
    anchor_tier: str
    actors: tuple[RoundActorSnapshot, ...]
    satellite_rows: tuple[dict[str, Any], ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class CampaignActorSummary:
    """跨全部回合的节点总账（连环双杀 vs 单回合承压 vs 净受益）。"""

    actor_id: str
    entity: str
    per_round_damage: tuple[tuple[int, float | None], ...]  # (round_idx, damage% or None if epicenter)
    standalone_sum_pct: float
    compound_damage_pct: float
    carryover_amplification_pp: float  # 状态继承带来的额外放大（pp）
    total_fb_rev_pct: float
    total_fb_gdp_pct: float
    total_satellite_usd_bn: float
    hit_rounds: int
    trajectory_note: str


@dataclass(frozen=True)
class CampaignReport:
    """完整的多回合状态继承连环兵棋报告。"""

    title: str
    carryover_decay: float
    model_key: str
    rounds: tuple[RoundResult, ...]
    actor_summaries: tuple[CampaignActorSummary, ...]
    insights: tuple[str, ...]
    cautions: tuple[str, ...]


def _resolve_card(card_or_key: card_store.Card | str) -> card_store.Card:
    if isinstance(card_or_key, card_store.Card):
        return card_or_key
    all_cards, _ = card_store.load_cards(include_draft=True)
    found = next((c for c in all_cards if c.key == str(card_or_key)), None)
    if found is None:
        raise KeyError(f"找不到情景卡：{card_or_key}")
    return found


def _apply_carryover_to_graph(
    base_graph: dict[str, Any],
    *,
    carried_stress: dict[str, float],
    epicenter: str,
) -> dict[str, Any]:
    """把上一回合继承的残余承压（0..0.75）写入本回合图谱副本（不修改震中自身触发口径）。"""
    g = copy.deepcopy(base_graph)
    for node in g.get("nodes") or []:
        nid = str(node.get("id") or "")
        if not nid or nid == epicenter:
            continue
        stress = max(0.0, min(0.75, float(carried_stress.get(nid, 0.0))))
        if stress <= 1e-4:
            continue
        resilience = max(0.35, 1.0 - stress)
        # 1) 压缩节点残余实力与储备缓冲余量（反映上轮消耗后库存/现金/替代空间变薄）
        if float(node.get("power") or 0.0) > 0:
            node["power"] = round(float(node["power"]) * resilience, 2)
        if float(node.get("stock_days") or 0.0) > 0:
            node["stock_days"] = max(5.0, round(float(node["stock_days"]) * resilience, 1))
        if float(node.get("reserve_months") or 0.0) > 0:
            node["reserve_months"] = max(0.5, round(float(node["reserve_months"]) * resilience, 2))
        if float(node.get("cash_usd_bn") or 0.0) > 0:
            node["cash_usd_bn"] = max(0.1, round(float(node["cash_usd_bn"]) * resilience, 3))
        if float(node.get("export_markets") or 0) > 1:
            node["export_markets"] = max(2, int(round(float(node["export_markets"]) * resilience)))
        if float(node.get("self_sufficiency") or 0.0) > 0.02:
            # 技术自给能力不会因短期冲击瞬间清零，仅按一半折损体现供应链扰动摩擦
            node["self_sufficiency"] = max(
                0.02, round(float(node["self_sufficiency"]) * (1.0 - 0.5 * stress), 3)
            )
    return g


def run_campaign(
    cards_or_keys: Sequence[card_store.Card | str],
    *,
    carryover_decay: float = 0.50,
    model_key: str = "expectation",
    title: str = "",
) -> CampaignReport:
    """运行多回合状态继承连环兵棋。

    Parameters
    ----------
    cards_or_keys:
        按时间顺序排列的 2 张及以上情景卡（支持 Card 对象或卡片 key）。
    carryover_decay:
        回合间状态继承系数（0.0 = 独立并排零继承；0.50 = 50% 上轮创伤带入下轮；1.0 = 100% 满额延续）。
    model_key:
        传导模型，默认 ``expectation``（去随机期望值）。
    """
    if len(cards_or_keys) < 2:
        raise ValueError("连环多回合兵棋至少需要 2 张情景卡。")
    decay = max(0.0, min(1.0, float(carryover_decay)))
    resolved = [_resolve_card(c) for c in cards_or_keys]
    camp_title = title.strip() or " → ".join(c.label.split("（")[0] for c in resolved)

    # 追踪每个参与方的跨回合状态
    carried_stress: dict[str, float] = {}  # 带入下一回合的残余承压比例（0..0.75）
    compound_intact: dict[str, float] = {}  # 截至当前保留的完好度 ∏(1 - d_r)
    standalone_intact: dict[str, float] = {}  # 若不继承状态时的基线完好度
    entity_names: dict[str, str] = {}
    per_round_map: dict[str, list[tuple[int, float | None]]] = {}
    fb_rev_total: dict[str, float] = {}
    fb_gdp_total: dict[str, float] = {}
    sat_usd_total: dict[str, float] = {}
    hit_counts: dict[str, int] = {}

    round_results: list[RoundResult] = []

    for r_idx, card in enumerate(resolved, start=1):
        case = case_mod.card_to_case(card)
        profile = case.profile
        base_graph = copy.deepcopy(case.graph)
        epicenter = str(case.epicenter or "")

        # 1) 独立基线（无继承对照，用来剥离“状态继承额外放大了多少 pp”）
        m_plain = StrategicSandboxModel(
            copy.deepcopy(base_graph),
            profile,
            shock_target=epicenter,
            seed=0,
            transmission_key=model_key,
            step_days=case.step_days,
            feedback_cascade=True,
        )
        m_plain.run(case.steps)
        plain_rows = {str(r["id"]): r for r in m_plain.damage_report()}

        # 2) 带入上回合状态后的本回合实算
        carried_graph = _apply_carryover_to_graph(
            base_graph,
            carried_stress=carried_stress,
            epicenter=epicenter,
        )
        m_live = StrategicSandboxModel(
            carried_graph,
            profile,
            shock_target=epicenter,
            seed=0,
            transmission_key=model_key,
            step_days=case.step_days,
            feedback_cascade=True,
        )
        m_live.run(case.steps)
        live_rows_list = m_live.damage_report()
        live_rows = {str(r["id"]): r for r in live_rows_list}
        anchor = ledger.classify_damage_anchor(
            live_rows_list,
            shock_target=epicenter,
            country_scale=bool(profile.country_scale),
            step_days=case.step_days,
        )

        # 独立卫星账结算（双边受创出口额 = export_revenue_usd_bn × source_damage_pct%）
        sat_rows = export_loss.settle(card, live_rows) if card.export_loss else []
        sat_by_actor: dict[str, float] = {}
        for sr in sat_rows:
            tgt_id = str(sr.get("target") or "")
            rev_bn = float(sr.get("export_revenue_usd_bn") or 0.0)
            src_dmg = float(sr.get("source_damage_pct") or 0.0)
            usd = abs(rev_bn * src_dmg / 100.0)
            if tgt_id and usd > 0:
                sat_by_actor[tgt_id] = sat_by_actor.get(tgt_id, 0.0) + usd

        round_snaps: list[RoundActorSnapshot] = []
        next_stress = {k: v * decay for k, v in carried_stress.items()}

        for nid, row in live_rows.items():
            ent = str(row.get("entity") or nid)
            if nid not in entity_names:
                entity_names[nid] = ent
            is_epi = nid == epicenter
            carry_in = float(carried_stress.get(nid, 0.0)) * 100.0
            plain_dmg = 0.0 if is_epi else float((plain_rows.get(nid) or {}).get("damage_pct", 0.0))
            live_dmg = 0.0 if is_epi else float(row.get("damage_pct", 0.0))
            fb_rev = float(row.get("feedback_rev_pct", 0.0))
            fb_gdp = float(row.get("feedback_gdp_pct", 0.0))
            sat_usd = float(sat_by_actor.get(nid, 0.0))

            # 更新跨回合复利完好度（震中不计受害失血；净受益节点 damage_pct < 0 可部分修复）
            prev_intact = compound_intact.get(nid, 1.0)
            prev_plain_intact = standalone_intact.get(nid, 1.0)
            if not is_epi:
                eff_frac = max(-0.30, min(0.95, live_dmg / 100.0))
                plain_frac = max(-0.30, min(0.95, plain_dmg / 100.0))
                new_intact = max(0.05, min(1.30, prev_intact * (1.0 - eff_frac)))
                new_plain_intact = max(0.05, min(1.30, prev_plain_intact * (1.0 - plain_frac)))
                compound_intact[nid] = new_intact
                standalone_intact[nid] = new_plain_intact
                if live_dmg >= 5.0:
                    hit_counts[nid] = hit_counts.get(nid, 0) + 1
                # 带入下一回合的残余承压：本回合受创按 decay 折算叠加已有残余
                if live_dmg > 0.0:
                    next_stress[nid] = min(0.75, next_stress.get(nid, 0.0) + (live_dmg / 100.0) * decay)
            else:
                compound_intact.setdefault(nid, prev_intact)
                standalone_intact.setdefault(nid, prev_plain_intact)

            comp_pct = round((1.0 - compound_intact[nid]) * 100.0, 2)
            per_round_map.setdefault(nid, []).append((r_idx, None if is_epi else round(live_dmg, 2)))
            fb_rev_total[nid] = fb_rev_total.get(nid, 0.0) + fb_rev
            fb_gdp_total[nid] = fb_gdp_total.get(nid, 0.0) + fb_gdp
            sat_usd_total[nid] = sat_usd_total.get(nid, 0.0) + sat_usd

            ag = m_live.agents.get(nid)
            buf = (ag.buffer_used if ag is not None else None) or {}
            b_kind = str(buf.get("kind") or "")
            b_days = float(buf["days"]) if buf.get("days") is not None else None

            round_snaps.append(
                RoundActorSnapshot(
                    actor_id=nid,
                    entity=ent,
                    is_epicenter=is_epi,
                    carryover_in_pct=round(carry_in, 2),
                    standalone_damage_pct=round(plain_dmg, 2),
                    round_damage_pct=round(live_dmg, 2),
                    compound_damage_pct=comp_pct,
                    round_fb_rev_pct=round(fb_rev, 2),
                    round_fb_gdp_pct=round(fb_gdp, 4),
                    satellite_usd_bn=round(sat_usd, 2),
                    buffer_kind=b_kind,
                    buffer_days=round(b_days, 1) if b_days is not None else None,
                )
            )

        carried_stress = next_stress
        round_snaps.sort(key=lambda s: (s.is_epicenter, -s.round_damage_pct, s.actor_id))

        # 本回合要点
        r_notes: list[str] = []
        victims = [s for s in round_snaps if not s.is_epicenter and s.round_damage_pct > 0]
        if victims:
            top_v = victims[0]
            amp = top_v.round_damage_pct - top_v.standalone_damage_pct
            amp_txt = f"（其中状态继承额外放大 {amp:+.1f}pp）" if r_idx > 1 and abs(amp) >= 0.3 else ""
            r_notes.append(
                f"本回合最高承压：**{top_v.entity} (`{top_v.actor_id}`)** {top_v.round_damage_pct:.1f}%{amp_txt}"
            )
        if sat_rows:
            tot_usd = sum(
                abs(float(r.get("export_revenue_usd_bn") or 0.0) * float(r.get("source_damage_pct") or 0.0) / 100.0)
                for r in sat_rows
            )
            r_notes.append(f"本回合独立卫星出口账合计：**-{tot_usd * 10:.1f} 亿美元**")

        round_results.append(
            RoundResult(
                round_index=r_idx,
                card_key=card.key,
                card_label=card.label,
                epicenter=epicenter,
                anchor_badge=anchor.badge,
                anchor_tier=anchor.tier,
                actors=tuple(round_snaps),
                satellite_rows=tuple(sat_rows),
                notes=tuple(r_notes),
            )
        )

    # 汇总跨回合总账
    summaries: list[CampaignActorSummary] = []
    n_rounds = len(resolved)
    for nid, ent in entity_names.items():
        rmap = dict(per_round_map.get(nid, []))
        seq = tuple((i, rmap.get(i)) for i in range(1, n_rounds + 1))
        comp_dmg = round((1.0 - compound_intact.get(nid, 1.0)) * 100.0, 2)
        plain_comp = round((1.0 - standalone_intact.get(nid, 1.0)) * 100.0, 2)
        amp_pp = round(comp_dmg - plain_comp, 2)
        hits = hit_counts.get(nid, 0)
        tot_sat = round(sat_usd_total.get(nid, 0.0), 2)

        if hits >= 2:
            traj = f"连环双杀重灾区（连续 {hits} 回合承压，状态继承放大 {amp_pp:+.1f}pp）"
        elif comp_dmg < 0:
            traj = "跨回合转单/分流净受益方"
        elif any(v is None for _, v in seq) and hits >= 1:
            traj = "攻防互换核心方（先攻后守或先守后攻）"
        elif hits == 1:
            traj = "单回合显著承压"
        else:
            traj = "边缘低影响方"

        summaries.append(
            CampaignActorSummary(
                actor_id=nid,
                entity=ent,
                per_round_damage=seq,
                standalone_sum_pct=plain_comp,
                compound_damage_pct=comp_dmg,
                carryover_amplification_pp=amp_pp,
                total_fb_rev_pct=round(fb_rev_total.get(nid, 0.0), 2),
                total_fb_gdp_pct=round(fb_gdp_total.get(nid, 0.0), 4),
                total_satellite_usd_bn=tot_sat,
                hit_rounds=hits,
                trajectory_note=traj,
            )
        )
    summaries.sort(key=lambda s: (-s.compound_damage_pct, -s.total_satellite_usd_bn, s.actor_id))

    # 生成高层战略洞察
    insights: list[str] = []
    double_hit = [s for s in summaries if s.hit_rounds >= 2]
    if double_hit:
        top_dh = double_hit[0]
        names = "、".join(f"{s.entity.split('（')[0]}({s.compound_damage_pct:.1f}%)" for s in double_hit[:3])
        insights.append(
            f"【连环双杀预警】共有 {len(double_hit)} 个参与方在多回合中连续承压，累计复利最高为 {names}；"
            f"其中 **{top_dh.entity.split('（')[0]}** 因上回合缓冲消耗，状态继承额外放大了 **{top_dh.carryover_amplification_pp:+.1f}pp**。"
        )
    sat_ranked = sorted([s for s in summaries if s.total_satellite_usd_bn > 0], key=lambda x: -x.total_satellite_usd_bn)
    if len(sat_ranked) >= 2:
        a, b = sat_ranked[0], sat_ranked[-1]
        ratio = a.total_satellite_usd_bn / max(0.01, b.total_satellite_usd_bn)
        insights.append(
            f"【跨回合真金白银账】卫星出口账累计损失最高为 **{a.entity.split('（')[0]} (-{a.total_satellite_usd_bn * 10:.1f} 亿美元)**，"
            f"最低为 {b.entity.split('（')[0]} (-{b.total_satellite_usd_bn * 10:.1f} 亿美元)，非对称账单差距达 **{ratio:.1f} 倍**。"
        )
    gainers = [s for s in summaries if s.compound_damage_pct < 0]
    if gainers:
        g_txt = "、".join(f"{s.entity.split('（')[0]}({s.compound_damage_pct:+.1f}%)" for s in gainers[:3])
        insights.append(f"【跨回合避风港/捡漏方】{g_txt} 在连环博弈中实现结构性净收益。")

    cautions = (
        f"回合间状态继承系数 `carryover_decay = {decay:.0%}`（上轮未恢复创伤按此比例压缩下轮实力与缓冲余量）；调为 0% 即退化为独立并排对照。",
        "严格遵循「发起方/震中与受害方分账红线」：各回合震中（`—(震中)`）不计入该回合受害复利，只计入独立回流账与卫星美元账。",
        "跨回合复利脆弱度属无量纲结构压力合成指标（非真实 GDP 叠加），美元与 GDP 影响请以独立卫星账为准。",
    )

    return CampaignReport(
        title=camp_title,
        carryover_decay=decay,
        model_key=model_key,
        rounds=tuple(round_results),
        actor_summaries=tuple(summaries),
        insights=tuple(insights),
        cautions=cautions,
    )


def format_markdown(report: CampaignReport) -> str:
    """将连环多回合兵棋报告渲染为结构化 Markdown。"""
    lines: list[str] = [
        f"# 连环多回合状态继承兵棋简报｜{report.title}",
        "",
        f"- 回合数：**{len(report.rounds)} 回合** · 状态继承系数：`{report.carryover_decay:.0%}` · 传导模型：`{report.model_key}`",
        "",
        "## 一、核心跨回合战情洞察",
        "",
    ]
    for ins in report.insights:
        lines.append(f"- {ins}")
    lines.extend(["", "## 二、全参与方跨回合复利总账（含状态继承放大）", ""])
    r_headers = " | ".join(f"R{r.round_index}（震中 `{r.epicenter}`）" for r in report.rounds)
    lines.append(
        f"| 节点 | {r_headers} | 复利累计脆弱度 | 继承额外放大 | 卫星出口账(亿美元) | 轨迹判读 |"
    )
    seps = " | ".join("---:" for _ in report.rounds)
    lines.append(f"| --- | {seps} | ---: | ---: | ---: | --- |")
    for s in report.actor_summaries:
        r_cells = []
        for _, val in s.per_round_damage:
            if val is None:
                r_cells.append("*(震中/未入局)*")
            else:
                r_cells.append(f"{val:.1f}%")
        sat_txt = f"-{s.total_satellite_usd_bn * 10:.1f}" if s.total_satellite_usd_bn > 0 else "—"
        lines.append(
            f"| `{s.actor_id}` {s.entity.split('（')[0]} | {' | '.join(r_cells)} | "
            f"**{s.compound_damage_pct:.1f}%** | {s.carryover_amplification_pp:+.1f}pp | {sat_txt} | {s.trajectory_note} |"
        )
    lines.extend(["", "## 三、分回合明细", ""])
    for r in report.rounds:
        lines.append(f"### Round {r.round_index}：{r.card_label}（震中 `{r.epicenter}` · {r.anchor_badge}）")
        for n in r.notes:
            lines.append(f"- {n}")
        lines.append("")
    lines.extend(["## 四、模型边界与口径声明", ""])
    for c in report.cautions:
        lines.append(f"- ⚠ {c}")
    return "\n".join(lines) + "\n"
