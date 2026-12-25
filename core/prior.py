"""历史参照库：把"同类案例"从**事后的类比解释**变成**推演前的先验与基准**。

## 这个模块要解决的问题

在此之前，同构检索（``analogue``）只能在推演**之后**用：坐标要先跑一遍仿真才算得出来
（``analogue.fingerprint``），而且结果只进一个 expander，不进任何判据。于是
"以历史同构为基础"这句话在系统里没有落点——它是一段叙事，不是一个机制。

本模块把同构能提供的东西拆成三种，**都不替代模型结论**：

1. **参数先验**：同类案例里这个字段的实际分布是什么。填了极端值要点名，
   而不是静默接受。（``parameter_quantiles`` / ``structure_warnings``）
2. **结构先验**：同类案例的图骨架长什么样。缺了承接边会让受益方识别失效，
   而这种缺失在单张卡里看不出来，只能和同类比。（``structure_profile``）
3. **结论可靠性基准**：同类案例**自己**给出的答案稳不稳。这里有两个测度，
   合起来才叫"稳"：
     - **分得开吗**：在多种子均值上跑判据，是不是 ``flat``；
     - **复现得了吗**：换种子，受损前三的**集合**是否保持不变。
   两者任一不满足，这个案例的答案就不可复现。

## 为什么第 3 条不是"用历史结论覆盖模型结论"

这是本项目最容易退化的一步。弱形式（找到最像的案例，把它的排序当答案）不可证伪，
等于把工具变成类比论证机。强形式只用历史回答一个问题：
**"这一类问题，历史上给出过稳定的国别差异吗？"**

四种可能，处理各不相同：

    历史稳定 · 本次分得开   → 本次可印名次
    历史稳定 · 本次分不开   → 本次不印名次（覆盖不足）
    历史不稳 · 本次分得开   → **不印名次**：本次的"区分"没有先例支撑，先怀疑口径
    历史不稳 · 本次分不开   → 双方一致地"没有信息"

第三条是本模块存在的核心理由：它能挡住"用错口径换来的区分度"。

**为什么"复现率"必须加进来（2026-12-04 实测）**：只用"判据是否 flat"当闸门，
四个通道的命中率是 0–20%，**永远不会触发**——那是一条未通电的通道。而换成
"换种子后前三名集合是否变"之后，默认模型（``economic``）下 20 个历史案例里
**17 个会翻**（price 4/5、physical 3/5、access 5/5、regulatory 5/5）。
也就是说：默认配置下绝大多数历史案例的排名本来就不复现，而报告照常印名次。
这条闸门不是加保险，它揭的是一个已经存在的问题。

## 门槛

参照组不足 ``MIN_CASES`` 例时，**只允许结构/参数先验，不允许结论可靠性判据**：
一个案例构不成分布，而"唯一一例的答案"最像真理，最危险。
"""

from __future__ import annotations

import copy
import statistics
from dataclasses import dataclass, field
from typing import Any, Sequence

from . import alignment as _alignment
from . import cards as card_store
from . import cases as case_mod
from . import transmission as tx
from . import verdict as vd
from .engine import StrategicSandboxModel

#: 按 (card.key, mtime_ns, size, model_key, seeds, align_sig) 缓存单卡可靠性结果，
#: 让 best_group 的现象→通道退回与重复 CLI/参谋查询共享计算，不重跑已算过的卡。
_RELIABILITY_CACHE: dict[tuple[Any, ...], tuple[bool, bool]] = {}


