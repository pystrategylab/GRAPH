"""璇玑手册库的覆盖度审计（只读）。

为什么要先建题库再补文档：
    「覆盖了所有知识点」这句话本身不可证伪。把知识点还原成使用者真会打的问句，
    逐条检索、看命中的是哪一篇，才有分母。

判据：
    - **覆盖**：top-k 里出现期望篇目（默认 k=3，与 UI 传给璇玑的 limit 一致）；
    - **串道**：top-k 全部落在别的篇目上 —— 比「没命中」更糟，因为它会给出错误依据；
    - **空回**：一条都没召回。

用法：
    python run_manual_audit.py            # 跑主题库 + 留出集
    python run_manual_audit.py --miss     # 附未命中清单，便于定向补文档
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from core import manual

#: (问句, 期望篇目编号 或 编号元组, 备注)
#: 问句刻意使用使用者会打的词，不复制文档小标题——否则等于拿答案考答案。
#: 期望篇目允许写多个：同一问题在不同篇里各有答案时（如「能预测吗」在 01 讲定位、
#: 在 10 讲误读），要求命中其一即可；写死单个会逼着去改考题，那是自证。
QUESTIONS: list[tuple[str, str | tuple[str, ...], str]] = [
    # ---- 01 快速上手 ----
    ("这系统能预测明年油价吗", ("01", "10"), "能力边界：定位与误读两处都答"),
    ("我没有 API Key 能用吗", "01", "路径一不需密钥"),
    ("怎么开一个自己的情景", "01", "路径三"),
    ("打开页面只有一句欢迎启动纵横系统", "01", "待机屏"),
    # ---- 02 指标怎么读 ----
    ("overlap@3 多少算通过", ("02", "07"), "判定线：含义在 02、分档判据在 07"),
    ("Spearman ρ 是什么意思", ("02", "07"), "秩相关：定义在 02、误用在 07"),
    ("为什么有的案例只报候选集不报第一名", "02", "稳定性"),
    ("介数中心性怎么读", "02", "衢地指数"),
    ("拓扑阵营和战略意图阵营为什么不一致", "02", "面子里子"),
    ("幅度比 0.9 倍是什么意思", "02", "量级对账"),
    ("全网平均折损为什么比受损者平均低", "02", "分配层口径"),
    # ---- 03 面板与按钮 ----
    ("事件卡片载入和签核有什么区别", "03", "卡片状态机入口"),
    ("切断连线在哪里改", "03", "干预面板"),
    ("传导模型对照实验怎么用", "03", "四模型同图"),
    ("术语速查在哪", "03", "侧栏"),
    # ---- 04 数据与证据链 ----
    ("E 编号和 M 编号有什么区别", "04", "两条证据道"),
    ("卡片要满足什么条件才能签核", "04", "签核硬检查"),
    ("联网检索会进推演吗", "04", "取证与推演分离"),
    ("S 编号指向什么", "04", "书目引用"),
    ("数据多久会过期", "04", "待复核"),
    # ---- 06 引擎机制 ----
    ("五个传导模型有什么区别", "06", "模型清单"),
    ("期望值传导和经济公式有什么区别", "06", "去随机版"),
    ("固定概率级联是什么意思", "06", "朴素基线"),
    ("SIR 模型里的康复是什么意思", "06", "仓室状态"),
    ("阈值级联的阈值是多少", "06", "入场阈值"),
    ("缓冲有几种口径", "06", "七口径"),
    ("现金跑道 cash_runway 是什么", ("06", "14"), "口径之一（引擎与企业版均详述）"),
    ("为什么 binding_import 不进默认映射", "06", "口径跟着被打的东西走"),
    ("impact_kind 是手填的吗", "06", "数据推导"),
    ("有替代货源为什么还是受损", "06", "替代边只传收益"),
    ("替代边为什么只传收益不传损害", "06", "方向"),
    ("价格损失和级联损失会不会重复计算", "06", "两条通道分账"),
    ("净出口国为什么不会被级联打到", "06", "短路"),
    ("冲击传到第二跳需要多大强度", "06", "入场阈值是 0"),
    ("一个节点每步会被扣几次", "06", "只折一次"),
    # ---- 07 判据与分档 ----
    ("回测里 flat 是什么意思", "07", "无信息"),
    ("blocked 和 consensus 有什么区别", "07", "两层不同病灶"),
    ("discriminating 是不是说明模型很强", "07", "有区分力≠有资格投票"),
    ("为什么有些案例不参与投票", "07", "三层过滤"),
    ("显著性的门槛是多少", "07", "2^(1-n)"),
    ("胜负 7 比 0 算不算显著", "07", "p 值"),
    ("TIE_GAP 和 FLAT_GAP 有什么区别", "07", "两个阈值"),
    ("ρ 极差很大是不是说明有区分力", "07", "常见误读"),
    ("并列的案例要不要算进分母", "07", "双边剔除"),
    # ---- 08 口径与尺度 ----
    ("为什么不能直接给 GDP 损失百分比", "08", "gdp 口径"),
    ("价格型案例为什么排不出国别名次", "08", "解析上限"),
    ("解析上限是什么", "08", "闭式"),
    ("stock_days 填错了会怎样", "08", "悬崖型"),
    ("出口国的库存天数是死字段吗", "08", "net_exporter 短路"),
    ("asset_multiplier 在国家尺度上为什么不起作用", "08", "尺度"),
    ("commodity_import_share 是消费占比吗", "08", "进口账单占 GDP"),
    ("参数审计里的承重是什么意思", "08", "扰动幅度"),
    ("severity_scale 能不能调大让区分度变好", "08", "尺度不是杠杆"),
    ("入境份额和通过率能互相替代吗", "08", "口径≠类型"),
    # ---- 09 同构检索 ----
    ("超极差是什么意思", "09", "量程不够长"),
    ("距离 0.3 和 0.5 差多少", "09", "组内可比"),
    ("历史同构的五维是哪五个", "09", "坐标"),
    ("为什么物理断供组只有两维在起作用", "09", "分母取全库极差"),
    ("跨类型的最近邻为什么单独叫诱饵", "09", "防硬类比"),
    ("留一验证 8 次对 7 次是怎么算的", "09", "分母"),
    ("MIN_SPAN 是什么", "09", "尺子太短"),
    # ---- 10 常见误读 ----
    ("模型说印度最惨但印度增速被上调了", "10", "三根轴"),
    ("中国进口量下降是买不到还是主动少买", "10", "记账契约"),
    ("多种子取平均会不会骗人", "10", "双峰抽签"),
    ("数据改对了是不是模型就准了", "10", "数据≠模型"),
    ("结论排序很稳是不是就说明准", "10", "稳≠准"),
    ("为什么拿 flat 否定价格型案例是错的", "10", "拿尺子量水温"),
    ("什么情况下不能写名次句", "10", "分辩率自查"),
    # ---- 11 攻防参谋与脆弱性解剖 ----
    ("什么是惰性陷阱和 0pp", "11", "攻防 ROI"),
    ("依赖边消融和参数悬崖怎么用", "11", "暴露解剖"),
    # ---- 12 双向回流与金融清算通道 ----
    ("双向需求回流和出口收入卫星账有什么区别", "12", "平行有向通道"),
    ("外币债资产负债表错配和 SWIFT 清算冻结怎么算", "12", "金融通道"),
    # ---- 13 多方策略博弈与贸易建图 ----
    ("斯塔克尔伯格均衡和次级制裁翻转临界点怎么读", "13", "多方博弈"),
    ("真实双边贸易矩阵怎么一键建图", "13", "非星型建图"),
    # ---- 14 企业版供应链排雷与现金流推演 ----
    ("企业版和地缘宏观版两套尺度有什么区别", "14", "两套系统"),
    ("企业咨询交付中心有哪些商业赛道", "14", "8 条咨询赛道"),
    # ---- 15 物理量纲、震中红线与璇玑配置 ----
    ("36.5% 锚定什么物理量纲 三档物理口径怎么区分", ("15", "08"), "三档物理口径"),
    ("震中 -30% 是发起方自我反噬吗", "15", "震中触发红线"),
    ("利润率下限封顶 saturated 95% 是什么意思", ("15", "06"), "95% 封顶预警"),
    ("璇玑怎么切换 qwen-max 模型档位", "15", "模型档位配置"),
    ("代码和卡片数据采用什么开源双协议", "15", "Apache-2.0 + CC BY-NC-SA"),
]

#: 留出集：**不参与**上面那份题库的编写，措辞刻意避开文档小标题。
#: 作用是自查「题库是不是照着答案出的」——如果文档只认得自己的术语，
#: 真实用户换个说法就会串道。命中率低不一定要改文档，但必须报出来。
HOLDOUT: list[tuple[str, str | tuple[str, ...], str]] = [
    ("油断了工厂还能撑几天", "06", "口语问缓冲"),
    ("两个模型给的名次不一样该信哪个", ("06", "07"), "口语问模型分歧"),
    ("这数能跟统计局对上吗", "08", "口语问口径对账"),
    ("什么叫交易条件损失", ("08", "10"), "术语别称"),
    ("红线在哪一格才算过关", "07", "隐喻问判定线"),
    ("换个供应商管不管用", "06", "口语问替代边"),
    ("为什么物价那列全是零点三", "08", "问舍入假并列"),
    ("怎么排除碰巧排对", "07", "口语问显著性"),
    ("哪些案例应该从榜上剔掉", "07", "口语问过滤"),
    ("同构那个距离数字怎么读", "09", "口语问距离"),
]

#: 期望篇目编号 → 文档文件名（source 字段里就是这个）
EXPECTED = {
    "01": "01_快速上手.md",
    "02": "02_指标怎么读.md",
    "03": "03_面板与按钮.md",
    "04": "04_数据与证据链.md",
    "05": "05_常见问题.md",
    "06": "06_引擎机制.md",
    "07": "07_判据与分档.md",
    "08": "08_口径与尺度.md",
    "09": "09_同构检索.md",
    "10": "10_常见误读.md",
    "11": "11_攻防参谋与脆弱性解剖.md",
    "12": "12_双向回流与金融清算通道.md",
    "13": "13_多方策略博弈与贸易建图.md",
    "14": "14_企业版供应链排雷与现金流推演.md",
    "15": "15_物理量纲_震中红线与璇玑配置.md",
}


@dataclass
class Result:
    question: str
    expected: tuple[str, ...]
    covered: bool
    crossed: bool
    empty: bool
    got: list[str]

    @property
    def primary(self) -> str:
        return self.expected[0]


def audit(limit: int = 3, questions: list | None = None) -> list[Result]:
    results: list[Result] = []
    for question, expected, _note in questions if questions is not None else QUESTIONS:
        wants = (expected,) if isinstance(expected, str) else tuple(expected)
        hits = manual.search(question, limit=limit)
        sources = [hit.source for hit in hits]
        covered = any(src == EXPECTED.get(doc, "") for src in sources for doc in wants)
        empty = not sources
        crossed = bool(sources) and not covered
        results.append(Result(question, wants, covered, crossed, empty, sources))
    return results


def report(results: list[Result]) -> str:
    total = len(results)
    covered = sum(1 for r in results if r.covered)
    crossed = sum(1 for r in results if r.crossed)
    empty = sum(1 for r in results if r.empty)
    lines = [
        f"题库 {total} 问 · 覆盖 {covered}（{covered / total:.0%}）"
        f" · 串道 {crossed} · 空回 {empty}"
    ]

    by_doc: dict[str, tuple[int, int]] = {}
    for r in results:
        ok, all_ = by_doc.get(r.primary, (0, 0))
        by_doc[r.primary] = (ok + (1 if r.covered else 0), all_ + 1)

    lines.append("")
    lines.append("| 篇目 | 覆盖 | 比例 |")
    lines.append("| --- | --- | --- |")
    for doc in sorted(by_doc):
        ok, all_ = by_doc[doc]
        name = EXPECTED.get(doc, doc).replace(".md", "")
        bar = "█" * round(8 * ok / all_) + "·" * (8 - round(8 * ok / all_))
        lines.append(f"| {name} | {ok}/{all_} | {bar} {ok / all_:.0%} |")
    return "\n".join(lines)


def missing(results: list[Result]) -> str:
    rows = [r for r in results if not r.covered]
    if not rows:
        return "全部命中。"
    lines = []
    for r in rows:
        got = "、".join(src.replace(".md", "") for src in r.got) or "（空）"
        want = "/".join(r.expected)
        lines.append(f"- [{want}] {r.question}\n    → {got}")
    return "\n".join(lines)


if __name__ == "__main__":
    results = audit()
    print(report(results))
    if "--miss" in sys.argv:
        print("\n## 未命中")
        print(missing(results))

    hold = audit(questions=HOLDOUT)
    print("\n" + "=" * 60)
    print(report(hold))
    print("\n## 留出集明细")
    for row in hold:
        flag = "✅" if row.covered else ("⛔" if row.crossed else "⬜")
        got = "、".join(src.replace(".md", "") for src in row.got) or "（空）"
        print(f"{flag} {row.question}  → {got}")

    print(f"\n库：{manual.stats()}")
