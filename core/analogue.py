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

研究例外（2026-12-05）：``cross_type_candidates`` 允许跨类型排列，但返回值
强制带 ``type_mismatch``，且**不进入**推演、参照组闸门或任何判据。它只回答
一个问题：「这两张卡是不是只是类型标签不同」。生产路径仍只用 ``analogue_for``。
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Mapping, Sequence

from . import backtest_eval
from . import cases as case_mod
from . import derive
from . import transmission as tx
from .cases import PARTIAL_THRESHOLD, PASS_THRESHOLD, TYPE_TEXT
from .engine import StrategicSandboxModel

FEATURES = ("price_share", "conflict_share", "regulatory_share", "buffer", "substitute_rate")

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


# ==========================================
# 静态机制坐标（不跑仿真）
# ==========================================
#
# 为什么必须有一条"不跑仿真"的路径（2026-12-04 改造）：
#
# 原实现 ``fingerprint()`` 要先 ``model.run()`` 才能算出五维，于是同构永远是
# 推演的**下游**——它只能解释已经算出来的结果，无法在推演之前提供任何东西。
# 而五维里真正承载"机制"的三条通道，**分子全部是卡片输入**：
#
#   price       = min(commodity_import_share × (m^(1+ε) − 1), 0.6)
#                 ← ``transmission.settle_prices`` 自己写明"是一个输入乘积，不是模型"
#   conflict    = min(conflict_sensitivity × price_damage × (1−indexation) × AMP, 0.15)
#   regulatory  = 固定成本刚性对 regulatory_burden 的放大（会计恒等式）
#
# 也就是说：算不出来只是因为分母用了"级联后的总折损"。分母一换，坐标立刻静态。
#
# 换分母还顺带修了一个隐性污染：原口径 ``price_share = Σprice_pct / Σdamage_pct``
# 会让**级联越强、price_share 越小**。两个机制相同、传导强度不同的案例因此被算成
# 不同机制。新口径用"三通道静态损失量之和"做分母，坐标只反映冲击性质。
#
# 这条改造的另一个用途：静态坐标**不随种子变化**，于是留一法测的才是"向量质量"，
# 而不是"某一次抽样的运气"。

def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return min(max(float(value), lo), hi)


def _num(attrs: dict, name: str, fallback: float = 0.0) -> float:
    raw = attrs.get(name)
    if raw is None or raw == "":
        return fallback
    try:
        return float(raw)
    except (TypeError, ValueError):
        return fallback


def _field_default(profile, name: str, fallback: float = 0.0) -> float:
    """字段缺省值的**唯一来源**是 ``profiles``，不在本模块另写一份。

    这与 ``transmission.settle_prices`` 里「不 getattr 兜底」是同一条纪律：
    坐标口径一旦有了第二个默认值来源，两处就会悄悄分叉。
    """
    for item in profile.node_fields:
        if item.name == name:
            return float(item.default)
    return fallback


def bill_factor(price_shock: dict | None) -> float:
    """价格倍数 → 进口账单倍数（含数量响应）。与 ``transmission.import_bill_factor`` 同源。"""
    multiple = float((price_shock or {}).get("multiple") or 0.0)
    if multiple <= 1.0:
        return 1.0
    return float(multiple) ** (1.0 + tx.IMPORT_DEMAND_ELASTICITY)


def _node_channels(attrs: dict, profile, factor: float, burden_default: float) -> tuple[float, float, float]:
    """单个节点的三通道**静态**损失量（占体量的比例）。不含任何级联项。"""
    # —— 价格通道（贸易条件损失）——
    share = _clamp(_num(attrs, "commodity_import_share"), 0.0, 0.5)
    price_loss = min(share * (factor - 1.0), 0.6) if factor > 1.0 else 0.0
    pass_through = _clamp(
        _num(attrs, "domestic_pass_through", _field_default(profile, "domestic_pass_through", 1.0))
    )
    price_damage = min(price_loss * pass_through, 0.6)

    # —— 劳资对峙通道 ——
    sensitivity = _clamp(_num(attrs, "conflict_sensitivity"))
    indexation = _clamp(_num(attrs, "indexation", _field_default(profile, "indexation", 0.0)))
    gap = price_damage * (1.0 - indexation)
    conflict = (
        min(sensitivity * gap * tx.TransmissionModel.CONFLICT_AMPLIFY, tx.TransmissionModel.max_conflict)
        if sensitivity > 0
        else 0.0
    )

    # —— 监管强制成本通道（会计恒等式，收入取基准 1）——
    burden = _clamp(_num(attrs, "regulatory_burden", burden_default), 0.0, 0.85)
    fixed = _clamp(_num(attrs, "fixed_cost_share"), 0.0, 0.95)
    if fixed >= 0.95 or (fixed <= 0.0 and burden <= 0.0):
        regulatory = 0.0
    else:
        margin = 1.0 - fixed
        net = ((1.0 - burden) - fixed) / margin
        regulatory = max(0.0, 1.0 - max(net, tx.TransmissionModel.min_margin))
    return price_loss, conflict, regulatory


