"""可插拔传导模型。

对齐 NDlib 的两种抽象：
    compartmental（仓室模型，SIR）：易感 S → 感染 I → 康复 R，按边概率逐跳传播、有恢复期；
    threshold（阈值级联，Watts）：邻居中已激活的加权占比超过阈值 θ 才被激活，无恢复、确定性。

在本项目里"感染"被映射为"实力受损"：
    S = Stable（未受波及） / I = Affected|Crisis（受创、是传染源） / R = Recovered（出清，不再传播）

新增模型只需实现本模块的三个钩子并注册到 ``REGISTRY``：
    on_step_start(model)         每步开始时（如恢复计时）
    step_node(model, agent)      单个节点每步的行为（默认实现是按边逐条尝试）
    assess(model, agent, source, weight)  给定一条边缘的（感染概率, 剩余实力系数）
"""

from __future__ import annotations

from dataclasses import dataclass

from . import derive

STABLE = "Stable"
CRISIS = "Crisis"
AFFECTED = "Affected"
RECOVERED = "Recovered"

ACTIVE_STATES = (CRISIS, AFFECTED)

#: 进口需求的价格弹性（短边口径），见 `TransmissionModel.import_demand_elasticity` 的论证。
#: 放在模块级是为了让**模型、结构上限、披露判据三处共用同一个数**——
#: 三处各写一遍 `multiple ** (1 + ε)` 的那天，它们就会悄悄分叉。
IMPORT_DEMAND_ELASTICITY = -0.08


def import_bill_factor(multiple: float, elasticity: float) -> float:
    """价格倍数 → 进口账单倍数（含数量响应）。

    常数弹性需求：价格涨到 ``m`` 倍时进口量收缩到 ``m**ε``，于是账单涨到
    ``m**(1+ε)``。``ε = 0`` 时退化为 ``m``，即「量一动不动」的老口径——
    这条兼容性不是巧合，它保证这个改动是**加法**而不是换算式。

    单独抽成纯函数，是因为它有三个调用方（`settle_prices`、回测的结构上限、
    「输入乘积」披露），而三处必须**逐字一致**：上限若按 ``m − 1`` 算，
    会把一个其实装得下的锚点报成越界；披露若按 ``m − 1`` 算，
    会因为数对不上而静默消失——两者都是「看起来还在工作」的失效。
    """
    if multiple <= 1.0:
        return 1.0
    return float(multiple) ** (1.0 + float(elasticity))


def record_loss(agent, before_loss: float, after_loss: float) -> None:
    """把一次折损按「买不到 / 不买了」归因，**不改变折损本身**。

    ★ 两个参数都是**已损失比例**（``1 − damage_factor``），不是剩余系数。
    这里踩过一次：``infect`` 传的是已损失、``settle_benefits`` 传的是剩余系数，
    于是 delta 算成负数，静默不记账，`fixed`/`sir` 两模型整表账不平（残差 0.1）。
    账不平不报错，只让「买不到」那一列显示 0.0——和「没受损」长得一样。

    增量按 ``demand_response`` 拆分，两项相加恒等于增量 ⇒ 三项合计恒等于总折损。
    抽成模块级函数是因为有两处写 ``damage_factor``（``infect`` 与去随机模型的
    ``settle_benefits``），只改一处换个模型账就不平。
    """
    delta = after_loss - before_loss
    if delta <= 0:
        return
    split = min(max(float(getattr(agent, "demand_response", 0.0) or 0.0), 0.0), 1.0)
    agent.unserved_demand += delta * (1.0 - split)
    agent.demand_destruction += delta * split


