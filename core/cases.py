"""基准案例抽象与通用回测常量。

本模块位于 ``cards / profiles`` 之上、``backtest_eval / analogue / counterfactual / sensitivity / prior``
之下，作为这些模块的共享数据契约，从根源上消除模块间的循环依赖。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import cards as card_store
from . import profiles
from .profiles import Profile

DEFAULT_DIR = card_store.CARDS_DIR

#: 回测默认种子集（30 个；随机级联存在双峰分布，3 种子噪声过大）。
DEFAULT_SEEDS = tuple(range(30))
#: 情景卡专用种子集。
SCENARIO_SEEDS = tuple(range(30))
TOP_K = 3
PASS_THRESHOLD = 0.66  # 前三命中两个及以上
PARTIAL_THRESHOLD = 0.33

#: 时间切分线：事件年份 ≥ 此值的案例划入留出集，早于此值的进标定集。
HOLDOUT_FROM = 2018

#: 一个冲击类型至少要有几个案例，才配拿来下「类内结论」。
MIN_CASES_PER_TYPE = 5

#: 冲击类型的中文名（全库唯一来源，由 analogue / backtest / ui 共用）。
TYPE_TEXT: dict[str, str] = {
    "price": "价格冲击",
    "physical": "物理断供",
    "access": "市场准入",
    "regulatory_cost": "监管成本",
    "mixed": "混合",
}

_YEAR_PATTERN = re.compile(r"(?:18|19|20)\d{2}")


def case_year(key: str, time_window: str = "") -> int | None:
    """从卡片 key（其次 ``time_window``）抽事件年份；抽不到返回 None。"""
    match = _YEAR_PATTERN.search(key) or _YEAR_PATTERN.search(time_window or "")
    return int(match.group(0)) if match else None


@dataclass(frozen=True)
class Case:
    """一个冻结的历史情景：图 + 震中 + 史实后果。"""

    key: str
    label: str
    profile_key: str
    epicenter: str
    steps: int
    time_window: str
    narrative: str
    graph: dict[str, Any]
    truth_ranked: tuple[str, ...]
    truth_beneficiaries: tuple[str, ...]
    basis: str
    notes: str
    sources: tuple[str, ...]
    inferred_ranked: tuple[str, ...] = ()
    truth_magnitude: dict[str, float] = field(default_factory=dict)
    magnitude_basis: str = ""
    magnitude_kind: str = "gdp"
    magnitude_caliber: str = ""
    ranking_caliber: str = ""
    ranking_comparable: bool = True
    magnitude_gap: str = ""
    shock_type: str = "physical"
    step_days: int = 365
    year: int | None = None

    @property
    def profile(self) -> Profile:
        return profiles.get(self.profile_key)

    def labels(self) -> dict[str, str]:
        return {node["id"]: node.get("label", node["id"]) for node in self.graph["nodes"]}

    def label_of(self, node_id: str) -> str:
        return self.labels().get(node_id, node_id)


def card_to_case(card: card_store.Card) -> Case:
    """已签核且有史实排序的卡片 → 回测案例。图从卡片编译，不再另存一份。"""
    truth = card.ground_truth
    return Case(
        key=card.key,
        label=card.label,
        profile_key=card.profile_key,
        epicenter=card.epicenter,
        steps=card.steps,
        time_window=card.time_window,
        narrative=card.narrative,
        graph=card_store.compile_graph(card, card.profile),
        truth_ranked=truth.ranked if truth else (),
        truth_beneficiaries=truth.beneficiaries if truth else (),
        inferred_ranked=truth.inferred if truth else (),
        basis=truth.basis if truth else "",
        ranking_caliber=truth.ranking_caliber if truth else "",
        ranking_comparable=truth.ranking_comparable if truth else True,
        notes=card.notes,
        sources=card.sources,
        truth_magnitude=dict(truth.magnitude) if truth else {},
        magnitude_basis=truth.magnitude_basis if truth else "",
        magnitude_kind=truth.magnitude_kind if truth else "gdp",
        magnitude_caliber=truth.magnitude_caliber if truth else "",
        magnitude_gap=truth.magnitude_gap if truth else "",
        shock_type=card.impact_kind,
        step_days=card.step_days,
        year=case_year(card.key, card.time_window),
    )


def load_cases(directory: str | Path | None = None, include_draft: bool = False) -> list[Case]:
    """只收「已签核 + 有 ground_truth」的卡片；草稿与过期待复核卡片默认不进基准集。"""
    cards, _ = card_store.load_cards(directory or DEFAULT_DIR, include_draft=include_draft)
    return [card_to_case(card) for card in cards if card.ground_truth and card.usable]
