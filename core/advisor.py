"""璇玑（Xuanji）参谋：上下文构建 + 对话。

关键设计：图谱数据与「已算好的数学结论」一起投喂给 LLM，
让模型做「翻译与叙事」，而不是让模型自己去数拓扑——避免幻觉数值。
"""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

import networkx as nx
from . import llm

from .engine import StrategicSandboxModel
from .kb import Hit, format_evidence
from .metrics import TopologyReport
from .profiles import Profile

_CITATION = re.compile(r"\[([EM])(\d+)\]")

_EVIDENCE_RULES = """
【史料引用法则】：
下方是本地史料库命中的证据段落，编号形如 [E12]。
凡涉及具体数字、时间、政策细节的陈述，必须依据证据并在句末标注编号；
证据未覆盖的部分要明确说明"史料未载"，不得用常识补齐。
"""


_MANUAL_RULES = """
【系统手册法则】：
下方【系统手册】是本系统的使用说明、指标定义、机制算法与判据标准，编号形如 [M3]。
当问题涉及下列任何一类时，必须依据手册作答并标注编号：
- 怎么用、按钮在哪、某条路径怎么走；
- 某个指标怎么读、阈值是多少、什么叫并列；
- 某个机制怎么算（五个传导模型、七种缓冲口径、替代边、两条通道怎么分账）；
- 判据怎么分档（flat / ceiling / consensus / blocked / discriminating，什么样的案例有资格投票）；
- 两处数字口径为什么不一致（幅度口径、尺度、解析上限、为什么排不出名次）；
- 历史同构的距离怎么读、超极差是什么意思。

手册里的数字是本系统的实况，不得用外部常识或印象覆盖；手册未载的具体数值，直接说「手册未载」。
手册与史料是两条独立的证据道：
- 手册回答系统本身的问题（怎么操作、指标含义、机制算法、判定阈值）；
- 史料回答世界上的事实（谁在什么时候做了什么）。
两者不可混用编号；任何一边没有覆盖时，直接说明「手册未载」或「史料未载」，不得用常识补齐。
"""


_SHARED_RULES = """
【战后评估法则】：
若 simulation.steps > 0 且存在 status 为 'Crisis' 或 'Affected' 的节点，必须立刻切换为
《战后损害评估报告》模式，用 simulation.damage 中具体的实力折损数值和连线权重说话。

【数学结论优先法则】：
math_calculations 已经算好社区（拓扑阵营）与介数中心性（{hub}），禁止自行臆造或重算数值，
引用时必须使用其中的原值。

【模型口径法则】：
simulation.transmission_model / transmission_logic 说明了本次推演采用的传导假设。
当用户质疑结论可信度时，必须交代该假设的适用边界（例如流行病学模型忽略国力与依赖强度，
经济公式模型依赖对杠杆与缓冲的估计），不得把单一模型的结论说成唯一真相。

【回答原则】：
1. 语气专业、克制，符合顶级智库幕僚身份。
2. 语言简练、直击要害，用 Markdown 呈现。
"""


def build_context(
    model: StrategicSandboxModel,
    graph: nx.Graph,
    report: TopologyReport,
    profile: Profile,
) -> dict[str, Any]:
    """把「拓扑 + 仿真结果 + 数学指标」压成 LLM 可读的统一上下文。

    注意：节点一律使用与 Schema 相同的字段名（strategic_intent_group），
    不再像旧版那样在对话前临时把 group 改名——那是上下文格式不一致的根源。
    """
    nodes: list[dict[str, Any]] = []
    labels: dict[str, str] = {}
    for node_id, attrs in graph.nodes(data=True):
        label = str(attrs.get("label", node_id))
        labels[node_id] = label
        item: dict[str, Any] = {
            "id": node_id,
            "label": label,
            "power": round(float(attrs.get("power", 0)), 1),
            "strategic_intent_group": attrs.get("strategic_intent_group"),
            "status": attrs.get("status", "Stable"),
        }
        for field in profile.node_fields:
            if field.name in attrs:
                item[field.name] = attrs[field.name]
        nodes.append(item)

    edges: list[dict[str, Any]] = []
    for u, v, data in graph.edges(data=True):
        edge = {
            "source": labels.get(u, u),
            "target": labels.get(v, v),
            "weight": data.get("weight"),
            "type": data.get("type"),
        }
        # GDELT 模式下带上可审计的证据字段，让参谋引用事件量而不是凭感觉
        if "mentions" in data:
            edge["event_mentions"] = data.get("mentions")
            edge["avg_tone"] = data.get("avg_tone")
        edges.append(edge)

    camps = [[labels.get(node, node) for node in camp] for camp in report.communities]
    betweenness = {
        labels.get(node, node): round(value, 4) for node, value in report.betweenness.items()
    }
    hubs = [
        {"entity": labels.get(node, node), "betweenness": round(value, 4)}
        for node, value in report.top_hubs(3)
    ]
    statuses = [agent.status for agent in model.agents.values()]

    return {
        "profile": profile.key,
        "node_units": {item.name: f"{item.tooltip}（{item.unit}，量纲 {item.dimension}）" for item in profile.node_fields},
        "nodes": nodes,
        "edges": edges,
        "simulation": {
            "transmission_model": model.transmission.label,
            "transmission_logic": model.transmission.description,
            "steps": model.step_count,
            "shock_target": model.shock_target,
            "recovered": statuses.count("Recovered"),
            "damage": [row for row in model.damage_report() if row["damage_pct"] > 0],
        },
        "math_calculations": {
            "topological_camps": camps,
            "betweenness_centrality": betweenness,
            "top_hubs": hubs,
            "weight_semantics": "weight 为关系强度，介数计算已按 distance = 1/weight 处理，强度越高路径越短。",
        },
    }


