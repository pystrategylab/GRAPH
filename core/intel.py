"""LLM 情报抽取：把自然语言/财报情报提纯为符合 Profile Schema 的图谱 JSON。"""

from __future__ import annotations

import json
from typing import Any, Sequence

from . import llm

from . import derive
from .config import model_name
from .kb import Hit, format_evidence
from .profiles import Profile
from .schema import build_attribute_schema, build_schemas

MAX_NODES = 40
MAX_EDGES = 80

EVIDENCE_BLOCK = """
【本地史料（已校订，优先级高于检索结果）】：
{items}

引用要求：凡结论依赖上述史料，请在 analytical_summary 中用 [E12] 形式标注编号；
不得引用未列出的编号，也不得把史料中没有的数字写成事实。
"""


def _with_evidence(prompt: str, evidence: Sequence[Hit] | None) -> str:
    if not evidence:
        return prompt
    return f"{prompt}\n{EVIDENCE_BLOCK.format(items=format_evidence(evidence))}"


def _evidence_provenance(evidence: Sequence[Hit] | None, base: dict[str, Any] | None = None) -> dict[str, Any]:
    provenance = dict(base or {})
    if evidence:
        provenance["evidence"] = [hit.ref for hit in evidence]
        provenance["evidence_titles"] = [hit.title for hit in evidence]
    return provenance


def financial_snapshot_stub(company: str) -> str:
    """【预留接口】模拟从金融数据库（Wind / Bloomberg / 企查查）抓取的财报情报。

    接真实数据源时，只需替换本函数实现，其余链路无需改动。
    """
    return f"""
    [模拟财报数据 API 抓取结果]
    标的公司: {company}
    最新市值体量: 极度庞大 (P 高)
    资产负债率 (L): 约 65% (适中偏高)
    现金流储备 (I): 极其充裕 (能支撑数月停产)

    已知供应链与生态位情报:
    1. 核心上游供应商 A: 依赖度极高 (贡献了该标的 40% 的关键产能)，且该供应商负债率高达 80%，抗风险能力差。
    2. 核心上游供应商 B: 提供基础材料，有替代方案，依赖度一般。
    3. 下游分销商群 C: 极度依赖该标的公司生存 (账期压制严重)。
    4. 核心竞品 D: 体量相当，但现金流更健康，双方在市场上激烈厮杀。
    """


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp(value: Any, low: float, high: float, default: float) -> float:
    return min(max(_as_float(value, default), low), high)


def _normalize(payload: dict[str, Any], profile: Profile) -> dict[str, Any]:
    """清洗 LLM 输出：去悬空边、去重、补默认值、收敛越界数值。

    LLM 即使有 Schema 约束也可能返回脏数据（悬空 source、重复无向边、权重越界），
    这里是唯一收口点，保证下游 engine / render / advisor 拿到的都是干净数据。
    """
    relations = {relation.key for relation in profile.relations}
    default_relation = profile.relations[0].key if profile.relations else "unknown"

    nodes: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for raw in payload.get("nodes") or []:
        node_id = str(raw.get("id") or "").strip()
        if not node_id or node_id in seen_ids:
            continue
        seen_ids.add(node_id)
        node: dict[str, Any] = {
            "id": node_id,
            "label": str(raw.get("label") or node_id).strip(),
            "power": int(round(_clamp(raw.get("power"), 1, 100, 50))),
        }
        for field in profile.node_fields:
            value = _clamp(raw.get(field.name), field.slider_min, field.slider_max, field.default)
            node[field.name] = int(round(value)) if field.type == "int" else round(value, 2)
        # 派生字段：有输入就按公式覆盖声明值，保证 buffer_days 可复算
        for field in profile.node_fields:
            if not field.derived_by:
                continue
            computed = derive.compute(field.derived_by, {**raw, **node})
            if computed is not None:
                node[field.name] = int(round(computed.value)) if field.type == "int" else round(computed.value, 2)
        node["strategic_intent_group"] = int(round(_clamp(raw.get("strategic_intent_group"), 1, 99, 1)))
        nodes.append(node)
        if len(nodes) >= MAX_NODES:
            break

    edges: list[dict[str, Any]] = []
    seen_pairs: set[frozenset[str]] = set()
    for raw in payload.get("edges") or []:
        source = str(raw.get("source") or "").strip()
        target = str(raw.get("target") or "").strip()
        if source not in seen_ids or target not in seen_ids or source == target:
            continue
        pair = frozenset((source, target))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        relation = str(raw.get("type") or default_relation)
        edges.append(
            {
                "source": source,
                "target": target,
                "weight": int(round(_clamp(raw.get("weight"), 1, 10, 1))),
                "type": relation if relation in relations else default_relation,
            }
        )
        if len(edges) >= MAX_EDGES:
            break

    if len(nodes) < 2:
        raise ValueError("LLM 返回的有效节点不足 2 个，请调整检索指令后重试。")

    return {
        "nodes": nodes,
        "edges": edges,
        "analytical_summary": str(payload.get("analytical_summary") or "").strip(),
    }


