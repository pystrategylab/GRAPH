# 签核工具包（最小必查集）

由 `python run_signoff_kit.py` 生成，勿手改。

扰动幅度 ±30%；幅度门槛 1pp。判据：改了这个字段后**受损前三的集合变了** ⇒ 承重。

分析对象含**草稿卡**与**实验性签核的卡**：后者已经是 verified，但承重字段同样未查证——签核改的是状态，不是数字来源。

**本工具不签核，也不判断查到的值对不对。** 它只回答「最该先查哪几个」。

### 1999 台湾集集地震（全球电子供应链断点）（`1999_taiwan_earthquake`）

- 判断字段 5 个 → **承重 0** / 改幅度 3 / 惰性 2
- 建议查证（改强度不改排序）：control、fixed_cost_share、volatility
- 本卡无影响，可留 judgment：approved_capacity_share、power

### 2020—2021 汽车芯片断供（`2020_auto_chip_crunch`）

- 判断字段 3 个 → **承重 0** / 改幅度 2 / 惰性 1
- 建议查证（改强度不改排序）：control、fixed_cost_share
- 本卡无影响，可留 judgment：approved_capacity_share

### 2022 全球化肥短缺（天然气→合成氨断链）（`2022_fertilizer_shortage`）

- 判断字段 3 个 → **承重 2** / 改幅度 0 / 惰性 1
- 已论证（不可查，见 `calibration.reasoned`）：control、fixed_cost_share
- 本卡无影响，可留 judgment：approved_capacity_share

### 2010 多德-弗兰克法案（社区银行合规成本）（`2010_dodd_frank`）

- 判断字段 5 个 → **承重 3** / 改幅度 0 / 惰性 2
- 已论证（不可查，见 `calibration.reasoned`）：approved_capacity_share、control、fixed_cost_share
- 本卡无影响，可留 judgment：power、volatility

### 2013—2019 巴塞尔 III 资本与流动性要求（`2013_basel3_capital`）

- 判断字段 3 个 → **承重 1** / 改幅度 2 / 惰性 0
- 已论证（不可查，见 `calibration.reasoned`）：fixed_cost_share
- 建议查证（改强度不改排序）：approved_capacity_share、control

### 2018 MiFID II（欧盟金融工具市场指令二）（`2018_mifid2`）

- 判断字段 3 个 → **承重 1** / 改幅度 2 / 惰性 0
- 已论证（不可查，见 `calibration.reasoned`）：fixed_cost_share
- 建议查证（改强度不改排序）：approved_capacity_share、control

### 2012 德国 EEG 补贴下调（光伏参与权重新定价）（`2012_germany_eeg_cut`）

- 判断字段 5 个 → **承重 1** / 改幅度 2 / 惰性 2
- 已论证（不可查，见 `calibration.reasoned`）：control
- 建议查证（改强度不改排序）：approved_capacity_share、fixed_cost_share
- 本卡无影响，可留 judgment：power、volatility

### 2012—2014 日本 FIT 上网电价下调（`2012_japan_fit_cut`）

- 判断字段 3 个 → **承重 1** / 改幅度 2 / 惰性 0
- 已论证（不可查，见 `calibration.reasoned`）：control
- 建议查证（改强度不改排序）：approved_capacity_share、fixed_cost_share

### 2012 西班牙光伏补贴暂停与追溯削减（`2012_spain_solar_moratorium`）

- 判断字段 5 个 → **承重 0** / 改幅度 3 / 惰性 2
- 建议查证（改强度不改排序）：approved_capacity_share、control、fixed_cost_share
- 本卡无影响，可留 judgment：power、volatility

### 2013 西班牙「太阳能税」（自发自用收费）（`2013_spain_solar_tax`）

- 判断字段 3 个 → **承重 1** / 改幅度 2 / 惰性 0
- 已论证（不可查，见 `calibration.reasoned`）：fixed_cost_share
- 建议查证（改强度不改排序）：approved_capacity_share、control

### 2021 中国可再生能源补贴退坡与平价上网（`2021_china_renewable_parity`）

- 判断字段 3 个 → **承重 1** / 改幅度 2 / 惰性 0
- 已论证（不可查，见 `calibration.reasoned`）：fixed_cost_share
- 建议查证（改强度不改排序）：approved_capacity_share、control