class TransmissionModel:
    """传导模型基类：所有具体模型都只描述"如何传播"，不碰图结构。"""

    key: str = ""
    label: str = ""
    description: str = ""
    requires: tuple[str, ...] = ()  # 依赖的节点字段，缺失该字段的业务档案不会出现在选项里
    #: 是否为确定性模型（无随机掷骰、无更新顺序漂移）。
    #: 为 True 时多种子等价于单次运行，回测与参照组无需重复跑 9/30 遍。
    deterministic: bool = False

    #: 是否允许「已受创节点继续承受冲击」（2026-11-19 新增，默认关闭）。
    #:
    #: 关闭时保持原语义：一次命中即离场（status → AFFECTED，``step_node`` 直接 return），
    #: 单节点折损上限就是 ``0.5 × impact``（impact≈0.25 时只有 12.5%）。
    #: 打开后节点在 AFFECTED 状态下仍每步参与评估，``damage_factor`` 继续相乘——
    #: 这才是「市场关了六个月」该有的累计口径：用一步的流量去撞几个月的存量缓冲，
    #: 在语义上不对称，准入类只是这个问题最刺眼的地方。
    #:
    #: **为什么默认关闭**：一开就改变全部 20 个案例的读数，必须重标
    #: ``severity_scale`` 并重跑四条验收线（准入均值、价格幅度、可区分案例数、全库均值），
    #: 达标才能切默认。开关存在的意义就是让这件事可回退、可对照。
    accumulate_hits: bool = False

    #: ---- 地缘通道开关（2026-11-22 新增，**默认关闭**）----
    #:
    #: 打开的只有一件事：**替代边按阵营一致度通电**。敌对国不会因为别人缺货
    #: 就把货卖给他——这是替代机制最容易被高估的地方，也是「地缘」在本模型里
    #: 唯一能落到数字上的含义（另一半是 ``derive.POLITICAL_RISK_CUT`` 的缓冲折减）。
    #:
    #: 为什么放在**基类**而不是 ``EconomicCascade``：``settle_benefits`` 定义在基类，
    #: 所有模型（含 ``FixedCascade``）都会走到那段替代收益循环。放在子类上，
    #: 换模型就会 AttributeError（2026-11-22 实测，smoke 立刻抓到）。
    #:
    #: 为什么默认关闭：``align`` 是判断值、没有史料锚点，一开就会改变所有含替代边
    #: 案例的读数。开关留在这里，是为了让「开/关两分支」可对照，而不是让默认口径
    #: 悄悄变。
    geo_channels: bool = False
    #: 是否承认**边上的禁运/许可约束**（2026-11-29 与 ``geo_channels`` 解耦）。
    #:
    #: 为什么要拆开：``geo_channels`` 一次会改动三处（缓冲折减、补给线通电、
    #: 出口封死抬高损害），而「韩国给中国供货要美方许可」只该掐**收益侧**一条线。
    #: 绑在一起意味着：想测这条边的约束，就得连带打开政治封锁通道，整张卡读数全变。
    #:
    #: **默认 True** 但不会改动任何历史读数：全库只有 2026 BIS 草案卡标了
    #: ``embargo: true``，verified 卡片一条都没有（由测试钉住）。
    honor_embargo: bool = True
    #: 一致度低于它就判定「这条补给线政治上不可用」。0.5 = 中立以下都不通。
    min_alignment: float = 0.5
    #: 转单出口**全部**被封时，受害方的有效冲击最多上浮多少（0.6 ⇒ 1.6 倍）。
    #: 这是判断值：没有「封锁一个出口等于多受多少冲击」的史料锚点。
    #: 取 0.6 而不是 1.0，是因为封锁通常伴随走私与第三方转口，不是绝对归零。
    REROUTE_BLOCKED_UPLIFT: float = 0.6

    def _blocked_outlet_ratio(self, model, agent) -> float:
        """该节点的转单/替代出口里，被禁运或阵营封锁的比例（0–1）。

        只数 relief / reroute（真实的供货与转单），不数 relay（同阵营涨价传导）——
        后者不是"出口"，封不封与它无关。
        """
        total = blocked = 0
        for neighbor_id in model.neighbors(agent.unique_id):
            if model.edge_polarity(agent.unique_id, neighbor_id) >= 0:
                continue
            if model.edge_semantics(agent.unique_id, neighbor_id) not in ("relief", "reroute"):
                continue
            total += 1
            if model.edge_embargo(agent.unique_id, neighbor_id):
                blocked += 1
                continue
            both_state = (
                model.node_kind(agent.unique_id) == "state"
                and model.node_kind(neighbor_id) == "state"
            )
            if both_state and model.edge_alignment(agent.unique_id, neighbor_id) < self.min_alignment:
                blocked += 1
        return (blocked / total) if total else 0.0

    def can_take_damage(self, agent) -> bool:
        """本步是否允许这个节点继续被冲击。

        两个 ``step_node`` 共用这一个判据，避免一处改了另一处没改。
        震中（CRISIS）**永远不累计**：它是冲击源，再累计等于把「谁在施压」
        算成「谁在挨打」。
        """
        if agent.status == STABLE:
            return True
        return bool(self.accumulate_hits and agent.status == AFFECTED)

    # ---- 生命周期钩子 ----
    def on_step_start(self, model) -> None:  # noqa: D401 - 钩子
        """每个时间步开始时的全局处理（默认无操作）。"""

    def step_node(self, model, agent) -> None:
        """默认实现：对每条"活跃邻居"的边独立掷骰，命中即感染并停止本步。"""
        if not self.can_take_damage(agent):
            return
        for neighbor_id, source, weight in self.active_neighbors(model, agent):
            if model.edge_polarity(agent.unique_id, neighbor_id) < 0:
                continue  # 替代边只传收益，不传损害
            edge_type = model.edge_type(agent.unique_id, neighbor_id)
            override = model.buffer_override(agent.unique_id, neighbor_id)
            probability, remaining = self.assess(model, agent, source, weight, edge_type, override)
            if model.rng.random() < probability:
                self.infect(model, agent, remaining)
                return

    def assess(
        self,
        model,
        agent,
        source,
        weight: float,
        edge_type: str = "",
        buffer_override: str = "",
    ) -> tuple[float, float]:
        """返回 (感染概率, 剩余实力系数)。子类必须实现。"""
        raise NotImplementedError

    # ---- 公共工具 ----
    @staticmethod
    def active_neighbors(model, agent):
        for neighbor_id in model.neighbors(agent.unique_id):
            source = model.agents.get(neighbor_id)
            if source is not None and source.status in ACTIVE_STATES:
                yield neighbor_id, source, model.edge_weight(agent.unique_id, neighbor_id)

    @staticmethod
    def infect(model, agent, remaining: float) -> None:
        """施加一次折损，并把这次折损按「买不到 / 不买了」归因。

        ★★ 这是**纯记账**，不改变任何数字（见 ``core.ledger`` 的契约）：

            unserved_demand + demand_destruction + direct_damage == 1 − damage_factor

        ``demand_response``（主动少买占比）只决定这笔折损记在哪个科目，
        不改总额。先归因、再定价：要让「主动少买」不折产出，需要真值支撑，
        而现在连「有多少是主动的」都还说不清——先把它记下来。
        """
        before = 1.0 - agent.damage_factor
        agent.damage_factor *= remaining
        record_loss(agent, before, 1.0 - agent.damage_factor)
        agent.power = agent.initial_power * agent.damage_factor * (1.0 + agent.gain)
        agent.status = AFFECTED
        #: 只在**第一次**被击中时记时间：开启 ``accumulate_hits`` 后一个节点会被
        #: 反复折损，若每步都覆盖 ``infected_at``，SIR 的康复计时与报告里的
        #: 「何时受创」都会变成最后一步，读起来像它刚刚才出事。
        if agent.infected_at is None:
            agent.infected_at = model.step_count

    def initial_shock(self, model, agent) -> None:
        """震中结算：默认一次性地折损实力并标记为 Crisis。

        震中被打坏的是**设施**，既不是「买不到」也不是「不买了」，
        所以这笔记在第三个科目 ``direct_damage``，不并进上面两项。
        """
        agent.damage_factor = model.shock_damage
        agent.direct_damage = 1.0 - agent.damage_factor
        agent.power = agent.initial_power * agent.damage_factor
        agent.status = CRISIS
        agent.infected_at = model.step_count

    # ---- 替代收益（全局结算，不走随机掷骰）----
    substitution_rate = 0.5  # 受损方损失 100% 时，替代方最多获得的相对收益
    max_gain = 0.5  # 累积收益上限（相对初始实力），防止越打越强

    def settle_benefits(self, model) -> None:
        """结算两种"正向收益"，都是确定性的（不掷骰）：

        1. **份额转移**（量）：沿替代边，承接受损方让出的订单；
        2. **稀缺租金**（价）：涨价带来的收益。它有两个来源——
           替代边上的 ``rent`` 系数，以及震中作为价格制定者的延迟获益。

        之所以把"价"单独拆出来：1979 年的产油国并没有承接谁的订单，
        它只是卖了更贵的油。用份额机制去解释这种收益，方向就错了。
        """
        for agent in model.agents.values():
            if not agent.initial_power:
                continue
            gain = 0.0
            share_gain = 0.0
            rent_gain = 0.0
            for neighbor_id in model.neighbors(agent.unique_id):
                if model.edge_polarity(agent.unique_id, neighbor_id) >= 0:
                    continue  # 只沿替代边
                if model.edge_beneficiary(agent.unique_id, neighbor_id) != agent.unique_id:
                    continue  # 替代边有方向：只有承接方获益
                #: **地缘通道（默认关闭）**：敌对国的替代边不通电——它不会把货卖给你。
                #: 这是替代边最容易被高估的地方：图上有条 relief 边，不等于这条补给线
                #: 在政治上能用。只在 ``geo_channels`` 打开时生效，老卡读数一字不变
                #: （没人填 `align`，缺省 1.0 ⇒ 门开）。
                #: 两个维度分工：**供货线看禁运**（能不能卖），**同阵营涨价看同盟**。
                #: 禁运受 ``honor_embargo`` 控制（默认开，只作用于收益侧），
                #: 同盟受 ``geo_channels`` 控制（默认关，会连带改损害）。
                semantics = model.edge_semantics(agent.unique_id, neighbor_id)
                both_state = (
                    model.node_kind(agent.unique_id) == "state"
                    and model.node_kind(neighbor_id) == "state"
                )
                if semantics in ("relief", "reroute"):
                    if self.honor_embargo and model.edge_embargo(agent.unique_id, neighbor_id):
                        continue
                elif (
                    self.geo_channels
                    and both_state
                    and model.edge_alignment(agent.unique_id, neighbor_id) < self.min_alignment
                ):
                    continue
                source = model.agents[neighbor_id]
                loss = 1.0 - source.power / (source.initial_power or 1.0)
                if loss <= 0:
                    continue
                weight = model.edge_weight(agent.unique_id, neighbor_id) / 10.0
                #: **只有 relay（同阵营涨价传导）不产生份额转移**。
                #: relief / reroute / comp 都是「货或客户换了手」，属量；
                #: relay 是「同一阵营一起卖得更贵」，属价——1973 卡的伊朗、苏联
                #: 与沙特一起减产，它们接不到任何订单，只能记涨价收益。
                if model.edge_semantics(agent.unique_id, neighbor_id) != "relay":
                    share_gain += self.substitution_rate * loss * weight
                rent_gain += model.edge_rent(agent.unique_id, neighbor_id) * loss  # 价格租金

            if agent.unique_id == model.shock_target:
                rent_gain += self._epicenter_rent(model, agent)

            gain = share_gain + rent_gain
            #: 分量按比例留存：``agent.gain`` 有 ``max_gain`` 封顶，而分量若原样记录，
            #: 界面会出现「承接 30% + 租金 25% = 55%」但总量只有 50% 的自相矛盾。
            #: 只在封顶时按同一比例缩，未封顶时两者相等，读数不受影响。
            scale = min(gain, self.max_gain) / gain if gain > 0 else 0.0
            agent.gain_share = share_gain * scale
            agent.gain_rent = rent_gain * scale

            if gain <= 0:
                continue
            agent.gain = min(gain, self.max_gain)
            agent.benefited = True
            # 损害与收益分别记账后相乘：既能"受损"，也能"受损同时受益"
            agent.power = agent.initial_power * agent.damage_factor * (1.0 + agent.gain)

    #: 边际利润率的绝对下限——语义是**残值**（破产/退出前还剩多少），不是标定旋钮。
    #: 2026-11-13 参数审计实测：0.01–0.15 扫十档，10 个历史案例 + 5 张情景卡的排序与幅度
    #: **零变化**；只有 0.20 才让 1 个节点触顶。也就是说它对当前所有卡片都是**惰性**的，
    #: `max(net, min_margin)` 一次都没生效过。它的作用只有两条：
    #:   ① 防止 net 为负时 power 变成负数（数学护栏）；
    #:   ② 一旦真的生效，`agent.saturated` 会把「这个数是封顶值」报出来。
    #: 所以「没有外部依据」这件事目前的实际风险是 0——但别把它当成调参口，
    #: 它对今天的所有结论都没有影响。
    min_margin = 0.05

    #: 劳资对峙的放大系数：购买力缺口（gap）到产出损失之间的换算。
    #:
    #: **2026-11-13 重估 15 → 2.0**，因为上一版「以 1979 年英国为唯一锚点（n=1）」
    #: 标出的 15 把损失放大了 5 倍以上。现在有两个锚点，且都用可数的量：
    #:
    #:   1979 英国（不满之冬）：罢工损失约 2974 万个工作日 ÷ 当时约 62.5 亿个年工作日
    #:       ≈ 0.48% 的直接产出损失；考虑供应链中断乘 1.5–2 倍 ⇒ 0.7%–1.0%。
    #:       本库里它的 gap 是 0.34% ⇒ AMP ≈ 2.1–2.9。
    #:   1973 英国（NUM 加班禁令 → 三日报工作制）：NIESR 1975 年报记载 1974 年全部工业
    #:       指数下跌近 3%（制造业 −2%），其中对峙的额外贡献约 1.5pp。
    #:       本库里它的 gap 是 1.08% ⇒ AMP ≈ 1.4。
    #:
    #: 两段区间 1.4–2.9，取整到 2.0。旧值 15 对应的是「英国 1979 年因罢工损失 5%」这个
    #: 印象，但 1979 年英国 GDP 实际增长 3.7%，罢工量级撑不起 5%。
    #:
    #: 残留不确定性：1973 年那条「额外 1.5pp」是从总量 3% 里拆的，拆法本身是判断。
    #: 若日后取到三日报期间的月度产出序列，应重估第二条锚点。
    CONFLICT_AMPLIFY = 2.0
    #: 对峙成本的绝对上限，防止单条通道把节点打穿。
    #: 当前卡片库从未触发（最大 gap 是 1973 年英国的 1.08%，触顶需 gap×sensitivity ≈ 7.5%），
    #: 属**惰性护栏**而非标定旋钮——与 `min_margin` 同类。它唯一的作用是在极端卡片上
    #: （price_damage 顶到 0.6、indexation 为 0）拦住把节点打穿的输入。
    max_conflict = 0.15

    #: 进口需求的价格弹性（短边）＝ `IMPORT_DEMAND_ELASTICITY`，见模块级注释。
    #:
    #: **为什么这一项必须有**：`settle_prices` 原来乘的是「按冲击前价格计的年度账单」，
    #: 等于假设进口量在整个窗口内一动不动。这在物理上不成立：价格翻倍时没人会照原量买。
    #: 少了它，这一通道系统性高估账单增量，而且高估的幅度**随倍数放大**。
    #:
    #: **取值 −0.08 有外部依据，不是从本库锚点反推的**：
    #:   · 石油，短边：Cooper(2003) 23 国 1971–2000，−0.024…−0.109，G7 区间 −0.024…−0.071；
    #:     Atkins & Jazayeri 汇总六项研究，短边均值 −0.052、中位 −0.05。
    #:   · 天然气工业部门，短边：Andersen et al.(2011) 芬兰/法/意/英 −0.06…−0.18；
    #:     IMF(2022)《Natural Gas in Europe》同表行业均值 −0.09…−0.15。
    #: 一条通道同时承载石油与天然气，取两族短边估计的重叠区上沿。
    #: ±50%（−0.04…−0.12）的敏感性见 `reports/parameters.md`。
    #:
    #: **它只解释账单差的一小部分，这一点必须写在前面**：ε=−0.08、m=2.5 时
    #: 账单倍数 2.5^0.92 = 2.32，增量从 1.5 降到 1.32（−12%）；而 1979 年美国要降到
    #: 0.86 才与已实现账单相符（−43%）。缺口的大头不在「量对价的反应」，而在
    #: ①进口单价没跟现货价同涨（长约、品质差、汇率）②衰退本身把需求打下去。
    #: ②属于产出通道，硬塞进这条通道就是让贸易条件去冒充衰退——那正是本项目
    #: 反复吃过的「两个错误互相抵消」。所以这里只放**能被弹性解释的那部分**。
    import_demand_elasticity = IMPORT_DEMAND_ELASTICITY

    #: 定向反向需求回流通道的封顶与二阶传染阈值
    max_feedback_loss: float = 0.60
    feedback_contagion_threshold: float = 0.05
    #: 金融、汇率、资本外流与次级清算通道参数（无金融输入或 financial_shock 时零开销跳过）
    max_finance_loss: float = 0.45
    #: 外币债资产负债表产出弹性（IMF / Bianchi-Mendoza 口径：外债/GDP × 外币占比 × 贬值幅度 × 0.25）
    fx_balance_pass: float = 0.25
    #: 跨境融资利差（bps/10000）向 GDP 融资收缩的折算倍数
    financing_spread_mult: float = 1.5
    #: 次级金融制裁 / SWIFT 清算冻结造成的贸易融资摩擦上限
    settlement_friction_scale: float = 0.20

    def settle_finance(self, model) -> None:
        """金融、汇率、资本外流与次级清算（SWIFT）传导通道。

        三条可观测子账（全部独立记录，绝不改写 ``damage_factor``，保持三科记账恒等式精确）：
          1. **外币债务资产负债表错配**（``fx_balance_loss``）：
             ``external_debt_gdp × fx_debt_share × fx_dep × fx_balance_pass``。
             储备货币发行国（``reserve_currency_issuer == 1``）免受原罪错配与外生资本外逃；
             非储备货币国若外储覆盖 < 90 天（Guidotti-Greenspan 3 个月警戒线）且实体/贸易受损 > 5%，
             即使未显式给 ``fx_depreciation`` 也会内生触发汇率承压。
          2. **主权与跨境融资利差收缩**（``financing_loss``）：
             ``(spread_bps / 10000) × financial_openness × financing_spread_mult``。
          3. **次级金融制裁 / SWIFT 清算冻结**（``settlement_loss``）：
             ``swift_freeze × swift_dependency × (1 − self_sufficiency) × settlement_friction_scale``。

        零漂移守卫：当卡片无 ``financial_shock`` 且所有节点四个金融字段全为 0 时直接返回，
        对既有 51 张历史签核卡保持逐位一致。
        """
        cfg = getattr(model, "financial_shock", None) or {}
        has_node_fin = any(
            (
                float(getattr(ag, "external_debt_gdp", 0.0) or 0.0) > 0.0
                or float(getattr(ag, "fx_debt_share", 0.0) or 0.0) > 0.0
                or float(getattr(ag, "financial_openness", 0.0) or 0.0) > 0.0
                or float(getattr(ag, "swift_dependency", 0.0) or 0.0) > 0.0
            )
            for ag in model.agents.values()
        )
        if not cfg and not has_node_fin:
            return

        rate_hike_bps = max(0.0, float(cfg.get("rate_hike_bps") or 0.0))
        base_fx_dep = min(max(float(cfg.get("fx_depreciation") or 0.0), 0.0), 0.80)
        cap_flight = min(max(float(cfg.get("capital_flight_intensity") or 0.0), 0.0), 1.0)
        swift_freeze = min(max(float(cfg.get("swift_freeze") or 0.0), 0.0), 1.0)
        targeted = {str(x).strip().upper() for x in (cfg.get("targeted_actors") or ())}

        for agent in model.agents.values():
            if agent.status == CRISIS:
                agent.fx_depreciation = 0.0
                agent.spread_bps = 0.0
                agent.fx_balance_loss = 0.0
                agent.financing_loss = 0.0
                agent.settlement_loss = 0.0
                agent.finance_loss = 0.0
                continue

            ext_debt = max(0.0, float(getattr(agent, "external_debt_gdp", 0.0) or 0.0))
            fx_share = min(max(float(getattr(agent, "fx_debt_share", 0.0) or 0.0), 0.0), 1.0)
            fin_open = min(max(float(getattr(agent, "financial_openness", 0.0) or 0.0), 0.0), 1.0)
            swift_dep = min(max(float(getattr(agent, "swift_dependency", 0.0) or 0.0), 0.0), 1.0)
            is_reserve = bool(int(getattr(agent, "reserve_currency_issuer", 0) or 0))
            self_suff = min(max(float(getattr(agent, "self_sufficiency", 0.0) or 0.0), 0.0), 0.95)

            # 计算外储覆盖天数与充足度（6 个月=180 天满缓冲；储备货币发行国视同满缓冲）
            reserves = float(getattr(agent, "reserves_usd_bn", 0.0) or 0.0)
            m_imp = float(getattr(agent, "monthly_import_usd_bn", 0.0) or 0.0)
            if is_reserve:
                cover_days = 365.0
            elif reserves > 0.0 and m_imp > 0.0:
                cover_days = 30.0 * reserves / m_imp
            else:
                cover_days = float(getattr(agent, "buffer_days", 90.0) or 90.0)
            adequacy = 1.0 if is_reserve else min(1.0, max(0.0, cover_days / 180.0))

            # 实体/贸易条件压力（用于外储薄弱时的内生汇率触发）
            real_stress = max(
                1.0 - float(agent.damage_factor),
                float(getattr(agent, "terms_of_trade", 0.0) or 0.0),
            )
            endo_fx = (
                0.0
                if (is_reserve or cover_days >= 90.0 or real_stress <= 0.05 or ext_debt <= 0.0)
                else min(0.40, real_stress * (1.0 - adequacy) * 0.65)
            )
            exo_fx = (
                0.0
                if is_reserve
                else (base_fx_dep * (1.0 - 0.5 * adequacy) + cap_flight * (1.0 - adequacy) * 0.25)
            )
            fx_dep = min(0.75, max(endo_fx, exo_fx)) if (cfg or endo_fx > 0.0) else 0.0

            # 子账 1：外币债务资产负债表错配
            fx_bal = min(0.35, ext_debt * fx_share * fx_dep * self.fx_balance_pass)

            # 子账 2 & 3：主权/跨境利差与次级清算（SWIFT）冻结
            in_swift_scope = (swift_freeze > 0.0) and (
                (not targeted and agent.status == AFFECTED)
                or (agent.unique_id.upper() in targeted)
            )
            spread = 0.0
            if cfg:
                if not is_reserve:
                    spread += rate_hike_bps * (1.0 - 0.5 * adequacy)
                    spread += cap_flight * (1.0 - adequacy) * 450.0
                if in_swift_scope:
                    spread += swift_freeze * swift_dep * 350.0
            fin_cost = min(0.30, (spread / 10000.0) * fin_open * self.financing_spread_mult)
            settle_cost = (
                min(0.25, swift_freeze * swift_dep * (1.0 - self_suff) * self.settlement_friction_scale)
                if in_swift_scope
                else 0.0
            )

            fin_total = min(
                self.max_finance_loss,
                max(0.0, 1.0 - (1.0 - fx_bal) * (1.0 - fin_cost) * (1.0 - settle_cost)),
            )

            agent.fx_depreciation = fx_dep
            agent.spread_bps = spread
            agent.fx_balance_loss = fx_bal
            agent.financing_loss = fin_cost
            agent.settlement_loss = settle_cost
            agent.finance_loss = fin_total

            if fx_dep > 0.0:
                imp_share = max(float(getattr(agent, "commodity_import_share", 0.0) or 0.0), 0.05)
                indexation = min(max(float(getattr(agent, "indexation", 0.0) or 0.0), 0.0), 1.0)
                fx_cpi = min(0.25, fx_dep * imp_share * 0.5)
                agent.inflation_pressure = min(0.60, agent.price_damage * indexation + fx_cpi)

            if fin_total > 0.0:
                fixed_or_reg = (
                    float(getattr(agent, "fixed_cost_share", 0.0) or 0.0) > 0.0
                    or float(getattr(agent, "regulatory_burden", 0.0) or 0.0) > 0.0
                )
                base_factor = (
                    agent.margin_factor
                    if fixed_or_reg
                    else agent.damage_factor * (1.0 + agent.gain)
                )
                pre_fin_power = (
                    agent.initial_power
                    * base_factor
                    * (1.0 - float(getattr(agent, "terms_of_trade", 0.0) or 0.0))
                    * (1.0 + float(getattr(agent, "terms_of_trade_gain", 0.0) or 0.0))
                    * (1.0 - float(getattr(agent, "conflict_cost", 0.0) or 0.0))
                )
                agent.power = pre_fin_power * (1.0 - fin_total)
                if fin_total >= self.feedback_contagion_threshold and agent.status == STABLE:
                    agent.status = AFFECTED
                    if agent.infected_at is None:
                        agent.infected_at = model.step_count

    def settle_feedback(self, model) -> None:
        """定向反向需求 / 出口收入回流结算（平行于无向主图，不覆盖正向供给/制裁边）。

        为什么单开平行通道：
            ``nx.Graph`` 每对节点只能保一条无向边，若把 ``CHN→USA`` 的需求损失直接塞进主图，
            会覆盖 ``USA→CHN`` 的制裁边。本函数读取 ``model.feedback_edges``（显式声明的
            ``type: demand_loss`` 边，以及 ``feedback_cascade=True`` 时接入的 ``export_loss``），
            按同步快照结算：
              - 出口/渠道收入折损 ``rev_loss = source_damage × share``；
              - 若提供 ``export_revenue_usd_bn`` 与目标 ``gdp_usd_tn``，按与 ``export_loss``
                一致的发票公式折算 ``gdp_loss = rev_loss × revenue / (gdp × 1000)``；
              - 否则按边权强度折算 ``gdp_loss = rev_loss × (weight / 10)``。

        幂等与记账守卫：
            - 不改写 ``damage_factor`` 与 ``direct_damage``，确保 ``core.ledger`` 三科等式精确成立；
            - 对非震中节点按「回流前基准 power × (1 − feedback_loss)」幂等重算，跨步绝不重复累乘；
            - 当非震中节点回流损失达到 ``feedback_contagion_threshold``（5%）时转为 ``AFFECTED``，
              使其能在下一步把需求收缩继续传给自己的上游供应方（真正形成二阶需求级联）。
        """
        edges = getattr(model, "feedback_edges", None) or ()
        if not edges:
            return

        # 同步快照：读取当前步所有源节点的有效受损比例（含上步既有回流，防止跨步丢链路）
        source_dmg: dict[str, float] = {}
        for nid, ag in model.agents.items():
            base_p = ag.initial_power or 1.0
            power_loss = max(0.0, (base_p - ag.power) / base_p)
            prior_fb = float(getattr(ag, "feedback_loss", 0.0) or 0.0) if ag.status != CRISIS else 0.0
            source_dmg[nid] = max(power_loss, prior_fb)

        incoming: dict[str, list[dict[str, float | str]]] = {}
        for edge in edges:
            src_id = str(edge.get("source") or "")
            tgt_id = str(edge.get("target") or "")
            if src_id not in model.agents or tgt_id not in model.agents:
                continue
            sdmg = source_dmg.get(src_id, 0.0)
            if sdmg <= 0.0:
                continue
            target = model.agents[tgt_id]
            weight = float(edge.get("weight") or 5.0)
            raw_share = edge.get("share")
            share = float(raw_share) if raw_share is not None else min(1.0, weight / 10.0)
            share = min(max(share, 0.0), 1.0)
            if share <= 0.0:
                continue
            rev_loss = min(0.95, sdmg * share)
            exp_rev = float(edge.get("export_revenue_usd_bn") or 0.0)
            tgt_gdp = float(
                getattr(target, "gdp_usd_tn", 0.0)
                or target.raw.get("gdp_usd_tn", 0.0)
                or 0.0
            )
            if exp_rev > 0.0 and tgt_gdp > 0.0:
                gdp_loss = min(self.max_feedback_loss, rev_loss * exp_rev / (tgt_gdp * 1000.0))
                caliber = "gdp_export_bill"
            else:
                gdp_loss = min(self.max_feedback_loss, rev_loss * min(1.0, weight / 10.0))
                caliber = "demand_channel"
            incoming.setdefault(tgt_id, []).append(
                {
                    "source": src_id,
                    "source_damage_pct": round(sdmg * 100.0, 2),
                    "share": round(share, 4),
                    "export_revenue_usd_bn": round(exp_rev, 2),
                    "rev_loss_pct": round(rev_loss * 100.0, 2),
                    "gdp_loss_pct": round(gdp_loss * 100.0, 3),
                    "caliber": caliber,
                    "note": str(edge.get("note") or ""),
                    "_rev": rev_loss,
                    "_gdp": gdp_loss,
                }
            )

        for nid, agent in model.agents.items():
            items = incoming.get(nid)
            if not items:
                agent.feedback_loss = 0.0
                agent.feedback_revenue_loss = 0.0
                agent.feedback_sources = []
                continue
            surv_rev = 1.0
            surv_gdp = 1.0
            clean_records: list[dict[str, float | str]] = []
            for rec in items:
                surv_rev *= 1.0 - float(rec["_rev"])
                surv_gdp *= 1.0 - float(rec["_gdp"])
                clean_records.append({k: v for k, v in rec.items() if not k.startswith("_")})
            agent.feedback_revenue_loss = min(0.95, max(0.0, 1.0 - surv_rev))
            agent.feedback_loss = min(self.max_feedback_loss, max(0.0, 1.0 - surv_gdp))
            agent.feedback_sources = clean_records

            # 震中（CRISIS）保留其既有激活标志与三科直损，仅挂接独立回流账，避免与 30% 初始冲击混算；
            # 非震中实体（如供应链厂商/盟友出口商）把回流损失幂等计入 power，并可触发二阶传染。
            if agent.status != CRISIS and agent.feedback_loss > 0.0:
                fixed_or_reg = (
                    float(getattr(agent, "fixed_cost_share", 0.0) or 0.0) > 0.0
                    or float(getattr(agent, "regulatory_burden", 0.0) or 0.0) > 0.0
                )
                base_factor = (
                    agent.margin_factor
                    if fixed_or_reg
                    else agent.damage_factor * (1.0 + agent.gain)
                )
                pre_feedback_power = (
                    agent.initial_power
                    * base_factor
                    * (1.0 - float(getattr(agent, "terms_of_trade", 0.0) or 0.0))
                    * (1.0 + float(getattr(agent, "terms_of_trade_gain", 0.0) or 0.0))
                    * (1.0 - float(getattr(agent, "conflict_cost", 0.0) or 0.0))
                    * (1.0 - float(getattr(agent, "finance_loss", 0.0) or 0.0))
                )
                agent.power = pre_feedback_power * (1.0 - agent.feedback_loss)
                if (
                    agent.feedback_loss >= self.feedback_contagion_threshold
                    and agent.status == STABLE
                ):
                    agent.status = AFFECTED
                    if agent.infected_at is None:
                        agent.infected_at = model.step_count

    def settle_politics(self, model) -> None:
        """分配冲突通道：涨价未被工资指数化吸收 → 实际购买力受损 → 罢工/对峙 → 产出损失。

        为什么单独一条通道：贸易条件损失衡量的是「国家变穷多少」，
        而 1979 年英国的问题不是变穷，是**谁承担这个损失**——收入政策与工会谈崩，
        产出因为停工而额外损失。这部分钱在 ToT 里看不见。

        ``conflict_sensitivity`` 只在有明确史料时填写（罢工潮、收入政策对峙），
        默认 0 —— 这条通道**不是**结构性推断，而是把已发生的事件写进模型。
        """
        for agent in model.agents.values():
            sensitivity = min(max(float(getattr(agent, "conflict_sensitivity", 0.0) or 0.0), 0.0), 1.0)
            if sensitivity <= 0:
                continue
            indexation = min(max(float(getattr(agent, "indexation", 0.0) or 0.0), 0.0), 1.0)
            # 未被指数化吸收的那部分购买力损失，才是引发对峙的诉求缺口
            gap = agent.price_damage * (1.0 - indexation)
            if gap <= 0:
                continue
            agent.conflict_cost = min(sensitivity * gap * self.CONFLICT_AMPLIFY, self.max_conflict)
            agent.power *= 1.0 - agent.conflict_cost

    def settle_prices(self, model) -> None:
        """价格通道：进口价格暴涨 → 贸易条件损失（这是**总量**损失的口径）。

        两处关键修正（都对之前的实现构成否决）：

        1. **不乘 (1 − 自给率)**。进口账单本身已经把自给率算进去了，再乘一次是重复折扣。
        2. **不乘 (1 + 指数化)**。工资螺旋体现在 CPI，不是 GDP 的直接损失；
           硬乘上去会把幅度放大约两倍。指数化单独记为 ``inflation_pressure``，只做展示。

        于是（2026-11-13 加入数量响应后的完整形式）::

            bill     = 该商品**进口账单**(按冲击前价格) / GDP   ← 卡片输入
            tot_loss = bill × (m^(1+ε) − 1)                     ← m = price_shock.multiple

        ``m^(1+ε)`` 是**账单倍数**：价格涨到 ``m`` 倍、进口量按 ``m^ε`` 收缩，两者相乘
        就是账单实际涨了多少。ε 见 `import_demand_elasticity`（外部文献锚定）。
        加这一项之前这里是 ``m − 1``，等价于「量一动不动」，属**已知的高估**。

        为什么是进口账单、而不是消费额（2026-11-13 把口径定死在字面上）：
        油价上涨时本国自产的那部分同样涨价，但那是**从本国消费者向本国生产者的转移**，
        不构成国民收入损失；只有进口那一部分的涨价才是净流出。按消费额算会给自给率高的
        国家虚增损失——1979 年美国石油消费约占 GDP 3.2%，进口账单只占 1.8%，差近一倍。

        原先这里写的是「该商品消费额」，还配了一句「美国自己产油，但国内油价同样跟随
        世界价格，它承受的是全额涨价」。那句话把「全额**进口**涨价」说成了「全额**消费**
        涨价」，与字段名（``commodity_import_share``）、与 ``profiles.py`` 的定义、与
        卡片里实际填的数（美国 1.8%，正等于进口账单占比 1.78%）三处都对不上。

        1973 年日本：1.4% × 3 = 4.2%，与史料 4.0% 吻合——这才是有量纲的损失。
        （卡片取 1.4%，按商务部账单表实测 6.7 ÷ 433 = 1.55%，同一量级。）

        **这个通道是一个「输入乘积」，不是一个模型**（2026-11-13 写明，加数量响应后仍成立）：

        ::

            loss_i = commodity_import_share_i × (m^(1+ε) − 1)

        右端三项**都是外部给定**（占比来自卡片、``m`` 来自卡片、ε 来自文献），没有一个字
        来自级联、替代或分配机制；``m`` 还是全局一个数。于是有两条必须讲清的性质：

        1. **国别次序完全由 ``commodity_import_share`` 决定。** 模型在这个口径里对
           「谁更重」没有任何独立判断，它只是把卡片的占比原样换算成百分比。数量响应
           是**全局同一条曲线**，它只能把所有人的损失同比缩一点，**造不出国别差异**。
        2. **乘的是短边弹性的年度账单。** ``multiple`` 若是**峰价**倍数，得到的是压力
           上限；若与「已实现账单增量」对账，比值近似
           ``(m^(1+ε) − 1) / (该国账单倍数 − 1)``。剩下的差额由两部分构成：
           ①进口单价没跟现货价同涨（长约、品质差、汇率）②衰退把需求打到弹性之下。
           ①属于 ``price_shock.caliber`` 该说的事；②属于产出通道，
           **不是这条通道该承担的**——硬塞进来就是让贸易条件去冒充衰退。
           所以 ``price_shock.caliber`` 必填：不写它是峰价还是年均，这个比值就没法解释。

        这也是 `reports/backtest.md` §五 那一段现在会被自动标注「本案例读数完全由卡片
        输入决定」的原因——它检验的是输入自洽，不是传导精度。**排序**那一栏
        （overlap / ρ）才过级联，才是模型的部分。
        """
        config = getattr(model, "price_shock", None) or {}
        multiple = float(config.get("multiple") or 0.0)
        if multiple <= 1.0:
            return
        bill_factor = import_bill_factor(multiple, self.import_demand_elasticity)
        for agent in model.agents.values():
            share = min(max(float(getattr(agent, "commodity_import_share", 0.0) or 0.0), 0.0), 0.5)
            export_share = min(max(float(getattr(agent, "commodity_export_share", 0.0) or 0.0), 0.0), 0.5)
            if share <= 0 and export_share <= 0:
                continue
            indexation = min(max(float(getattr(agent, "indexation", 0.0) or 0.0), 0.0), 1.0)

            #: 世界价格 → 国内价格的传导率。模型算的一直是「世界价格涨了多少」，
            #: 而伤人的是「国内价格涨了多少」。2026 霍尔木兹的样本外证据：
            #: 中国发改委原话「对成品油价格实施调控，汽油价格远小于国际油价涨幅」，
            #: 10 月 CPI 只有 0.7%（汽油分项 +22.4%，但权重被调控与补贴压住）；
            #: 印度靠财政吸收（前 78 天给油品公司补贴 1.23 万亿卢比、化肥补贴翻倍）。
            #:
            #: 默认 **1.0 = 完全传导**，即不折减，所以没填这一列的 12 个史料案例
            #: 一个字都不变。填了才生效——不能反过来默认给个 0.5 之类的「温和值」，
            #: 那会让每一次历史回测都静默改数，而找不到是哪次改动改的。
            #:
            #: ★★★ **它只折减「价格轴」，不折减「多付的钱」**（2026-11-14 修正）。
            #: 上一版把它乘进 `price_damage` 并让 `power` 读那个数，等于说「中国压住
            #: 零售价 ⇒ 国民损失变小 60%」。**这是错的**：美元按世界价格付出去的分文不少，
            #: 压价只是把负担从居民转给财政（补贴）与炼厂（限价亏损）——
            #: **损失换了承担者，没换大小**。所以现在拆成两个量：
            #:
            #:   terms_of_trade = share × (bill − 1)            ← 多付的钱，进 power
            #:   price_damage   = terms_of_trade × pass_through ← 传导到国内价格的部分
            #:
            #: 后者只喂 CPI 轴（`inflation_pressure`、报告里的 `price_pct`），不进 `power`。
            #: 旧口径下中国 1.21% 里那 0.4 的折减让「中国第 1」有一半来自「把自己的价格
            #: 伤害按住了」，而按住它的财政成本模型根本没有通道——用缺失的通道换来一个
            #: 更低的读数，是本项目反复吃过的「两个错误互相抵消」。
            #:
            #: ★ 这里**故意不用 `getattr(..., 1.0)` 兜底**（2026-11-13 改）。
            #: `NationAgent` 上这个属性永远存在（缺省值由 `profiles._DOMESTIC_PASS_THROUGH`
            #: 的 `default` 注入），所以那个兜底是**不可达死代码**——变异自证曾拿它当靶子，
            #: 改坏了也没有任何测试会响（因为压根不执行）。更要紧的是它有害：一个静默的
            #: 1.0 会让「字段没接上」长得和「完全传导」一模一样，而本项目所有口径回落的
            #: 正确做法是**显式标 `basis: fallback`**，不是给个看起来中性的默认值。
            #: 默认值的唯一来源是 `profiles`，坐标只有一处。
            pass_through = min(max(float(agent.domestic_pass_through or 0.0), 0.0), 1.0)

            #: 账单倍数含数量响应：量按 m^ε 收缩，账单按 m^(1+ε) 涨。
            #: `bill - 1` 才是「比冲击前多付了多少」，也就是贸易条件损失。
            agent.terms_of_trade = min(share * (bill_factor - 1.0), 0.6)
            #: 其中真正转到国内价格上的那一部分（CPI 轴的上游，不进 `power`）
            agent.price_damage = min(agent.terms_of_trade * pass_through, 0.6)
            # 二轮螺旋（物价→工资）只影响通胀压力，不计入 GDP 损失
            agent.inflation_pressure = min(agent.price_damage * indexation, 0.6)

            #: ★★ **出口侧对称记账**（2026-11-14）。同一套公式、符号相反，无新系数：
            #:
            #:     terms_of_trade_gain = export_share × (bill − 1) × (1 − producer_impairment)
            #:
            #: 为什么要乘 `(1 − producer_impairment)`：这次断供打的就是产油设施，
            #: 只加涨价收益等于假设「它一边减产、一边还能按高价把量卖完」——
            #: 那不是补账，是把「只记一边」换成「记错一边」。
            #:
            #: 不填 `producer_impairment`（=0）意味着**假设出口量与冲击前相同**，
            #: 收益侧因此偏乐观，必须在卡片 notes 里写明。这里不替卡片猜一个折减系数。
            if export_share > 0:
                impairment = min(max(float(getattr(agent, "producer_impairment", 0.0) or 0.0), 0.0), 1.0)
                agent.terms_of_trade_gain = min(export_share * (bill_factor - 1.0) * (1.0 - impairment), 0.6)

            base = (
                agent.margin_factor
                if float(getattr(agent, "fixed_cost_share", 0.0) or 0.0) > 0
                else agent.damage_factor * (1.0 + agent.gain)
            )
            #: ★ 用 `terms_of_trade` 而不是 `price_damage`：多付的钱是全额损失，
            #: 压价只改变谁承担（财政/炼厂），不改变国民损失。
            #: 收益侧与损失侧**相乘而不是相加**：两边可以同时发生（一边多付钱、
            #: 一边多收钱），各自是体量的百分比，相加会破坏「比例」的量纲。
            agent.power = (
                agent.initial_power
                * base
                * (1.0 - agent.terms_of_trade)
                * (1.0 + agent.terms_of_trade_gain)
            )

    def settle_costs(self, model) -> None:
        """收入/成本分离：固定成本降不下来时，收入下滑会被利润率放大。

        这是把「成本刚性」从拍系数改成会计恒等式：

            revenue = 初始 × 损害系数 × (1 + 租金/转单收益)
            billed  = revenue × (1 − 强制成本占比)
            profit  = billed − 固定成本占比
            power   = 初始 × profit ÷ (1 − 固定成本占比)

        举例：固定成本占 60%，收入掉到 70% → 利润率从 40% 掉到 10%（只剩四分之一）。
        **同样 30% 的收入下滑，在重资产行业等于 75% 的实力蒸发**——这就是
        「折价出口 + 替代产能建设」这种净损失扩大的来源，不需要额外拍参数。

        ``regulatory_burden``（2026-11-13 加入）是第二类成本：它**与利用率和收入无关**，
        签了就得付（按合同需量计费的固定电费、自备发电摊销、可再生配额溢价）。
        它乘在 revenue 上而不是加在固定成本上，因为账单是按营收规模开出来的；
        扣完再由固定成本刚性放大——这就是「可以建，但你要自己付」的会计形状。
        该通道单独记账（``regulatory_cost``），不与成本刚性混成一个数。

        两个参数为 0 时本函数是恒等的，既有案例行为不变。
        """
        for agent in model.agents.values():
            share = float(getattr(agent, "fixed_cost_share", 0.0) or 0.0)
            burden = min(max(float(getattr(agent, "regulatory_burden", 0.0) or 0.0), 0.0), 0.85)
            if share >= 0.95:
                continue
            if share <= 0 and burden <= 0:
                continue
            share = max(share, 0.0)
            margin = 1.0 - share
            revenue = agent.damage_factor * (1.0 + agent.gain)
            billed = revenue * (1.0 - burden)
            net = (billed - share) / margin
            # 同一收入水平下、不含强制成本时的口径，用来把监管造成的损失单独归因
            baseline = (revenue - share) / margin
            agent.margin_factor = max(net, self.min_margin)
            #: 记下「是否顶到了下限」。不记的话，多个节点会并列在同一个封顶值上，
            #: 报告仍照常排序——这是最容易骗过自己的静默失效点。
            agent.saturated = net < self.min_margin
            agent.regulatory_cost = max(0.0, baseline - agent.margin_factor)
            # 利润率被压缩的幅度（0-1）：只算刚性那部分，避免与监管通道重复计数
            agent.cost_penalty = max(0.0, 1.0 - agent.margin_factor / max(billed, 1e-9))
            agent.power = agent.initial_power * agent.margin_factor

    @staticmethod
    def _epicenter_rent(model, agent) -> float:
        """震中延迟获得的稀缺租金：冲击源是价格制定者，涨价收益滞后到账。

        ``epicenter_rent = {after_steps, rate, decay_after?, decay_rate?}``

        时间形状（这就是「先亏、后赚、再回落」）::

            after_steps 之前：0            —— 冲击刚发生，只有损失
            after_steps ~ decay_after：全额租金 —— 涨价收益到账
            decay_after 之后：几何衰减       —— 高价引来替代供给/需求破坏，租金回落
        """
        config = getattr(model, "epicenter_rent", None) or {}
        if not config:
            return 0.0
        after = int(config.get("after_steps", 0) or 0)
        if model.step_count < after:
            return 0.0

        factor = 1.0
        decay_after = config.get("decay_after")
        if decay_after is not None and model.step_count >= int(decay_after):
            decay_rate = min(max(float(config.get("decay_rate", 0.5) or 0.0), 0.0), 1.0)
            factor = (1.0 - decay_rate) ** (model.step_count - int(decay_after))

        downstream = 0.0
        count = 0
        for neighbor_id in model.neighbors(agent.unique_id):
            other = model.agents[neighbor_id]
            loss = 1.0 - other.power / (other.initial_power or 1.0)
            downstream += max(loss, 0.0)
            count += 1
        if not count:
            return 0.0
        return float(config.get("rate", 0.0) or 0.0) * (downstream / count) * factor


