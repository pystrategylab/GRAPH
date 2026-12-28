"""GRAPH 纵横命令行：参数血统客观率审计 + 财务可核算影响账本（营收 / EBIT / 现金跑道 / 时间窗）。

用法：
    python -m core.cli finance --card 2027_us_eu_lng_tariff_leverage
    python -m core.cli finance --supply ai_compute_chain --mode supply_disruption
    python -m core.cli finance --supply ai_compute_chain --financials my_firms.csv --out report.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core import cards as card_store
from core import cases as case_mod
from core import financial_impact as fin_mod
from core import supply_chain as sc_mod
from core.engine import StrategicSandboxModel
from core.profiles import PROFILES


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="参数血统客观率审计与财务可核算影响账本")
    parser.add_argument("--card", default="", help="已有卡片 key（支持宏观/企业草稿与史料卡）")
    parser.add_argument("--supply", default="", help="从内置企业供应链矩阵或本地 CSV 直接编译并核算")
    parser.add_argument("--mode", default="", help="企业供应链冲击模式（supply_disruption/credit_crunch/customer_churn/regulatory_squeeze）")
    parser.add_argument("--financials", default="", help="可选：上市公司财报明细 CSV，用会计公式自动反推 fixed_cost_share/stock_days/杠杆")
    parser.add_argument("--epicenter", default="", help="可选：覆盖震中节点 ID")
    parser.add_argument("--out", default="", help="可选：输出 Markdown 文件路径")
    args = parser.parse_args(argv)

    if not args.card and not args.supply:
        parser.error("请指定 --card <卡片key> 或 --supply <供应链矩阵或CSV>")

    firm_overrides = None
    if args.financials:
        csv_text = Path(args.financials).read_text(encoding="utf-8-sig")
        firm_overrides = fin_mod.parse_firm_financials_csv(csv_text)

    if args.supply:
        matrix = sc_mod.load_supply_chain(args.supply)
        payload, audit = sc_mod.build_card_from_supply_chain(
            matrix,
            epicenter=args.epicenter,
            shock_mode=args.mode,
            firm_overrides=firm_overrides,
        )
        card = card_store._card_from_payload(
            payload, None, tuple(audit["validation_errors"]), tuple(audit["validation_warnings"])
        )
        profile = PROFILES["micro"]
        graph_data = card_store.as_sandbox_data(card, profile)
        epi = args.epicenter or card.epicenter
        steps, step_days = card.steps, card.step_days
        label = card.label
        is_micro = True
    else:
        all_cards, _ = card_store.load_cards(include_draft=True)
        card = next((c for c in all_cards if c.key == args.card), None)
        if card is None:
            print(f"找不到卡片：{args.card}", file=sys.stderr)
            return 2
        profile = card.profile
        graph_data = card_store.as_sandbox_data(card, profile)
        if firm_overrides:
            for node in graph_data.get("nodes") or []:
                ov = firm_overrides.get(str(node.get("id") or "").upper())
                if ov:
                    node.update(ov)
        epi = args.epicenter or card.epicenter
        steps, step_days = card.steps, card.step_days
        label = card.label
        is_micro = not profile.country_scale

    model = StrategicSandboxModel(
        graph_data,
        profile,
        shock_target=epi,
        seed=0,
        transmission_key="expectation",
        step_days=step_days,
        feedback_cascade=True,
    )
    model.run(steps)
    dmg_rows = model.damage_report()

    prov = fin_mod.audit_provenance(graph_data, calibration=graph_data.get("calibration"))
    fin = fin_mod.compute_financial_impact(
        graph_data,
        dmg_rows,
        epicenter=epi,
        card_label=label,
        is_micro=is_micro,
        export_loss_entries=graph_data.get("export_loss"),
    )
    md = fin_mod.format_finance_and_provenance_markdown(prov, fin)
    print(md)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(md, encoding="utf-8")
        print(f"\n已写入：{out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