def _node_buffer_days(node_id: str, attrs: dict, edges: Sequence[dict], profile) -> float | None:
    """节点缓冲天数（静态）：按它**最常出现的那类关系的口径**取，再按自给率放大。

    与 ``EconomicCascade.buffer_days`` 的两处差别：
      - 那边是逐条边各算一次、取最可能解释这次折损的一条；这里没有"这次"，只能取主导口径；
      - 自给率放大保持一致（``_with_self_sufficiency`` 同式），否则两份坐标不可比。
    """
    tally: dict[str, int] = {}
    for edge in edges:
        if node_id not in (str(edge.get("source")), str(edge.get("target"))):
            continue
        edge_type = str(edge.get("type") or "")
        #: **替代边不投票**：它的极性是 -1，只传收益、不传损害
        #: （``step_node`` 里第一句就是跳过它）。让它参与"主导缓冲口径"的选举，
        #: 会把 SOX 的 ``SMALL→BIG4`` 这类转单边算成受创通道，于是静态缓冲
        #: 退到 60 天的回落值、而仿真读到 255 天——2026-12-04 实测：修之前
        #: 缓冲这一维的相关系数只有 0.45，修之后才对齐。
        if profile.relation_polarity(edge_type) < 0:
            continue
        kind = str(edge.get("buffer") or "") or profile.buffer_kind(edge_type)
        tally[kind] = tally.get(kind, 0) + 1
    kind = max(tally, key=tally.get) if tally else profile.buffer_kind("")
    computed = derive.compute(kind, attrs)
    days = computed.value if computed is not None else _num(attrs, "buffer_days", 60.0)
    share = _clamp(_num(attrs, "self_sufficiency"), 0.0, 0.98)
    if share > 0:
        days = min(days / max(1.0 - share, 0.02), 1460.0)
    return days


def _substitute_rate(card) -> float:
    """承接缺口的边占全部前向主图边的比例（只数 relief / reroute，排除平行反向 demand_loss）。"""
    forward = [relation for relation in card.relations if relation.type != "demand_loss"]
    counted = sum(
        1
        for relation in forward
        if relation.type in ("substitute", "competition")
        and (getattr(relation, "semantics", "") or "relief") in ("relief", "reroute")
    )
    return counted / max(len(forward), 1)


def static_components(
    data: dict, profile, exclude: str | None = None
) -> tuple[float, float, float, float | None]:
    """从 **graph dict** 算三通道静态损失量之和，与受损方缓冲中位数（年）。

    这是静态坐标的**唯一实现**。卡片路径（``static_fingerprint``）与运行时沙盘路径
    （``ai_analogue.scene_profile``）都调它——两条路径若各写一份，迟早会分叉，
    而分叉的表现是"库里的坐标和界面上的坐标不可比"，且不会报错。

    返回的 buffer 为 ``None`` 表示"一个节点的缓冲都没算出来"，
    由调用方决定显示 0.5 还是标 missing——不在这里替它编一个中性值。
    """
    factor = bill_factor(data.get("price_shock"))
    edges = list(data.get("edges") or [])
    price_sum = conflict_sum = regulatory_sum = 0.0
    buffers: list[float] = []
    for node in data.get("nodes") or []:
        node_id = str(node.get("id") or "")
        if not node_id or node_id == exclude:
            continue
        attrs = {key: value for key, value in node.items() if key != "id"}
        price, conflict, regulatory = _node_channels(attrs, profile, factor, 0.0)
        price_sum += price
        conflict_sum += conflict
        regulatory_sum += regulatory
        days = _node_buffer_days(node_id, attrs, edges, profile)
        if days:
            buffers.append(days / 365.0)
    buffer = statistics.median(buffers) if buffers else None
    return price_sum, conflict_sum, regulatory_sum, buffer


def static_fingerprint(card) -> Fingerprint:
    """**不跑仿真**的机制坐标：五维全部由卡片输入决定。

    这是同构能成为"推演输入"而不是"推演产物"的前提。空值不补中性数：
    三通道全为零时三维都是 0，``_dim_diff`` 会据此判定"这一维不参与"，
    而不是把"没有任何通道"当成"和所有案例都一样"。
    """
    from . import cards as card_store

    price_sum, conflict_sum, regulatory_sum, buffer = static_components(
        card_store.compile_graph(card), card.profile, exclude=card.epicenter
    )
    total = price_sum + conflict_sum + regulatory_sum
    if total > 0:
        values = {
            "price_share": round(price_sum / total, 4),
            "conflict_share": round(conflict_sum / total, 4),
            "regulatory_share": round(regulatory_sum / total, 4),
        }
    else:
        values = {"price_share": 0.0, "conflict_share": 0.0, "regulatory_share": 0.0}
    values["buffer"] = round(buffer, 4) if buffer is not None else 0.5
    values["substitute_rate"] = round(_substitute_rate(card), 4)
    return Fingerprint(
        key=card.key,
        label=card.label,
        shock_type=card.impact_kind,
        values=values,
        phenomenon=card.phenomenon,
        instrument=card.instrument,
        instruments=(
            tuple(card.instruments)
            if card.instruments
            else ((card.instrument,) if card.instrument else ())
        ),
        draft=card.status == "draft",
    )


#: 用于评估的「现象类别」标签 —— **卡片 ``phenomenon`` 字段是权威来源**，
#: 这张表只对没有该字段的旧卡兜底（2026-12-04）。两者的分工见
#: ``cards.PHENOMENON_TYPES`` 与 ``phenomenon_of``。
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


def phenomenon_of(fp: Fingerprint) -> str:
    """取现象类别：**卡片字段优先**，旧卡回落到 ``PHENOMENON`` 表。

    优先级不能反过来：卡片是可审、可 diff、可签名的权威数据；
    这张字典只是迁移期兜底，改一张卡不该还要改代码。
    """
    return fp.phenomenon or PHENOMENON.get(fp.key, "")


def is_historical(fp: Fingerprint) -> bool:
    """是否"史料案例"（进得了参照库）。

    两个条件都要：**有现象类别**（情景卡没有）且**不是草稿**。
    只查 phenomenon 会把 2026-12-04 补的那批 draft 骨架当成历史案例——
    它们结构完整、坐标齐全，唯独数值没核过，正是最不该被当成基准的一类。
    """
    return bool(phenomenon_of(fp)) and not fp.draft


