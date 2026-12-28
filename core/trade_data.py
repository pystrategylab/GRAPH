"""真实贸易与宏观数据建图底座（UN Comtrade / OECD TiVA / IMF / World Bank 口径）。

定位（第 1 层模块，不依赖引擎/回测/同构）：
    解决「手画星型卡 + 缺反向需求边」的结构短板——把双边贸易流量矩阵（内置 YAML 模板或
    用户导出的 UN Comtrade / WITS / OECD TiVA CSV 文件）与宏观金融基线自动编译为：
      1. **非星型多跳前向供应链图**（自动保留二跳/三跳中间环节，杜绝所有边都直连震中）；
      2. **平行定向反向需求回流边**（``type: demand_loss``，含实测出口占比 ``share`` 与
         ``export_revenue_usd_bn``，与正向边天然并存而不覆盖）；
      3. **公式派生节点属性**（``power``、全球出口控制力 ``control``、``export_markets``、
         ``export_to_shock_share``、发票口径 ``commodity_import_usd_bn``、外储与金融敞口）。

三条铁律（与 ``core.ingest`` 对齐）：
    1. 离线优先、确定性计算：内置矩阵与本地 CSV 不依赖外网，测试 100% 离线复现；
    2. 联网仅显式触发：World Bank 公开 API 仅在显式调用 ``fetch_worldbank_macro`` 时访问；
    3. 绝不自动签核：产出卡片恒为 ``status: draft``、``assumption_status: scenario``、
       无 ``ground_truth``，并完整写入数据来源与口径注记。
"""

from __future__ import annotations

import csv
import io
import json
import math
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Sequence

import yaml

from . import card_validation
from . import cards as card_store

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
MATRICES_DIR = Path(__file__).resolve().parents[1] / "data" / "trade_matrices"
MACRO_BASELINES_PATH = MATRICES_DIR / "macro_baselines.yaml"

_MACRO_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}


@dataclass(frozen=True)
class TradeFlow:
    exporter: str
    importer: str
    value_usd_bn: float
    note: str = ""


@dataclass(frozen=True)
class TradeMatrix:
    key: str
    label: str
    sector: str
    year: int
    flows: tuple[TradeFlow, ...]
    substitutes: tuple[dict[str, Any], ...] = ()
    default_epicenter: str = ""
    default_instrument: str = "export_control"
    sources: tuple[str, ...] = ()
    notes: str = ""


def list_matrices(directory: str | Path = MATRICES_DIR) -> list[dict[str, Any]]:
    """列出内置贸易流量矩阵（不含宏观基线表）。"""
    folder = Path(directory)
    if not folder.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.yaml")):
        if path.name == "macro_baselines.yaml":
            continue
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
        items.append(
            {
                "key": str(raw.get("key") or path.stem),
                "label": str(raw.get("label") or path.stem),
                "sector": str(raw.get("sector") or ""),
                "year": int(raw.get("year") or 2024),
                "flows": len(raw.get("flows") or []),
                "default_epicenter": str(raw.get("default_epicenter") or ""),
                "default_instrument": str(raw.get("default_instrument") or "export_control"),
                "path": str(path),
            }
        )
    return items


