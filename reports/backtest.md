# GRAPH 传导机制历史回测报告

基准案例 77 个，随机种子 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29，指标取多种子均值。

口径：只比较**受害者**（震中按定义必然折损，不参与排序）；overlap@3 = 模型受损前三与史实前三的交集比例；ρ 为共同节点的 Spearman 秩相关；幅度比 = 模型折损 / 史料折损 的中位数（1.0 为完全吻合）。

## 一、结论

定位：价格冲击沙盘。默认位的参考模型（经济公式（PHSL·量纲化））在 77 个历史案例上平均 overlap@3 = 0.81（均值最高的是期望值传导（去随机） 0.91，它在配对比较中**显著优于参考模型**（见 12.1）），方向性可用；受益方识别 66/70 个案例命中（替代边 + 稀缺租金）；其中 3 个价格型案例的**价格通道**幅度可与史料对账，但那个数是 `进口占比 × (m^(1+ε) − 1)` 的乘积（ε=-0.08 是按文献固定的短边进口需求弹性，不是从这些锚点反推的）——**右端三项全部外部给定，级联不参与**，因此既不为级联折损提供标定，也不是传导精度；其余案例只判方向。但**这 77 个案例里只有 40 个能把模型分出高下**（其余是「全体都对」「所有模型同分」或「受害者差异小于 5pp」，见第十二节）。震中已支持「先亏、后赚、再回落、再扩大」四段，收入与成本已分离（固定成本占比放大亏损），仍缺折价出口与替代产能建设这类具体成本项。

## 二、模型档位（同档内不可区分）

档位由**逐案例配对胜负 + 双边精确符号检验**决定（见 12.1），不是均值排名次：**只要上面有任何一个模型显著赢过我，我的档位就必须比它低**（偏序下界），同档内一律表述为「不可区分」。**注意跨档不代表可区分**——一个模型掉档只说明它被人显著赢过，不说明它比同档低一位的那个差；两个模型之间到底能不能分，只看 12.1 里那一对的具体胜负。

| 档 | 传导模型 | 平均 overlap@3 | 平均 ρ | 通过案例 | 案例数 |
| --- | --- | --- | --- | --- | --- |
| 1 | 期望值传导（去随机） | 0.91 | 0.78 | 74 | 77 |
| 2 | SIR 仓室传播 | 0.84 | 0.61 | 70 | 77 |
| 2 | 经济公式（PHSL·量纲化） | 0.81 | 0.68 | 65 | 77 |
| 3 | 固定概率级联（朴素基线） | 0.76 | 0.46 | 60 | 77 |
| 4 | 阈值级联（Watts） | 0.65 | 0.33 | 55 | 77 |

### 期望值传导怎么读（去随机对照）

它不是为了「更准」而加的，而是为了回答另一个问题：**把随机性去掉，排序会不会变**。同一想定每次给出完全相同的结果（跨全部案例实测跨种子标准差 = 0），代价是不再有「可能完全不发生」这一档——它算的是期望，不是一次实现。

节点级损害与「经济公式跑 40 个种子的均值」平均差 **0.2–1.3 个百分点**（最大 4.1，出现在一个双峰节点上），所以两者的分歧在**排序的临界位**上，不在强弱判断上。上表里它们落在**同一档**——均值差 0.01 换一批种子就会翻（经济公式在同一案例上的区间就是 0.67–1.00），这正是不许按均值排名次的原因（见 12.1）。期望值模型的价值不在分数更高，而在**那个分数不会动**。

### 触顶检查（通道饱和）

利润率为负时会被压到下限（`transmission.min_margin`）。此时 `damage` 显示的是**封顶值**，同一案例里只要有多个节点一起触顶，它们在表里的先后顺序就只是排序函数的副产物，**不构成强弱判断**。这一节是每次回测都跑的检查，不是只在出问题时才出现。

| 案例 | 触顶节点（任一模型、任一种子触发即计入） |
| --- | --- |
| 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊） | 2 个：MID、SMALL |
| 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | 1 个：PAK |
| 2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打） | 1 个：EGY |
| 2011 美国杜宾修正案（借记卡交换费上限） | 1 个：CONSUMER |
| 2018 美国洗衣机保障措施（配额 + 累进关税） | 1 个：US_CONSUMER |

### 分冲击类型

本系统的定位是**价格冲击沙盘**：只有价格型冲击提供可对账的幅度，其余类型只判方向。

| 冲击类型 | 案例数 | 固定概率级联 | 经济公式 | 期望值传导 | SIR 仓室传播 | 阈值级联 | 覆盖 | 报幅度 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 价格冲击 | 14 | 0.83 | 0.85 | 0.93 | 0.90 | 0.81 | 够 | 是 |
| 物理断供 | 21 | 0.69 | 0.69 | 0.82 | 0.80 | 0.61 | 够 | 否 |
| 市场准入 | 28 | 0.75 | 0.83 | 0.93 | 0.83 | 0.51 | 够 | 否 |
| 监管成本 | 14 | 0.80 | 0.93 | 0.98 | 0.83 | 0.83 | 够 | 否 |


## 三、输入可信度

| 案例 | 已溯源（可复算） | 判断值（无外部数据） |
| --- | --- | --- |
| 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿） | — | control、self_sufficiency、export_markets、export_to_shock_share、fixed_cost_share、stock_days |
| 1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋 | export_to_shock_share | control、export_markets、fixed_cost_share |
| 1967—1975 苏伊士运河关闭（八年） | — | buffer_days、control、gdp_usd_tn |
| 1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化 | — | control、self_sufficiency、export_markets、export_to_shock_share、fixed_cost_share、stock_days |
| 1972 苏联大规模购粮（小麦价格翻倍） | — | net_exporter、producer_impairment、commodity_import_share、commodity_export_share、buffer_days、control、power、gdp_usd_tn |
| 1973 第一次石油危机 | buffer_days、commodity_import_share、gdp_usd_tn、monthly_re_export_usd_bn、stock_days | asset_multiplier、control、fixed_cost_share、geographic_risk、indexation、self_sufficiency、volatility、commodity_export_share、producer_impairment |
| 1979 第二次石油危机 | buffer_days、commodity_import_share | asset_multiplier、conflict_sensitivity、control、fixed_cost_share、geographic_risk、indexation、power、self_sufficiency、volatility |
| 1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员 | — | control、self_sufficiency、export_markets、export_to_shock_share、fixed_cost_share、stock_days |
| 1980 美国对苏粮食禁运（规则制定方与本国农场同时受损） | — | control、gdp_usd_tn、stock_days、export_markets、export_to_shock_share |
| 1984—1988 两伊「油轮战」（波斯湾航运风险） | — | buffer_days、control、gdp_usd_tn、reserve_currency_issuer |
| 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | export_to_shock_share | control、export_markets、fixed_cost_share |
| 1988 美国大旱（粮食价格冲击） | — | buffer_days、commodity_export_share、commodity_import_share、control、gdp_usd_tn、producer_impairment |
| 1990 海湾战争油价冲击（伊拉克入侵科威特） | reserve_currency_issuer | commodity_import_share、commodity_export_share、self_sufficiency、buffer_days、control、power、gdp_usd_tn |
| 1995—1996 全球谷物价格冲高 | — | buffer_days、commodity_export_share、commodity_import_share、control、gdp_usd_tn、producer_impairment |
| 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑） | reserves_usd_bn、monthly_import_usd_bn、external_debt_gdp | control、fixed_cost_share、fx_debt_share、financial_openness |
| 1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池 | — | control、self_sufficiency、export_markets、export_to_shock_share、fixed_cost_share、stock_days |
| 1999 台湾集集地震（全球电子供应链断点） | — | fixed_cost_share、volatility、control、power、approved_capacity_share |
| 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单） | export_to_shock_share | control、export_markets、fixed_cost_share |
| 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊） | — | power、control、asset_multiplier、volatility、fixed_cost_share、approved_capacity_share、regulatory_burden |
| 2005 卡特里娜飓风（墨西哥湾油气停产） | — | buffer_days、commodity_export_share、commodity_import_share、control、gdp_usd_tn、self_sufficiency |
| 2007—2008 全球粮食价格危机（出口禁令叠加） | — | net_exporter、commodity_import_share、commodity_export_share、buffer_days、control、power、gdp_usd_tn |
| 2008 雷曼破产与全球汽车制造业信贷冻结 | cash_usd_bn、daily_opex_usd_bn、asset_multiplier | control、fixed_cost_share、power、volatility |
| 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | gdp_usd_tn | power、control、asset_multiplier、volatility、fixed_cost_share、geographic_risk、indexation、self_sufficiency、reserves_usd_bn、monthly_import_usd_bn、commodity_import_share、commodity_export_share |
| 2010—2013 中国稀土出口限制 | — | buffer_days、control、export_markets、export_to_shock_share、gdp_usd_tn |
| 2010 多德-弗兰克法案（社区银行合规成本） | — | fixed_cost_share、volatility、control、power、approved_capacity_share |
| 2010 冰岛火山灰（欧洲空运中断） | — | buffer_days、control |
| 2010 REACH 首个注册截止期（无数据即无市场） | — | power、control、asset_multiplier、volatility、fixed_cost_share、approved_capacity_share、regulatory_burden |
| 2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打） | gdp_usd_tn | power、control、asset_multiplier、volatility、fixed_cost_share、geographic_risk、indexation、self_sufficiency、reserves_usd_bn、monthly_import_usd_bn、stock_days、commodity_import_share、commodity_export_share |
| 2011 美国杜宾修正案（借记卡交换费上限） | — | power、control、asset_multiplier、volatility、fixed_cost_share、approved_capacity_share、regulatory_burden |
| 2011 泰国洪灾硬盘断供 | buffer_days | control、power、asset_multiplier、volatility |
| 2011 日本地震供应链中断 | gdp_usd_tn、stock_days | asset_multiplier、buffer_days、control、volatility |
| 2012 德国 EEG 补贴下调（光伏参与权重新定价） | — | fixed_cost_share、volatility、control、power、approved_capacity_share |
| 2012 伊朗 SWIFT 排除与欧美石油金融次级制裁 | reserves_usd_bn、monthly_import_usd_bn、external_debt_gdp | control、fixed_cost_share、swift_dependency |
| 2012—2014 日本 FIT 上网电价下调 | — | approved_capacity_share、control、fixed_cost_share |
| 2012 西班牙光伏补贴暂停与追溯削减 | — | fixed_cost_share、volatility、control、power、approved_capacity_share |
| 2012 美国中西部干旱（玉米大豆减产） | — | commodity_import_share、commodity_export_share、buffer_days、control、producer_impairment、power、gdp_usd_tn |
| 2013—2019 巴塞尔 III 资本与流动性要求 | — | approved_capacity_share、control、fixed_cost_share |
| 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价） | approved_capacity_share、buffer_days、control | fixed_cost_share、asset_multiplier、volatility、power、regulatory_burden |
| 2013 西班牙「太阳能税」（自发自用收费） | — | approved_capacity_share、control、fixed_cost_share |
| 2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场） | export_markets | power、control、asset_multiplier、volatility、fixed_cost_share、export_to_shock_share |
| 2018—2019 中国对美出口报复（美国农场与出口商受害） | — | control、gdp_usd_tn、stock_days、export_markets、export_to_shock_share |
| 2018 GDPR 生效（同意与数据合规重塑在线广告） | — | power、control、asset_multiplier、volatility、fixed_cost_share、approved_capacity_share、regulatory_burden |
| 2017—2018 乐视与金立资金链断裂波及手机供应链 | cash_usd_bn、daily_opex_usd_bn、asset_multiplier | control、fixed_cost_share、power、volatility |
| 2018 美国退出伊核协议与原油二级制裁重启（2026 美伊解禁镜像史料） | export_to_shock_share | control、export_markets、fixed_cost_share |
| 2018 MiFID II（欧盟金融工具市场指令二） | — | approved_capacity_share、control、fixed_cost_share |
| 2018 中美贸易战 | buffer_days、export_markets、export_to_shock_share | asset_multiplier、geographic_risk、power、volatility |
| 2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配） | reserves_usd_bn、monthly_import_usd_bn、external_debt_gdp | control、fixed_cost_share、fx_debt_share |
| 2018—2019 美国 301 关税下的消费电子与制造企业出海迁移 | export_to_shock_share、cash_usd_bn、daily_opex_usd_bn、asset_multiplier | control、export_markets、fixed_cost_share、power、volatility |
| 2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单） | export_to_shock_share | control、export_markets、fixed_cost_share |
| 2018 美国洗衣机保障措施（配额 + 累进关税） | export_markets | power、control、asset_multiplier、volatility、fixed_cost_share、export_to_shock_share |
| 2019—2020 波音 737 MAX 全球停飞与航空供应链停产 | cash_usd_bn、daily_opex_usd_bn、stock_days、asset_multiplier | control、fixed_cost_share、power、volatility |
| 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | approved_capacity_share、buffer_days、control | fixed_cost_share、asset_multiplier、volatility、power、regulatory_burden |
| 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流） | export_to_shock_share | control、export_markets、fixed_cost_share |
| 2019 日韩半导体材料管制 | buffer_days | control、power、asset_multiplier、volatility |
| 2020—2021 汽车芯片断供 | — | approved_capacity_share、control、fixed_cost_share |
| 2020 中澳大麦、煤炭与葡萄酒贸易限制（市场多元化与全球货流再平衡） | export_to_shock_share | control、export_markets、fixed_cost_share |
| 2020 华为海思断供台积电代工（企业级科技脱钩危机） | cash_usd_bn、daily_opex_usd_bn、asset_multiplier、export_to_shock_share | control、export_markets、fixed_cost_share、power、volatility |
| 2021 中国可再生能源补贴退坡与平价上网 | — | approved_capacity_share、control、fixed_cost_share |
| 2021 全球芯片荒 | stock_days | asset_multiplier、buffer_days、control、fixed_cost_share、power、volatility |
| 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | cash_usd_bn、daily_opex_usd_bn、asset_multiplier | control、export_markets、export_to_shock_share、fixed_cost_share、power、volatility |
| 2021 恒大商票违约与地产供应链账期挤兑 | cash_usd_bn、daily_opex_usd_bn、asset_multiplier | control、fixed_cost_share、power、volatility |
| 2021 全球天然气短缺（LNG 争夺） | — | buffer_days、commodity_export_share、commodity_import_share、control、gdp_usd_tn、reserve_currency_issuer、self_sufficiency |
| 2021 欧菲光移出苹果供应链（单一超大客户砍单危机） | cash_usd_bn、daily_opex_usd_bn、stock_days、asset_multiplier | control、fixed_cost_share、power、volatility |
| 2021 长赐号搁浅堵塞苏伊士运河 | — | buffer_days、control、power、gdp_usd_tn |
| 2022 欧洲能源危机 | buffer_days、commodity_import_share、gdp_usd_tn、monthly_re_export_usd_bn | asset_multiplier、control、fixed_cost_share、geographic_risk、indexation、self_sufficiency、volatility |
| 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | cash_usd_bn、daily_opex_usd_bn、asset_multiplier | control、stock_days、fixed_cost_share、power、volatility |
| 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | reserves_usd_bn、monthly_import_usd_bn、external_debt_gdp | control、fixed_cost_share、fx_debt_share |
| 2022 全球化肥短缺（天然气→合成氨断链） | — | approved_capacity_share、control、fixed_cost_share |
| 2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡） | — | approved_capacity_share、control、fixed_cost_share |
| 2022 密西西比河水位下降（内河航运中断） | — | buffer_days、control、gdp_usd_tn |
| 2022 俄罗斯 SWIFT 排除与外储冻结（次级清算制裁与摇摆转口） | reserves_usd_bn、monthly_import_usd_bn、external_debt_gdp | control、fixed_cost_share、swift_dependency |
| 2022 乌克兰粮食出口受阻（黑海走廊） | — | buffer_days、commodity_export_share、commodity_import_share、control、gdp_usd_tn |
| 2022 美国对华先进芯片出口管制 | — | buffer_days、control、export_markets、export_to_shock_share |
| 2023 加州净计量 3.0（户用光伏参与权重新定价） | approved_capacity_share、buffer_days、control | regulatory_burden、fixed_cost_share、asset_multiplier、volatility、power |
| 2023 红海航运中断 | buffer_days、gdp_usd_tn | asset_multiplier、control、geographic_risk、volatility |
| 2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机 | cash_usd_bn、daily_opex_usd_bn、asset_multiplier | control、fixed_cost_share、power、volatility |
| 2023—2024 巴拿马运河干旱限行 | — | buffer_days、control、power、gdp_usd_tn |

读法：**只有 `sourced` 列表里的字段有出处**。`power` / `asset_multiplier` / `volatility` 目前全部是判断值——这也是幅度仍然对不准的根源：结构可算，标度不可算。

**但「判断值」不等于「结论悬空」**：`python run_params_audit.py` 会把每个字段 ±50% 扫一遍，分出「承重／惰性／接线但从未通电」三类（见 `reports/parameters.md`）。其中一项结论直接关系到这张表：`physical` 缓冲口径在本库 76 条传损害的边里有 33 条**回落成了声明的默认值**（卡片写 `stock_days: 0`，而 `derive.physical` 把 0 当成「没有观测值」），涉及 1973/1979/2018/2022/红海五个案例的主要进口国。也就是说这些案例表里的 `physical` 口径名，与实际算式并不一致。

**还有一条更根本的**：把 `severity_scale`（原 `max_damage`）按 ±30% 扫一遍会发现，本库 8/10 个案例的最大受害者折损**近似正比于这个系数**（弹性 > 0.85，见 `reports/parameters.md` §四）。正比意味着这些案例**无法**为它提供标定——史料说「损失 30%」，你只要把系数调成 30%/几何 就拟合上了，任何观测都能被任意系数解释。所以这张表里的百分比，正确读法是「由几何与一个无依据的斜率相乘得到的一组数」，**能横向比排序（但排序本身对该斜率的敏感性见 `reports/parameters.md` §四），不能纵向当预测**。

## 四、逐案例明细

### 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿）（1811年—1840年（英国棉纺动力织布机从数千台扩张至十万余台））

- 震中：蒸汽动力织布机与棉纺工厂体系（技术冲击源）
- 时间尺度：每步 180 天（6 步 ≈ 1080 天）
- 情景：第一次工业革命中蒸汽动力织布机规模化替代手工织布机，导致英国约 25 万手工织工实际工资在二十余年间腰斩并触发卢德运动与乡村家庭纺织副业瓦解； 大量失血织工涌入城镇低端散工与码头苦力池压低普通劳动者薪资（经济史称「恩格斯停顿」），教区济贫财政承压，而机械维护技师与棉纺工厂资本逆势受益。

- 史实受损排序：手工织布工群体（直接高替代暴露） > 乡村家庭纺织作坊与副业农户（一二跳瓦解） > 城镇低端散工与码头苦力池（二三跳溢出内卷） > 教区济贫税与地方赈济财政池（末端承压）
- 史实受益方：蒸汽机械维护技师、工厂技工与棉纺资本（结构受益方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.88 | 0.67–1.00 | 0.80 | — | 手工织布工群体（直接高替代暴露） > 乡村家庭纺织作坊与副业农户（一二跳瓦解） > 城镇低端散工与码头苦力池（二三跳溢出内卷） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.80 | 0.67–1.00 | 0.88 | — | 手工织布工群体（直接高替代暴露） > 乡村家庭纺织作坊与副业农户（一二跳瓦解） > 教区济贫税与地方赈济财政池（末端承压） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 手工织布工群体（直接高替代暴露） > 乡村家庭纺织作坊与副业农户（一二跳瓦解） > 城镇低端散工与码头苦力池（二三跳溢出内卷） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | -0.20 | — | 教区济贫税与地方赈济财政池（末端承压） > 手工织布工群体（直接高替代暴露） > 乡村家庭纺织作坊与副业农户（一二跳瓦解） | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | — | — | — | 未命中 |

依据：英国议会 1834 调查与 Allen (2009) 显示，手工织布工实际周薪暴跌超 50% 最惨，乡村家庭纺织副业随之解体，溢出劳动力压低城镇散工实际工资长达十余年，教区济贫财政滞后承压；机械运维技师与工厂资本显著受益。

出处：{'Robert C. Allen (2009), "Engels\' Pause': 'Technical Change, Capital Accumulation, and Inequality in the British Industrial Revolution", Explorations in Economic History'}；U.K. Parliamentary Select Committee on Hand-Loom Weavers' Petitions (1834–1835)；Gregory Clark (2005), "The Condition of the Working Class in England, 1209–2004", Journal of Political Economy

### 1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋（1930年6月—1931年6月）

- 震中：美国（关税发起方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：1930 年 6 月美国签署《斯姆特-霍利关税法》将应税商品平均关税推高至近 60%，引发加拿大、欧洲与拉美超过 25 个经济体连锁报复。高度依赖美国市场的加拿大与古巴出口骤降，德国工业出口受挫并加剧偿债危机；英联邦通过 1932 渥太华帝国特惠内部转向，澳大利亚相对承接对英农产品份额，美国自身农产品与工业品亦承受显著报复性需求回流。
- 史实受损排序：加拿大 > 古巴（单一蔗糖出口依赖） > 德国 > 法国 > 英国（英联邦缓冲）
- 排序口径：对美市场准入丧失与双边出口萎缩深度排序
- 史实受益方：澳大利亚（帝国特惠承接方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.97 | 0.67–1.00 | 0.64 | — | 古巴（单一蔗糖出口依赖） > 德国 > 加拿大 | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.89 | — | 古巴（单一蔗糖出口依赖） > 加拿大 > 德国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.90 | — | 古巴（单一蔗糖出口依赖） > 加拿大 > 德国 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.67 | — | 古巴（单一蔗糖出口依赖） > 德国 > 加拿大 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.67 | — | 古巴（单一蔗糖出口依赖） > 德国 > 加拿大 | 方向命中 |

依据：1930—1932 年对美高出口依赖的加拿大与古巴出口萎缩最剧烈（古巴糖业崩盘、加拿大对美出口暴跌逾五成），德国工业出口剧减并引爆金融紧缩，法英相对分散并借殖民/英联邦体系部分缓冲，澳大利亚在帝国特惠中相对受益。

备注：1930 斯姆特-霍利关税非星型多跳历史卡：补齐 tariff 工具池并示范关税报复反向需求回流。

出处：{'Irwin, D. A. (2011), Peddling Protectionism': 'Smoot-Hawley and the Great Depression, Princeton University Press'}；League of Nations World Economic Survey (1931—1932) — Bilateral Trade Collapse & Retaliatory Tariffs；Crucini & Kahn (1996), Tariffs and Aggregate Economic Activity, Journal of Monetary Economics

### 1967—1975 苏伊士运河关闭（八年）（1967年6月—1975年6月）

- 震中：埃及
- 时间尺度：每步 365 天（6 步 ≈ 2190 天）
- 情景：六日战争后苏伊士运河关闭八年，所有亚欧海运绕行好望角，航程增加约两周、运费与保险上升；波斯湾产油国对欧出口成本显著抬升。
- 史实受损排序：埃及 > 英国 > 日本 > 意大利 > 印度
- 史实受益方：南非

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.39 | 0.33–0.67 | 0.65 | — | 英国 > 印度 > 意大利 | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.36 | 0.33–0.67 | 0.52 | — | 英国 > 印度 > 意大利 | 部分命中 |
| 期望值传导（去随机） | 0.33 | 0.33–0.33 | 0.53 | — | 英国 > 印度 > 意大利 | 部分命中 |
| SIR 仓室传播 | 0.33 | 0.33–0.33 | 0.71 | — | 英国 > 印度 > 意大利 | 部分命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | 0.71 | — | 英国 > 印度 > 意大利 | 部分命中 |

依据：埃及同时失去运河收入，受损最重；英国与日本对亚欧航线依赖最深，运费与在途资金占用上升；南非因绕行补给受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

本卡是**长期通道关闭**（8 年），与 2023 红海（数月）在时间尺度上不同，step_days 取 365。

出处：Suez Canal Authority：1967—1975 关闭与复航记录；UNCTAD Review of Maritime Transport 1970s；行业史料：绕行好望角的航程与成本比较

### 1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化（1970年—2000年（美国 ATM 从零普及至超 40 万台））

- 震中：ATM 自动取款机与电子支付网络（技术冲击源）
- 时间尺度：每步 180 天（6 步 ≈ 1080 天）
- 情景：ATM 自动取款机普及后，单家银行网点所需现金柜员人数下降约三分之一，后台纯现金清点、纸质支票录入与纯现金窗口外包岗大幅收缩； 但借助单网点运营成本下降，银行得以在城市增设更多零售网点，成功完成技能升维的综合关系柜员转向理财、信贷与高信任客户咨询（杰文斯悖论边界案例）， ATM 设备运维工程师与零售财富顾问则逆势增长。

- 史实受损排序：纯存取款现金核对与后台票据录入员（高替代暴露） > 纸质支票手工清算与押运外包链（二跳萎缩） > 单一现金业务型传统储蓄网点（二跳成本挤压） > 升维转型的综合关系/理财咨询柜员（高技能壁垒缓冲）
- 史实受益方：ATM 硬件运维工程师与零售财富顾问（结构受益方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.78 | 0.33–1.00 | 0.32 | — | 纸质支票手工清算与押运外包链（二跳萎缩） > 纯存取款现金核对与后台票据录入员（高替代暴露） > 升维转型的综合关系/理财咨询柜员（高技能壁垒缓冲） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.96 | 0.67–1.00 | 0.88 | — | 纯存取款现金核对与后台票据录入员（高替代暴露） > 纸质支票手工清算与押运外包链（二跳萎缩） > 单一现金业务型传统储蓄网点（二跳成本挤压） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 纯存取款现金核对与后台票据录入员（高替代暴露） > 纸质支票手工清算与押运外包链（二跳萎缩） > 单一现金业务型传统储蓄网点（二跳成本挤压） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.20 | — | 单一现金业务型传统储蓄网点（二跳成本挤压） > 纸质支票手工清算与押运外包链（二跳萎缩） > 纯存取款现金核对与后台票据录入员（高替代暴露） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.20 | — | 单一现金业务型传统储蓄网点（二跳成本挤压） > 纸质支票手工清算与押运外包链（二跳萎缩） > 纯存取款现金核对与后台票据录入员（高替代暴露） | 方向命中 |

依据：Bessen (2015) 与 BLS 数据表明，ATM 显著替代了纯机械现金核对与纸质支票清分岗，单一现金网点承压；但成功向理财/信贷关系咨询升维的综合柜员受损最轻、行业总规模借助新开网点得以稳住，设备运维与财富顾问显著受益。

出处：James Bessen (2015), "Toil and Technology", IMF Finance & Development / Learning by Doing (Yale University Press)；U.S. Bureau of Labor Statistics (BLS) — Bank Tellers & Financial Clerks Employment Series (1970–2010)；Federal Reserve Payments Study — Decline of Paper Check Clearing Volume

### 1972 苏联大规模购粮（小麦价格翻倍）（1972年7月—1973年6月）

- 震中：苏联
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：苏联因连续歉收在国际市场秘密大量购入小麦（约 1,800—2,000 万吨），美国、加拿大、澳大利亚库存骤降，全球小麦价格在一年内翻倍以上，史称「Great Grain Robbery」。这是战后第一次由单一买家引发的全球粮价冲击。
- 史实受损排序：孟加拉国 > 埃及 > 印度 > 日本
- 史实受益方：美国、加拿大、澳大利亚、阿根廷

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.69 | 0.67–1.00 | 0.55 | — | 孟加拉国 > 日本 > 印度 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.79 | 0.67–1.00 | 0.70 | — | 孟加拉国 > 埃及 > 日本 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 孟加拉国 > 埃及 > 印度 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.60 | — | 埃及 > 孟加拉国 > 日本 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.60 | — | 埃及 > 孟加拉国 > 日本 | 方向命中 |

依据：孟加拉国与埃及进口依赖度最高且财政补贴能力弱，受冲击最重；印度自给率较高、日本购买力强，受损相对轻；出口四国同时获得涨价收益。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：USDA Foreign Agricultural Service：1972 年度苏联谷物采购统计；Lester R. Brown：'The Great Grain Robbery'（1974）；FAO Commodity Review and Outlook 1973；Chicago Board of Trade 小麦年度均价 1950—2002（Earth Policy Institute 整理）；FAOSTAT：各国谷物进口额（2012 埃及 58.45 亿、日本约 87.3 亿美元；1972-73 印度 1.053 亿美元）；World Bank：各国 GDP 现价美元（2012 埃及 2791 亿、日本 6.20 万亿；1972 印度约 715 亿）

### 1973 第一次石油危机（1973年10月—1974年6月）

- 震中：沙特阿拉伯
- 时间尺度：每步 40 天（6 步 ≈ 240 天）
- 情景：第四次中东战争后，OAPEC 对美、荷实施石油禁运，油价由约 3 美元/桶升至约 12 美元/桶，工业国出现滞胀。
- 史实受损排序：日本 > 意大利 > 英国 > 法国 > 西德 > 美国 > 荷兰
- 排序口径：1974—1975 年工业产出下滑 + 通胀冲击（产出与通胀口径，不是贸易条件损失）
- 史实受益方：沙特阿拉伯、伊朗、苏联、伊拉克、科威特、利比亚、阿拉伯联合酋长国

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.67 | 0.67–0.67 | 0.11 | 0.9× | 英国 > 荷兰 > 日本 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.83 | 0.33–1.00 | 0.71 | 0.9× | 意大利 > 西德 > 英国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.93 | 0.9× | 日本 > 英国 > 意大利 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.11 | 0.9× | 英国 > 荷兰 > 日本 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.11 | 0.9× | 英国 > 荷兰 > 日本 | 方向命中 |

依据：按 1974—1975 年工业产出下滑与通胀冲击幅度排序：日本（石油近乎全部进口，CPI 1974 年 +23%、GDP 负增长）最重，意大利次之，英国受通胀与罢工叠加，法国、西德居中，美国因国内产油与油价管制相对最轻。

备注：荷兰同时是格罗宁根天然气出口国，禁运冲击与天然气收入相互抵消，净影响在史料中有分歧，故排在末位并标注为不确定。 buffer_days 由「30 × 外储 ÷ 月度进口额」计算（1973 年末储备、当年进口额/12），输入值属年度口径估计，置信度中等；可对照 IMF IFS 修正后重算。 储备口径修正（史料核对）：1973 年 IEA 尚未成立（1974 年才成立），各国没有战略储备义务，只有商业库存，故 stock_days 统一取 45 天（美国 60 天），不再用「外储 ÷ 进口」的金融口径——后者会算出日本 115 天，与「当时缺乏战略储备」的史实冲突。 **2026-11-15 出口收益侧补线（口径变更，会改读数）**：此前 SAU / IRN / SUN 只填了 `commodity_import_share`（=0），没有任何出口项，收益全部靠 `epicenter_rent` 与两条 relay 边的 `rent` 系数（0.35 / 0.30）近似——结果是 1973 沙特（石油收入当年翻数倍） 在界面只剩 +2.8%，且被错误标注为「承接转单」。现在改为走已有机制 `commodity_export_share ×（账单倍数 − 1）×(1 − producer_impairment)`， 并把两条 relay 边的 rent 降到 0.10 / 0.05（价格租金主体由出口占比承担，避免重复计数）。 影响面：本卡的收益侧读数、`price_share` 坐标（进而同构距离）与回测名次都可能变， 属于机制接线而非调参；历史读数不再可比。

出处：OECD Economic Outlook, 1974—1975；M. Yergin, The Prize (1991), 第 30—32 章；IMF Annual Report 1974；EIA Monthly Energy Review：International Crude Oil Production for Major Petroleum Producing Countries, 1973（沙特 7,596、伊朗 5,861、科威特 3,020、利比亚 2,175、伊拉克 2,018、阿联酋 1,535 千桶/日；世界 55,755、OPEC 30,965）

### 1979 第二次石油危机（1978年11月—1980年12月）

- 震中：伊朗
- 时间尺度：每步 125 天（6 步 ≈ 750 天）
- 情景：伊朗革命导致其石油出口中断，油价由 13 美元/桶升至 34 美元/桶；1980 年两伊战争爆发造成二次冲击，工业国陷入滞胀。
- 史实受损排序：意大利 > 英国 > 美国 > 法国 > 西德 > 日本
- 排序口径：1980 年 CPI + 衰退与失业深度（通胀与失业口径）——与下方幅度锚的贸易条件口径**不是同一个量**，日本在两套口径里一头一尾
- ⚠ **稳定性 58%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：意大利(100%)、日本(100%)、美国(92%)
- 史实受益方：沙特阿拉伯、伊朗

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.59 | 0.33–0.67 | 0.08 | 1.1× | 意大利 > 日本 > 英国 | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.56 | 0.00–0.67 | -0.25 | 1.1× | 日本 > 意大利 > 美国 | 部分命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | -0.37 | 1.1× | 日本 > 美国 > 意大利 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.23 | 1.1× | 意大利 > 日本 > 英国 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.60 | 1.1× | 意大利 > 英国 > 法国 | 方向命中 |

依据：1980 年 CPI：意大利 21.2%、英国 18.0%、美国 13.5%、法国 13.6%、西德 5.4%、日本 7.8%；叠加 1980—1982 衰退与失业，南欧与英国受损最久；日本凭节能与日元升值受创最轻。 **排序口径与幅度口径不一致，两件事都真实（2026-11-13 记）**：上表按 CPI + 衰退排，日本最轻；但按贸易条件 损失（本卡 magnitude 的口径）日本 2.87% 是第二重，英国反而只有 0.91%。日本承受了很大的第一轮购买力转移， 却用节能、日元升值与出口量把通胀和失业压住了。所以**本卡的排序检验「谁的通胀与衰退更重」，幅度检验 「谁的第一轮购买力转移更大」，两者不可互相印证**——排序表里日本垫底，不构成对贸易条件通道的否定。

备注：与 1973 的差别在于：日本已完成节能改造且日元升值，抗冲击能力明显提升，因此史实排序里日本最轻、南欧最重。幅度数据（CPI 与产出混杂）不足，本卡只提供方向。 **时间轴偏粗（2026-11-19 登记）**：本卡是 125 天一步、6 步覆盖 750 天，是全部 23 张卡里最粗的一档， 超过新加的步长警戒线（120 天）。它没有触顶——价格型走确定性通道，级联只影响少数节点—— 所以暂不改。若日后要重切（建议 60 天一步、12 步），**必须同步缩放 `epicenter_rent`**： 现在是 after_steps 2 / decay_after 4，按 125 天一步算等于 250 / 500 天； 换成 60 天一步就要改成 4 / 8，否则「先亏后赚」的时间形状会被悄悄压短一半。

出处：OECD Economic Outlook 1980—1981；IEA Oil Market Report 1980；D. Yergin, The Prize (1991), 第 33—35 章

### 1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员（1980年—1995年（VisiCalc / Lotus 1-2-3 / Excel 普及窗口））

- 震中：电子表格（VisiCalc / Excel）与 PC 办公套件（技术冲击源）
- 时间尺度：每步 180 天（6 步 ≈ 1080 天）
- 情景：个人电脑与电子表格软件普及彻底颠覆了企业财务手工算账与文书打字流程：美国纯手工记账员（Bookkeeping & Accounting Clerks） 在十余年间净减少约 40 万个岗位，企业打字室与初级表格汇总主管同步大幅萎缩，传统纸质账簿印刷商遭受二跳需求收缩； 与此同时，高级财务分析师、管理会计与企业战略咨询岗位爆发增长，成为「白领初级执行岗腰斩、高阶决策岗扩容」的经典历史范本。

- 史实受损排序：手工总账记账员与基础核算文员（1 跳最高替代） > 企业打字室、油印与基础文秘池（1 跳高替代） > 初级核数汇总与部门表格协调主管（1+2 跳扁平化） > 传统纸质账簿、台式计算器与印刷耗材商（2 跳萎缩）
- 史实受益方：高级财务分析师、管理会计与商业建模顾问（结构受益方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.72 | 0.67–1.00 | -0.48 | — | 传统纸质账簿、台式计算器与印刷耗材商（2 跳萎缩） > 初级核数汇总与部门表格协调主管（1+2 跳扁平化） > 手工总账记账员与基础核算文员（1 跳最高替代） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 1.00 | — | 手工总账记账员与基础核算文员（1 跳最高替代） > 企业打字室、油印与基础文秘池（1 跳高替代） > 初级核数汇总与部门表格协调主管（1+2 跳扁平化） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 手工总账记账员与基础核算文员（1 跳最高替代） > 企业打字室、油印与基础文秘池（1 跳高替代） > 初级核数汇总与部门表格协调主管（1+2 跳扁平化） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | -0.80 | — | 传统纸质账簿、台式计算器与印刷耗材商（2 跳萎缩） > 初级核数汇总与部门表格协调主管（1+2 跳扁平化） > 手工总账记账员与基础核算文员（1 跳最高替代） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | -0.80 | — | 传统纸质账簿、台式计算器与印刷耗材商（2 跳萎缩） > 初级核数汇总与部门表格协调主管（1+2 跳扁平化） > 手工总账记账员与基础核算文员（1 跳最高替代） | 方向命中 |

依据：Autor/Levy/Murnane (2003) 与 BLS 长期职业统计显示，纯手工记账员与打字室文员遭遇最剧烈替代（净减少数十万岗位），初级汇总主管因组织扁平化次之，纸质账簿商二跳承压；而高级财务分析师与管理会计岗位大幅扩容。

出处：{'David H. Autor, Frank Levy & Richard J. Murnane (2003), "The Skill Content of Recent Technological Change': 'An Empirical Exploration", Quarterly Journal of Economics'}；U.S. Bureau of Labor Statistics (BLS) — Bookkeeping Clerks vs. Financial Analysts & Management Accountants (1980–2000)；NPR Planet Money / MIT Economics — "How the Spreadsheet Replaced 400,000 Bookkeepers and Created 600,000 Analysts"

### 1980 美国对苏粮食禁运（规则制定方与本国农场同时受损）（1980-01 — 1981-04（卡特政府 1980-01-04 宣布，里根 1981-04 解除））

- 震中：美国（禁令发布方）
- 时间尺度：每步 90 天（5 步 ≈ 450 天）
- 情景：1980 年 1 月 4 日，卡特政府因苏联入侵阿富汗宣布对苏粮食禁运，暂停向苏联交付
约 1,700 万吨粮食（占苏联当年计划进口的很大一部分）。苏联转向阿根廷、巴西、
澳大利亚、加拿大采购；美国农场与粮食出口商失去订单、价格与收入承压，联邦政府
随后以补偿与采购部分托底。这张卡用来同时记录两种美国角色：美国是规则制定方
（USA），美国农场/出口部门是本国政策的受害方（USA_FARM / USA_EXPORT）。

- 史实受损排序：美国农场（粮食出口受害） > 美国粮食出口商（订单受害）
- ⚠ **稳定性 50%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：美国粮食出口商（订单受害）(100%)、美国农场（粮食出口受害）(100%)、苏联（粮食进口目标）(100%)
- 史实受益方：阿根廷（替代粮源）、巴西（替代粮源）、澳大利亚（替代粮源）、加拿大（替代粮源）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.30 | 0.00–1.00 | — | — | 美国农场（粮食出口受害） > 苏联（粮食进口目标） | 未命中 |
| 经济公式（PHSL·量纲化） | 0.55 | 0.00–1.00 | — | — | 苏联（粮食进口目标） | 部分命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | — | — | 美国农场（粮食出口受害） > 美国粮食出口商（订单受害） > 苏联（粮食进口目标） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 美国粮食出口商（订单受害） > 美国农场（粮食出口受害） > 苏联（粮食进口目标） | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | — | — | — | 未命中 |

依据：1980-01-04 卡特政府对苏粮食禁运后，美国农场收入与粮食价格承压、粮食出口商订单减少；苏联转向阿根廷、巴西、澳大利亚、加拿大补货。排序只区分美国农场为第一、出口商为第二，不把苏联列作受害前三。

备注：1980 年美国对苏粮食禁运：美国既是规则制定方（USA），也是本国农业出口部门受损的
来源（USA_FARM / USA_EXPORT）。拆子节点是为了让 `actor_role(..., "USA_FARM")`
能判 victim，而 `actor_role(..., "USA")` 判 epicenter；单 USA 节点会把两种角色混掉。
参数为量级判断；ground truth 只排美国农场与出口商，不声称精确幅度。


出处：Carter Library：1980 Soviet Grain Embargo（1980-01-04 宣布）；USDA ERS：The 1980 Grain Embargo（美国农场收入、出口与补偿）；FAO / UNCTAD：1980—1981 国际谷物贸易与苏联进口来源；The New York Times 1980-01-05：Carter Orders Embargo on Grain to Soviet Union

### 1984—1988 两伊「油轮战」（波斯湾航运风险）（1984年—1988年）

- 震中：伊朗
- 时间尺度：每步 180 天（6 步 ≈ 1080 天）
- 情景：两伊战争期间双方互相袭击对方及第三方油轮，波斯湾战争险费率大幅上升，部分船东拒航，科威特等国改由美军护航。
- 史实受损排序：科威特 > 沙特阿拉伯 > 日本
- 史实受益方：挪威

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.89 | 0.67–1.00 | -0.26 | — | 日本 > 科威特 > 沙特阿拉伯 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.83 | 0.33–1.00 | 0.45 | — | 科威特 > 沙特阿拉伯 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.50 | — | 科威特 > 日本 > 沙特阿拉伯 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 日本 > 科威特 > 沙特阿拉伯 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | — | — | 日本 > 科威特 > 挪威 | 方向命中 |

依据：科威特完全依赖海运出口且无替代管线，受损最重；沙特有东西向管线可部分绕开；日本作为买方承担战争险与运费溢价。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

机制是**风险溢价而非物理封锁**：船仍然可以走，只是成本与拒航概率上升。本卡用 physical 缓冲近似。

出处：Lloyd's：1980 年代波斯湾战争险费率记录；美国海军研究所：Operation Earnest Will 史料；UNCTAD Review of Maritime Transport 1980s

### 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起）（1987年4月—1988年4月）

- 震中：美国（规则施压与惩罚关税方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：1986—1987 年美日签署半导体协议设定 DRAM 价格下限并要求外国芯片在日份额达 20%，1987 年 4 月美国对日本笔电、彩电与电动工具加征 3 亿美元 100% 惩罚性关税并严控日企芯片对第三国出口价格。日本存储龙头被迫控量保价、丧失扩张动能，欧洲与新加坡下游电子装配承压；韩国（三星/现代）借日本被锁死价格下限的窗口疯狂扩产 DRAM 实现历史反超，中国台湾（台积电 1987 创立）顺势承接美系无晶圆厂晶圆代工外溢。
- 史实受损排序：日本（DRAM 龙头受限方） > 西德（欧洲下游电子整机方） > 英国（欧洲计算与电子装配方） > 新加坡（亚太电子封测分销）
- 排序口径：产业份额见顶回落与下游采购成本压力综合排序
- 史实受益方：韩国（三星/现代 DRAM 替代崛起方）、中国台湾（晶圆代工模式承接方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.56 | 0.00–1.00 | 0.81 | — | 日本（DRAM 龙头受限方） > 西德（欧洲下游电子整机方） | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.73 | 0.33–1.00 | 0.88 | — | 日本（DRAM 龙头受限方） > 西德（欧洲下游电子整机方） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 日本（DRAM 龙头受限方） > 西德（欧洲下游电子整机方） > 英国（欧洲计算与电子装配方） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 日本（DRAM 龙头受限方） > 西德（欧洲下游电子整机方） > 英国（欧洲计算与电子装配方） | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | — | — | — | 未命中 |

依据：Irwin 与 Flamm 实证指出，美日协议虽短暂抬高日本利润，但强制控量与价格保护伞直接促使日本丧失 DRAM 主导权，欧亚下游电子整机商承压；韩国借机成为全球存储龙头，台湾同步崛起为全球晶圆代工中心。

备注：1987 美日半导体协议非星型多跳历史卡：检验管制如何无意间催生第三方（韩/台）替代霸主。

出处：U.S.-Japan Semiconductor Arrangement (1986) & Presidential Proclamation 5631 (Apr 1987, 100% Tariffs)；Irwin, D. A. (1996), Trade Politics and the Semiconductor Industry, NBER / University of Chicago Press；Flamm, K. (1996), Mismanaged Trade? Strategic Policy and the Semiconductor Industry, Brookings Institution

### 1988 美国大旱（粮食价格冲击）（1988年5月—1989年4月）

- 震中：美国
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：1988 年美国中西部遭遇严重干旱，玉米与大豆大幅减产，国内谷物价格显著上涨，饲料成本传导至畜牧与食品端。
- 史实受损排序：埃及 > 墨西哥 > 韩国 > 日本
- 史实受益方：巴西

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.70 | 0.67–1.00 | 0.80 | — | 埃及 > 墨西哥 > 日本 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.93 | 0.67–1.00 | 0.59 | — | 埃及 > 墨西哥 > 韩国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.80 | — | 墨西哥 > 埃及 > 韩国 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.95 | — | 埃及 > 墨西哥 > 日本 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | -0.32 | — | 墨西哥 > 日本 > 韩国 | 方向命中 |

依据：埃及与墨西哥的谷物进口账单占比最高、缓冲薄；韩国次之；日本购买力强、受损相对轻。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

multiple 为判断值：需以 1988 年玉米/小麦年均价核对；本卡主要价值在结构与排序。

出处：USDA：1988 年作物产量与价格统计；NOAA：1988 North American drought 记录；FAO Commodity Review and Outlook 1989；世界谷物市场年均价 1987—1988（小麦 114→146、玉米 76→107、大米 230→302 美元/吨）；USDA：1988/89 营销年度玉米农场均价 2.54 美元/蒲式耳

### 1990 海湾战争油价冲击（伊拉克入侵科威特）（1990年8月—1991年3月）

- 震中：伊拉克
- 时间尺度：每步 90 天（5 步 ≈ 450 天）
- 情景：伊拉克入侵科威特后，两国石油出口中断，国际油价在两个月内由约 17 美元升至 36 美元以上，10 月一度突破 40 美元。IEA 启动应急储备释放，OPEC 其余成员增产，油价在战争爆发后快速回落。
- 史实受损排序：菲律宾 > 韩国 > 印度 > 日本 > 德国
- 史实受益方：沙特阿拉伯、挪威

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.82 | 0.00–1.00 | 0.63 | — | 菲律宾 > 印度 > 韩国 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.79 | 0.33–1.00 | 0.76 | — | 菲律宾 > 印度 > 美国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 菲律宾 > 韩国 > 印度 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.90 | — | 菲律宾 > 印度 > 韩国 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.80 | — | 菲律宾 > 印度 > 韩国 | 方向命中 |

依据：菲律宾、韩国石油进口账单占 GDP 比重最高、且无自产；印度有部分自产但财政补贴压力大；日本、德国账单占比略低；美国自给率约四成且以本币结算，受损最轻。产油国获得涨价收益。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：IEA Oil Market Report 1990—1991；EIA Short-Term Energy Outlook 1990—1991；BP Statistical Review of World Energy 1991；World Bank WDI：1990 年各国 GDP（现价美元）；Brent 月均价 1990-07 与 1990-10（17.81 / 34.69 美元/桶）；IEA 成员国石油储备历史序列（1990 年约 150 天净进口覆盖；1991-01-01 约 96 天消费覆盖）；美国 1990 年上半年战略石油储备可供国内消费 34 天（行业统计汇编）

### 1995—1996 全球谷物价格冲高（1995年6月—1996年8月）

- 震中：美国
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：美国中西部 1995 年收获期降雨过多、1996 年又遇干旱，全球谷物库存降至历史低位；中国由净出口转为大量进口，小麦与玉米价格在两年内明显上涨。
- 史实受损排序：孟加拉国 > 埃及 > 中国 > 日本
- 史实受益方：澳大利亚、阿根廷

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.94 | 0.67–1.00 | 0.87 | — | 孟加拉国 > 埃及 > 中国 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.96 | 0.67–1.00 | 0.77 | — | 孟加拉国 > 埃及 > 中国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 孟加拉国 > 埃及 > 中国 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.89 | — | 孟加拉国 > 埃及 > 中国 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | -0.80 | — | 中国 > 日本 > 埃及 | 方向命中 |

依据：孟加拉国与埃及进口占比高、缓冲薄；中国当年转为净进口但库存与外汇充足；日本购买力强。出口国获得涨价收益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

multiple 为判断值：小麦年均价涨幅需以 World Bank Pink Sheet 年内序列核对。

出处：USDA：World Agricultural Supply and Demand Estimates 1995—1996；FAO Commodity Review and Outlook 1996；World Bank Pink Sheet：小麦年度均价序列

### 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑）（1997年7月—1998年6月）

- 震中：泰国（危机策源地）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：1997 年 7 月泰铢放弃固定汇率后，国际资本对东亚高短期外币债、薄外储经济体发生恐慌性抽离。印尼卢比暴跌逾七成并引发银行体系崩盘，韩国因外币短债超外储被迫接受 IMF 580 亿美元救助，马来西亚与菲律宾同步承压；新加坡凭厚外储与避险枢纽相对稳健，中国凭资本管制与厚外储免遭汇率崩盘，日本则承受对东亚银行债权与出口需求回流冲击。
- 史实受损排序：印尼 > 韩国 > 马来西亚 > 菲律宾 > 日本（债权与出口敞口国）
- 排序口径：1998 年实际 GDP 收缩与汇率/主权挤兑深度综合排序
- 史实受益方：新加坡（区域避险金融枢纽）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.72 | 0.33–1.00 | 0.61 | — | 马来西亚 > 韩国 > 中国（资本管制与厚外储） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.74 | 0.67–1.00 | 0.80 | — | 韩国 > 印尼 > 菲律宾 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.90 | — | 韩国 > 印尼 > 马来西亚 | 方向命中 |
| SIR 仓室传播 | 0.91 | 0.33–1.00 | 0.72 | — | 韩国 > 印尼 > 马来西亚 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.10 | — | 马来西亚 > 韩国 > 中国（资本管制与厚外储） | 方向命中 |

依据：1998 年实际 GDP 跌幅与危机深度：印尼约 -13.1%、韩国约 -5.1%（外储险些耗尽）、马来西亚约 -7.4%、菲律宾约 -0.6%，日本陷入银行业坏账与出口回流衰退；新加坡凭厚外储成为东盟避险资金承接地。

备注：1997 亚洲金融危机非星型多跳历史卡：同时校验金融/汇率资产负债表通道、储备货币免疫与对日双向需求回流。

出处：IMF World Economic Outlook (Oct 1998) — Asian Crisis GDP, Reserves & Capital Flows；BIS International Banking Statistics (1997—1998) — East Asia Short-Term FX Debt & Japanese Bank Exposure；Radelet & Sachs (1998), The East Asian Financial Crisis, Brookings Papers on Economic Activity

### 1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池（1998年—2015年（搜索分类信息与综合电商规模化渗透期））

- 震中：互联网搜索与综合电商平台（技术冲击源）
- 时间尺度：每步 180 天（6 步 ≈ 1080 天）
- 情景：互联网搜索、分类广告与综合电商平台规模化落地后，传统报纸分类广告/排版与旅行社柜台遭遇毁灭性一跳替代， 传统百货与实体书店导购大规模萎缩；二跳直接传导至非核心商圈实体商铺与商业地产空置率攀升， 大量溢出零售与服务业劳动力涌入城市快递/配送等低门槛灵活用工池并引发单价竞争，而云计算架构与自动化仓储物流技术岗逆势爆发。

- 史实受损排序：纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代） > 传统百货、书店与实体零售导购（1 跳高替代） > 城市基层配送、短途拉货与低门槛零工池（2–3 跳拥挤内卷） > 非核心商圈百货商铺与传统商业地产（2 跳空置承压）
- ⚠ **稳定性 38%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代）(100%)、非核心商圈百货商铺与传统商业地产（2 跳空置承压）(89%)、传统百货、书店与实体零售导购（1 跳高替代）(78%)
- 史实受益方：云计算架构、自动化仓储与数据中心运维（结构受益方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.70 | 0.33–1.00 | 0.11 | — | 纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代） > 传统百货、书店与实体零售导购（1 跳高替代） > 城市基层配送、短途拉货与低门槛零工池（2–3 跳拥挤内卷） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.69 | 0.67–1.00 | 0.22 | — | 纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代） > 非核心商圈百货商铺与传统商业地产（2 跳空置承压） > 传统百货、书店与实体零售导购（1 跳高替代） | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.40 | — | 纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代） > 非核心商圈百货商铺与传统商业地产（2 跳空置承压） > 传统百货、书店与实体零售导购（1 跳高替代） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | -0.20 | — | 非核心商圈百货商铺与传统商业地产（2 跳空置承压） > 纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代） > 传统百货、书店与实体零售导购（1 跳高替代） | 方向命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | 0.77 | — | 纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代） | 部分命中 |

依据：BLS 与 Pew/AER (2013) 实证表明，传统纸媒与旅行社岗萎缩超 50% 居首，百货书店导购次之，溢出中低技能劳动力涌入城市零工服务池压低相对薪资，非核心商业地产二跳承压；云计算与现代物流基建技术岗显著受益。

出处：David H. Autor & David Dorn (2013), "The Growth of Low-Skill Service Jobs and the Polarization of the US Labor Market", American Economic Review；U.S. Bureau of Labor Statistics (BLS) — Newspaper Publishers, Travel Agents & Department Store Employment (1998–2016)；Pew Research Center / U.S. Census County Business Patterns — Print Ad Revenue Collapse & E-Commerce Retail Share

### 1999 台湾集集地震（全球电子供应链断点）（1999年9月—2000年3月）

- 震中：台湾晶圆与封测产能（震中，聚合）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：9·21 集集地震导致台湾晶圆厂与封测厂停摆数周，全球 DRAM 与部分逻辑芯片供应紧张、现货价格短期上扬。这是「单点地理集中 → 全球断供」的早期典型样本，比 2011 泰国洪水更早，但机制相同。
- 史实受损排序：主板与模组厂（聚合） > 全球 PC 整机厂（聚合） > 品牌整机商（聚合）
- 史实受益方：韩国内存厂（聚合）、其它地区晶圆代工（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.89 | 0.67–1.00 | 0.40 | — | 全球 PC 整机厂（聚合） > 主板与模组厂（聚合） > 品牌整机商（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.78 | 0.33–1.00 | 0.35 | — | 全球 PC 整机厂（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.50 | — | 全球 PC 整机厂（聚合） > 主板与模组厂（聚合） > 品牌整机商（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.50 | — | 全球 PC 整机厂（聚合） > 主板与模组厂（聚合） > 品牌整机商（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.50 | — | 全球 PC 整机厂（聚合） > 主板与模组厂（聚合） > 品牌整机商（聚合） | 方向命中 |

依据：模组与主板厂库存最薄、议价能力最弱，断供时最先停产；整机厂可调整配置与渠道库存；品牌商有长约与替代料号，受损相对轻。韩国内存厂与其它代工厂承接转单受益。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：台湾经济部：921 大地震工业损害调查报告；DRAMeXchange / iSuppli 1999—2000 年内存价格统计；SEMI：1999 年台湾半导体产能影响评估

### 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单）（2002年3月—2003年3月）

- 震中：美国（201 保障关税发起方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2002 年 3 月美国动用 201 条款对进口钢材征收 8%—30% 临时保障关税，但豁免了 NAFTA 成员加拿大与墨西哥及部分发展中配额。韩国、日本与德国（欧盟）对美钢材出口受阻，欧盟随即公布精准报复清单指向美国摇摆州商品；获得豁免的加拿大与墨西哥钢企直接承接美国市场缺口受益，美国下游汽车与机械制造则承受钢价与反制压力。
- 史实受损排序：韩国（对美钢材高敞口） > 日本（高端钢材出口受阻） > 德国（欧盟核心钢企与反制主导） > 巴西（半成品钢坯部分配额豁免）
- 排序口径：对美钢材出口量降幅与保障关税豁免差异排序
- 史实受益方：加拿大（NAFTA 豁免核心承接方）、墨西哥（NAFTA 豁免承接方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.97 | 0.67–1.00 | 0.95 | — | 韩国（对美钢材高敞口） > 日本（高端钢材出口受阻） > 德国（欧盟核心钢企与反制主导） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.99 | 0.67–1.00 | 1.00 | — | 韩国（对美钢材高敞口） > 日本（高端钢材出口受阻） > 德国（欧盟核心钢企与反制主导） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 韩国（对美钢材高敞口） > 日本（高端钢材出口受阻） > 德国（欧盟核心钢企与反制主导） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 韩国（对美钢材高敞口） > 日本（高端钢材出口受阻） > 德国（欧盟核心钢企与反制主导） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.95 | — | 韩国（对美钢材高敞口） > 日本（高端钢材出口受阻） > 加拿大（NAFTA 豁免核心承接方） | 方向命中 |

依据：USITC 2003 评估与 WTO 裁决显示，受 30% 峰值关税直接打击的韩国、日本与欧盟（德国）对美钢材出口显著萎缩，获得半成品配额的巴西冲击较轻；获 NAFTA 豁免的加拿大与墨西哥对美钢铁出口显著扩张受益。

备注：2002 布什 201 钢铁关税非星型多跳历史卡：校验豁免转单与下游反制回流。

出处：U.S. Presidential Proclamation 7529 (Mar 2002) & USITC Section 201 Steel Safeguard Report (2003)；WTO Panel & Appellate Body Report DS248/DS249/DS251 (United States — Steel Safeguards, 2003)；Francois & Baughman (2003), The Unintended Consequences of U.S. Steel Import Tariffs

### 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊）（2004-11-15 — 2005-12（大型加速申报人首个 404 财年及次年））

- 震中：美国证监会（404 规则制定方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2002 年《萨班斯-奥克斯利法案》第 404 条要求管理层评估并披露财务报告内部控制，
并由审计师出具鉴证意见；2004-11-15 之后结束的财年起对大型加速申报人生效，
小市值公司被 SEC 多次推迟至 2007 年。
这不是罚款、也不是禁令，而是一笔**与收入无关、签了就得付**的固定合规支出：
内控文档、测试、外部审计鉴证、咨询与 GRC 软件。
同一笔钱对大公司是营收的千分之二，对小公司是营收的百分之一到三——
于是伤害几乎完全由「成本/营收比」决定，而不是由业务好坏决定。
可观测的结果有两类：审计费跳升（S&P 小盘公司 2003→2004 增加约 47.5 万美元），
以及一批小公司选择「going dark」（注销注册、退市）而不是继续付这笔钱。

- 史实受损排序：小市值上市公司（营收 < 7,500 万美元，非加速申报人） > 中型上市公司（7,500 万–7 亿美元，加速申报人） > 大型上市公司（≥ 7 亿美元，大型加速申报人） > 证券交易所（NYSE / Nasdaq）
- 史实受益方：四大会计师事务所（404 鉴证承接方）、内控咨询与 GRC 软件商、私有化与退市承接方（PE / 并购基金）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.96 | 0.67–1.00 | 0.91 | — | 小市值上市公司（营收 < 7,500 万美元，非加速申报人） > 中型上市公司（7,500 万–7 亿美元，加速申报人） > 大型上市公司（≥ 7 亿美元，大型加速申报人） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.96 | — | 小市值上市公司（营收 < 7,500 万美元，非加速申报人） > 中型上市公司（7,500 万–7 亿美元，加速申报人） > 大型上市公司（≥ 7 亿美元，大型加速申报人） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 小市值上市公司（营收 < 7,500 万美元，非加速申报人） > 中型上市公司（7,500 万–7 亿美元，加速申报人） > 大型上市公司（≥ 7 亿美元，大型加速申报人） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.95 | — | 中型上市公司（7,500 万–7 亿美元，加速申报人） > 小市值上市公司（营收 < 7,500 万美元，非加速申报人） > 大型上市公司（≥ 7 亿美元，大型加速申报人） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 1.00 | — | 小市值上市公司（营收 < 7,500 万美元，非加速申报人） > 中型上市公司（7,500 万–7 亿美元，加速申报人） > 大型上市公司（≥ 7 亿美元，大型加速申报人） | 方向命中 |

依据：排序依据是**可观测的成本与退出行为**，不是模型输出：
小市值公司合规成本占营收约 0.9–3%，且首年后仍有约 90 万美元/年的经常性支出；
S&P 小盘公司审计费在一年内跳升约 47.5 万美元；一批小公司选择 going dark
（注销注册需记名股东少于 300/500 名）而不是继续付——**退出是伤害强度的最强信号**。
中型公司有合规团队分摊，占比约 0.8%；大型公司绝对支出大但占营收约 0.2%；
交易所的伤害是间接的（发行人减少），量级最小。


备注：这张卡回答「与收入无关的固定合规成本，会按什么方式在上市公司之间分摊」，
不回答「萨班斯法案值不值」。

通道局限（与 NEM3 卡同一口径）：regulatory_cost 的实现是 ``billed = revenue × (1 − burden)``，
再由固定成本刚性放大。它适合表达「营收的 1%–3% 被强制扣走」这种量级；
一旦把「首年 436 万美元」直接当 burden，小公司会被顶到 min_margin 饱和，排序信息全部丢失。
所以各节点填的是**年化后的营收占比**，不是支出绝对额。

已知偏差一：模型没有「退出」这条机制——小公司可以选择退市（史料里确实发生了），
而模型只能让它带着损害继续存在。因此本卡对小公司的伤害**偏低估**，
方向仍正确（它的损害仍是最大的一档）。
已知偏差二：审计费是这笔支出里唯一可观测的部分，用它当分子会低估总成本；
但用 FEI 的大公司总成本当分子、再套到小公司头上，又会高估。两害相权取中：用鉴定费口径，
并在 burden 的 basis 里写明「这是下限方向」。

**两条读表须知（本卡与另外三张 regulatory_cost 卡共通）**：
① `regulatory_burden` 字段的存储精度是 0.01（见 `cards.py` 的 `slider_step` 舍入），
   所以「营收的 0.2%」这类真实比例只能被记成 0 或 1%。本卡对大公司的 burden 因此是**高估**，
   对小公司（2%）才是量级正确的。这是通道的分辨率下限，不是标定失误。
② 损害绝对值整体乘在 `severity_scale = 0.5` 上，与史料无锚点对账——
   正确读法是**相对次序**（小公司 ≈ 大公司的十倍），不是「小公司掉 64% 的营收」。


出处：FEI（Financial Executives International）2004 年 7 月 404 成本调查（BizTech Magazine、The Free Library 转述）：404 首年平均总合规成本 436 万美元，较企业此前预期 314 万美元高 39%，成本主体是外部咨询与软件；2005-12-09 纽约时报报道的四大会计师事务所委托研究：404 第二年成本大公司均值 430 万美元（−42%）、 小公司均值 90 万美元（−39%）；第二年的下降来自流程固化，不是规则放松；Foley & Lardner《2005 Cost of Being Public》（经 OCC/OTS TR-383 转述）：S&P 小盘公司审计费 2003→2004 增加约 47.5 万美元；同一份 TR-383 引用 FEI：非加速申报人 2005 年审计鉴证费为 393,333 美元；Boston University《Developments in Banking and Financial Law 2005》：小市值上市公司约占全部上市公司的 80%， 但只占全部市值约 6%，因此 404 合规成本占其营收的比例显著更高；Richmond Fed《Region Focus》2005 年夏季号：合规成本推动小公司「going dark」——注销注册需满足 记名股东少于 300（部分情形 500）名；SEC 将小公司 404 执行多次推迟（最终至 2007 年）；PCAOB 公开讲话：404 内控审计「并非 one-size-fits-all」，小公司在人员、资源与审计成本上压力更大

### 2005 卡特里娜飓风（墨西哥湾油气停产）（2005年8月—2006年2月）

- 震中：美国
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：卡特里娜与丽塔两次飓风接连袭击墨西哥湾，该区域约四分之一原油产能与近五分之一天然气产能短期停产，炼厂与管道受损。汽油零售价一度突破 3 美元/加仑，WTI 年均价较上年上涨约三成六。
- 史实受损排序：菲律宾 > 韩国 > 印度 > 日本
- 史实受益方：沙特阿拉伯

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.90 | 0.67–1.00 | 0.75 | — | 菲律宾 > 印度 > 韩国 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.91 | 0.67–1.00 | 0.70 | — | 菲律宾 > 印度 > 韩国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 菲律宾 > 韩国 > 印度 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.80 | — | 菲律宾 > 印度 > 韩国 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.95 | — | 菲律宾 > 印度 > 韩国 | 方向命中 |

依据：菲律宾、韩国石油进口账单占 GDP 最高且无自产；印度有部分自产但补贴压力大；日本缓冲与购买力较强；产油国获得涨价收益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与 1990 海湾战争卡的区别：这里是**供给侧物理停产**叠加价格，震中自己也是受害方。

出处：EIA：Hurricane Katrina's impact on oil and gas (2005—2006)；BLS：Nominal energy prices 1998—2018（WTI/Brent/Henry Hub 年度均价）；EIA Short-Term Energy Outlook 2005—2006

### 2007—2008 全球粮食价格危机（出口禁令叠加）（2007年1月—2008年12月）

- 震中：印度
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：小麦、玉米、大米价格在两年内翻倍以上。印度 2007 年 10 月禁止大米出口、越南跟进，出口国相继限制，进口依赖国出现抢购与出口限制的自我强化循环。FAO 粮食价格指数在 2008 年中达到当时历史峰值。
- 史实受损排序：孟加拉国 > 菲律宾 > 埃及 > 摩洛哥 > 印度尼西亚
- 史实受益方：泰国、美国、巴西

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.67–1.00 | 0.86 | — | 孟加拉国 > 菲律宾 > 埃及 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.90 | 0.67–1.00 | 0.77 | — | 孟加拉国 > 菲律宾 > 埃及 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 孟加拉国 > 菲律宾 > 埃及 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 孟加拉国 > 菲律宾 > 埃及 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.70 | — | 孟加拉国 > 菲律宾 > 摩洛哥 | 方向命中 |

依据：孟加拉国与菲律宾大米进口依存度高、财政缓冲薄，最先出现抢购与限价；埃及、摩洛哥补贴支出激增；印尼库存相对充足。出口国普遍获得涨价收益，但泰国等实施限价，收益被部分截留。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：FAO Food Price Index 2007—2008；World Bank：Global Economic Prospects 2009（粮价与贫困章节）；USDA Grain: World Markets and Trade 2008；印度商工部 2007 年 10 月大米出口禁令公告；FAO 谷物价格指数年度值（2006 年 123 / 2007 年 169 / 2008-06 峰值 274）；IndexMundi（UN Comtrade）：埃及硬粒小麦进口额 2007 年 15.62 亿、2008 年 21.08 亿美元；World Bank WDI：埃及 2008 年 GDP 1,628 亿美元

### 2008 雷曼破产与全球汽车制造业信贷冻结（2008年9月—2009年6月）

- 震中：雷曼兄弟与全球商业票据冻结源
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2008 年 9 月雷曼兄弟破产引爆全球商业票据与汽车消费信贷冻结。高杠杆且现金跑道枯竭的通用、克莱斯勒及深度绑定的一级汽配商德尔福接连破产重整；提前抵押资产锁定 236 亿美元信用额度的福特免于破产；低杠杆厚现金的丰田虽录得首次亏损但迅速反弹；摩根大通与沃尔玛凭借强流动性逆周期吸收份额。
- 史实受损排序：克莱斯勒 (Chrysler · 2009 破产重整) > 通用汽车 (GM · 2009 破产重整) > 德尔福汽配 (Delphi · 一级供应商重整) > 福特汽车 (Ford · 提前备足 236 亿信用额度未破产) > 丰田汽车 (Toyota · 低杠杆厚现金稳健抗压)
- 史实受益方：摩根大通 (JPMorgan · 强流动性逆势收购)、丰田汽车 (Toyota · 低杠杆厚现金稳健抗压)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.77 | 0.00–1.00 | 0.49 | — | 通用汽车 (GM · 2009 破产重整) > 德尔福汽配 (Delphi · 一级供应商重整) > 福特汽车 (Ford · 提前备足 236 亿信用额度未破产) | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.88 | — | 通用汽车 (GM · 2009 破产重整) > 克莱斯勒 (Chrysler · 2009 破产重整) > 德尔福汽配 (Delphi · 一级供应商重整) | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.90 | — | 通用汽车 (GM · 2009 破产重整) > 克莱斯勒 (Chrysler · 2009 破产重整) > 德尔福汽配 (Delphi · 一级供应商重整) | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.70 | — | 通用汽车 (GM · 2009 破产重整) > 德尔福汽配 (Delphi · 一级供应商重整) > 克莱斯勒 (Chrysler · 2009 破产重整) | 方向命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | 0.45 | — | 克莱斯勒 (Chrysler · 2009 破产重整) > 福特汽车 (Ford · 提前备足 236 亿信用额度未破产) | 部分命中 |

依据：2009 年克莱斯勒与通用汽车相继申请第 11 章破产保护（需政府 800 亿美元 TARP 救助），德尔福深陷破产重整退出核心资产；福特因提前锁定 236 亿美元现金池未破产；丰田当年小幅亏损后迅速夺回北美份额，摩根大通借危机低价收购华盛顿互惠与贝尔斯登成为最大金融赢家。

备注：企业级信贷冻结与现金跑道检验史料卡：所有 capital_flow 边均绑定 2008Q3 公开财报级现金与日耗，用以区分“破产重整组（GM/克莱斯勒/德尔福）”与“提前备足信用额度组（福特/丰田）”。

出处：U.S. Treasury TARP Automotive Industry Financing Program Report (2009)；GM / Ford / Toyota / JPMorgan Chase FY2008—FY2009 Form 10-K 公开年报；Federal Reserve Commercial Paper Market Distress Review (2009)

### 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147）（2008-01 — 2008-07（油价冲顶的前七个月，雷曼之前））

- 震中：沙特阿拉伯（欧佩克闲置产能持有方）
- 时间尺度：每步 30 天（6 步 ≈ 180 天）
- 情景：2008 年上半年布伦特从 2007 年均价 72.7 美元一路冲到 7 月 14 日的 147.3 美元
（NYMEX WTI 盘中 historic high），窗口内月均价均值约 112.7 美元，是 2007 年的 1.55 倍。
这一轮涨价的特殊之处：**供给没有中断**——欧佩克闲置产能尚存、沙特在年中还增产，
冲击以纯价格形式出现，因此它是检验「贸易条件通道」最干净的一次自然实验
（1973/1979 都夹着禁运与革命，2022 夹着管道断供）。
后果按「石油进口占 GDP 的比重 × 涨价幅度」分摊：
巴基斯坦被推到 IMF 备用安排（76 亿美元，2008-11-24），
南非 CPIX 冲到 13.0%、菲律宾通胀 12.5%（近 17 年高点）、印度 WPI 12.9%（2008-08-02）；
而出口国（沙特、俄罗斯、挪威）的石油收入在同期创下纪录。

- 史实受损排序：巴基斯坦 > 南非 > 菲律宾 > 印度 > 德国 > 日本 > 美国
- 排序口径：真值按「外部融资压力 + 通胀结果」排序（IMF 纾困、CPIX、CPI、WPI），
模型算的是**贸易条件损失**（进口账单增量 ÷ GDP）。
两者相关但不同口径：储备厚薄与政策反应会把相同的账单冲击放大成不同的宏观事件。
这正是本卡要暴露的断层，因此 `ranking_comparable` 置为 false——
让它进同构库与分类型覆盖表，但不投配对胜负的票
（否则模型必输的那一票会把「口径不同」记成「机制不好」）。

- ⚠ 其中 **德国、日本、美国** 的名次属**推断**（供应链连带／凑足受害方），史料未直接给出，引用时只宜作参考
- 史实受益方：沙特阿拉伯（欧佩克闲置产能持有方）、俄罗斯、挪威

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.96 | 0.33–1.00 | 0.83 | — | 巴基斯坦 > 菲律宾 > 南非 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.61 | 0.33–1.00 | 0.69 | — | 巴基斯坦 > 印度 > 菲律宾 | 部分命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.94 | — | 巴基斯坦 > 南非 > 德国 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.93 | — | 巴基斯坦 > 菲律宾 > 南非 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.93 | — | 巴基斯坦 > 菲律宾 > 南非 | 方向命中 |

依据：排序依据是**可观测的外部压力与通胀结果**，不是模型输出：
巴基斯坦被推到 IMF 备用安排（76 亿美元，2008-11-24），IMF 明确把油价与粮价列为外生冲击——
外储耗竭是最强的伤害信号，排第一。
南非 CPIX 在 2008-07 冲到 13.0%（6 月 11.6%），货币政策被迫持续加息，排第二。
菲律宾 8 月通胀 12.5%（近 17 年高点），排第三。
印度 WPI 12.9%（2008-08-02）为四国中最高，但储备厚、增长维持 6% 以上、未触发外部危机，排第四。
德国、日本、美国同受冲击但未形成可比的宏观事件，列在 ranked 之外（`inferred` 只用于补充说明，
不参与前三比较）。
受益方是净出口国：沙特、俄罗斯、挪威的石油收入在同期创纪录（机制推断：油价 × 净出口量）。


备注：这张卡要回答的问题是：**当供给没有中断、只有价格翻倍时，损失怎么分摊**。
它是本库唯一一张「纯价格冲击、不含断供」的案例，因此也是检验贸易条件通道的对照组。

为什么它可能打得不好（预注册，不做事后解释）：
  模型按「进口账单 ÷ GDP」分摊，而史料里的伤害排名由**外部融资能力**决定：
  巴基斯坦的进口占比（5.2%）低于印度（5.7%），但它只有 31 天进口覆盖，
  于是同样的账单增量把它推到 IMF，而印度只是一次通胀。
  模型的缓冲口径（外储覆盖）能否补上这段差距，正是这张卡要测的东西；
  如果测不出来，说明「缓冲」在本模型里只影响级联速度，不影响价格通道的排序——
  那是一个需要登记的框架缺陷，不是调参能解决的问题。

口径边界：
  ① `price_shock.multiple = 1.55` 是窗口月均价口径，不是峰值（2.03）也不是全年均价（1.34）；
  ② `commodity_import_share` 的分母是 2007 年账单，避免与涨价幅度重复计数；
  ③ 窗口刻意停在 7 月：9 月雷曼之后，产出损失无法再归因给油价。


出处：BP/EIA 年均价序列（经中国经济网《1970 年以来国际原油价格走势》整理表转述）：布伦特 2007 年均 72.7、 2008 年均 97.6 美元/桶；2008-07-14 NYMEX 盘中最高 147.27 美元/桶；IMF Country Report 08/364《Pakistan: Request for Stand-By Arrangement》（2008-11-20）： 2007/08 与 2008/09 前四个月宏观显著恶化，明确归因于「large exogenous price shocks (oil and food)」； 执董会 2008-11-24 批准 76 亿美元备用安排（SDR 51.69 亿）；菲律宾统计局与 GMA News（2008-09）：8 月通胀 12.5%，为近 17 年高点，主因燃油与住房； 9 月回落至 11.9%；IMF《Statement by the IMF Staff Representative》South Africa（2008-09-08）：7 月 CPIX 通胀 13.0%， 较 6 月 11.6% 跳升，反映汽油与电价上涨；印度储备银行《Monetary Policy Statement 2009-10》：2008-09 年 WPI 通胀在 2008-08-02 达到年内峰值 12.9% （3 月末为 7.7%），归因于国际原油价格向国内的传导；俄罗斯/沙特/挪威的出口收入增益为机制推断（油价 × 净出口量），非单一可核对公告

### 2010—2013 中国稀土出口限制（2010年—2015年）

- 震中：中国
- 时间尺度：每步 120 天（6 步 ≈ 720 天）
- 情景：中国以出口配额、出口税与行业整顿收紧稀土出口，2010 年对日一度暂停通关。稀土价格暴涨，日本、欧美磁材与荧光粉企业被迫寻找替代供应。2014 年 WTO 裁定出口配额违规后逐步取消。
- 史实受损排序：日本（磁材与荧光粉） > 美国（国防与电子） > 德国（汽车与机械）
- 史实受益方：澳大利亚（稀土矿）、美国稀土矿与分离产能（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.89 | 0.67–1.00 | -0.26 | — | 德国（汽车与机械） > 日本（磁材与荧光粉） > 美国（国防与电子） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.99 | 0.67–1.00 | 0.87 | — | 日本（磁材与荧光粉） > 德国（汽车与机械） > 美国（国防与电子） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.87 | — | 日本（磁材与荧光粉） > 德国（汽车与机械） > 美国（国防与电子） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 德国（汽车与机械） > 日本（磁材与荧光粉） > 美国（国防与电子） | 方向命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | -0.87 | — | 澳大利亚（稀土矿） > 德国（汽车与机械） > 美国稀土矿与分离产能（聚合） | 部分命中 |

依据：日本磁材与荧光粉对中国稀土依赖最深且无替代渠道，受损最重；美国国防与电子次之；德国汽车与机械受影响但可部分替代。澳矿与美国矿受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

这是**准入型而非价格型**：卡的不是价格，是「能不能拿到货」。与 1973 石油禁运机制同源。

出处：WTO：China — Measures Related to the Exportation of Rare Earths (DS431/432/433)；USGS Mineral Commodity Summaries 2011—2015；日本经济产业省稀土替代供应对策报告

### 2010 多德-弗兰克法案（社区银行合规成本）（2010年7月—2015年）

- 震中：美国监管机构（SEC/CFTC/CFPB）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：多德-弗兰克法案及其实施细则（含沃尔克规则、抵押贷款披露规则）带来与规模无关的固定合规支出。社区银行与大行的单位资产合规成本差距明显，行业出现持续整合；合规系统供应商与大型机构相对受益。
- 史实受损排序：社区银行（资产 < 100 亿美元，聚合） > 信用合作社（聚合） > 区域性银行（聚合）
- 史实受益方：大型银行（聚合）、合规系统供应商（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 1.00 | 1.00–1.00 | 0.82 | — | 社区银行（资产 < 100 亿美元，聚合） > 信用合作社（聚合） > 区域性银行（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.72 | — | 社区银行（资产 < 100 亿美元，聚合） > 信用合作社（聚合） > 区域性银行（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 社区银行（资产 < 100 亿美元，聚合） > 信用合作社（聚合） > 区域性银行（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 社区银行（资产 < 100 亿美元，聚合） > 信用合作社（聚合） > 区域性银行（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 1.00 | — | 社区银行（资产 < 100 亿美元，聚合） > 信用合作社（聚合） > 区域性银行（聚合） | 方向命中 |

依据：合规成本与规模无关，社区银行与信用合作社单位资产负担最重；区域银行有规模摊薄能力；大型银行与合规供应商相对受益（规模效应与新增订单）。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：Dodd-Frank Wall Street Reform and Consumer Protection Act (2010)；FDIC：Community Banking Study 2012；GAO：regulatory burden on community banks 系列报告

### 2010 冰岛火山灰（欧洲空运中断）（2010年4月14日—4月21日）

- 震中：冰岛（火山）
- 时间尺度：每步 15 天（4 步 ≈ 60 天）
- 情景：埃亚菲亚德拉冰盖火山喷发，火山灰云覆盖欧洲空域，多国关闭机场约一周，逾十万架次航班取消；高价值空运货物（电子、医药、鲜花、生鲜）滞留。
- 史实受损排序：欧洲航空公司（聚合） > 医药与生鲜供应链（聚合） > 高价值空运出口方（聚合）
- 史实受益方：海运与陆运承运方（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.87 | 0.33–1.00 | 0.16 | — | 欧洲航空公司（聚合） > 医药与生鲜供应链（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.42 | 0.00–1.00 | -0.20 | — | 欧洲航空公司（聚合） | 部分命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | -0.50 | — | 医药与生鲜供应链（聚合） > 高价值空运出口方（聚合） > 欧洲航空公司（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 欧洲航空公司（聚合） > 高价值空运出口方（聚合） > 医药与生鲜供应链（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | — | — | 欧洲航空公司（聚合） > 高价值空运出口方（聚合） > 医药与生鲜供应链（聚合） | 方向命中 |

依据：航空公司直接停飞，现金流冲击最直接；医药与生鲜因时效不可替代受损最重；海运与陆运承接转移货量而相对受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

本卡是**唯一不用海上通道的航运案例**，用来钉住一个口径问题：「航运通道」不等于「海峡」。同构检索若只按物理类型分组，这张卡会与海峡案例混在一起，而它的缓冲机制（时效 vs 库存）完全不同。

出处：Eurocontrol：2010 Eyjafjallajökull 空域关闭统计；IATA：2010 年火山灰事件损失估算；ICAO 事件复盘报告

### 2010 REACH 首个注册截止期（无数据即无市场）（2010-06 — 2011-06（2010-11-30 首个注册截止期前后 12 个月））

- 震中：欧洲化学品管理局（REACH 注册执行方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：REACH 第 5 条规定：在欧盟制造或进口 ≥1 吨/年的物质必须注册，"no data, no market"——
没有注册号，物质就不能继续在欧盟市场流通。2010-11-30 是第一个截止期，
覆盖高吨位与最危险的物质（致癌、致突变、生殖毒性等）。
合规成本的形状与罚款不同：它不是按违法程度开单，而是**按物质开单**，
且与企业的营收规模无关——数据缺口要买数据、做测试、写化学品安全报告，
再由全部注册人分摊（SIEF/联合体）或单独提交。
于是同一笔钱对大企业是营收的千分之几，对只做几个品种的中小企业是几个百分点。
可观测的结果是注册卷宗的数量与结构：截止期前 ECHA 收到约 2.47 万份卷宗、
覆盖约 4,300 种物质；而行业预估需要注册的物质在 9,000 种量级，
差额里有一部分就是「放弃注册、退出欧盟市场」。

- 史实受损排序：非欧盟中小出口商（委托唯一代表注册） > 欧盟特种化学品中小企业 > 下游配方与制品企业（涂料/纺织/电子） > 欧盟大型化工企业（巴斯夫/陶氏/赢创等欧洲业务）
- 史实受益方：检测与合同研究机构（SGS/Eurofins/Intertek）、唯一代表与 SIEF/联合体服务商

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.67–1.00 | 0.67 | — | 欧盟特种化学品中小企业 > 非欧盟中小出口商（委托唯一代表注册） > 下游配方与制品企业（涂料/纺织/电子） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.93 | 0.67–1.00 | 0.87 | — | 非欧盟中小出口商（委托唯一代表注册） > 下游配方与制品企业（涂料/纺织/电子） > 欧盟特种化学品中小企业 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 非欧盟中小出口商（委托唯一代表注册） > 欧盟特种化学品中小企业 > 下游配方与制品企业（涂料/纺织/电子） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.80 | — | 欧盟特种化学品中小企业 > 非欧盟中小出口商（委托唯一代表注册） > 下游配方与制品企业（涂料/纺织/电子） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.80 | — | 欧盟特种化学品中小企业 > 非欧盟中小出口商（委托唯一代表注册） > 下游配方与制品企业（涂料/纺织/电子） | 方向命中 |

依据：排序依据是**成本与营收的比例**和**退出选项的有无**：
非欧盟中小出口商没有欧盟实体、也没有数据，只能买授权书或委托唯一代表，
单物质 5 万–15 万美元对年欧盟营收百万美元级的公司是致命比例，退出成本最低——
所以它排第一。欧盟特种化学品中小企业品种少、吨位低，
单物质成本摊不开，但至少有本地数据与联合体渠道，排第二。
下游配方企业多数物质已由上游注册，只承担用途沟通与替代成本，排第三。
大型化工物质最多但营收基数大，且本身是数据拥有方（可以在联合体里定价），排第四。
「退出」的可观测代理是卷宗结构：截止期前 2.47 万份卷宗覆盖约 4,300 种物质，
而行业预估需注册物质在 9,000 种量级——差额里包含放弃注册的部分。


备注：这张卡回答「按物质开单的合规成本，会先打死谁」，不回答「REACH 的环境收益值不值」。

通道局限：regulatory_cost 的算式是 ``billed = revenue × (1 − burden)``，
它假设强制成本**与营收同比例**。REACH 的真实形状是「按物质固定收费」——
对只做一种物质的小企业，这笔钱与其营收无关，占比随营收缩小而爆炸。
本卡用「该组企业的平均物质数 × 单物质成本 ÷ 该组营收」把固定费折成比例，
在组内是近似，在组间比较时保留了「小企业占比更高」这个关键差异。

已知偏差：模型没有「退出欧盟市场」这条机制，而史料里它是最重要的反应之一
（不注册就没有市场，于是干脆不做）。所以本卡对最脆弱节点的伤害**偏低估**，
方向仍正确。这也是为什么 ground_truth 的第一名给的是退出成本最低的出口商，
而不是绝对支出最大的下游企业。

**两条读表须知（本卡与另外三张 regulatory_cost 卡共通）**：
① `regulatory_burden` 的存储精度是 0.01（`cards.py` 的 `slider_step` 舍入），
   所以 0.4% 这类比例会被记成 0。本卡对大型化工的 burden 因此是**高估**（记成 1%），
   对小企业（3%–5%）才是量级正确的。
② 损害绝对值整体乘在 `severity_scale = 0.5` 上，与史料无锚点对账——
   正确读法是**相对次序**，不是绝对百分比。


出处：欧盟委员会新闻室 2010-12-01《First REACH registration closes》：截至 2010-11-30 截止期， ECHA 共收到 24,675 份注册卷宗；欧盟 2010 年年度总报告（Publications Office）：首个截止期 ECHA 收到 25,000 份完整卷宗， 覆盖约 4,300 种物质；ECHA 费用规则（REACH 附件）：物质注册行政费 1,600–32,500 欧元（按吨位档）， 严格可控中间体 1,200（联合）/1,600（单独）欧元；行政费只占合规成本的一小部分，主体是数据与测试；RPA《Monitoring the Impacts of REACH on Innovation, Competitiveness and SMEs》： SIEF/联合体机制运行基本正常，但**授权书（LoA）成本对微型与小型企业仍是突出问题**， 成本分摊争议在第三与第二个截止期之间持续；SOCMA（美国特种化学品制造商与附属企业协会）公开表态（Manufacturing Chemist 报道）： REACH 对出口欧盟的中小企业造成「不成比例的经济影响」；行业报道（瑞欧科技/中国五矿化工商会/新浪财经 2010）：数据费是注册成本主体； 数据拥有方集中于少数欧洲巨头，且数据使用权逐期涨价（氧化铝 <1,000 吨档注册费 2,000 美元， 2010-12-01 后上调 50%，2013-05-30 之后再翻倍）

### 2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打）（2010-08 — 2011-02（禁令发布至延长））

- 震中：俄罗斯（禁令发布方）
- 时间尺度：每步 45 天（6 步 ≈ 270 天）
- 情景：2010 年夏天俄罗斯遭遇 130 年不遇的高温干旱与森林大火，约 20% 耕地绝收，
粮食产量由 2009 年的 9,700 万吨跌到 6,000—6,500 万吨。8 月 5 日政府宣布
自 8 月 15 日起禁止小麦、混合麦、大麦、黑麦与玉米出口，原定到 12 月 31 日，
后延长至 2011 年 6 月 30 日。
这不是关税，是**直接关掉出口**——全球市场少了一个主要供给方，
芝加哥小麦当日涨停（+8.27%，7.8575 美元/蒲式耳，23 个月新高）。
伤害落在两类国家身上：**小麦进口依存度高、且货源集中于俄罗斯**的国家
（埃及为全球最大进口国，面包补贴立刻吃紧），以及储备薄的低收入进口国。
受益方是能补位的出口国（美国、澳大利亚、加拿大）与替代货源（乌克兰、哈萨克斯坦，
但这两家当年同样减产并限制出口）。

- 史实受损排序：埃及（全球最大小麦进口国） > 阿尔及利亚（第二大进口国，补贴型） > 摩洛哥（进口依存度高、储备薄） > 印度尼西亚（进口量大、补贴燃油挤占财政） > 韩国（进口依存近 100%、储备厚） > 日本（进口依存近 100%、储备厚）
- 排序口径：真值按「进口账单增量 ÷ GDP」排，与价格通道同量纲；不按绝对美元排
（绝对额受进口总量影响，与"谁更痛"不是一回事）。

- 史实受益方：美国（承接缺口的主要出口国）、澳大利亚（替代出口国）、加拿大（减产，承接能力有限）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 1.00 | 1.00–1.00 | 0.99 | — | 埃及（全球最大小麦进口国） > 阿尔及利亚（第二大进口国，补贴型） > 摩洛哥（进口依存度高、储备薄） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.99 | — | 埃及（全球最大小麦进口国） > 阿尔及利亚（第二大进口国，补贴型） > 摩洛哥（进口依存度高、储备薄） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.99 | — | 埃及（全球最大小麦进口国） > 阿尔及利亚（第二大进口国，补贴型） > 摩洛哥（进口依存度高、储备薄） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.99 | — | 埃及（全球最大小麦进口国） > 阿尔及利亚（第二大进口国，补贴型） > 摩洛哥（进口依存度高、储备薄） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.99 | — | 埃及（全球最大小麦进口国） > 阿尔及利亚（第二大进口国，补贴型） > 摩洛哥（进口依存度高、储备薄） | 方向命中 |

依据：排序按「进口账单增量 ÷ GDP」（与价格通道同一量纲），并用史料交叉验证：
埃及是全球最大小麦进口国、对俄货源高度依赖，涨价直接推高进口费用与面包补贴，
国内小麦名义价格一年涨 32% —— 相对伤害最大。
阿尔及利亚为第二大进口国、同样以补贴为主，但其外储厚（1,600 亿美元），排第二。
摩洛哥进口依存度高而储备薄，排第三。
印尼进口量大但来源分散、且当年财政被燃油补贴挤占，排第四。
韩国、日本进口依存近 100%，但储备厚（90 天）、来源多元，排在末位。
受益方是美国（丰产，承接主要缺口）、澳大利亚（补位）与加拿大（自身减产、承接有限）。
注意：绝对金额口径下结论会不同（埃及进口账单增量约 10 亿美元量级），
本卡用的是相对口径，与模型输出可比。


备注：这张卡回答「关掉一个主要出口国的出口，代价按什么分摊」，不回答「禁令该不该发」。

机制边界一：**俄罗斯的动机是保国内供应**，禁令对它自己是"用出口收入换国内稳定"。
模型只记了它作为震中的自伤（30% 常数）与谷物出口收益的损失，
表达不了「国内面包价格因此稳住」这项收益——所以对俄的净评估偏负面。

机制边界二：2010 年乌克兰、哈萨克斯坦同样减产并限制出口，
模型只能把它们的补位能力记成「没有」；真实世界里这几家的行为会放大粮价。

口径边界：`commodity_import_share` 的滑块步长是 0.002，日韩的真实占比
（0.03%—0.08%）因此被记成 0.2%，是**高估**；但它们在真值里排最后，
高估只影响幅度、不影响名次。

与 1973/1979 的关系：三张卡同属「供给冲击 → 价格通道」，但 1973/1979 是
产油国主动限供（同时受益），本卡是出口国因灾停供（自身也受损）——
同构检索会把它们放在同一组，读的时候要看这一条差异。

**本卡不检验级联机制（必须一起读）**：为了让排序可复现，除埃及一条实物边外
全部走价格通道，于是名次实际上等于「谷物进口账单占 GDP」的名次——
五个模型给出同一个答案（`ceiling`：案例有效，但不区分模型）。
这不是「机制被证实」，而是**输入直接决定了输出**（同报告 §五「价格幅度是
输入的乘积」那条警告）。它的价值在别处：① 让价格类样本到 5 例；
② 提供一个「纯价格、零随机」的对照点——读别的卡时若换了模型名次就变，
说明那是级联在起作用；本卡的名次一次都不变，正好是这条判断的零点。


出处：新华网 2010-08-05（经中国社会科学网转载）：俄政府决定临时禁止粮食及粮食产品出口， 8 月 15 日至 12 月 31 日有效；当日芝加哥小麦 9 月合约涨停收于 7.8575 美元/蒲式耳（+8.27%）， 创 23 个月新高；央视《中国财经报道》2010-09：俄农业部长预计全年粮食产量由上年 9,700 万吨降至 6,000—6,500 万吨；普京 9 月 2 日表示解除禁令至少要到明年收购结束后再议；《中国证券报》2010-08-09：小麦产量预期由上年 6,200 万吨降至 4,500 万吨（降近三成）； FAO 表示全球小麦库存充足、供需总体平衡，欧盟软小麦出口许可当周增加 31.2 万吨；FAO《作物前景与粮食形势》：埃及面包补贴是粮食政策关键，世界小麦涨价大幅推高 2010/11 年度进口费用与补贴开支；2011 年 3 月美国硬红冬麦出口价同比高 73%； 埃及国内小麦名义价格截至 2010 年 12 月的一年上涨 32%；FAO《全球食品价格监测》2010-10：按进口依存度列示的脆弱国家名单 （毛里塔尼亚 100%、利比亚 92% 等），并指出北非小麦进口高度集中；ScienceDirect《Agricultural and food security impacts from the 2010 Russia flash drought》： 2010 年主要小麦进口国依次为埃及、阿尔及利亚，其后为巴西、日本、韩国、摩洛哥、美国； 埃及等国对俄小麦出口高度依赖；The Western Producer 2010-08-12：加拿大因自身减产难以扩大销售，美国因丰产承接主要缺口

### 2011 美国杜宾修正案（借记卡交换费上限）（2011-10-01 — 2012-09（Regulation II 生效后首年））

- 震中：美联储（Regulation II 制定方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2010 年《多德-弗兰克法案》里的杜宾修正案要求美联储限制借记卡交换费，
2011-06-29 落地的 Regulation II 把上限压到 **每笔 21 美分 + 交易额 5 个基点**
（另可加至多 1 美分欺诈调整），2011-10-01 生效；适用于合并资产 ≥100 亿美元的发卡行，
更小的机构豁免。
这不是罚款，也不是禁令，而是**监管直接给一条收入线定价**：
受监管发卡行的平均每笔交换费从 44–50 美分掉到约 24 美分，降幅接近一半；
豁免机构反而维持在约 43 美分，并因此获得了相对价格优势。
同一刀切下去，伤害与「借记业务占营收多少」成正比：区域发卡行借记业务更集中、
缺少信用卡与财富管理对冲，资产却刚过 100 亿美元门槛——它们是受损最重的一档；
巨型银行绝对损失大，但占营收比例小。受益方是零售商（成本直接下降）、
豁免的小机构（价格优势）与新兴的 PIN 借记网络（双网络路由要求带来的入口）。

- 史实受损排序：区域发卡行（资产 100–500 亿美元） > 巨型发卡行（资产 >5,000 亿美元） > 借记卡持卡人（聚合）
- 史实受益方：大型零售商（Walmart / Target / Home Depot / Kroger）、豁免机构（社区银行与信用社，资产 <100 亿美元）、新兴 PIN 借记网络与收单机构

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.68 | 0.67–1.00 | -0.47 | — | 借记卡持卡人（聚合） > 区域发卡行（资产 100–500 亿美元） > 卡组织（Visa / Mastercard） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.93 | 0.67–1.00 | 0.73 | — | 区域发卡行（资产 100–500 亿美元） > 巨型发卡行（资产 >5,000 亿美元） > 借记卡持卡人（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 区域发卡行（资产 100–500 亿美元） > 巨型发卡行（资产 >5,000 亿美元） > 借记卡持卡人（聚合） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | -0.40 | — | 借记卡持卡人（聚合） > 区域发卡行（资产 100–500 亿美元） > 卡组织（Visa / Mastercard） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | -0.50 | — | 借记卡持卡人（聚合） > 区域发卡行（资产 100–500 亿美元） > 卡组织（Visa / Mastercard） | 方向命中 |

依据：排序依据是「被定价的那条收入线占营收多少」，不是绝对金额：
区域发卡行资产刚过 100 亿美元门槛（无法合规地豁免），借记业务更集中，
交换费约占营收 3%–4%，且缺少信用卡与财富管理对冲 ⇒ 相对伤害最重。
巨型发卡行绝对减收最大（20 家最大发卡行首年合计约 15 亿美元），
但占营收比例小、可转嫁给其他业务 ⇒ 相对伤害次之。
持卡人排第三：银行减收后收紧免费账户条件与借记奖励、并尝试收取账户月费
（该月费在舆论压力下撤回），这部分成本没有单一计量口径，只能按「确实发生了」计入。
卡组织（Visa/Mastercard）不算受害者：交换费不是它的收入，它只损失路由与处理量，
因此在本卡里标为**中介**而不是受害方。
受益方三选三：零售商（费率下降即成本节省）、豁免机构（维持约 43 美分且获得份额）、
新兴 PIN 网络（双网络路由要求带来的结构性入口）。


备注：这张卡回答「监管把一条收入线直接定价之后，伤害按什么分摊」，不回答「消费者最终有没有受益」。

通道局限（与 NEM3、SOX 两卡同一口径）：``regulatory_cost`` 表达的是「营收被扣走一块」，
而杜宾修正案是「营收里的一条线被削价」——两者在会计上形状相同（都让收入端变小），
但机制不同：本卡各节点的 burden 是从「该行交换费占营收的比例」估出来的，
**不是模型对费率上限的推演**。模型算不出「0.50 → 0.24」这一刀，
它只承接这一刀的后果，这是本卡最重要的口径边界。

已知偏差一：模型没有「转嫁到其他费用」这条机制。现实中大行曾尝试对借记卡账户收月费，
在舆论压力下撤回；若转嫁成功，实际伤害会比模型小。
已知偏差二：消费者虽已作为节点建模，但其 burden（1%）是从「奖励削减与账户条件收紧」
倒推的量级，没有可直接计量的口径。

**两条读表须知（本卡与另外三张 regulatory_cost 卡共通）**：
① `regulatory_burden` 的存储精度是 0.01，所以 1.5% 会被记成 1%、0.2% 会被记成 0。
② 损害绝对值整体乘在 `severity_scale = 0.5` 上，与史料无锚点对账——
   正确读法是**相对次序**，不是绝对百分比。


出处：美联储 Reg II 最终规则（2011-06-29 新闻稿）：交换费上限为每笔 21 美分 + 交易额 5 个基点， 另加至多 1 美分欺诈调整；适用于合并资产 ≥100 亿美元的发卡行，2011-10-01 生效；美联储《2011 Interchange Fee Revenue, Covered Issuer Costs, and Covered Issuer and Merchant Fraud Losses Related to Debit Card Transactions》：受监管发卡行平均每笔交换费约 0.24 美元， 豁免发卡行约 0.43 美元；受监管交易约占全部借记交易的 58%–59%；George Mason 大学法学院《Price Controls on Payment Card Interchange Fees: The U.S. Experience》： 上限把受监管银行的平均交换费从约 0.50 美元降到 0.24 美元；UNC Banking Institute（2014）综述：规则前美联储估算大行借记交换费收入将下降 70%–80%、 行业每年损失逾 60 亿美元；生效首年，20 家交换费收入最高的银行中有 16 家合计减少约 15 亿美元；ABC News（2011-11）与 GAO《Community Banks and Credit Unions》：豁免门槛为 100 亿美元资产； 零售组织在规则生效后起诉美联储要求进一步降费——证明零售商是受益方；Washington Examiner（2013-10）复盘：规则生效三年后「没有一方满意」——银行减收、零售商仍在起诉； 银行最初尝试的借记账户月费在舆论压力下撤回，借记卡奖励与免费账户条件收紧， 部分成本由持卡人承担（未形成可直接计量的单一口径）

### 2011 泰国洪灾硬盘断供（2011年7月—2012年1月）

- 震中：西部数据
- 时间尺度：每步 40 天（5 步 ≈ 200 天）
- 情景：泰国大城府工业区被淹，西部数据（WD）主要硬盘厂与日本电产（NIDEC）马达厂停产，全球硬盘出货量当季下滑约三成，PC 厂商被迫涨价与推迟出货。
- 史实受损排序：日本电产 > 惠普 > 戴尔 > 联想
- ⚠ **稳定性 50%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：惠普(100%)、日本电产(100%)、联想(60%)
- 史实受益方：希捷

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.68 | 0.67–1.00 | 0.22 | — | 戴尔 > 联想 > 日本电产 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.99 | 0.67–1.00 | 0.40 | — | 戴尔 > 日本电产 > 惠普 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.40 | — | 戴尔 > 日本电产 > 惠普 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | — | — | 戴尔 > 惠普 > 联想 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | — | — | 戴尔 > 惠普 > 联想 | 方向命中 |

依据：WD 是震中不计入排名。日本电产（马达）与 PC 厂商受损最重：2011Q4 全球硬盘出货下滑约 30%、价格翻倍，惠普与戴尔因库存低被迫推迟出货并上调售价；希捷自有产线未受淹，靠库存与涨价部分对冲；联想因库存策略较稳、受影响相对靠后。 希捷（STX）自有产线未受淹，凭库存与产能份额上升，是受益方而非受损方，故从受损排序中移除并列入受益名单。

备注：单点断链：WD 与 NIDEC（主轴马达全球份额约七成）同时停产，硬盘价格翻倍。史实里 PC 厂商受损取决于其硬盘库存与长约覆盖，这也是「库存天数」字段最直接的一次检验。 已按史料把 STX 从受损改为受益，并补 WDC→STX 替代边（竞争对手停产→承接份额）。

出处：IHS iSuppli 2011 Q4 HDD 出货统计；Western Digital 2012 Q1 财报（泰国洪水影响说明）；Nidec 2011 年灾害损失公告

### 2011 日本地震供应链中断（2011年3月—2011年8月）

- 震中：瑞萨电子
- 时间尺度：每步 30 天（5 步 ≈ 150 天）
- 情景：东日本大地震致瑞萨那珂工厂停产（全球车用 MCU 约三成份额），信越、胜高硅片同步减产，整车厂因缺芯被迫限产。
- 史实受损排序：丰田 > 日产 > 通用汽车 > 大众 > 博世

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.54 | 0.00–0.67 | -0.29 | — | 博世 > 通用汽车 > 日产 | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.67 | 0.67–0.67 | -0.12 | — | 通用汽车 > 日产 > 博世 | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | -0.10 | — | 通用汽车 > 日产 > 大众 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | — | — | 博世 > 通用汽车 > 日产 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | — | — | 博世 > 通用汽车 > 日产 | 方向命中 |

依据：2011 年日本车企减产最重（丰田全球产量同比约 -9%，日产 -8%），通用因缺芯停产数周，大众受影响相对较小，一级供应商博世随整车厂波动。

备注：单点断链的教科书案例：瑞萨一家停产即可让全球整车厂限产，但影响集中在 2 个季度内，库存与复产速度决定恢复曲线。

出处：Renesas 2011 Q1-Q2 财报与复产公告；IHS iSuppli 2011 汽车半导体供应报告；Toyota / GM / VW 2011 年生产公告

### 2012 德国 EEG 补贴下调（光伏参与权重新定价）（2011年—2012年）

- 震中：德国联邦环境部
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：德国《可再生能源法》(EEG) 连续下调光伏上网电价补贴并引入装机总量走廊，2012 年修订进一步压缩开发商可获得的单位电价。已建项目的现金流被削薄，新建项目的投资回收期拉长，组件与安装环节同步承压。
- 史实受损排序：德国光伏项目开发商（聚合） > 德国安装与分销商（聚合） > 组件制造商（聚合）
- ⚠ **稳定性 50%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：德国光伏项目开发商（聚合）(100%)、德国安装与分销商（聚合）(100%)、组件制造商（聚合）(100%)
- 史实受益方：传统电力公司（聚合）、电网运营商（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.67–1.00 | -0.82 | — | 组件制造商（聚合） > 德国安装与分销商（聚合） > 德国光伏项目开发商（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | -0.42 | — | 德国安装与分销商（聚合） > 组件制造商（聚合） > 德国光伏项目开发商（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | -0.50 | — | 德国安装与分销商（聚合） > 组件制造商（聚合） > 德国光伏项目开发商（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | -1.00 | — | 组件制造商（聚合） > 德国安装与分销商（聚合） > 德国光伏项目开发商（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | -1.00 | — | 组件制造商（聚合） > 德国安装与分销商（聚合） > 德国光伏项目开发商（聚合） | 方向命中 |

依据：项目开发商受单位电价下调直接冲击最重；安装分销环节利润薄、固定成本占比高，次之；组件商可通过出口转移部分产能。传统电力与电网方因竞争者被削价相对受益。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：Germany：Renewable Energy Sources Act (EEG) 2012 amendment；BMU：Erfahrungsbericht zum EEG 2011；IEA National Survey Report: Germany (PVPS)

### 2012 伊朗 SWIFT 排除与欧美石油金融次级制裁（2012年3月—2013年3月）

- 震中：美国（次级金融制裁发起方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2012 年 3 月欧盟决议推动 SWIFT 切断受制裁伊朗银行连接，配合美国 NDAA 2012 次级金融制裁要求买方削减伊朗原油采购。伊朗原油出口腰斩、里亚尔暴跌并陷入深度衰退；土耳其面临黄金换油结算审查，印/韩/日被迫切换高价替代原油并承担结算摩擦；沙特与伊拉克作为核心替代产油国承接份额受益。
- 史实受损排序：伊朗 > 土耳其（邻国贸易与黄金换油结算方） > 印度（卢比机制绕行买方） > 韩国（凝析油买方） > 日本（原油买方）
- 排序口径：金融结算封锁深度与原油切换摩擦排序
- 史实受益方：沙特阿拉伯（主力替代产油国）、伊拉克（重质油替代增量方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.76 | 0.67–1.00 | 0.82 | — | 土耳其（邻国贸易与黄金换油结算方） > 伊朗 > 韩国（凝析油买方） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.70 | 0.67–1.00 | 0.85 | — | 土耳其（邻国贸易与黄金换油结算方） > 伊朗 > 韩国（凝析油买方） | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.90 | — | 伊朗 > 土耳其（邻国贸易与黄金换油结算方） > 韩国（凝析油买方） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.79 | — | 伊朗 > 土耳其（邻国贸易与黄金换油结算方） > 韩国（凝析油买方） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.80 | — | 土耳其（邻国贸易与黄金换油结算方） > 伊朗 > 韩国（凝析油买方） | 方向命中 |

依据：2012—2013 年伊朗实际 GDP 萎缩约 -6.6%、原油出口从 250 万桶/日跌至约 110 万桶/日；土耳其面临银行次级合规风险与双边贸易收缩；印/韩/日承受绕行与换油成本；沙特与伊拉克显著增产受益。

备注：2012 伊朗 SWIFT 排除非星型多跳历史卡：覆盖次级清算冻结、替代产油国承接与对土/韩反向需求回流。

出处：U.S. NDAA FY2012 Sec. 1245 & EU Council Regulation 267/2012 (SWIFT Disconnection)；EIA / IEA 2012—2013 Iran Crude Oil Export Reduction & Asian Buyer Shifts；IMF Country Report (2014) — Islamic Republic of Iran GDP & Exchange Rate Impact

### 2012—2014 日本 FIT 上网电价下调（2012年7月—2015年）

- 震中：日本经济产业省
- 时间尺度：每步 120 天（6 步 ≈ 720 天）
- 情景：日本 2012 年引入固定价格收购制度（FIT），光伏收购价全球最高，装机激增；随后逐年大幅下调收购价并暂停部分项目认证，项目收益率与开发商融资条件同步恶化。
- 史实受损排序：日本光伏开发商（聚合） > EPC 与安装商（聚合） > 项目融资银行（聚合）
- 史实受益方：传统电力公司（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.67 | 0.67–0.67 | 0.33 | — | EPC 与安装商（聚合） > 传统电力公司（聚合） > 日本光伏开发商（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.84 | 0.67–1.00 | 0.40 | — | 日本光伏开发商（聚合） > EPC 与安装商（聚合） > 项目融资银行（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.50 | — | EPC 与安装商（聚合） > 日本光伏开发商（聚合） > 项目融资银行（聚合） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.50 | — | 传统电力公司（聚合） > EPC 与安装商（聚合） > 日本光伏开发商（聚合） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.50 | — | EPC 与安装商（聚合） > 传统电力公司（聚合） > 日本光伏开发商（聚合） | 方向命中 |

依据：开发商单位电价被直接削减，已批未建项目收益率跌破门槛；EPC 与安装商订单随之萎缩；融资银行面临项目重估。传统电力相对受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与德国 EEG 卡的区别：日本是**从极高水平起步的连续大幅下调**（首年 42 日元/kWh），退坡斜率更陡。

出处：日本经济产业省（METI）：再生可能エネルギー固定価格買取制度 调价公告 2013—2015；METI 调达价格委员会 各年度资料；IEA National Survey Report: Japan (PVPS)

### 2012 西班牙光伏补贴暂停与追溯削减（2012年1月—2014年）

- 震中：西班牙政府
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：西班牙以皇家法令（RDL 1/2012）暂停新建可再生能源项目的补贴资格，并对已投产项目追溯削减上网电价、引入「合理收益率」重算机制。已建电站的现金流与资产估值同时下修，融资成本上升。
- 史实受损排序：已投产光伏电站业主（聚合） > 西班牙项目开发商（聚合） > 项目投资方（聚合）
- 史实受益方：传统电力公司（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.69 | 0.67–1.00 | 0.88 | — | 已投产光伏电站业主（聚合） > 西班牙项目开发商（聚合） > 传统电力公司（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.67 | — | 已投产光伏电站业主（聚合） > 项目投资方（聚合） > 西班牙项目开发商（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 已投产光伏电站业主（聚合） > 西班牙项目开发商（聚合） > 项目投资方（聚合） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 1.00 | — | 已投产光伏电站业主（聚合） > 西班牙项目开发商（聚合） > 传统电力公司（聚合） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 1.00 | — | 已投产光伏电站业主（聚合） > 西班牙项目开发商（聚合） > 传统电力公司（聚合） | 方向命中 |

依据：已投产电站同时承受电价下调与资产重估，受损最重；开发商失去新增项目通道；投资方受损体现在资本成本与估值，现金流冲击相对间接。传统电力公司因竞争者被削弱而相对受益。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：Spain：Real Decreto-ley 1/2012（补贴暂停）；Spain：Ley 24/2013 电力行业法（合理收益率机制）；CNMC 2013—2014 年电力监管报告；IEA National Survey Report: Spain (PVPS)

### 2012 美国中西部干旱（玉米大豆减产）（2012年5月—2013年4月）

- 震中：美国
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：美国中西部遭遇半个世纪以来最严重干旱，玉米产量较趋势下降约一成以上，玉米、大豆价格在 2012 年夏秋季明显上涨，饲料与食品成本向进口国传导。与 2007—08 的差别在于：这次是供给端天灾，没有出口禁令叠加。
- 史实受损排序：埃及 > 墨西哥 > 韩国 > 日本 > 中国
- 史实受益方：巴西、阿根廷

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.67–1.00 | 0.85 | — | 埃及 > 墨西哥 > 韩国 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.81 | 0.67–1.00 | 0.63 | — | 墨西哥 > 埃及 > 韩国 | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.80 | — | 墨西哥 > 埃及 > 日本 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.97 | — | 埃及 > 墨西哥 > 韩国 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.40 | — | 墨西哥 > 韩国 > 日本 | 方向命中 |

依据：埃及与墨西哥的玉米进口账单占比最高、且饲料链传导快；中日韩库存与购买力较强；中国当年库存高企，实际受损有限。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：USDA WASDE 2012 年度各期；FAO Food Price Index 2012；NOAA：2012 年美国干旱监测年度报告；世界粗粮指示价（US No.2 黄玉米 FOB 墨西哥湾）2012/13 年度预测：+16% 至约 325 美元/吨；USDA ERS：2012/13 营销年度玉米农场均价 6.89 美元/蒲式耳（历史最高）；FAOSTAT：各国谷物进口额（2012 埃及 58.45 亿、日本约 87.3 亿美元；1972-73 印度 1.053 亿美元）；World Bank：各国 GDP 现价美元（2012 埃及 2791 亿、日本 6.20 万亿；1972 印度约 715 亿）

### 2013—2019 巴塞尔 III 资本与流动性要求（2013年—2019年）

- 震中：巴塞尔银行监管委员会
- 时间尺度：每步 365 天（6 步 ≈ 2190 天）
- 情景：巴塞尔 III 提高核心一级资本充足率与流动性覆盖率要求，中小银行与专业化放贷机构因无法摊薄合规与资本成本而收缩业务，行业出现持续整合；大型银行的相对优势扩大。
- 史实受损排序：专业放贷机构（聚合） > 中小银行（聚合）
- ⚠ **稳定性 50%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：中小银行（聚合）(100%)、专业放贷机构（聚合）(100%)、合规与风险系统供应商（聚合）(57%)
- 史实受益方：大型银行（聚合）、合规与风险系统供应商（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.95 | 0.50–1.00 | — | — | 中小银行（聚合） > 专业放贷机构（聚合） > 大型银行（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.95 | 0.50–1.00 | — | — | 中小银行（聚合） > 专业放贷机构（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | — | — | 中小银行（聚合） > 专业放贷机构（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 中小银行（聚合） > 专业放贷机构（聚合） > 大型银行（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | — | — | 中小银行（聚合） > 专业放贷机构（聚合） > 大型银行（聚合） | 方向命中 |

依据：专业放贷机构资本补充渠道最窄，受损最重；中小银行次之；大型银行因规模摊薄与市场份额上升而受益，合规供应商获得新增订单。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与多德-弗兰克卡的区别：那张是**行为监管**（披露/消费者保护），这张是**资本约束**（资产负债表）。同属合规成本通道但传导路径不同。

出处：BCBS：Basel III: A global regulatory framework for more resilient banks (2010/2011)；BIS：Basel III monitoring report 各期；ECB / FDIC：中小银行整合与资本约束研究

### 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价）（2013-06-06 — 2014-06（临时税生效至价格承诺执行满一年））

- 震中：欧盟委员会（贸易救济调查与价格承诺）
- 时间尺度：每步 45 天（8 步 ≈ 360 天）
- 情景：2013-06-06 欧盟对中国晶体硅光伏组件与关键部件开征 11.8% 临时反倾销税，
并预设 8 月 6 日升至平均 47.6%。7 月 27 日中欧达成价格承诺，
8 月 2 日欧委会批准、12 月 5 日终裁公布：参与承诺的约 95–121 家中国企业
免征税，代价是**最低限价 €0.56/W 与每年 7 GW 的对欧出口配额**；
未参与或超配额部分仍按 47.6% 征税，安排持续到 2015 年底。

这不是禁令：中国组件照卖，只是「卖多少」被配额卡住、「卖多便宜」被限价托住。
于是伤害分两条路走——**准入通道**（配额切走了对欧出货量，配额由商会按企业分配，
头部拿大头、中小拿不到）与**成本通道**（限价把欧洲买家的组件成本从约 €0.45–0.50/W
抬到 €0.56/W，等同 20–24% 的隐性关税，地面电站项目最先不经济）。

同期欧盟市场自己在缩：新增装机由 2012 年约 16 GW 降到 2013 年约 11.6 GW。
所以这是**全行业下行 + 份额在行业内部重新分配**：尚德进入破产重整、赛维靠政府救助续命，
而晶科当年转盈、台厂电池产能利用率升到 80–90%。

- 史实受损排序：尚德电力（无锡尚德，组件出货曾全球第一） > 赛维 LDK（硅片与多晶硅） > 英利绿色能源（2012—2013 出货第一） > 欧洲地面电站开发商与安装商（聚合） > 天合光能（组件与电站） > SolarWorld（欧洲组件厂） > 晶科能源（组件，2013 转盈） > 台湾电池片厂（茂迪 / 新日光 / 昱晶，聚合）
- 排序口径：按 2013 年可观测经营结果排序：破产重整 / 依赖救助 > 年度净亏损额 > 出货与毛利率恢复 > 转盈。
与模型输出的「分配层实力折损」同向，但**不是同一个量**（破产是终局，净亏是当年流量）。

- ⚠ 其中 **欧洲地面电站开发商与安装商（聚合）、台湾电池片厂（茂迪 / 新日光 / 昱晶，聚合）** 的名次属**推断**（供应链连带／凑足受害方），史料未直接给出，引用时只宜作参考
- 史实受益方：台湾电池片厂（茂迪 / 新日光 / 昱晶，聚合）、SolarWorld（欧洲组件厂）、晶科能源（组件，2013 转盈）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.64 | 0.33–0.67 | 0.16 | — | 赛维 LDK（硅片与多晶硅） > 尚德电力（无锡尚德，组件出货曾全球第一） > 台湾电池片厂（茂迪 / 新日光 / 昱晶，聚合） | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.99 | 0.67–1.00 | 0.87 | — | 赛维 LDK（硅片与多晶硅） > 尚德电力（无锡尚德，组件出货曾全球第一） > 英利绿色能源（2012—2013 出货第一） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.90 | — | 赛维 LDK（硅片与多晶硅） > 尚德电力（无锡尚德，组件出货曾全球第一） > 英利绿色能源（2012—2013 出货第一） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.17 | — | 赛维 LDK（硅片与多晶硅） > 尚德电力（无锡尚德，组件出货曾全球第一） > 台湾电池片厂（茂迪 / 新日光 / 昱晶，聚合） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.16 | — | 赛维 LDK（硅片与多晶硅） > 尚德电力（无锡尚德，组件出货曾全球第一） > 台湾电池片厂（茂迪 / 新日光 / 昱晶，聚合） | 方向命中 |

依据：排序依据是**可观测的经营结果**，不是模型输出：无锡尚德 2013-03-20 进入破产重整、
确认债权约 71 亿元、普通债权清偿率约 31%（终局最重）；赛维 LDK 已连续七个季度亏损、
依赖地方政府救助；英利当年净亏 3.212 亿美元，是上市组件商里亏损最大的一家；
欧洲开发商/安装商承受限价带来的 10–20% 成本上升，而欧盟新增装机由 16 GW 降到 11.6 GW；
天合净亏 7790 万但出货增 62%、毛利率由 4.4% 回到 12.3%；SolarWorld 虽被保护，
仍要靠增资与重组续命（2017 年才破产），说明「被保护」不等于「能盈利」；
晶科当年转盈 3110 万、出货增 93.4%；台厂电池片不受措施约束，产能利用率升到 80–90%。

**口径要说清**：这里混用了「终局」（破产 / 救助 / 续命）与「当年幅度」（净亏损额）两种证据。
破产与「亏 3.2 亿」不是同一个量，但两者都指向**受损更重**，方向一致；
若要严格比较幅度，需要同一年的同口径净利数据，本卡没有取到（部分主体未上市）。
所以这张卡证明的是**排序**，不是幅度。


备注：这张卡要检验的机制是：**准入冲击下的份额再分配是否真的压得住头部企业的伤害**。

为什么这条值得单独建卡（对照 §30 的选例标准）：
1. 配额把「卖多少」变成了**按企业分配的额度**，而不是所有人都同比例受损——
   这给了替代边一个真实的落点；
2. 替代边的承接方（英利、天合、晶科、SolarWorld）**全都在真值受害者集合内**，
   只是排名靠后——这正是「某个受害者因为承接别人的份额而被往前推」的结构；
3. 承接方名次分散（第 3、5、6、7 名），不像多数旧卡那样全落在真值之外。

已知不对称，必须写进解读：
· 模型里替代边只给承接方发收益（`settle_benefits`），不减免受害方的损害；
  而现实里「份额转移」对承接方是量增、对让出方是量减，两者是同一枚硬币。
  所以本卡能检验「承接方会不会被往前推」，不能检验「让出方因此更轻」。
· 全行业下行（欧盟装机 16 → 11.6 GW）是背景噪声：它让所有节点同时受损，
  因此「谁受损更重」更多由**对欧敞口与财务缓冲**决定，而不是由拓扑决定。
  这是本卡最可能的失效点——若判读为「无区分」，原因应记在这里。

没有 magnitude：准入型案例只判方向（路线 A）。各节点 regulatory_burden 一律写 0.0，
因为本卡不含卡片级强制成本，若不显式写 0 会被 `compile_graph` 的兜底口径误计费。


出处：欧盟委员会对华光伏反倾销/反补贴案时间线：2012-09-06 与 2012-11-08 分别立案；2013-06-04 决定、 06-06 起征 11.8% 临时反倾销税；2013-08-02 批准价格承诺、08-06 实施；2013-12-05 终裁公布 反倾销与反补贴最终措施。参与承诺企业免征，未参与或超配额部分按 47.6% 征税，安排有效期至 2015 年底；价格承诺内容（多方一致口径）：最低限价 €0.56/W，年度对欧出口上限 7 GW； 签约企业约 95 家（另一口径 121 家），其出口额约占中国对欧光伏出口的 70%； 配额由机电商会（CCCME）在签约企业之间分配；无锡尚德破产重整：2013-03-18 由 8 家银行组成的债权人委员会提出申请，2013-03-20 无锡中院裁定重整； 申报债权约 100 亿元、其中确认约 71 亿元，顺风光电以 30 亿元接盘，普通债权清偿率约 31%。 江西赛维 LDK 当时已连续七个季度亏损，依靠地方政府救助维持；2013 财年（美股上市中国光伏企业，美元口径）：晶科营收 11.7 亿（+47.6%）、净利 3110 万 （2012 亏 2.476 亿）；阿特斯净利 4560 万（2012 亏 1.951 亿）；天合出货 2.58 GW、营收 17.7 亿、 净亏 7790 万（2012 亏 2.666 亿）；晶澳净亏 7050 万；英利出货 3234.3 MW、营收 22.165 亿、 净亏 3.212 亿美元（2012 亏 4.919 亿），2012—2013 均为全球出货第一；市场结构与价格：中国组件约占欧盟市场 80%；欧盟新增装机 2012 年约 16 GW（≈全球 55%）， IHS 估 2013 年约 11.6 GW、BNEF 估 9.5 GW；限价前成交价约 €0.45–0.50/W， €0.55–0.57/W 的限价相当于对华 20–24% 的反倾销税率；地面电站需组件价约 €0.50/W 才可行；台厂受益：台湾电池片厂（茂迪、新日光、昱晶等）不受该措施约束，是欧洲组件厂的主要电池供应商； 2013 年二季度起产能利用率升至 80–90%；分析机构判断其在欧洲份额上升，长期受益于高效产品需求。 另一面：价格承诺取消了惩罚性关税，中国组件厂优先采用自有电池，短期内台厂存在被抽单风险；欧洲本地厂商的处境：Q-Cells 2012 年破产、Conergy 2013-07 申请破产、SolarWorld 靠增资与业务重组 续命（2017-05 才进入破产程序），说明「被保护」不等于「能盈利」

### 2013 西班牙「太阳能税」（自发自用收费）（2013年—2018年）

- 震中：西班牙政府
- 时间尺度：每步 120 天（6 步 ≈ 720 天）
- 情景：西班牙在 2013 年电力行业法中引入对自发自用电量的收费（俗称「太阳能税」），并对已投产项目按「合理收益率」重算补贴，自用与储能项目的经济性被显著压低。
- 史实受损排序：自发自用项目业主（聚合） > 储能与自用设备商（聚合）
- 史实受益方：传统电力公司（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.55 | 0.50–1.00 | — | — | 储能与自用设备商（聚合） > 自发自用项目业主（聚合） | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.85 | 0.50–1.00 | — | — | 自发自用项目业主（聚合） > 储能与自用设备商（聚合） > 传统电力公司（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | — | — | 自发自用项目业主（聚合） > 储能与自用设备商（聚合） > 传统电力公司（聚合） | 方向命中 |
| SIR 仓室传播 | 0.50 | 0.50–0.50 | — | — | 储能与自用设备商（聚合） > 传统电力公司（聚合） > 自发自用项目业主（聚合） | 部分命中 |
| 阈值级联（Watts） | 0.50 | 0.50–0.50 | — | — | 储能与自用设备商（聚合） > 传统电力公司（聚合） > 自发自用项目业主（聚合） | 部分命中 |

依据：自用业主的项目回收期被直接拉长，储能的经济性被同时削弱（充放两次计费）；传统电力因竞争者成本上升而相对受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

这是「**对不买电的行为收费**」——监管定价里最特殊的一档。与 2012 西班牙补贴暂停卡互补：那张削补贴，这张削自用。

出处：Spain：Ley 24/2013 del Sector Eléctrico 与 RD 900/2015（自用电收费）；CNMC：2014—2016 年自用电登记与收费报告；IEA National Survey Report: Spain (PVPS)

### 2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场）（2014-08 — 2015-08（禁令首年，含 2015-06 延长））

- 震中：俄罗斯（禁令发布方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2014-08-07 俄罗斯以反制西方制裁为由，禁止从欧盟、美国、加拿大、澳大利亚、挪威
进口肉类、乳制品、鱼类、果蔬与坚果，为期一年（2015-06 延长）。
它不是关税，而是**直接关掉一个市场**：货再好也进不去。
可观测的结果是贸易额的断崖：欧盟对俄农产品出口由 2013 年 116 亿欧元
降至 2015 年 53 亿欧元，**接近腰斩**；其中波兰 12.5 亿→4.0 亿、
立陶宛 13.7 亿→4.9 亿（绝对降幅最大）。
伤害高度集中于「对俄出口占比高」的国家与品类：波兰苹果一半以上销往俄罗斯、
芬兰 41% 的黄油与 47% 的冻鱼、立陶宛与拉脱维亚约 43% 的肉肠类产品。
受益方是转口国（白俄罗斯）与替代供应国（土耳其、巴西、埃及），以及俄国内农业——
但欧盟整体农产品出口在同期仍增长 5.3%，说明**总量能转移、特定国家与品类不能**。

- 史实受损排序：立陶宛（乳制品与肉制品） > 波兰（苹果与蔬果） > 芬兰（乳制品与冻鱼） > 挪威（三文鱼，非欧盟但同被禁） > 荷兰（蔬果与乳制品，转口型） > 德国（绝对额大、占比低）
- 排序口径：相对损失口径（出口降幅 ÷ 自身经济规模），与模型的实力折损百分比同一量纲。
绝对金额口径会给出完全不同的次序（德国第一），两种都在史料里，不可混用。

- 史实受益方：白俄罗斯（转口与替代供应）、土耳其（蔬果替代供应）、俄罗斯国内农业生产者（进口替代）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.64 | 0.33–0.67 | -0.04 | — | 德国（绝对额大、占比低） > 芬兰（乳制品与冻鱼） > 立陶宛（乳制品与肉制品） | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.77 | 0.00–1.00 | 0.72 | — | 波兰（苹果与蔬果） > 立陶宛（乳制品与肉制品） > 芬兰（乳制品与冻鱼） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.94 | — | 波兰（苹果与蔬果） > 立陶宛（乳制品与肉制品） > 芬兰（乳制品与冻鱼） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | -0.09 | — | 德国（绝对额大、占比低） > 芬兰（乳制品与冻鱼） > 立陶宛（乳制品与肉制品） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | -0.27 | — | 德国（绝对额大、占比低） > 芬兰（乳制品与冻鱼） > 立陶宛（乳制品与肉制品） | 方向命中 |

依据：排序按**相对损失**（占自身规模的比例）而不是绝对金额，这是本模型的口径：
立陶宛对俄农产品出口由 13.7 亿降至 4.9 亿欧元，绝对降幅最大，
且相当于其当年 GDP 的约 1.8%（GDP 约 480 亿美元），排第一。
波兰同样降了 8.5 亿欧元，但其 GDP 约 5,500 亿美元，占比只有约 0.15%，
伤害集中在苹果这一个品类上，排第二。
芬兰 41% 的黄油与 47% 的冻鱼依赖该市场，品类集中度高于波兰以外各国，排第三。
挪威三文鱼同被禁，但全球需求可部分转移，排第四。
荷兰与德国绝对额可观（德国 18.3 亿欧元为各国最高），但市场高度分散，排最后。
**注意次序与「谁亏得多」的直觉相反**：绝对金额上德国、波兰、荷兰排前三（2013 年数据），
相对口径上立陶宛、波兰、芬兰排前三。引用时必须写明用的是哪一个口径。
受益方：白俄罗斯（转口）、土耳其（蔬果替代）、俄国内农业（进口替代）。


备注：这张卡回答「关掉一个市场之后，伤害按什么分摊」，不回答「制裁与反制裁谁对」。

机制边界一：**总量能转移、特定品类不能**。欧盟农产品出口总量在禁令后仍增长 5.3%，
说明宏观上「找新市场」成功了；但立陶宛的乳制品、波兰的苹果、芬兰的黄油
在一年内找不到等价替代。模型按国家聚合，因此对「总量已转移」的国家给出**偏高的伤害**，
对品类集中的国家相对准确。这一条与史料并列时必须写明。

机制边界二：禁令有政治属性（反制制裁），模型只把它当作「市场准入被取消」，
不建模政治博弈与后续豁免谈判。若禁令被提前解除，本卡的伤害会被高估。

缓冲口径：``market_access`` 的公式是「(1 − 对冲击源出口占比) × (市场数 − 1) × 转移效率」，
转移效率取 0.12（与 2018 贸易战卡同一个常数）。它对「市场多、单市场占比低」的国家
给出厚缓冲——这正是德国、荷兰排在最后的原因，也是这个公式唯一想表达的东西。

**已知的系统性低估（2026-11-18 更正原因）**：准入型冲击在这套模型里是**概率事件**，
单步命中概率 ``impact = hit/(buffer+hit)``。本卡实测：hit≈0.04 年、buffer≈0.12 年
⇒ 单步 p≈0.25，六个步长里「一次都没被打到」的概率约 18%；30 个种子里
5 个给出「几乎没人受影响」，而史料里六国都实实在在丢了市场。

原因**不是缓冲太厚**（这里必须更正一处早先的误判）：0.12 的转移效率给出约
45 天缓冲，比史实的两年薄得多，把缓冲调厚只会更低估。
真正的瓶颈是**单步 hit 太小**——60 天步长 × 压力 0.45 × 深度 0.4 ≈ 0.04 年。
敏感性实测（`reports/parameters.md` §1.2，转移效率 0.03→0.36）：
overlap 1.00→0.44、平均受害者 4.9→1.7，方向与「缓冲越厚越轻」一致，
也就是说**这个常数承重，但往哪个方向调都不会让本卡变得更接近史实**。

**累计口径试过了，不采用**（2026-11-19，记录见
`reports/access-accumulation-eval.md`）：把「一次命中即离场」改成按窗口累计，
准入五案均值反而从 0.796 掉到 0.789（门槛 0.85），全库从 0.797 掉到 0.751，
并开始触顶。原因是累计会同时抬高厚缓冲国家，差值没有同步拉开，
反而一起顶到利润率下限。开关留在 `TransmissionModel.accumulate_hits`
（默认关闭），供日后重做「冲击量级」那一层时复测。


出处：2014-08-07 俄罗斯政府食品进口禁令（新华网 2014-08-13、中国经济网 2014-08-21 报道）： 对象为对俄实施制裁的国家，覆盖肉类、奶制品、鱼类、果蔬等，为期一年；Eastern Economy 引欧盟委员会贸易统计：欧盟对俄农产品与食品出口由 2013 年 116 亿欧元 降至 2015 年 53 亿欧元；波兰 12.5 亿→4.0 亿、立陶宛 13.7 亿→4.9 亿；新华网 2014-08-13（引欧盟统计局与 WTO 数据）：2013 年对俄食品出口德国 18.3 亿欧元、 波兰 15.5 亿、荷兰 14 亿；芬兰 41% 的黄油与 47% 的冻鱼销往俄罗斯； 拉脱维亚与立陶宛约 43% 的肉肠类产品销往俄罗斯；波兰一半以上苹果销往俄罗斯；中国经济网 2014-08-21：欧盟每年对俄农产品出口约 120 亿欧元，其中水果蔬菜约 20 亿； 欧盟对俄蔬果出口分别约占其相关出口总量的 20% 与 30%；若禁令长期化损失可达 160 亿欧元；Agence Europe 2015-08-31 引欧盟委员会数据：禁令后欧盟对俄农产品出口下降约 43%， 但同期欧盟农产品出口总量仍增长 5.3%（市场转移成功），伤害集中在特定国家与品类

### 2018—2019 中国对美出口报复（美国农场与出口商受害）（2018-07 — 2019-12）

- 震中：中国（报复加征方）
- 时间尺度：每步 90 天（4 步 ≈ 360 天）
- 情景：2018 年起中国对美国大豆、猪肉、农产品、汽车与部分工业品加征报复性关税，2018—2019
年多轮升级。美国大豆对华出口大幅下滑，农场收入与粮食出口商订单承压；巴西、阿根廷
等替代粮源对华销售上升。这张卡只记录“美国出口部门是报复受害方”，不把美国写成
被管制对象；美国在贸易战中的规则制定方角色由 `2018_trade_war` 另行记录。

- 史实受损排序：美国农场（大豆与农产品出口受害） > 美国其他出口商（汽车/工业品订单受害）
- 史实受益方：巴西（大豆替代供应）、阿根廷（大豆替代供应）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.00–1.00 | — | — | 美国其他出口商（汽车/工业品订单受害） > 美国农场（大豆与农产品出口受害） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.90 | 0.50–1.00 | — | — | 美国农场（大豆与农产品出口受害） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | — | — | 美国农场（大豆与农产品出口受害） > 美国其他出口商（汽车/工业品订单受害） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 美国其他出口商（汽车/工业品订单受害） > 美国农场（大豆与农产品出口受害） | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | — | — | 阿根廷（大豆替代供应） > 巴西（大豆替代供应） > 美国其他出口商（汽车/工业品订单受害） | 未命中 |

依据：中国 2018—2019 年对美报复关税直击大豆与农产品，美国农场与粮食出口商订单受损；大豆可替代性使巴西、阿根廷受益，美国其他出口商受汽车/工业品关税影响但弱于农场。

备注：2018—2019 中国对美出口报复：美国是报复受害方（USA_FARM / USA_EXPORT），
CHN 是报复加征方（epicenter）。与 `2018_trade_war`（USA 是规则制定方）分开，
避免单一 USA 节点把“美国打别人”和“美国挨打”混掉。


出处：中国商务部 2018 年对美加征关税公告（多轮清单）；USDA FAS：2018—2019 美国对华大豆/农产品出口；UNCTAD / PIIE：2018—2019 中美关税与贸易转移；中国海关总署：2018—2019 大豆进口来源

### 2018 GDPR 生效（同意与数据合规重塑在线广告）（2018-05-25 — 2019-05（GDPR 生效后 12 个月））

- 震中：欧盟委员会与 EDPB（GDPR 制定与执行方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2018-05-25《通用数据保护条例》（GDPR）生效：处理个人数据需要合法基础，
同意必须「具体、知情、自由给出」，罚款上限 2,000 万欧元或全球年营收的 4%。
它不禁止收集数据，而是**给「收集与使用」加了一道必须逐项履行的合规程序**：
同意管理、数据映射、合同条款、被遗忘权响应、数据处理记录。
成本形状与罚款相反：它是「按业务链条铺开」的固定投入，与营收规模不成比例——
合规预算对大公司是营收的千分之几，对中小企业是几个百分点。
可观测的结果很极端：一批美国新闻机构干脆对欧盟读者关站（据估计 1,000 家以上），
广告交易平台在生效后数日需求下降 25%–40%，部分品牌称 43% 的用户数据不可用。
获益方是两类：大型平台（第一方登录关系与法务资源使其相对占优）、
以及同意管理与合规服务商（订阅需求直接上升）。

- 史实受损排序：中小内容网站与地方媒体（含美国区域报业） > 广告技术平台与数据经纪 > 欧盟本地出版商与媒体集团 > 大型平台（Google / Meta 等）
- 史实受益方：同意管理与合规服务商（CMP / 隐私科技）、大型平台（Google / Meta 等）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.97 | 0.67–1.00 | 0.69 | — | 中小内容网站与地方媒体（含美国区域报业） > 欧盟本地出版商与媒体集团 > 广告技术平台与数据经纪 | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.94 | — | 中小内容网站与地方媒体（含美国区域报业） > 广告技术平台与数据经纪 > 欧盟本地出版商与媒体集团 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 中小内容网站与地方媒体（含美国区域报业） > 广告技术平台与数据经纪 > 欧盟本地出版商与媒体集团 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.80 | — | 中小内容网站与地方媒体（含美国区域报业） > 欧盟本地出版商与媒体集团 > 广告技术平台与数据经纪 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.80 | — | 中小内容网站与地方媒体（含美国区域报业） > 欧盟本地出版商与媒体集团 > 广告技术平台与数据经纪 | 方向命中 |

依据：排序依据是**可观测的退出与需求变化**，不是模型输出：
中小内容网站的选择最极端——直接对欧盟读者关站（1,000 家以上），
这是成本高于收益时的退出信号，伤害最强。
广告技术平台的可售库存随同意率下降而收缩（生效四天内交易需求 −25%～−40%，
部分品牌称 43% 数据不可用），伤害直接且可计量，排第二。
欧盟本地出版商依赖第三方广告收入，需重建同意与合同链，伤害第三。
大型平台合规成本占营收比最低、且第一方数据相对升值，排在最后（甚至净受益）。
必须说明：大平台「相对受益」是分析与监管机构的普遍判断，
没有单一指标可计量，因此本卡把它同时写进 ranked（末位）与 beneficiaries。


备注：这张卡回答「合规程序成本铺开之后，谁先退出、谁相对受益」，不回答「隐私保护的收益是否更大」。

通道局限：``regulatory_cost`` 表达「营收被扣走一块」，而 GDPR 的真实形状是
「一次性建设 + 经常性维护 + 广告库存价值下降」的混合体。
本卡把三者都折进 burden，因此**无法区分「花钱合规」与「少赚钱」**——
对广告技术平台而言，后者的比重更大。这一条与杜宾卡的口径边界同类：
模型只承接后果，不推演机制。

已知偏差一：退出机制缺失。1,000 家关站站点在模型里只能表现为「零损害」，
而现实中它们承受的是全部收入损失——所以对小网站是**系统性低估**。
已知偏差二：罚款未计入。窗口内几乎没有大额罚单落地，把它计进去会变成
「按执法强度定价」，那是另一个模型该做的事。
已知偏差三：消费者福利未建模。免费服务的对价从「数据」变成「同意弹窗」，
既不记在企业账上，也不记在消费者账上，属本卡的记账缺口。

**两条读表须知（本卡与另外三张 regulatory_cost 卡共通）**：
① `regulatory_burden` 的存储精度是 0.01，所以 0.4%（大型平台）会被记成 0，
   这对大平台是**低估**；对中小网站（2%）与广告技术（4%）才是量级正确的。
② 损害绝对值整体乘在 `severity_scale = 0.5` 上，与史料无锚点对账——
   正确读法是**相对次序**，不是绝对百分比。


出处：Regulation (EU) 2016/679（GDPR）2018-05-25 生效；罚款上限 2,000 万欧元或全球年营收 4%（取高者）； 合法基础、同意要件、数据主体权利与处理记录义务见第 6、7、15–20、30 条；纽约时报 2018-05-25 报道（经 WRAL TechWire、MediaPost 转述）：Chicago Tribune、Los Angeles Times、 Arizona Daily Star 等美国新闻机构在生效当日对欧盟读者关闭站点；Federalist Society 评论《The GDPR: What It Really Does》：GDPR 生效后超过 1,000 家新闻网站 对欧盟「关灯」（含 Tronc 旗下报纸）；Columbia Journalism Review 2018-05：生效四天内，新闻网站使用的广告交易平台需求下降 25%–40%；MediaPost 2018-05：部分品牌称 43% 的用户数据在 GDPR 后不可用；PwC 2018 调研：许多美国及其他跨国公司为 GDPR 合规支出 100 万美元以上； McDermott/Ponemon 调研：已准备合规的公司平均预算超过 1,300 万美元

### 2017—2018 乐视与金立资金链断裂波及手机供应链（2017年7月—2018年12月）

- 震中：乐视与金立终端资金链断裂源
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2017—2018 年乐视手机与金立相继爆发资金链危机与破产清算，拖欠上下游数百亿元货款。高度依赖单一二线品牌且应收账期长的酷派与中小结构件/模组厂大面积计提坏账乃至停产；客户多元且现金厚实的舜宇光学、京东方受影响有限；小米与 OV 迅速承接二线品牌出清留下的中低端手机份额。
- 史实受损排序：酷派集团 (股权深度绑定 · 巨亏停牌) > 中小电池与结构件供应商 (高应收坏账停产) > 二线手机屏幕模组厂 (大额坏账计提由盈转亏) > 舜宇光学 (头部客户多元 · 温和减值高增长)
- 史实受益方：OPPO / vivo (承接金立线下渠道份额)、小米集团 (承接二线出清份额逆势增长)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.79 | 0.00–1.00 | 0.73 | — | 酷派集团 (股权深度绑定 · 巨亏停牌) > 中小电池与结构件供应商 (高应收坏账停产) > 二线手机屏幕模组厂 (大额坏账计提由盈转亏) | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.97 | 0.67–1.00 | 0.96 | — | 酷派集团 (股权深度绑定 · 巨亏停牌) > 中小电池与结构件供应商 (高应收坏账停产) > 二线手机屏幕模组厂 (大额坏账计提由盈转亏) | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.80 | — | 酷派集团 (股权深度绑定 · 巨亏停牌) > 二线手机屏幕模组厂 (大额坏账计提由盈转亏) > 中小电池与结构件供应商 (高应收坏账停产) | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 酷派集团 (股权深度绑定 · 巨亏停牌) > 中小电池与结构件供应商 (高应收坏账停产) > 二线手机屏幕模组厂 (大额坏账计提由盈转亏) | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 1.00 | — | 酷派集团 (股权深度绑定 · 巨亏停牌) > 中小电池与结构件供应商 (高应收坏账停产) > 二线手机屏幕模组厂 (大额坏账计提由盈转亏) | 方向命中 |

依据：酷派 2017 年亏损逾 26 亿港元并长期停牌；中小配套厂（维科等）大额计提坏账乃至停产清盘；二线模组厂显著受损但得以存续；舜宇光学 2017—2018 年营收保持高双位数增长；OV 与小米接管线下与线上出清份额。

备注：消费电子终端品牌倒闭引发的“应收坏账 + 二跳供应链挤兑”经典史料卡。

出处：酷派集团 / 维科技术 / 欧菲光 / 舜宇光学 / 京东方 / 小米集团 2017—2018 年度报告；金立破产清算债权申报公开报道与 IDC 2018 中国智能手机市场份额报告

### 2018 美国退出伊核协议与原油二级制裁重启（2026 美伊解禁镜像史料）（2018年5月—2019年5月）

- 震中：美国（二级制裁重启方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2018 年 5 月美国宣布退出伊核协议（JCPOA）并于 11 月重启对伊原油出口二级制裁，2019 年 5 月终止对八个买方的全部豁免。伊朗原油出口从约 250 万桶/日断崖跌至不足 50 万桶/日，韩国凝析油与印度西岸炼厂被迫紧急清零切换，土耳其与日本承压；沙特阿拉伯与伊拉克作为同质中东重质含硫原油供应方迅速填补亚洲市场缺口受益。
- 史实受损排序：伊朗 > 韩国（凝析油最大受限买方） > 印度（豁免终止被迫停买） > 土耳其（邻国原油与贸易受损） > 日本（提前切换海湾替代油源）
- 排序口径：二级制裁下的原油出口萎缩与买方货源切换摩擦排序
- 史实受益方：沙特阿拉伯（主力含硫原油替代受益方）、伊拉克（重质含硫原油直接替代方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.81 | 0.67–1.00 | 0.88 | — | 伊朗 > 土耳其（邻国原油与贸易受损） > 印度（豁免终止被迫停买） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 1.00 | — | 伊朗 > 韩国（凝析油最大受限买方） > 印度（豁免终止被迫停买） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 伊朗 > 韩国（凝析油最大受限买方） > 印度（豁免终止被迫停买） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.90 | — | 伊朗 > 韩国（凝析油最大受限买方） > 土耳其（邻国原油与贸易受损） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.05 | — | 韩国（凝析油最大受限买方） > 印度（豁免终止被迫停买） > 日本（提前切换海湾替代油源） | 方向命中 |

依据：2018—2019 伊朗实际 GDP 连续萎缩（-6.8%）、原油出口跌逾八成；韩国（凝析油）与印度（廉价信贷原油）切换成本最高，土耳其受邻国贸易收缩波及，日本提前减持缓冲最厚；沙特与伊拉克显著扩大亚洲原油份额。

备注：2018 美退伊核协议二级制裁非星型多跳历史卡：含土/韩反向需求回流与沙特/伊拉克承接边。

出处：U.S. Presidential Memorandum on Ceasing U.S. Participation in the JCPOA (May 2018) & Waiver Termination (Apr 2019)；EIA / IEA Oil Market Report (2018—2019) — Iran Export Collapse & Saudi/Iraq Asian Market Gain；{'IMF Regional Economic Outlook': 'Middle East and Central Asia (Oct 2019)'}

### 2018 MiFID II（欧盟金融工具市场指令二）（2018年1月—2020年）

- 震中：欧洲证券与市场管理局（含各国监管）
- 时间尺度：每步 180 天（6 步 ≈ 1080 天）
- 情景：MiFID II 要求交易前透明、最佳执行报告、研究费用分离与交易报告库报送，研究费用「去捆绑」使卖方研究供给收缩，中小券商与独立研究机构受冲击最大。
- 史实受损排序：独立研究机构（聚合） > 中小券商（聚合）
- 史实受益方：大型投行（聚合）、交易报告与数据供应商（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.92 | 0.50–1.00 | — | — | 中小券商（聚合） > 独立研究机构（聚合） > 大型投行（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.98 | 0.50–1.00 | — | — | 独立研究机构（聚合） > 中小券商（聚合） > 大型投行（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | — | — | 独立研究机构（聚合） > 中小券商（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 中小券商（聚合） > 独立研究机构（聚合） > 大型投行（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | — | — | 中小券商（聚合） > 独立研究机构（聚合） > 大型投行（聚合） | 方向命中 |

依据：独立研究机构失去捆绑付费这一主要收入来源，受损最重；中小券商合规与报送成本无法摊薄；大型投行以规模优势吸收成本；数据供应商获新增需求。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

这张卡的受损方里有一个**非金融机构**（独立研究机构），用来测模型能否表达「同一监管对不同业态的非对称影响」。

出处：EU：Directive 2014/65/EU (MiFID II) 与 Regulation 600/2014 (MiFIR)；ESMA：MiFID II 实施与成本评估报告；行业研究：research unbundling 对卖方研究供给的影响

### 2018 中美贸易战（2018年3月—2019年12月）

- 震中：美国
- 时间尺度：每步 90 天（7 步 ≈ 630 天）
- 情景：美国依据 301 条款对约 3600 亿美元中国商品加征关税，中国对等反制；全球中间品贸易与投资信心受挫，供应链开始向越南、墨西哥转移。
- 史实受损排序：中国 > 韩国 > 德国 > 日本 > 中国台湾
- ⚠ 其中 **韩国、德国、日本、中国台湾** 的名次属**推断**（供应链连带／凑足受害方），史料未直接给出，引用时只宜作参考
- 史实受益方：越南、墨西哥

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.67 | 0.67–0.67 | 0.71 | — | 中国 > 德国 > 日本 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.83 | 0.67–1.00 | 0.69 | — | 中国 > 德国 > 韩国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.90 | — | 中国 > 德国 > 韩国 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | — | — | 中国 > 德国 > 日本 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | — | — | 中国 > 德国 > 日本 | 方向命中 |

依据：2019 年中国对美出口同比下滑约 -12%，韩国对华中间品出口下滑、半导体库存高企，德国汽车与机械对华销售受挫；日本因对华设备出口下滑但分散度高，台湾地区受转单支撑。

备注：本卡用于暴露口径缺陷：关税打击的是市场准入与订单，不消耗库存，因此用「库存/外储」做缓冲会低估受损，预期方向分偏低属于已知问题而非 bug。 名次可信度：中国（对美出口依赖）为史料直陈；韩国、德国、日本、中国台湾属**供应链连带推断**，史料并未直接给出它们的受损名次，其顺序只宜作参考。

出处：USITC 与 USTR 301 关税清单 2018—2019；中国海关总署 2019 年进出口统计；UNCTAD Trade and Development Report 2019

### 2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配）（2018年5月—2019年4月）

- 震中：美国（美元紧缩与制裁施压方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2018 年美联储持续加息缩表叠加上半年美土外交摩擦与 8 月美国对土钢铝关税翻倍及金融制裁警告，引爆土耳其私营部门高外币债错配危机，里拉年内贬值逾三成。危机同步共振波及薄外储高外币债的阿根廷与经常账户脆弱的南非；西班牙银行体系与德国机械出口承受对土需求回流外溢，而瑞士法郎资产录得避险资金流入。
- 史实受损排序：土耳其 > 阿根廷 > 南非 > 西班牙（对土/阿银行敞口国） > 德国（对土工业出口国）
- 排序口径：汇率贬值、主权利差跳升与跨境敞口收缩综合排序
- 史实受益方：瑞士（避险资金流入方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.91 | 0.67–1.00 | 0.72 | — | 阿根廷 > 土耳其 > 德国（对土工业出口国） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.94 | 0.67–1.00 | 0.95 | — | 土耳其 > 阿根廷 > 南非 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.97 | — | 土耳其 > 阿根廷 > 南非 | 方向命中 |
| SIR 仓室传播 | 0.98 | 0.67–1.00 | 0.91 | — | 土耳其 > 阿根廷 > 南非 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.67 | — | 阿根廷 > 南非 > 土耳其 | 方向命中 |

依据：2018 下半年土耳其陷入衰退且里拉贬值逾 30%，阿根廷同期 GDP 萎缩 -2.6% 并求助 IMF 570 亿美元，南非陷入技术性衰退；欧元区西班牙（银行敞口）与德国（出口回流）受外溢但免疫本币危机，瑞士吸收避险资金。

备注：2018 土耳其里拉危机非星型多跳历史卡：含金融/汇率通道与德/西双向需求回流边。

出处：IMF World Economic Outlook (Oct 2018 / Apr 2019) — Turkey & Argentina Currency Crisis；BIS Quarterly Review (Sep 2018) — European Bank Exposures to Turkey (Spain BBVA / France / Italy)；U.S. Treasury OFAC & Presidential Proclamation on Turkey Steel/Aluminum (Aug 2018)

### 2018—2019 美国 301 关税下的消费电子与制造企业出海迁移（2018年7月—2019年12月）

- 震中：美国 301 关税清单 (25% 关税发起源)
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2018 年起美国贸易代表办公室（USTR）分批对华 2500 亿美元商品加征 10%—25% 301 关税，覆盖消费电子组件、网络设备、家具与家电。缺乏海外基地且对美占比高的纯内陆中小出口 OEM 毛利穿仓；大型代工龙头（歌尔、富士康）短期承压并大举外迁越南/印度；具备强议价与豁免权的苹果受扰温和；越南电子园区与墨西哥北美装配厂迅速承接转单成为最大受益方。
- 史实受损排序：纯国内产能腰部对美出口 OEM (无海外备选 · 丢单亏损) > 歌尔股份 (2018 声学/整机高对美占比 · 加速迁越) > 美国中小品牌进口商 (关税转嫁受限毛利压缩) > 鸿海 / 工业富联 (多地产能调度缓冲较厚) > 苹果 (强议价 + 争取豁免 · 温和受扰)
- 史实受益方：越南电子与轻工组装园区 (承接外迁转单暴增)、墨西哥近岸装配厂群 (北美免税承接转单)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.76 | 0.33–1.00 | 0.56 | — | 歌尔股份 (2018 声学/整机高对美占比 · 加速迁越) > 纯国内产能腰部对美出口 OEM (无海外备选 · 丢单亏损) > 鸿海 / 工业富联 (多地产能调度缓冲较厚) | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.67 | 0.67–0.67 | 0.87 | — | 纯国内产能腰部对美出口 OEM (无海外备选 · 丢单亏损) > 歌尔股份 (2018 声学/整机高对美占比 · 加速迁越) > 鸿海 / 工业富联 (多地产能调度缓冲较厚) | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.90 | — | 纯国内产能腰部对美出口 OEM (无海外备选 · 丢单亏损) > 歌尔股份 (2018 声学/整机高对美占比 · 加速迁越) > 鸿海 / 工业富联 (多地产能调度缓冲较厚) | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.70 | — | 歌尔股份 (2018 声学/整机高对美占比 · 加速迁越) > 美国中小品牌进口商 (关税转嫁受限毛利压缩) > 纯国内产能腰部对美出口 OEM (无海外备选 · 丢单亏损) | 方向命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | -0.21 | — | 歌尔股份 (2018 声学/整机高对美占比 · 加速迁越) > 鸿海 / 工业富联 (多地产能调度缓冲较厚) > 苹果 (强议价 + 争取豁免 · 温和受扰) | 部分命中 |

依据：纯国内无海外基地的对美 OEM 丢单与利润萎缩最剧烈；歌尔 2018 年净利大降 59% 并紧急扩建越南产线；美国中小进口商承担了约 60–80% 的关税传导成本；工业富联/鸿海靠全球产能缓冲小幅承压；苹果获豁免保持高毛利；越南对美出口 2019 年暴增 35.6%，墨西哥近岸装配跃升最大受益者。

备注：企业级关税与出海选址迁移的经典历史锚点，直接对照 2026 出海墨西哥/越南原产地穿透咨询赛道。

出处：USTR Section 301 Lists 1–4A Tariff Notices (2018—2019)；歌尔股份 / 工业富联 / Apple / 美国零售进口商 FY2018—FY2019 公开年报与产能迁移公告；Kearney Reshoring Index & 越南统计总局（GSO）2019 电子出口增长统计

### 2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单）（2018年3月—2019年3月）

- 震中：美国（232 钢铝关税发起方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2018 年 3—6 月美国以国家安全（232 条款）为由对全球进口钢铁加征 25%、铝加征 10% 关税，并于 6 月取消对加拿大、墨西哥与欧盟的临时豁免，8 月将土耳其钢铝关税翻倍。作为美最大钢铝供应方的加拿大、墨西哥与土耳其受损最重，德日同步承压并触发加墨欧对等报复清单反噬美农产品与工业品；韩国以配额换豁免缓冲受损，澳大利亚获永久豁免相对受益。
- 史实受损排序：加拿大（美最大钢铝来源） > 墨西哥 > 土耳其（关税翻倍至 50%） > 德国（欧盟制造与报复方） > 日本（未获豁免）
- 排序口径：232 钢铝关税覆盖率、对美集中度与出口降幅综合排序
- 史实受益方：澳大利亚（获永久豁免）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.67–1.00 | 0.83 | — | 加拿大（美最大钢铝来源） > 土耳其（关税翻倍至 50%） > 墨西哥 | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 1.00 | — | 加拿大（美最大钢铝来源） > 墨西哥 > 土耳其（关税翻倍至 50%） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 加拿大（美最大钢铝来源） > 墨西哥 > 土耳其（关税翻倍至 50%） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.90 | — | 加拿大（美最大钢铝来源） > 土耳其（关税翻倍至 50%） > 墨西哥 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.90 | — | 加拿大（美最大钢铝来源） > 土耳其（关税翻倍至 50%） > 墨西哥 | 方向命中 |

依据：CRS 与 USITC 评估显示，对美出口占比超七成的加拿大与墨西哥以及被翻倍征税的土耳其钢铝出口降幅最重，欧盟（德国）与日本次之；获配额豁免的韩国受控，获永久豁免的澳大利亚相对受益。

备注：2018 美国 232 钢铝关税非星型多跳历史卡：含加/墨/德三条报复性需求回流边。

出处：U.S. Commerce Department Section 232 Steel & Aluminum Proclamations (Mar—Aug 2018)；Congressional Research Service (R45249, 2019) — Section 232 Tariffs & Retaliatory Lists；USITC Economic Impact of Section 232 and 301 Tariffs on U.S. Industries (2023)

### 2018 美国洗衣机保障措施（配额 + 累进关税）（2018-02 — 2019-01（保障措施生效首年））

- 震中：美国贸易代表办公室（保障措施裁定方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2018-01-22 美国总统批准贸易代表办公室（USTR）的建议，对进口大型家用洗衣机征收
保障措施关税：**首年 120 万台以内的部分 20%，超出部分 50%**，此后逐年下调
（18%/45%、16%/40%），为期三年。申诉方是惠而浦（Whirlpool），
被直接打击的是三星与 LG 的韩国整机出口。
这不是罚款、也不是禁运，而是**给一个市场的进入权定价**：
货仍然可以卖，只是超过配额的部分要多付一半的关税。
可观测的结果：韩国对美洗衣机出口 2018 年 1.87 亿美元、同比 −44.2%；
LG 在关税生效两天后通知零售商上调大部分机型价格；
美国洗衣机价格中位数上涨约 86 美元（+12%），连带未被征税的烘干机也涨了约 92 美元。
两家韩企的应对是**把产能搬进美国**（三星南卡州、LG 田纳西州工厂），
于是伤害从「出口损失」转成「资本开支」——这一条本模型表达不了，写在 notes 里。

- 史实受损排序：三星家电（美国洗衣机业务） > LG 家电（美国洗衣机业务） > 美国洗衣机消费者（聚合）
- 排序口径：真值按「相对损失」排（出口降幅、价格相对涨幅），模型算的是实力折损百分比。
绝对美元口径下消费者第一（15 亿美元/年），相对口径下三星/LG 第一（出口 −44%）。
两种口径给出不同榜首，本卡选后者并与模型对齐；引用时必须写明是哪一个口径。

- ⚠ **稳定性 50%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：LG 家电（美国洗衣机业务）(100%)、三星家电（美国洗衣机业务）(100%)、美国洗衣机消费者（聚合）(100%)
- 史实受益方：惠而浦（美国本土洗衣机制造商，申诉方）、美国洗衣机零部件供应商

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.89 | 0.67–1.00 | -0.74 | — | 美国洗衣机消费者（聚合） > LG 家电（美国洗衣机业务） > 三星家电（美国洗衣机业务） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.72 | 0.33–1.00 | -0.07 | — | 三星家电（美国洗衣机业务） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.50 | — | LG 家电（美国洗衣机业务） > 三星家电（美国洗衣机业务） > 美国洗衣机消费者（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | -0.87 | — | 美国洗衣机消费者（聚合） > LG 家电（美国洗衣机业务） > 三星家电（美国洗衣机业务） | 方向命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | -0.87 | — | 美国洗衣机消费者（聚合） | 部分命中 |

依据：排序按**相对损失**（占自身规模的比例），不按绝对美元，这是本模型的口径：
三星与 LG 的对美洗衣机出口在一年内掉了 44.2%，且配额直接卡在它们的主力机型上，
相对伤害最大（LG 的应对是立刻提价，说明它选择缩量而不是让价）。
美国消费者按绝对额最大（每年多支出逾 15 亿美元），但相对其消费规模可以忽略，
排在第三——**这个次序与「谁更痛」的直觉相反，是口径决定的，必须一起读**。
零售商排在消费者之后：进货成本上升但可以部分转嫁，且家电不是其唯一品类。
受益方是惠而浦（唯一申诉方，配额与关税同时抬高其相对价格优势）与本土零部件供应商。


备注：这张卡回答「给一个市场的进入权定价之后，伤害落在谁身上」，不回答「关税该不该加」。

机制边界一：**搬产能这条通道模型表达不了**。三星南卡州、LG 田纳西州的工厂
是「用资本开支换市场准入」，模型只能记成一次性的份额转移收益给本土供应商，
无法记两家韩企的资本开支与后续折旧——所以它们的中长期伤害被**高估**。

机制边界二：烘干机未被征税却同步涨价 12%，说明定价是按产品组做的，
而不是按税目做的。模型按节点而非按产品组传导，这一条只能在指标里体现
（烘干机 +92 美元），进不了排序。

上游口径：本卡把「三星家电 / LG 家电」当作业务单元而不是集团（集团营收会被
消费电子与半导体稀释，导致美国占比低到 2% 以下，等于把这张卡变成 flat）。
业务单元的营收规模是估值，已在 calibration 里标为判断值。


出处：USTR 事实清单《Section 201 Cases: Imported Large Residential Washing Machines and Imported Solar Cells and Modules》（2018-01-22）：总统批准保障措施，对进口洗衣机与光伏电池组件征收保障措施关税；美国国会研究服务处（CRS）IN10856《Section 201 Safeguards on Solar Products and Washing Machines》： 两项保障措施的法律依据、税率结构与生效时间；Flaaen, Hortaçsu, Tintelnot（美联储/芝加哥大学）研究，经 The Hill 与 21 世纪经济报道转述： 2018 年关税使美国洗衣机价格中位数上涨约 86 美元、烘干机约 92 美元（涨幅约 12%）， 消费者每年多支出逾 15 亿美元；创造约 1,800 个岗位，每个岗位成本约 81.5 万美元； 关税收入约 8,200 万美元/年；韩联社（Yonhap）2019-01-22 引韩国国际贸易协会（KITA）数据：2018 年韩国对美洗衣机出口 1.87 亿美元，同比 −44.2%，但仍维持美国市场份额第一；路透社 2018-01-24（经参考消息/新浪转载）：关税生效两天后，LG 致信零售商上调大部分 前揭式与顶揭式洗衣机价格，未披露幅度；环球网 2018：ITC 建议对超过 120 万台配额的进口洗衣机征 50% 累进关税、三年内降至 40%； 三星与 LG 均公开表示反对，并提到在美建厂计划

### 2019—2020 波音 737 MAX 全球停飞与航空供应链停产（2019年3月—2020年11月）

- 震中：波音公司 (Boeing · 737 MAX 停飞停产源)
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2019 年 3 月波音 737 MAX 遭全球停飞并于年底全面停产，沿单一机型供应链瞬间传导至机身主供应商势必锐（Spirit AeroSystems，约 79% 营收绑定波音）与二级英国航空结构件商 Senior plc，引发大裁员与巨亏；发动机合资方 GE/Safran 凭后市场维修收入形成较厚缓冲；全波音机队的西南航空运力受损；欧洲空客（Airbus）A320neo 积压订单暴增成为最大受益方。
- 史实受损排序：势必锐航空 (Spirit Aero · 79% 营收绑死波音) > Senior plc (二级航发/结构件供应商 · 二跳重创) > 西南航空 (全波音 737 机队 · 运力受损) > GE / Safran 航发合资 (LEAP 延期但维修后市场缓冲)
- 史实受益方：空中客车 (Airbus · A320neo 全面吸纳窄体机份额)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.72 | 0.33–1.00 | 0.46 | — | 西南航空 (全波音 737 机队 · 运力受损) > GE / Safran 航发合资 (LEAP 延期但维修后市场缓冲) | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.79 | 0.33–1.00 | 0.73 | — | 势必锐航空 (Spirit Aero · 79% 营收绑死波音) > Senior plc (二级航发/结构件供应商 · 二跳重创) > 西南航空 (全波音 737 机队 · 运力受损) | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.80 | — | 势必锐航空 (Spirit Aero · 79% 营收绑死波音) > 西南航空 (全波音 737 机队 · 运力受损) > Senior plc (二级航发/结构件供应商 · 二跳重创) | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 势必锐航空 (Spirit Aero · 79% 营收绑死波音) > Senior plc (二级航发/结构件供应商 · 二跳重创) > 西南航空 (全波音 737 机队 · 运力受损) | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 1.00 | — | 势必锐航空 (Spirit Aero · 79% 营收绑死波音) > Senior plc (二级航发/结构件供应商 · 二跳重创) > 西南航空 (全波音 737 机队 · 运力受损) | 方向命中 |

依据：势必锐 2020 年营收腰斩（-57%）巨亏 8.7 亿美元；Senior plc 航空部门营收骤降 41% 陷入亏损；西南航空 2019 年因 MAX 停飞营业利润受损 8.28 亿美元；GE 航空靠空客 LEAP-1A 与维修后市场维持正现金流；空客 2019 年重登全球最大飞机制造商宝座。

备注：单一核心平台/主机厂停产冲击重资产航空供应链的经典历史锚点。

出处：Boeing / Spirit AeroSystems / Senior plc / GE / Southwest Airlines / Airbus FY2019—FY2020 Form 10-K 与年报；FAA 737 MAX Grounding & Return to Service Timeline (2019—2020)

### 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排）（2019-03 — 2021-03（4+7 试点执行至扩围落地后一年））

- 震中：国家医保局 / 联采办（集采规则制定与执行）
- 时间尺度：每步 90 天（8 步 ≈ 720 天）
- 情景：2018-12-06 国家医保局主导的「4+7」城市药品集中采购开标（北京、上海、天津、重庆 + 7 个计划
单列市），31 个通用名品种有 25 个拟中选，与试点城市 2017 年最低采购价相比**平均降幅 52%、
最高 96%**。规则是**最低价独家中标**，并且约定采购量——也就是「中标 = 拿到这块市场，
丢标 = 这块市场基本没了」。

所以这是一次**准入重定价**：不是所有企业同比例受损，而是市场被重新分配。
2019-09 扩围到全国时又重排了一次：信立泰在 4+7 已中标氯吡格雷（降 58%），扩围却丢标，
由此前市占很低的石药首标接走约 39% 的承诺采购量。
恩替卡韦降幅 96%（正大天晴 0.62 元/片），阿托伐他汀降幅逾 90%（嘉林），
氨氯地平被京新杀到 0.15 元/片。

结果分化极大：以单一品种为主、又丢了标的企业利润腰斩；中标多、有新品接力的企业当年反而增长。
但**中标也不等于好过**——以量换价的本质是把单价砍掉、把量锁住，份额是转移来了，利润率没回来。

- 史实受损排序：德展健康（嘉林药业，阿托伐他汀） > 信立泰（氯吡格雷「泰嘉」） > 中国生物制药（正大天晴，恩替卡韦） > 石药集团（氯吡格雷扩围首标 / 三品种流标） > 京新药业（氨氯地平 / 瑞舒伐他汀流标） > 乐普医疗（阿托伐他汀 + 器械） > 华海药业（中标 6–7 个品种）
- 排序口径：2019 年归母净利润同比（剔除一次性损益后）。与模型输出的「分配层实力折损」方向一致，
但混入了非集采业务，所以只比次序、不比幅度。

- ⚠ 其中 **石药集团（氯吡格雷扩围首标 / 三品种流标）** 的名次属**推断**（供应链连带／凑足受害方），史料未直接给出，引用时只宜作参考
- 史实受益方：华海药业（中标 6–7 个品种）、乐普医疗（阿托伐他汀 + 器械）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.34 | 0.33–0.67 | -0.32 | — | 信立泰（氯吡格雷「泰嘉」） > 华海药业（中标 6–7 个品种） > 乐普医疗（阿托伐他汀 + 器械） | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.67 | 0.67–0.67 | 0.48 | — | 德展健康（嘉林药业，阿托伐他汀） > 信立泰（氯吡格雷「泰嘉」） > 华海药业（中标 6–7 个品种） | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.46 | — | 德展健康（嘉林药业，阿托伐他汀） > 信立泰（氯吡格雷「泰嘉」） > 华海药业（中标 6–7 个品种） | 方向命中 |
| SIR 仓室传播 | 0.33 | 0.33–0.33 | -0.33 | — | 信立泰（氯吡格雷「泰嘉」） > 华海药业（中标 6–7 个品种） > 乐普医疗（阿托伐他汀 + 器械） | 部分命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | -0.37 | — | 信立泰（氯吡格雷「泰嘉」） > 华海药业（中标 6–7 个品种） > 乐普医疗（阿托伐他汀 + 器械） | 部分命中 |

依据：排序按**剔除一次性损益后的 2019 年归母净利润同比**，从最重到最轻：

德展健康（嘉林）−56.5% 至 −71%（预告区间，中值 −64%）——阿托伐他汀降幅逾 90%，
而该品种几乎是其全部营收；
信立泰 −50.95%——氯吡格雷占营收约七成，4+7 降 58% 中标、2019-09 扩围又丢标，
公司自述「市场占有率有所增长，但营业收入下降」，2019 年销售人员减少 442 人；
中国生物制药 +10.2%——**表观 −70.1% 是 2018 年收购北京泰德的一次性收益造成的基数效应**，
剔除后仍为正增长，但肝病板块 2019Q4 单季下滑约 45%；
石药集团 +20.6%——三个低价品种全部流标，集采品种占营收比重最小；
京新药业 +40.92%；乐普医疗 +41.57%；华海药业 +429.78%（2018 年缬沙坦杂质事件计提，
低基数，不能当作「集采让它变好」）。

**口径要说清**：这张卡排的是「集采冲击下的相对轻重」，而净利同比混入了创新药放量
（中生肿瘤线 +70%、石药恩必普 +35.8%）与器械增长（乐普），所以
**不能与模型的分配层折损逐点对账，只能比次序**。另有两处判断成分：
德展取的是业绩预告区间中值（年报口径未取到），石药的名次属推断
（其增长主要来自非集采品种，集采相关部分的轻重无法单独拆出）。


备注：这张卡要检验的机制是：**中标权就是准入，丢标等于失去一块市场，而中标不等于好过**。

为什么符合 §30.3 的选例标准：
1. 集采是**最低价独家中标 + 约定采购量**，市场是被整体分配的，不是所有人同比例缩水——
   这给了替代边一个真实落点；
2. 替代边的承接方（德展、石药、中生）**都在真值受害者集合内**，只是位置不同：
   德展拿了份额仍是第 1 名（单价砍到一成，量补不回来），石药拿了份额且几乎未受损；
3. 承接方名次分散（第 1、3、4 名），不像多数旧卡那样全落在真值之外。

三个必须写进解读的不对称：
· 模型里替代边只给承接方发收益、不减免受害方损害。「丢标方更轻」这条在模型里不存在；
  本卡能检验「承接方会不会被往前推」，不能检验「让出方因此更轻」。
· **缓冲字段的语义被复用了**：`export_markets` 在本卡表示「可转移的省级市场数」，
  `export_to_shock_share` 表示「集采品种占营收比例」，不是出口市场与出口占比。
  这是不得已的借用——`market_access` 口径只认这两个字段名。若日后要表达纯内需市场，
  应给该口径加一对更中性的字段名，而不是继续借用出口语义。
· 全行业降价是背景噪声：31 个品种平均降 52%，所有企业都承受价格下移，
  所以「谁受损更重」更多由**单品种依赖度**决定，而不是由拓扑决定。
  这是本卡最可能的失效点——若判读为「无区分」，原因应记在这里。

没有 magnitude：准入型案例只判方向。各节点 regulatory_burden 一律写 0.0，
因为本卡不含卡片级强制成本，不显式写 0 会被 `compile_graph` 的兜底口径误计费。


出处：2018-12-07 上海阳光招标采购网公示 4+7 城市药品集中采购拟中选结果：31 个试点通用名品种中 25 个拟中选（成功率 81%），与试点城市 2017 年同种药品最低采购价相比，拟中选价平均降幅 52%、 最高 96%；6 个品种流标（京新瑞舒伐他汀钙、石药欧意阿奇霉素与盐酸曲马多、重庆药友阿法骨化醇、 常州制药卡托普利、海南普利注射用阿奇霉素）。规则为最低价中标、独家中标、约定采购量；降幅与中标结构：正大天晴恩替卡韦分散片 0.62 元/片（降幅 90%–96%，各口径不一）；此前最低中标价 6.72 元/片；信立泰氯吡格雷（泰嘉）降幅 58%；嘉林药业阿托伐他汀降幅逾 90%；京新氨氯地平 0.15 元/片、厄贝沙坦被华海杀到 0.20 元/片；31 个品种中仅 2 个外资原研中标（BMS 福辛普利、 阿斯利康吉非替尼）；华海中标 6–7 个品种为并列最多；2019 年报（A 股，归母净利润同比）：信立泰 7.15 亿元、−50.95%（营收 44.70 亿元、−3.9%）； 德展健康（嘉林药业母公司）业绩预告 2.7–4.05 亿元、同比 −56.5% 至 −71%；华海药业 5.70 亿元、 +429.78%（2018 年受缬沙坦杂质事件计提，低基数）；京新药业 5.20 亿元、+40.92%； 乐普医疗 17.25 亿元、+41.57%；港股 2019 年报：石药集团归母净利 37.14 亿元、+20.6%（三个品种流标，但集采品种占其营收比重小， 增长主要来自创新药恩必普及抗肿瘤线）；中国生物制药归母净利 27.07 亿元、表观 −70.1%， 剔除 2018 年收购北京泰德的一次性分阶段收购收益后为 31.32 亿元、**+10.2%**； 肝病板块（恩替卡韦为主）2019Q4 单季下滑约 45%；信立泰 2019 年报自述：主打产品泰嘉在 4+7 以「以量换价」方式加速进口替代、市场占有率有所增长， 但营业收入下降；2020Q1 净利同比 −53.33%、营收 −27.13%；2019 年销售人员由 2108 人减至 1666 人；扩围：2019-09-24 联盟地区带量采购，77 家企业参与、45 家中标；信立泰氯吡格雷未中标， 石药集团氯吡格雷以首位中标、取得约 39% 的承诺采购量（此前其市占率不高）

### 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流）（2019年5月—2020年9月）

- 震中：美国（BIS 实体清单与 FDPR 发起方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2019 年 5 月美国将华为列入 BIS 实体清单，并于 2020 年 5 月升级外国直接产品规则（FDPR），切断含美系技术的海外晶圆代工与高端存储对华为供货。中国华为手机与先进 SoC 业务遭遇断崖冲击，中国台湾（台积电约 14% 营收敞口）、韩国（存储大客户）与日本（索尼图像传感器等）同步承受大额需求回流与合规切换；越南与印度在海外中低端智能机整机组装与市场份额中相对受益。
- 史实受损排序：中国（华为及受限终端体系） > 中国台湾（晶圆代工核心敞口） > 韩国（存储大客户流失） > 日本（图像传感器与精密元件） > 荷兰（先进光刻设备合规受限）
- 排序口径：实体清单与 FDPR 切断核心芯片供给及上游客户流失深度排序
- 史实受益方：越南（三星及非华手机组装承接方）、印度（海外中低端手机份额与制造承接方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.67–1.00 | 0.90 | — | 中国（华为及受限终端体系） > 韩国（存储大客户流失） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.99 | — | 中国（华为及受限终端体系） > 中国台湾（晶圆代工核心敞口） > 韩国（存储大客户流失） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 中国（华为及受限终端体系） > 中国台湾（晶圆代工核心敞口） > 韩国（存储大客户流失） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 中国（华为及受限终端体系） > 中国台湾（晶圆代工核心敞口） > 韩国（存储大客户流失） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.00 | — | 中国台湾（晶圆代工核心敞口） > 韩国（存储大客户流失） > 日本（图像传感器与精密元件） | 方向命中 |

依据：2020—2021 年华为全球智能手机出货暴跌逾七成，中国台湾晶圆代工与韩国存储承受最直接的大客户营收剥离（分别达 14% 与约 10% 级敞口），日本传感器与荷兰光刻次之；越南与印度在整机组装与海外份额转移中相对受益。

备注：2019—2020 华为实体清单非星型多跳历史卡：直接验证上游设备/代工/存储的双向需求回流反噬。

出处：U.S. BIS Entity List Additions (May 2019) & Foreign-Produced Direct Product Rule Expansion (May/Aug 2020)；TSMC / Samsung / Sony FY2020 Annual Reports — Major Customer Concentration & Revenue Reallocation；IDC Worldwide Quarterly Mobile Phone Tracker (2020—2021) — Smartphone Supply & Market Share Shifts

### 2019 日韩半导体材料管制（2019年7月—2020年6月）

- 震中：日本
- 时间尺度：每步 55 天（6 步 ≈ 330 天）
- 情景：日本对韩限制出口三种半导体材料（氟化氢、光刻胶、聚酰亚胺），韩国存储厂原料库存一度不足两个月，被迫寻求替代与自产。
- 史实受损排序：韩国 > 日本
- ⚠ 其中 **日本** 的名次属**推断**（供应链连带／凑足受害方），史料未直接给出，引用时只宜作参考
- 史实受益方：中国台湾、中国

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.47 | 0.00–0.50 | — | — | 韩国 > 中国台湾 | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.50 | 0.50–0.50 | — | — | 韩国 > 中国台湾 > 中国 | 部分命中 |
| 期望值传导（去随机） | 0.50 | 0.50–0.50 | — | — | 韩国 > 中国台湾 > 中国 | 部分命中 |
| SIR 仓室传播 | 0.50 | 0.50–0.50 | — | — | 中国 > 韩国 > 中国台湾 | 部分命中 |
| 阈值级联（Watts） | 0.50 | 0.50–0.50 | — | — | 中国 > 韩国 > 中国台湾 | 部分命中 |

依据：韩国受损最重：三种材料库存约 1—2 个月，存储厂在 2019Q3—2020Q1 承压，随后靠国产化与第三国采购缓解；日本本国因出口占比小，损失有限（对韩出口仅占其总出口约 1%），但因管制引发的行政成本与信誉损失被计入次要受害。台湾地区与中国大陆的材料与代工厂承接部分转单。

备注：这是「小体量、高控制力」的极端案例：日本 GDP 远大于韩国，但真正起作用的是三种材料的全球份额（光刻胶约 90%、氟化氢约 44%、聚酰亚胺约 90%）。韩国受损集中在材料库存耗尽之后的 2—3 个季度，之后国产替代部分补上。 注：本案例只有韩国一个明确受害方（日本为震中不计入），因此 overlap@3 的上限是 0.5。 名次可信度：韩国（材料库存 1—3 个月）为史料直陈；日本排第二是为了凑够两个受害方——史料明确写「对韩出口占其总出口比重很低、宏观影响可忽略」，该名次属推断，不宜引用。

出处：日本经济产业省 2019 年 7 月出口管制公告；韩国产业通商资源部 2019—2020 年材料国产化进展；IHS Markit 2019 半导体材料市场报告

### 2020—2021 汽车芯片断供（2020年12月—2022年）

- 震中：晶圆代工产能（聚合）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：疫情初期车厂砍单、消费电子抢占晶圆产能，随后汽车需求反弹，车规级 MCU 交期由 12 周拉长到 50 周以上，多家整车厂停产减配。
- 史实受损排序：整车厂（聚合） > 一级零部件供应商（聚合） > 经销商（聚合）
- 史实受益方：消费电子厂商（聚合）、其它车规 IDM（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.89 | 0.67–1.00 | 0.70 | — | 整车厂（聚合） > 一级零部件供应商（聚合） > 经销商（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.74 | 0.33–1.00 | 0.71 | — | 整车厂（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 整车厂（聚合） > 一级零部件供应商（聚合） > 经销商（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 整车厂（聚合） > 一级零部件供应商（聚合） > 经销商（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 1.00 | — | 整车厂（聚合） > 一级零部件供应商（聚合） > 经销商（聚合） | 方向命中 |

依据：整车厂直接停线与减配，受损最重；一级供应商随主机厂排产波动；经销商受损体现在库存与加价。消费电子与其它 IDM 因产能议价力上升而相对受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与 2021 芯片荒卡的区别：那张是**全品类**短缺（含消费电子），本卡是**车规专用**的结构性错配。

出处：IHS Markit / S&P Global：2021 年汽车减产统计；AlixPartners：2021 半导体短缺对汽车业影响估算；主要车厂 2021 年财报披露

### 2020 中澳大麦、煤炭与葡萄酒贸易限制（市场多元化与全球货流再平衡）（2020年5月—2021年5月）

- 震中：中国（进口限制发起方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2020 年 5 月起中国陆续对澳大利亚大麦加征反倾销关税、对葡萄酒征收高额关税并收紧澳煤与龙虾通关。澳大利亚相关出口行业因对华高度集中短期承压，但凭借煤炭与大麦的全球大宗可替代买方池，12—18 个月内逐步向印度、中东与东南亚再平衡；印尼迅速填补中国动力煤缺口，法国承接中国高端进口葡萄酒份额，印度低价承接转向澳煤成为结构受益方。
- 史实受损排序：澳大利亚 > 日本（亚太煤炭与农产品货流重排方） > 韩国（焦煤采购再平衡方）
- 排序口径：受限商品对华出口萎缩与亚太煤价重排综合排序
- 史实受益方：印尼（动力煤最大替代受益方）、法国（葡萄酒替代受益方）、印度（低价承接转向澳煤受益方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.61 | 0.00–1.00 | 0.86 | — | 澳大利亚 > 日本（亚太煤炭与农产品货流重排方） | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.58 | 0.33–1.00 | 0.85 | — | 澳大利亚 > 日本（亚太煤炭与农产品货流重排方） | 部分命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 澳大利亚 > 日本（亚太煤炭与农产品货流重排方） > 韩国（焦煤采购再平衡方） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.87 | — | 澳大利亚 > 日本（亚太煤炭与农产品货流重排方） > 韩国（焦煤采购再平衡方） | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | — | — | — | 未命中 |

依据：RBA 与 IEA 评估显示，澳大利亚受限品类（大麦/葡萄酒/煤炭）短期冲击最集中，日韩在亚太煤炭价差与长约重排中承受温和次生波及；印尼（对华动力煤）、法国（对华葡萄酒）与印度（承接转向澳煤）成为三大结构受益方。

备注：2020 中澳贸易限制非星型多跳历史卡：教科书级验证大宗商品转单与第三方受益结构。

出处：Australian Department of Foreign Affairs and Trade (DFAT) & Reserve Bank of Australia (2021) — Trade Diversion Study；China Ministry of Commerce (MOFCOM 2020) — Barley & Wine Anti-Dumping Determinations；IEA Coal Market Report (2021) — China Coal Import Substitution (Indonesia/Russia) & Australian Rerouting to India

### 2020 华为海思断供台积电代工（企业级科技脱钩危机）（2020年5月—2021年12月）

- 震中：美国 BIS FDPR 升级断供令 (2020-09-15 生效)
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2020 年 5 月及 8 月美国 BIS 升级外国直接产品规则（FDPR），自 9 月 15 日起切断台积电向华为海思代工麒麟先进制程芯片。华为手机业务因缺芯出货量断崖式下滑并被迫分拆荣耀，其专属分销与射频配套厂二跳承压；台积电短期失去约 14% 第二大客户但迅速被苹果/AMD 填满产能；苹果（高端市场）与小米（海内外安卓市场）成为最大份额承接赢家。
- 史实受损排序：华为消费者手机业务 (麒麟芯片断供 · 手机份额骤降) > 华为专属手机射频与分销配套商 (二跳砍单重创) > 荣耀终端 (被迫分拆过渡期供应重建承压) > 台积电 (失去约 14% 第二大客户 · 迅速由苹果/AMD 补满)
- 史实受益方：苹果 (承接全球与中国 600 美元以上高端手机份额)、小米集团 (承接欧洲与中高端安卓出清份额大涨)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.77 | 0.33–1.00 | 0.60 | — | 华为专属手机射频与分销配套商 (二跳砍单重创) > 华为消费者手机业务 (麒麟芯片断供 · 手机份额骤降) > 荣耀终端 (被迫分拆过渡期供应重建承压) | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.80 | — | 华为专属手机射频与分销配套商 (二跳砍单重创) > 华为消费者手机业务 (麒麟芯片断供 · 手机份额骤降) > 荣耀终端 (被迫分拆过渡期供应重建承压) | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 华为消费者手机业务 (麒麟芯片断供 · 手机份额骤降) > 华为专属手机射频与分销配套商 (二跳砍单重创) > 荣耀终端 (被迫分拆过渡期供应重建承压) | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.80 | — | 华为专属手机射频与分销配套商 (二跳砍单重创) > 华为消费者手机业务 (麒麟芯片断供 · 手机份额骤降) > 荣耀终端 (被迫分拆过渡期供应重建承压) | 方向命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | -0.74 | — | 荣耀终端 (被迫分拆过渡期供应重建承压) > 台积电 (失去约 14% 第二大客户 · 迅速由苹果/AMD 补满) | 部分命中 |

依据：华为消费者业务 2021 年营收暴跌 49.6%；专属射频及分销配套商订单腰斩；荣耀在 2020 底分拆后短期份额跌至 3% 低谷后于 2021H2 反弹；台积电 2020—2021 营收连续高速增长；苹果与小米分别收割高端与欧洲/安卓份额。

备注：企业级科技实体清单与先进供应链强脱钩的历史锚点，直接对照 2026 AI 芯片断链与医药 CXO 脱钩企业压测。

出处：U.S. BIS Foreign Direct Product Rule Amendments (May & Aug 2020)；华为 / 台积电 / 苹果 / 小米 / 荣耀公开年报与 IDC 2020—2021 全球智能手机出货量统计

### 2021 中国可再生能源补贴退坡与平价上网（2020年—2022年）

- 震中：国家发展改革委
- 时间尺度：每步 120 天（6 步 ≈ 720 天）
- 情景：中国在 2021 年取消新建光伏与陆上风电的中央补贴，全面转入平价上网；同时推进保障性并网与市场化交易，存量项目补贴发放延迟。开发商收益率由补贴驱动转为成本与消纳驱动。
- 史实受损排序：新能源开发商（聚合） > 组件与风机厂商（聚合）
- 史实受益方：传统发电集团（聚合）、电网企业（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.37 | 0.00–0.50 | — | — | 电网企业（聚合） > 组件与风机厂商（聚合） > 传统发电集团（聚合） | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.77 | 0.50–1.00 | — | — | 新能源开发商（聚合） > 电网企业（聚合） > 组件与风机厂商（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | — | — | 组件与风机厂商（聚合） > 新能源开发商（聚合） > 电网企业（聚合） | 方向命中 |
| SIR 仓室传播 | 0.50 | 0.50–0.50 | — | — | 电网企业（聚合） > 组件与风机厂商（聚合） > 传统发电集团（聚合） | 部分命中 |
| 阈值级联（Watts） | 0.50 | 0.50–0.50 | — | — | 电网企业（聚合） > 组件与风机厂商（聚合） > 传统发电集团（聚合） | 部分命中 |

依据：开发商失去补贴这一块稳定现金流，项目内部收益率下台阶；制造环节面临降价压力（补贴消失后由制造端承担降本）。发电集团与电网相对受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与德国/日本 FIT 卡的区别：那两张是**补贴水平下调**，这张是**补贴归零**——退坡的终局形态。

出处：国家发展改革委：关于 2021 年新能源上网电价政策有关事项的通知（发改价格〔2021〕833 号）；国家能源局：2021 年光伏与风电新增装机统计；中国可再生能源学会风能专委会年度报告

### 2021 全球芯片荒（2020年Q4—2022年Q1）

- 震中：台积电
- 时间尺度：每步 90 天（5 步 ≈ 450 天）
- 情景：疫情需求错配 + 台湾干旱限水 + 瑞萨火灾叠加，车规级与成熟制程芯片交期拉长至 50 周以上，汽车产业首当其冲。
- 史实受损排序：大众 > 通用汽车 > 博世 > 苹果 > 丰田
- 史实受益方：台积电、三星电子、阿斯麦、英伟达、高通

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.28 | 0.00–0.67 | -0.20 | — | 苹果 > 阿斯麦 > 博世 | 未命中 |
| 经济公式（PHSL·量纲化） | 0.94 | 0.67–1.00 | 0.69 | — | 通用汽车 > 大众 > 博世 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.90 | — | 通用汽车 > 大众 > 博世 | 方向命中 |
| SIR 仓室传播 | 0.33 | 0.33–0.33 | — | — | 苹果 > 阿斯麦 > 博世 | 部分命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | -0.35 | — | 苹果 > 阿斯麦 > 英伟达 | 未命中 |

依据：按 2021 年产量/交付损失排序：大众交付同比 -4.5% 且多处工厂停产，受损最重；通用北美因缺芯停产数周，损失约 20 亿美元；博世作为一级供应商随整车厂减产；苹果因缺芯损失约 60 亿美元营收但仍创纪录；丰田凭 2-4 个月芯片库存把影响压到最小，全年产量约 1050 万辆（同比正增长），是主流车企中受损最轻者。

备注：芯片设计公司与代工厂在缺货周期中普遍提价、毛利率上升，属受益方；本框架无法表达受益，故该列仅作备忘。 stock_days 为 2021 年芯片库存天数（车规级普遍 2-6 周，整车厂 just-in-time 最脆弱），供应链关系按实物缓冲计算；缺失时退回现金跑道口径。 史实排序已于 2026-11 修正：原排序误把丰田列为第三受害，与其 2021 年产量正增长的事实冲突。

出处：AlixPartners Global Automotive Outlook 2021；IHS Markit 车规芯片交期报告 2021；各家 2021 年报（VW / GM / Toyota / Apple）

### 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌（2021年7月—2022年6月）

- 震中：欧盟取消 22 欧元免税与 IOSS 代扣新政
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2021 年 7 月 1 日欧盟正式取消 22 欧元以下跨境小额包裹增值税免税（De Minimis）并启用 IOSS 平台代扣代缴。高度依赖中国直邮低价小包的 Wish 营收与活跃买家腰斩式暴跌，华南低价直邮铺货卖家与传统邮政小包物流货量骤减；原本已合规缴税并采用欧洲本土仓履约的品牌大卖（安克等）几乎无感；亚马逊欧洲 FBA 本土仓与欧洲第三方海外仓服务商承接大量合规备货需求显著受益。
- 史实受损排序：Wish (ContextLogic · 纯低价直邮平台崩盘) > 华南低价直邮铺货中小卖家 (失价差大面积出清) > 传统跨境邮政直邮小包物流 (货量骤降) > 速卖通欧洲 (短期阵痛后加速转海外仓) > 安克类品牌大卖 (合规缴税 + FBA 本土仓极稳)
- ⚠ **稳定性 50%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：传统跨境邮政直邮小包物流 (货量骤降)(100%)、华南低价直邮铺货中小卖家 (失价差大面积出清)(100%)、Wish (ContextLogic · 纯低价直邮平台崩盘)(100%)
- 史实受益方：亚马逊欧洲 FBA 本地履约 (承接合规消费回流)、欧洲第三方海外仓服务商 (备货本地化需求暴增)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.64 | 0.33–1.00 | 0.38 | — | 速卖通欧洲 (短期阵痛后加速转海外仓) > 华南低价直邮铺货中小卖家 (失价差大面积出清) > Wish (ContextLogic · 纯低价直邮平台崩盘) | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.96 | 0.67–1.00 | 0.60 | — | 传统跨境邮政直邮小包物流 (货量骤降) > 华南低价直邮铺货中小卖家 (失价差大面积出清) > Wish (ContextLogic · 纯低价直邮平台崩盘) | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.60 | — | 传统跨境邮政直邮小包物流 (货量骤降) > 华南低价直邮铺货中小卖家 (失价差大面积出清) > Wish (ContextLogic · 纯低价直邮平台崩盘) | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.45 | — | 传统跨境邮政直邮小包物流 (货量骤降) > 速卖通欧洲 (短期阵痛后加速转海外仓) > 华南低价直邮铺货中小卖家 (失价差大面积出清) | 方向命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | -0.32 | — | 速卖通欧洲 (短期阵痛后加速转海外仓) > 华南低价直邮铺货中小卖家 (失价差大面积出清) > 安克类品牌大卖 (合规缴税 + FBA 本土仓极稳) | 部分命中 |

依据：Wish 2021Q4 营收同比暴跌 64%、月活跌逾 50% 最终廉价出售；华南低价自发货小卖大批出清；欧洲邮政直邮小包量锐减逾三成；速卖通欧洲出现数个季度增长放缓；安克欧洲营收保持高速正增长；亚马逊欧洲 FBA 与欧洲海外仓吃下合规切换红利。

备注：2026 美国取消 T86 800 美元小额免税的 1-to-1 精准历史孪生卡！真实复现“直邮低价模式崩盘 → 品牌本土仓稳健 → FBA 与海外仓受益”。

出处：European Commission VAT e-Commerce Package Impact Review (July 2021 — 2022)；ContextLogic (Wish) / Amazon / Anker Innovations FY2021—FY2022 Form 10-K 与公开年报；IPC Cross-Border E-Commerce Shopper Survey & 欧洲邮政小包货量下降统计（2021—2022）

### 2021 恒大商票违约与地产供应链账期挤兑（2021年6月—2022年12月）

- 震中：中国恒大 (商票逾期违约源)
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2021 年下半年中国恒大商业承兑汇票大规模逾期违约，直接击穿深度绑定其精装与建材供应链的上市公司资产负债表。高应收占比与高杠杆的广田集团陷入巨额坏账与破产重整，金螳螂与三棵树计提大额信用减值亏损；以 C 端零售为主、现款回笼强的欧派家居与央企保利发展、中海地产则逆势稳健并吸收市场份额。
- 史实受损排序：广田集团 (精装深度绑定 · 坏账破产重整) > 区域中小瓷砖与门窗分包商 (二跳账期穿仓) > 金螳螂 (建筑装饰龙头 · 计提大额商票减值) > 三棵树 (工程涂料 · 商票减值但零售端分流缓冲) > 欧派家居 (C 端零售现款为主 · 低大B敞口稳健)
- 史实受益方：保利发展 (央企低融资成本 · 逆势份额扩张)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.73 | 0.33–1.00 | 0.43 | — | 广田集团 (精装深度绑定 · 坏账破产重整) > 欧派家居 (C 端零售现款为主 · 低大B敞口稳健) | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.88 | 0.67–1.00 | 0.76 | — | 广田集团 (精装深度绑定 · 坏账破产重整) > 金螳螂 (建筑装饰龙头 · 计提大额商票减值) | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.70 | — | 广田集团 (精装深度绑定 · 坏账破产重整) > 金螳螂 (建筑装饰龙头 · 计提大额商票减值) > 三棵树 (工程涂料 · 商票减值但零售端分流缓冲) | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.82 | — | 区域中小瓷砖与门窗分包商 (二跳账期穿仓) > 金螳螂 (建筑装饰龙头 · 计提大额商票减值) > 广田集团 (精装深度绑定 · 坏账破产重整) | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.82 | — | 区域中小瓷砖与门窗分包商 (二跳账期穿仓) > 金螳螂 (建筑装饰龙头 · 计提大额商票减值) > 广田集团 (精装深度绑定 · 坏账破产重整) | 方向命中 |

依据：广田集团 2021—2022 连续巨亏净资产转负并进入司法重整，配套中小分包商普遍清盘；金螳螂 2021 年归母净亏损 49.5 亿元；三棵树 2021 年亏损 4.17 亿元但次年随零售转型扭亏；欧派家居 2021—2022 年净利润保持正增长；保利发展 2023 年跃居行业销售第一。

备注：中国产业链“180 天商票/应收账期挤兑”最具代表性的企业历史锚点，直接对照新能源车企与制造业长账期压测情景。

出处：广田集团 / 金螳螂 / 三棵树 / 欧派家居 / 保利发展 / 中国海外发展 2021—2022 年度报告；公开市场关于恒大商业承兑汇票逾期及精装供应链减值公告统计（2021—2022）

### 2021 全球天然气短缺（LNG 争夺）（2021年4月—2022年3月）

- 震中：欧盟
- 时间尺度：每步 90 天（5 步 ≈ 450 天）
- 情景：疫后需求反弹叠加欧洲储气低位、挪威检修与亚洲 LNG 抢购，全球天然气价格失控。TTF 从年初不到 20 欧元/兆瓦时升至年末 180 欧元以上，欧洲多家化肥与金属企业减产停产，电力价格同步飙升。
- 史实受损排序：德国 > 意大利 > 英国 > 中国
- 史实受益方：美国、卡塔尔

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.91 | 0.67–1.00 | 0.87 | — | 德国 > 意大利 > 英国 | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.92 | — | 意大利 > 德国 > 英国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 德国 > 意大利 > 英国 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 德国 > 意大利 > 英国 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 1.00 | — | 德国 > 意大利 > 英国 | 方向命中 |

依据：德国对俄管道气依赖最强、储气最低，受损最重；意大利次之；英国自产比例较高但储气极薄，短期价格冲击剧烈；中国长协比例高、受损相对轻。美国与卡塔尔作为出口方获得涨价收益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与 2022 欧洲能源卡的分工：2022 卡是**战争 + 管道断供**（物理断供主导），本卡是 2021 年的**全球短缺 + 库存低位**（价格主导）。两者同属价格通道但冲击源不同，正好构成同构检索要区分的一对。

出处：TTF 荷兰天然气基准价 2021 年日内序列（19.58 → 180.68 欧元/兆瓦时）；IEA Gas Market Report 2021—2022；Oxford Open Energy：European gas prices before/after Sept 2021

### 2021 欧菲光移出苹果供应链（单一超大客户砍单危机）（2021年3月—2022年12月）

- 震中：苹果 (Apple · 终止特定采购源)
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2021 年 3 月苹果正式终止与欧菲光的特定摄像头模组采购关系（该大客户曾贡献欧菲光约 30% 营收），触发欧菲光大额资产减值、产能闲置与连续两年巨额亏损，并向其配套小镜头/辅料厂二跳传导；同属果链但客户与产品线更分散的立讯精密保持稳健；韩国 LG Innotek 与舜宇光学则承接切出的高端光学模组与镜头订单明显受益。
- 史实受损排序：欧菲光 (失去约 30% 苹果营收 · 产能减值巨亏) > 欧菲专属光学辅料与二供模组厂 (二跳砍单) > 闻泰科技 (收购得尔塔光学厂过渡期承压) > 立讯精密 (多品类绑定稳固 · 温和情绪扰动)
- 史实受益方：LG Innotek (承接高端摄像头模组转单)、舜宇光学 (切入苹果镜头/模组承接转单)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.46 | 0.00–1.00 | 0.34 | — | 欧菲光 (失去约 30% 苹果营收 · 产能减值巨亏) > 立讯精密 (多品类绑定稳固 · 温和情绪扰动) | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.63 | 0.33–1.00 | 0.81 | — | 欧菲光 (失去约 30% 苹果营收 · 产能减值巨亏) > 欧菲专属光学辅料与二供模组厂 (二跳砍单) | 部分命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.80 | — | 欧菲光 (失去约 30% 苹果营收 · 产能减值巨亏) > 欧菲专属光学辅料与二供模组厂 (二跳砍单) > 立讯精密 (多品类绑定稳固 · 温和情绪扰动) | 方向命中 |
| SIR 仓室传播 | 0.99 | 0.67–1.00 | 0.99 | — | 欧菲光 (失去约 30% 苹果营收 · 产能减值巨亏) > 欧菲专属光学辅料与二供模组厂 (二跳砍单) > 闻泰科技 (收购得尔塔光学厂过渡期承压) | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | -0.77 | — | 立讯精密 (多品类绑定稳固 · 温和情绪扰动) | 未命中 |

依据：欧菲光 2021 年营收同比骤降 52.8%、净亏损 26.25 亿元（2022 年续亏 51.8 亿元），其专属上游辅料商同步断单亏损；闻泰收购得尔塔后经历验证爬坡亏损；立讯精密 2021 年营收增长 66% 稳健扩张；LG Innotek 2021 年光学部门营收大增 56% 创纪录，舜宇光学同年切入苹果供应链。

备注：单一超大客户突然砍单（大客户集中度风险）最具代表性的企业史料锚点，直接服务于专精特新拟 IPO 持续经营压力测试赛道。

出处：欧菲光 / 立讯精密 / 闻泰科技 / 舜宇光学 / LG Innotek 2021—2022 年度报告与重大事项公告；消费电子光学供应链份额追踪报告（Counterpoint / TrendForce 2021—2022）

### 2021 长赐号搁浅堵塞苏伊士运河（2021年3月23日—3月29日）

- 震中：埃及
- 时间尺度：每步 5 天（4 步 ≈ 20 天）
- 情景：超大型集装箱船「长赐号」在苏伊士运河搁浅六天，双向交通中断，约四百艘船排队等待，部分班轮改绕好望角。运河日收入损失以千万美元计，亚欧航线出现短期运力错配。
- 史实受损排序：埃及 > 荷兰 > 德国 > 意大利 > 中国
- 史实受益方：南非

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.41 | 0.33–0.67 | 0.59 | — | 中国 > 德国 > 意大利 | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.02 | 0.00–0.33 | 0.70 | — | 德国 | 未命中 |
| 期望值传导（去随机） | 0.00 | 0.00–0.00 | 0.71 | — | — | 未命中 |
| SIR 仓室传播 | 0.33 | 0.33–0.33 | 0.71 | — | 中国 > 德国 > 意大利 | 部分命中 |
| 阈值级联（Watts） | 0.33 | 0.33–0.33 | 0.71 | — | 中国 > 德国 > 意大利 | 部分命中 |

依据：埃及同时承受运河收入损失，按事件期口径最重；荷兰、德国作为亚欧转运与制造业枢纽，船期错配最敏感；中国出口端可改港，受损相对轻。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：Suez Canal Authority 2021 年 3 月通行与收入公告；Lloyd's List Intelligence：Ever Given 事件复盘 2021；UNCTAD Review of Maritime Transport 2021

### 2022 欧洲能源危机（2022年2月—2023年1月）

- 震中：俄罗斯
- 时间尺度：每步 55 天（6 步 ≈ 330 天）
- 情景：俄乌冲突后俄罗斯对欧管道气骤减、北溪管线停运，TTF 气价一度冲高至战前 10 倍，能源密集型工业被迫减产外迁。
- 史实受损排序：德国 > 意大利 > 波兰 > 荷兰 > 法国
- 排序口径：2022 年工业产出与能源成本冲击（产出与成本口径）
- 史实受益方：挪威、美国、卡塔尔

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.91 | 0.67–1.00 | 0.63 | 0.8× | 德国 > 意大利 > 法国 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.86 | 0.33–1.00 | 0.68 | 0.8× | 德国 > 意大利 > 法国 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.90 | 0.8× | 德国 > 意大利 > 波兰 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.67 | 0.8× | 波兰 > 德国 > 意大利 | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.67 | 0.8× | 波兰 > 德国 > 意大利 | 方向命中 |

依据：按 2022 年工业产出与能源成本冲击排序：德国对俄气依赖最高且能源密集型制造业占比最大，意大利、波兰次之，荷兰转口枢纽受价格冲击，法国因核电基荷受影响相对小。

备注：俄罗斯 2022 年油气收入因价格上涨短期冲高、长期受制裁与出口转向折价拖累，属'先受益后受损'，本框架无法表达这种时序反转。 荷兰为转口经济体，缓冲天数按「进口 − 再出口」的净进口计算（362 天），避免毛进口高估其脆弱性。 净出口方标记：俄、挪、卡、美均为能源净出口国，物理断供对其不产生伤害，只保留价格通道——此前美国自给率 1.0 却仍按 27 天进口缓冲计算，属自相矛盾。

出处：IEA Gas Market Report 2023Q1；Eurostat 工业产出指数 2022；Bruegel 欧洲能源成本跟踪 2022—2023

### 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁（2022年3月—2023年3月）

- 震中：欧洲管道气断供与工业能源成本飙升源
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：2022 年俄欧管道气锐减使欧洲 TTF 气价与工业电价飙升数倍，高固定成本与高能源密集型欧洲重资产企业首当其冲：欧洲电解铝冶炼产能半数关停、雅苒化肥（Yara）大幅停产欧洲合成氨产线、巴斯夫（BASF）路德维希港基地被迫永久裁撤部分高耗能装置；而低气耗多区域布局的西门子影响甚微，坐拥廉价页岩气原料的北美陶氏化学（Dow）与中东 SABIC 承接全球化工份额明显受益。
- 史实受损排序：欧洲电解铝冶炼厂群 (成本倒挂关停约 50% 产能) > 雅苒化肥欧洲产能 (Yara · 合成氨大面积停产) > 巴斯夫路德维希港 (BASF · 高气耗一体化工被迫重组) > 科思创 (Covestro · 欧洲聚氨酯利润骤降) > 西门子工业 (Siemens · 低气耗数字化装备抗压)
- 史实受益方：陶氏化学北美 (Dow · 廉价页岩气原料承接化工转单)、沙特基础工业 (SABIC · 低价天然气原料套利出口)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.80 | 0.67–1.00 | 0.48 | — | 雅苒化肥欧洲产能 (Yara · 合成氨大面积停产) > 欧洲电解铝冶炼厂群 (成本倒挂关停约 50% 产能) > 西门子工业 (Siemens · 低气耗数字化装备抗压) | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.98 | — | 欧洲电解铝冶炼厂群 (成本倒挂关停约 50% 产能) > 雅苒化肥欧洲产能 (Yara · 合成氨大面积停产) > 巴斯夫路德维希港 (BASF · 高气耗一体化工被迫重组) | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 欧洲电解铝冶炼厂群 (成本倒挂关停约 50% 产能) > 雅苒化肥欧洲产能 (Yara · 合成氨大面积停产) > 巴斯夫路德维希港 (BASF · 高气耗一体化工被迫重组) | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.40 | — | 雅苒化肥欧洲产能 (Yara · 合成氨大面积停产) > 巴斯夫路德维希港 (BASF · 高气耗一体化工被迫重组) > 科思创 (Covestro · 欧洲聚氨酯利润骤降) | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.56 | — | 雅苒化肥欧洲产能 (Yara · 合成氨大面积停产) > 欧洲电解铝冶炼厂群 (成本倒挂关停约 50% 产能) > 西门子工业 (Siemens · 低气耗数字化装备抗压) | 方向命中 |

依据：欧洲原生铝产能关停约 50% 创半世纪新低；雅苒一度停产欧洲 65% 合成氨产能；巴斯夫 2022 年净亏 6.27 亿欧元并启动路德维希港结构性裁员减产；科思创 2022 年由盈转亏 2.72 亿欧元；西门子工业保持高盈利增长；北美陶氏与中东 SABIC 凭借低廉原料成本获得显著成本套利优势。

备注：企业级「重资产高固定成本 + 能源要素价格剧变 → 产能洗牌与海外低成本竞争者抄底」经典史料锚点。

出处：BASF / Yara International / Norsk Hydro / Covestro / Dow Inc. / SABIC FY2022—FY2023 公开年报；European Aluminium & Cefic 2022 欧洲高耗能工业产能关停统计报告

### 2022—2023 美联储激进加息与新兴市场主权债务紧缩（2022年3月—2023年3月）

- 震中：美国（美联储激进加息源）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2022 年 3 月起美联储开启四十年来最陡峭加息周期（累计 +525bp），强势美元回流引发全球外币融资紧缩。外储枯竭且高外币债的斯里兰卡率先主权违约，巴基斯坦与埃及接连陷入外储危机与本币大幅贬值，阿根廷与土耳其主权融资成本高企；日本等储备货币区免受外币债原罪错配，新加坡则承接区域美元回流与离岸财富管理受益。
- 史实受损排序：斯里兰卡（主权违约） > 巴基斯坦 > 埃及 > 阿根廷 > 土耳其
- 排序口径：主权外债违约/IMF 救助深度与货币贬值排序
- 史实受益方：新加坡（高评级美元离岸承接枢纽）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.76 | 0.67–1.00 | 0.57 | — | 巴基斯坦 > 斯里兰卡（主权违约） > 土耳其 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.74 | 0.67–1.00 | 0.64 | — | 巴基斯坦 > 斯里兰卡（主权违约） > 土耳其 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 斯里兰卡（主权违约） > 巴基斯坦 > 埃及 | 方向命中 |
| SIR 仓室传播 | 0.77 | 0.67–1.00 | 0.69 | — | 斯里兰卡（主权违约） > 巴基斯坦 > 埃及 | 方向命中 |
| 阈值级联（Watts） | 0.70 | 0.67–1.00 | 0.51 | — | 斯里兰卡（主权违约） > 埃及 > 阿根廷 | 方向命中 |

依据：2022—2023 美联储加息周期中，斯里兰卡率先主权违约且 GDP 萎缩 -7.8%，巴基斯坦外储跌至不足 1 个月进口且通胀飙升，埃及镑贬值逾五成并求助 IMF，阿根廷与土耳其主权融资显著承压；日本免于原罪错配，新加坡吸收区域美元回流。

备注：2022—2023 美联储加息新兴市场紧缩非星型多跳历史卡：校验薄外储梯度与储备货币免疫。

出处：IMF Global Financial Stability Report (Oct 2022 / Apr 2023) — Sovereign Debt Distress in Frontier Markets；World Bank International Debt Report (2023) — External Debt & Reserves of Sri Lanka, Pakistan, Egypt, Argentina；Federal Reserve FOMC Policy Rate Series (2022—2023)

### 2022 全球化肥短缺（天然气→合成氨断链）（2021年9月—2023年）

- 震中：欧洲天然气与合成氨产能（聚合）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：欧洲天然气价格飙升推高合成氨成本，多家化肥厂减产停产；叠加俄白钾肥出口受限，全球化肥价格大涨，进口依赖的农业经济体被迫减少施肥、影响单产。
- 史实受损排序：进口国农户（聚合） > 化肥生产商（聚合） > 粮食进口国（聚合）
- 史实受益方：钾肥出口方（聚合）、其它天然气出口方（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.74 | 0.33–1.00 | 0.48 | — | 化肥生产商（聚合） > 进口国农户（聚合） > 粮食进口国（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.68 | 0.00–1.00 | 0.68 | — | 进口国农户（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.50 | — | 化肥生产商（聚合） > 进口国农户（聚合） > 粮食进口国（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.50 | — | 化肥生产商（聚合） > 进口国农户（聚合） > 粮食进口国（聚合） | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | — | — | — | 未命中 |

依据：农户与化肥厂同时受压：前者面对涨价，后者面对成本倒挂。粮食进口国的受损通过粮价滞后传导，量级取决于其进口依赖度。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

这张卡的价值在于**跨通道**：起点是价格（天然气），终点是物理（少施肥减产）。模型中只能选一个主通道。

出处：IFA（国际肥料协会）：化肥市场报告 2021—2023；World Bank：Fertilizer price index 2022；FAO：Fertilizer outlook and food security 2022

### 2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡）（2022年1月—2023年12月）

- 震中：意大利政府
- 时间尺度：每步 120 天（6 步 ≈ 720 天）
- 情景：意大利 110% 建筑能效补贴（Superbonus）大幅扩围后财政成本失控，政府连续下调补贴比例、限制信贷转让与折扣机制，项目收益率骤降，大量在建与待批项目停滞。
- 史实受损排序：建筑承包商（聚合） > 安装与材料商（聚合） > 承接信贷转让的银行（聚合）
- 史实受益方：传统能源与电网（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.94 | 0.67–1.00 | 0.61 | — | 建筑承包商（聚合） > 安装与材料商（聚合） > 承接信贷转让的银行（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 1.00 | 1.00–1.00 | 0.30 | — | 建筑承包商（聚合） > 承接信贷转让的银行（聚合） > 安装与材料商（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 0.50 | — | 安装与材料商（聚合） > 建筑承包商（聚合） > 承接信贷转让的银行（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 0.87 | — | 建筑承包商（聚合） > 安装与材料商（聚合） > 承接信贷转让的银行（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 0.87 | — | 建筑承包商（聚合） > 安装与材料商（聚合） > 承接信贷转让的银行（聚合） | 方向命中 |

依据：建筑承包商与安装商订单直接断档，且在在建项目上承担沉没成本；承接信贷转让的银行因折扣机制受限而暴露；传统能源因竞争者补贴退坡相对受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与 NEM3 的差别：NEM3 削薄「卖给电网的收益」，本卡削薄「项目总投资的补贴比例」——后者影响的是资本形成而非运营收入。

出处：意大利 Decreto Sostegni-bis / Legge di Bilancio 2022—2023（Superbonus 递减条款）；Banca d'Italia：Superbonus 财政成本与建筑业影响评估；CRESME / ANCE：2023 年建筑业订单统计

### 2022 密西西比河水位下降（内河航运中断）（2022年6月—2023年1月）

- 震中：美国（内河系统）
- 时间尺度：每步 60 天（5 步 ≈ 300 天）
- 情景：美国中西部干旱使密西西比河水位降至数十年来最低，驳船吃水受限、运价飙升，农产品与化肥南下运输受阻，墨西哥湾出口装船放缓。
- 史实受损排序：驳船承运方（聚合） > 美国农产品出口方（聚合） > 化肥进口方（聚合）
- 史实受益方：铁路承运方（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.91 | 0.67–1.00 | -0.43 | — | 美国农产品出口方（聚合） > 化肥进口方（聚合） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.69 | 0.33–1.00 | 0.74 | — | 驳船承运方（聚合） | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 驳船承运方（聚合） > 美国农产品出口方（聚合） > 化肥进口方（聚合） | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | — | — | 驳船承运方（聚合） > 美国农产品出口方（聚合） > 化肥进口方（聚合） | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | — | — | 驳船承运方（聚合） > 美国农产品出口方（聚合） > 化肥进口方（聚合） | 方向命中 |

依据：驳船承运方运力直接受限、单位成本上升；出口方因装船延迟承担仓储与违约成本；铁路承接部分转移货量而受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与海峡案例的区别：**瓶颈在内陆水道**，且冲击源是气候而非安全事件。

出处：USDA AMS：Mississippi River barge rates 2022；US Army Corps of Engineers：低水位作业公告 2022；USDA Grain Transportation Report 2022

### 2022 俄罗斯 SWIFT 排除与外储冻结（次级清算制裁与摇摆转口）（2022年2月—2023年2月）

- 震中：美国（G7 金融制裁主导方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2022 年 2—3 月美欧 G7 冻结俄罗斯央行约 3000 亿美元海外外储，并将俄白主要国有银行踢出 SWIFT 清算网络。俄白美元/欧元贸易结算中断并承受资本外流与金融脱钩；德国因在俄工业与金融资产退出承受显著双向回流损失；阿联酋（迪拜）、印度与中国分别承接能源贸易转移、大宗清算与本币结算扩容，土耳其则在转口套利与次级审查间摇摆。
- 史实受损排序：俄罗斯 > 白俄罗斯 > 德国（对俄脱钩与资产减值方） > 土耳其（转口枢纽与次级合规受压方）
- 排序口径：金融清算封锁与跨境贸易脱钩综合受损排序
- 史实受益方：阿联酋（大宗贸易与资金转移承接方）、印度（折价俄油与本币结算套利方）、中国（本币结算与工业替代承接方）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.78 | 0.67–1.00 | 0.57 | — | 白俄罗斯 > 俄罗斯 > 德国（对俄脱钩与资产减值方） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.71 | 0.67–1.00 | 0.49 | — | 白俄罗斯 > 俄罗斯 > 土耳其（转口枢纽与次级合规受压方） | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.60 | — | 白俄罗斯 > 俄罗斯 > 土耳其（转口枢纽与次级合规受压方） | 方向命中 |
| SIR 仓室传播 | 0.69 | 0.67–1.00 | 0.56 | — | 白俄罗斯 > 俄罗斯 > 土耳其（转口枢纽与次级合规受压方） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.00 | — | 白俄罗斯 > 土耳其（转口枢纽与次级合规受压方） > 俄罗斯 | 方向命中 |

依据：2022 年俄白因外储冻结与 SWIFT 排除出现金融隔离与进口断崖（白俄 GDP -4.7%、俄 GDP -1.2% 且外汇通道剧变），德国在欧承受最重对俄脱钩减值；阿联酋、印度、中国作为非西方结算与贸易替代枢纽显著受益。

备注：2022 俄罗斯 SWIFT 制裁非星型多跳历史卡：直接为次级金融制裁与多方摇摆博弈提供历史锚点。

出处：U.S. Treasury OFAC / EU Council Sanctions Packages (Feb—Jun 2022) — CBR Freeze & SWIFT Exclusion；IMF World Economic Outlook (Apr 2023) & CBR 2022 Annual Report — Trade Rerouting & Settlement Shift；Kpler / UN Comtrade (2022—2023) — India, UAE, China & Turkey Trade Expansion with Russia

### 2022 乌克兰粮食出口受阻（黑海走廊）（2022年2月—2023年3月）

- 震中：乌克兰
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：战争爆发后乌克兰黑海港口封锁，敖德萨等三港停运近五个月，全球小麦价格由战前约 320 美元/吨升至 2022 年 5 月近 450 美元，联合国与土耳其斡旋达成黑海谷物倡议后才逐步回落。
- 史实受损排序：黎巴嫩 > 埃及 > 土耳其 > 印度尼西亚
- 史实受益方：俄罗斯、美国

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.70 | 0.67–1.00 | 0.83 | — | 黎巴嫩 > 埃及 > 印度尼西亚 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.93 | 0.67–1.00 | 0.74 | — | 黎巴嫩 > 印度尼西亚 > 埃及 | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 黎巴嫩 > 埃及 > 土耳其 | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 黎巴嫩 > 埃及 > 土耳其 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.32 | — | 黎巴嫩 > 印度尼西亚 > 土耳其 | 方向命中 |

依据：黎巴嫩与埃及小麦进口依存度最高、财政最脆弱；土耳其既是进口国又是走廊斡旋方，受损被部分对冲；印尼进口结构更分散。俄美作为替代出口方受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

与 2010 俄小麦禁令卡的区别：那次是**出口国主动禁令**，这次是**进口方港口被封锁**。

出处：G7 joint statement on Black Sea Grain Initiative（战前约 320 → 峰值近 450 美元/吨）；World Bank Pink Sheet：小麦年均价 2021 年 315 → 2022 年 430 美元/吨；FAO Food Price Index 2022

### 2022 美国对华先进芯片出口管制（2022年10月—2024年）

- 震中：美国
- 时间尺度：每步 120 天（6 步 ≈ 720 天）
- 情景：美国以出口管制切断先进制程设备、EDA 与高端 GPU 对华供应，并联合日荷限制设备出口；中国半导体扩产与 AI 训练能力受约束，设备与存储厂营收结构被迫重排。
- 史实受损排序：中国（晶圆制造与 AI） > 荷兰（光刻设备） > 韩国（存储） > 中国台湾（代工） > 日本（设备与材料）
- 史实受益方：美国本土设备与设计（聚合）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.72 | 0.67–1.00 | 0.44 | — | 中国（晶圆制造与 AI） > 日本（设备与材料） > 荷兰（光刻设备） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.66 | 0.33–0.67 | 0.65 | — | 中国（晶圆制造与 AI） > 荷兰（光刻设备） > 日本（设备与材料） | 部分命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.67 | — | 中国（晶圆制造与 AI） > 荷兰（光刻设备） > 日本（设备与材料） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | — | — | 中国（晶圆制造与 AI） > 日本（设备与材料） > 韩国（存储） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | -0.71 | — | 日本（设备与材料） > 韩国（存储） > 荷兰（光刻设备） | 方向命中 |

依据：中国是直接受限方；荷兰与日本设备商因失去中国市场营收受损；韩国与台湾在存储与代工环节被卷入。美国本土设备与设计相对受益。

备注：【draft 骨架，2026-12-05 生成】结构与字段合法，节点数值为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的节点字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 若为价格型，确认 price_shock.caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

本卡把替代边标 ``embargo: true``——美系替代对中国不可用。这正是 ``honor_embargo`` 开关（默认开）唯一会真正生效的结构。

出处：BIS：Export Administration Regulations 2022-10 修订（先进计算与半导体制造）；SIA / SEMI：2023 年半导体设备销售区域结构；主要设备厂（ASML/AMAT/LAM/TEL）2023 年报披露的中国营收占比

### 2023 加州净计量 3.0（户用光伏参与权重新定价）（2023-04-15 — 2024-04（NEM 3.0 生效后 12 个月））

- 震中：加州公共事业委员会（NEM 3.0 制定方）
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：2022-12-15 加州公共事业委员会（CPUC）一致通过 Net Billing Tariff（NEM 3.0），
2023-04-15 起对新并网申请生效：出口补偿由零售价（约 $0.30/kWh）改为避免成本计算器
逐小时计价（全州均值约 $0.08/kWh），降幅约 75%。这不是禁令——系统照装、并网照批——
而是把「卖电回本」这条路削薄到原来的四分之一：行业测算回本期由约 4.5 年拉到 6.5–14.5 年。
存量 NEM 1.0/2.0 客户锁定 20 年不受影响，加上截止日前的抢装潮，
形成一笔「已批存量」缓冲，把首年伤害推迟了约一年。
结果是产品替换而非单纯萎缩：电池配套率由约 10% 升至约 60%，
中小安装商出清、头部集中，设备商靠全球出货部分对冲。

- 史实受损排序：Sunworks（中小安装商） > SunPower（住宅安装商） > SolarEdge（功率优化器与逆变器） > Sunrun（住宅光伏租赁，多州经营） > Enphase（微逆与户用储能） > Tesla Energy（光伏收缩、储能扩张） > 加州三大电网（PG&E / SCE / SDG&E）
- 史实受益方：加州三大电网（PG&E / SCE / SDG&E）、Tesla Energy（光伏收缩、储能扩张）

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.68 | 0.67–1.00 | 0.91 | — | Sunworks（中小安装商） > SunPower（住宅安装商） > Sunrun（住宅光伏租赁，多州经营） | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.77 | 0.67–1.00 | 0.94 | — | SunPower（住宅安装商） > Sunworks（中小安装商） > Sunrun（住宅光伏租赁，多州经营） | 方向命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.95 | — | Sunworks（中小安装商） > SunPower（住宅安装商） > Sunrun（住宅光伏租赁，多州经营） | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.93 | — | Sunworks（中小安装商） > SunPower（住宅安装商） > Sunrun（住宅光伏租赁，多州经营） | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.93 | — | Sunworks（中小安装商） > SunPower（住宅安装商） > Sunrun（住宅光伏租赁，多州经营） | 方向命中 |

依据：排序依据是**可观测的经营结果**，不是模型输出：Sunworks 于 2024-02 破产（终局最强）；
SunPower 2023-12 披露连续亏损后进入破产/退出程序；SolarEdge 2024 营收 −70%、
毛利率转负、净亏 18.1 亿美元（可计量）；Sunrun 单季亏损逾 10 亿美元，
但营收因抢装存量维持增长（伤害滞后、现金流重）；Enphase 裁员收缩，
但全球出货增长部分对冲；Tesla 光伏收缩而储能扩张，净影响小；
三大 IOU 是少付出口电价的一方，属受益。


备注：这张卡回答「监管重新定价参与权之后，伤害沿产业链怎么分」，不回答「损失多少钱」。

一个必须写明的口径问题：本卡用 regulatory_cost 通道表达「参与价值被削薄」，
而该通道的实现是 billed = revenue × (1 − burden)，即把伤害压成一个**边际收入损失**。
它能承载 5%–30% 这个量级；一旦把出口补偿 −75% 或资产价值 −70~85% 直接当 burden，
固定成本杠杆会把所有节点顶到 min_margin 饱和（一律 95% 受损），排序信息全部丢失。
所以各节点的 burden 是「加州户用暴露 × 参与价值损失」的折算值，不是跌幅本身。
这是**通道的结构性局限**，不是本卡的取巧：regulatory_cost 目前只适合表示
「小额、与利用率无关的强制扣减」，不适合表示「参与价值腰斩」。

缓冲口径与史料的对应：approved_capacity_share = 截止日前已批并网/已签合同的存量占比。
这正好解释史料里那句「销售跌 66%–83%，而首年装机与上年持平」——
存量把伤害推迟约一年，与 RUN 缓冲最厚（0.80）、SUNW 最薄（0.45）的设定一致。

ground_truth 只给排序、不给幅度：各节点 burden 是从经营结果倒推的，
拿同一批数字当幅度基准会自证。这与红海卡的处理一致。

已知不对称：模型里 IOU 与 TSLA 的收益来自「承接转单」的 substitute 边，
而现实中 IOU 的收益主要来自「少付出口电价」这一价值转移，不是需求承接。
两边机制不同、方向相同，读的时候不要把 substitute 边当成成本转嫁的等价物。


出处：CPUC 2022-12-15 决定（程序 R.20-08-020，Net Billing Tariff / NEM 3.0）：出口补偿改用避免成本 计算器（ACC）逐小时计价，全州均值约 $0.08/kWh，较 NEM 2.0 零售价（约 $0.30/kWh）降约 75% （不同口径 55%–80%）；2023-04-15 起对新并网申请生效；存量 NEM 1.0/2.0 客户锁定 20 年不追溯； 最终版未加「光伏税」固定费。决定编号未取到原文，只记日期与程序号；LBNL《One Year In: Tracking the Impacts of NEM 3.0》（2024-05）：电池配套率约 10% → 约 60%； 光伏+储能平均系统容量 −17%；实际单位造价 +17%；前五大安装商市占率 40% → 51%； 首年装机量与上年大致持平（因截止前抢装存量）；CALSSA《State of the Industry》（2023-11）与加州并网队列数据：新增销售同比 −66% 至 −83%； 2023 年末装机较上年同期约 −80%；全年减少约 1.7 万个岗位（占全州光伏就业约 22%）；SolarEdge 2024 年报：营收 30.1 亿美元 → 9.02 亿美元（−70%），毛利率 +23.6% → −97.3%， 全年净亏 18.1 亿美元；两年内四轮裁员逾 2200 人。Sunworks 2023Q3 营收 −29.5%（住宅 −44.5%）， 2024-02 申请破产；pv magazine（2023-12-01、2024-03-12）：回本期由约 4.5 年拉长至 6.5–14.5 年；纯光伏系统经济价值 下跌 70%–85%（ROTH Capital 测算）；加州约占全美户用光伏市场一半；15–20 个州在讨论类似削减

### 2023 红海航运中断（2023年11月—2024年3月）

- 震中：胡塞武装
- 时间尺度：每步 45 天（5 步 ≈ 225 天）
- 情景：胡塞武装袭击红海商船，主要班轮公司绕行好望角，亚欧航程增加 10—14 天，即期运价一度上涨三倍以上，苏伊士运河通行量腰斩。
- 史实受损排序：埃及 > 德国 > 意大利 > 中国 > 沙特阿拉伯
- 史实受益方：南非

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.68 | 0.67–1.00 | 0.09 | — | 中国 > 埃及 > 意大利 | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.34 | 0.00–0.67 | 0.45 | — | 德国 | 部分命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.80 | — | 德国 > 埃及 > 美国 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | — | — | 中国 > 德国 > 埃及 | 方向命中 |
| 阈值级联（Watts） | 0.00 | 0.00–0.00 | -0.71 | — | 沙特阿拉伯 | 未命中 |

依据：苏伊士运河收入 2024 财年下滑约 60%，埃及受损最重；欧洲制造业因绕行与运价上涨成本上升，德国、意大利最敏感；中国出口受影响但可承受；沙特红海出口改走管道，影响有限。

备注：方向可判、幅度不可判：可观测的是「通行量与运价」，不是「实力折损」，故本卡只提供排序，magnitude 留空。**打击强度由 control 决定，不由 power 决定**（2026-11-13 更正）：胡塞是非国家行为体，power 写 35 但会被 power_anchor 按 GDP 重算为 1（100 × 0.01 ÷ 27.4，触下限），assess 里 actual 的 attacker 读的是 control=12——它符合字段定义「100 × 关键环节供给份额」（全球经苏伊士的贸易约占 12%），并非占位值。旧版 notes 写「power 35 只是占位导致冲击强度偏弱」是错的：把 35 改成任何数都不会改变任何节点损失。受害者损害 3%—5% 与史实「欧盟 GDP 影响 0.1—0.2 个百分点」量级不同，是因为 damage_pct 是实力折损（资产乘数与波动放大后），两者不可直比。本卡在案例区分力审计中判为「无信息」属预期结果：各国损害都落在同一条噪声带内，排序不构成对传导机制的检验——这是案例属性，不是待修的缺陷。

出处：IMF PortWatch 苏伊士运河通行量 2023—2024；Drewry World Container Index 2024Q1；Suez Canal Authority 收入公告 2024

### 2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机（2023年3月—2023年5月）

- 震中：硅谷银行 (SVB · 久期错配挤兑源)
- 时间尺度：每步 30 天（5 步 ≈ 150 天）
- 情景：2023 年 3 月硅谷银行因久期错配与储户集中度过高在 48 小时内遭 420 亿美元挤兑倒闭，连锁冲击同样高未保储户占比的第一共和银行与签名银行；将大比例运营现金存放在 SVB 的科创与稳定币发行方（Roku、Circle）短期流动受阻；摩根大通与美国银行则迎来避险存款与优质客户大举回流。
- 史实受损排序：第一共和银行 (高未保存款连锁倒闭) > 签名银行 (Signature · 同步挤兑被接管) > Circle / USDC (33 亿美元储备滞留短暂脱锚) > Roku (26% 现金存于 SVB 短期承压) > Roblox (仅 5% 现金敞口 · 温和受扰)
- 史实受益方：摩根大通 (JPMorgan · 避险存款回流并收购第一共和)

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.93 | 0.33–1.00 | 0.92 | — | 第一共和银行 (高未保存款连锁倒闭) > Roku (26% 现金存于 SVB 短期承压) | 方向命中 |
| 经济公式（PHSL·量纲化） | 0.94 | 0.67–1.00 | 0.97 | — | 第一共和银行 (高未保存款连锁倒闭) > 签名银行 (Signature · 同步挤兑被接管) | 方向命中 |
| 期望值传导（去随机） | 1.00 | 1.00–1.00 | 1.00 | — | 第一共和银行 (高未保存款连锁倒闭) > 签名银行 (Signature · 同步挤兑被接管) > Circle / USDC (33 亿美元储备滞留短暂脱锚) | 方向命中 |
| SIR 仓室传播 | 1.00 | 1.00–1.00 | 1.00 | — | 第一共和银行 (高未保存款连锁倒闭) > 签名银行 (Signature · 同步挤兑被接管) > Circle / USDC (33 亿美元储备滞留短暂脱锚) | 方向命中 |
| 阈值级联（Watts） | 1.00 | 1.00–1.00 | 1.00 | — | 第一共和银行 (高未保存款连锁倒闭) > 签名银行 (Signature · 同步挤兑被接管) > Circle / USDC (33 亿美元储备滞留短暂脱锚) | 方向命中 |

依据：签名银行（2023-03-12）与第一共和银行（2023-05-01）相继被 FDIC 接管清零股东权益；Circle 虽获联邦兜底但 USDC 一度脱锚 13% 且市值持续流失；Roku 26% 现金一度冻结但随后全额解冻；Roblox 仅 5% 敞口几乎无实质经营中断；摩根大通成为存款回流与收购第一共和的最大受益者。

备注：企业与金融中介流动性挤兑历史锚点，检验高未保资金集中度 + 高杠杆下的 30 天现金跑道穿仓机制。

出处：Federal Reserve Review of the Federal Reserve's Supervision and Regulation of Silicon Valley Bank (Apr 2023)；FDIC Failure Reports (SVB / Signature Bank / First Republic Bank, 2023)；Roku / Circle / Roblox / JPMorgan Chase 2023 8-K 与季报现金敞口披露

### 2023—2024 巴拿马运河干旱限行（2023年6月—2024年9月）

- 震中：巴拿马
- 时间尺度：每步 60 天（6 步 ≈ 360 天）
- 情景：厄尔尼诺导致加通湖水位降至历史低位，巴拿马运河管理局逐月削减日通行名额（由常态 36 艘降至约 24 艘以下），并上调吃水限制与预约费用，美东—亚洲与南美西岸航线运费上涨，部分货量改走苏伊士或美国陆桥。
- 史实受损排序：巴拿马 > 智利 > 秘鲁 > 美国 > 中国
- ⚠ **稳定性 50%**：判断值偏三成，前三名就会换人。下表「模型前三」只能当候选看待；稳定出现的候选是：秘鲁(100%)、美国(100%)、墨西哥(60%)
- 史实受益方：墨西哥

| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| 固定概率级联（朴素基线） | 0.62 | 0.33–0.67 | 0.67 | — | 智利 > 中国 > 秘鲁 | 部分命中 |
| 经济公式（PHSL·量纲化） | 0.30 | 0.00–0.67 | 0.63 | — | 秘鲁 > 中国 | 未命中 |
| 期望值传导（去随机） | 0.67 | 0.67–0.67 | 0.70 | — | 美国 > 智利 > 秘鲁 | 方向命中 |
| SIR 仓室传播 | 0.67 | 0.67–0.67 | 0.71 | — | 智利 > 中国 > 秘鲁 | 方向命中 |
| 阈值级联（Watts） | 0.67 | 0.67–0.67 | 0.71 | — | 智利 > 中国 > 秘鲁 | 方向命中 |

依据：巴拿马运河收入直接受损；智利、秘鲁的矿产与农产品出口高度依赖该航线，绕行成本上升最快；美国与中国货量可分流，受损相对轻。

备注：【draft 骨架，2026-12-04 生成】结构与字段合法，数值全部为待核判断值。签核（status: verified）前必须：① 逐项把 calibration.judgment 里的字段查到出处并移入 sourced；② 补 ground_truth 的史料锚点；③ 确认 price_shock.multiple 的 caliber 与史料口径一致。在此之前本卡不能进沙盘、不参与回测、不进同构参照库。

出处：Panama Canal Authority (ACP) 2023—2024 通行调整公告；UNCTAD Review of Maritime Transport 2024；IMF PortWatch 巴拿马运河通行量 2023—2024

## 五、幅度校准

### 1973 第一次石油危机

口径：**占 GDP 的损失**（`magnitude_kind = gdp`）

史料数实际测的是：工业生产指数同比降幅（产出降幅，**与模型的贸易条件口径不同**，仅量级相近）

史料依据：1974 年工业生产指数同比降幅（%，取绝对值；年度口径，置信度中等）：日本 -4.0、美国 -4.4、西德 -1.5，据 OECD Economic Outlook 1974—1975。 **口径警告（2026-11-13）**：这是**产出**降幅，不是贸易条件损失，而模型的 gdp 口径按定义是 `进口账单占 GDP × (价格倍数 − 1)`。第一次石油危机之所以「对得上」，是两组数在量级上恰好重合 （油价四倍 ⇒ 3 × 进口账单占比 ≈ 3%–4%，1974 年的 IP 降幅也正好是 3%–4%），**不是口径一致**。 判据：美国这一锚点 4.4 已略高于本口径的结构上限 1.3% × 3 = 3.9%（`reports/backtest.md` §五 会自动标出）。 正确做法与 1979 卡相同——改用「石油进口账单增量 ÷ GDP」。该项待办，见轮次报告 §21.7。

价格倍数口径：**峰价（冲击期内最高价）**（`price_shock.caliber = peak`）

模型：**与本口径无关** —— 五个传导模型在这一列上读数相同（最大差 0.0pp）。以下数字以参考模型 经济公式（PHSL·量纲化） 呈现，换成任何一个模型都是同一个数（原因见下）。

占比口径：`commodity_import_share` 算的是「石油及成品油进口账单」；本口径上限 = 占比 ×（账单倍数 − 1），账单倍数 = m^(1+ε)。口径不同的案例之间，上限不可直接比较。

| 实体 | 模型% | 史料% | 倍数 | 本口径上限% |
| --- | --- | --- | --- | --- |
| 日本 | 3.6 | 4.0 | 0.9× | 3.6 |
| 美国 | 3.4 | 4.4 | 0.8× | 3.4 |
| 西德 | 2.1 | 1.5 | 1.4× | 2.1 |

> **有 2 个锚点超出本口径的结构上限**（日本 史料 4.0% > 上限 3.6%；美国 史料 4.4% > 上限 3.4%）。本卡占比口径为「石油及成品油进口账单」。超出说明至少有一处不成立：要么史料不是同一口径（如产出降幅 vs 贸易条件损失），要么该节点的占比填低了。**比值此时不含模型质量信息**，不能据此判断模型偏高或偏低。

> **本案例的模型读数完全由卡片输入决定**：`损失 = commodity_import_share × (m^(1+ε) − 1)`，其中 `m = 4`、`ε = -0.08` 都是外部给定，逐节点吻合（误差 ≤0.2pp）——级联、替代、分配机制都没有参与。所以这一列检验的是**「占比 × 倍数」这组输入与史料是否自洽**，不是传导模型的精度。本库排序那一栏（overlap / ρ）才经过级联。

> 而倍数是**峰价（冲击期内最高价）**口径，史料锚是年度已实现账单——两者不是同一个量纲。峰价乘常数容量的年度账单得到的是**压力上限**，比值天然偏高，差额里「峰价 vs 年均」与「进口量有没有减」两件事无法从账单一个数里拆开（账单 = 单价 × 数量，只有一个观测）。把比值读成「模型高估 30%」会得出错误的修正方向。

### 1979 第二次石油危机

口径：**占 GDP 的损失**（`magnitude_kind = gdp`）

史料数实际测的是：石油进口账单增量 ÷ 1980 年 GDP（贸易条件口径，与模型的 tot_loss 同一量纲）

史料依据：**2026-11-13 重做，换成贸易条件口径。**石油及成品油进口账单增量（%）÷ 1980 年名义 GDP： 美国 41.8→77.6（+35.8 ÷ 2857 = 1.25）、日本 25.7→58.1（+32.4 ÷ 1129 = 2.87）、德国 16.1→35.2（+19.1 ÷ 857 = 2.23）、法国 13.2→30.8（+17.6 ÷ 695 = 2.53）、意大利 12.1→25.2（+13.1 ÷ 480 = 2.73）。 账单值为美国商务部《International Economic Indicators》"Imports of Petroleum and Products"（十亿美元）， 1978 为冲击前基年、1980 为峰年；GDP 为 IMF WEO 当年价美元。 **这一版替换掉原先的「1980 年工业生产指数同比降幅」（英 6.8 / 美 3.5 / 意 1.8）**，三条理由都成立才撤： （一）口径不符：模型的 gdp 口径按定义是 `进口账单占 GDP × (价格倍数 − 1)`，本卡各国占比 1.5%–2.5%， 乘 1.5 后上限 2.2%–3.8%。英国那 6.8% 在该口径里**结构上无法表达**——要产出它得把占比填到 4.5%， 是实际值的四倍。所以上一轮记的 0.3× 是口径错配，不是模型偏弱。（二）归因不成立：1980 年英国制造业跌 13.5%—17%，主因是 1979-11 最低贷款利率升至 17%、英镑实际升值 30%—40%（Kaldor 1984；FRBSF 1981； Buiter & Miller 1981；Congdon），不是能源成本。（三）机制方向相反：英国 1980 年已基本实现石油自给 （1979 年产 1.5–1.6 百万桶/日、消费 1.9 百万桶/日，见 Hansard 1979-12-11；英格兰银行行长 1980 年演讲： 「到 1979-80 第二轮涨价时，我国贸易账户受影响相对很小」），毛账单增量仅占 GDP 0.91%，故撤出幅度锚点。 **`commodity_import_share` 同日重填**（原 0.011–0.018 系统性偏低）：改为「1978 年石油进口账单 ÷ 1980 年 GDP」 ＝ 美 1.46 / 日 2.28 / 德 1.88 / 法 1.90 / 意 2.52 / 英 1.44（%）——用 1980 年 GDP 作分母，是为了与上面 幅度锚的同年 GDP 口径一致。原值对应的其实是更小的口径（美 1.8 恰好等于 1.78，其余四国低 37%–61%）， 这正是上一轮比值散在 0.7× 与 2.2× 两端的原因；重填后散度从 3.0 倍收到 1.6 倍。 **残留偏差（已知、不修）**：模型算的是〔冲击前账单 × 现货原油价倍数 2.5，经短边弹性修正〕的损失， 而这里锚的是**已实现**的账单增量（当年的量减与长约价滞后已经算在里面），前者仍大于后者。 2026-11-13 已给通道补上数量响应（常数弹性，ε=−0.08，文献锚定）：五个比值由 1.1×–1.8× 收到 **1.0×–1.5×**， 日本/法国正好 1.0×、西德 1.1×、意大利 1.2×，**只剩美国 1.5×**。 美国这一处是 caliber 缺口而非模型缺口：它的进口量降幅最大（约 18%，而 ε=−0.08 只给出 12%）， 进口单价涨幅又最小（已实现账单只涨 1.86 倍）。要把比值压到 1.0× 需要 ε=−0.32，是文献值的四倍—— 所以不修，只记。见轮次报告 §28.5。 **趋势项未修**：`price_shock.multiple` 仍取现货原油价倍数（2.5），而本通道乘的是进口账单——各国已实现账单 只涨 1.9–2.3 倍（美 1.86 / 日 2.26 / 德 2.19 / 法 2.33 / 意 2.08）。见轮次报告 §22.4。

价格倍数口径：**峰价（冲击期内最高价）**（`price_shock.caliber = peak`）

模型：**与本口径无关** —— 五个传导模型在这一列上读数相同（最大差 0.0pp）。以下数字以参考模型 经济公式（PHSL·量纲化） 呈现，换成任何一个模型都是同一个数（原因见下）。

占比口径：`commodity_import_share` 算的是「石油及成品油进口账单」；本口径上限 = 占比 ×（账单倍数 − 1），账单倍数 = m^(1+ε)。口径不同的案例之间，上限不可直接比较。

| 实体 | 模型% | 史料% | 倍数 | 本口径上限% |
| --- | --- | --- | --- | --- |
| 美国 | 1.9 | 1.2 | 1.5× | 1.9 |
| 日本 | 3.0 | 2.9 | 1.0× | 3.0 |
| 西德 | 2.5 | 2.2 | 1.1× | 2.5 |
| 法国 | 2.5 | 2.5 | 1.0× | 2.5 |
| 意大利 | 3.3 | 2.7 | 1.2× | 3.3 |

> **本案例的模型读数完全由卡片输入决定**：`损失 = commodity_import_share × (m^(1+ε) − 1)`，其中 `m = 2.5`、`ε = -0.08` 都是外部给定，逐节点吻合（误差 ≤0.2pp）——级联、替代、分配机制都没有参与。所以这一列检验的是**「占比 × 倍数」这组输入与史料是否自洽**，不是传导模型的精度。本库排序那一栏（overlap / ρ）才经过级联。

> 而倍数是**峰价（冲击期内最高价）**口径，史料锚是年度已实现账单——两者不是同一个量纲。峰价乘常数容量的年度账单得到的是**压力上限**，比值天然偏高，差额里「峰价 vs 年均」与「进口量有没有减」两件事无法从账单一个数里拆开（账单 = 单价 × 数量，只有一个观测）。把比值读成「模型高估 30%」会得出错误的修正方向。

### 2022 欧洲能源危机

口径：**占 GDP 的损失**（`magnitude_kind = gdp`）

史料数实际测的是：能源进口账单增量 ÷ GDP（贸易条件口径，与模型的 tot_loss 同一量纲）

史料依据：能源进口账单增量占 GDP 的比重（%，与模型的贸易条件损失同口径，置信度中等）：德国约 2.5、意大利约 3.0、波兰约 3.5。2022 年欧洲工业总产出降幅很小（服务业对冲、财政补贴），用 IP 会严重低估能源冲击。

价格倍数口径：**年均价**（`price_shock.caliber = annual_avg`）

模型：**与本口径无关** —— 五个传导模型在这一列上读数相同（最大差 0.0pp）。以下数字以参考模型 经济公式（PHSL·量纲化） 呈现，换成任何一个模型都是同一个数（原因见下）。

占比口径：本卡**未统一**——各国的 `commodity_import_share` 来自不同来源，不属于同一个账单口径。下表「本口径上限」一列因此只能当量级参考，不能用来判定某个锚点是否越界。

| 实体 | 模型% | 史料% | 倍数 | 本口径上限% |
| --- | --- | --- | --- | --- |
| 德国 | 2.6 | 2.5 | 1.0× | 2.6 |
| 意大利 | 2.3 | 3.0 | 0.8× | 2.3 |
| 波兰 | 2.8 | 3.5 | 0.8× | 2.8 |

> **有 2 个锚点超出本口径的结构上限**（意大利 史料 3.0% > 上限 2.3%；波兰 史料 3.5% > 上限 2.8%）。**这一处不可判读**：本卡的 `share_caliber` 标的是 `unstated_estimate`，即各国占比来自不同来源、不属于同一个账单口径，因此无法区分「占比填低」与「史料锚的口径更宽」——两者处置方向相反（重填输入 vs 换锚点）。**比值此时不含模型质量信息**；要往下判，先补口径。

> **本案例的模型读数完全由卡片输入决定**：`损失 = commodity_import_share × (m^(1+ε) − 1)`，其中 `m = 3`、`ε = -0.08` 都是外部给定，逐节点吻合（误差 ≤0.2pp）——级联、替代、分配机制都没有参与。所以这一列检验的是**「占比 × 倍数」这组输入与史料是否自洽**，不是传导模型的精度。本库排序那一栏（overlap / ρ）才经过级联。

- **1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿）**：无幅度锚点 —— 只判方向：19 世纪初无统一分职业失业率年鉴，史料为周薪序列与议会听证记录。
- **1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋**：无幅度锚点 —— 只判方向：本卡验证全面高关税下的单一市场依赖脆弱性与报复性需求回流。
- **1967—1975 苏伊士运河关闭（八年）**：无幅度锚点 —— 只判方向：史料是航程与运费，不是各国产出损失。
- **1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化**：无幅度锚点 —— 只判方向：重点检验「高技能升维（REL_TELLER）能否显著拉开与纯机械任务岗（CASH_CLERK）的受损差距」。
- **1972 苏联大规模购粮（小麦价格翻倍）**：无幅度锚点 —— 只判方向：史料给出的是价格指数与采购量，不是各国产出损失。
- **1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员**：无幅度锚点 —— 只判方向：用于验证「标准化白领一跳腰斩 + 高阶分析决策岗逆势扩容」的经典两极分化结构。
- **1980 美国对苏粮食禁运（规则制定方与本国农场同时受损）**：无幅度锚点 —— 只判方向：史实是禁运、订单转移与农场补偿，不是各国 GDP 损失。
- **1984—1988 两伊「油轮战」（波斯湾航运风险）**：无幅度锚点 —— 只判方向：史料是战争险费率与护航记录，不是各国产出损失。
- **1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起）**：无幅度锚点 —— 只判方向：本卡为中美 AI 与半导体竞争提供最经典的历史产业转移镜像。
- **1988 美国大旱（粮食价格冲击）**：无幅度锚点 —— 只判方向：史料是美国产量与价格，不是各国产出损失。
- **1990 海湾战争油价冲击（伊拉克入侵科威特）**：无幅度锚点 —— 只判方向：史料是原油价格与产量，不是各国 GDP 损失。
- **1995—1996 全球谷物价格冲高**：无幅度锚点 —— 只判方向：史料是价格与库存，不是各国产出损失。
- **1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑）**：无幅度锚点 —— 只判方向：本卡验证外币短债错配 + 薄外储挤兑 + 储备货币免疫与双向需求回流的相对排序。
- **1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池**：无幅度锚点 —— 只判方向：完整刻画「一跳直替 → 二跳商办空置 → 三跳零工池拥挤」的多跳就业极化链条。
- **1999 台湾集集地震（全球电子供应链断点）**：无幅度锚点 —— 只判方向：史料是产能停摆与内存现货价，不是整机厂损益。
- **2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单）**：无幅度锚点 —— 只判方向：本卡验证豁免条款如何把关税红利直接导向第三方承接国。
- **2004 萨班斯 404 内控合规首年（合规固定成本按营收摊）**：无幅度锚点 —— 企业不披露 404 支出与其营收的对应关系，公开数据只有分组均值；
拿分组均值反推个体占比会带后见之明，因此本卡只给排序、不给幅度。

- **2005 卡特里娜飓风（墨西哥湾油气停产）**：无幅度锚点 —— 只判方向：史料是原油与汽油价格，不是各国产出损失。
- **2007—2008 全球粮食价格危机（出口禁令叠加）**：无幅度锚点 —— 只判方向：史料给的是价格指数与政策反应，不是各国产出损失。
- **2008 雷曼破产与全球汽车制造业信贷冻结**：无幅度锚点 —— 非价格型企业信贷挤兑案例只验证受损与破产排序（方向），不声明营收/利润绝对跌幅锚点（分配层受杠杆放大，非财务报表净利降幅）。
- **2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147）**：无幅度锚点 —— 不设幅度：2008 下半年起全球金融危机与油价冲击同时发作，
各国产出损失无法在「油价」与「金融条件」之间归因；任何单一口径的幅度锚点都会是混合量。
本卡只判方向与排序。

- **2010—2013 中国稀土出口限制**：无幅度锚点 —— 只判方向：史料是配额、价格与 WTO 裁决，不是各国产出损失。
- **2010 多德-弗兰克法案（社区银行合规成本）**：无幅度锚点 —— 只判方向：史料是法案条文与行业整合统计，不含单家损益。
- **2010 冰岛火山灰（欧洲空运中断）**：无幅度锚点 —— 只判方向：史料是航班取消量与行业损失估算，不含单家损益。
- **2010 REACH 首个注册截止期（无数据即无市场）**：无幅度锚点 —— 企业不披露注册支出与欧盟营收的拆分；卷宗数只能证明「有多少物质注册了」，
不能证明「某个企业损失了多少收入」。因此只给排序，不给幅度。

- **2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打）**：无幅度锚点 —— 不设幅度：粮价上涨的部分被面包补贴与汇率政策吸收，且与 2011 年该地区的
政治动荡同期，产出损失无法在「粮价」与「政治冲击」之间归因。
本卡只判方向与排序。

- **2011 美国杜宾修正案（借记卡交换费上限）**：无幅度锚点 —— 银行不单独披露借记交换费收入，只有美联储的行业汇总与分组均值；
用汇总反推个体占比会带后见之明，因此只给排序、不给幅度。

- **2011 泰国洪灾硬盘断供**：无幅度锚点 —— 供应链型冲击不报幅度：曾用 PC 出货降幅（惠普 -8、戴尔 -10、联想 -3）对账，模型给 40%，相差 4—6 倍。原因是分配层折损（谁先断货）与产出损失（少了多少货）不是同一个量，倍数不具解释力，故撤回该锚点，本案例只判方向。
- **2011 日本地震供应链中断**：无幅度锚点 —— 企业层面缺乏同口径的产出损失数据：2011 年通用与大众销量均为正增长，与「受损排序」中的位置冲突，说明该案例的 ground_truth 需要复核，在复核完成前不设幅度锚点，避免用一个可疑的数去校准模型。
- **2012 德国 EEG 补贴下调（光伏参与权重新定价）**：无幅度锚点 —— 只判方向：史料给出的是补贴费率与装机量，不是企业利润表。
- **2012 伊朗 SWIFT 排除与欧美石油金融次级制裁**：无幅度锚点 —— 只判方向：本卡验证次级 SWIFT 清算冻结与替代产油国承接结构。
- **2012—2014 日本 FIT 上网电价下调**：无幅度锚点 —— 只判方向：史料是收购价表与认证量，不是企业损益。
- **2012 西班牙光伏补贴暂停与追溯削减**：无幅度锚点 —— 只判方向：史料是法规条文与费率参数，不是企业损益表。
- **2012 美国中西部干旱（玉米大豆减产）**：无幅度锚点 —— 只判方向：涨幅为年均口径，与各国实际进口单价不可直比。
- **2013—2019 巴塞尔 III 资本与流动性要求**：无幅度锚点 —— 只判方向：史料是资本充足率要求与行业整合统计，不含单家损益。
- **2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价）**：无幅度锚点 —— 准入/限价型冲击不报幅度（路线 A：只有价格冲击型才提供可对账幅度）。
且各节点「对欧营收占比」没有统一披露口径——英利只披露分区出货占比，
尚德重整后不再披露——拿经营结果反推占比会带上后见之明。

- **2013 西班牙「太阳能税」（自发自用收费）**：无幅度锚点 —— 只判方向：史料是法规条款与自用登记量，不是企业损益。
- **2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场）**：无幅度锚点 —— 禁令关闭的是市场准入，不消耗库存、也不改变进口价格指数——本模型在这类冲击上
没有可对账的幅度出口（与 2018 贸易战卡同一机制缺口）。本卡只判排序。

- **2018—2019 中国对美出口报复（美国农场与出口商受害）**：无幅度锚点 —— 只判方向：史实是关税清单、美国对华农产品出口下滑与巴西份额上升，不是各国 GDP 损失。
- **2018 GDPR 生效（同意与数据合规重塑在线广告）**：无幅度锚点 —— 企业不披露 GDPR 合规预算与欧盟区营收的拆分；「关站」是退出而不是收入损失，
无法折算成百分比。因此只给排序、不给幅度。

- **2017—2018 乐视与金立资金链断裂波及手机供应链**：无幅度锚点 —— 手机供应链坏账传导只验证受损梯队方向与受益份额迁移，不声明具体坏账占营收绝对比例锚点。
- **2018 美国退出伊核协议与原油二级制裁重启（2026 美伊解禁镜像史料）**：无幅度锚点 —— 只判方向：本卡为 2026 美伊解禁情景提供直接正反历史镜像锚点。
- **2018 MiFID II（欧盟金融工具市场指令二）**：无幅度锚点 —— 只判方向：史料是指令条文与行业研究供给统计，不含单家损益。
- **2018 中美贸易战**：无幅度锚点 —— 关税率冲击不报幅度：史料有估计（中国 GDP -0.5、美国 -0.2），但模型在无价格通道时输出为 0，无法对账。这不是数据缺失，是机制缺口（关税不消耗库存、不改变进口价格指数）。
- **2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配）**：无幅度锚点 —— 只判方向：本卡验证外币债资产负债表错配、储备货币区免疫与欧土双向需求回流。
- **2018—2019 美国 301 关税下的消费电子与制造企业出海迁移**：无幅度锚点 —— 301 关税按企业市场准入通道建图，读数为相对结构脆弱度排序，不直接锚定单家企业财报营收跌幅。
- **2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单）**：无幅度锚点 —— 只判方向：本卡补齐 tariff 工具池至 5 例并验证盟友误伤与报复回流。
- **2018 美国洗衣机保障措施（配额 + 累进关税）**：无幅度锚点 —— 关税/配额不消耗库存、不改变进口价格指数，模型在这类冲击上没有可对账的幅度出口
（2018 贸易战卡已登记同一机制缺口）。本卡只判排序。

- **2019—2020 波音 737 MAX 全球停飞与航空供应链停产**：无幅度锚点 —— 单一机型停产属非价格型物理停线冲击，仅验证上下游受损相对顺序与空客转单受益方向，不声明财报净利跌幅锚点。
- **2019 中国 4+7 带量采购（中标权即准入，份额在标内重排）**：无幅度锚点 —— 准入型冲击不报幅度（路线 A：只有价格冲击型才提供可对账幅度）。
而且本卡各节点「集采品种占营收比例」没有统一披露口径：信立泰只披露「泰嘉占七成左右」，
石药从未单独披露集采品种营收，中生按板块（肝病）披露。用净利同比反推占比会带上后见之明。

- **2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流）**：无幅度锚点 —— 只判方向：本卡作为 2022 芯片管制与 2026 BIS 算力规则的直接前传，验证双向芯片需求回流。
- **2019 日韩半导体材料管制**：无幅度锚点 —— 出口管制型冲击不报幅度：史料估计韩国 GDP -0.4，但模型输出为 0，原因同关税——管制阻断的是供给许可，不产生贸易条件损失。
- **2020—2021 汽车芯片断供**：无幅度锚点 —— 只判方向：史料是交期与减产台数，不是企业损益。
- **2020 中澳大麦、煤炭与葡萄酒贸易限制（市场多元化与全球货流再平衡）**：无幅度锚点 —— 只判方向：本卡验证大宗商品在买方池可替代条件下的「全球货流再平衡」规律。
- **2020 华为海思断供台积电代工（企业级科技脱钩危机）**：无幅度锚点 —— 实体清单代工断供属企业级准入与技术脱钩，仅检验受害梯队与竞争对手转单方向，不声明单家公司财报营收跌幅锚点。
- **2021 中国可再生能源补贴退坡与平价上网**：无幅度锚点 —— 只判方向：史料是电价政策与装机量，不是企业损益。
- **2021 全球芯片荒**：无幅度锚点 —— 供应链型冲击不报幅度：曾用 2021 交付量同比（通用 -13、大众 -4.5）对账，模型给 40—49%，相差 4—5 倍，原因同上（分配层 ≠ 产出层）。故撤回锚点，只判方向。
- **2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌**：无幅度锚点 —— 跨境小包免税取消属准入叠加合规洗牌，仅检验直邮 vs 品牌本土仓的受损排序与 FBA/海外仓受益方向。
- **2021 恒大商票违约与地产供应链账期挤兑**：无幅度锚点 —— 商票坏账挤兑属现金流与信用冲击，模型读数仅作相对脆弱度排序检验，不与企业单年归母净利润跌幅直接对账。
- **2021 全球天然气短缺（LNG 争夺）**：无幅度锚点 —— 只判方向：TTF 是批发价，与各国终端账单口径不同。
- **2021 欧菲光移出苹果供应链（单一超大客户砍单危机）**：无幅度锚点 —— 单一大客户砍单属非价格型订单中断，仅检验受害梯队与转单受益方向，不声明绝对营收跌幅锚点。
- **2021 长赐号搁浅堵塞苏伊士运河**：无幅度锚点 —— 只判方向：可观测的是通行量与船期，不是产出损失；五天窗口不足以形成年度账单口径。
- **2022 欧洲高气价下高耗能化工与电解铝企业减产外迁**：无幅度锚点 —— 企业级能源要素成本倒挂与产能关停按物理断链口径建图，仅验证行业减产洗牌排序与海外低成本受益方向。
- **2022—2023 美联储激进加息与新兴市场主权债务紧缩**：无幅度锚点 —— 只判方向：本卡验证美联储加息周期对薄外储外币债前沿市场的梯度挤兑。
- **2022 全球化肥短缺（天然气→合成氨断链）**：无幅度锚点 —— 只判方向：史料是化肥价格指数与产量，不是企业损益。
- **2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡）**：无幅度锚点 —— 只判方向：史料是补贴条款与行业订单，不是企业损益。
- **2022 密西西比河水位下降（内河航运中断）**：无幅度锚点 —— 只判方向：史料是驳船运价与装船量，不是产出损失。
- **2022 俄罗斯 SWIFT 排除与外储冻结（次级清算制裁与摇摆转口）**：无幅度锚点 —— 只判方向：本卡验证大规模 SWIFT 排除下的直接封锁效应与第三方摇摆枢纽替代承接。
- **2022 乌克兰粮食出口受阻（黑海走廊）**：无幅度锚点 —— 只判方向：史料是国际报价与港口通行量，不是各国产出损失。
- **2022 美国对华先进芯片出口管制**：无幅度锚点 —— 只判方向：史料是管制条文与企业营收结构，不是产出损失。
- **2023 加州净计量 3.0（户用光伏参与权重新定价）**：无幅度锚点 —— 缺「加州户用营收占比」的公开拆分，也因此不能把 burden 校到观测值。
- **2023 红海航运中断**：无幅度锚点 —— 可观测的是「通行量与运价」，不是「产出损失」：苏伊士通行量下降约 50%、运价指数翻倍，但欧盟 GDP 影响在 0.1—0.2 个百分点量级，已接近统计噪声。该案例只判方向、不判幅度。
- **2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机**：无幅度锚点 —— 银行挤兑流动性危机经 FDIC 紧急兜底阻断了科创企业实际存款清零，模型仅检验挤兑与敞口相对排序，不声明单家企业亏损幅度。
- **2023—2024 巴拿马运河干旱限行**：无幅度锚点 —— 只判方向：可观测的是通行名额与运费，不是各国产出损失。

**幅度结论**：在 7 个口径内锚点上，模型折损约为史料的 1.1 倍（中位数）。它衡量的是**输入偏差**，不是模型对幅度的拟合能力（原因见下）。

> **但这个中位数不是传导精度。** 上面 3 个案例的读数全部由外部给定输入决定（`占比 × (m^(1+ε) − 1)`，见各案例的披露句），级联与分配机制在 gdp 口径里没有参与。它衡量的是**「卡片占比 × 价格倍数」这组输入与史料差多少**——真去按这个倍数调 `severity_scale`，调的是一个不进这个算式的参数。

> 另有 4 个锚点超出本口径的结构上限，**未计入上面的中位数**。这些比值由卡片的 `commodity_import_share` 决定，不由模型决定——把它们平均进来，等于让填错的输入去回答「模型准不准」。

**跨案例汇总**（以「均值第一」的模型为样本——§12.1 已证它与其余模型不可区分，换同档另一个模型数字会变）：

| 案例 | 史料数实际测的是 | 案例节点中位数（含超上限锚点） |
| --- | --- | --- |
| 1973 第一次石油危机 | 工业生产指数同比降幅（产出降幅，**与模型的贸易条件口径不同**，仅量级相近） | 0.9× |
| 1979 第二次石油危机 | 石油进口账单增量 ÷ 1980 年 GDP（贸易条件口径，与模型的 tot_loss 同一量纲） | 1.1× |
| 2022 欧洲能源危机 | 能源进口账单增量 ÷ GDP（贸易条件口径，与模型的 tot_loss 同一量纲） | 0.8× |

> 这一列**与上面的结论不是同一个池**：上面只数口径内锚点，这一列把超上限的也算进来，所以两者不可直接对照。想看干净的读数，请回到各案例的表，按「本口径上限」一列自己筛。

> **口径不止一种，别把这些倍数直接平均。**「产出降幅」与「贸易条件损失」是两个量，在第一次石油危机里恰好大小相近（油价四倍 ⇒ 3 × 进口占比 ≈ 3%–4%，当年的 IP 降幅也正好 3%–4%），换一次冲击就会分开。跨口径的中位数会把这种差别抹平。

## 六、受益方识别

只统计史实给出了受益方的案例。收益有两条通道：**份额转移**（替代边）与**稀缺租金**（替代边 rent + 震中延迟获益），因此产油国这类只涨价、不抢单的受益方也能被表达。

> 下表以「均值第一」的模型为样本（期望值传导（去随机））。§12.1 已证第一档内不可区分，**换同档另一个模型，本表数字会变**——所以这些命中率是「某个模型能做到什么」，不是「最好的模型能做到什么」。

| 案例 | 命中率 | 模型判定受益方 |
| --- | --- | --- |
| 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿） | 1.00 | 蒸汽机械维护技师、工厂技工与棉纺资本（结构受益方） |
| 1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋 | 1.00 | 澳大利亚（帝国特惠承接方） |
| 1967—1975 苏伊士运河关闭（八年） | 1.00 | 南非 |
| 1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化 | 1.00 | ATM 硬件运维工程师与零售财富顾问（结构受益方） |
| 1972 苏联大规模购粮（小麦价格翻倍） | 0.67 | 阿根廷、澳大利亚、加拿大、美国 |
| 1973 第一次石油危机 | 0.33 | 沙特阿拉伯、科威特、利比亚、阿拉伯联合酋长国、伊拉克、伊朗、苏联 |
| 1979 第二次石油危机 | 1.00 | 沙特阿拉伯、伊朗 |
| 1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员 | 1.00 | 高级财务分析师、管理会计与商业建模顾问（结构受益方） |
| 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | 1.00 | 韩国（三星/现代 DRAM 替代崛起方）、中国台湾（晶圆代工模式承接方） |
| 1988 美国大旱（粮食价格冲击） | 1.00 | 巴西 |
| 1990 海湾战争油价冲击（伊拉克入侵科威特） | 1.00 | 沙特阿拉伯、挪威 |
| 1995—1996 全球谷物价格冲高 | 1.00 | 澳大利亚、阿根廷 |
| 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑） | 1.00 | 新加坡（区域避险金融枢纽） |
| 1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池 | 1.00 | 云计算架构、自动化仓储与数据中心运维（结构受益方） |
| 1999 台湾集集地震（全球电子供应链断点） | 1.00 | 韩国内存厂（聚合）、其它地区晶圆代工（聚合） |
| 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单） | 1.00 | 加拿大（NAFTA 豁免核心承接方）、墨西哥（NAFTA 豁免承接方） |
| 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊） | 1.00 | 四大会计师事务所（404 鉴证承接方）、私有化与退市承接方（PE / 并购基金）、内控咨询与 GRC 软件商 |
| 2005 卡特里娜飓风（墨西哥湾油气停产） | 1.00 | 沙特阿拉伯 |
| 2007—2008 全球粮食价格危机（出口禁令叠加） | 1.00 | 泰国、巴西、美国 |
| 2008 雷曼破产与全球汽车制造业信贷冻结 | 1.00 | 丰田汽车 (Toyota · 低杠杆厚现金稳健抗压)、摩根大通 (JPMorgan · 强流动性逆势收购) |
| 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | 1.00 | 沙特阿拉伯（欧佩克闲置产能持有方）、挪威、俄罗斯 |
| 2010 多德-弗兰克法案（社区银行合规成本） | 1.00 | 大型银行（聚合）、合规系统供应商（聚合） |
| 2010 冰岛火山灰（欧洲空运中断） | 1.00 | 海运与陆运承运方（聚合） |
| 2010 REACH 首个注册截止期（无数据即无市场） | 1.00 | 唯一代表与 SIEF/联合体服务商、检测与合同研究机构（SGS/Eurofins/Intertek）、欧盟大型化工企业（巴斯夫/陶氏/赢创等欧洲业务） |
| 2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打） | 1.00 | 美国（承接缺口的主要出口国）、澳大利亚（替代出口国）、加拿大（减产，承接能力有限） |
| 2011 美国杜宾修正案（借记卡交换费上限） | 1.00 | 豁免机构（社区银行与信用社，资产 <100 亿美元）、大型零售商（Walmart / Target / Home Depot / Kroger）、新兴 PIN 借记网络与收单机构 |
| 2011 泰国洪灾硬盘断供 | 1.00 | 希捷 |
| 2012 德国 EEG 补贴下调（光伏参与权重新定价） | 0.50 | 传统电力公司（聚合） |
| 2012 伊朗 SWIFT 排除与欧美石油金融次级制裁 | 1.00 | 沙特阿拉伯（主力替代产油国）、伊拉克（重质油替代增量方） |
| 2012—2014 日本 FIT 上网电价下调 | 1.00 | 传统电力公司（聚合） |
| 2012 西班牙光伏补贴暂停与追溯削减 | 1.00 | 传统电力公司（聚合） |
| 2012 美国中西部干旱（玉米大豆减产） | 1.00 | 阿根廷、巴西 |
| 2013—2019 巴塞尔 III 资本与流动性要求 | 1.00 | 大型银行（聚合）、合规与风险系统供应商（聚合） |
| 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价） | 0.33 | 英利绿色能源（2012—2013 出货第一）、天合光能（组件与电站）、晶科能源（组件，2013 转盈）、SolarWorld（欧洲组件厂） |
| 2013 西班牙「太阳能税」（自发自用收费） | 1.00 | 传统电力公司（聚合） |
| 2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场） | 0.33 | 土耳其（蔬果替代供应） |
| 2018 GDPR 生效（同意与数据合规重塑在线广告） | 1.00 | 大型平台（Google / Meta 等）、同意管理与合规服务商（CMP / 隐私科技） |
| 2017—2018 乐视与金立资金链断裂波及手机供应链 | 1.00 | OPPO / vivo (承接金立线下渠道份额)、小米集团 (承接二线出清份额逆势增长) |
| 2018 美国退出伊核协议与原油二级制裁重启（2026 美伊解禁镜像史料） | 1.00 | 沙特阿拉伯（主力含硫原油替代受益方）、伊拉克（重质含硫原油直接替代方） |
| 2018 MiFID II（欧盟金融工具市场指令二） | 1.00 | 大型投行（聚合）、交易报告与数据供应商（聚合） |
| 2018 中美贸易战 | 1.00 | 越南、墨西哥 |
| 2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配） | 1.00 | 瑞士（避险资金流入方） |
| 2018—2019 美国 301 关税下的消费电子与制造企业出海迁移 | 1.00 | 越南电子与轻工组装园区 (承接外迁转单暴增)、墨西哥近岸装配厂群 (北美免税承接转单) |
| 2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单） | 1.00 | 澳大利亚（获永久豁免） |
| 2018 美国洗衣机保障措施（配额 + 累进关税） | 1.00 | 惠而浦（美国本土洗衣机制造商，申诉方）、美国洗衣机零部件供应商 |
| 2019—2020 波音 737 MAX 全球停飞与航空供应链停产 | 1.00 | 空中客车 (Airbus · A320neo 全面吸纳窄体机份额) |
| 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 0.00 | 石药集团（氯吡格雷扩围首标 / 三品种流标）、中国生物制药（正大天晴，恩替卡韦）、德展健康（嘉林药业，阿托伐他汀） |
| 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流） | 1.00 | 越南（三星及非华手机组装承接方）、印度（海外中低端手机份额与制造承接方） |
| 2020—2021 汽车芯片断供 | 1.00 | 其它车规 IDM（聚合）、消费电子厂商（聚合） |
| 2020 中澳大麦、煤炭与葡萄酒贸易限制（市场多元化与全球货流再平衡） | 1.00 | 印尼（动力煤最大替代受益方）、印度（低价承接转向澳煤受益方）、法国（葡萄酒替代受益方） |
| 2020 华为海思断供台积电代工（企业级科技脱钩危机） | 1.00 | 苹果 (承接全球与中国 600 美元以上高端手机份额)、小米集团 (承接欧洲与中高端安卓出清份额大涨) |
| 2021 中国可再生能源补贴退坡与平价上网 | 0.50 | 传统发电集团（聚合） |
| 2021 全球芯片荒 | 0.67 | 台积电、三星电子、高通 |
| 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | 1.00 | 亚马逊欧洲 FBA 本地履约 (承接合规消费回流)、欧洲第三方海外仓服务商 (备货本地化需求暴增) |
| 2021 恒大商票违约与地产供应链账期挤兑 | 1.00 | 保利发展 (央企低融资成本 · 逆势份额扩张) |
| 2021 全球天然气短缺（LNG 争夺） | 1.00 | 卡塔尔、美国 |
| 2021 欧菲光移出苹果供应链（单一超大客户砍单危机） | 1.00 | LG Innotek (承接高端摄像头模组转单)、舜宇光学 (切入苹果镜头/模组承接转单) |
| 2021 长赐号搁浅堵塞苏伊士运河 | 1.00 | 南非 |
| 2022 欧洲能源危机 | 1.00 | 美国、挪威、卡塔尔、俄罗斯 |
| 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | 1.00 | 沙特基础工业 (SABIC · 低价天然气原料套利出口)、陶氏化学北美 (Dow · 廉价页岩气原料承接化工转单) |
| 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | 1.00 | 新加坡（高评级美元离岸承接枢纽） |
| 2022 全球化肥短缺（天然气→合成氨断链） | 1.00 | 其它天然气出口方（聚合）、钾肥出口方（聚合） |
| 2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡） | 1.00 | 传统能源与电网（聚合） |
| 2022 密西西比河水位下降（内河航运中断） | 1.00 | 铁路承运方（聚合） |
| 2022 俄罗斯 SWIFT 排除与外储冻结（次级清算制裁与摇摆转口） | 1.00 | 印度（折价俄油与本币结算套利方）、阿联酋（大宗贸易与资金转移承接方）、中国（本币结算与工业替代承接方） |
| 2022 乌克兰粮食出口受阻（黑海走廊） | 0.50 | 乌克兰、俄罗斯、美国 |
| 2023 加州净计量 3.0（户用光伏参与权重新定价） | 0.50 | Tesla Energy（光伏收缩、储能扩张）、Enphase（微逆与户用储能）、加州三大电网（PG&E / SCE / SDG&E） |
| 2023 红海航运中断 | 1.00 | 南非 |
| 2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机 | 1.00 | 摩根大通 (JPMorgan · 避险存款回流并收购第一共和) |
| 2023—2024 巴拿马运河干旱限行 | 1.00 | 墨西哥 |

## 七、反事实行为检验

不改史料，只改一个字段，检查模型反应的方向是否符合经济学直觉。

| 检验 | 基准 | 扰动后 | 预期 | 结论 |
| --- | --- | --- | --- | --- |
| 把日本石油自给率从 0.5% 抬到 50%，它的损失应当下降 | 12.0 | 8.5 | 下降 | 通过 |
| 把沙特的打击强度从 25 抬到 60，全体受害者的平均损失应当上升 | 8.1 | 16.1 | 上升 | 通过 |
| 把德国的外汇储备翻倍（缓冲天数随之翻倍），它的损失应当下降 | 19.4 | 12.7 | 下降 | 通过 |
| 油价涨幅从 4 倍改成 8 倍，日本的贸易条件损失应当显著上升 | 3.6 | 8.1 | 上升 | 通过 |
| 把丰田的芯片库存从 60 天砍到 5 天，它的损失应当上升 | 23.9 | 32.3 | 上升 | 通过 |
| 把波兰的地理邻近风险从 0.5 抬到 0.95，它的损失应当上升 | 11.0 | 13.0 | 上升 | 通过 |
| 删掉「中国→越南」的替代边，越南的转单收益应当归零 | 9.6 | 0.0 | 下降 | 通过 |

**反事实行为检验：7/7 通过（检验因果方向，不依赖样本量）**

## 八、结论稳定性（判断值 ±30%）

`control` / `self_sufficiency` / `geographic_risk` 等字段没有外部数据，只能给定判断值。既然只能是判断值，就必须回答：**判断偏三成，结论会不会翻？**

| 案例 | 基准前三 | 稳定性 | 最敏感字段 | 稳定候选（≥50%） | 输出建议 |
| --- | --- | --- | --- | --- | --- |
| 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿） | HAND_WEAVER > RURAL_COTTAGE > CASUAL_LABOR | 88% | fixed_cost_share（50% 翻转） | 手工织布工群体（直接高替代暴露）(100%)、乡村家庭纺织作坊与副业农户（一二跳瓦解）(100%)、城镇低端散工与码头苦力池（二三跳溢出内卷）(89%) | 可直接报排序 |
| 1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋 | CUB > CAN > DEU | 100% | — | 加拿大(100%)、古巴（单一蔗糖出口依赖）(100%)、德国(100%) | 可直接报排序 |
| 1967—1975 苏伊士运河关闭（八年） | IND > ITA > JPN | 75% | control（50% 翻转） | 印度(100%)、日本(100%)、意大利(80%) | 可直接报排序 |
| 1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化 | CASH_CLERK > CHECK_CLR > SMALL_BRANCH | 75% | power（50% 翻转） | 纯存取款现金核对与后台票据录入员（高替代暴露）(100%)、纸质支票手工清算与押运外包链（二跳萎缩）(100%)、单一现金业务型传统储蓄网点（二跳成本挤压）(100%) | 可直接报排序 |
| 1972 苏联大规模购粮（小麦价格翻倍） | BGD > EGY > IND | 75% | control（50% 翻转） | 孟加拉国(100%)、埃及(100%)、印度(100%) | 可直接报排序 |
| 1973 第一次石油危机 | JPN > ITA > FRA | 67% | control（100% 翻转） | 意大利(92%)、日本(92%)、法国(85%) | 可直接报排序 |
| 1979 第二次石油危机 | JPN > ITA > USA | 58% | control（100% 翻转） | 意大利(100%)、日本(100%)、美国(92%) | **只报候选集** |
| 1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员 | BOOKKEEPER > TYPIST_POOL > MID_AUDIT | 100% | — | 手工总账记账员与基础核算文员（1 跳最高替代）(100%)、初级核数汇总与部门表格协调主管（1+2 跳扁平化）(100%)、企业打字室、油印与基础文秘池（1 跳高替代）(100%) | 可直接报排序 |
| 1980 美国对苏粮食禁运（规则制定方与本国农场同时受损） | USA_EXPORT > USA_FARM > USSR | 50% | control（100% 翻转） | 美国粮食出口商（订单受害）(100%)、美国农场（粮食出口受害）(100%)、苏联（粮食进口目标）(100%) | **只报候选集** |
| 1984—1988 两伊「油轮战」（波斯湾航运风险） | KWT > JPN > SAU | 75% | control（50% 翻转） | 日本(100%)、科威特(100%)、沙特阿拉伯(100%) | 可直接报排序 |
| 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | JPN > DEU > GBR | 100% | — | 西德（欧洲下游电子整机方）(100%)、英国（欧洲计算与电子装配方）(100%)、日本（DRAM 龙头受限方）(100%) | 可直接报排序 |
| 1988 美国大旱（粮食价格冲击） | MEX > EGY > JPN | 75% | control（50% 翻转） | 日本(100%)、墨西哥(100%)、埃及(80%) | 可直接报排序 |
| 1990 海湾战争油价冲击（伊拉克入侵科威特） | PHL > IND > KOR | 67% | control（100% 翻转） | 印度(100%)、韩国(100%)、菲律宾(100%) | 可直接报排序 |
| 1995—1996 全球谷物价格冲高 | BGD > EGY > CHN | 100% | — | 孟加拉国(100%)、中国(100%)、埃及(100%) | 可直接报排序 |
| 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑） | KOR > MYS > IDN | 100% | — | 印尼(100%)、韩国(100%)、马来西亚(100%) | 可直接报排序 |
| 1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池 | COMM_REIT > PRINT_TRAVEL > MALL_CLERK | 38% | control（100% 翻转） | 纸媒分类广告、排版编辑与旅行社柜台（1 跳剧烈替代）(100%)、非核心商圈百货商铺与传统商业地产（2 跳空置承压）(89%)、传统百货、书店与实体零售导购（1 跳高替代）(78%) | **只报候选集** |
| 1999 台湾集集地震（全球电子供应链断点） | PC_MAKER > MB_MAKER > OEM_BRAND | 100% | — | 主板与模组厂（聚合）(100%)、品牌整机商（聚合）(100%)、全球 PC 整机厂（聚合）(100%) | 可直接报排序 |
| 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单） | KOR > JPN > DEU | 100% | — | 德国（欧盟核心钢企与反制主导）(100%)、日本（高端钢材出口受阻）(100%)、韩国（对美钢材高敞口）(100%) | 可直接报排序 |
| 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊） | SMALL > MID > LARGE | 83% | fixed_cost_share（50% 翻转） | 中型上市公司（7,500 万–7 亿美元，加速申报人）(100%)、小市值上市公司（营收 < 7,500 万美元，非加速申报人）(100%)、大型上市公司（≥ 7 亿美元，大型加速申报人）(86%) | 可直接报排序 |
| 2005 卡特里娜飓风（墨西哥湾油气停产） | PHL > KOR > JPN | 100% | — | 日本(100%)、韩国(100%)、菲律宾(100%) | 可直接报排序 |
| 2007—2008 全球粮食价格危机（出口禁令叠加） | BGD > PHL > EGY | 100% | — | 孟加拉国(100%)、埃及(100%)、菲律宾(100%) | 可直接报排序 |
| 2008 雷曼破产与全球汽车制造业信贷冻结 | GM > DELPHI > CHRYSLER | 62% | fixed_cost_share（100% 翻转） | 克莱斯勒 (Chrysler · 2009 破产重整)(100%)、德尔福汽配 (Delphi · 一级供应商重整)(100%)、通用汽车 (GM · 2009 破产重整)(100%) | 可直接报排序 |
| 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | PAK > ZAF > PHL | 83% | control（50% 翻转） | 巴基斯坦(100%)、菲律宾(100%)、南非(85%) | 可直接报排序 |
| 2010—2013 中国稀土出口限制 | JPN > USA > DEU | 100% | — | 德国（汽车与机械）(100%)、日本（磁材与荧光粉）(100%)、美国（国防与电子）(100%) | 可直接报排序 |
| 2010 多德-弗兰克法案（社区银行合规成本） | COMM_BANK > CREDIT_UNION > MID_BANK | 67% | control（50% 翻转） | 社区银行（资产 < 100 亿美元，聚合）(100%)、信用合作社（聚合）(100%)、区域性银行（聚合）(100%) | 可直接报排序 |
| 2010 冰岛火山灰（欧洲空运中断） | PHARMA > EXPORT_AIR > AIRLINE | 100% | — | 欧洲航空公司（聚合）(100%)、高价值空运出口方（聚合）(100%)、医药与生鲜供应链（聚合）(100%) | 可直接报排序 |
| 2010 REACH 首个注册截止期（无数据即无市场） | IMPORTER > SPEC_SME > DOWNSTREAM | 100% | — | 下游配方与制品企业（涂料/纺织/电子）(100%)、非欧盟中小出口商（委托唯一代表注册）(100%)、欧盟特种化学品中小企业(100%) | 可直接报排序 |
| 2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打） | EGY > DZA > MAR | 100% | — | 阿尔及利亚（第二大进口国，补贴型）(100%)、埃及（全球最大小麦进口国）(100%)、摩洛哥（进口依存度高、储备薄）(100%) | 可直接报排序 |
| 2011 美国杜宾修正案（借记卡交换费上限） | REGIONAL > BIGBANK > CONSUMER | 67% | control（50% 翻转） | 巨型发卡行（资产 >5,000 亿美元）(100%)、区域发卡行（资产 100–500 亿美元）(100%)、借记卡持卡人（聚合）(86%) | 可直接报排序 |
| 2011 泰国洪灾硬盘断供 | NIDEC > HPQ > LENOVO | 50% | control（100% 翻转） | 惠普(100%)、日本电产(100%)、联想(60%) | **只报候选集** |
| 2011 日本地震供应链中断 | GM > NISSAN > VW | 75% | control（50% 翻转） | 通用汽车(100%)、日产(100%)、大众(80%) | 可直接报排序 |
| 2012 德国 EEG 补贴下调（光伏参与权重新定价） | MODULE > DEVEL > INSTALL | 50% | control（100% 翻转） | 德国光伏项目开发商（聚合）(100%)、德国安装与分销商（聚合）(100%)、组件制造商（聚合）(100%) | **只报候选集** |
| 2012 伊朗 SWIFT 排除与欧美石油金融次级制裁 | IRN > TUR > KOR | 100% | — | 伊朗(100%)、韩国（凝析油买方）(100%)、土耳其（邻国贸易与黄金换油结算方）(100%) | 可直接报排序 |
| 2012—2014 日本 FIT 上网电价下调 | JP_EPC > JP_DEVEL > JP_BANK | 67% | control（50% 翻转） | 日本光伏开发商（聚合）(100%)、EPC 与安装商（聚合）(100%)、项目融资银行（聚合）(71%) | 可直接报排序 |
| 2012 西班牙光伏补贴暂停与追溯削减 | PV_OWNER > DEVEL_ES > INVESTOR | 100% | — | 西班牙项目开发商（聚合）(100%)、项目投资方（聚合）(100%)、已投产光伏电站业主（聚合）(100%) | 可直接报排序 |
| 2012 美国中西部干旱（玉米大豆减产） | EGY > MEX > KOR | 75% | control（50% 翻转） | 埃及(100%)、韩国(100%)、墨西哥(100%) | 可直接报排序 |
| 2013—2019 巴塞尔 III 资本与流动性要求 | SMALL_BANK > SPECIALIST > REG_TECH | 50% | fixed_cost_share（100% 翻转） | 中小银行（聚合）(100%)、专业放贷机构（聚合）(100%)、合规与风险系统供应商（聚合）(57%) | **只报候选集** |
| 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价） | LDK > SUNE > YGE | 83% | fixed_cost_share（50% 翻转） | 赛维 LDK（硅片与多晶硅）(100%)、尚德电力（无锡尚德，组件出货曾全球第一）(100%)、英利绿色能源（2012—2013 出货第一）(86%) | 可直接报排序 |
| 2013 西班牙「太阳能税」（自发自用收费） | SELFUSE > STORAGE > UTIL_ES2 | 67% | control（50% 翻转） | 自发自用项目业主（聚合）(100%)、储能与自用设备商（聚合）(100%)、传统电力公司（聚合）(100%) | 可直接报排序 |
| 2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场） | POL > LTU > NOR | 83% | control（50% 翻转） | 立陶宛（乳制品与肉制品）(100%)、波兰（苹果与蔬果）(100%)、挪威（三文鱼，非欧盟但同被禁）(86%) | 可直接报排序 |
| 2018—2019 中国对美出口报复（美国农场与出口商受害） | USA_FARM > USA_EXPORT > BRA | 100% | — | 巴西（大豆替代供应）(100%)、美国其他出口商（汽车/工业品订单受害）(100%)、美国农场（大豆与农产品出口受害）(100%) | 可直接报排序 |
| 2018 GDPR 生效（同意与数据合规重塑在线广告） | SMALLPUB > ADTECH > PUBLISHER | 83% | fixed_cost_share（50% 翻转） | 广告技术平台与数据经纪(100%)、欧盟本地出版商与媒体集团(100%)、中小内容网站与地方媒体（含美国区域报业）(100%) | 可直接报排序 |
| 2017—2018 乐视与金立资金链断裂波及手机供应链 | COOLPAD > SMALL_MODULE > MID_DISPLAY | 100% | — | 酷派集团 (股权深度绑定 · 巨亏停牌)(100%)、二线手机屏幕模组厂 (大额坏账计提由盈转亏)(100%)、中小电池与结构件供应商 (高应收坏账停产)(100%) | 可直接报排序 |
| 2018 美国退出伊核协议与原油二级制裁重启（2026 美伊解禁镜像史料） | IRN > KOR > IND | 83% | fixed_cost_share（50% 翻转） | 印度（豁免终止被迫停买）(100%)、伊朗(100%)、韩国（凝析油最大受限买方）(100%) | 可直接报排序 |
| 2018 MiFID II（欧盟金融工具市场指令二） | IND_RESEARCH > SMALL_BROKER > BIG_BROKER | 83% | fixed_cost_share（50% 翻转） | 大型投行（聚合）(100%)、独立研究机构（聚合）(100%)、中小券商（聚合）(100%) | 可直接报排序 |
| 2018 中美贸易战 | CHN > DEU > KOR | 100% | — | 中国(100%)、德国(100%)、韩国(100%) | 可直接报排序 |
| 2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配） | TUR > ARG > ZAF | 100% | — | 阿根廷(100%)、土耳其(100%)、南非(100%) | 可直接报排序 |
| 2018—2019 美国 301 关税下的消费电子与制造企业出海迁移 | CN_OEM_MID > GOERTEK_18 > FOXCONN_CN | 100% | — | 纯国内产能腰部对美出口 OEM (无海外备选 · 丢单亏损)(100%)、鸿海 / 工业富联 (多地产能调度缓冲较厚)(100%)、歌尔股份 (2018 声学/整机高对美占比 · 加速迁越)(100%) | 可直接报排序 |
| 2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单） | CAN > MEX > TUR | 100% | — | 加拿大（美最大钢铝来源）(100%)、墨西哥(100%)、土耳其（关税翻倍至 50%）(100%) | 可直接报排序 |
| 2018 美国洗衣机保障措施（配额 + 累进关税） | LG > US_CONSUMER > SAMSUNG | 50% | fixed_cost_share（100% 翻转） | LG 家电（美国洗衣机业务）(100%)、三星家电（美国洗衣机业务）(100%)、美国洗衣机消费者（聚合）(100%) | **只报候选集** |
| 2019—2020 波音 737 MAX 全球停飞与航空供应链停产 | SPIRIT_AERO > SENIOR_PLC > SOUTHWEST | 88% | control（50% 翻转） | Senior plc (二级航发/结构件供应商 · 二跳重创)(100%)、西南航空 (全波音 737 机队 · 运力受损)(100%)、势必锐航空 (Spirit Aero · 79% 营收绑死波音)(100%) | 可直接报排序 |
| 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 德展 > 信立泰 > 华海 | 100% | — | 信立泰（氯吡格雷「泰嘉」）(100%)、华海药业（中标 6–7 个品种）(100%)、德展健康（嘉林药业，阿托伐他汀）(100%) | 可直接报排序 |
| 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流） | CHN > TWN > KOR | 100% | — | 中国（华为及受限终端体系）(100%)、韩国（存储大客户流失）(100%)、中国台湾（晶圆代工核心敞口）(100%) | 可直接报排序 |
| 2019 日韩半导体材料管制 | KOR > TWN > CHN | 75% | control（50% 翻转） | 中国(100%)、韩国(100%)、中国台湾(100%) | 可直接报排序 |
| 2020—2021 汽车芯片断供 | OEM > TIER1 > DEALER | 100% | — | 经销商（聚合）(100%)、整车厂（聚合）(100%)、一级零部件供应商（聚合）(100%) | 可直接报排序 |
| 2020 中澳大麦、煤炭与葡萄酒贸易限制（市场多元化与全球货流再平衡） | AUS > JPN > KOR | 83% | control（50% 翻转） | 澳大利亚(100%)、日本（亚太煤炭与农产品货流重排方）(100%)、韩国（焦煤采购再平衡方）(86%) | 可直接报排序 |
| 2020 华为海思断供台积电代工（企业级科技脱钩危机） | HW_RF_CHAIN > HUAWEI_CONS > HONOR_SPIN | 75% | fixed_cost_share（100% 翻转） | 荣耀终端 (被迫分拆过渡期供应重建承压)(100%)、华为消费者手机业务 (麒麟芯片断供 · 手机份额骤降)(100%)、华为专属手机射频与分销配套商 (二跳砍单重创)(100%) | 可直接报排序 |
| 2021 中国可再生能源补贴退坡与平价上网 | CN_MFR > CN_DEVEL > CN_GRID | 83% | fixed_cost_share（50% 翻转） | 新能源开发商（聚合）(100%)、组件与风机厂商（聚合）(100%)、电网企业（聚合）(86%) | 可直接报排序 |
| 2021 全球芯片荒 | GM > BOSCH > AAPL | 67% | power（50% 翻转） | 通用汽车(100%)、博世(86%)、苹果(71%) | 可直接报排序 |
| 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | POST_AIR_PKT > SMALL_DIRECT > WISH_DIRECT | 50% | control（100% 翻转） | 传统跨境邮政直邮小包物流 (货量骤降)(100%)、华南低价直邮铺货中小卖家 (失价差大面积出清)(100%)、Wish (ContextLogic · 纯低价直邮平台崩盘)(100%) | **只报候选集** |
| 2021 恒大商票违约与地产供应链账期挤兑 | GRANDLAND > GOLD_MANTIS > THREE_TREES | 75% | control（100% 翻转） | 金螳螂 (建筑装饰龙头 · 计提大额商票减值)(100%)、广田集团 (精装深度绑定 · 坏账破产重整)(100%)、三棵树 (工程涂料 · 商票减值但零售端分流缓冲)(89%) | 可直接报排序 |
| 2021 全球天然气短缺（LNG 争夺） | DEU > ITA > GBR | 100% | — | 德国(100%)、英国(100%)、意大利(100%) | 可直接报排序 |
| 2021 欧菲光移出苹果供应链（单一超大客户砍单危机） | OFILM > OFILM_SUB > LG_INNOTEK | 62% | control（100% 翻转） | 欧菲光 (失去约 30% 苹果营收 · 产能减值巨亏)(100%)、欧菲专属光学辅料与二供模组厂 (二跳砍单)(100%)、LG Innotek (承接高端摄像头模组转单)(67%) | 可直接报排序 |
| 2021 长赐号搁浅堵塞苏伊士运河 | NLD > ZAF > CHN | 100% | — | 中国(100%)、荷兰(100%)、南非(100%) | 可直接报排序 |
| 2022 欧洲能源危机 | DEU > ITA > POL | 75% | control（50% 翻转） | 德国(100%)、意大利(100%)、波兰(100%) | 可直接报排序 |
| 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | EU_SMELTERS > YARA_EU > BASF_EU | 88% | control（50% 翻转） | 巴斯夫路德维希港 (BASF · 高气耗一体化工被迫重组)(100%)、欧洲电解铝冶炼厂群 (成本倒挂关停约 50% 产能)(100%)、雅苒化肥欧洲产能 (Yara · 合成氨大面积停产)(100%) | 可直接报排序 |
| 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | LKA > PAK > ARG | 67% | control（50% 翻转） | 斯里兰卡（主权违约）(100%)、巴基斯坦(100%)、阿根廷(71%) | 可直接报排序 |
| 2022 全球化肥短缺（天然气→合成氨断链） | FERT_MFR > FARM > GRAIN_BUYER | 83% | control（50% 翻转） | 进口国农户（聚合）(100%)、化肥生产商（聚合）(100%)、粮食进口国（聚合）(86%) | 可直接报排序 |
| 2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡） | INSTALL_IT > CONSTR > BANK_IT | 100% | — | 承接信贷转让的银行（聚合）(100%)、建筑承包商（聚合）(100%)、安装与材料商（聚合）(100%) | 可直接报排序 |
| 2022 密西西比河水位下降（内河航运中断） | BARGE > FARMER > FERT_IN | 100% | — | 驳船承运方（聚合）(100%)、美国农产品出口方（聚合）(100%)、化肥进口方（聚合）(100%) | 可直接报排序 |
| 2022 俄罗斯 SWIFT 排除与外储冻结（次级清算制裁与摇摆转口） | BLR > RUS > TUR | 100% | — | 白俄罗斯(100%)、俄罗斯(100%)、土耳其（转口枢纽与次级合规受压方）(100%) | 可直接报排序 |
| 2022 乌克兰粮食出口受阻（黑海走廊） | LBN > EGY > TUR | 100% | — | 埃及(100%)、黎巴嫩(100%)、土耳其(100%) | 可直接报排序 |
| 2022 美国对华先进芯片出口管制 | CHN > NLD > JPN | 75% | control（50% 翻转） | 中国（晶圆制造与 AI）(100%)、日本（设备与材料）(80%)、荷兰（光刻设备）(80%) | 可直接报排序 |
| 2023 加州净计量 3.0（户用光伏参与权重新定价） | SUNW > SPWR > RUN | 83% | fixed_cost_share（50% 翻转） | SunPower（住宅安装商）(100%)、Sunworks（中小安装商）(100%)、Sunrun（住宅光伏租赁，多州经营）(86%) | 可直接报排序 |
| 2023 红海航运中断 | EGY > ZAF > DEU | 83% | control（50% 翻转） | 德国(100%)、埃及(100%)、南非(100%) | 可直接报排序 |
| 2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机 | FIRST_REPUBLIC > SIGNATURE_BK > CIRCLE_USDC | 100% | — | Circle / USDC (33 亿美元储备滞留短暂脱锚)(100%)、第一共和银行 (高未保存款连锁倒闭)(100%)、签名银行 (Signature · 同步挤兑被接管)(100%) | 可直接报排序 |
| 2023—2024 巴拿马运河干旱限行 | USA > PER > MEX | 50% | control（100% 翻转） | 秘鲁(100%)、美国(100%)、墨西哥(60%) | **只报候选集** |

**77 个案例中 31 个在判断值 ±30% 扰动下前三名不变；平均稳定性 83%，最脆弱的是「1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池」（38%）。**

## 九、历史同构

用**机制向量**找同类：比的是损失来自哪条通道、余粮多厚、能否转单，而不是图的形状——1979 石油危机与 2023 红海在拓扑上都是星形结构，机制却完全不同。

**留一验证**（把每个案例从库中拿掉，看能否找回同类）：77 个有候选的案例命中 65 个（84%）。

| 案例 | 最近同构 | 距离 | 同构项 | 差异项 |
| --- | --- | --- | --- | --- |
| 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿） | 1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池 | 0.004 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋 | 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单） | 0.002 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 1967—1975 苏伊士运河关闭（八年） | 2023—2024 巴拿马运河干旱限行 | 0.0 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化 | 1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员 | 0.011 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 1972 苏联大规模购粮（小麦价格翻倍） | 2007—2008 全球粮食价格危机（出口禁令叠加） | 0.033 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 1973 第一次石油危机 | 1979 第二次石油危机 | 0.127 | 价格主导、有劳资对峙、监管可忽略、无承接 | 缓冲厚度：1973 第一次石油危机「厚缓冲」（0.58年） vs 1979 第二次石油危机「中缓冲」（0.24年）（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年）） |
| 1979 第二次石油危机 | 1973 第一次石油危机 | 0.127 | 价格主导、有劳资对峙、监管可忽略、有承接 | 缓冲厚度：1979 第二次石油危机「中缓冲」（0.24年） vs 1973 第一次石油危机「厚缓冲」（0.58年）（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年）） |
| 1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员 | 1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化 | 0.011 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 1980 美国对苏粮食禁运（规则制定方与本国农场同时受损） ⚠ | 2022 全球化肥短缺（天然气→合成氨断链） | 0.063 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲 | 补偿供给：双方都属「有承接」，但强度 0.57 vs 0.33（门槛 >0 即算有承接） |
| 1984—1988 两伊「油轮战」（波斯湾航运风险） | 1967—1975 苏伊士运河关闭（八年） | 0.053 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲 | 补偿供给：1984—1988 两伊「油轮战…「无承接」（0.00） vs 1967—1975 苏伊士运河关…「有承接」（0.20）（门槛 >0 即算有承接） |
| 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流） | 0.013 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 1988 美国大旱（粮食价格冲击） ⚠ | 1990 海湾战争油价冲击（伊拉克入侵科威特） | 0.006 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 1990 海湾战争油价冲击（伊拉克入侵科威特） ⚠ | 1988 美国大旱（粮食价格冲击） | 0.006 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 1995—1996 全球谷物价格冲高 ⚠ | 2021 全球天然气短缺（LNG 争夺） | 0.0 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑） | 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | 0.007 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池 | 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿） | 0.004 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 1999 台湾集集地震（全球电子供应链断点） | 2020—2021 汽车芯片断供 | 0.044 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单） | 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | 0.001 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊） | 2010 REACH 首个注册截止期（无数据即无市场） | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2005 卡特里娜飓风（墨西哥湾油气停产） ⚠ | 1988 美国大旱（粮食价格冲击） | 0.009 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2007—2008 全球粮食价格危机（出口禁令叠加） | 1995—1996 全球谷物价格冲高 | 0.011 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2008 雷曼破产与全球汽车制造业信贷冻结 | 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | 0.021 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | 2022 欧洲能源危机 | 0.105 | 价格主导、无劳资对峙、监管可忽略、厚缓冲 | 补偿供给：2008 油价冲顶「无承接」（0.00） vs 2022 欧洲能源危机「有承接」（0.25）（门槛 >0 即算有承接） |
| 2010—2013 中国稀土出口限制 | 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | 0.019 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2010 多德-弗兰克法案（社区银行合规成本） | 2013—2019 巴塞尔 III 资本与流动性要求 | 0.019 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2010 冰岛火山灰（欧洲空运中断） | 2022 密西西比河水位下降（内河航运中断） | 0.009 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2010 REACH 首个注册截止期（无数据即无市场） | 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊） | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打） ⚠ | 2022 欧洲能源危机 | 0.187 | 价格主导、无劳资对峙、监管可忽略 | ① 缓冲厚度：双方都属「厚缓冲」，但强度 1.05年 vs 0.78年（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年））；② 补偿供给：双方都属「有承接」，但强度 0.75 vs 0.25（门槛 >0 即算有承接） |
| 2011 美国杜宾修正案（借记卡交换费上限） | 2018 GDPR 生效（同意与数据合规重塑在线广告） | 0.029 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2011 泰国洪灾硬盘断供 | 2021 全球芯片荒 | 0.019 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2011 日本地震供应链中断 | 2011 泰国洪灾硬盘断供 | 0.028 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、无承接 | 无 |
| 2012 德国 EEG 补贴下调（光伏参与权重新定价） | 2012—2014 日本 FIT 上网电价下调 | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、无承接 | 无 |
| 2012 伊朗 SWIFT 排除与欧美石油金融次级制裁 | 2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配） | 0.073 | 价格可忽略、无劳资对峙、监管可忽略、有承接 | 缓冲厚度：双方都属「厚缓冲」，但强度 0.81年 vs 0.44年（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年）） |
| 2012—2014 日本 FIT 上网电价下调 | 2012 德国 EEG 补贴下调（光伏参与权重新定价） | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、无承接 | 无 |
| 2012 西班牙光伏补贴暂停与追溯削减 | 2013 西班牙「太阳能税」（自发自用收费） | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、无承接 | 无 |
| 2012 美国中西部干旱（玉米大豆减产） | 1995—1996 全球谷物价格冲高 | 0.013 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2013—2019 巴塞尔 III 资本与流动性要求 | 2018 MiFID II（欧盟金融工具市场指令二） | 0.015 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价） | 2018—2019 美国 301 关税下的消费电子与制造企业出海迁移 | 0.008 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2013 西班牙「太阳能税」（自发自用收费） | 2012 西班牙光伏补贴暂停与追溯削减 | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、无承接 | 无 |
| 2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场） | 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价） | 0.019 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2018—2019 中国对美出口报复（美国农场与出口商受害） | 2018 美国洗衣机保障措施（配额 + 累进关税） | 0.0 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2018 GDPR 生效（同意与数据合规重塑在线广告） | 2010 REACH 首个注册截止期（无数据即无市场） | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2017—2018 乐视与金立资金链断裂波及手机供应链 | 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | 0.012 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2018 美国退出伊核协议与原油二级制裁重启（2026 美伊解禁镜像史料） | 1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋 | 0.003 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2018 MiFID II（欧盟金融工具市场指令二） | 2013—2019 巴塞尔 III 资本与流动性要求 | 0.015 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2018 中美贸易战 | 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 0.134 | 价格可忽略、无劳资对峙、监管可忽略、有承接 | 缓冲厚度：2018 中美贸易战「厚缓冲」（0.75年） vs 2019 中国 4+7 带量采购「中缓冲」（0.25年）（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年）） |
| 2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配） | 2017—2018 乐视与金立资金链断裂波及手机供应链 | 0.013 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2018—2019 美国 301 关税下的消费电子与制造企业出海迁移 | 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | 0.004 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单） | 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | 0.038 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2018 美国洗衣机保障措施（配额 + 累进关税） | 2018—2019 中国对美出口报复（美国农场与出口商受害） | 0.0 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2019—2020 波音 737 MAX 全球停飞与航空供应链停产 | 2021 欧菲光移出苹果供应链（单一超大客户砍单危机） | 0.041 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场） | 0.026 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流） | 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | 0.013 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2019 日韩半导体材料管制 ⚠ | 2022 美国对华先进芯片出口管制 | 0.022 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、无承接 | 无 |
| 2020—2021 汽车芯片断供 | 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | 0.034 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2020 中澳大麦、煤炭与葡萄酒贸易限制（市场多元化与全球货流再平衡） | 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | 0.029 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2020 华为海思断供台积电代工（企业级科技脱钩危机） ⚠ | 2022 全球化肥短缺（天然气→合成氨断链） | 0.004 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2021 中国可再生能源补贴退坡与平价上网 | 2012 德国 EEG 补贴下调（光伏参与权重新定价） | 0.039 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、无承接 | 无 |
| 2021 全球芯片荒 | 2011 泰国洪灾硬盘断供 | 0.019 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单） | 0.001 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2021 恒大商票违约与地产供应链账期挤兑 | 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | 0.023 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2021 全球天然气短缺（LNG 争夺） ⚠ | 1995—1996 全球谷物价格冲高 | 0.0 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2021 欧菲光移出苹果供应链（单一超大客户砍单危机） | 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | 0.036 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2021 长赐号搁浅堵塞苏伊士运河 | 1967—1975 苏伊士运河关闭（八年） | 0.016 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2022 欧洲能源危机 | 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | 0.105 | 价格主导、无劳资对峙、监管可忽略、厚缓冲 | 补偿供给：2022 欧洲能源危机「有承接」（0.25） vs 2008 油价冲顶「无承接」（0.00）（门槛 >0 即算有承接） |
| 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | 2020—2021 汽车芯片断供 | 0.034 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑） | 0.007 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2022 全球化肥短缺（天然气→合成氨断链） ⚠ | 2020 华为海思断供台积电代工（企业级科技脱钩危机） | 0.004 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡） | 2012 西班牙光伏补贴暂停与追溯削减 | 0.005 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、无承接 | 无 |
| 2022 密西西比河水位下降（内河航运中断） | 2010 冰岛火山灰（欧洲空运中断） | 0.009 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2022 俄罗斯 SWIFT 排除与外储冻结（次级清算制裁与摇摆转口） | 2017—2018 乐视与金立资金链断裂波及手机供应链 | 0.041 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2022 乌克兰粮食出口受阻（黑海走廊） | 1995—1996 全球谷物价格冲高 | 0.0 | 价格主导、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2022 美国对华先进芯片出口管制 ⚠ | 2019 日韩半导体材料管制 | 0.022 | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、无承接 | 无 |
| 2023 加州净计量 3.0（户用光伏参与权重新定价） ⚠ | 2018 GDPR 生效（同意与数据合规重塑在线广告） | 0.034 | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 2023 红海航运中断 | 2021 长赐号搁浅堵塞苏伊士运河 | 0.063 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机 | 2021 恒大商票违约与地产供应链账期挤兑 | 0.037 | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 2023—2024 巴拿马运河干旱限行 | 1967—1975 苏伊士运河关闭（八年） | 0.0 | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |

**怎么读**：距离用于排序，条件组合用于解释。距离相差小于 0.05 时应视为并列，取多个同构案例的校准系数均值，而不是只认最近的那一个。

### 这五个数字怎么读

| 维度 | 公式 | 档位 | 读法 | 实例 |
| --- | --- | --- | --- | --- |
| **价格份额** | Σ(价格通道造成的损失) ÷ Σ(该案例全部折损) | ≥0.5 价格主导 · ≥0.1 价格次要 · <0.1 价格可忽略 | 读「伤害从哪来」，不读「伤害多大」。它是**病因构成**，不是损失率。 | 小麦禁令 1.000（纯价格）· 1973 石油危机 0.407（断供比涨价更重）· 芯片荒 0.000（纯断供） |
| **劳资对峙成本** | Σ(罢工/停产造成的损失) ÷ Σ(全部折损) | ≥0.01 才算有 · 其余记 0 | **与地缘对抗、军事、制裁无关**：指涨价未被工资指数化吸收 → 劳资谈崩 → 停产。 | 仅 1973（0.024）与 1979（0.006）的英国非零，其余全库为 0 |
| **监管成本** | Σ(与收入无关的强制支出造成的损失) ÷ Σ(全部折损) | ≥0.5 监管主导 · ≥0.1 监管次要 · <0.1 可忽略 | 强制支出（合规审计、注册费、配额溢价）经固定成本刚性放大后计入；与「成本刚性」不是同一条通道。 | NEM3 0.975（监管主导）· 萨班斯 0.282 · 杜宾 0.254 · REACH 0.161 · GDPR 0.139 |
| **缓冲（年）** | 受损方缓冲天数的**中位数** ÷ 365 | ≥0.3 厚（约 110 天）· ≥0.15 中（约 55 天）· <0.15 薄 | 这是**实际量**，不是占比。它只决定「同样的冲击进来后掉多少」，不决定冲击多大。 | 日本地震 0.069（25 天，薄）· 杜宾 0.840（307 天，厚） |
| **补偿供给** | 能承接缺口的边（替代供给源 / 受害转单）÷ 全部关系边 | >0 即算「有承接」（不看比例大小） | 回答「有没有后路」。越高，伤害越被稀释、越晚到账。 | 小麦 0.750 · 洗衣机 0.500 · 芯片荒 0.077 · 日韩材料 0.000 |

**份额 vs 实际量**：前三个是占比（回答「从哪来」），后两个是实际量（回答「能撑多久」「有没有后路」）——两者不能互相比较，也不同量纲。

- **三个份额相加通常小于 1**：剩下的部分是「物理断供（买不到）」与「固定成本刚性放大」。例如 1973 是 0.407 + 0.024 + 0.000 = 0.431，另外 0.569 来自禁运断供。相加接近 1 说明伤害几乎全由这三条通道解释（小麦 1.000、NEM3 0.975）。
- **0.000 不等于「没事」**：它只表示这条通道没有贡献。芯片荒的价格份额是 0.000，但它把车企打得最狠——伤害全在「买不到」那条线上。
- **份额不是损失百分比**：`价格份额 0.407` 不是「损失了 40.7%」，而是「在已经发生的损失里，40.7% 来自价格」。分子分母都是百分比，一除变成比例。打比方：某人本月超支 3000 元、其中房租 1200 元 → 房租占超支的 40%，但不能说他「超支了 40%」。
- **口径边界**：分子的价格损失用的是**传导到国内价格的部分**（乘以 `domestic_pass_through`），分母是实力折损。目前全库卡片都没设该参数（默认 1.0），两者逐字对齐；若将来有卡片压价（如成品油调控），这个比值会偏小。

**每一维都得先自证有资格当判据。** 参照库里极差不足 0.05 的维度不再按极差归一，而按 0.05 归一：理由与上一节同源——受害者损害极差小于 5pp 就判「并列」，那么 5pp 以下的**极差**也撑不起一个判据。`conflict_share` 正是踩过这个坑：在补入 1973 年英国的对峙标注之前，全库只有 1979 年英国一处非零（极差 0.029），按极差归一化会把不到三个百分点的差距算成满格差异 1.0，与「一个有、一个没有」等价——于是这一维从区分力最弱一跃成为最强，而它只有一例支撑。

| 冲击类型 | 案例数 | 组内真正有区分力的维度 | 组内全员相同（只占分母） |
| --- | --- | --- | --- |
| 价格冲击 | 5 | 价格份额、对峙成本、缓冲、补偿供给 | 监管成本 |
| 监管成本 | 5 | 缓冲、补偿供给 | 价格份额、对峙成本、监管成本 |
| 物理断供 | 5 | 缓冲、补偿供给 | 价格份额、对峙成本、监管成本 |
| 市场准入 | 5 | 缓冲、补偿供给 | 价格份额、对峙成本、监管成本 |

**这张表在说什么**：「组内全员相同」的维度分子恒为 0、分母照占，于是该组距离被压成「有效维数 ÷ 5」。同一组内所有配对除以同一个数，**排序不受影响**，但距离的绝对值不再等于「五维平均差」。实况：价格冲击 4/5、监管成本 2/5、物理断供 2/5、市场准入 2/5，也就是说这些组的同构判定实质上只由列出的那几维决定——留一验证的命中要按这个分母读，不能读成「五项机制都吻合」。

**情景卡的幅度迁移（仅供参考，模型不采用）**：下表把同构案例的（史料/模型）比值列出来，供人工校正时对照；**本次推演未使用这些系数**，它们也不参与任何回测指标。

| 情景 | 最近同构 | 距离 | 迁移系数 | 同构项 | 差异项 |
| --- | --- | --- | --- | --- | --- |
| 2026–2028 生成式 AI 与 Agent 规模化落地对就业与消费结构的级联冲击 | 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿） | 0.018 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2026—2027 AI 算力 CAPEX 减速与推理价格战产业链压测（光模块 / 液冷 / 算力租赁） | 2011 日本地震供应链中断 | 0.043 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、无承接 | 无 |
| 2026 AI 算力芯片（CoWoS / HBM）单点断链与云大客户砍单回流（企业版情景） | 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | 0.010 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2026「果链」式单一超大客户砍单与账期收紧压力测试（专精特新 / 拟 IPO 咨询情景） | 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 0.015 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 美国 BIS 限制远程获取先进半导体（2026-11-19 生效） | 2022 美国对华先进芯片出口管制 | 0.039 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 日本央行加息与日元套息交易（Carry Trade）大平仓冲击（2026—2027） | 2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机 | 0.040 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、无承接 | 无 |
| 欧盟碳边境调节机制全面征收（2026） | 2018 中美贸易战 | 0.094 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、有承接 | 缓冲厚度：双方都属「厚缓冲」，但强度 1.19年 vs 0.75年（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年）） |
| 关键矿产出口管制扩大（2026） | 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流） | 0.028 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 2026—2027 跨境电商取消 T86 小额免税与海外仓重资产切换现金流压测 | 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价） | 0.221 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、中缓冲、有承接 | 监管成本：2026—2027 跨境电商取消…「监管主导」（1.00） vs 2013 中欧光伏价格承诺「监管可忽略」（0.00）（门槛 ≥0.5 主导 / ≥0.1 次要 / 否则可忽略） |
| 欧美反数据中心建设的监管成本冲击（2026） | 2023 加州净计量 3.0（户用光伏参与权重新定价） | 0.027 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管主导、厚缓冲、有承接 | 无 |
| 欧美反数据中心建设的准入否决冲击（2026-11 起） | 2018 中美贸易战 | 0.083 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲 | 补偿供给：双方都属「有承接」，但强度 0.38 vs 0.17（门槛 >0 即算有承接） |
| 刚果（金）钴出口暂停情景（2026-11-30） | 2022 全球化肥短缺（天然气→合成氨断链） | 0.013 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2026 新能源车企价格战与 180 天账期供应链现金流挤兑（企业版情景） | 2019—2020 波音 737 MAX 全球停飞与航空供应链停产 | 0.023 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 全球关税战 2.0：美对华加税与墨西哥/越南原产地穿透博弈（2026—2027） | 2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单） | 0.015 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| 霍尔木兹海峡关闭情景（2026） | 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | 0.200 | —（同构案例无幅度锚点） | 价格主导、无劳资对峙、监管可忽略、无承接 | 缓冲厚度：双方都属「厚缓冲」，但强度 4.00年 vs 0.58年（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年）） |
| 美伊协议退出与解禁复产：伊朗原油挤压沙特与俄油份额情景（2026） | 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 0.010 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2026 中国制造出海选址压测：美墨加原产地穿透与东南亚反规避关税（企业咨询情景） | 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 0.058 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 美元紧缩叠加次级金融/SWIFT 制裁：跨境清算冻结与转口枢纽承压情景（2026） | 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑） | 0.019 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |
| 国际航运碳成本全面计入（2026） | 2005 卡特里娜飓风（墨西哥湾油气停产） | 0.052 | —（同构案例无幅度锚点） | 价格主导、无劳资对峙、监管可忽略、中缓冲、无承接 | 无 |
| 台海“灰色隔离”情景：演训封控、航运保费飙升与晶圆/能源双断链（2026—2027） | 2022 乌克兰粮食出口受阻（黑海走廊） | 0.127 | —（同构案例无幅度锚点） | 价格主导、无劳资对峙、监管可忽略 | ① 缓冲厚度：台海“灰色隔离”情景：演训封控、…「厚缓冲」（0.53年） vs 2022 乌克兰粮食出口受阻「中缓冲」（0.16年）（门槛 ≥0.3 厚 / ≥0.15 中 / <0.15 薄（年））；② 补偿供给：双方都属「有承接」，但强度 0.12 vs 0.33（门槛 >0 即算有承接） |
| 美国医药原料药（API）进口依赖情景（2026） | 1980 美国对苏粮食禁运（规则制定方与本国农场同时受损） | 0.020 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 美国国会 S.6088《2026 出口管制现代化法案》芯片与盟友对齐博弈（2026-12） | 2022 美国对华先进芯片出口管制 | 0.029 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、薄缓冲、有承接 | 无 |
| S.6088 触发中方关键矿产反制：镓锗锑与中重稀土精准断供（2026-12） | 2019 日韩半导体材料管制 | 0.049 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、中缓冲、有承接 | 无 |
| 2026—2027 钒钛股份（000629）产业链压测：欧盟钛白粉二次反倾销、国内内卷出清与全钒液流储能对冲 | 2018 中美贸易战 | 0.045 | —（同构案例无幅度锚点） | 价格可忽略、无劳资对峙、监管可忽略、厚缓冲、有承接 | 无 |

迁移系数 = 同构案例的（史料幅度 / 模型幅度）。它只校正**系统性偏差**，差异项列出的维度若影响大，应当先修正情景输入再迁移。

**以下情景卡在历史库中没有同类型案例，因此未做幅度迁移**（不是漏算，是库里没有同类；应当补史料案例，不要放宽类型门槛）：2026—2027 中国医药 CXO / Biotech 出海压力测试（生物安全法案与跨国大药企 BD 砍单）（市场准入）


## 十、已知框架缺陷（回测直接暴露）

1. **收益只有「份额 + 租金」两条通道**：补贴、金融避险、预期抢购等其它获益机制仍未表达。
2. **分配冲突通道是「事件标注」不是结构推断**：`conflict_sensitivity` 只在有罢工/收入政策对峙史料时填写（目前 1973 与 1979 的英国各一处，都是英国——不足以支撑「对峙型冲击」这个类），放大系数用两个可数的锚标定（罢工工作日数与工业产出降幅），只能判断量级、不能外推。它补的是幅度，补不了排序——排序由分配层决定。
3. **参数已量纲化、但数值仍是人工估值**：`buffer_days`（天）与 `asset_multiplier`（倍）有了单位，可支撑天数的依据仍需外部数据（储备统计、库存周转），否则幅度无法收敛。
4. **无替代机制**：断供后不会重路由，模型系统性高估冲击，因此高分不等于算得准。
5. **双峰是结构性的，不是参数问题**：默认模型每条活跃边独立掷骰、命中即按固定幅度折损，于是单节点损害只有两档（被撞 / 没被撞），且「被撞概率」随步数单调上升（NEM 案例的 SUNW：1 步 0.25 → 6 步 0.78）。换参数只能挪动两峰的位置，挪不掉峰本身。去随机的代价是失去「可能完全不发生」这一档——所以它适合做**可复现的排序与对照**，不适合回答「这次到底会不会发生」。

## 十一、附录：情景推演（非史料案例）

情景卡没有史实可对账，**不参与打分**；这里只给出排序、幅度与稳定性，作为用法示范。

排序取 **30 个种子的均值**（不用 3 个）：这两张卡都是随机级联，单卡可能**双峰**（霍尔木兹卡的中国在 30 个种子里是 0.7%×22 与 2.5%×8，中间值不存在），种子少时**均值**会被单个高支种子拉过去、把该国排到第 1。**均值在双峰分布上本身不是「期望损失」，只是摊平后的一个数**——见第十节第 5 条。

| 情景 | 震中 | 价格倍数 | 前三（多种子均值） | 稳定性 | 报幅度 |
| --- | --- | --- | --- | --- | --- |
| 霍尔木兹海峡关闭情景（2026） | 伊朗 | 1.32× | 韩国 > 印度 > 中国 | 88% | 是 |
| 国际航运碳成本全面计入（2026） | 国际海事组织 | 1.15× | 德国 > 韩国 > 印度 | 75% | 是 |
| 台海“灰色隔离”情景：演训封控、航运保费飙升与晶圆/能源双断链（2026—2027） | 中国大陆（演训封控发起侧） | 1.45× | 中国台湾（先进晶圆制造与能源输入枢纽） > 新加坡（马六甲与亚太海运保险中转枢纽） > 澳大利亚（对东亚 LNG 与铁矿石核心供应方） | 100% | 是 |

**霍尔木兹海峡关闭情景（2026） · 口径与边界**

情景卡，非史料案例：无 ground_truth，不参与回测，只给排序与幅度。假设：霍尔木兹通行中断 6 个月；油价年均 1.32 倍（2026-02→09 布伦特月度均价 71.32→93.81；日度峰值 4/7 盘中 138.21 = 1.94×，6/24 达成协议后跌回 70.46）。 **2026-11-14 修正**：此处原写「年均 2.2 倍（无绕行约 2.5 倍，扣除绕行后折到 2.2）」，而 `price_shock.multiple` 早已改为 1.32（2026-11-13），文案没跟着改，导致读卡的人会按 2.2 理解。数据口径：储备天数取「政府 + 民间可用天数」＝ IEA 的 days of net imports（总库存 ÷ 上年日均净进口）。 **2026-11-14 逐国复核（改前 → 改后）**：日本 190→**208**、韩国 130→**200**、德国 100→**130** （三者同源 IEA《Oil Stocks of IEA Countries》2026-03-12 一手表，Total = Industry + Public）； 印度 66→**74**（印度石油天然气部：SPR 9.5 天 + 国营油企 64.5 天）；中国 **120** 不变 （非 IEA 成员、无官方口径；五个来源给 109–150：RAND 110–140、Kpler 109–115、China Daily ≈120、 china.org 110、Institut Montaigne 140–150）；美国 45→**125**（SPR 4.15 亿桶 ÷ 日均原油进口约 330 万桶； **美国是净出口国，IEA 净进口口径对它不适用**，原值 45 无任何来源）。 ⇒ **九国里七个变，名次一个不变**（实测）：国别差异几乎全来自 `进口占比 × 价格倍数`， 库存只对中国承重（中国级联占其总损害 33%，其余各国 ≤8%）。 ⚠️ **口径缺陷已登记、本轮不改**：分母是「全部净进口」，而霍尔木兹只断其中一部分 （日本约九成、印度 52%、中国约四成、美国 <5%）⇒ 对中东依赖低的国家伤害被系统性高估。 要改得让 `stock_days` 变成「库存 ÷ 经霍尔木兹进口」，那是机制改动，不是填数。石油自给率——美国 0.70、中国 0.30、印度 0.14、日韩接近 0；边权按实际进口来源结构——日本约九成原油来自中东，其中沙特与阿联酋各约四成。已建模的缓解：沙特东西管道与阿联酋富查伊拉合计可绕行约 260 万桶/日（占通行量 13%），物理层据此把可阻断份额从 20% 折到 17.4%。出口方（伊朗、沙特、阿联酋、卡塔尔）标记为 net_exporter=1，物理断供对其不产生伤害，只保留价格通道；其余国家仍按库存天数计。⇒ 这四个节点的 `stock_days`（60/90/90/60）是**死字段**：`assess()` 第一行按 `net_exporter` 短路，填多少都不参与任何计算（已实测，改它们九个数字一位不动）。未建模：绕行管道本身可能成为袭击目标；富余产能爬坡需要时间。出口方的**涨价收益未计入**——沙特、阿联酋、卡塔尔只记了按世界价格计的消费成本，出口收入端的增益没有对应项，因此它们的结果**偏悲观**。之所以不补这一项：海峡真正关闭的历史上从未发生，收益弹性没有锚点可校准，硬填一个系数只会把「拍一个数」换成「拍两个数」。**以下两句是逐国复核前的历史读数，保留作对照**：2.2× 口径下日本折损 2.9%、排第 4；若储备按 1973 年水平（约 30 天）则升至第 1（14.0%）。 **2026-11-14 补（种子抽签）**：本卡在默认模型（`economic`，逐边掷骰）下对「中国」是**双峰**的—— 30 个种子里 22 个给 0.7%、8 个给 2.5%，中间值不存在。而情景表早先只抽 3 个种子（7/42/2024）取均值， 其中 2024 恰好落在 2.5 那支 ⇒ 均值 1.3 把中国排到第 1。**逐种子投票是 18/30 `韩国 > 印度 > 中国`**， 去随机模型（`expectation`）当时给 `韩国 1.30 > 印度 1.20 > 中国 1.00`（第八轮改库存后为 `韩 1.20 = 印 1.20 > 中 1.00`）。 三类口径一致，只有「3 种子均值」相反。 ⇒ 情景表已改用 30 种子；**但这张卡仍只适合验通道、不适合排国别**（整表极差 0.90pp，`test_power` 判 `flat`）。 **2026-11-14 逐国复核后（1.32×，`stock_days` 已按 IEA / 印度石油部 / SPR 重填）**： 日本 0.70%、排第 4；若储备按 1973 年水平（30 天）则 **1.80%、跃至第 1**。 但这不是日本独有——任一国撤到 30 天都能当第一（韩 2.30 / 印 1.30 / 中 4.30） ⇒ **`stock_days` 是悬崖型参数**：66–208 天区间内改十几个数只动 0.01–0.06pp，撤到 30 天才爆炸。 旧句「储备口径是日本排名的决定变量」应改写成「只在 30–60 天这类极端取值上才是」。 上一句的 0.6% / 第 6 是 `stock_days=190` 时的读数，本节已覆盖。 **2026-11-14 拆账（三处改动，读数只动一处）**： ①`household_consumption_share` 已按世界银行口径填齐十个节点 ⇒ 可输出「账单 ÷ 居民消费」 这一第二口径（极差 0.92→**1.70pp**，放大恒定 **1.89 倍**，仍判 `flat`）。 ②出口收益机制已实现（`commodity_export_share × (bill−1) × (1 − producer_impairment)`）， 但本卡**故意留空**：油出口占 GDP 的量级可查，而 `producer_impairment`（这次设施被打坏了多少产能） 没有锚点，只填前者会让四个出口国凭空变成大赢家 ⇒ **宁可账面偏保守，不去制造一个更漂亮的错**。 留空的后果说清楚：出口国结果**偏悲观**（与上面那句「涨价收益未计入」同义，只是现在机制已经在）。 ③`demand_response`（进口量下降里属于「主动少买」的比例）同样留空 ⇒ 记账三科里 中国那 0.36pp 全部记在「买不到」名下。**这是保守记法**：反过来记会让损害凭空消失。 要填它需要「分货源到港量与需求量的差」，卡片现在没有这个量。 ④`damage_pct` 仍是复合量，三根轴不可相加 ⇒ 引用名次前先跑 `run_verdict.py`， `flat` 时它**不产出名次**（`core.verdict`）。 **2026-11-14 分母口径（`transit_import_share`，六国已填）**： 库存天数的分母原是「**全部**净进口」，而这条海峡只承担其中一部分 ⇒ 改成 `有效覆盖 = stock_days ÷ transit_import_share`。填值：日本 0.90、韩国 0.70、 印度 0.52、中国 0.45、美国 0.04、德国 0.02（出口方四个 `net_exporter` 留空—— 它们的物理通道被 `assess()` 首行短路，这个字段对它们是死字段）。 有效覆盖变成：韩 286 / 中 267 / 日 231 / 印 142 / 美 3125 / 德 3650 天。 ★★ **实测效果远小于预期，必须这样读**：`expectation` 模型里只有中国动 （1.00 → **0.70pp**），美德日韩印**一位不动**；`economic` 模型中国 −0.32、其余 ≤0.02。 六国跨度 0.80 → 0.81pp，判据仍 `flat`、等价类构成不变。 ⇒ 这是一次**正确性修正，不是分辨率修正**。原因：这张卡的物理通道本来就没通电—— 库存 74–208 天对 6 步冲击的 `hit`（≈0.01 年流量）是几十倍，物理缓冲几乎从不 binding （实测把六国占比全设成 0.01、物理通道整体关掉，读数一位不变；见 `_probe_transit2.py`）。 唯一真实的改动是中国那 0.30pp：旧口径让它多吃了一次本不该命中的级联。 **所以任何引用过「中国 1.00pp / 第 3」的旧句子，其数字来自分母错误，不是模型判断。** 待办：库里还有 50 个节点的分母仍是全部进口（`run_channel_audit.py` 第四节列全）—— 其中 1973 卡若填真实占比会改回测分数，需要单独一轮重跑，不在本次范围内。 2026-12-09 补账单：UN Comtrade HS 270900 2024 原油进口额（十亿美元）中国 318.4、美国 169.2、印度 141.8、韩国 84.5、日本 73.1、德国 36.8；占比由 derive 现算。price_scope 由 none→partial；极差 1.30pp，仍判 flat，只给等价类（韩/印 > 中/日/德/美），不是数据缺口。

**国际航运碳成本全面计入（2026） · 口径与边界**

情景卡，非史料案例：无 ground_truth，不参与回测打分，只给机制坐标与同构候选。 数据口径（2024—2025 公开统计近似，置信度中等）：碳成本按现行提案的折算区间取运价上行 15%， 即 multiple = 1.15——远低于 1973 年石油的 4 倍与 2022 年欧洲天然气的 3 倍。 commodity_import_share 直接用「货物与服务进口占 GDP」，韩国、德国属高进口依赖（四成以上）， 中国、美国、巴西在两成以下，这一维的差距是各国受损排序的主因。 **已知局限**：把整个进口篮子当成同一件受冲击的商品，会高估"普涨"的绝对幅度（真实情况是只有运费部分变贵）； 但它对本卡的用途——判断冲击通道属于 price 而非 physical——不影响，因为该判断只看 price_share 是否主导。 未建模：船东改挂靠港、绕行缩短航程、碳成本被承运人部分吸收。参数是情景假设，不是史料。

**台海“灰色隔离”情景：演训封控、航运保费飙升与晶圆/能源双断链（2026—2027） · 口径与边界**

反事实情景卡（status: draft，无 ground_truth，不进入历史回测）。 重点展示三轴混合复合传导：物理晶圆/LNG 库存缺口（unserved_pct）+ 实锚能源进口账单（tot_pct）+ 金融利差（finance_loss_pct）。 引用绝对宏观跌幅时请拆读 tot_pct / gdp_loss_pct 与 finance_loss_pct，不可把复合排序键直接等同于总 GDP 跌幅。


情景卡的口径说明直接取自卡片 `notes`，改卡片即改报告，不存在两处不同步。

## 十二、这些案例到底检验了什么（审计回测本身）

前几节算的是「模型有多准」。这一节算的是**这些案例有没有能力把模型分出高下**——
因为一个所有模型都答一样的案例，无论分数高低，都不构成对传导机制的检验。

四类「看起来在检验、实际没检验」：

- **无信息**：受害者损害极差 < 5pp，排序由舍入噪声决定；
- **无区分**：≥80% 的模型给出同一组受损前三，测的是卡片（拓扑/权重/字段），不是模型；
- **全体都对**：同一组答案且前三全中——案例有效，但天花板已经碰到，加不了分也扣不了分；
- **同分且不过线**：所有模型同分且都判不过——这一类最要紧，它说明**换传导模型救不了这个案例**，问题在卡片，不在机制。

| 案例 | 模型数 | overlap 极差 | ρ 极差 | 共识度 | 共识得分 | 方向命中 | 损害极差 | 有效节点 | 排序口径 | 判读 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1811–1840 英国动力织布机普及与手工织工冲击（恩格斯停顿） | 5 | 1.00 | 1.20 | 40% | 0.94 | 0.80 | 72.6pp | 4 | 未声明 | 有区分 |
| 1930 美国《斯姆特-霍利关税法》与全球报复性关税螺旋 | 5 | 0.03 | 0.26 | 100% | 0.99 | 1.00 | 67.8pp | 4 | 已声明（非模型量） | 全体都对（案例有效，但不区分模型） → 细口径：有区分 |
| 1967—1975 苏伊士运河关闭（八年） | 5 | 0.06 | 0.18 | 100% | 0.35 | 0.36 | 22.2pp | 4 | 未声明 | 同分且不过线（换模型也救不了，问题在卡片） → 细口径：有区分 |
| 1970–2000 美国 ATM 自动取款机普及与银行柜员结构分化 | 5 | 0.22 | 0.80 | 80% | 0.99 | 0.96 | 68.6pp | 4 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 1972 苏联大规模购粮（小麦价格翻倍） | 5 | 0.33 | 0.45 | 60% | 0.71 | 0.79 | 14.4pp | 2 | 未声明 | 有区分 |
| 1973 第一次石油危机 | 5 | 0.33 | 0.82 | 60% | 0.67 | 0.83 | 14.6pp | 6 | 已声明（非模型量） | 有区分 |
| 1979 第二次石油危机 | 5 | 0.11 | 0.97 | 40% | 0.63 | 0.56 | 24.2pp | 6 | **不可比** | 有区分 |
| 1980–1995 电子表格（VisiCalc / Excel）与 PC 办公冲击会计文员 | 5 | 0.33 | 1.80 | 60% | 0.69 | 1.00 | 70.3pp | 4 | 未声明 | 有区分 |
| 1980 美国对苏粮食禁运（规则制定方与本国农场同时受损） | 5 | 1.00 | — | 40% | 1.00 | 0.55 | 20.8pp | 3 | 未声明 | 有区分 |
| 1984—1988 两伊「油轮战」（波斯湾航运风险） | 5 | 0.33 | 0.76 | 60% | 0.96 | 0.83 | 18.8pp | 3 | 未声明 | 有区分 |
| 1987 美日半导体协议与 100% 惩罚性关税（日本存储见顶与韩台崛起） | 5 | 1.00 | 0.19 | 40% | 0.64 | 0.73 | 65.9pp | 3 | 已声明（非模型量） | 有区分 |
| 1988 美国大旱（粮食价格冲击） | 5 | 0.33 | 1.26 | 40% | 0.68 | 0.93 | 3.6pp | 0 | 未声明 | 无信息（受害者损害几乎一样） |
| 1990 海湾战争油价冲击（伊拉克入侵科威特） | 5 | 0.21 | 0.37 | 80% | 0.96 | 0.79 | 20.2pp | 5 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 1995—1996 全球谷物价格冲高 | 5 | 0.33 | 1.80 | 80% | 0.97 | 0.96 | 5.9pp | 1 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 1997 亚洲金融危机（泰铢弃守与东亚外币短债连锁挤兑） | 5 | 0.33 | 0.80 | 40% | 0.69 | 0.74 | 22.6pp | 4 | 已声明（非模型量） | 有区分 |
| 1998–2015 互联网与电商兴起冲击实体零售、纸媒与零工池 | 5 | 0.37 | 0.97 | 60% | 0.67 | 0.69 | 72.9pp | 4 | 未声明 | 有区分 |
| 1999 台湾集集地震（全球电子供应链断点） | 5 | 0.22 | 0.15 | 80% | 0.97 | 0.78 | 32.9pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2002 美国布什 201 条款钢铁保障关税（盟友受阻与 NAFTA 豁免转单） | 5 | 0.33 | 0.05 | 80% | 0.99 | 0.99 | 49.7pp | 4 | 已声明（非模型量） | 无区分（所有模型同一答案） |
| 2004 萨班斯 404 内控合规首年（合规固定成本按营收摊） | 5 | 0.04 | 0.09 | 100% | 0.99 | 1.00 | 51.4pp | 3 | 未声明 | 全体都对（案例有效，但不区分模型） |
| 2005 卡特里娜飓风（墨西哥湾油气停产） | 5 | 0.10 | 0.30 | 100% | 0.96 | 0.91 | 8.2pp | 1 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2007—2008 全球粮食价格危机（出口禁令叠加） | 5 | 0.33 | 0.30 | 80% | 0.96 | 0.90 | 11.2pp | 2 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2008 雷曼破产与全球汽车制造业信贷冻结 | 5 | 0.67 | 0.45 | 60% | 1.00 | 1.00 | 89.9pp | 4 | 未声明 | 有区分 |
| 2008 油价冲顶（布伦特 72.7 → 112.7 美元，峰值 147） | 5 | 0.39 | 0.25 | 60% | 0.99 | 0.61 | 67.9pp | 2 | **不可比** | 有区分 |
| 2010—2013 中国稀土出口限制 | 5 | 0.67 | 1.74 | 80% | 0.97 | 0.99 | 34.1pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2010 多德-弗兰克法案（社区银行合规成本） | 5 | 0.00 | 0.28 | 100% | 1.00 | 1.00 | 21.8pp | 3 | 未声明 | 全体都对（案例有效，但不区分模型） → 细口径：有区分 |
| 2010 冰岛火山灰（欧洲空运中断） | 5 | 0.58 | 0.66 | 60% | 1.00 | 0.42 | 4.6pp | 0 | 未声明 | 无信息（受害者损害几乎一样） |
| 2010 REACH 首个注册截止期（无数据即无市场） | 5 | 0.07 | 0.33 | 100% | 0.97 | 0.93 | 77.4pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2010 俄罗斯小麦出口禁令（粮价翻倍，进口国先挨打） | 5 | 0.00 | 0.00 | 100% | 1.00 | 1.00 | 0.8pp | 0 | 已声明（非模型量） | 无信息（受害者损害几乎一样） |
| 2011 美国杜宾修正案（借记卡交换费上限） | 5 | 0.33 | 1.50 | 60% | 0.67 | 0.93 | 31.5pp | 3 | 未声明 | 有区分 |
| 2011 泰国洪灾硬盘断供 | 5 | 0.33 | 0.18 | 40% | 0.99 | 0.99 | 22.4pp | 6 | 未声明 | 有区分 |
| 2011 日本地震供应链中断 | 5 | 0.12 | 0.19 | 80% | 0.64 | 0.67 | 20.8pp | 7 | 未声明 | 同分且不过线（换模型也救不了，问题在卡片） → 细口径：有区分 |
| 2012 德国 EEG 补贴下调（光伏参与权重新定价） | 5 | 0.07 | 0.58 | 100% | 0.99 | 1.00 | 17.5pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2012 伊朗 SWIFT 排除与欧美石油金融次级制裁 | 5 | 0.09 | 0.11 | 100% | 0.69 | 0.70 | 18.0pp | 2 | 已声明（非模型量） | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2012—2014 日本 FIT 上网电价下调 | 5 | 0.33 | 0.17 | 60% | 0.67 | 0.84 | 19.2pp | 4 | 未声明 | 有区分 |
| 2012 西班牙光伏补贴暂停与追溯削减 | 5 | 0.33 | 0.33 | 60% | 0.67 | 1.00 | 29.3pp | 3 | 未声明 | 有区分 |
| 2012 美国中西部干旱（玉米大豆减产） | 5 | 0.33 | 0.57 | 60% | 0.91 | 0.81 | 4.2pp | 0 | 未声明 | 无信息（受害者损害几乎一样） |
| 2013—2019 巴塞尔 III 资本与流动性要求 | 5 | 0.05 | — | 60% | 0.98 | 0.95 | 60.7pp | 2 | 未声明 | 有区分 |
| 2013 中欧光伏价格承诺（配额 + 最低限价的准入重定价） | 5 | 0.36 | 0.75 | 60% | 0.66 | 0.99 | 60.4pp | 8 | 已声明（非模型量） | 有区分 |
| 2013 西班牙「太阳能税」（自发自用收费） | 5 | 0.50 | — | 80% | 0.71 | 0.85 | 19.9pp | 2 | 未声明 | 无区分（所有模型同一答案） |
| 2014 俄罗斯食品进口禁令（欧盟农产品失去一个大市场） | 5 | 0.36 | 1.21 | 60% | 0.66 | 0.77 | 49.1pp | 4 | 已声明（非模型量） | 有区分 |
| 2018—2019 中国对美出口报复（美国农场与出口商受害） | 5 | 1.00 | — | 60% | 0.98 | 0.90 | 28.8pp | 2 | 未声明 | 有区分 |
| 2018 GDPR 生效（同意与数据合规重塑在线广告） | 5 | 0.03 | 0.31 | 100% | 0.99 | 1.00 | 69.4pp | 3 | 未声明 | 全体都对（案例有效，但不区分模型） → 细口径：有区分 |
| 2017—2018 乐视与金立资金链断裂波及手机供应链 | 5 | 0.21 | 0.27 | 100% | 0.95 | 0.97 | 90.9pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2018 美国退出伊核协议与原油二级制裁重启（2026 美伊解禁镜像史料） | 5 | 0.33 | 0.95 | 40% | 1.00 | 1.00 | 80.7pp | 4 | 已声明（非模型量） | 有区分 |
| 2018 MiFID II（欧盟金融工具市场指令二） | 5 | 0.08 | — | 80% | 0.97 | 0.98 | 40.6pp | 2 | 未声明 | 无区分（所有模型同一答案） |
| 2018 中美贸易战 | 5 | 0.33 | 0.21 | 60% | 0.67 | 0.83 | 26.3pp | 7 | 未声明 | 有区分 |
| 2018 土耳其里拉危机（美元紧缩叠加美土摩擦与外币债错配） | 5 | 0.09 | 0.31 | 80% | 0.98 | 0.94 | 14.0pp | 2 | 已声明（非模型量） | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2018—2019 美国 301 关税下的消费电子与制造企业出海迁移 | 5 | 0.67 | 1.11 | 60% | 0.70 | 0.67 | 82.0pp | 5 | 未声明 | 有区分 |
| 2018 美国 232 条款钢铝关税（盟友误伤与对等报复清单） | 5 | 0.07 | 0.17 | 100% | 0.99 | 1.00 | 68.3pp | 4 | 已声明（非模型量） | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2018 美国洗衣机保障措施（配额 + 累进关税） | 5 | 0.67 | 1.37 | 60% | 0.96 | 0.72 | 33.4pp | 3 | 已声明（非模型量） | 有区分 |
| 2019—2020 波音 737 MAX 全球停飞与航空供应链停产 | 5 | 0.28 | 0.54 | 80% | 0.95 | 0.79 | 86.9pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2019 中国 4+7 带量采购（中标权即准入，份额在标内重排） | 5 | 0.33 | 0.85 | 60% | 0.34 | 0.67 | 79.4pp | 6 | 已声明（非模型量） | 有区分 |
| 2019—2020 美国华为实体清单与外国直接产品规则升级（双向芯片需求回流） | 5 | 0.33 | 1.00 | 60% | 1.00 | 1.00 | 64.0pp | 4 | 已声明（非模型量） | 有区分 |
| 2019 日韩半导体材料管制 | 5 | 0.03 | — | 80% | 0.50 | 0.50 | 9.0pp | 3 | 未声明 | 同分且不过线（换模型也救不了，问题在卡片） |
| 2020—2021 汽车芯片断供 | 5 | 0.26 | 0.30 | 80% | 0.97 | 0.74 | 34.0pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2020 中澳大麦、煤炭与葡萄酒贸易限制（市场多元化与全球货流再平衡） | 5 | 1.00 | 0.15 | 40% | 0.59 | 0.58 | 47.7pp | 1 | 已声明（非模型量） | 有区分 |
| 2020 华为海思断供台积电代工（企业级科技脱钩危机） | 5 | 0.67 | 1.74 | 80% | 0.94 | 1.00 | 91.4pp | 4 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2021 中国可再生能源补贴退坡与平价上网 | 5 | 0.63 | — | 60% | 0.46 | 0.77 | 20.4pp | 4 | 未声明 | 有区分 |
| 2021 全球芯片荒 | 5 | 1.00 | 1.25 | 40% | 0.31 | 0.94 | 21.2pp | 9 | 未声明 | 有区分 |
| 2021 欧盟取消 22 欧元跨境小包免税与 IOSS 合规洗牌 | 5 | 0.67 | 0.92 | 40% | 0.98 | 0.96 | 81.7pp | 5 | 未声明 | 有区分 |
| 2021 恒大商票违约与地产供应链账期挤兑 | 5 | 0.33 | 0.39 | 40% | 1.00 | 0.88 | 78.8pp | 4 | 未声明 | 有区分 |
| 2021 全球天然气短缺（LNG 争夺） | 5 | 0.09 | 0.13 | 100% | 0.98 | 1.00 | 25.1pp | 4 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2021 欧菲光移出苹果供应链（单一超大客户砍单危机） | 5 | 0.99 | 1.77 | 20% | 0.46 | 0.63 | 80.9pp | 2 | 未声明 | 有区分 |
| 2021 长赐号搁浅堵塞苏伊士运河 | 5 | 0.41 | 0.11 | 60% | 0.36 | 0.02 | 0.0pp | 0 | 未声明 | 无信息（受害者损害几乎一样） |
| 2022 欧洲能源危机 | 5 | 0.14 | 0.27 | 60% | 1.00 | 0.86 | 17.7pp | 4 | 已声明（非模型量） | 有区分 |
| 2022 欧洲高气价下高耗能化工与电解铝企业减产外迁 | 5 | 0.33 | 0.60 | 40% | 0.73 | 1.00 | 76.7pp | 4 | 未声明 | 有区分 |
| 2022—2023 美联储激进加息与新兴市场主权债务紧缩 | 5 | 0.30 | 0.49 | 40% | 0.75 | 0.74 | 40.4pp | 5 | 已声明（非模型量） | 有区分 |
| 2022 全球化肥短缺（天然气→合成氨断链） | 5 | 1.00 | 0.19 | 60% | 0.91 | 0.68 | 25.8pp | 3 | 未声明 | 有区分 |
| 2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡） | 5 | 0.06 | 0.56 | 100% | 0.99 | 1.00 | 28.0pp | 3 | 未声明 | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2022 密西西比河水位下降（内河航运中断） | 5 | 0.31 | 1.43 | 60% | 1.00 | 0.69 | 14.9pp | 2 | 未声明 | 有区分 |
| 2022 俄罗斯 SWIFT 排除与外储冻结（次级清算制裁与摇摆转口） | 5 | 0.11 | 0.60 | 80% | 0.68 | 0.71 | 25.8pp | 3 | 已声明（非模型量） | 无区分（所有模型同一答案） → 细口径：有区分 |
| 2022 乌克兰粮食出口受阻（黑海走廊） | 5 | 0.33 | 0.68 | 40% | 0.82 | 0.93 | 10.5pp | 2 | 未声明 | 有区分 |
| 2022 美国对华先进芯片出口管制 | 5 | 0.07 | 1.37 | 60% | 0.68 | 0.66 | 33.9pp | 5 | 未声明 | 有区分 |
| 2023 加州净计量 3.0（户用光伏参与权重新定价） | 5 | 0.10 | 0.05 | 100% | 0.69 | 0.77 | 82.0pp | 5 | 未声明 | 无区分（所有模型同一答案） |
| 2023 红海航运中断 | 5 | 0.68 | 1.51 | 20% | 0.68 | 0.34 | 1.8pp | 0 | 未声明 | 无信息（受害者损害几乎一样） |
| 2023 硅谷银行（SVB）挤兑倒闭与科创现金链危机 | 5 | 0.07 | 0.08 | 60% | 1.00 | 0.94 | 86.7pp | 3 | 未声明 | 有区分 → 细口径：无区分（所有模型同一答案） |
| 2023—2024 巴拿马运河干旱限行 | 5 | 0.37 | 0.08 | 60% | 0.65 | 0.30 | 3.2pp | 0 | 未声明 | 无信息（受害者损害几乎一样） |

**「排序口径」这一列不是装饰。** `1979_second_oil_crisis`、`2008_oil_price_spike` 的卡片自己写着：真值按 CPI + 衰退与失业排，模型算的是贸易条件损失，**「日本在两套口径里一头一尾」**。所以模型在这个案例上必输——那一票负是口径的产物，不含模型质量信息。这些案例**有区分力但不投票**：已被从配对检验的分母里剔除。

另有 56 个案例没写 `ranking_caliber`（`1811_power_loom_weavers`、`1967_suez_closure`、`1970_atm_bank_tellers`、`1972_soviet_grain_deal`、`1980_spreadsheet_bookkeepers`、`1980_us_grain_embargo`、`1984_tanker_war`、`1988_us_drought`、`1990_gulf_war_oil`、`1995_96_grain_price_spike`、`1998_ecommerce_retail_media`、`1999_taiwan_earthquake`、`2004_sox_404`、`2005_hurricane_katrina`、`2007_08_food_price_crisis`、`2008_lehman_auto_credit_freeze`、`2010_china_rare_earth`、`2010_dodd_frank`、`2010_iceland_ash`、`2010_reach_registration`、`2011_durbin_interchange`、`2011_thai_flood`、`2011_tohoku_earthquake`、`2012_germany_eeg_cut`、`2012_japan_fit_cut`、`2012_spain_solar_moratorium`、`2012_us_drought`、`2013_basel3_capital`、`2013_spain_solar_tax`、`2018_china_retaliation_us_exports`、`2018_gdpr_consent`、`2018_gionee_letv_supply_chain_default`、`2018_mifid2`、`2018_trade_war`、`2018_us_china_301_electronics_supply`、`2019_boeing_737max_grounding_chain`、`2019_japan_korea_materials`、`2020_auto_chip_crunch`、`2020_huawei_hi_silicon_foundry_cutoff`、`2021_china_renewable_parity`、`2021_chip_shortage`、`2021_eu_vat_crossborder_reform`、`2021_evergrande_supplier_bill_crunch`、`2021_global_gas_crunch`、`2021_ofilm_apple_chain_exit`、`2021_suez_ever_given`、`2022_europe_energy_chemicals_curtailment`、`2022_fertilizer_shortage`、`2022_italy_superbonus`、`2022_mississippi_drought`、`2022_ukraine_grain_corridor`、`2022_us_chip_export_control`、`2023_nem3_california_solar`、`2023_red_sea_shipping`、`2023_svb_tech_liquidity_run`、`2024_panama_drought`）。**「没声明」不等于「可比」**，只等于「暂时无从判断」——它们仍参与投票，但读者要知道这一层的未知量。

**替代边可达性**（上表「无区分」的结构前因，不是模型问题）：74 个案例带替代边，其中 56 个的承接方**全部落在真值集合之外**——这些案例里替代机制对受害者排序**恒等于零影响**。

原因是模型对替代边的语义：`settle_benefits` 只给**承接方**发收益，而 `step_node` 与 `expectation` 两条传导路径都以 `if polarity < 0: continue`（注释原文「替代边只传收益，不传损害」）跳过它。所以**「我有替代货源 ⇒ 我受损更轻」这条现实机制，在模型里并不存在**。要让一个案例能分出模型高下，替代边的承接方必须落在真值集合里——只有「某个受害者因为承接了别人的订单而被往后推」，排序才会动。

当前唯一满足这一条的案例是 `1972_soviet_grain_deal`、`1988_us_drought`、`1990_gulf_war_oil`、`1995_96_grain_price_spike`、`2005_hurricane_katrina`、`2007_08_food_price_crisis`、`2008_lehman_auto_credit_freeze`、`2010_china_rare_earth`、`2010_reach_registration`、`2010_russia_wheat_ban`、`2012_us_drought`、`2013_eu_china_solar_undertaking`、`2018_gdpr_consent`、`2019_china_volume_procurement`、`2021_global_gas_crunch`、`2022_ukraine_grain_corridor`、`2022_us_chip_export_control`、`2023_nem3_california_solar`。其余带替代边的案例（`1811_power_loom_weavers`、`1930_smoot_hawley_tariff`、`1967_suez_closure`、`1970_atm_bank_tellers`、`1973_oil_crisis`、`1979_second_oil_crisis`、`1980_spreadsheet_bookkeepers`、`1980_us_grain_embargo`、`1984_tanker_war`、`1987_us_japan_semiconductor_accord`、`1997_asian_financial_crisis`、`1998_ecommerce_retail_media`、`1999_taiwan_earthquake`、`2002_us_steel_tariffs`、`2004_sox_404`、`2010_dodd_frank`、`2010_iceland_ash`、`2011_durbin_interchange`、`2011_thai_flood`、`2012_germany_eeg_cut`、`2012_iran_swift_exclusion`、`2012_japan_fit_cut`、`2012_spain_solar_moratorium`、`2013_basel3_capital`、`2013_spain_solar_tax`、`2014_russia_food_ban`、`2018_china_retaliation_us_exports`、`2018_gionee_letv_supply_chain_default`、`2018_iran_jcpoa_withdrawal`、`2018_mifid2`、`2018_trade_war`、`2018_turkey_lira_crisis`、`2018_us_china_301_electronics_supply`、`2018_us_steel_aluminum_232`、`2018_us_washer_safeguard`、`2019_boeing_737max_grounding_chain`、`2019_huawei_entity_list`、`2020_auto_chip_crunch`、`2020_china_australia_trade`、`2020_huawei_hi_silicon_foundry_cutoff`、`2021_china_renewable_parity`、`2021_chip_shortage`、`2021_eu_vat_crossborder_reform`、`2021_evergrande_supplier_bill_crunch`、`2021_ofilm_apple_chain_exit`、`2021_suez_ever_given`、`2022_europe_energy`、`2022_europe_energy_chemicals_curtailment`、`2022_fed_hike_em_squeeze`、`2022_fertilizer_shortage`、`2022_italy_superbonus`、`2022_mississippi_drought`、`2022_russia_swift_sanctions`、`2023_red_sea_shipping`、`2023_svb_tech_liquidity_run`、`2024_panama_drought`）的替代边都通向真值之外，属于**结构性死路**：换任何传导机制都不会改排序。

> **补案例的选例标准（事前定，不许事后挑）**：候选图必须至少有 2 条替代边，且其承接方落在真值受害者集合内、名次分散（有的靠前有的靠后）。只有这种形状，`economic`（走替代收益）与 `threshold`（走阈值级联）才会给出不同前三。

**77 个案例里，有区分力的只有 40 个**（有区分 40、全体都对 4、无区分 23、同分且不过线 3、无信息 7）；**其中排序口径可比的只有 38 个**。

**这个数字得连着它的粗糙度一起读**：`overlap@3` 只有四档取值（0 / 0.33 / 0.67 / 1），五个模型撞在同一档上是常有的事。所以「无区分」是**筛查信号**，不是统计结论——它说的是「在这个指标上分不出来」，不是说「模型之间真的没有差别」。

**注意「方向命中」这一列与「判读」正交。** 判读说的是**案例有没有区分力**，方向命中说的是**模型答得对不对**——一个案例可以毫无区分力而答案恰好正确。当前 `1988_us_drought`、`2010_russia_wheat_ban`、`2012_us_drought` 就是这种情况：受害者损害全部落在 5pp 以内（判读为「无信息」），但参考模型的 overlap@3 仍然过了命中线。把它们从「有效案例」里剔除是对的（它们无法比较模型优劣），但**不能读成「模型在这里错了」**。

**用连续指标 ρ 复核后，有 25 个案例判定会变**（见上表「→ 细口径」）：`1930_smoot_hawley_tariff`、`1967_suez_closure`、`1970_atm_bank_tellers`、`1990_gulf_war_oil`、`1995_96_grain_price_spike`、`1999_taiwan_earthquake`、`2005_hurricane_katrina`、`2007_08_food_price_crisis`、`2010_china_rare_earth`、`2010_dodd_frank`、`2010_reach_registration`、`2011_tohoku_earthquake`、`2012_germany_eeg_cut`、`2012_iran_swift_exclusion`、`2018_gdpr_consent`、`2018_gionee_letv_supply_chain_default`、`2018_turkey_lira_crisis`、`2018_us_steel_aluminum_232`、`2019_boeing_737max_grounding_chain`、`2020_auto_chip_crunch`、`2020_huawei_hi_silicon_foundry_cutoff`、`2021_global_gas_crunch`、`2022_italy_superbonus`、`2022_russia_swift_sanctions`、`2023_svb_tech_liquidity_run`。这些案例的前三**完全相同**，但更靠后的名次不一样——`overlap@3` 看不见这一层，ρ 看得见。

所以有效案例数在细口径下是 **63** 个。**但表里的榜单仍按粗口径（40 个）切**：细口径多出来的那几个只是「弱区分」——它们在 top-3 上所有模型并列，差异完全落在无人关注的尾部名次上，不足以支撑「哪个机制更好」的结论。宁可少算，不要多算。

**为什么 ρ 不能单独用**：在损害几乎并列的案例上，ρ 极差反而最大（红海受害者的损害只差 2.7pp，ρ 却从 −0.71 摆到 +0.90）。那不是区分力，是**不稳定性**——名次由舍入噪声决定时，秩相关会在正负之间乱跳。所以 `损害极差 < 5pp` 一律否决，不管连续指标怎么显示。**离散和连续两个口径必须一起看，任一单独用都会给出反向结论。**

只看**能投票**的案例（有区分力 **且** 排序口径可比），均值变成：

| 档位 | 传导模型 | 全案例均值 | 仅可投票案例 | 案例数（全 → 投票） | 仅有效（含不可比） |
| --- | --- | --- | --- | --- | --- |
| 1 | 期望值传导（去随机） | 0.91 | 0.95 | 77 → 38 | 0.93 |
| 2 | 经济公式（PHSL·量纲化） | 0.81 | 0.83 | 77 → 38 | 0.82 |
| 2 | SIR 仓室传播 | 0.84 | 0.80 | 77 → 38 | 0.80 |
| 3 | 固定概率级联（朴素基线） | 0.76 | 0.70 | 77 → 38 | 0.71 |
| 4 | 阈值级联（Watts） | 0.65 | 0.51 | 77 → 38 | 0.53 |

**档位相同 = 不许说谁更好。** 这一列不是排版，是判据：见下节。

### 12.1 均值排名站不住：多数案例是并列

`overlap@3` 只有四档取值（0 / 0.33 / 0.67 / 1），一个案例翻一档就值 0.033 的均值差。而「榜首」与「次席」的均值差常常小于这个数——也就是说它可能只是**一两个案例的离散跳档**，不是稳定优势。所以要比**逐案例配对胜负**，而不是比均值。


**下列配对只统计 38 个能投票的案例**（有区分力 **且** 卡片没有自认排序口径冲突）。两层过滤都必要：无效案例投票时，胜负由舍入噪声决定（「所有模型同答案」或「损害极差 4.1pp」），那不是模型赢了，是噪声抽到了这一边；口径不可比的案例投票时，模型必输（真值用的是另一把尺子），那一票负同样不含模型质量信息。全案例口径只作对照。

**全部两两配对（按 p 升序，只数能投票的案例）**

| 配对 | 胜 | 负 | 平 | 表态数 | 双边 p | 判定 | 全案例 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 期望值传导（去随机） vs 阈值级联（Watts） | 32 | 1 | 5 | 33 | 0.000 | 显著分开 | 40-3-34 |
| 期望值传导（去随机） vs 固定概率级联（朴素基线） | 34 | 4 | 0 | 38 | 0.000 | 显著分开 | 63-12-2 |
| 期望值传导（去随机） vs 经济公式（PHSL·量纲化） | 28 | 2 | 8 | 30 | 0.000 | 显著分开 | 49-8-20 |
| SIR 仓室传播 vs 阈值级联（Watts） | 18 | 0 | 20 | 18 | 0.000 | 显著分开 | 26-1-50 |
| 经济公式（PHSL·量纲化） vs 阈值级联（Watts） | 32 | 6 | 0 | 38 | 0.000 | 显著分开 | 45-21-11 |
| 期望值传导（去随机） vs SIR 仓室传播 | 19 | 3 | 16 | 22 | 0.001 | 显著分开 | 22-7-48 |
| 固定概率级联（朴素基线） vs 阈值级联（Watts） | 27 | 8 | 3 | 35 | 0.002 | 显著分开 | 41-31-5 |
| SIR 仓室传播 vs 固定概率级联（朴素基线） | 24 | 11 | 3 | 35 | 0.041 | 显著分开 | 53-19-5 |
| 经济公式（PHSL·量纲化） vs 固定概率级联（朴素基线） | 25 | 12 | 1 | 37 | 0.047 | 显著分开 | 47-26-4 |
| 经济公式（PHSL·量纲化） vs SIR 仓室传播 | 18 | 18 | 2 | 36 | 1.000 | 不可区分 | 24-39-14 |

**为什么不给「上一位 vs 下一位」的链式表**：链式表只能看出相邻关系，而结论往往来自**不相邻**的一对（实测：两个模型显著赢过朴素基线，而链上紧邻基线的却是 SIR，两个模型跟基线根本不挨着）。只报链，读者会以为「基线没被赢过」。

**与朴素基线的对照**（唯一有先验意义的比较——一个传导机制若赢不过不建模的固定级联，它的额外复杂度就没有兑现）：

| 传导模型 vs 朴素基线 | 胜 | 负 | 平 | 表态数 | 双边 p | 判定 | 全案例 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 期望值传导（去随机） | 34 | 4 | 0 | 38 | 0.000 | 显著分开 | 63-12-2 |
| 经济公式（PHSL·量纲化） | 25 | 12 | 1 | 37 | 0.047 | 显著分开 | 47-26-4 |
| SIR 仓室传播 | 24 | 11 | 3 | 35 | 0.041 | 显著分开 | 53-19-5 |
| 阈值级联（Watts） | 8 | 27 | 3 | 35 | 0.002 | 显著分开 | 31-41-5 |

**三条读法，缺一条就会把这张表读反：**

1. **平局不进分母。** 两模型给出同一答案时，这个案例对「谁更好」没有表态；算成 0.5 票等于把「没测到」当成「打平」，会让 p 虚低。所以上表的「表态数」远小于案例总数——那才是真正在投票的案例数。
   **同理，没有区分力的案例不进分母**（更隐蔽的一类「没测到」）：所有模型给同一组答案时，它俩的胜负由舍入噪声决定；两个模型都答错而分差 1pp 时，「谁赢」也是噪声。这类案例放进分母，等于让噪声投票。
2. **数学门槛**：符号检验在 n 次全胜时 p = 2^(1−n)（n=5 → 0.0625、n=6 → 0.0313），所以**少于 6 个表态案例，无论赢多少次都不可能显著**。**所有正向配对都已跨过门槛**，不再有「差一个案例」的情形；下一步的提升不靠补同口径的案例，而靠换指标（`overlap@3` 只有四档，四档顶到天花板后加案例只是重复采样）。
3. **未做多重比较校正。** 5 个模型两两比是 10 次检验，按 α=0.05 有约 40% 概率至少撞出一次假阳性。所以这个 p 只能用来**否决**「A 优于 B」，不能用来**确立**它。要确立，得先固定比较对象（只跟基线比），而不是从榜上挑一对好看的。

**当前能证实的显著关系只有 9 条**：「期望值传导（去随机）」胜过「阈值级联（Watts）」（32 胜 1 负 5 平，p=0.000）；「期望值传导（去随机）」胜过「固定概率级联（朴素基线）」（34 胜 4 负 0 平，p=0.000）；「期望值传导（去随机）」胜过「经济公式（PHSL·量纲化）」（28 胜 2 负 8 平，p=0.000）；「SIR 仓室传播」胜过「阈值级联（Watts）」（18 胜 0 负 20 平，p=0.000）；「经济公式（PHSL·量纲化）」胜过「阈值级联（Watts）」（32 胜 6 负 0 平，p=0.000）；「期望值传导（去随机）」胜过「SIR 仓室传播」（19 胜 3 负 16 平，p=0.001）；「固定概率级联（朴素基线）」胜过「阈值级联（Watts）」（27 胜 8 负 3 平，p=0.002）；「SIR 仓室传播」胜过「固定概率级联（朴素基线）」（24 胜 11 负 3 平，p=0.041）；「经济公式（PHSL·量纲化）」胜过「固定概率级联（朴素基线）」（25 胜 12 负 1 平，p=0.047）。**除此之外，任何「某个模型更好」的说法都不成立**——包括榜首那个更高均值的模型，它与次席的配对比较没有跨过门槛。

**档位怎么读（这一列最容易读反）**：档位是**下界**，不是等级。档位 0 = 没有任何模型显著赢过它；档位 k = 至少有一个模型显著赢过它，且那个模型自己不低于 k−1。所以**「跨档」只说明有人赢了它，不说明它比低一档的差**：

- 经济公式（PHSL·量纲化）（档位 2）被 期望值传导（去随机） 显著压下；但它与**没有赢过它的模型**之间一律不可区分，所以不能拿档位反推「它比谁差」。
- SIR 仓室传播（档位 2）被 期望值传导（去随机） 显著压下；但它与**没有赢过它的模型**之间一律不可区分，所以不能拿档位反推「它比谁差」。
- 固定概率级联（朴素基线）（档位 3）被 期望值传导（去随机）、经济公式（PHSL·量纲化）、SIR 仓室传播 显著压下；但它与**没有赢过它的模型**之间一律不可区分，所以不能拿档位反推「它比谁差」。
- 阈值级联（Watts）（档位 4）被 期望值传导（去随机）、经济公式（PHSL·量纲化）、SIR 仓室传播、固定概率级联（朴素基线） 显著压下；但它与**没有赢过它的模型**之间一律不可区分，所以不能拿档位反推「它比谁差」。

**当前结论：第一档只有 期望值传导（去随机）。** 它与次席的配对比较达到了显著性，可以据此说它更好——但要连着上一条的「未做多重比较校正」一起读。

**怎么用这张表**：不要因为有效案例少就丢掉整个回测——「全体都对」的案例说明卡片本身刻画得对，那是有价值的证据。但它证明的是**卡片**，不是模型。反过来说，「全体都对」也可能是卡片太容易：如果受损排序直接由权重和边的关系类型决定，五个模型都会得到同一个答案，那这条案例测的是「拓扑读得对不对」。所以要说「哪个传导机制更好」，只能看**配对胜负是否显著**；要说「这个系统对不对」，看全案例均值。两个问题不能用同一个数字回答。

## 十三、时间切分（留出集）

**为什么要有这一节**：把 12 个案例一起算均分，等于让同一批案例既当「调参依据」又当「证明参数对」的证据——这是隐性泄漏。切分把案例按事件年份分开，只看**晚近案例**上机制是否还成立。

**必须同时说清它治不了什么**：参数此前确实是看着全部案例定的，切分是**事后切片**，不能倒回去改成「只用早期案例标定」。所以这一节回答的是「晚近案例上是否同样成立」，不是「无泄漏的泛化精度」。真正的无泄漏验证只能靠**前向登记**：把今天的结论冻结存盘，等事件发生后再回来打分。

切分线 **2018 年**：标定集 40 例（1930、1967、1970、1972、1973、1979、1980、1984、1987、1988、1990、1995、1997、1998、1999、2002、2004、2005、2007、2008、2010、2011、2012、2013、2014 + 1 例年份未知），留出集 37 例（2018、2019、2020、2021、2022、2023、2024）。

| 传导模型 | 标定集均值 | 留出集均值 | 差（留出 − 标定） | 案例数 |
| --- | --- | --- | --- | --- |
| 期望值传导（去随机） | 0.93 | 0.88 | -0.05 | 40 + 37 |
| 经济公式（PHSL·量纲化） | 0.84 | 0.79 | -0.05 | 40 + 37 |
| SIR 仓室传播 | 0.84 | 0.83 | -0.01 | 40 + 37 |
| 固定概率级联（朴素基线） | 0.78 | 0.74 | -0.04 | 40 + 37 |
| 阈值级联（Watts） | 0.69 | 0.61 | -0.08 | 40 + 37 |

参考模型「经济公式（PHSL·量纲化）」标定集 0.84（40 例）→ 留出集 0.79（37 例），差 -0.05，差在 ±0.15 以内，**两段不可区分**。这是支持「机制在两段时间上一致」的最强表述，也仅此而已。

判定门槛 ±0.15 的来源：overlap@3 只有 0 / 0.33 / 0.67 / 1.0 四个取值，留出集 7 例时一个案例换答案就移动均值约 0.05–0.33；取 0.15 意味着「至少三分之一的案例换了答案」才配叫差别。

## 十四、复现方式

```bash
python run_backtest.py
python run_backtest.py --holdout-from 2021   # 换切分线后重跑
```

基准集位于 `cards/*.yaml`，节点、边权、震中、史实排序与幅度均可逐条核对与修改。