def phenomenon_for(key: str) -> str:
    """按 key 取现象类别。给**手上没有 Fingerprint** 的调用方用（卡片优先，旧表兜底）。"""
    from . import cards as card_store

    for card in card_store.load_cards(include_draft=True)[0]:
        if card.key == key:
            return card.phenomenon or PHENOMENON.get(key, "")
    return PHENOMENON.get(key, "")


def _distance_diff(name: str, left: float, right: float, span: float) -> tuple[float, bool]:
    """距离用的一维差。与 ``compare`` 的判定分开写，但语义必须一致。

    ``substitute_rate`` 的权重可调（``SUBSTITUTE_WEIGHT``）：这一维在历史库里
    几乎人人非零，连续强度容易把「都有承接」的两张卡拉开；但完全二元化又会
    把「有 vs 无」罚成满格，实测把 2022 芯片管制挤出前五。权重就是这两种
    极端之间的折中，取值由留一命中率决定，不靠手感。
    """
    diff, counted = _dim_diff(left, right, span)
    if name == "substitute_rate":
        return diff * SUBSTITUTE_WEIGHT, counted
    return diff, counted


@dataclass(frozen=True)
class Fingerprint:
    key: str
    label: str
    shock_type: str
    values: dict[str, float]
    #: 现象类别（来自卡片 ``phenomenon`` 字段，2026-12-04 起是一等数据）。
    #: 空串表示"没有分组"——情景卡就是这种，它们不是史料，不该进参照库。
    phenomenon: str = ""
    #: 政策工具（来自卡片 ``instrument``，2026-12-05）。空串 = 未标注，
    #: 检索沿用 ``shock_type`` 旧逻辑；非空则**按工具分池**，优先于通道类型。
    instrument: str = ""
    #: 主工具之外「也属于」的工具（2026-12-06）。小麦禁令同时是价格冲击与出口管制：
    #: 它自己的检索走主工具，别人检索时可以把本元组算进同族。
    instruments: tuple[str, ...] = ()
    #: 这张卡是不是草稿（2026-12-04 加入）。
    #:
    #: 为什么需要它：``phenomenon`` 一进卡片，draft 卡也会带上现象类别，
    #: 于是 ``is_historical`` 会把**没签核的草稿**当成历史同构候选。
    #: 那等于用未核过的数值去支撑"最像哪一个"——比没有候选更糟。
    #: 判定的唯一依据是 ``Card.status``，不是一个可以从坐标反推的属性。
    draft: bool = False

    def distance(self, other: "Fingerprint", ranges: dict[str, float] | None = None) -> float:
        """按各维极差归一化后的平均绝对差（Gower 距离）。类型不同返回 1.0。

        必须按极差归一化：否则 buffer（0.07—0.42 年）会压过 price_share（0—0.19），
        距离看起来"很近"，实际却由单一维度主导。

        分母只数**参与比较**的维度：参照库里整列为零的那一维不参与，
        否则「双方都没有这个机制」会白送一个同构项、把距离凭空压低。
        """
        if self.shock_type != other.shock_type:
            return 1.0
        return self.coordinate_distance(other, ranges)

    def coordinate_distance(
        self, other: "Fingerprint", ranges: dict[str, float] | None = None
    ) -> float:
        """五维 Gower 距离，**不看冲击类型**。只供 ``cross_type_candidates`` 使用。

        为什么另开一个方法，而不是给 ``distance`` 加一个开关：类型门槛是推演与
        参照组闸门的地基（类型不同不互比）；把它做成可选参数，迟早有人在生产
        路径上顺手传 False。研究用途必须走一个名字里就写着「跨类型」的入口。
        """
        spans = ranges or {name: 1.0 for name in FEATURES}
        parts = []
        for name in FEATURES:
            diff, counted = _distance_diff(
                name, self.values[name], other.values[name], spans.get(name) or 0.0
            )
            if counted:
                parts.append(diff)
        return sum(parts) / len(parts) if parts else 0.0


def fingerprint(card, seed: int = 7) -> Fingerprint:
    """**仿真**坐标：跑一遍该卡片的基准情景，把损失拆成机制占比。

    与 ``static_fingerprint`` 的差别只有一处：分母是"级联后的总折损"还是
    "三通道静态损失和"。保留这条路径是为了**对照**——两者的差异正好等于
    "级联把机制坐标污染了多少"。产品路径默认走静态（见 ``fingerprints(mode=)``）：

      - 静态坐标不随种子变化，留一法测的才是向量质量；
      - 静态坐标不依赖推演，所以能在推演**之前**用。
    """
    case = case_mod.card_to_case(card)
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
    return Fingerprint(
        key=card.key,
        label=card.label,
        shock_type=card.impact_kind,
        values={
            "price_share": round(price_share, 4),
            "conflict_share": round(conflict_share, 4),
            "regulatory_share": round(regulatory_share, 4),
            "buffer": round(statistics.median(buffers), 4) if buffers else 0.5,
            "substitute_rate": round(_substitute_rate(card), 4),
        },
        phenomenon=card.phenomenon,
        instrument=card.instrument,
        instruments=(
            tuple(card.instruments)
            if card.instruments
            else ((card.instrument,) if card.instrument else ())
        ),
        draft=card.status == "draft",
    )


