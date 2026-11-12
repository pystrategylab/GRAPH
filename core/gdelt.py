"""GDELT 2.0 事件库情报源：用可审计的事件数据替代"模型记忆"。

数据面选择（实测）：
    - ``export.CSV.zip``（15 分钟一个窗口，约 40–300 KB，无需密钥）——本模块使用；
    - DOC 2.0 API——常被 429 限流，且只返回文章元数据、没有行为体对，不适合建图。

建图方法（全部可复算，不经过任何模型推断）：
    1. 逐窗口下载 export 文件，抽取「行为体 1 国家码 / 行为体 2 国家码」均合法的双边事件；
    2. 按无向国家对聚合：事件数、报道量、平均语调 AvgTone、平均 Goldstein 强度；
    3. 边权 = 报道量的对数归一化（1–10），关系类型由 CAMEO QuadClass 判定；
    4. 节点实力 = 事件曝光度代理指标（明确标注非国力评估）；
    5. 意图阵营 = 仅用「合作型事件」子图做社区划分，与全图社区形成对照。

所有数字都能追溯到 ``provenance`` 里的窗口 URL 与命中行数。
"""

from __future__ import annotations

import csv
import io
import math
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Sequence

import networkx as nx

from .profiles import Profile

LAST_UPDATE_URL = "http://data.gdeltproject.org/gdeltv2/lastupdate.txt"
WINDOW_MINUTES = 15
MAX_WINDOWS = 24

# GDELT 的 CountryCode 字段里混着地区聚合码与非国家行为体，建"国家对"时必须剔除
NON_STATE_CODES = frozenset(
    {
        "AFR", "ASA", "EUR", "LAM", "MEA", "WST", "WLD",
        "GOV", "IGO", "MNC", "NGO", "UNO", "CRM", "MED", "BUS", "EDU", "REB", "SPC", "USR",
    }
)

COUNTRY_NAMES = {
    "USA": "美国", "CHN": "中国", "RUS": "俄罗斯", "UKR": "乌克兰", "ISR": "以色列",
    "IRN": "伊朗", "IRQ": "伊拉克", "SAU": "沙特", "ARE": "阿联酋", "QAT": "卡塔尔",
    "TUR": "土耳其", "EGY": "埃及", "SYR": "叙利亚", "LBN": "黎巴嫩", "JOR": "约旦",
    "YEM": "也门", "PSE": "巴勒斯坦", "IND": "印度", "PAK": "巴基斯坦", "AFG": "阿富汗",
    "BGD": "孟加拉国", "LKA": "斯里兰卡", "NPL": "尼泊尔", "MMR": "缅甸", "THA": "泰国",
    "VNM": "越南", "KHM": "柬埔寨", "LAO": "老挝", "MYS": "马来西亚", "SGP": "新加坡",
    "IDN": "印度尼西亚", "PHL": "菲律宾", "KOR": "韩国", "PRK": "朝鲜", "JPN": "日本",
    "TWN": "台湾", "HKG": "香港", "MNG": "蒙古", "AUS": "澳大利亚", "NZL": "新西兰",
    "GBR": "英国", "FRA": "法国", "DEU": "德国", "ITA": "意大利", "ESP": "西班牙",
    "PRT": "葡萄牙", "NLD": "荷兰", "BEL": "比利时", "CHE": "瑞士", "AUT": "奥地利",
    "SWE": "瑞典", "NOR": "挪威", "DNK": "丹麦", "FIN": "芬兰", "IRL": "爱尔兰",
    "POL": "波兰", "CZE": "捷克", "HUN": "匈牙利", "ROU": "罗马尼亚", "BGR": "保加利亚",
    "GRC": "希腊", "SRB": "塞尔维亚", "HRV": "克罗地亚", "EST": "爱沙尼亚",
    "LVA": "拉脱维亚", "LTU": "立陶宛", "BLR": "白俄罗斯", "GEO": "格鲁吉亚",
    "ARM": "亚美尼亚", "AZE": "阿塞拜疆", "KAZ": "哈萨克斯坦", "UZB": "乌兹别克斯坦",
    "CAN": "加拿大", "MEX": "墨西哥", "BRA": "巴西", "ARG": "阿根廷", "CHL": "智利",
    "COL": "哥伦比亚", "PER": "秘鲁", "VEN": "委内瑞拉", "CUB": "古巴", "BOL": "玻利维亚",
    "ZAF": "南非", "NGA": "尼日利亚", "KEN": "肯尼亚", "ETH": "埃塞俄比亚",
    "SDN": "苏丹", "SOM": "索马里", "LBY": "利比亚", "DZA": "阿尔及利亚",
    "MAR": "摩洛哥", "TUN": "突尼斯", "GHA": "加纳", "TZA": "坦桑尼亚",
    "UGA": "乌干达", "ZWE": "津巴布韦", "MOZ": "莫桑比克", "AGO": "安哥拉",
}

