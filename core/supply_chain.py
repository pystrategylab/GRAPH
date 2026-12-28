"""企业版真实多跳供应链与财报基线建图引擎（B2B Enterprise Supply-Chain Builder）。

定位（第 1 层模块，与 ``core.trade_data`` 平行，零循环依赖）：
    将企业上下游供需流量矩阵（内置行业 YAML 模板或企业自导出的 ERP / BOM 供应商-客户 CSV）
    与公开年报财务基线（``data/supply_chains/firm_baselines.yaml``）自动编译为：
      1. **非星型多跳企业供应链图谱**（自动保留 Tier 0 → Tier 1 → Tier 2 → Tier 3 多级传导）；
      2. **平行定向反向大客户砍单回流边**（``type: demand_loss``，含实测客户营收占比 ``share``
         与年度交易额 ``export_revenue_usd_bn``，绝不覆盖原有正向供货/资金链边）；
      3. **公式派生企业级财务缓冲参数**（``cash_runway = 现金 ÷ 日均运营支出``、``stock_days``、
         ``transit_import_share`` 单一主供占比、``asset_multiplier`` 权益乘数、``fixed_cost_share``
         固定成本刚性、``self_sufficiency`` 自研自产率、营收标度 ``power``）；
      4. **企业财务健康与供应链排雷体检表**（``firm_health_table``）：不依赖仿真即可对图谱中
         每个企业节点做现金跑道、财务杠杆、存货缓冲与单源集中度四维亮灯诊断。

三条铁律：
    1. 100% 离线确定性：内置矩阵、财务基线与 CSV 解析全部离线可复现；
    2. 绝不自动签核：编译产出恒为 ``status: draft``、``assumption_status: scenario``；
    3. 严守企业尺度（``profile: micro``，``country_scale=False``），完整通过 ``card_validation``。
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Sequence

import yaml

from . import card_validation
from . import cards as card_store

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
SUPPLY_DIR = Path(__file__).resolve().parents[1] / "data" / "supply_chains"
FIRM_BASELINES_PATH = SUPPLY_DIR / "firm_baselines.yaml"

_FIRM_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}

VALID_SHOCK_MODES = (
    "supply_disruption",
    "credit_crunch",
    "customer_churn",
    "regulatory_squeeze",
)


@dataclass(frozen=True)
class SupplyFlow:
    supplier: str
    customer: str
    annual_usd_bn: float
    relation_type: str = "supply_chain"
    note: str = ""


@dataclass(frozen=True)
class SupplyChainMatrix:
    key: str
    label: str
    sector: str
    year: int
    flows: tuple[SupplyFlow, ...]
    substitutes: tuple[dict[str, Any], ...] = ()
    default_epicenter: str = ""
    default_shock_mode: str = "supply_disruption"
    sources: tuple[str, ...] = ()
    notes: str = ""


def list_supply_chains(directory: str | Path = SUPPLY_DIR) -> list[dict[str, Any]]:
    """列出内置企业级多跳供应链矩阵（不含企业财务基线表）。"""
    folder = Path(directory)
    if not folder.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.yaml")):
        if path.name == "firm_baselines.yaml":
            continue
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
        items.append(
            {
                "key": str(raw.get("key") or path.stem),
                "label": str(raw.get("label") or path.stem),
                "sector": str(raw.get("sector") or ""),
                "year": int(raw.get("year") or 2025),
                "flows": len(raw.get("flows") or []),
                "default_epicenter": str(raw.get("default_epicenter") or ""),
                "default_shock_mode": str(raw.get("default_shock_mode") or "supply_disruption"),
                "path": str(path),
            }
        )
    return items


def load_firm_baselines(path: str | Path = FIRM_BASELINES_PATH) -> dict[str, Any]:
    """加载内置公开年报企业财务基线库（带 mtime 缓存）。"""
    file_path = Path(path)
    if not file_path.exists():
        return {"firms": {}, "sources": [], "as_of": ""}
    st = file_path.stat()
    sig = (str(file_path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _FIRM_CACHE.get(sig)
    if cached is not None:
        return cached
    data = yaml.load(file_path.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
    _FIRM_CACHE.clear()
    _FIRM_CACHE[sig] = data
    return data


def _parse_csv_rows(reader: csv.DictReader, name: str, source_desc: str) -> SupplyChainMatrix:
    flows: list[SupplyFlow] = []
    substitutes: list[dict[str, Any]] = []
    for row in reader:
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        sup = (norm.get("supplier") or norm.get("source") or norm.get("exporter") or "").upper()
        cus = (norm.get("customer") or norm.get("target") or norm.get("importer") or "").upper()
        val_raw = norm.get("annual_usd_bn") or norm.get("value_usd_bn") or norm.get("value") or "0"
        rel = (norm.get("relation_type") or norm.get("type") or "supply_chain").lower()
        note = norm.get("note") or ""
        try:
            val = float(val_raw)
        except ValueError:
            continue
        if not sup or not cus or sup == cus or val <= 0:
            continue
        if rel in ("substitute", "competition"):
            substitutes.append(
                {
                    "source": sup,
                    "target": cus,
                    "type": rel,
                    "weight": min(10, max(3, int(round(val)))),
                    "semantics": "relief" if rel == "competition" else "reroute",
                    "note": note,
                }
            )
            continue
        if rel not in ("supply_chain", "capital_flow", "tech_license", "regulation"):
            rel = "supply_chain"
        flows.append(
            SupplyFlow(
                supplier=sup,
                customer=cus,
                annual_usd_bn=val,
                relation_type=rel,
                note=note,
            )
        )
    if not flows:
        raise ValueError(
            "CSV 未解析出有效企业供需记录（需含 supplier/customer/annual_usd_bn，或 source/target/value_usd_bn）"
        )
    out_sum: dict[str, float] = {}
    for f in flows:
        out_sum[f.supplier] = out_sum.get(f.supplier, 0.0) + f.annual_usd_bn
    default_epi = max(out_sum.items(), key=lambda kv: (kv[1], kv[0]))[0]
    slug = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_") or "custom_supply_chain"
    return SupplyChainMatrix(
        key=slug,
        label=f"{name} 企业供应链实测矩阵（CSV 导入）",
        sector="自定义企业供应链",
        year=date.today().year,
        flows=tuple(flows),
        substitutes=tuple(substitutes),
        default_epicenter=default_epi,
        default_shock_mode="supply_disruption",
        sources=(source_desc,),
        notes="由企业自定义 CSV 采购/营收依赖表自动编译生成的非星型多跳供应链草稿卡。",
    )


def parse_supply_chain_csv(csv_text: str, name: str = "custom_enterprise_chain") -> SupplyChainMatrix:
    """直接从 CSV 文本（如网页上传文件）解析企业供应链矩阵。"""
    clean = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(clean))
    return _parse_csv_rows(reader, name=name, source_desc=f"企业上传 CSV：{name}")


def load_supply_chain(name_or_path: str | Path) -> SupplyChainMatrix:
    """加载内置 YAML 企业供应链矩阵或本地 CSV 文件。"""
    p = Path(name_or_path)
    if not p.exists():
        candidate = SUPPLY_DIR / (f"{name_or_path}.yaml" if not str(name_or_path).endswith(".yaml") else str(name_or_path))
        if candidate.exists():
            p = candidate
        else:
            raise FileNotFoundError(f"找不到企业供应链矩阵文件：{name_or_path}")

    if p.suffix.lower() == ".csv":
        text = p.read_text(encoding="utf-8-sig")
        return parse_supply_chain_csv(text, name=p.stem)

    raw = yaml.load(p.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
    flows = tuple(
        SupplyFlow(
            supplier=str(f["supplier"]).strip().upper(),
            customer=str(f["customer"]).strip().upper(),
            annual_usd_bn=float(f["annual_usd_bn"]),
            relation_type=str(f.get("relation_type") or "supply_chain").strip().lower(),
            note=str(f.get("note") or ""),
        )
        for f in (raw.get("flows") or [])
        if float(f.get("annual_usd_bn") or 0.0) > 0
    )
    if not flows:
        raise ValueError(f"供应链矩阵 {p} 不含有效流量记录。")
    return SupplyChainMatrix(
        key=str(raw.get("key") or p.stem),
        label=str(raw.get("label") or p.stem),
        sector=str(raw.get("sector") or ""),
        year=int(raw.get("year") or 2025),
        flows=flows,
        substitutes=tuple(raw.get("substitutes") or ()),
        default_epicenter=str(raw.get("default_epicenter") or flows[0].supplier).strip().upper(),
        default_shock_mode=str(raw.get("default_shock_mode") or "supply_disruption"),
        sources=tuple(str(s) for s in (raw.get("sources") or ())),
        notes=str(raw.get("notes") or "").strip(),
    )


def _edge_weight_from_share(share: float, value_usd_bn: float, max_val: float) -> int:
    """把企业采购/资金依赖占比映射为 2-10 整数边权（不让小额边压扁核心大额边）。"""
    share_score = 10.0 * min(1.0, max(0.0, share) / 0.55)
    vol_score = 10.0 * (math.log1p(max(value_usd_bn, 0.0)) / max(math.log1p(max(max_val, 1.0)), 1e-6))
    return int(min(10, max(2, round(0.65 * share_score + 0.35 * vol_score))))


def build_card_from_supply_chain(
    matrix: SupplyChainMatrix,
    *,
    epicenter: str = "",
    shock_mode: str = "",
    steps: int = 6,
    step_days: int = 60,
    include_feedback: bool = True,
    min_feedback_share: float = 0.04,
    firm_overrides: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """将企业供需矩阵编译为可直接进入企业版沙盘与推演室的非星型多跳草稿卡。"""
    mode = (shock_mode or matrix.default_shock_mode or "supply_disruption").strip().lower()
    if mode not in VALID_SHOCK_MODES:
        raise ValueError(f"未知的企业冲击模式：{mode}（可选：{', '.join(VALID_SHOCK_MODES)}）")

    baselines = load_firm_baselines()
    firms_db: dict[str, Any] = dict(baselines.get("firms") or {})
    if firm_overrides:
        for fid, patch in firm_overrides.items():
            firms_db[fid.upper()] = {**firms_db.get(fid.upper(), {}), **patch}

    actor_ids: list[str] = []
    seen_ids: set[str] = set()
    for f in matrix.flows:
        for aid in (f.supplier, f.customer):
            if aid not in seen_ids:
                seen_ids.add(aid)
                actor_ids.append(aid)
    for sub in matrix.substitutes:
        for aid in (str(sub.get("source") or "").upper(), str(sub.get("target") or "").upper()):
            if aid and aid not in seen_ids:
                seen_ids.add(aid)
                actor_ids.append(aid)

    epi = (epicenter or matrix.default_epicenter or actor_ids[0]).strip().upper()
    if epi not in seen_ids:
        raise ValueError(f"震中企业 {epi} 不在供应链矩阵节点集合 {actor_ids} 中")

    # 统计每个企业的总出货、总采购、单一最大上游依赖占比
    out_totals: dict[str, float] = {aid: 0.0 for aid in actor_ids}
    in_totals: dict[str, float] = {aid: 0.0 for aid in actor_ids}
    max_in_flow: dict[str, float] = {aid: 0.0 for aid in actor_ids}
    flow_from_epi: dict[str, float] = {aid: 0.0 for aid in actor_ids}
    flow_to_epi: dict[str, float] = {aid: 0.0 for aid in actor_ids}

    for f in matrix.flows:
        out_totals[f.supplier] += f.annual_usd_bn
        in_totals[f.customer] += f.annual_usd_bn
        if f.annual_usd_bn > max_in_flow[f.customer]:
            max_in_flow[f.customer] = f.annual_usd_bn
        if f.supplier == epi:
            flow_from_epi[f.customer] += f.annual_usd_bn
        if f.customer == epi:
            flow_to_epi[f.supplier] += f.annual_usd_bn

    max_flow_val = max(f.annual_usd_bn for f in matrix.flows)
    revs = [
        float((firms_db.get(aid) or {}).get("revenue_usd_bn") or max(out_totals[aid], in_totals[aid], 5.0) * 2.5)
        for aid in actor_ids
    ]
    ref_rev_bn = max(revs) if revs else 100.0
    sub_targets = {str(s.get("target") or "").upper() for s in matrix.substitutes}

    actors: list[dict[str, Any]] = []
    for aid in actor_ids:
        b = firms_db.get(aid) or {}
        rev_bn = float(b.get("revenue_usd_bn") or max(out_totals[aid], in_totals[aid], 5.0) * 2.5)
        power = int(min(100, max(15, round(100.0 * math.sqrt(rev_bn / max(ref_rev_bn, 1.0))))))
        am = float(b.get("asset_multiplier") or 2.2)
        cash = float(b.get("cash_usd_bn") or round(rev_bn * 0.14, 2))
        opex = float(b.get("daily_opex_usd_bn") or round(max(rev_bn * 0.78 / 365.0, 0.003), 4))
        stock_days = int(round(float(b.get("stock_days") or 55)))
        fc = float(b.get("fixed_cost_share") or 0.50)
        ss = float(b.get("self_sufficiency") or 0.25)
        vol = float(b.get("volatility") or 0.40)
        ctrl = int(round(float(b.get("control") or max(20, min(90, power)))))
        mkt_cnt = int(round(float(b.get("export_markets") or 6)))
        # 单一主供应商/通道占比（有采购记录时按最大单源占比折算）
        if in_totals[aid] > 0:
            single_share = min(1.0, max(0.20, round(max_in_flow[aid] / in_totals[aid], 2)))
        else:
            single_share = 1.0

        # 对震中的营收依赖占比（用于 market_access 与 customer_churn）
        if flow_to_epi[aid] > 0:
            shock_share = min(0.90, max(0.05, round(flow_to_epi[aid] / max(rev_bn, flow_to_epi[aid]), 2)))
        elif flow_from_epi[aid] > 0:
            shock_share = min(0.90, max(0.05, round(flow_from_epi[aid] / max(in_totals[aid], flow_from_epi[aid]), 2)))
        else:
            shock_share = float(b.get("export_to_shock_share") or 0.28)

        if aid == epi:
            role = "震中"
        elif aid in sub_targets:
            role = "受益方"
        elif flow_from_epi[aid] > 0 or flow_to_epi[aid] > 0:
            role = "受害方"
        else:
            role = "第三方"

        actor_entry: dict[str, Any] = {
            "id": aid,
            "label": str(b.get("label") or aid),
            "role": role,
            "power": power,
            "control": ctrl,
            "gdp_usd_tn": round(rev_bn / 1000.0, 4),
            "annual_revenue_usd_bn": round(rev_bn, 3),
            "asset_multiplier": round(am, 2),
            "cash_usd_bn": round(cash, 3),
            "daily_opex_usd_bn": round(opex, 4),
            "stock_days": stock_days,
            "transit_import_share": single_share,
            "self_sufficiency": round(ss, 2),
            "fixed_cost_share": round(fc, 3),
            "volatility": round(vol, 2),
            "export_markets": mkt_cnt,
            "export_to_shock_share": round(shock_share, 2),
            "strategic_intent_group": int(b.get("intent_group") or (1 if role == "震中" else 2)),
            "evidence": ["S1"],
            "confidence": "medium" if aid in firms_db else "low",
        }
        # 透传由财报 CSV 自动反推的会计明细，确保财务可核算影响表与血统审计零手工感
        for opt_fin in ("gross_margin", "cogs_usd_bn", "depreciation_usd_bn", "fixed_opex_usd_bn", "total_assets_usd_bn", "total_equity_usd_bn", "inventory_usd_bn"):
            if b.get(opt_fin) not in (None, ""):
                actor_entry[opt_fin] = b[opt_fin]
        if b.get("_derived_fields"):
            actor_entry["_derived_fields"] = list(b["_derived_fields"])
        if mode == "regulatory_squeeze":
            actor_entry["approved_capacity_share"] = round(min(0.85, max(0.15, ss + 0.15)), 2)
            if aid != epi and aid not in sub_targets:
                actor_entry["regulatory_burden"] = round(min(0.12, max(0.02, 0.06 * (1.0 - ss))), 3)
        actors.append(actor_entry)

    # 1) 构建正向多跳边
    relations: list[dict[str, Any]] = []
    seen_forward: set[tuple[str, str]] = set()
    for f in matrix.flows:
        pair = (f.supplier, f.customer)
        if pair in seen_forward:
            continue
        seen_forward.add(pair)
        dep_share = f.annual_usd_bn / max(in_totals[f.customer], f.annual_usd_bn)
        weight = _edge_weight_from_share(dep_share, f.annual_usd_bn, max_flow_val)

        if mode == "credit_crunch":
            rel_type = "capital_flow" if f.relation_type == "capital_flow" or f.supplier == epi else f.relation_type
            buf_kind = "cash_runway" if rel_type == "capital_flow" else "physical"
        elif mode == "customer_churn":
            rel_type = f.relation_type
            buf_kind = "market_access" if f.customer == epi or f.supplier == epi else "physical"
        elif mode == "regulatory_squeeze":
            rel_type = "regulation" if f.supplier == epi else f.relation_type
            buf_kind = "approved_capacity" if rel_type == "regulation" else "physical"
        else:
            rel_type = f.relation_type
            buf_kind = "cash_runway" if rel_type == "capital_flow" else "physical"

        relations.append(
            {
                "source": f.supplier,
                "target": f.customer,
                "type": rel_type,
                "weight": weight,
                "buffer": buf_kind,
                "evidence": ["S1"],
                "note": f.note or f"年度供需流量约 {f.annual_usd_bn:.1f} 十亿美元（占比 {dep_share:.0%}）",
            }
        )

    # 2) 构建竞品/二供替代边
    for sub in matrix.substitutes:
        src = str(sub.get("source") or "").upper()
        tgt = str(sub.get("target") or "").upper()
        if not src or not tgt or src == tgt or (src, tgt) in seen_forward:
            continue
        seen_forward.add((src, tgt))
        rel_t = str(sub.get("type") or "substitute")
        if rel_t not in ("substitute", "competition"):
            rel_t = "substitute"
        relations.append(
            {
                "source": src,
                "target": tgt,
                "type": rel_t,
                "weight": int(min(10, max(2, int(sub.get("weight") or 6)))),
                "semantics": str(sub.get("semantics") or ("relief" if rel_t == "competition" else "reroute")),
                "evidence": ["S1"],
                "note": str(sub.get("note") or "竞品替代 / 二供转单承接"),
            }
        )

    # 3) 构建平行定向反向大客户砍单回流边（demand_loss：customer → supplier）
    feedback_count = 0
    if include_feedback:
        for f in matrix.flows:
            if f.relation_type == "capital_flow":
                continue
            sup_base = firms_db.get(f.supplier) or {}
            sup_rev = float(sup_base.get("revenue_usd_bn") or max(out_totals[f.supplier] * 2.2, f.annual_usd_bn * 1.4))
            rev_share = min(0.85, round(f.annual_usd_bn / max(sup_rev, f.annual_usd_bn), 3))
            if rev_share < min_feedback_share:
                continue
            fb_weight = int(min(10, max(3, round(rev_share * 14.0))))
            relations.append(
                {
                    "source": f.customer,
                    "target": f.supplier,
                    "type": "demand_loss",
                    "weight": fb_weight,
                    "share": rev_share,
                    "export_revenue_usd_bn": round(f.annual_usd_bn, 2),
                    "evidence": ["S1"],
                    "note": (
                        f"大客户需求反噬：{f.customer} 砍单或停摆通过约 {f.annual_usd_bn:.1f} 十亿美元"
                        f"订单（占 {f.supplier} 营收约 {rev_share:.0%}）反向冲击上游"
                    ),
                }
            )
            feedback_count += 1

    inst_map = {
        "supply_disruption": "outage",
        "credit_crunch": "outage",
        "customer_churn": "trade_restriction",
        "regulatory_squeeze": "compliance_cost",
    }
    mode_zh = {
        "supply_disruption": "上游核心断点断供",
        "credit_crunch": "账期拉长与现金流挤兑",
        "customer_churn": "大客户砍单与市场准入收紧",
        "regulatory_squeeze": "行业强监管与合规准入收紧",
    }[mode]

    all_sources = list(matrix.sources) + [s for s in (baselines.get("sources") or []) if s not in matrix.sources]
    if not all_sources:
        all_sources = ["企业自定义 CSV 供应链流量表与公开年报基线"]

    payload: dict[str, Any] = {
        "key": f"ent_{matrix.key}_{mode}",
        "label": f"{matrix.label} · {mode_zh}（震中 {epi}）",
        "profile": "micro",
        "profiles": ["micro"],
        "epicenter": epi,
        "instrument": inst_map[mode],
        "as_of": str(baselines.get("as_of") or date.today().isoformat()),
        "assumption_status": "scenario",
        "steps": int(steps),
        "step_days": int(step_days),
        "time_window": f"企业版情景压力测试（{matrix.year} 产业链基线 · {mode_zh}）",
        "narrative": (
            f"基于 {matrix.label} 自动编译生成的非星型多跳企业级供应链沙盘（{len(actors)} 家企业、"
            f"{len(relations) - feedback_count} 条正向/替代边、{feedback_count} 条平行定向大客户需求回流边）。"
            f"当前以 {epi} 为冲击源测试「{mode_zh}」对上下游现金跑道、财务杠杆与营收反噬的传导路径。"
        ),
        "status": "draft",
        "version": 1,
        "reviewer": "企业供应链自动编译器（待风控复核）",
        "updated_at": date.today().isoformat(),
        "sources": all_sources,
        "notes": matrix.notes or "自动编译生成，未作人工签核。",
        "actors": actors,
        "relations": relations,
        "calibration": {
            "sourced": [
                "annual_revenue_usd_bn",
                "gdp_usd_tn",
                "cash_usd_bn",
                "daily_opex_usd_bn",
                "asset_multiplier",
                "stock_days",
                "transit_import_share",
                "export_to_shock_share",
                "gross_margin",
            ],
            "derived": sorted({f for a in actors for f in (a.get("_derived_fields") or [])}),
            "judgment": ["control", "self_sufficiency", "volatility", "fixed_cost_share"],
            "note": "基于公开年报财务基线与企业供应链真实流量矩阵自动编译；若导入财报明细 CSV，fixed_cost_share/stock_days/asset_multiplier 均由会计公式反推。",
        },
    }
    if mode == "regulatory_squeeze":
        payload["regulatory_cost"] = {
            "burden": 0.04,
            "duration_years": 5,
            "exempt_actors": [epi],
            "basis": "企业版强监管情景默认测试档（占营收 4% 固定合规成本），可在推演室调节。",
        }

    errors, warnings = card_validation.validate(payload, strict=False)
    # 检查是否星型拓扑（仅统计前向边）
    fwd_edges = [(r["source"], r["target"]) for r in relations if r["type"] != "demand_loss"]
    deg: dict[str, int] = {aid: 0 for aid in actor_ids}
    for u, v in fwd_edges:
        deg[u] = deg.get(u, 0) + 1
        deg[v] = deg.get(v, 0) + 1
    star_center = ""
    if len(actor_ids) >= 4:
        max_n, max_d = max(deg.items(), key=lambda kv: kv[1])
        if max_d >= len(actor_ids) - 1 and len(fwd_edges) <= len(actor_ids):
            star_center = max_n

    audit = {
        "matrix_key": matrix.key,
        "shock_mode": mode,
        "epicenter": epi,
        "actors": len(actors),
        "forward_edges": len(fwd_edges),
        "feedback_edges": feedback_count,
        "star_center": star_center,
        "is_non_star": not bool(star_center),
        "validation_errors": list(errors),
        "validation_warnings": list(warnings),
    }
    return payload, audit


def firm_health_table(graph_data: dict[str, Any]) -> list[dict[str, Any]]:
    """对企业版沙盘中的每个企业节点生成四维财务与供应链健康体检表（零外部依赖）。"""
    nodes = graph_data.get("nodes") or []
    edges = graph_data.get("edges") or []
    fb_edges = graph_data.get("feedback_edges") or []

    # 统计每个节点的大客户反向回流最大敞口与上游边数
    max_fb_share: dict[str, float] = {}
    upstream_cnt: dict[str, int] = {}
    for e in edges:
        if str(e.get("type") or "") in ("supply_chain", "tech_license", "capital_flow"):
            t = str(e.get("target") or "")
            upstream_cnt[t] = upstream_cnt.get(t, 0) + 1
    for fb in fb_edges:
        t = str(fb.get("target") or "")
        sh = float(fb.get("share") or 0.0)
        if sh > max_fb_share.get(t, 0.0):
            max_fb_share[t] = sh

    rows: list[dict[str, Any]] = []
    for n in nodes:
        nid = str(n.get("id") or "")
        label = str(n.get("label") or nid)
        cash = float(n.get("cash_usd_bn") or 0.0)
        opex = float(n.get("daily_opex_usd_bn") or 0.0)
        runway = round(cash / opex, 1) if cash > 0 and opex > 0 else None
        am = float(n.get("asset_multiplier") or 1.0)
        stock = int(round(float(n.get("stock_days") or n.get("buffer_days") or 0)))
        fc = float(n.get("fixed_cost_share") or 0.0)
        ss = float(n.get("self_sufficiency") or 0.0)
        single = float(n.get("transit_import_share") or 1.0)
        fb_sh = max_fb_share.get(nid, 0.0)

        # 风险评分：现金跑道短 + 权益乘数高 + 固定成本刚性高 + 单源/大客户依赖高
        risk_flags: list[str] = []
        if runway is not None and runway < 90:
            risk_flags.append(f"现金跑道偏短({runway:.0f}天)")
        if am >= 3.2:
            risk_flags.append(f"高杠杆({am:.1f}x)")
        if fc >= 0.65:
            risk_flags.append(f"固定成本刚性高({fc:.0%})")
        if stock > 0 and stock < 45 and single >= 0.75:
            risk_flags.append(f"低库存+单源({stock}天/{single:.0%})")
        if fb_sh >= 0.45:
            risk_flags.append(f"大客户依赖({fb_sh:.0%})")

        if len(risk_flags) >= 2:
            grade = "🔴 高危"
        elif len(risk_flags) == 1:
            grade = "🟡 承压"
        else:
            grade = "🟢 稳健"

        rows.append(
            {
                "id": nid,
                "企业": label if f"({nid})" in label else f"{label} ({nid})",
                "健康评级": grade,
                "现金跑道(天)": f"{runway:.0f}" if runway is not None else "未填",
                "权益乘数(倍)": f"{am:.2f}",
                "库存天数": f"{stock} 天" if stock > 0 else "—",
                "单源占比": f"{single:.0%}",
                "固定成本率": f"{fc:.0%}",
                "自研自给": f"{ss:.0%}",
                "大客户最大敞口": f"{fb_sh:.0%}" if fb_sh > 0 else "—",
                "关键风险点": "；".join(risk_flags) if risk_flags else "财务缓冲与供应链结构相对均衡",
                "_risk_count": len(risk_flags),
                "_runway": runway if runway is not None else 9999.0,
            }
        )
    rows.sort(key=lambda r: (-r["_risk_count"], r["_runway"], r["id"]))
    return rows
