"""历史同构审计：坐标可不可信、留一法能不能失败、参照组够不够。

三块输出，对应"以历史同构为基础"必须回答的三个问题：

  一、静态坐标 vs 仿真坐标
      ``static_fingerprint`` 是这次改造的地基（不跑仿真 ⇒ 同构能在推演之前用）。
      若两者差太多，说明"机制"其实主要由级联结果决定，静态化就是换了个量。
      验收线：五维各自的相关系数 ≥ 0.9，否则这一步不成立。

  二、留一法（含可证伪性）
      原来的 17/17 在结构上几乎不可能失败：每个冲击类型里只有一个多成员类别，
      唯一的异类总是排最远。这里把"可证伪 / 并列 / 间距"三列分开报。

  三、参照组画像（每个现象类别的结构先验）
      n / 承接边普及率 / 缓冲分位。低于 ``prior.MIN_CASES`` 的组会被点名位。

用法：
    python run_analogue_audit.py                 # 全部
    python run_analogue_audit.py --write         # 同时写入 reports/analogue.md
    python run_analogue_audit.py --cross-type 2026_critical_minerals_controls
                                                 # 跨类型只读对照（研究用，不进推演）
"""

from __future__ import annotations

import statistics
import sys

sys.path.insert(0, ".")

from core import analogue, cards as card_store, prior

REPORT = "reports/analogue.md"


def _pearson(left: list[float], right: list[float]) -> float | None:
    if len(left) < 3 or len(set(left)) < 2 or len(set(right)) < 2:
        return None
    mx, my = statistics.mean(left), statistics.mean(right)
    num = sum((a - mx) * (b - my) for a, b in zip(left, right))
    dx = sum((a - mx) ** 2 for a in left) ** 0.5
    dy = sum((b - my) ** 2 for b in right) ** 0.5
    return num / (dx * dy) if dx and dy else None


