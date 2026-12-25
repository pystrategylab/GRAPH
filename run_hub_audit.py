"""多指标战略枢纽审计入口（支持 1973 / 1979 与对照）。

    python run_hub_audit.py                  # 打印 1973 审计
    python run_hub_audit.py --write          # 写 reports/hub_audit_1973.md
    python run_hub_audit.py --year 1979 --write  # 写 reports/hub_audit_1979.md（含 1973 对照）
    python run_hub_audit.py --all --write    # 同时写 1973 与 1979 两份报告
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, ".")

from core import hub_audit

REPORT_1973 = Path("reports") / "hub_audit_1973.md"
REPORT_1979 = Path("reports") / "hub_audit_1979.md"


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="多指标战略枢纽审计（1973 / 1979）")
    parser.add_argument("--year", choices=("1973", "1979"), default="1973")
    parser.add_argument("--all", action="store_true", help="同时生成 1973 与 1979 报告")
    parser.add_argument("--write", action="store_true", help="写入 reports/hub_audit_*.md")
    args = parser.parse_args(argv)

    targets = [("1973", REPORT_1973, hub_audit.report_text), ("1979", REPORT_1979, hub_audit.report_text_1979)]
    chosen = targets if args.all else [t for t in targets if t[0] == args.year]
    for _, path, builder in chosen:
        text = builder()
        if args.write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"written: {path}")
        else:
            print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