def _system_prompt(profile: Profile, context: dict[str, Any]) -> str:
    context_str = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    return f"""
你叫“璇玑 (Xuanji)”，是 PHSL 实验室开发的 GRAPH 纵横战略系统的首席战略参谋。

{profile.advisor_rules}

【当前沙盘的数据上下文】：
{context_str}

{_SHARED_RULES.format(hub=profile.hub_label)}
"""


def ask_xuanji(
    api_key: str,
    question: str,
    context: dict[str, Any],
    profile: Profile,
    evidence: Sequence[Hit] = (),
    manual_hits: Sequence[Hit] = (),
) -> str:
    """带上本地史料/系统手册时，回答末尾会附上经过校验的引用列表。"""
    system_prompt = _system_prompt(profile, context)
    if manual_hits:
        system_prompt = f"{system_prompt}\n{_MANUAL_RULES}\n【系统手册】\n{format_evidence(manual_hits)}\n"
    if evidence:
        system_prompt = f"{system_prompt}\n{_EVIDENCE_RULES}\n【本地史料】\n{format_evidence(evidence)}\n"

    answer_text = llm.generate(
        api_key, f"{system_prompt}\n\n长官提问：{question}",
    )
    answer = answer_text.strip() or "（无响应，请重试）"
    #: 两套证据共用一段脚注（史料在前）。分两次调用会输出两个「**引用**」块，
    #: 读者会误以为手册与史料各是一套结论——合并后只出现一次。
    return attach_all_citations(answer, ((evidence, "E"), (manual_hits, "M")))


def attach_citations(answer: str, evidence: Sequence[Hit], prefix: str = "E") -> str:
    """只保留能溯源的编号：编造的 [E99] / [M99] 会被丢弃并在脚注中说明。"""
    return attach_all_citations(answer, ((evidence, prefix),))


def attach_all_citations(
    answer: str,
    groups: Sequence[tuple[Sequence[Hit], str]],
) -> str:
    """一次渲染多套引用。``groups`` 是 [(命中列表, 前缀), ...]，空组自动跳过。

    编号只在各自前缀内校验：``[M7]`` 不会去史料库里找，``[E5]`` 也不会拿手册顶替。
    渲染顺序固定为史料（E）在前、手册（M）在后——结论的事实依据先于读法说明。
    """
    groups = [(hits, prefix) for hits, prefix in groups if hits]
    if not groups:
        return answer

    prefixes = {prefix for _, prefix in groups}
    valid = {
        hit.ref: hit
        for hits, prefix in groups
        for hit in hits
        if hit.ref.startswith(prefix)
    }
    cited = {
        f"{mark}{number}" for mark, number in _CITATION.findall(answer) if mark in prefixes
    }
    used = [hit for ref, hit in valid.items() if ref in cited]
    fabricated = cited - set(valid)

    if not used:
        what = "本地史料与系统手册" if len(prefixes) > 1 else (
            "系统手册" if "M" in prefixes else "本地史料"
        )
        note = f"\n\n> 已检索{what}但未被引用，涉及其中细节的表述请视为推测。"
        if fabricated:
            note += f"\n> 已忽略无法溯源的引用 {len(fabricated)} 处。"
        return answer + note

    lines = ["", "**引用**", ""]
    for prefix in sorted(prefixes, key=lambda p: (p != "E", p)):
        for hit in (item for item in used if item.ref.startswith(prefix)):
            origin = "，".join(part for part in (hit.source, hit.published) if part) or "出处未标注"
            lines.append(f"- [{hit.ref}] 《{hit.title}》（{origin}）")
    if fabricated:
        lines.append(f"- （已忽略无法溯源的引用 {len(fabricated)} 处）")
    return answer + "\n".join(lines)
