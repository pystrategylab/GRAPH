"""多模型对比推演：同一张图、同一震中、同一随机种子，分别跑不同传导机制。

这一层的意义是把「推演结论」从「一个故事」变成「一组可对照的实验结果」：
如果 SIR 式与经济公式式给出的受创名单一致，说明拓扑结构本身是决定性的；
如果差异很大，说明结论高度依赖传导假设——这时任何单一叙事都不可轻信。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import networkx as nx

from . import transmission as tx
from .engine import RECOVERED, StrategicSandboxModel
from .profiles import Profile


@dataclass(frozen=True)
class Outcome:
    key: str
    label: str
    affected: int  # 受创节点数（含震中）
    recovered: int
    avg_damage: float  # 全图平均折损
    max_damage: float
    depth: int  # 级联深度：震中到最远受创节点的跳数
    top: tuple[tuple[str, float], ...]  # 受损最重的前三

    def as_row(self) -> dict[str, Any]:
        return {
            "传导模型": self.label,
            "受创节点": self.affected,
            "已出清": self.recovered,
            "级联深度": self.depth,
            "全网平均折损%": self.avg_damage,
            "最大折损%": self.max_damage,
            "受损前三": "、".join(f"{name}(-{value}%)" for name, value in self.top) or "—",
        }


def _depth(graph: nx.Graph, shock_target: str | None, damaged_ids: Iterable[str]) -> int:
    if not shock_target or shock_target not in graph:
        return 0
    lengths = nx.single_source_shortest_path_length(graph, shock_target)
    hops = [lengths[node] for node in damaged_ids if node != shock_target]
    return max(hops) if hops else 0


def _evaluate(key: str, model: StrategicSandboxModel) -> Outcome:
    rows = model.damage_report()
    total = len(rows) or 1
    damaged = [row for row in rows if row["damage_pct"] > 0.05]
    # 震中按定义必然折损，不参与"受损前三"——否则每一行都是震中排第一，看不出谁最惨
    victims = [row for row in damaged if row["id"] != model.shock_target]
    snapshot = model.snapshot()
    statuses = [agent.status for agent in model.agents.values()]
    return Outcome(
        key=key,
        label=model.model_label,
        affected=model.active_count(),
        recovered=statuses.count(RECOVERED),
        avg_damage=round(sum(row["damage_pct"] for row in rows) / total, 1),
        max_damage=round(max((row["damage_pct"] for row in rows), default=0.0), 1),
        depth=_depth(snapshot, model.shock_target, [row["id"] for row in damaged]),
        top=tuple((row["entity"], row["damage_pct"]) for row in victims[:3]),
    )


def run_comparison(
    data: dict[str, Any],
    profile: Profile,
    shock_target: str | None,
    steps: int,
    seed: int,
    keys: Iterable[str] | None = None,
    step_days: int | None = None,
) -> list[Outcome]:
    """对每种传导模型独立跑一遍，返回可排序的对照结果。"""
    selected = list(keys) if keys else [option.key for option in tx.available([f.name for f in profile.node_fields])]
    outcomes: list[Outcome] = []
    for key in selected:
        model = StrategicSandboxModel(
            data,
            profile=profile,
            shock_target=shock_target,
            seed=seed,
            transmission_key=key,
            step_days=step_days,
        )
        model.run(steps)
        outcomes.append(_evaluate(key, model))
    return outcomes


def verdict(outcomes: list[Outcome]) -> str:
    """给出一句可读的对照结论，避免用户盯着表格自己猜。"""
    if len(outcomes) < 2:
        return ""
    counts = {outcome.affected for outcome in outcomes}
    worst = max(outcomes, key=lambda outcome: outcome.avg_damage)
    mildest = min(outcomes, key=lambda outcome: outcome.avg_damage)
    if len(counts) == 1:
        return "各模型受创节点数一致：结论主要由拓扑结构决定，对传导假设不敏感。"
    spread = round(worst.avg_damage - mildest.avg_damage, 1)
    return (
        f"受创规模在 {min(counts)}–{max(counts)} 个节点之间浮动，"
        f"平均折损最多相差 {spread} 个百分点：结论显著依赖传导假设，"
        f"请优先采信与领域机理相符的模型（{worst.label} 最悲观，{mildest.label} 最乐观）。"
    )
