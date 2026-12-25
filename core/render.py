"""网络可视化：直接把图渲染成 HTML 字符串。

原实现 ``net.save_graph("tactix_map.html")`` 写死全局文件，多用户/并发会互相覆盖串图，
且每次 rerun 都产生磁盘 IO。这里改为内存渲染并内联静态资源，可直接嵌入 iframe。
"""

from __future__ import annotations

from typing import Any

import networkx as nx
from pyvis.network import Network

from .metrics import TopologyReport
from .profiles import Profile

PALETTE = ("#E74C3C", "#3498DB", "#2ECC71", "#F1C40F", "#9B59B6", "#1ABC9C")
BG_COLOR = "#1E1E1E"
FALLBACK_EDGE = ("#888888", False)

#: 状态 → (描边色, 描边宽度)。Recovered 用灰边表示"已出清但曾受创"。
STATUS_STYLE = {
    "Crisis": ("#FF0000", 4),
    "Affected": ("#FF8800", 4),
    "Recovered": ("#888888", 2),
}
STATUS_LABELS = {
    "Stable": "稳定",
    "Crisis": "震中",
    "Affected": "受创",
    "Recovered": "已出清",
}


def _relation_style(profile: Profile, rel_type: Any) -> tuple[str, bool | list[int]]:
    for style in profile.relations:
        if style.key == rel_type:
            dashes = list(style.dashes) if isinstance(style.dashes, tuple) else style.dashes
            return style.color, dashes
    return FALLBACK_EDGE


def _node_tooltip(profile: Profile, attrs: dict[str, Any], hub: float) -> str:
    lines = [f"实体: {attrs.get('label', '')}", f"{profile.power_label}: {float(attrs.get('power', 0)):.1f}"]
    for field in profile.node_fields:
        if field.name not in attrs:
            continue
        value = attrs[field.name]
        shown = f"{value:.2f}" if isinstance(value, float) else f"{value}"
        suffix = f" {field.unit}" if field.unit else ""
        lines.append(f"{field.tooltip}: {shown}{suffix}")
    status = attrs.get("status", "Stable")
    lines.append(f"状态: {STATUS_LABELS.get(status, status)}")
    gain = float(attrs.get("gain_pct", 0) or 0)
    if gain > 0:
        lines.append(f"承接转单: +{gain:.1f}%")
    fb_rev = float(attrs.get("feedback_rev_pct", 0) or 0)
    fb_gdp = float(attrs.get("feedback_pct", 0) or 0)
    if fb_rev > 0 or fb_gdp > 0:
        lines.append(f"反向需求/出口回流: 收入 -{fb_rev:.1f}% / 实体 -{fb_gdp:.2f}%")
    fin_loss = float(attrs.get("finance_loss_pct", 0) or 0)
    fx_dep = float(attrs.get("fx_depreciation_pct", 0) or 0)
    spread = float(attrs.get("spread_bps", 0) or 0)
    if fin_loss > 0 or fx_dep > 0 or spread > 0:
        lines.append(f"金融/汇率冲击: 贬值 {fx_dep:.1f}% / 利差 +{spread:.0f}bp / 实体 -{fin_loss:.2f}%")
    lines.append(f"{profile.hub_label}: {hub:.3f}")
    return "\n".join(lines)


def render_network_html(
    graph: nx.Graph,
    report: TopologyReport,
    profile: Profile,
    height: int = 600,
) -> str:
    net = Network(
        height=f"{height}px",
        width="100%",
        bgcolor=BG_COLOR,
        font_color="white",
        directed=False,
        cdn_resources="in_line",  # 自包含，避免 iframe 内相对路径 404
    )
    net.force_atlas_2based()

    camp_index = report.community_index()
    for node_id, attrs in graph.nodes(data=True):
        index = camp_index.get(node_id, 0)
        color = PALETTE[index % len(PALETTE)]
        status = attrs.get("status", "Stable")
        gain = float(attrs.get("gain_pct", 0) or 0)
        # 受益方用绿色描边：它没有被传染，只是承接了别人让出的份额
        border, border_width = ("#2ECC71", 3) if gain > 0 else STATUS_STYLE.get(status, (color, 2))
        net.add_node(
            str(node_id),
            label=str(attrs.get("label", node_id)),
            size=max(float(attrs.get("power", 10)) * 0.4, 10),
            title=_node_tooltip(profile, attrs, report.betweenness.get(node_id, 0.0)),
            color={"background": color, "border": border},
            borderWidth=border_width,
        )

    for source, target, data in graph.edges(data=True):
        edge_color, dashes = _relation_style(profile, data.get("type"))
        weight = float(data.get("weight", 1) or 1)
        evidence = ""
        if "mentions" in data:
            evidence = f"\n事件报道量: {data['mentions']}（语调 {data.get('avg_tone', 0):+.2f}）"
        net.add_edge(
            str(source),
            str(target),
            value=weight,
            title=f"关系: {data.get('type')}\n{profile.weight_label}: {weight:g}{evidence}",
            color=edge_color,
            dashes=dashes,
        )

    # 平行渲染定向反向需求/出口回流边（琥珀色虚线带箭头，不与无向主边冲突）
    for fb in graph.graph.get("feedback_edges") or ():
        src = str(fb.get("source") or "")
        tgt = str(fb.get("target") or "")
        if src not in graph or tgt not in graph:
            continue
        weight = float(fb.get("weight", 5.0) or 5.0)
        parts = [f"关系: 需求回流 / 出口损失 ({src} → {tgt})"]
        if fb.get("share") is not None:
            parts.append(f"暴露占比: {float(fb['share']):.0%}")
        if fb.get("export_revenue_usd_bn") is not None:
            parts.append(f"关联出口额: ${float(fb['export_revenue_usd_bn']):g}B")
        if fb.get("note"):
            parts.append(f"注: {fb['note']}")
        net.add_edge(
            src,
            tgt,
            value=max(1.0, weight * 0.8),
            title="\n".join(parts),
            color="#F39C12",
            dashes=[6, 4],
            arrows="to",
        )

    return net.generate_html()
