# 卡片签核待办

由 `python run_cards_todo.py` 生成，勿手改。

共 56 张卡：已签核 49、草稿 7、其它 0。

## 一、参照组进度

| 通道 | 现象类别 | 已签核 | 门槛 | 还差 | 草稿（不计入） |
| --- | --- | --- | --- | --- | --- |
| access | 贸易准入 | 7 | 5 | — | 0 |
| physical | 供应链断点 | 7 | 5 | — | 0 |
| physical | 航运通道 | 7 | 5 | — | 0 |
| price | 粮食价格 | 7 | 5 | — | 0 |
| price | 能源价格 | 7 | 5 | — | 0 |
| regulatory_cost | 合规成本 | 7 | 5 | — | 0 |
| regulatory_cost | 监管定价 | 7 | 5 | — | 0 |

**草稿不计入参照组**：草稿卡的数值是判断值，拿它当「同类先验」等于把没核过的数变成分布。要让它生效，只有一条路——逐张清空下面的待办并签核。

## 二、逐卡待办

签核要求：sources 至少一条可回溯书目；每个 actor 至少一条 evidence；每个 relation 至少一条 evidence；ground_truth.ranked 与史料排序一致；calibration 覆盖全部数值字段（sourced 或 judgment）。

### 美国 BIS 限制远程获取先进半导体（2026-11-19 生效）（`2026_bis_remote_compute_rule`）

- 现象类别 `（空）` · 通道 `access` · 待办 6 项
- [ ] 12 个数值字段既没声称出处、也没承认为判断值：asset_multiplier、buffer_days、commodity_import_share、control、export_markets、export_to_shock_share、gdp_usd_tn、indexation、net_exporter、self_sufficiency、stock_days、volatility
- [ ] calibration.sourced 为空：没有任何一个字段能由公开口径复算
- [ ] 节点缺 evidence：USA、CHN、SGP、MYS、THA、IDN、BRA、KOR
- [ ] 关系缺 evidence：USA→CHN、USA→SGP、USA→MYS、USA→THA、USA→IDN、USA→BRA、KOR→CHN
- [ ] 缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库
- [ ] 未声明 phenomenon：进不了同构参照组

查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：

| 字段 | 当前取值 | 状态 |
| --- | --- | --- |
| asset_multiplier | USA 1.6、CHN 2.0、SGP 1.9、MYS 2.0、THA 1.8、IDN 1.9、BRA 1.8、KOR 1.9 | **未归类**（既无出处也未承认） |
| buffer_days | CHN 60、SGP 45、MYS 40、THA 35、IDN 30、BRA 30 | **未归类**（既无出处也未承认） |
| commodity_import_share | USA 0.004、CHN 0.02、SGP 0.08、MYS 0.12、THA 0.1、IDN 0.05、BRA 0.02、KOR 0.06 | **未归类**（既无出处也未承认） |
| control | USA 75、CHN 30、SGP 8、MYS 6、THA 4、IDN 4、BRA 3、KOR 18 | **未归类**（既无出处也未承认） |
| export_markets | CHN 5、SGP 5、MYS 5、THA 5、IDN 5、BRA 6 | **未归类**（既无出处也未承认） |
| export_to_shock_share | CHN 0.147、SGP 0.11、MYS 0.13、THA 0.18、IDN 0.1、BRA 0.12 | **未归类**（既无出处也未承认） |
| gdp_usd_tn | USA 27.4、CHN 18.0、SGP 0.5、MYS 0.45、THA 0.55、IDN 1.4、BRA 2.2、KOR 1.9 | **未归类**（既无出处也未承认） |
| indexation | USA 0.3、CHN 0.3、SGP 0.3、MYS 0.3、THA 0.3、IDN 0.35、BRA 0.4、KOR 0.3 | **未归类**（既无出处也未承认） |
| net_exporter | USA 0、CHN 0、SGP 0、MYS 0、THA 0、IDN 0、BRA 0、KOR 0 | **未归类**（既无出处也未承认） |
| self_sufficiency | USA 0.9、CHN 0.35、SGP 0.05、MYS 0.1、THA 0.08、IDN 0.08、BRA 0.1、KOR 0.2 | **未归类**（既无出处也未承认） |
| stock_days | USA 90、CHN 60、SGP 45、MYS 40、THA 35、IDN 30、BRA 30、KOR 60 | **未归类**（既无出处也未承认） |
| volatility | USA 0.3、CHN 0.45、SGP 0.35、MYS 0.4、THA 0.4、IDN 0.4、BRA 0.4、KOR 0.35 | **未归类**（既无出处也未承认） |