### 2022—2023 意大利 Superbonus 收紧（建筑能效补贴退坡）（`2022_italy_superbonus`）

- 判断字段 3 个 → **承重 0** / 改幅度 3 / 惰性 0
- 建议查证（改强度不改排序）：approved_capacity_share、control、fixed_cost_share

### 1972 苏联大规模购粮（小麦价格翻倍）（`1972_soviet_grain_deal`）

- 判断字段 9 个 → **承重 2** / 改幅度 2 / 惰性 5
- 必须查证（错则排序变）：commodity_import_share、price_shock.multiple
- 建议查证（改强度不改排序）：buffer_days、control
- 本卡无影响，可留 judgment：commodity_export_share、gdp_usd_tn、net_exporter、power、producer_impairment

### 1988 美国大旱（粮食价格冲击）（`1988_us_drought`）

- 判断字段 7 个 → **承重 2** / 改幅度 0 / 惰性 5
- 必须查证（错则排序变）：price_shock.multiple
- 已论证（不可查，见 `calibration.reasoned`）：buffer_days
- 本卡无影响，可留 judgment：commodity_export_share、commodity_import_share、control、gdp_usd_tn、producer_impairment

### 1995—1996 全球谷物价格冲高（`1995_96_grain_price_spike`）

- 判断字段 7 个 → **承重 2** / 改幅度 0 / 惰性 5
- 已论证（不可查，见 `calibration.reasoned`）：buffer_days、control
- 本卡无影响，可留 judgment：commodity_export_share、commodity_import_share、gdp_usd_tn、price_shock.multiple、producer_impairment

### 2007—2008 全球粮食价格危机（出口禁令叠加）（`2007_08_food_price_crisis`）

- 判断字段 8 个 → **承重 2** / 改幅度 2 / 惰性 4
- 已论证（不可查，见 `calibration.reasoned`）：buffer_days、control
- 建议查证（改强度不改排序）：commodity_import_share、price_shock.multiple
- 本卡无影响，可留 judgment：commodity_export_share、gdp_usd_tn、net_exporter、power

### 2012 美国中西部干旱（玉米大豆减产）（`2012_us_drought`）

- 判断字段 8 个 → **承重 2** / 改幅度 2 / 惰性 4
- 必须查证（错则排序变）：commodity_import_share、price_shock.multiple
- 建议查证（改强度不改排序）：buffer_days、control
- 本卡无影响，可留 judgment：commodity_export_share、gdp_usd_tn、power、producer_impairment

### 2022 乌克兰粮食出口受阻（黑海走廊）（`2022_ukraine_grain_corridor`）

- 判断字段 6 个 → **承重 1** / 改幅度 2 / 惰性 3
- 已论证（不可查，见 `calibration.reasoned`）：buffer_days
- 建议查证（改强度不改排序）：control、price_shock.multiple
- 本卡无影响，可留 judgment：commodity_export_share、commodity_import_share、gdp_usd_tn

### 1990 海湾战争油价冲击（伊拉克入侵科威特）（`1990_gulf_war_oil`）

- 判断字段 8 个 → **承重 2** / 改幅度 2 / 惰性 4
- 必须查证（错则排序变）：buffer_days
- 已论证（不可查，见 `calibration.reasoned`）：control
- 建议查证（改强度不改排序）：price_shock.multiple、self_sufficiency
- 本卡无影响，可留 judgment：commodity_export_share、commodity_import_share、gdp_usd_tn、power

### 2005 卡特里娜飓风（墨西哥湾油气停产）（`2005_hurricane_katrina`）

- 判断字段 7 个 → **承重 0** / 改幅度 3 / 惰性 4
- 建议查证（改强度不改排序）：buffer_days、control、price_shock.multiple
- 本卡无影响，可留 judgment：commodity_export_share、commodity_import_share、gdp_usd_tn、self_sufficiency

### 2021 全球天然气短缺（LNG 争夺）（`2021_global_gas_crunch`）

- 判断字段 8 个 → **承重 0** / 改幅度 5 / 惰性 3
- 建议查证（改强度不改排序）：buffer_days、commodity_import_share、control、price_shock.multiple、self_sufficiency
- 本卡无影响，可留 judgment：commodity_export_share、gdp_usd_tn、reserve_currency_issuer

