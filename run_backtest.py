"""历史回测命令行入口。

    python run_backtest.py                # 跑全部基准案例，打印并生成报告
    python run_backtest.py --case 1973_oil_crisis
    python run_backtest.py --seeds 7,42,2024 --out reports/backtest.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.backtest import format_markdown, format_text, load_cases, run


def main() -> None:
    # Windows 控制台默认 GBK，中文报告会乱码
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 传导机制历史回测")
    parser.add_argument("--case", default="", help="只跑指定案例 key（默认全部）")
    parser.add_argument("--seeds", default="7,42,2024", help="逗号分隔的随机种子")
    parser.add_argument("--out", default="reports/backtest.md", help="输出报告路径")
    args = parser.parse_args()

    cases = load_cases()
    if not cases:
        raise SystemExit("未找到基准案例（benchmarks/*.json）。")
    if args.case:
        cases = [case for case in cases if case.key == args.case]
        if not cases:
            raise SystemExit(f"没有匹配的案例：{args.case}")

    seeds = tuple(int(item) for item in args.seeds.split(",") if item.strip())
    report = run(cases, seeds=seeds)

    print(format_text(report))

    out_path = Path(args.out)
    if args.case:
        out_path = out_path.with_name(f"backtest_{args.case}.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(format_markdown(report), encoding="utf-8")
    print(f"报告已写入 {out_path}")


if __name__ == "__main__":
    main()
