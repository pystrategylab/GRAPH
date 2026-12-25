"""签核工具包：把"每个字段都要查"压缩成"只需查几个"。

## 为什么需要它

一张 draft 卡有 8—15 个判断字段，29 张卡就是 400 多个待查项。按这个清单去查
史料是不可能完成的，于是签核永远不会发生——**清单越完整，越没人动手**。

但模型里真正决定结论的字段远少于此：
  - 价格型卡的国别次序**完全由** ``commodity_import_share`` 决定
    （``transmission.settle_prices`` 自己写着"国别次序完全由它决定"）；
  - 物理/准入型卡的次序主要由 ``buffer_days`` / ``transit_import_share`` 决定；
  - 监管型卡由 ``regulatory_burden`` + ``fixed_cost_share`` 决定；
  - ``control`` 只在震中身上承重。

所以本模块用**扰动实验**把字段分三档，而不是靠上面的先验去猜：

  承重      改 ±30% 后受损前三的**集合**变了 ⇒ 这个数错了，结论就错，必须查证
  改幅度    集合不变但损伤数字变化超过 1pp ⇒ 影响强度不影响排序，可酌情查证
  惰性      两者都不变 ⇒ 它对**本卡**没有任何影响，留在 ``judgment`` 里是诚实的

## 三条纪律

1. **惰性不等于可以乱填。** 它只说明"本卡结论不依赖它"。换一张卡它可能就承重了，
   而且它仍会进同构坐标（``static_fingerprint`` 读的是卡片输入，不是仿真结果）。
2. **承重字段查清之前，这张卡不该签核。** 这不是流程洁癖：承重字段错 30%，
   排序就变，而排序是回测的主指标。
3. **本工具不签核。** 它只回答"最该先查哪几个"，不回答"查到的值对不对"。

用法：
    python run_signoff_kit.py               # 全部待清账卡（draft + 实验性签核）
    python run_signoff_kit.py --card KEY    # 单张
    python run_signoff_kit.py --write       # 写入 reports/signoff_kit.md
    python run_signoff_kit.py --record      # 把承重字段登记进卡片（Card.settlement 靠它结项）
"""

from __future__ import annotations

import copy
import sys

sys.path.insert(0, ".")

from core import cards as cs
from core.engine import StrategicSandboxModel

REPORT = "reports/signoff_kit.md"

#: 扰动幅度。取 30% 与 ``sensitivity.py`` 同一口径——两处若不同，
#: 「这个字段稳不稳」会得到两个答案。
DELTA = 0.30

#: 判断幅度变化的门槛（pp）。与 ``verdict.TIE_GAP`` 同源：
#: 差不到 0.5pp 的数在本系统里本来就不可区分。
MAGNITUDE_GATE = 1.0

#: 0/1 开关型字段：扰动方式不是乘，而是翻转。
FLAGS = ("net_exporter", "reserve_currency_issuer")

#: 承重字段的**可查性**。这一栏比"承重"更重要：
#: 承重只说明"错了会坏事"，可查性才说明"能不能把它变对"。
#:
#: ``不可查`` 的字段必须写**论证**而不是找数据——把它们留在待办清单里
#: 只会让清单永远清不完。
VERIFIABILITY: dict[str, tuple[str, str]] = {
    "control": ("不可查", "关键环节供给份额，无公开统计；只能写论证"),
    "buffer_days": ("按年代", "有储备/库存序列，但覆盖的是成员国与全球口径，不是逐国"),
    #: 2026-12-05 实测改正：原来标「可查」是错的。公开口径（银行 CIR、公用事业成本率）
    #: 是**总成本率**，而本字段要的是「收入下滑时不跟着降的成本占比」——前者是后者的
    #: **上界**。实测 6 张卡：现值全部落在区间内，一个都不用改，但一个也不能写 sourced。
    "fixed_cost_share": ("半可查", "有代理指标（银行 CIR / 公用事业成本率），但口径是总成本率，只能做区间校验"),
    "commodity_import_share": ("可查", "UN Comtrade 进口额 ÷ World Bank GDP（口径需先定：哪一类账单）"),
    "price_shock.multiple": ("可查", "商品价格年度/月度序列"),
    "export_markets": ("可查", "海关统计的出口市场数"),
    "approved_capacity_share": ("半可查", "监管批复文件，需逐项核对"),
}


def _run(graph: dict, card, seed: int = 7) -> tuple[tuple[str, ...], dict[str, float]]:
    model = StrategicSandboxModel(
        graph,
        card.profile,
        shock_target=card.epicenter,
        seed=seed,
        step_days=card.step_days,
    )
    model.run(card.steps)
    rows = [row for row in model.damage_report() if row["id"] != card.epicenter]
    rows.sort(key=lambda row: -float(row["damage_pct"]))
    top = tuple(str(row["id"]) for row in rows[:3])
    return top, {str(row["id"]): float(row["damage_pct"]) for row in rows}