### 1967—1975 苏伊士运河关闭（八年）（`1967_suez_closure`）

- 判断字段 3 个 → **承重 1** / 改幅度 1 / 惰性 1
- 已论证（不可查，见 `calibration.reasoned`）：buffer_days
- 建议查证（改强度不改排序）：control
- 本卡无影响，可留 judgment：gdp_usd_tn

### 1984—1988 两伊「油轮战」（波斯湾航运风险）（`1984_tanker_war`）

- 判断字段 4 个 → **承重 0** / 改幅度 2 / 惰性 2
- 建议查证（改强度不改排序）：buffer_days、control
- 本卡无影响，可留 judgment：gdp_usd_tn、reserve_currency_issuer

### 2010 冰岛火山灰（欧洲空运中断）（`2010_iceland_ash`）

- 判断字段 2 个 → **承重 0** / 改幅度 2 / 惰性 0
- 建议查证（改强度不改排序）：buffer_days、control

### 2021 长赐号搁浅堵塞苏伊士运河（`2021_suez_ever_given`）

- 判断字段 4 个 → **承重 0** / 改幅度 0 / 惰性 4
- 本卡无影响，可留 judgment：buffer_days、control、gdp_usd_tn、power

### 2022 密西西比河水位下降（内河航运中断）（`2022_mississippi_drought`）

- 判断字段 3 个 → **承重 0** / 改幅度 2 / 惰性 1
- 建议查证（改强度不改排序）：buffer_days、control
- 本卡无影响，可留 judgment：gdp_usd_tn

### 2023—2024 巴拿马运河干旱限行（`2024_panama_drought`）

- 判断字段 4 个 → **承重 2** / 改幅度 0 / 惰性 2
- 已论证（不可查，见 `calibration.reasoned`）：buffer_days、control
- 本卡无影响，可留 judgment：gdp_usd_tn、power

### 2010—2013 中国稀土出口限制（`2010_china_rare_earth`）

- 判断字段 5 个 → **承重 0** / 改幅度 3 / 惰性 2
- 建议查证（改强度不改排序）：control、export_markets、export_to_shock_share
- 本卡无影响，可留 judgment：buffer_days、gdp_usd_tn

### 2022 美国对华先进芯片出口管制（`2022_us_chip_export_control`）

- 判断字段 4 个 → **承重 2** / 改幅度 1 / 惰性 1
- 已论证（不可查，见 `calibration.reasoned`）：control、export_markets
- 建议查证（改强度不改排序）：export_to_shock_share
- 本卡无影响，可留 judgment：buffer_days

## 汇总

29 张待清账卡共 141 个判断字段，其中**承重 29 个**（约 21%），已论证 23 个，**实际待查 6 个**。

这就是签核的真实工作量：不是把每个字段都查清，而是把**承重的那些**查清、其余标注为判断值并说明为什么它可以留在 judgment 里。

### 承重字段的可查性

| 字段 | 承重次数 | 已论证 | 可查性 | 怎么处理 |
| --- | --- | --- | --- | --- |
| control | 9 | 9 | 不可查 | 关键环节供给份额，无公开统计；只能写论证 |
| buffer_days | 7 | 6 | 按年代 | 有储备/库存序列，但覆盖的是成员国与全球口径，不是逐国 |
| fixed_cost_share | 6 | 6 | 半可查 | 有代理指标（银行 CIR / 公用事业成本率），但口径是总成本率，只能做区间校验 |
| price_shock.multiple | 3 | 0 | 可查 | 商品价格年度/月度序列 |
| commodity_import_share | 2 | 0 | 可查 | UN Comtrade 进口额 ÷ World Bank GDP（口径需先定：哪一类账单） |
| approved_capacity_share | 1 | 1 | 半可查 | 监管批复文件，需逐项核对 |
| export_markets | 1 | 1 | 可查 | 海关统计的出口市场数 |

**「不可查」不等于可以不管**：它意味着这个字段永远只能靠论证，所以必须把推理链写进卡片 notes，让人能审、能反驳——而不是指望某天有人从年鉴里把它查出来。