### 欧盟碳边境调节机制全面征收（2026）（`2026_cbam_full_rollout`）

- 现象类别 `（空）` · 通道 `access` · 待办 6 项
- [ ] 11 个数值字段既没声称出处、也没承认为判断值：asset_multiplier、commodity_import_share、control、gdp_usd_tn、indexation、monthly_import_usd_bn、net_exporter、reserves_usd_bn、self_sufficiency、stock_days、volatility
- [ ] calibration.sourced 为空：没有任何一个字段能由公开口径复算
- [ ] 节点缺 evidence：EU、CHN、IND、TUR、RUS、KOR、BRA、USA
- [ ] 关系缺 evidence：EU→CHN、EU→IND、EU→TUR、EU→RUS、EU→KOR、EU→BRA、EU→USA、IND→USA、TUR→USA、CHN→IND
- [ ] 缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库
- [ ] 未声明 phenomenon：进不了同构参照组

查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：

| 字段 | 当前取值 | 状态 |
| --- | --- | --- |
| asset_multiplier | EU 2.0、CHN 2.0、IND 1.8、TUR 1.6、RUS 2.2、KOR 1.8、BRA 1.5、USA 1.6 | **未归类**（既无出处也未承认） |
| commodity_import_share | EU 0.02、CHN 0.02、IND 0.03、TUR 0.05、RUS 0.02、KOR 0.04、BRA 0.02、USA 0.02 | **未归类**（既无出处也未承认） |
| control | EU 25、CHN 20、IND 15、TUR 10、RUS 12、KOR 12、BRA 8、USA 30 | **未归类**（既无出处也未承认） |
| gdp_usd_tn | EU 18.5、CHN 18.0、IND 3.9、TUR 1.1、RUS 2.0、KOR 1.7、BRA 2.2、USA 27.4 | **未归类**（既无出处也未承认） |
| indexation | EU 0.3、CHN 0.3、IND 0.35、TUR 0.45、RUS 0.3、KOR 0.3、BRA 0.35、USA 0.3 | **未归类**（既无出处也未承认） |
| monthly_import_usd_bn | CHN 220、IND 60、TUR 30、RUS 25、KOR 55、BRA 25 | **未归类**（既无出处也未承认） |
| net_exporter | EU 0、CHN 0、IND 0、TUR 0、RUS 0、KOR 0、BRA 0、USA 0 | **未归类**（既无出处也未承认） |
| reserves_usd_bn | CHN 3200、IND 650、TUR 150、RUS 600、KOR 420、BRA 350 | **未归类**（既无出处也未承认） |
| self_sufficiency | EU 0.3、CHN 0.3、IND 0.25、TUR 0.2、RUS 0.6、KOR 0.2、BRA 0.5、USA 0.7 | **未归类**（既无出处也未承认） |
| stock_days | EU 0、CHN 0、IND 0、TUR 0、RUS 0、KOR 0、BRA 0、USA 45 | **未归类**（既无出处也未承认） |
| volatility | EU 0.35、CHN 0.45、IND 0.45、TUR 0.6、RUS 0.55、KOR 0.35、BRA 0.4、USA 0.3 | **未归类**（既无出处也未承认） |

### 关键矿产出口管制扩大（2026）（`2026_critical_minerals_controls`）

- 现象类别 `（空）` · 通道 `access` · 待办 6 项
- [ ] 12 个数值字段既没声称出处、也没承认为判断值：asset_multiplier、buffer_days、commodity_import_share、control、export_markets、export_to_shock_share、gdp_usd_tn、indexation、net_exporter、self_sufficiency、stock_days、volatility
- [ ] calibration.sourced 为空：没有任何一个字段能由公开口径复算
- [ ] 节点缺 evidence：CHN、USA、JPN、KOR、DEU、NLD、IND、AUS
- [ ] 关系缺 evidence：CHN→USA、CHN→JPN、CHN→KOR、CHN→DEU、CHN→NLD、CHN→IND、AUS→USA、AUS→JPN、CHN→AUS、USA→JPN、USA→KOR
- [ ] 缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库
- [ ] 未声明 phenomenon：进不了同构参照组

查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：