def fingerprints(
    include_scenario: bool = True, seed: int = 7, mode: str = "static"
) -> list[Fingerprint]:
    """参照库的全部机制坐标。

    ``mode``：
      - ``"static"``（**默认**）：不跑仿真，坐标只反映卡片声明的机制；
      - ``"simulated"``：跑基准情景，坐标含级联的实际结果（与 2026-12-04 之前一致）。

    默认改成 static 是这次改造的核心：同构要能当"推演输入"，就必须不依赖推演。
    """
    from . import cards as card_store

    cards, _ = card_store.load_cards(include_draft=include_scenario)
    if mode == "simulated":
        return [fingerprint(card, seed=seed) for card in cards]
    return [static_fingerprint(card) for card in cards]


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
    #: 2026-11-21 改名：原来只写「对峙成本」，AI 支路把它扩写成「地缘对峙成本」——
    #: 那是模型里不存在的机制。这一维的语义只有一种：**劳资对峙**
    #: （涨价未被工资指数化吸收 → 罢工/停产 → 产出损失），与地缘对抗、制裁、军事无关。
    #: 标签必须自带限定词，否则下游（报告、界面、LLM）每一处都会各自补全成别的意思。
    "conflict_share": (
        "劳资对峙成本",
        lambda v: "有劳资对峙" if v >= 0.01 else "无劳资对峙",
    ),
    "regulatory_share": (
        "监管成本",
        lambda v: "监管主导" if v >= 0.5 else ("监管次要" if v >= 0.1 else "监管可忽略"),
    ),
}


#: 每一维的判定门槛，**直接印在差异项后面**。
#:
#: 为什么必须印：界面上「厚缓冲」三个字没有阈值，读者只能猜 0.3 还是 0.5 算厚；
#: 而这一栏恰恰是"迁移结论前必须先看"的东西。术语表里的解释挂在列头，
#: 单元格里再写一遍门槛听着冗余，但**读表格的人不会去悬停**。
CONDITION_HINT = {
    "price_share": "≥0.5 主导 / ≥0.1 次要 / 否则可忽略",
    "conflict_share": "≥0.01 才算有（全库仅 1973/1979 英国）",
    "regulatory_share": "≥0.5 主导 / ≥0.1 次要 / 否则可忽略",
    "buffer": "≥0.3 厚 / ≥0.15 中 / <0.15 薄（年）",
    "substitute_rate": ">0 即算有承接",
}


def conditions(fp: Fingerprint) -> dict[str, str]:
    """把机制向量翻译成可读标签（只用于描述，不用于判同异）。"""
    return {name: rule[1](fp.values[name]) for name, rule in CONDITION_RULES.items()}


#: 编号用字符。超过 10 条就退回 (11)/(12)——出现那么多次差异，本身就该提醒。
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"


def format_items(items: Sequence[str]) -> str:
    """把多条同构/差异项编号连起来。

    为什么编号：两条差异用中文分号挤在一格里，读起来像电报
    （「劳资对峙成本：…；缓冲厚度：…」），读者分不清哪截属于哪一维。
    编号之后至少能一眼数清「差几条」。界面与报告共用这一份，免得两处漂移。
    """
    if not items:
        return "无"
    if len(items) == 1:
        return items[0]
    return "；".join(
        f"{_CIRCLED[index] if index < len(_CIRCLED) else f'({index + 1})'} {text}"
        for index, text in enumerate(items)
    )


def describe_diff(
    name: str,
    left_value: float,
    right_value: float,
    left_label: str = "本案例",
    right_label: str = "对方",
) -> str:
    """把一个维度的差异写成**能直接读的句子**：谁是什么档、差值多少、门槛在哪。

    2026-11-21 改写的理由（用户实测反馈"看不懂"）：原文是
    ``补偿供给：本案例有承接（0.25）/ 对方无承接（0.00）``——
    ① 「本案例/对方」没有名字，读者得回头翻候选表才知道谁是谁；
    ② 没有阈值，读者不知道 0.25 算多还是少；
    ③ 两个维度用分号挤在一格里，读起来像电报。

    现在统一成：``补偿供给：俄禁令「有承接」（0.25） vs 芯片荒「无承接」（0.00）（门槛 >0 即算有承接）``。
    """
    unit = "年" if name == "buffer" else ""

    def _short(label: str) -> str:
        """卡片名常带一长串括注（``2008 油价冲顶（布伦特 72.7 → 112.7 美元…）``）。

        原样塞进差异项会把一个单元格撑成两行，反而更难读——只取括号前的主名，
        最多 16 字。完整名字在同一行的「候选」列里已经有了。
        """
        head = label.split("（")[0].strip()
        return head if len(head) <= 16 else head[:16] + "…"

    left_tag = CONDITION_RULES[name][1](left_value)
    right_tag = CONDITION_RULES[name][1](right_value)
    if left_tag == right_tag:
        body = (
            f"双方都属「{left_tag}」，但强度 {left_value:.2f}{unit} vs {right_value:.2f}{unit}"
        )
    else:
        body = (
            f"{_short(left_label)}「{left_tag}」（{left_value:.2f}{unit}） vs "
            f"{_short(right_label)}「{right_tag}」（{right_value:.2f}{unit}）"
        )
    hint = CONDITION_HINT.get(name, "")
    topic = CONDITION_RULES[name][0]
    return f"{topic}：{body}（门槛 {hint}）" if hint else f"{topic}：{body}"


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

#: ``substitute_rate`` 在距离里的权重。1.0 = 原口径，0.0 = 完全不看这一维。
#: 取值由留一命中率（``leave_one_out``）决定，不由手感。2026-12-06 实测
#: （instrument 分池口径）：1.0→0.776（可证伪命中 21）；0.5 同样 0.776；
#: 0.25→0.755；0.0→0.735。1.0 不劣于任何一档，且保留连续强度，故固定 1.0。
SUBSTITUTE_WEIGHT = 1.0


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
    left_label: str | None = None,
    right_label: str | None = None,
) -> tuple[list[str], list[str]]:
    """返回 (同构项, 差异项)，判定与距离用同一套归一化，保证两者不矛盾。

    参照库里整列为零的维度：双方都为零时**既不算同构也不算差异**，直接跳过
    （"都没有这个机制"不是证据）；只有一方非零时才算差异。

    ``left_label`` / ``right_label`` 传卡片名时，差异项里直接写名字而不是
    「本案例/对方」——这是"看不懂"的第一大来源（2026-11-21）。
    """
    spans = ranges or feature_ranges([target, neighbour])
    left = conditions(target)
    same: list[str] = []
    diff: list[str] = []
    for name in FEATURES:
        span = spans.get(name) or 0.0
        ratio, counted = _dim_diff(target.values[name], neighbour.values[name], span)
        if not counted:
            continue
        if ratio <= SAME_TOLERANCE:
            same.append(f"{left[name]}")
            continue
        diff.append(
            describe_diff(
                name,
                target.values[name],
                neighbour.values[name],
                left_label or "本案例",
                right_label or "对方",
            )
        )
    return same, diff


