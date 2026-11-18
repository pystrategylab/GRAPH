"""情景分支对照：同一张卡、改一处变量、跑两遍，看名次与差额怎么动。

为什么需要这一支：
    ``cards/`` 里存的是一次事件的**快照**，而决策者真正要问的往往是
    「如果它不结束会怎样」「如果它提前结束，谁受伤」。这不需要新卡片——
    需要的是一个**对照口径**：A 基线、B 扰动，同一批种子、同一套传导模型，
    差额超出噪声带才允许下结论。

用法：
    python run_branch_compare.py --case 2023_red_sea_shipping \\
        --set HUT.control=0 --label 复航 --out reports/branch_red_sea.md

    # 也可以删边（例如「替代通道关闭」）
    python run_branch_compare.py --case 2023_red_sea_shipping --drop-edge EGY->ZAF

三条必须写在输出里的纪律（不是可选项）：
  1. **同一批种子**：两个分支用同一组种子，否则差额里混进了抽样噪声；
  2. **差额门槛**：损害差 < 5pp 一律读作「无分辨力」——这与 ``test_power.FLAT_GAP``
     同源，本库不接受小于 5pp 的差别当结论；
  3. **只改一个变量**：脚本允许重复 --set，但那是为了同一分支内的多点同步改动，
     不要用它把两个机制混在一起试探——混了之后就说不清差额由谁造成。
"""

from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path
from statistics import mean

from core import backtest as bt
from core import cards as card_store
from core import transmission as tx
from core.engine import StrategicSandboxModel

#: 与 test_power.FLAT_GAP 同源：小于 5pp 的差额在本库不构成结论。
FLAT_GAP = 5.0


def _parse_set(items: list[str]) -> list[tuple[str, str, float | str | int]]:
    """把 ``NODE.FIELD=VALUE`` 解析成 (node, field, value)。"""
    parsed = []
    for item in items:
        if "." not in item or "=" not in item:
            raise SystemExit(f"--set 需要 NODE.FIELD=VALUE 形式：{item}")
        target, raw = item.split("=", 1)
        node_id, field = target.split(".", 1)
        try:
            value: float | str | int = float(raw)
        except ValueError:
            value = raw
        parsed.append((node_id.strip(), field.strip(), value))
    return parsed


def _parse_edge(item: str) -> tuple[str, str]:
    if "->" not in item:
        raise SystemExit(f"--drop-edge 需要 SOURCE->TARGET 形式：{item}")
    source, target = item.split("->", 1)
    return source.strip(), target.strip()


#: 卡片级的冲击参数（编译进 graph 顶层，不是节点字段）。
#: 没有这两项，「封锁解除」「冲击消失」这类分支根本改不动——
#: 霍尔木兹卡的损害几乎全部来自 `price_shock`，只把伊朗的 control 归零不会有任何变化
#: （2026-11-14 实测：十个节点差额全部 < 0.2pp）。
GRAPH_LEVEL = ("price_shock", "regulatory_cost")


def _apply(graph: dict, sets, drops) -> None:
    by_id = {node["id"]: node for node in graph["nodes"]}
    for node_id, field, value in sets:
        if node_id in GRAPH_LEVEL:
            block = graph.setdefault(node_id, {})
            if field not in block:
                raise SystemExit(f"{node_id} 里没有这个字段：{field}（现有 {sorted(block)}）")
            block[field] = value
            continue
        if node_id not in by_id:
            raise SystemExit(f"--set 指向不存在的节点：{node_id}")
        by_id[node_id][field] = value
    for source, target in drops:
        before = len(graph["edges"])
        graph["edges"] = [
            edge for edge in graph["edges"]
            if not (edge["source"] == source and edge["target"] == target)
        ]
        if len(graph["edges"]) == before:
            raise SystemExit(f"--drop-edge 没匹配到边：{source}->{target}")


def run_branch(case, graph: dict, seeds: tuple[int, ...]) -> dict[str, dict[str, float]]:
    """跑一个分支，返回 {node_id: {damage, gain}}（多种子均值）。"""
    acc: dict[str, list[tuple[float, float]]] = {}
    for seed in seeds:
        model = StrategicSandboxModel(
            graph,
            case.profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key=tx.DEFAULT_KEY,
            step_days=case.step_days,
        )
        model.run(case.steps)
        for row in model.damage_report():
            acc.setdefault(row["id"], []).append((row["damage_pct"], row["gain_pct"]))
    return {
        node: {"damage": mean(pair[0] for pair in rows), "gain": mean(pair[1] for pair in rows)}
        for node, rows in acc.items()
    }