QUAD_LABELS = {1: "口头合作", 2: "实质合作", 3: "口头冲突", 4: "实质冲突"}


@dataclass
class WindowStat:
    url: str
    rows: int = 0
    events: int = 0
    error: str | None = None


@dataclass
class GdeltResult:
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    analytical_summary: str
    provenance: dict[str, Any] = field(default_factory=dict)


def country_label(code: str) -> str:
    return COUNTRY_NAMES.get(code, code)


def _timestamp_from_url(url: str) -> datetime | None:
    name = url.rsplit("/", 1)[-1].split(".", 1)[0]
    try:
        return datetime.strptime(name, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def export_urls(windows: int = 8, timeout: int = 30) -> list[str]:
    """从 lastupdate 拿到最新窗口，再回推 N 个 15 分钟窗口。"""
    with urllib.request.urlopen(LAST_UPDATE_URL, timeout=timeout) as response:
        text = response.read().decode("utf-8", errors="replace")
    first = text.strip().splitlines()[0].split()
    latest = _timestamp_from_url(first[-1])
    if latest is None:
        raise RuntimeError("无法解析 GDELT lastupdate 内容。")

    count = max(1, min(int(windows), MAX_WINDOWS))
    urls: list[str] = []
    for index in range(count):
        stamp = (latest - timedelta(minutes=WINDOW_MINUTES * index)).strftime("%Y%m%d%H%M%S")
        urls.append(f"http://data.gdeltproject.org/gdeltv2/{stamp}.export.CSV.zip")
    return urls


def read_export_rows(raw: bytes) -> list[list[str]]:
    """解压并读取单个窗口的 TSV（61 列，制表符分隔）。"""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        name = archive.namelist()[0]
        with archive.open(name) as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8", errors="replace")
            return list(csv.reader(text, delimiter="\t"))


def parse_events(rows: Iterable[Sequence[str]], watchlist: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """把 export 行过滤成「国家对」事件。纯函数，便于离线复算与测试。"""
    allowed = {code.upper() for code in (watchlist or [])}
    events: list[dict[str, Any]] = []
    for row in rows:
        if len(row) < 35:
            continue
        actor1 = row[7].strip().upper()
        actor2 = row[17].strip().upper()
        if not actor1 or not actor2 or actor1 == actor2:
            continue
        if actor1 in NON_STATE_CODES or actor2 in NON_STATE_CODES:
            continue
        if len(actor1) != 3 or len(actor2) != 3:
            continue
        if allowed and not {actor1, actor2} <= allowed:
            continue
        try:
            quad = int(row[29] or 0)
            mentions = max(int(float(row[31] or 1)), 1)
            goldstein = float(row[30] or 0)
            tone = float(row[34] or 0)
        except ValueError:
            continue
        events.append(
            {
                "a1": actor1,
                "a2": actor2,
                "quad": quad,
                "goldstein": goldstein,
                "mentions": mentions,
                "tone": tone,
                "root": row[28].strip(),
            }
        )
    return events


def _relation_type(quad_counts: Counter, goldstein: float, allowed: Sequence[str]) -> str:
    """由 CAMEO QuadClass 分布 + Goldstein 强度判定关系类型。

    阈值是用真实窗口校准的（样例如 RUS↔UKR 冲突占比 0.44 / Goldstein -0.1，
    IRN↔USA 冲突占比 0.63 / Goldstein -3.5）：只看"最大 QuadClass"会把
    大量口头磋商误判为合作，因此改为「冲突占比 + Goldstein 强度」双条件。
    """
    total = sum(quad_counts.values()) or 1
    conflict_share = (quad_counts.get(3, 0) + quad_counts.get(4, 0)) / total
    if goldstein <= -3 or conflict_share >= 0.4:
        candidate = "sanction"
    elif goldstein >= 3 and conflict_share <= 0.2:
        candidate = "alliance"
    else:
        candidate = "trade"
    if allowed and candidate not in allowed:
        candidate = allowed[0]
    return candidate


def _intent_groups(cooperation_edges: list[tuple[str, str]]) -> dict[str, int]:
    """仅用合作型事件做社区划分，得到一个与全图社区独立的"意图阵营"。"""
    graph = nx.Graph()
    graph.add_edges_from(cooperation_edges)
    if graph.number_of_edges() == 0:
        return {}
    try:
        camps = nx.community.greedy_modularity_communities(graph)
    except Exception:
        return {}
    groups: dict[str, int] = {}
    for index, camp in enumerate(sorted(camps, key=len, reverse=True)):
        for node in camp:
            groups[node] = index + 1
    return groups


def build_graph(
    events: list[dict[str, Any]],
    profile: Profile,
    top_edges: int = 40,
    max_nodes: int = 20,
    min_events: int = 2,
) -> GdeltResult:
    """把事件流聚合为节点/边（纯函数）。"""
    pair_stats: dict[tuple[str, str], dict[str, Any]] = {}
    node_mentions: Counter = Counter()

    for event in events:
        pair = tuple(sorted((event["a1"], event["a2"])))
        if len(set(pair)) != 2:
            continue
        stat = pair_stats.setdefault(
            pair,
            {"events": 0, "mentions": 0, "tone": 0.0, "goldstein": 0.0, "quads": Counter()},
        )
        mentions = event["mentions"]
        stat["events"] += 1
        stat["mentions"] += mentions
        stat["tone"] += event["tone"] * mentions
        stat["goldstein"] += event["goldstein"] * mentions
        stat["quads"][event["quad"]] += mentions
        node_mentions[event["a1"]] += mentions
        node_mentions[event["a2"]] += mentions

    ranked = sorted(
        (item for item in pair_stats.items() if item[1]["events"] >= min_events),
        key=lambda item: item[1]["mentions"],
        reverse=True,
    )[:top_edges]

    # 节点按曝光度取前 N，保证图不至于铺开成球
    candidates = Counter()
    for (left, right), stat in ranked:
        candidates[left] += stat["mentions"]
        candidates[right] += stat["mentions"]
    keep = {code for code, _ in candidates.most_common(max_nodes)}
    ranked = [(pair, stat) for pair, stat in ranked if pair[0] in keep and pair[1] in keep]

    allowed = [relation.key for relation in profile.relations]
    max_pair_mentions = max((stat["mentions"] for _, stat in ranked), default=1)
    cooperation_edges: list[tuple[str, str]] = []

    edges: list[dict[str, Any]] = []
    for (left, right), stat in ranked:
        mentions = stat["mentions"]
        tone = stat["tone"] / mentions if mentions else 0.0
        goldstein = stat["goldstein"] / mentions if mentions else 0.0
        ratio = math.log1p(mentions) / math.log1p(max_pair_mentions) if max_pair_mentions > 1 else 1.0
        weight = int(min(10, max(1, round(1 + 9 * ratio))))
        edge_type = _relation_type(stat["quads"], goldstein, allowed)
        if goldstein > 0:
            cooperation_edges.append((left, right))
        edges.append(
            {
                "source": left,
                "target": right,
                "weight": weight,
                "type": edge_type,
                "events": stat["events"],
                "mentions": mentions,
                "avg_tone": round(tone, 2),
                "goldstein": round(goldstein, 1),
            }
        )

    groups = _intent_groups(cooperation_edges)
    power_ceiling = max((candidates[code] for code in keep), default=1)
    nodes: list[dict[str, Any]] = []
    for code in sorted(keep, key=lambda item: candidates[item], reverse=True):
        share = candidates[code] / power_ceiling if power_ceiling else 0.0
        node: dict[str, Any] = {
            "id": code,
            "label": country_label(code),
            "power": int(min(100, max(1, round(1 + 99 * math.sqrt(share))))),
            "strategic_intent_group": groups.get(code, 1),
        }
        for field_ in profile.node_fields:
            default = int(field_.default) if field_.type == "int" else float(field_.default)
            node[field_.name] = default
        nodes.append(node)

    summary = _summary(nodes, edges, events)
    return GdeltResult(nodes=nodes, edges=edges, analytical_summary=summary)


def _summary(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], events: list[dict[str, Any]]) -> str:
    if not edges:
        return "所选窗口内未聚合出有效的国家对事件，请扩大窗口数量或放宽关注国家。"
    conflict = sorted(
        (edge for edge in edges if edge["type"] == "sanction"),
        key=lambda edge: edge["mentions"],
        reverse=True,
    )[:3]
    busiest = sorted(edges, key=lambda edge: edge["mentions"], reverse=True)[:3]
    labels = {node["id"]: node["label"] for node in nodes}

    def pair_text(edge: dict[str, Any]) -> str:
        return f"{labels.get(edge['source'], edge['source'])}↔{labels.get(edge['target'], edge['target'])}"

    parts = [
        f"本图谱由 GDELT 2.0 事件库直接统计生成，共扫描 {len(events)} 条双边事件、聚合 {len(edges)} 条关系、"
        f"{len(nodes)} 个行为体。边权为报道量对数归一化，关系类型由 CAMEO QuadClass 判定，"
        f"节点实力为事件曝光度代理指标（非国力评估）。"
    ]
    if busiest:
        parts.append("交互最密集：" + "、".join(f"{pair_text(e)}({e['mentions']} 次报道)" for e in busiest) + "。")
    if conflict:
        parts.append("冲突烈度最高：" + "、".join(f"{pair_text(e)}(语调 {e['avg_tone']:+.1f})" for e in conflict) + "。")
    return "".join(parts)


def fetch_event_graph(
    profile: Profile,
    watchlist: Sequence[str] | None = None,
    windows: int = 8,
    top_edges: int = 40,
    max_nodes: int = 20,
    min_events: int = 2,
    timeout: int = 60,
) -> dict[str, Any]:
    """抓取最近 N 个窗口的事件并建图，返回与 LLM 版同构的 dict（含 provenance）。"""
    urls = export_urls(windows=windows)
    stats: list[WindowStat] = []
    all_events: list[dict[str, Any]] = []

    for url in urls:
        stat = WindowStat(url=url)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                raw = response.read()
            rows = read_export_rows(raw)
            stat.rows = len(rows)
            found = parse_events(rows, watchlist)
            stat.events = len(found)
            all_events.extend(found)
        except (urllib.error.URLError, TimeoutError, OSError, zipfile.BadZipFile) as exc:
            stat.error = str(exc)
        stats.append(stat)

    if not all_events:
        detail = "；".join(f"{item.url.rsplit('/', 1)[-1]}: {item.error or '无命中'}" for item in stats[:3])
        raise RuntimeError(f"GDELT 未返回可用事件（尝试 {len(urls)} 个窗口）。{detail}")

    result = build_graph(all_events, profile, top_edges=top_edges, max_nodes=max_nodes, min_events=min_events)
    result.provenance = {
        "source": "GDELT 2.0 Event Export",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "watchlist": list(watchlist or []),
        "windows": [
            {"url": item.url, "rows": item.rows, "events": item.events, "error": item.error}
            for item in stats
        ],
        "events_scanned": len(all_events),
        "edges": len(result.edges),
        "nodes": len(result.nodes),
        "note": "节点实力为事件曝光度代理指标；关系类型由 CAMEO QuadClass 判定，未经模型推断。",
    }
    return {
        "nodes": result.nodes,
        "edges": result.edges,
        "analytical_summary": result.analytical_summary,
        "provenance": result.provenance,
    }
