"""跑 LLM 支路验收：读史料 → 标注条件 → 与代码结论比对。

    python run_analogue_llm.py              # 全量 9 例，并缓存结果
    python run_analogue_llm.py --limit 3    # 只跑前 3 例
    python run_analogue_llm.py --repeat 3   # 每例每路重复 3 次取多数票（约 25 分钟）
    python run_analogue_llm.py --from-cache # 复用上次缓存（不再调用模型）
"""

from __future__ import annotations

import dataclasses
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, ".")

from core import analogue_llm  # noqa: E402
from core.config import api_key_from_secrets, llm_provider, model_name  # noqa: E402

OUT = Path("reports") / "analogue_llm.md"
CACHE = Path("reports") / "analogue_llm.json"


def load_cache() -> list[analogue_llm.Row] | None:
    if not CACHE.exists():
        return None
    raw = json.loads(CACHE.read_text(encoding="utf-8"))
    return [analogue_llm.Row(**item) for item in raw]


def save_cache(rows: list[analogue_llm.Row]) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(
        json.dumps([dataclasses.asdict(row) for row in rows], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    if "--from-cache" in sys.argv:
        rows = load_cache()
        if not rows:
            print("没有缓存，先跑一次完整验收")
            return
        print(f"复用缓存：{CACHE}")
    else:
        key = api_key_from_secrets().strip()
        if not key or "粘贴" in key:
            print("未配置 API key，请先编辑 .streamlit/secrets.toml")
            return
        repeat = 1
        if "--repeat" in sys.argv:
            repeat = max(1, int(sys.argv[sys.argv.index("--repeat") + 1]))
        print(f"每例重复 {repeat} 次取多数票" + ("（约 25 分钟）" if repeat >= 3 else ""))
        rows = analogue_llm.run(key, repeat=repeat)
        if "--limit" in sys.argv:
            rows = rows[: int(sys.argv[sys.argv.index("--limit") + 1])]
        save_cache(rows)

    summary = analogue_llm.summarize(rows)
    markdown = analogue_llm.to_markdown(rows, summary, f"{llm_provider()} / {model_name()}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(
        markdown + f"\n生成时间：{datetime.now():%Y-%m-%d %H:%M}（本文件由脚本生成，勿手改）\n",
        encoding="utf-8",
    )

    print(f"案例数 {summary['cases']}（可评分 {summary['scored']}）")
    print(
        f"条件两项全对 {summary['conditions_exact']:.0%}"
        f"（两项均作答的样本占 {summary['fully_answered']:.0%}）"
    )
    for name, value in summary["per_field"].items():
        print(
            f"  {name:<6} 一致 {value:>4.0%}   基线 {summary['baseline'][name]:>4.0%}"
            f"   提升 {summary['lift'][name]:>+4.0%}   作答 {summary['answered'][name]:>4.0%}"
            f"   稳定 {summary['stability'][name]:>4.0%}"
        )
    print(
        f"最近邻 严格一致 {summary['nearest']:.0%}"
        f"   答案稳定 {summary['nearest_stability']:.0%}"
    )
    print(f"最近邻 同类命中：代码 {summary['code_class']:.0%} / 模型 {summary['llm_class']:.0%}")
    if summary["errors"]:
        print("失败：", "、".join(summary["errors"]))
    print(f"报告已写入 {OUT}")


if __name__ == "__main__":
    main()
