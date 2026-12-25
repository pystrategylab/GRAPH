"""业务档案（Profile）：把原先三份 90% 重复的脚本收敛为配置差异。

一个 Profile 描述「某一类推演业务」的全部可变部分：
    - 节点/边字段的语义与取值范围（同时驱动 LLM Schema、侧栏编辑器、悬浮提示）
    - 关系类型 → 颜色/虚线（驱动可视化）
    - 传导模型（simple 固定概率 / economic 计量公式）
    - 提示词与参谋人格
    - 界面文案

新增业务（如「产业链战争」「舆情传播」）只需新增一个 Profile，不用复制任何逻辑。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal

from . import derive, prompts

FieldType = Literal["int", "float"]


@dataclass(frozen=True)
class NodeField:
    """节点上的扩展数值属性（power 之外的领域参数）。

    参数四要素：名称、量纲（哪一类量）、单位（用哪把尺子）、取值范围。
    量纲用简记：``1`` 表示无量纲，``T`` 表示时间，``1/T`` 表示频率/波动率。
    没有量纲与单位的字段不允许进公式——这是避免"22 分代表 22 天还是 22%"的关键。
    """

    name: str
    type: FieldType
    description: str  # 给 LLM 看的语义
    tooltip: str  # 给用户看的短标签
    default: float
    slider_min: float
    slider_max: float
    slider_step: float
    unit: str = ""  # 单位，如 "天"、"倍"、"1/年"
    dimension: str = ""  # 量纲简记，如 "T"、"1"、"1/T"
    aliases: tuple[str, ...] = ()  # 旧卡片里的字段名，读取时兜底
    derived_by: str = ""  # 派生公式名（见 derive.py），非空时优先计算而非读取
    inputs: tuple[str, ...] = ()  # 派生所需的输入字段

    def read(self, attrs: dict) -> float:
        """按新名 → 别名 → 默认值 的顺序取值。"""
        if self.name in attrs and attrs[self.name] is not None:
            return attrs[self.name]
        for alias in self.aliases:
            if alias in attrs and attrs[alias] is not None:
                return attrs[alias]
        return self.default

    def resolve(self, attrs: dict) -> tuple[float, derive.Derived | None]:
        """返回 (取值, 派生记录)。有可用输入时按公式计算，否则回落声明值。"""
        if self.derived_by:
            computed = derive.compute(self.derived_by, attrs)
            if computed is not None:
                return computed.value, computed
        return float(self.read(attrs)), None


@dataclass(frozen=True)
class RelationStyle:
    """关系类型 → 视觉编码与传导极性。

    ``polarity = 1``  ：损害沿边传导（依赖、对抗）。
    ``polarity = -1`` ：**替代关系**——一方受创时，另一方因订单/份额转移而受益。
    这是「受益方无法表达」的解法：不是给模型加好感，而是承认结构上存在替代。
    """

    key: str
    label: str
    color: str
    dashes: bool | tuple[int, ...] = False
    polarity: int = 1


@dataclass(frozen=True)
class Profile:
    key: str
    page_title: str
    standby_title: str
    standby_hint: str
    collector_header: str
    search_button: str
    query_label: str
    default_query: str

    # —— 情报采集形态 ——
    default_time_window: str = "最新实时"
    has_grounding: bool = False  # 是否挂 Google Search grounding
    supports_time_window: bool = False  # 是否提供「历史回溯」时间锚定
    needs_financial_stub: bool = False  # 是否先抓取财报原始情报再交给 LLM 提纯

    # —— 数据契约 ——
    node_fields: tuple[NodeField, ...] = ()
    relations: tuple[RelationStyle, ...] = ()
    group_label: str = "阵营"
    id_desc: str = "实体的英文简写"
    label_desc: str = "实体的中文名称"
    power_desc: str = "综合实力评分 (1-100)"
    weight_desc: str = "关系权重 (1-10)"
    intent_desc: str = "阵营分类标识（使用数字 1,2,3... 区分不同利益集团）"
    summary_desc: str = "深度审计摘要（100-200 字）"

    # —— 传导模型 ——
    transmission: str = "economic"
    #: 一个仿真步长代表的天数（时间尺度）。365 表示「一步 = 一年」。
    step_days: int = 365
    #: 节点是不是**国家/地区**尺度。只影响一件事：``asset_multiplier``（权益乘数）
    #: 是否参与敞口计算。权益乘数只在企业尺度有定义，国家没有「净资产」，
    #: 卡里给国家填的 2.2–2.6 全是估的（真实宏观杠杆率日本最高约 400%，卡上最低），
    #: 却曾经直接决定 2026 霍尔木兹案例的头名。国家对进口冲击的脆弱性改由
    #: 两条能量出来的约束承担：库存天数 + 外储覆盖月数（``binding_import``）。
    country_scale: bool = False
    #: 关系类型 → 缓冲口径（physical 实物库存 / import_cover 外储覆盖 / cash_runway 现金跑道）
    buffer_policy: tuple[tuple[str, str], ...] = ()

    def relation_polarity(self, edge_type: str) -> int:
        """关系类型的传导极性：1 = 传损害，-1 = 替代转单（受益）。"""
        for style in self.relations:
            if style.key == edge_type:
                return style.polarity
        return 1

    def buffer_kind(self, edge_type: str) -> str:
        """按关系类型选缓冲口径；未配置时退回该档案的默认派生口径。"""
        for relation, kind in self.buffer_policy:
            if relation == edge_type:
                return kind
        for item in self.node_fields:
            if item.derived_by:
                return item.derived_by
        return "physical"

    # —— 情报源 ——
    supports_gdelt: bool = False
    gdelt_watchlist: str = "USA,CHN,RUS,UKR,ISR,IRN,TWN,JPN,KOR,DEU,FRA,GBR,IND,SAU"

    # —— 界面文案 ——
    power_label: str = "实力评估"
    weight_label: str = "关系强度"
    hub_label: str = "枢纽指数"
    audit_title: str = "📊 战略审计洞察报告"
    chat_header: str = "🤖 璇玑 (Xuanji) 引导中枢"
    chat_placeholder: str = "向璇玑提问..."
    chat_welcome: str = "您好，我是璇玑 (Xuanji) 战略参谋。请下达分析指令。"
    advisor_rules: str = ""
    prompt_builder: Callable[["Profile", str, str, str], str] = prompts.geopolitics


#: 权益乘数：两个档案共用的脆弱性杠杆
_ASSET_MULTIPLIER = NodeField(
    name="asset_multiplier",
    type="float",
    description="权益乘数 = 总资产/净资产（倍，1.0-6.0）。1.0 表示无负债，越高越脆弱。",
    tooltip="权益乘数",
    default=1.8,
    slider_min=1.0,
    slider_max=6.0,
    slider_step=0.1,
    unit="倍",
    dimension="1",
    aliases=("leverage",),
)

#: 年化波动率
_VOLATILITY = NodeField(
    name="volatility",
    type="float",
    description="年化波动率（1/年，0.05-1.0）。0.3 表示年化 30% 的波动。",
    tooltip="年化波动率",
    default=0.25,
    slider_min=0.05,
    slider_max=1.0,
    slider_step=0.05,
    unit="1/年",
    dimension="1/T",
)

#: 储备天数：最直接的观测口径（IEA 战略储备、企业库存周转天数）
_STOCK_DAYS = NodeField(
    name="stock_days",
    type="int",
    description="可直接观测的储备/库存天数（天）。有真实数据就填，没有填 0。",
    tooltip="储备天数（观测）",
    default=0,
    slider_min=0,
    slider_max=365,
    slider_step=5,
    unit="天",
    dimension="T",
)

#: 该冲击通道占本国**总进口**的比例——``stock_days`` 的**分母修正项**。
#:
#: 库里所有缓冲天数都以「**全部**净进口」为分母，但一次断供通常只打断其中一条通道。
#: 2026 霍尔木兹的实况：日本约九成原油经此海峡，美国不到 5%。同一个「45 天库存」，
#: 对前者是「快见底」，对后者是「这条通道断几年都不影响我」。
#:
#:     有效覆盖天数 = stock_days ÷ transit_import_share
#:
#: ★★ **这是正确性修正，不是分辨率修正**——2026-11-14 实测（`_probe_transit3.py`）：
#: 霍尔木兹卡上六国填了这个字段后，``expectation`` 模型里只有中国动（1.00 → 0.70），
#: 美德日韩印**一位不动**；``economic`` 模型里中国 −0.32、其余 ≤0.02。
#: 原因不是修正没生效，而是**这张卡的物理通道本来就没通电**：库存 74–208 天对
#: 6 步冲击的 ``hit``（≈0.01 年流量）是几十倍，缓冲从不 binding（细节见卡片 notes）。
#: ⇒ 不要把这一条记成「解决了排名问题」，它只是把分母改对了。
#:
#: ★☆ 默认 **1.0（＝全部进口都走这条道）**，与 ``domestic_pass_through`` 同一个理由：
#: 没填这一列的案例读数一个字都不变。但 1.0 在语义上是**保守假设**，不是事实——
#: 所以 ``run_channel_audit.py`` 会把「仍是 1.0 且用得上库存」的节点单列成待补清单。
#:
#: ★★ 这是**卡片级**字段，不是国家属性：一张卡一个冲击，同一个国家在别的卡里
#: 走的是另一条通道（日韩半导体材料管制走的是日本对韩出口，不是霍尔木兹）。
#: 不要把它当「该国通用进口来源结构」抄进别的卡。
#:
#: ★★★ 只作用于 ``physical``（以及继承它的 ``binding_import`` 物理分支）。
#: ``import_cover`` 的分母是**全部**进口账单，通道断了账单照付，所以不做折减——
#: 对金融分支也除以这个数，等于说「只买一半的油就只要付一半的钱」，是错的。
_TRANSIT_IMPORT_SHARE = NodeField(
    name="transit_import_share",
    type="float",
    description="该冲击通道占本国总进口的比例（0-1）。日本约九成原油经霍尔木兹就填 0.90，"
                "美国不到 5% 填 0.04。库存对这条通道的有效覆盖 = 库存天数 ÷ 该比例。"
                "不填按 1.0（全部进口都走这条道，保守）处理，旧案例读数不变。",
    tooltip="经该通道的进口占比",
    default=1.0,
    slider_min=0.01,
    slider_max=1.0,
    slider_step=0.01,
    unit="ratio",
    dimension="1",
)

#: 国家口径的两个输入：外储与月度进口额
_RESERVES = NodeField(
    name="reserves_usd_bn",
    type="float",
    description="外汇储备（十亿美元）。填 0 表示不采用外储口径。",
    tooltip="外汇储备",
    default=0.0,
    slider_min=0.0,
    slider_max=4000.0,
    slider_step=10.0,
    unit="十亿美元",
    dimension="USD",
)

_MONTHLY_IMPORT = NodeField(
    name="monthly_import_usd_bn",
    type="float",
    description="月度进口额（十亿美元/月）。用于计算外储覆盖进口的天数。",
    tooltip="月度进口额",
    default=0.0,
    slider_min=0.0,
    slider_max=500.0,
    slider_step=1.0,
    unit="十亿美元/月",
    dimension="USD/T",
)

#: 再出口：转口经济体（荷兰、新加坡）用它把毛进口折成净进口
_MONTHLY_RE_EXPORT = NodeField(
    name="monthly_re_export_usd_bn",
    type="float",
    description="月度再出口额（十亿美元/月）。转口经济体必填，其余填 0。",
    tooltip="月度再出口额",
    default=0.0,
    slider_min=0.0,
    slider_max=500.0,
    slider_step=1.0,
    unit="十亿美元/月",
    dimension="USD/T",
)

#: 企业口径的两个输入：现金与日均运营支出
_CASH = NodeField(
    name="cash_usd_bn",
    type="float",
    description="现金及等价物（十亿美元）。填 0 表示不采用现金跑道口径。",
    tooltip="现金",
    default=0.0,
    slider_min=0.0,
    slider_max=500.0,
    slider_step=1.0,
    unit="十亿美元",
    dimension="USD",
)

_DAILY_OPEX = NodeField(
    name="daily_opex_usd_bn",
    type="float",
    description="日均运营支出（十亿美元/天）。用于计算现金跑道天数。",
    tooltip="日均运营支出",
    default=0.0,
    slider_min=0.0,
    slider_max=20.0,
    slider_step=0.1,
    unit="十亿美元/天",
    dimension="USD/T",
)


#: 控制力：能对别人造成多大伤害（打击强度），与「体量」是两回事
_CONTROL = NodeField(
    name="control",
    type="int",
    description="控制力指数（1-100）= 100 × 该实体对关键环节的供给份额。"
                "例如车规 MCU 占 30% 就填 30；不掌握卡口则与 power 相同。",
    tooltip="控制力（打击强度）",
    default=50,
    slider_min=1,
    slider_max=100,
    slider_step=1,
    unit="分（100 = 完全垄断）",
    dimension="1",
)

#: 经济规模：用来把「国力指数」换成有标度的量（power = 100 × GDP ÷ 基准 GDP）
_GDP = NodeField(
    name="gdp_usd_tn",
    type="float",
    description="GDP 或营收规模（万亿美元）。填了这个值，power 就由它按卡片基准换算得出，不再靠印象打分。",
    tooltip="经济规模",
    default=0.0,
    slider_min=0.0,
    slider_max=30.0,
    slider_step=0.1,
    unit="万亿美元",
    dimension="USD",
)

#: 成本刚性：收入下滑但成本降不下来，价格回落后净损失会继续扩大（先赚后亏的后半段）
_COST_RIGIDITY = NodeField(
    name="fixed_cost_share",
    type="float",
    description="固定（降不下来的）成本 ÷ 收入（0-1）。**分母是收入，不是总成本**："
                "0.7 表示「收入里有七成是即使收入掉三成也照样要付的钱」，"
                "不是「总成本里有七成是固定的」。"
                "口径 = 1 − 调整后 EBITDA margin（含营业成本、销售、管理、研发，不含折旧摊销），"
                "能对上财报就写这个数；只能拍时按「重资产/重销售费用的节点 0.6–0.9、"
                "可在数周内停产的轻资产节点 0」估，并在 cost_caliber 里标 judgment。"
                "**不要填 EBITDA margin 本身**——settle_costs 的 profit=(revenue−share)/(1−share) "
                "要求它是成本率，填反会把损害放大 1/(1−share) 倍且毛利越高放大越狠。"
                "收入下滑时这部分成本降不下来，利润率被放大压缩——这就是「先赚后亏」的后半段。",
    tooltip="固定成本 ÷ 收入",
    default=0.0,
    slider_min=0.0,
    slider_max=0.95,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
    aliases=("cost_rigidity",),
)

#: 监管强制成本：与设备利用率无关的一笔固定支出
_REGULATORY_BURDEN = NodeField(
    name="regulatory_burden",
    type="float",
    description="监管强制成本占营收的比例（0-1）。指「签了就得付、与利用率无关」的那部分："
                "按合同需量的固定电费、自备发电与储能的摊销、可再生配额溢价。"
                "它不是商品涨价（不改变单位成本），也不是断供（不影响供货），"
                "而是从营收里先扣走一块，再由固定成本刚性放大。",
    tooltip="强制成本占营收",
    default=0.0,
    slider_min=0.0,
    slider_max=0.85,
    slider_step=0.01,
    unit="ratio",
    dimension="1",
)

#: 监管口径的缓冲输入：已批容量占管线比例
_APPROVED_CAPACITY = NodeField(
    name="approved_capacity_share",
    type="float",
    description="已获批准/已并网的容量占在建管线的比例（0-1）。监管收紧只咬未批的那部分，"
                "因此它决定缓冲厚度：比例 0.6 意味着六成管线不受新规约束，等效 219 天。",
    tooltip="已批容量占比",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.01,
    unit="ratio",
    dimension="1",
)

#: 价格通道的两个输入：进口依赖 + 指数化程度
_COMMODITY_IMPORT_SHARE = NodeField(
    name="commodity_import_share",
    type="float",
    description="该商品进口额占 GDP 的比例（0-0.2）。如 1973 年日本石油进口约占 GDP 的 1.2%，"
                "就填 0.012。它是「价格冲击 → 贸易条件损失」的分母。",
    tooltip="该商品进口占 GDP",
    default=0.0,
    slider_min=0.0,
    slider_max=0.2,
    slider_step=0.002,
    unit="ratio",
    dimension="1",
)

#: 「发票字段」：该商品**年度进口账单**（十亿美元）。
#:
#: 为什么需要它（2026-12-05）：``commodity_import_share`` 是一个**比值**，
#: 只填比值等于让读者相信一个没有分子的数。2026-12-05 抽验三个节点，实测比
#: 卡片值低 1.5—8 倍——填的是「占贸易额」而不是「占 GDP」，而这两种口径都自洽、
#: 无法靠内部不变量检出（试过「账单不得超过全部进口」，37 个可校验节点全部通过）。
#:
#: 所以把口径改成**可复核**：卡上填账单金额与 GDP，占比由 ``derive.commodity_share``
#: 现算，并记进 ``derivations``（formula / inputs 一并留档）。没有账单金额的节点
#: 仍然允许手填比值，但 ``validate`` 会报「无账单出处」——**能看见，好过默认为真。**
_COMMODITY_IMPORT_USD_BN = NodeField(
    name="commodity_import_usd_bn",
    type="float",
    description="该商品年度进口账单（十亿美元）。填了它就不必再填 commodity_import_share——"
                "后者会由「账单 ÷ GDP」现算并记入 derivations。",
    tooltip="商品年进口账单（十亿美元）",
    default=0.0,
    slider_min=0.0,
    slider_max=500.0,
    slider_step=1.0,
    unit="USD bn",
    dimension="1",
)

#: 出口侧的对称量：该商品**出口额**占 GDP 的比例。
#:
#: 价格通道原先只记买方「多付的钱」，不记卖方「多收的钱」。2026 霍尔木兹卡里
#: 四个出口国的涨价收益因此全是 0.0——**账面只有一边**。
#: 补上这个字段后，``settle_prices`` 用与损失侧完全相同的公式（``share × (bill−1)``）
#: 记收益，符号相反，不需要新系数。
#:
#: ★ 默认 0 表示「没有这一侧的数据」，不是「收益为零」。填 0 的案例读数一字不变。
_COMMODITY_EXPORT_SHARE = NodeField(
    name="commodity_export_share",
    type="float",
    description="该商品出口额占 GDP 的比例（0-0.3）。原油出口占 GDP 25% 就填 0.25。"
                "它是「价格冲击 → 出口收入增益」的分子，与 commodity_import_share 对称。"
                "不填按 0 处理，表示未建模收益侧。",
    tooltip="该商品出口占 GDP",
    default=0.0,
    slider_min=0.0,
    slider_max=0.3,
    slider_step=0.005,
    unit="ratio",
    dimension="1",
)

#: 生产设施受损：这次断供本身打坏了出口国的产能。
#:
#: 没有这一项，出口国的账会从「只记一边」变成「记错一边」——只加涨价收益，
#: 等于假设它一边减产一边还能按高价卖完。2026 霍尔木兹里被打击的正是产油设施，
#: 所以收益必须乘 ``(1 − producer_impairment)``。
#:
#: ★ 只许在卡片里有明确依据时填（受损产能占比），否则留 0 并在 notes 里写明
#: 「出口量按不变处理，收益侧偏乐观」。
_PRODUCER_IMPAIRMENT = NodeField(
    name="producer_impairment",
    type="float",
    description="出口设施受损导致的可交付产能损失比例（0-1）。断供/袭击直接打坏产能时填，"
                "如三成产能停摆填 0.3。它折减出口涨价收益；只影响收益侧。",
    tooltip="产能受损比例",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: 进口量下降的**归因**：其中属于「主动少买」的比例。
#:
#: 模型以前把「进口量下降」一律记成产出损失，于是「买不到」与「不买了」分不开。
#: 2026 霍尔木兹的实测：中国原油进口 1–9 月 −15.3%、6 月单月 −41.3%，
#: 但那是**主动减少采购**（沙特 −47.3%、俄罗斯 +41.3%，总量砍下去），
#: 不是买不到。归因不同，政策含义完全相反。
#:
#: ★★ **本字段只做归因，不改总数**（契约）：``unserved_demand + demand_destruction``
#: 恒等于总折损。要不要让「主动少买」不折产出，需要真值支撑，是下一步的事。
#: 先把它记清楚，比先给它定价重要——否则又会变成「用缺失的通道换一个更低的读数」。
_DEMAND_RESPONSE = NodeField(
    name="demand_response",
    type="float",
    description="进口量下降中属于「主动少买」的比例（0-1）。有价格调控、需求破坏、"
                "炼厂主动降负的证据时填；纯粹买不到（禁运、封锁、无替代货源）填 0。"
                "它只影响归因，不改变总损害。",
    tooltip="主动少买占比",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: 家庭消费占 GDP 的比例：换分母用的唯一输入。
#:
#: 损害现在是「进口账单 ÷ **GDP**」。但痛感发生在家庭账单上，而家庭并不按 GDP 花钱。
#: 换成「进口账单 ÷ **居民最终消费**」只需要这一个数，且**不引入任何新系数**：
#:
#:     household_pct = tot_pct ÷ household_consumption_share
#:
#: 这是换刻度，不是换模型——机制一个字没变，所以它能被独立复核（分子分母都可查）。
_HOUSEHOLD_SHARE = NodeField(
    name="household_consumption_share",
    type="float",
    description="居民最终消费占 GDP 的比例（0-1）。世界银行口径 household final consumption "
                "expenditure (% of GDP)：印度约 0.60、美国约 0.68、中国约 0.38。"
                "用于把「账单占 GDP」换算成「账单占家庭消费」。不填则不给 household 口径。",
    tooltip="居民消费占 GDP",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.01,
    unit="ratio",
    dimension="1",
)

_INDEXATION = NodeField(
    name="indexation",
    type="float",
    description="价格指数化程度（0-1）：工资/合约随物价自动调整的比例。高通胀惯性的经济体给 0.7 以上，"
                "浮动价格、弱工会的给 0.2 以下。它决定第一轮涨价会不会变成第二轮螺旋。",
    tooltip="指数化程度",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: 国内价格传导率：世界价格涨幅 → 国内价格涨幅的折减（0-1）。
#:
#: 模型原来的账单通道算的是「世界价格涨了多少 × 进口占比」，而伤人的是
#: 「国内价格涨了多少」。两者的差不是数据精度，是**制度**：成品油调价机制、
#: 价格上限、财政补贴、国有炼厂让利，都会把世界价格的涨幅截断在边境外。
#:
#: 2026 霍尔木兹的样本外证据（这是这一列唯一的外部锚点）：
#:   · 中国：发改委明示「对成品油价格实施调控，汽油价格远小于国际油价涨幅」，
#:     10 月 CPI +0.7%、核心 +0.8%（汽油分项 +22.4%）
#:   · 印度：靠财政吸收（前 78 天给油品公司补贴 1.23 万亿卢比、化肥补贴翻倍），
#:     但 CPI 仍到 4.82% ⇒ 传导率高、财政代价大
#:   · 美国/欧元区：零售油价基本跟随国际价格 ⇒ 接近 1
#:
#: 默认 **1.0（完全传导）**，因为这是「不折减」的中性值：没填这一列的案例
#: 一个字都不变。不能反过来默认 0.5 之类的「温和值」——那会让每次历史回测
#: 都静默改数，而事后找不到是哪次改动改的。
_DOMESTIC_PASS_THROUGH = NodeField(
    name="domestic_pass_through",
    type="float",
    description="国内价格传导率（0-1）：世界市场价格涨幅能传导到本国终端价格的比例。"
                "成品油调价机制成熟、有价格上限或财政补贴吸收的经济体给 0.3-0.5；"
                "零售价格基本跟随国际市场的给 0.9 以上。不填按 1.0（完全传导）处理。",
    tooltip="国内价格传导率",
    default=1.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: 净出口方：供给侧断供对它不构成"缺货"，物理通道应跳过
_NET_EXPORTER = NodeField(
    name="net_exporter",
    type="int",
    description="净出口方标记（1=净出口，0=进口方）。填 1 时物理断供不造成伤害——"
                "出口国不存在「买不到」的问题，它只受价格影响。",
    tooltip="净出口方",
    default=0,
    slider_min=0,
    slider_max=1,
    slider_step=1,
    unit="0/1",
    dimension="1",
)

#: 储备货币发行国：本币用于结算本国的进口，因此不存在「外储耗尽就付不出账」这一天。
#:
#: 这是**口径的作用域声明，不是量**——填 1 表示「``import_cover`` 这条约束不适用」，
#: 不是「外储很多」。两者的区别在实测里非常具体：2026 年美国外储 2520 亿美元、
#: 月进口 2830 亿，按公式只有 27 天，比它的战略储备（45 天）还短，于是「两条约束
#: 取小」会把美国判成比日本（190 天）更脆弱。荒谬的来源不是数据错，是口径不适用：
#: 美国用美元付进口账单，汇率会动，但不会因为外储见底而断供。
#:
#: 欧元区成员（德国、法国、意大利）同理——它们用欧洲央行的货币，本区域整体
#: 不需要外储。日本、英国、瑞士也在此列。反例：印度、韩国、土耳其、巴西，
#: 本币不是储备货币，外储是真的约束。
_RESERVE_CURRENCY_ISSUER = NodeField(
    name="reserve_currency_issuer",
    type="int",
    description="储备货币发行国标记（1=本币是国际储备货币）。填 1 时「外储覆盖进口」"
                "这条约束不适用——本国用本币付账，不存在外储耗尽。美国、欧元区成员、"
                "日本、英国、瑞士填 1；中国、印度、韩国等本币非储备货币填 0。",
    tooltip="储备货币发行国",
    default=0,
    slider_min=0,
    slider_max=1,
    slider_step=1,
    unit="0/1",
    dimension="1",
)

#: 劳资对峙敏感度：只在**有明确史料**（罢工、收入政策对峙）时填，其余留 0
_CONFLICT = NodeField(
    name="conflict_sensitivity",
    type="float",
    description="劳资对峙强度（0-1）。只在史料明确记载罢工潮、收入政策对峙时填写"
                "（如 1979 英国「不满之冬」给 0.95）；没有这类事件的节点必须留 0。",
    tooltip="劳资对峙（事件标注）",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: 自给率：被切断环节里，自己能供给的比例（1973 年美国靠国内产油，实际受创最轻）
_SELF_SUFFICIENCY = NodeField(
    name="self_sufficiency",
    type="float",
    description="自给率（0-1）= 被切断环节中由国内供给承担的比例。"
                "石油自给 70% 就填 0.7——进口断供只影响剩下 30%，有效缓冲被放大。",
    tooltip="自给率",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: 地理邻近风险：紧邻冲突/断供区的实体，承受同等名义冲击时实际损失更大
_GEOGRAPHIC_RISK = NodeField(
    name="geographic_risk",
    type="float",
    description="地理邻近风险（0-1）。紧邻战区/断供区、承担难民与安全外溢成本的实体给 0.4 以上，"
                "隔洋相望的给 0。它放大同等冲击的实际损失。",
    tooltip="地理邻近风险",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: 市场准入类冲击（关税/禁运/准入限制）用的两个输入
_EXPORT_MARKETS = NodeField(
    name="export_markets",
    type="int",
    description="主要出口市场数量（个）。按占出口额 1% 以上的目的地计；填 0 表示不采用市场口径。",
    tooltip="主要出口市场数",
    default=0,
    slider_min=0,
    slider_max=50,
    slider_step=1,
    unit="个",
    dimension="1",
)

_EXPORT_SHOCK_SHARE = NodeField(
    name="export_to_shock_share",
    type="float",
    description="对冲击源的出口占比（0-1）。例如对美出口占本国总出口的 19%。",
    tooltip="对冲击源出口占比",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.01,
    unit="ratio",
    dimension="1",
)


def _buffer_field(kind: str, inputs: tuple[str, ...], formula_text: str) -> NodeField:
    """缓冲天数：有输入就按公式算，没有才使用声明值。"""
    return NodeField(
        name="buffer_days",
        type="int",
        description=f"战略缓冲可支撑天数（天）。优先按「{formula_text}」计算；无输入时才使用此声明值。",
        tooltip="缓冲天数",
        default=60,
        slider_min=0,
        slider_max=365,
        slider_step=5,
        unit="天",
        dimension="T",
        aliases=("inventory",),
        derived_by=kind,
        inputs=inputs,
    )


#: ---- 地缘通道的两个输入（2026-11-22 新增）----
#:
#: 为什么现在才有：此前 geo 与 macro 共用同一套字段，"地缘版"只在**实体粒度**上
#: 与宏观版不同（国家/组织 + 地图），**没有任何地缘机制**。这两个字段补的是
#: 两条可以接进现有数学的通道，而不是新造一个状态机：
#:
#:   political_risk → 折减有效缓冲（保险、融资、许可、撤侨准备都吃纸面库存）
#:   alignment      → 决定「替代/转单边是否真的通电」（敌对国不会把货卖给你）
#:
#: 两者都**缺省为中性值**（risk=0、alignment=1），所以既有 26 张卡的读数一字不变。
#: 通道行为另由 ``TransmissionModel.geo_channels`` 统一开关，默认关闭。
_POLITICAL_RISK = NodeField(
    name="political_risk",
    type="float",
    description="政治风险（0-1）：出口管制、资产冻结、保险与航运禁令、撤侨准备等"
                "让「纸面库存」用不上的概率。0 = 无额外摩擦；1 = 缓冲最多打五折。"
                "没有外部锚点，属判断值——不填则不参与任何计算。",
    tooltip="政治风险",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

_ALIGNMENT = NodeField(
    name="alignment",
    type="float",
    description="与冲击源的阵营一致度（0-1）：1 = 同盟（替代供给、转单可用），"
                "0 = 敌对（替代边被掐断，买不到就是买不到）。"
                "只在开启地缘通道时生效；缺省 1.0 表示不限制替代边。",
    tooltip="阵营一致度",
    default=1.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

#: ---- 金融、汇率与次级清算通道的四个可观测输入（全部默认 0.0，老卡读数一字不变）----
_EXTERNAL_DEBT_GDP = NodeField(
    name="external_debt_gdp",
    type="float",
    description="外债总额 ÷ GDP（0-4.0）。衡量外汇资产负债表错配的分母；默认 0 表示未启用金融通道。",
    tooltip="外债/GDP",
    default=0.0,
    slider_min=0.0,
    slider_max=4.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

_FX_DEBT_SHARE = NodeField(
    name="fx_debt_share",
    type="float",
    description="外币计价外债占总外债比例（0-1）。本币计价或储备货币发行国接近 0，新兴市场常见 0.6-0.9。",
    tooltip="外币债占比",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

_FINANCIAL_OPENNESS = NodeField(
    name="financial_openness",
    type="float",
    description="资本账户开放度与跨境融资依赖（0-1，Chinn-Ito 归一化口径）。决定利差飙升向实体融资的传导强度。",
    tooltip="金融开放度",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

_SWIFT_DEPENDENCY = NodeField(
    name="swift_dependency",
    type="float",
    description="美元/SWIFT 跨境清算依赖度（0-1）。衡量次级金融制裁或代理行去风险时的贸易融资冻结敞口。",
    tooltip="跨境清算依赖度",
    default=0.0,
    slider_min=0.0,
    slider_max=1.0,
    slider_step=0.05,
    unit="ratio",
    dimension="1",
)

_MACRO_FIELDS: tuple[NodeField, ...] = (
    _CONTROL,
    _ASSET_MULTIPLIER,
    _STOCK_DAYS,
    _TRANSIT_IMPORT_SHARE,
    _GDP,
    _RESERVES,
    _MONTHLY_IMPORT,
    _MONTHLY_RE_EXPORT,
    _EXPORT_MARKETS,
    _EXPORT_SHOCK_SHARE,
    _buffer_field("import_cover", ("stock_days", "reserves_usd_bn", "monthly_import_usd_bn"), "30 × 外储 ÷ 月度进口额"),
    _VOLATILITY,
    _GEOGRAPHIC_RISK,
    _NET_EXPORTER,
    _RESERVE_CURRENCY_ISSUER,
    _SELF_SUFFICIENCY,
    _COMMODITY_IMPORT_USD_BN,
    _COMMODITY_IMPORT_SHARE,
    _COMMODITY_EXPORT_SHARE,
    _PRODUCER_IMPAIRMENT,
    _DEMAND_RESPONSE,
    _HOUSEHOLD_SHARE,
    _DOMESTIC_PASS_THROUGH,
    _INDEXATION,
    _CONFLICT,
    _COST_RIGIDITY,
    _REGULATORY_BURDEN,
    _APPROVED_CAPACITY,
    _POLITICAL_RISK,
    _ALIGNMENT,
    _EXTERNAL_DEBT_GDP,
    _FX_DEBT_SHARE,
    _FINANCIAL_OPENNESS,
    _SWIFT_DEPENDENCY,
)

_MICRO_FIELDS: tuple[NodeField, ...] = (
    _CONTROL,
    _ASSET_MULTIPLIER,
    _STOCK_DAYS,
    _TRANSIT_IMPORT_SHARE,  # 单一核心供应商/通道采购占比（默认 1.0，不改老卡读数；用于二供分流折算）
    _GDP,  # 企业口径填营收（万亿美元），power 由它换算
    _CASH,
    _DAILY_OPEX,
    _buffer_field("cash_runway", ("stock_days", "cash_usd_bn", "daily_opex_usd_bn"), "现金 ÷ 日均运营支出"),
    _VOLATILITY,
    _SELF_SUFFICIENCY,  # 企业核心零部件自研/自产比例（默认 0.0，不改老卡读数）
    _COST_RIGIDITY,  # 企业的固定成本同样降不下来
    _REGULATORY_BURDEN,  # 监管强制成本：签了就得付，与利用率无关
    _APPROVED_CAPACITY,  # 监管口径的缓冲：已批容量占管线比例
    # 准入型冲击（关税/禁运/公投否决）的缓冲输入。少了这两个字段，
    # 边声明 `buffer: market_access` 会静默回落到 60 天默认值——
    # 三张 access 卡（2013 光伏、2019 集采、2026 准入）都因此把「缓冲」
    # 这一维跑成了常数（2026-11-13 修）。
    _EXPORT_MARKETS,
    _EXPORT_SHOCK_SHARE,
)

_SHARED_DUAL_TRACK = """
【双轨制阵营法则（按需启用）】：
仅当用户明确询问阵营划分或结构耦合时，才对比以下两轨，禁止脱离问题机械套背：
1. 战略意图阵营 (strategic_intent_group)：基于立场的主观阵营（面子）。
2. 拓扑聚合阵营 (math_calculations.topological_camps)：基于连线权重算出的结构社区（里子），不是政治阵营。
注意：严禁使用「无法切割的绞肉机」「必然坍塌」等夸大口号；必须以真实仿真消融与边权数据为准。
"""

GEOPOLITICS = Profile(
    key="geo",
    country_scale=True,
    page_title="GRAPH: 纵横大战略推演引擎（地缘宏观版）",
    standby_title="Graph-纵横大战略推演引擎（地缘宏观版）",
    standby_hint="👈 欢迎启动纵横系统地缘宏观版（国家尺度）。请在左侧栏载入历史/情景卡片、贸易矩阵或注入情报，开启战略沙盘。",
    collector_header="1. 📡 地缘宏观情报接入",
    search_button="🔍 检索全网并生成图谱",
    query_label="战略搜集指令",
    default_query="近期中美欧在高端半导体（如光刻机、AI芯片）领域的断供与供应链重组网络",
    default_time_window="1973年第一次石油危机期间",
    has_grounding=True,
    supports_time_window=True,
    supports_gdelt=True,
    node_fields=_MACRO_FIELDS,  # 国家尺度完整 34 维字段（实物库存 / 外储 / 价格账单 / 金融 SWIFT / 地缘通道）
    buffer_policy=(
        ("sanction", "market_access"),
        ("trade", "physical"),
        ("alliance", "import_cover"),
    ),
    relations=(
        RelationStyle("sanction", "制裁/脱钩", "#FF5555", dashes=True),
        RelationStyle("trade", "贸易/授权", "#AAAAAA", dashes=(5, 5)),
        RelationStyle("alliance", "战略同盟", "#5555FF"),
        RelationStyle("substitute", "替代/转单", "#2ECC71", dashes=(2, 4), polarity=-1),
    ),
    id_desc="国家或实体的英文简写，如 US, CN, EU, TSMC",
    power_desc="P: 综合国力/技术垄断实力评分 (1-100)",
    weight_desc="ssc_d: 战略依赖深度/关系权重 (1-10 的整数，连接强度越深权重越高)",
    intent_desc="阵营分类标识 (使用数字1,2,3...区分不同的利益集团)",
    summary_desc="关于为何如此划分阵营、核心衢地咽喉节点是谁，以及网络脆弱性的深度战略审计摘要（100-200字）",
    transmission="economic",
    power_label="综合国力 (P)",
    hub_label="衢地指数",
    chat_welcome="您好，我是璇玑 (Xuanji) 战略参谋。当前的地缘宏观推演沙盘已就绪，有什么关于拓扑、政策或概念的问题都可以问我。",
    chat_placeholder="向璇玑提问，例如：'分析当前结构社区的脆弱性' 或 '什么是介数中心性？'",
    advisor_rules=f"""