class FixedCascade(TransmissionModel):
    """固定概率级联（原版行为）：作为"无差别扩散"的朴素基线。"""

    key = "fixed"
    label = "固定概率级联（朴素基线）"
    description = "每条活跃边以固定 35% 概率传播，受创节点实力一次性 ×0.9，二级传播衰减 50%。"

    probability = 0.35
    damage = 0.9
    attenuation = 0.5

    def assess(
        self,
        model,
        agent,
        source,
        weight: float,
        edge_type: str = "",
        buffer_override: str = "",
    ) -> tuple[float, float]:
        probability = self.probability * (self.attenuation if source.status == AFFECTED else 1.0)
        return probability, self.damage


class EconomicCascade(TransmissionModel):
    """PHSL 经济传导（量纲化版）。

    旧公式 ``P·(ssc_d·L)/(I·(1+vol)+P)`` 的每一项都是裸数字：
    ``I`` 是"缓冲分"、``P`` 是"实力分"，两者相加在量纲上合法、在语义上无意义，
    而且结果 E 没有单位，导致 ``E/10`` 里的 10 只能拍脑袋。

    现在全部化为有定义的无量纲比值：

        pressure = power / 100                        冲击源强度        [0,1]
        exposure = (ssc_d / 10) × asset_multiplier    敞口 = 依赖×杠杆   [0,∞)
        hit      = exposure × pressure × (1 + vol)    冲击对缓冲的需求   [0,∞)
        buffer   = buffer_days / 365                  可支撑能力（以年计）[0,1]
        E        = hit / (buffer + hit)               冲击/缓冲比        [0,1)

    ``E = 0.7`` 的含义是"冲击规模相当于可用缓冲的 0.7 倍"，可以直接向决策者解释；
    概率直接取 E，折损系数上限 50%，不再出现任何魔数。

    **2026-11-13 修正：上面这句「折损系数上限 50%」是错的，而且错法很典型。**
    代码是 ``remaining = 1 − severity_scale × E``，对 E **线性**——所以 0.5 不是上限，
    是斜率（E 打满时才折损 50%）。实测 10 个历史案例 650 次 assess 调用，E 的分布是
    **均匀铺开的**（中位 0.38、最大 0.932、**一次都没到 1.0**）：一个从不被触到的
    "上限"根本不构成上限。改名 ``severity_scale`` 就是为了让名字和算式说同一件事。

    缓冲按「边的关系类型」选择口径（``Profile.buffer_policy``）：
        物理断供（sanction / trade / supply_chain）→ 优先实物库存天数 ``stock_days``；
        金融信用（alliance / capital_flow）        → 外储覆盖或现金跑道。
    没有实物数据时回落到金融缓冲，并在 basis 里标记 fallback，避免假装精确。
    """

    key = "economic"
    label = "经济公式（PHSL·量纲化）"
    description = "冲击按步长时间折算成「期间损失流量」，与缓冲相除得到无量纲比值；缓冲按关系类型选口径：物理断供看库存天数，金融冲击看外储/现金覆盖。"
    requires = ("asset_multiplier", "buffer_days", "volatility")

    days_per_year = 365.0
    power_scale = 100.0
    #: ``E`` 打满（冲击远大于缓冲）时折损多大。**这是斜率，不是上限**：
    #: 实际折损 = ``severity_scale × E``，E 中位 0.38 ⇒ 常见折损约 19%。
    #:
    #: 这个 0.5 没有外部锚点可对账——它不是从哪次危机的观测里算出来的，
    #: 而是「冲击正好吃光缓冲时，实力对半折」这一句惯例。所以它承重 20.9pp
    #: 这件事的正确读法是：**所有绝对幅度都整体乘在它上面，只能读成相对排序，
    #: 不能读成某一年的百分比预测**（`reports/backtest.md` 里有 ±30% 的幅度区间）。
    #:
    #: 若哪天 E 真的打到接近 1.0，先怀疑公式形状（hit 是否失去量纲），再怀疑这个值。
    severity_scale = 0.5

    def assess(
        self,
        model,
        agent,
        source,
        weight: float,
        edge_type: str = "",
        buffer_override: str = "",
    ) -> tuple[float, float]:
        # 打击强度看「控制力」，不看体量：沙特 GDP 占世界 1%，却能翻动油价四倍
        attacker = float(getattr(source, "control", source.power) or source.power)
        pressure = min(max(attacker / self.power_scale, 0.0), 1.0)
        depth = min(max(float(weight) / 10.0, 0.0), 1.0)

        # ``asset_multiplier`` 是**权益乘数 = 总资产 ÷ 净资产**，只在企业尺度上有定义。
        # 旧实现一律读它，于是国家节点也被「杠杆」放大敞口——卡片里给国家填的 2.2–2.6
        # 全是拍的（真实宏观杠杆率日本最高约 400%，卡上反而最低），而它直接决定了
        # 2026 霍尔木兹案例的头名：中国 ``commodity_import_share`` 只排第 4（0.023）、
        # 纯账单口径也第 4，却靠 2.6 升到第 1。用「谁填的数大」决定「谁受损最重」，
        # 这不是模型判断，是把参数当结论。
        #
        # 国家对进口冲击的脆弱性由**两条能量出来的约束**承担：① 库存天数（物理）
        # ② 外储覆盖月数（金融），两者合成在 ``binding_import`` 口径里取小。
        # 所以国家尺度上这里中性化，企业尺度照旧。
        country_scale = bool(getattr(model.profile, "country_scale", False))
        multiplier = 1.0 if country_scale else max(float(getattr(agent, "asset_multiplier", 1.0)), 1.0)
        volatility = min(max(float(getattr(agent, "volatility", 0.25)), 0.0), 1.0)

        # 地理邻近：同一场冲击，紧邻战区的实体承担难民、安全与物流外溢成本
        proximity = min(max(float(getattr(agent, "geographic_risk", 0.0)), 0.0), 1.0)

        exposure = depth * multiplier
        rate = exposure * pressure * (1.0 + volatility) * (1.0 + proximity)  # 每单位时间的流量损失份额（1/年）
        horizon = max(float(getattr(model, "step_days", self.days_per_year)), 1.0) / self.days_per_year
        hit = rate * horizon  # 折算成"这段时间内损失的流量"，与缓冲同量纲

        #: **补给线断了 → 受害方更惨**（2026-11-22，仅 ``geo_channels`` 开启时生效）。
        #:
        #: 此前地缘通道只影响**收益方**（供给方拿不拿得到转单），对受害方的损害
        #: 一点作用都没有——「替代边」在损害侧是隐形的。这里补上那一半：
        #: 一个节点的转单出口若被禁运/阵营封锁，冲击就「无处可去」，同样一步流量
        #: 只能由它自己全额承担 ⇒ 有效 hit 上浮。
        #:
        #: 为什么通过放大 ``hit`` 而不是另加一项损害：hit 会自然穿过
        #: ``impact = hit/(buffer+hit)`` 与 ``remaining``，量纲与概率口径都不用改；
        #: 独立加损害项则要与「一次命中即离场」抢语义，容易双重计数。
        if self.geo_channels:
            hit *= 1.0 + self.REROUTE_BLOCKED_UPLIFT * self._blocked_outlet_ratio(model, agent)

        days, kind, basis = self.buffer_days(model, agent, edge_type, buffer_override)

        # 净出口方不存在「买不到」的问题：物理断供对它不产生伤害，只受价格影响。
        # ``in derive.PHYSICAL_KINDS`` 而不是 ``== "physical"``：``binding_import``
        # 也是实物约束的一种，写成等号会让出口方在换成新口径后开始被自己的出口打伤。
        if kind in derive.PHYSICAL_KINDS and int(getattr(agent, "net_exporter", 0) or 0) == 1:
            agent.buffer_used = {
                "edge_type": edge_type,
                "kind": "not_applicable",
                "days": None,
                "basis": "net_exporter",
            }
            return 0.0, 1.0

        buffer = max(days, 0.0) / self.days_per_year
        denominator = buffer + hit
        impact = hit / denominator if denominator else 0.0

        agent.buffer_used = {
            "edge_type": edge_type,
            "kind": kind,
            "days": round(days, 1),
            "basis": basis,
            "hit_days": round(hit * self.days_per_year, 1),
            "saturation": round(impact, 3),
            "hit_to_buffer": round(hit / buffer, 2) if buffer > 0 else None,
        }
        # ``impact = hit / (buffer + hit)`` 里 buffer ≥ 0、hit ≥ 0，所以 impact ∈ [0, 1] 由构造保证。
        # 旧代码在这里写 ``min(impact, 0.95)``：那是个**永远不会生效的死上限**（实测 650 次
        # assess 调用零触发），但它会在 impact 真的逼近 1 时，把「必定命中」悄悄压成 95%，
        # 且不留下任何痕迹。用断言替代钳制——钳制掩盖建模问题，断言暴露它。
        assert 0.0 <= impact <= 1.0, impact
        probability = impact
        if source.status == AFFECTED:
            probability *= 0.5
        return probability, 1.0 - self.severity_scale * impact

    def step_node(self, model, agent) -> None:
        """把多条活跃边的冲击**合并成一次**，且合并结果与遍历顺序无关。

        旧实现继承基类的「逐条掷骰、命中即停、``return``」，于是**哪条边先被遍历到，
        就由谁决定这次折损**；而遍历顺序来自 networkx 的边插入序，也就是 YAML 里
        ``edges:`` 的书写次序——一个没有物理意义的东西。

        实测（两条不等权边 9 与 2，其余全同，4000 次）：权重大者写在前 44.4%、
        写在后 37.7%，**差 6.7pp 而命中率几乎不变**（98.0% / 97.9%）。
        命中率不变说明这不是「有没有被波及」的差异，纯粹是「谁抢到了这次折损」。

        现在改用 ``ExpectationCascade`` 里已经用了很久的同一套合并方式::

            survival  = Π (1 − p_i)              本步一条边都没撞上的概率
            step_hit  = 1 − survival
            step_loss = Σ p_i·loss_i / Σ p_i     命中时折损多少（按概率加权，不偏向重边）
            以 step_hit 掷一次骰；命中则 damage_factor ×= (1 − step_loss)

        这样做有三个后果，都是有意的：

        1. **顺序无关**：全部是乘积与求和，与遍历次序无关；
        2. **与 ``expectation`` 逐字同构**：两个模型的差异因此只剩「掷不掷骰」，
           而旧实现里多出来的「聚合方式」差异是意外的——那会让对照变成双变量；
        3. **单通道时行为与旧实现完全相同**（``step_hit = p``、``step_loss = loss``），
           所以这次改动只影响「同一节点同时被多条边撞」的情形。

        「来源越多越安全」不受影响，它来自**权重摊薄**（每条边的 hit 随 1/n 变小），
        与这里的合并方式无关：总权重固定时 42.3%(n=1) → 39.2%(n=3) → 27.9%(n=9)。

        注意 ``fixed`` / ``sir`` 仍走基类的逐条实现。它们是刻意简化的参照物
        （不区分通道强弱），改动会让「基线」不再是那个固定的尺子。
        """
        if not self.can_take_damage(agent):
            return
        channels: list[tuple[float, float, dict]] = []
        for neighbor_id, source, weight in self.active_neighbors(model, agent):
            if model.edge_polarity(agent.unique_id, neighbor_id) < 0:
                continue  # 替代边只传收益，不传损害
            edge_type = model.edge_type(agent.unique_id, neighbor_id)
            override = model.buffer_override(agent.unique_id, neighbor_id)
            probability, remaining = self.assess(model, agent, source, weight, edge_type, override)
            loss = 1.0 - remaining
            if probability <= 0 or loss <= 0:
                continue
            channels.append((probability, loss, dict(agent.buffer_used or {})))
        if not channels:
            return

        survival = 1.0
        weighted_loss = 0.0
        weight_sum = 0.0
        for probability, loss, _ in channels:
            survival *= 1.0 - probability
            weighted_loss += probability * loss
            weight_sum += probability
        if weight_sum <= 0:
            return

        # 报告里的「实际采用的缓冲」取最可能解释这次折损的那条通道，
        # 而不是遍历到的最后一条（否则这段展示又会随书写顺序漂移）
        agent.buffer_used = max(channels, key=lambda item: item[0] * item[1])[2]

        if model.rng.random() < 1.0 - survival:
            self.infect(model, agent, 1.0 - weighted_loss / weight_sum)

    def buffer_days(self, model, agent, edge_type: str, override: str = "") -> tuple[float, str, str]:
        """取缓冲天数，返回 (天数, 口径名, 依据)。

        优先级：边上的显式声明（``buffer``）> 档案的关系类型策略 > 档案默认口径。
        这样同一条「制裁」边，实物禁运用库存天数、关税用市场准入，不再一刀切。
        """
        kind = override or model.profile.buffer_kind(edge_type)
        computed = derive.compute(kind, agent.raw)
        if computed is not None:
            days, basis = computed.value, computed.basis
        else:
            # 该口径没有输入（如没填库存天数）：退回节点已解析的声明值
            days, basis = float(getattr(agent, "buffer_days", 60)), "fallback"
        return self._with_self_sufficiency(agent, days), kind, basis

    @staticmethod
    def _with_self_sufficiency(agent, days: float) -> float:
        """自给率放大有效缓冲：只被切断进口那一部分，才不会伤到自给的份额。

        1973 年美国石油自给约七成，禁运只影响三成消费，等效缓冲被放大三倍多；
        日本几乎全部依赖进口，自给率接近 0，缓冲原样不变。
        """
        share = min(max(float(getattr(agent, "self_sufficiency", 0.0) or 0.0), 0.0), 0.98)
        if share <= 0:
            return days
        return min(days / max(1.0 - share, 0.02), 1460.0)


