# `fixed_cost_share` 口径表态率

`settle_costs` 的恒等式 `profit = (revenue − share) / (1 − share)` 要求 `share` 是**成本率**。这个表只统计「有没有声明它是哪种成本率」，不含对数值的评判。

## 一、总览

| 项 | 值 |
|---|---|
| 声明了该字段的节点 | 76 |
| 其中写了 `cost_caliber` | 17（22.4%） |
| 未表态 | 59 |

按口径分组：

| 口径 | 节点数 |
|---|---|
| `cash_operating` | 17 |

## 二、按卡看：值同质 ⇒ 口径是整张卡的事

同一张卡的节点值落在窄区间里，说明它们是同一套判断写下来的——**不会只反一个节点**。所以口径该按卡核查，不按节点。值域窄且中位停在 0.4–0.55 附近的，多半是「重资产给 0.5 上下」这类判断，不是对财报反算出来的（见第四节实测）。

| 卡 | 非零节点 | 值域 | 中位 | 已表态 | 进回测 | 状态 |
|---|---|---|---|---|---|---|
| `1973_oil_crisis` | 2 | 0.25–0.30 | 0.28 | 无 | 是 | verified |
| `1979_second_oil_crisis` | 2 | 0.30–0.35 | 0.32 | 无 | 是 | verified |
| `2013_eu_china_solar_undertaking` | 8 | 0.35–0.60 | 0.55 | 无 | 是 | verified |
| `2019_china_volume_procurement` | 7 | 0.40–0.45 | 0.42 | 无 | 是 | verified |
| `2021_chip_shortage` | 1 | 0.25 | 0.25 | 无 | 是 | verified |
| `2022_europe_energy` | 1 | 0.60 | 0.60 | 无 | 是 | verified |
| `2023_nem3_california_solar` | 7 | 0.50–0.70 | 0.55 | 无 | 是 | verified |
| `2026_datacenter_backlash` | 7 | 0.30–0.51 | 0.45 | 全部 | 否 | draft |
| `2026_datacenter_moratorium` | 10 | 0.30–0.88 | 0.45 | 全部 | 否 | draft |

## 三、未表态的逐节点清单（附录）

「代价」= 收入掉 30% 时，`net(0.70, share)` 与 `net(0.70, 1−share)` 的利润比之差。**它不是优先级**：这个差值对靠近 0 或 1 的值单调放大（0.5 处恒为 0），所以只在该卡已被怀疑整体填反时，用来读「错到什么程度」。

| 卡 | 节点 | 现值 | 代价(pp) | 进回测 | 状态 |
|---|---|---|---|---|---|
| `1973_oil_crisis`★ | `SAU` | 0.30 | +52.1 | 是 | verified |
| `1973_oil_crisis`★ | `IRN` | 0.25 | +55.0 | 是 | verified |
| `1979_second_oil_crisis`★ | `IRN` | 0.35 | +39.6 | 是 | verified |
| `1979_second_oil_crisis`★ | `SAU` | 0.30 | +52.1 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `LDK` | 0.60 | +25.0 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `SWVK` | 0.60 | +25.0 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `SUNE` | 0.55 | +12.1 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `YGE` | 0.55 | +12.1 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `TWN` | 0.55 | +12.1 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `TSL` | 0.50 | +0.0 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `JKS` | 0.48 | +4.8 | 是 | verified |
| `2013_eu_china_solar_undertaking`★ | `EUDEV` | 0.35 | +39.6 | 是 | verified |
| `2019_china_volume_procurement`★ | `德展` | 0.45 | +12.1 | 是 | verified |
| `2019_china_volume_procurement`★ | `信立泰` | 0.45 | +12.1 | 是 | verified |
| `2019_china_volume_procurement`★ | `华海` | 0.45 | +12.1 | 是 | verified |
| `2019_china_volume_procurement`★ | `京新` | 0.42 | +19.7 | 是 | verified |
| `2019_china_volume_procurement`★ | `乐普` | 0.42 | +19.7 | 是 | verified |
| `2019_china_volume_procurement`★ | `中生` | 0.40 | +25.0 | 是 | verified |
| `2019_china_volume_procurement`★ | `石药` | 0.40 | +25.0 | 是 | verified |
| `2021_chip_shortage`★ | `TSMC` | 0.25 | +55.0 | 是 | verified |
| `2022_europe_energy`★ | `RUS` | 0.60 | +25.0 | 是 | verified |
| `2023_nem3_california_solar`★ | `IOU` | 0.70 | +52.1 | 是 | verified |
| `2023_nem3_california_solar`★ | `RUN` | 0.60 | +25.0 | 是 | verified |
| `2023_nem3_california_solar`★ | `SUNW` | 0.55 | +12.1 | 是 | verified |
| `2023_nem3_california_solar`★ | `SPWR` | 0.55 | +12.1 | 是 | verified |
| `2023_nem3_california_solar`★ | `TSLA` | 0.55 | +12.1 | 是 | verified |
| `2023_nem3_california_solar`★ | `SEDG` | 0.50 | +0.0 | 是 | verified |
| `2023_nem3_california_solar`★ | `ENPH` | 0.50 | +0.0 | 是 | verified |

## 四、怎么核（含 2026-11-13 的实测对照）

判据不是「值像不像」，而是**能不能对上年报**：取该公司当期营业收入与调整后 EBITDA，`1 − EBITDA/收入` 就是模型要的数（两张数据中心卡就是这么核的）。能算出来的填 `cash_operating`，算不出来的（国家主体、财政刚性支出）填 `judgment`。

**注意「1 − 毛利率」不是这个数。** 毛利率只扣营业成本，漏掉销售/管理/研发；对销售费用率三成的行业（制药、消费品），两种口径能差 40pp。2026-11-13 核了 `2019_china_volume_procurement` 的三家公开年报：

| 公司（2018 年报） | 毛利率 | `1 − 毛利率` | 卡上填的 |
|---|---|---|---|
| 信立泰（002294） | 79.89% | 0.20 | 0.45 |
| 石药集团（01093） | 66.16% | 0.34 | 0.40 |
| 中国生物制药（01177） | 79.91% | 0.20 | 0.40 |

三家填的都是 0.40–0.45，与各自的 0.20/0.34/0.20 **毫无对应关系**——说明这七个数不是逐家反算的，是照「重资产给 0.5 上下」拍的（卡片自己的 `calibration.judgment` 也这么写）。所以这张卡的正确标注是 `judgment`，而不是任何一种会计口径；它的问题不是口径反了，是**值估松了**。

**国家主体不能对财报。** 1973/1979 的 SAU、IRN 与 2022 的 RUS 填的是「石油收入里降不下来的那部分」（开采成本 + 财政刚性支出），它不是任何一种企业会计口径，只能填 `judgment`——但它的**方向仍然必须是成本率**（1 − 剩余 = 降不下来的部分），这一点和 margin 混淆时同样会翻车。

