"""参数扰动稳健性与误差带审计引擎（±20% Monte Carlo Sensitivity Audit）。

定位（第 4 层模块，零循环依赖）：
    针对草稿情景卡中专家/公开资料估计的关键参数（control、self_sufficiency、stock_days、
    reserve_months、export_markets、cash_usd_bn、transit_import_share、fixed_cost_share、
    边权 weight），在 ``±perturbation``（默认 ±20%）区间内执行确定性可复现的拉丁/随机扰动采样，
    直接回答战略评审中最尖锐的问题：
      1. **排序稳不稳？** — 第一名受创国保持率（`rank1_stability`）、前三集合重合度（`top3_jaccard`）、
         全节点秩相关（`spearman_mean`）；
      2. **读数误差带多宽？** — 每个节点给出 `P10 – P50 – P90` 分位区间，告别单点幻觉；
      3. **政策结论翻不翻车？** — 可选叠加攻防政策杠杆扰动抽检，检验「头号护盾是否依然第一、
         且减损幅度是否依然 ≥ 5pp 显著门槛」。
"""

from __future__ import annotations

import copy
import math
import random
from dataclasses import dataclass, field
from statistics import mean
from typing import Any

from . import cards as card_store
from . import cases as case_mod
from . import cases
from .engine import StrategicSandboxModel
from .profiles import Profile

# ==============================================================================
# 第一部分：经典判断值 ±30% 单因子稳定性审计（供 backtest_report.py / 历史回测使用）
# ==============================================================================

#: 需要接受敏感性检验的判断类字段（sourced 字段不在此列：它们由公式决定）
JUDGMENT_FIELDS = (
    "power",
    "control",
    "self_sufficiency",
    "geographic_risk",
    "fixed_cost_share",
    "indexation",
)

#: 0-1 比例型字段的扰动后上下界
_UNIT_FIELDS = {"self_sufficiency", "geographic_risk", "fixed_cost_share", "indexation"}

TOP_K = 3


@dataclass
class FieldSensitivity:
    field: str
    flips: int
    trials: int

    @property
    def flip_rate(self) -> float:
        return self.flips / self.trials if self.trials else 0.0

    def as_row(self) -> dict[str, object]:
        return {
            "判断字段": self.field,
            "翻转次数": f"{self.flips}/{self.trials}",
            "翻转率": f"{self.flip_rate:.0%}",
        }


@dataclass
class CaseStability:
    case: str
    baseline: tuple[str, ...]
    fields: list[FieldSensitivity] = field(default_factory=list)
    #: 所有扰动下出现过的前三组合 → 出现次数（含基准）
    observed: dict[tuple[str, ...], int] = field(default_factory=dict)
    runs: int = 0

    @property
    def stability(self) -> float:
        total = sum(item.trials for item in self.fields)
        flips = sum(item.flips for item in self.fields)
        return 1.0 - flips / total if total else 1.0

    @property
    def candidate_freq(self) -> dict[str, float]:
        """每个节点在多少次运行里进入前三（含基准）。"""
        if not self.runs:
            return {}
        counts: dict[str, int] = {}
        for top, times in self.observed.items():
            for node in top:
                counts[node] = counts.get(node, 0) + times
        return {node: value / self.runs for node, value in counts.items()}

    def candidates(self, threshold: float = 0.5) -> list[tuple[str, float]]:
        """扰动下仍稳定进入前三的候选（按出现频率降序）。"""
        return sorted(
            ((node, freq) for node, freq in self.candidate_freq.items() if freq >= threshold),
            key=lambda item: (-item[1], item[0]),
        )

    @property
    def drivers(self) -> list[str]:
        """触发过翻转的字段。"""
        return [f"{item.field}±30%" for item in self.fields if item.flips]

    @property
    def reportable(self) -> bool:
        """稳定性够高才允许直接报"前三名"，否则只能报候选集。"""
        return self.stability >= 0.6