class SIRCascade(TransmissionModel):
    """SIR 仓室模型：β 为单次接触传播率，D 为康复期步数。

    权重通过 ``1 - (1 - β)^weight`` 转成多条接触的累积概率，这与 NDlib 里
    按边独立掷骰的语义一致；感染节点在 D 步后转为 Recovered，不再传播也不再被波及。
    """

    key = "sir"
    label = "SIR 仓室传播"
    description = "纯流行病学扩散：β=0.35，康复期 3 步；不区分强弱、忽略国力与杠杆，用作无差别传染的对照组。"

    beta = 0.35
    recovery_steps = 3
    damage = 0.85

    def assess(
        self,
        model,
        agent,
        source,
        weight: float,
        edge_type: str = "",
        buffer_override: str = "",
    ) -> tuple[float, float]:
        probability = 1.0 - (1.0 - self.beta) ** max(float(weight), 0.0)
        return min(probability, 0.95), self.damage

    def on_step_start(self, model) -> None:
        for agent in model.agents.values():
            if agent.status != AFFECTED or agent.infected_at is None:
                continue
            if model.step_count - agent.infected_at >= self.recovery_steps:
                agent.status = RECOVERED


class ThresholdCascade(TransmissionModel):
    """阈值级联（Watts 2002）：已激活邻居的加权占比 ≥ θ 时整体激活，确定性、无恢复。"""

    key = "threshold"
    label = "阈值级联（Watts）"
    description = "当已受创邻居的加权占比超过 50% 时节点才被拖入，强调体系性捆绑，一次冲击可能整片翻红。"

    theta = 0.5
    damage = 0.9

    def step_node(self, model, agent) -> None:
        if agent.status != STABLE:
            return
        total = 0.0
        active = 0.0
        for neighbor_id in model.neighbors(agent.unique_id):
            weight = model.edge_weight(agent.unique_id, neighbor_id)
            total += weight
            source = model.agents.get(neighbor_id)
            if source is not None and source.status in ACTIVE_STATES:
                active += weight
        if total > 0 and active / total >= self.theta:
            self.infect(model, agent, self.damage)


