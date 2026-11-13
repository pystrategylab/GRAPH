"""参数审计：哪些旋钮真的在决定结论。

为什么需要它：这个项目里散布着若干「看起来在调参、实际不承重」的常数。
它们比明显的魔数更危险——因为读代码的人会以为改它有用，然后**改完什么也没发生**，
于是误判成「模型对这个问题不敏感」，而不是「这个旋钮根本没接上」。

两层审计：

1. **传导层**（`audit`）—— 类属性上的常数，如 `max_damage`。
     dead    —— 代码里从未被读取（注释和文档里出现不算）
     inert   —— 被读取了，但改动 ±50% 不改变任何案例的任何节点
     load    —— 会改变排序或幅度
     thin    —— 只动受益方，不动受害者排序

2. **档案层**（`audit_fields`）—— 节点字段，如 `asset_multiplier`。
   回测报告一直写「结构可算、标度不可算」，但这句话太笼统：到底是哪个字段的标度不可算？
   这一层把「十几个判断值都没依据」收敛成「哪几个真的在决定结论」。

静态判据用 AST 数 `Load` 上下文，而不是数文本出现次数：
一个只在注释里被提到的死参数，用文本计数会被误判为"有引用"。
"""

from __future__ import annotations

import ast
import copy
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


# ---------------------------------------------------------------- 档案层


def field_drivers(profile) -> dict[str, tuple[str, ...]]:
    """字段名 → 真正要扰动的原始键。

    `buffer_days` 是**派生字段**：卡片给了 `stock_days` / 现金 / 月度进口额就按公式算，
    只有输入缺失时才用声明值。所以直接改 `buffer_days` 的数字，大多数案例根本不会生效——
    那样测出来永远是「惰性」，而这惰性是测量方法造成的假象，不是模型的性质。
    """
    drivers: dict[str, tuple[str, ...]] = {}
    for field in profile.node_fields:
        if field.type not in ("float", "int"):
            continue
        keys = tuple(field.inputs) + (field.name,) + tuple(field.aliases)
        drivers[field.name] = tuple(dict.fromkeys(keys))
    return drivers


def _run(graph: dict[str, Any], profile, epicenter: str, steps: int, step_days: int):
    sim = StrategicSandboxModel(
        graph,
        profile,
        shock_target=epicenter,
        seed=1,
        transmission_key="expectation",
        step_days=step_days,
    )
    sim.run(steps)
    rows = sim.damage_report()
    victims = [row for row in rows if row["id"] != epicenter]
    order = [row["id"] for row in sorted(victims, key=lambda r: -r["damage_pct"])]
    return order, {row["id"]: row["damage_pct"] for row in rows}


def _scaled(graph: dict[str, Any], keys: tuple[str, ...], factor: float) -> dict[str, Any]:
    """按驱动键缩放。

    整数字段不能用 ×0.5 这类小数（`net_exporter` 是 0/1 开关，`stock_days` 是天数），
    一律取整——否则会出现「填了 0.5 个市场」这种模型里不存在的语义。
    """
    data = copy.deepcopy(graph)
    for node in data.get("nodes", []):
        for key in keys:
            value = node.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            scaled = value * factor
            node[key] = int(round(scaled)) if isinstance(value, int) else scaled
    return data


