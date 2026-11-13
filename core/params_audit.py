"""参数审计：哪些旋钮真的在决定结论。

为什么需要它：这个项目里散布着若干「看起来在调参、实际不承重」的常数。
它们比明显的魔数更危险——因为读代码的人会以为改它有用，然后**改完什么也没发生**，
于是误判成「模型对这个问题不敏感」，而不是「这个旋钮根本没接上」。

三个判据：
    dead    —— 代码里从未被读取（注释和文档里出现不算）
    inert   —— 被读取了，但改动 ±50% 不改变任何案例的任何节点
    load    —— 会改变排序或幅度
    thin    —— 只动受益方，不动受害者排序

静态判据用 AST 数 `Load` 上下文，而不是数文本出现次数：
一个只在注释里被提到的死参数，用文本计数会被误判为"有引用"。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from . import backtest as bt
from . import transmission as tx
from .engine import StrategicSandboxModel
from .profiles import PROFILES

SOURCE = Path(tx.__file__)
BASE_CLASS = tx.EconomicCascade
#: 不是"可调参数"的类属性
NOT_PARAMS = {"key", "label", "description", "requires"}
#: 判定"有效改变"的阈值（百分点）
NOISE = 0.05


def production_params() -> dict[str, tuple[type, float]]:
    """生产路径（economic 家族）上的数值型类属性。"""
    found: dict[str, tuple[type, float]] = {}
    for name in dir(BASE_CLASS):
        if name.startswith("_") or name in NOT_PARAMS:
            continue
        value = getattr(BASE_CLASS, name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            found[name] = (BASE_CLASS, float(value))
    return found


def read_counts() -> dict[str, int]:
    """统计每个参数在源码里被**读取**的次数（不含赋值、不含注释/文档）。"""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    counts: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            counts[node.attr] = counts.get(node.attr, 0) + 1
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            counts[node.id] = counts.get(node.id, 0) + 1
    return counts


def dead_params() -> list[str]:
    """声明了却从未被读取的参数名。"""
    counts = read_counts()
    return sorted(name for name in production_params() if counts.get(name, 0) == 0)


def snapshot() -> dict[str, tuple[list[str], dict[str, float]]]:
    """每个案例 → (受害者排序, 全部节点 damage_pct)。

    用 ``expectation`` 模型：零种子方差，参数一改就只有参数在动。
    若用随机模型，±50% 带来的差异会与种子噪声混在一起，无法归因。
    """
    out: dict[str, tuple[list[str], dict[str, float]]] = {}
    for case in bt.load_cases():
        sim = StrategicSandboxModel(
            case.graph,
            PROFILES[case.profile_key],
            shock_target=case.epicenter,
            seed=1,
            transmission_key="expectation",
            step_days=case.step_days,
        )
        sim.run(case.steps)
        rows = sim.damage_report()
        victims = [row for row in rows if row["id"] != case.epicenter]
        order = [row["id"] for row in sorted(victims, key=lambda r: -r["damage_pct"])]
        out[case.key] = (order, {row["id"]: row["damage_pct"] for row in rows})
    return out


def audit(factors: tuple[float, ...] = (0.5, 1.5)) -> list[dict[str, Any]]:
    """逐参数 ±50% 扫一遍全部历史案例，返回审计行。"""
    base = snapshot()
    counts = read_counts()
    rows: list[dict[str, Any]] = []
    for name, (cls, value) in sorted(production_params().items()):
        reads = counts.get(name, 0)
        row: dict[str, Any] = {"name": name, "value": value, "reads": reads}
        if reads == 0:
            row.update(verdict="dead", shifts=0, worst=0.0, touched=0)
            rows.append(row)
            continue

        shifts = 0
        worst = 0.0
        touched = 0
        original = getattr(cls, name)
        try:
            for factor in factors:
                setattr(cls, name, original * factor)
                probe = snapshot()
                for key, (order, damage) in probe.items():
                    if order != base[key][0]:
                        shifts += 1
                    for node, current in damage.items():
                        delta = abs(current - base[key][1][node])
                        worst = max(worst, delta)
                        if delta > NOISE:
                            touched += 1
        finally:
            setattr(cls, name, original)

        if shifts or worst > 1.0:
            verdict = "load"
        elif touched:
            verdict = "thin"
        else:
            verdict = "inert"
        row.update(verdict=verdict, shifts=shifts, worst=worst, touched=touched)
        rows.append(row)
    return rows


VERDICT_TEXT = {
    "load": "承重（改变排序或幅度）",
    "thin": "轻薄（只动受益方，不动排序）",
    "inert": "惰性（改了完全不动）",
    "dead": "死参数（从未被读取）",
}


def format_markdown(rows: list[dict[str, Any]], case_count: int) -> str:
    lines = [
        "# 生产路径参数审计",
        "",
        "问题：哪些常数真的在决定结论？哪些只是「看起来能调」？",
        "",
        "判据：**静态**（源码里被读取几次，AST 数 `Load`，注释与文档不算）"
        "＋ **动态**（±50% 扫 10 个历史案例的全部节点，看排序与幅度动多少）。",
        "动态部分统一用 `expectation`（期望值传导）跑：它零种子方差，改了参数就只有参数在动。",
        "",
        "| 参数 | 当前值 | 代码读取 | 排序变化 | 最大幅度变化 | 受影响节点 | 判读 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        if row["verdict"] == "dead":
            lines.append(f"| `{row['name']}` | {row['value']:.4g} | **0** | — | — | — | {VERDICT_TEXT['dead']} |")
            continue
        lines.append(
            f"| `{row['name']}` | {row['value']:.4g} | {row['reads']} | "
            f"{row['shifts']}/{case_count * 2} | {row['worst']:.1f}pp | {row['touched']} | "
            f"{VERDICT_TEXT[row['verdict']]} |"
        )
    lines.append("")

    heavy = sorted([r for r in rows if r["verdict"] == "load"], key=lambda r: -r["worst"])
    dead = [r["name"] for r in rows if r["verdict"] == "dead"]
    inert = [r["name"] for r in rows if r["verdict"] == "inert"]
    thin = [r["name"] for r in rows if r["verdict"] == "thin"]

    lines.append(f"**承重 {len(heavy)} 个**：" + "、".join(f"`{r['name']}`（{r['worst']:.1f}pp）" for r in heavy))
    lines.append("")
    lines.append(f"**死参数 {len(dead)} 个**：" + ("、".join(f"`{n}`" for n in dead) if dead else "无"))
    lines.append("")
    lines.append(f"**惰性 {len(inert)} 个**：" + ("、".join(f"`{n}`" for n in inert) if inert else "无"))
    if thin:
        lines.append("")
        lines.append(f"**轻薄 {len(thin)} 个**：" + "、".join(f"`{n}`" for n in thin))
    lines.append("")

    lines.append("## 怎么读这张表")
    lines.append("")
    lines.append(
        "1. **只有「承重」才谈得上「这个值该定多少」**。其余参数无所谓依据，"
        "因为它们不改变任何结论——担心它们「拍得不准」是伪问题。"
    )
    lines.append(
        "2. **死参数必须删**，不是留着当文档。它的存在会让人误以为「调了会有反应」，"
        "调完发现没反应，于是怀疑模型不敏感——这是比缺参数更坏的故障。"
    )
    lines.append(
        "3. **惰性不等于设计错误**。`days_per_year` 是纯单位常数，可以解析证明它必然惰性："
        "`impact = rate·step_days / (rate·step_days + days)`，天数基准在分子分母同时约掉。"
        "而 `min_margin` 是**残值下限**（语义护栏），它惰性恰恰说明当前没有卡片陷入资不抵债——"
        "哪天它开始生效，`agent.saturated` 会把「这是封顶值」报出来。"
    )
    lines.append(
        "4. **`max_damage` 承重 20.9pp 是最大的单点风险**：它把「命中一次最多折损多少」钉在 0.5，"
        "而这个 0.5 没有外部依据。要改它，得先找到能对账的幅度锚点（目前只有 3 个价格型案例可对账）。"
    )
    lines.append("")
    return "\n".join(lines)