def _baseline(card) -> tuple[tuple[str, ...], dict[str, float]]:
    return _run(cs.compile_graph(card), card)


def _mutate_field(card, field: str, factor: float) -> tuple[tuple[str, ...], dict[str, float]]:
    """把某字段在**所有节点上**按 factor 缩放（或翻转），再跑一遍。

    为什么要动所有节点而不是单个：卡片级的判断错往往是**系统性的**
    （整列都被低估），只动一个节点会低估它的影响。
    """
    graph = copy.deepcopy(cs.compile_graph(card))
    field_names = {item.name for item in card.profile.node_fields}
    if field not in field_names:
        return _baseline(card)
    for node in graph.get("nodes") or []:
        if field not in node:
            continue
        try:
            value = float(node[field])
        except (TypeError, ValueError):
            continue
        if field in FLAGS:
            node[field] = 0 if value >= 0.5 else 1
        else:
            node[field] = value * factor
    return _run(graph, card)


def _mutate_multiple(card, factor: float) -> tuple[tuple[str, ...], dict[str, float]]:
    graph = copy.deepcopy(cs.compile_graph(card))
    shock = dict(graph.get("price_shock") or {})
    if not shock:
        return _baseline(card)
    shock["multiple"] = max(float(shock.get("multiple") or 1.0) * factor, 1.001)
    graph["price_shock"] = shock
    return _run(graph, card)


def classify(card) -> dict[str, list[str]]:
    """把这张卡的判断字段分成 承重 / 改幅度 / 惰性 三档。"""
    base_top, base_rows = _baseline(card)
    judgment = [str(name) for name in (card.calibration.get("judgment") or [])]
    buckets: dict[str, list[str]] = {"承重": [], "改幅度": [], "惰性": []}

    tasks: list[tuple[str, callable]] = []
    for field in judgment:
        tasks.append((field, lambda f=field, s=+1: _mutate_field(card, f, 1.0 + DELTA)))
        tasks.append((field, lambda f=field, s=-1: _mutate_field(card, f, 1.0 - DELTA)))
    if card.price_shock:
        tasks.append(("price_shock.multiple", lambda: _mutate_multiple(card, 1.0 + DELTA)))
        tasks.append(("price_shock.multiple", lambda: _mutate_multiple(card, 1.0 - DELTA)))

    verdicts: dict[str, str] = {}
    for name, fn in tasks:
        try:
            top, rows = fn()
        except Exception:
            continue
        if top != base_top:
            verdicts[name] = "承重"
        elif any(
            abs(rows.get(node, 0.0) - base_rows.get(node, 0.0)) > MAGNITUDE_GATE
            for node in set(rows) | set(base_rows)
        ):
            verdicts.setdefault(name, "改幅度")
        else:
            verdicts.setdefault(name, "惰性")
    for name, label in verdicts.items():
        buckets[label].append(name)
    return buckets


def card_report(card) -> list[str]:
    buckets = classify(card)
    lines = [f"### {card.label}（`{card.key}`）", ""]
    total = sum(len(v) for v in buckets.values())
    lines.append(
        f"- 判断字段 {total} 个 → **承重 {len(buckets['承重'])}** / "
        f"改幅度 {len(buckets['改幅度'])} / 惰性 {len(buckets['惰性'])}"
    )
    #: ``calibration.reasoned`` 里的字段已经写过论证，不再算「待查」——
    #: 但它**也不是 sourced**：论证只说明"这个数为什么这么取、怎么推翻它"，
    #: 不说明"有人从年鉴里查到了"。两列必须分开，否则论证会冒充查证。
    reasoned = set((card.calibration or {}).get("reasoned") or {})
    argued = [name for name in buckets["承重"] if name in reasoned]
    must_check = [name for name in buckets["承重"] if name not in reasoned]
    if must_check:
        lines.append(f"- 必须查证（错则排序变）：{'、'.join(sorted(must_check))}")
    if argued:
        lines.append(
            f"- 已论证（不可查，见 `calibration.reasoned`）：{'、'.join(sorted(argued))}"
        )
    if buckets["改幅度"]:
        lines.append(f"- 建议查证（改强度不改排序）：{'、'.join(sorted(buckets['改幅度']))}")
    if buckets["惰性"]:
        lines.append(f"- 本卡无影响，可留 judgment：{'、'.join(sorted(buckets['惰性']))}")
    lines.append("")
    return lines