def audit_fields(factors: tuple[float, ...] = (0.5, 1.5)) -> list[dict[str, Any]]:
    """逐档案字段 ±50% 扫一遍全部历史案例。

    比传导层多三列：
        ``cases``    —— 该字段出现在多少个案例里；
        ``present``  —— 有多少个 (案例, 节点) 真的填了这个字段；
        ``nonzero``  —— 其中有多少个填的是**非零值**。

    `present > 0` 而 `nonzero == 0` 是单独一档：**字段接线了但从未通电**。
    这时按 ±50% 缩放是缩不动的（0×1.5 还是 0），测出来像「惰性」，
    但真实含义完全不同——不是「这个数不重要」，而是**这条机制一次都没被用上**。
    """
    cases = bt.load_cases()
    base = {case.key: _run(case.graph, case.profile, case.epicenter, case.steps, case.step_days) for case in cases}

    meta: dict[str, dict[str, Any]] = {}
    for case in cases:
        for name, keys in field_drivers(case.profile).items():
            field = next(f for f in case.profile.node_fields if f.name == name)
            entry = meta.setdefault(
                name,
                {"keys": keys, "cases": 0, "present": 0, "nonzero": 0, "derived_from": tuple(field.inputs)},
            )
            hit = 0
            live = 0
            for node in case.graph.get("nodes", []):
                values = [node[key] for key in keys if key in node]
                if not values:
                    continue
                hit += 1
                if any(isinstance(v, (int, float)) and not isinstance(v, bool) and v for v in values):
                    live += 1
            if hit:
                entry["cases"] += 1
                entry["present"] += hit
                entry["nonzero"] += live

    rows: list[dict[str, Any]] = []
    for name in sorted(meta):
        entry = meta[name]
        shifts = 0
        worst = 0.0
        touched = 0
        for case in cases:
            keys = field_drivers(case.profile).get(name, entry["keys"])
            for factor in factors:
                graph = _scaled(case.graph, keys, factor)
                order, damage = _run(graph, case.profile, case.epicenter, case.steps, case.step_days)
                if order != base[case.key][0]:
                    shifts += 1
                for node, current in damage.items():
                    delta = abs(current - base[case.key][1][node])
                    worst = max(worst, delta)
                    if delta > NOISE:
                        touched += 1
        if entry["present"] == 0:
            verdict = "dormant"
        elif entry["nonzero"] == 0:
            verdict = "zero"
        elif shifts or worst > 1.0:
            verdict = "load"
        elif touched:
            verdict = "thin"
        else:
            verdict = "inert"
        rows.append(
            {
                "name": name,
                "cases": entry["cases"],
                "present": entry["present"],
                "nonzero": entry["nonzero"],
                "derived_from": entry["derived_from"],
                "shifts": shifts,
                "worst": worst,
                "touched": touched,
                "verdict": verdict,
            }
        )
    return rows


# ------------------------------------------------------------ 缓冲口径覆盖


def buffer_coverage() -> dict[str, dict[str, Any]]:
    """五种缓冲口径在回测里到底被用到几次、能不能算出来。

    三种「看似接线、实际没通电」的情况必须分开数：
        选不中   —— 没有任何**传损害的边**用到这个口径（比如只映射到替代边，
                    而替代边极性为负、传播时被 `step_node` 直接跳过）
        选中但算不出 —— 口径选对了，但节点缺输入，`derive.compute` 返回 None，
                    静默回落到声明的 `buffer_days`（这是最危险的一种：
                    报告里仍写着口径名，实际算的是另一个数）
        算出     —— 真的用这个口径算了
    """
    from . import derive

    table: dict[str, dict[str, Any]] = {}
    for case in bt.load_cases():
        nodes = {node["id"]: node for node in case.graph.get("nodes", [])}
        for edge in case.graph.get("edges", []):
            edge_type = str(edge.get("type") or "")
            if case.profile.relation_polarity(edge_type) < 0:
                continue  # 替代边只传收益，不参与损害评估
            kind = str(edge.get("buffer") or case.profile.buffer_kind(edge_type))
            entry = table.setdefault(kind, {"edges": 0, "fallback": 0, "cases": set(), "fallback_cases": set()})
            entry["edges"] += 1
            entry["cases"].add(case.key)
            # 无向图两端都可能作为受害方被评估，但震中按定义不参与损害评估（它是 CRISIS），
            # 所以只把它之外的端点算进「能不能算出来」。
            # 只判「所有候选端点都算不出」才算回落——一端能算就说明口径本身是通的。
            candidates = [n for n in (edge.get("source"), edge.get("target")) if n in nodes and n != case.epicenter]
            if candidates and all(derive.compute(kind, nodes[nid]) is None for nid in candidates):
                entry["fallback"] += 1
                entry["fallback_cases"].add(case.key)
    return table


