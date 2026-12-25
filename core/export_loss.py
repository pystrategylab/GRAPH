"""出口收入卫星账：不进入级联，只算「源国受损 → 目标国出口收入损失」。

为什么要卫星账（2026-12-13）：
    想给 BIS 卡补“美国出口方损失”，但 `nx.Graph` 是无向单边，反向边会覆盖
    原有的 `USA→CHN` sanction 边；实测中国从 37.9 掉到 25.1，美国没动。
    在改成多重边/显式方向之前，先用一个**不碰图**的卫星账回答“美国出口收入
    暴露多少”，并明确标注它不是级联结果，不能和受害国 GDP 损失直接比。

公式：
    export_revenue_loss_pct = 源国 damage_pct × 对目标国的出口占比
    gdp_loss_pct = export_revenue_loss_pct × 出口收入 / GDP

三个输入都是外部给定：源国受损来自主推演；出口占比、出口收入来自卡片，
没有发票就标 judgment/低置信。
"""

from __future__ import annotations

from typing import Any

from .cards import Card


def settle(card: Card, data: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """按卡片 ``export_loss`` 列表逐条算卫星账；不修改主推演的任何读数。"""
    actors = {actor.id: actor for actor in card.actors}
    rows: list[dict[str, Any]] = []
    for item in card.export_loss:
        source_id = str(item.get("source") or "")
        target_id = str(item.get("target") or "")
        source = data.get(source_id) or {}
        target = actors.get(target_id)
        damage = float(source.get("damage_pct") or 0.0)
        share = float(item.get("share") or 0.0)
        revenue = float(item.get("export_revenue_usd_bn") or 0.0)
        gdp = float(target.attrs.get("gdp_usd_tn") or 0.0) if target else 0.0
        revenue_loss = damage * share
        gdp_loss = (
            revenue_loss * revenue / (gdp * 1000.0) if gdp > 0 and revenue > 0 else None
        )
        rows.append(
            {
                "source": source_id,
                "target": target_id,
                "source_damage_pct": round(damage, 2),
                "export_share": share,
                "export_revenue_usd_bn": revenue,
                "revenue_loss_pct": round(revenue_loss, 2),
                "gdp_loss_pct": round(gdp_loss, 3) if gdp_loss is not None else None,
                "note": str(item.get("note") or ""),
            }
        )
    return rows


def format_rows(rows: list[dict[str, Any]]) -> list[str]:
    """把卫星账排成人话；明确它是独立账，不是名次的一部分。"""
    lines: list[str] = []
    for row in rows:
        gdp = (
            f"{row['gdp_loss_pct']:.3f}% GDP"
            if row["gdp_loss_pct"] is not None
            else "GDP 口径不可用"
        )
        lines.append(
            f"  {row['source']} 受损 {row['source_damage_pct']:.2f}% × "
            f"对 {row['target']} 出口占比 {row['export_share']:.0%} "
            f"→ {row['target']} 出口收入损失 {row['revenue_loss_pct']:.2f}%"
            f"（{gdp}；卫星账，不入级联）"
        )
        if row["note"]:
            lines.append(f"     注：{row['note']}")
    return lines