@dataclass(frozen=True)
class CrossTypeCandidate:
    """跨类型对照的一行。``type_mismatch=True`` 时**只能用于研究**。"""

    distance: float
    fingerprint: Fingerprint
    type_mismatch: bool


def cross_type_candidates(
    key: str, k: int = 3, seed: int = 7, mode: str = "static"
) -> list[CrossTypeCandidate]:
    """给定案例，返回**不分冲击类型**的坐标最近邻（研究用，不进推演）。

    用途只有一个：回答「这张卡与某个历史案例，是不是只是类型标签不同」。
    真实案例（2026-12-05）：2026 稀土情景卡与 2010 稀土限制、BIS 情景卡与
    2022 芯片管制，五维坐标几乎全同，却因 ``physical`` / ``access`` 的类型
    门槛互不可见；本函数让它们重新可见，并强制标出 ``type_mismatch``。

    纪律（不是注释，是调用方必须遵守的）：
      · 返回值带 ``type_mismatch``，报告必须把「类型不同」印出来；
      · 本函数**不被** ``verdict``、``prior``、``analogue_for`` 调用；
      · 距离差 < ``TIE_DISTANCE`` 时仍是并列，不能声称谁更近。
    """
    pool = fingerprints(include_scenario=True, seed=seed, mode=mode)
    target = next((fp for fp in pool if fp.key == key), None)
    if target is None:
        return []
    historical = [fp for fp in pool if is_historical(fp)]
    ranges = feature_ranges(historical)
    scored = [
        CrossTypeCandidate(
            distance=target.coordinate_distance(other, ranges),
            fingerprint=other,
            type_mismatch=other.shock_type != target.shock_type,
        )
        for other in historical
        if other.key != target.key
    ]
    scored.sort(key=lambda item: item.distance)
    return scored[:k]


#: 检索按「工具家族」分池：关税与配额都是边境贸易限制，且历史样本各自只有 2 例。
#: 细分标签保留在卡片上，但家族合并后才有 5 例可用。出口管制**不**并入：
#: 它是出口侧许可，和进口侧关税/配额不是同一种手段。
#: 补充同义/细分地缘工具归并：官方词表中的 ``sanction`` 及常见情景卡别名
#: （``sanctions`` / ``military_strike`` / ``naval_blockade``）分别归入已有历史样本的
#: ``financial_sanction`` / ``blockade`` 族，防止新情景卡落入 0 例孤立池。
INSTRUMENT_FAMILIES = {
    "tariff": "trade_restriction",
    "quota": "trade_restriction",
    "sanction": "financial_sanction",
    "sanctions": "financial_sanction",
    "military_strike": "blockade",
    "naval_blockade": "blockade",
}


def instrument_family(name: str) -> str:
    return INSTRUMENT_FAMILIES.get(name, name)


def _candidate_pool(
    target: Fingerprint, historical: Sequence[Fingerprint]
) -> tuple[list[Fingerprint], bool]:
    """同构候选池与距离口径。

    ``instrument`` 一旦声明，**优先按工具家族分池**：稀土出口许可与芯片出口管制
    在通道上可以一个是 ``physical``、一个是 ``access``，但工具相同；按通道
    分池会把它们互相排除，反而把航道中断/洪灾放进来。工具相同意味着机制
    可比，此时距离走 ``coordinate_distance``（不看通道标签），但报告必须
    把「通道不同」印出来——仪器相同不等于通道相同。

    多工具卡（``instruments``）在主工具之外也可以被同族检索召回；但它自己的
    检索仍优先走主工具，避免一张卡同时被拉进两个互不相同的池子。仅当主工具族
    历史样本为 0 例时，再按卡片声明的其余 ``instruments`` 家族兜底检索，避免
    地缘复合工具卡退化为 0 例孤立池。
    """
    target_family = instrument_family(target.instrument)
    if target_family:
        def _match_families(fams: set[str]) -> list[Fingerprint]:
            return [
                fp
                for fp in historical
                if fams
                & {
                    instrument_family(name)
                    for name in (
                        fp.instruments
                        or ((fp.instrument,) if fp.instrument else ())
                    )
                }
            ]

        candidates = _match_families({target_family})
        if not candidates and target.instruments:
            alt_families = {instrument_family(n) for n in target.instruments if n}
            candidates = _match_families(alt_families)
        return candidates, True
    return ([fp for fp in historical if fp.shock_type == target.shock_type], False)


@lru_cache(maxsize=512)
def _anchor_overlap(key: str, model_key: str) -> float | None:
    """``outcome_overlap`` 的实际计算；缓存按 (案例, 模型)。

    498 次单案例回测在聊天里不可能每次重跑；缓存让第一次问「锚点稳不稳」
    付出代价，之后立即返回。卡片在同一进程内不热改，缓存不会吃到旧数据；
    若将来支持运行中改卡，必须在这里显式清缓存。
    """
    from . import cards as card_store

    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == key), None)
    if card is None or card.ground_truth is None or not card.ground_truth.ranked:
        return None
    try:
        score = backtest_eval.evaluate_case(case_mod.card_to_case(card), model_key, seeds=(0,))
    except Exception:  # 单卡算不出来不能拖垮检索
        return None
    return round(float(score.overlap), 3)


