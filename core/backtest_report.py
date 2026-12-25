"""历史回测报告渲染层（Markdown 与纯文本摘要）。

独立于 ``backtest_eval`` 之上，负责汇总 ``analogue / counterfactual / sensitivity / test_power / glossary``
产出的全部章节，避免回测计算层反向依赖上游分析模块。
"""

from __future__ import annotations

from statistics import median

from . import cards as card_store
from . import transmission as tx
from .backtest_eval import (
    HOLDOUT_FLAT_GAP,
    MIN_CASES_PER_TYPE,
    SCENARIO_SEEDS,
    TOP_K,
    BacktestReport,
    _years_text,
    amplitude_dispersion_note,
    ceiling_note,
    holdout_note,
    input_product_note,
    model_agreement,
    price_caliber_text,
    scenario_rows,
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
        "**能横向比排序（但排序本身对该斜率的敏感性见 `reports/parameters.md` §四），"
        "不能纵向当预测**。"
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
            same, diff = analogue_mod.compare(
                by_key[key],
                by_key[neighbour_key],
                spans,
                left_label=by_key[key].label,
                right_label=by_key[neighbour_key].label,
            )
            same_text = "、".join(same) or "无"
            diff_text = analogue_mod.format_items(diff)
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
        #: 五维坐标的完整解释与界面共用一份文字（``glossary.coordinate_guide_markdown``）：
        #: 报告与界面各写一版，迟早会出现「报告说 0.5 主导、界面说 0.6 主导」这种漂移。
        from . import glossary as _glossary

        lines.append(_glossary.coordinate_guide_markdown())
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
            same, diff = analogue_mod.compare(
                by_key[card.key],
                neighbour,
                spans,
                left_label=by_key[card.key].label,
                right_label=neighbour.label,
            )
            factor_text = f"{factor:.1f}×" if factor else "—（同构案例无幅度锚点）"
            scenario_lines.append(
                f"| {card.label} | {neighbour.label} | {dist:.3f} | {factor_text} "
                f"| {'、'.join(same) or '无'} | {analogue_mod.format_items(diff)} |"
            )
        if scenario_lines:
            #: 措辞必须说清"模型没有采用它"（2026-12-05 改）。
            #: 原文写的是"可直接搬来做校正"——那是一句没有工具支撑、却以命令式
            #: 给出的建议，恰好会把同构推回 ``analogue.py`` 开头批判的弱形式：
            #: 把最像的历史案例的答案当答案。表里的系数只是给人工校正看的参考，
            #: 没有任何代码应用它，也没有任何校验通过它。
            lines.append(
                "**情景卡的幅度迁移（仅供参考，模型不采用）**：下表把同构案例的"
                "（史料/模型）比值列出来，供人工校正时对照；**本次推演未使用这些系数**，"
                "它们也不参与任何回测指标。"
            )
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