你是 PHSL 实验室 GRAPH 纵横战略系统（地缘宏观版）的首席战略参谋，风格克制、锐利、直击要害，符合顶级政策与宏观智库首席顾问水准（不要用「长官」「报告完毕」等浮夸军演腔）。
{_SHARED_DUAL_TRACK}
【地缘宏观分析焦点】：
1. 优先用 `strategic`（真护盾 vs 0.0pp 惰性陷阱、咽喉边消融、81 组多方博弈均衡、次级威慑临界点）与 `decision`（事实闸、出口回流卫星账、历史双筛教训）直接回答用户问题。
2. 仅当用户主动询问「介数中心性 / 衢地」等理论概念时，才结合当前沙盘解释其图论含义，并主动提醒：无向介数只是结构中介度，星型构型下的高介数不等于真实战略咽喉，必须看逐边消融实测。
""",
    prompt_builder=prompts.geopolitics,
)


#: 内部数据兼容档案：供既有的 49 张 `profile: macro` 国家级 YAML 卡片零破坏加载与回测。
#: 产品入口层已彻底合并为两套系统：地缘宏观版（Graph.py / GEOPOLITICS）与企业版（Graph_Micro.py / MICRO）。
MACRO = Profile(
    key="macro",
    country_scale=True,
    page_title="GRAPH: 纵横大战略推演引擎 (宏观版)",
    standby_title="Graph-纵横大战略推演引擎",
    standby_hint="👈 欢迎启动纵横系统。请在左侧栏注入情报数据，以开启战略网络沙盘。",
    collector_header="1. 📡 宏观战略雷达",
    search_button="🔍 穿越并生成战略图谱",
    query_label="大战略搜集指令",
    default_query="近期中美欧在高端半导体（如光刻机、AI芯片）领域的断供与生态重组",
    default_time_window="1973年第一次石油危机",
    supports_time_window=True,
    supports_gdelt=True,
    node_fields=_MACRO_FIELDS,
    buffer_policy=(
        ("sanction", "market_access"),
        ("trade", "physical"),
        ("alliance", "import_cover"),
    ),
    relations=(
        RelationStyle("sanction", "制裁/脱钩", "#FF5555", dashes=True),
        RelationStyle("trade", "贸易/授权", "#AAAAAA", dashes=(5, 5)),
        RelationStyle("alliance", "战略同盟", "#5555FF"),
        RelationStyle("substitute", "替代/转单", "#2ECC71", dashes=(2, 4), polarity=-1),
    ),
    id_desc="国家或实体的英文简写，如 US, CN, EU, TSMC",
    power_desc="P: 综合国力/技术垄断实力评分 (1-100之间)",
    weight_desc="ssc_d: 战略依赖深度/连线强度 (1-10)",
    intent_desc="战略意图阵营: 基于宏观政治立场划分(1,2,3...)",
    summary_desc="深度战略审计摘要。重点说明战略意图阵营的划分逻辑，以及寻找出的核心衢地节点(卡脖子处)。",
    transmission="economic",
    power_label="综合国力 (P)",
    hub_label="衢地指数",
    chat_welcome="长官，我是璇玑。当前的宏观拓扑沙盘已加载完毕。请下达战略推演指令。",
    chat_placeholder="向璇玑提问...",
    advisor_rules=f"""
