"""沙盘地理视图：把一次推演画成**可按时间步播放**的地图。

## 分层

这一层只做两件事，互不耦合：

1. ``build_scene()`` —— 纯数据。逐 step 跑一次仿真，每步收一张
   ``damage_report()``，连同节点坐标、站点、航线合成 ``GeoScene``。
2. ``render_html()`` —— 纯渲染。把 ``GeoScene`` 变成**自包含** HTML：
   SVG + 内联播放器，不引用任何外部资源。

渲染层不碰引擎、数据层不碰 HTML。换底图后端（腾讯 GL JS）时只换第 2 层。

## 为什么不改引擎去记历史

``StrategicSandboxModel`` 只在当前状态上滚动，不存轨迹。给它加历史缓存
会污染一个已经被回测、参数审计反复验证过的状态机。而重新跑一遍的代价是
**0.001 秒/案例**——直接重跑，拿到的轨迹与用户看到的那次完全一致
（同一份 data、同一个 seed、同样的步数）。用重跑来换取「引擎不下场」，
这笔账在任何规模下都划算。

## 为什么逐帧播放放在 HTML 里，而不是用 Streamlit 滑块

滑块每动一格都要走一次完整的 rerun（重算拓扑指标、重渲染拓扑图、重跑
顾问上下文），而地图只是想换一帧。把帧全部内联进 HTML、用 20 行 JS 切换
可见性，拖动时是零网络、零重算。步数最多 7，内联的体积可以忽略。

## 合规

本模块**不引用任何外部瓦片或 CDN**：没有腾讯/高德/百度/天地图之外的底图
来源，也没有把任何 key 写进产物。地图本身是经纬网 + 点位 + 弧线的示意，
**不画国界**——画了边界就要为边界表达负责，而示意模式只需要坐标。
``test_geomap_output_is_selfcontained`` 钉住这一点：产物里不许出现任何
外部 URL。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

from . import geo_points
from .engine import StrategicSandboxModel
from .profiles import Profile

#: 画布逻辑尺寸（SVG viewBox）。实际显示宽度由容器决定。
WIDTH = 960
HEIGHT = 540
#: 纵向留白只够放刻度。横向要留得多得多：靠边的密集簇（东京 4 个节点、湾区 8 个）
#: 的标签必须能往外侧扇出去，否则会被推回簇内互相压住。留 96 换来的是「最东端
#: 那个点也有名字」，代价只是整体缩 8%。
PAD = 46
PAD_X = 96

#: 最小视野跨度（度）。避免「只有一个城市」的案例被放大到街道级——
#: 那种放大会让读者以为这张图有街道级精度。
MIN_LAT_SPAN = 9.0
MIN_LON_SPAN = 14.0

BG = "#12161C"
PANEL = "#171D26"
GRID = "#242B36"
TEXT = "#E8EEF7"
MUTED = "#8B95A7"
NEUTRAL = "#3B434F"
DAMAGE_LOW = "#F1C40F"
DAMAGE_HIGH = "#E74C3C"
GAIN = "#2ECC71"
EPICENTER = "#FF5252"

#: 地图上画哪些关系边。全画会变成蜘蛛网：10 个节点的 macro 图里关系边
#: 可能有 20 条以上，而地图的用处是看**空间**上的压力方向，不是看耦合度。
#: 所以只留「施压」与「真的把缺口补上」的两类。
DRAWN_EDGE_TYPES = {"sanction"}
DRAWN_SUBSTITUTE_SEMANTICS = {"relief", "reroute"}


@dataclass(frozen=True)
class GeoNode:
    id: str
    label: str
    lat: float
    lon: float
    damage: float = 0.0
    gain: float = 0.0
    power: float = 10.0
    status: str = "Stable"

    @property
    def radius(self) -> float:
        # 5–12px：再大就会把密集簇（东京 4 个、湾区 8 个）撑到没有地方放标签，
        # 而圆的大小只是提示国力，精确值在悬停里。
        return 4.0 + 8.0 * math.sqrt(max(self.power, 0.0) / 100.0)


@dataclass(frozen=True)
class GeoSite:
    id: str
    label: str
    lat: float
    lon: float
    kind: str = "chokepoint"


@dataclass(frozen=True)
class GeoRoute:
    label: str
    points: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class GeoEdge:
    source: str
    target: str
    type: str
    weight: float = 1.0


@dataclass(frozen=True)
class GeoFrame:
    step: int
    days: int
    nodes: tuple[GeoNode, ...]


@dataclass
class GeoScene:
    title: str
    subtitle: str
    epicenter: str
    frames: list[GeoFrame] = field(default_factory=list)
    sites: list[GeoSite] = field(default_factory=list)
    routes: list[GeoRoute] = field(default_factory=list)
    edges: list[GeoEdge] = field(default_factory=list)
    #: 查不到坐标的节点 id。**必须显示**，不许静默丢点。
    unmapped: list[str] = field(default_factory=list)
    #: 航线里缺失的站点引用（数据错误），同样要暴露
    broken_routes: list[str] = field(default_factory=list)

    @property
    def mapped_count(self) -> int:
        return len(self.frames[0].nodes) if self.frames else 0


# ==========================================
# 数据层
# ==========================================
def _sites_from(data: dict[str, Any]) -> tuple[list[GeoSite], dict[str, dict[str, Any]]]:
    raw = (data.get("geo") or {}).get("sites") or []
    sites: list[GeoSite] = []
    index: dict[str, dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        site_id = str(item.get("id") or "")
        if not site_id:
            continue
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        kind = str(item.get("kind") or "chokepoint")
        sites.append(GeoSite(site_id, str(item.get("label") or site_id), lat, lon, kind))
        index[site_id] = {"lat": lat, "lon": lon}
    return sites, index


def _routes_from(
    data: dict[str, Any],
    sites: Sequence[GeoSite],
    site_index: dict[str, dict[str, Any]],
    actors: dict[str, dict[str, Any]],
) -> tuple[list[GeoRoute], list[str]]:
    """航线 = 若干坐标点的折线。``via`` 里的 id 可以是站点，也可以是节点。"""
    # 站点索引的值是 {"lat":…, "lon":…}（校验与渲染共用），这里必须先摊成元组：
    # 直接把 dict 混进 points 会在投影时炸成 KeyError: 0，而报错位置离这里很远。
    by_id: dict[str, tuple[float, float]] = {
        site_id: (float(attrs["lat"]), float(attrs["lon"])) for site_id, attrs in site_index.items()
    }
    for actor_id, attrs in actors.items():
        point = geo_points.resolve(actor_id, attrs, site_index)
        if point:
            by_id[actor_id] = point

    routes: list[GeoRoute] = []
    broken: list[str] = []
    for item in (data.get("geo") or {}).get("routes") or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "")
        stops = [str(x) for x in [item.get("from"), *list(item.get("via") or []), item.get("to")] if x]
        points: list[tuple[float, float]] = []
        missing: list[str] = []
        for stop in stops:
            point = by_id.get(stop)
            if point is None:
                missing.append(stop)
            else:
                points.append(point)
        if missing:
            broken.append(f"{label or '未命名航线'}（缺 {', '.join(missing)}）")
            continue
        if len(points) >= 2:
            routes.append(GeoRoute(label, tuple(points)))
    return routes, broken


def _edges_from(data: dict[str, Any], mapped: set[str]) -> list[GeoEdge]:
    edges: list[GeoEdge] = []
    # 编译后的图字典里叫 ``edges``；卡片原始 payload 里叫 ``relations``。
    # 两个都认，是因为这一层会被「沙盘（已编译）」和「导出（也可能喂原始卡）」两种入参调用。
    for rel in list(data.get("edges") or []) + list(data.get("relations") or []):
        if not isinstance(rel, dict):
            continue
        source, target = str(rel.get("source")), str(rel.get("target"))
        if source not in mapped or target not in mapped:
            continue
        kind = str(rel.get("type") or "")
        semantics = str(rel.get("semantics") or "")
        if kind in DRAWN_EDGE_TYPES or (
            kind == "substitute" and (not semantics or semantics in DRAWN_SUBSTITUTE_SEMANTICS)
        ):
            edges.append(GeoEdge(source, target, kind, float(rel.get("weight") or 1.0)))
    return edges


def build_scene(
    data: dict[str, Any],
    profile: Profile,
    shock: str | None,
    steps: int,
    seed: int | None = None,
    step_days: int | None = None,
    transmission_key: str | None = None,
    title: str = "",
) -> GeoScene:
    """跑一遍推演并收集逐帧地理状态。

    帧 0 是**冲击前**（全部零受损），之后每步一帧——所以帧数恒为 ``steps + 1``。
    加这一帧是必要的：没有它，读者看不到"什么都没发生时"的底图，无法判断
    某国是本来就红还是被冲击打红的。
    """
    actors_raw = data.get("nodes") or []
    actors: dict[str, dict[str, Any]] = {
        str(node.get("id")): node for node in actors_raw if isinstance(node, dict)
    }
    sites, site_index = _sites_from(data)

    positioned: dict[str, tuple[float, float]] = {}
    unmapped: list[str] = []
    for actor_id, attrs in actors.items():
        point = geo_points.resolve(actor_id, attrs, site_index)
        if point is None:
            unmapped.append(actor_id)
        else:
            positioned[actor_id] = point

    base = {
        actor_id: GeoNode(
            id=actor_id,
            label=str(actors[actor_id].get("label") or actor_id),
            lat=positioned[actor_id][0],
            lon=positioned[actor_id][1],
            power=float(actors[actor_id].get("power") or 10.0),
        )
        for actor_id in positioned
    }

    model = StrategicSandboxModel(
        data,
        profile,
        shock_target=shock,
        seed=seed,
        transmission_key=transmission_key,
        step_days=step_days,
    )
    frames: list[GeoFrame] = [GeoFrame(0, 0, tuple(base.values()))]
    days_per_step = int(step_days or getattr(profile, "step_days", 365))
    for index in range(1, max(int(steps), 0) + 1):
        model.step()
        rows = {row["id"]: row for row in model.damage_report()}
        nodes = tuple(
            GeoNode(
                id=node.id,
                label=node.label,
                lat=node.lat,
                lon=node.lon,
                damage=float(rows.get(node.id, {}).get("damage_pct") or 0.0),
                gain=float(rows.get(node.id, {}).get("gain_pct") or 0.0),
                power=float(rows.get(node.id, {}).get("power_now") or node.power),
                status=str(rows.get(node.id, {}).get("status") or "Stable"),
            )
            for node in base.values()
        )
        frames.append(GeoFrame(index, index * days_per_step, nodes))

    routes, broken = _routes_from(data, sites, site_index, actors)
    scene = GeoScene(
        title=title or str(data.get("label") or "推演沙盘"),
        subtitle=str(data.get("time_window") or ""),
        epicenter=str(shock or data.get("epicenter") or ""),
        frames=frames,
        sites=sites,
        routes=routes,
        edges=_edges_from(data, set(positioned)),
        unmapped=unmapped,
        broken_routes=broken,
    )
    return scene


# ==========================================
# 投影与布局
# ==========================================
def _unwrap_lons(lons: Sequence[float]) -> tuple[float, Callable[[float], float]]:
    """找**最小圆弧**并把经度展开到连续区间，返回 (切线经度, 旋转函数)。

    为什么需要：太平洋两岸的案例（美国 ↔ 日本/中国）按东向算要 216°，
    按反向只有 144°。不旋转的话，东半球节点全被挤到画布最右边一格，
    标签互相压、只剩一个能看见（2011 东北地震第一版就是这样）。

    做法是最经典的「切最大空隙」：把那一段没人的经度放到画布外，
    剩下的点落在一个 360° − 空隙 的窗口里。
    """
    normalized = [lon % 360 for lon in lons]
    if not normalized:
        return 0.0, lambda lon: lon
    ordered = sorted(normalized)
    gaps = [((ordered[(i + 1) % len(ordered)] - ordered[i]) % 360) for i in range(len(ordered))]
    cut = ordered[max(range(len(ordered)), key=lambda i: gaps[i])]

    def rotate(lon: float) -> float:
        value = lon % 360
        return value if value > cut else value + 360

    return cut, rotate


def _projector(
    points: Iterable[tuple[float, float]],
    width: int = WIDTH,
    height: int = HEIGHT,
    pad: int = PAD,
):
    """等距圆柱投影（经度按平均纬度压缩，避免高纬度被拉长）。"""
    pts = list(points)
    lats = [p[0] for p in pts] or [0.0]
    cut, rotate = _unwrap_lons([p[1] for p in pts] or [0.0])
    lons = [rotate(p[1]) for p in pts] or [0.0]
    lat0, lat1 = min(lats), max(lats)
    lon0, lon1 = min(lons), max(lons)

    # 中心对称扩展：跨度不足时向两侧补，保证画面里点位不会全挤在一角
    if lat1 - lat0 < MIN_LAT_SPAN:
        mid = (lat0 + lat1) / 2
        lat0, lat1 = mid - MIN_LAT_SPAN / 2, mid + MIN_LAT_SPAN / 2
    if lon1 - lon0 < MIN_LON_SPAN:
        mid = (lon0 + lon1) / 2
        lon0, lon1 = mid - MIN_LON_SPAN / 2, mid + MIN_LON_SPAN / 2
    lat0, lat1 = max(lat0, -80.0), min(lat1, 80.0)

    cos = max(math.cos(math.radians((lat0 + lat1) / 2)), 0.25)
    span_x = max((lon1 - lon0) * cos, 1e-6)
    span_y = max(lat1 - lat0, 1e-6)
    # 允许一定程度的横纵各向异性：世界尺度的案例（216° 宽、30° 高）按等比缩放
    # 只占画布中间一条，上下大片空白。拉伸到 1.8 倍仍能读出「谁在谁北边」，
    # 但画面利用率高得多。上限 1.8 是刻意的——再大就会让人误判国家形状。
    sx = (width - 2 * PAD_X) / span_x
    sy = (height - 2 * pad) / span_y
    if sy > sx:
        sy = min(sy, sx * 1.8)
    else:
        sx = min(sx, sy * 1.8)
    used_w, used_h = span_x * sx, span_y * sy
    off_x = PAD_X + ((width - 2 * PAD_X) - used_w) / 2
    off_y = pad + ((height - 2 * pad) - used_h) / 2

    def project(lat: float, lon: float) -> tuple[float, float]:
        x = off_x + (rotate(lon) - lon0) * cos * sx
        y = off_y + (lat1 - lat) * sy
        return (x, y)

    return project, (lat0, lat1, lon0, lon1, cut)


def _spread(
    points: list[tuple[float, float]],
    radii: list[float],
    pad: int = PAD,
    fixed: frozenset[int] = frozenset(),
) -> list[tuple[float, float]]:
    """把重叠的点推开。

    同城多点是常态：东京有 4 个节点、旧金山湾区有 8 个。不推开的话它们
    会完全重叠成一个点——图上看起来「只有一个公司」，而实际有四个。
    用简单的斥力松弛（60 轮），位移只有十几像素，不改变读者对位置的判断。

    ``fixed`` 里的点**不动**，只承受推力：站点（震源、海峡、被淹的工厂）是
    地理事实，它偏离坐标就是错的；节点是「决策主体」，谁在自己城里被挪开
    三个像素没人会误会。2011 东北那张原来让「瑞萨电子」的圆压在「三陆冲
    震源」的菱形上，看着像震源在瑞萨厂里——根因就是站点没进这个池子。
    """
    pts = list(points)
    for _ in range(60):
        moved = False
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                dx, dy = pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]
                dist = math.hypot(dx, dy)
                need = radii[i] + radii[j] + 5.0
                if dist >= need:
                    continue
                if dist < 1e-6:
                    dx, dy, dist = 1.0, 0.0, 1.0
                push = (need - dist) / 2.0
                ux, uy = dx / dist, dy / dist
                i_fixed, j_fixed = i in fixed, j in fixed
                if i_fixed and j_fixed:
                    continue
                if i_fixed:
                    pts[j] = (pts[j][0] - ux * push * 2, pts[j][1] - uy * push * 2)
                elif j_fixed:
                    pts[i] = (pts[i][0] + ux * push * 2, pts[i][1] + uy * push * 2)
                else:
                    pts[i] = (pts[i][0] + ux * push, pts[i][1] + uy * push)
                    pts[j] = (pts[j][0] - ux * push, pts[j][1] - uy * push)
                moved = True
        if not moved:
            break
    return [
        (min(max(x, PAD_X * 0.55), WIDTH - PAD_X * 0.55), min(max(y, pad * 0.6), HEIGHT - pad * 0.6))
        for x, y in pts
    ]


def _damage_color(damage: float) -> str:
    if damage <= 0.05:
        return NEUTRAL
    t = min(damage / 35.0, 1.0)
    return _mix(DAMAGE_LOW, DAMAGE_HIGH, t)


def _mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = int(a[1:3], 16), int(a[3:5], 16), int(a[5:7], 16)
    rb, gb, bb = int(b[1:3], 16), int(b[3:5], 16), int(b[5:7], 16)
    return "#%02X%02X%02X" % (
        round(ra + (rb - ra) * t),
        round(ga + (gb - ga) * t),
        round(ba + (bb - ba) * t),
    )


def _graticule(lat0: float, lat1: float, lon0: float, lon1: float) -> tuple[list[float], list[float]]:
    span = max(lat1 - lat0, lon1 - lon0)
    for step in (5, 10, 15, 20, 30, 45, 60):
        if span / step <= 7:
            return list(_ticks(lat0, lat1, step)), list(_ticks(lon0, lon1, step))
    return list(_ticks(lat0, lat1, 60)), list(_ticks(lon0, lon1, 60))


def _ticks(low: float, high: float, step: float) -> list[float]:
    start = math.floor(low / step) * step
    end = math.ceil(high / step) * step
    out: list[float] = []
    value = start
    while value <= end + 1e-9:
        out.append(round(value, 2))
        value += step
    return out


# ==========================================
# 渲染
# ==========================================
def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _fmt_lat(value: float) -> str:
    return f"{abs(value):.0f}°{'N' if value >= 0 else 'S'}"


def _fmt_lon(value: float) -> str:
    # 180° 不带东西半球：它是东西经的分界，写成 180°W 会让读者以为还要往西走。
    if abs(abs(value) - 180.0) < 0.5:
        return "180°"
    return f"{abs(value):.0f}°{'E' if value >= 0 else 'W'}"


def _label_slots(x: float, y: float, r: float, text: str) -> list[tuple[float, float, str, bool]]:
    """候选方位，按「近环 → 远环」出队；远环的候选带引线标记。

    每环六个方位（右、左、上、下、右上、左上），四环分别是 贴圆 / +20 / +38 / +58。

    为什么需要远环：东京 4 个节点挤在 40×30 像素里，近环的六个位置会被
    「震中 + 两个受伤节点」占满，剩下的节点要么丢标签，要么压在别人身上
    （2011 东北第一版就是这样：信越化学、瑞萨电子、日产、丰田糊成一团）。
    退到远环再拉一条细引线，六个名字就都能读——代价是从「紧贴」变成
    「指过去」，而这正是密集区唯一可行的画法。四环是实测出来的：三环时
    「胜高」仍被丢掉，四环才把它放出去。

    近环优先是刻意的：绝大多数案例节点是散的，那些案例整张图不该出现引线。
    """
    slots: list[tuple[float, float, str, bool]] = []
    for gap, lead in ((6.0, False), (20.0, True), (38.0, True), (58.0, True)):
        d = r + gap
        diag = d * 0.72
        slots.extend(
            [
                (x + d, y + 4, "start", lead),
                (x - d, y + 4, "end", lead),
                (x, y - d - 2, "middle", lead),
                (x, y + d + 8, "middle", lead),
                (x + diag, y - diag + 4, "start", lead),
                (x - diag, y - diag + 4, "end", lead),
            ]
        )
    return slots


def _cluster_angles(
    items: Sequence[dict[str, Any]],
    radius: float = 34.0,
    min_size: int = 4,
    radii: Sequence[float] = (62.0, 82.0, 104.0),
) -> dict[str, list[tuple[float, float, str, bool]]]:
    """密集簇的标签按**方位角均分**外推到环上（spiderfy）。

    为什么环还不够：2011 东北那张，日本簇有 7 个点（东京 4 个、横滨、丰田市、
    常陆那珂）挤在 27×39 像素里，投影加斥力后约 60×60。7 个标签平均宽 60px，
    不管试多少个环，只要方位是「就近挑一个」，第三个之后必然互相撞——因为
    可用面积就那么大。四环实测只多放出一个「胜高」，其余仍在压。

    按角度均分是另一条路：n 个点占满 360°，相邻标签始终隔着 360/n 度，
    永远不会指向同一个方向。代价是引线变长，收益是**每个名字都能读**。

    只对 ``min_size`` 个以上的簇启用：三两个挨着的点用普通环就够，给它们
    拉长引线反而是噪声。
    """
    count = len(items)
    parent = list(range(count))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for i in range(count):
        for j in range(i + 1, count):
            if math.hypot(items[i]["x"] - items[j]["x"], items[i]["y"] - items[j]["y"]) < radius:
                root_i, root_j = find(i), find(j)
                if root_i != root_j:
                    parent[root_i] = root_j

    groups: dict[int, list[int]] = {}
    for index in range(count):
        groups.setdefault(find(index), []).append(index)

    out: dict[str, list[tuple[float, float, str, bool]]] = {}
    for members in groups.values():
        if len(members) < min_size:
            continue
        cx = sum(items[i]["x"] for i in members) / len(members)
        cy = sum(items[i]["y"] for i in members) / len(members)
        # 先按**当前方位**排序再均分：扇出后相邻标签仍是原来相邻的那两个，
        # 引线不会互相交叉成蜘蛛网。
        members.sort(key=lambda i: math.atan2(items[i]["y"] - cy, items[i]["x"] - cx))
        span = len(members)
        for slot, index in enumerate(members):
            angle = -math.pi / 2 + 2 * math.pi * slot / span
            cos = math.cos(angle)
            anchor = "start" if cos > 0.2 else ("end" if cos < -0.2 else "middle")
            out[items[index]["id"]] = [
                (cx + cos * dist, cy + math.sin(angle) * dist + 4, anchor, True)
                for dist in radii
            ]
    return out


def _place_labels(
    items: Sequence[dict[str, Any]],
    circles: Sequence[tuple[str, float, float, float]] = (),
    width: int = WIDTH,
    height: int = HEIGHT,
    soft_ids: set[str] | None = None,
    preferred: dict[str, list[tuple[float, float, str, bool]]] | None = None,
) -> list[dict[str, Any]]:
    """贪心放标签：按优先级降序，先放的优先占位，放不下的跳过。

    十几个节点里有八个挤在湾区/东京，全画标签会糊成一片。跳过的节点仍可
    悬停查看（SVG ``<title>``），并在图例里说明——**少画不等于丢数据**。

    站点与节点**同池竞争**：埃及（开罗）与苏伊士运河只差 1.3°，分两轮放会
    各自按「优先往右」而叠在一起（这就是红海卡第一版的样子：「埃及苏伊士运河」
    连成一个词）。放进同一轮，后放的那个会自然改到左侧。

    同时避让**别的节点的圆**：只避让其他标签，会让「苹果」四个字横穿英伟达
    的圆点——图上看起来像苹果在英伟达里面。自己那个圆不算障碍，否则所有标签
    都放不出去。
    """
    taken: list[tuple[float, float, float, float]] = []
    placed: list[dict[str, Any]] = []
    spiders = preferred or {}
    for item in sorted(items, key=lambda entry: -entry["priority"]):
        text = item["text"]
        x, y, r = item["x"], item["y"], item["r"]
        spider_slots = spiders.get(item.get("id"), [])
        for lx, ly, anchor, lead in list(spider_slots) + _label_slots(x, y, r, text):
            size = float(item.get("size", 11.5))
            # 扇出的标签缩一档：这是密集簇，字号是唯一还能省的维度，
            # 而 10.5 与 11.5 在屏幕上的差别远小于「两个字叠在一起」。
            if spider_slots:
                size = min(size, 10.5)
            # 中文字宽约等于字号；按 0.95 估会窄 5%，密集区相邻标签会贴在一起
            char_w = size * 1.02
            box_w = len(text) * char_w
            left = lx - box_w if anchor == "end" else lx - (box_w / 2 if anchor == "middle" else 0)
            if ly - size < 2 or ly + 3 > height - 2:
                continue
            # 横向越界不直接否决，而是把文字框推回画布内：靠边的节点（「那珂工厂」
            # 在最东端、lon 140°）否则会一个方位都放不下，标签凭空消失，读者会
            # 以为那个菱形没有名字。推回后文字仍指向同一个点，只是不再居中。
            left = min(max(left, 2.0), width - 2.0 - box_w)
            box = (left, ly - size, left + box_w, ly + 3)
            if any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in taken):
                continue
            hits_circle = False
            for other_id, ox, oy, orad in circles:
                if other_id == item.get("id"):
                    continue
                # 「软障碍」：没受损的节点圆可以被文字压住。它们只是背景，
                # 而文字有描边，压在灰圆上仍然读得清；硬障碍（震中、有数字的
                # 受损节点）不许压，因为文字会盖掉那个数字。
                if soft_ids and other_id in soft_ids:
                    continue
                if box[0] < ox + orad and box[2] > ox - orad and box[1] < oy + orad and box[3] > oy - orad:
                    hits_circle = True
                    break
            if hits_circle:
                continue
            taken.append(box)
            drawn_x = left if anchor == "start" else (left + box_w if anchor == "end" else left + box_w / 2)
            placed.append({**item, "lx": drawn_x, "ly": ly, "anchor": anchor, "lead": lead})
            break
    return placed


def render_html(scene: GeoScene, height: int = 600) -> str:
    """把 ``GeoScene`` 渲染成自包含 HTML（无外部资源）。"""
    if not scene.frames:
        return f'<div style="padding:24px;color:{TEXT};background:{BG}">没有可显示的地理数据。</div>'

    first = scene.frames[0]
    project, bounds = _projector(
        [(node.lat, node.lon) for node in first.nodes]
        + [(site.lat, site.lon) for site in scene.sites]
        + [point for route in scene.routes for point in route.points]
    )

    nodes = list(first.nodes)
    raw_xy = [project(node.lat, node.lon) for node in nodes]
    site_xy = [project(site.lat, site.lon) for site in scene.sites]
    # 站点与节点**同一个斥力池**，但站点固定不动：它是地理事实（震源在
    # 38.3°N 142.4°E），节点是决策主体（可代表，挪几像素无妨）。
    # 分两池算会让「瑞萨电子」的圆正好盖住「三陆冲震源」的菱形。
    pool = raw_xy + site_xy
    pool_radii = [node.radius for node in nodes] + [8.0] * len(scene.sites)
    spread = _spread(pool, pool_radii, fixed=frozenset(range(len(nodes), len(pool))))
    xy = spread[: len(nodes)]
    pos = {node.id: xy[index] for index, node in enumerate(nodes)}
    site_pos = {
        site.id: spread[len(nodes) + index] for index, site in enumerate(scene.sites)
    }
    route_xy = [[project(lat, lon) for lat, lon in route.points] for route in scene.routes]

    lat0, lat1, lon0, lon1, _cut = bounds
    lat_ticks, lon_ticks = _graticule(lat0, lat1, lon0, lon1)

    parts: list[str] = []
    parts.append(f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" width="100%" style="display:block;background:{BG}">')
    parts.append("<defs>")
    parts.append(
        '<marker id="routeHead" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" '
        'markerHeight="6" orient="auto-start-reverse">'
        f'<path d="M2 1L8 5L2 9" fill="none" stroke="{DAMAGE_LOW}" stroke-width="1.4" '
        'stroke-linecap="round" stroke-linejoin="round"/></marker>'
    )
    parts.append("</defs>")

    # 经纬网
    for lat in lat_ticks:
        if lat < lat0 - 1 or lat > lat1 + 1:
            continue
        _, y = project(lat, lon0)
        parts.append(f'<line x1="{PAD * 0.4:.0f}" y1="{y:.1f}" x2="{WIDTH - PAD * 0.4:.0f}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.6"/>')
        parts.append(f'<text x="6" y="{y - 3:.1f}" fill="{MUTED}" font-size="10">{_fmt_lat(lat)}</text>')
    for lon in lon_ticks:
        if lon < lon0 - 1 or lon > lon1 + 1:
            continue
        x, _ = project(lat0, lon)
        parts.append(f'<line x1="{x:.1f}" y1="{PAD * 0.5:.0f}" x2="{x:.1f}" y2="{HEIGHT - PAD * 0.6:.0f}" stroke="{GRID}" stroke-width="0.6"/>')
        parts.append(
            f'<text x="{x + 3:.1f}" y="{HEIGHT - 8}" fill="{MUTED}" font-size="10">'
            f"{_fmt_lon(((lon + 180) % 360) - 180)}</text>"
        )

    # 航线（静态，不随帧变）
    route_boxes: list[tuple[float, float, float, float]] = []
    for route, points in zip(scene.routes, route_xy):
        if len(points) < 2:
            continue
        path = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in points)
        parts.append(
            f'<path d="{path}" fill="none" stroke="{DAMAGE_LOW}" stroke-opacity="0.45" '
            'stroke-width="1.6" stroke-dasharray="5 4" marker-end="url(#routeHead)"/>'
        )
        if route.label:
            # 标签放在**第一段**的中点，而不是整条航线的中点：折线的中点常常落在
            # 海上空白处，或者正好压住某个站点名（红海卡就是这样，「亚欧主航线」
            # 与「苏伊士运河」叠在一起）。第一段永远从起点出发，靠近读者正在看的
            # 那一端。
            (x1, y1), (x2, y2) = points[0], points[1]
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            box_w = len(route.label) * 10 * 1.02
            # 多条航线常常共享同一个起点（霍尔木兹卡的「原油」与「LNG」都从
            # 波斯湾到东亚，第一段中点几乎重合），硬画会叠成一个词。这里逐条
            # 向上让位，撞到已放的框就再上移 14px——比引入完整避让系统便宜得多，
            # 而航线标签本来就不多。
            ty = my - 8.0
            for _ in range(6):
                box = (mx - box_w / 2, ty - 10, mx + box_w / 2, ty + 3)
                if not any(
                    not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3])
                    for b in route_boxes
                ):
                    break
                ty -= 14.0
            route_boxes.append((mx - box_w / 2, ty - 10, mx + box_w / 2, ty + 3))
            parts.append(
                f'<text x="{mx:.1f}" y="{ty:.1f}" fill="{DAMAGE_LOW}" font-size="10" '
                f'text-anchor="middle" paint-order="stroke" stroke="{BG}" stroke-width="3">'
                f"{_esc(route.label)}</text>"
            )

    # 站点（菱形）
    for site in scene.sites:
        x, y = site_pos[site.id]
        caption, color = geo_points.SITE_KINDS.get(site.kind, geo_points.SITE_KINDS["chokepoint"])
        parts.append(
            f'<g><title>{_esc(site.label)}（{_esc(caption)}）</title>'
            f'<path d="M {x:.1f} {y - 7:.1f} L {x + 7:.1f} {y:.1f} L {x:.1f} {y + 7:.1f} '
            f'L {x - 7:.1f} {y:.1f} Z" fill="none" stroke="{color}" stroke-width="1.5"/></g>'
        )

    # 关系弧线（静态）
    for index, edge in enumerate(scene.edges):
        (x1, y1), (x2, y2) = pos[edge.source], pos[edge.target]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        bend = 0.12 * length if index % 2 == 0 else -0.12 * length
        cx, cy = mx - dy / length * bend, my + dx / length * bend
        color = "#FF6B6B" if edge.type == "sanction" else GAIN
        parts.append(
            f'<path d="M {x1:.1f} {y1:.1f} Q {cx:.1f} {cy:.1f} {x2:.1f} {y2:.1f}" fill="none" '
            f'stroke="{color}" stroke-opacity="0.35" stroke-width="1.2"/>'
        )

    # 节点（逐帧切换）
    # 默认停在**最后一帧**：打开面板的人想看的是「打完了是什么样」，而不是
    # 一张所有节点都灰色的底图。想看过程按播放或拖滑块。
    last_step = scene.frames[-1].step
    for frame in scene.frames:
        visible = ' style=""' if frame.step == last_step else ' style="display:none"'
        parts.append(f'<g class="gframe" data-step="{frame.step}"{visible}>')
        for node in frame.nodes:
            x, y = pos[node.id]
            r = node.radius
            is_epi = node.id == scene.epicenter
            fill = GAIN if node.gain > 0.5 else (EPICENTER if is_epi else _damage_color(node.damage))
            stroke = "#FFFFFF" if is_epi else _mix(fill, "#FFFFFF", 0.25)
            ring = ' stroke-width="2.4"' if is_epi else ' stroke-width="1.2"'
            if is_epi:
                title = f"{node.label}｜⚡ 冲击触发源（不计入受害；反噬见独立回流/卫星账）"
            else:
                title = f"{node.label}｜受损 {node.damage:.1f}%"
            if node.gain > 0.05:
                title += f"｜承接 +{node.gain:.1f}%"
            parts.append(
                f'<g><title>{_esc(title)}</title>'
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{fill}" fill-opacity="0.92" '
                f'stroke="{stroke}"{ring}/>'
            )
            if is_epi:
                parts.append(
                    f'<path d="M {x:.1f} {y - r - 7:.1f} l 2.6 5.4 6 .8 -4.4 4.2 1.1 6 -5.3 -2.9 '
                    f'-5.3 2.9 1.1 -6 -4.4 -4.2 6 -.8 Z" fill="{EPICENTER}" opacity="0.95"/>'
                )
                parts.append(
                    f'<text x="{x:.1f}" y="{y + 3.5:.1f}" fill="#0D1117" font-size="9.5" '
                    f'text-anchor="middle" font-weight="700">源</text>'
                )
            elif node.damage >= 0.05:
                parts.append(
                    f'<text x="{x:.1f}" y="{y + 3.5:.1f}" fill="#0D1117" font-size="9.5" '
                    f'text-anchor="middle" font-weight="600">{node.damage:.0f}</text>'
                )
            parts.append("</g>")
        parts.append("</g>")

    # 标签：位置固定，数值随帧变化——标签框只算一次，避免每帧跳动
    # 优先级取**末帧**的受损程度：帧 0 全部为零，用它会退化成「除震中人人平等」，
    # 于是贪心顺序由字典序决定，「谁先占位」变成随机——2021 芯片那张的
    # 「苹果 34」就是被压掉的那个。
    final_by_id = {node.id: node for node in scene.frames[-1].nodes}
    label_items: list[dict[str, Any]] = [
        {
            "id": node.id,
            "text": node.label,
            "x": pos[node.id][0],
            "y": pos[node.id][1],
            "r": node.radius,
            "priority": _priority(final_by_id.get(node.id, node), scene),
            "color": TEXT,
            "size": 11.5,
        }
        for node in first.nodes
    ]
    for site in scene.sites:
        site_x, site_y = site_pos[site.id]
        _caption, site_color = geo_points.SITE_KINDS.get(
            site.kind, geo_points.SITE_KINDS["chokepoint"]
        )
        label_items.append(
            {
                "id": site.id,
                "text": site.label,
                "x": site_x,
                "y": site_y,
                "r": 8.0,
                # 站点排在「有受损的节点」之后、「没受损的节点」之前：冲击点
                # 比未受损的背景国家重要，但不该挤掉震中与重伤节点。
                "priority": 500.0,
                "color": site_color,
                "size": 10.5,
            }
        )
    obstacles = [(node.id, pos[node.id][0], pos[node.id][1], node.radius) for node in first.nodes]
    obstacles += [(site.id, site_pos[site.id][0], site_pos[site.id][1], 9.0) for site in scene.sites]
    # 未受损的节点圆算软障碍：密集城市（东京 4 个、湾区 8 个）里如果连灰圆都不许压，
    # 大半标签会被直接丢掉，读者看到的是「一个点，没有名字」。
    soft = {node.id for node in first.nodes if node.damage < 5.0}
    spiders = _cluster_angles(label_items)
    for item in _place_labels(label_items, obstacles, soft_ids=soft, preferred=spiders):
        if item.get("lead"):
            # 远环标签拉一条细引线回自己的点。没有线，读者无法判断「丰田」两个字
            # 指的是上方那个圆还是下方那个圆——密集区里这就是全部意义。
            ax, ay = item["x"], item["y"]
            tx = item["lx"]
            ty = item["ly"] - 4
            if item["anchor"] == "middle":
                ty = item["ly"] + (3.0 if item["ly"] < ay else -9.0)
            dx, dy = tx - ax, ty - ay
            span = math.hypot(dx, dy) or 1.0
            start_r = (item["r"] or 8.0) + 2.0
            parts.append(
                f'<line x1="{ax + dx / span * start_r:.1f}" y1="{ay + dy / span * start_r:.1f}" '
                f'x2="{tx:.1f}" y2="{ty:.1f}" stroke="{MUTED}" stroke-opacity="0.55" '
                'stroke-width="0.8"/>'
            )
        parts.append(
            f'<text x="{item["lx"]:.1f}" y="{item["ly"]:.1f}" fill="{item["color"]}" '
            f'font-size="{item["size"]}" text-anchor="{item["anchor"]}" '
            f'paint-order="stroke" stroke="{BG}" stroke-width="3">{_esc(item["text"])}</text>'
        )

    parts.append(
        f'<text x="{WIDTH - 12}" y="20" fill="{MUTED}" font-size="10" text-anchor="end">'
        "示意投影 · 不画国界 · 非制图精度</text>"
    )
    parts.append("</svg>")
    svg = "".join(parts)

    frames_json = json.dumps(
        [
            {
                "step": frame.step,
                "days": frame.days,
                "caption": _frame_caption(frame, scene),
            }
            for frame in scene.frames
        ],
        ensure_ascii=False,
    )

    unmapped = ""
    if scene.unmapped:
        unmapped = (
            f'<div style="color:{MUTED};font-size:12px;margin-top:6px">'
            f"未定位 {len(scene.unmapped)} 个节点（无经纬度，未上图）：{_esc('、'.join(scene.unmapped))}</div>"
        )
    broken = ""
    if scene.broken_routes:
        broken = (
            f'<div style="color:{DAMAGE_HIGH};font-size:12px;margin-top:4px">'
            f"航线数据有问题：{_esc('；'.join(scene.broken_routes))}</div>"
        )

    return f"""<div style="background:{BG};color:{TEXT};font-family:-apple-system,'Segoe UI',sans-serif;padding:10px 12px;border-radius:10px">
