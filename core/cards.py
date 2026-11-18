"""事件卡片：史料与推演之间的「编译层」。

三层分工（不要混用）：
    原始文档（不可变，KB 里的 chunk）  →  事件卡片（可编辑、字段级引用、可签核）  →  图谱（由卡片编译）

卡片是唯一可编辑层：
    - 文档只负责举证；
    - 卡片负责组装（谁参与、什么关系、哪些数字、依据是什么）；
    - 图谱只负责计算（引擎、拓扑指标、回测）。

引用约定：
    ``E12`` 指向本地史料库的分块（需先入库）；
    ``S1``  指向卡片自己的 ``sources`` 列表第 1 条书目。
    两者可混用：史料入库后升级为 E 引用，未入库时至少保留书目可查。

状态机与门禁：
    draft（草稿）——可保存，允许缺证据，但**不能**载入沙盘、不参与回测；
    verified（已签核）——严格校验（每条 actor/relation/indicator 必须有可溯源的引用）后才可写入；
    stale（过期待复核）——仍可查阅，但不进入基准集。

门禁设计的原则：拒绝的是"进入使用"，不是"保存草稿"。否则没人愿意起草。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Sequence

import yaml

from . import derive, profiles
from .geo_points import SITE_KINDS
from .kb import Hit, KnowledgeBase
from .profiles import Profile

CARDS_DIR = Path(__file__).resolve().parents[1] / "cards"

REQUIRED_FIELDS = ("key", "label", "profile", "epicenter", "actors", "relations")
VALID_STATUS = ("draft", "verified", "stale")
VALID_PROFILES = ("geo", "macro", "micro")

_S_REF = re.compile(r"^S(\d+)$")
_E_REF = re.compile(r"^E(\d+)$")
_KEY = re.compile(r"^[a-z0-9][a-z0-9_]*$")

#: 允许的缓冲口径；边可逐条覆盖档案默认策略
BUFFER_KINDS = (
    "physical",
    "import_cover",
    "cash_runway",
    "market_access",
    "approved_capacity",
    "approved_pipeline",
    # 进口国双约束（库存 vs 外储覆盖，取小）。**只作为边/卡的显式声明使用**，
    # 不进 `buffer_policy` 的默认映射：2026-11-13 试过把 `trade` 边整体切到它，
    # 结果 2018 关税战案例的节点 `stock_days` 全是 0 ⇒ 一律「仅金融」，
    # 美国被算成 17 天（外储 1200 亿 ÷ 月进口 2100 亿），于是该案例从「无区分」
    # 变成「有区分」——那是**用错口径换来的区分度**，不是模型变好。
    # 关税战打的是市场准入，不是外汇不够。口径要跟着「被什么打」走。
    "binding_import",
)

#: 「**必须**从节点属性算出来」的缓冲口径 —— 声明了却没有输入，就是这一维没生效。
#:
#: 不在此列的两种：
#:   ``physical``    —— 节点只给 ``buffer_days`` 是合法输入（"这家大概能撑 45 天"），
#:                      没有 ``stock_days`` 时的回落是设计，不是缺陷；
#:   ``import_cover`` / ``cash_runway`` —— 本库暂无卡片按这两种口径声明；
#:                      将来若用上，把 key 加进这个元组即可获得同样的告警。
_BUFFER_INPUT_REQUIRED = ("market_access", "approved_capacity", "approved_pipeline")

#: 冲击类型：只有 price 型案例报幅度，其余只判方向（路线 A）
#:
#: regulatory_cost 是 2026-11-13 新增的第四类。为什么必须单列：
#: 现实里最主流的收紧手段是「可以建，但要加条件」（自备发电、可再生配额、
#: 按需量付的固定电费、地方前置审批），它既不是商品涨价，也不是买不到货，
#: 更不是失去某个市场。塞进 price 没有 price_shock，塞进 access 又与出口市场无关，
#: 两种都是错标——错标比没有这一类更糟，因为它会污染同构检索的分组。
SHOCK_TYPES = ("price", "physical", "access", "regulatory_cost", "mixed")

#: `price_shock.multiple` 的价格口径。三者的区别不是措辞，是**量纲**：
#:
#: - ``peak``             峰价（冲击期内最高成交/挂牌价）
#: - ``annual_avg``       年均价（整年平均，与「全年账单」同量纲）
#: - ``import_unit_value`` 海关进口单价（含长期合同、油种结构、到岸时滞）
#:
#: 为什么必须声明：`settle_prices` 的输出是「进口账单占 GDP × (m^(1+ε) − 1)」，
#: 即一个**短期弹性的年度量**。乘「峰价」得到的是压力上限，乘「年均价」才接近已实现账单。
#: 1979 卡两种口径分别是 2.5 与 2.2，比值会整体差 20%，而它乘在所有国家的折损上。
#: 不写清楚，读者只会看到「模型比史料高 30%」，看不见其中一半是口径造成的。
PRICE_SHOCK_CALIBERS = ("peak", "annual_avg", "import_unit_value")

#: ``commodity_import_share`` 的**分子口径** —— 它决定「锚点越界」意味着什么。
#:
#: 这个字段一直当作「进口账单占 GDP」使用，却从未声明账单里装的是什么。
#: 2026-11-13 逐国核对 2022 卡时把它反推出来：按 1.3%–1.6% 乘 GDP，
#: 意大利得 273 亿欧元，而它 2021 年天然气进口约 220 亿、全能源净进口 430 亿
#: （意财长 Franco，路透社 2022-09-03）；德国得 615 亿，介于天然气 389 亿
#: 与煤油气合计 690 亿之间（AGEB 2021 年报）。五个数**不属于任何一个统一口径**，
#: 是不同来源的估计值拼起来的。
#:
#: 后果不是"数错了"，而是**越界时无法判读**：史料 3.0% > 上限 2.6%，到底是
#: share 填低了，还是史料的账单口径更宽？没有口径声明就永远答不出来——
#: 而这两种情况的处置完全相反（重填输入 vs 换史料锚点）。
SHARE_CALIBERS = {
    "oil_import_bill": "石油及成品油进口账单",
    "gas_import_bill": "天然气进口账单",
    "energy_import_bill": "全部能源进口账单（煤+油+气+电）",
    "energy_net_import": "净能源进口（扣出口）",
    #: 2026-11-17 新增：粮食（小麦等）进口账单。
    #: 之前这一族口径只覆盖能源，于是 2010 俄罗斯小麦禁令这类案例无处可放——
    #: 硬塞进 ``total_import_bill`` 会让分母变成全部进口（相差 20 倍），
    #: 塞进 ``unstated_estimate`` 则等于提前放弃越界时的判读能力。
    "grain_import_bill": "谷物（小麦等）进口账单",
    "total_import_bill": "货物与服务进口总额",
    "unstated_estimate": "未声明口径的估计值（越界时不可判读）",
}

#: ``fixed_cost_share`` 填的是**哪一种成本占收入的比例** —— 节点级，与声明值同级放置。
#:
#: 为什么需要这个字段：``settle_costs`` 的恒等式是
#: ``profit = (revenue − share) / (1 − share)``，无冲击时恒等于 1。这个形状要求
#: ``share`` 是**成本率**（收入里跟着消失的那部分是成本，剩下 ``1 − share`` 是利润）。
#: 2026-11-13 把两张数据中心卡逐家对 FY2025 财报反算才发现：卡上填的值
#: 逐家等于 **EBITDA margin 本身**（DLR 差 +0.4pp、CRWV 差 −0.3pp），
#: 即变量搞反了。错的方向不是"数大数小"，而是**把高毛利读成高成本刚性**：
#: EBITDA margin 60% 的公司收入掉 30%，真实利润 −50%，填 0.60 却算出 −75%，
#: 而填 0.40 才对。于是轻资产的 GPU 租赁商排到了重资产云厂商前面——**被污染的是排序**。
#:
#: 全库 12 张史料卡 + 6 张情景卡此前没有一张写过这一列的口径，所以无法从数据判断
#: 哪些是成本率、哪些是 margin。这个枚举的用处就是让存量能被机器点名，
#: 并且让**填了就必须合法**。
#:
#: ``ebitda_margin`` 是**合法值但校验报错**：它准确描述了「这个节点填的是什么」，
#: 能让审计脚本精确统计「还有多少个节点在放大损害」；但把它留在卡上等于书面承认
#: 一个已知错误，所以载入即 error。要过关只有两条路：改成 ``1 − margin``，
#: 或承认它是 ``judgment``（确实没有财报可算）。
COST_CALIBERS = {
    "cash_operating": "1 − 调整后 EBITDA margin（含营业成本/销售/管理/研发，不含折旧摊销）",
    "cogs_only": "1 − 毛利率（只扣营业成本，漏掉期间费用 ⇒ 重销售费用行业会低估刚性）",
    "full_cost_incl_depreciation": "1 − 净利率（含折旧摊销、利息与税 ⇒ 比现金口径高，会高估刚性）",
    "ebitda_margin": "★ 填的是 EBITDA margin 本身（变量搞反），应改为 1 − 它",
    "judgment": "口径对应不到企业会计科目（国家主体、财政刚性支出等），只表示「这类成本降不下来」",
}

#: 合法但会系统偏移的口径 → 偏移方向（给 warning 用）。
#: 两者都不是「填错」，而是读某个数时天然带上/漏掉的成本项：
#: - ``cogs_only`` 漏掉期间费用。2026-11-13 核 2019 集采三家：毛利率 66%–80%，
#:   而 1 − 毛利率 只有 0.20–0.34；若按 1 − EBITDA margin 算则在 0.62–0.80 之间。
#:   **同一个「成本率」在两种口径下差 40pp**，因为制药销售费用率就有三成。
#: - ``full_cost_incl_depreciation`` 把折旧摊销也算成刚性，对 REIT / 电网这类
#:   重资产主体会把 share 顶到 0.95 附近，然后 ``settle_costs`` 直接跳过该节点。
COST_CALIBER_BIAS = {
    "cogs_only": "口径偏窄：只扣营业成本，期间费用（销售/管理/研发）未计入，会低估成本刚性",
    "full_cost_incl_depreciation": "口径偏宽：含折旧摊销，会高估成本刚性；重资产主体可能顶到 0.95 被跳过",
}


@dataclass(frozen=True)
class Actor:
    id: str
    label: str
    role: str
    attrs: dict[str, Any]
    evidence: tuple[str, ...]
    confidence: str = "medium"

    def to_payload(self) -> dict[str, Any]:
        payload = {"id": self.id, "label": self.label, "role": self.role}
        payload.update({key: value for key, value in self.attrs.items() if key not in ("id", "label", "role")})
        payload["evidence"] = list(self.evidence)
        payload["confidence"] = self.confidence
        return payload


@dataclass(frozen=True)
class Relation:
    source: str
    target: str
    type: str
    weight: float
    evidence: tuple[str, ...]
    note: str = ""
    #: 该条边使用的缓冲口径（physical / import_cover / cash_runway / market_access）；
    #: 留空则沿用档案里按关系类型的默认策略
    buffer: str = ""
    #: 替代边上的价格租金传导系数（0-1）：除了抢份额，涨价本身也让承接方获益
    rent: float = 0.0
    #: ``substitute`` 边到底在说什么（2026-11-12 加入）：
    #:   relief  替代供给源——缺口被谁补上（对"有无承接"有贡献）
    #:   relay   受益传导——谁因涨价/份额转移获利（与承接能力无关）
    #:   reroute 受害转单——受损方自己找到出路（有贡献）
    #: 留空视为 relief，保证未标注的旧卡片行为不变。
    semantics: str = ""

    def to_payload(self) -> dict[str, Any]:
        payload = {
            "source": self.source,
            "target": self.target,
            "type": self.type,
            "weight": self.weight,
            "evidence": list(self.evidence),
            "note": self.note,
        }
        if self.buffer:
            payload["buffer"] = self.buffer
        if self.rent:
            payload["rent"] = self.rent
        if self.semantics:
            payload["semantics"] = self.semantics
        return payload


@dataclass(frozen=True)
class Indicator:
    entity: str
    name: str
    value: Any
    unit: str
    evidence: tuple[str, ...]
    confidence: str = "medium"

    def to_payload(self) -> dict[str, Any]:
        return {
            "entity": self.entity,
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "evidence": list(self.evidence),
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class GroundTruth:
    ranked: tuple[str, ...]
    beneficiaries: tuple[str, ...] = ()
    basis: str = ""
    evidence: tuple[str, ...] = ()
    #: 可选：史料给出的受损幅度（正数百分比），用于检验"幅度"而不只是"方向"
    magnitude: dict[str, float] = field(default_factory=dict)
    magnitude_basis: str = ""
    #: 幅度口径：gdp（占 GDP 的损失，对应模型的贸易条件+对峙）/
    #: output（产出或营收损失，对应模型的分配层折损）
    magnitude_kind: str = "gdp"
    #: **这个数字实际测的是什么**，一句话写清（如「石油进口账单增量 ÷ 当年 GDP」）。
    #:
    #: 为什么单独一个字段：``magnitude_kind`` 只说是 gdp 还是 output，不足以判断
    #: 史料数与模型输出是不是同一个量。1979 卡曾把「1980 年工业生产指数降幅」填进
    #: ``gdp`` 口径，而模型的 gdp 口径按定义是 ``进口账单占 GDP × (m^(1+ε) − 1)``——
    #: 一个工业国的进口账单占 GDP 只有 1%–2%，乘以 1.5 最多 3%，**6.8% 这个数在该口径里
    #: 结构上无法表达**，于是比值 0.3× 全是口径错配，不含模型质量信息。
    magnitude_caliber: str = ""
    #: 为什么没有幅度锚点（有值时表示该案例只判方向，不判幅度）
    magnitude_gap: str = ""
    #: 排序中属于**推断**而非史料直陈的实体（供应链连带、第三国波及等）。
    #: 留空表示每个名次都有史料依据；列出来的名次只宜作参考。
    inferred: tuple[str, ...] = ()
    #: `ranked` 是按什么排的（「1980 年 CPI + 衰退深度」这类）。
    #:
    #: 为什么需要：模型排的是**实力折损**（分配层），幅度锚的可能是贸易条件损失，
    #: 而史料排序常按通胀与失业这类**结果**口径。三者在机制不同时会给出相反的次序——
    #: 1979 年日本按贸易条件损失排第二重，按 CPI + 衰退排最轻，两件事都真实（节能与
    #: 日元升值把通胀压住了，而模型没有这个适应通道）。不写清楚，读者会把「排序对不上」
    #: 直接读成「模型变差」。
    ranking_caliber: str = ""
    #: 本卡的**排序**口径与模型输出是否可比（默认 True = 可比）。
    #:
    #: 什么时候该写 False：卡片自己就能证明两套口径会给出**相反次序**。1979 卡就是这么
    #: 写的——按贸易条件损失日本第二重，按 CPI + 衰退日本最轻，「日本在两套口径里一头一尾」。
    #: 模型算的是前者，真值排的是后者，于是模型**必输**，而这一票负不含任何模型质量信息。
    #:
    #: 为什么不用「口径文字不同」当判据：1973、2022 的 `ranking_caliber` 也不是模型的量
    #: （产出与通胀 / 产出与成本），但实测 ρ 分别 0.96、0.83，实践上同向。按文字差异排除
    #: 会把这两个有效案例也误杀。所以这个字段表达的是**卡片自认的冲突**，不是文字差异。
    ranking_comparable: bool = True


@dataclass(frozen=True)
class Card:
    key: str
    label: str
    profile_key: str
    epicenter: str
    steps: int
    #: 一步代表多少天（时间尺度），由案例的时间窗与步数推算
    step_days: int
    time_window: str
    narrative: str
    actors: tuple[Actor, ...]
    relations: tuple[Relation, ...]
    indicators: tuple[Indicator, ...] = ()
    ground_truth: GroundTruth | None = None
    status: str = "draft"
    version: int = 1
    reviewer: str = ""
    updated_at: str = ""
    sources: tuple[str, ...] = ()
    #: 可服务多个档案（如 1973 石油危机同时属于地缘与宏观）
    profiles: tuple[str, ...] = ()
    notes: str = ""
    #: 派生字段的计算过程（buffer_days 等），随卡片一起保存
    derivations: tuple[dict[str, Any], ...] = ()
    #: 震中的稀缺租金（价格机制）：{after_steps, rate}
    epicenter_rent: dict[str, float] = field(default_factory=dict)
    #: 输入可信度：{sourced: [...], judgment: [...], note}
    calibration: dict[str, Any] = field(default_factory=dict)
    #: 国力标度：{reference_usd_tn, note}——有它时 power 由 GDP 换算，而非打分
    power_anchor: dict[str, Any] = field(default_factory=dict)
    #: 价格冲击：{multiple, caliber, basis}——进口价格翻几倍，用于贸易条件损失
    #:
    #: ``caliber`` 只能是三者之一，**必填**（2026-11-13 加）：``peak``（峰价）/
    #: ``annual_avg``（年均价）/ ``import_unit_value``（海关进口单价）。理由见
    #: ``transmission.settle_prices`` 的恒等式：``multiple`` 单独一个数无法判断
    #: 它是「一天的峰价」还是「一整年的均价」，而模型的输出量是**常数容量的年度账单**
    #: ——用峰价乘年度账单，得到的是一个压力上限；用年均价乘，得到的是接近已实现账单的数。
    #: 两者相差 20% 以上（1979：峰价 2.5 vs 年均 2.2），却会整体乘在折损上。
    price_shock: dict[str, Any] = field(default_factory=dict)
    #: 监管强制成本：{burden, duration_years, exempt_actors, basis}
    #: ``burden`` = 与利用率无关的强制成本占营收比例（0-1），由 ``settle_costs`` 逐节点扣除；
    #: ``exempt_actors`` = 不受约束的节点（自备发电方、已签长期协议方）
    regulatory_cost: dict[str, Any] = field(default_factory=dict)
    #: 地理信息：{sites: [{id,label,lat,lon,kind}], routes: [{from,via,to,label}]}
    #:
    #: 为什么卡片要能写站点：**震中不等于节点位置**。泰国水灾的冲击点是西部数据的
    #: 大城府工厂，不是它的圣何塞总部；红海危机的主角是曼德海峡，不是萨那的胡塞总部；
    #: 霍尔木兹情景的物理瓶颈是一条海峡，根本没有对应的节点。只按节点坐标画图，
    #: 这些案例会全部画错地方——而且错得看不出来（点就是点）。
    #:
    #: 留空不算错：没有站点的卡只靠 ``core.geo_points`` 的节点定位表出图。
    geo: dict[str, Any] = field(default_factory=dict)
    #: 冲击类型：price（价格冲击）/ physical（物理断供）/ access（市场准入）
    #: / regulatory_cost（监管强制成本）/ mixed
    #: 留空则自动判定：有 regulatory_cost / price_shock → 对应类型，
    #: 有 market_access 边 → access，有 approved_capacity 边 → regulatory_cost，否则 physical
    shock_type: str = ""
    path: Path | None = None
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def impact_kind(self) -> str:
        """冲击类型：**完全由数据推导**，不靠手填（避免填错的静默错误）。

        推导顺序：
            0. 显式 ``shock_type: mixed``      → mixed（唯一的例外，允许手填）
            1. 有 ``regulatory_cost``          → regulatory_cost（对参与权收费）
            2. 有 ``price_shock``              → price（价格冲击）
            3. 有边显式声明 approved_capacity  → regulatory_cost
            4. 有边显式声明 approved_pipeline  → access（被关掉市场，靠已批容量交付）
            5. 有边显式声明 market_access      → access
            6. 有边显式声明 physical           → physical（卡口断供、通道中断）
            7. 否则看档案的关系类型策略        → access / physical

        regulatory_cost 排在 price 之前：它是对「参与权」收费，与商品是否涨价无关。
        两者同时存在时说明卡片混了两种机制，应显式声明 ``shock_type: mixed``。

        **口径不等于类型**：3 与 4 用的是同一个物理量（已批容量），区别在「被什么打」
        ——收费 vs 关掉市场。原先只有 3，于是准入型被迫退到 market_access。
        """
        if self.shock_type == "mixed":
            return "mixed"
        if self.regulatory_cost:
            return "regulatory_cost"
        if self.price_shock:
            return "price"
        declared = {relation.buffer for relation in self.relations if relation.buffer}
        if "approved_capacity" in declared:
            return "regulatory_cost"
        # 准入否决用的是**同一个物理量**（已批容量），但被什么打不同 ⇒ 单独一个口径键。
        # 没有这一条，「准入型 + 已批容量缓冲」只能退到 market_access，
        # 而它的尺度是国家级出口市场，企业级会顶到 min_margin 把排序压平。
        if "approved_pipeline" in declared:
            return "access"
        if "market_access" in declared:
            return "access"
        if "physical" in declared:
            return "physical"
        kinds = {self.profile.buffer_kind(relation.type) for relation in self.relations}
        if "approved_capacity" in kinds:
            return "regulatory_cost"
        if "market_access" in kinds:
            return "access"
        return "physical"

    @property
    def reports_magnitude(self) -> bool:
        """只有价格冲击型案例才提供可对账的幅度（路线 A 的定位）。"""
        return self.impact_kind == "price" and bool(self.ground_truth and self.ground_truth.magnitude)

    @property
    def profile_keys(self) -> tuple[str, ...]:
        """可服务的档案列表；未声明时退化为单一 profile。"""
        return self.profiles or (self.profile_key,)

    def serves(self, profile_key: str) -> bool:
        return profile_key in self.profile_keys

    @property
    def verified(self) -> bool:
        return self.status == "verified"

    @property
    def usable(self) -> bool:
        """能否进入计算（载入沙盘 / 回测）。"""
        return self.status in ("verified", "stale") and not self.errors

    @property
    def profile(self) -> Profile:
        from . import profiles

        return profiles.get(self.profile_key)

    def labels(self) -> dict[str, str]:
        return {actor.id: actor.label for actor in self.actors}

    def label_of(self, node_id: str) -> str:
        return self.labels().get(node_id, node_id)

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "key": self.key,
            "label": self.label,
            "profile": self.profile_key,
            "epicenter": self.epicenter,
            "steps": self.steps,
            "step_days": self.step_days,
            "time_window": self.time_window,
            "narrative": self.narrative,
            "status": self.status,
            "version": self.version,
            "reviewer": self.reviewer,
            "updated_at": self.updated_at,
            "sources": list(self.sources),
            "profiles": list(self.profile_keys),
            "notes": self.notes,
            "actors": [actor.to_payload() for actor in self.actors],
            "relations": [relation.to_payload() for relation in self.relations],
        }
        if self.indicators:
            payload["indicators"] = [indicator.to_payload() for indicator in self.indicators]
        if self.derivations:
            payload["derivations"] = list(self.derivations)
        if self.epicenter_rent:
            payload["epicenter_rent"] = dict(self.epicenter_rent)
        if self.calibration:
            payload["calibration"] = dict(self.calibration)
        if self.power_anchor:
            payload["power_anchor"] = dict(self.power_anchor)
        if self.price_shock:
            payload["price_shock"] = dict(self.price_shock)
        if self.regulatory_cost:
            payload["regulatory_cost"] = dict(self.regulatory_cost)
        if self.geo:
            payload["geo"] = dict(self.geo)
        if self.shock_type:
            payload["shock_type"] = self.shock_type
        if self.ground_truth:
            payload["ground_truth"] = {
                "ranked": list(self.ground_truth.ranked),
                "beneficiaries": list(self.ground_truth.beneficiaries),
                "basis": self.ground_truth.basis,
                "evidence": list(self.ground_truth.evidence),
            }
            if self.ground_truth.magnitude:
                payload["ground_truth"]["magnitude"] = dict(self.ground_truth.magnitude)
            if self.ground_truth.magnitude_basis:
                payload["ground_truth"]["magnitude_basis"] = self.ground_truth.magnitude_basis
            if self.ground_truth.inferred:
                payload["ground_truth"]["inferred"] = list(self.ground_truth.inferred)
            if self.ground_truth.ranking_caliber:
                payload["ground_truth"]["ranking_caliber"] = self.ground_truth.ranking_caliber
            if not self.ground_truth.ranking_comparable:
                payload["ground_truth"]["ranking_comparable"] = False
            if self.ground_truth.magnitude:
                payload["ground_truth"]["magnitude_kind"] = self.ground_truth.magnitude_kind
            if self.ground_truth.magnitude_caliber:
                payload["ground_truth"]["magnitude_caliber"] = self.ground_truth.magnitude_caliber
            if self.ground_truth.magnitude_gap:
                payload["ground_truth"]["magnitude_gap"] = self.ground_truth.magnitude_gap
        return payload


# ==========================================
# 校验
# ==========================================
def _check_evidence(
    refs: Sequence[str],
    where: str,
    sources: Sequence[str],
    kb: KnowledgeBase | None,
    problems: list[str],
) -> None:
    if not refs:
        problems.append(f"{where}：缺少 evidence（必须能指回原文或书目）")
        return
    for ref in refs:
        text = str(ref).strip()
        source_match = _S_REF.match(text)
        chunk_match = _E_REF.match(text)
        if source_match:
            index = int(source_match.group(1))
            if not 1 <= index <= len(sources):
                problems.append(f"{where}：{text} 超出 sources 范围（共 {len(sources)} 条）")
        elif chunk_match:
            if kb is not None and kb.get(text) is None:
                problems.append(f"{where}：{text} 在本地史料库中不存在")
        else:
            problems.append(f"{where}：无法识别的引用 {text}（应为 E12 或 S1 形式）")


def validate(
    payload: dict[str, Any],
    kb: KnowledgeBase | None = None,
    strict: bool = True,
) -> tuple[list[str], list[str]]:
    """返回 (errors, warnings)。

    ``strict=True`` 时证据缺失记为错误（签核/入回测/载入沙盘必须严格）；
    草稿保存用 ``strict=False``，证据问题降级为警告，但结构性错误仍拒绝。
    """
    errors: list[str] = []
    warnings: list[str] = []
    evidence_problems: list[str] = []

    for name in REQUIRED_FIELDS:
        if not payload.get(name):
            errors.append(f"缺少必填字段：{name}")
    if errors:
        return errors, warnings

    key = str(payload["key"])
    if not _KEY.match(key):
        errors.append(f"key 只能包含小写字母、数字与下划线：{key}")
    if payload.get("profile") not in VALID_PROFILES:
        errors.append(f"profile 必须是 {VALID_PROFILES} 之一")
    for extra in payload.get("profiles") or []:
        if extra not in VALID_PROFILES:
            errors.append(f"profiles 含有未知档案：{extra}")
    if payload.get("profiles") and payload.get("profile") not in payload["profiles"]:
        warnings.append("profiles 未包含主档案 profile，载入时以 profiles 为准")
    status = payload.get("status", "draft")
    if status not in VALID_STATUS:
        errors.append(f"status 必须是 {VALID_STATUS} 之一")
    if "step_days" in payload:
        try:
            step_days = int(payload["step_days"])
        except (TypeError, ValueError):
            errors.append("step_days 必须是整数（一步代表的天数）")
        else:
            if not 1 <= step_days <= 365:
                errors.append("step_days 必须在 1-365 之间（一步代表的天数）")
    if status == "draft":
        warnings.append("草稿卡片不能载入沙盘，也不参与回测；签核后才生效")

    sources = [str(item) for item in payload.get("sources") or []]
    if not sources:
        warnings.append("未提供 sources：引用只能是 E 编号，无法回溯书目")

    # 关系类型必须属于该档案注册过的集合，否则引擎会静默当普通边处理
    try:
        allowed_types = {style.key for style in profiles.get(str(payload.get("profile"))).relations}
    except Exception:
        allowed_types = set()

    actors = payload.get("actors") or []
    attrs_by_id = {
        str(actor.get("id")): actor for actor in actors if isinstance(actor, dict) and actor.get("id")
    }
    seen: set[str] = set()
    for index, actor in enumerate(actors):
        if not isinstance(actor, dict):
            errors.append(f"actors[{index}] 不是对象")
            continue
        actor_id = str(actor.get("id") or "").strip()
        if not actor_id:
            errors.append(f"actors[{index}] 缺少 id")
            continue
        if actor_id in seen:
            errors.append(f"actors 中 id 重复：{actor_id}")
        seen.add(actor_id)
        if not actor.get("label"):
            errors.append(f"{actor_id} 缺少 label")
        power = actor.get("power")
        if power is not None and not (0 < float(power) <= 100):
            errors.append(f"{actor_id} 的 power 应在 1-100 之间")
        # `cost_caliber` 缺失**不报警**：存量 18 张卡全是判断值，逐个补齐前不该一片红。
        # 填了就必须合法，且 `ebitda_margin` 一律拒绝——它是「变量搞反」的书面记录，
        # 让它过关等于允许一个已知会放大损害的值长期待在卡上。见 COST_CALIBERS。
        cost_caliber = str(actor.get("cost_caliber") or "")
        if cost_caliber:
            if cost_caliber not in COST_CALIBERS:
                errors.append(
                    f"{actor_id} 的 cost_caliber 只能是 {'/'.join(COST_CALIBERS)} 之一，"
                    f"收到 {cost_caliber}"
                )
            elif cost_caliber == "ebitda_margin":
                errors.append(
                    f"{actor_id} 把 EBITDA margin 填进了 fixed_cost_share（应改为 1 − 它）："
                    "settle_costs 的 profit=(revenue−share)/(1−share) 要求 share 是成本率，"
                    "填 margin 会把损害放大 1/(1−share) 倍，且毛利越高放大越狠"
                )
            elif cost_caliber in COST_CALIBER_BIAS:
                warnings.append(f"{actor_id} 的 cost_caliber={cost_caliber}：{COST_CALIBER_BIAS[cost_caliber]}")
        _check_evidence(actor.get("evidence") or [], f"{actor_id} 的证据", sources, kb, evidence_problems)

    epicenter = str(payload.get("epicenter") or "")
    if epicenter not in seen:
        errors.append(f"epicenter={epicenter} 不在 actors 中")

    # 声称有出处却不说口径 = 过度声称。`calibration.sourced` 是回测报告 §三 的判据
    # （「只有 sourced 里的字段有出处」），把 ``fixed_cost_share`` 列进去就等于让报告替
    # 这张卡担保这个数可回溯——而它到底测的是成本率还是 EBITDA margin 都还没写。
    # 注意只查 sourced：全库五张承重卡都把它归在 judgment 里（自认是估的），
    # 对 judgment 的要求是**方向别搞反**，不是必须有财报。
    declared_sourced = {
        str(name) for name in ((payload.get("calibration") or {}).get("sourced") or [])
    }
    if "fixed_cost_share" in declared_sourced:
        missing = [
            str(actor.get("id"))
            for actor in actors
            if isinstance(actor, dict)
            and actor.get("fixed_cost_share") is not None
            and not actor.get("cost_caliber")
        ]
        if missing:
            errors.append(
                "calibration.sourced 声称 fixed_cost_share 有出处，但这些节点没写 cost_caliber："
                f"{', '.join(missing)}——无法判断填的是成本率还是 EBITDA margin（两者算出的损害差一倍）"
            )

    for index, relation in enumerate(payload.get("relations") or []):
        if not isinstance(relation, dict):
            errors.append(f"relations[{index}] 不是对象")
            continue
        source = str(relation.get("source") or "")
        target = str(relation.get("target") or "")
        if source not in seen or target not in seen:
            errors.append(f"relations[{index}] 的端点不在 actors 中：{source} -> {target}")
        if source == target:
            errors.append(f"relations[{index}] 不允许自环：{source}")
        weight = relation.get("weight")
        if weight is None or not (1 <= float(weight) <= 10):
            errors.append(f"relations[{index}] 的 weight 应在 1-10 之间")
        if not relation.get("type"):
            errors.append(f"relations[{index}] 缺少 type")
        elif allowed_types and relation["type"] not in allowed_types:
            # 类型未注册会静默降级成"普通损害边"，必须在校验阶段挡住
            errors.append(
                f"relations[{index}] 的 type 不在档案 {payload.get('profile')} 的合法集合内："
                f"{relation['type']}（可选 {sorted(allowed_types)}）"
            )
        kind = str(relation.get("buffer") or "")
        if kind and kind not in BUFFER_KINDS:
            errors.append(f"relations[{index}] 的 buffer 非法：{kind}（可选 {BUFFER_KINDS}）")
        if kind in _BUFFER_INPUT_REQUIRED:
            # 声明了口径、节点却给不出该口径的输入 ⇒ 引擎静默回落声明值
            # （basis: "fallback"）。回落本身是合法设计（没有观测时就该用声明值），
            # 但「这一维其实没生效」在报告里只表现为一个 fallback，看不出来。
            # 2026-11-13 实测：三张 access 卡因此把缓冲跑成常数 60 天。
            #
            # 只查三个口径、只查 target，两个限制都不是为了少报警：
            # ① `physical` 的回落**是设计本身**——节点只声明 `buffer_days`（"这家大概
            #    能撑 45 天"）而不填 `stock_days`，本来就该用声明值，报它等于报噪声；
            # ② source 是冲击的发出方（监管机构、出口国、震中），受损方才需要缓冲，
            #    要求 EC / NHSA / US_LOCAL 有"已批容量占比"是把两种角色混成一类。
            attrs = attrs_by_id.get(target) or {}
            if attrs and derive.compute(kind, attrs) is None:
                warnings.append(
                    f"relations[{index}] 声明 buffer: {kind}，但 {target} 缺该口径的输入，"
                    "载入时会回落成声明值（basis=fallback）"
                )
        rent = relation.get("rent")
        if rent is not None and not (0 <= float(rent) <= 1):
            errors.append(f"relations[{index}] 的 rent 应在 0-1 之间")
        _check_evidence(
            relation.get("evidence") or [], f"relations[{index}] 的证据", sources, kb, evidence_problems
        )

    mandate = payload.get("regulatory_cost")
    if isinstance(mandate, dict) and mandate:
        burden = mandate.get("burden")
        if burden is None:
            errors.append("regulatory_cost 缺少 burden（与利用率无关的强制成本占营收比例）")
        elif not (0 < float(burden) < 1):
            errors.append(f"regulatory_cost.burden 应在 0-1 之间（当前 {burden}）")
        if not str(mandate.get("basis") or "").strip():
            errors.append("regulatory_cost 缺少 basis：必须写明这个比例是怎么算出来的")
        for node_id in mandate.get("exempt_actors") or ():
            if str(node_id) not in seen:
                errors.append(f"regulatory_cost.exempt_actors 含未知节点：{node_id}")
        if float(mandate.get("duration_years") or 0) <= 0:
            warnings.append(
                "regulatory_cost 未声明 duration_years：强制成本在本模型里是全程按比例扣除的，"
                "约束期短于推演窗口时这个假设会高估损害"
            )

    for index, indicator in enumerate(payload.get("indicators") or []):
        if not isinstance(indicator, dict):
            errors.append(f"indicators[{index}] 不是对象")
            continue
        entity = str(indicator.get("entity") or "")
        if entity not in seen:
            errors.append(f"indicators[{index}] 的 entity 不在 actors 中：{entity}")
        if not indicator.get("name"):
            errors.append(f"indicators[{index}] 缺少 name")
        if indicator.get("value") is None:
            errors.append(f"indicators[{index}] 缺少 value")
        if indicator.get("confidence") not in ("high", "medium", "low"):
            warnings.append(f"indicators[{index}] 建议标注 confidence（high/medium/low）")
        _check_evidence(
            indicator.get("evidence") or [], f"indicators[{index}] 的证据", sources, kb, evidence_problems
        )

    truth = payload.get("ground_truth")
    if isinstance(truth, dict):
        for node_id in truth.get("ranked") or []:
            if str(node_id) not in seen:
                errors.append(f"ground_truth.ranked 含未知实体：{node_id}")
        for node_id in truth.get("beneficiaries") or []:
            if str(node_id) not in seen:
                errors.append(f"ground_truth.beneficiaries 含未知实体：{node_id}")
        # 标注为「推断」的名次必须是排序里的实体，且不能全部都是推断
        ranked_ids = [str(item) for item in truth.get("ranked") or []]
        inferred = [str(item) for item in truth.get("inferred") or []]
        for node_id in inferred:
            if node_id not in ranked_ids:
                errors.append(f"ground_truth.inferred 含不在排序里的实体：{node_id}")
        if inferred and ranked_ids and len(inferred) >= len(ranked_ids):
            warnings.append("ground_truth 的所有名次都被标为推断：该案例没有可直接引用的史实排序")
        calibration = payload.get("calibration")
        if calibration is not None:
            if not isinstance(calibration, dict):
                errors.append("calibration 必须是对象")
            else:
                known = {item.name for item in profiles.get(str(payload.get("profile"))).node_fields}
                known |= {"power", "weight", "buffer_days"}
                for group in ("sourced", "judgment"):
                    values = calibration.get(group) or []
                    if not isinstance(values, list):
                        errors.append(f"calibration.{group} 必须是列表")
                        continue
                    for name in values:
                        if str(name) not in known:
                            errors.append(f"calibration.{group} 含未定义字段：{name}")

        rent = payload.get("epicenter_rent")
        if isinstance(rent, dict):
            if float(rent.get("after_steps", 0) or 0) < 0:
                errors.append("epicenter_rent.after_steps 不能为负")
            if not (0 <= float(rent.get("rate", 0) or 0) <= 1):
                errors.append("epicenter_rent.rate 应在 0-1 之间")
            if "decay_after" in rent:
                if int(rent["decay_after"]) < int(rent.get("after_steps", 0) or 0):
                    errors.append("epicenter_rent.decay_after 不能早于 after_steps")
                if not (0 <= float(rent.get("decay_rate", 0.5) or 0) <= 1):
                    errors.append("epicenter_rent.decay_rate 应在 0-1 之间")

        for node_id, value in (truth.get("magnitude") or {}).items():
            if str(node_id) not in seen:
                errors.append(f"ground_truth.magnitude 含未知实体：{node_id}")
            if float(value) <= 0:
                errors.append(f"ground_truth.magnitude[{node_id}] 应为正数百分比")
        if truth.get("magnitude") and not truth.get("magnitude_basis"):
            warnings.append("提供了 magnitude 但未说明 magnitude_basis（幅度口径）")
        if truth.get("magnitude") and not truth.get("magnitude_caliber"):
            warnings.append(
                "提供了 magnitude 但未写 magnitude_caliber（这个数字实际测的是什么）"
                "——只写 kind=gdp/output 不足以判断史料与模型输出是不是同一个量"
            )
        if truth.get("magnitude") and str(truth.get("magnitude_kind") or "gdp") not in ("gdp", "output"):
            errors.append("magnitude_kind 只能是 gdp 或 output")
        shock_type = payload.get("shock_type")
        if shock_type and shock_type != "mixed":
            # 类型由 price_shock 与边级 buffer 推导，手填容易与实际口径打架
            errors.append(
                "shock_type 由数据自动推导（price_shock → price，边级 buffer → physical/access），"
                "只有 mixed 允许手填"
            )
        # 路线 A：只有价格冲击型案例允许声明幅度锚点
        if truth.get("magnitude") and not payload.get("price_shock"):
            errors.append("非价格冲击案例不得声明 magnitude：本模型只对价格冲击给幅度")
        if not truth.get("magnitude") and not truth.get("magnitude_gap") and truth.get("ranked"):
            warnings.append("有史实排序但既无 magnitude 也未说明 magnitude_gap（为什么没有幅度锚点）")
        _check_evidence(truth.get("evidence") or [], "ground_truth 的证据", sources, kb, evidence_problems)

    # 价格冲击的倍数必须声明口径（峰价 / 年均 / 进口单价）。放在 truth 块外面：
    # 情景卡有 price_shock 但**没有** ground_truth，放进 truth 块里它们就永不被校验。
    shock = payload.get("price_shock")
    if isinstance(shock, dict) and shock:
        if float(shock.get("multiple", 0) or 0) <= 1.0:
            errors.append("price_shock.multiple 必须大于 1（它是「涨到几倍」，不是涨幅）")
        caliber = str(shock.get("caliber") or "")
        if not caliber:
            warnings.append(
                "price_shock 有 multiple 但未写 caliber（峰价 / 年均 / 进口单价）"
                "——同一张卡里 2.5 若指现货峰价与指年均单价，含义差 20%，而它整体乘在折损上"
            )
        elif caliber not in PRICE_SHOCK_CALIBERS:
            errors.append(
                f"price_shock.caliber 只能是 {'/'.join(PRICE_SHOCK_CALIBERS)} 之一，收到 {caliber}"
            )
        # 分子口径：``commodity_import_share`` 算的是哪一种进口账单。
        # 缺了它，锚点越界时无法区分「share 填低」与「史料口径更宽」——
        # 而这两种情况的处置方向相反（重填输入 vs 换锚点），不能靠猜。
        share_caliber = str(shock.get("share_caliber") or "")
        if not share_caliber:
            errors.append(
                "price_shock 必须写 share_caliber（commodity_import_share 的分子是哪种账单："
                f"{'/'.join(SHARE_CALIBERS)}）。不写就无法判断锚点越界是填低还是口径不同"
            )
        elif share_caliber not in SHARE_CALIBERS:
            errors.append(
                f"price_shock.share_caliber 只能是 {'/'.join(SHARE_CALIBERS)} 之一，"
                f"收到 {share_caliber}"
            )

    geo = payload.get("geo")
    if geo:
        if not isinstance(geo, dict):
            errors.append("geo 必须是对象（sites / routes）")
        else:
            actor_ids = {str(actor.get("id")) for actor in payload.get("actors") or [] if isinstance(actor, dict)}
            site_ids: set[str] = set()
            for site in geo.get("sites") or []:
                if not isinstance(site, dict):
                    errors.append("geo.sites 的每一项必须是对象")
                    continue
                site_id = str(site.get("id") or "")
                if not site_id:
                    errors.append("geo.sites 缺少 id")
                    continue
                if site_id in site_ids:
                    errors.append(f"geo.sites 的 id 重复：{site_id}")
                site_ids.add(site_id)
                try:
                    lat, lon = float(site.get("lat")), float(site.get("lon"))
                except (TypeError, ValueError):
                    errors.append(f"geo.sites.{site_id} 的 lat/lon 必须是数字")
                    continue
                if not (-90 <= lat <= 90):
                    errors.append(f"geo.sites.{site_id}.lat 超出 -90~90：{lat}")
                if not (-180 <= lon <= 180):
                    errors.append(f"geo.sites.{site_id}.lon 超出 -180~180：{lon}")
                if lat == 0 and lon == 0:
                    # 0,0 在几内亚湾，是一个真实位置——把它当默认值会把「没填」画成一个真地点
                    errors.append(f"geo.sites.{site_id} 的坐标是 (0, 0)，看起来是占位值不是真实位置")
                kind = str(site.get("kind") or "chokepoint")
                if kind not in SITE_KINDS:
                    errors.append(f"geo.sites.{site_id}.kind 只能是 {'/'.join(SITE_KINDS)} 之一")
            known = actor_ids | site_ids
            for route in geo.get("routes") or []:
                if not isinstance(route, dict):
                    errors.append("geo.routes 的每一项必须是对象")
                    continue
                refs = [str(x) for x in [route.get("from"), *list(route.get("via") or []), route.get("to")] if x]
                if len(refs) < 2:
                    errors.append(f"geo.routes 的「{route.get('label') or '未命名'}」至少要两个端点")
                unknown = [ref for ref in refs if ref not in known]
                if unknown:
                    errors.append(
                        f"geo.routes 的「{route.get('label') or '未命名'}」引用了不存在的节点/站点："
                        f"{', '.join(unknown)}"
                    )

    if strict:
        errors.extend(evidence_problems)
    else:
        warnings.extend(evidence_problems)
    return errors, warnings


# ==========================================
# 读写
# ==========================================
def _card_from_payload(
    payload: dict[str, Any],
    path: Path | None,
    errors: tuple[str, ...],
    warnings: tuple[str, ...],
) -> Card:
    actors: list[Actor] = []
    for raw in payload.get("actors") or []:
        attrs = {
            key: value
            for key, value in raw.items()
            if key not in ("id", "label", "role", "evidence", "confidence", "note")
        }
        actors.append(
            Actor(
                id=str(raw.get("id")),
                label=str(raw.get("label") or raw.get("id")),
                role=str(raw.get("role") or "相关方"),
                attrs=attrs,
                evidence=tuple(str(item) for item in raw.get("evidence") or ()),
                confidence=str(raw.get("confidence") or "medium"),
            )
        )

    relations = [
        Relation(
            source=str(raw.get("source")),
            target=str(raw.get("target")),
            type=str(raw.get("type") or "unknown"),
            weight=float(raw.get("weight") or 1),
            evidence=tuple(str(item) for item in raw.get("evidence") or ()),
            note=str(raw.get("note") or ""),
            buffer=str(raw.get("buffer") or ""),
            rent=float(raw.get("rent") or 0),
            semantics=str(raw.get("semantics") or ""),
        )
        for raw in payload.get("relations") or []
    ]
    indicators = [
        Indicator(
            entity=str(raw.get("entity")),
            name=str(raw.get("name")),
            value=raw.get("value"),
            unit=str(raw.get("unit") or ""),
            evidence=tuple(str(item) for item in raw.get("evidence") or ()),
            confidence=str(raw.get("confidence") or "medium"),
        )
        for raw in payload.get("indicators") or []
    ]

    truth_payload = payload.get("ground_truth")
    ground_truth = None
    if isinstance(truth_payload, dict):
        ground_truth = GroundTruth(
            ranked=tuple(str(item) for item in truth_payload.get("ranked") or ()),
            beneficiaries=tuple(str(item) for item in truth_payload.get("beneficiaries") or ()),
            basis=str(truth_payload.get("basis") or ""),
            evidence=tuple(str(item) for item in truth_payload.get("evidence") or ()),
            inferred=tuple(str(item) for item in truth_payload.get("inferred") or ()),
            ranking_caliber=str(truth_payload.get("ranking_caliber") or ""),
            ranking_comparable=bool(truth_payload.get("ranking_comparable", True)),
            magnitude={
                str(node): float(value)
                for node, value in (truth_payload.get("magnitude") or {}).items()
            },
            magnitude_basis=str(truth_payload.get("magnitude_basis") or ""),
            magnitude_kind=str(truth_payload.get("magnitude_kind") or "gdp"),
            magnitude_caliber=str(truth_payload.get("magnitude_caliber") or ""),
            magnitude_gap=str(truth_payload.get("magnitude_gap") or ""),
        )

    return Card(
        key=str(payload.get("key")),
        label=str(payload.get("label")),
        profile_key=str(payload.get("profile") or "macro"),
        epicenter=str(payload.get("epicenter")),
        steps=int(payload.get("steps") or 6),
        step_days=int(payload.get("step_days") or 365),
        time_window=str(payload.get("time_window") or ""),
        narrative=str(payload.get("narrative") or ""),
        actors=tuple(actors),
        relations=tuple(relations),
        indicators=tuple(indicators),
        ground_truth=ground_truth,
        status=str(payload.get("status") or "draft"),
        version=int(payload.get("version") or 1),
        reviewer=str(payload.get("reviewer") or ""),
        updated_at=str(payload.get("updated_at") or ""),
        sources=tuple(str(item) for item in payload.get("sources") or ()),
        profiles=tuple(str(item) for item in payload.get("profiles") or ()),
        notes=str(payload.get("notes") or ""),
        derivations=tuple(dict(item) for item in payload.get("derivations") or () if isinstance(item, dict)),
        epicenter_rent={str(key): float(value) for key, value in (payload.get("epicenter_rent") or {}).items()},
        calibration=dict(payload.get("calibration") or {}),
        power_anchor=dict(payload.get("power_anchor") or {}),
        price_shock=dict(payload.get("price_shock") or {}),
        regulatory_cost=dict(payload.get("regulatory_cost") or {}),
        geo=dict(payload.get("geo") or {}),
        shock_type=str(payload.get("shock_type") or ""),
        path=path,
        errors=errors,
        warnings=warnings,
    )


def load_card(path: str | Path, kb: KnowledgeBase | None = None) -> Card:
    file_path = Path(path)
    payload = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    strict = str(payload.get("status") or "draft") != "draft"
    errors, warnings = validate(payload, kb, strict=strict)
    return _card_from_payload(payload, file_path, tuple(errors), tuple(warnings))


def load_cards(
    directory: str | Path = CARDS_DIR,
    include_draft: bool = True,
    kb: KnowledgeBase | None = None,
) -> tuple[list[Card], list[str]]:
    folder = Path(directory)
    if not folder.exists():
        return [], [f"卡片目录不存在：{folder}"]
    cards: list[Card] = []
    problems: list[str] = []
    for path in sorted(folder.glob("*.yaml")):
        try:
            card = load_card(path, kb)
        except Exception as exc:  # 单张卡片解析失败不应让整页崩掉
            problems.append(f"{path.name}：解析失败（{exc}）")
            continue
        problems.extend(f"{path.name}：{issue}" for issue in card.errors)
        if card.status == "draft" and not include_draft:
            continue
        cards.append(card)
    return cards, problems


def save_card(
    payload: dict[str, Any],
    directory: str | Path = CARDS_DIR,
    kb: KnowledgeBase | None = None,
) -> Path:
    strict = str(payload.get("status") or "draft") != "draft"
    errors, _ = validate(payload, kb, strict=strict)
    if errors:
        raise ValueError("；".join(errors))
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{payload['key']}.yaml"
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    return path


# ==========================================
# 编译为引擎输入
# ==========================================
def compile_graph(card: Card, profile: Profile | None = None) -> dict[str, Any]:
    """把卡片编译成引擎/渲染使用的 graph dict。"""
    target = profile or card.profile
    nodes: list[dict[str, Any]] = []
    derivations: list[dict[str, Any]] = []
    reference = float(card.power_anchor.get("reference_usd_tn") or 0) if card.power_anchor else 0.0
    # 强制成本的默认值：同一辖区内项目通常承担同一档约束，所以写在卡片级，
    # 而不是在每个节点上抄一遍。三类例外：
    #   1. 震中（监管方自己）不交自己的费；
    #   2. ``exempt_actors`` 里列出的节点（自备发电、已签长期协议）豁免；
    #   3. 节点自己写了 ``regulatory_burden`` 的，以节点为准（setdefault）。
    mandate = card.regulatory_cost or {}
    default_burden = float(mandate.get("burden") or 0.0)
    exempt = {str(item) for item in (mandate.get("exempt_actors") or ())}
    for actor in card.actors:
        attrs = dict(actor.attrs)
        if default_burden > 0 and actor.id != card.epicenter and actor.id not in exempt:
            attrs.setdefault("regulatory_burden", default_burden)
        power = float(attrs.get("power", 50))
        gdp = attrs.get("gdp_usd_tn")
        if gdp and reference:
            computed_power = derive.power_from_gdp(float(gdp), reference)
            if computed_power is not None:
                power = computed_power.value
                derivations.append(computed_power.record(actor.id, "power"))
        node: dict[str, Any] = {
            "id": actor.id,
            "label": actor.label,
            "power": int(round(power)),
            "strategic_intent_group": int(attrs.get("strategic_intent_group", 1) or 1),
        }
        for item in target.node_fields:
            declared = item.name in attrs or any(alias in attrs for alias in item.aliases)
            has_inputs = any(name in attrs for name in item.inputs)
            if not (declared or has_inputs):
                continue
            value, computed = item.resolve(attrs)  # 有输入按公式算，否则用声明值
            # 小数位按字段步长给：比率类字段（步长 0.002）不能用 2 位小数，
            # 否则 0.014 会被舍成 0.01，价格通道直接失真 30%
            digits = 4 if item.slider_step < 0.01 else 2
            node[item.name] = int(round(float(value))) if item.type == "int" else round(float(value), digits)
            if computed is not None:
                derivations.append(computed.record(actor.id, item.name))
        nodes.append(node)
    edges: list[dict[str, Any]] = []
    for relation in card.relations:
        edge = {
            "source": relation.source,
            "target": relation.target,
            "weight": relation.weight,
            "type": relation.type,
        }
        if relation.buffer:
            edge["buffer"] = relation.buffer
        if relation.rent:
            edge["rent"] = relation.rent
        # 语义随边一起走：同构检索要数「真正的承接边」（relief / reroute），
        # 而 compile_graph 原先把这个字段丢了——沙盘算出来的补偿供给与卡库
        # 用的不是同一个口径。空串照写：空串在检索里等价于 relief，
        # 「字段不存在」才是"这一维算不出来"，两者不能混。
        edge["semantics"] = relation.semantics or ""
        edges.append(edge)
    result: dict[str, Any] = {"nodes": nodes, "edges": edges, "derivations": derivations}
    if card.epicenter_rent:
        result["epicenter_rent"] = dict(card.epicenter_rent)
    if card.power_anchor:
        result["power_anchor"] = dict(card.power_anchor)
    if card.price_shock:
        result["price_shock"] = dict(card.price_shock)
    return result


def as_sandbox_data(card: Card, profile: Profile | None = None) -> dict[str, Any]:
    """载入沙盘时使用的完整数据（含来源溯源）。"""
    data = compile_graph(card, profile)
    # 地理信息随数据一起走：沙盘地图要画站点/航线，而这两样不在图谱里
    # （图谱只有节点与边）。不塞进来，界面就只能回头去读卡片文件，等于把
    # 「数据从哪来」这件事拆成两条路径。
    if card.geo:
        data["geo"] = dict(card.geo)
    data["analytical_summary"] = (
        f"【事件卡片】{card.label}（{card.time_window}）。{card.narrative} "
        f"卡片版本 v{card.version}，状态 {card.status}，审校 {card.reviewer or '未签核'}。"
    )
    data["provenance"] = {
        "source": "事件卡片",
        "card": card.key,
        # 冲击类型随数据走：同构检索要按类型设硬门槛，而 compile_graph 之后
        # price_shock / regulatory_cost 这两个"能推导出类型"的字段已经不在 data 里了。
        # 让界面回头去读卡片文件，等于把「类型从哪来」拆成两条路径。
        "impact_kind": card.impact_kind,
        "version": card.version,
        "status": card.status,
        "reviewer": card.reviewer,
        "updated_at": card.updated_at,
        "sources": list(card.sources),
        "evidence": sorted({ref for actor in card.actors for ref in actor.evidence}),
        "derivations": data.get("derivations", []),
        # 供界面判断"这份图谱有多少字段真的可溯源"
        "sourced_fields": list(card.calibration.get("sourced") or []),
        "judgment_fields": list(card.calibration.get("judgment") or []),
        "scenario": not bool(card.ground_truth),
    }
    return data


def evidence_notice(provenance: dict[str, Any] | None) -> tuple[str, str] | None:
    """根据来源信息给出「这份图谱有多可信」的提示。

    返回 (级别, 文案)，级别是 "warning" / "info"；无需提示时返回 None。
    分成三档，是因为"没有证据"和"有引用但字段未溯源"是两种不同的风险。
    """
    info = dict(provenance or {})
    sourced = [item for item in info.get("sourced_fields") or [] if item]
    cited = [item for item in info.get("evidence") or [] if item]

    if sourced:
        return None  # 有字段可复算，不再打扰
    if info.get("scenario"):
        return (
            "info",
            "情景卡：数据取自公开统计的近似值，未逐项溯源。可用于比较不同假设，"
            "但具体数字不应作为结论引用。",
        )
    if cited:
        return (
            "info",
            f"该图谱有 {len(cited)} 条原文引用，但**没有字段被逐项溯源**——"
            "节点数值仍属估计，排序可参考，量级不宜引用。",
        )
    return (
        "warning",
        "⚠ 该图谱**没有任何史料支撑**（0 个字段可溯源、无原文引用）。"
        "以下结果仅用于示意结构，不要引用任何具体数值或排序。",
    )


# ==========================================
# 起草（确定性骨架 + 可选模型补充）
# ==========================================
def _refs_mentioning(text: str, hits: Sequence[Hit]) -> list[str]:
    if not text:
        return []
    return [hit.ref for hit in hits if text in hit.body]


def draft_from_graph(
    graph_data: dict[str, Any],
    profile: Profile,
    query: str,
    hits: Sequence[Hit] = (),
    api_key: str = "",
    model_name: str = "",
) -> dict[str, Any]:
    """从当前沙盘起草一张卡片。

    骨架（实体、关系、权重）完全来自沙盘数据，一字不改；
    证据按「实体名 / 两端实体名是否出现在史料分块里」确定性挂接，不靠模型猜。
    只有角色、叙述、指标才请模型补充，且会校验引用编号是否真实存在。
    """
    labels = {str(node["id"]): str(node.get("label") or node["id"]) for node in graph_data.get("nodes", [])}
    actors: list[dict[str, Any]] = []
    for node in graph_data.get("nodes", []):
        node_id = str(node["id"])
        actor = {
            "id": node_id,
            "label": labels.get(node_id, node_id),
            "role": "相关方",
            "evidence": _refs_mentioning(labels.get(node_id, node_id), hits),
            "confidence": "medium",
        }
        actor.update({key: value for key, value in node.items() if key not in ("id", "label")})
        actors.append(actor)

    relations: list[dict[str, Any]] = []
    for edge in graph_data.get("edges", []):
        source, target = str(edge["source"]), str(edge["target"])
        left, right = labels.get(source, source), labels.get(target, target)
        refs = [hit.ref for hit in hits if left in hit.body and right in hit.body]
        relations.append(
            {
                "source": source,
                "target": target,
                "type": edge.get("type", "unknown"),
                "weight": edge.get("weight", 1),
                "evidence": refs,
                "note": "",
            }
        )

    # 派生字段的计算过程一并留档，便于日后复核"这个天数怎么来的"
    derivations: list[dict[str, Any]] = []
    for node in graph_data.get("nodes", []):
        for item in profile.node_fields:
            if not item.derived_by:
                continue
            computed = derive.compute(item.derived_by, node)
            if computed is not None:
                derivations.append(computed.record(str(node["id"]), item.name))

    slug = re.sub(r"[^a-z0-9]+", "_", (query or "").lower()).strip("_")[:24]
    key = f"draft_{slug}" if slug else f"draft_{datetime.now():%Y%m%d_%H%M%S}"
    payload: dict[str, Any] = {
        "key": key,
        "label": (query or "未命名事件")[:40],
        "profile": profile.key,
        "epicenter": str(graph_data.get("nodes", [{}])[0].get("id", "")),
        "steps": 6,
        "step_days": int(profile.step_days),
        "time_window": "待补充",
        "narrative": query or "",
        "status": "draft",
        "version": 1,
        "reviewer": "",
        "updated_at": date.today().isoformat(),
        "sources": list(dict.fromkeys(hit.title for hit in hits))[:5],
        "notes": "由当前沙盘自动起草；证据按实体名命中挂接，需人工复核后再签核。",
        "actors": actors,
        "relations": relations,
    }
    if derivations:
        payload["derivations"] = derivations
    if api_key and hits:
        payload = _enrich_with_model(payload, graph_data, query, hits, api_key, model_name)
    return payload


_DRAFT_PROMPT = """
你是 PHSL 的史料整理员。下面给出一个关系网络与若干史料片段，请为它起草一张「事件卡片」。
只输出 JSON，不要解释。

