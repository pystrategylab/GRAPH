"""历史回测命令行入口。

    python run_backtest.py                # 跑全部基准案例，打印并生成报告
    python run_backtest.py --case 1973_oil_crisis
    python run_backtest.py --seeds 7,42,2024 --out reports/backtest.md   # 临时换小样本（更快，但噪声大）

默认种子集是 ``backtest.DEFAULT_SEEDS``（30 个）。不传 ``--seeds`` 就用它——
把默认值写死在这支 CLI 里，会让「扩种子」那次改动在命令行路径上静默失效。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.backtest import DEFAULT_SEEDS, format_markdown, format_text, load_cases, run


def main() -> None:
    # Windows 控制台默认 GBK，中文报告会乱码
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    #: 启动就报「能不能写」：只读属性会让所有改动静默失效（2026-11-29 踩过三轮），
    #: 那一行提示比事后排查便宜得多。
    from core import preflight

    preflight.require_writable()

    parser = argparse.ArgumentParser(description="GRAPH 传导机制历史回测")
    parser.add_argument("--case", default="", help="只跑指定案例 key（默认全部）")
    parser.add_argument(
        "--seeds",
        default="",
        help=f"逗号分隔的随机种子（默认 {len(DEFAULT_SEEDS)} 个：{DEFAULT_SEEDS[:3]}…）",
    )
    parser.add_argument("--out", default="reports/backtest.md", help="输出报告路径")
    parser.add_argument(
        "--holdout-from",
        type=int,
        default=2018,
        help="时间切分线：事件年份 ≥ 此值的案例进留出集（默认 2018；0 表示不做切分）",
    )
    args = parser.parse_args()

    cases = load_cases()
    if not cases:
        raise SystemExit("未找到基准案例（benchmarks/*.json）。")
    if args.case:
        cases = [case for case in cases if case.key == args.case]
        if not cases:
            raise SystemExit(f"没有匹配的案例：{args.case}")

    seeds = (
        tuple(int(item) for item in args.seeds.split(",") if item.strip())
        if args.seeds.strip()
        else DEFAULT_SEEDS
    )
    report = run(cases, seeds=seeds, holdout_from=args.holdout_from or None)

    print(format_text(report))

    out_path = Path(args.out)
    if args.case:
        out_path = out_path.with_name(f"backtest_{args.case}.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(format_markdown(report), encoding="utf-8")
    print(f"报告已写入 {out_path}")


if __name__ == "__main__":
    main()
