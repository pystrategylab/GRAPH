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

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
#: 按 (卡片绝对路径, mtime_ns, size, kb签名) 缓存已解析并校验好的 Card 对象。
_CARD_CACHE: dict[tuple[str, int, int, Any], Card] = {}


def clear_card_cache() -> None:
    """清空卡片内存缓存（保存或删除卡片时自动调用）。"""
    _CARD_CACHE.clear()


def _kb_cache_sig(kb: KnowledgeBase | None) -> Any:
    if kb is None:
        return None
    kb_path = getattr(kb, "path", None)
    if not kb_path:
        return id(kb)
    try:
        st = Path(kb_path).stat()
        return (str(Path(kb_path).resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(kb_path), -1, -1)

from . import derive, profiles
from .geo_points import SITE_KINDS
from .kb import Hit, KnowledgeBase
from .profiles import Profile

CARDS_DIR = Path(__file__).resolve().parents[1] / "cards"

from .card_validation import (
    REQUIRED_FIELDS,
    VALID_STATUS,
    VALID_PROFILES,
    _S_REF,
    _E_REF,
    _KEY,
    BUFFER_KINDS,
    _BUFFER_INPUT_REQUIRED,
    SHOCK_TYPES,
    REASONED_FIELDS,
    SIGNOFF_LEVELS,
    REASONED_BASES,
    SETTLEMENT_STATES,
    CARD_LEVEL_FIELDS,
    PHENOMENON_TYPES,
    INSTRUMENTS,
    ASSUMPTION_STATUSES,
    PRICE_SHOCK_CALIBERS,
    SHARE_CALIBERS,
    COST_CALIBERS,
    COST_CALIBER_BIAS,
    SELF_SUFFICIENCY_CALIBERS,
    _check_evidence,
    validate,
)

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
    #: 阵营一致度（0-1）：None = 不指定，交给 `data/alignment.yaml` 的条约表；
    #: 显式值优先——因为它能表达「条约存在、但这条具体补给线不通」这种情形。
    align: float | None = None
    #: 这条补给线上是否**存在禁运**：None = 交给国家的制裁表判断。
    #:
    #: 为什么边上要能直接写（2026-11-22）：国家对查表回答的是「A 国与 B 国之间
    #: 有没有制裁」，而替代边真正要问的是「**承接方**能不能把货卖出去」。
    #: 2022 欧洲能源卡里，俄受损 → 美/挪/卡承接缺口：查 (RUS, NOR) 得到的是
    #: 「俄挪之间有没有制裁」，与「挪威能不能卖气」不是同一个问题。
    #: 填 true 会把承接方一起拦掉，填 false 又读成「俄美无禁令」——两边都错，
    #: 只能让边自己说清。
    embargo: bool | None = None
    #: 仅用于 ``type: demand_loss`` 定向反向需求回流边：出口/需求暴露占比 (0-1) 与年出口额（十亿美元，可选）
    share: float | None = None
    export_revenue_usd_bn: float | None = None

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
        if self.align is not None:
            payload["align"] = self.align
        if self.embargo is not None:
            payload["embargo"] = self.embargo
        if self.share is not None:
            payload["share"] = self.share
        if self.export_revenue_usd_bn is not None:
            payload["export_revenue_usd_bn"] = self.export_revenue_usd_bn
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
    #: 金融/汇率/次级清算冲击：{rate_hike_bps, fx_depreciation, capital_flight_intensity, swift_freeze, targeted_actors, basis}
    financial_shock: dict[str, Any] = field(default_factory=dict)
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
    #: 现象类别（历史同构的分组键，见 ``PHENOMENON_TYPES``）。
    #: 情景卡（无 ground_truth 的 2026_* 卡）留空是正常的：它们不是史料。
    phenomenon: str = ""
    #: 政策工具（见 ``INSTRUMENTS``）。留空表示未标注，同构沿用 ``shock_type`` 旧逻辑。
    instrument: str = ""
    #: 轻量主题分类标签（地缘博弈 / 宏观金融 / 社会议题），留空由 ``card_topic()`` 自动归类。
    topic: str = ""
    #: 一张卡可以同时属于多个工具（2026-12-06）：``instrument`` 是主工具，
    #: 用于它自己的检索；本元组是「也属于」。例：小麦禁令 = price_shock + export_control。
    instruments: tuple[str, ...] = ()
    #: 事实基准日期（ISO）。情景卡填「最后一次核对事实」的日期；史料卡可留空。
    as_of: str = ""
    #: 假设与当前事实的关系（见 ``ASSUMPTION_STATUSES``）。默认 fact。
    assumption_status: str = "fact"
    #: ``as_of`` 超过这么多天，``fact_gate`` 报「事实基准过期」。
    stale_after_days: int = 90
    #: 出口收入卫星账（2026-12-13）：不进入级联，只在推演后按
    #: 「源国受损 × 目标国出口暴露」算一笔独立损失。字段：
    #: source / target / share / export_revenue_usd_bn / note。
    export_loss: tuple[dict[str, Any], ...] = ()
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
            5. 有边显式声明 market_access / tech_substitution → access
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
        if "market_access" in declared or "tech_substitution" in declared:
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
        if profile_key in self.profile_keys:
            return True
        # 地缘版（geo）与宏观版（macro）共享同一套国家尺度内核（country_scale=True），
        # 统一复用全部国家级卡池，避免老卡只写 profile: macro 时在地缘版中不可见。
        if profile_key in ("geo", "macro") and any(k in ("geo", "macro") for k in self.profile_keys):
            return True
        return False

    @property
    def verified(self) -> bool:
        return self.status == "verified"

    @property
    def usable(self) -> bool:
        """能否进入计算（载入沙盘 / 回测）。"""
        return self.status in ("verified", "stale") and not self.errors

    @property
    def signoff(self) -> str:
        """签核等级：``human`` / ``experimental``。

        缺省 ``human`` 是**兼容性承诺**，不是偷懒：2026-12-05 之前签核的 20 张卡
        没有这个字段，它们都是人工审过的；给它们一个 ``experimental`` 默认值
        等于把真核过的和批量签的混成一类，那比没有这个字段更糟。
        """
        return str((self.calibration or {}).get("signoff") or "human")

    @property
    def experimentally_signed(self) -> bool:
        """是否为实验性签核（承重字段未逐项查证）。"""
        return self.signoff == "experimental"

    @property
    def pivotal(self) -> tuple[str, ...]:
        """**承重字段**：±30% 扰动后会改变受损前三集合的字段。

        由 ``run_signoff_kit.py --record`` 登记进 ``calibration.pivotal``。
        不在这里现算，因为那要跑上百次仿真；登记一次即可，且登记本身就是
        "我知道它承重"的书面确认。

        空元组有两种意思，**必须分开**，靠 key 在不在来分辨：

          ``pivotal`` 键缺失      ⇒ 还没测（``settlement`` 报 ``unregistered``）
          ``pivotal: []``         ⇒ 测过了，承重字段为 0（``settled``，无事可结项）

        2026-12-05 踩过：原来用真值判断，于是"测了、承重 0"的 11 张卡
        全被报成"未登记"，看起来像漏测。测出零和没测过是两件事——
        前者是个结论（这张卡的结论不依赖任何判断值），后者是个待办。
        """
        return tuple(str(name) for name in ((self.calibration or {}).get("pivotal") or ()))

    @property
    def attributed_fields(self) -> set[str]:
        """**整列有交代**的字段。

        四种交代，强度不同但都算"说过它从哪来"：

          ``sourced``            整列都有出处
          ``card_level_sourced`` 卡片级参数（如 ``price_shock.multiple``）有出处
          ``reasoned``           整列都有论证（确认查不到的）
          ``node_sourced``       **所有承载该字段的节点**都各自有出处

        最后一条为什么要求"全部承载节点"（2026-12-05 修）：只核了 3 个国家的
        ``stock_days``，若让整列算作已交代，未核的 5 个国家就搭了便车——
        而那正是 1990 卡把韩国排错、却一路放行的原因。**部分核可以记，不能算结项。**

        ``card_level_sourced`` 之前漏了算（2026-12-05 同一天修）：1972 与 2012 两张卡的
        ``price_shock.multiple`` 早就联网核对过并登记在案，却仍被报成"未归属"——
        账记在 A 处、判据查 B 处，于是真正做完的工作在报告里消失了。
        """
        calibration = self.calibration or {}
        out = {str(name) for name in calibration.get("sourced") or ()}
        out |= {str(name) for name in calibration.get("card_level_sourced") or ()}
        out |= {str(name) for name in calibration.get("reasoned") or ()}

        node_sourced = calibration.get("node_sourced") or {}
        if isinstance(node_sourced, dict) and node_sourced:
            carriers: dict[str, set[str]] = {}
            for actor in self.actors:
                for name in actor.attrs:
                    carriers.setdefault(str(name), set()).add(actor.id)
            covered: dict[str, set[str]] = {}
            for node_id, names in node_sourced.items():
                for name in names or ():
                    covered.setdefault(str(name), set()).add(str(node_id))
            for name, nodes in covered.items():
                holding = carriers.get(name) or set()
                if holding and holding <= nodes:
                    out.add(name)
        return out

    @property
    def pivotal_unattributed(self) -> tuple[str, ...]:
        """承重但**仍无交代**的字段。非空 ⇒ 这张卡的结论随时可能因它而变。"""
        known = self.attributed_fields
        return tuple(name for name in self.pivotal if name not in known)

    @property
    def settlement(self) -> str:
        """结项状态，取值见 ``SETTLEMENT_STATES``。

        这是"experimental + reasoned"能否当**终态**的机器判据：
        ``settled`` 意味着每个会改变结论的数字都有交代（查到了，或说清了为什么查不到）。
        """
        if self.status == "draft":
            return "draft"
        if self.signoff == "human":
            return "human"
        if "pivotal" not in (self.calibration or {}):
            return "unregistered"
        return "open" if self.pivotal_unattributed else "settled"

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
        if self.financial_shock:
            payload["financial_shock"] = dict(self.financial_shock)
        if self.regulatory_cost:
            payload["regulatory_cost"] = dict(self.regulatory_cost)
        if self.geo:
            payload["geo"] = dict(self.geo)
        if self.shock_type:
            payload["shock_type"] = self.shock_type
        if self.phenomenon:
            payload["phenomenon"] = self.phenomenon
        if self.instrument:
            payload["instrument"] = self.instrument
        if len(self.instruments) > 1:
            payload["instruments"] = list(self.instruments)
        if self.as_of:
            payload["as_of"] = self.as_of
        if self.topic:
            payload["topic"] = self.topic
        if self.assumption_status != "fact":
            payload["assumption_status"] = self.assumption_status
        if self.stale_after_days != 90:
            payload["stale_after_days"] = self.stale_after_days
        if self.export_loss:
            payload["export_loss"] = [dict(item) for item in self.export_loss]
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


CARD_TOPICS: tuple[str, ...] = ("地缘博弈", "宏观金融", "社会议题")

_SOCIAL_KEYWORDS_EN = (
    "labor",
    "employment",
    "pension",
    "demographic",
    "social",
)
_SOCIAL_KEYWORDS_ZH = (
    "就业",
    "失业",
    "养老",
    "社保",
    "生育",
    "民生",
    "消费结构",
    "灵活就业",
)
_GEO_KEYWORDS = (
    "suez",
    "hormuz",
    "red_sea",
    "ukraine",
    "russia",
    "taiwan",
    "huawei",
    "chip",
    "rare_earth",
    "s6088",
    "bis_",
    "iran",
    "gulf_war",
    "embargo",
    "war",
    "sanction",
    "conflict",
    "semiconductor",
    "cocom",
    "opec",
    "oil_crisis",
    "nord_stream",
    "海峡",
    "制裁",
    "禁运",
    "出口管制",
    "实体清单",
    "稀土",
    "芯片",
    "冷战",
    "冲突",
)


def card_topic(card: Card) -> str:
    """将国家/宏观尺度卡片归入「地缘博弈 / 宏观金融 / 社会议题」三大主题之一。"""
    if card.topic in CARD_TOPICS:
        return card.topic
    haystack = f"{card.key} {card.label}".lower()
    en_tokens = set(re.findall(r"[a-z]+", haystack))
    if any(k in en_tokens for k in _SOCIAL_KEYWORDS_EN) or any(
        k in haystack for k in _SOCIAL_KEYWORDS_ZH
    ):
        return "社会议题"
    if (
        card.instrument in ("export_control", "sanction", "blockade", "trade_restriction")
        or card.phenomenon == "航运通道"
        or any(k in haystack for k in _GEO_KEYWORDS)
    ):
        return "地缘博弈"
    return "宏观金融"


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
            #: 阵营一致度：None = 不在卡片里指定，交给 data/alignment.yaml 的条约表。
            #: 卡片显式值优先，因为它能表达「条约存在但这条具体补给线不通」这种情形。
            align=(
                float(raw["align"]) if raw.get("align") is not None else None
            ),
            embargo=(
                bool(raw["embargo"]) if raw.get("embargo") is not None else None
            ),
            share=(
                float(raw["share"]) if raw.get("share") is not None else None
            ),
            export_revenue_usd_bn=(
                float(raw["export_revenue_usd_bn"])
                if raw.get("export_revenue_usd_bn") is not None
                else None
            ),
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
        financial_shock=dict(payload.get("financial_shock") or {}),
        regulatory_cost=dict(payload.get("regulatory_cost") or {}),
        geo=dict(payload.get("geo") or {}),
        shock_type=str(payload.get("shock_type") or ""),
        phenomenon=str(payload.get("phenomenon") or ""),
        instrument=str(payload.get("instrument") or ""),
        topic=str(payload.get("topic") or ""),
        instruments=tuple(
            str(item) for item in (payload.get("instruments") or []) if str(item).strip()
        ),
        as_of=str(payload.get("as_of") or ""),
        assumption_status=str(payload.get("assumption_status") or "fact"),
        stale_after_days=int(payload.get("stale_after_days") or 90),
        export_loss=tuple(
            dict(item)
            for item in (payload.get("export_loss") or [])
            if isinstance(item, dict)
        ),
        path=path,
        errors=errors,
        warnings=warnings,
    )


