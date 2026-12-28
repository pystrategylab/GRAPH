"""参数客观血统审计与财务可核算影响翻译引擎（Data Provenance + Auditable Financial Impact）。

定位（第 2 层模块，零循环依赖，仅依赖标准库与底层卡片/引擎输出结构）：
    直接解决战略推演工具从「个人分析」走向「机构级决策/投研底座」的两大核心痛点：

    1. **消除参数来源的“手工判断感”（Data Provenance & Financial Derivation）**
       - ``derive_firm_params_from_financials``：直接吃进公开财报明细（营收、营业成本 COGS、
         折旧摊销、固定运营费用、现金、总资产、净资产、存货），用严格会计公式自动反推
         ``fixed_cost_share``、``gross_margin``、``asset_multiplier``、``daily_opex_usd_bn``、
         ``stock_days`` 与 ``cash_runway_days``，彻底消灭拍脑袋填 ``fixed_cost_share``；
       - ``audit_provenance``：逐节点、逐字段盘点当前沙盘中哪些字段来自公开统计/财报/公式推导
         （``sourced`` / ``derived``），哪些仍属人工判断校准（``judgment``），输出客观锚定率
         （``grounding_pct``）并对未锚定的高杠杆判断值（如 ``fixed_cost_share >= 0.55``）
         自动亮灯告警。

    2. **把「无量纲压力分」升级为「财务可核算口径」（Auditable Financial Impact Ledger）**
       - ``compute_financial_impact``：对任何具备财报/营收基线的企业或行业节点，基于沙盘推演结果
         （及可选 ±20% 误差带）输出四项可直接对账的真金白银财务读数：
           * **营收影响区间（Revenue at Risk, 十亿美元 & 占总营收%）**：严格区分直接渠道敞口与全公司营收；
           * **毛利 / EBIT 敏感度与利润率挤压（pp）**：基于经营杠杆公式核算固定成本刚性拖累与盈亏平衡冲击红线；
           * **现金跑道缩短月数（Cash Runway Compression）**：基线月数 → 承压月数 → 缩短月数；
           * **触发告警时间窗（Trigger Window）**：库存见底天数（实物链）与现金流安全线告警月份。

三条铁律：
    1. 震中严格分账：发起方/震中节点绝不按受害者无量纲分折算营收损失，仅核算独立反向回流账（``feedback_rev_pct`` / ``export_loss``）；
    2. 口径显式标注：每项财务测算均附带计算公式与假设边界，缺失财报基线的节点明确标“未锚定”，绝不编造；
    3. 100% 离线确定性：零网络依赖、零随机噪声、全部可复现。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any, Sequence


#: 默认按公开统计 / 财报 / 海关数据可直接查证或公式派生的客观字段集合
SOURCED_FIELDS: frozenset[str] = frozenset(
    {
        "gdp_usd_tn",
        "revenue_usd_bn",
        "annual_revenue_usd_bn",
        "cogs_usd_bn",
        "gross_margin",
        "depreciation_usd_bn",
        "fixed_opex_usd_bn",
        "total_assets_usd_bn",
        "total_equity_usd_bn",
        "inventory_usd_bn",
        "reserves_usd_bn",
        "monthly_import_usd_bn",
        "monthly_re_export_usd_bn",
        "external_debt_gdp",
        "fx_debt_share",
        "cash_usd_bn",
        "daily_opex_usd_bn",
        "stock_days",
        "buffer_days",
        "reserve_months",
        "asset_multiplier",
        "commodity_import_share",
        "commodity_import_usd_bn",
        "export_markets",
        "export_to_shock_share",
        "transit_import_share",
        "net_exporter",
        "reserve_currency_issuer",
        "financial_openness",
        "swift_dependency",
    }
)

#: 必须作为模型判断校准值显式披露的主观字段集合（若未由财报明细公式反推）
JUDGMENT_FIELDS: frozenset[str] = frozenset(
    {
        "control",
        "self_sufficiency",
        "fixed_cost_share",
        "volatility",
        "indexation",
        "geographic_risk",
        "power",
    }
)

#: 参与血统统计的数值/口径字段并集（忽略 id/label/role/note/evidence 等元信息）
TRACKED_NUMERIC_FIELDS: frozenset[str] = SOURCED_FIELDS | JUDGMENT_FIELDS


@dataclass(frozen=True)
class ProvenanceReport:
    grounding_pct: float
    tier: str
    sourced_count: int
    derived_count: int
    judgment_count: int
    total_fields: int
    sourced_fields: tuple[str, ...]
    derived_fields: tuple[str, ...]
    judgment_fields: tuple[str, ...]
    warnings: tuple[str, ...]
    per_node: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class FinancialImpactRow:
    id: str
    entity: str
    role: str
    is_epicenter: bool
    annual_rev_usd_bn: float | None
    gross_margin: float | None
    fixed_cost_share: float
    fixed_cost_provenance: str  # "财报公式反推" | "公开基线" | "判断校准值"
    stress_pct: float
    channel_exposure_share: float
    rev_hit_p10_usd_bn: float | None
    rev_hit_base_usd_bn: float | None
    rev_hit_p90_usd_bn: float | None
    rev_hit_pct: float | None
    ebit_hit_base_usd_bn: float | None
    margin_drag_pp: float | None
    breakeven_rev_drop_pct: float | None
    base_runway_months: float | None
    stress_runway_months: float | None
    runway_shortened_months: float | None
    trigger_window: str
    caliber_note: str


@dataclass(frozen=True)
class FinancialImpactReport:
    card_label: str
    epicenter: str
    anchored_nodes: int
    total_nodes: int
    total_rev_at_risk_usd_bn: float
    total_ebit_at_risk_usd_bn: float
    epicenter_boomerang_usd_bn: float
    worst_runway_node: str
    rows: tuple[FinancialImpactRow, ...]
    assumptions: tuple[str, ...]


def _f(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def derive_firm_params_from_financials(raw: dict[str, Any]) -> dict[str, Any]:
    """用严格会计恒等式，从公开财报明细自动反推 GRAPH 节点参数（零拍脑袋）。

    支持输入字段（单位均为十亿美元 USD bn，或任意统一货币单位）：
      - ``annual_revenue_usd_bn`` / ``revenue_usd_bn``：年营业收入
      - ``cogs_usd_bn``：年营业成本（COGS）
      - ``depreciation_usd_bn``：年折旧与摊销（D&A）
      - ``fixed_opex_usd_bn``：年固定运营费用（研发+管理+刚性人工/租金）
      - ``cash_usd_bn``：现金及等价物
      - ``total_assets_usd_bn`` & ``total_equity_usd_bn``：总资产与归母净资产
      - ``inventory_usd_bn``：期末/平均存货
    """
    rev = _f(raw.get("annual_revenue_usd_bn") or raw.get("revenue_usd_bn"))
    cogs = _f(raw.get("cogs_usd_bn"))
    dep = _f(raw.get("depreciation_usd_bn"))
    f_opex = _f(raw.get("fixed_opex_usd_bn"))
    cash = _f(raw.get("cash_usd_bn"))
    assets = _f(raw.get("total_assets_usd_bn"))
    equity = _f(raw.get("total_equity_usd_bn"))
    inv = _f(raw.get("inventory_usd_bn"))
    gm_in = _f(raw.get("gross_margin"), -1.0)

    out: dict[str, Any] = {}
    derived_list: list[str] = []

    if raw.get("label"):
        out["label"] = str(raw["label"]).strip()
    if raw.get("sector"):
        out["sector"] = str(raw["sector"]).strip()

    if rev > 0:
        out["revenue_usd_bn"] = round(rev, 3)
        out["annual_revenue_usd_bn"] = round(rev, 3)
        out["gdp_usd_tn"] = round(rev / 1000.0, 4)

    # 毛利率：优先用财报 COGS 反推
    if rev > 0 and cogs > 0:
        gm = max(0.02, min(0.95, (rev - cogs) / rev))
        out["gross_margin"] = round(gm, 4)
        out["cogs_usd_bn"] = round(cogs, 3)
        derived_list.append("gross_margin")
    elif 0.0 < gm_in < 1.0:
        out["gross_margin"] = round(gm_in, 4)
        if rev > 0:
            cogs = rev * (1.0 - gm_in)
            out["cogs_usd_bn"] = round(cogs, 3)

    # 固定成本占比：全成本会计口径 = (折旧摊销 + 固定运营费) / (营业成本 + 固定运营费)
    # 注：若折旧已计入 COGS，则总现金+非现金成本基数为 cogs + f_opex，避免重复计入
    total_cost = cogs + f_opex if (cogs > 0 or f_opex > 0) else (rev * 0.82 if rev > 0 else 0.0)
    if total_cost > 0 and (dep > 0 or f_opex > 0):
        fc = max(0.05, min(0.85, (dep + f_opex) / total_cost))
        out["fixed_cost_share"] = round(fc, 3)
        out["depreciation_usd_bn"] = round(dep, 3)
        out["fixed_opex_usd_bn"] = round(f_opex, 3)
        derived_list.append("fixed_cost_share")

    # 日均运营支出（扣除折旧的现金口径，若未给折旧则用总成本）
    cash_annual_cost = max(0.0, total_cost - dep) if total_cost > dep > 0 else total_cost
    if cash_annual_cost > 0:
        out["daily_opex_usd_bn"] = round(cash_annual_cost / 365.0, 4)
        derived_list.append("daily_opex_usd_bn")

    # 权益乘数 = 总资产 / 净资产
    if assets > 0 and equity > 0:
        out["asset_multiplier"] = round(max(1.0, min(12.0, assets / equity)), 2)
        out["total_assets_usd_bn"] = round(assets, 3)
        out["total_equity_usd_bn"] = round(equity, 3)
        derived_list.append("asset_multiplier")

    # 存货周转天数 = 365 × 存货 / COGS
    if inv > 0 and cogs > 0:
        out["stock_days"] = int(round(max(5.0, min(365.0, 365.0 * inv / cogs))))
        out["inventory_usd_bn"] = round(inv, 3)
        derived_list.append("stock_days")

    # 现金与现金跑道
    if cash > 0:
        out["cash_usd_bn"] = round(cash, 3)
        if out.get("daily_opex_usd_bn", 0) > 0:
            out["cash_runway_days"] = round(cash / out["daily_opex_usd_bn"], 1)
            derived_list.append("cash_runway_days")

    # 透传其他可选字段
    for opt in ("self_sufficiency", "export_markets", "export_to_shock_share", "control", "volatility"):
        if raw.get(opt) not in (None, ""):
            out[opt] = _f(raw[opt])

    out["_derived_fields"] = sorted(set(derived_list))
    return out


def parse_firm_financials_csv(csv_text: str) -> dict[str, dict[str, Any]]:
    """解析上市公司财报明细 CSV，返回 ``{FIRM_ID: derived_baseline_dict}``。

    支持列名（大小写不敏感）：
      id / ticker / firm, label / name, annual_revenue_usd_bn / revenue_usd_bn / revenue,
      cogs_usd_bn / cogs, depreciation_usd_bn / depreciation, fixed_opex_usd_bn / opex,
      cash_usd_bn / cash, total_assets_usd_bn / assets, total_equity_usd_bn / equity,
      inventory_usd_bn / inventory, gross_margin
    """
    clean = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(clean))
    if not reader.fieldnames:
        raise ValueError("财报 CSV 缺少表头")

    alias_map = {
        "id": ("id", "ticker", "firm", "code", "symbol", "企业代码"),
        "label": ("label", "name", "company", "企业名称"),
        "sector": ("sector", "industry", "行业"),
        "annual_revenue_usd_bn": ("annual_revenue_usd_bn", "revenue_usd_bn", "revenue", "营收"),
        "cogs_usd_bn": ("cogs_usd_bn", "cogs", "营业成本"),
        "depreciation_usd_bn": ("depreciation_usd_bn", "depreciation", "da_usd_bn", "折旧摊销"),
        "fixed_opex_usd_bn": ("fixed_opex_usd_bn", "fixed_opex", "opex_usd_bn", "opex", "固定费用"),
        "cash_usd_bn": ("cash_usd_bn", "cash", "现金"),
        "total_assets_usd_bn": ("total_assets_usd_bn", "total_assets", "assets", "总资产"),
        "total_equity_usd_bn": ("total_equity_usd_bn", "total_equity", "equity", "净资产"),
        "inventory_usd_bn": ("inventory_usd_bn", "inventory", "存货"),
        "gross_margin": ("gross_margin", "毛利率"),
        "self_sufficiency": ("self_sufficiency", "自研率"),
        "export_markets": ("export_markets", "市场数"),
        "export_to_shock_share": ("export_to_shock_share", "受冲击敞口占比"),
        "control": ("control", "控制力"),
    }

    results: dict[str, dict[str, Any]] = {}
    for row in reader:
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        picked: dict[str, Any] = {}
        for target_k, cands in alias_map.items():
            for c in cands:
                if c in norm and norm[c] != "":
                    picked[target_k] = norm[c]
                    break
        fid = str(picked.get("id") or "").strip().upper()
        if not fid:
            continue
        derived = derive_firm_params_from_financials(picked)
        if derived:
            results[fid] = derived

    if not results:
        raise ValueError("财报 CSV 未解析出任何有效企业记录（需至少包含 id/ticker 与营收/现金等财报列）")
    return results


def audit_provenance(
    graph_data: dict[str, Any],
    *,
    calibration: dict[str, Any] | None = None,
) -> ProvenanceReport:
    """审计当前沙盘的参数客观锚定率（Sourced vs Derived vs Judgment）并自动揪出高杠杆主观值。"""
    nodes = graph_data.get("nodes") or []
    cal = calibration or graph_data.get("calibration") or {}
    cal_sourced = {str(x) for x in (cal.get("sourced") or ())}
    cal_derived = {str(x) for x in (cal.get("derived") or ())}
    cal_judgment = {str(x) for x in (cal.get("judgment") or ())}

    sourced_cnt = 0
    derived_cnt = 0
    judgment_cnt = 0
    seen_sourced: set[str] = set()
    seen_derived: set[str] = set()
    seen_judgment: set[str] = set()
    warnings: list[str] = []
    per_node: list[dict[str, Any]] = []

    for n in nodes:
        nid = str(n.get("id") or "")
        label = str(n.get("label") or nid)
        node_derived = set(n.get("_derived_fields") or ()) | cal_derived
        # 若节点自带折旧/固定运营费明细，则 fixed_cost_share 升级为财报公式推导
        if _f(n.get("depreciation_usd_bn")) > 0 or _f(n.get("fixed_opex_usd_bn")) > 0:
            node_derived.add("fixed_cost_share")

        n_src = 0
        n_der = 0
        n_jud = 0
        n_jud_names: list[str] = []

        for k, v in n.items():
            if k not in TRACKED_NUMERIC_FIELDS:
                continue
            if v is None or v == "":
                continue
            if k in node_derived:
                n_der += 1
                seen_derived.add(k)
            elif k in cal_sourced or (k in SOURCED_FIELDS and k not in cal_judgment):
                n_src += 1
                seen_sourced.add(k)
            else:
                n_jud += 1
                seen_judgment.add(k)
                n_jud_names.append(k)

        # 高杠杆主观判断值自动告警（专治拍脑袋设 0.60 fixed_cost_share！）
        fc = _f(n.get("fixed_cost_share"), 0.0)
        if fc >= 0.55 and "fixed_cost_share" not in node_derived and "fixed_cost_share" not in cal_sourced:
            warnings.append(
                f"{label} ({nid}) 的 fixed_cost_share={fc:.2f} 属人工判断校准值且 ≥0.55，"
                f"易显著放大受创分值；建议导入财报明细（折旧+固定费用/总成本）自动反推或做敏感性核验。"
            )

        sourced_cnt += n_src
        derived_cnt += n_der
        judgment_cnt += n_jud
        tot_n = n_src + n_der + n_jud
        pct_n = round(100.0 * (n_src + n_der) / tot_n, 1) if tot_n > 0 else 0.0
        per_node.append(
            {
                "id": nid,
                "节点": label if f"({nid})" in label else f"{label} ({nid})",
                "公开/基线字段": n_src,
                "财报公式反推": n_der,
                "人工判断字段": n_jud,
                "客观锚定率": f"{pct_n:.1f}%",
                "待核验判断项": "、".join(sorted(n_jud_names)) if n_jud_names else "无",
            }
        )

    total = sourced_cnt + derived_cnt + judgment_cnt
    g_pct = round(100.0 * (sourced_cnt + derived_cnt) / total, 1) if total > 0 else 0.0
    if g_pct >= 70.0:
        tier = "🟢 机构级高锚定"
    elif g_pct >= 45.0:
        tier = "🟡 混合口径（含判断校准）"
    else:
        tier = "🔴 强判断情景假设"

    return ProvenanceReport(
        grounding_pct=g_pct,
        tier=tier,
        sourced_count=sourced_cnt,
        derived_count=derived_cnt,
        judgment_count=judgment_cnt,
        total_fields=total,
        sourced_fields=tuple(sorted(seen_sourced)),
        derived_fields=tuple(sorted(seen_derived)),
        judgment_fields=tuple(sorted(seen_judgment)),
        warnings=tuple(warnings),
        per_node=tuple(per_node),
    )


def _infer_annual_rev_usd_bn(node: dict[str, Any], is_micro: bool) -> float | None:
    """提取节点的年营收（十亿美元）。企业尺度下 gdp_usd_tn 即 revenue_usd_bn / 1000。"""
    for k in ("annual_revenue_usd_bn", "revenue_usd_bn"):
        v = _f(node.get(k), 0.0)
        if v > 0:
            return v
    if is_micro:
        g = _f(node.get("gdp_usd_tn"), 0.0)
        if g > 0:
            return round(g * 1000.0, 3)
        opex = _f(node.get("daily_opex_usd_bn"), 0.0)
        if opex > 0:
            return round(opex * 365.0 / 0.80, 3)
    return None


def _infer_gross_margin(node: dict[str, Any], annual_rev: float | None, fc: float) -> tuple[float | None, bool]:
    """返回 ``(短期贡献毛利率, 是否来自显式财报毛利/成本)``。

    财务纪律：
      - 若节点显式提供 ``gross_margin`` 或 ``cogs_usd_bn``，直接使用会计毛利率（若另含折旧明细，
        仅追加约 50% 计入营业成本的固定折旧弹性，绝不与 fixed_cost_share 重复叠加）；
      - 若仅含 ``annual_revenue`` 与 ``daily_opex_usd_bn``（全成本口径），先反推基线营业利润率
        ``base_ebit_m = 1 - annual_cost / annual_rev``，再叠加有界固定费用弹性，防止低毛利代工企业
        （如 3% 营业利润率）被高估为 80%–90% 暴利软件口径。
    """
    gm = _f(node.get("gross_margin"), -1.0)
    dep = _f(node.get("depreciation_usd_bn"), 0.0)
    if 0.02 <= gm <= 0.95:
        dep_boost = (0.5 * dep / annual_rev) if (annual_rev and annual_rev > 0 and dep > 0) else 0.0
        return round(min(0.88, gm + dep_boost), 4), True
    if annual_rev is None or annual_rev <= 0:
        return None, False
    cogs = _f(node.get("cogs_usd_bn"), 0.0)
    if 0 < cogs < annual_rev:
        raw_gm = (annual_rev - cogs) / annual_rev
        dep_boost = (0.5 * dep / annual_rev) if dep > 0 else 0.0
        return round(min(0.88, raw_gm + dep_boost), 4), True
    # 无显式毛利率时：从总运营成本率反推基线 EBIT 利润率，再给出有界贡献毛利率保守估计
    opex = _f(node.get("daily_opex_usd_bn"), 0.0)
    if opex > 0:
        base_ebit_m = max(0.02, min(0.65, 1.0 - (opex * 365.0) / annual_rev))
        fixed_cushion = min(0.20, max(0.04, base_ebit_m * 0.45 + min(max(fc, 0.0), 0.50) * 0.12))
        return round(min(0.78, base_ebit_m + fixed_cushion), 3), False
    return 0.30, False  # 行业中性保守默认贡献毛利率（显式披露）


def compute_financial_impact(
    graph_data: dict[str, Any],
    damage_rows: Sequence[dict[str, Any]],
    *,
    epicenter: str = "",
    card_label: str = "",
    is_micro: bool = True,
    sensitivity_bands: dict[str, tuple[float, float]] | None = None,
    export_loss_entries: Sequence[dict[str, Any]] | None = None,
) -> FinancialImpactReport:
    """把沙盘推演输出翻译为「财务可核算影响账本」（营收区间 / EBIT 敏感度 / 现金跑道 / 时间窗）。"""
    nodes_by_id = {str(n.get("id") or ""): n for n in (graph_data.get("nodes") or [])}
    fb_edges = graph_data.get("feedback_edges") or []
    dmg_by_id = {str(r.get("id") or ""): r for r in damage_rows}
    epi = str(epicenter or "")

    # 统计指向各节点的定向渠道收入敞口（十亿美元）与最大占比
    fb_rev_by_target: dict[str, float] = {}
    fb_share_by_target: dict[str, float] = {}
    for fb in fb_edges:
        tgt = str(fb.get("target") or "")
        fb_rev_by_target[tgt] = fb_rev_by_target.get(tgt, 0.0) + _f(fb.get("export_revenue_usd_bn"), 0.0)
        sh = _f(fb.get("share"), 0.0)
        if sh > fb_share_by_target.get(tgt, 0.0):
            fb_share_by_target[tgt] = sh

    # 额外汇总 export_loss 卫星账
    sat_rev_by_target: dict[str, float] = {}
    for el in (export_loss_entries or graph_data.get("export_loss") or []):
        tgt = str(el.get("target") or "")
        src = str(el.get("source") or "")
        src_dmg = _f((dmg_by_id.get(src) or {}).get("damage_pct"), 0.0) / 100.0
        rev_exp = _f(el.get("export_revenue_usd_bn"), 0.0)
        if tgt and rev_exp > 0 and src_dmg > 0:
            sat_rev_by_target[tgt] = sat_rev_by_target.get(tgt, 0.0) + rev_exp * src_dmg

    rows_out: list[FinancialImpactRow] = []
    anchored_cnt = 0
    tot_rev_risk = 0.0
    tot_ebit_risk = 0.0
    epi_boomerang_usd = 0.0
    worst_runway_id = ""
    worst_runway_val = 9999.0

    for nid, n in nodes_by_id.items():
        label = str(n.get("label") or nid)
        role = str(n.get("role") or "")
        is_epi = nid == epi
        dr = dmg_by_id.get(nid) or {}
        stress_pct = _f(dr.get("damage_pct"), 0.0)
        fb_rev_pct = abs(_f(dr.get("feedback_rev_pct"), 0.0))

        ann_rev = _infer_annual_rev_usd_bn(n, is_micro=is_micro)
        fc = _f(n.get("fixed_cost_share"), 0.35 if is_micro else 0.0)
        node_derived = set(n.get("_derived_fields") or ())
        if "fixed_cost_share" in node_derived or _f(n.get("depreciation_usd_bn")) > 0:
            fc_prov = "财报公式反推"
        elif n.get("confidence") in ("high", "medium") and _f(n.get("cash_usd_bn")) > 0:
            fc_prov = "年报基线估算"
        else:
            fc_prov = "判断校准值"

        gm, gm_explicit = _infer_gross_margin(n, ann_rev, fc)
        cash = _f(n.get("cash_usd_bn"), 0.0)
        daily_opex = _f(n.get("daily_opex_usd_bn"), 0.0)
        stock_days = int(round(_f(n.get("stock_days") or n.get("buffer_days"), 0.0)))

        # 通道直接敞口占比：优先用实测单源/震中敞口，确保不会把无量纲分直接当全公司营收归零！
        exp_share = _f(n.get("export_to_shock_share"), 0.0)
        if exp_share <= 0:
            exp_share = fb_share_by_target.get(nid, 0.0)
        if exp_share <= 0:
            exp_share = _f(n.get("transit_import_share"), 0.35)
        exp_share = min(1.0, max(0.05, exp_share))

        # P10 / P90 压力区间（若有敏感性体检结果直接复用，否则按 ±20% 工程误差带）
        if sensitivity_bands and nid in sensitivity_bands:
            s_lo, s_hi = sensitivity_bands[nid]
        else:
            s_lo, s_hi = max(0.0, stress_pct * 0.80), min(100.0, stress_pct * 1.20)

        rev_hit_base: float | None = None
        rev_hit_p10: float | None = None
        rev_hit_p90: float | None = None
        rev_hit_pct: float | None = None
        ebit_hit_base: float | None = None
        margin_drag_pp: float | None = None
        breakeven_drop: float | None = None
        base_runway_m: float | None = None
        stress_runway_m: float | None = None
        runway_short_m: float | None = None
        trigger_parts: list[str] = []

        if cash > 0 and daily_opex > 0:
            base_runway_m = round(cash / (daily_opex * 30.0), 1)

        if is_epi:
            # 震中严守分账红线：只算独立反向渠道收入反噬！
            sat_loss = sat_rev_by_target.get(nid, 0.0)
            if sat_loss <= 0 and fb_rev_by_target.get(nid, 0.0) > 0 and fb_rev_pct > 0:
                sat_loss = fb_rev_by_target[nid] * min(1.0, fb_rev_pct / max(fb_share_by_target.get(nid, 0.25) * 100.0, 1.0))
            elif sat_loss <= 0 and ann_rev and fb_rev_pct > 0:
                sat_loss = ann_rev * (fb_rev_pct / 100.0)
            if sat_loss > 0:
                rev_hit_base = round(sat_loss, 2)
                rev_hit_p10 = round(sat_loss * 0.80, 2)
                rev_hit_p90 = round(sat_loss * 1.20, 2)
                epi_boomerang_usd += sat_loss
                if ann_rev and ann_rev > 0:
                    rev_hit_pct = round(100.0 * sat_loss / ann_rev, 1)
                    anchored_cnt += 1
                    if gm is not None:
                        ebit_hit_base = round(sat_loss * gm, 2)
            caliber_note = "震中独立分账：仅计反向渠道丢单回流，不计受害折损"
            trigger_parts.append("政策/断供生效即触发渠道砍单")
        else:
            if ann_rev is not None and ann_rev > 0:
                anchored_cnt += 1
                # 可核算营收冲击 = 年营收 × 风险通道敞口占比 × (结构受压比例)
                # 若节点本身无受压，则营收影响为 0
                if stress_pct > 0:
                    rev_hit_base = round(ann_rev * exp_share * (stress_pct / 100.0), 2)
                    rev_hit_p10 = round(ann_rev * exp_share * (s_lo / 100.0), 2)
                    rev_hit_p90 = round(ann_rev * exp_share * (s_hi / 100.0), 2)
                    rev_hit_pct = round(100.0 * rev_hit_base / ann_rev, 1)
                    tot_rev_risk += rev_hit_base

                    if gm is not None:
                        # 经营杠杆：固定成本期内刚性不缩减，每少 1 元营收损失 1 × 贡献毛利率 的 EBIT（不再重复叠加 fc）
                        contrib_margin = min(0.85, max(0.04, gm))
                        ebit_hit_base = round(rev_hit_base * contrib_margin, 2)
                        tot_ebit_risk += ebit_hit_base
                        # 估算基线营业利润率
                        if daily_opex > 0:
                            base_ebit_m = max(0.02, min(0.65, 1.0 - (daily_opex * 365.0) / ann_rev))
                        else:
                            base_ebit_m = max(0.04, min(0.50, contrib_margin * 0.55))
                        post_rev = max(ann_rev - rev_hit_base, ann_rev * 0.20)
                        base_ebit = ann_rev * base_ebit_m
                        post_ebit = base_ebit - ebit_hit_base
                        post_ebit_m = max(-0.80, post_ebit / post_rev)
                        margin_drag_pp = round((post_ebit_m - base_ebit_m) * 100.0, 1)
                        breakeven_drop = round(min(100.0, 100.0 * base_ebit_m / max(contrib_margin, 0.05)), 1)

                    # 现金跑道压缩：冲击期内额外月度现金失血 = 月度 EBIT 失血 × 0.85（扣除部分非现金折旧）
                    if base_runway_m is not None and daily_opex > 0:
                        monthly_opex = daily_opex * 30.0
                        extra_monthly_drain = (ebit_hit_base or rev_hit_base * 0.35) / 12.0 * 0.85
                        stress_monthly_burn = monthly_opex + extra_monthly_drain
                        stress_runway_m = round(cash / max(stress_monthly_burn, 1e-6), 1)
                        runway_short_m = round(max(0.0, base_runway_m - stress_runway_m), 1)
                        if stress_runway_m < worst_runway_val:
                            worst_runway_val = stress_runway_m
                            worst_runway_id = f"{label} ({stress_runway_m:.1f}个月)"
                else:
                    rev_hit_base = 0.0
                    rev_hit_p10 = 0.0
                    rev_hit_p90 = 0.0
                    rev_hit_pct = 0.0
                    ebit_hit_base = 0.0
                    margin_drag_pp = 0.0
                    stress_runway_m = base_runway_m
                    runway_short_m = 0.0

                caliber_note = f"营收敞口 {exp_share:.0%} × 受压 {stress_pct:.1f}%（固定刚性 {fc:.0%} · {fc_prov}）"
            else:
                # 宏观国家或无财报营收锚节点：如有卫星出口账仍可汇报真实美元账
                sat_loss = sat_rev_by_target.get(nid, 0.0)
                if sat_loss > 0:
                    rev_hit_base = round(sat_loss, 2)
                    rev_hit_p10 = round(sat_loss * 0.80, 2)
                    rev_hit_p90 = round(sat_loss * 1.20, 2)
                    caliber_note = "宏观卫星出口账（无单企业财报基线）"
                else:
                    caliber_note = "未填年营收基线（仅保留无量纲压力分，不编造美元数）"

            # 触发时间窗：库存消耗天数 + 现金跑道告警
            if stress_pct > 5.0:
                if stock_days > 0:
                    eff_stock = max(7, int(round(stock_days / max(0.35, exp_share))))
                    trigger_parts.append(f"库存缓冲约 {min(stock_days, eff_stock)} 天")
                if stress_runway_m is not None:
                    if stress_runway_m <= 6.0:
                        trigger_parts.append(f"现金红线 {stress_runway_m:.1f} 个月")
                    else:
                        trigger_parts.append(f"现金跑道 {stress_runway_m:.1f} 个月")
            else:
                trigger_parts.append("无显著财务触发")

        rows_out.append(
            FinancialImpactRow(
                id=nid,
                entity=label if f"({nid})" in label else f"{label} ({nid})",
                role=role or ("震中" if is_epi else "节点"),
                is_epicenter=is_epi,
                annual_rev_usd_bn=ann_rev,
                gross_margin=gm,
                fixed_cost_share=round(fc, 3),
                fixed_cost_provenance=fc_prov,
                stress_pct=round(stress_pct, 1),
                channel_exposure_share=round(exp_share, 3),
                rev_hit_p10_usd_bn=rev_hit_p10,
                rev_hit_base_usd_bn=rev_hit_base,
                rev_hit_p90_usd_bn=rev_hit_p90,
                rev_hit_pct=rev_hit_pct,
                ebit_hit_base_usd_bn=ebit_hit_base,
                margin_drag_pp=margin_drag_pp,
                breakeven_rev_drop_pct=breakeven_drop,
                base_runway_months=base_runway_m,
                stress_runway_months=stress_runway_m,
                runway_shortened_months=runway_short_m,
                trigger_window=" / ".join(trigger_parts) if trigger_parts else "—",
                caliber_note=caliber_note,
            )
        )

    # 排序：先按基准营收风险降序，再按压力分降序
    rows_out.sort(key=lambda r: (r.is_epicenter, -(r.rev_hit_base_usd_bn or 0.0), -r.stress_pct, r.id))

    assumptions = (
        "营收风险 = 年营收 × 风险通道敞口占比 × 结构受压比例（P10–P90 默认取 ±20% 误差带或敏感性实测带）；",
        "EBIT 敏感度采用短期经营杠杆口径（固定成本期内刚性不缩减，按贡献毛利率折算利润挤压与盈亏平衡红线）；",
        "现金跑道压缩按『原月度刚性运营支出 + 冲击期月均现金失血』核算，供压力测试与风控演练，不构成审计或投资建议。",
    )

    return FinancialImpactReport(
        card_label=card_label,
        epicenter=epi,
        anchored_nodes=anchored_cnt,
        total_nodes=len(nodes_by_id),
        total_rev_at_risk_usd_bn=round(tot_rev_risk, 2),
        total_ebit_at_risk_usd_bn=round(tot_ebit_risk, 2),
        epicenter_boomerang_usd_bn=round(epi_boomerang_usd, 2),
        worst_runway_node=worst_runway_id or "暂无高危跑道节点",
        rows=tuple(rows_out),
        assumptions=assumptions,
    )


def format_finance_and_provenance_markdown(
    prov: ProvenanceReport,
    fin: FinancialImpactReport,
) -> str:
    """渲染可直接交付机构/投研/管理层的 Markdown 报告（参数血统 + 财务可核算影响账本）。"""
    lines = [
        f"# 参数血统与财务可核算影响简报｜{fin.card_label or '当前沙盘'}",
        "",
        "## 一、参数来源透明度体检（Sourced vs Judgment）",
        "",
        f"- 综合客观锚定率：**{prov.grounding_pct:.1f}%**（{prov.tier}）",
        f"- 字段构成：公开/基线 `{prov.sourced_count}` 项 · 财报公式反推 `{prov.derived_count}` 项 · 人工判断校准 `{prov.judgment_count}` 项（共 `{prov.total_fields}` 项）",
    ]
    if prov.warnings:
        lines.append("- ⚠ **高杠杆主观参数告警**：")
        for w in prov.warnings:
            lines.append(f"  - {w}")
    else:
        lines.append("- ✅ 未检测到未锚定的高杠杆固定成本主观设定。")

    lines.extend(
        [
            "",
            "## 二、财务可核算影响账本（营收区间 / EBIT 敏感度 / 现金跑道 / 触发时间窗）",
            "",
            f"- 财报锚定节点：`{fin.anchored_nodes} / {fin.total_nodes}`",
            f"- 受害方基准营收风险合计：**${fin.total_rev_at_risk_usd_bn:.2f}B** · 基准 EBIT 利润挤压合计：**${fin.total_ebit_at_risk_usd_bn:.2f}B**",
            f"- 发起方震中反向渠道丢单（独立分账）：**-${fin.epicenter_boomerang_usd_bn:.2f}B**",
            f"- 最紧现金跑道关注：**{fin.worst_runway_node}**",
            "",
            "| 节点 | 角色 | 年营收($B) | 营收影响区间 P10–Base–P90 ($B) | 占总营收% | EBIT挤压($B) | 利润率变化 | 现金跑道(月) | 触发时间窗 | 固定成本血统 |",
            "| --- | --- | ---: | --- | ---: | ---: | ---: | --- | --- | --- |",
        ]
    )
    for r in fin.rows:
        rev_s = f"{r.annual_rev_usd_bn:.1f}" if r.annual_rev_usd_bn is not None else "未填"
        if r.rev_hit_base_usd_bn is not None:
            band_s = f"-{r.rev_hit_p10_usd_bn:.2f} ~ **-{r.rev_hit_base_usd_bn:.2f}** ~ -{r.rev_hit_p90_usd_bn:.2f}"
        else:
            band_s = "—"
        pct_s = f"-{r.rev_hit_pct:.1f}%" if r.rev_hit_pct is not None else "—"
        ebit_s = f"-{r.ebit_hit_base_usd_bn:.2f}" if r.ebit_hit_base_usd_bn is not None else "—"
        md_s = f"{r.margin_drag_pp:+.1f}pp" if r.margin_drag_pp is not None else "—"
        if r.base_runway_months is not None and r.stress_runway_months is not None:
            rw_s = f"{r.base_runway_months:.1f}→{r.stress_runway_months:.1f} (-{r.runway_shortened_months:.1f})"
        elif r.base_runway_months is not None:
            rw_s = f"{r.base_runway_months:.1f}"
        else:
            rw_s = "—"
        lines.append(
            f"| {r.entity} | {r.role} | {rev_s} | {band_s} | {pct_s} | {ebit_s} | {md_s} | {rw_s} | {r.trigger_window} | {r.fixed_cost_share:.0%}({r.fixed_cost_provenance}) |"
        )

    lines.append("")
    lines.append("### 核算口径与免责边界")
    for a in fin.assumptions:
        lines.append(f"- {a}")
    return "\n".join(lines)