| 字段 | 当前取值 | 状态 |
| --- | --- | --- |
| asset_multiplier | CHN 2.0、USA 1.6、JPN 1.9、KOR 1.8、DEU 2.0、NLD 1.7、IND 1.8、AUS 1.5 | **未归类**（既无出处也未承认） |
| buffer_days | USA 45、JPN 60、KOR 70、DEU 55、NLD 30、IND 50 | **未归类**（既无出处也未承认） |
| commodity_import_share | CHN 0.005、USA 0.005、JPN 0.008、KOR 0.01、DEU 0.006、NLD 0.008、IND 0.006、AUS 0.004 | **未归类**（既无出处也未承认） |
| control | CHN 60、USA 30、JPN 15、KOR 12、DEU 12、NLD 10、IND 15、AUS 20 | **未归类**（既无出处也未承认） |
| export_markets | USA 8、JPN 6、KOR 6、DEU 8、NLD 6、IND 6 | **未归类**（既无出处也未承认） |
| export_to_shock_share | USA 0.07、JPN 0.176、KOR 0.2、DEU 0.057、NLD 0.028、IND 0.033 | **未归类**（既无出处也未承认） |
| gdp_usd_tn | CHN 18.0、USA 27.4、JPN 4.1、KOR 1.7、DEU 4.5、NLD 1.2、IND 3.9、AUS 1.7 | **未归类**（既无出处也未承认） |
| indexation | CHN 0.3、USA 0.3、JPN 0.3、KOR 0.3、DEU 0.3、NLD 0.3、IND 0.35、AUS 0.3 | **未归类**（既无出处也未承认） |
| net_exporter | CHN 0、USA 0、JPN 0、KOR 0、DEU 0、NLD 0、IND 0、AUS 1 | **未归类**（既无出处也未承认） |
| self_sufficiency | CHN 0.6、USA 0.4、JPN 0.05、KOR 0.05、DEU 0.05、NLD 0.05、IND 0.2、AUS 0.8 | **未归类**（既无出处也未承认） |
| stock_days | CHN 70、USA 45、JPN 60、KOR 70、DEU 55、NLD 30、IND 50、AUS 90 | **未归类**（既无出处也未承认） |
| volatility | CHN 0.4、USA 0.3、JPN 0.3、KOR 0.35、DEU 0.35、NLD 0.35、IND 0.45、AUS 0.3 | **未归类**（既无出处也未承认） |

### 欧美反数据中心建设的监管成本冲击（2026）（`2026_datacenter_backlash`）

- 现象类别 `（空）` · 通道 `regulatory_cost` · 待办 2 项
- [ ] 缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库
- [ ] 未声明 phenomenon：进不了同构参照组

查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：

| 字段 | 当前取值 | 状态 |
| --- | --- | --- |
| approved_capacity_share | MSFT 0.65、AMZN 0.6、DLR 0.18、EQIX 0.63、CRWV 0.37、GEV 0.7、CEG 0.6 | 已核（全节点） |
| asset_multiplier | VA_SCC 1.2、MSFT 1.8、AMZN 1.8、DLR 1.7、EQIX 1.7、CRWV 2.4、GEV 1.5、CEG 1.6 | 判断值，待查证 |
| control | VA_SCC 60 | 已核（全节点） |
| fixed_cost_share | MSFT 0.3、AMZN 0.3、DLR 0.45、EQIX 0.51、CRWV 0.4、GEV 0.45、CEG 0.5 | 判断值，待查证 |
| power | VA_SCC 60、MSFT 98、AMZN 95、DLR 70、EQIX 72、CRWV 68、GEV 78、CEG 76 | 判断值，待查证 |
| regulatory_burden | GEV 0.0、CEG 0.0 | 判断值，待查证 |
| volatility | VA_SCC 0.2、MSFT 0.25、AMZN 0.25、DLR 0.3、EQIX 0.3、CRWV 0.45、GEV 0.35、CEG 0.3 | 判断值，待查证 |

### 欧美反数据中心建设的准入否决冲击（2026-11 起）（`2026_datacenter_moratorium`）

- 现象类别 `（空）` · 通道 `access` · 待办 4 项
- [ ] 1 个数值字段既没声称出处、也没承认为判断值：control
- [ ] calibration.sourced 为空：没有任何一个字段能由公开口径复算
- [ ] 缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库
- [ ] 未声明 phenomenon：进不了同构参照组

查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：

