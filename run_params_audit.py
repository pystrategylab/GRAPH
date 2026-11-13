"""生成参数审计报告。

用法：
    python run_params_audit.py --out reports/parameters.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from core import backtest as bt
from core import params_audit


def main() -> None:
    parser = argparse.ArgumentParser(description="审计生产路径上的传导参数")
    parser.add_argument("--out", default="reports/parameters.md", help="输出报告路径")
    args = parser.parse_args()

    rows = params_audit.audit()
    fields = params_audit.audit_fields()
    buffers = params_audit.buffer_coverage()
    band = params_audit.severity_band()
    cases = len(bt.load_cases())
    markdown = params_audit.format_markdown(rows, cases)
    markdown += "\n---\n\n" + params_audit.format_fields_markdown(fields, cases)
    markdown += "\n---\n\n" + params_audit.format_buffer_markdown(buffers, cases)
    markdown += "\n---\n\n" + params_audit.format_band_markdown(band)

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markdown, encoding="utf-8")

    for row in rows:
        print(
            f"{row['name']:<22}{row['value']:>9.4g}  读取 {row['reads']:>2}  "
            f"{params_audit.VERDICT_TEXT[row['verdict']]}"
        )
    print()
    for row in fields:
        print(
            f"{row['name']:<26}案例 {row['cases']:>2}  节点 {row['present']:>3}  "
            f"{row['worst']:>6.1f}pp  {params_audit.VERDICT_TEXT[row['verdict']]}"
        )
    print(f"\n报告已写入 {target}")


if __name__ == "__main__":
    main()
