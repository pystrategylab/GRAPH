"""参数扰动稳健性与误差带审计 CLI（±20% Monte Carlo Sensitivity）。

用法：
    python run_sensitivity.py --card 2026_us_s6088_ecma_chip_act --target CHN --initiator USA
    python run_sensitivity.py --card 2026_us_s6088_ecma_chip_act --pct 0.20 --draws 36 --out reports/sens.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core import sensitivity


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="GRAPH 纵横参数扰动稳健性体检（±20% 误差带）")
    parser.add_argument("--card", required=True, help="情景卡 key")
    parser.add_argument("--target", default="", help="可选：焦点受压节点 ID（用于防御护盾抗扰动抽检）")
    parser.add_argument("--initiator", default="", help="可选：发起方节点 ID")
    parser.add_argument("--pct", type=float, default=0.20, help="参数扰动幅度（默认 0.20 = ±20%）")
    parser.add_argument("--draws", type=int, default=36, help="扰动采样次数（默认 36）")
    parser.add_argument("--seed", type=int, default=42, help="可复现随机种子（默认 42）")
    parser.add_argument("--no-policy", action="store_true", help="跳过防御政策杠杆抽检")
    parser.add_argument("--out", default="", help="可选：写入 Markdown 报告路径")
    args = parser.parse_args(argv)

    rep = sensitivity.audit_sensitivity(
        args.card,
        perturbation=args.pct,
        n_draws=args.draws,
        seed=args.seed,
        target=args.target,
        initiator=args.initiator,
        check_policy=not args.no_policy,
    )
    md = sensitivity.format_markdown(rep)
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