def record_pivotal() -> int:
    """把每张卡的承重字段**登记**进 ``calibration.pivotal``。

    为什么必须落盘而不是每次现算：现算要跑上百次仿真，报告会很慢；更根本的是
    ——登记是一次确认。写下"这几个字段改了我这张卡的结论就变"，比一个自动算出、
    随时会变的列表更接近审阅的本意。``Card.settlement`` 正是靠这份登记判定结项。
    """
    from pathlib import Path

    import yaml

    cards, _ = cs.load_cards(include_draft=True)
    pending = [
        card
        for card in cards
        if card.phenomenon and (card.status == "draft" or card.experimentally_signed)
    ]
    written = 0
    for card in pending:
        if not card.path:
            continue
        pivotal = sorted(classify(card)["承重"])
        path = Path(card.path)
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        calibration = payload.setdefault("calibration", {})
        #: 用 key 是否存在判断，不用真值——``pivotal == []`` 是**测出来的结论**
        #: （这张卡的结论不依赖任何判断值），必须写下去，否则会被报成"未登记"。
        if "pivotal" in calibration and list(calibration.get("pivotal") or []) == pivotal:
            continue
        calibration["pivotal"] = pivotal
        path.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )
        written += 1
        print(f"  {card.key:<34}{len(pivotal)} 个: {'、'.join(pivotal) or '—'}")
    print(f"登记 {written} 张（共 {len(pending)} 张待清账卡）")
    return 0


def main() -> int:
    if "--record" in sys.argv[1:]:
        return record_pivotal()
    target = None
    if "--card" in sys.argv[1:]:
        target = sys.argv[sys.argv.index("--card") + 1]

    cards, _ = cs.load_cards(include_draft=True)
    #: 分析对象 = 草稿卡 + **实验性签核的卡**（2026-12-05 起）。
    #: 后者虽然已是 verified，但欠账没清——如果只列 draft，批量签核后
    #: 这个工具会输出"0 张待办"，而欠账一张都没少。
    pending = [
        card
        for card in cards
        if card.phenomenon and (card.status == "draft" or card.experimentally_signed)
    ]
    if target:
        pending = [card for card in pending if card.key == target]

    blocks = [
        "# 签核工具包（最小必查集）",
        "",
        "由 `python run_signoff_kit.py` 生成，勿手改。",
        "",
        f"扰动幅度 ±{DELTA:.0%}；幅度门槛 {MAGNITUDE_GATE:g}pp。"
        "判据：改了这个字段后**受损前三的集合变了** ⇒ 承重。",
        "",
        "分析对象含**草稿卡**与**实验性签核的卡**：后者已经是 verified，"
        "但承重字段同样未查证——签核改的是状态，不是数字来源。",
        "",
        "**本工具不签核，也不判断查到的值对不对。** 它只回答「最该先查哪几个」。",
        "",
    ]

    heavy_total = 0
    argued_total = 0
    field_total = 0
    heavy_freq: dict[str, int] = {}
    argued_freq: dict[str, int] = {}
    for card in sorted(pending, key=lambda item: (item.phenomenon, item.key)):
        buckets = classify(card)
        reasoned = set((card.calibration or {}).get("reasoned") or {})
        heavy_total += len(buckets["承重"])
        field_total += sum(len(v) for v in buckets.values())
        for name in buckets["承重"]:
            heavy_freq[name] = heavy_freq.get(name, 0) + 1
            if name in reasoned:
                argued_total += 1
                argued_freq[name] = argued_freq.get(name, 0) + 1
        blocks += card_report(card)

    blocks += [
        "## 汇总",
        "",
        f"{len(pending)} 张待清账卡共 {field_total} 个判断字段，"
        f"其中**承重 {heavy_total} 个**（约 {heavy_total / max(field_total, 1):.0%}），"
        f"已论证 {argued_total} 个，**实际待查 {heavy_total - argued_total} 个**。",
        "",
        "这就是签核的真实工作量：不是把每个字段都查清，而是把"
        "**承重的那些**查清、其余标注为判断值并说明为什么它可以留在 judgment 里。",
        "",
        "### 承重字段的可查性",
        "",
        "| 字段 | 承重次数 | 已论证 | 可查性 | 怎么处理 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, count in sorted(heavy_freq.items(), key=lambda item: -item[1]):
        kind, how = VERIFIABILITY.get(name, ("未知", "未登记，先判断它属于哪一类"))
        blocks.append(
            f"| {name} | {count} | {argued_freq.get(name, 0)} | {kind} | {how} |"
        )
    blocks += [
        "",
        "**「不可查」不等于可以不管**：它意味着这个字段永远只能靠论证，"
        "所以必须把推理链写进卡片 notes，让人能审、能反驳——"
        "而不是指望某天有人从年鉴里把它查出来。",
        "",
    ]

    text = "\n".join(blocks)
    print(text)
    if "--write" in sys.argv[1:]:
        from pathlib import Path

        Path(REPORT).parent.mkdir(parents=True, exist_ok=True)
        Path(REPORT).write_text(text + "\n", encoding="utf-8")
        print(f"\n已写入 {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