| 字段 | 当前取值 | 状态 |
| --- | --- | --- |
| approved_capacity_share | CRWV 0.37、CIFR 0.17、ORCL 0.4、DLR 0.18、EQIX 0.63、MSFT 0.7、AMZN 0.65、GOOGL 0.65、GEV 0.7、CEG 0.6 | 判断值，待查证 |
| asset_multiplier | US_LOCAL 1.0、CRWV 2.4、CIFR 2.5、ORCL 2.0、DLR 1.7、EQIX 1.7、MSFT 1.8、AMZN 1.8、GOOGL 1.8、GEV 1.5、CEG 1.6 | 判断值，待查证 |
| buffer_days | （卡片级） | 判断值，待查证 |
| control | US_LOCAL 62 | **未归类**（既无出处也未承认） |
| fixed_cost_share | CRWV 0.4、CIFR 0.88、ORCL 0.62、DLR 0.45、EQIX 0.51、MSFT 0.3、AMZN 0.3、GOOGL 0.3、GEV 0.45、CEG 0.5 | 判断值，待查证 |
| power | US_LOCAL 78、CRWV 66、CIFR 34、ORCL 80、DLR 70、EQIX 72、MSFT 98、AMZN 95、GOOGL 96、GEV 78、CEG 76 | 判断值，待查证 |
| regulatory_burden | CRWV 0.0、CIFR 0.0、ORCL 0.0、DLR 0.0、EQIX 0.0、MSFT 0.0、AMZN 0.0、GOOGL 0.0、GEV 0.0、CEG 0.0 | 判断值，待查证 |
| volatility | US_LOCAL 0.15、CRWV 0.45、CIFR 0.55、ORCL 0.4、DLR 0.3、EQIX 0.28、MSFT 0.25、AMZN 0.25、GOOGL 0.28、GEV 0.35、CEG 0.32 | 判断值，待查证 |

### 霍尔木兹海峡关闭情景（2026）（`2026_hormuz_closure`）

- 现象类别 `（空）` · 通道 `price` · 待办 4 项
- [ ] 15 个数值字段既没声称出处、也没承认为判断值：asset_multiplier、commodity_import_share、control、domestic_pass_through、gdp_usd_tn、household_consumption_share、indexation、monthly_import_usd_bn、net_exporter、reserve_currency_issuer、reserves_usd_bn、self_sufficiency、stock_days、transit_import_share、volatility
- [ ] calibration.sourced 为空：没有任何一个字段能由公开口径复算
- [ ] 缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库
- [ ] 未声明 phenomenon：进不了同构参照组

查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：

| 字段 | 当前取值 | 状态 |
| --- | --- | --- |
| asset_multiplier | IRN 2.0、SAU 1.6、UAE 1.8、QAT 1.5、CHN 2.6、JPN 2.2、KOR 2.4、IND 2.3、DEU 2.0、USA 1.6 | **未归类**（既无出处也未承认） |
| commodity_import_share | IRN 0.02、SAU 0.02、UAE 0.02、QAT 0.01、CHN 0.023、JPN 0.024、KOR 0.041、IND 0.041、DEU 0.013、USA 0.02 | **未归类**（既无出处也未承认） |
| control | IRN 17.4、SAU 12、UAE 8、QAT 10、CHN 15、JPN 10、KOR 8、IND 10、DEU 12、USA 30 | **未归类**（既无出处也未承认） |
| domestic_pass_through | CHN 0.4、JPN 0.85、KOR 0.85、IND 0.8、DEU 0.9、USA 0.95 | **未归类**（既无出处也未承认） |
| gdp_usd_tn | IRN 0.4、SAU 1.07、UAE 0.5、QAT 0.24、CHN 17.8、JPN 4.2、KOR 1.7、IND 3.6、DEU 4.5、USA 27.4 | **未归类**（既无出处也未承认） |
| household_consumption_share | IRN 0.5、SAU 0.4、UAE 0.45、QAT 0.3、CHN 0.38、JPN 0.55、KOR 0.48、IND 0.6、DEU 0.5、USA 0.68 | **未归类**（既无出处也未承认） |
| indexation | IRN 0.3、SAU 0.3、UAE 0.3、QAT 0.3、CHN 0.3、JPN 0.3、KOR 0.3、IND 0.3、DEU 0.3、USA 0.3 | **未归类**（既无出处也未承认） |
| monthly_import_usd_bn | CHN 217、JPN 79、KOR 54、IND 62.5、DEU 133、USA 283 | **未归类**（既无出处也未承认） |
| net_exporter | IRN 1、SAU 1、UAE 1、QAT 1、CHN 0、JPN 0、KOR 0、IND 0、DEU 0、USA 0 | **未归类**（既无出处也未承认） |
| reserve_currency_issuer | CHN 0、JPN 1、KOR 0、IND 0、DEU 1、USA 1 | **未归类**（既无出处也未承认） |
| reserves_usd_bn | CHN 3789、JPN 1178、KOR 443、IND 735、DEU 553、USA 252 | **未归类**（既无出处也未承认） |
| self_sufficiency | IRN 1.0、SAU 1.0、UAE 1.0、QAT 1.0、CHN 0.3、JPN 0.005、KOR 0.005、IND 0.14、DEU 0.02、USA 0.7 | **未归类**（既无出处也未承认） |
| stock_days | IRN 60、SAU 90、UAE 90、QAT 60、CHN 120、JPN 208、KOR 200、IND 74、DEU 130、USA 125 | **未归类**（既无出处也未承认） |
| transit_import_share | CHN 0.45、JPN 0.9、KOR 0.7、IND 0.52、DEU 0.02、USA 0.04 | **未归类**（既无出处也未承认） |
| volatility | IRN 0.6、SAU 0.5、UAE 0.5、QAT 0.5、CHN 0.4、JPN 0.4、KOR 0.4、IND 0.45、DEU 0.35、USA 0.3 | **未归类**（既无出处也未承认） |

