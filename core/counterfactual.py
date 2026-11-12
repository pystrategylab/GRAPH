"""反事实行为检验：不新增史料，只验证「机制的方向对不对」。

思路：对历史案例做一次受控扰动（改一个字段、删一条边），然后检查模型反应是否符合
经济学直觉。比如"把日本的自给率从 0.5% 抬到 50%，它的损失必须显著下降"——
如果连这个方向都错，回测分数再高也没有意义。

这类检验的价值在于：它检验**因果方向**，不依赖样本量，也不吃史料。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Callable

from . import backtest, cards
from .engine import StrategicSandboxModel


@dataclass(frozen=True)
class Probe:
    key: str
    case: str
    question: str
    mutate: Callable[[dict], None]
    metric: Callable[[StrategicSandboxModel], float]
    expect: str  # "up" | "down"
    tolerance: float = 0.02  # 相对变化小于这个值视为"无反应"


def _node(graph: dict, node_id: str) -> dict:
    return next(node for node in graph["nodes"] if node["id"] == node_id)


def _damage(model: StrategicSandboxModel, node_id: str) -> float:
    return next(row["damage_pct"] for row in model.damage_report() if row["id"] == node_id)


def _loss(model: StrategicSandboxModel, node_id: str) -> float:
    return next(row["gdp_loss_pct"] for row in model.damage_report() if row["id"] == node_id)


def _gain(model: StrategicSandboxModel, node_id: str) -> float:
    return next(row["gain_pct"] for row in model.damage_report() if row["id"] == node_id)


def _avg_damage(model: StrategicSandboxModel) -> float:
    rows = [row for row in model.damage_report() if row["damage_pct"] > 0]
    return sum(row["damage_pct"] for row in rows) / len(rows) if rows else 0.0


PROBES: tuple[Probe, ...] = (
    Probe(
        key="self_sufficiency",
        case="1973_oil_crisis",
        question="把日本石油自给率从 0.5% 抬到 50%，它的损失应当下降",
        mutate=lambda graph: _node(graph, "JPN").update({"self_sufficiency": 0.5}),
        metric=lambda model: _damage(model, "JPN"),
        expect="down",
    ),
    Probe(
        key="control",
        case="1973_oil_crisis",
        question="把沙特的打击强度从 25 抬到 60，全体受害者的平均损失应当上升",
        mutate=lambda graph: _node(graph, "SAU").update({"control": 60}),
        metric=_avg_damage,
        expect="up",
    ),
    Probe(
        key="buffer",
        case="2022_europe_energy",
        question="把德国的外汇储备翻倍（缓冲天数随之翻倍），它的损失应当下降",
        # 缓冲天数是派生字段，改声明值会被公式覆盖，所以扰动源头（外储）
        mutate=lambda graph: _node(graph, "DEU").update(
            {"reserves_usd_bn": float(_node(graph, "DEU").get("reserves_usd_bn", 295)) * 2}
        ),
        metric=lambda model: _damage(model, "DEU"),
        expect="down",
    ),
    Probe(
        key="price_multiple",
        case="1973_oil_crisis",
        question="油价涨幅从 4 倍改成 8 倍，日本的贸易条件损失应当显著上升",
        mutate=lambda graph: graph["price_shock"].update({"multiple": 8.0}),
        metric=lambda model: _loss(model, "JPN"),
        expect="up",
    ),
    Probe(
        key="inventory",
        case="2021_chip_shortage",
        question="把丰田的芯片库存从 60 天砍到 5 天，它的损失应当上升",
        mutate=lambda graph: _node(graph, "TOYOTA").update({"stock_days": 5}),
        metric=lambda model: _damage(model, "TOYOTA"),
        expect="up",
    ),
    Probe(
        key="geographic_risk",
        case="2022_europe_energy",
        question="把波兰的地理邻近风险从 0.5 抬到 0.95，它的损失应当上升",
        mutate=lambda graph: _node(graph, "POL").update({"geographic_risk": 0.95}),
        metric=lambda model: _damage(model, "POL"),
        expect="up",
    ),
    Probe(
        key="substitute_edge",
        case="2018_trade_war",
        question="删掉「中国→越南」的替代边，越南的转单收益应当归零",
        mutate=lambda graph: graph.update(
            {"edges": [edge for edge in graph["edges"] if not (edge["source"] == "CHN" and edge["target"] == "VNM")]}
        ),
        metric=lambda model: _gain(model, "VNM"),
        expect="down",
    ),
)


@dataclass(frozen=True)
class ProbeResult:
    key: str
    case: str
    question: str
    expect: str
    baseline: float
    perturbed: float
    passed: bool

    def as_row(self) -> dict[str, object]:
        return {
            "检验": self.question,
            "基准值": round(self.baseline, 1),
            "扰动后": round(self.perturbed, 1),
            "预期": "上升" if self.expect == "up" else "下降",
            "结论": "通过" if self.passed else "**未通过**",
        }


def _run_one(case: backtest.Case, probe: Probe, seed: int = 7) -> ProbeResult:
    profile = case.profile
    seeds = (seed, 42, 2024)  # 多种子取均值：单次随机会掩盖真实的因果方向

    def simulate(graph: dict) -> StrategicSandboxModel:
        model = StrategicSandboxModel(
            graph,
            profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key="economic",
            step_days=case.step_days,
        )
        model.run(case.steps)
        return model

    def measure(graph: dict) -> float:
        values = []
        for current in seeds:
            model = StrategicSandboxModel(
                graph,
                profile,
                shock_target=case.epicenter,
                seed=current,
                transmission_key="economic",
                step_days=case.step_days,
            )
            model.run(case.steps)
            values.append(probe.metric(model))
        return sum(values) / len(values)

    baseline = measure(copy.deepcopy(case.graph))
    mutated_graph = copy.deepcopy(case.graph)
    probe.mutate(mutated_graph)
    perturbed = measure(mutated_graph)

    scale = max(abs(baseline), 0.1)
    change = (perturbed - baseline) / scale
    if abs(change) < probe.tolerance:
        passed = False
    else:
        passed = (change > 0) if probe.expect == "up" else (change < 0)
    return ProbeResult(
        key=probe.key,
        case=case.label,
        question=probe.question,
        expect=probe.expect,
        baseline=baseline,
        perturbed=perturbed,
        passed=passed,
    )


def run_suite(seed: int = 7) -> list[ProbeResult]:
    """跑全部反事实检验；案例缺卡片时自动跳过。"""
    case_index = {case.key: case for case in backtest.load_cases()}
    results: list[ProbeResult] = []
    for probe in PROBES:
        case = case_index.get(probe.case)
        if case is None:
            continue
        results.append(_run_one(case, probe, seed=seed))
    return results


def summary(results: list[ProbeResult]) -> str:
    passed = sum(1 for item in results if item.passed)
    return f"反事实行为检验：{passed}/{len(results)} 通过（检验因果方向，不依赖样本量）"
