"""历史同构坐标：用「机制向量」给案例找同类，并用留一法评估它是否可信。

为什么要机制向量，而不是图同构：
    1979 石油危机与 2023 红海在拓扑上都是"一个中心 + 多个三跳受害方"的星形结构，
    但一个是价格冲击、一个是航运中断。按形状比会把它们错配成同一类。
    本模块只比较**模型自己的一等量**：损失来自哪条通道、余粮多厚、能否转单。

坐标（全部无量纲，可直接比）：
    price_share       贸易条件损失 / 总折损
    conflict_share    劳资对峙损失 / 总折损
    regulatory_share  监管强制成本损失 / 总折损
    buffer            受损方缓冲天数的中位数（年）
    substitute_rate   承接缺口的边（替代供给源 / 受害转单）占全部边的比例

零值不等于同构（2026-11-13 修正）：
    参照库里某一维若所有案例都为零，说明这一维在历史上**没有出现过分歧**，
    此时"双方都为零"不构成同构证据——那是"双方都没有这个机制"。
    因此 ``compare()`` 在双方均为零时直接跳过该维，``distance()`` 也不计入它；
    只有一方非零时，才按"落在极差之外、差异最大化"计为差异项。

硬门槛：冲击类型（price / physical / access / regulatory_cost）不同不互比——
这一刀能砍掉大部分错配。
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Iterable, Sequence

from . import backtest
from .engine import StrategicSandboxModel

FEATURES = ("price_share", "conflict_share", "regulatory_share", "buffer", "substitute_rate")

#: 冲击类型的中文名。**唯一来源**：报告、界面、LLM 支路都从这里取，
#: 避免新增类型时三处标签表各漏一处（2026-11-12 就出现过这种漏标）。
TYPE_TEXT = {
    "price": "价格冲击",
    "physical": "物理断供",
    "access": "市场准入",
    "regulatory_cost": "监管成本",
    "mixed": "混合",
}

#: 浮点等值判定的容差。坐标都做过四位小数舍入，1e-9 足够区分"真为零"与"舍入后的零"。
_EPS = 1e-9

#: 一维要在参照库里分布得足够开，才配拿来当判据。
#:
#: 为什么需要这道闸（2026-11-13 实测）：``conflict_share`` 全库只有 1979 年英国一处非零，
#: 极差 0.029。按极差归一化，任何两个案例在这一维上只要差 0.029——不到三个百分点——
#: 就会被算成**满格差异 1.0**，与"一个有大屠杀、一个没有"等价。于是这一维从
#: "区分力最弱的维度"变成了"区分力最强的维度"，而且它只有一例支撑。
#:
#: 阈值取 0.05 不是随手定的：它和 ``test_power.FLAT_GAP`` 同源——本系统里
#: 受害者损害极差小于 5pp 就被判定为「并列、排序由舍入噪声决定」。既然小于 5pp
#: 的差异在本库不构成陈述，那么小于 5pp 的**极差**也不该构成判据。
#:
#: 越过闸的行为分两种，与原零极差逻辑一致：
#:   - 双方都是零（delta≈0）：跳过，"都没有这个机制"不是同构证据；
#:   - 一方非零：**按 MIN_SPAN 归一，而不是按那个小得可怜的极差**——于是 0.03 的
#:     差距落在半程（0.6），不再一上来就是满格 1.0；真正大的差距照样到 1.0。
MIN_SPAN = 0.05


def _dim_diff(left: float, right: float, span: float) -> tuple[float, bool]:
    """单维归一化差异，以及该维是否参与比较。

    ``span`` 取自参照库的极差。三种情况：
      - 极差越过 ``MIN_SPAN``：按极差归一化，超出 1.0 截断（外推不该被无限放大）。
      - 极差不足 ``MIN_SPAN`` 且两值相等：**不参与比较**——这一点上全库都没分歧，
        相同只是"都没有"，不是同构；而且样本量撑不起一个判据。
      - 极差不足 ``MIN_SPAN`` 但两值不等：分母用 ``MIN_SPAN`` 而非那个极差，
        否则 0.03 的微小差距会被放大成满格 1.0，与"一个有、一个没有"等价。
    """
    delta = abs(left - right)
    if span > MIN_SPAN:
        return min(delta / span, 1.0), True
    if delta < _EPS:
        return 0.0, False
    return min(delta / MIN_SPAN, 1.0), True


#: 用于评估的「现象类别」标签（人工标注，只服务留一验证，不进入产品逻辑）
PHENOMENON = {
    "1973_oil_crisis": "能源价格",
    "1979_second_oil_crisis": "能源价格",
    "2008_oil_price_spike": "能源价格",
    "2022_europe_energy": "能源价格",
    # 2026-11-17 新增：粮食价格冲击。单独一类而不是并进「能源价格」——
    # 两者共用价格通道，但冲击源不同（产油国限供 vs 出口国因灾停供），
    # 且需求侧弹性差一个量级（粮食是必需品，短期几乎无替代）。
    # 单例类在留一法里会标「同类仅此一例」，这是覆盖缺口，不是配错。
    "2010_russia_wheat_ban": "粮食价格",
    "2011_thai_flood": "供应链断点",
    "2011_tohoku_earthquake": "供应链断点",
    "2021_chip_shortage": "供应链断点",
    "2019_japan_korea_materials": "供应链断点",
    "2018_trade_war": "贸易准入",
    # 2026-11-17 补入两张准入型史料卡：与贸易战同属「市场准入被限制」，
    # 但手段不同——贸易战是加税，洗衣机是配额+累进关税，俄禁令是直接关门。
    # 三者共享 market_access 缓冲口径，正好构成一组可比的「准入门价格」样本。
    "2018_us_washer_safeguard": "贸易准入",
    "2014_russia_food_ban": "贸易准入",
    # 2026-11-17 补登记：这两张一直是 access 型 verified 卡，却从未进入同构库，
    # 于是「准入类有多少历史案例」在两处给出了两个数（回测 5 例、同构 3 例）。
    # 口径不一致本身就是缺陷——登记进来，让两个数来自同一个来源。
    "2013_eu_china_solar_undertaking": "贸易准入",
    "2019_china_volume_procurement": "贸易准入",
    "2023_red_sea_shipping": "航运通道",
    # 2026-11-13 新增：监管重新定价参与权（不是禁令，是把参与价值削薄）
    "2023_nem3_california_solar": "监管定价",
    # 2026-11-14 补入四张合规成本型史料卡：与 NEM3 同属 regulatory_cost，
    # 但机制不同——NEM3 是「参与价值被削薄」（收入端按比例缩水），
    # 这四张是「与收入无关的强制支出」（按物质/按主体/按账户/按合规程序收费）。
    # 二者必须同组可比：它们共享同一通道，却会给出不同的受损次序，
    # 这正是同构检索要区分的东西。
    "2004_sox_404": "合规成本",
    "2010_reach_registration": "合规成本",
    "2011_durbin_interchange": "合规成本",
    "2018_gdpr_consent": "合规成本",
}


@dataclass(frozen=True)
class Fingerprint:
    key: str
    label: str
    shock_type: str
    values: dict[str, float]

    def distance(self, other: "Fingerprint", ranges: dict[str, float] | None = None) -> float:
        """按各维极差归一化后的平均绝对差（Gower 距离）。类型不同返回 1.0。

        必须按极差归一化：否则 buffer（0.07—0.42 年）会压过 price_share（0—0.19），
        距离看起来"很近"，实际却由单一维度主导。

        分母只数**参与比较**的维度：参照库里整列为零的那一维不参与，
        否则「双方都没有这个机制」会白送一个同构项、把距离凭空压低。
        """
        if self.shock_type != other.shock_type:
            return 1.0
        spans = ranges or {name: 1.0 for name in FEATURES}
        parts = []
        for name in FEATURES:
            diff, counted = _dim_diff(self.values[name], other.values[name], spans.get(name) or 0.0)
            if counted:
                parts.append(diff)
        return sum(parts) / len(parts) if parts else 0.0


def fingerprint(card, seed: int = 7) -> Fingerprint:
    """跑一遍该卡片的基准情景，把损失拆成机制占比。"""
    case = backtest.card_to_case(card)
    model = StrategicSandboxModel(
        case.graph,
        card.profile,
        shock_target=case.epicenter,
        seed=seed,
        step_days=case.step_days,
    )
    model.run(case.steps)
    rows = [row for row in model.damage_report() if row["id"] != case.epicenter]

    total = sum(row["damage_pct"] for row in rows) or 1.0
    price_share = sum(row.get("price_pct", 0.0) for row in rows) / total
    conflict_share = sum(row.get("conflict_pct", 0.0) for row in rows) / total
    #: 监管强制成本造成的折损占比。它由 ``regulatory_burden`` 经固定成本刚性放大而来，
    #: 与 price_share / conflict_share 是三条互不重叠的通道（见 transmission.settle_costs）。
    regulatory_share = sum(row.get("regulatory_pct", 0.0) for row in rows) / total
    buffers = [
        row["buffer"]["days"] / 365.0
        for row in rows
        if row.get("buffer") and row["buffer"].get("days")
    ]
    #: 承接缺口的边占全部边的比例（2026-11-12 重定）。
    #:
    #: 历史教训：这个量原名「替代能力」，但当时数的是**全图**所有 substitute/competition 边，
    #: 其中多数挂在施压方/震中身上（如「沙特→伊朗/苏联」「俄→美/挪/卡」），
    #: 表达的是"谁因缺口获利"，不是"受损方能否换到货"。9 例里有 5 例名不副实。
    #:
    #: 现在只数 ``semantics`` 为 relief（替代供给源）或 reroute（受害转单）的边；
    #: relay（受益传导）与 comp（竞争）不计——它们不构成供货能力。
    #: 未标注 semantics 的边按 relief 处理，保证未重标的旧卡片行为不变。
    subs = sum(
        1
        for rel in card.relations
        if rel.type in ("substitute", "competition")
        and (getattr(rel, "semantics", "") or "relief") in ("relief", "reroute")
    )
    return Fingerprint(
        key=card.key,
        label=card.label,
        shock_type=card.impact_kind,
        values={
            "price_share": round(price_share, 4),
            "conflict_share": round(conflict_share, 4),
            "regulatory_share": round(regulatory_share, 4),
            "buffer": round(statistics.median(buffers), 4) if buffers else 0.5,
            "substitute_rate": round(subs / max(len(card.relations), 1), 4),
        },
    )


def fingerprints(include_scenario: bool = True, seed: int = 7) -> list[Fingerprint]:
    from . import cards as card_store

    cards, _ = card_store.load_cards(include_draft=include_scenario)
    return [fingerprint(card, seed=seed) for card in cards]


#: 把连续量翻译成「条件」，用于给人看的同构/差异比对。
#: 阈值是显式假设：改这里等于改判定口径，应当与案例集一起版本化。
CONDITION_RULES = {
    "price_share": (
        "价格主导",
        lambda v: "价格主导" if v >= 0.5 else ("价格次要" if v >= 0.1 else "价格可忽略"),
    ),
    "buffer": (
        "缓冲厚度",
        lambda v: "厚缓冲" if v >= 0.3 else ("中缓冲" if v >= 0.15 else "薄缓冲"),
    ),
    "substitute_rate": (
        # 分子已只含真正的承接边（relief / reroute），因此「有一条」即算有承接。
        # 不用比例阈值：1979 是 1/12=0.083、2011 泰国是 1/11=0.091，
        # 用 0.1 卡会把"确实有人补位"判成无承接——分母大小不该决定语义。
        "补偿供给",
        lambda v: "有承接" if v > 0 else "无承接",
    ),
    "conflict_share": (
        "对峙成本",
        lambda v: "有对峙" if v >= 0.01 else "无对峙",
    ),
    "regulatory_share": (
        "监管成本",
        lambda v: "监管主导" if v >= 0.5 else ("监管次要" if v >= 0.1 else "监管可忽略"),
    ),
}


def conditions(fp: Fingerprint) -> dict[str, str]:
    """把机制向量翻译成可读标签（只用于描述，不用于判同异）。"""
    return {name: rule[1](fp.values[name]) for name, rule in CONDITION_RULES.items()}


def feature_ranges(pool: Sequence[Fingerprint]) -> dict[str, float]:
    """各维极差，用于归一化距离与判定阈值。

    这里**不再把零极差补成 1.0**：补一个假极差会让"参照库里整列为零"的维度
    看起来可以正常比较，于是「双方都是零」被算成同构。零就是零，
    怎么处理由 ``_dim_diff`` 决定（跳过，或按超出包围盒计最大差异）。
    """
    out: dict[str, float] = {}
    for name in FEATURES:
        values = [fp.values[name] for fp in pool]
        span = max(values) - min(values)
        out[name] = span if span > _EPS else 0.0
    return out


#: 同一维归一到极差后，差异小于这个比例才算「同构」。
#: 取 0.25 是个显式约定：四分之一的极差之内视为同类，超过就算差异。
SAME_TOLERANCE = 0.25


def group_dimension_audit(pool: Sequence[Fingerprint]) -> list[dict[str, object]]:
    """按冲击类型分组，报出**组内**每一维还有没有区分力（2026-11-14）。

    为什么不能只报全库极差：``_dim_diff`` 的归一化分母取自**全库**，只要全库
    有分歧，这一维在每一组里都算"有效"——哪怕本组内五例取值完全相同。于是
    分子恒为 0、分母照样占一个名额。

    后果分两层，必须分开说：
      - **排序不受影响**：同一组内所有配对都除以同一个分母，是个常数乘数。
      - **距离的绝对值不再等于"五维平均差"**：物理断供组实际只有两维在投票
        （缓冲、承接），另两维（价格份额、监管成本）在该组内全员为零，只贡献
        0 分子，把距离整体压到 2/5。

    所以"五维坐标"要按病种读，不能按库读。留一验证命中率高，在物理断供这一
    组上只能说明**缓冲厚度的排序**找对了，不能说明五项机制都吻合——这句不写
    进报告，读者会把 7/8 当成"五维模型很准"。

    单例组（库里只有一例的类型）没有组内配对，``comparable=False``，
    不能报"维度都有效"：那是没有比较对象，不是比较通过。
    """
    spans = feature_ranges(pool)
    kinds: list[str] = []
    for fp in pool:
        if fp.shock_type not in kinds:
            kinds.append(fp.shock_type)
    rows: list[dict[str, object]] = []
    for kind in kinds:
        group = [fp for fp in pool if fp.shock_type == kind]
        if len(group) < 2:
            rows.append(
                {
                    "shock_type": kind,
                    "count": len(group),
                    "active": [],
                    "flat": [],
                    "comparable": False,
                    "spans": {},
                }
            )
            continue
        active: list[str] = []
        flat: list[str] = []
        for name in FEATURES:
            values = {round(fp.values[name], 6) for fp in group}
            (flat if len(values) == 1 else active).append(name)
        rows.append(
            {
                "shock_type": kind,
                "count": len(group),
                "active": active,
                "flat": flat,
                "comparable": True,
                "spans": {name: spans.get(name, 0.0) for name in FEATURES},
            }
        )
    return rows


def compare(
    target: Fingerprint,
    neighbour: Fingerprint,
    ranges: dict[str, float] | None = None,
) -> tuple[list[str], list[str]]:
    """返回 (同构项, 差异项)，判定与距离用同一套归一化，保证两者不矛盾。

    参照库里整列为零的维度：双方都为零时**既不算同构也不算差异**，直接跳过
    （"都没有这个机制"不是证据）；只有一方非零时才算差异。
    """
    spans = ranges or feature_ranges([target, neighbour])
    left, right = conditions(target), conditions(neighbour)
    same: list[str] = []
    diff: list[str] = []
    for name in FEATURES:
        unit = "年" if name == "buffer" else ""
        span = spans.get(name) or 0.0
        ratio, counted = _dim_diff(target.values[name], neighbour.values[name], span)
        if not counted:
            continue
        if ratio <= SAME_TOLERANCE:
            same.append(f"{left[name]}")
            continue
        if left[name] == right[name]:
            # 标签相同但幅度差得多：说清是"同类不同强度"，避免读者以为标签打架
            text = (
                f"{CONDITION_RULES[name][0]}：双方都属「{left[name]}」，但强度 "
                f"{target.values[name]:.2f}{unit} vs {neighbour.values[name]:.2f}{unit}"
            )
        else:
            text = (
                f"{CONDITION_RULES[name][0]}：本案例 {left[name]}（{target.values[name]:.2f}{unit}）"
                f" / 对方 {right[name]}（{neighbour.values[name]:.2f}{unit}）"
            )
        diff.append(text)
    return same, diff


def analogue_for(key: str, seed: int = 7, k: int = 3) -> list[tuple[float, Fingerprint]]:
    """给定案例（可以是情景卡），返回同类型的历史同构候选。"""
    pool = fingerprints(include_scenario=True, seed=seed)
    target = next((fp for fp in pool if fp.key == key), None)
    if target is None:
        return []
    historical = [fp for fp in pool if fp.key in PHENOMENON]
    same_type = [fp for fp in historical if fp.shock_type == target.shock_type]
    return neighbours(target, same_type, k=k, ranges=feature_ranges(historical))


def neighbours(
    target: Fingerprint,
    pool: Sequence[Fingerprint],
    k: int = 3,
    ranges: dict[str, float] | None = None,
) -> list[tuple[float, Fingerprint]]:
    """极差必须取自**全库**：候选集只有两个案例时，任何与目标不同的值都会被算成 1.0。"""
    spans = ranges or feature_ranges(pool)
    scored = [(target.distance(other, spans), other) for other in pool if other.key != target.key]
    scored.sort(key=lambda item: item[0])
    return scored[:k]


def leave_one_out(seed: int = 7) -> list[dict[str, object]]:
    """留一验证：把每个案例从库中拿掉，看机制坐标能否找回同类。

    判定标准不是"相似度高低"，而是**找回的最近邻是否属于同一现象类别**。
    这样才能被证伪——标签是人事先定的，不是模型给的。
    """
    pool = [fp for fp in fingerprints(include_scenario=False, seed=seed) if fp.key in PHENOMENON]
    rows: list[dict[str, object]] = []
    for target in pool:
        others = [fp for fp in pool if fp.key != target.key]
        same_type = [fp for fp in others if fp.shock_type == target.shock_type]
        same_class = [fp for fp in others if PHENOMENON.get(fp.key) == PHENOMENON.get(target.key)]
        if not same_type or not same_class:
            # 没有候选有两种来源，必须分开报，否则会把「库没覆盖」记成「向量找不回」：
            #   · 同冲击类型的都没有 → 类型唯一；
            #   · 类型还有别例，但本现象类别只有它自己（2026-11-14 的 NEM3：
            #     regulatory_cost 下已有 5 例，但「监管定价」这个子类别只有它一例）
            #     → 同类仅此一例。此时「命中」在定义上不可能成立，
            #     计入分母只会让向量质量背上一笔覆盖率欠账。
            reason = "类型唯一" if not same_type else "同类仅此一例"
            rows.append(
                {
                    "案例": target.label,
                    "现象类别": PHENOMENON.get(target.key, "—"),
                    "最近同构": f"—（{reason}，无候选）",
                    "同构类别": "—",
                    "距离": None,
                    "命中": None,
                }
            )
            continue
        dist, neighbour = neighbours(target, same_type, k=1, ranges=feature_ranges(pool))[0]
        rows.append(
            {
                "案例": target.label,
                "现象类别": PHENOMENON.get(target.key, "—"),
                "最近同构": neighbour.label,
                "同构类别": PHENOMENON.get(neighbour.key, "—"),
                "距离": round(dist, 3),
                "命中": PHENOMENON.get(target.key) == PHENOMENON.get(neighbour.key),
            }
        )
    return rows


def accuracy(rows: Iterable[dict[str, object]]) -> float:
    """只统计有候选的案例；"库里没有同类"不算错。"""
    scored = [row for row in rows if row["命中"] is not None]
    if not scored:
        return 0.0
    return sum(1 for row in scored if row["命中"]) / len(scored)


def format_table(rows: Sequence[dict[str, object]]) -> str:
    lines = ["| 案例 | 现象类别 | 最近同构 | 同构类别 | 距离 | 命中 |", "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        if row["命中"] is None:
            mark = "—"
        else:
            mark = "✅" if row["命中"] else "❌"
        dist = "—" if row["距离"] is None else f"{row['距离']}"
        lines.append(
            f"| {row['案例']} | {row['现象类别']} | {row['最近同构']} | "
            f"{row['同构类别']} | {dist} | {mark} |"
        )
    return "\n".join(lines)


#: LLM 支路（只在有 API key 时使用）：把史料转成结构化条件，**不给结论**。
#: 输出必须逐字段带 [E#] 引用，无引用的字段由调用方丢弃。
CONDITION_SCHEMA = {
    "shock_type": "price | physical | access",
    "channel": "贸易条件 | 单点停产 | 材料管制 | 通道中断 | 关税准入",
    "buffer_measured": "true | false（缓冲是否有实测值，还是估计值）",
    "substitutable": "true | false（是否存在可转移的替代供给）",
    "evidence": "每个字段对应的 [E#] 引用列表",
}


def condition_prompt(document: str) -> str:
    """构造让 LLM 只做"条件标注"的提示词（结论一律由代码算）。"""
    return (
        "你是史料标注员，只做一件事：把下面这段史料转成结构化条件。\n"
        "禁止给出任何相似度、排名或结论性判断。\n"
        f"字段定义：{CONDITION_SCHEMA}\n"
        "每个字段都必须附 [E#] 引用；无法从原文得出的字段填 null 并在 evidence 里说明。\n"
        "只输出 JSON，不要输出解释。\n\n"
        f"史料：\n{document}"
    )
