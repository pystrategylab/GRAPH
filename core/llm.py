"""LLM 适配层：一套调用接口，背后可切 Gemini 或千问（DashScope 兼容模式）。

为什么要这一层：
    四个调用点（抽图谱、混合赋权、卡片起草、参谋对话）原先各自 `import genai`，
    换模型要改四处。现在统一走 ``generate()``，切换只改配置（``LLM_PROVIDER``）。

两家的差异被收敛在这里：
    - 结构化输出：Gemini 用 response_schema（强约束），千问用 response_format=json_object
      （弱约束，格式由提示词保证，最终仍由 pydantic / _normalize 兜底）；
    - 联网检索：Gemini 可挂 google_search grounding，千问没有对等能力——
      需要联网时走"本地史料库命中"或显式换 provider。
"""

from __future__ import annotations

import json
import os
from typing import Any

from .config import _secret, api_key_from_secrets, llm_base_url, llm_provider, model_name as default_model


def generate(
    api_key: str,
    prompt: str,
    *,
    schema: Any = None,
    temperature: float = 0.1,
    model: str | None = None,
    grounding: bool = False,
    timeout: float = 180.0,
) -> str:
    """调用当前 provider 生成文本；``schema`` 有值时要求返回 JSON。"""
    provider = llm_provider()
    chosen = model or default_model()
    if provider == "qwen":
        return _qwen(api_key, prompt, chosen, schema=schema, temperature=temperature, timeout=timeout)
    return _gemini(
        api_key, prompt, chosen, schema=schema, temperature=temperature, grounding=grounding
    )


def provider_label() -> str:
    """写进 provenance 的名字，便于事后判断这份结论由谁生成。"""
    return "千问（DashScope）" if llm_provider() == "qwen" else "Gemini"


# --------------------------------------------------------------------------
# 千问：OpenAI 兼容模式
# --------------------------------------------------------------------------
def _qwen(
    api_key: str,
    prompt: str,
    model: str,
    *,
    schema: Any,
    temperature: float,
    timeout: float,
) -> str:
    import requests

    # DashScope 是国内接入点，默认**不走环境代理**：
    # 机器上常驻着给 Gemini 用的代理（如 127.0.0.1:7897），一旦进程挂了，
    # 千问的请求也会被转发过去并失败。需要代理时显式设 DASHSCOPE_PROXY。
    session = requests.Session()
    proxy = os.getenv("DASHSCOPE_PROXY") or _secret("DASHSCOPE_PROXY")
    if proxy:
        session.proxies = {"http": proxy, "https": proxy}
    else:
        session.trust_env = False

    url = f"{llm_base_url().rstrip('/')}/chat/completions"
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
    }
    if schema is not None:
        # json_object 只保证"是合法 JSON"，字段仍靠提示词 + 校验兜底
        payload["response_format"] = {"type": "json_object"}

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    response = session.post(url, headers=headers, json=payload, timeout=timeout)

    if response.status_code == 400 and "response_format" in payload:
        # 部分模型不支持该参数：去掉后重试一次，而不是直接失败
        payload.pop("response_format", None)
        response = session.post(url, headers=headers, json=payload, timeout=timeout)

    if response.status_code != 200:
        raise RuntimeError(f"千问调用失败（HTTP {response.status_code}）：{response.text[:300]}")

    data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise ValueError(f"千问未返回内容：{json.dumps(data, ensure_ascii=False)[:300]}")
    text = (choices[0].get("message") or {}).get("content") or ""
    return text.strip()


# --------------------------------------------------------------------------
# Gemini：官方 SDK
# --------------------------------------------------------------------------
def _gemini(
    api_key: str,
    prompt: str,
    model: str,
    *,
    schema: Any,
    temperature: float,
    grounding: bool,
) -> str:
    from google import genai
    from google.genai import types

    options: dict[str, Any] = {"temperature": temperature}
    if schema is not None:
        options["response_mime_type"] = "application/json"
        options["response_schema"] = schema
    if grounding:
        options["tools"] = [types.Tool(google_search=types.GoogleSearch())]

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model, contents=prompt, config=types.GenerateContentConfig(**options)
    )
    return (response.text or "").strip()


def api_key() -> str:
    """CLI / 脚本用：按当前 provider 取密钥（环境变量优先，其次 secrets）。"""
    return api_key_from_secrets()


__all__ = ["generate", "provider_label", "api_key"]