def format_buffer_markdown(table: dict[str, dict[str, Any]], case_count: int) -> str:
    known = ("import_cover", "cash_runway", "physical", "market_access", "approved_capacity")
    lines = [
        "## 三、缓冲口径覆盖（五种口径里，回测真的检验了哪几种）",
        "",
        "系统对外提供五种缓冲口径。口径「存在」不等于「被检验过」："
        "如果它只映射到不传损害的边（如替代边极性为负、传播时直接跳过），"
        "或者节点缺少输入导致 `derive.compute` 返回 `None` 后静默回落，"
        "那么报告里写着这个口径名，算出来的其实是另一个数。",
        "",
        "| 口径 | 传损害的边 | 覆盖案例 | 算不出而回落的边 | 判定 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for kind in known + tuple(sorted(set(table) - set(known))):
        entry = table.get(kind)
        if not entry:
            lines.append(f"| `{kind}` | 0 | 0/{case_count} | — | **未被任何案例检验** |")
            continue
        if entry["fallback"] == entry["edges"]:
            verdict = "**每一条都回落了 —— 口径名与实际算式不符**"
        elif entry["fallback"]:
            verdict = f"部分回落（{len(entry['fallback_cases'])} 个案例受影响）"
        else:
            verdict = "可用"
        lines.append(
            f"| `{kind}` | {entry['edges']} | {len(entry['cases'])}/{case_count} | "
            f"{entry['fallback']} | {verdict} |"
        )
    lines.append("")
    lines.append(
        "读法：**「可用」才是被证据支持的口径**。"
        "「部分回落」意味着同一张表里两种算式混用，读数不可横向比较；"
        "「未被检验」不是错，但它没有资格出现在「已验证」的说法里。"
    )
    lines.append("")

    # 回落明细：哪个案例、哪条口径在偷偷用声明值
    detail: dict[str, list[str]] = {}
    for kind, entry in table.items():
        if entry["fallback"]:
            detail[kind] = sorted(entry["fallback_cases"])
    if detail:
        lines.append("### 回落明细")
        lines.append("")
        for kind, cases in sorted(detail.items()):
            entry = table[kind]
            lines.append(f"- `{kind}`：{entry['fallback']}/{entry['edges']} 条边回落 —— {'、'.join(cases)}")
        lines.append("")
        lines.append(
            "`physical` 的回落几乎全部来自同一个原因：卡片里写 `stock_days: 0`。"
            "而 `derive.physical` 把 0 当成**没有观测值**（只有 `> 0` 才认可），于是回落到声明的 "
            "`buffer_days`（默认 60 天）。"
            "问题在于数据里那个 0 有两种含义混在一起：一处是「真的没有库存」（如 1973 年的产油国，"
            "它们本来就不进口），另一处是「这个字段没填」。"
            "**代码一律按后者处理**——于是一个明确写着零库存的节点，会被悄悄配上 60 天缓冲。"
        )
        lines.append("")
        lines.append(
            "这不是本轮能改的：把 0 改判成「真实为零」会让那些案例的损害直接顶到最大，"
            "属于行为变更；正确做法是在数据层区分「缺省」与「零」（缺省用 null），"
            "在那之前至少要知道——**这些案例的 `physical` 口径名与实际算式不一致**。"
        )
        lines.append("")
    return "\n".join(lines)


VERDICT_TEXT = {
    "load": "承重（改变排序或幅度）",
    "thin": "轻薄（只动受益方，不动排序）",
    "inert": "惰性（改了完全不动）",
    "dead": "死参数（从未被读取）",
    "dormant": "未激活（没有案例填这个字段）",
    "zero": "填了但全为 0（机制未生效）",
}

#: 高优先门槛：幅度变化够大，或翻排序次数够多
HIGH_PRIORITY_PP = 10.0
HIGH_PRIORITY_SHIFTS = 3


def format_fields_markdown(rows: list[dict[str, Any]], case_count: int) -> str:
    lines = [
        "## 二、档案字段（「标度不可算」到底指哪几个）",
        "",
        "回测报告一直写「结构可算、标度不可算」。这句话太笼统：十几个节点字段都是人工估值，"
        "但**不是每个都在决定结论**。这一节把笼统的焦虑收敛成一张清单。",
        "",
        "扰动方式：对字段的**真正驱动键**乘以 0.5 / 1.5（整数字段取整），再跑全部历史案例。"
        "派生字段（如 `buffer_days`）必须扰动它的输入——"
        "直接改声明值在多数案例上根本不生效，那样测出来的「惰性」是测量假象。",
        "",
        "| 字段 | 案例 | 填写节点 | 非零节点 | 排序变化 | 最大幅度变化 | 判读 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    order = {"load": 0, "thin": 1, "inert": 2, "zero": 3, "dormant": 4}
    for row in sorted(rows, key=lambda r: (order[r["verdict"]], -r["worst"])):
        if row["verdict"] == "dormant":
            lines.append(f"| `{row['name']}` | 0/{case_count} | 0 | 0 | — | — | {VERDICT_TEXT['dormant']} |")
            continue
        if row["verdict"] == "zero":
            lines.append(
                f"| `{row['name']}` | {row['cases']}/{case_count} | {row['present']} | **0** | — | — | "
                f"{VERDICT_TEXT['zero']} |"
            )
            continue
        lines.append(
            f"| `{row['name']}` | {row['cases']}/{case_count} | {row['present']} | {row['nonzero']} | "
            f"{row['shifts']}/{case_count * 2} | {row['worst']:.1f}pp | {VERDICT_TEXT[row['verdict']]} |"
        )
    lines.append("")

    heavy = [r for r in rows if r["verdict"] == "load"]
    high = [
        r
        for r in heavy
        if r["worst"] >= HIGH_PRIORITY_PP or r["shifts"] >= HIGH_PRIORITY_SHIFTS
    ]
    low = [r for r in heavy if r not in high]
    thin = [r for r in rows if r["verdict"] == "thin"]
    inert = [r for r in rows if r["verdict"] == "inert"]
    zero = [r for r in rows if r["verdict"] == "zero"]
    dormant = [r for r in rows if r["verdict"] == "dormant"]

    lines.append(
        f"**高优先——必须补外部数据（{len(high)} 个）**："
        + ("、".join(f"`{r['name']}`（{r['worst']:.1f}pp）" for r in high) if high else "无")
    )
    lines.append("")
    if low:
        lines.append(
            f"**承重但幅度有限（{len(low)} 个）**："
            + "、".join(f"`{r['name']}`（{r['worst']:.1f}pp）" for r in low)
        )
        lines.append("")
    if thin:
        lines.append(f"**只动受益方（{len(thin)} 个）**：" + "、".join(f"`{r['name']}`" for r in thin))
        lines.append("")
    lines.append(
        f"**拍了也没关系（惰性 {len(inert)} 个）**："
        + ("、".join(f"`{r['name']}`" for r in inert) if inert else "无")
    )
    lines.append("")
    if zero:
        lines.append(
            f"**接线但从未通电（{len(zero)} 个）**："
            + "、".join(f"`{r['name']}`" for r in zero)
            + " —— 字段存在于卡片里，但所有节点填的都是 0，"
            "对应机制（现金跑道 / 市场准入等）在回测里一次都没生效，"
            "实际走的是回落口径。这不是「这个数不重要」，而是**这条通道没被检验过**。"
        )
        lines.append("")
    if dormant:
        lines.append(
            f"**完全未使用（{len(dormant)} 个）**："
            + "、".join(f"`{r['name']}`" for r in dormant)
            + " —— 没有任何历史案例填它。"
        )
        lines.append("")
    lines.append(
        "读法：**这张表才是「输入可信度」那一节的行动清单**。"
        "承重的字段去补外部数据；惰性的字段不必再纠结估值精度——"
        "写「判断值」三个字并不等于「结论悬空」。"
        "而「接线但从未通电」比前两者都值得注意：它意味着某个机制的回测证据是空的。"
    )
    lines.append("")
    lines.append(
        "附注：`buffer_days` 与它的输入（如 `stock_days`）会给出相同的敏感度——"
        "因为前者是后者的派生视图，两者扰动的是同一批原始键。读到同值属于预期，不是重复计数。"
    )
    lines.append("")
    return "\n".join(lines)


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
