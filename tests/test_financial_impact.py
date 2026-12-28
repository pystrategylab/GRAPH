"""测试参数血统客观率审计、财报 CSV 公式反推与财务可核算影响账本。"""

from __future__ import annotations

import unittest

from core import cards as card_store
from core import financial_impact as fin_mod
from core import supply_chain as sc_mod
from core import trade_data
from core.engine import StrategicSandboxModel
from core.profiles import PROFILES


class TestFinancialImpactAndProvenance(unittest.TestCase):
    def test_derive_firm_params_from_financials_exact_formulas(self) -> None:
        csv_text = (
            "id,label,annual_revenue_usd_bn,cogs_usd_bn,depreciation_usd_bn,fixed_opex_usd_bn,"
            "cash_usd_bn,total_assets_usd_bn,total_equity_usd_bn,inventory_usd_bn\n"
            "TSMC,台积电,90.0,40.0,18.0,10.0,60.0,180.0,120.0,10.0\n"
        )
        parsed = fin_mod.parse_firm_financials_csv(csv_text)
        self.assertIn("TSMC", parsed)
        d = parsed["TSMC"]
        # gross_margin = (90 - 40) / 90 = 0.5556
        self.assertAlmostEqual(d["gross_margin"], 0.5556, places=3)
        # fixed_cost_share = (18 + 10) / (40 + 10) = 0.56
        self.assertAlmostEqual(d["fixed_cost_share"], 0.56, places=3)
        # asset_multiplier = 180 / 120 = 1.50
        self.assertAlmostEqual(d["asset_multiplier"], 1.50, places=2)
        # stock_days = 365 * 10 / 40 = 91
        self.assertEqual(d["stock_days"], 91)
        self.assertIn("fixed_cost_share", d["_derived_fields"])
        self.assertIn("stock_days", d["_derived_fields"])

    def test_provenance_flags_ungrounded_high_fixed_cost(self) -> None:
        graph_ungrounded = {
            "nodes": [
                {"id": "A", "label": "重化工样本", "gdp_usd_tn": 4.0, "fixed_cost_share": 0.62, "control": 40},
            ]
        }
        prov1 = fin_mod.audit_provenance(graph_ungrounded)
        self.assertTrue(any("fixed_cost_share=0.62" in w for w in prov1.warnings))

        graph_derived = {
            "nodes": [
                {
                    "id": "A",
                    "label": "财报反推样本",
                    "annual_revenue_usd_bn": 90.0,
                    "depreciation_usd_bn": 18.0,
                    "fixed_opex_usd_bn": 10.0,
                    "fixed_cost_share": 0.56,
                    "_derived_fields": ["fixed_cost_share"],
                },
            ]
        }
        prov2 = fin_mod.audit_provenance(graph_derived)
        self.assertEqual(prov2.warnings, ())
        self.assertGreaterEqual(prov2.derived_count, 1)

    def test_enterprise_supply_chain_financial_impact_ledger(self) -> None:
        matrix = sc_mod.load_supply_chain("ai_datacenter_gpu_2025")
        payload, audit = sc_mod.build_card_from_supply_chain(matrix, shock_mode="supply_disruption")
        self.assertEqual(audit["validation_errors"], [])
        card = card_store._card_from_payload(payload, None, (), ())
        graph_data = card_store.as_sandbox_data(card, PROFILES["micro"])
        model = StrategicSandboxModel(
            graph_data,
            PROFILES["micro"],
            shock_target=card.epicenter,
            seed=0,
            transmission_key="expectation",
            step_days=card.step_days,
            feedback_cascade=True,
        )
        model.run(card.steps)
        dmg = model.damage_report()

        prov = fin_mod.audit_provenance(graph_data, calibration=graph_data.get("calibration"))
        self.assertGreater(prov.grounding_pct, 55.0)

        fin = fin_mod.compute_financial_impact(
            graph_data, dmg, epicenter=card.epicenter, card_label=card.label, is_micro=True
        )
        self.assertGreater(fin.anchored_nodes, 0)
        self.assertGreater(fin.total_rev_at_risk_usd_bn, 0.0)
        self.assertGreater(fin.total_ebit_at_risk_usd_bn, 0.0)
        # 震中严守分账：必须标记 is_epicenter=True
        epi_rows = [r for r in fin.rows if r.is_epicenter]
        self.assertEqual(len(epi_rows), 1)
        self.assertEqual(epi_rows[0].id, card.epicenter)

        md = fin_mod.format_finance_and_provenance_markdown(prov, fin)
        self.assertIn("综合客观锚定率", md)
        self.assertIn("营收影响区间", md)
        # 财务口径审计：低毛利代工企业（富士康）EBIT 挤压不应被错误放大到营收损失的 50%+
        fox_rows = [r for r in fin.rows if r.id == "FOXCONN"]
        self.assertEqual(len(fox_rows), 1)
        self.assertLess(fox_rows[0].ebit_hit_base_usd_bn, fox_rows[0].rev_hit_base_usd_bn * 0.30)

    def test_parse_trade_csv_text_and_calibration(self) -> None:
        csv_text = "exporter,importer,value_usd_bn,note\nUSA,NLD,12.5,LNG\nNLD,DEU,14.2,Pipe\nUSA,JPN,9.1,Spot\n"
        m = trade_data.parse_trade_csv_text(csv_text, name="demo_lng")
        payload, audit = trade_data.build_card_from_trade(m, epicenter="USA", shock_mode="export_control")
        self.assertEqual(audit["validation_errors"], [])
        self.assertIn("calibration", payload)
        self.assertIn("gdp_usd_tn", payload["calibration"]["sourced"])


if __name__ == "__main__":
    unittest.main()
