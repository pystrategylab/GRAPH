"""危机传导仿真引擎（自包含调度器 + 可插拔传导模型）。

为什么不再依赖 Mesa：
    原实现用 ``mesa.time.RandomActivation`` + ``mesa.space.NetworkGrid``。
    但 Mesa 3.x 已删除 ``mesa.time`` 命名空间，而 ``NetworkGrid.get_neighbors()``
    返回的是节点 id 而不是 Agent 对象，原代码不得不在每次 Agent 行动时 O(N) 扫描
    ``schedule.agents`` 反查对象（三份脚本里都留着这句注释）。

现在改为等价的随机激活调度：每个步长内所有 Agent 各行动一次、顺序随机，
并显式维护 ``id -> Agent`` 索引。收益：
    - 零第三方依赖，跨 Mesa 版本稳定；
    - 支持 ``seed`` 复现同一场推演（决策/复盘必需）；
    - 无反查开销，O(E) 每步。

传导规则由 ``transmission.py`` 中的可插拔模型决定，本模块只负责：
拓扑构建、激活顺序、随机源、冲击点结算、状态快照。
"""

from __future__ import annotations

import random
from typing import Any

import networkx as nx

from . import derive
from . import transmission as tx
from .profiles import Profile
from .transmission import AFFECTED, CRISIS, RECOVERED, STABLE

__all__ = [
    "NationAgent",
    "StrategicSandboxModel",
    "STABLE",
    "CRISIS",
    "AFFECTED",
    "RECOVERED",
]


