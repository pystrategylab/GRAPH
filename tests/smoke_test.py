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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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


def test_schemas() -> None:
    for profile in (GEOPOLITICS, MACRO, MICRO):
        schemas = build_schemas(profile)
        assert "strategic_intent_group" in schemas.node.model_fields
        assert set(schemas.relation_keys) == {relation.key for relation in profile.relations}
    assert "asset_multiplier" in build_schemas(MACRO).node.model_fields
    # 地缘版与宏观版共用国家口径字段
    assert "asset_multiplier" in build_schemas(GEOPOLITICS).node.model_fields
    assert "buffer_days" in build_schemas(GEOPOLITICS).node.model_fields


def test_normalize() -> None:
    dirty = {
        "nodes": [
            {"id": "US", "label": "美国", "power": 95.6, "asset_multiplier": 9.9, "buffer_days": -5, "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "CN", "label": "中国", "power": 88, "asset_multiplier": 2.0, "buffer_days": 90, "volatility": 0.2, "strategic_intent_group": 2},
            {"id": "US", "label": "重复节点", "power": 1, "strategic_intent_group": 1},
            {"id": "", "label": "空 id", "power": 1, "strategic_intent_group": 1},
            {"id": "TW", "label": "台积电", "power": 80, "asset_multiplier": 1.2, "buffer_days": 70, "volatility": 0.6, "strategic_intent_group": 1},
        ],
        "edges": [
            {"source": "US", "target": "CN", "weight": 12, "type": "sanction"},
            {"source": "CN", "target": "US", "weight": 9, "type": "trade"},
            {"source": "US", "target": "GHOST", "weight": 5, "type": "trade"},
            {"source": "US", "target": "US", "weight": 5, "type": "trade"},
            {"source": "CN", "target": "TW", "weight": 0, "type": "不存在的关系"},
        ],
        "analytical_summary": "  摘要  ",
    }
    clean = _normalize(dirty, MACRO)
    assert [node["id"] for node in clean["nodes"]] == ["US", "CN", "TW"]
    assert clean["nodes"][0]["power"] == 96  # 越界值收敛
    assert clean["nodes"][0]["asset_multiplier"] == 6.0 and clean["nodes"][0]["buffer_days"] == 0
    assert len(clean["edges"]) == 2  # 悬空边、自环、重复无向边被剔除
    assert clean["edges"][0]["weight"] == 10
    assert clean["edges"][1]["type"] == "sanction"  # 非法关系回落到默认值
    assert clean["analytical_summary"] == "摘要"


def test_engine() -> None:
    model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42)
    model.run(6)
    assert model.step_count == 6
    assert model.agents["TW"].status == "Crisis"
    assert abs(model.agents["TW"].power - 80 * 0.7) < 1e-6  # 震中只承受一次初始冲击

    rows = {row["id"]: row for row in model.damage_report()}
    assert rows["TW"]["damage_pct"] == 30.0
    assert max(row["damage_pct"] for row in model.damage_report()) < 55  # 不再出现重复受击归零
    assert rows["KR"]["damage_pct"] > 0  # 经中国二级传导受损，说明多跳有效

    # 同种子可复现
    left = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=7)
    right = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=7)
    left.run(5)
    right.run(5)
    assert [agent.power for agent in left.agents.values()] == [agent.power for agent in right.agents.values()]

    # 脏数据与不存在的震中不应中断
    broken = dict(SAMPLE, edges=SAMPLE["edges"] + [{"source": "US", "target": "NOPE", "weight": 3, "type": "trade"}])
    tolerant = StrategicSandboxModel(broken, GEOPOLITICS, shock_target="NOPE", seed=1)
    tolerant.run(3)
    assert tolerant.graph.number_of_edges() == 7
    assert tolerant.shock_active is False


def test_metrics() -> None:
    model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42)
    model.run(6)
    graph = model.snapshot()
    report = analyze(graph)
    assert report.communities and len(report.communities) == 2
    assert report.top_hubs(1)[0][0] == "TW"  # 强度=1/距离 后，枢纽确实是台积电

    legacy = nx.betweenness_centrality(graph, weight="weight")  # 旧实现：强度当距离
    assert legacy["TW"] < report.betweenness["TW"]

    empty = analyze(nx.Graph())
    assert empty.communities == () and empty.betweenness == {}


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


def test_render_and_context() -> None:
    _install_pyvis_stub()
    from core.advisor import build_context
    from core.render import render_network_html

    model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42)
    model.run(4)
    graph = model.snapshot()
    report = analyze(graph)

    assert render_network_html(graph, report, MACRO) == "<html>ok</html>"

    context = build_context(model, graph, report, MACRO)
    assert context["simulation"]["steps"] == 4
    assert context["simulation"]["shock_target"] == "TW"
    assert context["math_calculations"]["top_hubs"][0]["entity"] == "台积电"
    assert all("strategic_intent_group" in node for node in context["nodes"])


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


def test_transmission_models() -> None:
    assert {"fixed", "economic", "sir", "threshold"} <= set(tx.REGISTRY)

    for key in ("fixed", "economic", "sir", "threshold"):
        model = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42, transmission_key=key)
        model.run(6)
        assert model.transmission.key == key, key
        assert model.agents["TW"].status == "Crisis"
        assert model.agents["TW"].power > 0

    # SIR 有康复期：跑够步数后必须出现 Recovered，且康复节点不再传播
    sir = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=42, transmission_key="sir")
    sir.run(10)
    statuses = [agent.status for agent in sir.agents.values()]
    assert "Recovered" in statuses, statuses

    # 阈值级联是确定性的：同种子两次完全一致
    left = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=1, transmission_key="threshold")
    right = StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=1, transmission_key="threshold")
    left.run(4)
    right.run(4)
    assert [a.power for a in left.agents.values()] == [a.power for a in right.agents.values()]

    # 三个档案都应具备完整的动力学字段，因此五个传导模型全部可选
    expected = {"fixed", "economic", "expectation", "sir", "threshold"}
    for current in (GEOPOLITICS, MACRO, MICRO):
        keys = {option.key for option in tx.available([f.name for f in current.node_fields])}
        assert keys == expected, (current.key, keys)
    # 期望值模型是「同台对照」的第五个，不夺默认位——否则回测四套基线的可比性就断了
    assert tx.DEFAULT_KEY == "economic", tx.DEFAULT_KEY


def test_expectation_determinism() -> None:
    """期望值模型必须**跨种子完全相同**，否则它治不了双峰。"""
    runs = [
        StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=seed, transmission_key="expectation")
        for seed in (1, 7, 42, 999)
    ]
    for sim in runs:
        sim.run(6)
    baseline = [round(a.power, 6) for a in runs[0].agents.values()]
    for sim in runs[1:]:
        assert [round(a.power, 6) for a in sim.agents.values()] == baseline

    # 对照：经济公式在同一批种子上应当给出不同结果（否则本测试没有证明力）
    seeds = tuple(range(1, 21))
    economic = [
        StrategicSandboxModel(SAMPLE, MACRO, shock_target="TW", seed=seed, transmission_key="economic")
        for seed in seeds
    ]
    for sim in economic:
        sim.run(6)
    powers = {tuple(round(a.power, 6) for a in sim.agents.values()) for sim in economic}
    assert len(powers) > 1, powers

    # 期望值模型与「经济公式多种子均值」应当接近：两者只差随机性。
    #
    # ★ 但**双峰节点必须排除**：极差大到一定程度，说明这个节点的结局根本不是
    # 「一个值 ± 噪声」，而是「命中」与「不命中」两簇，此时 20 个种子的均值
    # 落在两簇中间，**它本身就不是任何一个结局**，拿它当基准去量期望值模型，
    # 量到的是「两簇之间的距离」，不是偏差。
    #
    # 实测（2026-11-13）：SAMPLE 上 KR 极差 27.9（其余节点都 < 1.1）。撤掉
    # `asset_multiplier` 之前极差 30.2、gap 2.4%；之后极差 27.9、gap 5.5%。
    # **双峰两边都成立**，只是损害变小后 gap 在相对量上被放大——所以这不是
    # 改动引入的退化，排除它也不会让真正的偏差过关。
    #
    # 判据用「极差 / 初始实力」而不是写死节点名：节点名会随样例图变化而失效。
    BIMODAL_SPREAD = 0.10
    worst = 0.0
    worst_node = ""
    compared = 0
    bimodal: list[tuple[str, float]] = []
    for node in economic[0].agents:
        base = economic[0].agents[node].initial_power or 1e-9
        vals = [sim.agents[node].power for sim in economic]
        spread = (max(vals) - min(vals)) / base
        if spread > BIMODAL_SPREAD:
            bimodal.append((node, spread))
            continue
        compared += 1
        mean_power = sum(vals) / len(vals)
        gap = abs(runs[0].agents[node].power - mean_power) / base
        if gap > worst:
            worst, worst_node = gap, node
    # 全跳过就等于没测：必须至少有一个节点真的被比过
    assert compared >= 3, f"可比节点只剩 {compared} 个，双峰排除过宽：{bimodal}"
    # 5% 的相对实力：不是精度指标，而是「同一套算式的两种读法不应讲出两个故事」
    assert worst < 0.05, (worst_node, worst, f"双峰已排除：{bimodal}")


def test_expectation_chain() -> None:
    """链式图上的两道守卫——SAMPLE 上抓不到的两处设计。

    实测：把「入场概率加权」或「同步更新」任一改坏，SAMPLE 的断言全绿。
    链式图上两者分别表现为「链尾偏 21pp」与「方差 0.02」，都远超阈值。
    """
    steps = 6

    def ratios(model_key: str, seed: int) -> dict[str, float]:
        sim = StrategicSandboxModel(CHAIN, MACRO, shock_target="E", seed=seed, transmission_key=model_key)
        sim.run(steps)
        return {n: sim.agents[n].power / (sim.agents[n].initial_power or 1.0) for n in sim.agents}

    # ① 同步更新：期望模型必须对种子完全不敏感（异步更新会让它差出 0.02）
    deterministic = [ratios("expectation", seed) for seed in (1, 7, 42, 999)]
    for node in deterministic[0]:
        seen = {round(run[node], 9) for run in deterministic}
        assert len(seen) == 1, (node, seen)

    # ② 入场概率加权：期望值要落在经济公式多种子均值附近。
    # 阈值 8% 取实测（正确实现 4.3pp）与变异（去掉加权后链尾 21.2pp）之间。
    economic = [ratios("economic", seed) for seed in range(1, 21)]
    for node in deterministic[0]:
        mean = sum(run[node] for run in economic) / len(economic)
        gap = abs(deterministic[0][node] - mean)
        assert gap < 0.08, (node, deterministic[0][node], mean)


def test_parameter_hygiene() -> None:
    """生产路径上不允许出现「声明了却从不读取」的参数。

    真实故障：`cost_rigidity_rate = 0.08` 声明了、注释写着「成本刚性每步侵蚀的强度系数」，
    全库零读取——`settle_costs` 早就改成会计恒等式了，这个系数是旧实现的遗留。
    它比魔数更坏：**调它什么都不会发生**，于是人会以为「模型对成本刚性不敏感」，
    进而去别处找原因。

    计数用 AST 数 `Load`，不数文本出现：只在注释/文档里被提到的死参数，
    文本计数会把它误判成"有引用"。
    """
    dead = params_audit.dead_params()
    assert dead == [], dead
    counts = params_audit.read_counts()
    for name in params_audit.production_params():
        assert counts.get(name, 0) >= 1, name

    # `min_margin` 是残值下限（语义护栏），实测对 10 个历史案例一次都没生效。
    # 这条给「它是惰性参数」这个说法上锁：哪天它开始触顶，这里会红，
    # 提醒重新审视那个 0.05，而不是让它悄悄变成封顶值。
    saturated: list[str] = []
    for case in backtest.load_cases():
        sim = StrategicSandboxModel(
            case.graph,
            case.profile,
            shock_target=case.epicenter,
            seed=1,
            transmission_key="expectation",
            step_days=case.step_days,
        )
        sim.run(case.steps)
        saturated += [f"{case.key}:{row['id']}" for row in sim.damage_report() if row.get("saturated")]
    assert saturated == [], saturated


def test_impact_has_no_hidden_probability_cap() -> None:
    """缓冲为 0 时 impact 必须能打到 1.0——不许有静默的概率上限。

    ``impact = hit / (buffer + hit)``，buffer = 0 ⇒ impact 恒为 1（hit > 0 时）。
    旧代码在这里写 ``probability = min(impact, 0.95)``：那是个**永远不生效的死上限**
    （实测 10 个案例 650 次 assess 调用零触发），而它真生效时会把「必定命中」
    悄悄压成「95% 命中」，且不留任何痕迹——属于「钳制掩盖建模问题」。

    这条是行为级断言：把 ``min(..., 0.95)`` 加回去，probability 会从 1.0 掉到 0.95，
    立即变红。同时钉住 ``remaining = 1 − severity_scale × impact`` 的形状——
    它是**斜率**不是上限，impact 打满时折损正好等于 ``severity_scale``。
    """
    graph = {
        "nodes": [
            {"id": "E", "label": "震中", "power": 85, "asset_multiplier": 2.0, "buffer_days": 30, "volatility": 0.2},
            {"id": "Z", "label": "零缓冲", "power": 80, "asset_multiplier": 2.0, "buffer_days": 0, "volatility": 0.2},
        ],
        "edges": [{"source": "E", "target": "Z", "weight": 10, "type": "trade"}],
    }
    sim = StrategicSandboxModel(graph, MACRO, shock_target="E", seed=1, transmission_key="economic", step_days=365)
    cascade = tx.EconomicCascade()
    probability, remaining = cascade.assess(sim, sim.agents["Z"], sim.agents["E"], 10.0, "trade")

    assert probability == 1.0, probability
    assert abs(remaining - (1.0 - cascade.severity_scale)) < 1e-9, remaining


def test_param_names_match_their_arithmetic() -> None:
    """参数名必须和算式说的是同一件事——``max_damage`` 事件。

    `max_damage = 0.5` 曾被 docstring 描述为「折损系数上限 50%」。代码是
    ``remaining = 1 − max_damage × impact``，对 impact **线性**，所以 0.5 是斜率不是上限。
    实测 impact 中位 0.38、最大 0.932、**一次都没到 1.0**——一个从不被触到的上限
    不构成上限。已改名 ``severity_scale``。

    审计靠 ``dir(EconomicCascade)`` 自动发现参数，所以这里一并钉住「改名后审计仍认得出」，
    否则改名会静默把一行从报告里抹掉。
    """
    assert not hasattr(tx.EconomicCascade, "max_damage"), "旧名 max_damage 残留"
    assert hasattr(tx.EconomicCascade, "severity_scale")
    assert "severity_scale" in params_audit.production_params()
    markdown = params_audit.format_markdown(params_audit.audit(), len(backtest.load_cases()))
    assert "`severity_scale`" in markdown


def test_conflict_dimension_has_support() -> None:
    """对峙维度不能只有一例支撑——单例维度的极差由那一个点决定。

    这条守的是数据，不是逻辑：`test_conflict_channel` 已经用合成图证明了机制正确，
    但机制正确不等于这一维在**同构坐标里**有判据力。全库只有一例非零时，
    极差就是那一例的值，任何微小差异都会被归一到满格（见 `MIN_SPAN` 的注释）。

    2026-11-13 之前正是这个状态：`conflict_share` 全库只有 1979 年英国一处非零 0.029。
    补上 1973 年英国（NUM 加班禁令 → 三日报工作制）后有两例，极差升到 0.077。
    """
    from core import analogue

    fps = [fp for fp in analogue.fingerprints(include_scenario=False) if fp.key in analogue.PHENOMENON]
    holders = sorted(fp.key for fp in fps if fp.values["conflict_share"] > 0)
    assert len(holders) >= 2, f"对峙维度只有一例支撑：{holders}"
    # 两例之外还得真的分布开：极差不过闸的话，这一维会被 MIN_SPAN 整体跳过，
    # 那「有支撑」就是名义上的。跳过是允许的，但必须意识到它没在起作用。
    span = analogue.feature_ranges(fps)["conflict_share"]
    if span <= analogue.MIN_SPAN:
        # 不报错：数据可能确实还没补齐。但要把事实说出来，别让报告继续声称它承重。
        print(f"    [注意] conflict_share 极差 {span:.3f} ≤ MIN_SPAN，该维在当前库中被跳过")


def test_conflict_magnitude_anchored() -> None:
    """对峙成本必须落在史料能支撑的量级内，不能靠放大系数硬顶上去。

    两个锚点，都用可数的量，**都不涉及真值排序**（否则就是拿答案反推参数）：

      1979 英国：「不满之冬」罢工损失约 2974 万个工作日 ÷ 当时约 62.5 亿个年工作日
                  ≈ 0.48% 直接产出损失，乘 1.5–2 倍供应链中断 ⇒ 0.7%–1.0%。
      1973 英国：NIESR 1975 年报记 1974 年全部工业指数跌近 3%（制造业 −2%），
                  其中对峙的额外贡献约 1.5pp。

    旧值 `CONFLICT_AMPLIFY = 15` 让 1973 英国产生 11.3% 的对峙损失、gdp 口径合计
    14.5%，而同口径史料是 3% 量级——高估 5 倍。更麻烦的是它曾「对上」1979 卡的
    6.8% 锚点，但那个锚点是 1980 年工业生产降幅，主因是英镑升值 30%–40% 与利率 17%
    （见该卡 magnitude_basis 的归因警告）：**两个错误互相抵消出一个好看的比值**。
    """
    case = next(c for c in backtest.load_cases() if c.key == "1973_oil_crisis")
    sim = StrategicSandboxModel(
        case.graph, case.profile, shock_target=case.epicenter, seed=7,
        transmission_key="expectation", step_days=case.step_days,
    )
    sim.run(case.steps)
    row = next(r for r in sim.damage_report() if r["id"] == "GBR")
    assert 0.4 <= row["conflict_pct"] <= 3.0, row
    assert row["gdp_loss_pct"] <= 8.0, row
    # 1973 的排序必须回到真值的形状：日本最重。这条不是"调参调出来的"——
    # 它是量级修正的副产品；若有人把放大系数调回去，它会红。
    #
    # ★ 原来这里还断言了 `ITA > GBR`。撤掉国家尺度上的 `asset_multiplier` 之后
    # 它红了，而**红得对**：查 1973 卡，意英两国除 `asset_multiplier`（2.7 / 2.5）
    # 之外所有参数几乎逐字相同——`stock_days` 都是 45、`self_sufficiency` 都是 0.01、
    # `volatility` 0.60 / 0.55、`commodity_import_share` 0.013 / 0.012。
    # 也就是说那条断言**实质是在断言 asset_multiplier 的排序**，而国家的权益乘数
    # 是本轮刚论证过没有定义的量（真实宏观杠杆率日本最高，卡上最低）。
    #
    # 真值侧核实（IMF IFS《Oil Imports as a Share of GNP》，FRASER 转载 1980）：
    #   1973（涨价前）意大利 2.21%、英国 2.27% —— **英国略高**
    #   1974（涨价后）意大利 5.68%、英国 5.40% —— 意大利反超
    #   增量：意大利 +3.47pp、英国 +3.13pp，只差 0.34pp
    # 所以「意大利重于英国」在真值里是一个 0.3pp 量级的差，而模型能给出的
    # 可靠分辨率远大于它。断言它 = 断言噪声。
    # 历史评价上意大利确实最惨（「The plight of Italy is the most serious」，
    # 借债＋进口限制都止不住外流），但那来自**国际收支与借债能力**这条模型
    # 没有的通道，不是石油账单本身 —— 记为数据缺口，不拿排序去冒充。
    victims = {r["id"]: r["damage_pct"] for r in sim.damage_report() if r["id"] in ("JPN", "ITA", "GBR")}
    assert victims["JPN"] == max(victims.values()), victims
    # 日本必须**显著**最重，而不只是排第一：0.5pp 的领先说明石油依赖这条通道塌了
    assert victims["JPN"] - sorted(victims.values())[-2] > 0.5, victims


def test_amplitude_dispersion_flagged() -> None:
    """案例内部比值极差超过一倍时，报告必须明写出来，不许只用中位数压平。

    为什么要有这条：幅度对账的案例级读数是**节点中位数**，它对单个偏得离谱的
    节点完全无感。2026-11-13 就出现过这种读法——1979 的英国是 0.3×、意大利是
    1.2×，案例中位数却是 0.8×，于是「1979 稳定在 0.9–1.1×」这句写进报告两轮没
    人发现是错的。

    两段断言，分工不同：

    1. **判定逻辑用合成比值钉边界**。原先这版是遍历真实卡片、只对「恰好散度大」的
       案例断言，于是 2026-11-13 重填 `commodity_import_share` 后全库极差从 3.0 收到
       1.6 倍，测试就一直在跑空分支（打印「无样本」然后通过）——**这等于没测**。
       合成输入与卡片数据解耦，卡片怎么修都不会让它失效。
    2. **接线用源码断言钉住**。光有函数没用，`format_markdown` 里的调用被删掉时，
       函数会变成死代码而逻辑测试依然全绿。所以再确认那个调用点还在。
    """
    note = backtest.amplitude_dispersion_note
    # 极差 4 倍：必须披露，且两头数字都要写出来（不能只说「不齐」而不给范围）
    text = note([0.3, 0.8, 1.2])
    assert text is not None, "极差 4 倍却没有披露"
    assert "0.3×" in text and "1.2×" in text, text
    assert "中位数会把它压平" in text, "披露要说明为什么不能只读中位数"
    # 恰好 2 倍：边界按「≥」算，仍要披露
    assert note([0.5, 1.0]) is not None, "极差正好 2 倍应披露"
    # 极差 1.6 倍：不触发（避免把正常离散当成异常刷屏）
    assert note([0.7, 1.1]) is None, "极差 1.6 倍不该触发"
    assert note([1.1, 1.3, 1.6]) is None, "极差 1.45 倍不该触发"
    # 单点无从比较
    assert note([0.3]) is None, "单点不该触发"
    assert note([]) is None, "空集不该触发"

    # 接线：判定函数必须真的被 format_markdown 调用
    import inspect

    source = inspect.getsource(backtest.format_markdown)
    assert "amplitude_dispersion_note(case_ratios)" in source, (
        "format_markdown 没有调用 amplitude_dispersion_note —— 判定函数成了死代码"
    )



def test_magnitude_caliber_declared() -> None:
    """有幅度锚点就必须写清「这个数实际测的是什么」。

    `magnitude_kind` 只区分 gdp / output，不足以判断史料与模型输出是不是同一个量。
    1979 卡曾把「1980 年工业生产指数降幅」填进 gdp 口径，而该口径按定义是
    `进口账单占 GDP × (m^(1+ε) − 1)`——工业国的账单只占 GDP 1%–5%，乘 1.5 上限约 3%，
    6.8% 结构上无法表达。少了这个字段，谁都没法在评审时看出错配。
    """
    report = backtest.run()
    missing = [case.key for case in report.cases if case.truth_magnitude and not case.magnitude_caliber]
    assert not missing, f"以下案例给了幅度却没声明口径：{missing}"
    suspects = [
        case.key
        for case in report.cases
        if case.truth_magnitude
        and case.magnitude_kind == "gdp"
        and any(token in case.magnitude_caliber for token in ("工业生产指数", "产出降幅"))
    ]
    if suspects:
        print(f"    [注意] {suspects} 声明为 gdp 口径但史料是产出降幅——比值不可解释，待换口径")


def test_magnitude_ceiling_disclosed() -> None:
    """超出「本口径结构上限」的锚点，必须在报告里逐个点名，且不计入总体倍数。

    上限 = `commodity_import_share × (m^(1+ε) − 1)`，其中 m^(1+ε) 是**账单倍数**
    （价格涨到 m 倍、量按 m^ε 收缩）。这是该通道**能表达的最大损失**，由卡片输入决定。
    史料数越过它，比值就不再含模型质量信息——要么史料是别的口径，要么卡片占比填低了。
    两种情况都必须披露，否则「模型准不准」会被填错的输入回答。

    这里**必须调用与模型同一个换算函数**（2026-11-13 加数量响应时踩过）：测试若自己
    再写一遍 `multiple - 1`，上限会算成 3.9% 而报告印 3.4%，两边对不上时第一反应是
    「报告没披露」，实际是测试在验一个已经不存在的公式。
    """
    report = backtest.run()
    md = backtest.format_markdown(report)
    elasticity = tx.IMPORT_DEMAND_ELASTICITY
    over = 0
    for case in report.cases:
        if not case.truth_magnitude or case.magnitude_kind != "gdp":
            continue
        multiple = float((case.graph.get("price_shock") or {}).get("multiple") or 0.0)
        if multiple <= 1.0:
            continue
        share = {
            node.get("id"): float(node.get("commodity_import_share") or 0.0)
            for node in case.graph.get("nodes", [])
        }
        hits = []
        factor = tx.import_bill_factor(multiple, elasticity)
        for node, truth in case.truth_magnitude.items():
            cap = share.get(node, 0.0) * (factor - 1.0) * 100.0
            if cap > 0 and truth > cap * 1.05:
                hits.append((node, truth, cap))
        if not hits:
            continue
        over += len(hits)
        assert f"有 {len(hits)} 个锚点超出本口径的结构上限" in md, case.key
        for node, truth, cap in hits:
            assert f"史料 {truth:.1f}% > 上限 {cap:.1f}%" in md, (case.key, node)
    if not over:
        print("    [注意] 当前没有超上限锚点，本测试未实际覆盖任何案例（说明各卡占比都填对了）")


def test_price_shock_caliber_declared() -> None:
    """价格冲击必须声明「这个倍数是峰价、年均价，还是进口单价」。

    为什么这不是措辞问题：`settle_prices` 的输出是
    「进口账单占 GDP × (m^(1+ε) − 1)」，量纲是**短期弹性的年度量**。乘峰价得到的是压力上限，
    乘年均价才接近已实现账单。1979 卡两种口径分别是 2.5 与 2.2，比值整体差 20%，
    而它乘在所有国家的折损上。不声明，读者只会看到「模型比史料高 30%」，
    却看不出其中一半是「峰价 vs 年均」造成的。

    合成输入部分钉枚举校验（三值之外必须报错），避免有人拼一个 `peako` 之类的变体静默通过。
    """
    from core import cards

    # ① 枚举校验：合法值放行，拼错必须报错（防有人写 `peako` 这类变体静默通过）
    payload = {
        "key": "x",
        "label": "x",
        "profile": "macro",
        "epicenter": "A",
        "actors": [
            {"id": "A", "label": "A", "role": "震中"},
            {"id": "B", "label": "B", "role": "受害方"},
        ],
        "relations": [{"source": "A", "target": "B"}],
        "price_shock": {"multiple": 2.0, "caliber": "peak", "share_caliber": "oil_import_bill"},
    }
    errors, warns = cards.validate(payload, strict=False)
    assert not any("caliber" in item for item in errors + warns), (errors, warns)

    payload["price_shock"] = {"multiple": 2.0, "caliber": "peako", "share_caliber": "oil_import_bill"}
    errors, _ = cards.validate(payload, strict=False)
    assert any("caliber" in item for item in errors), errors

    payload["price_shock"] = {"multiple": 2.0, "share_caliber": "oil_import_bill"}
    _, warns = cards.validate(payload, strict=False)
    assert any("caliber" in item for item in warns), warns

    payload["price_shock"] = {"multiple": 0.8, "caliber": "peak", "share_caliber": "oil_import_bill"}
    errors, _ = cards.validate(payload, strict=False)
    assert any("multiple" in item for item in errors), errors

    # ② 真实卡片：有 price_shock 就必须有合法 caliber
    report = backtest.run()
    missing: list[str] = []
    bad: list[str] = []
    for case in report.cases:
        shock = case.graph.get("price_shock") or {}
        if not shock:
            continue
        caliber = str(shock.get("caliber") or "")
        if not caliber:
            missing.append(case.key)
        elif caliber not in cards.PRICE_SHOCK_CALIBERS:
            bad.append(f"{case.key}:{caliber}")
    assert not missing, f"以下卡有价格冲击但未声明 caliber：{missing}"
    assert not bad, f"caliber 不在 {'/'.join(cards.PRICE_SHOCK_CALIBERS)} 内：{bad}"

    # ③ 报告要把它写出来（只在有幅度锚点的案例里渲染）
    md = backtest.format_markdown(report)
    priced = [c for c in report.cases if c.truth_magnitude and (c.graph.get("price_shock") or {})]
    assert priced, "当前没有带锚点的价格型案例，本测试的第三段无从校验"
    for case in priced:
        assert "价格倍数口径：" in md, case.key


