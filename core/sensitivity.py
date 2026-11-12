"""结论稳定性：把「判断值」各扰动 ±30%，看前三名会不会翻。

回测回答"算得准不准"，反事实回答"方向对不对"，这一层回答**"结论有多稳"**。

它针对的是这个框架最诚实的一处软肋：`control`、`self_sufficiency`、`geographic_risk`
这些字段没有外部数据，是判断值。既然它们只能是判断值，就必须回答：
**判断偏三成，结论会不会变？**
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from statistics import mean

from . import backtest
from .engine import StrategicSandboxModel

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


def _top(graph, profile, case: backtest.Case, seeds) -> tuple[str, ...]:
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
    case: backtest.Case,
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
    return [analyze_case(case, seeds=seeds) for case in backtest.load_cases()]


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
