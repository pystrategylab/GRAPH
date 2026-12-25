"""多方策略博弈与动态选边均衡命令行入口。

用法：
    python run_game.py --card 2026_secondary_financial_sanctions --target RUS --swings TUR,UAE,IND
    python run_game.py --card 2026_bis_remote_compute_rule --target CHN
    python run_game.py --card 2026_iran_sanctions_relief --target RUS --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")

from core import game_theory


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 多方策略博弈与动态选边均衡引擎")
    parser.add_argument("--card", required=True, help="场景卡 key")
    parser.add_argument("--initiator", default="", help="可选：发起方 ID（默认卡片震中）")
    parser.add_argument("--target", default="", help="可选：受压方 ID（默认受损最重主体）")
    parser.add_argument("--swings", default="", help="可选：逗号分隔的第三方摇摆主体 ID（如 TUR,UAE,IND）")
    parser.add_argument("--max-swings", type=int, default=2, help="自动识别摇摆方上限（默认 2，最多 3）")
    parser.add_argument("--enforcement", type=float, default=0.8, help="次级制裁威慑强度 0-1（默认 0.8）")
    parser.add_argument("--model", default="expectation", help="传导模型（默认 expectation）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 摘要")
    parser.add_argument("--out", default="", help="将 Markdown 报告写入指定路径")
    args = parser.parse_args(argv)

    swings = [s.strip() for s in args.swings.split(",") if s.strip()] if args.swings else None
    weights = game_theory.UtilityWeights(secondary_enforcement_strength=max(0.0, min(1.0, args.enforcement)))
    analysis = game_theory.analyze_card_game(
        args.card,
        initiator=args.initiator,
        target=args.target,
        swing_actors=swings,
        max_swings=args.max_swings,
        model_key=args.model,
        weights=weights,
    )

    if args.json:
        print(json.dumps(game_theory.to_context_dict(analysis), ensure_ascii=False, indent=2))
        return 0

    md = game_theory.format_markdown(analysis)
    print(md)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