def outcome_overlap(key: str, model_key: str = "expectation") -> float | None:
    """候选案例的模型输出与**它自己的史实排序**的 overlap@3。

    为什么放在同构层：一个「机制很像」的历史案例，如果模型在它自己身上都
    复现不了史实排序，那它不能当支持证据。这不是跨案例方向匹配（实体不同，
    没法直接比），而是「这个锚点本身可不可信」。

    单种子跑期望模型：``expectation`` 按构造与种子无关，一次就够；
    换随机模型时这个数会带种子噪声，调用方要知道。
    """
    return _anchor_overlap(key, model_key)


#: 同工具历史候选少于这个数，锚点只能当弱证据（沿用 prior 的最小案例数）。
MIN_POOL = 5


def pool_size(key: str, seed: int = 7, mode: str = "static") -> int:
    """该卡所属工具族的历史案例数（含本卡，若是历史卡）。

    为什么含本卡：界面上的“池 N 例”想说的是**这个族有多少历史证据**，
    不是“留一后还剩几个候选”。历史卡自己不会拿自己去检索，但它的族厚度
    仍是同一件事；情景卡不在历史库里，因此照常只数候选。
    """
    pool = fingerprints(include_scenario=True, seed=seed, mode=mode)
    target = next((fp for fp in pool if fp.key == key), None)
    if target is None:
        return 0
    historical = [fp for fp in pool if is_historical(fp)]
    candidates, _ = _candidate_pool(target, historical)
    count = sum(1 for fp in candidates if fp.key != target.key)
    if is_historical(target):
        count += 1
    return count


def anchor_label(value: float | None) -> str:
    """把锚点复现度按**回测同一套阈值**分档，不另造一套手感阈值。"""
    if value is None:
        return "无史实基准"
    if value >= PASS_THRESHOLD:
        return "方向命中"
    if value >= PARTIAL_THRESHOLD:
        return "部分命中"
    return "未命中"


def outcome_profile(
    key: str,
    models: Sequence[str] | None = None,
) -> dict[str, float | None]:
    """同一历史锚点在多个传导模型下的 overlap@3。

    为什么需要：锚点分数随模型变（红海油轮战 expectation 1.00、economic 0.67）。
    只报当前模型，读者无法判断这是「锚点稳」还是「这个模型恰好复现了」。
    ``anchor_hits`` 把「几个模型达到方向命中」压成一个数。

    复现度走 ``outcome_overlap`` 的缓存；第一次问要跑满各模型，之后立即返回。
    """
    from . import cards as card_store
    from . import transmission as tx

    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == key), None)
    if card is None or card.ground_truth is None or not card.ground_truth.ranked:
        return {}
    keys = tuple(models) if models else tuple(tx.REGISTRY)
    profile: dict[str, float | None] = {}
    for model_key in keys:
        profile[model_key] = outcome_overlap(key, model_key)
    return profile


def anchor_hits(profile: Mapping[str, float | None]) -> tuple[int, int]:
    """几个模型达到「方向命中」，以及有几个模型有分。"""
    values = [value for value in profile.values() if value is not None]
    return sum(1 for value in values if value >= PASS_THRESHOLD), len(values)


#: 锚点至少要有几个模型方向命中，才算「较稳」。这是**明写的规则**，不是拟合值。
ANCHOR_MIN_HITS = 3
#: 5 个模型全部方向命中才算「强」。2026-12-06 分布：49 个历史锚点里 33 个 5/5、
#: 6 个 4/5、4 个 3/5、6 个低于 3/5——5/5 是多数，所以「强」不是稀缺标签，
#: 但它能把「全票」与「有一票反对」分开。
ANCHOR_STRONG_HITS = 5


def anchor_verdict(hits: int, total: int) -> str:
    """把「几个模型方向命中」压成可用性分档。

    0 个 → 不可用；少于 ``ANCHOR_MIN_HITS`` → 不稳；达到 ``ANCHOR_STRONG_HITS``
    → 强；中间 → 较稳。它回答的是「这个锚点是不是只在某个模型下才成立」，
    不是「锚点像不像」。
    """
    if total <= 0 or hits <= 0:
        return "不可用"
    if hits >= ANCHOR_STRONG_HITS:
        return "强"
    if hits < ANCHOR_MIN_HITS:
        return "不稳"
    return "较稳"


def actor_role(key: str, actor_id: str = "USA") -> str:
    """某国在历史锚点里是什么角色：受害者 / 震中（规则制定/冲击源）/ 第三方。

    为什么需要（2026-12-15）：分析美国暴露时，不能只按距离和模型命中挑锚点。
    2022 芯片卡对“美国管制打中国”是 5/5，但美国是规则制定方；用它论证
    “美国受害”是角色错配。2010 稀土才是美国受害、4/5 的锚点。
    """
    from . import cards as card_store

    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == key), None)
    if card is None:
        return "unknown"
    if card.epicenter == actor_id:
        return "epicenter"
    truth = card.ground_truth
    if truth is not None:
        if actor_id in truth.ranked:
            return "victim"
        if actor_id in truth.beneficiaries:
            return "beneficiary"
        return "third_party"
    # 情景卡没有 ground_truth：退回 actor.role 标签（只用于选锚点，不是史实排名）
    actor = next((item for item in card.actors if item.id == actor_id), None)
    role = str(getattr(actor, "role", "") or "")
    if "受害" in role:
        return "victim"
    if "受益" in role:
        return "beneficiary"
    if "施压" in role or "震中" in role:
        return "epicenter"
    return "third_party"