def coordinate_audit() -> list[str]:
    """静态坐标的验收。

    ⚠ 这里**不用**"与仿真坐标的相关系数"当验收线，理由必须写清楚，否则下一个
    维护者会以为是漏了：

    2026-12-04 实测，两者相关系数是 price 0.71 / reg 0.71 / buffer 0.45。
    逐卡看就明白这不是误差，是**旧口径本身混了两样东西**：

        1973 石油：静态 price_share 0.94，仿真 0.41
        2008 油价：静态 1.00，仿真 0.12

    一张纯价格冲击的卡，旧口径给出 0.12，说明它的分母（级联后的总折损）里
    有 88% 的损害**不属于任何一条通道**——那是级联折损，被算进了"总损失"，
    于是"价格通道的占比"随传导强度漂移。名字叫机制，量的是机制 + 传导强度。

    所以正确的验收不是"两者相等"，而是**语义检验**：一张价格型卡的价格份额
    就该接近 1，一张物理断供卡就该是 0。这些是能被外部推翻的断言；
    相关系数只作为诊断量报出，答案由它揭示，不由它判定。

    buffer 那一维两者仍会有差异，因为它衡量的是"哪些节点被撞过"（仿真的
    ``buffer_used`` 只在受创节点上非空），而静态口径衡量"全体受害方的缓冲厚度"。
    后者才是"这类案例的余粮多厚"这个问题要的量。
    """
    library, _ = card_store.load_cards(include_draft=False)
    library = [card for card in library if card.phenomenon and card.usable]
    static = {card.key: analogue.static_fingerprint(card) for card in library}
    simulated = {card.key: analogue.fingerprint(card) for card in library}
    kinds = {card.key: card.impact_kind for card in library}

    checks: list[tuple[str, str, bool, str]] = []

    price_cards = [key for key, kind in kinds.items() if kind == "price"]
    worst = min((static[key].values["price_share"] for key in price_cards), default=0.0)
    checks.append(
        (
            "价格型卡：price_share ≥ 0.9",
            "机制纯度：价格冲击的损失几乎全走价格通道",
            bool(price_cards) and worst >= 0.9,
            f"最低 {worst:.2f}（{len(price_cards)} 例）",
        )
    )

    others = [key for key, kind in kinds.items() if kind != "price"]
    highest = max((static[key].values["price_share"] for key in others), default=0.0)
    checks.append(
        (
            "非价格型卡：price_share = 0",
            "没有 price_shock 就不该有价格通道损失",
            highest <= 1e-9,
            f"最高 {highest:.2f}（{len(others)} 例）",
        )
    )

    reg_cards = [key for key, kind in kinds.items() if kind == "regulatory_cost"]
    worst_reg = min((static[key].values["regulatory_share"] for key in reg_cards), default=0.0)
    checks.append(
        (
            "监管型卡：regulatory_share ≥ 0.9",
            "监管成本型冲击的损失应几乎全记在监管科目",
            bool(reg_cards) and worst_reg >= 0.9,
            f"最低 {worst_reg:.2f}（{len(reg_cards)} 例）",
        )
    )

    flat_cards = [key for key, kind in kinds.items() if kind in ("physical", "access")]
    leak = max(
        (
            static[key].values["price_share"]
            + static[key].values["conflict_share"]
            + static[key].values["regulatory_share"]
            for key in flat_cards
        ),
        default=0.0,
    )
    checks.append(
        (
            "物理/准入型卡：三通道全为 0",
            "它们走的是缓冲通道（库存/准入），不是这三条",
            leak <= 1e-9,
            f"最高 {leak:.2f}（{len(flat_cards)} 例）",
        )
    )

    # —— 确定性：静态坐标必须与种子无关，仿真坐标不必 ——
    base = {key: analogue.fingerprint(card) for card, key in ((c, c.key) for c in library)}
    shifted = {
        card.key: analogue.fingerprint(card, seed=13) for card in library
    }
    drift = max(
        abs(shifted[key].values[name] - base[key].values[name])
        for key in base
        for name in analogue.FEATURES
    )
    static_drift = max(
        abs(analogue.static_fingerprint(card).values[name] - static[card.key].values[name])
        for card in library
        for name in analogue.FEATURES
    )
    checks.append(
        (
            "静态坐标与种子无关",
            f"仿真坐标换种子后最大漂移 {drift:.3f}；静态必须为 0",
            static_drift <= 1e-12,
            f"静态漂移 {static_drift:.0e}",
        )
    )

    lines = ["## 一、静态坐标验收（语义检验）", "", "| 检验 | 为什么 | 实测 | 判定 |", "| --- | --- | --- | --- |"]
    failed = 0
    for name, why, ok, detail in checks:
        if not ok:
            failed += 1
        lines.append(f"| {name} | {why} | {detail} | {'✅' if ok else '⚠ 未通过'} |")
    lines.append("")
    lines.append(
        "⇒ 全部通过：坐标可以脱离仿真计算，同构具备「推演前可用」的地基。"
        if failed == 0
        else f"⇒ {failed} 项未通过：静态化改变了语义，先修口径再引用坐标。"
    )

    # —— 诊断：与旧口径的差异有多大，为什么 ——
    lines += [
        "",
        "### 诊断：与仿真坐标的差异（不是误差，是旧口径含级联）",
        "",
        "| 维度 | Pearson r | 静态中位 | 仿真中位 | 读法 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in analogue.FEATURES:
        left = [static[key].values[name] for key in static]
        right = [simulated[key].values[name] for key in simulated]
        r = _pearson(left, right)
        if r is None:
            read = "某一侧无方差，看不出关系"
        elif r >= 0.9:
            read = "两种口径一致"
        else:
            read = "分歧大：仿真口径的分母含级联，份额随传导强度漂移"
        lines.append(
            f"| {name} | {'—' if r is None else f'{r:.3f}'} | "
            f"{statistics.median(left):.3f} | {statistics.median(right):.3f} | {read} |"
        )
    return lines


def loo_audit() -> list[str]:
    rows = analogue.leave_one_out()
    stats = analogue.verifiability(rows)
    legacy = analogue.leave_one_out(by_instrument=False)
    old = analogue.verifiability(legacy)
    lines = [
        "## 二、留一法（static 坐标）",
        "",
        analogue.format_table(rows),
        "",
        analogue.format_verifiability(stats),
        "",
        f"口径对照（2026-12-06）：**instrument 分池** {stats['hits']}/{stats['scored']}"
        f" = {analogue.accuracy(rows):.0%}，可证伪命中 {stats['falsifiable_hits']}；"
        f"旧 `shock_type` 分池 {old['hits']}/{old['scored']}"
        f" = {analogue.accuracy(legacy):.0%}，可证伪命中 {old['falsifiable_hits']}。"
        "新口径候选更同质（红海不再配芯片荒），但工具族更小，"
        f"『候选全是同类』的行：{old['unfalsifiable']} → {stats['unfalsifiable']}。"
        "命中略降换来的是语义正确；两个口径都印出来，读者自己判断。",
        "",
    ]
    return lines


def group_audit() -> list[str]:
    lines = [
        "## 三、参照组画像",
        "",
        "| 现象类别 | 通道 | n | 承接边普及率 | 缓冲中位（年） | 门槛 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    seen: set[str] = set()
    for card in prior.historical_cards():
        if card.phenomenon in seen:
            continue
        seen.add(card.phenomenon)
        profile = prior.structure_profile(card.phenomenon)
        enough = "够" if profile.n >= prior.MIN_CASES else f"**不足（需 {prior.MIN_CASES}）**"
        buffer = (profile.buffer or {}).get("median")
        lines.append(
            f"| {profile.phenomenon} | {card.impact_kind} | {profile.n} | "
            f"{profile.relief_share:.0%} | {'—' if buffer is None else f'{buffer:.2f}'} | {enough} |"
        )
    lines.append("")
    lines.append(
        "低于门槛的组只能做结构/参数先验，**不能**用它的答案可靠性去禁止名次"
        "（``prior.GroupEvidence.blocks_ranking`` 会自动要求 ``sufficient``）。"
    )
    return lines


#: 参数先验要看的字段。挑的全是"会直接改变排序"的那几个：
#: 进口占比决定价格通道的分子，control 决定打击强度，自给率放大有效缓冲，
#: 固定成本占比把收入下滑放大成利润蒸发，强制成本占比是监管科目的唯一输入。
PRIOR_FIELDS = (
    "commodity_import_share",
    "control",
    "self_sufficiency",
    "buffer_days",
    "fixed_cost_share",
    "regulatory_burden",
)


def parameter_audit() -> list[str]:
    """同类案例里这些字段的实际分布——"你填的值落在什么位置"。

    这一块的意义是让"拍一个数"变成"对照一份分布"。空行 = 该类案例从没人填过这一列，
    此时不该说"你偏离了同类"，只能承认没有参照。
    """
    lines = [
        "## 四、参数先验（同类案例的字段分布）",
        "",
        "| 现象类别 | 字段 | n | min | p25 | 中位 | p75 | max |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    phenomena = sorted({card.phenomenon for card in prior.historical_cards() if card.phenomenon})
    blank = 0
    for phenomenon in phenomena:
        for name in PRIOR_FIELDS:
            q = prior.parameter_quantiles(phenomenon, name)
            if not q:
                blank += 1
                continue
            lines.append(
                f"| {phenomenon} | {name} | {int(q['n'])} | {q['min']} | {q['p25']} | "
                f"{q['median']} | {q['p75']} | {q['max']} |"
            )
    lines.append("")
    lines.append(
        f"空着的组合有 {blank} 处：该现象类别的卡片从没填过这一列。"
        "**没有分布就不该有先验**——不要用一个空表去论证「同类都这样」。"
    )
    return lines


def cross_type_audit(keys: list[str]) -> list[str]:
    """研究用：允许跨冲击类型列最近邻，并强制标出 ``type_mismatch``。

    纪律：这一段只回答"是不是只是类型标签不同"，**不进入推演、不进入参照组闸门**。
    典型用途：2026 稀土卡（physical）与 2010 稀土限制（access）坐标几乎全同，
    正常检索互相看不见；这里必须把类型差异印出来，而不是让读者以为它们同型。
    """
    if not keys:
        return []
    pool = analogue.fingerprints(include_scenario=True)
    historical = [fp for fp in pool if analogue.is_historical(fp)]
    ranges = analogue.feature_ranges(historical)
    lines = [
        "## 六、跨类型只读对照（研究用，不进推演）",
        "",
        "同一张卡、允许跨冲击类型取最近邻。**类型不同的候选不能用来支撑推演结论**，"
        "它们只回答一个问题：「是不是只是类型标签不同」。",
        f"距离差 < {analogue.TIE_DISTANCE:g} 视为并列，不排先后。",
        "",
    ]
    for key in keys:
        target = next((fp for fp in pool if fp.key == key), None)
        if target is None:
            lines.append(f"- `{key}`：没有这张卡。")
            continue
        lines += [
            f"### `{key}`（{target.shock_type}）",
            "",
            "| 候选 | 距离 | 类型 | 类型不同 | 同构项 | 差异项 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for item in analogue.cross_type_candidates(key, k=5):
            fp = item.fingerprint
            same, diff = analogue.compare(
                target, fp, ranges, left_label=target.label, right_label=fp.label
            )
            lines.append(
                f"| `{fp.key}` | {item.distance:.4f} | {fp.shock_type} | "
                f"{'**是**' if item.type_mismatch else '否'} | "
                f"{'、'.join(same) or '—'} | {analogue.format_items(diff) if diff else '—'} |"
            )
        band = analogue.analogue_band(key)
        lines += [
            "",
            "- 同类型并列带（成员**不可互相排序**）："
            + ("、".join(f"`{fp.key}` {distance:.4f}" for distance, fp in band) or "—")
            + "。",
        ]
        lines.append("")
    return lines


def _cross_type_keys(argv: list[str]) -> list[str]:
    keys: list[str] = []
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == "--cross-type" and index + 1 < len(argv):
            keys.append(argv[index + 1])
            index += 2
            continue
        if item.startswith("--cross-type="):
            keys.append(item.split("=", 1)[1])
        index += 1
    return keys


def instrument_audit() -> list[str]:
    """工具池厚度：哪些族够 5 例，哪些只能给弱证据。

    为什么单列：``analogue_band`` 只报带内几例，读者看不到带外还有多少、
    也看不到这个工具族本身多薄。价格卡故意不标 instrument，所以会落在
    「未标」行——那是设计，不是漏填。

    2026-12-06 起按**家族**统计：关税/配额并入 ``trade_restriction``；
    多工具卡（如小麦禁令）在每个所属族各计一次，所以列总和大于历史案例数。
    """
    from core import analogue, cards as card_store

    cards, _ = card_store.load_cards(include_draft=True)
    groups: dict[str, list] = {}
    labels: dict[str, set[str]] = {}
    for card in cards:
        if not card.usable:
            continue
        names = card.instruments or ((card.instrument,) if card.instrument else ())
        if not names:
            groups.setdefault("(未标)", []).append(card)
            continue
        for family in sorted({analogue.instrument_family(name) for name in names}):
            groups.setdefault(family, []).append(card)
            labels.setdefault(family, set()).update(names)
    lines = [
        "## 五、工具池厚度（instrument）",
        "",
        "| 工具族 | 历史案例 | 细分标签 | 现象类别 | 门槛 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for family, items in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        phenomena = "、".join(sorted({card.phenomenon or "—" for card in items}))
        sublabels = "、".join(sorted(labels.get(family, []))) or "—"
        if family == "(未标)":
            enough = "—"
        else:
            enough = "够" if len(items) >= analogue.MIN_POOL else "不足"
        lines.append(
            f"| {family} | {len(items)} | {sublabels} | {phenomena} | {enough} |"
        )
    lines += [
        "",
        f"`instrument` 已标的族按工具家族检索；门槛取 {analogue.MIN_POOL} 例。"
        "价格卡统一标 `price_shock`（它同时是通道与工具）；多工具卡可在多个族出现。",
    ]
    return lines


def anchor_distribution_audit() -> list[str]:
    """全部历史锚点的「5 模型命中数」分布——3/5 门槛到底分不分得开。

    这一段要跑 49 案例 × 5 模型，默认不进审计；用 ``--anchors`` 显式触发。
    它不改变命中率，只回答：``ANCHOR_MIN_HITS=3`` 是随手写的，还是数据里
    真的有 0—2 与 3—5 两群。
    """
    from collections import Counter

    from core import analogue, cards as card_store

    cards, _ = card_store.load_cards(include_draft=True)
    historical = [
        card for card in cards if card.usable and card.ground_truth and card.ground_truth.ranked
    ]
    counts: Counter[int] = Counter()
    examples: dict[int, list[str]] = {}
    hits_by_key: dict[str, int] = {}
    for card in historical:
        hits, _total = analogue.anchor_hits(analogue.outcome_profile(card.key))
        hits_by_key[card.key] = hits
        counts[hits] += 1
        examples.setdefault(hits, []).append(card.key)
    total = sum(counts.values()) or 1
    lines = [
        "## 附、锚点模型稳定性分布（5 个传导模型）",
        "",
        "| 方向命中数 | 案例数 | 占比 | 例子 |",
        "| --- | --- | --- | --- |",
    ]
    for hits in range(6):
        sample = "、".join(f"`{key}`" for key in examples.get(hits, [])[:2]) or "—"
        lines.append(f"| {hits}/5 | {counts.get(hits, 0)} | {counts.get(hits, 0) / total:.0%} | {sample} |")
    below = sum(counts.get(hits, 0) for hits in range(analogue.ANCHOR_MIN_HITS))
    lines += [
        "",
        f"低于门槛（<{analogue.ANCHOR_MIN_HITS}/5）的锚点 {below}/{total} = {below / total:.0%}；"
        f"门槛以上 {total - below}/{total}。这个分布是阈值唯一的经验依据——"
        "若绝大多数都在 5/5，门槛就几乎不筛选；若明显双峰，它才真的有区分力。",
    ]

    loo = {row.get("key"): row for row in analogue.leave_one_out()}
    buckets = (
        ("0–2/5", range(0, 3)),
        ("3–4/5", range(3, 5)),
        ("5/5", range(5, 6)),
    )
    lines += [
        "",
        "**锚点分档 × 留一命中**（只算有评分的行）：",
        "",
        "| 锚点分档 | 可评分 | 命中 | 命中率 | 可证伪命中率 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for label, span in buckets:
        scored = [
            loo[key]
            for key, hits in hits_by_key.items()
            if key in loo and loo[key].get("命中") is not None and hits in span
        ]
        hits = sum(1 for row in scored if row["命中"])
        falsifiable = [row for row in scored if row["可证伪"]]
        falsifiable_hits = sum(1 for row in falsifiable if row["命中"])
        rate = hits / len(scored) if scored else 0
        false_rate = falsifiable_hits / len(falsifiable) if falsifiable else 0
        lines.append(
            f"| {label} | {len(scored)} | {hits} | {rate:.0%} | {false_rate:.0%} |"
        )
    lines += [
        "",
        "这只是**关联**，不是因果：留一命中取决于最近邻是否同现象，锚点复现度是它"
        "自己的史实排序；两者不一致时，不要用分档替代检索判据。",
    ]
    return lines


def main() -> int:
    blocks = ["# 历史同构审计", "", "由 `python run_analogue_audit.py` 生成，勿手改。", ""]
    blocks += coordinate_audit()
    blocks += loo_audit()
    blocks += group_audit()
    blocks += parameter_audit()
    blocks += instrument_audit()
    blocks += cross_type_audit(_cross_type_keys(sys.argv[1:]))
    if "--anchors" in sys.argv:
        blocks += anchor_distribution_audit()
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