### 国际航运碳成本全面计入（2026）（`2026_shipping_carbon_levy`）

- 现象类别 `（空）` · 通道 `price` · 待办 6 项
- [ ] 9 个数值字段既没声称出处、也没承认为判断值：asset_multiplier、commodity_import_share、control、gdp_usd_tn、indexation、net_exporter、self_sufficiency、stock_days、volatility
- [ ] calibration.sourced 为空：没有任何一个字段能由公开口径复算
- [ ] 节点缺 evidence：IMO、CHN、USA、JPN、KOR、DEU、IND、BRA
- [ ] 关系缺 evidence：IMO→CHN、IMO→USA、IMO→JPN、IMO→KOR、IMO→DEU、IMO→IND、IMO→BRA、CHN→BRA
- [ ] 缺 ground_truth：没有史实基准的卡不能进回测，也不能进同构参照库
- [ ] 未声明 phenomenon：进不了同构参照组

查证工作表（逐字段去查，查到就移进 `calibration.sourced`）：

| 字段 | 当前取值 | 状态 |
| --- | --- | --- |
| asset_multiplier | IMO 1.0、CHN 2.0、USA 1.6、JPN 1.9、KOR 1.8、DEU 2.0、IND 1.8、BRA 1.5 | **未归类**（既无出处也未承认） |
| commodity_import_share | IMO 0.0、CHN 0.17、USA 0.14、JPN 0.21、KOR 0.41、DEU 0.43、IND 0.22、BRA 0.15 | **未归类**（既无出处也未承认） |
| control | IMO 55、CHN 20、USA 30、JPN 15、KOR 12、DEU 12、IND 15、BRA 8 | **未归类**（既无出处也未承认） |
| gdp_usd_tn | IMO 0.0、CHN 18.0、USA 27.4、JPN 4.1、KOR 1.7、DEU 4.5、IND 3.9、BRA 2.2 | **未归类**（既无出处也未承认） |
| indexation | IMO 0.0、CHN 0.3、USA 0.3、JPN 0.3、KOR 0.3、DEU 0.3、IND 0.35、BRA 0.35 | **未归类**（既无出处也未承认） |
| net_exporter | IMO 0、CHN 0、USA 0、JPN 0、KOR 0、DEU 0、IND 0、BRA 0 | **未归类**（既无出处也未承认） |
| self_sufficiency | IMO 1.0、CHN 0.3、USA 0.7、JPN 0.05、KOR 0.05、DEU 0.05、IND 0.25、BRA 0.5 | **未归类**（既无出处也未承认） |
| stock_days | IMO 365、CHN 70、USA 45、JPN 60、KOR 70、DEU 55、IND 50、BRA 60 | **未归类**（既无出处也未承认） |
| volatility | IMO 0.15、CHN 0.4、USA 0.3、JPN 0.3、KOR 0.35、DEU 0.35、IND 0.45、BRA 0.4 | **未归类**（既无出处也未承认） |

## 三、同类先验偏离（历史同构驱动输入）

有 27 张卡的数值落在同类（留一）区间之外或偏离中位 2 倍以上。
这不是错误清单，是**提问清单**：同类 6 例的中位是多少、你填的为什么不同。
阈值刻意粗（出界 / 2 倍）——n≈6 时 p10–p90 与极值几乎重合，
用分位数会给人「有精细把握」的错觉。

### `1972_soviet_grain_deal`（粮食价格 · 可用）