def test_gdp_amplitude_is_input_product() -> None:
    """gdp 口径的幅度读数是「占比 × (m^(1+ε) − 1)」的乘积，必须自我披露，不能当模型精度。

    2026-11-13 实测（`_probe_identity.py`）：三个价格型案例的 11 个锚点，
    `gdp_loss_pct` 与 `commodity_import_share × (m^(1+ε) − 1)` 的差都在 0.05pp 内
    （当时 ε=0；加数量响应后仍是这个乘积，只是因子从 m−1 变成 m^(1+ε)）
    ——因为 `settle_prices` 就是这么写的，而 `gdp_loss_pct = 1 − (1 − price_damage)(1 − conflict)`。
    这些节点 `conflict_sensitivity = 0`，于是两者恒等。

    推论比数值本身重要：**在这个口径里，国别次序完全由卡片占比决定**，级联/替代/分配
    一个字都没参与。报告若把它呈现成「模型折损约为史料的 1.2 倍」，读者会去调
    `severity_scale`——而那个参数根本不在这个算式里。

    **同日加了数量响应之后，这段结论仍然成立**：新的闭式解是
    `占比 × (m^(1+ε) − 1)`，右端三项（占比、m、ε）依旧全部外部给定，级联仍没参与。
    所以披露句没被删、只是换了公式——这正是当初把判据写成「数值吻合」而不是
    「写死一句话」的用处：机制真进来那天它会自己红，而这里它没红，说明**独立变量
    的个数和来源没有变**。

    三段断言：① ε=0 时的退化形式（保证这是加法不是换算式）；② ε≠0 时的新闭式解，
    并用**反向断言**证明老锚点值不再吻合；③ 真实案例钉「披露确实出现」。
    """
    note = backtest.input_product_note

    # ① ε=0 → 完全退化为 m − 1，老口径的合成输入必须仍然成立（向后兼容）
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.5}, ["A", "B"], 0.0) is not None
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.9}, ["A", "B"], 0.0) is None
    # 容差内（0.2pp）仍算吻合：3.0 vs 预测 3.0、1.5+0.15=1.65
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.65}, ["A", "B"], 0.0) is not None
    # 少于两个可对账节点 → 不比（单点无所谓「次序」）
    assert note(2.5, {"A": 0.02}, {"A": 3.0}, ["A"], 0.0) is None
    # 占比为 0 的节点跳过（它本来就不进这个通道），不该被当成「对不上」而否掉披露
    assert note(
        2.5,
        {"A": 0.02, "B": 0.0, "C": 0.01},
        {"A": 3.0, "B": 9.9, "C": 1.5},
        ["A", "B", "C"],
        0.0,
    ) is not None

    # ② ε≠0：账单倍数必须比价格倍数小（量跟着价格缩），且新闭式解逐点吻合
    factor = tx.import_bill_factor(2.5, -0.08)
    assert abs(factor - 2.5**0.92) < 1e-12, factor
    assert factor < 2.5, "有数量响应时账单涨不过价格"
    assert tx.import_bill_factor(2.5, 0.0) == 2.5, "ε=0 必须精确退化为 m（否则这是换算式不是加法）"
    assert tx.import_bill_factor(1.0, -0.5) == 1.0, "平价冲击不该被弹性放大"
    new_anchor = {"A": 0.02 * (factor - 1.0) * 100.0, "B": 0.01 * (factor - 1.0) * 100.0}
    assert note(2.5, {"A": 0.02, "B": 0.01}, new_anchor, ["A", "B"], -0.08) is not None
    # **反向**：按老公式（m − 1）算出来的锚点，在 ε≠0 时必须判为不吻合。
    # 没有这条，上面那句"换了公式"可能只是「两点都落在容差里」的巧合。
    assert note(2.5, {"A": 0.02, "B": 0.01}, {"A": 3.0, "B": 1.5}, ["A", "B"], -0.08) is None

    # ③ 真实案例：每个 gdp 口径锚点案例都必须被判为「输入乘积」并出现在报告里
    report = backtest.run()
    md = backtest.format_markdown(report)
    checked = 0
    for case in report.cases:
        if not case.truth_magnitude or case.magnitude_kind != "gdp":
            continue
        multiple = float((case.graph.get("price_shock") or {}).get("multiple") or 0.0)
        if multiple <= 1.0:
            continue
        share = {
            node.get("id"): float(node.get("commodity_import_share") or 0.0)
            for node in case.graph.get("nodes", [])
        }
        scores = [item for item in report.scores if item.case_key == case.key]
        if not scores:
            continue
        best = max(scores, key=lambda item: (item.overlap, -(item.amplitude_error or 1e9)))
        text = note(multiple, share, best.mean_loss, list(case.truth_magnitude), tx.IMPORT_DEMAND_ELASTICITY)
        assert text is not None, (
            f"{case.key}：读数不再等于「占比 × (m^(1+ε) − 1)」——"
            f"说明该通道新增了机制成分，报告口径与本节结论都必须同步改"
        )
        checked += 1
        assert "完全由卡片输入决定" in md, case.key
        # 峰价口径的额外告警：把峰价乘年度账单，得到的是压力上限而非可实现值。
        # 不写这一句，读者会把比值读成「模型高估 X%」，从而去调一个不进算式的参数。
        if (case.graph.get("price_shock") or {}).get("caliber") == "peak":
            assert "压力上限" in md, f"{case.key}：峰价口径没有披露「比值天然偏高」的原因"
    assert checked, "当前没有 gdp 口径的价格型锚点案例，本测试的第二段无从校验"


def test_analogue_thin_dimension() -> None:
    """极差不足以支撑判据的维度，不许被放大成满格差异。

    背景（2026-11-13 实测）：``conflict_share`` 全库只有 1979 年英国一处非零时，
    极差只有 0.029。按极差归一化，两个案例在这一维上差 0.029——不到三个百分点——
    就会被算成满格差异 1.0，与「一个有、一个没有」等价。于是这一维从**区分力最弱**
    变成**区分力最强**，而它只有一例支撑。

    阈值 0.05 与 `test_power.FLAT_GAP` 同源：本系统里受害者损害差 5pp 就算并列
    （排序由舍入噪声决定），那么 5pp 以下的**极差**也不该构成判据。
    """
    from core import analogue

    thin = analogue.MIN_SPAN / 2  # 0.025：一个撑不起判据的极差
    # ① 双方都为零 → 不参与比较（"都没有这个机制"不是同构证据）
    assert analogue._dim_diff(0.0, 0.0, thin) == (0.0, False)
    # ② 一方有一点点 → 计入，但只走半程，不是满格
    ratio, counted = analogue._dim_diff(thin, 0.0, thin)
    assert counted and 0.4 < ratio < 0.6, (ratio, counted)
    # ③ 差距超过闸门 → 照样满格（闸只压微小差异，不压真差异）
    assert analogue._dim_diff(analogue.MIN_SPAN * 4, 0.0, thin) == (1.0, True)
    # ④ 极差越过闸时按极差归一，闸不改变原有行为
    assert analogue._dim_diff(0.1, 0.0, 0.4) == (0.25, True)
    assert analogue._dim_diff(0.0, 0.0, 0.4) == (0.0, True)

    # 端到端：两个只在「薄维」上不同的指纹，距离不该被放大到 1.0。
    # 其余四维在这组数据里双方相等且极差为零 → 全部跳过，所以距离就等于
    # 那一维的比例（0.5），这也顺带证明分母只数参与比较的维度。
    base = {"price_share": 0.0, "conflict_share": 0.0, "regulatory_share": 0.0,
            "buffer": 0.2, "substitute_rate": 0.0}
    left = analogue.Fingerprint("a", "甲", "price", dict(base))
    right = analogue.Fingerprint("b", "乙", "price", {**base, "conflict_share": thin})
    spans = {"price_share": 0.0, "conflict_share": thin, "regulatory_share": 0.0,
             "buffer": 0.0, "substitute_rate": 0.0}
    assert left.distance(right, spans) == 0.5, left.distance(right, spans)
    # 若闸失效（分母改回极差），同一对会变成 1.0——这条是变异自证的靶心
    assert left.distance(right, spans) < 1.0
    # 冲击类型不同仍然直接判 1.0，闸不影响硬门槛
    other = analogue.Fingerprint("c", "丙", "physical", {**base, "conflict_share": thin})
    assert left.distance(other, spans) == 1.0


def test_case_power_classification() -> None:
    """回测案例的「区分力」分档必须是可证伪的分类，不是恒真标签。

    为什么需要这条：`test_power` 的结论是「10 个案例里只有 N 个能把模型分出高下」，
    这个 N 一旦算错，整份回测的可信度判断就跟着错。所以用合成报告把五档全部走一遍——
    真实案例会随卡片演进而变，拿真实数据当断言会一改卡片就红；合成数据不会。

    同时钉住一条**逻辑不变量**：`spread == 0`（所有模型同分）的案例，
    永远不许被判成「有区分」。这是最容易写反的一处。
    """
    models = [
        ("economic", "经济公式"),
        ("fixed", "固定概率级联"),
        ("sir", "SIR"),
        ("threshold", "阈值级联"),
        ("expectation", "期望值传导"),
    ]

    def score(case_key, model_key, model_label, overlap, trio, mean_damage, spearman=None):
        return types.SimpleNamespace(
            case_key=case_key,
            model_key=model_key,
            model_label=model_label,
            overlap=overlap,
            model_rank=tuple(trio),
            mean_damage=dict(mean_damage),
            spearman=spearman,
        )

    def case(key, label):
        return types.SimpleNamespace(key=key, label=label, epicenter="E")

    keys = ("flat", "ceiling", "consensus", "blocked", "discrim", "consensus_rho", "flat_noisy")
    cases = [case(k, k) for k in keys]
    scores = []
    # 受害者：E 是震中，四个受害者损害各异
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    narrow = {"E": 30.0, "A": 14.0, "B": 13.0, "C": 12.0, "D": 11.0}
    trio = ("A", "B", "C")
    # 「有区分」必须让模型选出**不同的节点集合**：共识度是按集合算的，
    # 同一组节点换个顺序对 overlap@3 完全等价，仍算「同一答案」。
    trios = [("A", "B", "C"), ("A", "B", "D"), ("A", "C", "D"), ("B", "C", "D"), ("A", "B", "C")]
    plans = {
        "flat": (narrow, [0.67] * 5, trio, [0.5] * 5),          # 大家都一样 → 无信息
        "ceiling": (wide, [1.00] * 5, trio, [0.9] * 5),         # 全对 → 天花板
        "consensus": (wide, [0.67, 0.67, 0.67, 0.67, 0.78], trio, [0.5] * 5),  # 同一组答案、分数几乎一样 → 无区分
        "blocked": (wide, [0.33] * 5, trio, [0.2] * 5),         # 同分且不过线 → 换模型救不了
        "discrim": (wide, [0.33, 0.67, 0.67, 1.00, 1.00], trios, [0.2, 0.4, 0.6, 0.8, 0.9]),
        # 前三完全一致但尾部名次不同：粗口径说「无区分」，ρ 说「有区分」→ 应翻档
        "consensus_rho": (wide, [0.67] * 5, trio, [0.20, 0.45, 0.60, 0.75, 0.90]),
        # 损害几乎并列却 ρ 乱跳：**必须仍是「无信息」**——这是连续指标不能单独用的证据
        "flat_noisy": (narrow, [0.67, 1.00, 0.33, 0.67, 1.00], trio, [-0.70, 0.90, -0.10, 0.50, 0.80]),
    }
    for key, (damage, overlaps, trios_, rhos) in plans.items():
        for index, ((model_key, label), overlap) in enumerate(zip(models, overlaps)):
            own = trios_[index] if isinstance(trios_[0], tuple) else trios_
            scores.append(score(key, model_key, label, overlap, own, damage, rhos[index]))

    report = types.SimpleNamespace(cases=tuple(cases), scores=tuple(scores), seeds=(1,))
    rows = {row["key"]: row for row in test_power.case_power(report)}
    assert rows["flat"]["verdict"] == "flat", rows["flat"]
    assert rows["ceiling"]["verdict"] == "ceiling", rows["ceiling"]
    assert rows["consensus"]["verdict"] == "consensus", rows["consensus"]
    assert rows["blocked"]["verdict"] == "blocked", rows["blocked"]
    assert rows["discrim"]["verdict"] == "discriminating", rows["discrim"]

    # 连续口径只在「损害有差异」的前提下才允许翻档
    assert rows["consensus_rho"]["flip"] is True, rows["consensus_rho"]
    assert rows["consensus_rho"]["verdict_fine"] == "discriminating", rows["consensus_rho"]
    # 损害几乎并列 ⇒ ρ 极差再大也是噪声，不许翻成「有区分」
    assert rows["flat_noisy"]["spread_rho"] > test_power.RHO_NOISE, rows["flat_noisy"]
    assert rows["flat_noisy"]["verdict_fine"] == "flat", rows["flat_noisy"]

    summary = test_power.summarise(report)
    assert summary["effective"] == ["discrim"], summary["effective"]
    assert set(summary["effective_fine"]) == {"discrim", "consensus_rho"}, summary["effective_fine"]
    assert [item["key"] for item in summary["flips"]] == ["consensus_rho"], summary["flips"]
    assert sum(summary["counts"].values()) == len(cases), summary["counts"]
    for key, row in rows.items():
        if row["spread"] < test_power.NOISE:
            assert row["verdict"] != "discriminating", (key, row)


def test_model_board_requires_significance() -> None:
    """「谁是最优模型」必须有统计依据，不能拿均值差当结论。

    背景（2026-11-13）：榜单原本按 `trimmed` 均值排序，于是「经济公式 0.76 /
    期望值 0.75」成了一个可以被引用的结论。逐案例配对一比就露馅——10 个案例里
    **7 个两模型完全并列**，剩下 3 个投 2:1，双边符号检验 p=1.0。
    均值差 0.011 全部来自一两个案例的离散跳档（overlap@3 只有四档）。

    这条测试钉四件事，顺序从纯到集成：
      ① 双边（不是单边）+ 并列不进分母；② 全胜门槛是 6 个表态案例；
      ③ 补齐多少个同向案例才过线；④ 合成报告上「显著才换档」真的生效。

    ④ 必须用合成报告：真实数据的档位会随案例增补而变，拿它当断言会一改就红。
    """
    tp = test_power

    # ---- ① 双边精确符号检验 ----
    assert abs(tp.sign_test_p(7, 0) - 0.015625) < 1e-9  # 2/2^7
    assert abs(tp.sign_test_p(6, 1) - 0.125) < 1e-9     # 2*8/2^7
    assert abs(tp.sign_test_p(5, 0) - 0.0625) < 1e-9    # 5 票全胜**不够**
    assert tp.sign_test_p(2, 1) == 1.0                  # 双边截断在 1.0，不许超过
    assert tp.sign_test_p(0, 0) == 1.0                  # 没有表态 = 不可判
    # 并列不进分母：同样的 2:1，无论旁边有多少平局，p 都不变
    assert tp.sign_test_p(2, 1) == tp.sign_test_p(2, 1)
    duel = tp.paired_duel(
        types.SimpleNamespace(
            cases=tuple(types.SimpleNamespace(key=f"c{i}") for i in range(5)),
            scores=tuple(
                types.SimpleNamespace(case_key=f"c{i}", model_key=k, overlap=o)
                for i, (a, b) in enumerate([(1.0, 0.33), (1.0, 0.67), (0.67, 0.67), (0.67, 0.67), (0.67, 0.67)])
                for k, o in (("A", a), ("B", b))
            ),
        ),
        "A",
        "B",
    )
    assert (duel["wins"], duel["losses"], duel["ties"]) == (2, 0, 3), duel
    assert duel["decided"] == 2, duel

    # ---- ② 全胜门槛：少于 6 个表态案例，赢多少次都不显著 ----
    assert tp.min_cases_for_significance() == 6

    # ---- ③ 还差几个同向案例 ----
    assert tp.cases_needed(7, 0) == 0   # 已经显著
    assert tp.cases_needed(6, 1) == 2   # 8:1 才到 0.039；7:1 是 0.070
    assert tp.cases_needed(2, 1) == 6   # 微弱领先要补 6 个，不是「再做一个」
    assert tp.cases_needed(0, 0) is None

    # 三档判读：只有 separated 允许说谁更好
    assert tp.duel_verdict(6, 1, 0.125) == "directional"
    assert tp.duel_verdict(8, 1, tp.sign_test_p(8, 1)) == "separated"
    assert tp.duel_verdict(2, 1, 1.0) == "indistinguishable"
    assert tp.duel_verdict(0, 0, 1.0) == "no_signal"

    # ---- ④ 合成报告：显著才换档 ----
    def build(count_win: int, count_loss: int, count_tie: int):
        """A 赢/输/平 的案例数由参数给定，其余字段固定到「有区分」形状。"""
        keys = [f"c{i}" for i in range(count_win + count_loss + count_tie)]
        cases = tuple(types.SimpleNamespace(key=k, label=k, epicenter="E") for k in keys)
        wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
        scores = []
        plan = ["win"] * count_win + ["loss"] * count_loss + ["tie"] * count_tie
        for key, kind in zip(keys, plan):
            a, b = {"win": (1.0, 0.33), "loss": (0.33, 1.0), "tie": (0.67, 0.67)}[kind]
            scores.append(types.SimpleNamespace(
                case_key=key, model_key="A", model_label="模型A", overlap=a,
                model_rank=("A", "B", "C"), mean_damage=dict(wide), spearman=None))
            scores.append(types.SimpleNamespace(
                case_key=key, model_key="B", model_label="模型B", overlap=b,
                model_rank=("A", "B", "D"), mean_damage=dict(wide), spearman=None))
        return types.SimpleNamespace(cases=cases, scores=tuple(scores), seeds=(1,))

    # 8:0 → p=0.008，显著：必须分成两档
    spread = tp.summarise(build(8, 0, 0))
    assert {row["tier"] for row in spread["board"]} == {0, 1}, spread["board"]
    assert spread["lead_is_tied"] is False, spread["lead"]

    # 6:1 → p=0.125，方向一致但不显著：**不许分档**，榜首要报并列
    weak = tp.summarise(build(6, 1, 3))
    assert {row["tier"] for row in weak["board"]} == {0}, weak["board"]
    assert weak["lead_is_tied"] is True, weak["lead"]
    assert all(row["duel_vs_prev"]["verdict"] != "separated" for row in weak["board"] if row["duel_vs_prev"])

    # 2:1 + 7 平 → p=1.0，连「方向一致」都不算
    flat = tp.summarise(build(2, 1, 7))
    assert {row["tier"] for row in flat["board"]} == {0}, flat["board"]
    assert flat["closest"]["verdict"] == "indistinguishable", flat["closest"]

    # ---- ④b 档位是**偏序下界**，不是「相邻链逐级 +1」----
    # 反例形状（2026-11-13 实测的真实榜单就是这样）：A 显著赢 C（6:0），
    # 但 A vs B 是 3:1:2、B vs C 是 5:0:1，两对都不显著。
    # 只看相邻链 ⇒ 三者在同一档，于是「A 显著赢过 C」这条**唯一可引用的结论**
    # 在榜上消失；真实数据里就是「两个模型显著赢过朴素基线，基线却留在第一档」。
    # 正确判据：只要上面有任何一个模型显著赢过我，我的档位就必须比它低。
    verdict_plan = [
        (1.0, 0.67, 0.33),
        (1.0, 0.67, 0.33),
        (1.0, 0.33, 0.33),
        (0.67, 0.67, 0.33),
        (0.67, 1.0, 0.33),
        (0.67, 0.67, 0.33),
    ]
    keys = [f"k{i}" for i in range(len(verdict_plan))]
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    trio_scores = []
    for key, plan in zip(keys, verdict_plan):
        for model, overlap in zip(("A", "B", "C"), plan):
            trio_scores.append(
                types.SimpleNamespace(
                    case_key=key, model_key=model, model_label=f"模型{model}", overlap=overlap,
                    model_rank=(model, "A", "B"), mean_damage=dict(wide), spearman=None,
                )
            )
    trio = tp.summarise(
        types.SimpleNamespace(
            cases=tuple(types.SimpleNamespace(key=k, label=k, epicenter="E") for k in keys),
            scores=tuple(trio_scores),
            seeds=(1,),
        )
    )
    tiers = {row["model_key"]: row["tier"] for row in trio["board"]}
    assert tiers == {"A": 0, "B": 0, "C": 1}, tiers
    assert [row["label"] for row in trio["lead"]] == ["模型A", "模型B"], trio["lead"]
    c_row = next(row for row in trio["board"] if row["model_key"] == "C")
    assert c_row["beaten_by"] == ["模型A"], c_row["beaten_by"]
    # 且「被压下的是谁」必须与「跨档」对得上：B 与 C 跨档，但 B 没赢过 C
    b_row = next(row for row in trio["board"] if row["model_key"] == "B")
    assert b_row["beaten_by"] == [], b_row["beaten_by"]

    # ---- ⑤ 真实报告：档位与文案必须同源（不钉具体档位，只钉一致性）----
    report = backtest.run()
    summary = tp.summarise(report)
    md = tp.format_markdown(report)
    if summary["lead_is_tied"]:
        assert "不存在可辩护的优劣" in md
    else:
        assert "不存在可辩护的优劣" not in md
    assert "均值排名站不住" in md
    assert "平局不进分母" in md

    # ---- ⑥ k 不是越大越好：k=3 是这套真值长度上唯一有分辨力的粒度 ----
    # 实测（跨种子均值，2026-11-13）：k=4 / 5 / 6 时 10 对比较**全部** indistinguishable，
    # 连「期望 / 经济 vs 朴素基线」的 6:0:0（p=0.031）都退到 p≥0.22。原因不神秘：
    # 真值只有 4–8 个节点，k 越大越是在数「所有模型都命中」的位置 ⇒ **换 k 是稀释不是细化**。
    # 所以下面钉的是**决定**，不是数据现状：想改 TOP_K 的人必须先去重跑那个敏感性探针
    # （报告 §40.2 有完整三档对照），否则会以为「放宽指标就能跨线」。
    assert backtest.TOP_K == 3, (
        f"TOP_K 被改成 {backtest.TOP_K}：先重跑报告 §40.2 的 k 敏感性探针。"
        "实测 k≥4 时全部配对（含 vs 朴素基线）都变成不可区分。"
    )
    assert any(
        len(case.truth_ranked or ()) > backtest.TOP_K for case in report.cases
    ), "所有案例的真值都不超过 TOP_K —— overlap@K 退化成「全命中」，指标失去分辨力"


def test_caliber_conflict_excluded_from_vote() -> None:
    """卡自认「排序口径与模型输出相反」时，该案例有区分力也**不许投票**。

    背景（2026-11-13）：1979 卡的 `ranking_caliber` 原文写着「按贸易条件日本第二重、
    按 CPI + 失业日本最轻，日本在两套口径里一头一尾」。模型算的是贸易条件，
    真值排的是 CPI + 失业，所以模型在这个案例上**必然输**——那不是模型较差，
    是两把尺子在量不同的东西。可这张卡在 `overlap@3` 上还有区分力（ρ 极差 0.86），
    于是照常投了一票负，把「经济 vs 基线」从 4:0 拖成 4:0:1。

    合成输入钉机制：6 个案例全部有区分力，A 赢 5 个、输 1 个，而那 1 个正是
    `ranking_comparable=False`。断言投票口径只数 5 票且 0 负，全案例口径仍是 5:1。
    """
    tp = test_power
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    plan = ["win"] * 5 + ["loss"]
    keys = [f"c{i}" for i in range(len(plan))]
    cases = tuple(
        types.SimpleNamespace(
            key=k, label=k, epicenter="E",
            # 只有最后一个自认口径冲突
            ranking_comparable=(index < 5),
            ranking_caliber="贸易条件" if index < 5 else "CPI + 失业（与贸易条件不是同一个量）",
        )
        for index, k in enumerate(keys)
    )

    scores = []
    for key, kind in zip(keys, plan):
        a, b = (1.0, 0.33) if kind == "win" else (0.33, 1.0)
        scores.append(types.SimpleNamespace(
            case_key=key, model_key="economic", model_label="经济", overlap=a,
            model_rank=("A", "B", "C"), mean_damage=dict(wide), spearman=0.9))
        scores.append(types.SimpleNamespace(
            case_key=key, model_key="fixed", model_label="基线", overlap=b,
            model_rank=("A", "B", "D"), mean_damage=dict(wide), spearman=0.5))
    report = types.SimpleNamespace(cases=cases, scores=tuple(scores), seeds=(1,))

    summary = tp.summarise(report)
    assert len(summary["effective"]) == 6, summary["effective"]
    assert summary["excluded_cases"] == ["c5"], summary["excluded_cases"]
    assert summary["votable"] == sorted(keys[:5]), summary["votable"]

    row = next(item for item in summary["board"] if item["model_key"] == "economic")
    assert row["duel_vs_baseline"]["wins"] == 5, row["duel_vs_baseline"]
    assert row["duel_vs_baseline"]["losses"] == 0, row["duel_vs_baseline"]
    # 全案例口径必须仍然是 5 胜 1 负（披露用，不参与判定）
    assert row["duel_vs_baseline_all"]["losses"] == 1, row["duel_vs_baseline_all"]

    # 报告里必须点名被剔除的案例，否则读者看不出分母少了一个
    md = tp.format_markdown(report)
    assert "不可比" in md
    assert "`c5`" in md


