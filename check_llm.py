"""检查 LLM 凭证是否就绪：只报状态，绝不打印 key 本身。

用法：
    python check_llm.py            # 检查配置
    python check_llm.py --live     # 真发一次最小请求，验证 key 与模型名是否有效
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from core import llm  # noqa: E402
from core.config import api_key_from_secrets, llm_base_url, llm_provider, model_name  # noqa: E402


def mask(key: str) -> str:
    """只露头尾各 4 位，用于确认「读到的确实是这把 key」。"""
    if len(key) <= 12:
        return f"{key[:2]}***（长度 {len(key)}，疑似不完整）"
    return f"{key[:4]}…{key[-4:]}（长度 {len(key)}）"


def main() -> None:
    provider = llm_provider()
    key = api_key_from_secrets().strip()

    print(f"provider  : {provider}")
    print(f"模型      : {model_name()}")
    if provider == "qwen":
        print(f"接入点    : {llm_base_url()}")

    if not key:
        print("状态      : ❌ 未配置密钥")
        print()
        print("编辑 .streamlit/secrets.toml：")
        print('  LLM_PROVIDER = "qwen"')
        print('  DASHSCOPE_API_KEY = "sk-..."')
        return
    if "粘贴" in key or key.upper().startswith("YOUR") or key.startswith("sk-在这里"):
        print("状态      : ❌ 仍是占位符，尚未填入真实 key")
        return

    print(f"凭证指纹  : {mask(key)}")
    print("状态      : ✅ 已读到 key")

    if "--live" not in sys.argv:
        print()
        print("加 --live 可发一次最小请求验证。")
        return

    print()
    print("正在发最小请求…")
    try:
        text = llm.generate(key, "只回复两个字：就绪", temperature=0.0, timeout=60)
        print(f"状态      : ✅ 调用成功，返回：{text[:40]}")
    except Exception as exc:  # 网络、配额、模型名错误都会落到这里
        message = str(exc).replace("\n", " ")[:300]
        print(f"状态      : ❌ 调用失败：{message}")
        print()
        print("常见原因：")
        print("  1. 模型名不存在 —— 在 secrets.toml 里设 GRAPH_MODEL（如 qwen-max / qwen-flash）；")
        print("  2. key 无效或未开通该模型；")
        print("  3. 需要代理 —— 在 secrets.toml 里配 PROXY。")


if __name__ == "__main__":
    main()