def _top(graph, profile, case: cases.Case, seeds) -> tuple[str, ...]:
    scores: list[dict[str, float]] = []
    for seed in seeds:
        model = StrategicSandboxModel(
            graph,
            profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key="economic",
            step_days=case.step_days,
        )
        model.run(case.steps)
        scores.append({row["id"]: row["damage_pct"] for row in model.damage_report()})

    ids = [node for node in scores[0] if node != case.epicenter]
    mean_damage = {node: mean(score[node] for score in scores) for node in ids}
    ranked = sorted(ids, key=lambda node: -mean_damage[node])
    return tuple(ranked[:TOP_K])


def _apply(graph: dict, field_name: str, factor: float) -> int:
    """把所有节点的某字段乘以 (1+factor)；返回实际被改动的节点数。"""
    touched = 0
    for node in graph.get("nodes", []):
        if field_name not in node:
            continue
        value = float(node[field_name])
        if value <= 0:
            continue
        scaled = value * (1.0 + factor)
        if field_name in _UNIT_FIELDS:
            scaled = min(max(scaled, 0.0), 1.0)
        elif field_name == "control":
            scaled = min(max(scaled, 1.0), 100.0)
        elif field_name == "power":
            scaled = min(max(scaled, 1.0), 100.0)
        node[field_name] = round(scaled, 4)
        touched += 1
    return touched


def analyze_case(
    case: cases.Case,
    factors: tuple[float, ...] = (-0.3, 0.3),
    seeds: tuple[int, ...] = (7, 42, 2024),
) -> CaseStability:
    profile = case.profile
    baseline = _top(case.graph, profile, case, seeds)
    result = CaseStability(case=case.label, baseline=baseline, observed={baseline: 1}, runs=1)

    for field_name in JUDGMENT_FIELDS:
        flips = 0
        trials = 0
        for factor in factors:
            mutated = copy.deepcopy(case.graph)
            if _apply(mutated, field_name, factor) == 0:
                continue  # 该案例没有这个字段
            trials += 1
            top = _top(mutated, profile, case, seeds)
            result.observed[top] = result.observed.get(top, 0) + 1
            result.runs += 1
            if top != baseline:
                flips += 1
        if trials:
            result.fields.append(FieldSensitivity(field=field_name, flips=flips, trials=trials))
    return result


def run_suite(seeds: tuple[int, ...] = (7, 42, 2024)) -> list[CaseStability]:
    return [analyze_case(case, seeds=seeds) for case in cases.load_cases()]


def summary(results: list[CaseStability]) -> str:
    if not results:
        return "无案例可检验。"
    stable = [item for item in results if item.stability >= 0.99]
    overall = mean(item.stability for item in results)
    worst = min(results, key=lambda item: item.stability)
    return (
        f"{len(results)} 个案例中 {len(stable)} 个在判断值 ±30% 扰动下前三名不变；"
        f"平均稳定性 {overall:.0%}，最脆弱的是「{worst.case}」（{worst.stability:.0%}）。"
    )


# ==============================================================================
# 第二部分：全网 ±20% 蒙特卡洛参数扰动误差带体检（P10–P90 + 政策护盾抗扰动）
# ==============================================================================


@dataclass(frozen=True)
class NodeBand:
    """单个节点在参数扰动下的受损误差带与排位稳健度。"""

    actor_id: str
    entity: str
    is_epicenter: bool
    baseline_pct: float
    p10_pct: float
    p50_pct: float
    p90_pct: float
    mean_pct: float
    std_pct: float
    rank1_prob: float
    top3_prob: float


@dataclass(frozen=True)
class LeverBand:
    """单条防御/攻势政策杠杆在参数扰动下的效果区间与达标率。"""

    key: str
    label: str
    side: str
    baseline_delta_pp: float
    p10_delta_pp: float
    p50_delta_pp: float
    p90_delta_pp: float
    effective_prob: float  # |delta_pp| >= 5.0 的样本占比
    rank1_prob: float  # 在本侧杠杆中排第 1 的样本占比