- [ ] `commodity_import_share` 与同类 29 个节点比：BGD 0.035（中位 0.012 的 2.9 倍）、EGY 0.045（中位 0.012 的 3.8 倍）；同类区间 [0, 0.055]，中位 0.012

### `1973_oil_crisis`（能源价格 · 可用）

- [ ] `commodity_import_share` 与同类 43 个节点比：SAU 0（中位 0.0188 的 0.0 倍）、IRN 0（中位 0.0188 的 0.0 倍） 等 4 处；同类区间 [0, 0.057]，中位 0.0188
- [ ] `self_sufficiency` 与同类 43 个节点比：SAU 1（中位 0.2 的 5.0 倍）、IRN 1（中位 0.2 的 5.0 倍） 等 10 处；同类区间 [0, 1]，中位 0.2

### `1979_second_oil_crisis`（能源价格 · 可用）

- [ ] `commodity_import_share` 与同类 45 个节点比：IRN 0（中位 0.015 的 0.0 倍）、SAU 0（中位 0.015 的 0.0 倍）；同类区间 [0, 0.057]，中位 0.015
- [ ] `self_sufficiency` 与同类 45 个节点比：IRN 1（中位 0.15 的 6.7 倍）、SAU 1（中位 0.15 的 6.7 倍） 等 8 处；同类区间 [0, 1]，中位 0.15

### `1990_gulf_war_oil`（能源价格 · 可用）

- [ ] `commodity_import_share` 与同类 47 个节点比：KOR 0.03（中位 0.0144 的 2.1 倍）、PHL 0.045（中位 0.0144 的 3.1 倍） 等 3 处；同类区间 [0, 0.057]，中位 0.0144
- [ ] `self_sufficiency` 与同类 47 个节点比：USA 0.45（中位 0.2 的 2.2 倍）、JPN 0.01（中位 0.2 的 0.0 倍） 等 5 处；同类区间 [0, 1]，中位 0.2

### `1995_96_grain_price_spike`（粮食价格 · 可用）

- [ ] `commodity_import_share` 与同类 28 个节点比：EGY 0.028（中位 0.012 的 2.3 倍）、BGD 0.03（中位 0.012 的 2.5 倍）；同类区间 [0, 0.055]，中位 0.012

### `2004_sox_404`（合规成本 · 可用）

- [ ] `fixed_cost_share` 与同类 28 个节点比：SMALL 0.88（出界）、MID 0.86（出界）；同类区间 [0.55, 0.85]，中位 0.7
- [ ] `regulatory_burden` 与同类 18 个节点比：SMALL 0.02（中位 0.007 的 2.9 倍）、BIG4 0（中位 0.007 的 0.0 倍） 等 5 处；同类区间 [0, 0.05]，中位 0.007

### `2005_hurricane_katrina`（能源价格 · 可用）

- [ ] `commodity_import_share` 与同类 48 个节点比：KOR 0.03（中位 0.0142 的 2.1 倍）、IND 0.032（中位 0.0142 的 2.3 倍） 等 3 处；同类区间 [0, 0.057]，中位 0.0142
- [ ] `self_sufficiency` 与同类 48 个节点比：USA 0.4（中位 0.175 的 2.3 倍）、JPN 0.01（中位 0.175 的 0.1 倍） 等 4 处；同类区间 [0, 1]，中位 0.175

### `2007_08_food_price_crisis`（粮食价格 · 可用）

- [ ] `commodity_import_share` 与同类 27 个节点比：EGY 0.03（中位 0.01 的 3.0 倍）、BGD 0.04（中位 0.01 的 4.0 倍） 等 4 处；同类区间 [0, 0.055]，中位 0.01

### `2008_oil_price_spike`（能源价格 · 可用）

- [ ] `commodity_import_share` 与同类 43 个节点比：SAU 0（中位 0.0146 的 0.0 倍）、RUS 0（中位 0.0146 的 0.0 倍） 等 8 处；同类区间 [0, 0.045]，中位 0.0146
- [ ] `self_sufficiency` 与同类 43 个节点比：SAU 1（中位 0.05 的 20.0 倍）、RUS 1（中位 0.05 的 20.0 倍） 等 8 处；同类区间 [0, 1]，中位 0.05
- [ ] `fixed_cost_share` 与同类 27 个节点比：PAK 0.85（出界）、ZAF 0.82（出界） 等 7 处；同类区间 [0, 0.6]，中位 0

### `2010_iceland_ash`（航运通道 · 可用）

- [ ] `buffer_days` 与同类 35 个节点比：EXPORT_AIR 10（出界）、PHARMA 7（出界）；同类区间 [15, 365]，中位 67（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）

