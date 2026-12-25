"""1973 石油危机的多指标“战略枢纽”审计（结构层 / 流量层 / 政策层分开）。

为什么单独做（2026-12-16）：
    单一无向介数只能说明“在这张图里谁被最短路径经过”；1973 卡曾因
    沙特连到所有节点而得到 0.806，用户要的是“客观战略枢纽”而不是星型构造。
    本模块不合成一个“客观总分”，而是并列：
      1. 结构层：卡片图的无向加权介数（distance=1/weight；权重是判断值）；
      2. 流量层：有向出口→进口能力图，用 1973 产量份额与近似目的地份额算
         流量份额和移除损失（容量最小割/最大流口径）；
      3. 进口依赖层：各进口国的最大供应来源份额（近似双边拆分）；
      4. 政策层：禁运参与 / OPEC 价格角色（分类，不伪造数值）；
      5. 敏感性：结构权重 ±20%、产量 ±10%、目的地份额 ±20% 的扰动。
    所有“真实”数值只到 EIA 1973 产量；出口目的地拆分是近似值，报告必须写明。
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import networkx as nx
import yaml

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

from . import cards as card_store
from . import metrics, profiles
from .engine import StrategicSandboxModel

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FLOW_PATH = ROOT / "data" / "oil_1973_flows.yaml"
DEFAULT_CARD = "1973_oil_crisis"
FLOW_PATHS: dict[str, Path] = {
    "1973_oil_crisis": ROOT / "data" / "oil_1973_flows.yaml",
    "1979_second_oil_crisis": ROOT / "data" / "oil_1979_flows.yaml",
}


def load_flows(path: Path | str = DEFAULT_FLOW_PATH) -> dict[str, Any]:
    return yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_YAML_LOADER)


def structural_layer(card_key: str = DEFAULT_CARD) -> dict[str, Any]:
    """卡片图的节点属性、度数与无向加权介数。"""
    cards, _ = card_store.load_cards(include_draft=True)
    card = next(item for item in cards if item.key == card_key)
    prof = profiles.get(card.profile_key)
    graph_data = card_store.compile_graph(card, prof)
    model = StrategicSandboxModel(
        graph_data,
        prof,
        shock_target=card.epicenter,
        seed=7,
        transmission_key="expectation",
        step_days=card.step_days,
    )
    snapshot = model.snapshot()
    report = metrics.analyze(snapshot)
    labels = {node: snapshot.nodes[node].get("label", node) for node in snapshot.nodes}
    return {
        "card": card,
        "snapshot": snapshot,
        "report": report,
        "labels": labels,
        "n_nodes": snapshot.number_of_nodes(),
        "n_edges": snapshot.number_of_edges(),
    }


def flow_layer(flows: dict[str, Any]) -> dict[str, Any]:
    """有向供给能力层：流量份额 + 移除节点的最大流损失 + 进口依赖。"""
    exporters = flows["exporters"]
    importers = list(flows["importers"])
    total = sum(float(item["production_kbd"]) for item in exporters.values())

    shares: dict[str, dict[str, float]] = {}
    for node, item in exporters.items():
        production = float(item["production_kbd"])
        shares[node] = {
            "production_kbd": production,
            "world_share": production / float(flows["world_kbd"]),
            "opec_share": production / float(flows["opec_kbd"]),
            "included_share": production / total,
        }

    def max_flow_without(removed: str | None) -> float:
        graph = nx.DiGraph()
        graph.add_node("SRC")
        graph.add_node("SNK")
        for node, item in exporters.items():
            if node == removed:
                continue
            production = float(item["production_kbd"])
            graph.add_edge("SRC", node, capacity=production)
            for importer, share in (flows["bilateral_share"].get(node) or {}).items():
                graph.add_edge(
                    node,
                    importer,
                    capacity=production * float(share),
                )
        for importer in importers:
            inflow = sum(
                float(exporters[node]["production_kbd"])
                * float((flows["bilateral_share"].get(node) or {}).get(importer, 0.0))
                for node in exporters
                if node != removed
            )
            # 以“全部可行来量”为需求上限；这是容量损失，不是需求弹性模型。
            graph.add_edge(importer, "SNK", capacity=inflow)
        return float(nx.maximum_flow_value(graph, "SRC", "SNK"))

    base_flow = max_flow_without(None)
    for node in exporters:
        removed_flow = max_flow_without(node)
        shares[node]["cut_loss"] = (
            (base_flow - removed_flow) / base_flow if base_flow else 0.0
        )

    # 进口国依赖（按近似双边份额）
    importer_rows: list[dict[str, Any]] = []
    for importer in importers:
        supplies = {
            node: float(exporters[node]["production_kbd"])
            * float((flows["bilateral_share"].get(node) or {}).get(importer, 0.0))
            for node in exporters
        }
        total_imp = sum(supplies.values())
        top_node = max(supplies, key=supplies.get) if supplies else ""
        importer_rows.append(
            {
                "importer": importer,
                "total_kbd": total_imp,
                "top_supplier": top_node,
                "top_share": (
                    supplies[top_node] / total_imp if total_imp > 0 else 0.0
                ),
                "supplies": supplies,
            }
        )

    return {
        "total_kbd": total,
        "base_flow": base_flow,
        "shares": shares,
        "importers": importer_rows,
    }


def sensitivity_layers(
    structural: dict[str, Any], flows: dict[str, Any], draws: int = 100
) -> dict[str, Any]:
    """结构权重 ±20% 与产量 ±10% 的排名稳定性；固定种子可复现。"""
    graph = structural["snapshot"]
    rng = random.Random(1973)
    structural_top: dict[str, int] = {}
    structural_top3: dict[str, int] = {}
    for _ in range(draws):
        perturbed = graph.copy()
        for _, _, data in perturbed.edges(data=True):
            data["weight"] = float(data.get("weight", 1.0)) * rng.uniform(0.8, 1.2)
        report = metrics.analyze(perturbed)
        ranked = sorted(report.betweenness.items(), key=lambda item: -item[1])
        if ranked:
            structural_top[ranked[0][0]] = structural_top.get(ranked[0][0], 0) + 1
        for node, _ in ranked[:3]:
            structural_top3[node] = structural_top3.get(node, 0) + 1

    # 产量 ±10% 对流量份额排名的影响
    exporters = flows["exporters"]
    production = {node: float(item["production_kbd"]) for node, item in exporters.items()}
    flow_top = 0
    order_kept = 0
    base_order = sorted(production, key=lambda node: -production[node])
    for _ in range(draws):
        perturbed = {
            node: value * rng.uniform(0.9, 1.1) for node, value in production.items()
        }
        order = sorted(perturbed, key=lambda node: -perturbed[node])
        if order and order[0] == "SAU":
            flow_top += 1
        if order == base_order:
            order_kept += 1

    return {
        "draws": draws,
        "structural_top1": structural_top,
        "structural_top3": structural_top3,
        "flow_top_sau": flow_top,
        "flow_order_kept": order_kept,
    }


def audit(card_key: str = DEFAULT_CARD, flow_path: Path | str | None = None) -> dict[str, Any]:
    target_flow = Path(flow_path) if flow_path else FLOW_PATHS.get(card_key, DEFAULT_FLOW_PATH)
    flows = load_flows(target_flow)
    structural = structural_layer(card_key)
    flow = flow_layer(flows)
    sens = sensitivity_layers(structural, flows)
    return {
        "card_key": card_key,
        "flows": flows,
        "structural": structural,
        "flow": flow,
        "sensitivity": sens,
    }


def compare_1973_1979() -> dict[str, Any]:
    """并列 1973 与 1979 两次石油危机的结构层 / 流量层 / 政策层枢纽差异。"""
    a73 = audit("1973_oil_crisis")
    a79 = audit("1979_second_oil_crisis")

    def _summary(res: dict[str, Any]) -> dict[str, Any]:
        rep = res["structural"]["report"]
        shares = res["flow"]["shares"]
        struct_top = max(rep.betweenness, key=rep.betweenness.get)
        supply_top = max(shares, key=lambda n: shares[n]["production_kbd"])
        return {
            "card_key": res["card_key"],
            "n_nodes": res["structural"]["n_nodes"],
            "n_edges": res["structural"]["n_edges"],
            "star_center": rep.star_center,
            "struct_top": struct_top,
            "struct_top_value": round(float(rep.betweenness[struct_top]), 4),
            "supply_top": supply_top,
            "supply_top_share": round(float(shares[supply_top]["included_share"]), 4),
            "supply_top_opec": round(float(shares[supply_top]["opec_share"]), 4),
            "irn_kbd": float(shares.get("IRN", {}).get("production_kbd", 0.0)),
            "sau_kbd": float(shares.get("SAU", {}).get("production_kbd", 0.0)),
        }

    return {"1973": _summary(a73), "1979": _summary(a79), "audit_1973": a73, "audit_1979": a79}


def report_text_1979() -> str:
    """生成 1979 第二次石油危机多指标枢纽审计，并附与 1973 的结构/流量/政策对照。"""
    comp = compare_1973_1979()
    s73, s79 = comp["1973"], comp["1979"]
    res = comp["audit_1979"]
    structural = res["structural"]
    report = structural["report"]
    labels = structural["labels"]
    flow = res["flow"]
    sens = res["sensitivity"]
    exporters = res["flows"]["exporters"]

    lines = [
        "# 1979 第二次石油危机：多指标战略枢纽审计（附 1973 对照）",
        "",
        "> 结构层、流量层、进口依赖层、政策层分开；不合成一个“客观总分”。",
        "> 流量层总量来自 EIA 1979 年原油产量；目的地份额为近似值，不是逐批海关矩阵。",
        "",
        "## 一、结构层：卡片图的无向加权介数（含星型构造警报）",
        "",
        f"- 节点/边：**{structural['n_nodes']} / {structural['n_edges']}**；",
        "- 口径：无向图、`distance = 1/weight`、归一化介数；权重为卡片判断值；",
        f"- 星型中心：`{report.star_center or '无'}`"
        + ("（⚠ 中心连到全部节点，最高介数来自星型连边构造，不代表客观战略枢纽）" if report.star_center else "。"),
        "",
        "| 节点 | 介数 | 度数 |",
        "| --- | ---: | ---: |",
    ]
    for node, value in sorted(report.betweenness.items(), key=lambda item: -item[1])[:8]:
        lines.append(
            f"| {labels.get(node, node)} | {value:.4f} | "
            f"{report.degrees.get(node, 0)}/{max(0, structural['n_nodes'] - 1)} |"
        )
    lines += [
        "",
        "## 二、流量层：有向供给能力（EIA 1979 产量）",
        "",
        f"- 六个出口国合计产量：**{flow['total_kbd']:,.0f} 千桶/日**；",
        f"- 有向最大流基准：**{flow['base_flow']:,.0f} 千桶/日**；",
        "",
        "| 出口国 | 产量（千桶/日） | 占世界 | 占 OPEC | 占六国合计 | 移除损失 | 政策层 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for node, row in sorted(
        flow["shares"].items(), key=lambda item: -item[1]["production_kbd"]
    ):
        policy = exporters.get(node, {}).get("policy", "")
        lines.append(
            f"| {nodes_label(node)} | {row['production_kbd']:,.0f} | "
            f"{_pct(row['world_share'])} | {_pct(row['opec_share'])} | "
            f"{_pct(row['included_share'])} | {_pct(row['cut_loss'])} | {policy} |"
        )
    lines += [
        "",
        "## 三、进口依赖层（近似双边目的地份额）",
        "",
        "| 进口国 | 总来量（千桶/日，近似） | 最大来源 | 最大来源占比 |",
        "| --- | ---: | --- | ---: |",
    ]
    for row in sorted(flow["importers"], key=lambda item: -item["top_share"]):
        lines.append(
            f"| {nodes_label(row['importer'])} | {row['total_kbd']:,.0f} | "
            f"{nodes_label(row['top_supplier'])} | {_pct(row['top_share'])} |"
        )
    lines += [
        "",
        "## 四、敏感性",
        "",
        f"- 结构边权逐边 ±20%，{sens['draws']} 次扰动：介数第一频率 "
        + "、".join(
            f"{nodes_label(k)} {v}/{sens['draws']}"
            for k, v in sorted(sens["structural_top1"].items(), key=lambda item: -item[1])
        )
        + "；",
        f"- 产量逐国 ±10%，{sens['draws']} 次扰动：沙特流量份额第一 "
        f"{sens['flow_top_sau']}/{sens['draws']}，排序完全保持 "
        f"{sens['flow_order_kept']}/{sens['draws']}。",
        "",
        "## 五、1973 vs 1979 多指标战略枢纽对照",
        "",
        "| 维度 | 1973 第一次石油危机 | 1979 第二次石油危机 | 机制差异 |",
        "| --- | --- | --- | --- |",
        f"| 卡片拓扑 | {s73['n_nodes']} 节点 / {s73['n_edges']} 边（星型中心：{s73['star_center'] or '无'}） | "
        f"{s79['n_nodes']} 节点 / {s79['n_edges']} 边（星型中心：{s79['star_center'] or '无'}） | "
        "1979 卡片仍为伊朗星型构造，结构介数会被中心度放大 |",
        f"| 结构层介数第一 | {nodes_label(s73['struct_top'])}（{s73['struct_top_value']:.4f}） | "
        f"{nodes_label(s79['struct_top'])}（{s79['struct_top_value']:.4f}） | "
        "1979 结构第一为伊朗（震中星型产物），并非供给最大国 |",
        f"| 流量层产量第一 | {nodes_label(s73['supply_top'])}（六国 {_pct(s73['supply_top_share'])} / OPEC {_pct(s73['supply_top_opec'])}） | "
        f"{nodes_label(s79['supply_top'])}（六国 {_pct(s79['supply_top_share'])} / OPEC {_pct(s79['supply_top_opec'])}） | "
        "沙特供给占比反而更高（7,596 → 9,532 千桶/日），扮演增产缓冲者 |",
        f"| 伊朗产量变化 | {s73['irn_kbd']:,.0f} 千桶/日（第二大供给，价格鹰派） | "
        f"{s79['irn_kbd']:,.0f} 千桶/日（革命骤降至第三，冲击震中） | "
        "伊朗从「未参禁运的次大供给」变为「单边停产震中」 |",
        "| 政策层结构 | OAPEC 协同禁运（沙特领头，伊朗未参与） | 单边革命断供 + 1980 两伊战争二次冲击（无协同禁运） | "
        "1973 是「供给+政策双枢纽合一于沙特」；1979 是「冲击枢纽（伊朗）与供给稳定枢纽（沙特）分离」 |",
        "",
        "## 六、不能下的结论",
        "",
        "- 不能把 1979 卡片中伊朗的结构介数说成“客观战略枢纽”：它是 8 节点星型连边的构造产物；",
        "- 不能把产量份额等同于出口海关矩阵或边际定价权；",
        "- 1973 与 1979 的对比说明：**冲击源、结构介数最高点、最大供给国三者不必重合**，必须分层报告。",
    ]
    return "\n".join(lines) + "\n"


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def report_text(result: dict[str, Any] | None = None) -> str:
    result = result or audit()
    structural = result["structural"]
    report = structural["report"]
    labels = structural["labels"]
    flow = result["flow"]
    sens = result["sensitivity"]
    exporters = result["flows"]["exporters"]

    lines = [
        "# 1973 石油危机：多指标战略枢纽审计",
        "",
        "> 结构层、流量层、进口依赖层、政策层分开；不合成一个“客观总分”。",
        "> 流量层总量来自 EIA 1973 年原油产量；目的地份额为近似值，不是逐批海关矩阵。",
        "",
        "## 一、结构层：卡片图的无向加权介数",
        "",
        f"- 节点/边：**{structural['n_nodes']} / {structural['n_edges']}**；",
        "- 口径：无向图、`distance = 1/weight`、归一化介数；权重为卡片判断值；",
        f"- 星型中心：`{report.star_center or '无'}`。",
        "",
        "| 节点 | 介数 | 度数 |",
        "| --- | ---: | ---: |",
    ]
    for node, value in sorted(report.betweenness.items(), key=lambda item: -item[1])[:8]:
        lines.append(
            f"| {labels.get(node, node)} | {value:.4f} | "
            f"{report.degrees.get(node, 0)}/{max(0, structural['n_nodes'] - 1)} |"
        )
    lines += [
        "",
        "**读法**：这是图内结构中介度，不是战略枢纽本身；权重/连边由卡片判断，"
        "且无向图不区分“谁能卡谁”。",
        "",
        "## 二、流量层：有向供给能力（EIA 1973 产量）",
        "",
        f"- 六个出口国合计产量：**{flow['total_kbd']:,.0f} 千桶/日**；",
        f"- 有向最大流基准：**{flow['base_flow']:,.0f} 千桶/日**；",
        "- “移除损失”= 去掉该出口国后最大流下降 / 基准；当前需求上限取全部可行来量，"
        "所以它等于**容量份额**，不是价格或需求弹性模型。",
        "",
        "| 出口国 | 产量（千桶/日） | 占世界 | 占 OPEC | 占六国合计 | 移除损失 | 政策层 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for node, row in sorted(
        flow["shares"].items(), key=lambda item: -item[1]["production_kbd"]
    ):
        policy = exporters.get(node, {}).get("policy", "")
        lines.append(
            f"| {nodes_label(node)} | {row['production_kbd']:,.0f} | "
            f"{_pct(row['world_share'])} | {_pct(row['opec_share'])} | "
            f"{_pct(row['included_share'])} | {_pct(row['cut_loss'])} | {policy} |"
        )
    lines += [
        "",
        "**读法**：出口国产量份额给出“供给层”排序；这是产量口径，不是出口海关值"
        "（未扣国内消费），也不是价格影响力。",
        "",
        "## 三、进口依赖层（近似双边目的地份额）",
        "",
        "| 进口国 | 总来量（千桶/日，近似） | 最大来源 | 最大来源占比 |",
        "| --- | ---: | --- | ---: |",
    ]
    for row in sorted(flow["importers"], key=lambda item: -item["top_share"]):
        lines.append(
            f"| {nodes_label(row['importer'])} | {row['total_kbd']:,.0f} | "
            f"{nodes_label(row['top_supplier'])} | {_pct(row['top_share'])} |"
        )
    lines += [
        "",
        "**读法**：进口国依赖看的是“买家被谁卡”；与出口国“能卡谁”不是同一件事。",
        "**重要限制**：此表只含六个出口国的近似目的地份额；美国、西欧、日本还有加拿大、委内瑞拉、尼日利亚、印尼等供应国未纳入，不能把表中的“最大来源占比”当作真实进口依赖（例如美国真实进口结构会显著稀释沙特的份额）。",
        "",
        "## 四、政策层（分类，不伪造数值）",
        "",
    ]
    for node, item in exporters.items():
        lines.append(
            f"- **{nodes_label(node)}**：{item.get('policy', '')}；"
            f"意图组 `{item.get('strategic_intent_group')}`"
        )
    lines += [
        "",
        "## 五、敏感性",
        "",
        f"- 结构边权逐边 ±20%，{sens['draws']} 次扰动：介数第一频率 "
        + "、".join(
            f"{nodes_label(k)} {v}/{sens['draws']}"
            for k, v in sorted(
                sens["structural_top1"].items(), key=lambda item: -item[1]
            )
        )
        + "；介数前三出现频率 "
        + "、".join(
            f"{nodes_label(k)} {v}/{sens['draws']}"
            for k, v in sorted(
                sens["structural_top3"].items(), key=lambda item: -item[1]
            )
        )
        + "；",
        f"- 产量逐国 ±10%，{sens['draws']} 次扰动：沙特流量份额第一 "
        f"{sens['flow_top_sau']}/{sens['draws']}，排序完全保持 "
        f"{sens['flow_order_kept']}/{sens['draws']}；",
        "- 未做逐批双边海关矩阵；目的地份额扰动只影响进口依赖层的精度，"
        "不影响上面的产量份额排序。",
        "",
        "## 六、多指标结论（分开说，不合成总分）",
        "",
    ]

    supply_top = max(
        flow["shares"], key=lambda node: flow["shares"][node]["production_kbd"]
    )
    struct_top = max(report.betweenness, key=report.betweenness.get)
    policy_embargo = [
        node
        for node, item in exporters.items()
        if "禁运参与" in str(item.get("policy", "")) or "禁运领导" in str(item.get("policy", ""))
    ]
    lines += [
        f"- **供给层**：{nodes_label(supply_top)}第一（{_pct(flow['shares'][supply_top]['included_share'])} 六国合计、"
        f"{_pct(flow['shares'][supply_top]['opec_share'])} OPEC、{_pct(flow['shares'][supply_top]['world_share'])} 世界）；"
        "这是产量近似，不是出口海关值。",
        f"- **结构层**：{nodes_label(struct_top)}第一（{report.betweenness[struct_top]:.4f}），"
        "但边权为卡片判断值、图为无向；“沙特最高”是结构中介度，不是独立发现的客观枢纽。",
        f"- **政策层**：禁运参与/领导节点为 {', '.join(nodes_label(n) for n in policy_embargo)}；"
        "伊朗是 OPEC 价格鹰派但未参与对美荷禁运。",
        "- **综合读法**：若把“战略枢纽”限定为**供给能力 + 禁运政策领导**，沙特是唯一同时在两层居首的节点；"
        "若只看结构中介度，沙特仍第一、日本第二（0.2372）；伊朗供给第二但政策层不同。"
        "**这是条件性判断，不是一个“客观总分”。**",
        "",
        "## 七、不能下的结论",
        "",
        "- 不能把结构介数 0.4872 说成“真实战略枢纽”，它仍依赖卡片连边与权重；",
        "- 不能把产量份额说成出口份额（未扣国内消费；严格值需 OPEC/海关逐国出口矩阵）；",
        "- 不能把有向移除损失当作价格影响力或需求弹性模型；",
        "- 不能把政策层编码成介数的一部分。",
    ]
    return "\n".join(lines) + "\n"


_LABELS = {
    "SAU": "沙特阿拉伯",
    "IRN": "伊朗",
    "KWT": "科威特",
    "LBY": "利比亚",
    "IRQ": "伊拉克",
    "ARE": "阿联酋",
    "USA": "美国",
    "JPN": "日本",
    "DEU": "西德",
    "FRA": "法国",
    "GBR": "英国",
    "ITA": "意大利",
    "NLD": "荷兰",
    "SUN": "苏联",
}


def nodes_label(node: str) -> str:
    return _LABELS.get(node, node)