def load_card(path: str | Path, kb: KnowledgeBase | None = None) -> Card:
    file_path = Path(path)
    cache_key: tuple[str, int, int, Any] | None = None
    try:
        st = file_path.stat()
        cache_key = (str(file_path.resolve()), st.st_mtime_ns, st.st_size, _kb_cache_sig(kb))
        cached = _CARD_CACHE.get(cache_key)
        if cached is not None:
            return cached
    except OSError:
        cache_key = None
    payload = yaml.load(file_path.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
    strict = str(payload.get("status") or "draft") != "draft"
    errors, warnings = validate(payload, kb, strict=strict)
    card = _card_from_payload(payload, file_path, tuple(errors), tuple(warnings))
    if cache_key is not None:
        if len(_CARD_CACHE) > 512:
            _CARD_CACHE.clear()
        _CARD_CACHE[cache_key] = card
    return card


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
    clear_card_cache()
    return path


# ==========================================
# 编译为引擎输入
# ==========================================
def _default_kind(profile_key: str) -> str:
    """档案对应的默认实体类型。

    geo / macro 的节点是**国家与组织**（state），micro 的节点是**企业**（firm）。
    卡片显式写 ``kind`` 时以卡片为准——例如 2026 数据中心那两张卡里，
    即便挂在 macro 档案下，业主与设备商仍是企业。
    """
    return "firm" if profile_key == "micro" else "state"


def price_scope(card: Card) -> dict[str, Any]:
    """价格通道的国别排序**在哪些节点上有支撑**。

    为什么要有这个函数（2026-12-05）：``commodity_import_share`` 决定价格通道的
    国别次序（``transmission.settle_prices`` 明文），而抽验显示它被按「占贸易额」
    填高了 1.5—8 倍。库里 114 个节点里只有 3 个交出了发票（账单金额 + GDP），
    其余全是手填比值。

    于是必须回答一个此前没有被回答的问题：**这张卡的价格排序，是在多大范围上
    成立的？** 在没有发票的节点上，「谁第二」只是两个估计值相减，不该被引用。

    返回：
      ``mode``
        ``na``      非价格型卡，价格通道不参与排序；
        ``full``    每个被判排序的节点都有发票支撑；
        ``partial`` 部分有（``eligible`` 可引用，``unbacked`` 不可）；
        ``none``    一个都没有——本卡的价格排序整体不可引用。
      ``eligible`` / ``unbacked``  节点 id 列表，供判据层限制名次范围。
    """
    if card.impact_kind != "price":
        return {"mode": "na", "eligible": [], "unbacked": [], "note": ""}

    eligible: list[str] = []
    unbacked: list[str] = []
    for actor in card.actors:
        if actor.id == card.epicenter:
            continue  # 震中是冲击源，不参与受害者排序
        hand = float(actor.attrs.get("commodity_import_share") or 0)
        bill = float(actor.attrs.get("commodity_import_usd_bn") or 0)
        gdp = float(actor.attrs.get("gdp_usd_tn") or 0)
        if bill > 0 and gdp > 0:
            eligible.append(actor.id)
        elif hand > 0:
            unbacked.append(actor.id)

    if unbacked and eligible:
        mode, note = "partial", (
            f"价格排序只对 {len(eligible)} 个有账单的节点成立（"
            + "、".join(eligible)
            + "）；"
            + f"其余 {len(unbacked)} 个节点是手填比值，其间名次不可引用"
        )
    elif unbacked:
        mode, note = "none", "本卡没有任何节点交出账单：价格通道的国别排序整体不可引用"
    else:
        mode, note = "full", ""
    return {"mode": mode, "eligible": eligible, "unbacked": unbacked, "note": note}


def fact_gate(card: Card, today: date | None = None) -> list[str]:
    """这张卡的结论能不能当**当前事实**读。

    为什么要有这一层（2026-12-09 实战）：卡片可以跑出很漂亮的名次，但它的假设
    可能已被事实否定（稀土已暂停、CBAM 已改成 2028 扩围），或者只是情景假设。
    判据层此前只看「参照组稳不稳/极差够不够」，不看「这张卡还是不是当前事实」。

    返回的每条都是人话，``run_verdict`` 直接印在开头；空列表 = 没有事实闸拦截。
    证据缺口的统计只对草稿/情景/反事实卡做，避免历史卡被噪声淹没。
    """
    warnings: list[str] = []
    status = card.assumption_status or "fact"
    if status == "counterfactual":
        warnings.append(
            "反事实假设：与当前事实相反，结论只回答「若假设成立」，不得当事实引用"
        )
    elif status == "scenario":
        warnings.append("情景假设：不是事实预测；名次只回答「若假设成立」")

    if card.status == "draft":
        warnings.append("草稿卡：未签核，名次不得当结论")

    if card.as_of:
        try:
            base = date.fromisoformat(card.as_of)
        except ValueError:
            base = None
        if base is not None:
            current = today or date.today()
            age = (current - base).days
            if age < 0:
                warnings.append(f"事实基准 as_of={card.as_of} 在未来，日期有误")
            elif age > card.stale_after_days:
                warnings.append(
                    f"事实基准 as_of={card.as_of}，已过期 {age} 天"
                    f"（阈值 {card.stale_after_days}）"
                )

    if card.status == "draft" or status in {"scenario", "counterfactual"}:
        missing_actors = sum(1 for actor in card.actors if not actor.evidence)
        missing_relations = sum(1 for relation in card.relations if not relation.evidence)
        if missing_actors or missing_relations:
            warnings.append(
                f"证据缺口：{missing_actors} 个节点、{missing_relations} 条关系缺 evidence"
            )
    return warnings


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
        #: 商品进口占比由**发票派生**（2026-12-05）：卡上填账单金额 + GDP，
        #: 比值现算并记进 derivations。
        #:
        #: 覆盖手填值是刻意的：手填比值等于让读者相信一个没有分子的数，
        #: 而 2026-12-05 抽验发现它被系统性地按「占贸易额」填高 1.5—8 倍。
        #: 两者并存且冲突时由 ``validate`` 报错，不在运行时静默选一个。
        resolved_share = derive.commodity_share(attrs)
        if resolved_share is not None:
            attrs["commodity_import_share"] = resolved_share.value
            derivations.append(
                resolved_share.record(actor.id, "commodity_import_share", digits=4)
            )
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
            #: 实体类型（2026-11-22）：state / firm / org。
            #: 为什么需要它：`align`（阵营一致度）只对国家间补给线有意义——
            #: 同一辖区内的企业转单（SOX 的 SMALL→BIG4、REACH 的 SPEC_SME→CRO）
            #: 没有"阵营"可言。没有这个字段时，审计只能把 57 条替代边里的 55 条
            #: 一律记成"缺省 1.0"，把"不适用"和"没查到"混成同一堆。
            #: 卡片可显式写 `kind:`；不写则按档案默认（geo/macro=state、micro=firm）。
            "kind": str(attrs.get("kind") or _default_kind(target.key)),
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
        # 透传财报基线与血统派生元数据，供财务可核算影响账本与参数客观率审计直接调用
        for fin_k in (
            "annual_revenue_usd_bn",
            "revenue_usd_bn",
            "cogs_usd_bn",
            "gross_margin",
            "depreciation_usd_bn",
            "fixed_opex_usd_bn",
            "total_assets_usd_bn",
            "total_equity_usd_bn",
            "inventory_usd_bn",
            "cash_usd_bn",
            "daily_opex_usd_bn",
            "gdp_usd_tn",
            "reserves_usd_bn",
            "monthly_import_usd_bn",
            "stock_days",
            "export_markets",
            "export_to_shock_share",
            "transit_import_share",
        ):
            if fin_k in attrs and attrs[fin_k] not in (None, "") and fin_k not in node:
                try:
                    node[fin_k] = float(attrs[fin_k])
                except (TypeError, ValueError):
                    pass
        if actor.role:
            node["role"] = actor.role
        if actor.confidence:
            node["confidence"] = actor.confidence
        if attrs.get("self_sufficiency_caliber"):
            node["self_sufficiency_caliber"] = str(attrs["self_sufficiency_caliber"])
        if isinstance(attrs.get("_derived_fields"), (list, tuple)):
            node["_derived_fields"] = list(attrs["_derived_fields"])
        nodes.append(node)
    edges: list[dict[str, Any]] = []
    feedback_edges: list[dict[str, Any]] = []
    for relation in card.relations:
        if relation.type == "demand_loss":
            fb_edge: dict[str, Any] = {
                "source": relation.source,
                "target": relation.target,
                "weight": relation.weight,
                "type": "demand_loss",
            }
            if relation.share is not None:
                fb_edge["share"] = relation.share
            if relation.export_revenue_usd_bn is not None:
                fb_edge["export_revenue_usd_bn"] = relation.export_revenue_usd_bn
            if relation.note:
                fb_edge["note"] = relation.note
            feedback_edges.append(fb_edge)
            continue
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
        #: 阵营一致度只在卡片**显式**写时才透传——不写就交给
        #: `data/alignment.yaml` 的条约表（engine.edge_alignment 的两级回落）。
        #: 这里若填默认 1.0，「条约表」这一层就永远轮不到，等于把刚做的来源层废掉。
        if relation.align is not None:
            edge["align"] = relation.align
        if relation.embargo is not None:
            edge["embargo"] = relation.embargo
        edges.append(edge)
    result: dict[str, Any] = {"nodes": nodes, "edges": edges, "derivations": derivations}
    if feedback_edges:
        result["feedback_edges"] = feedback_edges
    if card.export_loss:
        result["export_loss"] = [dict(item) for item in card.export_loss]
    if card.epicenter_rent:
        result["epicenter_rent"] = dict(card.epicenter_rent)
    if card.power_anchor:
        result["power_anchor"] = dict(card.power_anchor)
    if card.price_shock:
        result["price_shock"] = dict(card.price_shock)
    if card.financial_shock:
        result["financial_shock"] = dict(card.financial_shock)
    return result


def as_sandbox_data(card: Card, profile: Profile | None = None) -> dict[str, Any]:
    """载入沙盘时使用的完整数据（含来源溯源）。"""
    data = compile_graph(card, profile)
    # 地理信息随数据一起走：沙盘地图要画站点/航线，而这两样不在图谱里
    # （图谱只有节点与边）。不塞进来，界面就只能回头去读卡片文件，等于把
    # 「数据从哪来」这件事拆成两条路径。
    if card.geo:
        data["geo"] = dict(card.geo)
    if card.calibration:
        data["calibration"] = dict(card.calibration)
    if card.export_loss:
        data["export_loss"] = [dict(x) for x in card.export_loss]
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
        #: 现象类别同样随数据走：判据的第二道闸（历史参照组）要按它分组。
        #: 与 impact_kind 同一条理由——让界面回头去读卡片文件，等于把
        #: 「分组从哪来」拆成两条路径，而两条路径迟早会分叉。
        "phenomenon": card.phenomenon,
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
    *,
    signoff: str = "human",
    note: str = "",
) -> dict[str, Any]:
    """签核：草稿 → verified。严格校验不通过则抛错，绝不带着缺证据的卡片进入计算。

    ``signoff`` 记**签核等级**，不是装饰（2026-12-05 加）：

      ``human``        逐项查证（或经领域专家论证）后签发
      ``experimental`` 在**明确授权**下批量签发，承重字段未逐项查证

    为什么必须区分：``validate`` 只查「引用格式是否合法」，不查「被引用的文献是否
    支持这个数」——后者无法自动化。于是一张所有数值都是判断值的卡，技术上能通过
    ``strict=True``。如果不留下等级标记，"签过"这个词就在库里失去了含义，
    而 ``reports/cards_todo.md`` / ``run_signoff_kit.py`` 也就成了装饰品。

    标记落在 ``calibration.signoff``，机器可筛：将来要重核时，
    ``grep signoff: experimental`` 就能把这一批全部捞出来。
    """
    if signoff not in SIGNOFF_LEVELS:
        raise ValueError(f"signoff 只能是 {'/'.join(SIGNOFF_LEVELS)} 之一，收到 {signoff}")
    updated = dict(payload)
    updated["status"] = "verified"
    updated["reviewer"] = reviewer
    updated["version"] = int(payload.get("version") or 1) + 1
    updated["updated_at"] = date.today().isoformat()
    calibration = dict(updated.get("calibration") or {})
    calibration["signoff"] = signoff
    if note:
        calibration["signoff_note"] = note
    updated["calibration"] = calibration
    errors, _ = validate(updated, kb, strict=True)
    if errors:
        raise ValueError("；".join(errors))
    return updated
