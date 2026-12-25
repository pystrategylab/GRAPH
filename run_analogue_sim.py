"""历史同构推演命令行入口：同构定位 → 先验体检 → 基准/先验双分支推演 → 四道判据。

用法：
    python run_analogue_sim.py --card 1973_oil_crisis
    python run_analogue_sim.py --card 2026_hormuz_closure --model expectation --allow-draft
    python run_analogue_sim.py --card 2011_thai_flood --json
    python run_analogue_sim.py --card 2011_thai_flood --out reports/analogue_sim_2011_thai_flood.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")

from core import analogue_sim, cards as card_store


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 以历史同构为基础的四段式推演简报")
    parser.add_argument("--card", default="2026_hormuz_closure", help="目标卡片 key")
    parser.add_argument("--model", default="expectation", help="传导模型（默认 expectation）")
    parser.add_argument("--allow-draft", action="store_true", help="显式放行草稿/情景卡名次（仅供对照）")
    parser.add_argument("--actor", default="", help="可选：标注指定主体在各历史锚点中的角色")
    parser.add_argument("--no-robust", action="store_true", help="跳过 5 模型锚点稳健性检查（更快）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结构化摘要")
    parser.add_argument("--out", default="", help="将 Markdown 报告写入指定路径")
    parser.add_argument("--list", action="store_true", help="列出全部可用卡片 key")
    args = parser.parse_args(argv)

    if args.list:
        cards, _ = card_store.load_cards(include_draft=True)
        for card in cards:
            print(f"{card.key:<34}{card.status:<10}{card.label}")
        return 0

    report = analogue_sim.run_analogue_simulation(
        args.card,
        model_key=args.model,
        allow_fact=args.allow_draft,
        check_robust=not args.no_robust,
        actor=args.actor,
    )
    if args.json:
        print(json.dumps(analogue_sim.to_context_dict(report), ensure_ascii=False, indent=2))
        return 0

    md = analogue_sim.format_markdown(report)
    print(md)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
