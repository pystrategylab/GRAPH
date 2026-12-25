"""拓扑分析：社区划分（主观阵营之外的「客观耦合体」）与介数中心性（衢地）。

关于权重语义（原实现的核心 bug）：
    ``nx.betweenness_centrality(G, weight=w)`` 中的 w 是「距离」——越大代表越远。
    原代码直接传入关系强度 weight（8-10 表示关系最紧密），等于告诉算法「关系越铁走得越慢」，
    导致枢纽指数完全反向。
    这里显式把强度换算为距离 distance = 1 / weight，让「强连接」成为「短路径」。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx


@dataclass(frozen=True)
class TopologyReport:
    """一次拓扑计算的完整结果，供渲染、报告与 LLM 上下文复用。"""

    communities: tuple[tuple[str, ...], ...]
    betweenness: dict[str, float]
    #: 节点度数与星型中心（2026-12-16）：度=n-1 的节点会把介数顶成星型
    #: 构造值；这不是“发现枢纽”，界面与璇玑都必须显式标注。
    degrees: dict[str, int] = field(default_factory=dict)
    star_center: str = ""

    def community_index(self) -> dict[str, int]:
        return {node: idx for idx, camp in enumerate(self.communities) for node in camp}

    def community_of(self, node: str) -> int:
        return self.community_index().get(node, 0)

    def top_hubs(self, limit: int = 3) -> list[tuple[str, float]]:
        ranked = sorted(self.betweenness.items(), key=lambda item: item[1], reverse=True)
        return ranked[:limit]


def _distance_graph(graph: nx.Graph) -> nx.Graph:
    """构造只带 distance 属性的副本，避免污染业务图。"""
    weighted = nx.Graph()
    weighted.add_nodes_from(graph.nodes())
    for u, v, data in graph.edges(data=True):
        strength = float(data.get("weight", 1) or 1)
        weighted.add_edge(u, v, distance=1.0 / max(strength, 1e-9))
    return weighted


def _communities(graph: nx.Graph) -> tuple[tuple[str, ...], ...]:
    if graph.number_of_edges() == 0:
        camps = [(node,) for node in graph.nodes()]
    else:
        try:
            camps = [tuple(camp) for camp in nx.community.greedy_modularity_communities(graph, weight="weight")]
        except Exception:  # 退化图（自环、无权重等）不应中断推演
            camps = [(node,) for node in graph.nodes()]
    # 按规模降序，保证配色与展示顺序稳定
    camps.sort(key=len, reverse=True)
    return tuple(camps)


def analyze(graph: nx.Graph) -> TopologyReport:
    if graph.number_of_nodes() == 0:
        return TopologyReport(communities=(), betweenness={})
    betweenness = nx.betweenness_centrality(_distance_graph(graph), weight="distance")
    degrees = {node: graph.degree(node) for node in graph.nodes()}
    n = graph.number_of_nodes()
    star_center = next(
        (node for node, degree in degrees.items() if n > 2 and degree == n - 1),
        "",
    )
    return TopologyReport(
        communities=_communities(graph),
        betweenness=betweenness,
        degrees=degrees,
        star_center=star_center,
    )