【事件/主题】：{query}

【网络中的实体】（id / 名称）：
{actors}

【史料片段】：
{evidence}

【要求】：
1. actors：为每个 id 给出 role（震中 / 施压方 / 受害方 / 受益方 / 中介 / 相关方），
   以及 evidence（该实体出现在哪些片段中，用 E 编号，必须来自上面给出的片段）；
2. indicators：给出 0-5 条可核查的数字指标，每条必须带 evidence 与 confidence（high/medium/low）；
   史料里没有的数字不要写；
3. narrative：80-150 字描述事件因果链；
4. time_window：事件时间跨度；
5. 输出格式：
{{"narrative": "...", "time_window": "...",
  "actors": [{{"id": "...", "role": "...", "evidence": ["E1"]}}],
  "indicators": [{{"entity": "...", "name": "...", "value": 0, "unit": "...",
                  "evidence": ["E1"], "confidence": "high"}}]}}
"""


def _enrich_with_model(
    payload: dict[str, Any],
    graph_data: dict[str, Any],
    query: str,
    hits: Sequence[Hit],
    api_key: str,
    model_name: str,
) -> dict[str, Any]:
    from . import llm

    from .config import model_name as default_model

    actors_text = "\n".join(f"- {node['id']} / {node.get('label', node['id'])}" for node in graph_data.get("nodes", []))
    evidence_text = "\n".join(f"[{hit.ref}] {hit.body[:300]}" for hit in hits)
    prompt = _DRAFT_PROMPT.format(query=query, actors=actors_text, evidence=evidence_text)

    try:
        text = llm.generate(api_key, prompt, model=model_name or default_model()).strip()
        draft = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except Exception:
        return payload

    valid_refs = {hit.ref for hit in hits}
    known_ids = {actor["id"] for actor in payload["actors"]}

    roles = {
        str(item.get("id")): str(item.get("role"))
        for item in draft.get("actors") or []
        if str(item.get("id")) in known_ids and item.get("role")
    }
    for actor in payload["actors"]:
        if actor["id"] in roles:
            actor["role"] = roles[actor["id"]]

    indicators: list[dict[str, Any]] = []
    for item in draft.get("indicators") or []:
        entity = str(item.get("entity") or "")
        refs = [str(ref).strip("[]") for ref in item.get("evidence") or []]
        refs = [ref for ref in refs if ref in valid_refs]
        if entity not in known_ids or not refs or item.get("value") is None:
            continue
        indicators.append(
            {
                "entity": entity,
                "name": str(item.get("name") or "指标"),
                "value": item.get("value"),
                "unit": str(item.get("unit") or ""),
                "evidence": refs,
                "confidence": str(item.get("confidence") or "medium"),
            }
        )

    if draft.get("narrative"):
        payload["narrative"] = str(draft["narrative"])[:400]
    if draft.get("time_window"):
        payload["time_window"] = str(draft["time_window"])[:60]
    if indicators:
        payload["indicators"] = indicators
    return payload


@dataclass(frozen=True)
class CardMatch:
    card: Card
    score: float
    reason: str


def _bigrams(text: str) -> set[str]:
    """把文本压成二元组集合：中文按字切、英文数字按字符切。"""
    cleaned = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (text or "").lower())
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[index : index + 2] for index in range(len(cleaned) - 1)}


def _containment(needle: set[str], haystack: set[str]) -> float:
    if not needle:
        return 0.0
    return len(needle & haystack) / len(needle)


def match_card(
    query: str,
    cards: Sequence[Card],
    threshold: float = 0.45,
) -> CardMatch | None:
    """按标签 / 参与方 / 年份给查询做卡片匹配。

    不做语义向量：卡片数量是几十张量级，二元组包含度足够稳，而且**可解释**
    （能告诉用户"因为查询里出现了'石油危机'"），这比一个相似度分数更适合审计场景。
    """
    text = (query or "").strip()
    if len(text) < 4:
        return None

    query_grams = _bigrams(text)
    year_match = re.search(r"(?:19|20)\d{2}", text)
    year = year_match.group(0) if year_match else ""

    # 参与方的区分度：只在某一张卡片里出现的实体才算"有信息量"的命中，
    # 否则"美国"这种高频实体会让任何查询都匹配上。
    frequency: dict[str, int] = {}
    for card in cards:
        for actor in card.actors:
            frequency[actor.label] = frequency.get(actor.label, 0) + 1

    best: CardMatch | None = None
    for card in cards:
        label_score = _containment(query_grams, _bigrams(card.label))
        actor_hit = ""
        for actor in card.actors:
            grams = _bigrams(actor.label)
            if not grams or frequency.get(actor.label, 0) > 1:
                continue
            if len(grams & query_grams) / len(grams) >= 0.99:  # 该参与方被查询完整覆盖
                actor_hit = actor.label
                break
        year_bonus = 0.15 if year and year in f"{card.label}{card.time_window}" else 0.0
        score = min(1.0, 0.65 * max(label_score, 1.0 if actor_hit else 0.0) + year_bonus)

        if score < threshold:
            continue
        if best is None or score > best.score:
            reason = f"标题命中「{card.label}」" if label_score >= (1.0 if actor_hit else 0.0) else f"参与方「{actor_hit}」出现在查询中"
            if year_bonus:
                reason += f"，且年份 {year} 一致"
            best = CardMatch(card=card, score=round(score, 2), reason=reason)
    return best


def verify_payload(
    payload: dict[str, Any],
    reviewer: str = "本地审校",
    kb: KnowledgeBase | None = None,
) -> dict[str, Any]:
    """签核：草稿 → verified。严格校验不通过则抛错，绝不带着缺证据的卡片进入计算。"""
    updated = dict(payload)
    updated["status"] = "verified"
    updated["reviewer"] = reviewer
    updated["version"] = int(payload.get("version") or 1) + 1
    updated["updated_at"] = date.today().isoformat()
    errors, _ = validate(updated, kb, strict=True)
    if errors:
        raise ValueError("；".join(errors))
    return updated