def _file_sig(path: Any) -> tuple[str, int, int] | None:
    if not path:
        return None
    try:
        from pathlib import Path

        p = Path(path)
        st = p.stat()
        return (str(p.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        return None

__all__ = [
    "MIN_CASES",
    "FLAT_RATE_GATE",
    "GroupEvidence",
    "StructureProfile",
    "historical_cards",
    "cases_of",
    "group_evidence",
    "best_group",
    "structure_profile",
    "parameter_quantiles",
    "parameter_prior",
    "PriorDeviation",
    "prior_deviations",
    "prior_warnings",
    "PRIOR_FIELDS",
    "OUT_OF_RANGE_ONLY",
    "EPICENTER_EXEMPT",
    "structure_warnings",
    "format_group",
]

#: 参照组的最小样本量。低于它只做结构/参数先验，不做结论可靠性判据。
#: 与 ``backtest.MIN_CASES_PER_TYPE`` 同源——"样本撑不起的结论不该下"是全库一条线。
MIN_CASES = 5

#: 参照组里"自己也分不开名次"的比例达到它，就判定该通道不携带国别信息。
#:
#: 取 0.5 而不是 0.8：**过半**历史案例分不开，已经说明这条通道的分辨率不稳定；
#: 等到 0.8 才拦，等于要求"绝大多数都失败"才承认，那时候拦截已经没有用
#: （用户早把前几次的名次抄进报告了）。
FLAT_RATE_GATE = 0.5

#: 多种子取均值的种子集。判据在单次运行上会因双峰虚高极差（2023 红海实测：
#: 单次极差 25–28pp 全部判 ``discriminating``，而该卡 30 种子下有 4 个节点是
#: "要么被撞、要么毫发无伤"）。参照组的判据必须用均值，否则基准本身不可信。
SEEDS = tuple(range(9))


@dataclass(frozen=True)
class GroupEvidence:
    """一个「冲击类型 + 可选现象类别」参照组的可靠性证据。"""

    shock_type: str
    phenomenon: str = ""
    n: int = 0
    #: 组内"自己也判 flat"的案例数（按多种子均值跑判据）
    flat_cases: int = 0
    #: 组内"换种子后受损前三集合会变"的案例数
    unstable_cases: int = 0
    #: 参与判据的案例名（供报告核对，不是摘要）
    flat_labels: tuple[str, ...] = ()
    unstable_labels: tuple[str, ...] = ()
    #: ``phenomenon`` = 用的是现象级参照组；``shock_type`` = 现象组不足，退回通道级
    scope: str = "phenomenon"
    note: str = ""

    @property
    def flat_rate(self) -> float | None:
        return (self.flat_cases / self.n) if self.n else None

    @property
    def unstable_rate(self) -> float | None:
        return (self.unstable_cases / self.n) if self.n else None

    @property
    def unreliable_cases(self) -> int:
        """flat 与不稳定取并集——一个案例可能既 flat 又翻转，不重复计数。"""
        return len(set(self.flat_labels) | set(self.unstable_labels))

    @property
    def unreliable_rate(self) -> float | None:
        return (self.unreliable_cases / self.n) if self.n else None

    @property
    def sufficient(self) -> bool:
        """样本够不够下"结论可靠性"判断。不够时调用方只能用它做披露。"""
        return self.n >= MIN_CASES

    @property
    def blocks_ranking(self) -> bool:
        """是否应当**禁止**在当前案例上印名次。

        两个条件同时要：样本够（否则一例的答案就是"百分之百"），
        且不可靠比例过门槛。
        """
        rate = self.unreliable_rate
        return bool(self.sufficient and rate is not None and rate >= FLAT_RATE_GATE)

    @property
    def label(self) -> str:
        if self.scope == "phenomenon" and self.phenomenon:
            return f"参照组 {self.shock_type}/{self.phenomenon}（{self.n} 例）"
        return f"参照组 {self.shock_type}（通道级，{self.n} 例）"


@dataclass(frozen=True)
class StructureProfile:
    """一个现象类别的结构画像（同类案例的图骨架长什么样）。"""

    phenomenon: str
    n: int = 0
    #: 每个案例的 {关系类型: 条数} 的合计，归一后就是"这类案例通常有哪些边"
    edge_types: dict[str, float] = field(default_factory=dict)
    #: 有真实承接边（relief / reroute）的案例占比
    relief_share: float | None = None
    #: 缓冲厚度（年）的分位数
    buffer: dict[str, float] = field(default_factory=dict)
    members: tuple[str, ...] = ()


def historical_cards() -> list:
    """有 ``phenomenon`` 且可用的卡片（情景卡没有 phenomenon，天然被排除）。"""
    cards, _ = card_store.load_cards(include_draft=False)
    return [card for card in cards if card.phenomenon and card.usable]


def cases_of(shock_type: str, phenomenon: str = "") -> list:
    return [
        card
        for card in historical_cards()
        if card.impact_kind == shock_type and (not phenomenon or card.phenomenon == phenomenon)
    ]


def _case_reliability(card, model_key: str, seeds: Sequence[int]) -> tuple[bool, bool]:
    """某个历史案例的答案稳不稳。返回 (是否 flat, 是否换种子就翻)。

    两个测度分别对应两种失效：
      - ``flat``：多种子均值上极差都过不了 ``FLAT_GAP`` ⇒ 这个案例本身没信息；
      - ``unstable``：受损前三的**集合**随种子变 ⇒ 排名不可复现。
        注意这一条在 ``expectation``（去随机）模型下**恒为 False**，
        因为那个模型按构造就是确定性的——这不是缺陷，是它的定义。
    """
    deterministic = bool(getattr(tx.build(model_key), "deterministic", False))
    run_seeds = tuple(seeds[:1]) if (deterministic and seeds) else tuple(seeds)
    card_sig = _file_sig(getattr(card, "path", None))
    cache_key = None
    if card_sig is not None:
        cache_key = (
            card.key,
            card_sig,
            model_key,
            run_seeds,
            _file_sig(_alignment.REGISTRY),
        )
        cached = _RELIABILITY_CACHE.get(cache_key)
        if cached is not None:
            return cached

    case = case_mod.card_to_case(card)
    labels = card.labels()
    acc: dict[str, list[float]] = {}
    tops: set[tuple[str, ...]] = set()
    for seed in run_seeds:
        model = StrategicSandboxModel(
            case.graph,
            card.profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key=model_key,
            step_days=case.step_days,
        )
        model.run(case.steps)
        rows = [row for row in model.damage_report() if row["id"] != case.epicenter]
        for row in rows:
            acc.setdefault(row["id"], []).append(float(row["damage_pct"]))
        ranked = sorted(rows, key=lambda row: -float(row["damage_pct"]))
        tops.add(tuple(str(row["id"]) for row in ranked[:3]))
    mean_rows = [
        {"id": node_id, "entity": labels.get(node_id, node_id), "damage_pct": sum(values) / len(values)}
        for node_id, values in acc.items()
    ]
    flat = vd.verdict(mean_rows)["level"] == "flat"
    result = (flat, False if deterministic else len(tops) > 1)
    if cache_key is not None:
        if len(_RELIABILITY_CACHE) > 512:
            _RELIABILITY_CACHE.clear()
        _RELIABILITY_CACHE[cache_key] = result
    return result


def group_evidence(
    shock_type: str,
    phenomenon: str = "",
    model_key: str = "expectation",
    seeds: Sequence[int] = SEEDS,
) -> GroupEvidence:
    """跑一遍参照组，报告"这一类问题历史上给出的答案稳不稳"。

    ``model_key`` 必须**跟当前推演用同一个模型**：参照组的意义是"在这种算法下，
    这一类问题的答案稳不稳"。拿 ``expectation`` 去评估一个跑在 ``economic`` 上的
    推演，等于用确定性模型的稳定性给随机模型背书——而这个差别正是要测的东西。
    """
    members = cases_of(shock_type, phenomenon)
    if not members:
        return GroupEvidence(shock_type=shock_type, phenomenon=phenomenon, n=0, note="参照组为空")
    flat_labels: list[str] = []
    unstable_labels: list[str] = []
    for card in members:
        flat, unstable = _case_reliability(card, model_key, seeds)
        if flat:
            flat_labels.append(card.label)
        if unstable:
            unstable_labels.append(card.label)
    evidence = GroupEvidence(
        shock_type=shock_type,
        phenomenon=phenomenon,
        n=len(members),
        flat_cases=len(flat_labels),
        unstable_cases=len(unstable_labels),
        flat_labels=tuple(flat_labels),
        unstable_labels=tuple(unstable_labels),
        scope="phenomenon",
    )
    rate = evidence.unreliable_rate or 0.0
    if not evidence.sufficient:
        note = (
            f"参照组仅 {evidence.n} 例（< {MIN_CASES}）：不构成分布，"
            "只用于披露，不据它禁止名次"
        )
    elif evidence.blocks_ranking:
        note = (
            f"同类 {evidence.n} 例中 {evidence.unreliable_cases} 例不稳"
            f"（稳定仅 {evidence.n - evidence.unreliable_cases}/{evidence.n}；"
            f"flat {evidence.flat_cases} + 换种子翻 {evidence.unstable_cases}，"
            f"不稳率 {rate:.0%} ≥ 门槛 {FLAT_RATE_GATE:.0%}）⇒ 该通道历史上给不出可复现的名次"
        )
    else:
        stable = evidence.n - evidence.unreliable_cases
        stable_rate = stable / evidence.n if evidence.n else 0.0
        note = (
            f"同类 {evidence.n} 例中 {stable} 例稳定"
            f"（稳定率 {stable_rate:.0%} > 门槛 {1 - FLAT_RATE_GATE:.0%}）"
            "⇒ 历史支持该通道区分国别"
        )
    if evidence.blocks_ranking and model_key != "expectation":
        #: 拦下来时必须给出可操作的下一步，否则读者只会把整段话当成"工具不好用"。
        #: 提示必须同时写出代价：去随机的代价是失去"可能完全不发生"这一档。
        note += (
            "；该模型逐边掷骰，改用 `expectation`（去随机）可消除这一条，"
            "代价是失去「可能完全不发生」这一档"
        )
    return GroupEvidence(
        shock_type=evidence.shock_type,
        phenomenon=evidence.phenomenon,
        n=evidence.n,
        flat_cases=evidence.flat_cases,
        unstable_cases=evidence.unstable_cases,
        flat_labels=evidence.flat_labels,
        unstable_labels=evidence.unstable_labels,
        scope="phenomenon",
        note=note,
    )


def best_group(
    shock_type: str,
    phenomenon: str = "",
    model_key: str = "expectation",
    seeds: Sequence[int] = SEEDS,
) -> GroupEvidence:
    """优先现象级参照组；不足 ``MIN_CASES`` 例时**退回通道级**，并说明退回了。

    为什么允许退回：现象级只有一例时（2023 红海的「航运通道」），
    如果就此放弃判据，等于"最需要参照的案例反而没有参照"。而通道级
    （physical 的四例）虽然更粗，回答的仍是同一个问题——"这条通道
    历史上给过稳定名次吗"。

    退回必须**写在 note 里**：读者要知道这个结论来自更粗的分组，
    否则"通道级证据"会被当成"现象级证据"引用（这正是本库反复出现的
    一类错误：口径悄悄放宽，读数看起来没变）。
    """
    if phenomenon:
        narrow = group_evidence(shock_type, phenomenon, model_key=model_key, seeds=seeds)
        if narrow.sufficient:
            return narrow
        wide = group_evidence(shock_type, "", model_key=model_key, seeds=seeds)
        if wide.n > narrow.n:
            return GroupEvidence(
                shock_type=wide.shock_type,
                phenomenon=phenomenon,
                n=wide.n,
                flat_cases=wide.flat_cases,
                unstable_cases=wide.unstable_cases,
                flat_labels=wide.flat_labels,
                unstable_labels=wide.unstable_labels,
                scope="shock_type",
                note=(
                    f"现象类别「{phenomenon}」仅 {narrow.n} 例，退回通道级参照组；" + wide.note
                ),
            )
        return narrow
    return group_evidence(shock_type, "", model_key=model_key, seeds=seeds)


def _quantiles(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)
    n = len(ordered)
    return {
        "min": round(ordered[0], 4),
        "p25": round(ordered[max(0, int(n * 0.25) - (1 if n > 3 else 0))], 4),
        "median": round(statistics.median(ordered), 4),
        "p75": round(ordered[min(n - 1, int(n * 0.75))], 4),
        "max": round(ordered[-1], 4),
        "n": n,
    }


def structure_profile(phenomenon: str) -> StructureProfile:
    """同类案例的图骨架画像：边类型构成、承接边普及率、缓冲分位。"""
    members = [card for card in historical_cards() if card.phenomenon == phenomenon]
    if not members:
        return StructureProfile(phenomenon=phenomenon, n=0)
    tally: dict[str, float] = {}
    relief = 0
    buffers: list[float] = []
    for card in members:
        for relation in card.relations:
            tally[relation.type] = tally.get(relation.type, 0) + 1
        if any(
            relation.type in ("substitute", "competition")
            and (relation.semantics or "relief") in ("relief", "reroute")
            for relation in card.relations
        ):
            relief += 1
    total_edges = sum(tally.values()) or 1
    return StructureProfile(
        phenomenon=phenomenon,
        n=len(members),
        edge_types={key: round(value / total_edges, 3) for key, value in sorted(tally.items())},
        relief_share=round(relief / len(members), 3),
        buffer=_quantiles([_card_buffer(card) for card in members if _card_buffer(card) is not None]),
        members=tuple(card.label for card in members),
    )


def _card_buffer(card) -> float | None:
    from . import analogue

    value = analogue.static_fingerprint(card).values.get("buffer")
    return None if value is None else float(value)


def parameter_quantiles(phenomenon: str, field_name: str) -> dict[str, float]:
    """同类案例里某个**节点字段**的分布（跨节点、跨案例）。

    用途是"你填的值落在同类案例的什么位置"。空字典表示组里没人填过这一列——
    那种情况下不该说"你偏离了同类"，只能承认"没有参照"。
    """
    members = [card for card in historical_cards() if card.phenomenon == phenomenon]
    values: list[float] = []
    for card in members:
        for actor in card.actors:
            raw = actor.attrs.get(field_name)
            if raw is None or raw == "":
                continue
            try:
                values.append(float(raw))
            except (TypeError, ValueError):
                continue
    return _quantiles(values)


#: 先验要看的字段：全是**会改变排序**的那几个。
#:
#: 不收 ``gdp_usd_tn``/``power`` 这类"体量"字段——它们偏离同类是正常的
#: （同类里既有美国也有孟加拉国），报出来全是噪声，会把真正的偏离淹掉。
PRIOR_FIELDS = (
    "commodity_import_share",
    "control",
    "buffer_days",
    "self_sufficiency",
    "fixed_cost_share",
    "regulatory_burden",
)

#: 只报"出界"、不报"中位 2 倍"的字段。
#:
#: ``buffer_days`` 在不同卡上分别是库存天数 / 进口覆盖 / 准入天数，
#: **单位相同但口径不同**。倍数比较会把口径差异读成"数值偏离"
#: （2026-12-05 实测：18 条警告里 13 条来自倍数、只有 5 条真出界）。
#: 出界仍然有意义——落在同类全部取值之外，无论哪种口径都需要解释。
OUT_OF_RANGE_ONLY = ("buffer_days",)

#: 震中豁免的字段：震中是冲击源，"受害者"的分布不适用于它。
#:
#: ``control`` 的定义就是"对关键环节的供给份额"，震中按定义最高。
#: 2026-12-05 实测：23 个 control 命中里 22 个是震中（96%）。
#: 把它报成"偏离同类"等于把"谁是震中"复述一遍，还会挤掉真正的提问。
#:
#: **只豁免 control**：其余字段震中仍可能填错
#: （监管负担 12 vs 同类 85 是笔误，不是角色差异），不能一起放过。
EPICENTER_EXEMPT = ("control",)


def _field_values(members: Sequence, field_name: str, *, skip_epicenter: bool = False) -> list[float]:
    """一组卡片里某节点字段的全部可解析数值（跨卡、跨节点）。

    ``skip_epicenter`` 用于角色不对称的字段：震中不是"受害者"，
    它的读数放进参照分布会把区间整体拉高（见 ``EPICENTER_EXEMPT``）。
    """
    values: list[float] = []
    for card in members:
        for actor in card.actors:
            if skip_epicenter and actor.id == card.epicenter:
                continue
            raw = actor.attrs.get(field_name)
            if raw is None or raw == "":
                continue
            try:
                values.append(float(raw))
            except (TypeError, ValueError):
                continue
    return values


def parameter_prior(
    phenomenon: str, field_name: str, exclude_key: str = ""
) -> dict[str, float]:
    """同类案例某字段的分布，**排除指定卡片**（留一）。

    为什么要留一：拿一张卡去和"包含它自己"的分布比，它永远不出界。
    这是先验从"展示"变成"可以判"的必要条件——判据必须有可能判错。

    返回空字典表示组里没人填过这一列，或除自己外不足 2 例：
    此时不该说"你偏离了同类"，只能承认没有参照。
    """
    members = [
        card
        for card in historical_cards()
        if card.phenomenon == phenomenon and card.key != exclude_key
    ]
    values = _field_values(members, field_name)
    if len(values) < 2:
        return {}
    return _quantiles(values)


@dataclass(frozen=True)
class PriorDeviation:
    """一个节点字段与同类（留一）分布的偏离，以及"采纳同类"时的候选值。

    ``target`` 不是史实，只是对照实验的替换值：
      · 出界 → 夹回最近的边界（改动最小，且必然落进同类区间）；
      · 倍数偏离（在区间内但极端）→ 同类中位。

    把它当"校正后的真值"是误用；它只用于 ``run_branch_compare.py`` 的重跑，
    报告里必须原样写出替换前后的数。
    """

    actor: str
    field_name: str
    value: float
    target: float
    kind: str  # "out" | "multiple"
    low: float
    high: float
    median: float
    n: int


def prior_deviations(
    card, fields: tuple[str, ...] = PRIOR_FIELDS, factor: float = 2.0
) -> list[PriorDeviation]:
    """逐条列出这张卡与同类（留一）的偏离，并给出"采纳同类"的候选值。

    这是把先验从"报告里的问句"变成"可以重跑的输入"的一步：
    ``prior_warnings`` 只把偏离说出来；这里额外给出 ``target``，
    让对照实验能回答"若按同类口径，名次还成不成立"。

    **范围**：只审计卡片 ``attrs`` 上**填了**的字段。由发票派生的占比
    （``commodity_import_share`` 的 bill/gdp 路径）只存在于编译后的图里，
    不在本清单内——"没被点名"不等于"已核对"。
    """
    if not card.phenomenon:
        return []
    members = [
        item
        for item in historical_cards()
        if item.phenomenon == card.phenomenon and item.key != card.key
    ]
    if len(members) < MIN_CASES - 1:
        #: 除自己外不足 4 例时，区间就是那 4 个数本身，报"偏离"没有意义。
        return []

    out: list[PriorDeviation] = []
    for name in fields:
        #: 一次把参照组取好，逐字段只算这一组的分布。
        #: 不能改成对每个字段再调 ``parameter_prior``——那会把 56 个卡文件
        #: 重读 6 遍（实测一次全库统计要 3 分半），而分布本身是同一批卡片。
        values = _field_values(members, name, skip_epicenter=name in EPICENTER_EXEMPT)
        if len(values) < MIN_CASES - 1:
            #: 字段级也要过同一道门槛：2 个数构不成分布，"区间 [18, 20]"
            #: 只是两个人的取值，不配叫"同类区间"。缺值时宁可不报。
            continue
        stats = _quantiles(values)
        low, high, mid = stats["min"], stats["max"], stats["median"]
        for actor in card.actors:
            if name in EPICENTER_EXEMPT and actor.id == card.epicenter:
                continue
            raw = actor.attrs.get(name)
            if raw is None or raw == "":
                continue
            try:
                value = float(raw)
            except (TypeError, ValueError):
                continue
            if value < low or value > high:
                out.append(
                    PriorDeviation(
                        actor=actor.id,
                        field_name=name,
                        value=value,
                        target=min(max(value, low), high),
                        kind="out",
                        low=low,
                        high=high,
                        median=mid,
                        n=int(stats["n"]),
                    )
                )
            elif (
                name not in OUT_OF_RANGE_ONLY
                and mid > 0
                and (value > mid * factor or value < mid / factor)
            ):
                out.append(
                    PriorDeviation(
                        actor=actor.id,
                        field_name=name,
                        value=value,
                        target=mid,
                        kind="multiple",
                        low=low,
                        high=high,
                        median=mid,
                        n=int(stats["n"]),
                    )
                )
    return out


def prior_warnings(card, fields: tuple[str, ...] = PRIOR_FIELDS, factor: float = 2.0) -> list[str]:
    """这张卡的数值与**同类其他案例**比，哪里出界了。

    这是历史同构第一次**驱动卡片输入**而不是只拦结论：它把"我拍的这个数"
    变成"同类 6 例的区间是多少、你落在哪"。

    判据只有两条，都要求能被推翻：
      · 出界：超出同类（留一）的最小/最大值；
      · 量级偏离：超过中位的 ``factor`` 倍，或低于其倒数。
    第二条对 ``OUT_OF_RANGE_ONLY`` 里的字段不适用（口径不可比，见该常量）；
    ``EPICENTER_EXEMPT`` 里的字段不看震中（角色不对称，见该常量）。

    阈值刻意粗（2 倍、出界）。n≈6 时 ``p10/p90`` 与 min/max 几乎重合，
    用分位数会给人"有精细把握"的错觉——而这正是本库反复反对的那种美化。

    渲染自 ``prior_deviations``：判据只有一份，报告与对照重跑不会各说一套。
    """
    grouped: dict[str, list[PriorDeviation]] = {}
    for deviation in prior_deviations(card, fields, factor):
        grouped.setdefault(deviation.field_name, []).append(deviation)

    out: list[str] = []
    for name, deviations in grouped.items():
        first = deviations[0]
        offenders = [
            (
                f"{item.actor} {item.value:g}（出界）"
                if item.kind == "out"
                else f"{item.actor} {item.value:g}（中位 {item.median:g} 的 {item.value / item.median:.1f} 倍）"
            )
            for item in deviations
        ]
        head = offenders[:2]
        tail = f" 等 {len(offenders)} 处" if len(offenders) > 2 else ""
        note = ""
        if name == "buffer_days":
            #: 缓冲天数在不同卡上口径不同（库存天数 / 进口覆盖 / 准入天数），
            #: 跨卡直接比会把"口径差异"报成"数值偏离"。这一句必须跟着走，
            #: 否则读者会把 2.2 倍当成"这张卡填错了"，而它可能只是另一种口径。
            note = "（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）"
        scope = "（不含震中）" if name in EPICENTER_EXEMPT else ""
        out.append(
            f"`{name}` 与同类 {first.n} 个节点{scope}比："
            + "、".join(head)
            + tail
            + f"；同类区间 [{first.low:g}, {first.high:g}]，中位 {first.median:g}"
            + note
        )
    return out[:4]


def structure_warnings(card) -> list[str]:
    """把"这张卡和同类案例比缺了什么/偏了什么"说出来。

    只报**能改变结论**的偏离，不报风格差异。三条检查各自对应一个已知失效模式：

      1. 同类案例普遍有承接边，这张没有 → 受益方识别必然失效（0 个受益方）；
      2. 缓冲厚度落在同类最低四分位以下 → 它会成为排序的主导项，
         而它可能只是"没填 stock_days 的回落值"（红海卡的美国就是这样被推到第一）；
      3. 现象类别是单例 → 没有参照，一切先验都不成立。
    """
    warnings: list[str] = []
    if not card.phenomenon:
        #: 情景卡没有 phenomenon 是**正常**的（它们不是史料）。此时参照组仍会
        #: 按通道级退回（见 ``best_group``），所以不能说"无参照组"——那会和
        #: 报告里刚打印出来的通道级参照组自相矛盾。区别只有一条：没有现象级对照。
        return [
            f"未声明 phenomenon：只能按通道级（{card.impact_kind}）参照组评估，"
            "无法做现象级对照。情景卡这样是正常的；史料卡需要补"
        ]

    profile = structure_profile(card.phenomenon)
    if profile.n <= 1:
        warnings.append(
            f"现象类别「{card.phenomenon}」在库里仅 {profile.n} 例：形不成分布，"
            "所有'同类先验'都不成立（补案例，不要放宽门槛）"
        )
        return warnings

    has_relief = any(
        relation.type in ("substitute", "competition")
        and (relation.semantics or "relief") in ("relief", "reroute")
        for relation in card.relations
    )
    if not has_relief and (profile.relief_share or 0.0) >= 0.6:
        warnings.append(
            f"同类 {profile.n} 例中 {profile.relief_share:.0%} 有承接边，本卡一条都没有："
            "受益方识别会恒为空（0 个受益方），而这不是'本案例没有受益方'"
        )

    own = _card_buffer(card)
    reference = profile.buffer or {}
    if own is not None and reference.get("p25") is not None and own < reference["p25"]:
        warnings.append(
            f"缓冲厚度 {own:.2f} 年低于同类 25 分位 {reference['p25']:.2f} 年"
            f"（中位 {reference['median']:.2f}）：它会主导损害排序。"
            "先确认这是实测值而不是 `buffer_days` 的回落值——"
            "`basis: fallback` 的缓冲不该决定名次"
        )
    return warnings


def format_group(evidence: GroupEvidence, structure: StructureProfile | None = None) -> str:
    """把证据排成报告能贴的段落。**必须同时给出"够不够用"，不能只给比例。**"""
    lines = [f"{evidence.label}"]
    if evidence.n == 0:
        lines.append("  参照组为空：库里没有同类型可用的历史案例。")
        return "\n".join(lines)
    rate = evidence.unreliable_rate or 0.0
    stable = evidence.n - evidence.unreliable_cases
    stable_rate = stable / evidence.n if evidence.n else 0.0
    lines.append(
        f"  参照组稳定：{stable}/{evidence.n}（{stable_rate:.0%}）"
        f"｜不稳 {evidence.unreliable_cases}/{evidence.n} = flat {evidence.flat_cases}"
        f" + 换种子翻 {evidence.unstable_cases}"
    )
    for label in evidence.flat_labels:
        lines.append(f"    · flat：{label}")
    for label in evidence.unstable_labels:
        lines.append(f"    · 翻转：{label}")
    lines.append(f"  {evidence.note}")
    if structure and structure.n:
        relief = structure.relief_share or 0.0
        lines.append(
            f"  结构画像：承接边普及率 {relief:.0%}；边类型 {structure.edge_types}"
        )
        if structure.buffer:
            lines.append(
                f"  缓冲（年）：min {structure.buffer['min']} / 中位 {structure.buffer['median']}"
                f" / max {structure.buffer['max']}"
            )
    return "\n".join(lines)