class ExpectationCascade(EconomicCascade):
    """期望值传导（去随机）：冲击公式与 ``economic`` 完全一致，只把「掷骰」换成期望。

    为什么需要它：默认模型对每条活跃边独立掷骰，命中即按固定系数折损——
    于是同一想定在不同种子下只有两种结果（被波及 / 没被波及），
    幅度呈双峰，排序也跟着跳。这不是参数问题，是「一次伯努利 + 固定幅度」的形状问题。

    **幅度为什么不能只折一次**（原实现踩过的坑，已用 40 种子实测钉住）：

        随机模型里，一个节点每个时间步都有一次新的掷骰机会，但一生只被击中一次，
        击中后 ``status`` 变 AFFECTED、``step_node`` 直接 return —— 所以

            E[damage_factor] = 1 − P(曾经被击中) × loss

        而 ``P(曾经被击中) = 1 − Π_t (1 − p_t)`` 随步数单调上升：
        NEM 3.0 卡上的 SUNW，1 步时 P=0.25，6 步时 P=0.78（loss 恒定 0.128）。
        只在第一拍折 p×(1−remaining) 会把 6 步的 0.78 记成第一个 0.25，
        系统性偏低 5–10 个百分点（且步数越多偏得越多）。

    **正确写法**：把「命中密度」按未命中概率加权累加，等价于对全过程取期望：

        S_0 = 1                                 到上一步为止一次没被撞上的概率
        D   = Σ_t S_t · p_t · loss_t            期望折损（只累加一次命中，不叠加）
        S   ← S · (1 − p_t)
        damage_factor = 1 − D

    这个式子在「单次命中、幅度恒定」的随机模型上是**精确**的
    （SUNW 6 步：1 − 0.78×0.128 = 0.900，实测均值 0.901），
    不是近似——所以它可以用作随机模型的交叉验证基准。

    **为什么还要改成同步更新**（第二处必须的改动）：引擎每步会 ``rng.shuffle``
    节点顺序，先被处理的节点在同一拍就能充当传染源，于是即便不掷骰，
    结果仍随种子漂移（泰国洪水 1.80pp、红海 0.68pp）。
    所以本模型把「转为传染源」这个动作**延迟到本步所有节点都算完之后**，
    让每一步的判断都基于步初状态——异步更新本身就是随机性来源，不消掉它，
    这个模型就治不了双峰。代价是传播前沿比随机模型慢半拍，二阶受影响。

    代价有两条，都是结构性的、不可消除：
        1. **失去了「可能完全不发生」这一档**：它算的是期望，不是一次实现；
        2. **部分参与**：期望模型里节点一上来就以「平均强度」充当传染源，
           而随机模型里它要么全身参与要么完全不参与。所以传播链的形状会略有差异。

    仍然沿用 ``economic`` 的打击强度与缓冲口径（含自给率放大、净出口方豁免），
    差异只来自「随机抽样」与「更新顺序」这两处——两者都是随机性的组成部分，
    因此仍然是单变量对照：**去掉随机性会把结果改变多少**。
    """

    key = "expectation"
    label = "期望值传导（去随机）"
    deterministic = True
    description = (
        "与「经济公式」同一套打击/缓冲算式，但不掷骰：把每条边的传播概率与折损幅度分开累积，"
        "取全过程的期望，并按步初状态同步更新。同一想定每次结果完全相同，幅度不再双峰；"
        "代价是不再表达「可能完全不发生」这一档。"
    )

    def on_step_start(self, model) -> None:
        #: 本步的待写入结果。**一切都推迟到步末统一落盘**：
        #: 只要在 step_node 里就地改 status / expectation_survival，先算的节点就会影响后算的，
        #: 而处理顺序由 ``rng.shuffle`` 决定 —— 随机性立刻回来（实测泰国洪水 1.80pp、红海 0.68pp）。
        self._pending: dict[str, tuple[float, float]] = {}
        self._pending_sources: set[str] = set()

    def step_node(self, model, agent) -> None:
        # 震中已经一次性结算过（``initial_shock``），不再参与逐边期望累积；
        # 但 AFFECTED 的节点必须继续累积——「后面几步还会被再撞一次」正是被漏掉的部分。
        if agent.status == CRISIS:
            return
        pending = getattr(self, "_pending", None)
        if pending is None:
            pending = self._pending = {}
        sources = getattr(self, "_pending_sources", None)
        if sources is None:
            sources = self._pending_sources = set()

        survival = 1.0  # 本步「一条边都没撞上」的概率
        weighted_loss = 0.0  # 本步命中时折损的期望（按被撞概率加权，避免 max 偏向重边）
        weight_sum = 0.0
        for neighbor_id, source, weight in self.active_neighbors(model, agent):
            if model.edge_polarity(agent.unique_id, neighbor_id) < 0:
                continue  # 替代边只传收益，不传损害
            edge_type = model.edge_type(agent.unique_id, neighbor_id)
            override = model.buffer_override(agent.unique_id, neighbor_id)
            probability, remaining = self.assess(model, agent, source, weight, edge_type, override)
            # 「源是否入场」本身也是一个随机变量：随机模型里它要么全额传播、要么完全不传播。
            # 取期望就要把传播强度乘上它**已经入场**的概率，否则一个只有 5% 折损的节点
            # 会以 100% 强度当传染源（``assess`` 读的是静态 ``control``，不看源自身伤情），
            # 使一条几乎不会发生的链路变成「永远开着」——红海案例的 DEU 因此虚高 11.5pp。
            if source.status != CRISIS:  # 震中按定义 100% 入场
                entry_prob = max(
                    1.0 - float(getattr(source, "expectation_survival", 1.0)),
                    float(getattr(source, "feedback_loss", 0.0) or 0.0),
                    float(getattr(source, "finance_loss", 0.0) or 0.0),
                )
                probability *= entry_prob
            loss = 1.0 - remaining
            if probability <= 0 or loss <= 0:
                continue
            survival *= 1.0 - probability
            weighted_loss += probability * loss
            weight_sum += probability
        if weight_sum <= 0:
            return
        step_hit = 1.0 - survival  # 本步至少被一条边撞上的概率
        step_loss = weighted_loss / weight_sum

        # 期望折损按「到这一步还没被撞上」的概率加权累加：命中只记一次，不叠加。
        # 结果只进暂存区，落盘在 settle_benefits —— 见 on_step_start 的说明。
        pending[agent.unique_id] = (
            agent.expectation_loss + agent.expectation_survival * step_hit * step_loss,
            agent.expectation_survival * (1.0 - step_hit),
        )
        if agent.status == STABLE:
            sources.add(agent.unique_id)

    def settle_benefits(self, model) -> None:
        """三件事，顺序不能颠倒：

        1. **把本步攒下的结果统一落盘**（同步更新）：折损、未命中概率、以及转传染源。
        2. 再按原逻辑结算份额与租金 —— 它读的必须是**上一步收尾时**的 power
           （已含成本刚性），与随机模型看到的口径一致。所以折损只写 ``damage_factor``，
           绝不在这里写 ``power``：写了，受益方（如电网公司）就会把 0.38 读成 0.99，
           让出份额被低估 40 倍——本模型第一次实现时踩到的坑。
        3. 最后同步 power，供 ``settle_costs`` 继续换算成利润率口径。
        """
        for agent_id, (loss, survival) in getattr(self, "_pending", {}).items():
            agent = model.agents[agent_id]
            agent.expectation_loss = loss
            agent.expectation_survival = survival
            before = 1.0 - agent.damage_factor
            agent.damage_factor = 1.0 - loss
            #: ★ 去随机模型不走 ``infect``，所以归因要在这里补一次。
            #: 漏掉的后果实测过：``expectation`` 下 CHN 残差 3.58e-3，
            #: 而账不平不会报错，只会让「买不到」那一列悄悄变成 0。
            record_loss(agent, before, 1.0 - agent.damage_factor)
        self._pending = {}

        for agent_id in getattr(self, "_pending_sources", ()):
            agent = model.agents[agent_id]
            agent.status = AFFECTED
            agent.infected_at = model.step_count
            # 与 ``infect`` 同形：新传染源立刻带上自身折损
            agent.power = agent.initial_power * agent.damage_factor * (1.0 + agent.gain)
        self._pending_sources = set()

        super().settle_benefits(model)

        for agent in model.agents.values():
            if agent.status != AFFECTED:
                continue
            agent.power = agent.initial_power * agent.damage_factor * (1.0 + agent.gain)


REGISTRY: dict[str, type[TransmissionModel]] = {
    model.key: model
    for model in (FixedCascade, EconomicCascade, ExpectationCascade, SIRCascade, ThresholdCascade)
}
DEFAULT_KEY = EconomicCascade.key


def build(key: str | None) -> TransmissionModel:
    return REGISTRY.get(key or DEFAULT_KEY, REGISTRY[DEFAULT_KEY])()


@dataclass(frozen=True)
class ModelOption:
    key: str
    label: str
    description: str


def available(field_names: tuple[str, ...] | list[str]) -> list[ModelOption]:
    """筛出当前业务档案可用的模型（依赖字段必须齐备）。"""
    names = set(field_names)
    options: list[ModelOption] = []
    for model in REGISTRY.values():
        if set(model.requires) <= names:
            options.append(ModelOption(model.key, model.label, model.description))
    return options
