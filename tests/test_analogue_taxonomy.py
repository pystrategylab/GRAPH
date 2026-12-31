"""同构工具词表归并、多工具兜底、经验分层排序与情景卡分类回归测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import analogue, analogue_sim, cards, lessons


class TestAnalogueTaxonomyAndLessons(unittest.TestCase):
    def test_instrument_family_aliases(self) -> None:
        self.assertEqual(analogue.instrument_family("tariff"), "trade_restriction")
        self.assertEqual(analogue.instrument_family("quota"), "trade_restriction")
        self.assertEqual(analogue.instrument_family("sanction"), "financial_sanction")
        self.assertEqual(analogue.instrument_family("sanctions"), "financial_sanction")
        self.assertEqual(analogue.instrument_family("military_strike"), "blockade")
        self.assertEqual(analogue.instrument_family("naval_blockade"), "blockade")

    def test_candidate_pool_falls_back_to_secondary_instruments(self) -> None:
        historical = [
            fp
            for fp in analogue.fingerprints(include_scenario=False)
            if analogue.is_historical(fp)
        ]
        synthetic = analogue.Fingerprint(
            key="_test_synthetic_compound",
            label="synthetic compound geo card",
            shock_type="access",
            values={
                "price_share": 0.0,
                "conflict_share": 0.0,
                "regulatory_share": 0.0,
                "buffer": 0.25,
                "substitute_rate": 0.2,
            },
            phenomenon="航运通道",
            instrument="unregistered_custom_tool",
            instruments=("unregistered_custom_tool", "blockade", "financial_sanction"),
            draft=True,
        )
        pool, used_instrument = analogue._candidate_pool(synthetic, historical)
        self.assertTrue(used_instrument)
        self.assertGreaterEqual(len(pool), 5)
        fams = {analogue.instrument_family(fp.instrument) for fp in pool}
        self.assertTrue({"blockade", "financial_sanction"} & fams)

    def test_recent_scenario_cards_have_zero_non_draft_warnings(self) -> None:
        recent_keys = [
            "2026_us_cuba_havana_strike_blockade",
            "2027_us_cuba_phase2_escalation",
            "2026_memory_hbm_surge_300pct",
            "2028_memory_cycle_reversal_glut",
            "2026_ai_cyber_bank_direct_attack",
            "2027_cyber_budget_audit_receivables",
            "2027_nev_subsidy_ice_exit",
            "2028_solid_state_tech_replacement",
        ]
        all_cards, errs = cards.load_cards(include_draft=True)
        self.assertEqual(errs, [])
        by_key = {c.key: c for c in all_cards}
        for key in recent_keys:
            card = by_key[key]
            self.assertEqual(list(card.errors), [], f"{key} has schema errors: {card.errors}")
            non_draft = [w for w in card.warnings if "草稿" not in w]
            self.assertEqual(non_draft, [], f"{key} has non-draft warnings: {non_draft}")

    def test_us_cuba_cards_join_blockade_pool_and_lessons(self) -> None:
        all_cards, _ = cards.load_cards(include_draft=True)
        by_key = {c.key: c for c in all_cards}
        for key in ("2026_us_cuba_havana_strike_blockade", "2027_us_cuba_phase2_escalation"):
            card = by_key[key]
            self.assertEqual(cards.card_topic(card), "地缘博弈")

            rep = analogue_sim.run_analogue_simulation(card)
            self.assertGreaterEqual(rep.pool_n, 5)
            self.assertFalse(rep.thin_pool)
            self.assertGreaterEqual(len(rep.credible_anchors), 3)
            self.assertTrue(
                all(analogue.instrument_family(a.instrument) == "blockade" for a in rep.anchors)
            )

            usable = [item for item in lessons.transferable_lessons(card) if item.usable]
            self.assertGreaterEqual(len(usable), 3)
            top_sources = {item.source_key for item in usable[:5]}
            self.assertTrue(
                top_sources & {"2024_panama_drought", "2023_red_sea_shipping", "1984_tanker_war"},
                f"Expected blockade lessons at top, got {top_sources}",
            )
            # 金融紧缩回退卡不得反超同工具封锁卡排到首位
            self.assertNotIn(
                usable[0].source_key,
                {"2022_fed_hike_em_squeeze", "1997_asian_financial_crisis"},
            )


if __name__ == "__main__":
    unittest.main()
