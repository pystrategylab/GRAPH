"""企业战略咨询一键交付报告 CLI（Markdown + 商务可打印 PDF HTML）。

用法：
    python run_consulting.py --list
    python run_consulting.py --track outbound_tariff --client "XX机电出海董事会" --write
    python run_consulting.py --track payment_cash_crunch --target NIO --write
    python run_consulting.py --track big_customer_ipo --target LUXSHARE --write
    python run_consulting.py --csv my_erp.csv --target MY_CO --client "XX科技" --write
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core import consulting_kit, supply_chain

OUT_DIR = Path(__file__).resolve().parent / "reports" / "consulting"


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 企业版战略咨询交付报告一键生成器")
    parser.add_argument("--list", action="store_true", help="列出 5 大高客单价企业咨询赛道")
    parser.add_argument(
        "--track",
        default="outbound_tariff",
        choices=[t.key for t in consulting_kit.CONSULTING_TRACKS],
        help="咨询服务包赛道 key",
    )
    parser.add_argument("--card", default="", help="指定卡片 key（留空则使用所选赛道默认情景卡）")
    parser.add_argument("--csv", default="", help="客户自有 ERP/BOM CSV 路径（覆盖默认卡片）")
    parser.add_argument("--client", default="目标客户董事会", help="委托客户名称")
    parser.add_argument("--title", default="", help="自定义报告标题")
    parser.add_argument("--initiator", default="", help="施压源节点 ID")
    parser.add_argument("--target", default="", help="焦点标的节点 ID")
    parser.add_argument("--swings", default="", help="逗号分隔的摇摆第三方 ID")
    parser.add_argument("--write", action="store_true", help="将 .md 与 .html 报告写入 reports/consulting/")
    args = parser.parse_args(argv)

    if args.list:
        print("内置 5 大 B2B 高客单价战略咨询赛道：")
        for t in consulting_kit.CONSULTING_TRACKS:
            print(f"  - {t.key:<22} | {t.title}")
            print(f"      买单人：{t.buyer_persona} | 默认情景：{t.default_card} (焦点 {t.default_target})")
        return 0

    graph_data = None
    card_key = args.card
    if args.csv:
        mat = supply_chain.load_supply_chain(args.csv)
        payload, _ = supply_chain.build_card_from_supply_chain(mat)
        from core import cards as card_store, profiles

        card_obj = card_store._card_from_payload(payload, None, (), ())
        graph_data = card_store.compile_graph(card_obj, profiles.MICRO)
        card_key = ""

    swings = [s.strip().upper() for s in args.swings.split(",") if s.strip()] if args.swings else None
    rep = consulting_kit.generate_consulting_report(
        track_key=args.track,
        client_name=args.client,
        project_title=args.title,
        card_key=card_key,
        graph_data=graph_data,
        initiator=args.initiator,
        target=args.target,
        swing_actors=swings,
    )
    md_text = consulting_kit.format_markdown(rep)
    print(md_text)

    if args.write:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        stem = f"{rep.track_key}_{rep.target_id.lower()}_{rep.generated_date}"
        md_path = OUT_DIR / f"{stem}.md"
        html_path = OUT_DIR / f"{stem}.html"
        md_path.write_text(md_text, encoding="utf-8")
        html_path.write_text(consulting_kit.format_html(rep), encoding="utf-8")
        print(f"\n已导出咨询交付报告：\n  - Markdown: {md_path}\n  - 可打印 PDF HTML: {html_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
