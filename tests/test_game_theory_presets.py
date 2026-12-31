"""测试多方博弈效用权重预设、执法成本倍率与性格稳健性扫描。"""

from __future__ import annotations

import unittest

from core import cards as card_store
from core import game_theory as gt
from core.profiles import PROFILES


class TestGameTheoryPresets(unittest.TestCase):
    def test_presets_construct_expected_weights(self) -> None:
        self.assertEqual(set(gt.UTILITY_PRESETS.keys()), {"neutral", "hawk", "pragmatic", "hardline_target"})
        w_n = gt.preset_weights("neutral", secondary_enforcement_strength=0.6)
        self.assertAlmostEqual(w_n.ini_blowback, 0.8)
        self.assertAlmostEqual(w_n.ini_collateral, 0.35)
        self.assertAlmostEqual(w_n.tgt_retaliate, 0.4)
        self.assertAlmostEqual(w_n.secondary_enforcement_strength, 0.6)

        w_h = gt.preset_weights("hawk")
        self.assertLess(w_h.ini_blowback, w_n.ini_blowback)
        self.assertLess(w_h.ini_collateral, w_n.ini_collateral)

        w_p = gt.preset_weights("pragmatic")
        self.assertGreater(w_p.ini_blowback, w_n.ini_blowback)
        self.assertGreater(w_p.ini_collateral, w_n.ini_collateral)

    def test_enforce_cost_scale_zero_affects_secondary_enforce_utility(self) -> None:
        card = gt._resolve_card("2027_us_eu_lng_tariff_leverage")
        prof = PROFILES[card.profile_key]
        gdata = card_store.as_sandbox_data(card, prof)

        swings = (("QAT_NOR", "arbitrage"), ("CHN_GAS", "arbitrage"), ("EU_GREEN", "arbitrage"))
        w1 = gt.UtilityWeights(ini_blowback=0.3, ini_collateral=0.1, ini_enforce_cost_scale=1.0)
        w0 = gt.UtilityWeights(ini_blowback=0.3, ini_collateral=0.1, ini_enforce_cost_scale=0.0)

        o1 = gt._evaluate_profile(
            gdata, prof, epicenter=card.epicenter, initiator="US_LNG", target="DEU_IND",
            ini_move="secondary_enforce", tgt_move="shield", swing_choices=swings,
            steps=card.steps, step_days=card.step_days, model_key="expectation", weights=w1, card=card,
        )
        o0 = gt._evaluate_profile(
            gdata, prof, epicenter=card.epicenter, initiator="US_LNG", target="DEU_IND",
            ini_move="secondary_enforce", tgt_move="shield", swing_choices=swings,
            steps=card.steps, step_days=card.step_days, model_key="expectation", weights=w0, card=card,
        )
        # 3 个套利方执法成本 2.5 + 2.0 * 3 = 8.50，倍率清零后发起方得分严格多出 8.50
        self.assertAlmostEqual(o0.ini_utility - o1.ini_utility, 8.50, places=2)


if __name__ == "__main__":
    unittest.main()