def fetch_intelligence_graph(
    api_key: str,
    profile: Profile,
    query: str,
    time_window: str = "最新实时",
    evidence: Sequence[Hit] | None = None,
) -> dict[str, Any]:
    """调用 Gemini（含结构化输出）抽取图谱，返回已清洗的节点/边/摘要。

    ``evidence`` 为本地史料库命中的分块；带上它之后，抽取从"模型记忆"变成"按史料作业"，
    并在 provenance 里留下实际引用的编号，供审计。
    """
    schemas = build_schemas(profile)
    raw_intel = financial_snapshot_stub(query) if profile.needs_financial_stub else ""
    prompt = _with_evidence(profile.prompt_builder(profile, query, time_window, raw_intel), evidence)

    text = llm.generate(
        api_key,
        prompt,
        schema=schemas.response,
        temperature=0.1,
        grounding=profile.has_grounding,
    )
    if not text.strip():
        raise ValueError("模型未返回内容（可能被安全策略拦截），请调整检索指令。")

    try:
        payload = schemas.response.model_validate_json(text).model_dump()
    except Exception:
        payload = json.loads(text)  # 结构性偏差交由 _normalize 兜底
    data = _normalize(payload, profile)
    provenance = _evidence_provenance(evidence, {"source": "联网检索（" + llm.provider_label() + "）" + (" + 本地史料库" if evidence else "")})
    if provenance:
        data["provenance"] = provenance
    return data


# ==========================================
# 混合模式：事件库给拓扑，LLM 只补属性
# ==========================================
_ATTRIBUTE_PROMPT = """
你是 PHSL 的战略量化评估员。下面是一张已经由 GDELT 事件库统计出来的**关系网络**，
拓扑与边权是既成事实，你**不得增删节点或连线**，只负责为每个实体赋权。

【战略分析目标】：{query}

【待赋权实体】（id / 名称）：
{nodes}

【既有关系】（强度 1-10，括号内为事件报道量）：
{edges}

【赋权法则】（严格执行）：
{field_rules}
- strategic_intent_group：基于宏观立场与利益诉求划分阵营（数字 1,2,3...）。

【输出约束】：
1. nodes 必须覆盖上面列出的每一个 id，且 id 与名称保持一致；
2. 不要输出 edges 字段；
3. analytical_summary 用 100-200 字说明你的赋权逻辑、最关键的咽喉实体与主要风险。
"""


def _field_rules(profile: Profile) -> str:
    rules = [f"- power：{profile.power_desc}"]
    for field in profile.node_fields:
        rules.append(f"- {field.name}：{field.description}")
    return "\n".join(rules)


def fetch_node_attributes(
    api_key: str,
    profile: Profile,
    graph_data: dict[str, Any],
    query: str = "",
    evidence: Sequence[Hit] | None = None,
) -> dict[str, Any]:
    """混合模式：只让模型给已有节点赋权（power / 动力学参数 / 阵营）。"""
    schema = build_attribute_schema(profile)
    nodes = "\n".join(f"- {node['id']} / {node.get('label', node['id'])}" for node in graph_data.get("nodes", []))
    edges = "\n".join(
        f"- {edge['source']} ←→ {edge['target']} 强度{edge['weight']} {edge['type']}"
        f"（{edge.get('mentions', edge.get('events', '?'))}）"
        for edge in graph_data.get("edges", [])
    )
    prompt = _ATTRIBUTE_PROMPT.format(
        query=query or "（未指定，按实体在关系网络中的实际处境评估）",
        nodes=nodes,
        edges=edges,
        field_rules=_field_rules(profile),
    )
    prompt = _with_evidence(prompt, evidence)
    text = llm.generate(api_key, prompt, schema=schema, temperature=0.1)
    if not text.strip():
        raise ValueError("模型未返回赋权结果，请重试。")
    try:
        return schema.model_validate_json(text).model_dump()
    except Exception:
        return json.loads(text)


def merge_attributes(
    graph_data: dict[str, Any],
    attributes: dict[str, Any],
    profile: Profile,
    evidence: Sequence[Hit] | None = None,
) -> dict[str, Any]:
    """把模型给的属性合并回事件库拓扑，只覆盖可赋权字段，其余原样保留。"""
    patches = {str(node.get("id")): node for node in attributes.get("nodes", [])}
    merged_nodes: list[dict[str, Any]] = []
    for node in graph_data.get("nodes", []):
        patch = patches.get(str(node.get("id")), {})
        merged = dict(node)
        if "power" in patch:
            merged["power"] = int(round(_clamp(patch.get("power"), 1, 100, merged.get("power", 50))))
        for field in profile.node_fields:
            if field.name not in patch:
                continue
            value = _clamp(patch.get(field.name), field.slider_min, field.slider_max, merged.get(field.name, field.default))
            merged[field.name] = int(round(value)) if field.type == "int" else round(value, 2)
        if "strategic_intent_group" in patch:
            merged["strategic_intent_group"] = int(round(_clamp(patch.get("strategic_intent_group"), 1, 99, 1)))
        merged_nodes.append(merged)

    result = dict(graph_data)
    result["nodes"] = merged_nodes
    summary = str(attributes.get("analytical_summary") or "").strip()
    if summary:
        result["analytical_summary"] = summary
    provenance = dict(graph_data.get("provenance") or {})
    provenance["attribute_model"] = model_name()
    result["provenance"] = _evidence_provenance(evidence, provenance)
    return result