<div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin-bottom:6px">
<div style="font-size:15px;font-weight:600">{_esc(scene.title)}</div>
<div style="font-size:12px;color:{MUTED}">{_esc(scene.subtitle)}</div>
</div>
{svg}
<div style="display:flex;align-items:center;gap:10px;margin-top:8px">
<button id="playBtn" style="background:{PANEL};color:{TEXT};border:1px solid #2C3542;border-radius:6px;padding:5px 12px;font-size:12px;cursor:pointer">播放</button>
<input id="stepSlider" type="range" min="0" max="{max(len(scene.frames) - 1, 0)}" value="{max(len(scene.frames) - 1, 0)}" step="1" style="flex:1;accent-color:#378ADD">
<span id="stepText" style="font-size:12px;color:{TEXT};min-width:210px;text-align:right"></span>
</div>
<div style="display:flex;gap:16px;font-size:11px;color:{MUTED};margin-top:6px;flex-wrap:wrap">
<span><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:{EPICENTER};margin-right:4px"></span>震中</span>
<span><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:{DAMAGE_HIGH};margin-right:4px"></span>受损（圆内数字 = 折损 %）</span>
<span><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:{GAIN};margin-right:4px"></span>承接转单</span>
<span><span style="display:inline-block;width:8px;height:8px;transform:rotate(45deg);border:1.5px solid {DAMAGE_LOW};margin-right:4px"></span>海峡/运河/工厂</span>
</div>
{unmapped}{broken}
</div>
<script>
const FRAMES = {frames_json};
const groups = Array.from(document.querySelectorAll('.gframe'));
const slider = document.getElementById('stepSlider');
const btn = document.getElementById('playBtn');
const text = document.getElementById('stepText');
let timer = null;
function show(i) {{
  groups.forEach(g => {{ g.style.display = (Number(g.dataset.step) === i) ? '' : 'none'; }});
  const f = FRAMES[i];
  text.textContent = f.caption;
  slider.value = i;
}}
function stop() {{
  if (timer) {{ clearInterval(timer); timer = null; }}
  btn.textContent = '播放';
}}
function play() {{
  if (timer) return;
  btn.textContent = '暂停';
  timer = setInterval(() => {{
    const next = (Number(slider.value) + 1) % FRAMES.length;
    show(next);
    if (next === FRAMES.length - 1) stop();
  }}, 800);
}}
slider.addEventListener('input', e => {{ stop(); show(Number(e.target.value)); }});
btn.addEventListener('click', () => {{ timer ? stop() : play(); }});
show(FRAMES.length - 1);
</script>"""


def _priority(node: GeoNode, scene: GeoScene) -> float:
    """标签优先级：震中 > 受损 > 承接 > 其余。"""
    if node.id == scene.epicenter:
        return 1000.0
    return max(node.damage, node.gain)


def _frame_caption(frame: GeoFrame, scene: GeoScene) -> str:
    if frame.step == 0:
        return "冲击前 · 全部节点未受损"
    affected = [node for node in frame.nodes if node.id != scene.epicenter and node.damage >= 0.05]
    hit = len(affected)
    worst = max(affected, key=lambda node: node.damage, default=None)
    head = f"第 {frame.step} 步 · 累计 {frame.days} 天 · 受波及 {hit} 个（不含冲击源）"
    if worst and worst.damage >= 0.05:
        head += f" · 最重 {worst.label} {worst.damage:.0f}%"
    return head


def scenes_from_cards(cards: Iterable[Any], profile_of=None, seed: int = 7) -> list[tuple[str, GeoScene]]:
    """给一批卡片批量出场景（导出用）。"""
    from . import cards as card_store
    from . import profiles as profile_store

    out: list[tuple[str, GeoScene]] = []
    for card in cards:
        # 按 ``profile_key`` 查档案表。``Card`` 上没有 ``profile`` 属性——早先这里
        # 直接读 ``card.profile``，因为没有任何调用方所以一直没炸。
        profile = profile_store.get(card.profile_key) if profile_of is None else profile_of(card)
        data = card_store.as_sandbox_data(card, profile)
        scene = build_scene(
            data,
            profile,
            shock=card.epicenter,
            steps=card.steps,
            seed=seed,
            step_days=card.step_days,
            title=card.label,
        )
        out.append((card.key, scene))
    return out
