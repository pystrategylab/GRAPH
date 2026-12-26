"""连环多回合状态继承兵棋 CLI。

用法：
    python run_campaign.py --cards 2026_us_s6088_ecma_chip_act 2026_us_s6088_rare_earth_counterstrike
    python run_campaign.py --cards 2026_us_s6088_ecma_chip_act 2026_us_s6088_rare_earth_counterstrike --decay 0.5 --out reports/campaign.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core import multi_round


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="GRAPH 纵横连环多回合状态继承兵棋")
    parser.add_argument(
        "--cards",
        nargs="+",
        required=True,
        help="按回合顺序排列的 2 张及以上情景卡 key",
    )
    parser.add_argument(
        "--decay",
        type=float,
        default=0.50,
        help="回合间状态继承系数（0.0~1.0，默认 0.50）",
    )
    parser.add_argument("--model", default="expectation", help="传导模型，默认 expectation")
    parser.add_argument("--title", default="", help="自定义战情标题")
    parser.add_argument("--out", default="", help="可选：写入 Markdown 报告路径")
    args = parser.parse_args(argv)

    rep = multi_round.run_campaign(
        args.cards,
        carryover_decay=args.decay,
        model_key=args.model,
        title=args.title,
    )
    md = multi_round.format_markdown(rep)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"已写入：{out_path}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
