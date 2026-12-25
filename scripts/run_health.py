"""采集系统健康基线，供自主研究循环挑选下一项缺口。

    python scripts/run_health.py            # 打印摘要
    python scripts/run_health.py --json     # 只输出 JSON 到 stdout
    python scripts/run_health.py --no-tests # 跳过导入测试
    python scripts/run_health.py --write    # 写 reports/health.json（默认总是写）

设计原则：
  - 只做确定性观测，不改代码、不改阈值、不自动修；
  - 输出可机读（results/health.json），下一轮循环只读它和 backlog。
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import networkx as nx
import yaml

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

from core import cards as card_store

HEALTH_JSON = ROOT / "reports" / "health.json"
BACKLOG_YAML = ROOT / "docs" / "research_backlog.yaml"
AUDIT_MD = ROOT / "reports" / "analogue.md"
BACKTEST_MD = ROOT / "reports" / "backtest.md"
PARAMS_MD = ROOT / "reports" / "parameters.md"

#: 快速测试：不含 30 种子回测/4 分钟审计。慢测试留给人工或 --deep。
FAST_TESTS = (
    "test_cards",
    "test_metrics",
    "test_fact_gate_marks_counterfactual_and_evidence_gaps",
    "test_hub_audit_is_layered_and_sensitive",
    "test_fact_gate_hard_blocks_ranking",
    "test_advisor_rules_forbid_star_hub_and_hallucination",
    "test_pharma_scenario_roles_and_fact_gate",
    "test_cobalt_scenario_roles_and_fact_gate",
    "test_duplicate_edge_pairs_are_warned",
    "test_core_has_no_dependency_cycles",
    "test_analogue_sim_end_to_end",
    "test_hub_audit_1979_compares_with_1973",
    "test_exposure_engine_end_to_end",
    "test_policy_advisor_end_to_end",
    "test_directed_demand_loss_coexists_with_forward_edge",
    "test_trade_data_builder_non_star_and_csv",
    "test_financial_fx_and_swift_channel",
    "test_multi_actor_game_theory_equilibrium_and_tipping",
    "test_xuanji_concept_kb_covers_all_modules",
    "test_historical_library_expansion_coverage",
    "test_enterprise_edition_end_to_end",
    "test_consulting_deliverable_kit_end_to_end",
)


def _star_cards(cards: list[Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for card in cards:
        try:
            graph_data = card_store.compile_graph(card, card.profile)
        except Exception as exc:  # 坏卡不阻断健康检查，但要现身
            rows.append(
                {"key": card.key, "error": f"compile 失败：{type(exc).__name__}: {exc}"}
            )
            continue
        graph = nx.Graph()
        graph.add_nodes_from(node["id"] for node in graph_data.get("nodes") or [])
        for edge in graph_data.get("edges") or []:
            graph.add_edge(edge["source"], edge["target"], **edge)
        n = graph.number_of_nodes()
        if n <= 2:
            continue
        for node, degree in graph.degree():
            if degree == n - 1:
                rows.append(
                    {
                        "key": card.key,
                        "center": node,
                        "degree": degree,
                        "nodes": n,
                    }
                )
                break
    return rows


def _fact_gate(card: Any) -> dict[str, bool]:
    text = " | ".join(card_store.fact_gate(card))
    return {
        "counterfactual": "反事实" in text,
        "scenario": "情景假设" in text,
        "draft": "草稿卡" in text,
        "evidence_gap": "证据缺口" in text,
        "stale": "过期" in text or "未来" in text,
    }


def _audit_summary() -> dict[str, Any]:
    if not AUDIT_MD.exists():
        return {"available": False}
    text = AUDIT_MD.read_text(encoding="utf-8")
    match = re.search(r"命中\s+(\d+)/(\d+)\s+=\s+(\d+)%", text)
    low = re.search(r"低于门槛（<3/5）的锚点\s+(\d+)/(\d+)", text)
    return {
        "available": True,
        "loo_hit": int(match.group(1)) if match else None,
        "loo_total": int(match.group(2)) if match else None,
        "loo_pct": int(match.group(3)) if match else None,
        "below_threshold": (
            {"n": int(low.group(1)), "total": int(low.group(2))} if low else None
        ),
    }


def _run_fast_tests() -> dict[str, Any]:
    import tests.smoke_test as smoke

    passed: list[str] = []
    failed: list[dict[str, str]] = []
    for name in FAST_TESTS:
        fn = getattr(smoke, name, None)
        if fn is None:
            failed.append({"name": name, "error": "测试函数不存在"})
            continue
        try:
            fn()
            passed.append(name)
        except Exception as exc:
            failed.append({"name": name, "error": f"{type(exc).__name__}: {exc}"})
    return {"passed": passed, "failed": failed}


def _backlog() -> dict[str, Any]:
    if not BACKLOG_YAML.exists():
        return {"open": [], "done": 0}
    items = yaml.load(BACKLOG_YAML.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or []
    rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    open_items = [item for item in items if item.get("status") != "done"]
    open_items.sort(key=lambda item: rank.get(str(item.get("priority")), 9))
    return {"open": open_items, "done": sum(1 for item in items if item.get("status") == "done")}


def _report_freshness(historical_count: int) -> dict[str, Any]:
    """检查核心生成报告记录的案例数是否落后于当前历史卡片数。"""
    checks: dict[str, Any] = {}
    specs = (
        ("backtest", BACKTEST_MD, r"基准案例\s+(\d+)\s+个"),
        ("parameters", PARAMS_MD, r"扫\s+(\d+)\s+个历史案例"),
        ("analogue", AUDIT_MD, r"命中\s+\d+/(\d+)\s+="),
    )
    stale: list[str] = []
    for name, path, pattern in specs:
        if not path.exists():
            checks[name] = {"exists": False, "cases": None, "fresh": False}
            stale.append(name)
            continue
        match = re.search(pattern, path.read_text(encoding="utf-8"))
        found = int(match.group(1)) if match else None
        fresh = found == historical_count
        checks[name] = {"exists": True, "cases": found, "expected": historical_count, "fresh": fresh}
        if not fresh:
            stale.append(name)
    return {"fresh": not stale, "stale_reports": stale, "details": checks}


def collect(run_tests: bool = True) -> dict[str, Any]:
    cards, problems = card_store.load_cards(include_draft=True)
    fact_rows = {card.key: _fact_gate(card) for card in cards}
    fact_counts = {
        key: sum(1 for row in fact_rows.values() if row[key])
        for key in ("counterfactual", "scenario", "draft", "evidence_gap", "stale")
    }
    warning_counts = [len(card.warnings) for card in cards]
    result: dict[str, Any] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "cards": {
            "total": len(cards),
            "verified": sum(1 for card in cards if card.status == "verified"),
            "draft": sum(1 for card in cards if card.status == "draft"),
            "historical": sum(
                1
                for card in cards
                if card.status == "verified" and card.ground_truth is not None
            ),
            "load_problems": list(problems),
        },
        "warnings": {
            "cards_with_warnings": sum(1 for count in warning_counts if count > 0),
            "total_warnings": sum(warning_counts),
        },
        "fact_gate": {"counts": fact_counts, "cards": fact_rows},
        "star_cards": _star_cards(cards),
        "audit": _audit_summary(),
        "report_freshness": _report_freshness(
            sum(1 for card in cards if card.status == "verified" and card.ground_truth is not None)
        ),
        "backlog": _backlog(),
    }
    if run_tests:
        result["tests"] = _run_fast_tests()
    return result


def format_summary(result: dict[str, Any]) -> str:
    cards = result["cards"]
    counts = result["fact_gate"]["counts"]
    lines = [
        "# 系统健康摘要",
        f"- 生成时间：{result['generated_at']}",
        f"- 卡片：{cards['total']} 张（verified {cards['verified']} / draft {cards['draft']} / 历史 {cards['historical']}）",
        f"- 加载问题：{len(cards['load_problems'])}；"
        f"有警告的卡：{result['warnings']['cards_with_warnings']}；"
        f"警告总数：{result['warnings']['total_warnings']}",
        f"- 事实闸：反事实 {counts['counterfactual']} / 情景 {counts['scenario']} / "
        f"草稿 {counts['draft']} / 证据缺口 {counts['evidence_gap']} / 过期 {counts['stale']}",
        f"- 星型图卡：{len(result['star_cards'])}"
        + (
            f"（{', '.join(item['key'] for item in result['star_cards'][:5])}）"
            if result["star_cards"]
            else ""
        ),
    ]
    audit = result["audit"]
    if audit.get("available") and audit.get("loo_total"):
        lines.append(
            f"- 审计：留一 {audit['loo_hit']}/{audit['loo_total']} = {audit['loo_pct']}%；"
            f"低于门槛锚点 {audit['below_threshold']}"
        )
    if "tests" in result:
        tests = result["tests"]
        lines.append(
            f"- 快速测试：通过 {len(tests['passed'])}，失败 {len(tests['failed'])}"
        )
        for failure in tests["failed"]:
            lines.append(f"  - {failure['name']}: {failure['error']}")
    freshness = result.get("report_freshness") or {}
    if freshness:
        if freshness.get("fresh"):
            lines.append("- 报告新鲜度：全部同步（backtest / parameters / analogue 与历史卡数一致）")
        else:
            lines.append(
                f"- 报告新鲜度：⚠ 以下报告落后于当前卡片数：{', '.join(freshness.get('stale_reports') or [])}"
                "（运行 `python -m core.cli refresh-reports` 同步）"
            )
    backlog = result["backlog"]
    lines.append(f"- Backlog：open {len(backlog['open'])} / done {backlog['done']}")
    for item in backlog["open"][:5]:
        lines.append(
            f"  - [{item.get('priority')}] {item.get('id')}: {item.get('question')}"
        )
    return "\n".join(lines)


def main() -> int:
    args = sys.argv[1:]
    result = collect(run_tests="--no-tests" not in args)
    HEALTH_JSON.parent.mkdir(parents=True, exist_ok=True)
    HEALTH_JSON.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if "--json" in args:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_summary(result))
        print(f"\n已写入：{HEALTH_JSON.relative_to(ROOT)}")
    failed = bool(result["cards"]["load_problems"]) or bool(
        result.get("tests", {}).get("failed")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
