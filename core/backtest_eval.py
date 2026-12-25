"""历史回测计算层：评分、多种子评估与诊断统计（不含报告渲染）。

位于 ``cases`` 之上、``analogue / backtest_report`` 之下，确保回测计算与
同构检索、反事实、敏感性之间保持严格无环依赖。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Sequence

from . import cards as card_store
from . import cases as case_mod
from . import profiles
from . import transmission as tx
from .cases import (
    DEFAULT_DIR,
    DEFAULT_SEEDS,
    HOLDOUT_FROM,
    MIN_CASES_PER_TYPE,
    PARTIAL_THRESHOLD,
    PASS_THRESHOLD,
    SCENARIO_SEEDS,
    TOP_K,
    TYPE_TEXT,
    Case,
    card_to_case,
    case_year,
    load_cases,
)
from .engine import StrategicSandboxModel
from .profiles import Profile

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
        counts: dict[str, int] = {}
        for case in self.cases:
            counts[case.shock_type] = counts.get(case.shock_type, 0) + 1
        rows: list[dict[str, Any]] = []
        for kind, label in TYPE_TEXT.items():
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
        labels = dict(TYPE_TEXT)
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
    model_proto = tx.build(model_key)
    seed_seq = tuple(seeds)
    run_seeds = seed_seq[:1] if (getattr(model_proto, "deterministic", False) and seed_seq) else seed_seq

    for seed in run_seeds:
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

