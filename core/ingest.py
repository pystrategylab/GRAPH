"""情报入库（**可选功能**）：GDELT 事件流 → draft 卡片，只入库、不签核。

为什么把它做成可选项而不是默认管线：
    这条链路依赖外网（GDELT）与可选的 LLM，结果随抓取窗口漂移，
    不能当作回归基线——CI 只跑离线 fixture，联网部分必须显式开关。
    ``run_ingest.py`` 在没有任何 ``--windows`` / ``--fixture`` 时直接退出，
    不会"顺手"去抓网。

三条纪律（缺一条这条管线就不该存在）：

1. **筛选只用三条硬指标**：报道量、事件条数、|Goldstein| 极值。
   不做语义打分——语义打分进不来审计，谁也说不清为什么这张卡被选中。
2. **幂等**：key 是事件指纹（日期 + 双方 + 关系类型），重跑不新建；
   已有相似卡（``cards.match_card``）直接跳过，并把跳过原因写进登记表。
3. **绝不自动签核**：产出恒为 ``status: draft``、没有 ``ground_truth``、进不了回测。
   provenance（窗口 URL / 扫描事件数 / 抓取时间）写进卡片 notes 与登记表。

它提高的是**入库速度**，不是卡片质量：draft 仍须人工核对史料后再签核。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import cards as card_store
from . import gdelt
from .profiles import Profile

#: 一个候选至少要有的报道量与事件条数。低于这条线的不进候选表——
#: 单条 15 分钟窗口里"被提了一次"的国家对，绝大多数是编码噪声。
MIN_MENTIONS = 3
MIN_EVENTS = 2


@dataclass(frozen=True)
class Candidate:
    """一对行为体在一个抓取批次里的聚合结果。"""

    a1: str
    a2: str
    events: int
    mentions: int
    max_abs_goldstein: float
    conflict_share: float
    edge_type: str

    @property
    def pair(self) -> tuple[str, str]:
        return tuple(sorted((self.a1, self.a2)))  # type: ignore[return-value]

    @property
    def order(self) -> tuple[int, int, float]:
        """三条硬指标的排序键：报道量 → 事件条数 → |Goldstein| 极值。

        为什么是这个次序：报道量是最难被单条错误编码抬起来的量；
        事件条数会被重复报道放大；|Goldstein| 极值只反映"最激烈的那一条"，
        单条即可触发，噪声最大——所以它排第三，只在前两项打平时起作用。
        """
        return (self.mentions, self.events, self.max_abs_goldstein)


@dataclass
class IngestReport:
    """一次入库的结果，直接渲染成 reports/ingest_<日期>.md。"""

    source: str
    windows: list[str] = field(default_factory=list)
    events_scanned: int = 0
    candidates: list[Candidate] = field(default_factory=list)
    written: list[dict[str, str]] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)

    def add_skip(self, candidate: Candidate, reason: str) -> None:
        self.skipped.append({"pair": "↔".join(candidate.pair), "reason": reason})


def group_events(events: Iterable[dict[str, Any]]) -> list[Candidate]:
    """把事件流按「国家对」聚合成候选，并判定关系类型。"""
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for event in events:
        pair = tuple(sorted((str(event["a1"]), str(event["a2"]))))
        if len(set(pair)) != 2:
            continue
        buckets.setdefault(pair, []).append(event)  # type: ignore[arg-type]

    candidates: list[Candidate] = []
    for (left, right), items in buckets.items():
        quads: dict[int, int] = {}
        for item in items:
            quads[int(item.get("quad", 0) or 0)] = quads.get(int(item.get("quad", 0) or 0), 0) + 1
        total = sum(quads.values()) or 1
        conflict_share = (quads.get(3, 0) + quads.get(4, 0)) / total
        goldsteins = [float(item.get("goldstein", 0.0) or 0.0) for item in items]
        mean_goldstein = sum(goldsteins) / len(goldsteins)
        candidates.append(
            Candidate(
                a1=left,
                a2=right,
                events=len(items),
                mentions=max(int(item.get("mentions", 1) or 1) for item in items),
                max_abs_goldstein=max(abs(value) for value in goldsteins),
                conflict_share=round(conflict_share, 2),
                edge_type=gdelt._relation_type(  # noqa: SLF001 —— 同一模块族内的判定口径必须共用
                    Counter(quads), mean_goldstein, ()
                ),
            )
        )
    return candidates


def pick(candidates: Sequence[Candidate], top: int) -> tuple[list[Candidate], list[Candidate]]:
    """按硬指标取前 N，返回 (选中, 未达门槛)。

    「未达门槛」单独返回，不是为了好看——登记表要能回答
    「为什么这条没进候选」，否则下次会有人以为管线漏了它。
    """
    qualified = [item for item in candidates
                 if item.mentions >= MIN_MENTIONS and item.events >= MIN_EVENTS]
    thin = [item for item in candidates
            if item.mentions < MIN_MENTIONS or item.events < MIN_EVENTS]
    qualified.sort(key=lambda item: item.order, reverse=True)
    return qualified[: max(1, top)], thin


def fingerprint(candidate: Candidate, stamp: str) -> str:
    """事件指纹：日期 + 双方 + 关系类型。

    不用时间戳做 key 的原因很实际：同一批窗口重跑会得到同一批事件，
    时间戳会让每次重跑都"新建"一遍，幂等就无从谈起。
    """
    day = "".join(ch for ch in stamp if ch.isdigit())[:8] or date.today().strftime("%Y%m%d")
    left, right = candidate.pair
    # 卡片 key 只允许小写字母/数字/下划线（cards.validate 的硬约束）：
    # 国家码在事件里是大写，这里必须转小写，否则每张 draft 都会在保存时被拒。
    return f"draft_{day}_{left.lower()}_{right.lower()}_{candidate.edge_type.lower()}"


def read_fixture(path: str | Path) -> tuple[list[list[str]], list[str]]:
    """读离线 fixture：单个 .zip（GDELT 导出包）、目录（多个 .zip），或 .tsv/.csv 文本。

    文本格式存在的理由是**可审阅**：二进制 fixture 在代码评审里等于黑箱。
    """
    target = Path(path)
    rows: list[list[str]] = []
    windows: list[str] = []
    if target.is_dir():
        for item in sorted(target.glob("*.zip")):
            rows.extend(gdelt.read_export_rows(item.read_bytes()))
            windows.append(str(item))
        return rows, windows
    if target.suffix == ".zip":
        return gdelt.read_export_rows(target.read_bytes()), [str(target)]
    text = target.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.strip():
            rows.append(line.split("\t"))
    return rows, [str(target)]


def build_payload(
    candidate: Candidate,
    events: Sequence[dict[str, Any]],
    profile: Profile,
    key: str,
    provenance: dict[str, Any],
) -> dict[str, Any]:
    """把一对行为体的事件编译成 draft 卡片载荷。

    骨架来自 ``gdelt.build_graph`` + ``cards.draft_from_graph``（确定性）；
    这里只替换 key、震中、来源与 provenance 说明，不额外推断任何字段。
    """
    result = gdelt.build_graph(list(events), profile, top_edges=12, max_nodes=8, min_events=1)
    graph = {"nodes": result.nodes, "edges": result.edges,
             "analytical_summary": result.analytical_summary}

    # 震中取冲突边里权重最大的源节点：draft_from_graph 默认取第一个节点，
    # 那只是 JSON 顺序，与"谁在施压"无关。
    epicenter = graph["nodes"][0]["id"] if graph["nodes"] else candidate.a1
    sanction_edges = [edge for edge in graph["edges"] if edge["type"] == "sanction"]
    if sanction_edges:
        epicenter = max(sanction_edges, key=lambda edge: edge["weight"])["source"]

    payload = card_store.draft_from_graph(
        graph, profile, f"{candidate.a1}↔{candidate.a2} 事件批次", hits=(), api_key=""
    )
    payload["key"] = key
    payload["label"] = f"{candidate.a1}↔{candidate.a2} 事件批次（自动起草）"
    payload["epicenter"] = epicenter
    # 时间尺度是**占位值**：一个 GDELT 批次只说明"这两方最近被一起报道"，
    # 说明不了事件会持续多久。给 6×30 天只是为了让卡片能载入沙盘，
    # 真正的跨度必须由人在签核时按事件改写——所以这句话写进 notes，而不是留在代码里。
    payload["steps"] = 6
    payload["step_days"] = 30
    payload["sources"] = [
        f"GDELT 2.0 Event Export：{len(provenance.get('windows') or [])} 个窗口，"
        f"扫描 {provenance.get('events_scanned', 0)} 条双边事件"
    ]
    payload["notes"] = (
        "由 run_ingest.py 自动起草（可选功能）：骨架来自 GDELT 事件聚合，"
        "证据未挂接（离线抓取的窗口不含史料原文）。\n"
        "**status=draft，无 ground_truth，进不了回测；须人工核对史料与数字后再签核。**\n"
        f"provenance：{provenance.get('source')}；抓取时间 {provenance.get('fetched_at', '—')}；"
        f"本组事件 {candidate.events} 条、报道量 {candidate.mentions}、"
        f"冲突占比 {candidate.conflict_share:.2f}、|Goldstein| 极值 {candidate.max_abs_goldstein:.1f}。\n"
        f"窗口：{', '.join(provenance.get('windows') or []) or '—'}\n"
        "时间尺度为**占位**（6 步 × 30 天）：一个事件批次说明不了事件会持续多久，"
        "签核时必须按实际时间跨度改写 `steps` / `step_days` / `time_window`。"
    )
    return payload


def ingest(
    events: Sequence[dict[str, Any]],
    profile: Profile,
    provenance: dict[str, Any],
    top: int = 5,
    out_dir: str | Path = card_store.CARDS_DIR,
    dry_run: bool = False,
    known_cards: Sequence[card_store.Card] = (),
) -> IngestReport:
    """跑一次入库：筛选 → 查重 → 写 draft → 出登记表。"""
    report = IngestReport(
        source=str(provenance.get("source") or "未知"),
        windows=[str(item) for item in (provenance.get("windows") or [])],
        events_scanned=len(events),
    )
    candidates = group_events(events)
    selected, thin = pick(candidates, top)
    report.candidates = sorted(candidates, key=lambda item: item.order, reverse=True)

    for candidate in thin:
        report.add_skip(candidate, f"未达门槛（报道量 {candidate.mentions}、事件 {candidate.events}）")

    existing = {card.key for card in known_cards}
    stamp = str(provenance.get("stamp") or provenance.get("fetched_at") or "")

    for candidate in selected:
        key = fingerprint(candidate, stamp)
        if key in existing:
            report.add_skip(candidate, f"幂等跳过：已存在同指纹草稿 {key}")
            continue
        query = f"{candidate.a1} {candidate.a2} {candidate.edge_type}"
        match = card_store.match_card(query, list(known_cards)) if known_cards else None
        if match is not None:
            report.add_skip(candidate, f"相似卡已存在：{match.card.key}（{match.reason}，得分 {match.score}）")
            continue

        pair_events = [
            event for event in events
            if tuple(sorted((str(event["a1"]), str(event["a2"])))) == candidate.pair
        ]
        try:
            payload = build_payload(candidate, pair_events, profile, key, provenance)
            if dry_run:
                # dry-run 也要在登记表里出现，否则读表的人会以为它被跳过了
                report.written.append({"key": key, "path": "（dry-run，未落盘）"})
                continue
            path = card_store.save_card(payload, directory=out_dir)
        except Exception as exc:  # 单张失败不能拖垮整批
            report.failed.append({"pair": "↔".join(candidate.pair), "error": str(exc)})
            continue
        report.written.append({"key": key, "path": str(path)})

    return report


def format_markdown(report: IngestReport) -> str:
    """登记表：每次跑都必须留下"写了什么、跳过了什么、为什么"。"""
    lines = ["# 情报入库登记表（可选功能）", ""]
    lines.append(f"- 来源：{report.source}")
    lines.append(f"- 窗口：{len(report.windows)} 个")
    lines.append(f"- 扫描双边事件：{report.events_scanned} 条")
    lines.append(
        "- **纪律**：产出恒为 `status: draft`、无 `ground_truth`、进不了回测；"
        "签核必须人工完成。筛选只用三条硬指标（报道量 / 事件条数 / |Goldstein| 极值）。"
    )
    lines.append("")
    lines.append("## 一、候选（按硬指标排序）")
    lines.append("")
    lines.append("| 国家对 | 事件 | 报道量 | 冲突占比 | \\|Goldstein\\| 极值 | 关系 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for item in report.candidates:
        lines.append(
            f"| {'↔'.join(item.pair)} | {item.events} | {item.mentions} | "
            f"{item.conflict_share:.2f} | {item.max_abs_goldstein:.1f} | {item.edge_type} |"
        )
    lines.append("")
    lines.append("## 二、写入")
    lines.append("")
    if report.written:
        for item in report.written:
            lines.append(f"- `{item['key']}` → {item['path']}")
    else:
        lines.append("- （无）")
    lines.append("")
    lines.append("## 三、跳过与失败")
    lines.append("")
    if report.skipped:
        for item in report.skipped:
            lines.append(f"- {item['pair']}：{item['reason']}")
    if report.failed:
        for item in report.failed:
            lines.append(f"- ❌ {item['pair']}：{item['error']}")
    if not report.skipped and not report.failed:
        lines.append("- （无）")
    lines.append("")
    return "\n".join(lines)