### `2010_reach_registration`（合规成本 · 可用）

- [ ] `regulatory_burden` 与同类 19 个节点比：SPEC_SME 0.03（中位 0.004 的 7.5 倍）、IMPORTER 0.05（出界） 等 5 处；同类区间 [0, 0.04]，中位 0.004

### `2010_russia_wheat_ban`（粮食价格 · 可用）

- [ ] `commodity_import_share` 与同类 22 个节点比：RUS 0（出界）、DZA 0.008（中位 0.021 的 0.4 倍） 等 9 处；同类区间 [0.008, 0.055]，中位 0.021

### `2011_durbin_interchange`（合规成本 · 可用）

- [ ] `regulatory_burden` 与同类 18 个节点比：REGIONAL 0.03（中位 0.007 的 4.3 倍）、BIGBANK 0.015（中位 0.007 的 2.1 倍） 等 6 处；同类区间 [0, 0.05]，中位 0.007

### `2011_thai_flood`（供应链断点 · 可用）

- [ ] `control` 与同类 6 个节点（不含震中）比：NIDEC 70（出界）、STX 35（出界）；同类区间 [15, 30]，中位 22.5

### `2012_spain_solar_moratorium`（监管定价 · 可用）

- [ ] `fixed_cost_share` 与同类 25 个节点比：INVESTOR 0.2（出界）；同类区间 [0.3, 0.75]，中位 0.6

### `2012_us_drought`（粮食价格 · 可用）

- [ ] `buffer_days` 与同类 21 个节点比：CHN 180（出界）；同类区间 [30, 120]，中位 60（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）

### `2013_eu_china_solar_undertaking`（贸易准入 · 可用）

- [ ] `fixed_cost_share` 与同类 21 个节点比：EUDEV 0.35（出界）；同类区间 [0.4, 0.85]，中位 0.75

### `2018_gdpr_consent`（合规成本 · 可用）

- [ ] `regulatory_burden` 与同类 20 个节点比：SMALLPUB 0.02（中位 0.003 的 6.7 倍）、ADTECH 0.04（中位 0.003 的 13.3 倍） 等 4 处；同类区间 [0, 0.05]，中位 0.003

### `2018_trade_war`（贸易准入 · 可用）

- [ ] `buffer_days` 与同类 8 个节点比：USA 17（出界）、CHN 365（出界） 等 7 处；同类区间 [60, 120]，中位 90（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）

### `2018_us_washer_safeguard`（贸易准入 · 可用）

- [ ] `fixed_cost_share` 与同类 24 个节点比：US_CONSUMER 0.85（出界）；同类区间 [0.35, 0.82]，中位 0.55

### `2019_japan_korea_materials`（供应链断点 · 可用）

- [ ] `buffer_days` 与同类 25 个节点比：KOR 9（出界）；同类区间 [13, 75]，中位 45（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）

### `2021_china_renewable_parity`（监管定价 · 可用）

- [ ] `fixed_cost_share` 与同类 25 个节点比：CN_GRID 0.75（出界）；同类区间 [0.2, 0.7]，中位 0.6

### `2021_chip_shortage`（供应链断点 · 可用）

- [ ] `buffer_days` 与同类 19 个节点比：TSMC 58（出界）、SAMSUNG 65（出界） 等 6 处；同类区间 [9, 45]，中位 22（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）
- [ ] `fixed_cost_share` 与同类 10 个节点比：TSMC 0.25（出界）、SAMSUNG 0（出界） 等 10 处；同类区间 [0.3, 0.7]，中位 0.6

### `2021_global_gas_crunch`（能源价格 · 可用）

- [ ] `self_sufficiency` 与同类 48 个节点比：GBR 0.5（中位 0.1 的 5.0 倍）、CHN 0.55（中位 0.1 的 5.5 倍）；同类区间 [0, 1]，中位 0.1

### `2022_europe_energy`（能源价格 · 可用）

- [ ] `commodity_import_share` 与同类 44 个节点比：RUS 0（中位 0.0184 的 0.0 倍）、NOR 0（中位 0.0184 的 0.0 倍） 等 4 处；同类区间 [0, 0.057]，中位 0.0184
- [ ] `buffer_days` 与同类 32 个节点比：USA 27（出界）；同类区间 [30, 365]，中位 81（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）
- [ ] `self_sufficiency` 与同类 44 个节点比：RUS 1（中位 0.125 的 8.0 倍）、DEU 0.05（中位 0.125 的 0.4 倍） 等 8 处；同类区间 [0, 1]，中位 0.125
- [ ] `fixed_cost_share` 与同类 28 个节点比：RUS 0.6（中位 0.125 的 4.8 倍）、DEU 0（中位 0.125 的 0.0 倍） 等 9 处；同类区间 [0, 0.85]，中位 0.125

