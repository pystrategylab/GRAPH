"""真实贸易数据多跳建图命令行入口（UN Comtrade / OECD TiVA / 自定义 CSV → 非星型草稿卡）。

用法：
    python run_trade_builder.py --list
    python run_trade_builder.py --matrix semiconductors_2024 --epicenter USA --mode export_control
    python run_trade_builder.py --matrix crude_oil_2024 --epicenter SAU --mode supply_disruption --write
    python run_trade_builder.py --csv path/to/comtrade.csv --epicenter USA --out cards/custom_trade.yaml
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, ".")

from core import trade_data


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 真实双边贸易数据 → 非星型多跳草稿卡编译器")
    parser.add_argument("--list", action="store_true", help="列出全部内置真实贸易流量矩阵")
    parser.add_argument("--matrix", default="", help="内置矩阵 key（如 semiconductors_2024 / crude_oil_2024 / critical_minerals_2024）")
    parser.add_argument("--csv", default="", help="自定义双边贸易 CSV 路径（含 exporter, importer, value_usd_bn）")
    parser.add_argument("--epicenter", default="", help="初始冲击源 ISO3 代码（留空取矩阵默认）")
    parser.add_argument(
        "--mode",
        choices=("export_control", "tariff", "supply_disruption", "financial_sanction"),
        default="export_control",
        help="冲击模式（默认 export_control）",
    )
    parser.add_argument("--top-actors", type=int, default=10, help="最多纳入的经济体数（默认 10）")
    parser.add_argument("--min-flow", type=float, default=3.0, help="最小双边流量阈值，十亿美元（默认 3.0）")
    parser.add_argument("--min-demand-share", type=float, default=0.12, help="生成反向 demand_loss 边的最小出口占比（默认 0.12）")
    parser.add_argument("--key", default="", help="可选：自定义输出卡片 key")
    parser.add_argument("--fetch-wb", action="store_true", help="显式联网从 World Bank API 刷新 GDP 与外储")
    parser.add_argument("--write", action="store_true", help="写入 cards/<key>.yaml（恒为 draft 状态）")
    parser.add_argument("--out", default="", help="将生成的卡片 YAML 写入指定路径")
    parser.add_argument("--json", action="store_true", help="输出构建审计摘要 JSON")
    args = parser.parse_args(argv)

    if args.list or (not args.matrix and not args.csv):
        rows = trade_data.list_matrices()
        print("内置双边贸易流量矩阵（data/trade_matrices/）：\n")
        for row in rows:
            print(
                f"  {row['key']:<26} {row['label']} | {row['flows']} 条流 | "
                f"默认震中={row['default_epicenter']} ({row['default_instrument']})"
            )
        return 0

    src = args.csv or args.matrix
    matrix = trade_data.load_trade_matrix(src)
    overrides = None
    if args.fetch_wb:
        isos = sorted({f.exporter for f in matrix.flows} | {f.importer for f in matrix.flows})
        overrides = trade_data.fetch_worldbank_macro(isos)

    payload, audit = trade_data.build_card_from_trade(
        matrix,
        epicenter=args.epicenter,
        shock_mode=args.mode,
        card_key=args.key,
        top_actors=args.top_actors,
        min_flow_usd_bn=args.min_flow,
        min_demand_share=args.min_demand_share,
        macro_overrides=overrides,
    )

    if args.json:
        print(json.dumps(audit, ensure_ascii=False, indent=2))
    else:
        print(f"# 贸易矩阵多跳建图完成｜{payload['label']}")
        print(f"- card_key: `{audit['card_key']}`（status=draft，绝不自动签核）")
        print(
            f"- 拓扑结构：{audit['nodes']} 节点 · {audit['forward_edges']} 条前向边 · "
            f"{audit['demand_loss_edges']} 条平行定向反向需求边（demand_loss） · "
            f"非星型={audit['is_non_star']}"
        )
        print(f"- 校验结果：errors={len(audit['validation_errors'])}，warnings={len(audit['validation_warnings'])}")
        if audit["validation_errors"]:
            for err in audit["validation_errors"]:
                print(f"  [ERROR] {err}")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
        print(f"已写入：{out_path}")
    elif args.write:
        saved = trade_data.save_trade_card(payload)
        print(f"已写入草稿卡片：{saved}")

    return 0 if not audit["validation_errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
