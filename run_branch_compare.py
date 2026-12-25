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

    # 也可以让「同类先验」改输入：把这张卡偏离同类的数值替换成采纳值，重跑一遍
    python run_branch_compare.py --case 2011_thai_flood --adopt-prior \\
        --out reports/branch_thai_prior.md

三条必须写在输出里的纪律（不是可选项）：
  1. **同一批种子**：两个分支用同一组种子，否则差额里混进了抽样噪声；
  2. **差额门槛**：损害差 < 5pp 一律读作「无分辨力」——这与 ``test_power.FLAT_GAP``
     同源，本库不接受小于 5pp 的差别当结论；
  3. **只改一个变量**：脚本允许重复 --set，但那是为了同一分支内的多点同步改动，
     不要用它把两个机制混在一起试探——混了之后就说不清差额由谁造成。
     ``--adopt-prior`` 与 ``--set/--drop-edge`` 互斥，理由相同。

``--adopt-prior`` 的替换值是**对照实验输入**，不是校正后的史实：出界的字段夹回
同类最近边界，倍数偏离的取同类中位。报告会逐条写出「原值 → 采纳值」，
不能只看结论。若名次没动，结论就是「这次偏离不改变排序」，不是「原值正确」。
"""

from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path
from statistics import mean

from core import backtest as bt
from core import cards as card_store
from core import prior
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


def _adopt_prior(graph: dict, card) -> list[tuple[prior.PriorDeviation, float]]:
    """把这张卡的先验偏离替换成"采纳同类"的值，返回 [(偏离, 原值)]。

    只改传进来的图（调用方给的是 alt 的深拷贝），不碰卡片文件。
    原值取**编译后图里的实际值**而不是卡片 attrs：发票派生的占比只在图里，
    卡片上根本没有那个数；报告要写清楚"到底把什么改成了什么"。
    """
    by_id = {node["id"]: node for node in graph["nodes"]}
    adopted: list[tuple[prior.PriorDeviation, float]] = []
    for item in prior.prior_deviations(card):
        node = by_id.get(item.actor)
        if node is None or item.field_name not in node:
            #: 偏离是在卡片 attrs 上算的；字段没编进图（该卡没填这一列）就不改。
            continue
        before = float(node[item.field_name])
        if abs(before - item.target) < 1e-9:
            continue
        node[item.field_name] = item.target
        adopted.append((item, before))
    return adopted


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
            #: 用**合成收益**（承接/租金 × 涨价收益），与回测的受益方识别同口径。
            #: 只读 ``gain_pct`` 时，纯出口国（2010 小麦卡的美国、澳大利亚、加拿大）
            #: 永远显示 0——它们的收益全部来自 ``terms_of_trade_gain``，
            #: 分支对照里会得出「便利化对出口国毫无影响」这种假结论（2026-11-22 实测）。
            acc.setdefault(row["id"], []).append(
                (row["damage_pct"], row.get("gain_total_pct", row["gain_pct"]))
            )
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


def format_markdown(case, rows, args, seeds, adopted=()) -> str:
    lines = [f"# 分支对照：{case.label}", ""]
    lines.append(f"- 基线：卡片原样（{case.key}）")
    if adopted:
        lines.append(f"- 扰动：采纳同类先验（{len(adopted)} 处；替换值不是史实）")
    else:
        lines.append(
            f"- 扰动：{'；'.join(args.set) or '—'}"
            f"{'；删边 ' + '、'.join(args.drop_edge) if args.drop_edge else ''}"
        )
    lines.append(f"- 标签：{args.label or ('采纳同类先验' if adopted else '扰动分支')}")
    lines.append(f"- 种子：{len(seeds)} 个（{', '.join(str(seed) for seed in seeds[:5])}…），两分支同一批")
    lines.append("")
    lines.append(
        f"读法：差额 < {FLAT_GAP:.0f}pp 一律读作**无分辨力**（与 `test_power.FLAT_GAP` 同源）。"
        "「损害变化」为正表示扰动让该节点更受伤，为负表示更轻；"
        "「收益变化」为负表示扰动抽走了它的顺风。"
    )
    lines.append("")
    if adopted:
        lines += [
            "## 采纳了哪些值",
            "",
            "| 节点 | 字段 | 原值 | 采纳值 | 同类分布 | 依据 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for item, before in adopted:
            if item.kind == "out":
                basis = "出界 → 最近边界"
            else:
                ratio = before / item.median if item.median else 0.0
                basis = f"{ratio:.1f}× 中位 → 取中位"
            lines.append(
                f"| {item.actor} | `{item.field_name}` | {before:g} | {item.target:g} | "
                f"[{item.low:g}, {item.high:g}]，中位 {item.median:g} | {basis} |"
            )
        lines += [
            "",
            "采纳值是**对照实验的输入**，不是校正后的史实。它只回答一个问题："
            "若这个数按同类口径来，名次还成不成立。名次没动 = 这次偏离不改变排序，"
            "不等于原值正确。",
            "",
            "这里替换的是**全部**先验偏离；`prior_warnings` 在报告里最多只列 4 个字段，"
            "所以这张表可能比问句清单更长。本表只含卡片上**填了**的字段：由发票派生的占比"
            "只存在于编译后的图里，不在 `prior_deviations` 的检查范围内。",
            "",
        ]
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
    parser.add_argument(
        "--adopt-prior",
        action="store_true",
        help="把这张卡偏离同类的数值替换成采纳值后重跑（对照实验，不是校正）",
    )
    parser.add_argument("--label", default="", help="扰动分支的名字（如「复航」）")
    parser.add_argument("--seeds", default="", help="逗号分隔，默认与情景卡同口径的 30 个种子")
    parser.add_argument("--out", default="", help="另存 markdown 报告")
    args = parser.parse_args()

    if args.adopt_prior and (args.set or args.drop_edge):
        raise SystemExit(
            "--adopt-prior 不能与 --set/--drop-edge 同时用：一次只改一类变量，"
            "否则差额说不清是替代值还是改边造成的"
        )
    if not args.adopt_prior and not args.set and not args.drop_edge:
        raise SystemExit("至少给一个 --set、--drop-edge 或 --adopt-prior")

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
    adopted: list[tuple[prior.PriorDeviation, float]] = []
    if args.adopt_prior:
        adopted = _adopt_prior(alt_graph, card)
        if not adopted:
            raise SystemExit(f"{card.key} 没有可采纳的同类偏离：两个分支会完全相同")
    else:
        _apply(alt_graph, _parse_set(args.set), [_parse_edge(item) for item in args.drop_edge])

    base = run_branch(case, base_graph, seeds)
    alt = run_branch(case, alt_graph, seeds)
    rows = compare(base, alt)

    markdown = format_markdown(case, rows, args, seeds, adopted)
    print(markdown)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
        print(f"报告已写入 {out}")


if __name__ == "__main__":
    main()