def analogue_band(
    key: str, seed: int = 7, mode: str = "static"
) -> list[tuple[float, Fingerprint]]:
    """同类型候选里，与最近者相差 ≤ ``TIE_DISTANCE`` 的**整条并列带**。

    为什么另开函数，而不是把 ``k`` 调大：``analogue_for(k=3)`` 会把并列带从
    中间截断。2026 稀土卡的真孪生（2010 稀土）排第 5，但与第 1 名只差
    0.0437 < 0.05——按本模块的规则，前几名**不可分割**，不能声称"前三更像"。
    k 调大只会在另一条带里再截断一次；返回整条带才是并列的正确表达。

    纪律：带内成员**不得互相排序**；调用方要把「并列 N 例」写出来。
    """
    pool = fingerprints(include_scenario=True, seed=seed, mode=mode)
    target = next((fp for fp in pool if fp.key == key), None)
    if target is None:
        return []
    historical = [fp for fp in pool if is_historical(fp)]
    candidates, ignore_type = _candidate_pool(target, historical)
    ranges = feature_ranges(historical)
    scored = sorted(
        (
            (
                (target.coordinate_distance if ignore_type else target.distance)(other, ranges),
                other,
            )
            for other in candidates
            if other.key != target.key
        ),
        key=lambda item: item[0],
    )
    if not scored:
        return []
    best = scored[0][0]
    return [(distance, fp) for distance, fp in scored if distance <= best + TIE_DISTANCE]


def analogue_for(key: str, seed: int = 7, k: int = 3, mode: str = "static") -> list[tuple[float, Fingerprint]]:
    """给定案例（可以是情景卡），返回同类历史同构候选。

    分池顺序：卡片声明了 ``instrument`` → 按工具分池（通道可不同，报告要标）；
    未声明 → 沿用 ``shock_type`` 旧逻辑。两条路的距离口径由 ``_candidate_pool``
    决定，不在这里重写。
    """
    pool = fingerprints(include_scenario=True, seed=seed, mode=mode)
    target = next((fp for fp in pool if fp.key == key), None)
    if target is None:
        return []
    historical = [fp for fp in pool if is_historical(fp)]
    candidates, ignore_type = _candidate_pool(target, historical)
    return neighbours(
        target, candidates, k=k, ranges=feature_ranges(historical), ignore_type=ignore_type
    )


def neighbours(
    target: Fingerprint,
    pool: Sequence[Fingerprint],
    k: int = 3,
    ranges: dict[str, float] | None = None,
    *,
    ignore_type: bool = False,
) -> list[tuple[float, Fingerprint]]:
    """极差必须取自**全库**：候选集只有两个案例时，任何与目标不同的值都会被算成 1.0。

    ``ignore_type=True`` 只给「工具相同」的候选池用：此时通道标签不同不构成
    排除理由，距离走 ``coordinate_distance``。生产路径不会单独打开它。
    """
    spans = ranges or feature_ranges(pool)
    metric = target.coordinate_distance if ignore_type else target.distance
    scored = [(metric(other, spans), other) for other in pool if other.key != target.key]
    scored.sort(key=lambda item: item[0])
    return scored[:k]


#: 两个候选的距离差不到它，就**不能声称谁更近**（与 ``MIN_SPAN`` 同源）。
#:
#: 2026-12-04 实测：物理断供组四例两两距离差常在 0.001–0.01，而"判为同构"的
#: 阈值是 ``SAME_TOLERANCE=0.25``。也就是说组内**全部候选都被判成完全同构**，
#: 此时"最近邻"只是排序函数的副产物，和 ``verdict`` 里"极差 0.9pp 却印名次命"
#: 是同一类错误。这个常量让留一法把"并列"报出来，而不是假装排出了先后。
TIE_DISTANCE = MIN_SPAN


