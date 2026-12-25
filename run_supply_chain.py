"""企业版真实供应链数据 → 非星型多跳草稿卡编译器 CLI。

用法：
    python run_supply_chain.py --list
    python run_supply_chain.py --matrix ai_datacenter_gpu_2025 --mode supply_disruption
    python run_supply_chain.py --matrix ev_battery_chain_2025 --mode credit_crunch --epicenter CATL
    python run_supply_chain.py --csv my_suppliers.csv --epicenter ACME --write
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core import cards as card_store
from core import supply_chain


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="企业版多跳供应链矩阵与 CSV 编译器")
    parser.add_argument("--list", action="store_true", help="列出全部内置企业供应链矩阵")
    parser.add_argument("--matrix", default="", help="内置供应链矩阵 key（如 ai_datacenter_gpu_2025）")
    parser.add_argument("--csv", default="", help="自定义企业供应商-客户 CSV 文件路径")
    parser.add_argument("--epicenter", default="", help="覆盖冲击震中企业 ID")
    parser.add_argument(
        "--mode",
        default="",
        choices=("", *supply_chain.VALID_SHOCK_MODES),
        help="冲击模式（supply_disruption / credit_crunch / customer_churn / regulatory_squeeze）",
    )
    parser.add_argument("--steps", type=int, default=6, help="仿真步数（默认 6）")
    parser.add_argument("--step-days", type=int, default=60, help="每步天数（默认 60）")
    parser.add_argument("--no-feedback", action="store_true", help="不自动生成反向大客户需求回流边")
    parser.add_argument("--write", action="store_true", help="将编译后的草稿卡写入 cards/ 目录")
    args = parser.parse_args(argv)

    if args.list or (not args.matrix and not args.csv):
        print("内置企业级多跳供应链矩阵（data/supply_chains/）：")
        for item in supply_chain.list_supply_chains():
            print(
                f"  - {item['key']:<32} | {item['label']} "
                f"(流量 {item['flows']} 条, 默认震中 {item['default_epicenter']}, 模式 {item['default_shock_mode']})"
            )
        return 0

    src = args.csv or args.matrix
    matrix = supply_chain.load_supply_chain(src)
    payload, audit = supply_chain.build_card_from_supply_chain(
        matrix,
        epicenter=args.epicenter,
        shock_mode=args.mode,
        steps=args.steps,
        step_days=args.step_days,
        include_feedback=not args.no_feedback,
    )
    print(f"[编译完成] {payload['key']} — {payload['label']}")
    print(
        f"  节点数={audit['actors']}｜前向边={audit['forward_edges']}｜"
        f"反向大客户回流边={audit['feedback_edges']}｜非星型={audit['is_non_star']}"
    )
    if audit["validation_errors"]:
        print(f"  [校验错误] {audit['validation_errors']}")
        return 1
    if audit["validation_warnings"]:
        print(f"  [校验提示] {len(audit['validation_warnings'])} 条")

    # 顺带打印财务健康体检摘要
    card_obj = card_store._card_from_payload(payload, None, (), ())
    graph = card_store.compile_graph(card_obj, card_obj.profile)
    print("\n企业财务与供应链健康体检：")
    for row in supply_chain.firm_health_table(graph):
        print(
            f"  {row['健康评级']} {row['企业']:<28} 跑道={row['现金跑道(天)']:<4}天 "
            f"杠杆={row['权益乘数(倍)']}x 刚性={row['固定成本率']} | {row['关键风险点']}"
        )

    if args.write:
        out_path = card_store.save_card(payload)
        print(f"\n已保存草稿卡：{Path(out_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
