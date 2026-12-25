"""核心链路冒烟测试（无需 pytest）。

    python tests/smoke_test.py

覆盖：Schema 生成、LLM 输出清洗、四种传导模型、多模型对比、拓扑指标、
GDELT 解析与建图、混合赋权合并、渲染调用链、LLM 上下文结构。
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import networkx as nx  # noqa: E402

from core import backtest  # noqa: E402
from core import cards as card_store  # noqa: E402
from core import derive  # noqa: E402
from core import kb as kb_mod  # noqa: E402
from core import params_audit  # noqa: E402
from core import test_power  # noqa: E402
from core import transmission as tx  # noqa: E402
from core.advisor import attach_citations  # noqa: E402
from core.compare import run_comparison, verdict  # noqa: E402
from core.engine import StrategicSandboxModel  # noqa: E402
from core.gdelt import build_graph, parse_events  # noqa: E402
from core.intel import _normalize, merge_attributes  # noqa: E402
from core.metrics import analyze  # noqa: E402
from core.profiles import GEOPOLITICS, MACRO, MICRO  # noqa: E402
from core.schema import build_attribute_schema, build_schemas  # noqa: E402

SAMPLE = {
    "nodes": [
        {"id": "US", "label": "美国", "power": 95, "asset_multiplier": 2.0, "buffer_days": 90, "volatility": 0.2, "strategic_intent_group": 1},
        {"id": "CN", "label": "中国", "power": 88, "asset_multiplier": 2.5, "buffer_days": 85, "volatility": 0.2, "strategic_intent_group": 2},
        {"id": "TW", "label": "台积电", "power": 80, "asset_multiplier": 1.2, "buffer_days": 50, "volatility": 0.6, "strategic_intent_group": 1},
        {"id": "NL", "label": "阿斯麦", "power": 70, "asset_multiplier": 1.8, "buffer_days": 40, "volatility": 0.5, "strategic_intent_group": 1},
        {"id": "JP", "label": "日本", "power": 75, "asset_multiplier": 1.5, "buffer_days": 60, "volatility": 0.3, "strategic_intent_group": 1},
        {"id": "KR", "label": "韩国", "power": 65, "asset_multiplier": 2.2, "buffer_days": 45, "volatility": 0.4, "strategic_intent_group": 2},
    ],
    "edges": [
        {"source": "US", "target": "CN", "weight": 9, "type": "sanction"},
        {"source": "US", "target": "TW", "weight": 8, "type": "alliance"},
        {"source": "TW", "target": "CN", "weight": 10, "type": "trade"},
        {"source": "NL", "target": "TW", "weight": 9, "type": "trade"},
        {"source": "JP", "target": "TW", "weight": 7, "type": "trade"},
        {"source": "KR", "target": "CN", "weight": 6, "type": "trade"},
        {"source": "US", "target": "NL", "weight": 8, "type": "alliance"},
    ],
}


#: 链式微图：专门给期望值模型做守卫用。
#: SAMPLE 里所有节点都直连震中，于是「源的入场概率」和「更新顺序」两件事都不起作用——
#: 把它们改坏，SAMPLE 上的断言照样全绿（实测过）。这条 E→A→B→C→D 的链子，
#: 中部两条边权重只有 1.2，使 C、D 的入场概率降到 0.5 上下，两处设计才真正暴露出来。
CHAIN = {
    "nodes": [
        {"id": "E", "label": "震中", "power": 85, "asset_multiplier": 1.6, "buffer_days": 40, "volatility": 0.35, "strategic_intent_group": 1},
        {"id": "A", "label": "一跳", "power": 80, "asset_multiplier": 1.6, "buffer_days": 40, "volatility": 0.35, "strategic_intent_group": 1},
        {"id": "B", "label": "二跳", "power": 80, "asset_multiplier": 1.6, "buffer_days": 40, "volatility": 0.35, "strategic_intent_group": 1},
        {"id": "C", "label": "三跳", "power": 80, "asset_multiplier": 1.6, "buffer_days": 40, "volatility": 0.35, "strategic_intent_group": 1},
        {"id": "D", "label": "四跳", "power": 80, "asset_multiplier": 2.2, "buffer_days": 15, "volatility": 0.5, "strategic_intent_group": 1},
    ],
    "edges": [
        {"source": "E", "target": "A", "weight": 8, "type": "trade"},
        {"source": "A", "target": "B", "weight": 1.2, "type": "trade"},
        {"source": "B", "target": "C", "weight": 1.2, "type": "trade"},
        {"source": "C", "target": "D", "weight": 10, "type": "trade"},
    ],
}



def _install_pyvis_stub() -> None:
    class FakeNetwork:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.nodes: list = []
            self.edges: list = []

        def force_atlas_2based(self):
            return None

        def add_node(self, *args, **kwargs):
            self.nodes.append((args, kwargs))

        def add_edge(self, *args, **kwargs):
            self.edges.append((args, kwargs))

        def generate_html(self):
            return "<html>ok</html>"

    pyvis = types.ModuleType("pyvis")
    network = types.ModuleType("pyvis.network")
    network.Network = FakeNetwork
    pyvis.network = network
    sys.modules.setdefault("pyvis", pyvis)
    sys.modules.setdefault("pyvis.network", network)


def _gdelt_rows() -> list[list[str]]:
    """构造 export.CSV 形状的行（61 列），避免测试依赖网络。"""

    def row(a1, a2, quad, goldstein, mentions, tone, root="19"):
        cells = [""] * 61
        cells[7], cells[17] = a1, a2
        cells[28], cells[29] = root, str(quad)
        cells[30], cells[31], cells[34] = str(goldstein), str(mentions), str(tone)
        return cells

    return [
        row("USA", "CHN", 4, -7.5, 12, -3.2),
        row("CHN", "USA", 4, -8.0, 8, -4.0),
        row("CHN", "TWN", 3, -3.0, 5, -1.5),
        row("USA", "GBR", 2, 6.0, 4, 1.1),
        row("GOV", "USA", 1, 0.0, 2, 0.0),  # 非国家行为体，应剔除
        row("USA", "USA", 1, 0.0, 2, 0.0),  # 自环，应剔除
        ["too", "short"],
    ]

