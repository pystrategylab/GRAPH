"""历史回测：用史料构图的固定基准集，检验传导机制的方向性。

为什么这样设计：
    回测最容易作弊的地方是"图跟着模型走"——让 LLM 现场生成一张图，再用模型去推，
    本质上是在检验模型的记忆，而不是机制。所以基准集里的节点、边权、震中全部
    由史料人工校订并冻结在 ``benchmarks/*.json`` 中，与模型推理完全解耦。

计分口径：
    - 只比"受害者"：震中按定义必然折损，因此不参与排序；
    - 主指标 overlap@3：模型受损前三与史实前三的交集比例（方向性）；
    - 辅指标 Spearman ρ：共同节点的受损次序相关性（单调性）；
    - 多种子重复，报告均值，避免把一次随机结果当成结论。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Sequence

from . import cards as card_store
from . import profiles
from . import transmission as tx
from .engine import StrategicSandboxModel
from .profiles import Profile

DEFAULT_DIR = card_store.CARDS_DIR
#: 回测默认种子集。**2026-11-17 从 3 个扩到 30 个**。
#:
#: 为什么改：默认模型（``economic``）是逐边掷骰的随机级联，单步命中概率就是
#: ``impact = hit/(buffer+hit)``。2014 俄食品禁令卡实测单步 p≈15%，六个步长里
#: 「一次都没被打到」的概率高达 23%–43%（POL 77% 会中、DEU 只有 3% 会中）。
#: 于是同一张卡在不同种子上给出 1.00 / 0.33 / 0.00 三种 overlap，3 个种子取均值
#: 等于抽签——0.44 这个数里有一半是抽样噪声，不是机制表现。
#:
#: 30 个种子是 ``SCENARIO_SEEDS`` 早就在用的口径（理由相同：双峰分布下均值没意义）。
#: 代价：20 例 × 5 模型 × 30 种子 ≈ 3000 次仿真，实测秒级，可接受。
DEFAULT_SEEDS = tuple(range(30))
#: 情景卡专用种子集。**为什么不能沿用 3 个种子**：情景卡的排序不参与打分，但它会被印进报告，
#: 而默认模型是逐边掷骰的随机级联，单卡可能出现**双峰**（霍尔木兹卡的中国：22/30 个种子给 0.7%、
#: 8/30 给 2.5%，中间值不存在）。3 个种子里只要有 1 个落在高支，**均值**就会被拉过去并把该国排到第 1
#: ——2026-11-14 实测：seed 7/42/2024 的均值给「中国 1.3 > 韩国 1.2」，而逐种子投票是 18/30
#: 「韩国 > 印度 > 中国」。均值法在双峰分布上本来就没有意义，种子数少只是把这件事放大。
#: 30 个种子是项目里 `_run_hormuz.py` 已经在用的口径；单次模型 0.8ms，两张情景卡共 +1.3s。
SCENARIO_SEEDS = tuple(range(30))
TOP_K = 3
PASS_THRESHOLD = 0.66  # 前三命中两个及以上
PARTIAL_THRESHOLD = 0.33

#: 时间切分线：事件年份 ≥ 此值的案例划入**留出集**，早于此值的进标定集。
#:
#: 为什么需要这条线：过去的口径是「12 个案例一起算均分」，于是同一批案例既被当作
#: 调参的依据、又被用来证明参数对——这是隐性泄漏。切分**不能追溯修复已经发生的调参**
#: （参数此前确实是看着全部案例定的），它只能回答一个更窄的问题：
#: 机制在**晚近案例**上是否同样成立，还是只在早期案例上成立。
#:
#: 取 2018 而不是取中位数（2013/2018 之间）：2018 之后有 7 个案例（贸易战、集采、
#: 日韩材料、芯片荒、欧洲能源、NEM3、红海），覆盖 price/physical/access/regulatory_cost
#: 四类；若取 2013，留出集只剩 3 个案例，均值就退化成一次抽样。
HOLDOUT_FROM = 2018

#: 一个冲击类型至少要有几个案例，才配拿来下「类内结论」。
#:
#: 与 ``analogue.MIN_SPAN`` 同一个道理：样本撑不起的维度不该当判据。
#: 5 是能跑通「逐案例配对胜负」的最小奇数样本（3 个案例里 2:1 的胜负，
#: 双边符号检验 p=1.0，什么也证明不了）。
MIN_CASES_PER_TYPE = 5

#: 案例年份的抽取口径：先看 key 前缀（``1973_oil_crisis``），退而看 ``time_window``。
#: 都不含年份时返回 None——这类案例一律留在标定集（不能因为「不知道年份」就丢进留出集，
#: 那会让留出集变成垃圾桶）。
_YEAR_PATTERN = re.compile(r"(?:19|20)\d{2}")


def case_year(key: str, time_window: str = "") -> int | None:
    """从卡片 key（其次 ``time_window``）抽事件年份；抽不到返回 None。"""
    match = _YEAR_PATTERN.search(key) or _YEAR_PATTERN.search(time_window or "")
    return int(match.group(0)) if match else None


@dataclass(frozen=True)
class Case:
    """一个冻结的历史情景：图 + 震中 + 史实后果。"""

    key: str
    label: str
    profile_key: str
    epicenter: str
    steps: int
    time_window: str
    narrative: str
    graph: dict[str, Any]
    truth_ranked: tuple[str, ...]
    truth_beneficiaries: tuple[str, ...]
    basis: str
    notes: str
    sources: tuple[str, ...]
    #: 排序中属于推断（供应链连带、凑足受害方等）而非史料直陈的实体
    inferred_ranked: tuple[str, ...] = ()
    #: 史料给出的受损幅度（正数百分比），有值时才检验"幅度"
    truth_magnitude: dict[str, float] = field(default_factory=dict)
    magnitude_basis: str = ""
    #: gdp = 占 GDP 的损失（对账用贸易条件+对峙）；output = 产出/营收损失（对账用分配层折损）
    magnitude_kind: str = "gdp"
    #: 这个数字**实际测的是什么**（「石油进口账单增量 ÷ GDP」这类）。
    #: `magnitude_kind` 只区分 gdp/output，不足以判断史料与模型输出是否同一个量。
    magnitude_caliber: str = ""
    #: `ranked` 是按什么排的（「1980 年 CPI + 衰退深度」这类）。模型排的是分配层
    #: 实力折损，史料常按通胀/失业这类结果口径——机制不同时会给出相反次序。
    ranking_caliber: str = ""
    #: 卡片自认排序口径与模型输出**相反**（见 `GroundTruth.ranking_comparable`）。
    #: 为 False 时配对检验跳过该案例——它必然判模型输，那一票不含模型质量信息。
    ranking_comparable: bool = True
    #: 没有幅度锚点的原因（有值时表示该案例只判方向）
    magnitude_gap: str = ""
    #: 冲击类型：price / physical / access / mixed（只有 price 型报幅度）
    shock_type: str = "physical"
    #: 一步代表多少天（由案例时间窗与步数推算），决定冲击的时间尺度
    step_days: int = 365
    #: 事件年份（由 key / time_window 抽取）。只用于时间切分，不参与仿真。
    #: None 表示抽不到年份——这类案例留在标定集，不进留出集。
    year: int | None = None

    @property
    def profile(self) -> Profile:
        return profiles.get(self.profile_key)

    def labels(self) -> dict[str, str]:
        return {node["id"]: node.get("label", node["id"]) for node in self.graph["nodes"]}

    def label_of(self, node_id: str) -> str:
        return self.labels().get(node_id, node_id)


@dataclass(frozen=True)
class ModelScore:
    case_key: str
    case_label: str
    model_key: str
    model_label: str
    overlap: float
    overlap_low: float
    overlap_high: float
    spearman: float | None
    model_rank: tuple[str, ...]
    truth_rank: tuple[str, ...]
    verdict: str
    #: 幅度比 = 模型折损 / 史料折损 的中位数；幅度误差 = 平均相对误差（%）
    amplitude_ratio: float | None = None
    amplitude_error: float | None = None
    mean_damage: dict[str, float] = field(default_factory=dict)
    #: 有量纲的总量损失（贸易条件口径），幅度对账用这个
    mean_loss: dict[str, float] = field(default_factory=dict)
    #: 因模型无该口径输出而无法对账的锚点个数
    amplitude_skipped: int = 0
    #: 收益命中率：模型判定的受益方与史实受益方的交集比例
    benefit_overlap: float | None = None
    model_gainers: tuple[str, ...] = ()
    #: 顶到利润率下限的节点（任一随机种子触发即计入）。
    #: 这些节点的 damage 是封顶值而不是算出来的值，**排名在它们之间没有分辨力**。
    saturated: tuple[str, ...] = ()

    def as_row(self) -> dict[str, Any]:
        return {
            "案例": self.case_label,
            "传导模型": self.model_label,
            "overlap@3": round(self.overlap, 2),
            "区间": f"{self.overlap_low:.2f}–{self.overlap_high:.2f}",
            # 统一用 float/None，避免 None 变成 "—" 后与数值混列导致 pyarrow 序列化失败
            "Spearman ρ": None if self.spearman is None else round(self.spearman, 2),
            "幅度比": self.amplitude_ratio,
            "幅度误差%": self.amplitude_error,
            "受益命中": self.benefit_overlap,
            "触顶节点": len(self.saturated),
            "判定": self.verdict,
        }


@dataclass(frozen=True)
class BacktestReport:
    cases: tuple[Case, ...]
    scores: tuple[ModelScore, ...]
    seeds: tuple[int, ...]
    #: 时间切分线；None 表示未做切分（此时报告不出「时间切分」一节）。
    holdout_from: int | None = None

    def rows(self) -> list[dict[str, Any]]:
        return [score.as_row() for score in self.scores]

    def split(self) -> tuple[tuple[Case, ...], tuple[Case, ...]]:
        """按年份切分：返回 (标定集, 留出集)。

        年份取不到（``case.year is None``）的案例留在标定集：把它塞进留出集
        等于让留出集变成一个「不知道是什么」的垃圾桶。
        """
        line = self.holdout_from if self.holdout_from is not None else HOLDOUT_FROM
        calibration = tuple(case for case in self.cases if case.year is None or case.year < line)
        holdout = tuple(case for case in self.cases if case.year is not None and case.year >= line)
        return calibration, holdout

    def holdout_rows(self) -> list[dict[str, Any]]:
        """每个模型在标定集 / 留出集上的均值对比。

        这张表是**事后诊断**，不是无泄漏验证：参数此前确实是看着全部案例定的，
        切分不能倒回去改这件事。它只能回答「晚近案例上是否同样成立」。
        """
        calibration, holdout = self.split()
        cal_keys = {case.key for case in calibration}
        hold_keys = {case.key for case in holdout}
        buckets: dict[str, list[ModelScore]] = {}
        for score in self.scores:
            buckets.setdefault(score.model_key, []).append(score)
        rows: list[dict[str, Any]] = []
        for items in buckets.values():
            cal = [item.overlap for item in items if item.case_key in cal_keys]
            hold = [item.overlap for item in items if item.case_key in hold_keys]
            cal_mean = round(sum(cal) / len(cal), 2) if cal else None
            hold_mean = round(sum(hold) / len(hold), 2) if hold else None
            rows.append(
                {
                    "传导模型": items[0].model_label,
                    "标定集均值": cal_mean,
                    "留出集均值": hold_mean,
                    "标定集案例数": len(cal),
                    "留出集案例数": len(hold),
                    "差（留出 − 标定）": (
                        round(hold_mean - cal_mean, 2)
                        if cal_mean is not None and hold_mean is not None
                        else None
                    ),
                }
            )
        rows.sort(key=lambda row: -(row["标定集均值"] or 0.0))
        return rows

    def coverage(self) -> list[dict[str, Any]]:
        """冲击类型的样本覆盖度：低于 ``MIN_CASES_PER_TYPE`` 的类型不配下类内结论。"""
        from . import analogue as analogue_mod  # 延迟导入，避免循环依赖

        counts: dict[str, int] = {}
        for case in self.cases:
            counts[case.shock_type] = counts.get(case.shock_type, 0) + 1
        rows: list[dict[str, Any]] = []
        for kind, label in analogue_mod.TYPE_TEXT.items():
            if kind not in counts:
                continue
            rows.append(
                {
                    "冲击类型": label,
                    "案例数": counts[kind],
                    "门槛": MIN_CASES_PER_TYPE,
                    "状态": "够" if counts[kind] >= MIN_CASES_PER_TYPE else "不足",
                    "缺口": max(0, MIN_CASES_PER_TYPE - counts[kind]),
                }
            )
        return rows

    def by_shock_type(self) -> list[dict[str, Any]]:
        """按冲击类型 × 传导模型拆分方向命中。

        只看总分会掩盖一件事：不同冲击类型下，机制的价值完全不同。
        """
        from . import analogue as analogue_mod  # 延迟导入，避免循环依赖

        labels = dict(analogue_mod.TYPE_TEXT)
        # 短名从注册表派生，**不要手写死**：之前这里写死了四个模型，
        # 于是加进第五个之后，排行榜上有它、分类表里却没它——静默漏算一整个维度。
        short = {key: cls.label.split("（")[0] for key, cls in tx.REGISTRY.items()}
        index = {case.key: case for case in self.cases}
        scored = {score.model_key for score in self.scores}
        assert scored <= set(short), f"回测里出现了未登记的传导模型：{scored - set(short)}"
        order = [key for key in short if key in scored]
        rows: list[dict[str, Any]] = []
        for kind, label in labels.items():
            kind_scores = [
                score
                for score in self.scores
                if index.get(score.case_key) and index[score.case_key].shock_type == kind
            ]
            if not kind_scores:
                continue
            case_count = len({item.case_key for item in kind_scores})
            row: dict[str, Any] = {
                "冲击类型": label,
                "案例数": case_count,
                # 覆盖状态直接并进这张表：读者看到 0.89 时，必须同时看到它是几例给出的。
                "覆盖": "够" if case_count >= MIN_CASES_PER_TYPE else f"不足（门槛 {MIN_CASES_PER_TYPE}）",
                "报幅度": "是" if kind == "price" else "否",
            }
            for key in order:
                values = [item.overlap for item in kind_scores if item.model_key == key]
                row[short[key]] = round(sum(values) / len(values), 2) if values else None
            rows.append(row)
        return rows

    def by_model(self) -> list[dict[str, Any]]:
        buckets: dict[str, list[ModelScore]] = {}
        for score in self.scores:
            buckets.setdefault(score.model_key, []).append(score)
        rows: list[dict[str, Any]] = []
        for key, items in buckets.items():
            overlaps = [item.overlap for item in items]
            rhos = [item.spearman for item in items if item.spearman is not None]
            rows.append(
                {
                    "传导模型": items[0].model_label,
                    "平均 overlap@3": round(sum(overlaps) / len(overlaps), 2),
                    "平均 ρ": round(sum(rhos) / len(rhos), 2) if rhos else None,
                    "通过案例": sum(1 for item in items if item.verdict == "方向命中"),
                    "案例数": len(items),
                }
            )
        rows.sort(key=lambda row: (-row["平均 overlap@3"], row["传导模型"]))
        return rows

    def best_model(self) -> dict[str, Any] | None:
        """均值 overlap@3 最高的模型。

        **名字里的「best」只是排序，不是结论。** §12.1 的配对检验显示：10 个案例里
        有 7 个模型间完全并列、其余投 2:1，双边符号检验 p=1.0 —— 第一档内的均值差
        不构成可辩护的优劣。所以引用这个结果时必须写成「均值第一的模型」，
        不能写成「最优模型」，并且要说明换同档另一个模型数字会变。
        """
        rows = self.by_model()
        return rows[0] if rows else None

    def benefit_scores(self) -> list[dict[str, Any]]:
        """受益方识别命中率（只统计史实给出了受益方的案例）。"""
        rows: list[dict[str, Any]] = []
        for score in self.scores:
            if score.benefit_overlap is None:
                continue
            case = next((item for item in self.cases if item.key == score.case_key), None)
            rows.append(
                {
                    "案例": score.case_label,
                    "传导模型": score.model_label,
                    "命中率": score.benefit_overlap,
                    "模型判定受益方": "、".join(
                        (case.label_of(node) if case else node) for node in score.model_gainers
                    )
                    or "—",
                }
            )
        return rows

    def verdict(self) -> str:
        from . import test_power  # 延迟导入，避免循环依赖

        # 结论句要锚定**参考模型**（默认模型），不能锚定排行榜第一名：
        # 去随机对照与参考模型的差距在 1 个案例之内，属于种子噪声，不是胜负。
        # 若跟着榜首走，结论句会把「换了个读法」说成「换了个更好的模型」。
        reference = tx.DEFAULT_KEY
        best = next((row for row in self.by_model() if row["传导模型"] == tx.build(reference).label), None)
        if not best:
            best = self.best_model()
        if not best:
            return "基准集为空，无法回测。"
        benefits = [row for row in self.benefit_scores() if row["传导模型"] == best["传导模型"]]
        benefit_note = ""
        if benefits:
            hits = sum(1 for row in benefits if row["命中率"] >= 0.5)
            benefit_note = f"；受益方识别 {hits}/{len(benefits)} 个案例命中（替代边 + 稀缺租金）"
        # 只数**真有幅度锚点**的价格案例：价格型里也有只判方向的
        # （2008 油价冲顶就是——窗口后段被金融危机污染，无法给出可归因的幅度锚点）。
        # 用 `shock_type == "price"` 直接计数会把「4 个价格案例」写成「4 个幅度可对账」，
        # 多出来那一个恰好是没有锚点的，是最容易被读成过度声称的一句。
        price_cases = [
            case for case in self.cases if case.shock_type == "price" and case.truth_magnitude
        ]
        # 措辞必须收窄：这几个案例对得上的是**价格通道**（settle_prices 的贸易条件损失），
        # 它们根本不经过 assess 里的 severity_scale。写成「可对账幅度」会被读成
        # 「整条传导链的幅度都标定过了」——而第三节已证明那个斜率没有任何锚点。
        #
        # 公式写符号不写数：各价格卡的 multiple 不同，写死其中任何一个
        # 都会让另外几张读起来像反例；ε 也直接抽自模型，改了它这句话自动跟着变。
        elasticity = float(getattr(tx.build(tx.DEFAULT_KEY), "import_demand_elasticity", 0.0) or 0.0)
        magnitude_note = (
            f"其中 {len(price_cases)} 个价格型案例的**价格通道**幅度可与史料对账，"
            f"但那个数是 `进口占比 × (m^(1+ε) − 1)` 的乘积（ε={elasticity:g} 是按文献固定的"
            f"短边进口需求弹性，不是从这些锚点反推的）——**右端三项全部外部给定，"
            f"级联不参与**，因此既不为级联折损提供标定，也不是传导精度；其余案例只判方向"
            if price_cases
            else ""
        )
        if best["平均 overlap@3"] >= PASS_THRESHOLD:
            power = None
            try:
                power = test_power.summarise(self)
                effective = len(power["effective"])
            except Exception:  # 结论句不该因为元审计失败而崩掉整页
                effective = None
            scope_note = (
                f"但**这 {len(self.cases)} 个案例里只有 {effective} 个能把模型分出高下**"
                f"（其余是「全体都对」「所有模型同分」或「受害者差异小于 5pp」，见第十二节）。"
                if effective is not None
                else ""
            )
            # 「均值第一」不等于「最优」：§12.1 的配对检验是第一档并列的直接证据。
            # 摘要句在这里就必须收口，否则读者只会记住「经济公式 0.76，领先」。
            tie_note = ""
            if power and power["lead_is_tied"]:
                closest = power["closest"]
                # 有显著关系时必须先报它，否则「第一档并列」会被读成「全都一样」——
                # 而事实上「两个模型显著赢过朴素基线」是一条**可以引用**的结论。
                proven = power.get("proven") or []
                proven_txt = (
                    "已证实的显著关系只有 "
                    + "、".join(
                        f"「{item['label_a']}」胜过「{item['label_b']}」"
                        f"（{item['wins']} 胜 {item['losses']} 负，p={item['p']:.3f}）"
                        for item in proven
                    )
                    + "；"
                    if proven
                    else "还没有任何配对跨过显著性门槛；"
                )
                near_txt = (
                    f"其余最接近的一对是 {closest['wins']} 胜 {closest['losses']} 负"
                    f"（双边 p={closest['p']:.3f}）"
                    if closest
                    else ""
                )
                tie_note = (
                    f"**这个名次不构成「最优」**：第一档 {len(power['lead'])} 个模型并列，"
                    f"{proven_txt}{near_txt}，见 12.1。"
                )
            # 文案必须区分「参考模型」与「均值第一」。旧措辞写成「均值第一的模型
            # （经济公式）0.77」，而表里均值第一是期望值 0.82 —— 一句话里两个说法
            # 打架，读者只会看到「0.77 是第一名」这个错误结论。
            # 这里两件事分开说：参考模型是哪个、均值最高的是哪个。
            top = self.by_model()
            leader = top[0] if top else None
            leader_note = ""
            if leader and leader["传导模型"] != best["传导模型"]:
                # 不写死胜负数字（会随案例集漂移），但**必须按档位实况说话**：
                # 原来这里写死「与参考模型同属第一档、彼此未达显著」——
                # 2026-11-17 把默认种子扩到 30 个之后，期望值传导单独占据第一档
                # 且显著优于参考模型，那句写死的判决就变成了假话。
                tier_text = "它与参考模型的档位关系见 12.1 的配对表"
                try:
                    from . import test_power as _power

                    summary = _power.summarise(self)
                    lead_labels = [row["label"] for row in summary["lead"]]
                    if leader["传导模型"] in lead_labels and best["传导模型"] not in lead_labels:
                        tier_text = "它在配对比较中**显著优于参考模型**（见 12.1）"
                    elif (
                        leader["传导模型"] in lead_labels
                        and best["传导模型"] in lead_labels
                    ):
                        tier_text = "它与参考模型同属第一档、彼此未达显著（见 12.1）"
                except Exception:  # 判定失败不能把整段结论吞掉，退回中性措辞
                    pass
                leader_note = (
                    f"（均值最高的是{leader['传导模型']} {leader['平均 overlap@3']}，"
                    f"{tier_text}）"
                )
            return (
                f"定位：价格冲击沙盘。默认位的参考模型（{best['传导模型']}）在 {best['案例数']} 个历史案例上平均 "
                f"overlap@3 = {best['平均 overlap@3']}{leader_note}，方向性可用{benefit_note}；{magnitude_note}。"
                f"{tie_note}"
                f"{scope_note}"
                f"震中已支持「先亏、后赚、再回落、再扩大」四段，"
                f"收入与成本已分离（固定成本占比放大亏损），仍缺折价出口与替代产能建设这类具体成本项。"
            )
        if best["平均 overlap@3"] >= PARTIAL_THRESHOLD:
            return (
                f"{best['传导模型']} 平均 overlap@3 = {best['平均 overlap@3']}，只能部分复现史实的受损排序，"
                f"说明当前机制对'谁最脆弱'的刻画仍偏粗，结论宜作为风险排序而非预测。"
            )
        return (
            f"全部模型平均 overlap@3 均低于 {PARTIAL_THRESHOLD}，未能复现史实受损排序。"
            f"这比跑出高分更有价值：说明需要重做的是机制层（依赖深度/缓冲/替代），而不是加更多节点。"
        )


def card_to_case(card: card_store.Card) -> Case:
    """已签核且有史实排序的卡片 → 回测案例。图从卡片编译，不再另存一份。"""
    truth = card.ground_truth
    return Case(
        key=card.key,
        label=card.label,
        profile_key=card.profile_key,
        epicenter=card.epicenter,
        steps=card.steps,
        time_window=card.time_window,
        narrative=card.narrative,
        graph=card_store.compile_graph(card, card.profile),
        truth_ranked=truth.ranked if truth else (),
        truth_beneficiaries=truth.beneficiaries if truth else (),
        inferred_ranked=truth.inferred if truth else (),
        basis=truth.basis if truth else "",
        ranking_caliber=truth.ranking_caliber if truth else "",
        ranking_comparable=truth.ranking_comparable if truth else True,
        notes=card.notes,
        sources=card.sources,
        truth_magnitude=dict(truth.magnitude) if truth else {},
        magnitude_basis=truth.magnitude_basis if truth else "",
        magnitude_kind=truth.magnitude_kind if truth else "gdp",
        magnitude_caliber=truth.magnitude_caliber if truth else "",
        magnitude_gap=truth.magnitude_gap if truth else "",
        shock_type=card.impact_kind,
        step_days=card.step_days,
        year=case_year(card.key, card.time_window),
    )


def load_cases(directory: str | Path | None = None, include_draft: bool = False) -> list[Case]:
    """只收「已签核 + 有 ground_truth」的卡片；草稿与过期待复核卡片默认不进基准集。"""
    cards, _ = card_store.load_cards(directory or DEFAULT_DIR, include_draft=include_draft)
    return [card_to_case(card) for card in cards if card.ground_truth and card.usable]


def _average_ranks(values: Sequence[float]) -> list[float]:
    """平均秩：并列值取平均，避免排序偶然性放大成相关性差异。"""
    order = sorted(range(len(values)), key=lambda index: -values[index])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position
        while end + 1 < len(order) and values[order[end + 1]] == values[order[position]]:
            end += 1
        shared = (position + end) / 2 + 1
        for index in range(position, end + 1):
            ranks[order[index]] = shared
        position = end + 1
    return ranks


def _pearson(left: Sequence[float], right: Sequence[float]) -> float | None:
    if len(left) < 2:
        return None
    mean_left = sum(left) / len(left)
    mean_right = sum(right) / len(right)
    cov = sum((a - mean_left) * (b - mean_right) for a, b in zip(left, right))
    var_left = sum((a - mean_left) ** 2 for a in left) ** 0.5
    var_right = sum((b - mean_right) ** 2 for b in right) ** 0.5
    if var_left == 0 or var_right == 0:
        return None
    return cov / (var_left * var_right)


def spearman(damage: dict[str, float], truth_ranked: Sequence[str]) -> float | None:
    common = [node for node in truth_ranked if node in damage]
    if len(common) < 3:
        return None
    model_ranks = _average_ranks([damage[node] for node in common])
    truth_ranks = [float(index + 1) for index in range(len(common))]
    return _pearson(model_ranks, truth_ranks)


def overlap_at_k(model_rank: Sequence[str], truth_rank: Sequence[str], k: int = TOP_K) -> float:
    if not truth_rank:
        return 0.0
    width = min(k, len(truth_rank))
    return len(set(model_rank[:width]) & set(truth_rank[:width])) / width


def _verdict_of(overlap: float) -> str:
    if overlap >= PASS_THRESHOLD:
        return "方向命中"
    if overlap >= PARTIAL_THRESHOLD:
        return "部分命中"
    return "未命中"


def evaluate_case(case: Case, model_key: str, seeds: Iterable[int] = DEFAULT_SEEDS) -> ModelScore:
    profile = case.profile
    overlaps: list[float] = []
    rhos: list[float] = []
    first_rank: tuple[str, ...] = ()
    per_node: dict[str, list[float]] = {}
    per_gain: dict[str, list[float]] = {}
    per_loss: dict[str, list[float]] = {}
    benefit_hits: list[float] = []
    first_gainers: tuple[str, ...] = ()
    saturated: set[str] = set()

    for seed in seeds:
        model = StrategicSandboxModel(
            case.graph,
            profile,
            shock_target=case.epicenter,
            seed=seed,
            transmission_key=model_key,
            step_days=case.step_days,
        )
        model.run(case.steps)
        rows = model.damage_report()
        damage = {row["id"]: row["damage_pct"] for row in rows}
        #: 用**合成收益**而不是 ``gain_pct``：后者只含承接份额与稀缺租金，
        #: 纯出口国的「涨价收益」在它上面恒为 0，会被受益方识别整体漏掉。
        gains = {row["id"]: row.get("gain_total_pct", row.get("gain_pct", 0.0)) for row in rows}
        losses = {row["id"]: row.get("gdp_loss_pct", 0.0) for row in rows}
        for node_id, value in damage.items():
            per_node.setdefault(node_id, []).append(value)
        for node_id, value in losses.items():
            per_loss.setdefault(node_id, []).append(value)
        for node_id, value in gains.items():
            per_gain.setdefault(node_id, []).append(value)
        for row in rows:
            if row.get("saturated"):
                saturated.add(row["id"])
        #: 只把**真的被打到**（damage > 0）的节点算进受害者名次。
        #: 为什么：原来的写法把 0 损害节点也算进来，并列时按 node_id 字母序排，
        #: 于是「一次都没被打到」的节点会顶进前三。2014 俄禁令卡实测：seed 42/2024
        #: 里只有 1 个节点受损，剩下两位分别是 BLR（**受益方**）与 DEU，
        #: overlap 因此从 1.00 掉到 0.33 / 0.00——那不是模型排错，是在一排 0 里点了名。
        #: 有效位口径：不足 ``TOP_K`` 个受害者时，缺的位按「未命中」计，
        #: 所以只有 1 个受害者时 overlap 上限是 1/3，而不是自动满分。
        victims = [
            node_id for node_id in damage
            if node_id != case.epicenter and damage[node_id] > 0
        ]
        ranked = tuple(sorted(victims, key=lambda node_id: (-damage[node_id], node_id)))
        if not first_rank:
            first_rank = ranked
        overlaps.append(overlap_at_k(ranked, case.truth_ranked))
        rho = spearman(damage, case.truth_ranked)
        if rho is not None:
            rhos.append(rho)

        gainers = tuple(
            sorted((node for node, value in gains.items() if value > 0), key=lambda node: -gains[node])
        )
        if gainers and case.truth_beneficiaries:
            width = min(TOP_K, len(case.truth_beneficiaries))
            hits = len(set(gainers[:width]) & set(case.truth_beneficiaries[:width])) / width
            benefit_hits.append(hits)
        if gainers and not first_gainers:
            first_gainers = gainers

    mean_damage = {node_id: round(sum(values) / len(values), 1) for node_id, values in per_node.items()}
    #: 幅度对账用「有量纲的总量损失」（贸易条件口径），而不是分配层级的折损——
    #: 后者回答"谁先断货"，前者才回答"损失多少"，两者混用会造成数量级误判。
    mean_loss = {node_id: round(sum(values) / len(values), 1) for node_id, values in per_loss.items()}
    # 按口径取模型输出：gdp 用贸易条件+对峙，output 用分配层折损（power ∝ 营收时同尺度）
    anchor = mean_loss if case.magnitude_kind == "gdp" else mean_damage
    ratios: list[float] = []
    errors: list[float] = []
    skipped = 0
    for node_id, truth in case.truth_magnitude.items():
        if truth <= 0:
            continue
        value = anchor.get(node_id, 0.0)
        if value <= 0:
            skipped += 1  # 模型在该口径上没有任何输出（例如无价格通道的案例）
            continue
        ratios.append(value / truth)
        errors.append(abs(value - truth) / truth)

    mean_overlap = sum(overlaps) / len(overlaps) if overlaps else 0.0
    return ModelScore(
        case_key=case.key,
        case_label=case.label,
        model_key=model_key,
        model_label=tx.build(model_key).label,
        overlap=mean_overlap,
        overlap_low=min(overlaps) if overlaps else 0.0,
        overlap_high=max(overlaps) if overlaps else 0.0,
        spearman=(sum(rhos) / len(rhos)) if rhos else None,
        model_rank=first_rank,
        truth_rank=case.truth_ranked,
        verdict=_verdict_of(mean_overlap),
        amplitude_ratio=round(median(ratios), 1) if ratios else None,
        amplitude_error=round(sum(errors) / len(errors) * 100, 1) if errors else None,
        mean_damage=mean_damage,
        mean_loss=mean_loss,
        amplitude_skipped=skipped,
        benefit_overlap=round(sum(benefit_hits) / len(benefit_hits), 2) if benefit_hits else None,
        model_gainers=first_gainers,
        saturated=tuple(sorted(saturated)),
    )


def run(
    cases: Sequence[Case] | None = None,
    seeds: Iterable[int] = DEFAULT_SEEDS,
    model_keys: Sequence[str] | None = None,
    holdout_from: int | None = HOLDOUT_FROM,
) -> BacktestReport:
    """跑回测。

    ``holdout_from`` 只影响**报告里的时间切分一节**，不影响任何案例的评分：
    分数照旧全部算出来，切分是对同一批分数的事后切片。
    """
    cases = list(cases if cases is not None else load_cases())
    seed_tuple = tuple(seeds)
    scores: list[ModelScore] = []
    for case in cases:
        keys = list(model_keys) if model_keys else [
            option.key for option in tx.available([field.name for field in case.profile.node_fields])
        ]
        for key in keys:
            scores.append(evaluate_case(case, key, seed_tuple))
    return BacktestReport(
        cases=tuple(cases), scores=tuple(scores), seeds=seed_tuple, holdout_from=holdout_from
    )


# ==========================================
# 报告输出
# ==========================================
def scenario_rows(directory: str | Path | None = None, seeds: Iterable[int] = SCENARIO_SEEDS) -> list[dict[str, Any]]:
    """跑「情景卡」：有 price_shock、没有 ground_truth 的草稿卡（如霍尔木兹关闭）。

    与回测严格区分：情景卡没有史实可对账，只给排序、幅度与稳定性，不参与打分。

    默认种子取 ``SCENARIO_SEEDS``（30 个）而不是 ``DEFAULT_SEEDS``（3 个）：这两张卡都是
    随机级联，损害分布可能双峰，3 个种子的**均值**会被单个高支种子拉到错误的名次
    （2026-11-14 霍尔木兹实测，见 ``SCENARIO_SEEDS`` 的注释）。
    """
    from . import sensitivity  # 延迟导入，避免循环依赖

    cards, _ = card_store.load_cards(directory or DEFAULT_DIR, include_draft=True)
    rows: list[dict[str, Any]] = []
    for card in cards:
        if card.ground_truth or not card.usable and card.status != "draft":
            continue
        if not card.price_shock:
            continue
        case = card_to_case(card)
        model = StrategicSandboxModel(
            case.graph,
            case.profile,
            shock_target=case.epicenter,
            seed=list(seeds)[0],
            transmission_key="economic",
            step_days=case.step_days,
        )
        model.run(case.steps)
        stability = sensitivity.analyze_case(case, seeds=tuple(seeds))
        top = " > ".join(card.label_of(node) for node in stability.baseline)
        rows.append(
            {
                "情景": card.label,
                "震中": card.label_of(case.epicenter),
                "价格倍数": card.price_shock.get("multiple"),
                "前三（多种子均值）": top,
                "稳定性": round(stability.stability, 2),
                "报幅度": "是" if card.impact_kind == "price" else "否",
                # 口径说明直接从卡片读，避免报告与卡片两处各写一遍、日后不同步
                "口径说明": card.notes,
            }
        )
    return rows


def ceiling_note(
    over_ceiling: Sequence[tuple[str, float, float]],
    share_caliber: str,
    caliber_text: str = "",
) -> str:
    """锚点超出 gdp 口径结构上限时的披露句。

    分两种写法，因为**处置方向相反**：

    - 口径已声明（如「石油及成品油进口账单」）：超出说明「要么史料不是同一口径
      （如产出降幅 vs 贸易条件损失），要么该节点占比填低了」——两个选项都能执行。
    - 口径未统一（``unstated_estimate``）：连「是哪一种」都答不出来，硬给两个
      选项等于逼读者挑一个。必须直说不可判读，并指明下一步是先补口径。

    抽成纯函数是为了能用合成输入钉住这两个分支。它会跟着卡库数据漂移：
    某天 2022 卡补齐口径后，``unstated_estimate`` 这一支就再没有真实样本能触发，
    写在 format_markdown 里的断言会静默退化成"永远走 else 也通过"。
    """
    detail = "；".join(
        f"{name} 史料 {truth:.1f}% > 上限 {cap:.1f}%" for name, truth, cap in over_ceiling
    )
    head = f"> **有 {len(over_ceiling)} 个锚点超出本口径的结构上限**（{detail}）。"
    if share_caliber == "unstated_estimate":
        return head + (
            "**这一处不可判读**：本卡的 `share_caliber` 标的是 `unstated_estimate`，"
            "即各国占比来自不同来源、不属于同一个账单口径，"
            "因此无法区分「占比填低」与「史料锚的口径更宽」——"
            "两者处置方向相反（重填输入 vs 换锚点）。"
            "**比值此时不含模型质量信息**；要往下判，先补口径。"
        )
    return head + (
        f"本卡占比口径为「{caliber_text}」。超出说明至少有一处不成立："
        "要么史料不是同一口径（如产出降幅 vs 贸易条件损失），"
        "要么该节点的占比填低了。**比值此时不含模型质量信息**，"
        "不能据此判断模型偏高或偏低。"
    )


def amplitude_dispersion_note(ratios: list[float]) -> str | None:
    """一个案例内部各节点比值极差超一倍时，返回一句披露；否则 ``None``。

    案例级比值是**节点中位数**，单看它会把一个偏得厉害的节点藏起来。2026-11-13 的实例：
    1979 三节点曾是 0.3 / 0.8 / 1.2，中位数 0.8，而那个 0.3 恰好是唯一有问题的节点。
    只要极差超过一倍就明写出来，免得读者从「案例级 0.8×」读成「每个节点都大致对得上」。

    为什么单拎成函数（而不是留在 ``format_markdown`` 里内联）：内联版只能靠**真实卡片里
    存在散度大的样本**才被触发。2026-11-13 把 ``commodity_import_share`` 重填之后，全库
    极差从 3.0 收到 1.6 倍，这条守卫就一直在跑空分支——测试会退化成「打印一句没样本，
    然后通过」。抽出来之后可以用合成比值直接钉住判定边界，与卡片数据解耦。
    （纪律见 ``MEMORY.md``：测分类逻辑要用合成报告，否则会在卡片修好那天变成误报。）
    """
    if len(ratios) > 1 and max(ratios) >= 2 * min(ratios):
        return (
            f"> **本案例内部并不齐**：各节点与史料的比值从 {min(ratios):.1f}× 到 "
            f"{max(ratios):.1f}×。案例级的中位数会把它压平，读幅度请按节点看。"
        )
    return None


def model_agreement(scores, node_ids) -> tuple[bool, float]:
    """各传导模型在这些节点上的 gdp 口径读数是否一致，以及最大差距（pp）。

    为什么需要：`mean_loss` 在 gdp 口径下等于 `commodity_import_share × (m^(1+ε) − 1)`
    （§23 实测 11 个锚点，最大偏差 0.05pp）——**它不含任何传导机制**，所以五个模型必然
    给出同一个数。此时报告若还写「模型：SIR 仓室传播」，等于谎称是 SIR 算出来的。

    反过来，若将来某个模型改走别的通道（不调 `settle_prices`），这里会返回 False 与一个
    非零差距，报告随之改口为「模型间最大相差 X pp」——**结论跟着数据走，不用记得来改**。
    """
    per_node: dict[str, list[float]] = {node: [] for node in node_ids}
    for score in scores:
        for node in node_ids:
            per_node[node].append(float(score.mean_loss.get(node, 0.0)))
    spread = 0.0
    for values in per_node.values():
        if len(values) > 1:
            spread = max(spread, max(values) - min(values))
    return (spread <= 0.1, round(spread, 1))


def price_caliber_text(caliber: str) -> str:
    """价格倍数的口径 → 中文短名。空字符串返回「未声明」。"""
    return {
        "peak": "峰价（冲击期内最高价）",
        "annual_avg": "年均价",
        "import_unit_value": "海关进口单价",
    }.get(caliber, "未声明")


def input_product_note(
    multiple: float,
    import_share: dict[str, float],
    anchor: dict[str, float],
    node_ids,
    elasticity: float | None = None,
) -> str | None:
    """判断该案例的 gdp 口径读数是不是「完全由卡片输入决定」，是则给出披露句。

    背景（2026-11-13 实测）：`settle_prices` 写的是
    ``price_damage = commodity_import_share × (m^(1+ε) − 1)``，右端三项都是外部给定
    （占比与 m 来自卡片、ε 来自文献），`m` 还是全局一个数。于是这个口径下
    **国别次序完全由占比决定**，级联、替代、分配机制一个字都没参与。
    若报告把这一列当成「模型精度」，就是把输入自洽性读成了传导质量。

    为什么用「数值吻合」判而不是直接写死一句话：判据不是「有没有数量响应」这个措辞，
    而是「模型读数是否恰好等于这组输入的乘积」。**2026-11-13 加数量响应时它没有失效**
    ——因为新增的 ε 也是外部给定的常数，不是机制——它只是跟着换了闭式解。
    真到某天这条通道开始读级联/替代的结果，吻合才会失效，披露句自动消失。

    容差 0.2pp：`gdp_loss_pct` 在报告里是保留一位小数，逐节点舍入误差最大 0.1pp。
    """
    if elasticity is None:
        elasticity = tx.IMPORT_DEMAND_ELASTICITY
    factor = tx.import_bill_factor(multiple, elasticity)
    checked = 0
    for node_id in node_ids:
        share = import_share.get(node_id, 0.0)
        value = anchor.get(node_id, 0.0)
        if share <= 0 or value <= 0:
            continue
        checked += 1
        if abs(value - share * (factor - 1.0) * 100.0) > 0.2:
            return None
    if checked < 2:
        return None
    return (
        f"> **本案例的模型读数完全由卡片输入决定**：`损失 = commodity_import_share × "
        f"(m^(1+ε) − 1)`，其中 `m = {multiple:g}`、`ε = {elasticity:g}` 都是外部给定，"
        f"逐节点吻合（误差 ≤0.2pp）——级联、替代、分配机制都没有参与。"
        f"所以这一列检验的是**「占比 × 倍数」这组输入与史料是否自洽**，"
        f"不是传导模型的精度。本库排序那一栏（overlap / ρ）才经过级联。"
    )


#: 留出集与标定集的均值差达到多少才算「实质差别」。
#:
#: 0.15 的口径来源：overlap@3 只有 0 / 0.33 / 0.67 / 1.0 四个取值，
#: 一个案例的位移就是 0.33 个案例；留出集 7 例时，单案例位移带来的均值变化
#: 约 0.05–0.33。取 0.15 意味着「至少三分之一以上的案例换了答案」才配叫差别——
#: 低于这个数的起落就是换案例、换种子的正常抖动。
HOLDOUT_FLAT_GAP = 0.15


def _years_text(cases: Sequence[Case]) -> str:
    """把一组案例的年份压成「1973、1979、2011」这种短串；抽不到年份时明说。"""
    years = sorted({case.year for case in cases if case.year is not None})
    unknown = sum(1 for case in cases if case.year is None)
    text = "、".join(str(year) for year in years) or "年份未知"
    if unknown:
        text += f" + {unknown} 例年份未知"
    return text


def holdout_note(report: BacktestReport) -> str | None:
    """时间切分的判定句：留出集是不是明显低于标定集。

    返回 None 表示这份报告没做切分（``holdout_from is None``），不该渲染这一节。
    判定只锚定**参考模型**（``tx.DEFAULT_KEY``），不锚定排行榜第一：
    跟着榜首走会把「换了个读法」说成「泛化更好」。
    """
    if report.holdout_from is None:
        return None
    calibration, holdout = report.split()
    if len(holdout) < 3:
        return (
            f"留出集只有 {len(holdout)} 个案例，均值在这么小的样本上没有分辨力，"
            f"因此**不做比较**（门槛 3 例）。这一节目前只能当分组清单读。"
        )
    label = tx.build(tx.DEFAULT_KEY).label
    row = next((item for item in report.holdout_rows() if item["传导模型"] == label), None)
    if row is None or row["标定集均值"] is None or row["留出集均值"] is None:
        return "参考模型在某一侧没有案例，无法比较。"
    delta = row["留出集均值"] - row["标定集均值"]
    pair = (
        f"参考模型「{label}」标定集 {row['标定集均值']:.2f}（{row['标定集案例数']} 例）"
        f"→ 留出集 {row['留出集均值']:.2f}（{row['留出集案例数']} 例），差 {delta:+.2f}"
    )
    if delta <= -HOLDOUT_FLAT_GAP:
        return (
            f"{pair}，**留出集明显更低**。两种解释无法用这份数据分开："
            f"①机制在晚近案例上确实弱化（替代渠道、金融对冲、政策干预变多）；"
            f"②参数过拟合了早期案例。无论哪一种，都不该把总分读成「对未来的准确度」。"
        )
    if delta >= HOLDOUT_FLAT_GAP:
        return (
            f"{pair}，留出集更高。**这不构成「泛化良好」的证据**："
            f"切分是事后做的，参数此前已用全部案例调过，晚近案例的优势可能只是"
            f"「案例更规整、史料更全」——这是选择效应，不是模型变强。"
        )
    return (
        f"{pair}，差在 ±{HOLDOUT_FLAT_GAP:.2f} 以内，**两段不可区分**。"
        f"这是支持「机制在两段时间上一致」的最强表述，也仅此而已。"
    )


def format_markdown(report: BacktestReport) -> str:
    # 延迟导入以避免模块级循环依赖；必须放在函数最前面——§二 的档位列与 12.1 都要用它，
    # 曾把导入留在函数后半段，结果 §二 一执行就 NameError（位置错了比没导入更难查）。
    from . import test_power

    # 覆盖不足的类型：§二 的分类表与 §十三 的切分都要引用，先算一次，
    # 免得两处各判一遍（判据分家是这类报告最常见的漂移源）。
    thin_rows = [row for row in report.coverage() if row["状态"] != "够"]
    thin_types = [row["冲击类型"] for row in thin_rows]

    lines: list[str] = ["# GRAPH 传导机制历史回测报告", ""]
    lines.append(
        f"基准案例 {len(report.cases)} 个，随机种子 {', '.join(str(seed) for seed in report.seeds)}，"
        f"指标取多种子均值。"
    )
    lines.append("")
    lines.append("口径：只比较**受害者**（震中按定义必然折损，不参与排序）；"
                 f"overlap@3 = 模型受损前三与史实前三的交集比例；ρ 为共同节点的 Spearman 秩相关；"
                 f"幅度比 = 模型折损 / 史料折损 的中位数（1.0 为完全吻合）。")
    lines.append("")

    lines.append("## 一、结论")
    lines.append("")
    lines.append(report.verdict())
    lines.append("")

    lines.append("## 二、模型档位（同档内不可区分）")
    lines.append("")
    lines.append(
        "档位由**逐案例配对胜负 + 双边精确符号检验**决定（见 12.1），不是均值排名次："
        "**只要上面有任何一个模型显著赢过我，我的档位就必须比它低**（偏序下界），"
        "同档内一律表述为「不可区分」。**注意跨档不代表可区分**——"
        "一个模型掉档只说明它被人显著赢过，不说明它比同档低一位的那个差；"
        "两个模型之间到底能不能分，只看 12.1 里那一对的具体胜负。"
    )
    lines.append("")
    power = test_power.summarise(report)
    tier_of = {row["label"]: row["tier"] + 1 for row in power["board"]}
    lines.append("| 档 | 传导模型 | 平均 overlap@3 | 平均 ρ | 通过案例 | 案例数 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    # 按 (档位, 均值) 排：只按均值排会让「档位 2 的行夹在档位 1 中间」，
    # 读者会以为表做错了。档位是显示的第一关键字。
    for row in sorted(
        report.by_model(), key=lambda item: (tier_of.get(item["传导模型"], 1), -item["平均 overlap@3"])
    ):
        rho = "—" if row["平均 ρ"] is None else f"{row['平均 ρ']:.2f}"
        lines.append(
            f"| {tier_of.get(row['传导模型'], 1)} | {row['传导模型']} | {row['平均 overlap@3']:.2f} | {rho} | "
            f"{row['通过案例']} | {row['案例数']} |"
        )
    lines.append("")
    lines.append("### 期望值传导怎么读（去随机对照）")
    lines.append("")
    lines.append(
        "它不是为了「更准」而加的，而是为了回答另一个问题：**把随机性去掉，排序会不会变**。"
        "同一想定每次给出完全相同的结果（跨全部案例实测跨种子标准差 = 0），"
        "代价是不再有「可能完全不发生」这一档——它算的是期望，不是一次实现。"
    )
    lines.append("")
    lines.append(
        "节点级损害与「经济公式跑 40 个种子的均值」平均差 **0.2–1.3 个百分点**（最大 4.1，"
        "出现在一个双峰节点上），所以两者的分歧在**排序的临界位**上，不在强弱判断上。"
        "上表里它们落在**同一档**——均值差 0.01 换一批种子就会翻（经济公式在同一案例上的区间"
        "就是 0.67–1.00），这正是不许按均值排名次的原因（见 12.1）。"
        "期望值模型的价值不在分数更高，而在**那个分数不会动**。"
    )
    lines.append("")
    sat_by_case: dict[str, set[str]] = {}
    for score in report.scores:
        if score.saturated:
            sat_by_case.setdefault(score.case_label, set()).update(score.saturated)
    lines.append("### 触顶检查（通道饱和）")
    lines.append("")
    lines.append(
        "利润率为负时会被压到下限（`transmission.min_margin`）。此时 `damage` 显示的是**封顶值**，"
        "同一案例里只要有多个节点一起触顶，它们在表里的先后顺序就只是排序函数的副产物，"
        "**不构成强弱判断**。这一节是每次回测都跑的检查，不是只在出问题时才出现。"
    )
    lines.append("")
    if sat_by_case:
        lines.append("| 案例 | 触顶节点（任一模型、任一种子触发即计入） |")
        lines.append("| --- | --- |")
        for label, nodes in sat_by_case.items():
            names = "、".join(sorted(nodes))
            lines.append(f"| {label} | {len(nodes)} 个：{names} |")
    else:
        lines.append(
            "**本次回测无节点触顶**：所有案例的损害值都是算出来的，不是被下限截断的。"
            "（不代表未来不会——把强制成本占比或固定成本占比调高就会触发。）"
        )
    lines.append("")

    lines.append("### 分冲击类型")
    lines.append("")
    lines.append("本系统的定位是**价格冲击沙盘**：只有价格型冲击提供可对账的幅度，其余类型只判方向。")
    lines.append("")
    type_rows = report.by_shock_type()
    if type_rows:
        models = [key for key in type_rows[0] if key not in ("冲击类型", "案例数", "覆盖", "报幅度")]
        lines.append("| 冲击类型 | 案例数 | " + " | ".join(models) + " | 覆盖 | 报幅度 |")
        lines.append("| --- | --- | " + " | ".join("---" for _ in models) + " | --- | --- |")
        for row in type_rows:
            cells = ["—" if row[key] is None else f"{row[key]:.2f}" for key in models]
            lines.append(
                f"| {row['冲击类型']} | {row['案例数']} | " + " | ".join(cells)
                + f" | {row['覆盖']} | {row['报幅度']} |"
            )
    lines.append("")
    if thin_rows:
        lines.append(
            "**覆盖不足的类型不构成类内结论**："
            + "、".join(f"{row['冲击类型']}（{row['案例数']}/{row['门槛']}）" for row in thin_rows)
            + "。这些行里的分数是「少数几个案例的均值」，换个案例就会变；"
            "正确读法是「机制在此类上跑得通」，不是「此类冲击平均能命中多少」。"
            "要下类内结论，先把该类型的案例补到门槛之上（缺口见下表）。"
        )
        lines.append("")
        lines.append("| 类型 | 现有 | 门槛 | 还需补 |")
        lines.append("| --- | --- | --- | --- |")
        for row in thin_rows:
            lines.append(f"| {row['冲击类型']} | {row['案例数']} | {row['门槛']} | {row['缺口']} |")
    lines.append("")

    lines.append("## 三、输入可信度")
    lines.append("")
    lines.append("| 案例 | 已溯源（可复算） | 判断值（无外部数据） |")
    lines.append("| --- | --- | --- |")
    calibration_index = {item.key: item.calibration for item in card_store.load_cards()[0]}
    for case in report.cases:
        calibration = calibration_index.get(case.key, {})
        sourced = "、".join(calibration.get("sourced") or []) or "—"
        judgment = "、".join(calibration.get("judgment") or []) or "—"
        lines.append(f"| {case.label} | {sourced} | {judgment} |")
    lines.append("")
    lines.append(
        "读法：**只有 `sourced` 列表里的字段有出处**。`power` / `asset_multiplier` / `volatility` "
        "目前全部是判断值——这也是幅度仍然对不准的根源：结构可算，标度不可算。"
    )
    lines.append("")
    lines.append(
        "**但「判断值」不等于「结论悬空」**：`python run_params_audit.py` 会把每个字段 "
        "±50% 扫一遍，分出「承重／惰性／接线但从未通电」三类（见 `reports/parameters.md`）。"
        "其中一项结论直接关系到这张表：`physical` 缓冲口径在本库 76 条传损害的边里有 33 条"
        "**回落成了声明的默认值**（卡片写 `stock_days: 0`，而 `derive.physical` 把 0 当成"
        "「没有观测值」），涉及 1973/1979/2018/2022/红海五个案例的主要进口国。"
        "也就是说这些案例表里的 `physical` 口径名，与实际算式并不一致。"
    )
    lines.append("")
    lines.append(
        "**还有一条更根本的**：把 `severity_scale`（原 `max_damage`）按 ±30% 扫一遍会发现，"
        "本库 8/10 个案例的最大受害者折损**近似正比于这个系数**（弹性 > 0.85，见 "
        "`reports/parameters.md` §四）。正比意味着这些案例**无法**为它提供标定——"
        "史料说「损失 30%」，你只要把系数调成 30%/几何 就拟合上了，任何观测都能被任意系数解释。"
        "所以这张表里的百分比，正确读法是「由几何与一个无依据的斜率相乘得到的一组数」，"
        "**能横向比排序，不能纵向当预测**。"
    )
    lines.append("")
    lines.append("## 四、逐案例明细")
    from . import sensitivity  # 延迟导入，避免循环依赖

    stability_index = {item.case: item for item in sensitivity.run_suite()}
    for case in report.cases:
        lines.append("")
        lines.append(f"### {case.label}（{case.time_window}）")
        lines.append("")
        lines.append(f"- 震中：{case.label_of(case.epicenter)}")
        lines.append(
            f"- 时间尺度：每步 {case.step_days} 天（{case.steps} 步 ≈ {case.steps * case.step_days} 天）"
        )
        lines.append(f"- 情景：{case.narrative}")
        lines.append(f"- 史实受损排序：{' > '.join(case.label_of(n) for n in case.truth_ranked)}")
        if case.ranking_caliber:
            lines.append(f"- 排序口径：{case.ranking_caliber}")
        if case.inferred_ranked:
            inferred = "、".join(case.label_of(n) for n in case.inferred_ranked)
            lines.append(
                f"- ⚠ 其中 **{inferred}** 的名次属**推断**（供应链连带／凑足受害方），"
                "史料未直接给出，引用时只宜作参考"
            )
        entry = stability_index.get(case.label)
        if entry is not None and not entry.reportable:
            candidates = "、".join(
                f"{case.label_of(node)}({freq:.0%})" for node, freq in entry.candidates(0.5)
            )
            lines.append(
                f"- ⚠ **稳定性 {entry.stability:.0%}**：判断值偏三成，前三名就会换人。"
                f"下表「模型前三」只能当候选看待；稳定出现的候选是：{candidates or '无'}"
            )
        if case.truth_beneficiaries:
            lines.append(f"- 史实受益方：{'、'.join(case.label_of(n) for n in case.truth_beneficiaries)}")
        lines.append("")
        lines.append("| 传导模型 | overlap@3 | 区间 | ρ | 幅度比 | 模型受损前三 | 判定 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for score in (item for item in report.scores if item.case_key == case.key):
            rho = "—" if score.spearman is None else f"{score.spearman:.2f}"
            ratio = "—" if score.amplitude_ratio is None else f"{score.amplitude_ratio:.1f}×"
            top3 = " > ".join(case.label_of(node) for node in score.model_rank[:TOP_K]) or "—"
            lines.append(
                f"| {score.model_label} | {score.overlap:.2f} | "
                f"{score.overlap_low:.2f}–{score.overlap_high:.2f} | {rho} | {ratio} | {top3} | {score.verdict} |"
            )
        lines.append("")
        lines.append(f"依据：{case.basis}")
        if case.notes:
            lines.append("")
            lines.append(f"备注：{case.notes}")
        if case.sources:
            lines.append("")
            lines.append("出处：" + "；".join(case.sources))

    lines.append("")
    lines.append("## 五、幅度校准")
    lines.append("")
    calibrated = [case for case in report.cases if case.truth_magnitude]
    gaps = [case for case in report.cases if not case.truth_magnitude and case.magnitude_gap]
    if not calibrated:
        lines.append("当前基准集未提供 `ground_truth.magnitude`，只能验证方向，无法验证幅度。")
    else:
        ratios: list[float] = []
        #: 只统计**没有超出本口径结构上限**的锚点。超上限的那些比值不含模型质量信息，
        #: 把它们平均进来会让「模型准不准」这个问题被卡片填错的数据回答。
        usable_ratios: list[float] = []
        skipped_total = 0
        #: 该案例的读数是否「完全由卡片输入决定」（见 `input_product_note`）
        product_only = 0
        #: 有比值产出的案例数（用于判断结论句该不该加口径限定）
        contributing = 0
        for case in calibrated:
            scores = [item for item in report.scores if item.case_key == case.key]
            if not scores:
                continue
            # **不取「本案例最优模型」**（2026-11-13 改）。§23 已证明 gdp 口径的读数是
            # `占比 × (m^(1+ε) − 1)`，与传导模型无关；按 overlap 选模型只会让表头写着
            # 「SIR 仓室传播」而数字其实是任何模型都会给出的同一个乘积——读者会以为
            # SIR 算出了那 2.2%。这里统一以参考模型为准，并逐一核对五个模型是否真的相同：
            # 相同就明说「与本口径无关」，不同就报出最大差距（那才是模型差异）。
            ref_label = tx.build(tx.DEFAULT_KEY).label
            best = next((item for item in scores if item.model_label == ref_label), None)
            if best is None:  # 参考模型没跑（理论上不该发生）→ 退回差距最小的那个并标注
                best = min(scores, key=lambda item: item.amplitude_error or 1e9)
                model_note = f"参考模型不在本例结果中，改用 `{best.model_label}`"
            else:
                model_note = ""
            shared, spread = model_agreement(scores, list(case.truth_magnitude))
            kind_label = "占 GDP 的损失" if case.magnitude_kind == "gdp" else "产出/营收损失"
            lines.append(f"### {case.label}")
            lines.append("")
            lines.append(f"口径：**{kind_label}**（`magnitude_kind = {case.magnitude_kind}`）")
            if case.magnitude_caliber:
                lines.append("")
                lines.append(f"史料数实际测的是：{case.magnitude_caliber}")
                lines.append("")
            if case.magnitude_basis:
                lines.append(f"史料依据：{case.magnitude_basis}")
                lines.append("")
            error_text = "无" if best.amplitude_error is None else f"{best.amplitude_error}%"
            if shock_caliber := str((case.graph.get("price_shock") or {}).get("caliber") or ""):
                lines.append(
                    f"价格倍数口径：**{price_caliber_text(shock_caliber)}**"
                    f"（`price_shock.caliber = {shock_caliber}`）"
                )
                lines.append("")
            if shared:
                lines.append(
                    f"模型：**与本口径无关** —— 五个传导模型在这一列上读数相同（最大差 {spread:.1f}pp）。"
                    f"以下数字以参考模型 {ref_label} 呈现，换成任何一个模型都是同一个数（原因见下）。"
                )
            else:
                lines.append(
                    f"模型：{ref_label}（参考模型；平均相对误差 {error_text}）"
                    f" —— 其余模型在这一列上与它最多相差 **{spread:.1f}pp**"
                    + (f"；{model_note}" if model_note else "")
                )
            lines.append("")
            # 结构上限：gdp 口径按定义是 `进口账单占 GDP × (m^(1+ε) − 1)`，
            # 也就是说**这个口径能表达的最大损失由卡片自己的 commodity_import_share 决定**。
            # 史料数一旦越过它，比值就不再含模型质量信息——要么史料是别的口径，
            # 要么卡片的进口占比填低了。两者都必须明写，不能靠比值"看起来还行"糊过去。
            #
            # 上限与模型必须走**同一个换算函数**（`tx.import_bill_factor`）。各写一遍时，
            # 一旦给通道加了数量响应而上限没加，上限就会虚高、越界被漏报——而且报告
            # 不会报错，只会少一行字。
            shock = case.graph.get("price_shock") or {}
            multiple = float(shock.get("multiple") or 0.0)
            elasticity = float(getattr(tx.build(tx.DEFAULT_KEY), "import_demand_elasticity", 0.0) or 0.0)
            bill_factor = tx.import_bill_factor(multiple, elasticity)
            share_caliber = str(shock.get("share_caliber") or "")
            caliber_text = card_store.SHARE_CALIBERS.get(share_caliber, "")
            import_share = {
                node.get("id"): float(node.get("commodity_import_share") or 0.0)
                for node in case.graph.get("nodes", [])
            }

            def _ceiling(node_id: str) -> float | None:
                if case.magnitude_kind != "gdp" or multiple <= 1.0:
                    return None
                share = import_share.get(node_id, 0.0)
                if share <= 0:
                    return None
                return share * (bill_factor - 1.0) * 100.0

            if share_caliber == "unstated_estimate":
                # 「未声明口径的估计值」直接套进「算的是…」句式会读成一句废话，
                # 而这里要传达的是一件具体的事：**这一列的上限只是量级参考**。
                lines.append(
                    "占比口径：本卡**未统一**——各国的 `commodity_import_share` 来自不同来源，"
                    "不属于同一个账单口径。下表「本口径上限」一列因此只能当量级参考，"
                    "不能用来判定某个锚点是否越界。"
                )
                lines.append("")
            elif caliber_text:
                lines.append(
                    f"占比口径：`commodity_import_share` 算的是「{caliber_text}」；"
                    "本口径上限 = 占比 ×（账单倍数 − 1），账单倍数 = m^(1+ε)。"
                    "口径不同的案例之间，上限不可直接比较。"
                )
                lines.append("")
            lines.append("| 实体 | 模型% | 史料% | 倍数 | 本口径上限% |")
            lines.append("| --- | --- | --- | --- | --- |")
            anchor = best.mean_loss if case.magnitude_kind == "gdp" else best.mean_damage
            case_ratios: list[float] = []
            over_ceiling: list[tuple[str, float, float]] = []
            for node_id, truth in case.truth_magnitude.items():
                value = anchor.get(node_id, 0.0)
                cap = _ceiling(node_id)
                cap_text = "—" if cap is None else f"{cap:.1f}"
                over = cap is not None and truth > cap * 1.05
                if over:
                    over_ceiling.append((case.label_of(node_id), truth, cap))
                if value <= 0:
                    skipped_total += 1
                    lines.append(
                        f"| {case.label_of(node_id)} | —（模型无该口径输出） | {truth:.1f} | — | {cap_text} |"
                    )
                    continue
                ratios.append(value / truth if truth else 0.0)
                case_ratios.append(value / truth if truth else 0.0)
                if not over:
                    usable_ratios.append(value / truth if truth else 0.0)
                lines.append(
                    f"| {case.label_of(node_id)} | {value:.1f} | {truth:.1f} | "
                    f"{value / truth:.1f}× | {cap_text} |"
                )
            lines.append("")
            if over_ceiling:
                lines.append(ceiling_note(over_ceiling, share_caliber, caliber_text))
                lines.append("")
            note = amplitude_dispersion_note(case_ratios)
            if case_ratios:
                contributing += 1
            if note:
                lines.append(note)
                lines.append("")
            # 「输入乘积」披露：gdp 口径下模型读数就是 share × (m^(1+ε)−1)，级联没参与。
            # 判据用数值吻合而不是写死一句话——判据换的只是闭式解，不是「有没有加机制」。
            product = input_product_note(
                multiple, import_share, anchor, list(case.truth_magnitude), elasticity
            )
            if product:
                product_only += 1
                lines.append(product)
                lines.append("")
                if shock.get("caliber") == "peak":
                    lines.append(
                        f"> 而倍数是**{price_caliber_text('peak')}**口径，史料锚是年度已实现账单——"
                        "两者不是同一个量纲。峰价乘常数容量的年度账单得到的是**压力上限**，"
                        "比值天然偏高，差额里「峰价 vs 年均」与「进口量有没有减」两件事"
                        "无法从账单一个数里拆开（账单 = 单价 × 数量，只有一个观测）。"
                        "把比值读成「模型高估 30%」会得出错误的修正方向。"
                    )
                    lines.append("")
        for case in gaps:
            lines.append(f"- **{case.label}**：无幅度锚点 —— {case.magnitude_gap}")
        if gaps:
            lines.append("")
        if skipped_total:
            lines.append(
                f"> 有 {skipped_total} 个锚点无法对账：模型在该口径上输出为 0"
                f"（非价格型冲击缺少总量损失通道）。这不是数据问题，是机制缺口。"
            )
            lines.append("")
        if ratios:
            dropped = len(ratios) - len(usable_ratios)
            basis_pool = usable_ratios or ratios
            ratio = median(basis_pool)
            all_product = bool(contributing) and product_only == contributing
            if all_product:
                # 这个池子里每个读数都是 `占比 × (m^(1+ε) − 1)`，没有模型成分。
                # 再套「偏高/同量级/可报数」这类模型精度的话术就是自欺——
                # 只能描述输入与史料的偏差，并明说该去动哪一项。
                tone = "它衡量的是**输入偏差**，不是模型对幅度的拟合能力（原因见下）。"
            elif ratio >= 10:
                tone = "相差一个数量级，说明 `power` 是排序指数而非产出口径——只能定优先级，不能报数。"
            elif ratio >= 2:
                tone = "同量级但系统性偏高，说明缓冲口径偏紧或 `power` 略高于实际承受力；排序可用，报数需打折。"
            elif ratio >= 1.25:
                tone = "系统性偏高，排序可用，报数需按这个倍数打折。"
            else:
                tone = "与史料同量级，已具备报数参考价值（样本量仍小，需继续验证）。"
            lines.append(
                f"**幅度结论**：在 {len(basis_pool)} 个口径内锚点上，模型折损约为史料的 {ratio:.1f} 倍（中位数）。{tone}"
            )
            if all_product:
                lines.append("")
                lines.append(
                    f"> **但这个中位数不是传导精度。** 上面 {contributing} 个案例的读数"
                    "全部由外部给定输入决定（`占比 × (m^(1+ε) − 1)`，见各案例的披露句），"
                    "级联与分配机制在 gdp 口径里没有参与。它衡量的是"
                    "**「卡片占比 × 价格倍数」这组输入与史料差多少**——"
                    "真去按这个倍数调 `severity_scale`，调的是一个不进这个算式的参数。"
                )
            if dropped:
                lines.append("")
                lines.append(
                    f"> 另有 {dropped} 个锚点超出本口径的结构上限，**未计入上面的中位数**。"
                    "这些比值由卡片的 `commodity_import_share` 决定，不由模型决定——"
                    "把它们平均进来，等于让填错的输入去回答「模型准不准」。"
                )
    best_label = (report.best_model() or {}).get("传导模型")
    case_lookup = {case.key: case for case in report.cases}
    cross = [
        (case_lookup[score.case_key], score.amplitude_ratio)
        for score in report.scores
        if score.model_label == best_label
        and score.amplitude_ratio
        and score.case_key in case_lookup
    ]
    if len(cross) > 1:
        lines.append("")
        lines.append("**跨案例汇总**（以「均值第一」的模型为样本——§12.1 已证它与其余模型不可区分，换同档另一个模型数字会变）：")
        lines.append("")
        lines.append("| 案例 | 史料数实际测的是 | 案例节点中位数（含超上限锚点） |")
        lines.append("| --- | --- | --- |")
        for case, ratio in cross:
            caliber = case.magnitude_caliber or "（未声明）"
            lines.append(f"| {case.label} | {caliber} | {ratio:.1f}× |")
        lines.append("")
        lines.append(
            "> 这一列**与上面的结论不是同一个池**：上面只数口径内锚点，这一列把超上限的也算进来，"
            "所以两者不可直接对照。想看干净的读数，请回到各案例的表，按「本口径上限」一列自己筛。"
        )
        calibers = {case.magnitude_caliber for case, _ in cross if case.magnitude_caliber}
        if len(calibers) > 1:
            lines.append("")
            lines.append(
                "> **口径不止一种，别把这些倍数直接平均。**"
                "「产出降幅」与「贸易条件损失」是两个量，在第一次石油危机里恰好大小相近"
                "（油价四倍 ⇒ 3 × 进口占比 ≈ 3%–4%，当年的 IP 降幅也正好 3%–4%），"
                "换一次冲击就会分开。跨口径的中位数会把这种差别抹平。"
            )
    lines.append("")
    lines.append("## 六、受益方识别")
    lines.append("")
    benefit_rows = [row for row in report.benefit_scores() if row["传导模型"] == (report.best_model() or {}).get("传导模型")]
    if benefit_rows:
        lines.append(
            "只统计史实给出了受益方的案例。收益有两条通道：**份额转移**（替代边）与**稀缺租金**"
            "（替代边 rent + 震中延迟获益），因此产油国这类只涨价、不抢单的受益方也能被表达。"
            f"\n\n> 下表以「均值第一」的模型为样本（{benefit_rows[0]['传导模型']}）。"
            "§12.1 已证第一档内不可区分，**换同档另一个模型，本表数字会变**——"
            "所以这些命中率是「某个模型能做到什么」，不是「最好的模型能做到什么」。"
        )
        lines.append("")
        lines.append("| 案例 | 命中率 | 模型判定受益方 |")
        lines.append("| --- | --- | --- |")
        for row in benefit_rows:
            lines.append(f"| {row['案例']} | {row['命中率']:.2f} | {row['模型判定受益方']} |")
    else:
        lines.append("当前基准集未提供受益方，或所用模型未产生正向收益。")
    lines.append("")
    lines.append("## 七、反事实行为检验")
    lines.append("")
    from . import counterfactual  # 延迟导入：避免模块级循环依赖

    probes = counterfactual.run_suite()
    if probes:
        lines.append("不改史料，只改一个字段，检查模型反应的方向是否符合经济学直觉。")
        lines.append("")
        lines.append("| 检验 | 基准 | 扰动后 | 预期 | 结论 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in probes:
            mark = "通过" if item.passed else "**未通过**"
            expect = "上升" if item.expect == "up" else "下降"
            lines.append(
                f"| {item.question} | {item.baseline:.1f} | {item.perturbed:.1f} | {expect} | {mark} |"
            )
        lines.append("")
        lines.append(f"**{counterfactual.summary(probes)}**")
    lines.append("")
    lines.append("## 八、结论稳定性（判断值 ±30%）")
    lines.append("")
    stability = list(stability_index.values())
    if stability:
        lines.append("`control` / `self_sufficiency` / `geographic_risk` 等字段没有外部数据，"
                     "只能给定判断值。既然只能是判断值，就必须回答：**判断偏三成，结论会不会翻？**")
        lines.append("")
        lines.append("| 案例 | 基准前三 | 稳定性 | 最敏感字段 | 稳定候选（≥50%） | 输出建议 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        labels = {case.label: case for case in report.cases}
        for item in stability:
            worst = max(item.fields, key=lambda entry: entry.flip_rate, default=None)
            worst_text = f"{worst.field}（{worst.flip_rate:.0%} 翻转）" if worst and worst.flips else "—"
            top = " > ".join(item.baseline) or "—"
            case = labels.get(item.case)
            candidates = "、".join(
                f"{case.label_of(node) if case else node}({freq:.0%})"
                for node, freq in item.candidates(0.5)
            ) or "—"
            advice = "可直接报排序" if item.reportable else "**只报候选集**"
            lines.append(
                f"| {item.case} | {top} | {item.stability:.0%} | {worst_text} | {candidates} | {advice} |"
            )
        lines.append("")
        lines.append(f"**{sensitivity.summary(stability)}**")
    lines.append("")
    lines.append("## 九、历史同构")
    lines.append("")
    from . import analogue as analogue_mod  # 延迟导入，避免循环依赖

    loo = analogue_mod.leave_one_out()
    if loo:
        lines.append(
            "用**机制向量**找同类：比的是损失来自哪条通道、余粮多厚、能否转单，"
            "而不是图的形状——1979 石油危机与 2023 红海在拓扑上都是星形结构，机制却完全不同。"
        )
        lines.append("")
        lines.append(
            f"**留一验证**（把每个案例从库中拿掉，看能否找回同类）："
            f"{len([r for r in loo if r['命中'] is not None])} 个有候选的案例命中 "
            f"{sum(1 for r in loo if r['命中'])} 个（{analogue_mod.accuracy(loo):.0%}）。"
        )
        lines.append("")
        lines.append("| 案例 | 最近同构 | 距离 | 同构项 | 差异项 |")
        lines.append("| --- | --- | --- | --- | --- |")
        pool = analogue_mod.fingerprints(include_scenario=True)
        by_key = {fp.key: fp for fp in pool}
        spans = analogue_mod.feature_ranges([fp for fp in pool if fp.key in analogue_mod.PHENOMENON])
        label_of = {case.key: case for case in report.cases}
        for row in loo:
            key = next((k for k, case in label_of.items() if case.label == row["案例"]), None)
            neighbour_key = next(
                (fp.key for fp in pool if fp.label == row["最近同构"]), None
            )
            if key is None or neighbour_key is None:
                lines.append(f"| {row['案例']} | —（类型唯一，无候选） | — | — | — |")
                continue
            same, diff = analogue_mod.compare(by_key[key], by_key[neighbour_key], spans)
            same_text = "、".join(same) or "无"
            diff_text = "；".join(diff) or "无"
            mark = "" if row["命中"] else " ⚠"
            lines.append(
                f"| {row['案例']}{mark} | {row['最近同构']} | {row['距离']} | {same_text} | {diff_text} |"
            )
        lines.append("")
        lines.append(
            "**怎么读**：距离用于排序，条件组合用于解释。距离相差小于 0.05 时应视为并列，"
            "取多个同构案例的校准系数均值，而不是只认最近的那一个。"
        )
        lines.append("")
        lines.append(
            "**每一维都得先自证有资格当判据。** 参照库里极差不足 "
            f"{analogue_mod.MIN_SPAN:g} 的维度不再按极差归一，而按 {analogue_mod.MIN_SPAN:g} 归一："
            "理由与上一节同源——受害者损害极差小于 5pp 就判「并列」，那么 5pp 以下的"
            "**极差**也撑不起一个判据。`conflict_share` 正是踩过这个坑：在补入 1973 年英国的"
            "对峙标注之前，全库只有 1979 年英国一处非零（极差 0.029），按极差归一化会把"
            "不到三个百分点的差距算成满格差异 1.0，与「一个有、一个没有」等价——"
            "于是这一维从区分力最弱一跃成为最强，而它只有一例支撑。"
        )
        lines.append("")
        # 光说规则不够：要报出**当前**哪些维的极差撑不起按极差归一。这一句随库自动更新，
        # 免得读者以为五个维度都在按同一把尺子投票。
        thin = sorted(dim for dim, span in spans.items() if span <= analogue_mod.MIN_SPAN)
        if thin:
            detail = "、".join(f"`{dim}`（{spans[dim]:.3f}）" for dim in thin)
            lines.append(
                "**当前库的实况**："
                f"{detail}的全库极差不超过 {analogue_mod.MIN_SPAN:g}，**按自身极差归一**会把"
                "几个千分点的差距算成满格差异 1.0，与「一个有、一个没有」等价——"
                f"所以它们改按 {analogue_mod.MIN_SPAN:g} 归一。"
                "注意：这类维度**仍然参与投票**，只有双方取值相等时才跳过"
                "（「都没有这个机制」不是同构证据）。区别只在权重上限："
                "同一段差距，从满格 1.0 降到不足四成。"
                "（2026-11-14 修正：原文写「不参与判定」，与同一张表里它出现在差异项自相矛盾——"
                "1973 vs 1979 的「对峙成本」正是靠这一维判出来的。）"
            )
            lines.append("")

        # 距离只在同一类型内算，所以"五维"要按组数，不能按库数。
        audit = analogue_mod.group_dimension_audit(
            [fp for fp in pool if fp.key in analogue_mod.PHENOMENON]
        )
        if audit:
            lines.append("| 冲击类型 | 案例数 | 组内真正有区分力的维度 | 组内全员相同（只占分母） |")
            lines.append("| --- | --- | --- | --- |")
            flat_note: list[str] = []
            for row in audit:
                kind = analogue_mod.TYPE_TEXT.get(str(row["shock_type"]), str(row["shock_type"]))
                if not row["comparable"]:
                    lines.append(f"| {kind} | {row['count']} | —（类型唯一，无组内比较） | — |")
                    continue
                name_of = {
                    "price_share": "价格份额",
                    "conflict_share": "对峙成本",
                    "regulatory_share": "监管成本",
                    "buffer": "缓冲",
                    "substitute_rate": "补偿供给",
                }
                active = "、".join(name_of[d] for d in row["active"]) or "无"
                flat = "、".join(name_of[d] for d in row["flat"]) or "无"
                lines.append(f"| {kind} | {row['count']} | {active} | {flat} |")
                if row["flat"]:
                    flat_note.append(
                        f"{kind} {len(row['active'])}/{len(analogue_mod.FEATURES)}"
                    )
            lines.append("")
            if flat_note:
                lines.append(
                    "**这张表在说什么**：「组内全员相同」的维度分子恒为 0、分母照占，"
                    "于是该组距离被压成「有效维数 ÷ 5」。同一组内所有配对除以同一个数，"
                    "**排序不受影响**，但距离的绝对值不再等于「五维平均差」。"
                    f"实况：{'、'.join(flat_note)}，"
                    "也就是说这些组的同构判定实质上只由列出的那几维决定——"
                    "留一验证的命中要按这个分母读，不能读成「五项机制都吻合」。"
                )
                lines.append("")

        # 情景卡的幅度迁移：把同构案例的（史料/模型）比值搬过来
        ratios = {
            score.case_key: score.amplitude_ratio
            for score in report.scores
            if score.model_key == "economic" and score.amplitude_ratio
        }
        scenario_lines: list[str] = []
        #: 没有同类型历史案例的情景卡必须点名，不能静默跳过——
        #: 「报告里没有它」和「报告说它没有同构」是两件不同的事，读者必须能分清。
        skipped: list[str] = []
        # 情景卡没有 ground_truth，不在 report.cases 里，必须单独取
        scenario_cards = [c for c in card_store.load_cards(include_draft=True)[0] if not c.ground_truth]
        for card in scenario_cards:
            candidates = analogue_mod.analogue_for(card.key)
            if not candidates or card.key not in by_key:
                kind = analogue_mod.TYPE_TEXT.get(card.impact_kind, card.impact_kind)
                skipped.append(f"{card.label}（{kind}）")
                continue
            dist, neighbour = candidates[0]
            factor = ratios.get(neighbour.key)
            same, diff = analogue_mod.compare(by_key[card.key], neighbour, spans)
            factor_text = f"{factor:.1f}×" if factor else "—（同构案例无幅度锚点）"
            scenario_lines.append(
                f"| {card.label} | {neighbour.label} | {dist:.3f} | {factor_text} "
                f"| {'、'.join(same) or '无'} | {'；'.join(diff) or '无'} |"
            )
        if scenario_lines:
            lines.append("**情景卡的幅度迁移**：同构案例已有（史料/模型）比值，可直接搬来做校正。")
            lines.append("")
            lines.append("| 情景 | 最近同构 | 距离 | 迁移系数 | 同构项 | 差异项 |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            lines.extend(scenario_lines)
            lines.append("")
            lines.append(
                "迁移系数 = 同构案例的（史料幅度 / 模型幅度）。它只校正**系统性偏差**，"
                "差异项列出的维度若影响大，应当先修正情景输入再迁移。"
            )
        if skipped:
            lines.append("")
            lines.append(
                "**以下情景卡在历史库中没有同类型案例，因此未做幅度迁移**"
                "（不是漏算，是库里没有同类；应当补史料案例，不要放宽类型门槛）："
                + "、".join(skipped)
            )
            lines.append("")
    lines.append("")
    lines.append("## 十、已知框架缺陷（回测直接暴露）")
    lines.append("")
    lines.append("1. **收益只有「份额 + 租金」两条通道**：补贴、金融避险、预期抢购等其它获益机制仍未表达。")
    lines.append("2. **分配冲突通道是「事件标注」不是结构推断**：`conflict_sensitivity` 只在有罢工/收入政策对峙"
                 "史料时填写（目前 1973 与 1979 的英国各一处，都是英国——不足以支撑「对峙型冲击」这个类），"
                 "放大系数用两个可数的锚标定（罢工工作日数与工业产出降幅），只能判断量级、不能外推。"
                 "它补的是幅度，补不了排序——排序由分配层决定。")
    lines.append("3. **参数已量纲化、但数值仍是人工估值**：`buffer_days`（天）与 `asset_multiplier`（倍）有了单位，"
                 "可支撑天数的依据仍需外部数据（储备统计、库存周转），否则幅度无法收敛。")
    lines.append("4. **无替代机制**：断供后不会重路由，模型系统性高估冲击，因此高分不等于算得准。")
    lines.append(
        "5. **双峰是结构性的，不是参数问题**：默认模型每条活跃边独立掷骰、命中即按固定幅度折损，"
        "于是单节点损害只有两档（被撞 / 没被撞），且「被撞概率」随步数单调上升"
        "（NEM 案例的 SUNW：1 步 0.25 → 6 步 0.78）。换参数只能挪动两峰的位置，挪不掉峰本身。"
        "去随机的代价是失去「可能完全不发生」这一档——所以它适合做**可复现的排序与对照**，"
        "不适合回答「这次到底会不会发生」。"
    )
    lines.append("")
    scenarios = scenario_rows()
    if scenarios:
        lines.append("## 十一、附录：情景推演（非史料案例）")
        lines.append("")
        lines.append("情景卡没有史实可对账，**不参与打分**；这里只给出排序、幅度与稳定性，作为用法示范。")
        lines.append("")
        lines.append(
            f"排序取 **{len(SCENARIO_SEEDS)} 个种子的均值**（不用 3 个）：这两张卡都是随机级联，"
            "单卡可能**双峰**（霍尔木兹卡的中国在 30 个种子里是 0.7%×22 与 2.5%×8，中间值不存在），"
            "种子少时**均值**会被单个高支种子拉过去、把该国排到第 1。"
            "**均值在双峰分布上本身不是「期望损失」，只是摊平后的一个数**——见第十节第 5 条。"
        )
        lines.append("")
        lines.append("| 情景 | 震中 | 价格倍数 | 前三（多种子均值） | 稳定性 | 报幅度 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for row in scenarios:
            lines.append(
                f"| {row['情景']} | {row['震中']} | {row['价格倍数']}× | "
                f"{row['前三（多种子均值）']} | {row['稳定性']:.0%} | {row['报幅度']} |"
            )
        lines.append("")
        for row in scenarios:
            lines.append(f"**{row['情景']} · 口径与边界**")
            lines.append("")
            lines.append(row["口径说明"])
            lines.append("")
        lines.append("情景卡的口径说明直接取自卡片 `notes`，改卡片即改报告，不存在两处不同步。")
        lines.append("")
    lines.append(test_power.format_markdown(report))
    note = holdout_note(report)
    if note is not None:
        calibration, holdout = report.split()
        lines.append("## 十三、时间切分（留出集）")
        lines.append("")
        lines.append(
            "**为什么要有这一节**：把 12 个案例一起算均分，等于让同一批案例既当「调参依据」"
            "又当「证明参数对」的证据——这是隐性泄漏。切分把案例按事件年份分开，"
            "只看**晚近案例**上机制是否还成立。"
        )
        lines.append("")
        lines.append(
            "**必须同时说清它治不了什么**：参数此前确实是看着全部案例定的，"
            "切分是**事后切片**，不能倒回去改成「只用早期案例标定」。"
            "所以这一节回答的是「晚近案例上是否同样成立」，不是「无泄漏的泛化精度」。"
            "真正的无泄漏验证只能靠**前向登记**：把今天的结论冻结存盘，等事件发生后再回来打分。"
        )
        lines.append("")
        lines.append(
            f"切分线 **{report.holdout_from} 年**：标定集 {len(calibration)} 例"
            f"（{_years_text(calibration)}），留出集 {len(holdout)} 例（{_years_text(holdout)}）。"
        )
        lines.append("")
        lines.append("| 传导模型 | 标定集均值 | 留出集均值 | 差（留出 − 标定） | 案例数 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for row in report.holdout_rows():
            cal = "—" if row["标定集均值"] is None else f"{row['标定集均值']:.2f}"
            hold = "—" if row["留出集均值"] is None else f"{row['留出集均值']:.2f}"
            delta = "—" if row["差（留出 − 标定）"] is None else f"{row['差（留出 − 标定）']:+.2f}"
            lines.append(
                f"| {row['传导模型']} | {cal} | {hold} | {delta} | "
                f"{row['标定集案例数']} + {row['留出集案例数']} |"
            )
        lines.append("")
        lines.append(note)
        lines.append("")
        # 上面那句只判参考模型；其它模型如果自己越过门槛，必须单独点名。
        # 不点名的话，读者会以为「参考模型稳」=「全库都稳」——§二 已经说过它们只是同档，不是同一个东西。
        movers = [
            row
            for row in report.holdout_rows()
            if row["差（留出 − 标定）"] is not None
            and abs(row["差（留出 − 标定）"]) >= HOLDOUT_FLAT_GAP
        ]
        if movers:
            lines.append(
                "**越过门槛的模型（不与参考模型同命运）**："
                + "；".join(
                    f"{row['传导模型']} {row['差（留出 − 标定）']:+.2f}"
                    f"（{row['标定集均值']:.2f} → {row['留出集均值']:.2f}）"
                    for row in movers
                )
                + "。它们的档位（§二）与这里的位移要一起看：**档位由配对胜负定，位移由时间片定**，"
                "两者都可能对，但说的不是一件事。"
            )
            lines.append("")
        lines.append(
            f"判定门槛 ±{HOLDOUT_FLAT_GAP:.2f} 的来源：overlap@3 只有 0 / 0.33 / 0.67 / 1.0 四个取值，"
            "留出集 7 例时一个案例换答案就移动均值约 0.05–0.33；取 0.15 意味着"
            "「至少三分之一的案例换了答案」才配叫差别。"
        )
        if thin_types:
            lines.append("")
            lines.append(
                "**留出集与「覆盖不足」的叠加效应**："
                + "、".join(thin_types)
                + " 在留出集里也可能只有 1–2 例，这一节的均值对它同样没有分辨力。"
                "两处判断要一起读：样本够、切分稳，才轮得到「机制成立」这四个字。"
            )
        lines.append("")
    lines.append("## 十四、复现方式")
    lines.append("")
    lines.append("```bash")
    lines.append("python run_backtest.py")
    lines.append("python run_backtest.py --holdout-from 2021   # 换切分线后重跑")
    lines.append("```")
    lines.append("")
    lines.append("基准集位于 `cards/*.yaml`，节点、边权、震中、史实排序与幅度均可逐条核对与修改。")
    lines.append("")
    return "\n".join(lines)


def format_text(report: BacktestReport) -> str:
    lines = [f"历史回测：{len(report.cases)} 个案例，种子 {report.seeds}", ""]
    for case in report.cases:
        lines.append(f"[{case.label}] 震中={case.label_of(case.epicenter)}  史实前三="
                     + " > ".join(case.label_of(node) for node in case.truth_ranked[:TOP_K]))
        for score in (item for item in report.scores if item.case_key == case.key):
            top3 = " > ".join(case.label_of(node) for node in score.model_rank[:TOP_K])
            rho = "—" if score.spearman is None else f"{score.spearman:+.2f}"
            lines.append(f"    {score.model_label:<22} overlap={score.overlap:.2f} ρ={rho}  "
                         f"{score.verdict}  模型前三={top3}")
        lines.append("")
    lines.append("模型排行：")
    for row in report.by_model():
        lines.append(f"    {row['传导模型']:<22} 平均 overlap={row['平均 overlap@3']:.2f}  "
                     f"通过 {row['通过案例']}/{row['案例数']}")
    lines.append("")
    coverage = report.coverage()
    thin = [row for row in coverage if row["状态"] != "够"]
    lines.append("冲击类型覆盖：" + ("、".join(
        f"{row['冲击类型']} {row['案例数']} 例" for row in coverage
    ) or "—"))
    for row in thin:
        lines.append(
            f"    ⚠ {row['冲击类型']} 仅 {row['案例数']} 例（门槛 {row['门槛']}），"
            f"还差 {row['缺口']} 例：该类型的分数不构成类内结论"
        )
    lines.append("")
    note = holdout_note(report)
    if note is not None:
        lines.append("时间切分：" + note)
        lines.append("")
    lines.append("结论：" + report.verdict())
    return "\n".join(lines)