def leave_one_out(
    seed: int = 7,
    mode: str = "static",
    by_instrument: bool = True,
    pool: Sequence[Fingerprint] | None = None,
) -> list[dict[str, object]]:
    """留一验证：把每个案例从库中拿掉，看机制坐标能否找回同类。

    判定标准不是"相似度高低"，而是**找回的最近邻是否属于同一现象类别**。
    这样才能被证伪——标签是人事先定的，不是模型给的。

    **候选池与生产检索一致**（2026-12-06）：``by_instrument=True`` 时，
    卡片声明了 ``instrument`` 就先按工具分池，否则按 ``shock_type``；
    传 ``False`` 可复算旧口径，供审计报告对照。审计与 ``analogue_for``
    必须用同一把尺子，否则命中率只是在给旧路径背书。

    2026-12-04 补三列，因为原来的 100% 命中**在结构上几乎不可能失败**：

      ``间距``    第一名与第二名的距离差。< ``TIE_DISTANCE`` 时不能声称"最像"。
      ``并列数``  距离在最优值 ``TIE_DISTANCE`` 以内的候选个数。>1 即"分不开"。
      ``可证伪``  候选池里**是否存在异类**。若全部同类，则最近邻必中，
                  这一行不构成对向量的检验（它会照常计入 ``命中``，
                  但会被 ``verifiability`` 单列出来，不允许它伪装成证据）。

    为什么单列而不直接剔除：剔除会重演"把唯一可能失分的案例改判成无候选"
    ——那正是这个指标从 88% 涨到 100% 的原因。**报告出来，比藏起来有用。**
    """
    pool = (
        list(pool)
        if pool is not None
        else [fp for fp in fingerprints(include_scenario=False, seed=seed, mode=mode) if is_historical(fp)]
    )
    spans = feature_ranges(pool)  # 极差取自全库，不取候选子集（否则小样本会把差异拉满）
    rows: list[dict[str, object]] = []
    for target in pool:
        others = [fp for fp in pool if fp.key != target.key]
        if by_instrument:
            candidates, ignore_type = _candidate_pool(target, others)
        else:
            candidates = [fp for fp in others if fp.shock_type == target.shock_type]
            ignore_type = False
        same_class = [fp for fp in others if phenomenon_of(fp) == phenomenon_of(target)]
        rivals = [fp for fp in candidates if phenomenon_of(fp) != phenomenon_of(target)]
        if not candidates or not same_class:
            # 没有候选有两种来源，必须分开报，否则会把「库没覆盖」记成「向量找不回」：
            #   · 同工具/同冲击类型的都没有 → 唯一；
            #   · 候选还有别例，但本现象类别只有它自己 → 同类仅此一例。
            #     此时「命中」在定义上不可能成立，计入分母只会让向量质量背覆盖率欠账。
            if not candidates:
                reason = "同工具唯一" if target.instrument else "类型唯一"
            else:
                reason = "同类仅此一例"
            rows.append(
                {
                    "key": target.key,
                    "案例": target.label,
                    "现象类别": phenomenon_of(target) or "—",
                    "最近同构": f"—（{reason}，无候选）",
                    "同构类别": "—",
                    "距离": None,
                    "间距": None,
                    "并列数": None,
                    "可证伪": False,
                    "命中": None,
                }
            )
            continue
        ranked = neighbours(
            target, candidates, k=len(candidates), ranges=spans, ignore_type=ignore_type
        )
        dist, neighbour = ranked[0]
        gap = ranked[1][0] - dist if len(ranked) > 1 else None
        tied = sum(1 for value, _ in ranked if value - dist <= TIE_DISTANCE)
        rows.append(
            {
                "key": target.key,
                "案例": target.label,
                "现象类别": phenomenon_of(target) or "—",
                "最近同构": neighbour.label,
                "同构类别": phenomenon_of(neighbour) or "—",
                "距离": round(dist, 3),
                "间距": round(gap, 3) if gap is not None else None,
                "并列数": tied,
                # 有异类候选 ⇒ 这一行**本来可能输**，命中才算证据
                "可证伪": bool(rivals),
                "命中": phenomenon_of(target) == phenomenon_of(neighbour),
            }
        )
    return rows


def verifiability(rows: Iterable[dict[str, object]]) -> dict[str, object]:
    """这份留一法结果**有多少是真正的检验**。

    2026-12-04 之前报告里只有 accuracy，于是 17/17=100% 看起来像"五维很准"。
    实际情况是：每个冲击类型里只有一个多成员类别，唯一的异类总是排最远，
    所以那一列几乎不可能出现 ❌。这里把三件事分开报：

      ``scored``          有候选、计入了 accuracy 的行数
      ``falsifiable``     其中"存在异类候选"的行数——只有这些能失败
      ``unfalsifiable``   其余：最近邻在结构上必中，不构成证据
      ``tied``            并列数 > 1 的行数：连"最像哪一个"都分不开
    """
    scored = [row for row in rows if row["命中"] is not None]
    falsifiable = [row for row in scored if row["可证伪"]]
    tied = [row for row in scored if int(row["并列数"] or 0) > 1]
    return {
        "scored": len(scored),
        "hits": sum(1 for row in scored if row["命中"]),
        "falsifiable": len(falsifiable),
        "falsifiable_hits": sum(1 for row in falsifiable if row["命中"]),
        "unfalsifiable": len(scored) - len(falsifiable),
        "tied": len(tied),
    }


def accuracy(rows: Iterable[dict[str, object]]) -> float:
    """只统计有候选的案例；"库里没有同类"不算错。"""
    scored = [row for row in rows if row["命中"] is not None]
    if not scored:
        return 0.0
    return sum(1 for row in scored if row["命中"]) / len(scored)


def format_table(rows: Sequence[dict[str, object]]) -> str:
    lines = [
        "| 案例 | 现象类别 | 最近同构 | 同构类别 | 距离 | 间距 | 并列数 | 可证伪 | 命中 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        if row["命中"] is None:
            mark = "—"
        else:
            mark = "✅" if row["命中"] else "❌"
        dist = "—" if row["距离"] is None else f"{row['距离']}"
        gap = "—" if row.get("间距") is None else f"{row['间距']}"
        tied = "—" if row.get("并列数") is None else f"{row['并列数']}"
        falsifiable = "—" if row["命中"] is None else ("是" if row["可证伪"] else "**否**")
        lines.append(
            f"| {row['案例']} | {row['现象类别']} | {row['最近同构']} | "
            f"{row['同构类别']} | {dist} | {gap} | {tied} | {falsifiable} | {mark} |"
        )
    return "\n".join(lines)


def format_verifiability(stats: dict[str, object]) -> str:
    """把 ``verifiability`` 排成报告能贴的段落。**accuracy 必须和它一起读。**"""
    scored = int(stats["scored"] or 0)
    if not scored:
        return "无打分案例。"
    acc = stats["hits"] / scored
    lines = [
        f"命中 {stats['hits']}/{scored} = {acc:.0%}"
        f"（其中**可证伪**的 {stats['falsifiable']} 例，命中 {stats['falsifiable_hits']}）",
    ]
    if stats["unfalsifiable"]:
        lines.append(
            f"另有 {stats['unfalsifiable']} 例**结构上不可能失败**：同类型候选全是同类，"
            "最近邻必中。它们计入 accuracy，但不构成对向量的检验。"
        )
    if stats["tied"]:
        lines.append(
            f"{stats['tied']} 例的第一名与第二名距离差 < {TIE_DISTANCE:g}："
            "这些行只能报「同构集合」，不能报「最像哪一个」。"
        )
    if stats["falsifiable"] == 0:
        lines.append(
            "⇒ **本次留一法没有可失败的样本**：这个命中率不能用来支持「五维模型很准」。"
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