@dataclass(frozen=True)
class SensitivityReport:
    """完整参数扰动稳健性体检报告。"""

    card_key: str
    card_label: str
    epicenter: str
    perturbation_pct: float
    n_draws: int
    seed: int
    rank1_actor: str
    rank1_entity: str
    rank1_stability: float
    top3_jaccard_mean: float
    spearman_mean: float
    verdict_tier: str  # "高稳健" | "中稳健" | "参数敏感"
    node_bands: tuple[NodeBand, ...]
    lever_bands: tuple[LeverBand, ...]
    insights: tuple[str, ...]
    cautions: tuple[str, ...]


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = q * (len(sorted_vals) - 1)
    lo = int(math.floor(idx))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _spearman(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 1.0

    def _ranks(vals: list[float]) -> list[float]:
        order = sorted(range(n), key=lambda i: vals[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and abs(vals[order[j + 1]] - vals[order[i]]) < 1e-12:
                j += 1
            avg_r = 0.5 * (i + j) + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg_r
            i = j + 1
        return r

    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx < 1e-12 or dy < 1e-12:
        return 1.0
    return num / (dx * dy)


def _perturb_graph(
    base_graph: dict[str, Any],
    rng: random.Random,
    pct: float,
) -> dict[str, Any]:
    """在 ±pct 区间内对节点关键缓冲/控制参数与边权做合法边界内独立扰动。"""
    g = copy.deepcopy(base_graph)

    def jitter(val: float, lo: float, hi: float) -> float:
        factor = rng.uniform(1.0 - pct, 1.0 + pct)
        return max(lo, min(hi, val * factor))

    for node in g.get("nodes") or []:
        if node.get("control") is not None and float(node["control"]) > 0:
            node["control"] = round(jitter(float(node["control"]), 5.0, 100.0), 1)
        if node.get("self_sufficiency") is not None and float(node["self_sufficiency"]) > 0:
            node["self_sufficiency"] = round(jitter(float(node["self_sufficiency"]), 0.02, 0.95), 3)
        if node.get("stock_days") is not None and float(node["stock_days"]) > 0:
            node["stock_days"] = round(jitter(float(node["stock_days"]), 3.0, 365.0), 1)
        if node.get("reserve_months") is not None and float(node["reserve_months"]) > 0:
            node["reserve_months"] = round(jitter(float(node["reserve_months"]), 0.5, 48.0), 2)
        if node.get("export_markets") is not None and float(node["export_markets"]) > 0:
            node["export_markets"] = max(1, int(round(jitter(float(node["export_markets"]), 1.0, 40.0))))
        if node.get("export_to_shock_share") is not None and float(node["export_to_shock_share"]) > 0:
            node["export_to_shock_share"] = round(jitter(float(node["export_to_shock_share"]), 0.02, 0.95), 3)
        if node.get("cash_usd_bn") is not None and float(node["cash_usd_bn"]) > 0:
            node["cash_usd_bn"] = round(jitter(float(node["cash_usd_bn"]), 0.05, 500.0), 3)
        if node.get("transit_import_share") is not None and float(node["transit_import_share"]) > 0:
            node["transit_import_share"] = round(jitter(float(node["transit_import_share"]), 0.05, 0.98), 3)
        if node.get("fixed_cost_share") is not None and float(node["fixed_cost_share"]) > 0:
            node["fixed_cost_share"] = round(jitter(float(node["fixed_cost_share"]), 0.05, 0.95), 3)

    for edge in g.get("edges") or []:
        if edge.get("weight") is not None and float(edge["weight"]) > 0:
            edge["weight"] = round(jitter(float(edge["weight"]), 1.0, 10.0), 2)

    return g


def audit_graph_sensitivity(
    graph_data: dict[str, Any],
    profile: Profile,
    *,
    card_key: str = "",
    card_label: str = "当前沙盘",
    epicenter: str = "",
    steps: int = 6,
    step_days: int = 60,
    perturbation: float = 0.20,
    n_draws: int = 36,
    seed: int = 42,
    model_key: str = "expectation",
    target: str = "",
    initiator: str = "",
    check_policy: bool = True,
) -> SensitivityReport:
    """对任意图谱执行 ±perturbation 参数扰动稳健性体检。"""
    pct = max(0.05, min(0.50, float(perturbation)))
    draws = max(10, min(120, int(n_draws)))
    epi = epicenter or (str((graph_data.get("nodes") or [{}])[0].get("id") or ""))

    # 1) 基线实算
    m0 = StrategicSandboxModel(
        copy.deepcopy(graph_data),
        profile,
        shock_target=epi,
        seed=0,
        transmission_key=model_key,
        step_days=step_days,
        feedback_cascade=True,
    )
    m0.run(steps)
    base_rows = {str(r["id"]): r for r in m0.damage_report()}
    victims = [nid for nid in base_rows if nid != epi]
    entity_of = {nid: str(r.get("entity") or nid) for nid, r in base_rows.items()}
    base_dmg = {nid: (0.0 if nid == epi else float(r.get("damage_pct", 0.0))) for nid, r in base_rows.items()}

    victims_sorted = sorted(victims, key=lambda n: (-base_dmg[n], n))
    base_rank1 = victims_sorted[0] if victims_sorted else epi
    base_top3 = set(victims_sorted[: min(3, len(victims_sorted))])

    # 2) N 次参数扰动采样
    rng = random.Random(int(seed))
    samples: dict[str, list[float]] = {nid: [] for nid in base_rows}
    rank1_hits: dict[str, int] = {nid: 0 for nid in base_rows}
    top3_hits: dict[str, int] = {nid: 0 for nid in base_rows}
    jaccards: list[float] = []
    spearmans: list[float] = []
    perturbed_graphs: list[dict[str, Any]] = []

    for i in range(draws):
        pg = _perturb_graph(graph_data, rng, pct)
        if i < 12:
            perturbed_graphs.append(pg)
        m = StrategicSandboxModel(
            pg,
            profile,
            shock_target=epi,
            seed=0,
            transmission_key=model_key,
            step_days=step_days,
            feedback_cascade=True,
        )
        m.run(steps)
        rows = {str(r["id"]): r for r in m.damage_report()}
        cur_dmg = {nid: (0.0 if nid == epi else float((rows.get(nid) or {}).get("damage_pct", 0.0))) for nid in base_rows}
        for nid, v in cur_dmg.items():
            samples[nid].append(v)

        cur_sorted = sorted(victims, key=lambda n: (-cur_dmg[n], n))
        if cur_sorted:
            rank1_hits[cur_sorted[0]] += 1
            cur_top3 = set(cur_sorted[: min(3, len(cur_sorted))])
            for nid in cur_top3:
                top3_hits[nid] += 1
            union = base_top3 | cur_top3
            jaccards.append(len(base_top3 & cur_top3) / len(union) if union else 1.0)
            spearmans.append(_spearman([base_dmg[n] for n in victims], [cur_dmg[n] for n in victims]))

    node_bands: list[NodeBand] = []
    for nid in base_rows:
        vals = sorted(samples[nid])
        mean_v = sum(vals) / len(vals)
        var_v = sum((v - mean_v) ** 2 for v in vals) / len(vals)
        node_bands.append(
            NodeBand(
                actor_id=nid,
                entity=entity_of[nid],
                is_epicenter=(nid == epi),
                baseline_pct=round(base_dmg[nid], 2),
                p10_pct=round(_percentile(vals, 0.10), 2),
                p50_pct=round(_percentile(vals, 0.50), 2),
                p90_pct=round(_percentile(vals, 0.90), 2),
                mean_pct=round(mean_v, 2),
                std_pct=round(math.sqrt(var_v), 2),
                rank1_prob=round(rank1_hits[nid] / draws, 3),
                top3_prob=round(top3_hits[nid] / draws, 3),
            )
        )
    node_bands.sort(key=lambda b: (b.is_epicenter, -b.baseline_pct, b.actor_id))

    # 3) 可选：政策杠杆稳健性抽检（验证头号护盾在 ±20% 参数扰动下是否依然稳居第一且 ≥5pp）
    lever_bands: list[LeverBand] = []
    tgt_id = target or base_rank1
    ini_id = initiator or epi
    if check_policy and tgt_id and ini_id and tgt_id != ini_id and tgt_id in base_rows:
        tgt_node0 = next((n for n in (graph_data.get("nodes") or []) if str(n.get("id")) == tgt_id), None)

        def _def_levers_for(g_in: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
            out_l: list[tuple[str, str, dict[str, Any]]] = []
            tn = next((n for n in (g_in.get("nodes") or []) if str(n.get("id")) == tgt_id), None)
            if tn is None:
                return out_l
            if float(tn.get("self_sufficiency") or 0.0) > 0.0:
                g2 = copy.deepcopy(g_in)
                n2 = next(n for n in g2["nodes"] if str(n.get("id")) == tgt_id)
                cur_ss = float(n2["self_sufficiency"])
                ss_cal = str(n2.get("self_sufficiency_caliber") or "")
                if ss_cal == "kinetic_facility":
                    n2["self_sufficiency"] = min(0.85, round(cur_ss + 0.08, 3))
                    out_l.append(("boost_self_sufficiency", "分散地下化与战时抢修 (+8pp)", g2))
                elif cur_ss >= 0.80:
                    n2["self_sufficiency"] = min(0.90, round(cur_ss + 0.05, 3))
                    out_l.append(("boost_self_sufficiency", "提升国内自给与本土替代 (+5pp·高自给护栏)", g2))
                else:
                    n2["self_sufficiency"] = min(0.95, round(cur_ss + 0.20, 3))
                    out_l.append(("boost_self_sufficiency", "提升国内自给与本土替代 (+20pp)", g2))
            if float(tn.get("stock_days") or 0.0) > 0.0:
                g2 = copy.deepcopy(g_in)
                n2 = next(n for n in g2["nodes"] if str(n.get("id")) == tgt_id)
                n2["stock_days"] = min(365.0, round(float(n2["stock_days"]) * 1.5, 1))
                out_l.append(("expand_stockpile", "扩充战略储备 (×1.5)", g2))
            if float(tn.get("export_markets") or 0.0) > 0.0:
                g2 = copy.deepcopy(g_in)
                n2 = next(n for n in g2["nodes"] if str(n.get("id")) == tgt_id)
                n2["export_markets"] = min(40, int(round(float(n2["export_markets"]) * 1.5)))
                if float(n2.get("export_to_shock_share") or 0.0) > 0.0:
                    n2["export_to_shock_share"] = max(0.03, round(float(n2["export_to_shock_share"]) * 0.7, 3))
                out_l.append(("diversify_markets", "多元化分散市场 (×1.5)", g2))
            if float(tn.get("cash_usd_bn") or 0.0) > 0.0:
                g2 = copy.deepcopy(g_in)
                n2 = next(n for n in g2["nodes"] if str(n.get("id")) == tgt_id)
                n2["cash_usd_bn"] = round(float(n2["cash_usd_bn"]) * 1.4, 3)
                out_l.append(("expand_cash", "增厚现金储备 (×1.4)", g2))
            if float(tn.get("transit_import_share") or 0.0) > 0.30:
                g2 = copy.deepcopy(g_in)
                n2 = next(n for n in g2["nodes"] if str(n.get("id")) == tgt_id)
                n2["transit_import_share"] = max(0.20, round(float(n2["transit_import_share"]) * 0.7, 3))
                out_l.append(("cut_transit_dep", "压降单一通道依赖 (×0.7)", g2))
            return out_l

        def _tgt_dmg_of(g_in: dict[str, Any]) -> float:
            mm = StrategicSandboxModel(
                g_in,
                profile,
                shock_target=epi,
                seed=0,
                transmission_key=model_key,
                step_days=step_days,
                feedback_cascade=True,
            )
            mm.run(steps)
            rmap = {str(r["id"]): r for r in mm.damage_report()}
            return float((rmap.get(tgt_id) or {}).get("damage_pct", 0.0))

        if tgt_node0 is not None:
            base_levs = _def_levers_for(graph_data)
            if base_levs:
                base_deltas = {k: round(_tgt_dmg_of(g2) - base_dmg[tgt_id], 2) for k, _, g2 in base_levs}
                labels_map = {k: lbl for k, lbl, _ in base_levs}
                lev_vals: dict[str, list[float]] = {k: [] for k, _, _ in base_levs}
                lev_r1: dict[str, int] = {k: 0 for k, _, _ in base_levs}
                n_pol = len(perturbed_graphs)
                for pg in perturbed_graphs:
                    pg_base = _tgt_dmg_of(copy.deepcopy(pg))
                    d_map: dict[str, float] = {}
                    for k, _, g2 in _def_levers_for(pg):
                        if k in lev_vals:
                            d = round(_tgt_dmg_of(g2) - pg_base, 2)
                            lev_vals[k].append(d)
                            d_map[k] = d
                    if d_map:
                        best_k = min(d_map, key=lambda k: d_map[k])
                        if d_map[best_k] <= -1.0:
                            lev_r1[best_k] += 1
                for k in labels_map:
                    vs = sorted(lev_vals[k])
                    eff_p = sum(1 for v in vs if abs(v) >= 5.0) / n_pol
                    lever_bands.append(
                        LeverBand(
                            key=k,
                            label=labels_map[k],
                            side="defensive",
                            baseline_delta_pp=base_deltas[k],
                            p10_delta_pp=round(_percentile(vs, 0.10), 2),
                            p50_delta_pp=round(_percentile(vs, 0.50), 2),
                            p90_delta_pp=round(_percentile(vs, 0.90), 2),
                            effective_prob=round(eff_p, 3),
                            rank1_prob=round(lev_r1[k] / n_pol, 3),
                        )
                    )
                lever_bands.sort(key=lambda x: x.baseline_delta_pp)

    r1_stab = round(rank1_hits.get(base_rank1, 0) / draws, 3)
    jac_mean = round(sum(jaccards) / len(jaccards), 3) if jaccards else 1.0
    sp_mean = round(sum(spearmans) / len(spearmans), 3) if spearmans else 1.0

    if r1_stab >= 0.85 and sp_mean >= 0.90:
        tier = "高稳健"
    elif r1_stab >= 0.60 and sp_mean >= 0.75:
        tier = "中稳健"
    else:
        tier = "参数敏感"

    insights: list[str] = [
        f"【排序稳健度：{tier}】在全部核心参数 **±{pct:.0%}** 随机扰动（{draws} 次采样）下，"
        f"头号承压方 **{entity_of.get(base_rank1, base_rank1).split('（')[0]} (`{base_rank1}`)** 保持第一的概率为 **{r1_stab:.0%}**，"
        f"全网排序 Spearman 相关均值 **{sp_mean:.2f}**，前三重合度 **{jac_mean:.0%}**。"
    ]
    top_band = next((b for b in node_bands if b.actor_id == base_rank1), None)
    if top_band is not None:
        insights.append(
            f"【误差带读数】`{top_band.actor_id}` 基线 {top_band.baseline_pct:.1f}%，±{pct:.0%} 扰动区间 "
            f"**P10–P90 = [{top_band.p10_pct:.1f}%, {top_band.p90_pct:.1f}%]**（中位 {top_band.p50_pct:.1f}%）。"
        )
    if lever_bands:
        best_l = lever_bands[0]
        if best_l.baseline_delta_pp <= -5.0:
            insights.append(
                f"【头号防御护盾抗扰动检验】对 `{tgt_id}` 最优护盾「{best_l.label.split('（')[0]}」在扰动下保持第一概率 **{best_l.rank1_prob:.0%}**，"
                f"减损区间 **[{best_l.p10_delta_pp:+.1f}pp, {best_l.p90_delta_pp:+.1f}pp]**，跨过 5pp 显著门槛概率 **{best_l.effective_prob:.0%}**。"
            )
        traps = [l for l in lever_bands if abs(l.p10_delta_pp) < 1.0 and abs(l.p90_delta_pp) < 1.0]
        if traps:
            t_names = "、".join(l.label.split("（")[0] for l in traps)
            insights.append(f"【稳定惰性排雷】「{t_names}」在整个 ±{pct:.0%} 扰动带内恒为 0.0pp，属结构性无效投入，非参数巧合。")

    cautions = (
        f"本次敏感性体检固定网络拓扑结构，仅在 ±{pct:.0%} 范围内扰动节点缓冲/控制力与边权参数；若发生断边/新增替代路径等拓扑突变，需改用边消融或情景分支对照。",
        "严格遵守震中分账红线：震中节点不参与受损排序与 Spearman 相关性计算。",
    )

    return SensitivityReport(
        card_key=card_key,
        card_label=card_label,
        epicenter=epi,
        perturbation_pct=pct,
        n_draws=draws,
        seed=int(seed),
        rank1_actor=base_rank1,
        rank1_entity=entity_of.get(base_rank1, base_rank1),
        rank1_stability=r1_stab,
        top3_jaccard_mean=jac_mean,
        spearman_mean=sp_mean,
        verdict_tier=tier,
        node_bands=tuple(node_bands),
        lever_bands=tuple(lever_bands),
        insights=tuple(insights),
        cautions=cautions,
    )


def audit_sensitivity(
    card_or_key: card_store.Card | str,
    *,
    perturbation: float = 0.20,
    n_draws: int = 36,
    seed: int = 42,
    model_key: str = "expectation",
    target: str = "",
    initiator: str = "",
    check_policy: bool = True,
) -> SensitivityReport:
    """按卡片或卡片 key 运行 ±20% 参数扰动稳健性体检。"""
    if isinstance(card_or_key, card_store.Card):
        card = card_or_key
    else:
        all_cards, _ = card_store.load_cards(include_draft=True)
        card = next((c for c in all_cards if c.key == str(card_or_key)), None)
        if card is None:
            raise KeyError(f"找不到情景卡：{card_or_key}")
    case = case_mod.card_to_case(card)
    return audit_graph_sensitivity(
        case.graph,
        case.profile,
        card_key=card.key,
        card_label=card.label,
        epicenter=case.epicenter,
        steps=case.steps,
        step_days=case.step_days,
        perturbation=perturbation,
        n_draws=n_draws,
        seed=seed,
        model_key=model_key,
        target=target,
        initiator=initiator or case.epicenter,
        check_policy=check_policy,
    )


def format_markdown(report: SensitivityReport) -> str:
    """将参数扰动敏感性报告渲染为 Markdown。"""
    lines: list[str] = [
        f"# 参数扰动稳健性体检（±{report.perturbation_pct:.0%} 误差带）｜{report.card_label}",
        "",
        f"- 场景卡：`{report.card_key or 'live'}` · 扰动幅度：`±{report.perturbation_pct:.0%}` · 采样次数：`{report.n_draws}` · 稳健分档：**{report.verdict_tier}**",
        f"- 头号受创保持率：**{report.rank1_stability:.0%}**（`{report.rank1_actor}`） · 前三重合度：**{report.top3_jaccard_mean:.0%}** · Spearman 秩相关：**{report.spearman_mean:.2f}**",
        "",
        "## 一、核心稳健性判读",
        "",
    ]
    for ins in report.insights:
        lines.append(f"- {ins}")
    lines.extend(
        [
            "",
            "## 二、各节点受损误差带（P10 – P50 – P90）",
            "",
            "| 节点 | 基线% | P10 | 中位 P50 | P90 | 标准差 | 排第一概率 | 进前三概率 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for b in report.node_bands:
        if b.is_epicenter:
            lines.append(f"| `{b.actor_id}` {b.entity.split('（')[0]} | *(震中触发源)* | — | — | — | — | — | — |")
        else:
            lines.append(
                f"| `{b.actor_id}` {b.entity.split('（')[0]} | **{b.baseline_pct:.1f}%** | {b.p10_pct:.1f}% | "
                f"{b.p50_pct:.1f}% | {b.p90_pct:.1f}% | ±{b.std_pct:.1f} | {b.rank1_prob:.0%} | {b.top3_prob:.0%} |"
            )
    if report.lever_bands:
        lines.extend(
            [
                "",
                "## 三、防御政策杠杆抗扰动抽检",
                "",
                "| 防御选项 | 基线减损 | P10 | 中位 P50 | P90 | 有效率(≥5pp) | 保持头号护盾率 |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for l in report.lever_bands:
            lines.append(
                f"| {l.label} | **{l.baseline_delta_pp:+.1f}pp** | {l.p10_delta_pp:+.1f}pp | "
                f"{l.p50_delta_pp:+.1f}pp | {l.p90_delta_pp:+.1f}pp | {l.effective_prob:.0%} | {l.rank1_prob:.0%} |"
            )
    lines.extend(["", "## 四、边界声明", ""])
    for c in report.cautions:
        lines.append(f"- ⚠ {c}")
    return "\n".join(lines) + "\n"