### `2022_ukraine_grain_corridor`（粮食价格 · 可用）

- [ ] `commodity_import_share` 与同类 28 个节点比：EGY 0.03（中位 0.0105 的 2.9 倍）、LBN 0.055（出界）；同类区间 [0, 0.045]，中位 0.0105

### `2023_red_sea_shipping`（航运通道 · 可用）

- [ ] `buffer_days` 与同类 31 个节点比：CHN 365（出界）、SAU 365（出界）；同类区间 [7, 240]，中位 60（缓冲口径可能因卡而异：库存天数 / 进口覆盖 / 准入天数，跨卡比较仅供参考）

## 四、实验性签核：结项状态

29 张实验性签核卡中：**29 张已结项**（承重字段全部有归属），0 张仍有未归属的承重字段，0 张未登记承重字段。

「结项」的含义是**每个会改变结论的数字都有交代**——查到了（sourced / node_sourced），或用论证说清为什么查不到（reasoned）。它**不等于**数值都对，也**不等于** human 签核。

### 已结项

| 卡 | 现象类别 | 承重字段（凭什么） |
| --- | --- | --- |
| `1999_taiwan_earthquake` | 供应链断点 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2020_auto_chip_crunch` | 供应链断点 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2022_fertilizer_shortage` | 供应链断点 | control（论证·无统计）、fixed_cost_share（论证·代理校验） |
| `2010_dodd_frank` | 合规成本 | approved_capacity_share（论证·无统计）、control（论证·无统计）、fixed_cost_share（论证·代理校验） |
| `2013_basel3_capital` | 合规成本 | fixed_cost_share（论证·代理校验） |
| `2018_mifid2` | 合规成本 | fixed_cost_share（论证·代理校验） |
| `2012_germany_eeg_cut` | 监管定价 | control（论证·无统计） |
| `2012_japan_fit_cut` | 监管定价 | control（论证·无统计） |
| `2012_spain_solar_moratorium` | 监管定价 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2013_spain_solar_tax` | 监管定价 | fixed_cost_share（论证·代理校验） |
| `2021_china_renewable_parity` | 监管定价 | fixed_cost_share（论证·代理校验） |
| `2022_italy_superbonus` | 监管定价 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `1972_soviet_grain_deal` | 粮食价格 | commodity_import_share（部分节点已核）、price_shock.multiple（已核·卡片级） |
| `1988_us_drought` | 粮食价格 | buffer_days（论证·无统计）、price_shock.multiple（已核·卡片级） |
| `1995_96_grain_price_spike` | 粮食价格 | buffer_days（论证·无统计）、control（论证·无统计） |
| `2007_08_food_price_crisis` | 粮食价格 | buffer_days（论证·无统计）、control（论证·无统计） |
| `2012_us_drought` | 粮食价格 | commodity_import_share（部分节点已核）、price_shock.multiple（已核·卡片级） |
| `2022_ukraine_grain_corridor` | 粮食价格 | buffer_days（论证·无统计） |
| `1990_gulf_war_oil` | 能源价格 | buffer_days（论证·无统计）、control（论证·无统计） |
| `2005_hurricane_katrina` | 能源价格 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2021_global_gas_crunch` | 能源价格 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `1967_suez_closure` | 航运通道 | buffer_days（论证·无统计） |
| `1984_tanker_war` | 航运通道 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2010_iceland_ash` | 航运通道 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2021_suez_ever_given` | 航运通道 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2022_mississippi_drought` | 航运通道 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2024_panama_drought` | 航运通道 | buffer_days（论证·无统计）、control（论证·无统计） |
| `2010_china_rare_earth` | 贸易准入 | **承重 0**：±30% 扰动任一判断字段，受损前三都不变 |
| `2022_us_chip_export_control` | 贸易准入 | control（论证·无统计）、export_markets（论证·无统计） |

重核路径：`python run_signoff_kit.py --record` 重算并登记承重字段；字段查到出处就移入 `sourced` / `node_sourced`，查不到就写 `reasoned`。

## 五、小结

当前没有待办清空的草稿卡。
签核动作**不应由生成这批卡的脚本或模型完成**：`verify_payload` 要求字段级引用校验通过，而引用是否成立只能由查过史料的人判断。
