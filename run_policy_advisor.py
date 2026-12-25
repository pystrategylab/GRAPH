"""攻防双向政策参谋命令行入口（历史可迁移教训 + 攻防杠杆 + 两轮博弈矩阵）。

用法：
    python run_policy_advisor.py --card 2026_iran_sanctions_relief --target RUS --allow-draft
    python run_policy_advisor.py --card 2026_bis_remote_compute_rule --stance both --allow-draft
    python run_policy_advisor.py --card 2026_critical_minerals_controls --target JPN --stance defensive --allow-draft
    python run_policy_advisor.py --card 2026_iran_sanctions_relief --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")

from core import policy_advisor


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 攻防双向政策参谋（两轮博弈矩阵 + 历史教训）")
    parser.add_argument("--card", required=True, help="目标场景卡 key")
    parser.add_argument("--initiator", default="", help="可选：发起/施压主体 ID（默认取卡片震中）")
    parser.add_argument("--target", default="", help="可选：焦点受压主体 ID（默认取受损最重节点）")
    parser.add_argument(
        "--stance",
        choices=("both", "offensive", "defensive"),
        default="both",
        help="参谋视角：both（默认攻防双视角）/ offensive / defensive",
    )
    parser.add_argument("--model", default="expectation", help="传导模型（默认 expectation）")
    parser.add_argument("--allow-draft", action="store_true", help="显式放行草稿/情景卡名次（供政策推演启发）")
    parser.add_argument("--no-feedback", action="store_true", help="关闭定向反向需求回流级联（退回单向传导对照）")
    parser.add_argument("--no-robust", action="store_true", help="跳过 5 模型锚点稳健性检查（更快）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 摘要")
    parser.add_argument("--out", default="", help="将 Markdown 简报写入指定路径")
    args = parser.parse_args(argv)

    brief = policy_advisor.advise_policy(
        args.card,
        initiator=args.initiator,
        target=args.target,
        stance=args.stance,
        model_key=args.model,
        allow_fact=args.allow_draft,
        check_robust=not args.no_robust,
        feedback_cascade=not args.no_feedback,
    )
    if args.json:
        print(json.dumps(policy_advisor.to_context_dict(brief), ensure_ascii=False, indent=2))
        return 0

    md = policy_advisor.format_markdown(brief)
    print(md)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
