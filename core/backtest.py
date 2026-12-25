"""历史回测统一入口（向后兼容门面）。

底层已按严格无环分层拆为三层：
  - ``core.cases``           基准案例数据结构、加载与公共阈值；
  - ``core.backtest_eval``   多种子评估、指标计算与诊断统计；
  - ``core.backtest_report`` Markdown / 纯文本报告渲染。

外部调用方继续 ``from core import backtest`` 即可，无需改动既有导入路径。
"""

from __future__ import annotations

from statistics import median

from .cases import (
    DEFAULT_DIR,
    DEFAULT_SEEDS,
    HOLDOUT_FROM,
    MIN_CASES_PER_TYPE,
    PARTIAL_THRESHOLD,
    PASS_THRESHOLD,
    SCENARIO_SEEDS,
    TOP_K,
    TYPE_TEXT,
    Case,
    card_to_case,
    case_year,
    load_cases,
)
from .backtest_eval import (
    HOLDOUT_FLAT_GAP,
    BacktestReport,
    ModelScore,
    amplitude_dispersion_note,
    ceiling_note,
    evaluate_case,
    holdout_note,
    input_product_note,
    model_agreement,
    overlap_at_k,
    price_caliber_text,
    run,
    scenario_rows,
    spearman,
)
from .backtest_report import format_markdown, format_text

__all__ = [
    "DEFAULT_DIR",
    "DEFAULT_SEEDS",
    "SCENARIO_SEEDS",
    "TOP_K",
    "PASS_THRESHOLD",
    "PARTIAL_THRESHOLD",
    "HOLDOUT_FROM",
    "HOLDOUT_FLAT_GAP",
    "MIN_CASES_PER_TYPE",
    "TYPE_TEXT",
    "Case",
    "ModelScore",
    "BacktestReport",
    "case_year",
    "card_to_case",
    "load_cases",
    "spearman",
    "overlap_at_k",
    "evaluate_case",
    "run",
    "scenario_rows",
    "ceiling_note",
    "amplitude_dispersion_note",
    "model_agreement",
    "price_caliber_text",
    "input_product_note",
    "holdout_note",
    "format_markdown",
    "format_text",
    "median",
]