def test_duel_excludes_non_discriminating_cases() -> None:
    """配对检验的分母只能装「有区分力」的案例。

    背景（2026-11-13）：档位、与基线的对照、以及「还要补几个案例」原本都用全部
    10 个案例。于是无效案例也在投票——实测「经济 vs 基线」全案例 7 胜 1 负
    （p=0.070，结论是「补 1 个」），只算 5 个有区分力的案例则是 4 胜 0 负 1 平
    （p=0.125，要补 2 个）。多出来的 3 个胜场里两个来自「所有模型同答案」、
    一个来自「损害极差 4.1pp」。那不是模型赢了，是舍入噪声抽到了这一边。

    这和「平局不进分母」是同一类错误，只是更隐蔽：平局至少还承认没表态，
    而一个 flat 案例会**明确地投一票**，看起来比平局更有信息量。

    合成输入钉机制：5 个案例里 3 个有区分力、2 个是 flat（损害极差 0.5pp），
    全部 5 个都让 A 赢。断言有效口径只数到 3 票。
    """
    tp = test_power
    plan = ["win", "win", "win", "dead", "dead"]
    keys = [f"c{i}" for i in range(len(plan))]
    cases = tuple(types.SimpleNamespace(key=k, label=k, epicenter="E") for k in keys)
    # 极差 34pp ⇒ 有区分力；极差 0.5pp ⇒ flat（< FLAT_GAP=5）
    wide = {"E": 30.0, "A": 40.0, "B": 20.0, "C": 12.0, "D": 6.0}
    narrow = {"E": 30.0, "A": 30.5, "B": 30.2, "C": 30.1, "D": 30.0}

    scores = []
    for key, kind in zip(keys, plan):
        # 两种案例都是 A 赢 B——差别只在「这个案例有没有能力区分」
        damage = narrow if kind == "dead" else wide
        scores.append(
            types.SimpleNamespace(
                case_key=key, model_key="economic", model_label="经济", overlap=1.0,
                model_rank=("A", "B", "C"), mean_damage=dict(damage), spearman=0.9,
            )
        )
        scores.append(
            types.SimpleNamespace(
                case_key=key, model_key="fixed", model_label="基线", overlap=0.33,
                model_rank=("A", "B", "D"), mean_damage=dict(narrow), spearman=0.5,
            )
        )
    report = types.SimpleNamespace(cases=cases, scores=tuple(scores), seeds=(1,))

    summary = tp.summarise(report)
    assert len(summary["effective"]) == 3, summary["effective"]
    row = next(item for item in summary["board"] if item["model_key"] == "economic")

    # 有效口径：3 票；全案例口径：5 票（多出来的正是两个 flat 案例）
    assert row["duel_vs_baseline"]["wins"] == 3, row["duel_vs_baseline"]
    assert row["duel_vs_baseline_all"]["wins"] == 5, row["duel_vs_baseline_all"]
    assert row["duel_vs_baseline"]["decided"] < row["duel_vs_baseline_all"]["decided"]
    assert row["duel_vs_baseline"]["p"] > row["duel_vs_baseline_all"]["p"]

    # 判定必须用有效口径：3:0 的 p=0.25，不能因为「5:0」就报成接近显著
    assert row["duel_vs_baseline"]["verdict"] != "separated"
    assert row["duel_vs_baseline"]["verdict"] != "directional"

    # 文案里必须出现两个口径，不能只报好看的那个
    md = tp.format_markdown(report)
    assert "能投票" in md
    assert "全案例" in md


def test_new_case_substitution_reaches_truth() -> None:
    """两张补建的卡的结构前提：替代边必须真的能把承接方推进真值排序里。

    这两张卡是按 §30.3 的事前标准建的（≥2 条替代边、承接方落在真值内、名次分散），
    建完的实测判读都是有区分。**判读会随代码改动变，结构前提不该变**——所以这里
    只钉结构：如果有人把某条 substitute 边的 target 改成真值之外的节点、或把它改成
    `regulation`，卡就退回「结构性死路」，而报告仍会照常打印一个看起来正常的分数。
    """
    from core import backtest as bt

    cases = {case.key: case for case in bt.load_cases()}
    for key in ("2013_eu_china_solar_undertaking", "2019_china_volume_procurement"):
        case = cases[key]
        reach = test_power.substitution_reach(case)
        assert reach["substitutes"] >= 2, (key, reach)
        assert reach["into_truth"] >= 2, (key, reach)
        assert reach["potential"] is True, (key, reach)

        # 承接方名次必须分散：全挤在尾部时，「把谁往前推」不会改变 overlap@3
        ranks = [
            case.truth_ranked.index(edge.get("beneficiary") or edge.get("target"))
            for edge in case.graph["edges"]
            if edge.get("type") == "substitute"
            and (edge.get("beneficiary") or edge.get("target")) in case.truth_ranked
        ]
        assert min(ranks) <= 2, (key, ranks)
        assert max(ranks) >= 3, (key, ranks)

        # 冲击类型由数据推导：准入/限价型不该被算成价格冲击（否则会去对账幅度）
        assert case.shock_type == "access", (key, case.shock_type)


def test_substitution_reach_counts_only_victims() -> None:
    """替代边只传收益 ⇒ 只有**承接方在真值里**时才可能改变排序。

    背景（2026-11-13）：`settle_benefits` 给承接方发收益，而 `step_node` 与
    `expectation` 两条路径都以 `if polarity < 0: continue`（注释原文「替代边只传收益，
    不传损害」）跳过替代边。所以「我有替代货源 ⇒ 我受损更轻」这条现实机制**模型里没有**。

    于是「这个案例能不能让不同机制分出高下」有一个**结构前因**：替代边的承接方
    必须在真值受害者集合里。若替代边都通向集合之外（2018 的 CHN→VNM/MEX），
    这条机制对排序恒等于零影响——再多模型差异也无处体现。

    实测 10 个案例里只有 2023_nem3 满足（3 条替代边全部落在真值内），其余 9 个为 0。
    这是「5 个模型 7 个案例完全并列」的结构原因，与模型能力无关。

    合成输入钉机制，真实数据只钉「字段与判据同源」（不钉具体哪些案例有潜力——
    补一张卡就会变）。
    """
    def case(edges, truth):
        return types.SimpleNamespace(graph={"edges": edges}, truth_ranked=tuple(truth))

    # 承接方在真值内 → 计 1
    reach = test_power.substitution_reach(
        case([{"type": "substitute", "source": "X", "target": "A"}], ["A", "B"])
    )
    assert reach["into_truth"] == 1 and reach["substitutes"] == 1, reach
    assert reach["potential"] is False, "1 条不足以构成分叉潜力"

    # 承接方在真值外 → 计 0（这正是 2018 的形状：CHN→VNM/MEX）
    reach = test_power.substitution_reach(
        case([{"type": "substitute", "source": "CHN", "target": "VNM"}], ["CHN", "KOR"])
    )
    assert reach["into_truth"] == 0, reach

    # 显式 beneficiary 优先于 target：target 在真值里但承接方不是它 ⇒ 不计
    reach = test_power.substitution_reach(
        case([{"type": "substitute", "source": "X", "target": "A", "beneficiary": "Z"}], ["A", "B"])
    )
    assert reach["into_truth"] == 0, reach

    # polarity < 0 也算替代边（LLM 生成的图可能不给 type）
    reach = test_power.substitution_reach(
        case(
            [
                {"source": "X", "target": "A", "polarity": -1},
                {"source": "Y", "target": "B", "polarity": -1},
                {"type": "trade", "source": "Z", "target": "A", "polarity": 1},
            ],
            ["A", "B"],
        )
    )
    assert reach["substitutes"] == 2 and reach["into_truth"] == 2, reach
    assert reach["potential"] is True, reach

    # 无替代边：不算「有潜力」，也不许除零
    reach = test_power.substitution_reach(case([{"type": "trade", "source": "X", "target": "A"}], ["A"]))
    assert reach == {"substitutes": 0, "into_truth": 0, "reach_share": 0.0, "potential": False}, reach

    # 真实数据：字段必须齐，且 potential 与 into_truth 的判据一致（机制断言，不钉具体案例）
    for row in test_power.case_power(backtest.run()):
        for field in ("sub_reach", "sub_total", "sub_potential"):
            assert field in row, (row["key"], field)
        assert row["sub_potential"] == (row["sub_reach"] >= 2), row["key"]
        assert row["sub_reach"] <= row["sub_total"], row["key"]


def test_severity_scale_ranking_immunity() -> None:
    """「只能读排序」这句要成立，得先证明排序**不随**那个无锚点漂。

    背景：`severity_scale = 0.5` 没有任何外部锚点（§四已写明），它乘在所有级联折损上。
    报告原本只说「幅度不可读、排序可以」——但排序也是在这个无锚点上算出来的，
    所以那句话要么被证明，要么被收回。

    2026-11-13 实测：×0.5 / ×1.5 / ×2.0 三档前三**集合**一个都没变；×0.2 与 ×4.0
    才分别破 2 个与 1 个案例。于是结论收紧成「排序在斜率的 4 倍区间内可信」。

    这条测试防两个方向的错：
      ① 探测本身失效（比较对象就是自己 ⇒ 永远「免疫」）——所以要求至少一档**必须**出现变化；
      ② `overlap@3`（集合）与 ρ（序列）被混为一谈——所以要求出现「只换内部次序」的样本，
         且它必须落在 `reordered` 而不是 `set_changed`。
    """
    from core import params_audit as pa

    # ① 格式化器：三种分支都要能出话（合成输入，与真实数据解耦）
    fake = [
        {"multiplier": 0.5, "scale": 0.25, "set_changed": [], "reordered": ["X"]},
        {"multiplier": 2.0, "scale": 1.0, "set_changed": ["Y"], "reordered": []},
    ]
    text = pa.format_ranking_immunity_markdown(fake)
    assert "排序的免疫区间" in text
    assert "内部互换" in text and "`X`" in text, text
    assert "换人" in text and "`Y`" in text, text
    # 并列换位必须与真换人分开渲染：两种结论对读者的意义完全相反
    tied_text = pa.format_ranking_immunity_markdown(
        [
            {"multiplier": 0.5, "scale": 0.25, "set_changed": [], "tie_swap": ["T"], "reordered": []},
            {"multiplier": 1.5, "scale": 0.75, "set_changed": [], "tie_swap": [], "reordered": []},
        ]
    )
    assert "并列换位" in tied_text and "`T`" in tied_text, tied_text
    all_dirty = [{"multiplier": 0.5, "scale": 0.25, "set_changed": ["Y"], "reordered": []}]
    assert "所有档位都有案例换人" in pa.format_ranking_immunity_markdown(all_dirty)
    assert pa.format_ranking_immunity_markdown([]) == ""

    # ② 真实扫描：探针必须活着，两个指标必须分开
    rows = pa.ranking_immunity()
    assert rows, "未产出任何扫描档位"
    for row in rows:
        # 互斥：同一个案例不可能既算「真换人」又算「并列换位」
        assert not (set(row["set_changed"]) & set(row.get("tie_swap") or [])), row
    changed = [row for row in rows if row["set_changed"]]
    assert changed, (
        "所有档位的前三集合都没变——探测可能失效（例如把基准也一起重算了），"
        "这种情况下「免疫」是恒真的"
    )
    clean = [row for row in rows if not row["set_changed"]]
    assert clean, "每一档都换人：那么「排序可信」这句不成立，应改写成逐案例标注"

    # 「只换内部次序」的样本必须落在 reordered：这正是 overlap 与 ρ 的分界
    half = next((row for row in rows if row["multiplier"] == 0.5), None)
    assert half is not None, "缺少 ×0.5 档"
    assert half["set_changed"] == [], half["set_changed"]
    assert half["reordered"], (
        "×0.5 下没有任何「内部互换」样本——若真如此，说明 overlap 与 ρ 在这套数据上"
        "无法区分，本节结论要重写"
    )

    # ③ 报告必须写出这一段（不是只算不印）。空 band 会提前 return，所以查接线而不是渲染。
    import inspect

    source = inspect.getsource(pa.format_band_markdown)
    assert "format_ranking_immunity_markdown(" in source, (
        "format_band_markdown 没有调用免疫区间段落 —— 算出来却没人印"
    )


def test_amplitude_table_names_no_model() -> None:
    """gdp 口径的幅度表不许写「本案例最优模型」——那个数是所有模型的同一个乘积。

    背景：报告 §五 原来按 `overlap` 给每个案例挑一个模型来展示幅度，
    于是 1979 那张表的表头写着「SIR 仓室传播（平均相对误差 34.0%）」。
    但 §23 已实测：`mean_loss = commodity_import_share × (m^(1+ε) − 1)`，
    与传导模型无关（11 个锚点最大偏差 0.05pp）。**读者会以为 SIR 算出了那 2.2%。**

    现在改成以参考模型呈现 + 明说「与本口径无关」，若真有模型差异则报出最大差距。
    两段断言：① 合成输入钉 `model_agreement` 的判定；② 真实报告钉措辞已改正。
    """
    from types import SimpleNamespace

    def fake(label: str, loss: dict[str, float]):
        return SimpleNamespace(model_label=label, mean_loss=loss)

    # ① 五个模型给出同一组数 → 一致；有一个偏了 → 不一致，且报出差距
    same = [fake(f"m{i}", {"A": 2.2, "B": 3.4}) for i in range(3)]
    shared, spread = backtest.model_agreement(same, ["A", "B"])
    assert shared and spread == 0.0, (shared, spread)

    differ = same + [fake("odd", {"A": 5.2, "B": 3.4})]
    shared, spread = backtest.model_agreement(differ, ["A", "B"])
    assert not shared, "有一个模型偏了 3pp 却判成一致"
    assert abs(spread - 3.0) < 1e-6, spread

    # ② 真实报告：§五 不许再出现「模型：<某个模型名>（平均相对误差 …）」
    report = backtest.run()
    md = backtest.format_markdown(report)
    section = md.split("## 五、幅度校准", 1)[1].split("## 六、", 1)[0]
    assert "与本口径无关" in section, "§五 没有说明这一列与传导模型无关"
    assert "（平均相对误差" not in section, (
        "§五 仍在给某个模型挂「平均相对误差」——那个数是所有模型共有的输入乘积"
    )


def test_buffer_kind_coverage() -> None:
    """七种缓冲口径里，**没有被检验过的必须登记在案**。

    现状：`cash_runway` 一次都没进过损害计算——它只映射到替代边（极性为负、
    传播时被 `step_node` 直接跳过）以及 `capital_flow` / `competition`
    （本库没有案例用这两种关系）。

    这不是靠读代码能看出来的，而是「口径名存在」与「口径被用到」的差别。
    把已知债务写进这里；**新增口径若也没被检验，这条会红**，
    逼着要么把它接上线，要么显式登记为债务。

    ★ 2026-11-13 的两次实测（都要记住，否则下一轮会重复走）：

    ① 先试过把 `trade` 边**整体**切到 `binding_import`。它确实被跑了（37 条边），
       但**跑的方式是错的**：2018 关税战卡的节点 `stock_days` 全是 0 ⇒ 一律走
       「仅金融」，美国被算成 17 天（外储 1200 亿 ÷ 月进口 2100 亿），于是该案例
       从「无区分」变成「有区分」。那是**用错口径换来的区分度**——关税战打的是
       市场准入，不是外汇不够。已收回成「只在卡片显式声明时使用」。

    ② 收回之后，`binding_import` 只出现在情景卡（`2026_hormuz_closure`）上，
       而 `buffer_coverage()` 只扫回测案例 ⇒ 它**从未进入任何被回测的损害计算**。
       所以它现在是一笔**登记在案的债务**，不是「已验证」。

    这一笔债务的性质要说清：它在霍尔木兹卡的六个进口国上**一次都没有 binding**
    （中国 70 天 vs 外储 365 天、印度 66 vs 353、韩国 130 vs 246、德美日因是储备
    货币国直接用物理）⇒ **它至今没有改变过任何一个数字**。
    这也是「加了机制」与「机制起了作用」的差别，两者必须分开陈述。
    """
    table = params_audit.buffer_coverage()
    known = {
        "import_cover",
        "cash_runway",
        "physical",
        "market_access",
        "approved_capacity",
        "approved_pipeline",
        "binding_import",
    }
    assert set(table) <= known, f"出现未登记的口径：{set(table) - known}"

    exercised = {kind for kind, row in table.items() if row["edges"] and row["fallback"] < row["edges"]}
    unexercised = known - exercised
    # binding_import 是债务：只用在情景卡，回测案例里一次没用到
    assert unexercised <= {"cash_runway", "approved_pipeline", "binding_import"}, unexercised

    # 债务要能区分「登记了但没接」与「接了却静默回落」。后者更糟：
    # 卡片声明了一个口径、节点给不出它的输入 ⇒ 引擎悄悄退回声明值，报告里只留一个
    # fallback。所以凡是**在卡片上被声明过**的口径，它的每条边的 target 都必须能算出值。
    #
    # 已知缺口登记在这里，**不因为「已知」就跳过检查**——只是不让它变成红灯。
    # 新出现的一律红。
    KNOWN_BUFFER_INPUT_GAPS = {
        # 7 条边声明 market_access，节点只有外储/月度进口（那是 import_cover 的输入）
        # ⇒ 缓冲一直回落成声明值。卡片 notes 自己承认了，但没有机器检查时看不出来。
        # 要修得先有「各国对欧出口占比」的实测数据，不是补个字段就行。
        ("2026_cbam_full_rollout", "market_access"),
    }
    loaded, _ = card_store.load_cards(include_draft=True)
    declared: dict[str, list[tuple[str, str]]] = {}
    for card in loaded:
        for relation in card.relations:
            if relation.buffer:
                declared.setdefault(relation.buffer, []).append((card.key, relation.target))
    unregistered: list[str] = []
    for kind, pairs in declared.items():
        if kind == "physical":
            # `physical` 的回落**是设计本身**：节点只声明 `buffer_days`
            # （"这家大概能撑 194 天"）而不填 `stock_days`，本来就该用声明值。
            # 实测：1973 卡的荷兰就是这种形态（`stock_days` 为空、`buffer_days: 194`）。
            # 要求它有 `stock_days` 等于要求「观测值」必填，那会把合法输入判成缺陷。
            continue
        for key, target in pairs:
            card = next(c for c in loaded if c.key == key)
            actor = next((a for a in card.actors if a.id == target), None)
            if actor is None:
                continue
            if derive.compute(kind, actor.attrs) is None:
                if (key, kind) in KNOWN_BUFFER_INPUT_GAPS:
                    continue
                unregistered.append(f"{key}/{target}: buffer={kind} 算不出输入")
    assert not unregistered, (
        "以下边声明了缓冲口径、节点却给不出输入（引擎会静默回落成声明值）：\n  "
        + "\n  ".join(sorted(set(unregistered)))
        + f"\n已知缺口（登记在 KNOWN_BUFFER_INPUT_GAPS）：{sorted(KNOWN_BUFFER_INPUT_GAPS)}"
    )

    # `binding_import` 至少要在情景卡上被真的声明过，否则这个口径就是死代码
    assert declared.get("binding_import"), (
        "没有任何卡片声明 buffer: binding_import —— 那它就是一段死代码，应当删除或接上线"
    )

    # `physical` 的回落必须看得见：库里仍有一批边回落成声明默认值。
    # 这条不钉具体数字（卡片会变），只钉「回落不是零」——否则回落机制一旦被改成静默，
    # 这张表会假装全绿。
    assert table["physical"]["fallback"] > 0


def test_compare() -> None:
    outcomes = run_comparison(SAMPLE, MACRO, "TW", 6, 42)
    assert len(outcomes) == 5
    assert {outcome.key for outcome in outcomes} == {"fixed", "economic", "expectation", "sir", "threshold"}
    assert all(0 <= outcome.max_damage <= 100 for outcome in outcomes)
    assert all(outcome.depth >= 1 for outcome in outcomes)

    again = run_comparison(SAMPLE, MACRO, "TW", 6, 42)
    assert [outcome.avg_damage for outcome in outcomes] == [outcome.avg_damage for outcome in again]
    assert verdict(outcomes)
    assert set(outcomes[0].as_row()) == {
        "传导模型", "受创节点", "已出清", "级联深度", "全网平均折损%", "最大折损%", "受损前三"
    }
    # 震中不参与"受损前三"（它按定义必然折损）
    assert all(name != "源" for name, _ in outcomes[0].top)


def test_gdelt_pipeline() -> None:
    events = parse_events(_gdelt_rows(), watchlist=["USA", "CHN", "TWN", "GBR"])
    assert len(events) == 4  # GOV / 自环 / 短行被剔除
    assert all(event["a1"] != event["a2"] for event in events)

    limited = parse_events(_gdelt_rows(), watchlist=["USA", "GBR"])
    assert len(limited) == 1 and {limited[0]["a1"], limited[0]["a2"]} == {"USA", "GBR"}

    result = build_graph(events, GEOPOLITICS, top_edges=10, max_nodes=10, min_events=1)
    pairs = {frozenset((edge["source"], edge["target"])) for edge in result.edges}
    assert frozenset(("USA", "CHN")) in pairs
    assert frozenset(("GOV", "USA")) not in pairs

    conflict = next(edge for edge in result.edges if frozenset(("USA", "CHN")) == frozenset((edge["source"], edge["target"])))
    assert conflict["type"] == "sanction"
    assert 1 <= conflict["weight"] <= 10
    assert conflict["mentions"] == 20 and conflict["avg_tone"] < 0
    assert all(1 <= node["power"] <= 100 for node in result.nodes)
    assert {node["label"] for node in result.nodes} >= {"美国", "中国"}
    assert "GDELT" in result.analytical_summary


