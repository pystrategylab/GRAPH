"""运行时配置：模型名、provider、代理、密钥。

约定：所有环境变量写入都必须发生在这里，并且由 UI 主动调用 ``configure_network()``
触发；禁止在 import 期修改 ``os.environ``（那是旧版三件脚本共同的坑）。

provider 选择顺序（``llm_provider()``）：
    1. 环境变量 / secrets 里的 ``LLM_PROVIDER``（"qwen" 或 "gemini"）
    2. 有 ``DASHSCOPE_API_KEY`` → qwen
    3. 否则 → gemini
"""

from __future__ import annotations

import os

DEFAULT_MODEL_GEMINI = "gemini-3.5-flash"
PRO_MODEL_GEMINI = "gemini-2.5-pro"
DEFAULT_MODEL_QWEN = "qwen3.7-flash"
BALANCED_MODEL_QWEN = "qwen-plus"
PRO_MODEL_QWEN = "qwen-max"
DEFAULT_QWEN_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _secret(key: str) -> str:
    """读取 st.secrets，缺文件或缺键时安全返回空串。"""
    try:
        import streamlit as st

        return str(st.secrets.get(key, "") or "")
    except Exception:
        return ""


def llm_provider() -> str:
    """当前使用哪家模型：qwen / gemini。"""
    explicit = (os.getenv("LLM_PROVIDER") or _secret("LLM_PROVIDER") or "").strip().lower()
    if explicit in ("qwen", "gemini"):
        return explicit
    if os.getenv("DASHSCOPE_API_KEY") or _secret("DASHSCOPE_API_KEY"):
        return "qwen"
    return "gemini"


def llm_base_url() -> str:
    return os.getenv("DASHSCOPE_BASE_URL") or _secret("DASHSCOPE_BASE_URL") or DEFAULT_QWEN_BASE


def model_name() -> str:
    """模型名可按「环境变量 → secrets → 默认值」切换，默认值随 provider 而定。"""
    explicit = os.getenv("GRAPH_MODEL") or _secret("GRAPH_MODEL")
    if explicit:
        return explicit
    return DEFAULT_MODEL_QWEN if llm_provider() == "qwen" else DEFAULT_MODEL_GEMINI


def advisor_model_options() -> list[tuple[str, str]]:
    """璇玑参谋可选推理档位列表：[(界面展示名, 模型 ID), ...]。

    将强推理模型放在首位，供战略问答默认或一键切换；若用户显式设置了 GRAPH_MODEL，
    则保留该自定义模型为首位选项。
    """
    explicit = (os.getenv("GRAPH_MODEL") or _secret("GRAPH_MODEL") or "").strip()
    if llm_provider() == "qwen":
        base = [
            (f"🧠 深度参谋（{PRO_MODEL_QWEN} · 强推理推荐）", PRO_MODEL_QWEN),
            (f"⚖️ 均衡参谋（{BALANCED_MODEL_QWEN}）", BALANCED_MODEL_QWEN),
            (f"⚡ 快速模式（{DEFAULT_MODEL_QWEN} · 低延迟）", DEFAULT_MODEL_QWEN),
        ]
    else:
        base = [
            (f"🧠 深度参谋（{PRO_MODEL_GEMINI} · 强推理推荐）", PRO_MODEL_GEMINI),
            (f"⚡ 快速模式（{DEFAULT_MODEL_GEMINI} · 低延迟）", DEFAULT_MODEL_GEMINI),
        ]
    if explicit and all(mid != explicit for _, mid in base):
        base.insert(0, (f"⚙️ 自定义配置（{explicit}）", explicit))
    return base


def api_key_from_secrets() -> str:
    """按当前 provider 取密钥；取不到时退回另一家的，避免切换后瞬间失效。"""
    primary, secondary = (
        ("DASHSCOPE_API_KEY", "GEMINI_API_KEY")
        if llm_provider() == "qwen"
        else ("GEMINI_API_KEY", "DASHSCOPE_API_KEY")
    )
    return (
        os.getenv(primary)
        or _secret(primary)
        or os.getenv(secondary)
        or _secret(secondary)
        or ""
    )


def configure_network() -> str:
    """按需注入代理（GRAPH_PROXY 环境变量或 secrets.PROXY），返回生效的代理地址。"""
    proxy = os.getenv("GRAPH_PROXY") or _secret("PROXY")
    if proxy:
        os.environ.setdefault("http_proxy", proxy)
        os.environ.setdefault("https_proxy", proxy)
    return proxy
