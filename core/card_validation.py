"""事件卡片 Schema 常量与校验器。

独立于 ``core.cards`` 之下：负责所有合法枚举值、口径白名单、字段级引用校验与
时间尺度/缓冲口径/标定守卫。``core.cards`` 原样重导出本模块的全部公开符号。
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Sequence

from . import derive, profiles
from .geo_points import SITE_KINDS
from .kb import KnowledgeBase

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
    "tech_substitution",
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
_BUFFER_INPUT_REQUIRED = ("market_access", "tech_substitution", "approved_capacity", "approved_pipeline")

#: 冲击类型：只有 price 型案例报幅度，其余只判方向（路线 A）
#:
#: regulatory_cost 是 2026-11-13 新增的第四类。为什么必须单列：
#: 现实里最主流的收紧手段是「可以建，但要加条件」（自备发电、可再生配额、
#: 按需量付的固定电费、地方前置审批），它既不是商品涨价，也不是买不到货，
#: 更不是失去某个市场。塞进 price 没有 price_shock，塞进 access 又与出口市场无关，
#: 两种都是错标——错标比没有这一类更糟，因为它会污染同构检索的分组。
SHOCK_TYPES = ("price", "physical", "access", "regulatory_cost", "mixed")

#: 现象类别：比 ``shock_type`` 更细的一层，**是历史同构的分组键**。
#:
#: 为什么必须进卡片，而不是留在 ``analogue.py`` 的字典里（2026-12-04 改造）：
#: 现象类别一直只在 ``analogue.PHENOMENON`` 这个硬编码字典里，注释写着
#: 「只服务留一验证，不进入产品逻辑」。于是它有了三个后果：
#:   1. 新增卡片必须改 Python 代码，无法由审校者独立完成；
#:   2. 它是**可争议的领域判断**（粮食价格该不该并入能源价格），
#:      却不能被 diff、不能被 reviewer 签名、不能进版本历史；
#:   3. 同构检索在数据层没有分组依据，只能靠代码里那张表。
#:
#: 现在它是卡片字段：``phenomenon: 能源价格``。字典保留为**旧卡兜底**，
#: 优先级见 ``analogue.phenomenon_of``（卡片 > 兜底表）。
#:
#: 与 ``shock_type`` 的分工：``shock_type`` 是**通道**（价格/物理/准入/监管），
#: 由数据推导、是硬门槛；``phenomenon`` 是**现象**（同类冲击的不同来源），
#: 由人判定、是分组键。两者是嵌套关系：能源价格与粮食价格共用 price 通道，
#: 但需求侧弹性差一个量级。
#: 允许进 ``calibration.reasoned`` 的字段：**查不到、只能论证**的那些。
#:
#: 为什么要有这个位置（2026-12-05 加）：``control``（关键环节供给份额）没有任何
#: 年鉴会统计——对胡塞武装、对 1972 年的苏联、对一家晶圆代工厂聚合体。它永远只能是
#: 判断值。把它留在 ``judgment`` 里等于说"迟早有人查得到"，而那永远不会发生，
#: 于是待办清单永远清不完。
#:
#: ``reasoned`` 与 ``judgment`` 的区别是**可审性**，不是可信度：
#:   judgment  只有"这个数是拍的"这一句
#:   reasoned  有「分子/分母/份额/为什么取这个标量/哪一步是判断/什么能推翻它」
#: 一条能被人反驳的论证，比一个假装 sourced 的数字有用得多。
#: 2026-12-05 扩展：加上 ``buffer_days`` / ``approved_capacity_share`` / ``export_markets``。
#:
#: 扩展的**纪律**（必须遵守，否则这个键会退化成"清账工具"）：
#: 同一字段在不同卡上可查性不同。``buffer_days`` 在 1990 海湾卡上**部分可查**
#: （IEA 成员国储备序列，已进 ``node_sourced``），在 1967/1988 与粮食类卡上
#: **完全不可查**（无分国库存统计）。所以 reasoned 只能写在**已经确认查不到**
#: 的那几张卡上；能查的卡必须去查，不许图省事写论证。
#:
#: 2026-12-05 第二次扩展：加上 ``fixed_cost_share``。它此前被标成「可查」是错的——
#: 公开口径（银行 CIR / 公用事业成本率）是**总成本率**，而本字段要的是「收入下滑时
#: 不跟着降的成本占比」，前者只是后者的上界。实测 6 张卡：现值全部落在区间内，
#: 一个不用改，但也一个不能写 sourced。所以它是**用代理指标做区间校验**的论证，
#: 证据强度比 ``control``（压根没有统计）弱，靠 ``reasoned_basis`` 标出来。
#:
#: 2026-12-05 第三次扩展：加上 ``commodity_import_share``。
#:
#: **这一条要特别小心**：该字段整体上是**可查的**（FAOSTAT/Comtrade 有金额序列），
#: 所以 reasoned 只允许用于「**逐节点的数据拿不到**」——例如 1972 年孟加拉国以粮食援助
#: 为主、进口额不反映商业账单；墨西哥公开数据只有小麦单项、没有谷物合计。
#:
#: 而且它**不能**让价格排序变得可信：``cards.price_scope`` 只看有没有发票，
#: 有论证不等于有发票。两件事分开，才不会用"写过论证"冒充"有账单"。
REASONED_FIELDS = (
    "control",
    "buffer_days",
    "approved_capacity_share",
    "export_markets",
    "fixed_cost_share",
    "commodity_import_share",
)

#: 签核等级。``human`` = 查证/论证后签发；``experimental`` = 明确授权下批量签发。
#:
#: 这个字段不改变 ``Card.usable``（两者都进计算），它改变的是**读者能不能信**：
#: 引用一张 ``experimental`` 卡片的结论时，必须同时说明它的承重字段未经查证。
SIGNOFF_LEVELS = ("human", "experimental")

#: ``calibration.reasoned`` 里每条论证**凭什么**成立。文本是自由文本，但证据类型要可机读：
#:
#:   ``no-data``        没有任何公开统计，论证 = 口径定义 + 取值依据 + 推翻条件
#:   ``proxy-interval`` 有代理指标（如银行 CIR），口径不同，只做了区间校验
#:
#: 两者都算「已归属」，但引用可信度不同：前者只能说"这是判断"，
#: 后者可以说"数量级被外部指标校验过"。混成一类会让后者冒充前者。
REASONED_BASES = ("no-data", "proxy-interval")

#: 卡片**结项状态**（2026-12-05 加）。
#:
#: 为什么需要它：``signoff`` 只记"谁签的"，不记"这张卡还能不能再用"。一张所有承重
#: 字段都已归属（sourced / node_sourced / reasoned）的实验性签核卡，事实上**已经结项**
#: ——它的每一个会改变结论的数字都有交代。继续把它列在"欠账"里，清单就永远清不完，
#: 报告也就失去可操作性；反过来把未归属的也当成结项，就是伪造清白。
#:
#: 所以这件事必须由机器逐卡判定，不能靠"看起来差不多了"：
#:
#:   ``draft``         未签核
#:   ``human``         人工签核（呈交这一档不需要用户再查）
#:   ``settled``       实验性签核 + 承重字段全部有归属 ⇒ **可结项**
#:   ``open``          实验性签核 + 至少一个承重字段无交代 ⇒ 结论随时可能变
#:   ``unregistered``  实验性签核但没登记承重字段 ⇒ 无法判定，视同未结项
SETTLEMENT_STATES = ("draft", "human", "settled", "open", "unregistered")

#: 允许出现在 ``calibration.card_level_sourced`` 的**卡片级**字段。
#:
#: 这张表的意义是给"卡片级参数查到出处了没有"一个可机读的位置。
#: 它**不能**放宽成任意字符串：白名单之外一律报错，否则这个键会退化成
#: 第二个 ``note``——写什么都行，也就什么都不能证明。
CARD_LEVEL_FIELDS = (
    "price_shock.multiple",
    "price_shock.caliber",
    "price_shock.share_caliber",
    "regulatory_cost.burden",
    "regulatory_cost.duration_years",
    "epicenter_rent.rate",
    "epicenter_rent.after_steps",
)

PHENOMENON_TYPES = (
    "能源价格",
    "粮食价格",
    "供应链断点",
    "航运通道",
    "贸易准入",
    "监管定价",
    "合规成本",
    "金融汇率",
    "技术替代就业",
)

#: 政策工具（2026-12-05）。与 ``impact_kind`` 不同：impact_kind 是**传导通道**
#: （price / physical / access / regulatory_cost），instrument 是**使用的手段**。
#: 稀土出口许可与芯片出口管制在通道上可以一个算 physical、一个算 access，
#: 但工具相同——同构检索必须先按工具分池，否则真孪生会被航道中断/洪灾挤掉。
INSTRUMENTS = (
    "export_control",
    "tariff",
    "quota",
    "trade_restriction",
    "blockade",
    "outage",
    "price_shock",
    "compliance_cost",
    "sanction",
    "financial_sanction",
    "tech_displacement",
)

#: 卡片假设与当前事实的关系。``fact``=史料/已发生事实；``scenario``=情景假设；
#: ``counterfactual``=与当前事实相反（例：现实已暂停，卡片假设扩大）。
ASSUMPTION_STATUSES = ("fact", "scenario", "counterfactual")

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

#: ``self_sufficiency`` 锚定的物理对象口径 —— 节点级，与 ``self_sufficiency`` 同级放置。
#:
#: 为什么需要这个字段（2027-01-02 审计新增）：
#: 石油危机卡里它锚定「原油自给率」，芯片管制卡里它锚定「国产芯片自研率」；
#: 但在「直接军事空袭 + 海上封锁」复合场景（如美以打击伊朗本土设施）中，产油国原油虽几乎
#: 100% 自产，但战时真正被掐住或炸毁的是成品油精炼、防空/军工备件与本土电力/炼化产能。
#: 不声明口径就会把「不缺原油（0.88）」误当成「不缺防空零件、炸不坏本土产能」，
#: 并在 ``buffer / (1 - self_sufficiency)`` 高自给区产生 2.4× 分母奇点放大。
SELF_SUFFICIENCY_CALIBERS = {
    "crude_oil": "原油本国产量 ÷ 原油总消费（仅适用于原油断供/油价情景，不可替军工或防空备件背书）",
    "energy_fuel": "综合能源（油/气/煤/电）本国自给率",
    "refined_and_parts": "成品油精炼、关键工业备件与防空/军工耗材的本土自主供给率",
    "tech_supply": "关键芯片、设备、EDA 或算力环节的本土自研/自产替代率",
    "food_grain": "核心谷物与主粮本国自给率",
    "kinetic_facility": "本土设施直接遭动能轰炸后的战时产能抗毁留存与抢修供给率（不可一键拉高国产替代）",
    "judgment": "综合判断口径（无单一统计年鉴直接对应，须接受 ±20% 敏感性摇晃验证）",
}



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
            elif step_days > 120:
                #: 2026-11-19 实测（`reports/step-granularity-eval.md`）：同一张卡、同一时间窗，
                #: 只把步长从 60 天改到 180 天，俄禁令卡出现 49 次触顶、洗衣机卡 12 次，
                #: 因为 ``hit = rate × step_days/365`` 随步长线性放大，而一次命中即离场。
                #: 7–60 天区间内结论稳定（前三集合不变）；180 天成片触顶。
                #:
                #: 警戒线取 **120 天**而不是 90：库里最粗的是 1979（125 天/步，750 天窗口），
                #: 它是价格型、走确定性通道，实测**零触顶**——把线压到 90 只会误伤它，
                #: 而挡不住 180 天那类真正的病理。这条线的含义是「超过就提示重切时间轴」，
                #: 不是「不许入库」。
                warnings.append(
                    f"step_days={step_days} 天过粗：单次冲击会按步长线性放大、容易顶到利润率下限；"
                    "实测 7–60 天稳定，180 天开始成片触顶。建议按 30–60 天重切时间轴"
                )
    if "steps" in payload:
        try:
            steps = int(payload["steps"])
        except (TypeError, ValueError):
            errors.append("steps 必须是整数（推演步数）")
        else:
            if steps < 1:
                errors.append("steps 必须 ≥ 1")
            elif steps < 3:
                #: 两步推演里级联只走一两跳就到终点，名次完全由第一跳决定；
                #: 与「样本少于 5 例不下类内结论」同一条道理：次数撑不起结论。
                warnings.append(
                    f"steps={steps} 过少：级联只走一两步就到终点，结论对步长与种子高度敏感"
                )
    if status == "draft":
        warnings.append("草稿卡片不能载入沙盘，也不参与回测；签核后才生效")

    #: 现象类别是历史同构的分组键。缺了它，这张卡进不了「同类参照库」，
    #: 于是同构检索对它永远只能用通道级的硬门槛——那是一整层分组信息的丢失，
    #: 而不是少填一个标签。情景卡（无 ground_truth）不受此警告约束。
    phenomenon = str(payload.get("phenomenon") or "").strip()
    has_truth = isinstance(payload.get("ground_truth"), dict) and payload["ground_truth"]
    if phenomenon:
        if phenomenon not in PHENOMENON_TYPES:
            warnings.append(
                f"phenomenon={phenomenon} 不在 {PHENOMENON_TYPES} 中：新增类别需要同时登记，"
                "否则它会成为一个只有一例的孤立分组（同构检索对它没有候选）"
            )
    elif has_truth and status != "draft":
        warnings.append(
            "未声明 phenomenon：这是有史实基准的卡片，缺该字段会让它进不了同构参照库"
            "（见 cards.PHENOMENON_TYPES）"
        )

    instrument = str(payload.get("instrument") or "").strip()
    raw_instruments = payload.get("instruments")
    if isinstance(raw_instruments, (list, tuple)):
        instruments = tuple(str(item).strip() for item in raw_instruments if str(item).strip())
    else:
        instruments = ()
    if instrument and instrument not in instruments:
        instruments = (instrument,) + instruments
    if not instrument and instruments:
        instrument = instruments[0]
    for name in instruments:
        if name not in INSTRUMENTS:
            warnings.append(
                f"instrument={name} 不在 {INSTRUMENTS} 中：新增工具需要同时登记，"
                "否则同构分池会把它当成一种独立仪器"
            )

    assumption_status = str(payload.get("assumption_status") or "fact").strip()
    if assumption_status not in ASSUMPTION_STATUSES:
        warnings.append(
            f"assumption_status={assumption_status} 不在 {ASSUMPTION_STATUSES} 中"
        )
    as_of = str(payload.get("as_of") or "").strip()
    if as_of:
        try:
            date.fromisoformat(as_of)
        except ValueError:
            warnings.append(f"as_of={as_of} 不是 ISO 日期（YYYY-MM-DD）")
    stale_after = payload.get("stale_after_days", 90)
    try:
        if int(stale_after) <= 0:
            warnings.append("stale_after_days 必须为正整数")
    except (TypeError, ValueError):
        warnings.append("stale_after_days 必须是正整数")

    sources = [str(item) for item in payload.get("sources") or []]
    if not sources:
        warnings.append("未提供 sources：引用只能是 E 编号，无法回溯书目")

    # 关系类型必须属于该档案注册过的集合，或内置的定向反向需求回流通道 ``demand_loss``
    try:
        allowed_types = {style.key for style in profiles.get(str(payload.get("profile"))).relations}
        allowed_types.add("demand_loss")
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
        ss_caliber = str(actor.get("self_sufficiency_caliber") or "")
        if ss_caliber:
            if ss_caliber not in SELF_SUFFICIENCY_CALIBERS:
                errors.append(
                    f"{actor_id} 的 self_sufficiency_caliber 只能是 {'/'.join(SELF_SUFFICIENCY_CALIBERS)} 之一，"
                    f"收到 {ss_caliber}"
                )
            elif ss_caliber == "kinetic_facility" and actor.get("self_sufficiency") is not None:
                try:
                    if float(actor["self_sufficiency"]) >= 0.85:
                        warnings.append(
                            f"{actor_id} 声明 self_sufficiency_caliber=kinetic_facility 但自给率高达 "
                            f"{float(actor['self_sufficiency']):.2f}：本土设施直接受袭时应按战时抗毁留存率校准，"
                            "避免在 1/(1-ss) 高自给区触发分母奇点放大"
                        )
                except (TypeError, ValueError):
                    pass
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
        rel_share = relation.get("share")
        if rel_share is not None and not (0 < float(rel_share) <= 1):
            errors.append(f"relations[{index}] 的 share 应在 (0, 1]")
        rel_rev = relation.get("export_revenue_usd_bn")
        if rel_rev is not None and float(rel_rev) <= 0:
            errors.append(f"relations[{index}] 的 export_revenue_usd_bn 应为正数")
        _check_evidence(
            relation.get("evidence") or [], f"relations[{index}] 的证据", sources, kb, evidence_problems
        )

    pair_types: dict[frozenset[str], set[str]] = {}
    feedback_pairs: dict[tuple[str, str], int] = {}
    for relation in payload.get("relations") or []:
        if not isinstance(relation, dict):
            continue
        rel_src = str(relation.get("source") or "")
        rel_tgt = str(relation.get("target") or "")
        rel_type = str(relation.get("type") or "")
        # 定向反向需求/出口回流边（demand_loss）走引擎平行有向通道 feedback_edges，
        # 不进入无向 nx.Graph，因而与正向供给/制裁边天然并存、不会互相覆盖。
        if rel_type == "demand_loss":
            feedback_pairs[(rel_src, rel_tgt)] = feedback_pairs.get((rel_src, rel_tgt), 0) + 1
            continue
        pair = frozenset((rel_src, rel_tgt))
        pair_types.setdefault(pair, set()).add(rel_type)
    for pair, kinds in pair_types.items():
        if len(kinds) > 1:
            nodes = "、".join(sorted(pair))
            warnings.append(
                f"同一对节点（{nodes}）有 {len(kinds)} 种边类型"
                f"（{'/'.join(sorted(kinds))}）：nx.Graph 每对只保留一条，"
                "后写会覆盖前写；要并存需多重边或显式方向"
            )
    for (rel_src, rel_tgt), count in feedback_pairs.items():
        if count > 1:
            warnings.append(
                f"同一有向需求回流边（{rel_src}→{rel_tgt}）重复声明 {count} 次，引擎仅保留首条"
            )

    fin_shock = payload.get("financial_shock")
    if fin_shock is not None:
        if not isinstance(fin_shock, dict):
            errors.append("financial_shock 必须是对象")
        else:
            bps = fin_shock.get("rate_hike_bps")
            if bps is not None and not (0 <= float(bps) <= 2500):
                errors.append("financial_shock.rate_hike_bps 应在 0-2500 之间")
            fx_dep = fin_shock.get("fx_depreciation")
            if fx_dep is not None and not (0 <= float(fx_dep) <= 0.8):
                errors.append("financial_shock.fx_depreciation 应在 0-0.8 之间")
            cap_fl = fin_shock.get("capital_flight_intensity")
            if cap_fl is not None and not (0 <= float(cap_fl) <= 1.0):
                errors.append("financial_shock.capital_flight_intensity 应在 0-1 之间")
            sw_fr = fin_shock.get("swift_freeze")
            if sw_fr is not None and not (0 <= float(sw_fr) <= 1.0):
                errors.append("financial_shock.swift_freeze 应在 0-1 之间")
            for tid in fin_shock.get("targeted_actors") or ():
                if str(tid) not in seen:
                    errors.append(f"financial_shock.targeted_actors 中的 {tid} 不在 actors 中")

    for index, item in enumerate(payload.get("export_loss") or []):
        if not isinstance(item, dict):
            errors.append(f"export_loss[{index}] 不是对象")
            continue
        source = str(item.get("source") or "")
        target = str(item.get("target") or "")
        if source not in seen or target not in seen:
            errors.append(f"export_loss[{index}] 的端点不在 actors 中：{source} -> {target}")
        share = item.get("share")
        if share is None or not (0 < float(share) <= 1):
            errors.append(f"export_loss[{index}] 的 share 应在 (0, 1]")
        revenue = item.get("export_revenue_usd_bn")
        if revenue is None or float(revenue) <= 0:
            errors.append(f"export_loss[{index}] 的 export_revenue_usd_bn 应为正数")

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

    #: ``commodity_import_share`` 的口径告警（2026-12-05 加）。
    #:
    #: 2026-12-05 抽验三个节点（FAOSTAT 谷物进口额 ÷ World Bank GDP），**全部偏高**：
    #: 2012 埃及 3.2% vs 实测 2.09%、2012 日本 0.8% vs 0.14%、1972 印度 1.2% vs 0.15%。
    #: 倍数 1.5—8 且方向一致，说明当初填的是「占贸易额」的量级而不是「占 GDP」。
    #:
    #: 为什么只能用警告、不能用错误：这条偏差**靠内部不变量检不出来**。我试过
    #: 「某类商品账单不得超过该国全部进口额」，37 个可校验节点全部通过（最大比值 0.27）——
    #: 也就是说这些值在自洽意义上完全成立，只有与外部统计比对才看得出错。
    #: 所以这里报的是「无出处」，让读者自己去决定信不信，而不是假装校验过了。
    #: 先做**发票核对**（2026-12-05）：填了账单 + GDP 的节点，占比由算式决定，
    #: 手填值必须与之一致（±10%）。两者都填却不一致，说明这张卡存在两套口径，
    #: 运行时按派生值算、读者按手填值读——**这类"两个真值"比一个错值更危险**。
    share_nodes: list[str] = []
    for actor in payload.get("actors") or []:
        if not isinstance(actor, dict):
            continue
        node_id = str(actor.get("id"))
        hand = float(actor.get("commodity_import_share") or 0)
        bill = float(actor.get("commodity_import_usd_bn") or 0)
        gdp = float(actor.get("gdp_usd_tn") or 0)
        computed = bill / (gdp * 1000.0) if bill > 0 and gdp > 0 else None
        if computed is not None:
            if hand > 0 and abs(hand - computed) > max(computed * 0.10, 1e-6):
                errors.append(
                    f"{node_id} 的 commodity_import_share={hand:g} 与账单算出的 "
                    f"{computed:.4f} 相差超过 10%：填了发票就不要再手填比值"
                )
        elif bill > 0:
            warnings.append(
                f"{node_id} 填了 commodity_import_usd_bn 但缺 gdp_usd_tn，占比无法派生"
            )
        if hand > 0 and computed is None:
            share_nodes.append(node_id)

    if share_nodes:
        calibration = payload.get("calibration")
        node_sourced = calibration.get("node_sourced") if isinstance(calibration, dict) else None
        verified_share = (
            {
                str(node)
                for node, names in node_sourced.items()
                if isinstance(names, list) and "commodity_import_share" in names
            }
            if isinstance(node_sourced, dict)
            else set()
        )
        unverified = [node for node in share_nodes if node not in verified_share]
        if unverified:
            head = "、".join(unverified[:5]) + ("…" if len(unverified) > 5 else "")
            warnings.append(
                f"commodity_import_share 有 {len(unverified)} 个节点无账单出处（{head}）："
                "2026-12-05 抽验 3 个节点，实测比卡片值低 1.5—8 倍（填的是「占贸易额」而非「占 GDP」）。"
                "该字段决定价格通道的国别次序，复核前价格型排序不可引用"
            )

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

    # ``calibration`` 与 ``epicenter_rent`` 同样必须放在 truth 块外面（2026-12-04 修）。
    # 与上面 ``price_shock`` 是同一个坑：情景卡（2026_* 那七张）没有 ground_truth，
    # 一旦这两段被嵌在 truth 里，它们的 calibration 声称就**一次都没被校验过**——
    # 而 ``calibration`` 的全部意义就是"这些数我声称有出处"。
    calibration = payload.get("calibration")
    if calibration is not None:
        if not isinstance(calibration, dict):
            errors.append("calibration 必须是对象")
        else:
            _FIN_ACTOR_FIELDS = {
                "annual_revenue_usd_bn",
                "revenue_usd_bn",
                "cogs_usd_bn",
                "gross_margin",
                "depreciation_usd_bn",
                "fixed_opex_usd_bn",
                "total_assets_usd_bn",
                "total_equity_usd_bn",
                "inventory_usd_bn",
                "cash_runway_days",
            }
            known = {item.name for item in profiles.get(str(payload.get("profile"))).node_fields}
            known |= {"power", "weight", "buffer_days"} | _FIN_ACTOR_FIELDS
            #: 卡片级参数的**已核**声明（2026-12-04 加）。
            #:
            #: 为什么需要单独一个键：``sourced``/``judgment`` 只能写节点字段名，
            #: 而 ``price_shock.multiple`` 这类卡片级参数同样需要标记"查到出处了没有"。
            #: 少了这个键只有两条路：要么把它塞进 ``sourced``（会被下面的校验拒绝），
            #: 要么只写在 ``basis`` 文本里（机器读不到，"已核"就退回人工声称）。
            #: 这个键不是新机制，只是让既有事实可被审计。
            #: **节点级**已核声明：``{节点 id: [字段名, ...]}``（2026-12-05 加）。
            #:
            #: 为什么需要它：``sourced`` 是**字段级**的——写进去就等于声称「这一列
            #: 所有节点都有出处」。但真实查证永远是节点级的：IEA 给的是成员国储备
            #: 天数，只覆盖美日德，不覆盖韩国菲律宾印度。于是只有两条路：
            #:   ① 把 ``stock_days`` 写进 ``sourced`` → 声称了不该声称的；
            #:   ② 什么都不写 → 查到的证据在库里留不下痕迹。
            #: 这个键就是第三条路：按节点记，每个节点各自独立。
            node_sourced = calibration.get("node_sourced") or {}
            if not isinstance(node_sourced, dict):
                errors.append("calibration.node_sourced 必须是 {节点 id: [字段名]} 的对象")
                node_sourced = {}
            actor_ids = {str(actor.get("id")) for actor in payload.get("actors") or [] if isinstance(actor, dict)}
            for node_id, names in node_sourced.items():
                if str(node_id) not in actor_ids:
                    errors.append(f"calibration.node_sourced 含未知节点：{node_id}")
                    continue
                if not isinstance(names, list):
                    errors.append(f"calibration.node_sourced[{node_id}] 必须是列表")
                    continue
                known_node = {
                    item.name for item in profiles.get(str(payload.get("profile"))).node_fields
                } | {"power", "buffer_days"} | _FIN_ACTOR_FIELDS
                for name in names:
                    if str(name) not in known_node:
                        errors.append(
                            f"calibration.node_sourced[{node_id}] 含未定义字段：{name}"
                        )

            reasoned = calibration.get("reasoned") or {}
            if not isinstance(reasoned, dict):
                errors.append("calibration.reasoned 必须是 {字段名: 论证文本} 的对象")
                reasoned = {}
            for name, text in reasoned.items():
                if str(name) not in REASONED_FIELDS:
                    errors.append(
                        f"calibration.reasoned 只接受 {'/'.join(REASONED_FIELDS)}"
                        f"（能查到的字段请写 sourced，不要用它替代查证），收到 {name}"
                    )
                    continue
                if not str(text).strip():
                    errors.append(f"calibration.reasoned[{name}] 是空的：空的论证等于没有论证")

            #: 论证的**证据类型**（2026-12-05 加）。缺省按 ``no-data`` 处理——
            #: 保守默认：不声明就当"没有任何公开统计"，而不是当"已用代理指标校验过"。
            #: 默认值的方向必须朝"更弱"，否则每个新写的论证都会自动获得一个
            #: 它没有的信用等级。
            bases = calibration.get("reasoned_basis") or {}
            if not isinstance(bases, dict):
                errors.append("calibration.reasoned_basis 必须是 {字段名: no-data|proxy-interval} 的对象")
                bases = {}
            for name, tag in bases.items():
                if str(name) not in reasoned:
                    errors.append(
                        f"calibration.reasoned_basis[{name}] 没有对应的论证：先写 reasoned 再标类型"
                    )
                    continue
                if str(tag) not in REASONED_BASES:
                    errors.append(
                        f"calibration.reasoned_basis[{name}] 只能是 {'/'.join(REASONED_BASES)}，收到 {tag}"
                    )

            #: **承重字段登记**（2026-12-05 加）。它就是"这张卡靠哪几个数字活着"的书面回答。
            #:
            #: 为什么必须落在卡片上而不是每次现算：现算要跑上百次仿真，报告会很慢；
            #: 而更根本的理由是——登记是一次确认。写下来的人等于承认"改这个数会改结论"，
            #: 这比一个自动算出、随时会变的列表更接近审阅的本意。
            pivotal = calibration.get("pivotal")
            if pivotal is not None:
                if not isinstance(pivotal, list):
                    errors.append("calibration.pivotal 必须是字段名列表")
                    pivotal = []
                pivotal_known = known | set(CARD_LEVEL_FIELDS)
                for name in pivotal:
                    if str(name) not in pivotal_known:
                        errors.append(f"calibration.pivotal 含未定义字段：{name}")

            signoff = calibration.get("signoff")
            if signoff is not None and str(signoff) not in SIGNOFF_LEVELS:
                errors.append(
                    f"calibration.signoff 只能是 {'/'.join(SIGNOFF_LEVELS)} 之一，收到 {signoff}"
                )
            card_level = calibration.get("card_level_sourced") or []
            if not isinstance(card_level, list):
                errors.append("calibration.card_level_sourced 必须是列表")
                card_level = []
            for name in card_level:
                if str(name) not in CARD_LEVEL_FIELDS:
                    errors.append(
                        f"calibration.card_level_sourced 含未知卡片级字段：{name}"
                        f"（允许：{'/'.join(CARD_LEVEL_FIELDS)}）"
                    )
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


