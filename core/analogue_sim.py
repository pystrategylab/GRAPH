"""以历史同构为基础的推演闭环（Analogue-First Simulation Engine）。

本模块把分散在 ``analogue`` / ``prior`` / ``verdict`` / ``export_loss`` / 分支对照里的能力，
收敛成一条**推演前同构定位 → 先验体检 → 基准与先验双分支推演 → 四道闸门判据**的完整闭环：

1. **同构定位与可信锚点筛选（不跑仿真先做）**
   用静态机制坐标按工具家族分池找出同构并列带，并用锚点自身的 ``outcome_overlap`` 与
   5 模型命中率把并列带拆成「可引锚点」与「弱证据/不可用锚点」；候选池过薄（<5 例）时，
   附带只读跨类型对照（显式标注 ``research_only``，绝不进判据）。
2. **输入先验体检**
   对照同类历史参照组的结构画像（承接边普及率、缓冲中位、是否星型构造）与参数分布，
   点名出界或倍数偏离同类的字段。
3. **基准推演 + 同类先验对照推演（自动双分支）**
   当存在同类先验偏离时，自动在内存副本上把偏离字段夹回同类边界/中位（绝不写回卡片），
   同模型同种子重跑一遍，量化「采纳历史同类口径后，受损幅度差多少、前三名是否翻转」。
4. **四道闸门与综合可信度判据**
   合并事实闸（fact_gate）、价格发票限域（price_scope）、历史参照组可靠性闸（group_evidence）
   与极差闸（flat_gap），给出机器可读的推演结论与可迁移性摘要。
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

DEFAULT_SEEDS = tuple(range(30))


@dataclass(frozen=True)
class AnchorMember:
    """同构并列带中的单个历史锚点及其可信度分级。"""

    key: str
    label: str
    distance: float
    shock_type: str
    phenomenon: str
    instrument: str
    channel_mismatch: bool
    overlap_at_3: float | None
    overlap_label: str
    model_hits: int | None
    model_total: int | None
    model_verdict: str
    credible: bool
    actor_role: str = ""


@dataclass(frozen=True)
class PriorShift:
    """先验对照分支中发生的单条参数替换记录（仅用于对照，不写回卡片）。"""

    actor: str
    actor_label: str
    field_name: str
    before: float
    after: float
    reason: str


@dataclass(frozen=True)
class NodeComparison:
    """基准分支 vs 同类先验分支的逐节点对比。"""

    node_id: str
    label: str
    baseline_damage: float
    prior_damage: float
    delta_damage: float
    baseline_gain: float
    prior_gain: float
    delta_gain: float
    significant: bool


@dataclass(frozen=True)
class AnalogueSimReport:
    """一次以历史同构为基础的完整推演报告。"""

    card_key: str
    card_label: str
    status: str
    impact_kind: str
    phenomenon: str
    instrument: str
    model_key: str
    model_label: str
    steps: int
    step_days: int
    seeds: tuple[int, ...]
    fact_gate: tuple[str, ...]
    allow_fact: bool
    fingerprint: analogue.Fingerprint
    pool_n: int
    thin_pool: bool
    anchors: tuple[AnchorMember, ...]
    credible_anchors: tuple[AnchorMember, ...]
    weak_anchors: tuple[AnchorMember, ...]
    cross_type_refs: tuple[dict[str, Any], ...]
    group_evidence: prior.GroupEvidence
    structure_profile: prior.StructureProfile
    structure_warnings: tuple[str, ...]
    star_center: str | None
    prior_deviations: tuple[prior.PriorDeviation, ...]
    prior_warnings: tuple[str, ...]
    price_scope: dict[str, Any]
    baseline_rows: tuple[dict[str, Any], ...]
    baseline_verdict: dict[str, Any]
    prior_shifts: tuple[PriorShift, ...]
    prior_rows: tuple[dict[str, Any], ...]
    prior_verdict: dict[str, Any] | None
    node_deltas: tuple[NodeComparison, ...]
    prior_rank_flipped: bool
    prior_max_delta_pp: float
    prior_robust: bool
    export_losses: tuple[dict[str, Any], ...]
    summary_status: str  # "blocked" | "caution" | "supported"
    summary_reasons: tuple[str, ...]


def _resolve_card(card_or_key: card_store.Card | str) -> card_store.Card:
    if isinstance(card_or_key, card_store.Card):
        return card_or_key
    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == str(card_or_key)), None)
    if card is None:
        raise KeyError(f"找不到卡片：{card_or_key}")
    return card


def _simulate_graph(
    case: case_mod.Case,
    graph: dict[str, Any],
    model_key: str,
    seeds: Sequence[int],
) -> tuple[list[dict[str, Any]], str | None]:
    """在指定图上按统一模型与种子跑仿真，返回聚合后的节点损害表与星型中心。"""
    proto = tx.build(model_key)
    seed_seq = tuple(seeds) or (0,)
    run_seeds = seed_seq[:1] if getattr(proto, "deterministic", False) else seed_seq

    acc: dict[str, dict[str, list[float]]] = {}
    labels: dict[str, str] = {}
    star_center: str | None = None
    first_model: StrategicSandboxModel | None = None

    for seed in run_seeds:
        model = StrategicSandboxModel(
            graph,
            case.profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key=model_key,
            step_days=case.step_days,
        )
        if first_model is None:
            first_model = model
        model.run(case.steps)
        for row in model.damage_report():
            nid = str(row["id"])
            labels[nid] = str(row.get("entity") or nid)
            bucket = acc.setdefault(nid, {})
            for field_name in (
                "damage_pct",
                "gain_total_pct",
                "gain_pct",
                "tot_pct",
                "price_pct",
                "household_pct",
                "unserved_pct",
                "demand_pct",
                "direct_pct",
            ):
                val = row.get(field_name)
                if val is not None:
                    bucket.setdefault(field_name, []).append(float(val))

    if first_model is not None:
        topo = metrics.analyze(first_model.snapshot())
        star_center = topo.star_center

    rows: list[dict[str, Any]] = []
    for nid, fields in acc.items():
        row: dict[str, Any] = {"id": nid, "entity": labels.get(nid, nid)}
        for field_name, values in fields.items():
            row[field_name] = round(sum(values) / len(values), 2) if values else 0.0
        rows.append(row)
    rows.sort(key=lambda item: (-float(item.get("damage_pct", 0.0)), item["id"]))
    return rows, star_center


def _adopt_prior_graph(
    graph: dict[str, Any],
    card: card_store.Card,
    deviations: Sequence[prior.PriorDeviation],
) -> tuple[dict[str, Any], list[PriorShift]]:
    """在图深拷贝上应用同类先验替换（不修改原卡片与原图）。"""
    alt = copy.deepcopy(graph)
    by_id = {str(node["id"]): node for node in alt.get("nodes") or []}
    labels = card.labels()
    shifts: list[PriorShift] = []
    for dev in deviations:
        node = by_id.get(dev.actor)
        if node is None or dev.field_name not in node:
            continue
        try:
            before = float(node[dev.field_name])
        except (TypeError, ValueError):
            continue
        if abs(before - dev.target) < 1e-9:
            continue
        node[dev.field_name] = dev.target
        reason = (
            f"超出同类区间 [{dev.low:g}, {dev.high:g}]（n={dev.n}），夹回边界"
            if dev.kind == "out"
            else f"偏离同类中位 {dev.median:g} 逾 2 倍（n={dev.n}），取中位对照"
        )
        shifts.append(
            PriorShift(
                actor=dev.actor,
                actor_label=labels.get(dev.actor, dev.actor),
                field_name=dev.field_name,
                before=round(before, 4),
                after=round(float(dev.target), 4),
                reason=reason,
            )
        )
    return alt, shifts


def _top_victims(rows: Sequence[dict[str, Any]], epicenter: str, k: int = 3) -> tuple[str, ...]:
    victims = [
        row
        for row in rows
        if row["id"] != epicenter and float(row.get("damage_pct", 0.0)) > 0.0
    ]
    victims.sort(key=lambda item: (-float(item.get("damage_pct", 0.0)), item["id"]))
    return tuple(str(row["id"]) for row in victims[:k])


def run_analogue_simulation(
    card_or_key: card_store.Card | str,
    *,
    model_key: str = "expectation",
    seeds: Sequence[int] | None = None,
    allow_fact: bool = False,
    check_robust: bool = True,
    actor: str = "",
) -> AnalogueSimReport:
    """运行以历史同构为基础的四段式推演闭环。"""
    card = _resolve_card(card_or_key)
    case = case_mod.card_to_case(card)
    proto = tx.build(model_key)
    use_seeds = tuple(seeds) if seeds is not None else DEFAULT_SEEDS

    # ---- Stage 1: 静态同构定位与可信锚点筛选 ----
    fp = analogue.static_fingerprint(card)
    pool_n = analogue.pool_size(card.key)
    thin_pool = pool_n < analogue.MIN_POOL
    band = analogue.analogue_band(card.key)

    anchors: list[AnchorMember] = []
    for dist, neighbour in band:
        overlap = analogue.outcome_overlap(neighbour.key, model_key)
        ov_label = analogue.anchor_label(overlap)
        hits: int | None = None
        total: int | None = None
        m_verdict = "未检"
        if check_robust and overlap is not None:
            prof = analogue.outcome_profile(neighbour.key)
            hits, total = analogue.anchor_hits(prof)
            m_verdict = analogue.anchor_verdict(hits, total)
        credible = bool(
            overlap is not None
            and overlap >= case_mod.PASS_THRESHOLD
            and (hits is None or hits >= analogue.ANCHOR_MIN_HITS)
        )
        role = analogue.actor_role(neighbour.key, actor) if actor else ""
        anchors.append(
            AnchorMember(
                key=neighbour.key,
                label=neighbour.label,
                distance=round(float(dist), 4),
                shock_type=neighbour.shock_type,
                phenomenon=analogue.phenomenon_of(neighbour),
                instrument=neighbour.instrument,
                channel_mismatch=neighbour.shock_type != card.impact_kind,
                overlap_at_3=overlap,
                overlap_label=ov_label,
                model_hits=hits,
                model_total=total,
                model_verdict=m_verdict,
                credible=credible,
                actor_role=role,
            )
        )
    credible_anchors = tuple(item for item in anchors if item.credible)
    weak_anchors = tuple(item for item in anchors if not item.credible)

    # 池过薄时仅做只读跨类型提示（不进推演、不进判据）
    cross_refs: list[dict[str, Any]] = []
    if thin_pool:
        for cand in analogue.cross_type_candidates(card.key, k=3):
            cross_refs.append(
                {
                    "key": cand.fingerprint.key,
                    "label": cand.fingerprint.label,
                    "distance": round(float(cand.distance), 4),
                    "shock_type": cand.fingerprint.shock_type,
                    "type_mismatch": bool(cand.type_mismatch),
                    "research_only": True,
                }
            )

    # ---- Stage 2: 同类结构先验与参数先验体检 ----
    evidence = prior.best_group(card.impact_kind, card.phenomenon, model_key=model_key)
    struct_prof = prior.structure_profile(card.phenomenon)
    struct_warns = tuple(prior.structure_warnings(card))
    deviations = tuple(prior.prior_deviations(card))
    p_warns = tuple(prior.prior_warnings(card))

    # ---- Stage 3: 基准推演 + 同类先验对照双分支 ----
    baseline_rows, star_center = _simulate_graph(case, case.graph, model_key, use_seeds)
    victims_base = [row for row in baseline_rows if row["id"] != case.epicenter]

    gate = tuple(card_store.fact_gate(card))
    fact_block = "" if allow_fact else "；".join(gate)
    scope = card_store.price_scope(card)
    eligible = scope["eligible"] if scope["mode"] != "na" else None
    scope_note = scope["note"] if scope["mode"] != "na" else ""

    base_verdict = vd.verdict(
        victims_base,
        group=evidence,
        eligible=eligible,
        scope_note=scope_note,
        fact_gate=fact_block,
    )

    alt_graph, shifts = _adopt_prior_graph(case.graph, card, deviations)
    prior_rows: list[dict[str, Any]] = []
    prior_verdict: dict[str, Any] | None = None
    node_deltas: list[NodeComparison] = []
    prior_rank_flipped = False
    prior_max_delta = 0.0

    if shifts:
        prior_rows, _ = _simulate_graph(case, alt_graph, model_key, use_seeds)
        victims_prior = [row for row in prior_rows if row["id"] != case.epicenter]
        prior_verdict = vd.verdict(
            victims_prior,
            group=evidence,
            eligible=eligible,
            scope_note=scope_note,
            fact_gate=fact_block,
        )
        base_map = {row["id"]: row for row in victims_base}
        prior_map = {row["id"]: row for row in victims_prior}
        for nid in sorted(set(base_map) | set(prior_map)):
            b = base_map.get(nid, {})
            p = prior_map.get(nid, {})
            bd = float(b.get("damage_pct", 0.0))
            pd = float(p.get("damage_pct", 0.0))
            bg = float(b.get("gain_total_pct", b.get("gain_pct", 0.0)))
            pg = float(p.get("gain_total_pct", p.get("gain_pct", 0.0)))
            dd = round(pd - bd, 2)
            dg = round(pg - bg, 2)
            prior_max_delta = max(prior_max_delta, abs(dd))
            node_deltas.append(
                NodeComparison(
                    node_id=nid,
                    label=str(b.get("entity") or p.get("entity") or nid),
                    baseline_damage=round(bd, 2),
                    prior_damage=round(pd, 2),
                    delta_damage=dd,
                    baseline_gain=round(bg, 2),
                    prior_gain=round(pg, 2),
                    delta_gain=dg,
                    significant=abs(dd) >= FLAT_GAP,
                )
            )
        node_deltas.sort(key=lambda item: (-abs(item.delta_damage), item.node_id))
        prior_rank_flipped = _top_victims(baseline_rows, case.epicenter) != _top_victims(
            prior_rows, case.epicenter
        )

    prior_robust = (not shifts) or (not prior_rank_flipped and prior_max_delta < FLAT_GAP)

    # ---- Stage 4: 卫星账与综合状态判读 ----
    exp_losses = tuple(export_loss.settle(card, {row["id"]: row for row in baseline_rows}))
    reasons: list[str] = []
    if base_verdict["level"] == "flat":
        status_code = "blocked"
        reasons.append(f"名次判据已拦截（gate={base_verdict.get('gate') or 'flat'}）")
    else:
        status_code = "supported"

    if thin_pool:
        reasons.append(f"同工具历史池仅 {pool_n} 例（< {analogue.MIN_POOL}），历史支撑偏薄")
        if status_code == "supported":
            status_code = "caution"
    if anchors and not credible_anchors:
        reasons.append("同构并列带中暂无达到方向命中且多模型稳健的可引锚点")
        if status_code == "supported":
            status_code = "caution"
    if shifts and not prior_robust:
        flip_note = "前三名翻转" if prior_rank_flipped else f"最大差额 {prior_max_delta:.1f}pp ≥ {FLAT_GAP:.0f}pp"
        reasons.append(f"采纳同类历史先验后结论敏感（{flip_note}）")
        if status_code == "supported":
            status_code = "caution"
    if star_center:
        reasons.append(f"拓扑为星型构造（中心 {star_center}），结构介数不代表客观枢纽")
    if not reasons:
        reasons.append(
            f"四道判据放行，同构并列带含 {len(credible_anchors)} 个可引历史锚点，且对同类先验稳健"
        )

    return AnalogueSimReport(
        card_key=card.key,
        card_label=card.label,
        status=card.status,
        impact_kind=card.impact_kind,
        phenomenon=card.phenomenon,
        instrument=card.instrument,
        model_key=model_key,
        model_label=proto.label,
        steps=case.steps,
        step_days=case.step_days,
        seeds=use_seeds[:1] if getattr(proto, "deterministic", False) else use_seeds,
        fact_gate=gate,
        allow_fact=allow_fact,
        fingerprint=fp,
        pool_n=pool_n,
        thin_pool=thin_pool,
        anchors=tuple(anchors),
        credible_anchors=credible_anchors,
        weak_anchors=weak_anchors,
        cross_type_refs=tuple(cross_refs),
        group_evidence=evidence,
        structure_profile=struct_prof,
        structure_warnings=struct_warns,
        star_center=star_center,
        prior_deviations=deviations,
        prior_warnings=p_warns,
        price_scope=scope,
        baseline_rows=tuple(baseline_rows),
        baseline_verdict=base_verdict,
        prior_shifts=tuple(shifts),
        prior_rows=tuple(prior_rows),
        prior_verdict=prior_verdict,
        node_deltas=tuple(node_deltas),
        prior_rank_flipped=prior_rank_flipped,
        prior_max_delta_pp=round(prior_max_delta, 2),
        prior_robust=prior_robust,
        export_losses=exp_losses,
        summary_status=status_code,
        summary_reasons=tuple(reasons),
    )


def to_context_dict(report: AnalogueSimReport) -> dict[str, Any]:
    """压缩为只读 JSON 字典，供璇玑参谋上下文与 CLI ``--json`` 使用。"""
    return {
        "card_key": report.card_key,
        "model_key": report.model_key,
        "summary_status": report.summary_status,
        "summary_reasons": list(report.summary_reasons),
        "pool_n": report.pool_n,
        "thin_pool": report.thin_pool,
        "credible_anchors": [
            {
                "key": a.key,
                "label": a.label,
                "distance": a.distance,
                "overlap_at_3": a.overlap_at_3,
                "model_hits": a.model_hits,
                "model_total": a.model_total,
                "model_verdict": a.model_verdict,
            }
            for a in report.credible_anchors
        ],
        "weak_anchor_count": len(report.weak_anchors),
        "star_center": report.star_center,
        "prior_counterfactual": {
            "applied_shifts": [
                {
                    "actor": s.actor,
                    "field": s.field_name,
                    "before": s.before,
                    "after": s.after,
                }
                for s in report.prior_shifts
            ],
            "rank_flipped": report.prior_rank_flipped,
            "max_delta_pp": report.prior_max_delta_pp,
            "robust": report.prior_robust,
            "significant_nodes": [
                {
                    "id": d.node_id,
                    "label": d.label,
                    "baseline": d.baseline_damage,
                    "prior": d.prior_damage,
                    "delta_pp": d.delta_damage,
                }
                for d in report.node_deltas
                if d.significant
            ],
        },
    }


def format_markdown(report: AnalogueSimReport) -> str:
    """渲染四段式「历史同构推演简报」。"""
    status_label = {
        "blocked": "⛔ 名次已拦截（不可直接引用排名）",
        "caution": "⚠ 谨慎参考（存在池薄/锚点弱/先验敏感）",
        "supported": "✅ 同构支撑通过（满足四道判据与先验稳健）",
    }.get(report.summary_status, report.summary_status)

    lines: list[str] = [
        f"# 历史同构推演简报｜{report.card_label}",
        "",
        f"- 卡片：`{report.card_key}`（状态 `{report.status}` · 通道 `{report.impact_kind}` · 现象 `{report.phenomenon or '未标'}` · 工具 `{report.instrument or '未标'}`）",
        f"- 模型：`{report.model_label}`（`{report.model_key}`）· {report.steps} 步 × {report.step_days} 天 · 种子数 {len(report.seeds)}",
        f"- 综合判定：**{status_label}**",
    ]
    for reason in report.summary_reasons:
        lines.append(f"  - {reason}")
    lines.append("")

    if report.fact_gate:
        lines.append("## 零、事实闸")
        lines.append("")
        for item in report.fact_gate:
            lines.append(f"- ⚠ {item}")
        if report.allow_fact:
            lines.append("- ⚠ 已显式启用 `--allow-draft`：以下输出仅作情景对照，不作事实结论。")
        lines.append("")

    lines.append("## 一、推演前同构定位与可信锚点")
    lines.append("")
    coords = " · ".join(f"{k}={v:.3f}" for k, v in report.fingerprint.values.items())
    lines.append(f"- 静态机制坐标：{coords}")
    lines.append(
        f"- 同工具历史池：**{report.pool_n} 例**"
        + ("（⚠ 低于门槛 5 例，仅作弱证据）" if report.thin_pool else "（达到门槛）")
    )
    lines.append(
        f"- 并列带成员：{len(report.anchors)} 例（**可引锚点 {len(report.credible_anchors)} 例** / 弱证据或不可用 {len(report.weak_anchors)} 例；带内成员不得互相排序）"
    )
    lines.append("")
    if report.anchors:
        lines.append("| 锚点 | 距离 | 工具/通道 | 自身 overlap@3 | 5 模型命中 | 定位 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for a in report.anchors[:10]:
            ov = "—" if a.overlap_at_3 is None else f"{a.overlap_at_3:.2f}（{a.overlap_label}）"
            mh = "—" if a.model_hits is None else f"{a.model_hits}/{a.model_total}（{a.model_verdict}）"
            tag = "可引" if a.credible else "弱/禁引"
            mismatch = " ⚠通道不同" if a.channel_mismatch else ""
            lines.append(
                f"| {a.label} | {a.distance:.4f} | `{a.instrument or '—'}`/{a.shock_type}{mismatch} | {ov} | {mh} | {tag} |"
            )
        lines.append("")

    if report.cross_type_refs:
        lines.append("### 只读跨类型对照（池过薄时仅供研究，不进推演与判据）")
        lines.append("")
        for ref in report.cross_type_refs:
            tag = "类型不同" if ref["type_mismatch"] else "同类型"
            lines.append(f"- {ref['label']}（距离 {ref['distance']:.4f} · {ref['shock_type']} · {tag}）")
        lines.append("")

    lines.append("## 二、同类历史先验体检")
    lines.append("")
    lines.append(f"- {prior.format_group(report.group_evidence, report.structure_profile)}")
    if report.star_center:
        lines.append(f"- ⚠ 拓扑为星型图（中心 `{report.star_center}`）：结构介数仅反映连边构造，不代表客观战略枢纽。")
    for warn in report.structure_warnings:
        lines.append(f"- ⚠ 结构先验：{warn}")
    for warn in report.prior_warnings:
        lines.append(f"- ▸ 参数先验：{warn}")
    if not report.structure_warnings and not report.prior_warnings:
        lines.append("- 未检出结构缺口或参数偏离同类区间。")
    lines.append("")

    lines.append("## 三、基准推演与四道判据")
    lines.append("")
    lines.append(vd.format_verdict(report.baseline_verdict))
    lines.append("")

    lines.append("## 四、历史同类先验对照实验（原卡假设 vs 采纳同类边界/中位）")
    lines.append("")
    if not report.prior_shifts:
        lines.append("本卡无需要替换的先验偏离字段，无需额外跑先验对照分支。")
    else:
        lines.append(
            f"共对 **{len(report.prior_shifts)}** 处偏离同类的字段在内存副本上做对照替换（不写回卡片）："
            f"最大损害差额 **{report.prior_max_delta_pp:.1f}pp**，"
            f"受害者前三 **{'发生翻转' if report.prior_rank_flipped else '未翻转'}**，"
            f"综合稳健性：**{'稳健' if report.prior_robust else '敏感（结论依赖偏离值）'}**。"
        )
        lines.append("")
        lines.append("| 节点 | 字段 | 原值 → 同类采纳值 | 偏离说明 |")
        lines.append("| --- | --- | --- | --- |")
        for s in report.prior_shifts:
            lines.append(f"| {s.actor_label} | `{s.field_name}` | {s.before} → {s.after} | {s.reason} |")
        lines.append("")
        if report.node_deltas:
            lines.append("| 节点 | 基准损害% | 先验损害% | 差额 (pp) | 判读（门槛 5pp） |")
            lines.append("| --- | --- | --- | --- | --- |")
            for d in report.node_deltas[:10]:
                judge = "显著变化" if d.significant else "噪声带内"
                lines.append(
                    f"| {d.label} | {d.baseline_damage:.1f} | {d.prior_damage:.1f} | {d.delta_damage:+.1f} | {judge} |"
                )
    lines.append("")

    if report.export_losses:
        lines.append("## 五、出口收入卫星账（不与受害者 GDP 损失相加）")
        lines.append("")
        for line in export_loss.format_rows(list(report.export_losses)):
            lines.append(f"- {line.strip()}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