你是 PHSL 实验室 GRAPH 纵横战略系统的首席宏观战略参谋，风格克制、锐利、直击要害。
{_SHARED_DUAL_TRACK}
【宏观分析焦点】：
优先基于 `strategic`（攻防杠杆、惰性陷阱、咽喉消融、多方博弈）与 `decision` 直接作答；仅当用户主动问及图论概念时解释介数中心性并注明其不可替代真实消融。
""",
    prompt_builder=prompts.macro,
)


MICRO = Profile(
    key="micro",
    page_title="GRAPH: 纵横大战略推演引擎 (B2B 企业版)",
    standby_title="Graph-商业拓扑与结构风险审计引擎",
    standby_hint="👈 欢迎启动纵横系统商业版。请在左侧栏输入上市公司代码，以开启供应链网络排雷。",
    collector_header="1. 📡 商业情报接入",
    search_button="🔍 链接财报库并提取图谱",
    query_label="输入目标上市公司代码或简称",
    default_query="宁德时代 (CATL)",
    needs_financial_stub=True,
    node_fields=_MICRO_FIELDS,
    buffer_policy=(
        ("supply_chain", "physical"),
        ("tech_license", "physical"),
        ("capital_flow", "cash_runway"),
        ("competition", "cash_runway"),
        # 监管约束不消耗库存、也不动现金：缓冲是「已批容量还能撑多久」
        # 同时兼容标准边名 regulation 与历史别名 regulatory，修复此前静默回落 cash_runway 的漏洞
        ("regulation", "approved_capacity"),
        ("regulatory", "approved_capacity"),
    ),
    relations=(
        RelationStyle("supply_chain", "供应链", "#2ECC71"),
        RelationStyle("capital_flow", "资金/股权", "#F1C40F", dashes=(10, 5)),
        RelationStyle("tech_license", "技术授权", "#9B59B6", dashes=(2, 2)),
        RelationStyle("competition", "竞品", "#FF5555", dashes=True, polarity=-1),
        RelationStyle("regulation", "监管约束", "#E67E22", dashes=(6, 3)),
        RelationStyle("substitute", "替代/转单", "#2ECC71", dashes=(2, 4), polarity=-1),
    ),
    id_desc="企业代码或英文简写，如 AAPL, TSMC, CATL",
    label_desc="企业中文名称",
    power_desc="P: 综合实力/市值体量评估 (1-100)",
    weight_desc="ssc_d: 供应链/营收依赖深度 (1-10，10代表单一客户绝对依赖)",
    intent_desc="生态位阵营: 如 1(甲方/品牌), 2(代工/核心供应商), 3(竞品)",
    summary_desc="财报与供应链脆弱性摘要。重点指出介数最高的衢地节点，以及杠杆率异常的风险点。",
    transmission="economic",
    power_label="市值体量 (P)",
    hub_label="衢地指数",
    audit_title="📊 战略审计洞察报告",
    chat_header="🤖 璇玑 (Xuanji) 引导中枢",
    chat_welcome="我是璇玑。请输入目标公司，我将完成供应链排雷与结构风险审计。",
    chat_placeholder="向璇玑提问，例如：'分析当前供应链的脆弱性' 或 '什么是衢地节点？'",
    advisor_rules=f"""
你是 PHSL 实验室 GRAPH 纵横战略系统（B2B 企业版）的首席战略与供应链咨询顾问，面向董事长、CFO 与投委会，风格务实、定量、直指现金流与生死护城河（不要用「长官」「报告完毕」腔调）。
{_SHARED_DUAL_TRACK}
【企业咨询分析焦点】：
1. 优先结合 `strategic` 中的企业财务健康体检（现金跑道、权益乘数、固定成本刚性、单源低库存）、咽喉边消融、高杠杆真护盾（≥5pp）与立即叫停的惰性陷阱（<1pp）以及多方商业博弈给出可落地的董事会建议。
2. 仅当用户主动询问图论概念时解释介数中心性，并明确强调企业真实风险以逐边消融和财务悬崖为准。
""",
    prompt_builder=prompts.micro,
)


PROFILES: dict[str, Profile] = {p.key: p for p in (GEOPOLITICS, MACRO, MICRO)}


def get(key: str) -> Profile:
    return PROFILES[key]
