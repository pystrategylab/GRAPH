"""通道审计：每条缓冲口径到底有没有通过电。

## 为什么需要「造反例」

本项目已经两次撞上同一个形状：

* 2026 霍尔木兹加的外汇维度（``binding_import``），六国**全取物理**，
  「取到金融」计数 **0** ⇒ 这一轮加的外汇约束**没有改变任何一个数字**；
* ``cash_runway`` 在企业档案里明明接到了 ``capital_flow`` / ``competition`` 两条边，
  但**一次都没进过计算**。

两次都表现为「代码在、字段在、通道从没触发」。而「从没触发」在报告里
长得和「这条通道很稳健」一模一样——这就是阴险的地方。

比喻：装了消防喷淋，但从没点过一次火，你不知道它通不通水。
**验通不通的办法不是读图纸，是点一把火。**

## 这里怎么点火

不伪造史料卡（那会污染回测分母），而是做**单元级反例**：

1. **``cash_runway``**：造一个企业尺度的最小图，边类型走 ``capital_flow``，
   现金给到必然先于其它约束触底 ⇒ 断言「改现金，读数就变」。
2. **``import_cover``**：造一个外储极低的国家 ⇒ 断言 ``binding_import``
   真的取到了金融那一支（``finance_binding=True``）。
3. **``physical``**：现有九国全是它，天然有反例。

判据写成「某条已实现的口径在全部卡片上一次都没触发 ⇒ 判为未接线」，
而不是「没触发就是稳健」。
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from . import derive

__all__ = ["audit_case", "audit_cards", "format_report", "COUNTEREXAMPLES"]


def audit_case(case: Any, model_key: str = "economic", seeds: Iterable[int] = (7,)) -> Counter:
    """跑一个案例并统计每条缓冲口径被 adopt 的次数。

    做法是给**该实例**的 ``assess`` 换个包装（不动类、不动全局），
    每次调用后读 ``agent.buffer_used``——它在 ``assess`` 里一定会被写。
    实例级打补丁不会污染同进程的其他模型。
    """
    from .engine import StrategicSandboxModel

    counts: Counter = Counter()
    for seed in seeds:
        model = StrategicSandboxModel(
            case.graph,
            case.profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key=model_key,
            step_days=case.step_days,
        )
        original = model.transmission.assess

        def wrapped(mdl, agent, source, weight, edge_type="", buffer_override=""):
            result = original(mdl, agent, source, weight, edge_type, buffer_override)
            used = agent.buffer_used or {}
            kind = str(used.get("kind") or "unknown")
            counts[kind] += 1
            if kind == "binding_import":
                # 取出这次到底是不是金融那一支在 binding。buffer_used 里只有
                # 口径名和 basis，没有 inputs，所以按同样输入重算一次拿 inputs。
                computed = derive.compute("binding_import", agent.raw)
                binding = bool((computed.inputs or {}).get("finance_binding")) if computed else False
                counts["binding_import:finance" if binding else "binding_import:physical"] += 1
            return result

        model.transmission.assess = wrapped  # type: ignore[method-assign]
        model.run(case.steps)
    return counts


def audit_cards(cards: Iterable[Any], model_key: str = "economic", seeds: Iterable[int] = (7,)) -> Counter:
    """跑一批卡片，汇总各口径触发次数。"""
    from . import backtest as bt

    total: Counter = Counter()
    for card in cards:
        try:
            total.update(audit_case(bt.card_to_case(card), model_key=model_key, seeds=seeds))
        except Exception:  # 卡的形态不合法时跳过，不让审计本身中断
            continue
    return total


def _mini_graph(nodes: list[dict], edges: list[dict], **extra) -> dict:
    graph = {"nodes": nodes, "edges": edges}
    graph.update(extra)
    return graph


#: 三个**单元级反例**：每个都构造出「这条口径必然先触底」的最小场景。
#: 它们不是史料卡，不参与回测，只用来证明代码路径通水。
COUNTEREXAMPLES: dict[str, dict] = {
    "cash_runway": {
        "why": "企业现金先见底：边类型 capital_flow 在 micro 档案里映射到 cash_runway。",
        "profile": "micro",
        "graph": _mini_graph(
            [
                {"id": "HUB", "label": "母厂", "power": 80, "asset_multiplier": 2.0},
                {"id": "SUB", "label": "子厂", "power": 40, "cash_usd_bn": 0.05, "daily_opex_usd_bn": 0.01},
            ],
            [{"source": "HUB", "target": "SUB", "weight": 10, "type": "capital_flow"}],
        ),
        "epicenter": "HUB",
        "steps": 3,
        "step_days": 30,
    },
    "import_cover": {
        "why": "外储只有几天：库存 200 天，但外储覆盖 15 天 ⇒ 取小必须取到金融。",
        "profile": "macro",
        "graph": _mini_graph(
            [
                {"id": "A", "label": "供给方", "power": 80},
                {
                    "id": "B",
                    "label": "缺汇国",
                    "power": 40,
                    "stock_days": 200,
                    "reserves_usd_bn": 5,
                    "monthly_import_usd_bn": 10,
                    "reserve_currency_issuer": 0,
                    # 触发 binding_import：这个口径才会同时看物理与金融
                    "approved_capacity_share": 0.0,
                },
            ],
            [{"source": "A", "target": "B", "weight": 10, "type": "trade", "buffer": "binding_import"}],
        ),
        "epicenter": "A",
        "steps": 3,
        "step_days": 30,
    },
}


def _build(example: dict):
    from .engine import StrategicSandboxModel
    from .profiles import PROFILES

    profile = PROFILES[example["profile"]]
    return StrategicSandboxModel(
        example["graph"],
        profile,
        shock_target=example["epicenter"],
        seed=7,
        step_days=example["step_days"],
    )


def probe(key: str) -> dict[str, Any]:
    """跑一个反例，返回 {口径, 触发次数, 是否随输入变化}。

    「随输入变化」是关键：口径被 adopt 还不够，还要证明它**真的决定读数**。
    只 adopt 不承重，等于喷淋接了水但阀门没开。
    """
    example = COUNTEREXAMPLES[key]
    counts: Counter = Counter()
    model = _build(example)
    original = model.transmission.assess

    def wrapped(mdl, agent, source, weight, edge_type="", buffer_override=""):
        result = original(mdl, agent, source, weight, edge_type, buffer_override)
        counts[str((agent.buffer_used or {}).get("kind") or "unknown")] += 1
        return result

    model.transmission.assess = wrapped  # type: ignore[method-assign]
    model.run(example["steps"])
    baseline = {row["id"]: row["damage_pct"] for row in model.damage_report()}

    # 把承重输入改差一倍，看读数动不动
    worse = _build(example)
    if key == "cash_runway":
        worse.agents["SUB"].cash_usd_bn = 0.02
        worse.agents["SUB"].raw["cash_usd_bn"] = 0.02
    else:
        worse.agents["B"].reserves_usd_bn = 2
        worse.agents["B"].raw["reserves_usd_bn"] = 2
    worse.run(example["steps"])
    after = {row["id"]: row["damage_pct"] for row in worse.damage_report()}

    return {
        "key": key,
        "why": example["why"],
        "counts": dict(counts),
        "baseline": baseline,
        "worse": after,
        "load_bearing": baseline != after,
    }


def format_report(total: Counter) -> str:
    """把「哪些口径从没触发」直接标出来，而不是留给人去发现。

    ★ 要分两种情况，处置完全不同：

    * **代码没通水**：反例也跑不响 ⇒ 真缺陷；
    * **库内没用到**：反例能跑响，但没有一张卡走这条路 ⇒ 卡库缺口。
      把它混成一句「未接线」，会让人去修一个没坏的代码。
    """
    implemented = set(derive.FORMULAS)
    lines = ["口径                  触发次数  反例", "-" * 40]
    wired = {key: probe(key)["load_bearing"] for key in COUNTEREXAMPLES}
    for kind in sorted(implemented):
        mark = "✅承重" if wired.get(kind) else "—"
        lines.append(f"{kind:<20}{total.get(kind, 0):>8}  {mark}")
    if total.get("binding_import"):
        lines.append(
            f"  └ 其中金融一支承重 {total.get('binding_import:finance', 0)} 次 / "
            f"物理一支承重 {total.get('binding_import:physical', 0)} 次"
        )
    lines.append("")
    unwired = [kind for kind in sorted(implemented) if total.get(kind, 0) == 0 and not wired.get(kind)]
    unused = [kind for kind in sorted(implemented) if total.get(kind, 0) == 0 and wired.get(kind)]
    if unwired:
        lines.append("❌ 无从判断（既没触发、也没反例 ⇒ 补一个反例才能下结论）：" + "、".join(unwired))
    if unused:
        lines.append(
            "⚠️ 库内没用到（反例已证明通水 ⇒ 是卡库缺口，不是代码缺陷）：" + "、".join(unused)
        )
    if not unwired and not unused:
        lines.append("全部口径至少触发一次。")
    if total.get("not_applicable"):
        lines.append(f"（按 net_exporter 短路跳过：{total['not_applicable']} 次）")
    return "\n".join(lines)


def transit_share_coverage(cards: Iterable[Any]) -> list[dict[str, Any]]:
    """列出「物理缓冲还挂在**全部进口**这个分母上」的节点 —— 分母待补清单。

    为什么需要这张表：``transit_import_share`` 默认 1.0，缺省与「真的全部走这条道」
    在数值上**完全一样**。只要没人把它列出来，分母错误就会一直安静地待在库里，
    而且它既不改判据等级也不改等价类（2026-11-14 实测），任何看结论的检查都发现不了。

    排除两类节点，避免清单被噪声灌满：
      · 没有 ``stock_days`` 观测 ⇒ 分母与它无关；
      · ``net_exporter=1`` ⇒ 物理通道被 ``assess()`` 首行短路，这个字段是死字段；
      · 卡上根本没用 ``physical`` 口径 ⇒ 同理（用 ``buffer_policy`` 与边上的显式声明判断）。
    """
    from . import backtest as bt

    rows: list[dict[str, Any]] = []
    for card in cards:
        try:
            case = bt.card_to_case(card)
        except Exception:
            continue
        live = _physical_is_live(case)
        if not live:
            continue
        for node in case.graph.get("nodes", []):
            if int(node.get("net_exporter") or 0) == 1:
                continue
            derived = derive.compute("physical", node)
            if derived is None:
                continue
            share = float(derived.inputs.get("transit_import_share", 1.0))
            if share >= 0.999:
                rows.append(
                    {
                        "card": getattr(card, "key", ""),
                        "label": getattr(card, "label", ""),
                        "node": node.get("label") or node.get("id"),
                        "stock_days": node.get("stock_days"),
                        "share": share,
                    }
                )
    return rows


def _physical_is_live(case: Any) -> bool:
    """这张卡的物理口径会不会进计算。

    两条路径都要看：边上**显式声明**了 ``buffer: physical``，或者 ``buffer_policy``
    把这条边的类型**映射**到物理口径（macro 档案里 ``trade`` 走物理、
    ``sanction`` 走准入；micro 档案默认回落到物理）。只看显式声明会漏掉绝大多数
    史料卡——它们根本不写 ``buffer``，靠的是档案策略。
    """
    profile = getattr(case, "profile", None)
    for edge in case.graph.get("edges", []):
        declared = edge.get("buffer")
        if declared:
            kind = declared
        elif profile is not None:
            kind = profile.buffer_kind(edge.get("type", ""))
        else:
            kind = "physical"
        if kind in derive.PHYSICAL_KINDS:
            return True
    return False


def format_coverage(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "✅ 所有用得上物理缓冲的节点都填了 transit_import_share。"
    lines = [
        f"⚠️ {len(rows)} 个节点仍是「库存 ÷ 全部进口」的分母（保守假设，不是事实）：",
        f"{'卡片':<32}{'节点':<12}{'库存天':>8}",
        "-" * 54,
    ]
    for row in rows:
        lines.append(f"{row['card']:<32}{str(row['node']):<12}{str(row['stock_days']):>8}")
    lines.append("")
    lines.append(
        "处置：有进口来源结构可查就填（分母改动是机制，不是调参）；"
        "没有就留 1.0，但在卡片 notes 里写明「物理缓冲按全部进口计，偏高估」。"
    )
    return "\n".join(lines)