class NationAgent:
    """网络上的一个实体（国家 / 企业）。状态机由传导模型驱动。"""

    def __init__(self, unique_id: str, model: "StrategicSandboxModel", power: float, attrs: dict[str, Any]):
        self.unique_id = unique_id
        self.model = model
        self.power = float(power)
        self.initial_power = float(power)
        self.status = STABLE
        self.infected_at: int | None = None  # 用于 SIR 恢复计时
        self.raw = dict(attrs)  # 保留原始属性：按关系类型切换缓冲口径时要重算
        self.derivations: dict[str, Any] = {}  # 派生字段的计算过程（buffer_days 等）
        self.buffer_used: dict[str, Any] = {}  # 最近一次受创时实际采用的缓冲
        self.gain = 0.0  # 替代转单带来的相对收益（0-0.5）
        self.benefited = False
        #: 收益的两条来源必须分开记（2026-11-15）：界面此前把**所有** gain 都写成
        #: 「承接转单」，于是 1973 卡的沙特（震中，靠 ``epicenter_rent`` 拿涨价租金）
        #: 也被标成「承接了受损方让出的份额」——它一分钱订单都没接。
        #: 三条通道的语义完全不同，混成一个数就等于给收益编了个假来源：
        #:   gain_share  = 沿替代边承接份额（量）
        #:   gain_rent   = 替代边附带的租金 + 震中延迟租金（价）
        #:   gain_export = 出口占比 × 涨价幅度（价，由 ``settle_prices`` 结算）
        self.gain_share = 0.0
        self.gain_rent = 0.0
        self.cost_penalty = 0.0  # 利润率被固定成本压缩的幅度（0-1）
        self.margin_factor = 1.0  # 收入→利润的折算系数（固定成本占比为 0 时恒等）
        self.terms_of_trade = 0.0  # 多付的钱（贸易条件损失，占体量的比例）：进 power
        #: 出口侧的对称项：多收的钱（贸易条件收益，占体量的比例）。
        #: 以前这一侧恒为 0，于是四个出口国「一边被封锁、一边按高价卖完」——
        #: 账面只记了买方，没记卖方。现在用与损失侧完全相同的公式记收益。
        self.terms_of_trade_gain = 0.0
        #: 进口量下降的归因拆分（**两者相加恒等于累计折损**，见 ``step_node``）：
        #:   unserved_demand     = 买不到（禁运/封锁/无替代货源）
        #:   demand_destruction  = 不买了（价格调控、需求破坏、主动降负）
        #: 只做归因、不改总数：``unserved + destruction == 1 − damage_factor``。
        self.unserved_demand = 0.0
        self.demand_destruction = 0.0
        #: 震中被打坏的设施产能：既不是「买不到」也不是「不买了」，单列一科。
        #: 三个科目相加恒等于 ``1 − damage_factor``（守卫钉住这个等式）。
        self.direct_damage = 0.0
        self.price_damage = 0.0  # 其中真正传导到国内价格的部分（CPI 轴上游）：不进 power
        self.inflation_pressure = 0.0  # 二轮螺旋压力（CPI 口径，不计入 GDP 损失）
        self.conflict_cost = 0.0  # 劳资对峙造成的额外产出损失（事件标注驱动）
        #: 监管强制成本造成的实力折损（占初始体量的比例）。
        #: 输入是 ``regulatory_burden``（与利用率无关的强制成本占营收比），
        #: 这里记的是它经固定成本刚性放大后**实际**造成的损失，单独一路归因。
        self.regulatory_cost = 0.0
        #: 定向反向需求/出口回流损失（``demand_loss`` 边或启用 ``feedback_cascade`` 时的 ``export_loss``）。
        #: 与 ``damage_factor``（正向实物断供/准入折损）分开记账，不破坏三科记账恒等式。
        self.feedback_loss = 0.0  # 折算到实体体量 / GDP 口径的反向回流损失 (0-0.6)
        self.feedback_revenue_loss = 0.0  # 受影响出口/渠道收入的反向折损比例 (0-0.95)
        self.feedback_sources: list[dict[str, Any]] = []
        #: 金融、汇率、资本外流与次级清算（SWIFT）通道分项（独立记账，不改写三科恒等式）
        self.fx_depreciation = 0.0  # 本币贬值幅度 (0-0.75)
        self.spread_bps = 0.0  # 主权/跨境融资利差跳升 (bps)
        self.fx_balance_loss = 0.0  # 外币债资产负债表错配损失
        self.financing_loss = 0.0  # 利差与资本外流再融资收缩损失
        self.settlement_loss = 0.0  # 次级金融制裁 / SWIFT 清算冻结贸易摩擦损失
        self.finance_loss = 0.0  # 三项金融子通道复合损失 (0-0.45)
        #: 利润率是否被压到了下限（``transmission.min_margin``）。
        #: 为 True 表示「再糟也就显示这么多」——此时 damage_pct 是封顶值，
        #: 多个节点会并列在同一个数字上，**排序不再有分辨力**。
        #: 这是静默失效点：不加这个标记，报告会把封顶值当成精确读数。
        self.saturated = False
        #: 期望值传导（``expectation``）用的两个累积量，其他模型不读也不写。
        #: ``expectation_survival`` = 到当前步为止「一次都没被撞上」的概率，
        #: ``expectation_loss``  = 已按各步命中密度加权累加的折损期望。
        #: 为什么必须是两个而不是一个：随机模型里「被撞」与「撞多重」是两个独立的量——
        #: 概率随步数单调累积（每步一次新掷骰），幅度却只定格一次、不叠加。
        #: 只折一次（原实现）会漏掉后面几步的机会，把 6 步的 78% 当成 25%。
        self.expectation_survival = 1.0
        self.expectation_loss = 0.0
        #: 累积损害系数（1 = 未受损）。与收益分开记账，
        #: 才能表达「一边被断供、一边接到转单」这种同时发生的现实。
        self.damage_factor = 1.0
        for field in model.node_fields:
            value, derived = field.resolve(attrs)  # 有输入按公式算，否则回落声明值
            raw = int(float(value)) if field.type == "int" else float(value)

            setattr(self, field.name, raw)
            if derived is not None:
                self.derivations[field.name] = derived.record(unique_id, field.name)

        # 未单独声明控制力时，默认「能造成多大伤害」等于「自身承受基数」
        if not attrs.get("control"):
            self.control = float(power)

    def step(self) -> None:
        self.model.transmission.step_node(self.model, self)


