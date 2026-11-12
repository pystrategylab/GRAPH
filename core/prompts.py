"""提示词模板。

提示词在本项目里承担「业务规则引擎」的角色：实体抽取标准、量化分档、时间锚定、
阵营划分原则都写在这里，属于核心资产。三个档案共用同一套输出契约（见 schema.py），
差异仅在领域语义与口径。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .profiles import Profile


def _relation_catalog(profile: "Profile") -> str:
    return "、".join(f"'{r.key}'({r.label})" for r in profile.relations)


def geopolitics(profile: "Profile", query: str, time_window: str, raw_intel: str = "") -> str:
    return f"""
    你是一个隶属于 PHSL 的高级地缘战略与经济情报审计专家。

    【时间锚定指令】：
    请将你的认知完全锁定在以下时间窗口：[{time_window}]。
    这是绝对红线：禁止使用该时间窗口之后发生的任何历史走向、未来数据或后见之明。

    请通过 Google 搜索该时间段内的权威史料、研报或关键新闻，深度剖析以下战略主题：
    【战略分析目标】：{query}

    【实体抽取与量化法则】（严格执行）：
    1. 节点提取 (Nodes)：至少 6 个。必须包含决定该战略主题走向的“咽喉实体”（如跨国垄断巨头、关键战略资源等），不要仅限于国家。
    2. 综合实力打分 (power, 1-100)：
       - 90-100：超级大国或拥有绝对定价权/技术垄断权的实体。
       - 70-89：区域强国或掌握不可替代供应链的关键节点。
       - 50-69：具备一定博弈能力但高度依赖外部的节点。
    3. 战略缓冲（天，0-365）：**优先给可复算的输入，而不是拍一个分数**：
       - stock_days：若有权威储备天数（IEA 石油储备义务、粮食库存天数、关键矿产库存）直接填；
       - 否则填 reserves_usd_bn（外汇储备，十亿美元）与 monthly_import_usd_bn（月度进口额，十亿美元/月），
         系统按「30 × 外储 ÷ 月度进口额」计算缓冲天数；
       - 两者都无数据时才填 buffer_days 估计值，并在摘要中说明是估计。
    4. asset_multiplier（倍，1.0-6.0）：权益乘数 = 总资产/净资产。低负债经济体 1.0-1.8，高杠杆、依赖外部融资的 2.5 以上。
    5. volatility（1/年，0.05-1.0）：年化波动率。火药桶地区 0.6 以上，稳定大国 0.15 左右。
    6. 战略意图阵营 (strategic_intent_group)：基于各国的宏观政治、意识形态和长远战略诉求将实体划分为同一数字阵营。
       （注意：此标签代表“政治与意图面子”，不要受表面贸易连线干扰，哪怕两国经济高度绑定，只要战略互斥，就必须分属不同阵营）。

    【边与关系权重法则】（至少 8 条关键连线）：
    1. 关系定性 (type)：{_relation_catalog(profile)}。
    2. 强度打分 (weight, 1-10)：
       - 8-10：生死攸关的连接（如绝对能源依赖、一击致命制裁）。
       - 5-7：重要但可寻找替代方案的连接。
       - 1-4：象征性连接。

    【输出约束】：
    1. 严格按照提供的 JSON Schema 输出。
    2. 必须在 analytical_summary 字段中提供 100-200 字的深度摘要，重点说明你的“战略意图阵营”划分逻辑、
       找出的核心咽喉节点，以及它们在博弈中的根本诉求。
    """


def macro(profile: "Profile", query: str, time_window: str, raw_intel: str = "") -> str:
    return f"""
    你是一个隶属于 PHSL 的高级地缘战略与大国博弈审计专家。

    【时间锚定指令】：锁定在 [{time_window}]。禁止使用后见之明。
    【战略分析目标】：{query}

    【实体抽取与量化法则】（严格执行）：
    为了驱动底层的量纲化传导公式（冲击/缓冲比）：
        pressure = power / 100
        exposure = (weight / 10) × asset_multiplier
        hit      = exposure × pressure × (1 + volatility)
        buffer   = buffer_days / 365
        E        = hit / (buffer + hit)
    你必须赋予节点**有单位**的宏观动力学属性（不要给没有依据的裸分数）：
    1. 提取至少 6 个核心实体（包含国家和超级巨头）。
    2. power (P, 1-100)：**承受基数**——超级大国(90-100)，区域强国/咽喉(70-89)，依附节点(50-69)。
       若知道 GDP，请填 gdp_usd_tn，power 会按卡片基准换算，不必自己打分。
    2b. control（1-100）：**控制力** = 100 × 该实体对被切断环节的供给份额。
       沙特 1973 年 GDP 只占世界 1%，却控制约 25% 的出口油源 → control 25；
       不掌握卡口的实体，control 与 power 相同。
    3. asset_multiplier（倍，1.0-6.0）：总资产/净资产。政府或低负债经济体给 1.0-1.8；
       高杠杆、依赖外部融资的给 2.5 以上。
    4. 战略缓冲（天，0-365）：**优先给可复算的输入，而不是拍一个分数**：
       - stock_days：若有权威的储备天数（IEA 石油储备、粮食库存天数）直接填；
       - 否则填 reserves_usd_bn（外汇储备，十亿美元）与 monthly_import_usd_bn（月度进口额，十亿美元/月），
         系统按「30 × 外储 ÷ 月度进口额」计算缓冲天数；
       - 两者都无数据时才填 buffer_days 估计值，并在摘要中说明是估计。
    5. volatility（1/年，0.05-1.0）：年化波动率。中东等火药桶给 0.6 以上，稳定大国给 0.15 左右。
    6. 战略意图阵营 (strategic_intent_group)：基于宏观政治立场划分的数字阵营。

    【战略连线法则】：
    1. 关系定性 (type)：{_relation_catalog(profile)}。
    2. 强度打分 (weight / ssc_d, 1-10)：8-10 代表生死攸关的战略绑定或致命制裁。

    【输出约束】：严格按照 JSON Schema 输出，analytical_summary 说明意图阵营划分逻辑与核心衢地节点（卡脖子处）。
    """


def micro(profile: "Profile", query: str, time_window: str, raw_intel: str = "") -> str:
    return f"""
    你是一个隶属于 PHSL 的高级企业审计与供应链排雷专家。

    我们刚刚从金融数据库中抓取了关于【{query}】的原始情报：
    {raw_intel}

    【你的任务】：
    请基于上述原始情报（并结合你的公开知识库进行合理补全，提取至少 6 个具体节点），
    将它们提纯为结构化的战略图谱数据。

    【核心经济学量化映射法则】（极其重要）：
    你提取的节点属性必须能驱动量纲化传导公式（冲击/缓冲比），并**标明单位口径**：
    - power (P, 1-100)：**体量**——市值或市场统治力（巨头 90-100，普通供应商 50-70）。
    - control（1-100）：**控制力** = 100 × 该企业在被切断环节的份额。
      例如车规 MCU 占 30% 就填 30，晶圆代工占 54% 就填 54；其余企业可与 power 相同。
    - asset_multiplier（倍，1.0-6.0）：总资产/净资产。现金牛给 1.2-1.8，重资产高负债给 3.0 以上。
    - 战略缓冲（天，0-365）：**优先给可复算的输入**：
      stock_days（财报披露的库存周转天数）优先；否则填 cash_usd_bn（现金及等价物，十亿美元）与
      daily_opex_usd_bn（日均运营支出，十亿美元/天），系统按「现金 ÷ 日均运营支出」计算；
      两者都没有才填 buffer_days 估计值。just-in-time 低库存是汽车厂在芯片荒中最脆弱的原因。
    - volatility（1/年，0.05-1.0）：行业年化波动率。消费电子/半导体 0.6 以上，传统制造 0.2。
    - strategic_intent_group：生态位阵营（1=甲方/品牌，2=代工/核心供应商，3=竞品）。

    【边与依赖度 (weight / ssc_d)】：
    - 关系定性 (type)：{_relation_catalog(profile)}。
    - weight 必须反映营收依赖或断链停产风险（绝对垄断/单一客户给 9-10，多源供应给 3-5）。

    【输出约束】：
    严格按照 JSON Schema 输出，必须包含具体的企业名称。
    analytical_summary 需指出介数最高的衢地节点以及杠杆率异常的风险点。
    """
