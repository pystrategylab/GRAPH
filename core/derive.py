"""派生字段：把「声明值」换成「可复算的计算值」。

为什么需要这一层：
    ``buffer_days`` 之前是人工声明的分数（"缓冲 22"），既不知道 22 代表什么，
    也无法复核。现在它由两个可观测输入算出来，并记录用了哪条公式、哪个分支：

    import_cover  = 30 × 外储(十亿美元) ÷ 月度进口额(十亿美元/月)   → 天
    cash_runway   = 现金(十亿美元) ÷ 日均运营支出(十亿美元/天)      → 天

三条回落顺序（每条都写进 ``basis``，卡片里原样保存）：
    1. 直接观测（``stock_days``，如 IEA 战略储备天数）优先；
    2. 有输入就按公式算；
    3. 都没有才退回卡片里声明的 ``buffer_days``，并标注为估计值。

这样"22 天"永远能回答三个问题：数字从哪来、按什么公式、哪一步是估计的。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

DAYS_PER_MONTH = 30.0
MIN_DAYS = 0.0
#: 库存天数本身的观测上限。超过一年基本是填错了（把「多年储备」当成了「库存天数」）。
MAX_DAYS = 365.0
#: **经通道折减后的有效覆盖**上限，独立于 ``MAX_DAYS``。
#:
#: 这两个量不是同一件事：``MAX_DAYS`` 限的是「你库里有多少货」，而折减后的数是
#: 「这份货能顶住**这一条通道**断多久」。只有 5% 的进口走霍尔木兹的国家，
#: 45 天库存对这条通道就等于 900 天覆盖——这是正确结论，不是填错。
#:
#: ★ 若沿用 ``MAX_DAYS``，低依赖国会全部撞在上限 365.0 上，**被压成假并列**，
#: 而那正是本项目反复踩的「用上限制造等价类」。仍给 10 年上界，只为防止
#: ``transit_import_share`` 被填成 0.005 时算出天文数字把浮点吃掉。
MAX_EFFECTIVE_DAYS = 3650.0
#: ``transit_import_share`` 的下限。填 0 会让除法发散；0.01 已是「这条通道无关紧要」。
MIN_TRANSIT_SHARE = 0.01


@dataclass(frozen=True)
class Derived:
    """一次派生计算的结果与过程。"""

    value: float
    unit: str
    formula: str
    basis: str  # observed | computed | declared
    inputs: dict[str, Any]

    def record(self, entity: str, field: str, digits: int = 1) -> dict[str, Any]:
        """``digits`` 默认 1 是给"天数"用的（缓冲类派生全是天数）。

        比例类派生（如 ``commodity_import_share`` ≈ 0.02）必须传 4——
        否则留档值会被舍成 0.0，而 formula 又摆在那里，读者会以为程序算错了。
        """
        return {
            "entity": entity,
            "field": field,
            "value": round(self.value, digits),
            "unit": self.unit,
            "formula": self.formula,
            "basis": self.basis,
            "inputs": self.inputs,
        }


def _number(attrs: dict[str, Any], key: str) -> float | None:
    raw = attrs.get(key)
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value


def _clamp(value: float, hi: float = MAX_DAYS) -> float:
    return min(max(value, MIN_DAYS), hi)


def commodity_share(attrs: dict[str, Any]) -> Derived | None:
    """商品进口账单占 GDP 的比例：``账单(十亿美元) ÷ (GDP(万亿美元) × 1000)``。

    为什么要派生而不是手填（2026-12-05）：这个比值决定价格通道的**国别次序**，
    但手填一个比值等于让读者相信一个没有分子的数。抽验三个节点后发现实测值
    比卡片值低 1.5—8 倍——填的是「占贸易额」而非「占 GDP」，两种口径都自洽，
    靠内部不变量检不出来（「账单不得超过全部进口」这条 37 个节点全部通过）。

    所以把它改成算术：卡上交发票（账单金额 + GDP），程序算比值并留档。
    缺任一项就返回 ``None``，由调用方决定退回手填值还是报错——
    **不在这里编一个默认占比**。
    """
    bill = _number(attrs, "commodity_import_usd_bn")
    gdp = _number(attrs, "gdp_usd_tn")
    if not bill or not gdp or bill <= 0 or gdp <= 0:
        return None
    share = bill / (gdp * 1000.0)
    return Derived(
        value=share,
        unit="ratio",
        formula="商品进口账单(十亿美元) ÷ (GDP(万亿美元) × 1000)",
        basis="computed",
        inputs={"commodity_import_usd_bn": bill, "gdp_usd_tn": gdp},
    )


def import_cover(attrs: dict[str, Any]) -> Derived | None:
    """国家口径：外储覆盖**净进口**的天数（IMF import cover 的修正版）。

    两个关键处理：

    1. 不使用 ``stock_days`` —— 库存天数是物理缓冲，由 ``physical`` 负责。
    2. 扣除**再出口**。对荷兰、新加坡、香港这类转口经济体，进口额里有一半以上
       是"进来再出去"，用毛进口做分母会把它们的缓冲严重低估（荷兰曾被算出 36 天）。
    """
    reserves = _number(attrs, "reserves_usd_bn")
    monthly = _number(attrs, "monthly_import_usd_bn")
    if not reserves or not monthly or monthly <= 0:
        return None

    re_export = _number(attrs, "monthly_re_export_usd_bn") or 0.0
    net = monthly - max(re_export, 0.0)
    net = max(net, monthly * 0.1)  # 防止再出口口径过大把分母压穿
    days = DAYS_PER_MONTH * reserves / net

    if re_export > 0:
        formula = "30 × 外储 ÷（月度进口 − 月度再出口）"
        inputs = {
            "reserves_usd_bn": reserves,
            "monthly_import_usd_bn": monthly,
            "monthly_re_export_usd_bn": re_export,
            "net_monthly_import_usd_bn": round(net, 2),
        }
    else:
        formula = "30 × 外储 ÷ 月度进口额"
        inputs = {"reserves_usd_bn": reserves, "monthly_import_usd_bn": monthly}
    return Derived(value=_clamp(days), unit="天", formula=formula, basis="computed", inputs=inputs)


def cash_runway(attrs: dict[str, Any]) -> Derived | None:
    """企业口径：现金可覆盖的运营天数（cash runway）。同样不使用 ``stock_days``。"""
    cash = _number(attrs, "cash_usd_bn")
    opex = _number(attrs, "daily_opex_usd_bn")
    if cash and opex and opex > 0:
        return Derived(
            value=_clamp(cash / opex),  # 天 = 现金(美元) ÷ 日耗(美元/天)
            unit="天",
            formula="现金 ÷ 日均运营支出",
            basis="computed",
            inputs={"cash_usd_bn": cash, "daily_opex_usd_bn": opex},
        )
    return None


#: 每个替代市场平均只能吸收原市场的一小部分（产能、认证、渠道都要时间），
#: 因此「市场数」不能按 1:1 折算成缓冲。这个系数是显式假设，可随数据修正。
TRANSFER_EFFICIENCY = 0.12


def power_from_gdp(gdp: float, reference: float, unit: str = "万亿美元") -> Derived | None:
    """把「国力指数」换成有标度的量：power = 100 × GDP ÷ 基准经济体 GDP。

    这样 20% 的实力折损就等于"20% 的 GDP 当量"，才能与史料的产出/收入数据对比；
    在此之前 power 只是排序指数，幅度无从校准。
    """
    if not gdp or not reference or reference <= 0:
        return None
    return Derived(
        value=min(max(100.0 * gdp / reference, 1.0), 100.0),
        unit="分（100 = 基准经济体）",
        formula=f"100 × GDP ÷ 基准 GDP（{reference:g} {unit}）",
        basis="computed",
        inputs={"gdp": gdp, "reference": reference, "unit": unit},
    )


def market_access(attrs: dict[str, Any]) -> Derived | None:
    """市场准入口径：被切断一个市场后，靠其他市场消化所需的天数。

    适用场景是关税/禁运/准入限制——这类冲击**不消耗库存、也不动外储**，
    用 ``physical`` 或 ``import_cover`` 都会给出"越有钱越抗打"的错误结论。

    公式（显式假设，可校准）::

        可转移月数 = (1 - 对冲击源出口占比) × (主要出口市场数 - 1) × 转移效率
        缓冲天数   = 30 × 可转移月数
    """
    markets = _number(attrs, "export_markets")
    shock_share = _number(attrs, "export_to_shock_share")
    if markets is None or shock_share is None:
        return None
    if markets <= 1 or shock_share >= 1:
        return None
    months = max(1.0 - shock_share, 0.0) * (markets - 1) * TRANSFER_EFFICIENCY
    return Derived(
        value=_clamp(DAYS_PER_MONTH * months),
        unit="天",
        formula="30 × (1 - 对冲击源出口占比) × (市场数 - 1) × 转移效率",
        basis="computed",
        inputs={
            "export_markets": markets,
            "export_to_shock_share": shock_share,
            "transfer_efficiency": TRANSFER_EFFICIENCY,
        },
    )


#: 已批容量折算成「可支撑天数」时，假设一批准入的有效期是一年。
#: 这是显式假设：不引入它就得再加一个「项目周期」参数，而历史库里没有一个案例
#: 能校准那个参数。宁可只留一个可核对的比例，也不加第二个拍脑袋的数。
APPROVED_CAPACITY_HORIZON_DAYS = 365.0


def approved_capacity(attrs: dict[str, Any]) -> Derived | None:
    """监管口径：已批容量占比能撑多久。

    适用场景是「可以建，但要加条件」——自备发电、可再生配额、按需量付的固定电费、
    地方前置审批。这类冲击**不消耗库存，也不切断市场**，用 ``physical`` 或
    ``import_cover`` 都会得到"越有钱越抗打"的错误结论。

    公式（显式假设，可校准）::

        缓冲天数 = 365 × 已批容量占管线比例

    含义：已经批下来、不受新规约束的那部分管线，够顶多久。比例 0.6 → 219 天。
    只用一个输入，是因为这是卡片里唯一查得到、又能被外部复核的量。
    """
    share = _number(attrs, "approved_capacity_share")
    if share is None or share < 0:
        return None
    return Derived(
        value=_clamp(APPROVED_CAPACITY_HORIZON_DAYS * min(share, 1.0)),
        unit="天",
        formula="365 × 已批容量占管线比例",
        basis="computed",
        inputs={
            "approved_capacity_share": share,
            "horizon_days": APPROVED_CAPACITY_HORIZON_DAYS,
        },
    )


#: 技术替代与本土自给口径的时间标度（90 天 = 一季度等效基准）。
#: 专门区分「上游高端技术被封锁（买不到芯片/EDA）」与「下游出口市场被关（关税卖不出去）」：
#: 前者靠本土自研替代率（self_sufficiency），而非开拓海外出口市场（export_markets）。
TECH_SUBSTITUTION_HORIZON_DAYS = 90.0


def tech_substitution(attrs: dict[str, Any]) -> Derived | None:
    """技术替代口径：上游芯片/设备/EDA 被出口管制切断后，本土自研与算法替代的等效缓冲。

    与 ``market_access`` 的根本分工：
      · ``market_access``：下游出口市场被关（关税/抵制，卖不出去）⇒ 靠开拓海外新市场（export_markets）；
      · ``tech_substitution``：上游技术被封锁（芯片/算力出口管制，买不到）⇒ 靠本土自研替代（self_sufficiency）。
    """
    ss = _number(attrs, "self_sufficiency")
    if ss is None or ss < 0:
        return None
    return Derived(
        value=_clamp(TECH_SUBSTITUTION_HORIZON_DAYS * min(ss, 1.0)),
        unit="天",
        formula="90 × 本土自研/技术替代率（上游技术封锁口径）",
        basis="computed",
        inputs={
            "self_sufficiency": ss,
            "horizon_days": TECH_SUBSTITUTION_HORIZON_DAYS,
        },
    )


def approved_pipeline(attrs: dict[str, Any]) -> Derived | None:
    """准入口径：**市场被关掉之后**，已批容量还能交付多久。

    与 ``approved_capacity`` 的公式完全相同（365 × 已批容量占管线比例），
    但这**不是重复定义**——两者算的是同一个物理量（已批容量），
    差别在「被什么打」：

    · ``approved_capacity``：监管对参与权收费 ⇒ 已批的那部分不受新规约束 ⇒ 成本型；
    · ``approved_pipeline``：地方公投/暂停令直接关掉市场 ⇒ 能继续交付的只有已批的那部分 ⇒ 准入型。

    分开成两个 key 是必要的：原先「缓冲口径」被当成「冲击类型」的代理
    （``_derive_kind`` 看到 approved_capacity 就判 regulatory_cost），
    于是「准入否决 + 已批容量缓冲」这个最自然的组合无处表达，
    卡只能退到 ``market_access``——而它的公式是给国家级出口市场标定的，
    在企业尺度上给出 1–100 天，与「换辖区要 2–4 年」差一个数量级，
    缓冲小于一步的节点会直接顶到 ``min_margin``，把排序压平。
    """
    share = _number(attrs, "approved_capacity_share")
    if share is None or share < 0:
        return None
    return Derived(
        value=_clamp(APPROVED_CAPACITY_HORIZON_DAYS * min(share, 1.0)),
        unit="天",
        formula="365 × 已批容量占管线比例（准入口径）",
        basis="computed",
        inputs={
            "approved_capacity_share": share,
            "horizon_days": APPROVED_CAPACITY_HORIZON_DAYS,
        },
    )


def physical(attrs: dict[str, Any]) -> Derived | None:
    """物理口径：库存/储备天数（直接观测），按**经该通道的进口占比**折减。

    没有观测值时返回 None，由调用方回落。

    **为什么必须除**（2026-11-14 的机制修正）：
    ``stock_days`` 的分母是「**全部**净进口」，而一次断供只打断其中一条通道。
    日本约九成原油经霍尔木兹（0.90），美国不到 5%（0.04）：同样是 45 天库存，
    对前者 50 天见底，对后者 1125 天——**这条通道对它几乎不存在**。
    旧实现把两者当成同一个「45 天」去和冲击比，分母本身是错的。

        effective_days = stock_days ÷ transit_import_share

    ★★ **但别把这条修正读成「排名问题解决了」。** 实测（`_probe_transit3.py`）：
    霍尔木兹卡填完六国占比后，``expectation`` 模型只有中国动（1.00 → 0.70），
    美德日韩印一位不动；``economic`` 模型中国 −0.32、其余 ≤0.02。
    修正生效了，只是**这张卡的物理通道本来就没通电**——见下面那条。

    ★★ 折减**只用一次**，且只在 ``physical`` 里。``import_cover`` 的分母是
    全部进口账单，通道断了账单照付，不做折减——在那里除以占比，等于说
    「只买一半的油就只要付一半的钱」。

    ★★★ 默认 ``transit_import_share`` 为 1.0（未填＝假设全部进口走这条道）。
    这是**保守方向**的假设：它保留旧读数，也让「没填」不会静默地变得乐观。
    哪些节点仍是 1.0，由 ``run_channel_audit.py`` 单列出来当待补清单。
    """
    stock_days = _number(attrs, "stock_days")
    if stock_days is None or stock_days <= 0:
        return None

    raw_share = _number(attrs, "transit_import_share")
    assumed = raw_share is None
    share = 1.0 if assumed else min(max(raw_share, MIN_TRANSIT_SHARE), 1.0)
    # 两道钳制分开做，顺序不能换：先按「库存量」限住观测（超过一年是填错），
    # 再按「对这条通道的覆盖」限住折减后的结果（可以远超一年，那是正确结论）。
    base = _clamp(stock_days)
    effective = _clamp(base / share, hi=MAX_EFFECTIVE_DAYS)

    return Derived(
        value=effective,
        unit="天",
        formula=(
            "库存/储备天数（直接观测）"
            if share >= 1.0
            else "库存/储备天数 ÷ 经该通道进口占比"
        ),
        basis="observed",
        inputs={
            "stock_days": stock_days,
            "transit_import_share": round(share, 4),
            # 「没填」与「填了 1.0」在数值上完全一样，但一个是缺数据、一个是
            # 真认为全部进口走这条道。留一个机器可查的标记，免得审计时把两者
            # 混成一类——这正是本项目「没有归因在表里长得和没有受损一样」的老坑。
            "transit_share_assumed": assumed,
        },
    )


def binding_import(attrs: dict[str, Any]) -> Derived | None:
    """进口国口径：**买不买得到**与**买不买得起**两条约束取小。

    这个口径存在的理由，是 2026 霍尔木兹的样本外检验给出的：模型给进口国只算了
    实物缓冲（``stock_days``：日本 190 天、印度 66 天），于是印度的排名好于现实。
    石油冲击对进口国有两条独立约束：

    · 物理：库存能顶多久（``physical``，直接观测）
    · 金融：外储能付多久的账单（``import_cover``，30 × 外储 ÷ 月度进口）

    任一先到，就是真约束。取小是对的，**取大或加权都是错的**：加权会让一条
    早已触底的约束被另一条宽裕的掩盖，这正是旧口径「越有钱越抗打」的来源。

    ★★ 但 ``import_cover`` 对**储备货币发行国结构性失效**，必须显式排除
    （``reserve_currency_issuer = 1``）。实测 2026 年数据：美国外储 2520 亿美元、
    月进口 2830 亿 ⇒ 27 天，比它自己的战略储备 45 天还短，于是「取小」会把美国
    判成比日本（190 天）还脆弱。荒谬的来源不是数据错，是**口径不适用**：
    美国用本币付进口账单，不存在「外储耗尽」这一天；汇率会动，但不会违约。
    同理欧元区（德国）与日本。这一条不能靠「反正取到物理」蒙过去——美国恰好
    是取到金融的那个。

    ★ 另一条实测结论（2026-11-13，必须写在这里免得下一轮又按老思路找）：
    **外储覆盖在这批国家里几乎从不 binding**。中国 365 天、日本 365 天（触顶）、
    韩国 246、印度 353、德国 125，全部长于各自的战略储备天数 ⇒ 取小一律取到物理。
    也就是说，2026 霍尔木兹案例里印度排名偏好的原因**不是「付不起进口账单」**，
    而是汇率贬值与资本外逃（卢比 REER −12%、外资抛股 295 亿美元）。那条通道
    **不是一个「缓冲天数」能表达的**——它是放大器，不是缓冲，事后才可观测。
    所以本口径解决的是「哪些国家真的会因外储而断供」，不是「谁会爆发汇率危机」。
    两者混为一谈会得到一个填补了却仍然错位的模型，比空着更危险。

    ★ 向后兼容的关键不在于「新公式好不好」，而在于**没数据时必须逐字退化成
    ``physical``**——连 ``basis`` 都照抄（``observed`` 还是 ``observed``）。
    只差在 ``inputs.finance_binding = False``。这样 12 个史料案例只要没填
    ``reserves_usd_bn`` / ``monthly_import_usd_bn``，读数与 ``basis`` 一个字都不变，
    「哪几个案例真的用上了金融约束」也就有了机器可查的答案。
    """
    phys = physical(attrs)
    issuer = (_number(attrs, "reserve_currency_issuer") or 0.0) >= 0.5
    # 储备货币发行国不适用「外储耗尽」这条约束：它用本币付账
    fin = None if issuer else import_cover(attrs)

    if phys is None and fin is None:
        return None
    if fin is None:
        # 没有外储/进口数据，或本币是储备货币：原样交出物理口径
        assert phys is not None
        return Derived(
            value=phys.value,
            unit=phys.unit,
            formula=phys.formula,
            basis=phys.basis,
            inputs={
                **phys.inputs,
                "finance_binding": False,
                "finance_na": "reserve_currency" if issuer else "no_data",
            },
        )
    if phys is None:
        return Derived(
            value=fin.value,
            unit=fin.unit,
            formula=f"仅金融：{fin.formula}（无库存数据）",
            basis=fin.basis,
            inputs={**fin.inputs, "finance_binding": True, "physical_binding": False},
        )

    binding = "physical" if phys.value <= fin.value else "finance"
    return Derived(
        value=min(phys.value, fin.value),
        unit="天",
        formula=f"min(库存 {phys.value:.0f} 天, 30 × 外储 ÷ 月度进口 {fin.value:.0f} 天)",
        basis="computed",
        inputs={
            "physical_days": phys.value,
            "finance_days": fin.value,
            "binding_constraint": binding,
            "finance_binding": binding == "finance",
            "physical_binding": binding == "physical",
        },
    )


FORMULAS: dict[str, Callable[[dict[str, Any]], Derived | None]] = {
    "import_cover": import_cover,
    "cash_runway": cash_runway,
    "physical": physical,
    "market_access": market_access,
    "tech_substitution": tech_substitution,
    "approved_capacity": approved_capacity,
    "approved_pipeline": approved_pipeline,
    "binding_import": binding_import,
}

#: 属于「物理/实物」范畴的口径。``EconomicCascade`` 用它判断一条边是否被
#: 「物理断供」打击，从而决定净出口方要不要短路（出口方不存在买不到的问题）。
#: ``binding_import`` 必须在这里，否则把 ``trade`` 边换成它之后，
#: 出口方的短路会静默失效——沙特、阿联酋、卡塔尔会开始被自己的出口打伤。
PHYSICAL_KINDS = frozenset({"physical", "binding_import"})


#: 政治风险把「有效缓冲」打掉多少（2026-11-22 地缘通道）。
#:
#: 语义：**纸面库存 ≠ 可用库存**。出口管制、资产冻结、保险拒保、航运禁令、撤侨准备
#: 都会让一个国家算得出来的储备天数用不满。risk=1 时缓冲打五折。
#:
#: 这是**判断值**，没有外部锚点——所以它不作用于任何没填 ``political_risk`` 的节点
#: （缺省 0 ⇒ 乘数 1.0 ⇒ 读数一字不变）。宁可只用在一个显式承认它的人身上，
#: 也不做「全球统一打折」那种看着严谨、其实是无处不在的暗参数。
POLITICAL_RISK_CUT = 0.5


def compute(kind: str, attrs: dict[str, Any]) -> Derived | None:
    formula = FORMULAS.get(kind)
    if formula is None:
        return None
    derived = formula(attrs)
    if derived is None:
        return None
    risk = float(attrs.get("political_risk") or 0.0)
    if risk <= 0:
        return derived
    risk = min(max(risk, 0.0), 1.0)
    factor = 1.0 - POLITICAL_RISK_CUT * risk
    #: 公式文本要跟着变：否则读者看到「30 × 外储 ÷ 进口」却算不出界面上的天数，
    #: 会以为程序写错了。这类「算式与读数对不上」是最难被发现的信任损耗。
    return Derived(
        value=derived.value * factor,
        unit=derived.unit,
        formula=f"({derived.formula}) × (1 − {POLITICAL_RISK_CUT:g} × 政治风险 {risk:.2f})",
        basis=derived.basis,
        inputs={**derived.inputs, "political_risk": risk},
    )


def describe(kind: str) -> str:
    return {
        "import_cover": "缓冲天数 = 30 × 外汇储备 ÷ 月度进口额（金融口径）",
        "cash_runway": "缓冲天数 = 现金 ÷ 日均运营支出（金融口径）",
        "physical": "缓冲天数 = 库存/储备天数（直接观测；无数据时退回金融缓冲）",
        "market_access": "缓冲天数 = 30 × (1 - 对冲击源出口占比) × (市场数 - 1) × 转移效率",
        "tech_substitution": "等效缓冲天数 = 90 × 本土自研/技术替代率（上游技术封锁口径）",
        "approved_capacity": "缓冲天数 = 365 × 已批容量占管线比例（监管口径）",
        "approved_pipeline": "缓冲天数 = 365 × 已批容量占管线比例（准入口径）",
        "binding_import": "缓冲天数 = min(库存天数, 30 × 外储 ÷ 月度进口额)（进口国双约束）",
    }.get(kind, "")
