"""对象脆弱性与防御性暴露分析入口。

用法：
    # 1) 跨全库扫描单个主体的全部历史与情景暴露雷达
    python run_exposure.py --actor USA
    python run_exposure.py --actor RUS --allow-draft

    # 2) 单卡深度弱点解剖（通道归因 + 依赖边消融 + 参数悬崖扫频 + 角色匹配锚点）
    python run_exposure.py --card 2026_iran_sanctions_relief --actor RUS --allow-draft
    python run_exposure.py --card 2026_critical_minerals_controls --actor USA --allow-draft
    python run_exposure.py --card 2026_iran_sanctions_relief --actor SAU --out reports/exposure_sau.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, ".")

from core import exposure


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 对象防御性暴露与弱点解剖引擎")
    parser.add_argument("--actor", required=True, help="目标主体 ID（如 USA / CHN / RUS / SAU / JPN）")
    parser.add_argument("--card", default="", help="可选：指定单张卡片做深度依赖边消融与参数悬崖解剖")
    parser.add_argument("--model", default="expectation", help="传导模型（默认 expectation）")
    parser.add_argument("--allow-draft", action="store_true", help="显式放行情景/草稿卡名次（仅供压力测试）")
    parser.add_argument("--historical-only", action="store_true", help="跨库模式仅扫描已签核历史卡")
    parser.add_argument("--no-robust", action="store_true", help="跳过 5 模型锚点稳健性检查（更快）")
    parser.add_argument("--out", default="", help="将 Markdown 报告写入指定路径")
    args = parser.parse_args(argv)

    if args.card:
        diag = exposure.diagnose_target(
            args.card,
            args.actor,
            model_key=args.model,
            allow_fact=args.allow_draft,
            check_robust=not args.no_robust,
        )
        md = exposure.format_diagnosis_markdown(diag)
    else:
        prof = exposure.profile_actor(
            args.actor,
            model_key=args.model,
            include_scenarios=not args.historical_only,
            allow_fact=args.allow_draft,
            check_robust=not args.no_robust,
        )
        md = exposure.format_profile_markdown(prof)

    print(md)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