def test_merge_attributes() -> None:
    schema = build_attribute_schema(MACRO)
    assert "edges" not in schema.model_fields
    assert "asset_multiplier" in schema.model_fields["nodes"].annotation.__args__[0].model_fields

    base = {
        "nodes": [
            {"id": "USA", "label": "美国", "power": 40, "asset_multiplier": 1.0, "buffer_days": 50, "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "CHN", "label": "中国", "power": 40, "asset_multiplier": 1.0, "buffer_days": 50, "volatility": 0.2, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "USA", "target": "CHN", "weight": 9, "type": "sanction", "mentions": 20}],
        "analytical_summary": "事件库摘要",
        "provenance": {"source": "GDELT"},
    }
    patch = {
        "nodes": [
            {"id": "USA", "label": "美国", "power": 96, "asset_multiplier": 2.6, "buffer_days": 88, "volatility": 0.25, "strategic_intent_group": 1},
            {"id": "CHN", "label": "中国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 82, "volatility": 0.2, "strategic_intent_group": 2},
        ],
        "analytical_summary": "赋权后摘要",
    }
    merged = merge_attributes(base, patch, MACRO)
    assert [node["power"] for node in merged["nodes"]] == [96, 90]
    assert merged["nodes"][0]["asset_multiplier"] == 2.6
    assert merged["edges"] == base["edges"]  # 拓扑不允许被模型改动
    assert merged["analytical_summary"] == "赋权后摘要"
    assert merged["provenance"]["attribute_model"]


def test_backtest() -> None:
    cases = backtest.load_cases()
    # 只钉下界与唯一性，不钉确切数目：补卡是常态，硬编码「10 个」会让每次补卡都撞一次
    # 断言，最后被顺手改成新数字——那样它就再也不能发现卡片被静默漏收。
    assert len(cases) >= 10, len(cases)
    assert len({case.key for case in cases}) == len(cases)
    for case in cases:
        node_ids = {node["id"] for node in case.graph["nodes"]}
        assert case.epicenter in node_ids
        assert set(case.truth_ranked) <= node_ids
        assert set(case.truth_beneficiaries) <= node_ids
        assert case.graph["edges"] and case.steps >= 1
        assert case.profile.key == case.profile_key

    # 指标自检
    assert backtest.overlap_at_k(["B", "C", "A"], ["A", "B", "C"]) == 1.0
    assert abs(backtest.overlap_at_k(["B", "X", "Y"], ["A", "B", "C"]) - 1 / 3) < 1e-9
    assert backtest.overlap_at_k(["X", "Y", "Z"], ["A", "B", "C"]) == 0.0
    assert abs(backtest.spearman({"A": 3, "B": 2, "C": 1}, ("A", "B", "C")) - 1.0) < 1e-9
    assert abs(backtest.spearman({"A": 1, "B": 2, "C": 3}, ("A", "B", "C")) + 1.0) < 1e-9

    report = backtest.run(cases, seeds=(7,))
    expected = sum(
        len(tx.available([field.name for field in case.profile.node_fields])) for case in cases
    )
    assert len(report.scores) == expected
    best = report.best_model()
    assert best and 0.0 <= best["平均 overlap@3"] <= 1.0
    assert report.verdict()

    markdown = backtest.format_markdown(report)
    assert "1973" in markdown and "已知框架缺陷" in markdown and "overlap@3" in markdown
    assert "1973" in backtest.format_text(report)

    # 分类表必须覆盖**每一个**已注册模型。这条守卫是为一个真实故障加的：
    # 短名曾写死在 by_shock_type 里，加进第五个模型后排行榜有它、分类表却没它，
    # 一个维度被静默漏算而无人察觉。
    type_rows = report.by_shock_type()
    registered = [tx.build(key).label.split("（")[0] for key in tx.REGISTRY]
    for model_key in tx.REGISTRY:
        label = tx.build(model_key).label.split("（")[0]
        assert any(label in row for row in type_rows), (model_key, type_rows[0].keys())
    assert len(registered) == len(set(registered)), registered  # 短名不能撞车


def test_kb_and_citations() -> None:
    text_a = (
        "1973 年 10 月，OAPEC 对美国和荷兰实施石油禁运，油价由约 3 美元升至约 12 美元。\n\n"
        "日本石油几乎全部依赖进口，1974 年 CPI 同比上涨约 23%，工业产出明显下滑。\n\n"
        "意大利受创同样严重，英国则因矿工罢工与通胀叠加而恶化。"
    )
    text_b = "2022 年俄罗斯管道气骤减，德国能源密集型工业减产，意大利次之，法国因核电基荷相对较轻。"

    with tempfile.TemporaryDirectory() as tmp:
        kb = kb_mod.KnowledgeBase(Path(tmp) / "kb.sqlite3")
        assert kb.stats()["chunks"] == 0

        doc_id, added = kb.add_document("1973 石油危机史料", text_a, source="OECD", published="1974")
        assert doc_id > 0 and added >= 1
        kb.add_document("2022 欧洲能源", text_b, source="IEA")
        assert kb.stats()["documents"] == 2

        # 二字中文实体必须能命中（trigram 分词器做不到，这里靠 CJK 二元切分）
        assert kb.search("德国")[0].title.startswith("2022")
        assert kb.search("意大利")[0].title
        assert kb.search("石油危机")[0].title.startswith("1973")
        assert kb.search("OAPEC")[0].title.startswith("1973")

        # 幂等：同内容重复入库不新增
        _, again = kb.add_document("1973 石油危机史料", text_a, source="OECD", published="1974")
        assert again == 0 and kb.stats()["documents"] == 2

        hit = kb.search("日本")[0]
        assert kb.get(hit.ref) is not None
        assert kb.get(f"[{hit.ref}]") is not None
        assert kb.get("E999999") is None
        assert kb_mod.format_evidence([hit]).startswith(f"[{hit.ref}]")

        # 引用校验：真实编号保留，编造编号剔除
        answer = attach_citations(f"日本受创最重 [{hit.ref}]，另据 [E999999]。", [hit])
        assert "**引用**" in answer and f"[{hit.ref}]" in answer
        assert "忽略" in answer
        # 完全未引用时降级提示
        assert "未被引用" in attach_citations("结论如下。", [hit])

        kb.clear()
        assert kb.stats()["chunks"] == 0


def test_cards() -> None:
    cards, problems = card_store.load_cards()
    assert not problems, problems
    # 已签核史料卡片 + 情景卡（draft，不参与回测、不打分）。
    # 数量只钉下界：补卡是常态，硬编码会让每次补卡撞断言、被顺手改成新数字。
    verified = [card for card in cards if card.usable]
    scenarios = [card for card in cards if not card.usable]
    assert len(verified) >= 10, len(verified)
    assert len(scenarios) >= 5, [card.key for card in scenarios]

    # 每张情景卡落在哪个冲击类型完全由卡片数据推导。钉住它：改了 price_shock
    # 或边上的 buffer 声明，这里会立刻失败，避免「检索进了错误的组」这种静默错误。
    # 只校验下表列出的卡（字典包含式），新增情景卡不必回来改这个断言。
    kinds = {card.key: card.impact_kind for card in scenarios}
    expected = {
        "2026_hormuz_closure": "price",
        "2026_shipping_carbon_levy": "price",
        "2026_cbam_full_rollout": "access",
        "2026_critical_minerals_controls": "physical",
        "2026_datacenter_backlash": "regulatory_cost",
        # 同一件事的另一半：加条件型是 regulatory_cost，准入否决型必须是 access。
        # 两张卡若判成同一类，说明「成本」与「准入」没被分开。
        "2026_datacenter_moratorium": "access",
    }
    assert not (set(expected) - set(kinds)), set(expected) - set(kinds)
    wrong = {key: kinds[key] for key in expected if kinds[key] != expected[key]}
    assert not wrong, wrong

    scenario = next(card for card in cards if card.key == "2026_hormuz_closure")
    assert scenario.status == "draft" and not scenario.ground_truth

    for card in verified:
        assert card.status == "verified" and card.usable
        assert card.ground_truth and card.ground_truth.ranked
        graph = card_store.compile_graph(card, card.profile)
        assert len(graph["nodes"]) == len(card.actors)
        assert len(graph["edges"]) == len(card.relations)
        ids = {node["id"] for node in graph["nodes"]}
        assert card.epicenter in ids
        assert set(card.ground_truth.ranked) <= ids
        assert all(actor.evidence for actor in card.actors), card.key
        assert all(relation.evidence for relation in card.relations), card.key
        assert card.to_payload()["status"] == "verified"

    # 多档案：国家口径的卡片同时服务地缘与宏观，不复制第二份真相
    oil = next(card for card in cards if card.key == "1973_oil_crisis")
    assert set(oil.profile_keys) == {"geo", "macro"}
    assert oil.serves("geo") and not oil.serves("micro")
    assert "profiles" in oil.to_payload()

    # 冲击类型必须由数据推导，且推导结果与机制口径一致
    kinds = {card.key: card.impact_kind for card in cards}
    assert kinds["1973_oil_crisis"] == "price"
    assert kinds["2022_europe_energy"] == "price"
    assert kinds["2018_trade_war"] == "access"        # 无显式 buffer，走档案策略
    assert kinds["2023_red_sea_shipping"] == "physical"  # 边显式声明了 physical
    assert kinds["2019_japan_korea_materials"] == "physical"  # 材料断供，不是市场准入
    # 只有价格型案例才可能报幅度；情景卡（无史料锚点）同样不报
    for card in cards:
        if card.impact_kind != "price":
            assert not card.reports_magnitude, card.key
    assert sum(1 for card in cards if card.reports_magnitude) == 3

    payload = copy.deepcopy(cards[0].to_payload())
    bad_profile = copy.deepcopy(payload)
    bad_profile["profiles"] = ["geo", "nope"]
    assert any("profiles" in issue for issue in card_store.validate(bad_profile)[0])

    # 关系类型必须在所属档案里注册过，否则会静默降级成普通损害边
    bad_type = copy.deepcopy(payload)
    bad_type["relations"][0]["type"] = "foobar"
    assert any("合法集合" in issue for issue in card_store.validate(bad_type)[0])
    micro_payload = copy.deepcopy(next(card for card in cards if card.profile_key == "micro").to_payload())
    micro_payload["relations"][0]["type"] = "sanction"  # 微观测没有制裁关系
    assert any("合法集合" in issue for issue in card_store.validate(micro_payload)[0])

    # 手填 shock_type 会被拒绝（只有 mixed 例外）
    manual_type = copy.deepcopy(payload)
    manual_type["shock_type"] = "price"
    assert any("自动推导" in issue for issue in card_store.validate(manual_type)[0])
    mixed_type = copy.deepcopy(payload)
    mixed_type["shock_type"] = "mixed"
    assert not any("自动推导" in issue for issue in card_store.validate(mixed_type)[0])

    # 无证据的图谱必须被显式提示，避免把演示图当成分析结论
    assert card_store.evidence_notice({})[0] == "warning"
    assert card_store.evidence_notice({"evidence": ["E1"]})[0] == "info"
    assert card_store.evidence_notice({"sourced_fields": ["buffer_days"]}) is None
    scenario_notice = card_store.evidence_notice({"scenario": True})
    assert scenario_notice and "情景卡" in scenario_notice[1]
    # 已签核的 1973 卡片带 sourced 字段，不应再打扰
    oil = next(card for card in cards if card.key == "1973_oil_crisis")
    assert card_store.evidence_notice(card_store.as_sandbox_data(oil, oil.profile)["provenance"]) is None

    # 排序里的「推断名次」必须显式标注，且必须是排序中的实体
    inferred_card = next(card for card in cards if card.key == "2018_trade_war")
    assert inferred_card.ground_truth.inferred == ("KOR", "DEU", "JPN", "TWN")
    assert "CHN" not in inferred_card.ground_truth.inferred  # 中国是史料直陈
    assert set(inferred_card.ground_truth.inferred) <= set(inferred_card.ground_truth.ranked)
    bad_inferred = copy.deepcopy(inferred_card.to_payload())
    bad_inferred["ground_truth"]["inferred"] = ["VNM"]  # 不在排序里
    assert any("不在排序里" in issue for issue in card_store.validate(bad_inferred)[0])

    # 非价格案例声明幅度锚点会被拒绝（路线 A）
    no_price = copy.deepcopy(payload)
    no_price.pop("price_shock", None)
    no_price.setdefault("ground_truth", {})["magnitude"] = {"JPN": 4.0}
    no_price["ground_truth"]["magnitude_basis"] = "测试用"
    assert any("只对价格冲击给幅度" in issue for issue in card_store.validate(no_price)[0])

    # 输入可信度标注：字段名必须在档案里定义过
    bad_calibration = copy.deepcopy(payload)
    bad_calibration["calibration"] = {"sourced": ["nope"], "judgment": ["power"]}
    assert any("未定义字段" in issue for issue in card_store.validate(bad_calibration)[0])
    assert all(card.calibration for card in verified)  # 史料卡片必须标明可信度

    # 严格模式：缺证据必须拒绝
    broken = copy.deepcopy(payload)
    broken["actors"][0]["evidence"] = []
    errors, _ = card_store.validate(broken, strict=True)
    assert any("evidence" in issue for issue in errors), errors
    lax_errors, lax_warnings = card_store.validate(broken, strict=False)
    assert not any("evidence" in issue for issue in lax_errors)
    assert any("evidence" in issue for issue in lax_warnings)

    # 结构性错误在两种模式下都拒绝
    bad_epicenter = copy.deepcopy(payload)
    bad_epicenter["epicenter"] = "NOPE"
    assert any("epicenter" in issue for issue in card_store.validate(bad_epicenter)[0])
    bad_weight = copy.deepcopy(payload)
    bad_weight["relations"][0]["weight"] = 0
    assert any("weight" in issue for issue in card_store.validate(bad_weight)[0])
    bad_ref = copy.deepcopy(payload)
    bad_ref["actors"][0]["evidence"] = ["X9"]
    assert any("无法识别" in issue for issue in card_store.validate(bad_ref)[0])
    bad_source = copy.deepcopy(payload)
    bad_source["actors"][0]["evidence"] = ["S99"]
    assert any("超出 sources" in issue for issue in card_store.validate(bad_source)[0])

    # 缺证据的卡片过不了签核
    try:
        card_store.verify_payload(broken)
    except ValueError as exc:
        assert "evidence" in str(exc)
    else:
        raise AssertionError("缺证据的卡片不应通过签核")

    # 草稿可保存、载入沙盘被拒
    with tempfile.TemporaryDirectory() as tmp:
        draft = copy.deepcopy(payload)
        draft.update({"key": "tmp_draft", "status": "draft", "version": 1})
        draft["actors"][0]["evidence"] = []
        path = card_store.save_card(draft, tmp)
        assert path.exists()
        reloaded, problems = card_store.load_cards(tmp)
        assert not problems and reloaded and reloaded[0].status == "draft"
        assert not reloaded[0].usable

    # 起草：骨架来自沙盘，证据按实体名确定性挂接
    hits = [
        kb_mod.Hit(1, 1, "1973 材料", "OECD", "1974", "日本石油几乎全部依赖进口，美国对沙特施压。", 0.0),
        kb_mod.Hit(2, 1, "1973 材料", "OECD", "1974", "意大利与英国同样受创。", 0.0),
    ]
    graph_data = {
        "nodes": [
            {"id": "JPN", "label": "日本", "power": 78, "asset_multiplier": 3.0, "buffer_days": 22,
             "volatility": 0.6, "strategic_intent_group": 2},
            {"id": "USA", "label": "美国", "power": 95, "asset_multiplier": 1.5, "buffer_days": 72,
             "volatility": 0.35, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "USA", "target": "JPN", "weight": 9, "type": "alliance"}],
    }
    draft = card_store.draft_from_graph(graph_data, MACRO, "1973 oil", hits, api_key="")
    assert draft["status"] == "draft" and draft["profile"] == "macro"
    assert draft["actors"][0]["evidence"] == ["E1"]
    assert draft["relations"][0]["evidence"] == ["E1"]  # 两端同时出现才挂接
    assert draft["sources"] == ["1973 材料"]
    # 起草结果（无证据字段时）可宽松保存
    with tempfile.TemporaryDirectory() as tmp:
        assert card_store.save_card(draft, tmp).exists()


def test_card_match() -> None:
    cards, _ = card_store.load_cards()
    cases = {
        "1973 石油危机": "1973_oil_crisis",
        "1973年第一次石油危机": "1973_oil_crisis",
        "2021 芯片荒": "2021_chip_shortage",
        "欧洲能源危机": "2022_europe_energy",
        "台积电断供 汽车": "2021_chip_shortage",  # 靠卡片独有的参与方命中
        "中美半导体断供": None,
        "量子计算突破": None,
        "宁德时代 供应链": None,
    }
    for query, expected in cases.items():
        match = card_store.match_card(query, cards)
        actual = match.card.key if match else None
        assert actual == expected, f"{query} -> {actual}（期望 {expected}）"
        if match:
            assert match.score >= 0.45 and match.reason


def test_dimensions() -> None:
    """参数四要素：量纲/单位必须在，且经济公式对缓冲单调、折损有上限。"""
    for profile in (GEOPOLITICS, MACRO, MICRO):
        names = {item.name for item in profile.node_fields}
        assert {"asset_multiplier", "buffer_days", "volatility"} <= names
        for item in profile.node_fields:
            assert item.unit and item.dimension, f"{profile.key}.{item.name} 缺少量纲或单位"
        multiplier = next(item for item in profile.node_fields if item.name == "asset_multiplier")
        assert multiplier.slider_min >= 1.0  # 权益乘数不可能小于 1

    def damage_with(buffer_days: int) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 200,
                 "volatility": 0.2, "strategic_intent_group": 1},
                {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.5, "buffer_days": buffer_days,
                 "volatility": 0.3, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "T", "weight": 10, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
        model.run(6)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    rich, poor = damage_with(300), damage_with(5)
    assert rich < poor, (rich, poor)
    assert 0 < poor <= 50.0, poor  # 折损上限 50%

    # 旧卡片字段名（leverage / inventory）可通过别名读取
    legacy = {
        "nodes": [{"id": "A", "label": "甲", "power": 90, "leverage": 2.4, "inventory": 45,
                   "volatility": 0.2, "strategic_intent_group": 1}],
        "edges": [],
    }
    agent = StrategicSandboxModel(legacy, MACRO, seed=1).agents["A"]
    assert agent.asset_multiplier == 2.4 and agent.buffer_days == 45
    assert agent.volatility == 0.2


def test_derivations() -> None:
    from core import derive

    # 物理口径 vs 金融口径：两者互不挪用
    observed = derive.compute("physical", {"stock_days": 45})
    assert observed and observed.basis == "observed" and observed.value == 45
    assert derive.compute("physical", {"stock_days": 0}) is None
    computed = derive.compute("import_cover", {"stock_days": 45, "reserves_usd_bn": 12.0, "monthly_import_usd_bn": 3.0})
    assert computed and computed.basis == "computed" and computed.value == 120.0
    assert "30 × 外储" in computed.formula
    assert derive.compute("import_cover", {}) is None
    assert derive.compute("cash_runway", {"cash_usd_bn": 30.0, "daily_opex_usd_bn": 1.0}).value == 30.0

    # 引擎：buffer_days 由输入计算，并留下计算记录
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 10,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.5,
             "reserves_usd_bn": 12.0, "monthly_import_usd_bn": 3.0,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "trade"}],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    agent = model.agents["T"]
    assert agent.buffer_days == 120  # 30 × 12 ÷ 3，覆盖了声明的 10 天
    assert agent.derivations["buffer_days"]["basis"] == "computed"
    assert agent.derivations["buffer_days"]["inputs"]["reserves_usd_bn"] == 12.0

    # 卡片：编译时同样计算，并把过程写进 provenance
    card = next(item for item in card_store.load_cards()[0] if item.key == "1973_oil_crisis")
    assert card.derivations
    graph = card_store.compile_graph(card, card.profile)
    assert graph["derivations"]
    jpn = next(node for node in graph["nodes"] if node["id"] == "JPN")
    # 2026-11-13：`trade` 边试过整体切到 `binding_import`（库存 vs 外储取小），
    # 后来收回了——因为它对 2018 关税战这类**非外汇冲击**是错的口径
    # （见 `test_buffer_kind_coverage` 的说明）。所以卡片级默认仍是 `import_cover`，
    # 这里断言的是「外储覆盖算得出来」，而不是「取小取到了哪个」。
    assert 100 <= jpn["buffer_days"] <= 130, jpn  # 30 × 12.2 ÷ 3.19 ≈ 115
    record = next(d for d in graph["derivations"] if d["entity"] == "JPN" and d["field"] == "buffer_days")
    assert record["basis"] == "computed", record
    assert record["inputs"]["reserves_usd_bn"] == 12.2, record
    sandbox = card_store.as_sandbox_data(card, card.profile)
    assert sandbox["provenance"]["derivations"]


def test_buffer_policy() -> None:
    """同一条边上，缓冲口径随关系类型切换：物理断供看库存，金融信用看外储。"""
    base = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 200,
             "stock_days": 5, "volatility": 0.2, "reserves_usd_bn": 120.0, "monthly_import_usd_bn": 20.0,
             "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 200,
             "stock_days": 5, "volatility": 0.3, "reserves_usd_bn": 120.0, "monthly_import_usd_bn": 20.0,
             "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "sanction"}],
    }

    def run_with(edge_type: str, stock_days: int, buffer_kind: str | None = None) -> dict:
        data = copy.deepcopy(base)
        data["nodes"][1]["stock_days"] = stock_days
        data["edges"][0]["type"] = edge_type
        if buffer_kind:
            data["edges"][0]["buffer"] = buffer_kind
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
        model.run(3)
        return model.agents["T"].buffer_used

    # 实物断供（边声明 physical）→ 用库存天数
    physical = run_with("sanction", 5, buffer_kind="physical")
    assert physical["kind"] == "physical" and physical["basis"] == "observed", physical
    assert physical["days"] == 5

    # 同盟（金融信用）→ 用外储覆盖 30 × 120 ÷ 20 = 180 天
    financial = run_with("alliance", 5)
    assert financial["kind"] == "import_cover" and financial["days"] == 180.0, financial

    # 没有库存数据 → 物理口径回落声明值，并把 basis 标为 fallback
    fallback = run_with("sanction", 0, buffer_kind="physical")
    assert fallback["kind"] == "physical" and fallback["basis"] == "fallback", fallback
    assert fallback["days"] == 180.0  # 声明值来自外储派生

    # 库存越低，物理缓冲越弱 → 折损更高
    def damage_for(stock_days: int) -> float:
        data = copy.deepcopy(base)
        data["nodes"][1]["stock_days"] = stock_days
        data["edges"][0]["buffer"] = "physical"
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
        model.run(3)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    assert damage_for(5) > damage_for(120)

    # 档案策略（不声明 buffer 时）：sanction 必须走 market_access，不是 physical。
    # 变异 ③ 把 profiles 里的 ("sanction", "market_access") 改成 physical 时，
    # 上面所有断言都不动（它们全部显式声明了 buffer）——2026-11-13 实测漏抓。
    policy = run_with("sanction", 5)
    assert policy["kind"] == "market_access", policy

    # 同上，但把 market_access 的两个输入填上，钉住它是「算出来的」而不是回落：
    # 30 × (1 − 0.50) × (6 − 1) × 0.12 = 9.0 天
    data = copy.deepcopy(base)
    data["nodes"][1].update({"export_markets": 6, "export_to_shock_share": 0.50})
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
    model.run(3)
    used = model.agents["T"].buffer_used
    assert used["kind"] == "market_access" and used["basis"] == "computed", used
    assert abs(used["days"] - 9.0) < 0.01, used


def test_moratorium_approved_share_is_traced_to_its_own_arithmetic() -> None:
    """卡片上那个「已批占比」必须与卡片自己给出的分子/分母对得上。

    这张卡的幅度**全部**压在一个字段上（`buffer = 365 × share`），所以这个字段一旦
    被手改回旧值，报告里每个百分比都会跟着动，而没有任何断言会响。
    2026-11-13 逐家核实：DLR 0.55→0.18（在建 1.5GW ÷ 在建+可建 8.5GW）、
    EQIX 0.65→0.63、CRWV 0.30→0.37、CIFR 0.20→0.17，每条都在 `indicators` 里
    记了分子分母与来源。

    这里钉两件事：
      ① 节点字段 == 同实体的 indicator 值（改一个不改另一个就失败）
      ② `calibration.sourced` 不许再声称这个字段已溯源
         —— 卡片自己的 note 写着「四家的分子不是同一个量」，那不是已溯源
    """
    cards, _ = card_store.load_cards(include_draft=True)
    card = next(card for card in cards if card.key == "2026_datacenter_moratorium")

    calibration = card.calibration
    assert "approved_capacity_share" not in (calibration.get("sourced") or []), calibration.get("sourced")
    assert "approved_capacity_share" in (calibration.get("judgment") or []), calibration.get("judgment")

    traced = [item for item in card.indicators if "已批产能占管线" in item.name]
    assert len(traced) >= 4, f"只有 {len(traced)} 条可复算指标，核过的四家都该在"
    shares = {actor.id: actor.attrs.get("approved_capacity_share") for actor in card.actors}
    for item in traced:
        assert item.evidence, f"{item.entity} 的可复算指标没有来源"
        assert abs(float(item.value) - float(shares[item.entity])) < 1e-9, (
            f"{item.entity}: 指标写 {item.value}，节点字段写 {shares[item.entity]}"
        )

    # 核对过的四家必须都引到了新增的那几条披露
    for node in ("DLR", "EQIX", "CRWV", "CIFR"):
        actor = next(actor for actor in card.actors if actor.id == node)
        assert len(actor.evidence) >= 2, f"{node} 只引了 {actor.evidence}，核实过的该有原始披露"


def test_access_buffer_uses_approved_pipeline() -> None:
    """准入型冲击可以、也必须用「已批容量」当缓冲。

    这个组合原先表达不了：`_derive_kind` 看到 `approved_capacity` 就判
    `regulatory_cost`，所以准入型只能退到 `market_access`——而它的公式
    （30×(1−占比)×(市场数−1)×0.12）是给国家级出口市场标定的，企业只有 3–60 个
    辖区 ⇒ 1–100 天，缓冲小于一步的节点直接顶到 `min_margin`、并列丢序
    （2026-11-13 实测：准入卡前两名并列 95%）。

    `approved_pipeline` 与 `approved_capacity` 公式相同，但映射到 `access`：
    **口径不等于类型**，收费与关掉市场用的是同一个物理量。
    """
    cards, _ = card_store.load_cards(include_draft=True)

    # 合成：把一张准入型卡的边换成 approved_pipeline，类型必须仍是 access。
    # 这证明「口径不等于类型」——同一个物理量（已批容量）被收费打是成本型，
    # 被关掉市场打才是准入型。（不能用 2026_datacenter_backlash 做源：它有卡片级
    # regulatory_cost，规则 1 会先命中，换成什么口径都还是 regulatory_cost。）
    source = next(card for card in cards if card.key.startswith("2019_china"))
    assert source.impact_kind == "access", source.impact_kind
    payload = copy.deepcopy(source.to_payload())
    for relation in payload["relations"]:
        if relation.get("buffer"):
            relation["buffer"] = "approved_pipeline"
    assert not card_store.validate(payload)[0], card_store.validate(payload)[0]
    switched = card_store._card_from_payload(payload, None, (), ())
    assert switched.impact_kind == "access", switched.impact_kind

    # 图上跑真实卡：缓冲必须是算出来的，不能回落声明值。
    # （2019 集采卡填的是 export_markets，没有 approved_capacity_share，
    #   换成这个口径会静默 fallback —— 那正是本轮要修的病，见卡片校验里的告警。）
    moratorium = next(card for card in cards if card.key == "2026_datacenter_moratorium")
    specs = {relation.buffer for relation in moratorium.relations if relation.buffer}
    assert specs == {"approved_pipeline"}, specs
    assert moratorium.impact_kind == "access", moratorium.impact_kind

    graph = card_store.compile_graph(moratorium, moratorium.profile)
    model = StrategicSandboxModel(
        graph, moratorium.profile, shock_target=moratorium.epicenter,
        seed=7, transmission_key="expectation", step_days=moratorium.step_days,
    )
    model.run(moratorium.steps)
    used = [agent.buffer_used for agent in model.agents.values() if agent.buffer_used]
    assert used, "没有任何节点被命中，这条守卫等于没测"
    assert all(item["kind"] == "approved_pipeline" for item in used), used
    assert all(item["basis"] == "computed" for item in used), used


def test_buffer_input_warning_only_flags_live_dimensions() -> None:
    """「声明了口径却算不出来」的告警必须只报真正的缺陷。

    这条告警的价值全在信噪比。首次实现时对**每个** relation 的两端都报，
    结果 1973 / 2013 / 2019 / 2026 四张卡各报一两条，全是噪声：
    震中节点（EC / NHSA / US_LOCAL）是冲击的**发出方**，本来就不需要缓冲；
    `physical` 的回落**是设计**（节点只写 `buffer_days`，不填库存观测）。
    一条每次都响、响的都是假事的告警，等价于没有——读的人会学会跳过它。
    """
    cards, _ = card_store.load_cards(include_draft=True)

    # ① physical：只给 buffer_days 是合法输入，删掉库存观测不该报警。
    base = copy.deepcopy(next(c for c in cards if c.key == "1973_oil_crisis").to_payload())
    for relation in base["relations"]:
        relation["buffer"] = "physical"
    for actor in base["actors"]:
        actor.pop("stock_days", None)
    _, warnings = card_store.validate(base)
    assert not [w for w in warnings if "buffer" in w], warnings

    # ② 震中（冲击发出方）缺口径输入不该报警——它没有缓冲是角色使然。
    other = copy.deepcopy(next(c for c in cards if c.key == "2026_datacenter_moratorium").to_payload())
    epicenter = other["epicenter"]
    assert any(r["source"] == epicenter for r in other["relations"]), "需要有以震中为源头的边才测得到"
    _, warnings = card_store.validate(other)
    assert not [w for w in warnings if "buffer" in w], warnings

    # ③ 受损方缺输入 ⇒ 必须报警，而且要点名是哪个节点。这是这条告警存在的唯一理由。
    victim = other["relations"][0]["target"]
    for actor in other["actors"]:
        if actor["id"] == victim:
            actor.pop("approved_capacity_share", None)
    _, warnings = card_store.validate(other)
    flagged = [w for w in warnings if "buffer" in w]
    assert flagged, "受损方缺输入却不报警，这条告警等于没写"
    assert victim in flagged[0] and "approved_pipeline" in flagged[0], flagged


def test_time_horizon() -> None:
    """时间尺度显式化：同一步数，步长越短 → 单次冲击折算的期间损失越小。"""
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 120,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 120,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "trade"}],
    }

    def damage_at(step_days: int) -> float:
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5, step_days=step_days)
        model.run(8)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    short, long = damage_at(30), damage_at(365)
    assert 0 < short < long <= 50, (short, long)
    # 步长写进模型，用于复现与展示
    assert StrategicSandboxModel(data, MACRO, seed=1, step_days=30).step_days == 30

    # 卡片声明的步长会一路传到回测案例
    oil = next(card for card in card_store.load_cards()[0] if card.key == "1973_oil_crisis")
    assert oil.step_days == 40
    assert backtest.card_to_case(oil).step_days == 40


def test_market_access_buffer() -> None:
    """关税型冲击看市场准入；边声明可覆盖档案默认策略。"""
    from core import derive

    wide = derive.compute("market_access", {"export_markets": 25, "export_to_shock_share": 0.05})
    narrow = derive.compute("market_access", {"export_markets": 8, "export_to_shock_share": 0.5})
    assert wide and narrow
    assert wide.value > narrow.value  # 市场越多、对冲击源依赖越低 → 缓冲越大
    assert derive.compute("market_access", {"export_markets": 0, "export_to_shock_share": 0.2}) is None
    assert derive.TRANSFER_EFFICIENCY > 0

    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 120,
             "stock_days": 10, "export_markets": 20, "export_to_shock_share": 0.5,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 120,
             "stock_days": 10, "export_markets": 20, "export_to_shock_share": 0.5,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 10, "type": "sanction"}],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    model.run(6)
    used = model.agents["T"].buffer_used
    assert used["kind"] == "market_access", used
    # 30 × (1-0.5) × (20-1) × 0.12 = 34.2 天
    assert abs(used["days"] - 34.2) < 0.5, used

    # 同一条边改成实物库存口径 → 用 stock_days
    physical = copy.deepcopy(data)
    physical["edges"][0]["buffer"] = "physical"
    model = StrategicSandboxModel(physical, MACRO, shock_target="S", seed=5)
    model.run(6)
    assert model.agents["T"].buffer_used["kind"] == "physical"
    assert model.agents["T"].buffer_used["days"] == 10

    # 非法口径在卡片校验阶段就被拒绝
    card_payload = copy.deepcopy(card_store.load_cards()[0][0].to_payload())
    card_payload["relations"][0]["buffer"] = "nonsense"
    assert any("buffer 非法" in issue for issue in card_store.validate(card_payload)[0])


