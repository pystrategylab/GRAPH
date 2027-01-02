"""自给率锚定口径（self_sufficiency_caliber）与攻防护栏单元测试。"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import card_validation, cards, policy_advisor


def _minimal_payload(**actor_extra):
    return {
        "key": "test_ss_caliber_card",
        "label": "自给口径校验测试卡",
        "profile": "macro",
        "epicenter": "A",
        "steps": 6,
        "step_days": 30,
        "sources": ["Test source"],
        "actors": [
            {
                "id": "A",
                "label": "发起方",
                "power": 80,
                "control": 80,
                "evidence": ["S1"],
            },
            {
                "id": "B",
                "label": "受压方",
                "power": 40,
                "stock_days": 40,
                "self_sufficiency": 0.62,
                "evidence": ["S1"],
                **actor_extra,
            },
        ],
        "relations": [
            {
                "source": "A",
                "target": "B",
                "type": "sanction",
                "weight": 8,
                "buffer": "physical",
                "evidence": ["S1"],
            }
        ],
    }


def test_valid_and_invalid_self_sufficiency_caliber():
    errs, _ = card_validation.validate(_minimal_payload(self_sufficiency_caliber="kinetic_facility"))
    assert not errs, f"合法口径校验失败: {errs}"

    bad_errs, _ = card_validation.validate(_minimal_payload(self_sufficiency_caliber="made_up_caliber"))
    assert bad_errs
    assert any("self_sufficiency_caliber" in e for e in bad_errs)


def test_kinetic_facility_high_ss_emits_warning():
    errs, warns = card_validation.validate(
        _minimal_payload(self_sufficiency=0.88, self_sufficiency_caliber="kinetic_facility")
    )
    assert not errs, f"unexpected errors: {errs}"
    assert any("kinetic_facility" in w and "分母奇点" in w for w in warns)


def test_policy_advisor_kinetic_and_high_ss_guardrails():
    brief = policy_advisor.advise_policy("2027_us_israel_iran_true_alliance_strike", check_robust=False)
    ss_opts = [o for o in brief.defensive_options if o.key == "boost_self_sufficiency"]
    assert len(ss_opts) == 1
    assert "分散地下化与战时产能抢修" in ss_opts[0].label
    assert "0.62→0.7" in ss_opts[0].label
    assert any("kinetic_facility" in c for c in brief.cautions)

    # 验证高自给非动能节点的分母放大护栏（step=0.05, cap=0.90）
    all_cards, _ = cards.load_cards(include_draft=True)
    card = next(c for c in all_cards if c.key == "2027_us_israel_iran_true_alliance_strike")
    from core import cases

    case = cases.card_to_case(card)
    g_copy = copy.deepcopy(case.graph)
    for n in g_copy["nodes"]:
        if n["id"] == "IRN":
            n["self_sufficiency"] = 0.84
            n["self_sufficiency_caliber"] = "crude_oil"
    patched_case = cases.Case(**{**case.__dict__, "graph": g_copy})
    levers = policy_advisor._build_defensive_levers(patched_case, "IRN")
    ss_lever = next(l for l in levers if l[0] == "boost_self_sufficiency")
    assert "0.84→0.89" in ss_lever[1]
    assert "高自给分母放大护栏" in ss_lever[2]


if __name__ == "__main__":
    test_valid_and_invalid_self_sufficiency_caliber()
    test_kinetic_facility_high_ss_emits_warning()
    test_policy_advisor_kinetic_and_high_ss_guardrails()
    print("ALL_SS_CALIBER_TESTS_OK")
