"""卡片签核待办：把"还差什么才能 verified"变成一张工作单。

## 为什么需要这个入口

补案例的真实瓶颈不是写 YAML，是**查数**。一张卡有几十个数值字段，其中哪些有出处、
哪些是拍的、哪些压根没归类——不逐张列出来，签核就只能靠"感觉差不多了"。

五块输出：

  一、参照组进度
     每组已签核几例、离 ``prior.MIN_CASES`` 还差几例。**draft 不计入**——
     这是设计使然，不是 bug：草稿卡的数值是判断值，拿它当"同类先验"等于
     把没核过的数变成分布。

  二、逐卡待办
     证据引用、价格/成本口径、史实幅度说明、待查字段。签核前逐条清空。
     附「查证工作表」：逐字段列出当前取值与状态，避免漏查整列。

  三、同类先验偏离
     ``prior.prior_warnings`` 判这张卡的数值落在同类（留一）区间之外吗。
     这是历史同构**驱动输入**的那一层，输出是提问清单，不是错误清单。

  四、实验性签核的结项状态
     签核过后从草稿名单里消失的卡，是否所有承重字段都有归属。

  五、小结

用法：
    python run_cards_todo.py            # 打印
    python run_cards_todo.py --write    # 写入 reports/cards_todo.md
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from core import cards as cs, prior

REPORT = "reports/cards_todo.md"

#: 每张卡至少要有的东西。缺任何一条都不该签核。
BASE_REQUIREMENTS = (
    "sources 至少一条可回溯书目",
    "每个 actor 至少一条 evidence",
    "每个 relation 至少一条 evidence",
    "ground_truth.ranked 与史料排序一致",
    "calibration 覆盖全部数值字段（sourced 或 judgment）",
)


def _numeric_fields(card) -> set[str]:
    """这张卡在节点上**实际用到**的数值字段（只算档案注册过的）。"""
    names = {item.name for item in card.profile.node_fields}
    used: set[str] = set()
    for actor in card.actors:
        used |= set(actor.attrs) & names
    return used


def _node_sourced(card) -> dict[str, set[str]]:
    """节点级已核明细：{节点 id: {字段, ...}}（2026-12-05 加）。"""
    calibration = card.calibration or {}
    raw = calibration.get("node_sourced") or {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(node): {str(name) for name in names}
        for node, names in raw.items()
        if isinstance(names, list)
    }


def _declared(card) -> tuple[set[str], set[str]]:
    """(已核字段, 判断字段)。

    节点级已核（``node_sourced``）也算**已归类**——否则 ``stock_days`` 明明有
    IEA 的出处，在报告里仍会被标成"既无出处也未承认"，那是自相矛盾。
    但"已归类"不等于"全节点已核"：``field_sheet`` 会把两者分开标。
    """
    calibration = card.calibration or {}
    sourced = {str(name) for name in calibration.get("sourced") or ()}
    for names in _node_sourced(card).values():
        sourced |= names
    return (
        sourced,
        {str(name) for name in calibration.get("judgment") or ()},
    )


def unclassified_fields(card) -> list[str]:
    sourced, judgment = _declared(card)
    return sorted(_numeric_fields(card) - sourced - judgment)


def field_sheet(card) -> list[tuple[str, str, str]]:
    """逐字段的**查证工作表**：(字段, 哪些节点取什么值, 当前状态)。

    为什么光有"待办 1 项：sourced 为空"不够用：那句话不告诉查数的人
    「去哪查、查哪个数、现在填的是多少」。真正能干活的是这张表——
    它把每个判断值连同它在哪些节点上出现、取多少，一次列清。
    """
    sourced, judgment = _declared(card)
    node_sourced = _node_sourced(card)
    names = sorted(_numeric_fields(card) | judgment)
    rows: list[tuple[str, str, str]] = []
    for name in names:
        values = [
            f"{actor.id} {actor.attrs[name]}"
            for actor in card.actors
            if name in actor.attrs
        ]
        verified_nodes = sorted(node for node, fields in node_sourced.items() if name in fields)
        if name in sourced and not verified_nodes:
            status = "已核（全节点）"
        elif verified_nodes:
            #: 只有部分节点有出处——这一档必须单列。把它读成"已核"会让
            #: 未核的节点搭便车进结论（1990 卡的韩国就是这样被漏掉的）。
            status = f"部分节点已核（{'、'.join(verified_nodes)}）"
        elif name in judgment:
            status = "判断值，待查证"
        else:
            status = "**未归类**（既无出处也未承认）"
        rows.append((name, "、".join(values) or "（卡片级）", status))
    return rows


def card_todos(card) -> list[str]:
    """单张卡还缺什么。**空列表 = 可以送签核**（不代表已经签核）。"""
    todos: list[str] = []
    if card.status != "draft":
        return todos

    sourced, judgment = _declared(card)
    unknown = unclassified_fields(card)
    if unknown:
        todos.append(
            f"{len(unknown)} 个数值字段既没声称出处、也没承认为判断值：{'、'.join(unknown)}"
        )
    verified_card_level = [str(name) for name in (card.calibration.get("card_level_sourced") or [])]
    if not sourced:
        if verified_card_level:
            #: 卡片级（价格倍数/成本负担）已核、节点级（各国占比）未核——这两种状态
            #: 必须分开说，否则"已核 2 项"会被读成"这张卡差不多了"。
            todos.append(
                "节点级 sourced 仍为空（卡片级已核 "
                f"{len(verified_card_level)} 项：{'、'.join(verified_card_level)}）："
                "还需要至少一个**节点字段**能由公开口径复算"
            )
        else:
            todos.append("calibration.sourced 为空：没有任何一个字段能由公开口径复算")

    missing_actor_evidence = [actor.id for actor in card.actors if not actor.evidence]
    if missing_actor_evidence:
        todos.append(f"节点缺 evidence：{'、'.join(missing_actor_evidence)}")
    missing_rel_evidence = [
        f"{relation.source}→{relation.target}" for relation in card.relations if not relation.evidence
    ]
    if missing_rel_evidence:
        todos.append(f"关系缺 evidence：{'、'.join(missing_rel_evidence)}")

    if card.price_shock:
        caliber = str(card.price_shock.get("caliber") or "")
        if caliber not in cs.PRICE_SHOCK_CALIBERS:
            todos.append(
                f"price_shock.caliber 缺失或非法（{caliber or '空'}）：必须在 "
                f"{'/'.join(cs.PRICE_SHOCK_CALIBERS)} 中选一个，否则 multiple 无法判读"
            )
        if not card.price_shock.get("share_caliber"):
            todos.append("price_shock.share_caliber 未声明：越界时无法判读是占比填错还是口径更宽")
        if factor_problem := _factor_problem(card):
            todos.append(factor_problem)

    if card.regulatory_cost:
        if not card.regulatory_cost.get("basis"):
            todos.append("regulatory_cost.basis 未声明：burden 无法判读")

    if card.ground_truth is None:
        todos.append("缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库")
    else:
        if not card.ground_truth.ranked:
            todos.append("ground_truth.ranked 为空")
        if not card.ground_truth.basis:
            todos.append("ground_truth.basis 为空：排序依据必须写出来")
        if not card.ground_truth.magnitude_gap:
            todos.append("ground_truth.magnitude_gap 未写：需说明为何本案例只判方向")
        if not card.ground_truth.evidence:
            todos.append("ground_truth.evidence 为空")

    if not card.phenomenon:
        todos.append("未声明 phenomenon：进不了同构参照组")
    elif card.phenomenon not in cs.PHENOMENON_TYPES:
        todos.append(f"phenomenon={card.phenomenon} 不在登记表中")
    return todos


def _factor_problem(card) -> str:
    """价格倍数与史实锚点的常识核对。

    只查**明显不可能**的量级（<1 或 >10），不假装能验证精度——
    精度要靠史料，那是人的活。
    """
    try:
        multiple = float(card.price_shock.get("multiple") or 0)
    except (TypeError, ValueError):
        return "price_shock.multiple 不是数字"
    if multiple <= 1.0:
        return f"price_shock.multiple={multiple}：≤1 表示没有价格冲击，本卡应改用 physical/access 类型"
    if multiple > 10:
        return f"price_shock.multiple={multiple}：超过 10 倍，先确认不是把指数当成了倍数"
    return ""


def group_progress() -> list[str]:
    lines = [
        "| 通道 | 现象类别 | 已签核 | 门槛 | 还差 | 草稿（不计入） |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    cards, _ = cs.load_cards(include_draft=True)
    usable: dict[tuple[str, str], int] = {}
    drafts: dict[tuple[str, str], int] = {}
    for card in cards:
        if not card.phenomenon:
            continue
        bucket = usable if card.usable else drafts
        key = (card.impact_kind, card.phenomenon)
        bucket[key] = bucket.get(key, 0) + 1
    for key in sorted(set(usable) | set(drafts)):
        ready = usable.get(key, 0)
        draft = drafts.get(key, 0)
        gap = max(prior.MIN_CASES - ready, 0)
        lines.append(
            f"| {key[0]} | {key[1]} | {ready} | {prior.MIN_CASES} | "
            f"{'**' + str(gap) + '**' if gap else '—'} | {draft} |"
        )
    return lines


#: 归属类型的显示文本。三档不是等级，是**证据形态**：
#: 引用时读者需要知道的是"这个数字凭什么"，而不是"它排第几档"。
_RANK_TEXT = {"sourced": "已核", "node_sourced": "部分节点已核"}


def _attribution(card, name: str) -> str:
    """某个字段**凭什么**被归属。空串表示未归属。"""
    calibration = card.calibration or {}
    if name in (calibration.get("sourced") or ()):
        return "已核"
    #: 卡片级参数（``price_shock.multiple`` 这类）不在节点上，出处在
    #: ``card_level_sourced``。漏判会显示成空括号——那比报错更难发现。
    if name in (calibration.get("card_level_sourced") or ()):
        return "已核·卡片级"
    node_sourced = calibration.get("node_sourced") or {}
    if isinstance(node_sourced, dict) and any(name in (fields or ()) for fields in node_sourced.values()):
        return "部分节点已核"
    reasoned = calibration.get("reasoned") or {}
    if name in reasoned:
        basis = str((calibration.get("reasoned_basis") or {}).get(name) or "no-data")
        #: 两种论证的可信度不同，必须分开显示：``no-data`` 是"没有任何统计"，
        #: ``proxy-interval`` 是"有代理指标、数量级被校验过"。混成一句会让
        #: 前者凭空获得后者的信用。
        return "论证·无统计" if basis == "no-data" else "论证·代理校验"
    return ""


def experimental_debt() -> list[str]:
    """实验性签核的卡：**结项了没有**。

    为什么必须单列（2026-12-05）：签核后这些卡从 draft 名单里消失，
    于是 ``cards_todo.md`` 会显得"待办清零"——那是**最危险的假象**。
    签核只改变了 ``status``，没有改变任何一个数字的来源。

    2026-12-05 第二轮：把"欠账"改成分档的**结项状态**。因为继续把已交代清楚的
    卡列成欠账，清单就永远清不完，报告也就没人看；而把未交代的写成已结项，
    就是伪造清白。判据由 ``Card.settlement`` 逐卡给出，不靠"看起来差不多了"。

    必须写清"结项"的含义：**它不等于「数值都对」，也不等于「human 签核」。**
    它只等于"每个会改变结论的数字都有交代"——查到了，或者说清了为什么查不到。
    """
    cards, _ = cs.load_cards(include_draft=True)
    marked = [card for card in cards if card.experimentally_signed]
    settled = [card for card in marked if card.settlement == "settled"]
    opened = [card for card in marked if card.settlement == "open"]
    unknown = [card for card in marked if card.settlement == "unregistered"]
    lines = [
        "## 四、实验性签核：结项状态",
        "",
        f"{len(marked)} 张实验性签核卡中：**{len(settled)} 张已结项**"
        f"（承重字段全部有归属），{len(opened)} 张仍有未归属的承重字段，"
        f"{len(unknown)} 张未登记承重字段。",
        "",
        "「结项」的含义是**每个会改变结论的数字都有交代**——查到了（sourced / node_sourced），"
        "或用论证说清为什么查不到（reasoned）。它**不等于**数值都对，也**不等于** human 签核。",
        "",
    ]
    if opened or unknown:
        lines += [
            "### 未结项（结论随时可能因下列字段而变）",
            "",
            "| 卡 | 现象类别 | 未归属的承重字段 |",
            "| --- | --- | --- |",
        ]
        for card in sorted(opened, key=lambda item: (item.phenomenon, item.key)):
            lines.append(
                f"| `{card.key}` | {card.phenomenon} | {'、'.join(card.pivotal_unattributed)} |"
            )
        for card in sorted(unknown, key=lambda item: (item.phenomenon, item.key)):
            lines.append(f"| `{card.key}` | {card.phenomenon} | 未登记：先跑 `run_signoff_kit.py --record` |")
        lines.append("")
    if settled:
        lines += [
            "### 已结项",
            "",
            "| 卡 | 现象类别 | 承重字段（凭什么） |",
            "| --- | --- | --- |",
        ]
        for card in sorted(settled, key=lambda item: (item.phenomenon, item.key)):
            if not card.pivotal:
                cell = "**承重 0**：±30% 扰动任一判断字段，受损前三都不变"
            else:
                cell = "、".join(
                    f"{name}（{_attribution(card, name)}）" for name in card.pivotal
                )
            lines.append(f"| `{card.key}` | {card.phenomenon} | {cell} |")
        lines.append("")
    lines += [
        "重核路径：`python run_signoff_kit.py --record` 重算并登记承重字段；"
        "字段查到出处就移入 `sourced` / `node_sourced`，查不到就写 `reasoned`。",
        "",
    ]
    return lines


def prior_drift() -> list[str]:
    """同类先验偏离：哪些卡的数值落在同类（留一）区间之外。

    这是历史同构**驱动输入**的那一层（2026-12-05）：
      · 结论可靠性（``group_evidence``） 决定"名次能不能印"；
      · 参数先验（``prior_warnings``）    决定"这个数该不该是这个数"。
    前者已经接进判据，后者此前只出一张全库分布表、对单张卡没有话说。

    为什么要留一：拿一张卡和包含它自己的分布比，它永远不出界——那样这条判据
    就永远判不出错，等于没有。
    """
    from core import prior

    cards, _ = cs.load_cards(include_draft=True)
    rows: list[tuple[object, list[str]]] = []
    for card in cards:
        warnings = prior.prior_warnings(card)
        if warnings:
            rows.append((card, warnings))
    lines = [
        "## 三、同类先验偏离（历史同构驱动输入）",
        "",
        f"有 {len(rows)} 张卡的数值落在同类（留一）区间之外或偏离中位 2 倍以上。",
        "这不是错误清单，是**提问清单**：同类 6 例的中位是多少、你填的为什么不同。",
        "阈值刻意粗（出界 / 2 倍）——n≈6 时 p10–p90 与极值几乎重合，",
        "用分位数会给人「有精细把握」的错觉。",
        "",
    ]
    if not rows:
        lines += ["无偏离。", ""]
        return lines
    for card, warnings in sorted(rows, key=lambda item: item[0].key):
        state = "可用" if card.usable else "草稿"
        lines.append(f"### `{card.key}`（{card.phenomenon or '无现象类别'} · {state}）")
        lines.append("")
        for warning in warnings:
            lines.append(f"- [ ] {warning}")
        lines.append("")
    return lines


def main() -> int:
    cards, problems = cs.load_cards(include_draft=True)
    drafts = [card for card in cards if card.status == "draft"]
    usable = [card for card in cards if card.usable]

    blocks = [
        "# 卡片签核待办",
        "",
        "由 `python run_cards_todo.py` 生成，勿手改。",
        "",
        f"共 {len(cards)} 张卡：已签核 {len(usable)}、草稿 {len(drafts)}、"
        f"其它 {len(cards) - len(usable) - len(drafts)}。",
        "",
        "## 一、参照组进度",
        "",
    ]
    blocks += group_progress()
    blocks += [
        "",
        "**草稿不计入参照组**：草稿卡的数值是判断值，拿它当「同类先验」等于把没核过的数"
        "变成分布。要让它生效，只有一条路——逐张清空下面的待办并签核。",
        "",
        "## 二、逐卡待办",
        "",
        "签核要求：" + "；".join(BASE_REQUIREMENTS) + "。",
        "",
    ]

    if problems:
        blocks += ["### 载入问题", ""] + [f"- {item}" for item in problems] + [""]

    ready: list[str] = []
    for card in sorted(drafts, key=lambda item: (item.phenomenon, item.key)):
        todos = card_todos(card)
        marker = "✅ 待办清空，可送签核" if not todos else f"待办 {len(todos)} 项"
        blocks.append(f"### {card.label}（`{card.key}`）")
        blocks.append("")
        verified_card_level = [str(name) for name in (card.calibration.get("card_level_sourced") or [])]
        blocks.append(
            f"- 现象类别 `{card.phenomenon or '（空）'}` · 通道 `{card.impact_kind}` · {marker}"
            + (f" · 卡片级已核 {len(verified_card_level)} 项" if verified_card_level else "")
        )
        for item in todos:
            blocks.append(f"- [ ] {item}")
        sheet = field_sheet(card)
        if sheet:
            blocks.append("")
            blocks.append("查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：")
            blocks.append("")
            blocks.append("| 字段 | 当前取值 | 状态 |")
            blocks.append("| --- | --- | --- |")
            for name, values, status in sheet:
                blocks.append(f"| {name} | {values} | {status} |")
        blocks.append("")
        if not todos:
            ready.append(card.key)

    blocks += prior_drift()
    blocks += experimental_debt()
    blocks += ["## 五、小结", ""]
    if ready:
        blocks.append(f"待办已清空、可送人工签核的卡：{'、'.join(ready)}。")
    else:
        blocks.append("当前没有待办清空的草稿卡。")
    blocks.append(
        "签核动作**不应由生成这批卡的脚本或模型完成**：`verify_payload` 要求字段级引用校验通过，"
        "而引用是否成立只能由查过史料的人判断。"
    )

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