def test_substitution() -> None:
    """替代边：一方受创时另一方获益，且替代边本身不传损害。"""
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 120,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "A", "label": "受损方", "power": 80, "asset_multiplier": 2.0, "buffer_days": 30,
             "volatility": 0.3, "strategic_intent_group": 2},
            {"id": "B", "label": "承接方", "power": 60, "asset_multiplier": 2.0, "buffer_days": 200,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [
            {"source": "S", "target": "A", "weight": 10, "type": "sanction"},
            {"source": "A", "target": "B", "weight": 8, "type": "substitute"},
        ],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    model.run(5)
    rows = {row["id"]: row for row in model.damage_report()}

    assert rows["A"]["damage_pct"] > 0, rows["A"]           # 依赖方受损
    assert rows["B"]["gain_pct"] > 0, rows["B"]             # 替代方获益
    assert rows["B"]["damage_pct"] == 0, rows["B"]          # 未被传染
    assert model.agents["B"].power > model.agents["B"].initial_power
    assert model.agents["B"].damage_factor == 1.0           # 替代边不传损害
    assert model.agents["B"].gain <= model.transmission.max_gain

    # 回测：受益方命中（2018 的越南/墨西哥、2022 的美挪卡、2023 的南非）
    report = backtest.run()
    scores = {score.case_key: score for score in report.scores if score.model_key == "economic"}
    assert scores["2018_trade_war"].benefit_overlap == 1.0, scores["2018_trade_war"].model_gainers
    assert set(scores["2018_trade_war"].model_gainers) == {"VNM", "MEX"}
    # 2022：三个替代供给方都应被判为受益（震中俄罗斯自己也会因涨价获益，排在其后）
    assert {"USA", "NOR", "QAT"} <= set(scores["2022_europe_energy"].model_gainers)
    assert scores["2022_europe_energy"].benefit_overlap == 1.0
    assert scores["2023_red_sea_shipping"].benefit_overlap == 1.0
    assert report.benefit_scores()


def test_scarcity_rent() -> None:
    """价格机制 + 时序：震中先受损，延迟若干步后靠涨价回补；替代边可带租金。"""
    data = {
        "nodes": [
            {"id": "S", "label": "产油国", "power": 58, "asset_multiplier": 1.0, "buffer_days": 300,
             "volatility": 0.5, "strategic_intent_group": 1},
            {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 30,
             "volatility": 0.4, "strategic_intent_group": 2},
            {"id": "B", "label": "同行供给方", "power": 60, "asset_multiplier": 1.2, "buffer_days": 280,
             "volatility": 0.5, "strategic_intent_group": 1},
        ],
        "edges": [
            {"source": "S", "target": "A", "weight": 10, "type": "trade"},
            {"source": "S", "target": "B", "weight": 6, "type": "substitute", "rent": 0.4},
        ],
        "epicenter_rent": {"after_steps": 2, "rate": 0.6},
    }
    early = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    early.run(1)
    assert early.agents["S"].gain == 0.0  # 窗口之前没有租金

    late = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
    late.run(6)
    rent = late.agents["S"].gain
    assert rent > 0, late.agents["S"].gain
    # 震中受损但被租金回补：净损失小于 30% 的初始冲击
    shock_loss = 1 - late.agents["S"].power / late.agents["S"].initial_power
    assert 0 <= shock_loss < 0.3, shock_loss
    assert late.agents["S"].power > late.agents["S"].initial_power * 0.7

    # 替代边带 rent：同行供给方既抢份额也吃租金
    peer = late.agents["B"]
    assert peer.gain > 0
    volume_only = copy.deepcopy(data)
    volume_only["edges"][1].pop("rent")
    no_rent = StrategicSandboxModel(volume_only, MACRO, shock_target="S", seed=5)
    no_rent.run(6)
    assert peer.gain > no_rent.agents["B"].gain


def test_rent_decay() -> None:
    """「先亏、后赚、再回落」：租金在 decay_after 之后按几何衰减。"""
    base = {
        "nodes": [
            {"id": "S", "label": "供给方", "power": 70, "asset_multiplier": 1.2, "buffer_days": 200,
             "volatility": 0.4, "strategic_intent_group": 1},
            {"id": "A", "label": "需求方", "power": 90, "asset_multiplier": 2.0, "buffer_days": 25,
             "volatility": 0.4, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
        "epicenter_rent": {"after_steps": 1, "rate": 0.8, "decay_after": 3, "decay_rate": 0.5},
    }

    def gain_at(steps: int, data=None) -> float:
        model = StrategicSandboxModel(data or base, MACRO, shock_target="S", seed=5)
        model.run(steps)
        return model.agents["S"].gain

    peak = max(gain_at(steps) for steps in (2, 3))
    late = gain_at(8)
    assert peak > 0
    assert late < peak * 0.6, (late, peak)  # 衰减段生效

    # 不配 decay_after 时不衰减（收益只随下游损失变化）
    no_decay = copy.deepcopy(base)
    no_decay["epicenter_rent"] = {"after_steps": 1, "rate": 0.8}
    assert gain_at(8, no_decay) >= gain_at(3, no_decay) - 1e-9

    # 卡片校验：decay_after 不能早于 after_steps
    payload = copy.deepcopy(next(card for card in card_store.load_cards()[0] if card.epicenter_rent).to_payload())
    payload["epicenter_rent"]["decay_after"] = 0
    payload["epicenter_rent"]["after_steps"] = 2
    assert any("decay_after" in issue for issue in card_store.validate(payload)[0])


def test_net_import_cover() -> None:
    """转口经济体用净进口做分母，避免把"进来再出去"算成消耗。"""
    from core import derive

    gross = derive.compute("import_cover", {"reserves_usd_bn": 70.0, "monthly_import_usd_bn": 58.0})
    net = derive.compute(
        "import_cover",
        {"reserves_usd_bn": 70.0, "monthly_import_usd_bn": 58.0, "monthly_re_export_usd_bn": 30.0},
    )
    assert gross and net
    assert net.value > gross.value * 1.5  # 净进口 28 → 缓冲显著上升
    assert net.inputs["net_monthly_import_usd_bn"] == 28.0
    assert "再出口" in net.formula

    # 再出口给到与进口相等时，分母有下限保护，不会算出无穷大
    extreme = derive.compute(
        "import_cover",
        {"reserves_usd_bn": 70.0, "monthly_import_usd_bn": 58.0, "monthly_re_export_usd_bn": 58.0},
    )
    assert extreme and extreme.value <= 30 * 70 / (58 * 0.1)

    # 卡片里荷兰已按净进口重算
    nl = next(card for card in card_store.load_cards()[0] if card.key == "2022_europe_energy")
    actor = next(item for item in nl.actors if item.id == "NLD")
    assert actor.attrs.get("monthly_re_export_usd_bn") == 300.0
    assert actor.attrs["buffer_days"] > 300


def test_geographic_risk() -> None:
    """地理邻近风险放大同等冲击；默认 0 时行为不变。"""
    def damage_for(risk: float) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "源", "power": 90, "asset_multiplier": 1.5, "buffer_days": 150,
                 "volatility": 0.2, "strategic_intent_group": 1},
                {"id": "T", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 150,
                 "volatility": 0.3, "geographic_risk": risk, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "T", "weight": 9, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
        model.run(6)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "T")

    assert damage_for(0.0) > 0
    assert damage_for(0.5) > damage_for(0.0)
    assert damage_for(1.0) > damage_for(0.5)

    # 卡片里波兰的地缘风险已落盘（2022 案例的修正依据）
    poland = next(
        actor
        for card in card_store.load_cards()[0]
        if card.key == "2022_europe_energy"
        for actor in card.actors
        if actor.id == "POL"
    )
    assert poland.attrs["geographic_risk"] == 0.5


def test_power_anchor_and_rigidity() -> None:
    """power 由 GDP 换算；成本刚性让价格回落后损失继续扩大。"""
    # 1) power_anchor：2022 卡片用 GDP 标度
    card = next(item for item in card_store.load_cards()[0] if item.key == "2022_europe_energy")
    graph = card_store.compile_graph(card, card.profile)
    assert graph["power_anchor"]["reference_usd_tn"] == 25.5
    powers = {node["id"]: node["power"] for node in graph["nodes"]}
    assert powers["USA"] == 100
    assert powers["RUS"] == round(100 * 2.2 / 25.5)

    model = StrategicSandboxModel(graph, card.profile, shock_target="RUS", seed=1, step_days=card.step_days)
    # 编译时 power 取整用于展示，引擎保留原值，允许 0.5 以内差异
    assert abs(model.agents["RUS"].initial_power - powers["RUS"]) < 0.5

    # 2) 收入/成本分离：固定成本占比越高，同样的收入下滑吃掉越多利润
    def power_after(share: float, steps: int) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "供给方", "power": 90, "asset_multiplier": 1.5, "buffer_days": 120,
                 "volatility": 0.3, "fixed_cost_share": share, "strategic_intent_group": 1},
                {"id": "A", "label": "需求方", "power": 80, "asset_multiplier": 2.0, "buffer_days": 30,
                 "volatility": 0.3, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
            "epicenter_rent": {"after_steps": 0, "rate": 0.2, "decay_after": 2, "decay_rate": 0.5},
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
        model.run(steps)
        return model.agents["S"].power

    rigid = power_after(0.6, 8)
    flexible = power_after(0.0, 8)
    assert rigid < flexible, (rigid, flexible)

    # 会计恒等式：固定成本 60% + 收入掉到 70% → 利润率只剩 25%
    data = {
        "nodes": [
            {"id": "S", "label": "供给方", "power": 100, "asset_multiplier": 1.0, "buffer_days": 30,
             "volatility": 0.0, "fixed_cost_share": 0.6, "strategic_intent_group": 1},
        ],
        "edges": [],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
    agent = model.agents["S"]
    agent.damage_factor = 0.7  # 收入掉 30%
    model.transmission.settle_costs(model)
    assert abs(agent.power - 100 * 0.25) < 1e-6, agent.power
    # 收入只掉 30%，被固定成本放大后实力掉了 75%；额外的 64% 是"利润率压缩"
    assert abs(agent.cost_penalty - (1 - 0.25 / 0.7)) < 1e-6, agent.cost_penalty

    # 3) 自给率：只被切断进口那一部分，等效缓冲被放大
    def damage_with(share: float) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "禁运方", "power": 60, "control": 25, "asset_multiplier": 1.0,
                 "buffer_days": 200, "volatility": 0.4, "strategic_intent_group": 1},
                {"id": "A", "label": "依赖方", "power": 90, "asset_multiplier": 2.0, "buffer_days": 70,
                 "volatility": 0.3, "self_sufficiency": share, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=7)
        model.run(5)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "A")

    assert damage_with(0.65) < damage_with(0.0)  # 自给率高 → 受损轻


def test_mass_vs_control() -> None:
    """体量与控制力分离：小体量 + 高控制力同样能造成重创。"""
    def damage_with(control: int, mass: int = 50) -> float:
        data = {
            "nodes": [
                {"id": "S", "label": "卡口方", "power": mass, "control": control,
                 "asset_multiplier": 1.2, "buffer_days": 200, "volatility": 0.3,
                 "strategic_intent_group": 1},
                {"id": "A", "label": "依赖方", "power": 90, "asset_multiplier": 2.0,
                 "buffer_days": 60, "volatility": 0.3, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=5)
        model.run(4)
        return next(row["damage_pct"] for row in model.damage_report() if row["id"] == "A")

    # 同样体量，控制力决定打击强度
    assert damage_with(60) > damage_with(10)
    # 体量小但控制力高 → 仍能打出可观伤害（1973 沙特、2011 瑞萨的情形）
    powerful_small = damage_with(60, mass=5)
    weak_large = damage_with(10, mass=95)
    assert powerful_small > weak_large, (powerful_small, weak_large)

    # 未声明 control 时沿用 power（向后兼容）
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 80, "asset_multiplier": 1.2, "buffer_days": 200,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "A", "label": "靶", "power": 80, "asset_multiplier": 2.0, "buffer_days": 60,
             "volatility": 0.2, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "A", "weight": 8, "type": "trade"}],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
    assert model.agents["S"].control == 80


def test_price_channel() -> None:
    """价格通道 = 进口账单占 GDP × (账单倍数 − 1)；自给率与指数化都不该进入这个乘积。

    账单倍数 = m^(1+ε)，ε 是短边进口需求弹性（`import_demand_elasticity`）。
    ε 在这里**写成字面量 0.08** 而不是引用常量：这个数的唯一依据是文献区间
    （Cooper 2003 石油 −0.024…−0.109；Andersen et al. 2011 天然气工业 −0.06…−0.18），
    改它必须同时改注释与报告，所以让它在测试里也硬一次。
    """
    def run(share: float, indexation: float, multiple: float, self_suff: float = 0.0):
        data = {
            "nodes": [
                {"id": "S", "label": "出口国", "power": 60, "control": 30, "asset_multiplier": 1.0,
                 "buffer_days": 300, "volatility": 0.3, "strategic_intent_group": 1},
                {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 400,
                 "volatility": 0.2, "commodity_import_share": share, "indexation": indexation,
                 "self_sufficiency": self_suff, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
            "price_shock": {"multiple": multiple},
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
        model.run(2)
        return model.agents["A"]

    # 手算：1.5% × (4^0.92 − 1) = 5.37%。指数化只进通胀压力，不进 GDP 损失。
    expected = 0.015 * (4.0 ** (1 - 0.08) - 1)
    agent = run(0.015, 0.9, 4.0)
    assert abs(agent.price_damage - expected) < 1e-9, agent.price_damage
    assert abs(agent.inflation_pressure - expected * 0.9) < 1e-9
    assert abs(run(0.015, 0.0, 4.0).price_damage - expected) < 1e-9

    # 数量响应的方向：账单涨得比价格慢 ⇒ 损失严格小于「量一动不动」的旧口径
    assert expected < 0.015 * (4.0 - 1.0), "ε<0 必须让损失变小，否则符号错了"

    # 关键断言：自己产油也照样按世界价格付钱，自给率不能减免价格损失
    assert abs(run(0.015, 0.0, 4.0, self_suff=0.9).price_damage - expected) < 1e-9

    # 单调性
    assert run(0.02, 0.5, 4.0).price_damage > run(0.01, 0.5, 4.0).price_damage
    assert run(0.015, 0.5, 5.0).price_damage > run(0.015, 0.5, 3.0).price_damage
    # 价格没涨时通道关闭
    assert run(0.015, 0.9, 1.0).price_damage == 0.0


def test_historical_analogue() -> None:
    """历史同构坐标：留一验证要能找回同类，且区分"无候选"与"配错"。"""
    from core import analogue

    rows = analogue.leave_one_out()
    # 不写死案例数：同构库会随卡片增长（10 → 14），钉死数字的后果是每补一张史料卡
    # 就要回来改一次测试。这里钉的是**登记表与实测一致**：
    # PHENOMENON 里登记的每一例都必须出现在留一法输出里，反之亦然。
    assert len(rows) == len(analogue.PHENOMENON) >= 10, (
        f"留一法输出 {len(rows)} 例，PHENOMENON 登记 {len(analogue.PHENOMENON)} 例"
    )
    assert analogue.accuracy(rows) >= 0.85, analogue.accuracy(rows)

    by_case = {row["案例"]: row for row in rows}
    # 1973 与 1979 必须互为最近邻（同类能源价格冲击）
    assert by_case["1973 第一次石油危机"]["同构类别"] == "能源价格"
    assert by_case["1979 第二次石油危机"]["同构类别"] == "能源价格"
    # 2026-11-17 之前，「贸易准入」只有 2018 贸易战一例，留一法只能标「无候选」。
    # 补入洗衣机保障措施与俄食品禁令后它有了同类，断言因此从「必须无候选」
    # 改为「必须找到同现象类别」——**这条变化本身就是补卡的效果**，
    # 不能反过来把测试固定死在旧假象上。
    trade = next(row for key, row in by_case.items() if "贸易战" in key)
    assert trade["命中"] is True, f"贸易战没能找回贸易准入同类：{trade}"
    assert trade["同构类别"] == "贸易准入", trade
    assert "无候选" in analogue.format_table(rows)

    # 「同类仅此一例」必须显式出现在表里，而不是悄悄从分母里消失。
    # 2026-11-14 补入四张监管成本卡之后，NEM3 的 regulatory_cost 同类型已有 5 例，
    # 但它所在的「监管定价」子类别仍只有自己一例——这种情况既不能算命中，
    # 也不该算配错，唯一正确的处理是把它**看见**并单列。
    lonely = [row for row in rows if "同类仅此一例" in str(row["最近同构"])]
    assert lonely, "同类只有一例的案例消失了：它必须出现在表里并标为无候选"
    assert all(row["命中"] is None for row in lonely)

    # 硬门槛：类型不同不互比
    fps = analogue.fingerprints(include_scenario=False)
    price = next(fp for fp in fps if fp.shock_type == "price")
    physical = next(fp for fp in fps if fp.shock_type == "physical")
    assert price.distance(physical) == 1.0


def test_analogue_group_dimensions() -> None:
    """「五维坐标」要按冲击类型读，不能按库读。

    2026-11-14 实测：距离的分母取**全库**极差，只要全库有分歧，某一维在某一组里
    就算"有效"——哪怕该组五例取值全同，分子恒 0、分母照占。物理断供组因此实际
    只有缓冲与承接两维在投票，距离被压成 2/5。排序不受影响（同一组除以同一个数），
    但「留一验证 7/8 = 五维都很准」这个读法是错的。

    同时钉住另一处：极差不足 MIN_SPAN 的维度**仍然参与投票**，只是改了分母。
    报告曾写它「不参与判定」，与同一张表里它出现在差异项自相矛盾。
    """
    from core import analogue

    pool = [fp for fp in analogue.fingerprints(include_scenario=False) if fp.key in analogue.PHENOMENON]
    rows = analogue.group_dimension_audit(pool)
    assert {row["shock_type"] for row in rows} == {fp.shock_type for fp in pool}

    for row in rows:
        group = [fp for fp in pool if fp.shock_type == row["shock_type"]]
        if len(group) < 2:
            # 单例组没有比较对象，不能报「维度都有效」——那是没比较，不是比过了
            assert row["comparable"] is False
            assert row["active"] == [] and row["flat"] == []
            continue
        assert row["comparable"] is True
        assert set(row["active"]) | set(row["flat"]) == set(analogue.FEATURES)
        assert not (set(row["active"]) & set(row["flat"]))
        for name in row["flat"]:
            assert len({fp.values[name] for fp in group}) == 1, (row["shock_type"], name)
        for name in row["active"]:
            assert len({fp.values[name] for fp in group}) > 1, (row["shock_type"], name)

    # 物理断供组：若它仍有「组内全员相同」的维度，报告必须把这层压降披露出来
    physical = next((row for row in rows if row["shock_type"] == "physical"), None)
    if physical and physical["comparable"] and physical["flat"]:
        assert len(physical["active"]) < len(analogue.FEATURES)

    # 极差不足 MIN_SPAN 但取值不等的维度：必须仍产生一条判定，不许静默跳过
    base = {
        "price_share": 0.2,
        "conflict_share": 0.0,
        "regulatory_share": 0.0,
        "buffer": 0.2,
        "substitute_rate": 0.0,
    }
    spans = {
        "price_share": 0.4,
        "conflict_share": 0.024,  # <= MIN_SPAN
        "regulatory_share": 0.9,
        "buffer": 0.4,
        "substitute_rate": 0.3,
    }
    left = analogue.Fingerprint("a", "甲", "price", {**base, "conflict_share": 0.024})
    right = analogue.Fingerprint("b", "乙", "price", {**base, "conflict_share": 0.006})
    same, diff = analogue.compare(left, right, spans)
    assert any("对峙" in item for item in same + diff), (same, diff)


def test_regulatory_cost() -> None:
    """监管成本型冲击：类型由数据推导、机制真的生效、豁免真的豁免、零值维度不算同构。

    这组守卫针对的是「加了个标签但机制没跑」这种假修复——
    2026-11-12 在 2023 红海那张卡上踩过一次：改了 impact_kind 但坐标纹丝不动。
    """
    from core import analogue, backtest
    from core import cards as card_store
    from core.engine import StrategicSandboxModel

    cards, _ = card_store.load_cards()
    card = next(c for c in cards if c.key == "2026_datacenter_backlash")
    assert card.impact_kind == "regulatory_cost"
    assert card.regulatory_cost.get("burden") == 0.04

    graph = card_store.compile_graph(card, card.profile)
    nodes = {node["id"]: node for node in graph["nodes"]}
    # 卡片级默认值下发到每个项目节点；震中不交自己的费，豁免名单不承担
    assert nodes["DLR"]["regulatory_burden"] == 0.04
    assert "regulatory_burden" not in nodes["MSFT"], "豁免节点不该带强制成本"
    assert "regulatory_burden" not in nodes["VA_SCC"], "震中不该带强制成本"
    # 监管口径的缓冲来自「已批容量占比」，不是库存、现金或出口市场。
    # 断言「下发」本身，不钉具体数值：数值会被核实修正（2026-11-13 从 0.30 核到 0.37），
    # 硬编码会让每条输入修正都变成一次测试失败，久了就没人当真。
    declared = next(a for a in card.actors if a.id == "CRWV").attrs["approved_capacity_share"]
    assert nodes["CRWV"]["approved_capacity_share"] == declared
    # 2026-11-13 事实修正：设备商与独立发电商不是大负荷客户，不承担 GS-5 强制成本。
    # 这一条容易被「给全图统一下发 burden」的实现悄悄改回去，所以钉死在这里。
    assert nodes["GEV"]["regulatory_burden"] == 0.0, nodes["GEV"]
    assert nodes["CEG"]["regulatory_burden"] == 0.0, nodes["CEG"]

    case = backtest.card_to_case(card)
    model = StrategicSandboxModel(
        case.graph, card.profile, shock_target=case.epicenter, seed=7, step_days=case.step_days
    )
    model.run(case.steps)
    rows = {row["id"]: row for row in model.damage_report()}

    # 机制确实跑出来了：受损方有监管归因损失，豁免方为 0
    assert rows["DLR"]["regulatory_pct"] > 0, rows["DLR"]
    assert rows["MSFT"]["regulatory_pct"] == 0, rows["MSFT"]
    # 二跳受害方（设备商 / 发电商）只吃级联，不吃强制成本
    assert rows["GEV"]["regulatory_pct"] == 0, rows["GEV"]
    assert rows["CEG"]["regulatory_pct"] == 0, rows["CEG"]
    # 缓冲天数按新口径算出（0.30 × 365 = 109.5 天），不是回落的默认值
    # 钉公式（365 × 已批占比）与「真的算出来了」，不钉数值——同一个理由
    assert rows["CRWV"]["buffer"]["basis"] == "computed", rows["CRWV"]["buffer"]
    assert abs(rows["CRWV"]["buffer"]["days"] - 365 * declared) < 0.1, rows["CRWV"]["buffer"]
    # 没有价格冲击：价格通道必须整体为零，不能有一分钱漏到别的口径上
    assert all(row["price_pct"] == 0 for row in rows.values())

    # 回归：没有强制成本字段的案例，regulatory_pct 必须全为 0（新字段不得污染老案例）。
    # 判据从「排除 NEM 3.0 这一张」改成「排除所有带 regulatory_cost 的卡」：
    # 2026-11-14 补入四张监管成本史料卡（SOX / REACH / 杜宾 / GDPR）之后，
    # 写死排除名单的写法就失效了。**按键排除会每加一张卡就失效一次**，
    # 而那正是这类守卫最容易被「顺手改测试」改坏的地方。
    for old in (c for c in cards if c.usable and not c.regulatory_cost):
        old_case = backtest.card_to_case(old)
        m = StrategicSandboxModel(
            old_case.graph, old.profile, shock_target=old_case.epicenter, seed=7, step_days=old_case.step_days
        )
        m.run(old_case.steps)
        assert all(row["regulatory_pct"] == 0 for row in m.damage_report()), old.key

    # 规则 4 的本体在 _dim_diff 的三分支，而不是某句文案是否出现：
    #   ① 参照库该维整列为零（span=0）且双方都为零 → 跳过，不算同构
    #   ② 参照库该维有变化（span>0）且双方都为零 → 计入距离，差异为 0（两边都没这个机制，本来就像）
    #   ③ 一方为零一方非零 → 落在包围盒之外，记最大差异
    # 2026-11-13 补入加州 NEM 3.0 之后，监管维由 ① 变成 ②，这是数据变化不是逻辑变化。
    assert analogue._dim_diff(0.0, 0.0, 0.0) == (0.0, False)
    assert analogue._dim_diff(0.0, 0.0, 0.98) == (0.0, True)
    assert analogue._dim_diff(0.0, 0.98, 0.98) == (1.0, True)

    fps = analogue.fingerprints(include_scenario=False)
    spans = analogue.feature_ranges(fps)
    assert spans["regulatory_share"] > 0.5, spans  # 新案例让这一维活了
    # 历史配对里没有被误判成「监管同构」的：老案例的监管值全为 0，差异项里不该出现监管
    left = next(fp for fp in fps if fp.key == "2011_thai_flood")
    right = next(fp for fp in fps if fp.key == "2021_chip_shortage")
    same, diff = analogue.compare(left, right, spans)
    assert not any("监管" in item for item in diff), (same, diff)
    assert left.values["regulatory_share"] == 0 and right.values["regulatory_share"] == 0

    # 监管成本型现在有历史同类了：检索必须找到**监管成本**的历史案例，且只找到这一类。
    # 2026-11-14 补入四张合规成本史料卡之后，最近邻从「只可能是 NEM 3.0」
    # 变成「取决于机制坐标」——所以断言从钉死某个 key 改成钉住**类型与可比性**：
    # 写死 key 会让每补一张卡都回来改测试，而「改测试让它过」正是这类守卫最容易坏的地方。
    hits = analogue.analogue_for("2026_datacenter_backlash")
    assert hits, "监管成本型没有检索到任何历史同类"
    assert all(fp.shock_type == "regulatory_cost" for _, fp in hits), hits
    # 距离要小到「值得看」，但不能是 0——监管占比在库内相差数倍
    assert 0.02 < hits[0][0] < 0.35, hits[0][0]
    # 反向也要成立：从历史案例出发能找回这张情景卡所在的机制组
    nem = next(fp for fp in fps if fp.key == "2023_nem3_california_solar")
    assert nem.shock_type == "regulatory_cost"


def test_nem3_case() -> None:
    """加州 NEM 3.0：第一个 regulatory_cost 历史案例。

    这张卡的意义是「让这一类型第一次有历史同构可检索」，所以守卫的重点不是
    「它算得准不准」，而是四件容易被改坏的事：
      1. 它还留在 regulatory_cost 组里（类型被数据推导，任何改动先过这里）
      2. 它进了 PHENOMENON 白名单（否则检索会把它当情景卡排除掉）
      3. 缓冲口径真的是「已批存量」，且与史料里「销售崩、装机没崩」一致
      4. 不承担强制成本的节点真的是 0（电网公司是受益方，不是缴费方）
    """
    from core import analogue
    from core import cards as card_store
    from core.engine import StrategicSandboxModel

    cards, _ = card_store.load_cards()
    card = next(c for c in cards if c.key == "2023_nem3_california_solar")
    assert card.impact_kind == "regulatory_cost"
    assert card.usable and card.ground_truth is not None
    assert card.key in analogue.PHENOMENON, "不在白名单里，检索会把它排除"

    graph = card_store.compile_graph(card, card.profile)
    nodes = {node["id"]: node for node in graph["nodes"]}
    # 电网公司是受益方：显式 0，不能靠「不在豁免名单」的默认行为
    assert nodes["IOU"]["regulatory_burden"] == 0.0
    # 缓冲 = 365 × 已批存量占比。RUN 抢装存量最厚（0.80）、SUNW 最薄（0.45）
    assert nodes["RUN"]["approved_capacity_share"] == 0.80
    case = backtest.card_to_case(card)
    model = StrategicSandboxModel(
        case.graph, card.profile, shock_target=case.epicenter, seed=7, step_days=case.step_days
    )
    model.run(case.steps)
    rows = {row["id"]: row for row in model.damage_report()}
    assert rows["RUN"]["buffer"]["days"] == 292.0, rows["RUN"]["buffer"]
    assert rows["SUNW"]["buffer"]["days"] == 164.2, rows["SUNW"]["buffer"]

    # 机制真的在跑：安装商有监管归因损失，电网公司没有
    assert rows["SUNW"]["regulatory_pct"] > 0
    assert rows["IOU"]["regulatory_pct"] == 0
    # 方向：终局最惨的破产方排第一，受益方不受伤
    ranked = [row["id"] for row in sorted(rows.values(), key=lambda r: -r["damage_pct"])]
    assert ranked.index("CPUC") > 0  # 震中本身也受损（监管信誉），但不参与企业排序
    firms = [node_id for node_id in ranked if node_id in card.ground_truth.ranked]
    assert firms[0] == "SUNW", firms
    assert rows["IOU"]["damage_pct"] == 0 and rows["TSLA"]["damage_pct"] < 15, (rows["IOU"], rows["TSLA"])


def test_saturation_visibility() -> None:
    """通道饱和必须可观测：顶到 min_margin 的节点，其 damage 是封顶值而不是读数。

    为什么值得一条独立测试：2026-11-13 补 NEM 3.0 时差点把「出口补偿 −75%」直接
    当 burden 写进卡片。那样做的后果不是报错，而是**所有节点并列在同一个封顶值上**，
    报告照常给出排序——最典型的静默失效。这条测试钉住两个方向：
      · 用真实跌幅当 burden → 必须出现触顶标记
      · 按暴露折算后的 burden → 必须一个都不触顶
    """
    from core import backtest
    from core import cards as card_store
    from core.engine import StrategicSandboxModel

    cards, _ = card_store.load_cards()
    card = next(c for c in cards if c.key == "2023_nem3_california_solar")
    case = backtest.card_to_case(card)

    def run(burden: float) -> dict[str, dict]:
        graph = {"nodes": [], "edges": case.graph["edges"]}
        for node in case.graph["nodes"]:
            item = dict(node)
            if item["id"] != case.epicenter:
                item["regulatory_burden"] = burden
            graph["nodes"].append(item)
        model = StrategicSandboxModel(
            graph, card.profile, shock_target=case.epicenter, seed=7, step_days=case.step_days
        )
        model.run(case.steps)
        return {row["id"]: row for row in model.damage_report()}

    # ① 卡片实际用的折算值：没有一个节点触顶，排序可用
    folded = run(card.regulatory_cost["burden"])
    assert not any(row["saturated"] for row in folded.values()), [
        node for node, row in folded.items() if row["saturated"]
    ]

    # ② 若把真实跌幅直接当 burden（−75% 参与价值 / 或资产价值 −70~85%）
    raw = run(0.60)
    hit = [node for node, row in raw.items() if row["saturated"]]
    assert len(hit) >= 3, hit
    # 封顶的含义：触顶节点的伤害值彼此相等（都被压到 min_margin），排序失去分辨力
    capped = {round(raw[node]["damage_pct"], 6) for node in hit}
    assert len(capped) == 1, (hit, capped)
    # 而且这个封顶值远高于折算口径下的最高值——「报得更狠」不等于「算得更准」
    assert max(raw[node]["damage_pct"] for node in hit) > max(
        row["damage_pct"] for row in folded.values()
    )

    # ③ 回测汇总里也要能带出来（否则报告读的人看不到）
    score = backtest.evaluate_case(case, "economic", seeds=(7,))
    assert not score.saturated, score.saturated


def test_counterfactual() -> None:
    """反事实检验：改一个字段，模型反应方向必须符合经济学直觉。"""
    from core import counterfactual

    results = counterfactual.run_suite()
    assert len(results) >= 7, len(results)
    failed = [item.key for item in results if not item.passed]
    assert not failed, f"方向错误的检验：{failed}"
    assert "7/7" in counterfactual.summary(results)

    # 方向必须真的来自机制，而不是"不变"：每个扰动都要产生可观测的变化
    for item in results:
        assert abs(item.perturbed - item.baseline) > 1e-6, item.key


def test_sensitivity() -> None:
    """稳定性检验：判断值 ±30% 的扰动下，前三名的翻转率要可度量且有上界。"""
    from core import sensitivity

    results = sensitivity.run_suite()
    # 与 backtest.load_cases() 保持同源（不写死数目，只要求「每个案例都跑到了」）
    assert len(results) == len(backtest.load_cases()) >= 10
    for item in results:
        assert 0.0 <= item.stability <= 1.0
        assert len(item.baseline) == 3
        assert item.fields, item.case
        for entry in item.fields:
            assert entry.trials >= 1 and 0 <= entry.flips <= entry.trials

    # 判断值少、结构清晰的案例应当更稳
    by_case = {item.case: item for item in results}
    macro_2018 = next(item for key, item in by_case.items() if "中美贸易战" in key)
    assert macro_2018.stability >= 0.9, macro_2018.stability
    assert macro_2018.reportable
    assert "稳定性" in sensitivity.summary(results)

    # 这里原本断言「全部案例都可报排序」。那是**库的属性**，会随卡片修订漂移——
    # 2026-11-13 重填 1979 卡的 commodity_import_share 后，它的前三名在 ±30% 扰动下有
    # 一半会换人（美国 26.1 与法国 26.9 只差 0.8pp），稳定性掉到 0.5，这条就红了。
    # 断言库属性等于要求「数据永远好看」，而真正该钉的是**机制**：不可报的案例必须在报告里
    # 被点名，并给出候选集与触发字段。所以改成钉披露。
    weak = [(item.case, item.stability) for item in results if not item.reportable]
    report_md = backtest.format_markdown(backtest.run())
    for case_name, score in weak:
        assert case_name in report_md, case_name
        assert f"稳定性 {score:.0%}" in report_md, (case_name, score)
    # 但只要还有翻转，就必须能给出候选集与触发字段
    flipping = [item for item in results if item.stability < 0.99]
    assert flipping, "应至少有一个会翻转的案例"
    for item in flipping:
        candidates = item.candidates(0.5)
        assert candidates, item.case
        assert set(item.baseline) <= {node for node, _ in candidates}
        assert item.drivers, "有翻转的案例必须能指出是哪个字段触发"


def test_conflict_channel() -> None:
    """分配冲突通道：只在有事件标注且存在指数化缺口时产生额外损失。"""

    def run(indexation: float, sensitivity: float) -> tuple[float, float]:
        data = {
            "nodes": [
                {"id": "S", "label": "产油国", "power": 60, "control": 30, "asset_multiplier": 1.0,
                 "buffer_days": 300, "volatility": 0.3, "strategic_intent_group": 1},
                {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "buffer_days": 200,
                 "volatility": 0.2, "commodity_import_share": 0.015, "indexation": indexation,
                 "conflict_sensitivity": sensitivity, "strategic_intent_group": 2},
            ],
            "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
            "price_shock": {"multiple": 4.0},
        }
        model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=1)
        model.run(2)
        agent = model.agents["A"]
        return agent.conflict_cost, agent.price_damage

    # 有事件标注 + 指数化只覆盖一部分 → 出现对峙成本
    cost, gap_base = run(indexation=0.2, sensitivity=0.9)
    assert 0 < cost <= 0.15, cost
    # 1.5% × (4^0.92 − 1) = 5.37% 账单增量；缺口 5.37%×0.8=4.3%；×0.9×2.0 → 7.7%，触顶 15%
    # （加数量响应前是 4.5%；这个数随 ε 走，所以从常量改成同源算式）
    assert abs(gap_base - 0.015 * (4.0 ** (1 - 0.08) - 1)) < 1e-9, gap_base

    # 完全指数化 → 没有诉求缺口 → 无对峙成本
    assert run(indexation=1.0, sensitivity=0.9)[0] == 0.0
    # 没有事件标注 → 通道关闭（默认行为不变）
    assert run(indexation=0.2, sensitivity=0.0)[0] == 0.0

    # 1979 英国已标注，其余为 0
    card = next(item for item in card_store.load_cards()[0] if item.key == "1979_second_oil_crisis")
    rated = {actor.id: actor.attrs.get("conflict_sensitivity", 0.0) for actor in card.actors}
    assert rated["GBR"] > 0.5 and all(value == 0 for key, value in rated.items() if key != "GBR")


def test_asset_multiplier_has_no_meaning_for_states() -> None:
    """国家没有「净资产」，权益乘数**不得**参与国家尺度的敞口计算。

    判据必须是「改值看结果」，不能是「读代码看见 country_scale」：
    `asset_multiplier` 仍然留在卡上（企业尺度还要用），所以 grep 不出它是死的。

    2026-11-13 之前它一律乘进 `exposure = depth × multiplier`，于是谁填的数大谁受损重：
    2026 霍尔木兹案例里中国靠 `asset_multiplier = 2.6`（全卡最高）从账单第 4 升到第 1，
    而真实宏观杠杆率最高的日本在卡上反而是最低的 2.2。撤掉后印度回到第 1。

    两个方向都要断言：国家尺度**必须不动**，企业尺度**必须动**。
    只断前面那条的话，把字段整个删掉也能过——而企业尺度上是该用它的。
    """
    def damage_by_scale(case_key: str, mult: float) -> dict[str, float]:
        case = next(c for c in backtest.load_cases() if c.key == case_key)
        graph = copy.deepcopy(case.graph)
        for node in graph["nodes"]:
            value = node.get("asset_multiplier")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                node["asset_multiplier"] = float(value) * mult
        sim = StrategicSandboxModel(
            graph, case.profile, shock_target=case.epicenter, seed=7,
            transmission_key="expectation", step_days=case.step_days,
        )
        sim.run(case.steps)
        return {row["id"]: round(row["damage_pct"], 9) for row in sim.damage_report()}

    # 国家尺度（1973 石油危机，macro）：乘数 ×0.5 与 ×1.5 结果必须逐字相同
    country_low = damage_by_scale("1973_oil_crisis", 0.5)
    country_high = damage_by_scale("1973_oil_crisis", 1.5)
    moved = {k: (country_low[k], country_high[k]) for k in country_low if country_low[k] != country_high[k]}
    assert not moved, f"国家尺度上 asset_multiplier 仍在影响结果：{moved}"

    # 企业尺度（2013 光伏，micro）：必须仍然生效，否则等于把字段删了
    firm_low = damage_by_scale("2013_eu_china_solar_undertaking", 0.5)
    firm_high = damage_by_scale("2013_eu_china_solar_undertaking", 1.5)
    assert firm_low != firm_high, (
        "企业尺度上 asset_multiplier 已经没有影响了 —— 权益乘数在企业上是有定义的，"
        "不能连它一起撤掉"
    )


def test_binding_import_respects_reserve_currency() -> None:
    """储备货币发行国不适用「外储耗尽」这条约束。

    实测数据（2026）：美国外储 2520 亿美元、月进口 2830 亿 ⇒ 公式给出 27 天，
    **比它自己的战略储备 45 天还短**。若「两条约束取小」照算，美国会被判成比日本
    （190 天）更脆弱——荒谬的来源不是数据错，是口径不适用：美元付账，汇率会动，
    但不存在「外储见底付不出钱」这一天。

    同参数下把标记去掉，结论必须反过来（金融先到、天数更短）。只断前一半的话，
    一个「永远返回物理值」的实现也能过，而那等于把这个口径写死成 physical。
    """
    base = {
        "stock_days": 45,
        "reserves_usd_bn": 252,
        "monthly_import_usd_bn": 283,
    }
    issuer = derive.compute("binding_import", {**base, "reserve_currency_issuer": 1})
    assert issuer is not None
    assert issuer.value == 45, issuer.value
    assert issuer.inputs["finance_na"] == "reserve_currency", issuer.inputs
    assert "finance_days" not in issuer.inputs, issuer.inputs

    non_issuer = derive.compute("binding_import", {**base, "reserve_currency_issuer": 0})
    assert non_issuer is not None
    assert non_issuer.inputs["binding_constraint"] == "finance", non_issuer.inputs
    assert non_issuer.value < 45, non_issuer.value  # 252 ÷ 283 × 30 ≈ 27 天

    # 没有库存数据时，非储备货币国只能用金融口径（而不是返回 None 让上层回落）
    assert derive.compute("binding_import", {k: v for k, v in base.items() if k != "stock_days"}) is not None


def test_domestic_pass_through_discounts_the_bill_channel() -> None:
    """`domestic_pass_through` 必须真的折减账单通道，且**默认 1.0 不折减**。

    两件事都要钉。只钉「填 0.5 会变小」是不够的：一个把默认值改成 0.7 的实现同样能过，
    而它会**静默压掉全部 12 个史料案例的账单损失**——那些卡一张都没填这个字段。

    这个字段存在的理由是 2026 霍尔木兹的样本外检验：模型原来算的是「世界价格涨了多少」，
    而伤人的是「国内价格涨了多少」。中国发改委明示「对成品油价格实施调控，汽油价格
    远小于国际油价涨幅」，10 月 CPI 只有 0.7%；印度靠财政补贴吸收。
    """
    def price_damage(pass_through: float | None) -> float:
        node = {
            "id": "T", "label": "进口国", "power": 80, "control": 10,
            "asset_multiplier": 1.5, "buffer_days": 60, "volatility": 0.3,
            "commodity_import_share": 0.04, "strategic_intent_group": 2,
        }
        if pass_through is not None:
            node["domestic_pass_through"] = pass_through
        data = {
            "nodes": [node],
            "edges": [],
            "price_shock": {"multiple": 2.0, "caliber": "annual_avg"},
        }
        sim = StrategicSandboxModel(data, MACRO, shock_target="T", seed=1)
        # 只跑价格结算，不跑级联：要测的是这条通道本身，不是叠加后的结果
        sim.transmission.settle_prices(sim)
        return sim.agents["T"].price_damage

    full = price_damage(None)              # 不填 ⇒ 默认 1.0（完全传导）
    explicit_full = price_damage(1.0)      # 显式填 1.0 ⇒ 与不填逐字相同
    half = price_damage(0.5)

    assert full > 0.0, "价格通道没有产生损失，后续断言都没有意义"
    assert abs(full - explicit_full) < 1e-12, (
        f"默认值不是 1.0：不填={full}，显式填 1.0={explicit_full} —— "
        "默认值一旦偏离 1.0，没填这一列的历史案例会被静默改数"
    )
    assert abs(half - full * 0.5) < 1e-12, (
        f"传导率 0.5 没有把损失折半：full={full}，half={half}"
    )


def test_terms_of_trade_is_not_discounted_by_pass_through() -> None:
    """多付的钱不随国内传导率变小：压价换的是承担者，不是损失大小。

    这条守卫钉的是 2026-11-14 的一次口径修正。改之前 ``power`` 读的是
    ``price_damage = share × (bill−1) × pt``，等于说「中国把成品油零售价按住 ⇒
    国民损失降 60%」。**美元按世界价格付出去的分文不少**，压价只是把负担从居民
    转给财政（补贴）与炼厂（限价亏损）。旧口径下中国 1.21% 里有一半来自
    「把自己的价格伤害按住」，而财政那条通道模型压根没有 ⇒ 用缺失的通道换更低的读数。

    现在拆成两个量，各喂一根轴：

        terms_of_trade = share × (bill − 1)              ← 进 power（GDI 轴）
        price_damage   = terms_of_trade × pt             ← 只喂 CPI 轴

    **必须同时断言三件事**，少一件就抓不住方向相反的实现：
    ① `pt` 变了 `terms_of_trade` 逐字不变 ② `power` 也逐字不变（这是真正的靶子）
    ③ `price_damage` 跟着 `pt` 等比变（否则「拆开了」可能只是把 pt 丢掉了）
    """
    def settle(pass_through: float) -> tuple[float, float, float]:
        node = {
            "id": "T", "label": "进口国", "power": 80, "control": 10,
            "asset_multiplier": 1.5, "buffer_days": 60, "volatility": 0.3,
            "commodity_import_share": 0.04, "strategic_intent_group": 2,
            "domestic_pass_through": pass_through,
        }
        data = {
            "nodes": [node],
            "edges": [],
            "price_shock": {"multiple": 2.0, "caliber": "annual_avg"},
        }
        sim = StrategicSandboxModel(data, MACRO, shock_target="T", seed=1)
        sim.transmission.settle_prices(sim)
        agent = sim.agents["T"]
        return agent.terms_of_trade, agent.price_damage, agent.power

    tot_full, price_full, power_full = settle(1.0)
    tot_half, price_half, power_half = settle(0.25)

    assert tot_full > 0.0, "价格通道没有产生贸易条件损失，后续断言都没有意义"
    assert abs(tot_full - tot_half) < 1e-12, (
        f"国内传导率折减了「多付的钱」：pt=1.0 时 {tot_full}，pt=0.25 时 {tot_half} —— "
        "压价只改承担者（财政/炼厂），不改变按世界价格付出去的美元"
    )
    assert abs(power_full - power_half) < 1e-12, (
        f"国内传导率改动了 power：pt=1.0 时 {power_full}，pt=0.25 时 {power_half} —— "
        "power 必须读 terms_of_trade，读 price_damage 就是让缺失的财政通道冒充减损"
    )
    assert abs(price_half - tot_full * 0.25) < 1e-12, (
        f"传导率没有作用在价格轴上：pt=0.25 得到 {price_half}，应为 {tot_full * 0.25} —— "
        "拆开之后 pt 不能变成不生效"
    )


def test_net_exporter() -> None:
    """净出口方跳过物理断供通道：只受价格影响，缓冲标记为 not_applicable。"""
    data = {
        "nodes": [
            {"id": "S", "label": "出口国", "power": 60, "control": 30, "asset_multiplier": 1.2,
             "stock_days": 90, "self_sufficiency": 1.0, "volatility": 0.3,
             "strategic_intent_group": 1},
            {"id": "A", "label": "进口国", "power": 90, "asset_multiplier": 2.0, "stock_days": 90,
             "volatility": 0.3, "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "A", "weight": 10, "type": "trade"}],
    }

    # 未标记净出口方：会被物理断供伤害
    model = StrategicSandboxModel(copy.deepcopy(data), MACRO, shock_target="S", seed=3)
    model.run(4)
    assert model.agents["A"].damage_factor < 1.0

    # 标记后：物理通道直接跳过，只有价格通道（本例无 price_shock，故不受伤）
    marked = copy.deepcopy(data)
    marked["nodes"][1]["net_exporter"] = 1
    model = StrategicSandboxModel(marked, MACRO, shock_target="S", seed=3)
    model.run(4)
    assert model.agents["A"].damage_factor == 1.0
    assert model.agents["A"].buffer_used["kind"] == "not_applicable"
    assert model.agents["A"].buffer_used["basis"] == "net_exporter"

    # 情景卡：出口国已标注，进口国未标注
    scenario = next(c for c in card_store.load_cards(include_draft=True)[0] if c.key == "2026_hormuz_closure")
    flags = {actor.id: actor.attrs.get("net_exporter", 0) for actor in scenario.actors}
    assert flags["SAU"] == 1 and flags["QAT"] == 1
    assert flags["JPN"] == 0 and flags["IND"] == 0


def test_llm_provider() -> None:
    """模型可切换：provider 决定默认模型名与密钥来源，切换不改调用方代码。"""
    import os

    from core import config

    original = {key: os.environ.get(key) for key in ("LLM_PROVIDER", "GRAPH_MODEL", "DASHSCOPE_API_KEY")}
    try:
        os.environ["LLM_PROVIDER"] = "qwen"
        os.environ.pop("GRAPH_MODEL", None)
        assert config.llm_provider() == "qwen"
        assert config.model_name().startswith("qwen")
        assert "dashscope" in config.llm_base_url()

        os.environ["LLM_PROVIDER"] = "gemini"
        assert config.llm_provider() == "gemini"
        assert config.model_name().startswith("gemini")

        # 显式指定的模型名优先于 provider 默认值
        os.environ["GRAPH_MODEL"] = "custom-model"
        assert config.model_name() == "custom-model"

        # 没有显式 provider 时，按「有没有 DashScope key」自动判断
        os.environ.pop("LLM_PROVIDER", None)
        os.environ["DASHSCOPE_API_KEY"] = "sk-test"
        assert config.llm_provider() == "qwen"
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # 适配层对外只暴露一个入口，四个调用点共用
    from core import llm

    assert callable(llm.generate)
    assert llm.provider_label() in ("千问（DashScope）", "Gemini")


def test_manual_kb() -> None:
    """系统手册：独立库、M 前缀、可检索，且与史料库互不污染。"""
    import tempfile
    from pathlib import Path as _Path

    from core import advisor, manual
    from core.kb import Hit

    tmp = _Path(tempfile.mkdtemp(prefix="manual_test_")) / "manual.sqlite3"
    store = manual.kb(tmp)
    if store.stats()["chunks"] == 0:
        manual.refresh(tmp)

    stats = manual.stats(tmp)
    assert stats["documents"] >= 3, stats

    hits = manual.search("稳定性 阈值", limit=2, path=tmp)
    assert hits, "手册检索应命中"
    assert all(hit.ref.startswith("M") for hit in hits), [hit.ref for hit in hits]

    # 史料库仍然是 E 前缀，两套编号不混
    from core.kb import KnowledgeBase

    kb_hits = KnowledgeBase().search("油价", limit=1)
    if kb_hits:
        assert kb_hits[0].ref.startswith("E")

    # 编造的 [M99] 必须被剔除并注明
    fake = Hit(chunk_id=7, doc_id=1, title="手册样例", source="manual", published="", body="x", score=1.0, prefix="M")
    answer = advisor.attach_citations("结论见 [M7]，另有 [M99] 与 [E5]。", [fake], prefix="M")
    assert "[M99]" in answer and "已忽略无法溯源的引用" in answer
    assert "M7" in answer


def test_manual_kb_sync() -> None:
    """手册库必须与目录**当前状态**一致，否则「接了知识库」等于没接。

    四条，每条都对应一次真实踩坑：

    ① **新增要生效**。``manual.kb()`` 曾经写成「只在库为空时扫一遍」，
       于是往 data/manual 加文档后索引永远不更新，界面上的篇数还是旧的。
    ② **改动要替换**。``add_document`` 按内容 sha 去重，只能保证同一份内容不重复入库；
       文档一改 sha 就变，旧版本分块留在库里继续被命中——问一个问题会召回改前改后的两套说法。
    ③ **删除要移除**。否则引用会指向已经不存在的段落，而 ``get()`` 校验不出来。
    ④ **M 号要取得到**。``_REF`` 曾经只认 E 前缀，``get("M3")`` 恒为 None，
       手册引用点了没反应；同时 E 库不能拿 M 号取文（两套编号必须互不认）。
    """
    import tempfile
    from pathlib import Path as _Path

    from core.kb import KnowledgeBase, query_terms

    folder = _Path(tempfile.mkdtemp(prefix="kb_sync_"))
    (folder / "a.md").write_text("# 甲篇\n\n库存天数是一种物理口径，可以撑住不断供。", encoding="utf-8")
    (folder / "b.md").write_text("# 乙篇\n\n前三命中两个算通过，这个阈值是硬性约定。", encoding="utf-8")
    store = KnowledgeBase(_Path(tempfile.mkdtemp(prefix="kb_db_")) / "t.sqlite3", prefix="M")

    out = store.sync_directory(folder)
    assert out["added"] == 2, out
    assert store.search("物理口径"), "入库后应能检索到"

    # ② 改动 → 替换，不是追加
    (folder / "a.md").write_text("# 甲篇\n\n外储覆盖净进口是金融口径，与库存不是一回事。", encoding="utf-8")
    out = store.sync_directory(folder)
    assert out["replaced"] == 1 and out["added"] == 0, out
    assert store.stats()["documents"] == 2, store.stats()
    assert not [h for h in store.search("物理口径 撑住", limit=10) if "撑住不断供" in h.body], \
        "旧版本内容仍在库里（替换没生效）"

    # ③ 删除 → 移除
    (folder / "b.md").unlink()
    out = store.sync_directory(folder)
    assert out["removed"] >= 1, out
    assert store.stats()["documents"] == 1, store.stats()
    assert not [h for h in store.search("阈值 硬性约定", limit=10) if h.title.startswith("乙")], \
        "已删除的文档仍被召回"

    # 无变化时幂等
    out = store.sync_directory(folder)
    assert out["added"] == out["replaced"] == out["removed"] == 0, out

    # ④ M 号取原文；E 库不认 M 号
    hits = store.search("外储 净进口", limit=1)
    assert hits, "应能检索到"
    back = store.get(hits[0].ref)
    assert back is not None and back.body == hits[0].body, f"M 号取不回原文：{hits[0].ref}"
    other = KnowledgeBase(_Path(tempfile.mkdtemp(prefix="kb_e_")) / "e.sqlite3", prefix="E")
    assert other.get(hits[0].ref) is None, "史料库不应接受 M 编号"

    # 疑问虚词不能污染查询：'是什么' 三个字曾占掉 4 个 token 里的 3 个
    terms = query_terms("MIN_SPAN 是什么")
    assert "min_span" in terms, terms
    assert not {"是什", "什么", "是什么"} & set(terms), f"疑问虚词未剔除：{terms}"


def test_ledger_identity() -> None:
    """记账三科必须与总折损**精确**相等，且改归因不改总数。

    为什么必须测等式而不是测「三科有没有值」：账不平的时候，缺的那一笔在报告里
    长得和「没受损」一模一样（`unserved_pct` 显示 0.0）。实测踩过——去随机模型
    `expectation` 不走 `infect`，漏记后 CHN 残差 3.58e-3，而没有任何报错。
    """
    from core import backtest as _backtest
    from core import cards as _cards
    from core import ledger as _ledger
    from core.engine import StrategicSandboxModel

    store, _ = _cards.load_cards("cards", include_draft=True)
    card = next(c for c in store if c.key == "2026_hormuz_closure")
    case = _backtest.card_to_case(card)

    for model_key in ("economic", "expectation", "threshold", "fixed", "sir"):
        model = StrategicSandboxModel(
            case.graph, case.profile, shock_target=case.epicenter,
            seed=7, transmission_key=model_key, step_days=case.step_days,
        )
        model.run(case.steps)
        _ledger.check_model(model)  # 不平就抛

    # 归因只改科目、不改总数：把中国的 demand_response 拉满，总折损必须一字不动

    def run_with(share: float) -> tuple[float, float]:
        model = StrategicSandboxModel(
            case.graph, case.profile, shock_target=case.epicenter,
            seed=7, transmission_key="expectation", step_days=case.step_days,
        )
        if "CHN" in model.agents:
            model.agents["CHN"].demand_response = share
        model.run(case.steps)
        agent = model.agents["CHN"]
        return (1.0 - agent.damage_factor), agent.demand_destruction

    total_zero, destroyed_zero = run_with(0.0)
    total_full, destroyed_full = run_with(1.0)
    assert abs(total_zero - total_full) < 1e-9, "归因改变了总折损，违反契约"
    assert destroyed_zero == 0.0, destroyed_zero
    assert destroyed_full > 0.0, "demand_response 没有生效"
    assert abs(destroyed_full - total_full) < 1e-9, "拉满后应全部记为「不买了」"


def test_verdict_suppresses_flat() -> None:
    """flat 案例**不许产出名次**，只能给等价类。

    这条守卫替代了「写完名次句之前先算极差」的人工自律——人工自律只在有人
    记得的时候生效。判据放在 `core.verdict` 里，`flat` 时 ``ranking`` 为 None。
    """
    from core import verdict as _vd

    flat_rows = [
        {"id": "A", "entity": "A", "damage_pct": 1.20},
        {"id": "B", "entity": "B", "damage_pct": 1.00},
        {"id": "C", "entity": "C", "damage_pct": 0.60},
    ]
    flat = _vd.verdict(flat_rows)
    assert flat["level"] == "flat", flat["level"]
    assert flat["ranking"] is None, "flat 案例仍然产出了名次"

    loud_rows = [
        {"id": "A", "entity": "A", "damage_pct": 12.0},
        {"id": "B", "entity": "B", "damage_pct": 4.0},
        {"id": "C", "entity": "C", "damage_pct": 1.0},
    ]
    loud = _vd.verdict(loud_rows)
    assert loud["level"] == "discriminating", loud["level"]
    assert loud["ranking"] == ["A", "B", "C"], loud["ranking"]

    # 等价类不做链式合并：1.20 / 0.80 / 0.40 相邻都差 0.4，但首尾差 0.8
    chain = [
        {"id": "A", "entity": "A", "damage_pct": 1.20},
        {"id": "B", "entity": "B", "damage_pct": 0.80},
        {"id": "C", "entity": "C", "damage_pct": 0.40},
    ]
    classes = _vd.equivalence_classes(chain, gap=0.5)
    assert len(classes) == 2, [len(group) for group in classes]


def test_transit_share_denominator() -> None:
    """``stock_days`` 的分母必须是「**经该通道**的进口」，不是「全部进口」。

    为什么这条要单独钉：分母错的时候，读数**看起来完全正常**（谁也没报错），
    只是把「对加拿大管道的依赖」当成了「对霍尔木兹的依赖」。它不改判据等级、
    不改等价类，所以任何「结论没变 ⇒ 大概没坏」的检查都抓不到它。

    四件事，缺一条这条守卫就等于没写：
      ① 不填时逐字退化成旧行为（12 个史料案例的读数不许动）；
      ② 填了 0.5 ⇒ 有效覆盖翻倍（机制真的在除）；
      ③ 折减后的上界**不是** 365 天（沿用旧上限会把低依赖国压成假并列）；
      ④ 端到端：同一张图里，低依赖国的物理缓冲必须真的更长 —— 这是
         「它承重」而不是「它存在」的判据。
    """
    from core import derive

    # ① 不填 = 全部进口走这条道 = 旧行为
    base = derive.compute("physical", {"stock_days": 45})
    assert base and base.value == 45.0, base
    assert base.inputs["transit_share_assumed"] is True, base.inputs
    assert "直接观测" in base.formula

    # ② 除以占比
    half = derive.compute("physical", {"stock_days": 45, "transit_import_share": 0.5})
    assert half and half.value == 90.0, half
    assert half.inputs["transit_share_assumed"] is False
    assert "÷" in half.formula

    # 下限钳制：填 0 不许让除法发散
    zero = derive.compute("physical", {"stock_days": 45, "transit_import_share": 0})
    assert zero and zero.value == derive.MAX_EFFECTIVE_DAYS, zero

    # ③ 上界必须高于库存上限，否则 0.02 与 0.04 会撞成并列
    low_a = derive.compute("physical", {"stock_days": 130, "transit_import_share": 0.02})
    low_b = derive.compute("physical", {"stock_days": 125, "transit_import_share": 0.04})
    assert low_a.value > derive.MAX_DAYS, low_a.value
    assert low_a.value != low_b.value, (low_a.value, low_b.value)

    # ④ 端到端：同一张图，只有 transit share 不同，低依赖国的缓冲必须更长
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "asset_multiplier": 1.5, "buffer_days": 30,
             "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "NEAR", "label": "高依赖", "power": 50, "asset_multiplier": 2.0, "buffer_days": 30,
             "stock_days": 30, "transit_import_share": 1.0, "volatility": 0.3,
             "strategic_intent_group": 2},
            {"id": "FAR", "label": "低依赖", "power": 50, "asset_multiplier": 2.0, "buffer_days": 30,
             "stock_days": 30, "transit_import_share": 0.05, "volatility": 0.3,
             "strategic_intent_group": 2},
        ],
        "edges": [
            {"source": "S", "target": "NEAR", "weight": 10, "type": "sanction", "buffer": "physical"},
            {"source": "S", "target": "FAR", "weight": 10, "type": "sanction", "buffer": "physical"},
        ],
    }
    model = StrategicSandboxModel(data, MACRO, shock_target="S", seed=3)
    model.run(3)
    near, far = model.agents["NEAR"], model.agents["FAR"]
    assert near.damage_factor < far.damage_factor, (near.damage_factor, far.damage_factor)


def test_physical_channel_has_no_stock_depletion() -> None:
    """**债务守卫**：物理通道缺两件东西，而且它们**互相掩盖**。

    ① `EconomicCascade.step_node` 第一行是 `if agent.status != STABLE: return`，
       节点一旦被感染就再也不进来 ⇒ **一生只被折损一次**，断供时长对它没有意义。
       最小图（库存 200 天、满额切断）：6 步 / 12 步 / 24 步**全是 5.16%**。
    ② `hit` 是压力指数（每步 ≈0.005 年流量）而不是「缺口天数」，
       `impact = hit/(hit+buffer)` 是光滑比值，**没有「库存用完了」这个台阶**。

    两条必须一起修，因为**单独修①会让模型变差**（实测）：
    把①放开、②不动，12 个史料案例平均 overlap@3 从 **0.773 掉到 0.699**，
    5 个案例退步（2021 芯片荒 0.89→0.44、2018 关税战 0.89→0.67），
    2 个判词降级（2011 东北、2021 芯片荒「方向命中」→「部分命中」）。
    原因很直白：没有耗尽机制时，每步都按同一个库存重新折一次 = 重复记账。

    ⇒ 修的顺序是**先给耗尽（累计库存），再放开累积**，反过来必错。
       见 `run_hit_caliber.py` 与 `_probe_freeze.py`。

    ★★ 修好任一条时本守卫都应当变红。那时要做的是把它改成断言
    「折损与 `max(0, 缺口−库存)/缺口` 同序」，而不是放宽数字。
    """
    data = {
        "nodes": [
            {"id": "S", "label": "源", "power": 95, "control": 15, "asset_multiplier": 1.5,
             "buffer_days": 30, "volatility": 0.2, "strategic_intent_group": 1},
            # 库存 200 天 = 日本/韩国/德国的量级；占比 1.0 ⇒ 有效覆盖仍 200 天
            {"id": "T", "label": "靶", "power": 50, "asset_multiplier": 2.0, "buffer_days": 30,
             "stock_days": 200, "transit_import_share": 1.0, "volatility": 0.4,
             "strategic_intent_group": 2},
        ],
        "edges": [{"source": "S", "target": "T", "weight": 3, "type": "sanction", "buffer": "physical"}],
    }

    def loss_after(steps: int, key: str = "economic") -> float:
        model = StrategicSandboxModel(
            copy.deepcopy(data), MACRO, shock_target="S", seed=7, transmission_key=key
        )
        model.run(steps)
        return round((1.0 - model.agents["T"].damage_factor) * 100, 6)

    # ① 冻结：economic 里 6/12/24 步一模一样（拨动时长，它不动）
    six, twelve, twenty_four = loss_after(6), loss_after(12), loss_after(24)
    assert six == twelve == twenty_four, (
        f"economic 已不再冻结（6 步 {six}% / 24 步 {twenty_four}%）：机制被改过了，"
        "请按 docstring 把它改成与「缺口 vs 库存」同序的断言"
    )
    assert six > 0.5, f"折损只有 {six:.2f}%，量级变了——请同步本守卫"

    # ② 同一条边，expectation 会累积 ⇒ 两个模型的「差异」不止掷骰与更新顺序
    exp_six, exp_twenty_four = loss_after(6, "expectation"), loss_after(24, "expectation")
    assert exp_twenty_four > exp_six, (exp_six, exp_twenty_four)

    # ③ 真实短缺：6 个月 0 天、24 个月 520 天（占断供期 72%），模型全程个位数
    assert max(0.0, 6 * 30 - 200) == 0.0
    assert max(0.0, 24 * 30 - 200) == 520.0
    assert twenty_four < 30.0, f"24 步已给到 {twenty_four:.1f}%——开始看见悬崖了，请同步本守卫"


def test_channel_counterexamples() -> None:
    """每条「已实现但库内从没触发」的口径，必须有一个**承重**的反例。

    这是「存在 ≠ 通电」的机器判据：装了消防喷淋而从不点火，你不知道它通不通水。
    实测两次栽在这上面（外储维度全取物理、`cash_runway` 一次没进过计算），
    而两次在报告里都长得像「这条通道很稳健」。
    """
    from core import channels as _ch

    for key in ("cash_runway", "import_cover"):
        result = _ch.probe(key)
        assert result["counts"], f"{key} 反例没有触发：{result['counts']}"
        assert result["load_bearing"], f"{key} 反例不承重：{result['baseline']} == {result['worse']}"


def test_manual_chunks_and_recall() -> None:
    """手册库的两条质量线：块要有**单一主题**，召回要落在**正确的小节**上。

    为什么这两条必须分开测（2026-11-14 实测）：
        只统计「top-3 里有没有出现期望篇目」时，覆盖率能到 100%，但抽查看实际内容，
        问「缓冲有几种口径」召回的是「没有哪个模型最优」——命中了同一篇，答的是另一件事。
        篇目级指标太粗，掩盖了块内混主题与排序被标题污染两件事。

    ① **块内只许有一个小节标题**。分块若按字数灌满 700，一个块会同时装下
       「模型怎么排」的后半段和「缓冲七种口径」的前半段，命中后读者看到的是开头那半截。
    ② **top-1 必须真的讲这件事**。这条用关键词钉住几个代表性问法；文档改写让它变红是
       预期的——它提醒你回头检查召回，而不是让你放宽断言。
    """
    import tempfile
    from pathlib import Path as _Path

    from core import manual
    from core.kb import split_text

    tmp = _Path(tempfile.mkdtemp(prefix="manual_chunk_")) / "m.sqlite3"

    # ① 小节边界即块边界
    sample = (
        "# 篇名\n\n## 第一节\n\n" + "甲" * 300 + "\n\n## 第二节\n\n" + "乙" * 300
        + "\n\n## 第三节\n\n" + "丙" * 300
    )
    chunks = split_text(sample)
    for index, chunk in enumerate(chunks):
        assert chunk.count("## ") <= 1, f"第 {index} 块混了多个小节：{chunk[:40]}"
    assert len(chunks) >= 3, f"三个小节应切成至少三块，实际 {len(chunks)}"

    # ② 召回落在讲这件事的小节上
    cases = [
        ("缓冲有几种口径", "七种口径"),
        ("超极差是什么意思", "超极差"),
        ("替代边为什么不传损害", "替代边"),
    ]
    for question, keyword in cases:
        hits = manual.search(question, limit=3, path=tmp)
        assert hits, f"「{question}」应有命中"
        assert keyword in hits[0].body, (
            f"「{question}」top-1 未命中「{keyword}」，实际段落：{hits[0].body[:60]}"
        )


def test_geomap_selfcontained_and_complete() -> None:
    """沙盘地图四条底线：帧数、自包含、缺口披露、国家必有坐标。

    为什么这四条值得钉住：

    ① 帧数恒为 ``steps + 1``。帧 0 是「冲击前」，没有它读者分不清「本来就红」
       和「被打红的」。少一帧不会报错，只会让结论读反。
    ② 产物**不许出现任何外部地址**。这是「不接 Esri / OSM / 腾讯瓦片」的
       可执行版本——接底图最省事的路径就是贴一个 ``https://`` 瓦片 URL，
       而那一条 URL 同时踩合规与离线两个坑。断言比文档管用。
    ③ 未定位的节点必须**出现在产物里**，不能静默丢弃。丢一个点，读者看到的是
       「这个国家没受影响」，而事实是「我们不知道它在哪」。
    ④ 国家节点必须有首都坐标。公司/抽象节点允许缺，但国家缺就是数据缺口。
    """
    from core import geo_points, geomap

    # ① 合成场景：3 步 → 4 帧；帧 0 全零。
    # 坐标表用 ISO3（USA/CHN…），而 ``SAMPLE`` 用 ISO2——这不是笔误，是两个约定：
    # 引擎不关心 id 长什么样，地图才关心。所以这里单建一份，顺便钉住
    # 「id 与坐标表对不上时必须进 unmapped，不能静默落 (0,0)」。
    data = {
        "label": "地图冒烟",
        "nodes": [
            {"id": "USA", "label": "美国", "power": 95, "asset_multiplier": 2.0, "buffer_days": 90, "volatility": 0.2, "strategic_intent_group": 1},
            {"id": "CHN", "label": "中国", "power": 88, "asset_multiplier": 2.5, "buffer_days": 85, "volatility": 0.2, "strategic_intent_group": 2},
            {"id": "NOWHERE", "label": "无坐标节点", "power": 40, "asset_multiplier": 1.5, "buffer_days": 30, "volatility": 0.2, "strategic_intent_group": 1},
        ],
        "edges": [{"source": "USA", "target": "CHN", "weight": 9, "type": "sanction"}],
    }
    scene = geomap.build_scene(data, GEOPOLITICS, shock="USA", steps=3, seed=7)
    assert len(scene.frames) == 4, f"帧数应为 steps+1，实际 {len(scene.frames)}"
    assert scene.frames[0].step == 0
    assert all(node.damage == 0.0 for node in scene.frames[0].nodes), "帧 0 不该有损害"
    assert scene.unmapped == ["NOWHERE"], scene.unmapped
    # 未定位的点绝不落在 (0, 0)——几内亚湾是一个真实位置，等于凭空造坐标
    assert all(not (abs(node.lat) < 1e-9 and abs(node.lon) < 1e-9) for frame in scene.frames for node in frame.nodes)

    page = geomap.render_html(scene)
    lowered = page.lower()
    # ② 自包含
    for token in ("http://", "https://", "//cdn", "arcgis", "openstreetmap", "map.qq.com"):
        assert token not in lowered, f"地图产物引用了外部资源：{token}"
    # ③ 缺口披露
    assert "NOWHERE" in page, "未定位节点没有出现在产物里"
    assert "未上图" in page, "未定位节点没有说明"

    # ④ 真实卡片：国家必有坐标；其余未定位的必须披露
    cards, _ = card_store.load_cards()
    assert cards, "卡片目录为空，无从校验"
    for key, real in geomap.scenes_from_cards(cards):
        rendered = geomap.render_html(real)
        for missing in real.unmapped:
            assert not geo_points.looks_like_country(missing), (
                f"{key}：国家节点 {missing} 没有首都坐标"
            )
            assert missing in rendered, f"{key}：未定位节点 {missing} 没有披露"


def test_scene_fingerprint_matches_card_fingerprint() -> None:
    """同一张卡，走「卡片指纹」和「运行时沙盘」必须得到同一组五维。

    这是本次改动里**最重要的一条**：两条路径算法同源，但输入不同——
    一个数 ``card.relations``，一个数 ``data["edges"]``。只要 ``compile_graph``
    少搬一个字段（曾经就没搬 ``semantics``），两边就会在不报错的情况下
    用两套口径算同一个名字，而面板上并排显示时会显得完全正常。

    实测这条断言一次也没漂，但它漂的那天才真正需要它。
    """
    from core import ai_analogue, analogue

    cards, _ = card_store.load_cards()
    pool = analogue.fingerprints(include_scenario=True)
    by_key = {fp.key: fp for fp in pool}
    for card in cards:
        fp = by_key[card.key]
        data = card_store.as_sandbox_data(card, card.profile)
        scene = ai_analogue.scene_profile(
            data,
            card.profile,
            shock=card.epicenter,
            steps=card.steps,
            seed=7,
            step_days=card.step_days,
        )
        for name in ai_analogue.FEATURES:
            delta = abs(scene.values[name] - fp.values[name])
            assert delta < 1e-3, f"{card.key} 的 {name} 两条路径相差 {delta:.4f}"
        assert scene.shock_type == card.impact_kind, card.key
        assert scene.shock_source == "card", card.key
        assert not scene.missing, f"{card.key} 不该有缺维：{scene.missing}"


def test_ai_analogue_declares_shock_source() -> None:
    """类型来源必须能区分「卡片声明」与「推断」。

    自由沙盘（LLM 现造 / GDELT 抓的图）没有卡片，类型只能从通道占比推。
    推断可能是错的，而候选是按类型过滤的——**错一个类型，整张候选表就跑偏**。
    所以来源必须是一个字段，不是一句注释：界面据此决定要不要警告。
    """
    from core import ai_analogue, analogue

    cards, _ = card_store.load_cards()
    card = next(item for item in cards if item.key == "2023_red_sea_shipping")
    data = card_store.as_sandbox_data(card, card.profile)
    kwargs = dict(shock=card.epicenter, steps=card.steps, seed=7, step_days=card.step_days)

    declared = ai_analogue.scene_profile(data, card.profile, **kwargs)
    assert declared.shock_source == "card"
    assert declared.shock_type == card.impact_kind

    stripped = copy.deepcopy(data)
    stripped["provenance"].pop("impact_kind", None)
    inferred = ai_analogue.scene_profile(stripped, card.profile, **kwargs)
    assert inferred.shock_source == "inferred", "没有卡片声明时必须标成推断"
    # 推断结论可以和卡片一致——但一致不等于同源，来源字段是分开的
    assert inferred.shock_type in {"price", "physical", "access", "regulatory_cost", "mixed"}
    for source in ("card", "inferred"):
        assert source in ai_analogue.SHOCK_SOURCE_TEXT

    # 留一：卡片不能当自己的同构候选。不排除的话，距离恒为 0，
    # 每次检索的第一名都是「它自己」——一个看起来完美、实际毫无信息的结果。
    pool = analogue.fingerprints(include_scenario=True)
    spans = analogue.feature_ranges([fp for fp in pool if fp.key in analogue.PHENOMENON])
    found = ai_analogue.candidates(declared, pool, spans, k=5)
    assert found, "红海在同类型里应当有候选"
    assert all(item.key != card.key for item in found), "自己是自己的同构"


def test_ai_analogue_skips_missing_dims() -> None:
    """缺维不能按 0 参与比对。

    补偿供给要 ``edge["semantics"]``，而 GDELT / LLM 生成的图没有这个字段。
    若把「没标」当成空串再按 relief 计，任何沙盘都会凭空多出一条「无承接」
    的同构项，距离被系统性压低——**看起来更像历史，实际上只是缺数据**。
    """
    from core import ai_analogue, analogue

    cards, _ = card_store.load_cards()
    card = next(item for item in cards if item.key == "2023_red_sea_shipping")
    data = card_store.as_sandbox_data(card, card.profile)
    pool = analogue.fingerprints(include_scenario=True)
    spans = analogue.feature_ranges([fp for fp in pool if fp.key in analogue.PHENOMENON])
    kwargs = dict(shock=card.epicenter, steps=card.steps, seed=7, step_days=card.step_days)

    full = ai_analogue.scene_profile(data, card.profile, **kwargs)
    assert "substitute_rate" not in full.missing

    stripped = copy.deepcopy(data)
    for edge in stripped["edges"]:
        edge.pop("semantics", None)
    gap = ai_analogue.scene_profile(stripped, card.profile, **kwargs)
    assert "substitute_rate" in gap.missing, "缺 semantics 必须标成缺维"

    # 缺维不能出现在「差异项」里：否则等于拿一个没观测的值去比
    other = next(fp for fp in pool if fp.key == "2021_chip_shortage")
    same_items, diff_items = ai_analogue._compare(gap, other, spans)
    assert not any("补偿供给" in text for text in diff_items), diff_items
    assert not any("承接" in text for text in same_items), same_items


def test_ai_verdict_guards() -> None:
    """模型输出的四道闸：白名单、必填、库内重复、越界数字。

    四条都**不静默**：丢弃与越界都要进返回值，界面再显示出来。
    静默过滤会让结果看起来干净，而干净的原因只是没人看见被删了什么。
    """
    from core import ai_analogue, analogue

    library = [
        analogue.Fingerprint(
            key="2011_thai_flood",
            label="2011 泰国水灾",
            shock_type="physical",
            values={name: 0.0 for name in ai_analogue.FEATURES},
        )
    ]
    payload = {
        "mechanism": "价格通道为主，成本上升约 12%",
        "matches": [
            {"case_key": "2019_japan_korea_materials", "why": "都断供", "limits": "对方有替代源"},
            {"case_key": "编造出来的案例", "why": "x", "limits": "y"},
            {"case_key": "2011_tohoku_earthquake", "why": "只有 why", "limits": ""},
        ],
        "outside_library": [
            {"event": "2011 泰国洪灾汽车供应链中断", "period": "2011", "why": "x", "missing_fields": ["a"]},
            {"event": "1956 苏伊士运河危机", "period": "1956", "why": "运河断航", "missing_fields": ["航程天数"]},
        ],
        "decoys": [
            {"case_key": "1979_second_oil_crisis", "looks_like": "都像能源危机", "why_not": "机制不同"}
        ],
    }
    verdict = ai_analogue.parse_verdict(
        json.dumps(payload, ensure_ascii=False),
        ["2019_japan_korea_materials"],
        library=library,
    )
    assert [m["case_key"] for m in verdict["matches"]] == ["2019_japan_korea_materials"]
    assert any("编造出来的案例" in item for item in verdict["dropped"]), verdict["dropped"]
    assert any("2011_tohoku_earthquake" in item for item in verdict["dropped"]), "缺 limits 必须丢弃"
    assert verdict["duplicates"], "库内案例被当成库外推荐时必须点出来"
    assert [item["event"] for item in verdict["outside_library"]] == ["1956 苏伊士运河危机"]
    assert verdict["numeric_claims"], "模型写了百分比必须被记下来"
    assert len(verdict["decoys"]) == 1

    # 刻意**不做**一致率验收：AI 被要求不重排，Top-1 恒等于代码的第一名，
    # 一致率恒为 1.0。一个常数指标只会让人误以为验收过了。理由写在
    # ai_analogue.py 第四节末尾，可以证伪的是上面四道闸。


def test_price_shock_share_caliber_declared() -> None:
    """`commodity_import_share` 必须声明分子口径（哪一种进口账单）。

    这个字段一直当「进口账单占 GDP」用，却没说账单里装的是什么。2026-11-13
    逐国核对 2022 卡才发现五个数不属于同一口径（意大利反推 273 亿，而它 2021
    年天然气进口约 220 亿、全能源净进口 430 亿），于是**越界不可判读**：
    史料超出上限，究竟是占比填低，还是史料锚的口径更宽？两种处置方向相反。

    三条断言：① 所有价格卡都声明了口径；② 删掉之后是 error 而不是 warning；
    ③ 口径未统一时，报告不许给出"二选一"的猜测，必须说不可判读。
    """
    from core import backtest

    cards, _ = card_store.load_cards(include_draft=True)
    priced = [card for card in cards if card.price_shock]
    assert priced, "没有任何价格冲击卡，本测试空转"

    for card in priced:
        caliber = str(card.price_shock.get("share_caliber") or "")
        assert caliber in card_store.SHARE_CALIBERS, f"{card.key} 的 share_caliber={caliber!r}"

    target = next(card for card in priced if card.key == "2022_europe_energy")
    payload = target.to_payload()
    payload["price_shock"].pop("share_caliber")
    errors, _ = card_store.validate(payload, strict=False)
    assert any("share_caliber" in item for item in errors), f"缺字段必须报错，实际 {errors}"

    report = backtest.format_markdown(backtest.run(backtest.load_cases()))
    assert "不可判读" in report, "口径未统一的越界必须写成不可判读"

    # 只用全文搜索不够：`SHARE_CALIBERS` 的中文说明本身就带「不可判读」四个字，
    # 报告里那句表格前的口径提示也会把它印出来。所以要直接钉纯函数。
    open_note = backtest.ceiling_note(
        [("意大利", 3.0, 2.6)], "unstated_estimate", "未声明口径的估计值"
    )
    assert "不可判读" in open_note and "先补口径" in open_note
    assert "要么史料不是同一口径" not in open_note, "口径未统一时不许给二选一，那是在逼读者猜"

    closed_note = backtest.ceiling_note(
        [("美国", 4.4, 3.9)], "oil_import_bill", "石油及成品油进口账单"
    )
    assert "要么史料不是同一口径" in closed_note
    assert "不可判读" not in closed_note


def test_aggregation_is_order_independent() -> None:
    """一个节点同时被多条边撞时，必须**合并成一次**折损，且与边的书写顺序无关。

    旧实现继承基类的「逐条掷骰、命中即停、return」，于是**谁先被遍历到**就由谁
    决定折损，而遍历顺序来自 networkx 的边插入序 = YAML 里 ``edges:`` 的次序。
    实测两条不等权边（9 与 2）仅交换书写顺序：44.4% vs 37.7%，差 6.7pp。
    书写顺序没有物理意义，所以这是缺陷而不是机制。

    这里钉住三件事，缺一条守卫就会变成「改了但没真改」：
      ① 三种书写顺序给出**完全相同**的折损（同一 seed，不需要统计）；
      ② 确实命中了（否则 ①③ 都在比 0，守卫是假绿）；
      ③ 三条边同时命中时只折**一次**，量级 ≈ severity_scale，而不是 1−0.5³。
    """
    VICTIM = {
        "label": "受害者",
        "power": 100.0,
        "control": 100.0,
        "asset_multiplier": 2.0,
        "volatility": 1.0,
        "stock_days": 1,
        "buffer_days": 1,
        "self_sufficiency": 0.0,
        "strategic_intent_group": 2,
    }
    SOURCE = dict(VICTIM, label="来源", stock_days=3650, buffer_days=3650, strategic_intent_group=1)

    def build(order: tuple[str, ...], weights: dict[str, float]) -> dict:
        nodes = [{"id": "V", **VICTIM}] + [{"id": aid, **SOURCE} for aid in order]
        edges = [
            {"source": aid, "target": "V", "weight": weights[aid], "type": "supply_chain"}
            for aid in order
        ]
        return {"nodes": nodes, "edges": edges}

    def damage(order: tuple[str, ...], weights: dict[str, float], seed: int = 7) -> float:
        model = StrategicSandboxModel(build(order, weights), MACRO, seed=seed)
        for aid in order:
            model.agents[aid].status = tx.CRISIS
        victim = model.agents["V"]
        model.transmission.step_node(model, victim)
        return 1.0 - victim.damage_factor

    weights = {"A0": 9.0, "A1": 5.0, "A2": 2.0}
    orders = [
        ("A0", "A1", "A2"),
        ("A2", "A0", "A1"),
        ("A1", "A2", "A0"),
    ]
    values = [damage(order, weights) for order in orders]

    assert values[0] > 0.01, f"没有命中，后面的断言都在比 0：{values}"
    for order, value in zip(orders[1:], values[1:]):
        assert abs(value - values[0]) < 1e-12, f"书写顺序 {order} 改变了结果：{values}"

    # 三条边各自 impact ≈ 1 ⇒ 合并后只折一次，量级应在 severity_scale（0.5）附近。
    # 若退化成「各边相乘」，这里会是 1 − 0.5³ = 0.875；若是「取第一条」，
    # 两次不同顺序的结果不会相等（上一条已否决）。
    assert 0.45 <= values[0] <= 0.55, f"多通道没有合并成一次：{values[0]:.4f}"

    # 这里**故意不写**「少一条边就一定更轻」：折损是各通道 loss 的概率加权平均，
    # 而 weight=2 那条的 loss 比另外两条略小（impact 更小），把它加进来会把平均值
    # 往下拉千分之四。那是算术事实，不是缺陷——「多一条通道 ⇒ 整体损失率更低」
    # 在加权平均下本来就允许发生，因为每条边覆盖的是不同份额的货。
    # 真正该单调的是「期望损失 = 命中概率 × 折损」，而单次抽样看不出来，
    # 那需要多种子统计；把它写成断言会变成一条方差很大的假守卫。


def test_cost_share_is_a_cost_rate_not_a_margin() -> None:
    """`fixed_cost_share` 必须是**成本率**。填成 EBITDA margin 会把同样的冲击放大一倍。

    2026-11-13 实测：两张数据中心卡的这一列全部填成了 Adj.EBITDA margin
    （Digital Realty 0.55 vs 真实 margin 54.6%、CoreWeave 0.60 vs 60.3%，
    精度到 0.4pp 以内 ⇒ 不可能是巧合）。错的方向是「高毛利被判成高成本刚性」，
    于是轻资产的算力租赁商排在重资产云厂商前面 —— **被污染的是排序本身**。

    这条守卫钉的是口径，不是数字：`settle_costs` 的 docstring 举例
    「固定成本占 60%，收入掉到 70% → 利润率从 40% 掉到 10%」是唯一的口径定义，
    把它变成数值之后，任何人想把这一列改回「填 margin」都会在这里断掉。
    """
    def net(revenue: float, share: float) -> float:
        margin = 1.0 - share
        return (revenue - share) / margin

    # 无冲击时恒等（这是 settle_costs 的归一化前提）
    assert abs(net(1.0, 0.40) - 1.0) < 1e-12
    assert abs(net(1.0, 0.60) - 1.0) < 1e-12

    # 一家 EBITDA margin 60%（成本率 40%）的公司，收入掉 30% ⇒ 利润 1.0 → 0.5，掉 50%
    assert abs(net(0.70, 0.40) - 0.50) < 1e-12

    # 若误把 margin 0.60 当成本率填进去 ⇒ 掉到 0.25，损害被放大一倍
    assert abs(net(0.70, 0.60) - 0.25) < 1e-12
    assert net(0.70, 0.40) > net(0.70, 0.60)


def test_datacenter_cost_share_matches_reported_margin() -> None:
    """两张数据中心卡的 `fixed_cost_share` 必须：① 逐家等于 indicators 里反算的值；
    ② 同名节点在两张卡上取同一个值（它们是成对读的，口径不一致就没有对照意义）。

    变异 52 把 CoreWeave 改回 0.60 来验这条守卫会响。
    """
    loaded, _ = card_store.load_cards(include_draft=True)
    by_key = {c.key: c for c in loaded}
    mor = by_key["2026_datacenter_moratorium"]
    cst = by_key["2026_datacenter_backlash"]

    # indicators 里「现金成本率」那一组：实体 → 值
    reported: dict[str, float] = {}
    for item in mor.indicators:
        if "现金成本率" in str(item.name):
            reported[str(item.entity)] = float(item.value)
    assert len(reported) == 5, f"应核了 5 家，实际 {len(reported)}：{reported}"

    for card in (mor, cst):
        for actor in card.actors:
            if actor.id in reported:
                got = actor.attrs.get("fixed_cost_share")
                assert got is not None, f"{card.key}/{actor.id} 缺 fixed_cost_share"
                assert abs(float(got) - reported[actor.id]) < 0.005, (
                    f"{card.key}/{actor.id}: 节点写 {got}，财报反算是 {reported[actor.id]}"
                )

    # 成对读：同名节点两卡必须一致
    def shares(card) -> dict[str, float]:
        return {a.id: float(a.attrs["fixed_cost_share"])
                for a in card.actors if a.attrs.get("fixed_cost_share") is not None}

    a, b = shares(mor), shares(cst)
    for node in set(a) & set(b):
        assert abs(a[node] - b[node]) < 1e-9, (
            f"{node} 两张卡不一致：moratorium={a[node]} backlash={b[node]}"
        )


def test_cost_caliber_guards_the_direction_of_the_field() -> None:
    """`cost_caliber` 的三档处置：缺失放行 / margin 一律拒绝 / 偏窄偏宽只警告。

    为什么需要这条：口径枚举本身**不改变任何一个数字**，所以没有任何数值测试能
    发现它被绕过。两张数据中心卡把 Adj.EBITDA margin 填进 `fixed_cost_share`
    整整五个月，期间冒烟全绿、回测照跑——因为整条链路上没有一处检查
    「这个数是不是成本率」。数值测试只能钉住**已经填对的那几张卡**，
    机制测试才能钉住**下一张卡**。

    刻度本身也有信息：
      - 缺失 ⇒ 放行。存量 18 张卡全是判断值，逐个补齐前不该一片红；
        但一旦卡片把该字段列进 `calibration.sourced`（声称有出处），
        缺失就升级成 error（另见 `validate` 里的 sourced 联动检查）。
      - `ebitda_margin` ⇒ 拒绝。它不是一种口径，是「变量搞反」的书面记录。
      - `cogs_only` / `full_cost_incl_depreciation` ⇒ 合法但警告。
        偏窄/偏宽是可读的偏移，不是错误；但它们会系统性地把幅度压低
        （2019 集采：1−毛利率 0.20–0.34 vs 1−EBITDA率 0.62–0.80，差 40pp）
        或把重资产主体顶到 0.95 被 `settle_costs` 跳过。
    """
    from core import cards

    def build(caliber: str | None) -> dict:
        actor = {"id": "A", "label": "A", "role": "受害方", "fixed_cost_share": 0.45}
        if caliber is not None:
            actor["cost_caliber"] = caliber
        return {
            "key": "x",
            "label": "x",
            "profile": "macro",
            "epicenter": "B",
            "actors": [
                actor,
                {"id": "B", "label": "B", "role": "震中"},
            ],
            "relations": [{"source": "B", "target": "A"}],
        }

    def cal_errors(payload: dict) -> tuple[list[str], list[str]]:
        errors, warns = cards.validate(payload, strict=False)
        return [item for item in errors if "cost_caliber" in item or "EBITDA margin" in item], warns

    # ① 缺失不报警（存量形态）
    errors, _ = cal_errors(build(None))
    assert not errors, errors

    # ② 合法口径不报警
    for legit in ("cash_operating", "judgment"):
        errors, _ = cal_errors(build(legit))
        assert not errors, (legit, errors)

    # ③ 填反必须被拒 —— 这是本轮的核心错误，不能只靠人记得
    errors, _ = cal_errors(build("ebitda_margin"))
    assert len(errors) == 1 and "1 − 它" in errors[0], errors

    # ④ 拼错/自造口径必须报错，否则一个新词就能绕过整条校验
    errors, _ = cal_errors(build("cash_operation"))
    assert len(errors) == 1 and "只能是" in errors[0], errors

    # ⑤ 偏窄/偏宽是合法值，但必须带方向警告
    for biased in ("cogs_only", "full_cost_incl_depreciation"):
        errors, warns = cal_errors(build(biased))
        assert not errors, (biased, errors)
        assert any("cost_caliber" in item for item in warns), (biased, warns)

    # ⑥ 声称有出处却不写口径 ⇒ 升级为 error（过度声称）
    payload = build(None)
    payload["calibration"] = {"sourced": ["fixed_cost_share"]}
    errors, _ = cal_errors(payload)
    assert len(errors) == 1 and "cost_caliber" in errors[0], errors

    # ⑦ 提示词本身。`profiles` 里那句描述是**唯一**教人怎么填这个字段的地方，
    #    而它原来是「固定成本占比（0-1）。重资产……给 0.5 以上」——
    #    「占比」可读成「固定成本 ÷ 总成本」（差一倍），「0.5 以上」对重资产行业
    #    实际是 0.7–0.95。2019 集采七家全填 0.40–0.45 就是这个措辞的产物。
    #    退回旧措辞 = 下一张卡重新填错，所以这里钉语义锚点而不是整句。
    from core import profiles

    for profile_key in ("geo", "macro", "micro"):
        field = next(
            item
            for item in profiles.get(profile_key).node_fields
            if item.name == "fixed_cost_share"
        )
        assert "÷ 收入" in field.description, (profile_key, field.description)
        assert "EBITDA margin" in field.description, (profile_key, field.description)
        # 歧义措辞不能回来：它同时能被读成「÷ 总成本」
        assert "固定成本占比" not in field.description, (profile_key, field.description)


def test_scenario_table_does_not_use_three_seeds() -> None:
    """情景卡的排序不能退回 3 个种子 —— 双峰卡会被单个高支种子拉到错误名次。

    背景（2026-11-14）：霍尔木兹卡在默认模型（逐边掷骰的 `economic`）下对「中国」是双峰的：
    30 个种子里 **22 个给 0.7%、8 个给 2.5%**，中间值不存在。情景表原来只抽 3 个种子
    （`DEFAULT_SEEDS = 7,42,2024`）取均值，其中 2024 恰好落在 2.5 那支 ⇒ 均值 1.3 把中国排到第 1；
    而逐种子投票是 18/30「韩国 > 印度 > 中国」，去随机模型给的也是韩 > 印 > 中。
    **同一张卡、同一份代码，只因为种子表少，榜首就换了人。**

    ⇒ 这里钉的是**机制**（情景卡必须用足够大且互不重复的种子集），不是某个具体名次：
    名次会随卡片与模型漂移，而「3 个种子 + 双峰 = 抽签」不会。
    """
    import inspect

    from core import backtest as bt

    seeds = tuple(inspect.signature(bt.scenario_rows).parameters["seeds"].default)
    assert len(seeds) >= 30, f"情景卡种子数退化到 {len(seeds)}，双峰分布下均值会被单支种子拉偏"
    # 2026-11-17：回测的默认种子集也从 3 个扩到 30 个（俄禁令卡实测单步命中率仅 ~15%，
    # 3 个种子下同一张卡能给出 1.00 / 0.33 / 0.00 三种 overlap）。
    # 原先这里钉的是「情景卡不能复用回测的 3 种子集」——那条断言在两边都扩到 30 之后
    # 已经失去意义，改为钉住**两侧都不得退回小样本**，这才是当初要防的事。
    assert len(bt.DEFAULT_SEEDS) >= 30, (
        f"回测默认种子数退化到 {len(bt.DEFAULT_SEEDS)}：随机级联下均值会变成抽签"
    )
    # 重复同一个种子加次数等于没加样本：30 个 7 号种子和 1 个没区别
    assert len(set(seeds)) == len(seeds), "情景卡种子必须互不重复"


def test_module_level_params_are_audited() -> None:
    """模块级常数必须进审计，否则「最承重的旋钮」可以永远不被扫到。

    2026-11-18 发现：`derive.TRANSFER_EFFICIENCY`（0.12）决定准入类**全部五个案例**
    的缓冲长度，却因为写在模块顶层而躲过了 `params_audit.audit()`（它只扫类属性）。
    这类漏洞的危险不是数字错，而是**审计表看起来完整**——读者会以为"该扫的都扫了"。

    这里钉两件事：① 注册表里确实有它；② 它被判成「承重」而不是「无影响」
    （若哪天判成 inert，说明扫描没生效，正是本测试要抓的静默失效）。
    """
    from core import params_audit as pa

    registered = pa.production_module_params()
    assert "TRANSFER_EFFICIENCY" in registered, f"模块级常数注册表缺项：{sorted(registered)}"
    rows = {row["name"]: row for row in pa.audit_module()}
    assert "TRANSFER_EFFICIENCY" in rows
    row = rows["TRANSFER_EFFICIENCY"]
    assert row["verdict"] in ("load", "thin"), (
        f"TRANSFER_EFFICIENCY 被判成 {row['verdict']}：扫描可能没重新编译卡片"
    )
    # 判据必须真的被报告引用：只定义不渲染 = 死代码
    import inspect

    source = inspect.getsource(pa.format_markdown)
    assert "audit_module(" in source, "format_markdown 没有调用 audit_module —— 审计成了死代码"
    assert "access_transfer_band(" in source, "format_markdown 没有调用 access_transfer_band"


def test_verdict_text_matches_tier_structure() -> None:
    """结论句不能写死「同属第一档」——档位变了它就成了假话。

    2026-11-17 把默认种子从 3 个扩到 30 个之后，期望值传导单独占据第一档
    并显著优于参考模型，但结论句里那句写死的「它与参考模型同属第一档、
    彼此未达显著」还在。**这是最坏的一类漂移**：数字全对，只有判决句是假的，
    而读者只会读判决句。

    这里钉的是**一致性**，不是某个名次：结论句的措辞必须与 `test_power`
    的档位结构相符，谁排第一都不影响这条断言成立。
    """
    from core import backtest as bt
    from core import test_power

    report = bt.run(seeds=bt.DEFAULT_SEEDS)
    summary = test_power.summarise(report)
    lead_labels = [row["label"] for row in summary["lead"]]
    text = report.verdict()
    assert report.by_model(), "排行榜为空，测试没有验证力"
    leader = report.by_model()[0]
    if len(lead_labels) == 1 and leader["传导模型"] == lead_labels[0]:
        assert "同属第一档" not in text, (
            f"榜首 {leader['传导模型']} 已单独占据第一档，结论句却仍说「同属第一档」：{text[:120]}"
        )
    if summary["lead_is_tied"]:
        assert "并列" in text or "同属第一档" in text, (
            f"第一档确实并列，结论句却没这么说：{text[:120]}"
        )


def test_branch_compare_threshold() -> None:
    """分支对照：差额门槛必须与「无分辨力」判据同源，两分支必须同一批种子。

    这两点各自会以不同方式悄悄坏掉：
      1. 门槛被调小 → 种子噪声被写成「影响」；
      2. 两分支用不同种子 → 差额里混进抽样噪声，谁都解释不清。
    `test_power.FLAT_GAP` 是本库对「两个损害值是否真的不同」的唯一判据，
    分支对照必须复用它，不能自造一个更松的数。
    """
    import run_branch_compare as bc
    from core import test_power

    assert bc.FLAT_GAP == test_power.FLAT_GAP, (
        f"分支对照门槛 {bc.FLAT_GAP} 与 test_power.FLAT_GAP {test_power.FLAT_GAP} 不一致"
    )

    base = {"A": {"damage": 10.0, "gain": 1.0}, "B": {"damage": 5.0, "gain": 2.0}}
    alt = {"A": {"damage": 2.0, "gain": 1.0}, "B": {"damage": 5.5, "gain": 1.0}}
    rows = bc.compare(base, alt)
    assert [row["node"] for row in rows] == ["A", "B"], "应按差额绝对值排序"
    assert abs(rows[0]["delta_damage"] + 8.0) < 1e-9
    assert abs(rows[1]["delta_damage"] - 0.5) < 1e-9

    # 图级参数（price_shock / regulatory_cost）必须能被扰动：
    # 只改节点字段时，「封锁解除」这类分支改不动，因为损害全部来自卡片级参数
    graph = {"nodes": [{"id": "X", "power": 1}], "edges": [], "price_shock": {"multiple": 1.3}}
    bc._apply(graph, [("price_shock", "multiple", 1.0)], [])
    assert graph["price_shock"]["multiple"] == 1.0
    with_drop = {"nodes": [], "edges": [{"source": "A", "target": "B"}]}
    bc._apply(with_drop, [], [("A", "B")])
    assert with_drop["edges"] == []


def test_ingest_optional_pipeline() -> None:
    """情报入库（可选功能）：三条纪律各钉一个断言，缺一条这个功能就该删掉。

    1. **筛选只用硬指标**：若改成语义打分，就没有可审计的口径解释"这张卡为什么被选中"；
    2. **幂等**：失效的话每天重跑都会新建一批同义草稿，卡片库变垃圾场；
    3. **绝不自动签核**：draft 一旦带 ground_truth 就会混进基准集，回测当场失去意义。

    全程离线（fixture），不碰网络——CI 里跑的就是这一段。
    """
    import tempfile
    from pathlib import Path as _Path

    from core import cards as card_store
    from core import gdelt, ingest, profiles

    rows, windows = ingest.read_fixture(_Path("tests/fixtures/gdelt_sample.tsv"))
    watch = ["SAU", "JPN", "IND", "DEU", "USA", "CHN", "KOR", "NOR"]
    events = gdelt.parse_events(rows, watch)
    assert len(events) == 12, f"fixture 解析出 {len(events)} 条事件"

    candidates = ingest.group_events(events)
    selected, thin = ingest.pick(candidates, top=3)
    assert len(selected) == 3
    mentions = [item.mentions for item in selected]
    assert mentions == sorted(mentions, reverse=True), f"候选没有按报道量排序：{mentions}"
    assert all(item.mentions >= ingest.MIN_MENTIONS and item.events >= ingest.MIN_EVENTS
               for item in selected)
    assert thin, "样例里应当有未达门槛的国家对，否则这是筛选失效而不是数据干净"
    assert all(item.mentions < ingest.MIN_MENTIONS or item.events < ingest.MIN_EVENTS
               for item in thin)

    provenance = {
        "source": "fixture",
        "fetched_at": "2026-11-14",
        "stamp": "20261114",
        "windows": windows,
        "events_scanned": len(events),
    }
    with tempfile.TemporaryDirectory() as tmp:
        first = ingest.ingest(events, profiles.get("macro"), provenance, top=3, out_dir=tmp)
        assert len(first.written) == 3, first.failed
        paths = sorted(_Path(tmp).glob("*.yaml"))
        assert len(paths) == 3
        import yaml as _yaml

        for path in paths:
            text = path.read_text(encoding="utf-8")
            payload = _yaml.safe_load(text)
            assert payload["status"] == "draft", path.name
            # 断言的是**结构**而不是子串：notes 里写着「无 ground_truth」，
            # 按字符串找会自己撞自己（第一版就是这么挂的）。
            assert "ground_truth" not in payload, f"{path.name}：draft 不得带真值"
            assert "provenance" in str(payload.get("notes") or ""), f"{path.name}：provenance 没落盘"
            assert path.stem == path.stem.lower(), f"{path.name}：key 必须全小写"

        known, _ = card_store.load_cards(tmp)
        second = ingest.ingest(
            events, profiles.get("macro"), provenance, top=3, out_dir=tmp, known_cards=known
        )
        assert not second.written, "重跑不应新建任何草稿"
        assert any("幂等跳过" in item["reason"] for item in second.skipped), second.skipped

    # 没有 --fixture / --windows 时 CLI 必须什么都不做（可选功能，不许"顺手联网"）
    source = (_Path("run_ingest.py")).read_text(encoding="utf-8")
    assert "if not args.fixture and args.windows <= 0:" in source
    assert "raise SystemExit(2)" in source


def test_holdout_split_and_coverage() -> None:
    """时间切分与覆盖门槛：钉住「切分只切片、不评分」与「样本不足不许当结论」。

    为什么必须钉这两件事：

    1. **切分一旦参与评分，报出来的数就不是同一个东西了**。切分是事后诊断，
       它只能解释「晚近案例上是否同样成立」；若为了好看改成「只跑留出集」，
       报告里的 0.77 就变成了另一个口径的数，而读者无从分辨。

    2. **覆盖门槛是判据，不是装饰**。把 ``MIN_CASES_PER_TYPE`` 调成 1，
       等于允许「一个案例支撑一整类结论」——那正是这个项目一直在防的事
       （同 ``analogue.MIN_SPAN``：样本撑不起的维度不该当判据）。
    """
    import inspect

    from core import backtest as bt

    cases = bt.load_cases()
    report = bt.run(cases, seeds=(7,))
    calibration, holdout = report.split()
    cal_keys = {case.key for case in calibration}
    hold_keys = {case.key for case in holdout}
    assert cal_keys | hold_keys == {case.key for case in cases}, "切分丢了案例"
    assert not (cal_keys & hold_keys), "切分不能重叠"
    assert all(case.year is not None for case in cases), "基准案例都应能抽出年份（key 前缀或 time_window）"

    # 分数与切分线无关：切分线只决定切片，不能影响任何评分字段
    left = bt.run(cases, seeds=(7,), holdout_from=2018)
    right = bt.run(cases, seeds=(7,), holdout_from=2021)
    assert [(s.case_key, s.model_key, s.overlap) for s in left.scores] == [
        (s.case_key, s.model_key, s.overlap) for s in right.scores
    ], "改切分线改变了评分——切分必须只是切片"
    assert left.split() != right.split(), "两条切分线给出了同一个切分，测试没有验证力"

    # 未设切分线时，不出这一节，判定函数也要返回 None（而不是编一个结论）
    off = bt.run(cases, seeds=(7,), holdout_from=None)
    assert bt.holdout_note(off) is None, "没做切分却给出了切分判定"
    assert "时间切分" not in bt.format_markdown(off), "没做切分却渲染了时间切分一节"
    assert "时间切分" in bt.format_markdown(left)

    # 接线：判定函数与覆盖表必须真的被 format_markdown 调用，否则只是死代码
    source = inspect.getsource(bt.format_markdown)
    assert "holdout_note(" in source, "format_markdown 没有调用 holdout_note —— 判定函数成了死代码"
    assert "coverage()" in source, "format_markdown 没有调用 coverage() —— 覆盖表成了死代码"

    assert bt.MIN_CASES_PER_TYPE >= 5, (
        f"覆盖门槛被降到 {bt.MIN_CASES_PER_TYPE}：3 个案例里 2:1 的胜负，双边符号检验 p=1.0，什么也证明不了"
    )
    assert bt.HOLDOUT_FLAT_GAP > 0
    for row in report.coverage():
        assert row["门槛"] == bt.MIN_CASES_PER_TYPE
        assert row["状态"] in ("够", "不足")


def main() -> None:
    for test in (
        test_schemas,
        test_normalize,
        test_engine,
        test_metrics,
        test_render_and_context,
        test_transmission_models,
        test_expectation_determinism,
        test_expectation_chain,
        test_parameter_hygiene,
        test_impact_has_no_hidden_probability_cap,
        test_param_names_match_their_arithmetic,
        test_case_power_classification,
        test_model_board_requires_significance,
        test_substitution_reach_counts_only_victims,
        test_new_case_substitution_reaches_truth,
        test_analogue_thin_dimension,
        test_conflict_dimension_has_support,
        test_conflict_magnitude_anchored,
        test_amplitude_dispersion_flagged,
        test_magnitude_caliber_declared,
        test_magnitude_ceiling_disclosed,
        test_price_shock_caliber_declared,
        test_gdp_amplitude_is_input_product,
        test_amplitude_table_names_no_model,
        test_severity_scale_ranking_immunity,
        test_geomap_selfcontained_and_complete,
        test_buffer_kind_coverage,
        test_compare,
        test_gdelt_pipeline,
        test_merge_attributes,
        test_backtest,
        test_holdout_split_and_coverage,
        test_branch_compare_threshold,
        test_module_level_params_are_audited,
        test_verdict_text_matches_tier_structure,
        test_ingest_optional_pipeline,
        test_kb_and_citations,
        test_cards,
        test_card_match,
        test_dimensions,
        test_derivations,
        test_buffer_policy,
        test_moratorium_approved_share_is_traced_to_its_own_arithmetic,
        test_access_buffer_uses_approved_pipeline,
        test_cost_share_is_a_cost_rate_not_a_margin,
        test_datacenter_cost_share_matches_reported_margin,
        test_cost_caliber_guards_the_direction_of_the_field,
        test_asset_multiplier_has_no_meaning_for_states,
        test_domestic_pass_through_discounts_the_bill_channel,
        test_terms_of_trade_is_not_discounted_by_pass_through,
        test_binding_import_respects_reserve_currency,
        test_buffer_input_warning_only_flags_live_dimensions,
        test_time_horizon,
        test_market_access_buffer,
        test_substitution,
        test_scarcity_rent,
        test_rent_decay,
        test_net_import_cover,
        test_geographic_risk,
        test_power_anchor_and_rigidity,
        test_mass_vs_control,
        test_price_channel,
        test_historical_analogue,
        test_analogue_group_dimensions,
        test_regulatory_cost,
        test_nem3_case,
        test_saturation_visibility,
        test_counterfactual,
        test_sensitivity,
        test_conflict_channel,
        test_net_exporter,
        test_manual_kb,
        test_manual_kb_sync,
        test_ledger_identity,
        test_verdict_suppresses_flat,
        test_channel_counterexamples,
        test_transit_share_denominator,
        test_physical_channel_has_no_stock_depletion,
        test_manual_chunks_and_recall,
        test_scene_fingerprint_matches_card_fingerprint,
        test_ai_analogue_declares_shock_source,
        test_ai_analogue_skips_missing_dims,
        test_ai_verdict_guards,
        test_price_shock_share_caliber_declared,
        test_aggregation_is_order_independent,
        test_duel_excludes_non_discriminating_cases,
        test_caliber_conflict_excluded_from_vote,
        test_scenario_table_does_not_use_three_seeds,
    ):
        test()
        print(f"[ok] {test.__name__}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
