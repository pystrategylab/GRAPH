"""Streamlit 会话状态。

替代旧版「每次都重建模型 + 用 G_result_cache 兜结果」的写法：
仿真模型本身被持久化在 ``st.session_state['sim']``，用「数据签名」判断是否失效。

    - 用户只是点别的控件 / 翻看报告 → 模型原样保留，可继续推进（分批推演）；
    - 用户改了震中、随机种子、连线或节点属性 → 签名变化 → 自动重建，回到初始态。

签名里包含数据、震中、种子与档案 key，因此不存在「推演结果与当前沙盘不同步」的中间态。
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any

import streamlit as st

from .engine import StrategicSandboxModel
from .profiles import Profile

SIM_KEY = "sim"
REVISION_KEY = "data_revision"
COMPARE_KEY = "comparison"


@dataclass
class SimSession:
    signature: str
    model: StrategicSandboxModel


def init(profile: Profile) -> None:
    ss = st.session_state
    if "original_data" not in ss:
        ss["original_data"] = None
    if "mutated_data" not in ss:
        ss["mutated_data"] = None
    if "chat_messages" not in ss:
        ss["chat_messages"] = [{"role": "assistant", "content": profile.chat_welcome}]
    if SIM_KEY not in ss:
        ss[SIM_KEY] = None
    if COMPARE_KEY not in ss:
        ss[COMPARE_KEY] = None
    if REVISION_KEY not in ss:
        ss[REVISION_KEY] = 0


def revision() -> int:
    """数据版本号：沙盘数据一变，侧栏编辑器就换 key 从而刷新为真实值。"""
    return int(st.session_state.get(REVISION_KEY, 0))


def set_original(data: dict[str, Any], profile: Profile) -> None:
    """新情报入库：重置反事实副本、推演会话与对话。"""
    st.session_state["original_data"] = data
    st.session_state["mutated_data"] = copy.deepcopy(data)
    st.session_state["chat_messages"] = [{"role": "assistant", "content": profile.chat_welcome}]
    st.session_state[REVISION_KEY] = revision() + 1
    reset_sim()


def get_mutated() -> dict[str, Any] | None:
    return st.session_state.get("mutated_data")


def set_mutated(data: dict[str, Any]) -> None:
    st.session_state["mutated_data"] = data
    st.session_state[REVISION_KEY] = revision() + 1
    reset_sim()


def restore_original() -> bool:
    original = st.session_state.get("original_data")
    if not original:
        return False
    set_mutated(copy.deepcopy(original))
    return True


def reset_sim() -> None:
    st.session_state[SIM_KEY] = None
    st.session_state[COMPARE_KEY] = None


def _signature(
    data: dict[str, Any],
    profile_key: str,
    shock_target: str | None,
    seed: int,
    transmission_key: str,
    step_days: int,
    feedback_cascade: bool = False,
) -> str:
    payload = json.dumps(
        {
            "data": data,
            "profile": profile_key,
            "shock": shock_target,
            "seed": seed,
            "transmission": transmission_key,
            "step_days": step_days,
            "feedback_cascade": bool(feedback_cascade),
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def ensure_model(
    data: dict[str, Any],
    profile: Profile,
    shock_target: str | None,
    seed: int,
    transmission_key: str,
    step_days: int,
    feedback_cascade: bool = False,
) -> SimSession:
    """签名一致则复用（含已推演的步数），否则重建。"""
    signature = _signature(
        data,
        profile.key,
        shock_target,
        seed,
        transmission_key,
        step_days,
        feedback_cascade=feedback_cascade,
    )
    current = st.session_state.get(SIM_KEY)
    # isinstance 同时挡住热重载后残留的旧类实例
    if isinstance(current, SimSession) and current.signature == signature:
        return current

    model = StrategicSandboxModel(
        data,
        profile=profile,
        shock_target=shock_target,
        seed=seed,
        transmission_key=transmission_key,
        step_days=step_days,
        feedback_cascade=feedback_cascade,
    )
    session = SimSession(signature=signature, model=model)
    st.session_state[SIM_KEY] = session
    return session


# ---- 多模型对比结果（与沙盘数据/参数绑定，参数一改即失效）----
def set_comparison(signature: str, outcomes: list[Any]) -> None:
    st.session_state[COMPARE_KEY] = {"signature": signature, "outcomes": outcomes}


def get_comparison(signature: str) -> list[Any] | None:
    stored = st.session_state.get(COMPARE_KEY)
    if not isinstance(stored, dict) or stored.get("signature") != signature:
        return None
    return stored.get("outcomes")


def comparison_signature(
    data: dict[str, Any],
    profile: Profile,
    shock_target: str | None,
    steps: int,
    seed: int,
    step_days: int,
) -> str:
    return _signature(data, profile.key, shock_target, seed, f"compare:{steps}", step_days)