class StrategicSandboxModel:
    """一次推演会话的全部状态：拓扑、Agent、随机源、冲击点、传导模型。"""

    def __init__(
        self,
        graph_data: dict[str, Any],
        profile: Profile,
        shock_target: str | None = None,
        seed: int | None = None,
        shock_damage: float = 0.7,
        shock_once: bool = True,
        transmission_key: str | None = None,
        step_days: int | None = None,
        feedback_cascade: bool = False,
    ):
        self.profile = profile
        self.node_fields = profile.node_fields
        self.transmission = tx.build(transmission_key or profile.transmission)
        self.rng = random.Random(seed)
        self.seed = seed
        self.shock_damage = shock_damage
        self.shock_once = shock_once
        #: 是否把卡片 ``export_loss`` 卫星账也接入定向反向需求回流级联（默认 False，保持老卡 100% 兼容）。
        #: 显式声明的 ``type: demand_loss`` 边始终走平行有向通道 ``self.feedback_edges``，不覆盖无向主图。
        self.feedback_cascade = bool(feedback_cascade)
        self.feedback_edges: list[dict[str, Any]] = []
        #: 震中的稀缺租金配置 {after_steps, rate}：供给冲击的价格制定者在延迟后开始获益
        rent = graph_data.get("epicenter_rent") if isinstance(graph_data, dict) else None
        self.epicenter_rent: dict[str, float] = dict(rent) if isinstance(rent, dict) else {}
        #: 国力标度：有基准时 power 由 GDP 换算，幅度才有物理含义
        anchor = graph_data.get("power_anchor") if isinstance(graph_data, dict) else None
        self.power_anchor: dict[str, Any] = dict(anchor) if isinstance(anchor, dict) else {}
        #: 价格冲击：{multiple, basis}——油价/气价翻几倍，决定贸易条件损失
        price = graph_data.get("price_shock") if isinstance(graph_data, dict) else None
        self.price_shock: dict[str, Any] = dict(price) if isinstance(price, dict) else {}
        #: 金融/汇率/次级清算冲击：{rate_hike_bps, fx_depreciation, capital_flight_intensity, swift_freeze, targeted_actors}
        fin = graph_data.get("financial_shock") if isinstance(graph_data, dict) else None
        self.financial_shock: dict[str, Any] = dict(fin) if isinstance(fin, dict) else {}
        #: 一个仿真步长代表多少天。冲击与缓冲按同一时间尺度折算，换步长不必改公式。
        self.step_days = int(step_days or getattr(profile, "step_days", 365))
        self.step_count = 0
        self._shock_applied = False

        self.graph = nx.Graph()
        self.agents: dict[str, NationAgent] = {}
        self.initial_power: dict[str, float] = {}
        self._neighbors: dict[str, list[str]] = {}
        self._align_cache: dict[tuple[str, str], float] = {}
        self._embargo_cache: dict[tuple[str, str], bool] = {}

        self._build(graph_data)

        # 震中不存在时静默降级为「无冲击」，避免 KeyError 中断整页渲染
        self.shock_target = shock_target if shock_target in self.agents else None
        self.shock_active = self.shock_target is not None

    # ---- 构建 ----
    def _build(self, graph_data: dict[str, Any]) -> None:
        for node in graph_data.get("nodes", []):
            node_id = str(node.get("id") or "").strip()
            if not node_id:
                continue
            attrs = {k: v for k, v in node.items() if k != "id"}
            attrs.setdefault("label", node_id)
            self.graph.add_node(node_id, **attrs)

        seen_feedback: set[tuple[str, str]] = set()

        def _register_feedback(item: dict[str, Any], *, from_export_loss: bool = False) -> None:
            src = str(item.get("source") or "")
            tgt = str(item.get("target") or "")
            if src not in self.graph or tgt not in self.graph or src == tgt:
                return
            if (src, tgt) in seen_feedback:
                return
            seen_feedback.add((src, tgt))
            entry: dict[str, Any] = {
                "source": src,
                "target": tgt,
                "type": "demand_loss",
                "weight": float(item.get("weight") or 5.0),
                "from_export_loss": from_export_loss,
            }
            if item.get("share") is not None:
                entry["share"] = float(item["share"])
            if item.get("export_revenue_usd_bn") is not None:
                entry["export_revenue_usd_bn"] = float(item["export_revenue_usd_bn"])
            if item.get("note"):
                entry["note"] = str(item["note"])
            self.feedback_edges.append(entry)

        for edge in graph_data.get("edges", []):
            source, target = str(edge.get("source")), str(edge.get("target"))
            if source not in self.graph or target not in self.graph or source == target:
                continue  # 丢弃悬空/自环边，防止脏数据导致崩溃
            # 定向反向需求回流边走独立平行通道，避免在 nx.Graph 中覆盖正向供给/制裁边
            if str(edge.get("type") or "") == "demand_loss":
                _register_feedback(edge, from_export_loss=False)
                continue
            # 透传证据字段（GDELT 的 mentions/avg_tone 等），供 tooltip 与参谋引用
            attrs = {k: v for k, v in edge.items() if k not in ("source", "target", "weight", "type")}
            attrs["weight"] = float(edge.get("weight", 1) or 1)
            attrs["type"] = edge.get("type", "unknown")
            # 极性由档案的关系类型决定：替代/竞品边传"收益"，其余传"损害"
            attrs.setdefault("polarity", self.profile.relation_polarity(attrs["type"]))
            if attrs["polarity"] < 0:
                # 替代边是有方向的：source 被替代，target 承接份额
                attrs.setdefault("beneficiary", target)
            self.graph.add_edge(source, target, **attrs)

        for item in graph_data.get("feedback_edges") or []:
            if isinstance(item, dict):
                _register_feedback(item, from_export_loss=False)

        if self.feedback_cascade:
            for item in graph_data.get("export_loss") or []:
                if isinstance(item, dict):
                    _register_feedback(item, from_export_loss=True)

        self._neighbors = {node_id: list(self.graph.neighbors(node_id)) for node_id in self.graph.nodes()}
        reference = float(self.power_anchor.get("reference_usd_tn") or 0) if self.power_anchor else 0.0
        for node_id, attrs in self.graph.nodes(data=True):
            power = attrs.get("power", 50)
            gdp = attrs.get("gdp_usd_tn")
            if gdp and reference:
                computed = derive.power_from_gdp(float(gdp), reference)
                if computed is not None:
                    power = computed.value
            agent = NationAgent(node_id, self, power, attrs)
            self.agents[node_id] = agent
            self.initial_power[node_id] = agent.power

    # ---- 查询 ----
    def neighbors(self, node_id: str) -> list[str]:
        return self._neighbors.get(node_id, [])

    def edge_weight(self, u: str, v: str) -> float:
        data = self.graph.get_edge_data(u, v) or {}
        return float(data.get("weight", 1) or 1)

    def edge_type(self, u: str, v: str) -> str:
        data = self.graph.get_edge_data(u, v) or {}
        return str(data.get("type") or "")

    def buffer_override(self, u: str, v: str) -> str:
        """边级缓冲口径覆盖（卡片里逐条关系声明）；空串表示沿用档案策略。"""
        data = self.graph.get_edge_data(u, v) or {}
        return str(data.get("buffer") or "")

    def edge_polarity(self, u: str, v: str) -> int:
        data = self.graph.get_edge_data(u, v) or {}
        return int(data.get("polarity", 1) or 1)

    def edge_beneficiary(self, u: str, v: str) -> str:
        """替代边的受益方 id（边的 target）。无向图里靠这个字段保方向。"""
        data = self.graph.get_edge_data(u, v) or {}
        return str(data.get("beneficiary") or "")

    def edge_rent(self, u: str, v: str) -> float:
        """替代边上的价格租金传导系数（0-1）：份额之外，涨价也会让承接方获益。"""
        data = self.graph.get_edge_data(u, v) or {}
        return float(data.get("rent", 0) or 0)

    def node_kind(self, node_id: str) -> str:
        """实体类型：``state`` / ``firm`` / ``org``（缺省 state）。

        为什么要有这个判断：``align``（阵营一致度）只对**国家间**补给线有意义。
        同一辖区内的企业转单（SOX 的 ``SMALL→BIG4``、REACH 的 ``SPEC_SME→CRO``）
        没有"阵营"可言——把 align 用在这些边上，等于问"这家审计公司和那家小公司
        是不是同盟"，纯属无意义，而且会把审计表塞满假缺口。
        """
        try:
            data = self.graph.nodes.get(node_id) or {}
        except AttributeError:  # 非 networkx 图（测试桩）
            data = {}
        return str(data.get("kind") or "state")

    def edge_alignment(self, u: str, v: str) -> float:
        """这条关系上的阵营一致度（0-1，缺省 1.0）。

        语义是「这条补给线在政治上是否可用」：同盟 1.0、中立 0.5、敌对 0.0。
        它**不产生**任何损害，只决定 ``settle_benefits`` 里 relief 边是否通电——
        敌对国不会因为别人缺货就把货卖给他，这是替代边最容易被高估的地方。

        缺省 1.0 而不是 0.5：既有 26 张卡一条 align 都没填，缺省必须保持原行为；
        0.5 会让所有老卡的替代收益静默减半。**缺省值就是兼容性承诺。**
        """
        cache = getattr(self, "_align_cache", None)
        pair = (u, v) if u <= v else (v, u)
        if cache is not None and pair in cache:
            return cache[pair]
        data = self.graph.get_edge_data(u, v) or {}
        explicit = data.get("align")
        if explicit is not None:
            result = float(explicit)
        else:
            #: 卡片没写就查条约表（``data/alignment.yaml``）：值由**条约状态**映射，
            #: 而不是由人打分。表里没有这一对时回落到 1.0（不限制替代边），
            #: 缺口由 `run_alignment_audit.py` 列出来——**不猜、不插值**。
            from . import alignment as _alignment

            found = _alignment.value(u, v)
            result = _alignment.DEFAULT_ALIGN if found is None else float(found)
        if cache is not None:
            cache[pair] = result
        return result

    def edge_embargo(self, u: str, v: str) -> bool:
        """这条边上是否**存在禁运/制裁**（阻断供货）。

        与 ``edge_alignment`` 分工：同盟回答「战时站不站一边」，
        禁运回答「现在能不能卖货」。对替代/转单边起作用的是后者——
        `CHN→VNM` 无共同防御条约，但也没有禁运，转单照常可用。
        """
        cache = getattr(self, "_embargo_cache", None)
        pair = (u, v) if u <= v else (v, u)
        if cache is not None and pair in cache:
            return cache[pair]
        data = self.graph.get_edge_data(u, v) or {}
        explicit = data.get("embargo")
        if explicit is not None:
            result = bool(explicit)
        else:
            from . import alignment as _alignment

            found = _alignment.embargo(u, v)
            result = _alignment.DEFAULT_EMBARGO if found is None else bool(found)
        if cache is not None:
            cache[pair] = result
        return result

    def edge_semantics(self, u: str, v: str) -> str:
        """替代边的语义：relief / reroute（承接供货）· relay（同阵营价格传导）· comp（竞争）。

        空串按 relief 处理——与 ``analogue.fingerprint`` 里数「真正的承接边」的口径一致。
        这个字段只影响**收益归哪一门**：relay 边不该产生「承接转单」，
        因为它表达的是「同阵营一起享受涨价」，不是「接到别人让出的订单」。
        """
        data = self.graph.get_edge_data(u, v) or {}
        return str(data.get("semantics") or "") or "relief"

    @property
    def model_label(self) -> str:
        return self.transmission.label

    def active_count(self) -> int:
        """受创节点数（Crisis + Affected）。"""
        return sum(1 for agent in self.agents.values() if agent.status in (CRISIS, AFFECTED))

    # ---- 推进 ----
    def step(self) -> None:
        self._apply_shock()
        self.transmission.on_step_start(self)
        order = list(self.agents.values())
        self.rng.shuffle(order)
        for agent in order:
            agent.step()
        # 损害结算完再结算替代收益：受益方是"因别人受创而获单"，天然滞后一步
        self.transmission.settle_benefits(self)
        self.transmission.settle_costs(self)
        self.transmission.settle_prices(self)
        self.transmission.settle_politics(self)
        self.transmission.settle_finance(self)
        self.transmission.settle_feedback(self)
        self.step_count += 1

    def run(self, steps: int) -> int:
        for _ in range(max(int(steps), 0)):
            self.step()
        return self.step_count

    def _apply_shock(self) -> None:
        if not self.shock_active:
            return
        if self._shock_applied and self.shock_once:
            return
        self.transmission.initial_shock(self, self.agents[self.shock_target])  # type: ignore[index]
        self._shock_applied = True

    # ---- 导出 ----
    def snapshot(self) -> nx.Graph:
        """返回拓扑 + 当前实力的副本（原实现直接改写 self.G，导致状态难以回滚）。"""
        graph = self.graph.copy()
        for node_id, agent in self.agents.items():
            graph.nodes[node_id]["power"] = agent.power
            graph.nodes[node_id]["status"] = agent.status
            graph.nodes[node_id]["gain_pct"] = round(agent.gain * 100, 1)
            graph.nodes[node_id]["feedback_pct"] = round(agent.feedback_loss * 100, 3)
            graph.nodes[node_id]["feedback_rev_pct"] = round(agent.feedback_revenue_loss * 100, 2)
            graph.nodes[node_id]["finance_loss_pct"] = round(agent.finance_loss * 100, 2)
            graph.nodes[node_id]["fx_depreciation_pct"] = round(agent.fx_depreciation * 100, 1)
            graph.nodes[node_id]["spread_bps"] = round(agent.spread_bps, 0)
        if self.feedback_edges:
            graph.graph["feedback_edges"] = [dict(item) for item in self.feedback_edges]
        return graph

    def damage_report(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for node_id, agent in self.agents.items():
            before = self.initial_power.get(node_id, agent.power) or 0.0
            if before <= 0:
                continue
            delta = (agent.power - before) / before * 100  # 负数 = 受损，正数 = 受益
            rows.append(
                {
                    "id": node_id,
                    "entity": self.graph.nodes[node_id].get("label", node_id),
                    "power_initial": round(before, 1),
                    "power_now": round(agent.power, 1),
                    "status": agent.status,
                    "delta_pct": round(delta, 1),
                    "damage_pct": round(max(0.0, -delta), 1),
                    # 收益单独记账：可以同时"受损 -20%、受益 +12%"
                    "gain_pct": round(agent.gain * 100, 1),
                    #: 收益的三条来源分开报（2026-11-15）：不让界面把「涨价租金」
                    #: 写成「承接转单」。三者相加 = gain_pct（已在来源端按封顶同比缩放）。
                    "gain_share_pct": round(agent.gain_share * 100, 1),
                    "gain_rent_pct": round(agent.gain_rent * 100, 1),
                    "gain_export_pct": round(getattr(agent, "terms_of_trade_gain", 0.0) * 100, 1),
                    #: 三者的**合成**收益（1+g）（1+export）−1。
                    #: 为什么要单列：只有出口侧的受益方（纯出口国）在 ``gain_pct`` 上恒为 0，
                    #: 于是「受益方识别」会把它们全部漏掉——2010 小麦卡的美国、
                    #: 澳大利亚、加拿大就是这样被漏掉的。两个系数在 power 上是相乘的，
                    #: 合成后才是真正落到实力上的增益。
                    "gain_total_pct": round(
                        ((1.0 + agent.gain) * (1.0 + float(getattr(agent, "terms_of_trade_gain", 0.0))) - 1.0)
                        * 100,
                        1,
                    ),
                    "cost_pct": round(agent.cost_penalty * 100, 1),
                    #: 贸易条件损失 = 多付的钱（占体量的比例）。这是 GDI 轴，不随传导率折减。
                    "tot_pct": round(agent.terms_of_trade * 100, 1),
                    #: 出口侧的对称项：多收的钱。账面两边都记，才不会「只记买方」。
                    "tot_gain_pct": round(agent.terms_of_trade_gain * 100, 1),
                    #: 换分母：同一笔账，改按「居民最终消费」而不是 GDP 计量。
                    #: 这是换刻度不是换模型（分子分母都可独立复核）；未填消费占比时给 None，
                    #: 不给一个看起来中性的 0——「没数据」和「没损失」必须长得不一样。
                    "household_pct": (
                        round(agent.terms_of_trade / float(agent.household_consumption_share) * 100, 1)
                        if float(getattr(agent, "household_consumption_share", 0.0) or 0.0) > 0
                        else None
                    ),
                    #: 实物折损的归因拆分。三科相加 = 1 − damage_factor（守卫钉住）。
                    "unserved_pct": round(agent.unserved_demand * 100, 1),
                    "demand_pct": round(agent.demand_destruction * 100, 1),
                    "direct_pct": round(agent.direct_damage * 100, 1),
                    #: 其中传导到国内价格的部分 = CPI 轴的上游（随 ``domestic_pass_through`` 折减）
                    "price_pct": round(agent.price_damage * 100, 1),
                    "inflation_pct": round(agent.inflation_pressure * 100, 1),
                    "conflict_pct": round(agent.conflict_cost * 100, 1),
                    # 监管强制成本经成本刚性放大后的归因损失（与 cost_pct 不重叠）
                    "regulatory_pct": round(agent.regulatory_cost * 100, 1),
                    # 有量纲的总量损失：贸易条件损失 + 对峙停产损失（两者都是占体量的百分比）。
                    #: ★ 用 ``terms_of_trade`` 而不是 ``price_damage``：多付的钱是全额，
                    #: 压价只改承担者、不改大小（见 ``transmission.settle_prices`` 的说明）。
                    "gdp_loss_pct": round(
                        (1.0 - (1.0 - agent.terms_of_trade) * (1.0 - agent.conflict_cost)) * 100, 1
                    ),
                    "buffer": agent.buffer_used or None,
                    # 定向反向需求/出口回流损失（独立记账，不破坏三科恒等式）
                    "feedback_pct": round(agent.feedback_loss * 100, 3),
                    "feedback_rev_pct": round(agent.feedback_revenue_loss * 100, 2),
                    "feedback_sources": [dict(src) for src in agent.feedback_sources],
                    # 金融、汇率、资本外流与次级清算通道（独立记账，不破坏三科恒等式）
                    "finance_loss_pct": round(agent.finance_loss * 100, 2),
                    "fx_depreciation_pct": round(agent.fx_depreciation * 100, 1),
                    "spread_bps": round(agent.spread_bps, 0),
                    "fx_balance_pct": round(agent.fx_balance_loss * 100, 2),
                    "financing_pct": round(agent.financing_loss * 100, 2),
                    "settlement_pct": round(agent.settlement_loss * 100, 2),
                    # 封顶标记：True 表示这个数字是「下限压出来的」，不是算出来的
                    "saturated": bool(agent.saturated),
                }
            )
        # 受损者在前（按伤害降序），受益者在后（按收益降序）
        rows.sort(key=lambda row: (-row["damage_pct"], -row["gain_pct"]))
        return rows
