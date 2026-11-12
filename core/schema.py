"""由 Profile 动态生成 Pydantic 契约。

同一份 Schema 同时承担三个角色，这是原架构最值得保留的设计：
    1. 传给 LLM 的 ``response_schema``（强制 JSON 结构，无需正则清洗）；
    2. 内部数据结构的唯一定义（节点属性 = 字典键）；
    3. 侧栏编辑器与可视化的字段来源。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, create_model

from .profiles import Profile

_PY_TYPES = {"int": int, "float": float}


@dataclass(frozen=True)
class Schemas:
    node: type[BaseModel]
    edge: type[BaseModel]
    response: type[BaseModel]

    @property
    def relation_keys(self) -> tuple[str, ...]:
        return tuple(getattr(self.edge.model_fields["type"].annotation, "__args__", ()))


@lru_cache(maxsize=None)
def build_schemas(profile: Profile) -> Schemas:
    """为某个档案生成 Node / Edge / Response 三层模型（按档案缓存）。"""
    node_fields: dict[str, tuple[type, object]] = {
        "id": (str, Field(description=profile.id_desc)),
        "label": (str, Field(description=profile.label_desc)),
        "power": (int, Field(description=profile.power_desc)),
    }
    for field in profile.node_fields:
        node_fields[field.name] = (_PY_TYPES[field.type], Field(description=field.description))
    node_fields["strategic_intent_group"] = (int, Field(description=profile.intent_desc))

    relation_keys = tuple(relation.key for relation in profile.relations)
    edge_fields = {
        "source": (str, Field(description="起点实体 id")),
        "target": (str, Field(description="终点实体 id")),
        "weight": (int, Field(description=profile.weight_desc)),
        "type": (Literal[relation_keys], Field(description="关系类型")),  # type: ignore[valid-type]
    }

    node_model = create_model(f"{profile.key.title()}Node", **node_fields)
    edge_model = create_model(f"{profile.key.title()}Edge", **edge_fields)
    response_model = create_model(
        f"{profile.key.title()}GraphResponse",
        nodes=(list[node_model], Field(description="实体节点列表，至少 6 个")),  # type: ignore[valid-type]
        edges=(list[edge_model], Field(description="关系连线列表，至少 8 条")),  # type: ignore[valid-type]
        analytical_summary=(str, Field(description=profile.summary_desc)),
    )
    return Schemas(node=node_model, edge=edge_model, response=response_model)


@lru_cache(maxsize=None)
def build_attribute_schema(profile: Profile) -> type[BaseModel]:
    """只给「已有节点」赋权的契约（GDELT 取拓扑 + LLM 补属性的混合模式用）。

    拓扑来自可审计的事件库，模型只负责判断国力/杠杆这类需要领域知识的量，
    两者职责分离后，结构性结论不再受模型幻觉影响。
    """
    node_model = build_schemas(profile).node
    return create_model(
        f"{profile.key.title()}AttributePatch",
        nodes=(list[node_model], Field(description="对给定实体逐一赋权，id 必须与输入完全一致")),  # type: ignore[valid-type]
        analytical_summary=(str, Field(description=profile.summary_desc)),
    )