def compare(base, other) -> list[dict[str, object]]:
    """逐节点对比两个分支，按损害变化绝对值排序。"""
    labels = {}
    rows: list[dict[str, object]] = []
    for node, values in base.items():
        alt = other.get(node, {"damage": 0.0, "gain": 0.0})
        rows.append(
            {
                "node": node,
                "base_damage": values["damage"],
                "alt_damage": alt["damage"],
                "base_gain": values["gain"],
                "alt_gain": alt["gain"],
                "delta_damage": alt["damage"] - values["damage"],
                "delta_gain": alt["gain"] - values["gain"],
            }
        )
    rows.sort(key=lambda row: -max(abs(row["delta_damage"]), abs(row["delta_gain"])))
    return rows


def format_markdown(case, rows, args, seeds) -> str:
    lines = [f"# 分支对照：{case.label}", ""]
    lines.append(f"- 基线：卡片原样（{case.key}）")
    lines.append(f"- 扰动：{'；'.join(args.set) or '—'}{'；删边 ' + '、'.join(args.drop_edge) if args.drop_edge else ''}")
    lines.append(f"- 标签：{args.label or '扰动分支'}")
    lines.append(f"- 种子：{len(seeds)} 个（{', '.join(str(seed) for seed in seeds[:5])}…），两分支同一批")
    lines.append("")
    lines.append(
        f"读法：差额 < {FLAT_GAP:.0f}pp 一律读作**无分辨力**（与 `test_power.FLAT_GAP` 同源）。"
        "「损害变化」为正表示扰动让该节点更受伤，为负表示更轻；"
        "「收益变化」为负表示扰动抽走了它的顺风。"
    )
    lines.append("")
    lines.append("| 节点 | 基线损害 | 扰动损害 | 损害变化 | 基线收益 | 扰动收益 | 收益变化 | 判读 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in rows:
        verdict = (
            "无分辨力"
            if max(abs(row["delta_damage"]), abs(row["delta_gain"])) < FLAT_GAP
            else ("更受伤" if row["delta_damage"] > 0 or row["delta_gain"] < 0 else "更轻松")
        )
        lines.append(
            f"| {row['node']} | {row['base_damage']:.1f}% | {row['alt_damage']:.1f}% | "
            f"{row['delta_damage']:+.1f}pp | {row['base_gain']:.1f}% | {row['alt_gain']:.1f}% | "
            f"{row['delta_gain']:+.1f}pp | {verdict} |"
        )
    lines.append("")
    movers = [
        row for row in rows
        if max(abs(row["delta_damage"]), abs(row["delta_gain"])) >= FLAT_GAP
    ]
    if movers:
        lines.append("**越过门槛的节点**：" + "；".join(
            f"{row['node']} 损害 {row['delta_damage']:+.1f}pp、收益 {row['delta_gain']:+.1f}pp"
            for row in movers
        ))
        lines.append("")
        lines.append(
            "越过门槛的节点才是这次扰动真正动到的机制；其余节点的差额是种子噪声，"
            "不要把它们写成「影响轻微」——那是在给噪声赋予含义。"
        )
    else:
        lines.append("**没有任何节点越过门槛**：这次扰动落在噪声带里，不构成结论。")
    lines.append("")
    note = tx.build(tx.DEFAULT_KEY)
    lines.append(f"传导模型：{note.label}（默认位，未做跨模型对照）。")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="情景分支对照（同一张卡、一处扰动）")
    parser.add_argument("--case", required=True, help="卡片 key")
    parser.add_argument("--set", action="append", default=[], help="NODE.FIELD=VALUE，可重复")
    parser.add_argument("--drop-edge", action="append", default=[], help="SOURCE->TARGET，可重复")
    parser.add_argument("--label", default="", help="扰动分支的名字（如「复航」）")
    parser.add_argument("--seeds", default="", help="逗号分隔，默认与情景卡同口径的 30 个种子")
    parser.add_argument("--out", default="", help="另存 markdown 报告")
    args = parser.parse_args()

    if not args.set and not args.drop_edge:
        raise SystemExit("至少给一个 --set 或 --drop-edge，否则两个分支完全相同")

    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == args.case), None)
    if card is None:
        raise SystemExit(f"没有这张卡：{args.case}")
    case = bt.card_to_case(card)

    seeds = (
        tuple(int(item) for item in args.seeds.split(",") if item.strip())
        if args.seeds
        else bt.SCENARIO_SEEDS
    )

    base_graph = copy.deepcopy(case.graph)
    alt_graph = copy.deepcopy(case.graph)
    _apply(alt_graph, _parse_set(args.set), [_parse_edge(item) for item in args.drop_edge])

    base = run_branch(case, base_graph, seeds)
    alt = run_branch(case, alt_graph, seeds)
    rows = compare(base, alt)

    markdown = format_markdown(case, rows, args, seeds)
    print(markdown)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
        print(f"报告已写入 {out}")


if __name__ == "__main__":
    main()