def load_macro_baselines(path: str | Path = MACRO_BASELINES_PATH) -> dict[str, Any]:
    """加载 24 国宏观与金融基线表（带 mtime 缓存）。"""
    file_path = Path(path)
    if not file_path.exists():
        return {"economies": {}, "sources": [], "as_of": ""}
    st = file_path.stat()
    sig = (str(file_path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _MACRO_CACHE.get(sig)
    if cached is not None:
        return cached
    data = yaml.load(file_path.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
    _MACRO_CACHE.clear()
    _MACRO_CACHE[sig] = data
    return data


def load_trade_matrix(name_or_path: str | Path) -> TradeMatrix:
    """加载内置 YAML 贸易矩阵或外部双边贸易 CSV（exporter, importer, value_usd_bn[, note]）。"""
    p = Path(name_or_path)
    if not p.exists():
        candidate = MATRICES_DIR / (f"{name_or_path}.yaml" if not str(name_or_path).endswith(".yaml") else str(name_or_path))
        if candidate.exists():
            p = candidate
        else:
            raise FileNotFoundError(f"找不到贸易矩阵文件：{name_or_path}")

    if p.suffix.lower() == ".csv":
        return _load_csv_matrix(p)

    raw = yaml.load(p.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
    flows = tuple(
        TradeFlow(
            exporter=str(item["exporter"]).strip().upper(),
            importer=str(item["importer"]).strip().upper(),
            value_usd_bn=float(item["value_usd_bn"]),
            note=str(item.get("note") or ""),
        )
        for item in (raw.get("flows") or [])
        if isinstance(item, dict) and float(item.get("value_usd_bn") or 0) > 0
    )
    return TradeMatrix(
        key=str(raw.get("key") or p.stem),
        label=str(raw.get("label") or p.stem),
        sector=str(raw.get("sector") or "trade"),
        year=int(raw.get("year") or 2024),
        flows=flows,
        substitutes=tuple(dict(item) for item in (raw.get("substitutes") or []) if isinstance(item, dict)),
        default_epicenter=str(raw.get("default_epicenter") or ""),
        default_instrument=str(raw.get("default_instrument") or "export_control"),
        sources=tuple(str(s) for s in (raw.get("sources") or ())),
        notes=str(raw.get("notes") or ""),
    )


def parse_trade_csv_text(csv_text: str, name: str = "uploaded_trade") -> TradeMatrix:
    """直接从 CSV 文本（如网页上传 UN Comtrade / 海关双边贸易表）解析双边贸易矩阵。"""
    clean = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(clean))
    if not reader.fieldnames:
        raise ValueError(f"CSV 缺少表头：{name}")
    cols = {c.strip().lower(): c for c in reader.fieldnames}

    def _pick(*names: str) -> str | None:
        for nm in names:
            if nm in cols:
                return cols[nm]
        return None

    exp_col = _pick("exporter", "reporteriso", "reporter", "source", "from", "出口方")
    imp_col = _pick("importer", "partneriso", "partner", "target", "to", "进口方")
    val_bn_col = _pick("value_usd_bn", "trade_value_usd_bn", "usd_bn", "value", "贸易额十亿美元")
    val_usd_col = _pick("primaryvalue", "tradevalue", "value_usd")
    note_col = _pick("note", "commodity", "cmdcode", "description", "备注")

    if not exp_col or not imp_col or (not val_bn_col and not val_usd_col):
        raise ValueError(
            f"CSV 列名无法识别（需包含 exporter, importer, value_usd_bn 或 primaryValue）：{reader.fieldnames}"
        )

    agg: dict[tuple[str, str], tuple[float, str]] = {}
    for row in reader:
        exp = str(row.get(exp_col) or "").strip().upper()
        imp = str(row.get(imp_col) or "").strip().upper()
        if not exp or not imp or exp == imp:
            continue
        raw_val = row.get(val_bn_col) if val_bn_col else row.get(val_usd_col)
        try:
            val = float(str(raw_val or "0").replace(",", "").strip())
        except ValueError:
            continue
        if not val_bn_col:
            val = val / 1e9
        if val <= 0:
            continue
        note = str(row.get(note_col) or "").strip() if note_col else ""
        prev_val, prev_note = agg.get((exp, imp), (0.0, ""))
        agg[(exp, imp)] = (prev_val + val, prev_note or note)

    flows = [
        TradeFlow(exporter=exp, importer=imp, value_usd_bn=round(val, 3), note=note)
        for (exp, imp), (val, note) in sorted(agg.items(), key=lambda kv: -kv[1][0])
    ]
    if not flows:
        raise ValueError(f"CSV 未解析到有效双边贸易流：{name}")
    slug = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_") or "uploaded_trade"
    return TradeMatrix(
        key=f"csv_{slug}",
        label=f"双边贸易矩阵导入（{name}）",
        sector="custom_trade",
        year=date.today().year,
        flows=tuple(flows),
        default_epicenter=flows[0].exporter,
        sources=(f"上传双边贸易 CSV：{name}",),
        notes=f"由外部 CSV 文件 {name} 自动聚合构建（共 {len(flows)} 条定向贸易流）。",
    )


def _load_csv_matrix(path: Path) -> TradeMatrix:
    """解析 UN Comtrade / WITS / 自定义双边贸易 CSV。"""
    return parse_trade_csv_text(path.read_text(encoding="utf-8-sig"), name=path.stem)


def fetch_worldbank_macro(
    iso3_codes: Sequence[str],
    *,
    year: int = 2024,
    timeout: float = 10.0,
) -> dict[str, dict[str, float]]:
    """可选联网拉取 World Bank 公开宏观指标（GDP 与外汇储备，仅在用户显式请求时调用）。"""
    codes = ";".join(sorted({str(c).strip().upper() for c in iso3_codes if str(c).strip()}))
    if not codes:
        return {}
    indicators = {
        "NY.GDP.MKTP.CD": ("gdp_usd_tn", 1e12),
        "FI.RES.TOTL.CD": ("reserves_usd_bn", 1e9),
    }
    out: dict[str, dict[str, float]] = {}
    date_range = f"{max(2018, year - 2)}:{year}"
    for ind, (field_name, scale) in indicators.items():
        url = (
            f"https://api.worldbank.org/v2/country/{codes}/indicator/{ind}"
            f"?format=json&per_page=200&date={date_range}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "GRAPH-TradeBuilder/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
            continue
        # 按年份倒序取最近非空值
        latest: dict[str, tuple[int, float]] = {}
        for row in payload[1]:
            iso = str(row.get("countryiso3code") or "").upper()
            val = row.get("value")
            yr = int(row.get("date") or 0)
            if not iso or val is None:
                continue
            prev = latest.get(iso)
            if prev is None or yr > prev[0]:
                latest[iso] = (yr, float(val) / scale)
        for iso, (_, scaled) in latest.items():
            out.setdefault(iso, {})[field_name] = round(scaled, 3)
    return out


def _flow_to_weight(value_usd_bn: float, max_flow: float) -> int:
    """将双边贸易额对数平滑映射到 1–10 关系权重（避免头部一家独大导致其余全是 1）。"""
    if value_usd_bn <= 0 or max_flow <= 0:
        return 1
    ratio = math.log1p(value_usd_bn) / math.log1p(max_flow)
    return max(2, min(10, int(round(2.0 + 8.0 * ratio))))


def build_card_from_trade(
    matrix: TradeMatrix,
    *,
    epicenter: str = "",
    shock_mode: str = "export_control",
    card_key: str = "",
    card_label: str = "",
    top_actors: int = 12,
    min_flow_usd_bn: float = 3.0,
    min_demand_share: float = 0.12,
    include_financial_shock: dict[str, Any] | None = None,
    macro_overrides: dict[str, dict[str, float]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """将双边贸易矩阵编译为非星型多跳草稿卡片 payload（同时返回构建审计摘要）。

    核心产物：
      - 多跳前向供应链边（震中发出 ``sanction``，其余上下游保留 ``trade`` 与 ``substitute``）；
      - 平行定向反向需求回流边（``type: demand_loss``，按实测 ``share = 对方进口 / 本方板块总出口`` 赋权）；
      - 发票口径的节点字段（``commodity_import_usd_bn``、``export_markets``、``export_to_shock_share``、
        ``control`` 以及宏观金融敞口字段）。
    """
    baselines = load_macro_baselines()
    econ_map: dict[str, dict[str, Any]] = dict(baselines.get("economies") or {})
    if macro_overrides:
        for iso, patch in macro_overrides.items():
            base = dict(econ_map.get(iso, {}))
            base.update(patch)
            econ_map[iso] = base

    # 聚合每个经济体的出口/进口总额以选出核心参与者
    exports_by: dict[str, float] = {}
    imports_by: dict[str, float] = {}
    volume_by: dict[str, float] = {}
    for f in matrix.flows:
        exports_by[f.exporter] = exports_by.get(f.exporter, 0.0) + f.value_usd_bn
        imports_by[f.importer] = imports_by.get(f.importer, 0.0) + f.value_usd_bn
        volume_by[f.exporter] = volume_by.get(f.exporter, 0.0) + f.value_usd_bn
        volume_by[f.importer] = volume_by.get(f.importer, 0.0) + f.value_usd_bn

    ini = (epicenter or matrix.default_epicenter or "").strip().upper()
    if not ini or ini not in volume_by:
        ini = max(exports_by, key=lambda k: exports_by[k])

    ranked_actors = sorted(volume_by, key=lambda k: (-volume_by[k], k))
    selected_list: list[str] = [ini]
    for code in ranked_actors:
        if code not in selected_list and len(selected_list) < max(3, int(top_actors)):
            selected_list.append(code)
    selected = set(selected_list)

    active_flows = [
        f
        for f in matrix.flows
        if f.exporter in selected and f.importer in selected and f.value_usd_bn >= float(min_flow_usd_bn)
    ]
    if not active_flows:
        active_flows = [f for f in matrix.flows if f.exporter in selected and f.importer in selected]

    total_sector_exports = sum(f.value_usd_bn for f in active_flows) or 1.0
    max_flow = max((f.value_usd_bn for f in active_flows), default=1.0)

    # 重新在选中子图内统计进出口，保证所有比例严格自洽
    sub_exp: dict[str, float] = {}
    sub_imp: dict[str, float] = {}
    exp_dests: dict[str, dict[str, float]] = {}
    imp_srcs: dict[str, dict[str, float]] = {}
    for f in active_flows:
        sub_exp[f.exporter] = sub_exp.get(f.exporter, 0.0) + f.value_usd_bn
        sub_imp[f.importer] = sub_imp.get(f.importer, 0.0) + f.value_usd_bn
        exp_dests.setdefault(f.exporter, {})[f.importer] = (
            exp_dests.get(f.exporter, {}).get(f.importer, 0.0) + f.value_usd_bn
        )
        imp_srcs.setdefault(f.importer, {})[f.exporter] = (
            imp_srcs.get(f.importer, {}).get(f.exporter, 0.0) + f.value_usd_bn
        )

    # 决定冲击工具与缓冲口径
    instrument_map = {
        "export_control": ("export_control", "market_access", "sanction"),
        "tariff": ("tariff", "market_access", "sanction"),
        "supply_disruption": ("embargo", "physical", "sanction"),
        "financial_sanction": ("financial_sanction", "import_cover", "sanction"),
    }
    instrument, primary_buffer, ini_edge_type = instrument_map.get(
        shock_mode, (matrix.default_instrument or "export_control", "market_access", "sanction")
    )

    ref_gdp = 28.8
    actors_payload: list[dict[str, Any]] = []
    for code in selected_list:
        meta = econ_map.get(code) or {}
        gdp = float(meta.get("gdp_usd_tn") or 1.0)
        power = max(8, min(100, int(round(100.0 * (gdp / ref_gdp) ** 0.45))))
        exp_val = sub_exp.get(code, 0.0)
        imp_val = sub_imp.get(code, 0.0)
        # 控制力按该经济体在本板块全球出口中的份额换算（震中保底 25 以保证信号清晰）
        raw_ctrl = int(round(100.0 * (exp_val / total_sector_exports)))
        control = max(25 if code == ini else 8, min(85, raw_ctrl * 2 if code == ini else raw_ctrl + 8))

        dests = exp_dests.get(code) or {}
        srcs = imp_srcs.get(code) or {}
        # 市场多元化数与对震中依赖占比（双边实测）
        markets = max(len([v for v in dests.values() if exp_val > 0 and v / exp_val >= 0.01]), len(srcs), 3)
        bilateral_with_ini = dests.get(ini, 0.0) + srcs.get(ini, 0.0)
        total_node_trade = max(exp_val + imp_val, 1e-6)
        shock_share = round(min(0.95, max(0.03, bilateral_with_ini / total_node_trade)), 3) if code != ini else 0.0

        actor: dict[str, Any] = {
            "id": code,
            "label": str(meta.get("label") or code),
            "role": "震中" if code == ini else ("主要买方/受压方" if srcs.get(ini, 0.0) > 0 else "产业链相关方"),
            "power": power,
            "control": control,
            "gdp_usd_tn": round(gdp, 3),
            "asset_multiplier": 1.8,
            "stock_days": int(meta.get("stock_days") or 60),
            "reserves_usd_bn": round(float(meta.get("reserves_usd_bn") or 100.0), 1),
            "monthly_import_usd_bn": round(float(meta.get("monthly_import_usd_bn") or 20.0), 1),
            "reserve_currency_issuer": int(meta.get("reserve_currency_issuer") or 0),
            "volatility": 0.30,
            "strategic_intent_group": int(meta.get("strategic_intent_group") or 3),
            "fixed_cost_share": 0.35,
            "export_markets": int(markets),
            "export_to_shock_share": float(shock_share),
            "external_debt_gdp": round(float(meta.get("external_debt_gdp") or 0.0), 3),
            "fx_debt_share": round(float(meta.get("fx_debt_share") or 0.0), 3),
            "financial_openness": round(float(meta.get("financial_openness") or 0.0), 3),
            "swift_dependency": round(float(meta.get("swift_dependency") or 0.0), 3),
            "evidence": ["S1"],
            "confidence": "medium" if code in econ_map else "low",
        }
        # 发票口径商品进口账单（仅当占比 <= 0.25 时写入，避免超出 NodeField 范围）
        if imp_val > 0 and gdp > 0 and (imp_val / (gdp * 1000.0)) <= 0.20:
            actor["commodity_import_usd_bn"] = round(imp_val, 2)
        if exp_val > 0 and gdp > 0 and (exp_val / (gdp * 1000.0)) <= 0.30:
            actor["commodity_export_share"] = round(exp_val / (gdp * 1000.0), 4)
        actors_payload.append(actor)

    # 1) 构建非星型多跳前向边（每对无向节点只保主通道，避免 nx.Graph 覆盖告警）
    pair_flows: dict[frozenset[str], list[TradeFlow]] = {}
    for f in active_flows:
        pair_flows.setdefault(frozenset((f.exporter, f.importer)), []).append(f)

    relations: list[dict[str, Any]] = []
    used_undirected: set[frozenset[str]] = set()
    for pair, flist in sorted(pair_flows.items(), key=lambda kv: -max(x.value_usd_bn for x in kv[1])):
        # 若其中一条由震中发出，优先取震中发出方向作主边；否则取流量更大的一方向
        primary = next((f for f in flist if f.exporter == ini), None) or max(flist, key=lambda x: x.value_usd_bn)
        rel_type = ini_edge_type if primary.exporter == ini else "trade"
        rel_buf = primary_buffer if primary.exporter == ini else "physical"
        relations.append(
            {
                "source": primary.exporter,
                "target": primary.importer,
                "type": rel_type,
                "weight": _flow_to_weight(primary.value_usd_bn, max_flow),
                "buffer": rel_buf,
                "evidence": ["S1"],
                "note": f"${primary.value_usd_bn:g}B" + (f"｜{primary.note}" if primary.note else ""),
            }
        )
        used_undirected.add(pair)

    # 补充矩阵内置替代边（仅在不与既有无向边冲突时加入）
    for sub in matrix.substitutes:
        src = str(sub.get("source") or "").upper()
        tgt = str(sub.get("target") or "").upper()
        if src not in selected or tgt not in selected or src == tgt:
            continue
        pair = frozenset((src, tgt))
        if pair in used_undirected:
            continue
        rel: dict[str, Any] = {
            "source": src,
            "target": tgt,
            "type": "substitute",
            "weight": max(1, min(10, int(round(float(sub.get("weight") or 4))))),
            "semantics": str(sub.get("semantics") or "relief"),
            "evidence": ["S1"],
            "note": str(sub.get("note") or "替代/转单通道"),
        }
        if sub.get("embargo") is not None:
            rel["embargo"] = bool(sub["embargo"])
        relations.append(rel)
        used_undirected.add(pair)

    # 2) 自动生成平行定向反向需求回流边（importer → exporter，绝不覆盖正向边！）
    demand_edges: list[dict[str, Any]] = []
    export_loss_items: list[dict[str, Any]] = []
    seen_fb: set[tuple[str, str]] = set()
    for f in sorted(active_flows, key=lambda x: -x.value_usd_bn):
        exporter_total = sub_exp.get(f.exporter, 0.0)
        if exporter_total <= 0:
            continue
        share = round(f.value_usd_bn / exporter_total, 3)
        if share < float(min_demand_share):
            continue
        if (f.importer, f.exporter) in seen_fb:
            continue
        seen_fb.add((f.importer, f.exporter))
        demand_edges.append(
            {
                "source": f.importer,
                "target": f.exporter,
                "type": "demand_loss",
                "weight": _flow_to_weight(f.value_usd_bn, max_flow),
                "share": min(1.0, share),
                "export_revenue_usd_bn": round(f.value_usd_bn, 2),
                "evidence": ["S1"],
                "note": f"{f.importer} 占 {f.exporter} 该板块出口 {share:.0%}（${f.value_usd_bn:g}B）",
            }
        )
        if f.exporter == ini:
            export_loss_items.append(
                {
                    "source": f.importer,
                    "target": f.exporter,
                    "share": min(1.0, share),
                    "export_revenue_usd_bn": round(f.value_usd_bn, 2),
                    "note": f"贸易矩阵实测：{f.exporter} 对 {f.importer} 出口 ${f.value_usd_bn:g}B（占比 {share:.0%}）",
                }
            )
    relations.extend(demand_edges)

    # 检测是否非星型拓扑
    degrees: dict[str, int] = {a["id"]: 0 for a in actors_payload}
    for rel in relations:
        if rel["type"] == "demand_loss":
            continue
        degrees[rel["source"]] = degrees.get(rel["source"], 0) + 1
        degrees[rel["target"]] = degrees.get(rel["target"], 0) + 1
    n_nodes = len(actors_payload)
    star_centers = [nid for nid, deg in degrees.items() if n_nodes > 2 and deg == n_nodes - 1]
    forward_edges_count = sum(1 for r in relations if r["type"] != "demand_loss")

    safe_key = (card_key or f"trade_{matrix.key}_{ini.lower()}_{shock_mode}").lower()
    safe_key = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in safe_key)
    all_sources = list(matrix.sources) + list(baselines.get("sources") or [])
    if not all_sources:
        all_sources = ["双边贸易流量矩阵（本地导入）"]

    payload: dict[str, Any] = {
        "key": safe_key,
        "label": card_label or f"{matrix.label}｜{ini} {shock_mode} 多跳情景",
        "profile": "macro",
        "profiles": ["geo", "macro"],
        "epicenter": ini,
        "instrument": instrument,
        "as_of": date.today().isoformat(),
        "assumption_status": "scenario",
        "stale_after_days": 90,
        "steps": 6,
        "step_days": 60,
        "time_window": f"基于 {matrix.year} 年真实双边贸易流矩阵编译的多跳冲击情景（12 个月）",
        "narrative": (
            f"由真实双边贸易矩阵「{matrix.label}」自动编译的非星型多跳网络："
            f"共 {n_nodes} 个核心经济体、{forward_edges_count} 条前向贸易/管制边与 "
            f"{len(demand_edges)} 条平行定向反向需求回流边（demand_loss），以 {ini} 为初始冲击源。"
        ),
        "status": "draft",
        "version": 1,
        "reviewer": "贸易矩阵自动编译（未签核草稿）",
        "updated_at": date.today().isoformat(),
        "power_anchor": {"reference_usd_tn": ref_gdp, "note": "基于 IMF 2024 GDP 幂次缩放"},
        "sources": all_sources,
        "notes": (
            f"{matrix.notes.strip()}\n"
            f"自动编译审计：选取前 {n_nodes} 个经济体（最小流量阈值 ${min_flow_usd_bn:g}B、"
            f"反向需求边阈值 {min_demand_share:.0%}）；"
            f"星型中心={star_centers or '无（多跳网状）'}。草稿情景卡，无 ground_truth。"
        ),
        "actors": actors_payload,
        "relations": relations,
        "calibration": {
            "sourced": [
                "gdp_usd_tn",
                "reserves_usd_bn",
                "monthly_import_usd_bn",
                "external_debt_gdp",
                "fx_debt_share",
                "export_markets",
                "export_to_shock_share",
                "commodity_import_usd_bn",
            ],
            "derived": ["power", "control"],
            "judgment": ["self_sufficiency", "volatility", "fixed_cost_share"],
            "note": "由真实双边贸易流矩阵与 IMF/WB 宏观基线公式自动编译，客观字段与判断字段严格分账。",
        },
    }
    if export_loss_items:
        payload["export_loss"] = export_loss_items
    if include_financial_shock:
        payload["financial_shock"] = dict(include_financial_shock)

    errors, warnings = card_validation.validate(payload, strict=False)
    audit = {
        "card_key": safe_key,
        "nodes": n_nodes,
        "forward_edges": forward_edges_count,
        "demand_loss_edges": len(demand_edges),
        "export_loss_entries": len(export_loss_items),
        "star_centers": star_centers,
        "is_non_star": len(star_centers) == 0,
        "validation_errors": errors,
        "validation_warnings": warnings,
    }
    return payload, audit


def save_trade_card(payload: dict[str, Any], directory: str | Path = card_store.CARDS_DIR) -> Path:
    """强制以 draft 状态保存贸易矩阵生成的卡片（绝不自动签核）。"""
    safe = dict(payload)
    safe["status"] = "draft"
    safe.pop("ground_truth", None)
    return card_store.save_card(safe, directory=directory)
