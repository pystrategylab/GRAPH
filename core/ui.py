"""Streamlit 界面装配。

这里是全项目唯一依赖 streamlit 的模块：三个入口脚本都只调用 ``run_app(profile)``，
所有业务差异来自 Profile，不再复制整份 UI 代码。
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import networkx as nx
import streamlit as st
import streamlit.components.v1 as components

from . import analogue
from . import ai_analogue
from . import geomap
from . import glossary
from . import glossary_qa
from . import ledger
from . import llm
from . import manual as manual_kb
from . import backtest, gdelt, state
from . import test_power
from . import transmission as tx
from . import cards as card_store
from .kb import DEFAULT_DOCS_DIR, DEFAULT_PATH, Hit, KnowledgeBase
from .advisor import ask_xuanji, build_context, strategic_context
from .compare import Outcome, run_comparison, verdict
from .config import advisor_model_options, api_key_from_secrets, configure_network
from .engine import StrategicSandboxModel
from .intel import fetch_intelligence_graph, fetch_node_attributes, merge_attributes
from .metrics import TopologyReport, analyze
from .profiles import NodeField, Profile
from .render import STATUS_LABELS, render_network_html

BRAND_LOGO = (
    "https://assets.zyrosite.com/cdn-cgi/image/format=auto,w=768,fit=crop,q=95/"
    "1evUiS818YahKfZE/pythonlogo2-AfiMET3ydIQjjfId.png"
)
LOCAL_LOGO = "logo.png"

#: 卡片状态的中文名（界面上一律显示中文，不暴露 verified/draft 这类内部值）
_STATUS_TEXT = {"verified": "已签核", "draft": "草稿", "stale": "待复核"}

#: 缓冲口径与来源的中文名——这两个值会出现在损害评估的括号里，直接给英文很突兀
_BUFFER_KIND = {
    "physical": "库存口径",
    "import_cover": "外储口径",
    "cash_runway": "现金口径",
    "market_access": "市场准入口径",
    "tech_substitution": "技术替代口径",
    # approved_capacity 之前漏在这张表里：成本型卡明明在用，界面上却显示英文 key
    "approved_capacity": "监管已批容量口径",
    "approved_pipeline": "准入已批容量口径",
    "not_applicable": "不适用",
}
_BUFFER_BASIS = {"observed": "实测", "computed": "推算", "fallback": "声明值"}


def _model_anchor(model: StrategicSandboxModel) -> ledger.DamageAnchor:
    """提取当前沙盘推演的三档物理量纲分类（全界面共用同一套口径）。"""
    rows = model.damage_report() if model.step_count > 0 else []
    return ledger.classify_damage_anchor(
        rows,
        shock_target=str(model.shock_target or ""),
        country_scale=bool(model.profile.country_scale),
        step_days=getattr(model, "step_days", None),
    )


def _gain_sources(row: dict) -> str:
    """把收益拆回三条来源，界面不再一律写成「承接转单」。

    三者的语义不同，混成一句话就是给收益编了个假来源：
      · 承接转单（量）—— 沿替代边接到别人让出的订单
      · 稀缺租金（价）—— 替代边附带的溢价 + 震中作为价格制定者的延迟租金
      · 涨价收益（价）—— ``commodity_export_share ×（账单倍数−1）``，出口国专用
    1973 卡的沙特一条订单都没接，它拿的是租金；伊朗、苏联拿的是租金与涨价收益。
    """
    parts: list[str] = []
    if row.get("gain_share_pct", 0) > 0.05:
        parts.append(f"承接转单 {row['gain_share_pct']}%")
    if row.get("gain_rent_pct", 0) > 0.05:
        parts.append(f"稀缺租金 {row['gain_rent_pct']}%")
    if row.get("gain_export_pct", 0) > 0.05:
        parts.append(f"涨价收益 {row['gain_export_pct']}%")
    return "、".join(parts) or "未拆分"


def _gain_summary(row: dict) -> str:
    """一行式收益摘要，供受益方列表使用。

    **不印一个总的「+X%」**：``gain_pct`` 只含承接份额与稀缺租金，
    而「涨价收益」（``gain_export_pct``）是在价格通道里另乘的系数，
    两者量纲不同、不能相加。印一个合计数会再造一次「三根轴不可相加」的错误。
    """
    return _gain_sources(row)


def _gained(row: dict) -> bool:
    """该节点是否有任何一条收益通道在起作用（三条各自量纲不同，逐条判）。"""
    return max(
        row.get("gain_pct", 0.0),
        row.get("gain_export_pct", 0.0),
    ) > 0.05

SOURCE_GEMINI = "联网检索"
SOURCE_GDELT = "GDELT 事件库"
SOURCE_HYBRID = "GDELT + LLM 赋权"

#: GDELT 两条路径暂时不在界面上暴露：入口只保留「联网检索」。
#: 代码路径完整保留，改回 True 即可恢复，不必重写。
ENABLE_GDELT_UI = False


@dataclass(frozen=True)
class CollectorInput:
    """一次情报采集的全部参数（Gemini / GDELT / 混合三种形态共用）。"""

    source: str
    query: str = ""
    time_window: str = "最新实时"
    watchlist: tuple[str, ...] = ()
    windows: int = 8


def _embed_html(html: str, height: int) -> None:
    """内嵌图谱 HTML。新版 Streamlit 用 st.iframe，旧版回落到 components.html。"""
    iframe = getattr(st, "iframe", None)
    if callable(iframe):
        iframe(html, width="stretch", height=height)
    else:  # pragma: no cover - 兼容 Streamlit < 1.5x
        components.html(html, height=height)


# ==========================================
# 入口
# ==========================================
#: 滑块数值在深色主题下默认是低对比的深蓝小字，几乎看不清。
#: 这里把它做成"浅底圆角标签"，同时压暗两端的刻度数字，形成主次。
_SLIDER_STYLE = """
<style>
/* 滑块当前值：提高对比度，做成小标签 */
[data-testid="stSliderThumbValue"] {
    font-size: 0.82rem !important;
    font-weight: 600 !important;
    color: #EEF3FF !important;
    background: rgba(86, 132, 255, 0.30) !important;
    border: 1px solid rgba(130, 170, 255, 0.55) !important;
    border-radius: 999px !important;
    padding: 1px 8px !important;
    line-height: 1.35 !important;
}
/* 两端刻度：退到背景，不再与当前值抢注意力（1.66 用单个 stSliderTickBar 容器） */
[data-testid="stSliderTickBar"] {
    font-size: 0.72rem !important;
    color: #7C8798 !important;
    opacity: 0.85 !important;
}
/* 滑块间距略放宽，避免数值标签贴住上方文字 */
[data-testid="stSlider"] {
    padding-top: 0.35rem;
}
</style>
"""


def run_app(profile: Profile) -> None:
    st.set_page_config(layout="wide", page_title=profile.page_title)
    configure_network()
    st.markdown(_SLIDER_STYLE, unsafe_allow_html=True)
    state.init(profile)

    api_key = _render_sidebar(profile)
    data = state.get_mutated()
    if not data:
        _render_standby(profile)
        return
    _render_sandbox(profile, api_key, data)


# ==========================================
# 侧边栏：情报接入 + 上帝之手
# ==========================================
def _render_sidebar(profile: Profile) -> str:
    with st.sidebar:
        st.image(BRAND_LOGO, width="stretch")
        st.title("Python历史战略实验室")
        st.markdown("以史为码，推演未来。www.pystrategylab.com")
        if os.path.exists(LOCAL_LOGO):
            st.image(LOCAL_LOGO, width="stretch")
        st.markdown("---")

        st.header(profile.collector_header)
        api_key = st.text_input("输入 API Key（千问 / Gemini）", value=api_key_from_secrets(), type="password")
        _tier_opts = advisor_model_options()
        _tier_labels = [lbl for lbl, _ in _tier_opts]
        _tier_map = {lbl: mid for lbl, mid in _tier_opts}
        _picked_tier = st.selectbox(
            "🧠 璇玑参谋推理档位",
            _tier_labels,
            index=0,
            key="advisor_model_tier",
            help="深度参谋档适合复杂攻防/博弈综合推演；快速模式适合低延迟轻量问答。",
        )
        st.session_state["_advisor_model_id"] = _tier_map.get(_picked_tier)
        _render_kb_panel()
        spec = _render_collector_inputs(profile)

        match = _match_card(spec.query, profile) if spec.source == SOURCE_GEMINI else None
        if match is not None:
            st.info(f"📌 匹配到已签核卡片《{match.card.label}》v{match.card.version}（{match.reason}）")
            st.checkbox("优先使用卡片（不调用模型）", value=True, key="card_first")
            if st.button("📥 用此卡片载入沙盘", width="stretch"):
                # 换 epoch：滑块重建，默认值即卡片的时间尺度（不改 session_state，避免告警）
                st.session_state["_sim_epoch"] = int(st.session_state.get("_sim_epoch", 0)) + 1
                st.session_state["_card_time"] = {
                    "steps": match.card.steps,
                    "step_days": match.card.step_days,
                    "label": match.card.label,
                }
                st.session_state["_autorun"] = bool(st.session_state.get("autorun_enabled", True))
                st.session_state["_card_shock"] = match.card.epicenter
                state.set_original(card_store.as_sandbox_data(match.card, profile), profile)
                st.rerun()

        action = profile.search_button if spec.source == SOURCE_GEMINI else "📡 构建事件图谱"
        if st.button(action, width="stretch"):
            _collect(profile, api_key, spec)

        st.markdown("---")
        if state.get_mutated():
            _render_intervention(profile)

        st.markdown("---")
        _render_card_panel(profile, api_key)
        _render_trade_builder_panel(profile)

        _render_glossary(profile)

    return api_key


def _render_trade_builder_panel(profile: Profile) -> None:
    """侧栏真实数据矩阵一键建图：国家版加载双边贸易矩阵，企业版加载多跳供应链矩阵与 ERP CSV 导入。"""
    if not profile.country_scale:
        _render_supply_chain_builder_panel(profile)
        return
    with st.expander("🌐 真实贸易矩阵一键建图（多跳非星型）"):
        from . import trade_data

        matrices = trade_data.list_matrices()
        if not matrices:
            st.caption("未检测到 data/trade_matrices/*.yaml 贸易矩阵。")
            return
        by_key = {m["key"]: m for m in matrices}
        chosen_m = st.selectbox(
            "选择双边贸易矩阵",
            [m["key"] for m in matrices],
            format_func=lambda k: by_key[k]["label"],
            key="trade_matrix_pick",
        )
        mode = st.selectbox(
            "冲击模式",
            ["export_control", "tariff", "supply_disruption", "financial_sanction"],
            format_func=lambda v: {
                "export_control": "出口管制（market_access）",
                "tariff": "关税壁垒（market_access）",
                "supply_disruption": "物理断供（physical）",
                "financial_sanction": "金融/清算制裁（import_cover）",
            }[v],
            key="trade_mode_pick",
        )
        st.caption("自动生成非星型多跳前向网 + 平行定向反向需求回流边（demand_loss），可直接进沙盘与推演室。")
        if st.button("🌐 编译并载入多跳贸易图谱", width="stretch", key="trade_build_load_btn"):
            matrix = trade_data.load_trade_matrix(chosen_m)
            payload, audit = trade_data.build_card_from_trade(
                matrix,
                epicenter=matrix.default_epicenter,
                shock_mode=mode,
            )
            card_obj = card_store._card_from_payload(
                payload, None, tuple(audit["validation_errors"]), tuple(audit["validation_warnings"])
            )
            st.session_state["_sim_epoch"] = int(st.session_state.get("_sim_epoch", 0)) + 1
            st.session_state["_card_time"] = {
                "steps": card_obj.steps,
                "step_days": card_obj.step_days,
                "label": card_obj.label,
            }
            st.session_state["_autorun"] = True
            st.session_state["_card_shock"] = card_obj.epicenter
            st.session_state["_enable_feedback_next"] = True
            state.set_original(card_store.as_sandbox_data(card_obj, profile), profile)
            st.rerun()

        st.markdown("---")
        st.markdown("**📂 上传 UN Comtrade / 海关双边贸易 CSV（零手工填参）**")
        trade_tpl = (
            "exporter,importer,value_usd_bn,note\n"
            "USA,NLD,12.5,LNG 液化气出口\n"
            "USA,DEU,9.8,液化气与化工原料\n"
            "NLD,DEU,14.2,西欧枢纽管网转运\n"
            "QAT,JPN,11.6,卡塔尔长期合约\n"
            "AUS,CHN,18.4,澳大利亚海运供应\n"
        )
        st.download_button(
            "⬇ 下载双边贸易 CSV 模板",
            trade_tpl,
            file_name="un_comtrade_bilateral_template.csv",
            mime="text/csv",
            key="trade_csv_tpl_dl",
            width="stretch",
        )
        trade_up = st.file_uploader(
            "上传贸易 CSV（支持 UN Comtrade primaryValue 或 value_usd_bn）",
            type=["csv"],
            key="trade_csv_uploader",
        )
        if trade_up is not None:
            if st.button("📥 编译海关 CSV 并载入沙盘", width="stretch", key="trade_csv_load_btn"):
                try:
                    raw_b = trade_up.getvalue()
                    try:
                        t_txt = raw_b.decode("utf-8-sig")
                    except UnicodeDecodeError:
                        t_txt = raw_b.decode("gbk", errors="replace")
                    matrix = trade_data.parse_trade_csv_text(t_txt, name=Path(trade_up.name).stem)
                    payload, audit = trade_data.build_card_from_trade(
                        matrix, epicenter=matrix.default_epicenter, shock_mode=mode
                    )
                    card_obj = card_store._card_from_payload(
                        payload, None, tuple(audit["validation_errors"]), tuple(audit["validation_warnings"])
                    )
                    st.session_state["_sim_epoch"] = int(st.session_state.get("_sim_epoch", 0)) + 1
                    st.session_state["_card_time"] = {
                        "steps": card_obj.steps,
                        "step_days": card_obj.step_days,
                        "label": card_obj.label,
                    }
                    st.session_state["_autorun"] = True
                    st.session_state["_card_shock"] = card_obj.epicenter
                    st.session_state["_enable_feedback_next"] = True
                    state.set_original(card_store.as_sandbox_data(card_obj, profile), profile)
                    st.rerun()
                except Exception as exc:
                    st.error(f"贸易 CSV 解析失败：{exc}")


def _render_supply_chain_builder_panel(profile: Profile) -> None:
    """企业版专属：内置多跳行业供应链矩阵一键建图 + 自有 ERP/BOM 供应链 CSV 导入。"""
    with st.expander("🏭 真实企业供应链矩阵一键建图（多跳非星型 / CSV）"):
        from . import supply_chain

        matrices = supply_chain.list_supply_chains()
        by_key = {m["key"]: m for m in matrices}
        st.caption(
            "内置 28 家上市公司公开年报财务基线（现金跑道 / 权益乘数 / 存货天数 / 固定成本刚性），"
            "一键生成非星型多跳产业链图谱与平行大客户砍单回流边（demand_loss）。"
        )
        if matrices:
            chosen_m = st.selectbox(
                "选择内置行业供应链矩阵",
                [m["key"] for m in matrices],
                format_func=lambda k: by_key[k]["label"],
                key="ent_matrix_pick",
            )
            mode = st.selectbox(
                "企业冲击模式",
                list(supply_chain.VALID_SHOCK_MODES),
                index=list(supply_chain.VALID_SHOCK_MODES).index(
                    by_key[chosen_m].get("default_shock_mode", "supply_disruption")
                ),
                format_func=lambda v: {
                    "supply_disruption": "上游核心断点断供（physical + 单源占比）",
                    "credit_crunch": "180天账期拉长 / 现金流挤兑（cash_runway）",
                    "customer_churn": "大客户砍单 / 准入收紧（market_access + 回流）",
                    "regulatory_squeeze": "行业强监管 / 合规加码（approved_capacity）",
                }[v],
                key="ent_mode_pick",
            )
            if st.button("🏭 编译并载入多跳供应链图谱", width="stretch", key="ent_build_load_btn"):
                matrix = supply_chain.load_supply_chain(chosen_m)
                payload, audit = supply_chain.build_card_from_supply_chain(
                    matrix,
                    epicenter=matrix.default_epicenter,
                    shock_mode=mode,
                )
                card_obj = card_store._card_from_payload(
                    payload, None, tuple(audit["validation_errors"]), tuple(audit["validation_warnings"])
                )
                st.session_state["_sim_epoch"] = int(st.session_state.get("_sim_epoch", 0)) + 1
                st.session_state["_card_time"] = {
                    "steps": card_obj.steps,
                    "step_days": card_obj.step_days,
                    "label": card_obj.label,
                }
                st.session_state["_autorun"] = True
                st.session_state["_card_shock"] = card_obj.epicenter
                st.session_state["_enable_feedback_next"] = True
                state.set_original(card_store.as_sandbox_data(card_obj, profile), profile)
                st.rerun()

        st.markdown("---")
        st.markdown("**📂 导入本公司 ERP / BOM 供应商-客户 CSV**")
        sample_csv = (
            "supplier,customer,annual_usd_bn,relation_type,note\n"
            "TSMC,NVDA,28.5,supply_chain,先进制程单源代工\n"
            "SKHYNIX,NVDA,18.0,supply_chain,HBM3E 主力供应\n"
            "NVDA,FOXCONN,36.0,supply_chain,AI 机柜核心配额\n"
            "NVDA,SMCI,13.5,capital_flow,芯片预付款与现金跑道约束\n"
            "FOXCONN,MSFT,28.0,supply_chain,云巨头整机交付\n"
            "NVDA,AMD,7,competition,算力芯片替代竞争\n"
        )
        st.download_button(
            "⬇ 下载企业供应链 CSV 模板",
            sample_csv,
            file_name="enterprise_supply_chain_template.csv",
            mime="text/csv",
            key="ent_csv_tpl_dl",
            width="stretch",
        )
        uploaded = st.file_uploader(
            "上传企业供需 CSV（列：supplier, customer, annual_usd_bn）",
            type=["csv"],
            key="ent_csv_uploader",
        )
        fin_tpl = (
            "id,label,annual_revenue_usd_bn,cogs_usd_bn,depreciation_usd_bn,fixed_opex_usd_bn,cash_usd_bn,total_assets_usd_bn,total_equity_usd_bn,inventory_usd_bn\n"
            "TSMC,台积电,90.1,41.4,19.8,10.2,68.0,198.0,132.0,9.3\n"
            "NVDA,英伟达,130.5,32.6,1.9,16.4,43.2,111.6,79.3,7.1\n"
            "FOXCONN,工业富联/鸿海,210.0,196.0,4.2,6.8,31.0,125.0,46.0,21.5\n"
        )
        st.download_button(
            "⬇ 下载上市公司财报明细 CSV 模板（自动反推固定成本率/库存/杠杆）",
            fin_tpl,
            file_name="firm_financials_template.csv",
            mime="text/csv",
            key="ent_fin_tpl_dl",
            width="stretch",
        )
        fin_uploaded = st.file_uploader(
            "可选：上传财报明细 CSV（自动用会计公式反推 fixed_cost_share，零手工估算）",
            type=["csv"],
            key="ent_fin_csv_uploader",
        )
        if uploaded is not None:
            csv_mode = st.selectbox(
                "CSV 导入冲击模式",
                list(supply_chain.VALID_SHOCK_MODES),
                format_func=lambda v: {
                    "supply_disruption": "上游断点断供（physical）",
                    "credit_crunch": "账期现金流挤兑（cash_runway）",
                    "customer_churn": "大客户砍单（market_access）",
                    "regulatory_squeeze": "行业强监管（approved_capacity）",
                }[v],
                key="ent_csv_mode_pick",
            )
            if st.button("📥 编译 CSV 并载入企业沙盘", width="stretch", key="ent_csv_load_btn"):
                try:
                    from . import financial_impact

                    raw_bytes = uploaded.getvalue()
                    try:
                        csv_text = raw_bytes.decode("utf-8-sig")
                    except UnicodeDecodeError:
                        csv_text = raw_bytes.decode("gbk", errors="replace")
                    firm_overrides = None
                    if fin_uploaded is not None:
                        f_bytes = fin_uploaded.getvalue()
                        try:
                            f_text = f_bytes.decode("utf-8-sig")
                        except UnicodeDecodeError:
                            f_text = f_bytes.decode("gbk", errors="replace")
                        firm_overrides = financial_impact.parse_firm_financials_csv(f_text)
                    matrix = supply_chain.parse_supply_chain_csv(csv_text, name=Path(uploaded.name).stem)
                    payload, audit = supply_chain.build_card_from_supply_chain(
                        matrix, shock_mode=csv_mode, firm_overrides=firm_overrides
                    )
                    card_obj = card_store._card_from_payload(
                        payload, None, tuple(audit["validation_errors"]), tuple(audit["validation_warnings"])
                    )
                    st.session_state["_sim_epoch"] = int(st.session_state.get("_sim_epoch", 0)) + 1
                    st.session_state["_card_time"] = {
                        "steps": card_obj.steps,
                        "step_days": card_obj.step_days,
                        "label": card_obj.label,
                    }
                    st.session_state["_autorun"] = True
                    st.session_state["_card_shock"] = card_obj.epicenter
                    st.session_state["_enable_feedback_next"] = True
                    state.set_original(card_store.as_sandbox_data(card_obj, profile), profile)
                    st.rerun()
                except Exception as exc:
                    st.error(f"CSV 解析失败：{exc}")


def _render_glossary(profile: Profile) -> None:
    """侧栏术语速查：表格列头的问号是悬停提示，这里给可点击的完整版。"""
    with st.popover("📖 术语速查（全部指标怎么读）", use_container_width=True):
        st.caption("表格列头的小问号是悬停提示；这里是完整版，可逐条点开。")
        try:
            manual_stats = manual_kb.stats()
            st.caption(
                f"系统手册库：{manual_stats['documents']} 篇 / "
                f"{manual_stats['chunks']} 段。璇玑回答用法、机制、判据类问题时以 [M#] 引用它；"
                "往 data/manual 加文档会自动入库。"
            )
        except Exception:  # 手册库不可用不影响术语表
            pass
        with st.container(height=420):
            for group, names in glossary.GROUPS:
                st.markdown(f"**{group}**")
                for name in names:
                    st.markdown(f"**{name}**")
                    st.caption(glossary.explain(name))


def _render_kb_panel() -> None:
    """L1 本地史料库：默认关闭，开启后抽取与对话都会带证据并要求引用。"""
    with st.expander("📚 本地史料库（L1 · 可选）"):
        st.checkbox("启用检索与强制引用", key="kb_enabled")
        kb = _kb()
        info = kb.stats()
        st.caption(f"已入库 {info['documents']} 篇 / {info['chunks']} 段 · {info['size_kb']} KB")
        if not info["chunks"]:
            sample_dir = Path(DEFAULT_DOCS_DIR)
            samples = sorted(sample_dir.glob("*.md")) if sample_dir.exists() else []
            if samples:
                st.info(
                    f"仓库自带 {len(samples)} 篇示例史料（1973 / 1979 / 2022 + 录入模板）。"
                    "点下方「📂 扫描 data/docs 目录」即可一键入库，不必自己上传。"
                )

        uploads = st.file_uploader(
            "上传 .md / .txt 史料", type=["md", "txt"], accept_multiple_files=True, key="kb_uploads"
        )
        if st.button("📥 入库所选文件", width="stretch", disabled=not uploads):
            chunks = 0
            for item in uploads:
                text = item.getvalue().decode("utf-8", errors="ignore")
                _, added = kb.add_document(title=Path(item.name).stem, text=text, source=item.name)
                chunks += added
            st.success(f"已入库 {len(uploads)} 篇 / {chunks} 段")
            st.rerun()
        if st.button("📂 扫描 data/docs 目录", width="stretch"):
            documents, chunks = kb.add_directory(DEFAULT_DOCS_DIR)
            if chunks:
                st.success(f"扫描完成：{documents} 篇 / 新增 {chunks} 段")
                st.rerun()
            else:
                st.info("data/docs 下没有新增内容（目录不存在或内容已全部入库）。")

        if info["chunks"]:
            with st.popover("查看已入库史料"):
                _table(kb.documents())
            st.caption("引用编号形如 [E12]；回答中无法溯源的编号会被自动剔除。")


def _kb() -> KnowledgeBase:
    """库路径可被 session_state 覆盖，便于测试与多项目隔离。"""
    return KnowledgeBase(st.session_state.get("kb_path") or DEFAULT_PATH)


def _active_kb() -> KnowledgeBase | None:
    if not st.session_state.get("kb_enabled"):
        return None
    kb = _kb()
    return kb if kb.stats()["chunks"] else None


def _retrieve(query: str, entities: Sequence[str] = ()) -> list[Hit]:
    kb = _active_kb()
    if kb is None or not (query or "").strip():
        return []
    return kb.search(query, limit=6, entities=entities)


def _match_card(query: str, profile: Profile) -> card_store.CardMatch | None:
    """卡片优先：只在该档案的「已签核且无错误」卡片里找。"""
    if not (query or "").strip():
        return None
    cards, _ = card_store.load_cards(card_store.CARDS_DIR, include_draft=False, kb=_active_kb())
    usable = [card for card in cards if card.serves(profile.key) and card.usable]
    return card_store.match_card(query, usable)


def _render_card_panel(profile: Profile, api_key: str) -> None:
    """事件卡片：起草 → 签核 → 载入沙盘 / 进回测。"""
    kb = _active_kb()
    cards, problems = card_store.load_cards(card_store.CARDS_DIR, include_draft=True, kb=kb)
    with st.expander("🗂 事件卡片（史料 → 图谱 → 回测）"):
        st.caption("卡片是史料与图谱之间的编译层：字段级引用、可签核。签核后才能载入沙盘或进入回测。")
        st.checkbox(
            "载入卡片后自动推演",
            value=True,
            key="autorun_enabled",
            help="关闭后，载入卡片只加载数据：需要自己选震中并点「🚀 运转平行宇宙沙盘」。",
        )
        if problems:
            st.warning("；".join(problems[:3]) + ("…" if len(problems) > 3 else ""))

        mine = [card for card in cards if card.serves(profile.key)]
        if not mine:
            st.info("当前档案还没有卡片，可从下方沙盘起草一张。")
        else:
            visible = mine
            if profile.country_scale:
                topic_icons = {
                    "地缘博弈": "🌍 地缘博弈",
                    "宏观金融": "💹 宏观金融",
                    "社会议题": "👥 社会议题",
                }
                counts = {t: 0 for t in card_store.CARD_TOPICS}
                for c in mine:
                    t = card_store.card_topic(c)
                    counts[t] = counts.get(t, 0) + 1
                topic_choices = [f"全部 ({len(mine)})"] + [
                    f"{topic_icons.get(t, t)} ({counts.get(t, 0)})"
                    for t in card_store.CARD_TOPICS
                    if counts.get(t, 0) > 0
                ]
                picked_topic_lbl = st.selectbox(
                    "主题分类筛选",
                    topic_choices,
                    key=f"card_topic_filter_{profile.key}",
                    help="按「地缘博弈 / 宏观金融 / 社会议题」快速筛选卡片，无需切换应用。",
                )
                if not picked_topic_lbl.startswith("全部"):
                    sel_topic = next(
                        (t for t in card_store.CARD_TOPICS if t in picked_topic_lbl),
                        "",
                    )
                    if sel_topic:
                        visible = [c for c in mine if card_store.card_topic(c) == sel_topic]
            options = {
                (
                    f"[{card_store.card_topic(card)}] {card.label} · {_STATUS_TEXT.get(card.status, card.status)} v{card.version}"
                    if profile.country_scale
                    else f"{card.label} · {_STATUS_TEXT.get(card.status, card.status)} v{card.version}"
                ): card
                for card in visible
            }
            chosen = st.selectbox("选择卡片", list(options), key=f"card_pick_{profile.key}")
            card = options[chosen]
            col_load, col_verify, col_delete = st.columns(3)
            # 情景卡（无 ground_truth 的草稿）允许载入沙盘：它不参与回测，也就不会污染基准集
            loadable = card.usable or (card.status == "draft" and not card.errors and not card.ground_truth)
            with col_load:
                if st.button("📥 载入", width="stretch", disabled=not loadable, help="把卡片编译成图谱并载入沙盘"):
                    # 时间尺度跟着卡片走：换 epoch 让滑块以卡片假设重建
                    st.session_state["_sim_epoch"] = int(st.session_state.get("_sim_epoch", 0)) + 1
                    st.session_state["_card_time"] = {
                        "steps": card.steps,
                        "step_days": card.step_days,
                        "label": card.label,
                    }
                    st.session_state["_autorun"] = bool(st.session_state.get("autorun_enabled", True))
                    st.session_state["_card_shock"] = card.epicenter
                    state.set_original(card_store.as_sandbox_data(card, profile), profile)
                    st.rerun()
            with col_verify:
                if st.button("✅ 签核", width="stretch", disabled=card.status == "verified"):
                    try:
                        payload = card_store.verify_payload(card.to_payload(), kb=kb)
                        card_store.save_card(payload, kb=kb)
                        st.success(f"已签核 v{payload['version']}")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"签核失败：{exc}")
            with col_delete:
                if st.button("🗑 删除", width="stretch", disabled=card.path is None):
                    Path(card.path).unlink(missing_ok=True)  # type: ignore[arg-type]
                    st.rerun()
            if card.errors:
                st.error("；".join(card.errors[:3]))
            with st.popover("查看卡片内容"):
                st.json(card.to_payload())

        st.markdown("---")
        draft_ph = (
            "如：2026 台海半导体断供"
            if profile.country_scale
            else "如：2026 新能源供应链账期挤兑与现金流压力测试"
        )
        title = st.text_input("事件名称（用于起草）", key=f"card_title_{profile.key}", placeholder=draft_ph)
        can_draft = bool(state.get_mutated() and title.strip())
        if st.button("✍️ 从当前沙盘起草", width="stretch", disabled=not can_draft):
            hits = _retrieve(title)
            payload = card_store.draft_from_graph(
                state.get_mutated() or {}, profile, title.strip(), hits, api_key=api_key
            )
            try:
                path = card_store.save_card(payload, kb=kb)
            except ValueError as exc:
                st.error(f"草稿保存失败：{exc}")
            else:
                st.success(f"草稿已保存：{path.name}（缺证据的字段会在签核时被拒绝）")
                st.rerun()
        if not st.session_state.get("kb_enabled"):
            st.caption("提示：开启本地史料库并检索到证据后，起草会自动挂上 [E12] 引用。")


def _render_collector_inputs(profile: Profile) -> CollectorInput:
    if not ENABLE_GDELT_UI or not profile.supports_gdelt:
        st.caption(
            "情报源：**联网检索**（模型联网检索 + 本地史料库命中）。"
            "若提问命中已签核卡片，则直接编译卡片、不调用模型——可复现且零幻觉。"
        )
        return _render_gemini_inputs(profile)

    sources = [SOURCE_GEMINI, SOURCE_GDELT, SOURCE_HYBRID]
    source = st.radio("情报源", sources, key="intel_source")
    if source == SOURCE_GEMINI:
        return _render_gemini_inputs(profile)

    watchlist = st.text_input(
        "关注国家（三字码，逗号分隔；留空=全球高频对）",
        profile.gdelt_watchlist,
        key="gdelt_watchlist",
    )
    windows = st.slider("回溯窗口数（每窗 15 分钟）", 1, 12, 8, key="gdelt_windows")
    codes = tuple(code.strip().upper() for code in watchlist.split(",") if code.strip())
    query = ""
    if source == SOURCE_HYBRID:
        query = st.text_area("赋权与叙事目标", profile.default_query, key="hybrid_query")
        st.caption("拓扑与边权由事件库固定，模型只负责国力/杠杆等属性，结构结论不受幻觉影响。")
    return CollectorInput(source=source, query=query, watchlist=codes, windows=int(windows))


def _render_gemini_inputs(profile: Profile) -> CollectorInput:
    """默认示例用 placeholder 呈现（灰色、不显眼），留空时仍按示例执行。

    之前是把示例直接写成 value，看起来像"已经填好并且很重要"，压过了真正要用户改的那一栏。
    改成 placeholder 后：不填 = 用示例跑；想改就直接覆盖。
    """
    if not profile.supports_time_window:
        query = st.text_input(
            profile.query_label, value="", placeholder=profile.default_query, key="query"
        )
        return CollectorInput(source=SOURCE_GEMINI, query=query.strip() or profile.default_query)

    mode = st.radio("选择分析模式", ["实时动态嗅探", "历史事件回溯"], key="intel_mode")
    if mode == "历史事件回溯":
        time_window = st.text_input(
            "历史时间窗口", value="", placeholder=profile.default_time_window, key="time_window"
        )
        query = st.text_area(
            profile.query_label, value="", placeholder=profile.default_query, key="query_history"
        )
        return CollectorInput(
            source=SOURCE_GEMINI,
            query=query.strip() or profile.default_query,
            time_window=time_window.strip() or profile.default_time_window,
        )
    query = st.text_area(
        profile.query_label,
        value="",
        placeholder=profile.default_query,
        key="query_live",
        height=100,
    )
    return CollectorInput(source=SOURCE_GEMINI, query=query.strip() or profile.default_query)


def _collect(profile: Profile, api_key: str, spec: CollectorInput) -> None:
    if spec.source == SOURCE_GEMINI:
        # 卡片优先：命中已签核卡片就直接编译，不调用模型（可复现、零幻觉）
        if st.session_state.get("card_first", True):
            match = _match_card(spec.query, profile)
            if match is not None:
                state.set_original(card_store.as_sandbox_data(match.card, profile), profile)
                st.rerun()
                return
        if not api_key:
            st.warning("请先输入 API Key。")
            return
        evidence = _retrieve(spec.query)
        with st.spinner(f"系统正锁定【{spec.time_window}】进行深度网络解析..."):
            try:
                data = fetch_intelligence_graph(
                    api_key, profile, spec.query, spec.time_window, evidence=evidence
                )
            except Exception as exc:
                st.error(f"解析失败：请检查网络或 API Key。详细错误: {exc}")
                return
        state.set_original(data, profile)
        st.rerun()
        return

    with st.spinner(f"正在抓取 GDELT 最近 {spec.windows} 个窗口的双边事件..."):
        try:
            data = gdelt.fetch_event_graph(profile, watchlist=spec.watchlist, windows=spec.windows)
        except Exception as exc:
            st.error(f"GDELT 抓取失败：{exc}")
            return

    if spec.source == SOURCE_HYBRID:
        if not api_key:
            st.warning("混合模式需要 Gemini API Key 来赋权。")
            return
        evidence = _retrieve(spec.query)
        with st.spinner("正在为事件库节点赋权（不改变拓扑）..."):
            try:
                attributes = fetch_node_attributes(api_key, profile, data, spec.query, evidence=evidence)
                data = merge_attributes(data, attributes, profile, evidence=evidence)
            except Exception as exc:
                st.error(f"赋权失败：{exc}")
                return

    state.set_original(data, profile)
    st.rerun()


def _render_intervention(profile: Profile) -> None:
    data: dict[str, Any] = state.get_mutated() or {}
    version = state.revision()  # 数据每次变更，编辑器控件 key 随之刷新
    st.header("2. ⚡ 上帝之手 (篡改变量)")

    st.subheader("✂️ 切断连线")
    edges = data.get("edges", [])
    if edges:
        edge_labels = {node["id"]: node.get("label", node["id"]) for node in data.get("nodes", [])}
        edge_types = {style.key: style.label for style in profile.relations}
        options = {
            f"{edge_labels.get(e['source'], e['source'])} ↔ "
            f"{edge_labels.get(e['target'], e['target'])}（{edge_types.get(e['type'], e['type'])}）": index
            for index, e in enumerate(edges)
        }
        choice = st.selectbox("选择要切断的双边关系:", list(options))
        if st.button("🚫 切断此关系", width="stretch"):
            index = options[choice]
            updated = copy.deepcopy(data)
            updated["edges"] = [edge for position, edge in enumerate(edges) if position != index]
            state.set_mutated(updated)
            st.rerun()
    else:
        st.info("网络已完全断裂。")

    st.subheader("💉 修改节点属性")
    nodes = data.get("nodes", [])
    node_map = {node["label"]: node for node in nodes}
    chosen = st.selectbox("选择节点:", list(node_map))
    node = node_map[chosen]

    _label_with_help(
        profile.power_label,
        profile.power_desc,
        extra="取值范围 1 – 100；填了 gdp_usd_tn 时会由 GDP 换算，此处滑块即为换算结果。",
        key=f"help_power_{version}_{node['id']}",
    )
    updates: dict[str, float] = {
        "power": st.slider(
            profile.power_label,
            1,
            100,
            int(round(float(node.get("power", 50)))),
            key=f"edit_power_{version}_{node['id']}",
            label_visibility="collapsed",
        )
    }
    for field in profile.node_fields:
        value, derived = field.resolve(node) if field.derived_by else (float(field.read(node)), None)
        if derived is not None:
            st.caption(f"{field.tooltip} = {value:.0f} {field.unit}（{derived.formula}；依据 {derived.basis}）")
            updates[field.name] = value
        else:
            updates[field.name] = _field_slider(field, node, version)

    if st.button("💾 注入变量", width="stretch"):
        updated = copy.deepcopy(data)
        for item in updated["nodes"]:
            if item["id"] != node["id"]:
                continue
            item["power"] = int(updates["power"])
            for field in profile.node_fields:
                item[field.name] = (
                    int(updates[field.name]) if field.type == "int" else round(float(updates[field.name]), 2)
                )
        state.set_mutated(updated)
        st.rerun()

    if st.button("⏪ 撤销干涉 (回归正史)", width="stretch"):
        if state.restore_original():
            st.rerun()
        else:
            st.warning("暂无原始情报可回归。")


def _label_with_help(label: str, help_text: str, *, extra: str = "", key: str = "") -> None:
    """字段标签 + 右侧问号：点开才解释，不占版面。

    之前说明只藏在 tooltip 里（hover 才出现，触屏基本看不到）；
    现在改成可点击的 popover——想了解的点一下，不想看的完全不打扰。
    """
    col_text, col_help = st.columns([12, 1], vertical_alignment="center")
    with col_text:
        st.markdown(
            f"<div style='font-size:0.875rem;line-height:1.4;opacity:0.92;'>{label}</div>",
            unsafe_allow_html=True,
        )
    with col_help:
        with st.popover("❓", help="点击查看说明"):
            st.markdown(f"**{label}**")
            st.markdown(help_text or "暂无说明。")
            if extra:
                st.caption(extra)


#: 机制坐标表的五个列名（顺序即显示顺序）。
#:
#: 必须与 ``glossary.TERMS`` 的键**逐字一致**——``_table`` 是靠列名自动挂术语解释的。
#: 名字差一个字，问号就静默消失，而「这一列没有解释」和「这一列不存在」在界面上
#: 长得一模一样，没人会去查。所以测试里既钉「每个列名都有解释」，也钉
#: 「不许再出现旧的『对峙成本』」——旧名会被读成地缘对峙。
COORD_COLUMNS = ("价格份额", "劳资对峙成本", "监管成本", "缓冲（年）", "补偿供给")


def _numbered(items: list[str]) -> str:
    """多个差异项编号列出。实现放在 ``analogue.format_items``，界面与报告共用一份。"""
    return analogue.format_items(items)


def _table(rows: list[dict[str, Any]], **kwargs: Any) -> None:
    """渲染表格，并给已登记的列名挂上术语解释（列头出现问号，悬停/聚焦可看）。"""
    config: dict[str, Any] = {}
    if rows:
        columns = set(rows[0].keys())
        config = {
            name: st.column_config.Column(name, help=text)
            for name, text in glossary.TERMS.items()
            if name in columns
        }
    st.dataframe(rows, hide_index=True, column_config=config, **kwargs)


def _field_slider(field: NodeField, node: dict[str, Any], version: int) -> float:
    current = field.read(node)
    unit = str(field.unit or "").strip()
    # 单位本身带括号时（如「分（100 = 完全垄断）」）不再套一层，避免出现双重括号
    if not unit:
        label = field.tooltip
    elif "（" in unit:
        label = f"{field.tooltip} · {unit}"
    else:
        label = f"{field.tooltip}（{unit}）"
    _label_with_help(
        label,
        field.description,
        extra=f"取值范围 {field.slider_min} – {field.slider_max}"
        + (f" {field.unit}" if field.unit else "")
        + f"；量纲 {field.dimension}",
        key=f"help_{field.name}_{version}_{node['id']}",
    )
    if field.type == "int":
        return float(
            st.slider(
                label,
                int(field.slider_min),
                int(field.slider_max),
                int(current),
                int(field.slider_step),
                key=f"edit_{field.name}_{version}_{node['id']}",
                label_visibility="collapsed",
            )
        )
    return float(
        st.slider(
            label,
            float(field.slider_min),
            float(field.slider_max),
            float(current),
            float(field.slider_step),
            key=f"edit_{field.name}_{version}_{node['id']}",
            label_visibility="collapsed",
        )
    )


# ==========================================
# 主区：推演控制 + 图谱 + 报告 + 参谋
# ==========================================
def _render_sandbox(profile: Profile, api_key: str, data: dict[str, Any]) -> None:
    st.markdown("### 🔍 推演控制面板")
    notice = card_store.evidence_notice(data.get("provenance"))
    if notice:
        level, text = notice
        (st.warning if level == "warning" else st.info)(text)
    #: 同类先验（2026-12-05）：把"我拍的这个数"变成"同类案例的区间是多少、
    #: 你落在哪"。它问的是输入，不是结论——所以放在载入卡片处，而不是损害表下。
    card_key = str((data.get("provenance") or {}).get("card") or "")
    for warning in _prior_warnings(card_key, _cards_stamp()):
        st.info(f"**同类先验**：{warning}")
    col_target, col_model = st.columns([1, 1])
    with col_target:
        # 不设 key：选项随新沙盘变化时自动归零，避免旧选中值不在候选集中
        # 选项值仍是节点 id（下游要用），但显示中文名——原始 id（N1/N2）对使用者没有意义
        node_labels = {node["id"]: node.get("label", node["id"]) for node in data["nodes"]}
        shock_options = ["无"] + [node["id"] for node in data["nodes"]]
        # 载入卡片时默认选中卡片的震中，省掉"翻名单"这一步
        wanted = st.session_state.get("_card_shock") or "无"
        shock_index = shock_options.index(wanted) if wanted in shock_options else 0
        target = st.selectbox(
            "🎯 引爆危机的中心节点 (遭受极端制裁/断供/违约)",
            shock_options,
            index=shock_index,
            format_func=lambda value: "无（不推演）" if value == "无" else node_labels.get(value, value),
        )
    options = tx.available([field.name for field in profile.node_fields])
    labels = [option.label for option in options]
    default_index = next(
        (index for index, option in enumerate(options) if option.key == profile.transmission), 0
    )
    with col_model:
        chosen_label = st.selectbox("⚙️ 传导模型", labels, index=default_index, key="transmission_label")
    model_option = next(option for option in options if option.label == chosen_label)
    st.caption(f"模型口径：{model_option.description}")

    #: 地缘通道开关（2026-11-22）。**默认关闭**，且必须显式提示不可混比：
    #: 打开后补给线按禁运/阵营通电、出口被封会抬高受害方损害——
    #: 2014 俄禁令卡实测波兰 49.1% → 76.2%（+27.1pp），而核心常数
    #: `REROUTE_BLOCKED_UPLIFT = 0.6` 没有史料锚点。这种量级的开关若默认开，
    #: 全部 20 个历史案例的读数都会被悄悄改写。
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        geo_toggle_lbl = (
            "🧭 启用政治封锁通道（实验）"
            if profile.country_scale
            else "🔒 启用商业排他/断供封锁通道（实验）"
        )
        geo_on = st.toggle(
            geo_toggle_lbl,
            value=bool(st.session_state.get("geo_channels_toggle", False)),
            key="geo_channels_toggle",
            help="打开后：① 替代/转单边按禁运或排他约束通电；② 替代渠道被封会抬高受害方损害。"
            "幅度常数没有史料锚点，引用时必须同时给出关闭时的对照数。",
        )
    with col_t2:
        if st.session_state.pop("_enable_feedback_next", False):
            st.session_state["feedback_cascade_toggle"] = True
        if "feedback_cascade_toggle" not in st.session_state:
            st.session_state["feedback_cascade_toggle"] = False
        fb_toggle_lbl = (
            "🔄 启用双向需求回流级联（出口/市场反噬入图）"
            if profile.country_scale
            else "🔄 启用大客户砍单反向回流级联（订单反噬入图）"
        )
        feedback_on = st.toggle(
            fb_toggle_lbl,
            key="feedback_cascade_toggle",
            help="打开后，卡片中的 export_loss 与 type: demand_loss 边会以琥珀色虚线箭头平行挂载在主图上，"
            "实时结算定向反向需求/大客户营收损失及二阶供应商传染（绝不覆盖原有正向边）。",
        )
    tx.TransmissionModel.geo_channels = geo_on
    if geo_on:
        st.warning(
            "已启用政治封锁通道：**本页读数不可与关闭时混比**。"
            "实测同一张卡（2014 俄禁令）波兰 49%→76%，差额来自一个未锚常数。"
            "引用时必须同时给出关闭时的数。"
        )

    # 载入卡片时把时间尺度对齐到卡片假设：换 widget key（epoch）而不改 state，
    # 否则 Streamlit 会报"既给了默认值又设了 session_state"的告警
    epoch = int(st.session_state.get("_sim_epoch", 0))
    card_time = st.session_state.get("_card_time") or {}
    default_steps = max(1, min(24, int(card_time.get("steps", 6))))
    default_days = max(1, min(365, int(card_time.get("step_days", profile.step_days))))

    col_steps, col_seed, col_days = st.columns([2, 1, 1])
    with col_steps:
        steps = st.slider("⏳ 仿真传导周期", 1, 24, default_steps, key=f"sim_steps_{epoch}")
    with col_seed:
        seed = st.number_input("🎲 随机种子", min_value=0, max_value=999_999, value=42, step=1, key="sim_seed")
    with col_days:
        step_days = st.number_input(
            "📅 每步天数",
            min_value=1,
            max_value=365,
            value=default_days,
            step=5,
            key=f"step_days_{epoch}",
            help="一个仿真步长代表多少天。冲击与缓冲按同一时间尺度折算，改这个值等于改推演的时间分辨率。",
        )

    shock = None if target == "无" else target
    model = state.ensure_model(
        data,
        profile,
        shock_target=shock,
        seed=int(seed),
        transmission_key=model_option.key,
        step_days=int(step_days),
        feedback_cascade=feedback_on,
    ).model
    if feedback_on:
        if model.feedback_edges:
            st.info(
                f"已启用双向需求回流级联：当前挂载 **{len(model.feedback_edges)} 条** 平行有向回流边"
                "（图谱中以琥珀色虚线箭头表示，不覆盖原有正向供给/制裁边）。"
            )
        else:
            st.caption("已开启双向需求回流级联，但当前图谱未声明 `export_loss` 或 `type: demand_loss` 边。")

    band = _analogue_band_of(card_key, model.transmission.key, _cards_stamp())
    if band:
        from . import analogue

        pool_n = _pool_size_of(card_key, _cards_stamp())
        with st.expander(
            f"🔗 历史同构并列带（{len(band)} 例 / 池 {pool_n}，成员不得排序）"
        ):
            if pool_n < analogue.MIN_POOL:
                st.warning(
                    f"同工具历史池不足 {analogue.MIN_POOL} 例：这些候选只能当弱证据，"
                    "不能单独支撑结论。"
                )
            if st.button(
                "计算 5 模型命中（约 10–20 秒）",
                key=f"robust_{card_key}",
                help="默认只显示当前模型的点估计；这里按 5 个传导模型各跑一次。",
            ):
                with st.spinner("跑 5 个传导模型..."):
                    rows = _model_hits_of(tuple(item[-1] for item in band))
                    st.session_state[f"model_hits_{card_key}"] = {
                        key: (hits, total) for key, hits, total in rows
                    }
            hits_map = st.session_state.get(f"model_hits_{card_key}") or {}
            for distance, label, shock_type, instrument, anchor, anchor_text, key in band:
                overlap = (
                    f" · 自身 overlap@3 {anchor:.2f}（{anchor_text}）"
                    if anchor is not None
                    else ""
                )
                model_text = ""
                if key in hits_map:
                    hits, total = hits_map[key]
                    model_text = (
                        f" · 模型命中 {hits}/{total}"
                        f"（{analogue.anchor_verdict(hits, total)}）"
                    )
                st.write(
                    f"- {label}（{distance:.3f}｜{instrument or '未标工具'}/{shock_type}）"
                    f"{overlap}{model_text}"
                )
            if len(band) > 1:
                st.caption(
                    "距离差 < 0.05 视为并列：这里列出的是**候选带**，不是排名；"
                    "「第一个」不等于「最像」。overlap 分档沿用回测阈值："
                    "≥0.66 方向命中、≥0.33 部分命中、<0.33 未命中（不可单独作证据）。"
                )

    if card_key:
        with st.expander("🧭 历史同构推演对照（原卡假设 vs 同类历史先验）"):
            st.caption(
                "把本卡偏离历史同类的字段在内存副本上夹回同类边界/中位（绝不写回原卡），"
                "同模型同种子重跑一遍，检验名次与受损幅度是否对偏离值敏感。"
            )
            if st.button(
                "🧪 运行历史同构先验对照",
                key=f"analogue_sim_run_{card_key}_{model.transmission.key}",
            ):
                from . import analogue_sim

                with st.spinner("正在执行历史同构四段式推演对照…"):
                    st.session_state[f"analogue_sim_{card_key}_{model.transmission.key}"] = (
                        analogue_sim.run_analogue_simulation(
                            card_key,
                            model_key=model.transmission.key,
                            allow_fact=True,
                            check_robust=True,
                        )
                    )
            sim_rep = st.session_state.get(f"analogue_sim_{card_key}_{model.transmission.key}")
            if sim_rep is not None:
                from . import analogue_sim

                st.markdown(analogue_sim.format_markdown(sim_rep))

        with st.expander("🛡️ 对象脆弱性与暴露解剖（依赖边消融 + 参数悬崖扫频）"):
            st.caption(
                "围绕单个主体做防御性压力测试：逐条切断关联边实测咽喉贡献，对保护参数做 ±50% 悬崖扫频，"
                "并用历史同构检验角色是否对齐（绝不把规则制定方当受害者）。"
            )
            actor_ids = [str(node["id"]) for node in data["nodes"]]
            chosen_actor = st.selectbox(
                "选择解剖对象",
                actor_ids,
                key=f"exposure_actor_{card_key}",
                format_func=lambda nid: node_labels.get(nid, nid),
            )
            if st.button(
                "🔎 解剖该对象弱点与韧性杠杆",
                key=f"exposure_run_{card_key}_{model.transmission.key}",
            ):
                from . import exposure

                with st.spinner("正在执行依赖边消融与参数悬崖扫频…"):
                    st.session_state[f"exposure_diag_{card_key}_{chosen_actor}_{model.transmission.key}"] = (
                        exposure.diagnose_target(
                            card_key,
                            chosen_actor,
                            model_key=model.transmission.key,
                            allow_fact=True,
                            check_robust=True,
                        )
                    )
            diag_rep = st.session_state.get(
                f"exposure_diag_{card_key}_{chosen_actor}_{model.transmission.key}"
            )
            if diag_rep is not None:
                from . import exposure

                st.markdown(exposure.format_diagnosis_markdown(diag_rep))

    # 载入卡片后自动跑一次：点一下卡片就直接落在"有结果"的页面上
    # 始终预留固定占位槽位，避免下次 rerun 时 _autorun 消失导致下方所有元素 delta 索引位移，
    # 从而彻底消除长耗时请求期间下方出现灰暗重影面板（Streamlit stale element ghosting）的问题。
    autorun_slot = st.empty()
    if st.session_state.get("_autorun") and shock is not None and model.step_count == 0:
        st.session_state.pop("_autorun", None)
        with st.spinner("已按卡片假设自动推演…"):
            model.run(int(steps))
        card_label = (st.session_state.get("_card_time") or {}).get("label", "")
        shock_label = next(
            (node.get("label", node["id"]) for node in data["nodes"] if node["id"] == shock),
            shock,
        )
        autorun_slot.info(
            f"已切换到《{card_label}》：震中 → {shock_label}，周期 → {int(steps)} 步 × {int(step_days)} 天，"
            f"种子 {int(seed)}。\n\n"
            "**这是单次推演**；报告里的 overlap@3 与稳定性是 3 个种子的统计，两者数字不会完全相同。"
            "想换震中或看不同假设，改上方参数后点「🚀 运转平行宇宙沙盘」即可。"
        )

    col_run, col_reset, col_compare = st.columns(3)
    with col_run:
        if st.button("🚀 运转平行宇宙沙盘", width="stretch"):
            with st.spinner("系统动力学传导演算中..."):
                model.run(int(steps))
    with col_reset:
        if st.button("⏪ 重置推演", width="stretch", disabled=model.step_count == 0):
            state.reset_sim()
            st.rerun()
    compare_signature = state.comparison_signature(
        data, profile, shock, int(steps), int(seed), int(step_days)
    )
    with col_compare:
        if st.button("🔀 并行对比全部模型", width="stretch"):
            with st.spinner("正在用多种传导机制重跑同一张图..."):
                state.set_comparison(
                    compare_signature,
                    run_comparison(data, profile, shock, int(steps), int(seed), step_days=int(step_days)),
                )
    st.caption(
        f"已推演 {model.step_count} 个周期（每周期 {model.step_days} 天，合计 "
        f"{model.step_count * model.step_days} 天）· 再次点击可继续推进 · "
        f"修改震中/模型/种子/时间尺度/沙盘数据会自动重置"
    )
    card_time = st.session_state.get("_card_time")
    time_warn_slot = st.empty()
    if card_time and (
        int(steps) != int(card_time.get("steps", steps))
        or int(step_days) != int(card_time.get("step_days", step_days))
    ):
        time_warn_slot.warning(
            f"当前是 {int(steps)} 步 × {int(step_days)} 天（合计 {int(steps) * int(step_days)} 天），"
            f"与卡片《{card_time.get('label', '')}》的假设（{int(card_time['steps'])} 步 × "
            f"{int(card_time['step_days'])} 天）不一致——结果不能直接与该卡片的结论对照。"
        )

    with st.container():
        _render_comparison(state.get_comparison(compare_signature))
    _render_backtest()
    _render_analogue_panel()
    _render_ai_analogue(
        profile,
        data,
        shock=shock,
        steps=int(steps),
        seed=int(seed),
        step_days=int(step_days),
        transmission_key=model_option.key,
        api_key=api_key,
    )

    graph = model.snapshot()
    report = analyze(graph)

    col_graph, col_report = st.columns([13, 7])
    with col_graph:
        if profile.country_scale:
            tab_net, tab_map, tab_war, tab_prov = st.tabs(
                ["🕸 关系图谱", "🗺 沙盘地图", "♟️ 攻防政策推演室", "🔎 参数血统与财务账本"]
            )
            with tab_net:
                _embed_html(render_network_html(graph, report, profile), height=620)
            with tab_map:
                _render_sandbox_map(
                    data,
                    profile,
                    shock=shock,
                    steps=int(steps),
                    seed=int(seed),
                    step_days=int(step_days),
                    transmission_key=model_option.key,
                    anchor=_model_anchor(model),
                )
            with tab_war:
                _render_policy_warroom(
                    profile,
                    data,
                    model,
                    card_key=card_key,
                    shock=shock,
                    steps=int(steps),
                    seed=int(seed),
                    step_days=int(step_days),
                    transmission_key=model_option.key,
                    feedback_default=feedback_on,
                    node_labels=node_labels,
                )
            with tab_prov:
                _render_provenance_and_finance_tab(data, model, is_micro=False)
        else:
            tab_net, tab_fin, tab_map, tab_war, tab_consult = st.tabs(
                [
                    "🕸 产业链关系图谱",
                    "💰 财务可核算账本与体检",
                    "🗺 全球产业链地图",
                    "♟️ 商业攻防推演室",
                    "💼 咨询交付中心",
                ]
            )
            with tab_net:
                _embed_html(render_network_html(graph, report, profile), height=620)
            with tab_fin:
                _render_enterprise_health_tab(data, model)
            with tab_map:
                _render_sandbox_map(
                    data,
                    profile,
                    shock=shock,
                    steps=int(steps),
                    seed=int(seed),
                    step_days=int(step_days),
                    transmission_key=model_option.key,
                    anchor=_model_anchor(model),
                )
            with tab_war:
                _render_policy_warroom(
                    profile,
                    data,
                    model,
                    card_key=card_key,
                    shock=shock,
                    steps=int(steps),
                    seed=int(seed),
                    step_days=int(step_days),
                    transmission_key=model_option.key,
                    feedback_default=feedback_on,
                    node_labels=node_labels,
                )
            with tab_consult:
                _render_consulting_center_tab(
                    profile,
                    data,
                    card_key=card_key,
                    shock=shock,
                    steps=int(steps),
                    step_days=int(step_days),
                    transmission_key=model_option.key,
                    node_labels=node_labels,
                )
    with col_report:
        _render_report(profile, graph, report, model)

    _render_chat(
        profile,
        api_key,
        model,
        graph,
        report,
        card_key=str((data.get("provenance") or {}).get("card") or ""),
    )


def _render_sandbox_map(
    data: dict[str, Any],
    profile: Profile,
    *,
    shock: str | None,
    steps: int,
    seed: int,
    step_days: int,
    transmission_key: str,
    anchor: ledger.DamageAnchor | None = None,
) -> None:
    """沙盘地图：与拓扑图并列的第二个视角。

    为什么不复用 ``model`` 而是重跑：``build_scene`` 需要**每一帧**的损害，
    而 ``StrategicSandboxModel`` 只保留当前状态。给它加历史缓存会污染一个被
    回测和参数审计反复验证过的状态机；重跑一遍 0.001 秒/案例，拿到的轨迹与
    用户看到的那次完全一致（同一份 data、同一个 seed、同样的步数）。
    """
    try:
        scene = geomap.build_scene(
            data,
            profile,
            shock=shock,
            steps=steps,
            seed=seed,
            step_days=step_days,
            transmission_key=transmission_key,
            title=str(data.get("label") or ""),
        )
    except Exception as exc:  # 地图不能拖垮整个沙盘页
        st.error(f"地图渲染失败：{exc}")
        return
    _embed_html(geomap.render_html(scene), height=640)
    unit_hint = (
        f"圆内的数字为 **{anchor.badge}**"
        if anchor is not None and anchor.tier != "none"
        else "圆内的数字是折损百分比"
    )
    st.caption(
        f"示意投影：经纬网 + 点位 + 弧线，**不画国界**。{unit_hint}，"
        "拖动滑块或点播放可看逐帧传导；悬停任意点可看精确值与承接份额。"
    )
    if anchor is not None and anchor.tier == "unanchored_index" and anchor.saturation_examples:
        st.caption(f"📏 物理翻译：{'；'.join(anchor.saturation_examples)}（不代表 GDP/营收跌幅）。")
    if scene.unmapped:
        # 缺口必须可见：未定位的点不是「没有受影响」，而是「我们不知道它在哪」。
        st.warning(f"未定位 {len(scene.unmapped)} 个节点（无经纬度，未上图）：{'、'.join(scene.unmapped)}")


def _render_provenance_and_finance_tab(
    data: dict[str, Any],
    model: StrategicSandboxModel,
    *,
    is_micro: bool,
) -> None:
    """机构级参数血统客观率审计（Sourced vs Judgment）+ 财务可核算影响账本。"""
    from . import financial_impact

    prov = financial_impact.audit_provenance(data, calibration=data.get("calibration"))
    dmg_rows = model.damage_report() if model.step_count > 0 else []
    fin = financial_impact.compute_financial_impact(
        data,
        dmg_rows,
        epicenter=str(model.shock_target or ""),
        card_label=str((data.get("provenance") or {}).get("card") or ""),
        is_micro=is_micro,
        export_loss_entries=data.get("export_loss"),
    )

    st.markdown("#### 🔎 一、参数来源客观锚定率体检（拒绝拍脑袋调参）")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("参数客观锚定率", f"{prov.grounding_pct:.1f}%", prov.tier)
    k2.metric("公开/财报字段", f"{prov.sourced_count} 项")
    k3.metric("财报公式反推", f"{prov.derived_count} 项")
    k4.metric("人工判断校准", f"{prov.judgment_count} 项")

    if prov.warnings:
        for w in prov.warnings:
            st.warning(f"⚠ 高杠杆主观参数提醒：{w}")
    else:
        st.success("✅ 未检测到未锚定的高杠杆固定成本主观设定。")

    with st.expander("展开查看逐节点参数血统明细（公开基线 vs 财报反推 vs 判断值）"):
        _table(list(prov.per_node))

    st.markdown("---")
    st.markdown("#### 💰 二、财务可核算影响账本（营收区间 / EBIT 敏感度 / 现金跑道 / 触发时间窗）")
    if not dmg_rows:
        st.info("请先点击上方「▶ 运行平行宇宙沙盘」，系统将自动把无量纲压力分翻译为营收、毛利/EBIT 与现金跑道影响区间。")
        return

    f1, f2, f3, f4 = st.columns(4)
    f1.metric("财报锚定节点", f"{fin.anchored_nodes} / {fin.total_nodes}")
    f2.metric("受害方基准营收风险", f"${fin.total_rev_at_risk_usd_bn:.2f}B")
    f3.metric("EBIT 利润挤压合计", f"${fin.total_ebit_at_risk_usd_bn:.2f}B")
    f4.metric("震中反向丢单(独立账)", f"-${fin.epicenter_boomerang_usd_bn:.2f}B")

    fin_table = []
    for r in fin.rows:
        if r.rev_hit_base_usd_bn is not None:
            band = f"-${r.rev_hit_p10_usd_bn:.2f}B ~ -${r.rev_hit_base_usd_bn:.2f}B ~ -${r.rev_hit_p90_usd_bn:.2f}B"
        else:
            band = "未锚定营收"
        if r.base_runway_months is not None and r.stress_runway_months is not None:
            rw = f"{r.base_runway_months:.1f} → {r.stress_runway_months:.1f}月 (-{r.runway_shortened_months:.1f})"
        elif r.base_runway_months is not None:
            rw = f"{r.base_runway_months:.1f}月"
        else:
            rw = "—"
        fin_table.append(
            {
                "节点": r.entity,
                "角色": "⚡ 冲击源" if r.is_epicenter else r.role,
                "年营收($B)": f"{r.annual_rev_usd_bn:.1f}" if r.annual_rev_usd_bn is not None else "—",
                "营收影响区间 (P10-Base-P90)": band,
                "占总营收%": f"-{r.rev_hit_pct:.1f}%" if r.rev_hit_pct is not None else "—",
                "EBIT挤压($B)": f"-${r.ebit_hit_base_usd_bn:.2f}B" if r.ebit_hit_base_usd_bn is not None else "—",
                "利润率变化": f"{r.margin_drag_pp:+.1f}pp" if r.margin_drag_pp is not None else "—",
                "盈亏平衡红线": f"-{r.breakeven_rev_drop_pct:.1f}%" if r.breakeven_rev_drop_pct is not None else "—",
                "现金跑道压缩": rw,
                "触发时间窗": r.trigger_window,
                "固定成本血统": f"{r.fixed_cost_share:.0%} ({r.fixed_cost_provenance})",
            }
        )
    _table(fin_table)
    st.download_button(
        "⬇ 导出参数血统与财务可核算影响简报 (.md)",
        financial_impact.format_finance_and_provenance_markdown(prov, fin),
        file_name=f"finance_provenance_{fin.card_label or 'sandbox'}.md",
        mime="text/markdown",
        key=f"dl_fin_prov_{'micro' if is_micro else 'macro'}",
    )
    st.caption(" · ".join(fin.assumptions))


def _render_enterprise_health_tab(data: dict[str, Any], model: StrategicSandboxModel) -> None:
    """企业版专属：财务可核算影响账本 + 参数血统体检 + 四维亮灯诊断面板。"""
    from . import supply_chain

    _render_provenance_and_finance_tab(data, model, is_micro=True)
    st.markdown("---")
    st.markdown("#### 🏦 三、企业四维健康静态排雷表")
    st.caption(
        "按企业尺度四项硬指标（现金跑道 < 90 天、权益乘数 ≥ 3.2×、固定成本率 ≥ 65%、"
        "低库存叠加单源集中 / 大客户依赖 ≥ 45%）对当前产业链全部企业逐一排雷。"
    )
    rows = supply_chain.firm_health_table(data)
    if not rows:
        st.info("当前沙盘暂无企业节点数据。")
        return
    dmg_map = {str(r["id"]): float(r.get("damage_pct", 0.0)) for r in model.damage_report()} if model.step_count > 0 else {}
    health_anchor = _model_anchor(model)
    dmg_col_name = "脆弱度指数%" if health_anchor.tier == "unanchored_index" else "当前受损%"
    high_cnt = sum(1 for r in rows if "高危" in r["健康评级"])
    warn_cnt = sum(1 for r in rows if "承压" in r["健康评级"])
    ok_cnt = sum(1 for r in rows if "稳健" in r["健康评级"])
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("监测企业数", f"{len(rows)} 家")
    c2.metric("🔴 高危预警", f"{high_cnt} 家")
    c3.metric("🟡 承压关注", f"{warn_cnt} 家")
    c4.metric("🟢 财务稳健", f"{ok_cnt} 家")

    display_rows = []
    for r in rows:
        item = {
            "企业": r["企业"],
            "健康评级": r["健康评级"],
            "现金跑道(天)": r["现金跑道(天)"],
            "权益乘数": r["权益乘数(倍)"],
            "库存天数": r["库存天数"],
            "单源占比": r["单源占比"],
            "固定成本率": r["固定成本率"],
            "大客户敞口": r["大客户最大敞口"],
            "关键风险点": r["关键风险点"],
        }
        if dmg_map:
            if str(r["id"]) == str(model.shock_target or ""):
                item[dmg_col_name] = "⚡ 冲击源（不计受害）"
            else:
                item[dmg_col_name] = f"{dmg_map.get(r['id'], 0.0):.1f}%"
        display_rows.append(item)
    _table(display_rows)
    if dmg_map and health_anchor.tier != "none":
        st.caption(f"📏 物理口径：**{health_anchor.badge}** — {health_anchor.human_summary}")
    st.caption(
        "提示：企业尺度下「权益乘数」直接放大敞口（不同于国家尺度置为 1.0），"
        "且 `capital_flow` 边自动走 `cash_runway` 现金跑道口径。可切至「♟️ 商业攻防推演室」测算去杠杆、增资授信与二供分流的减损幅度。"
    )


def _render_consulting_center_tab(
    profile: Profile,
    data: dict[str, Any],
    *,
    card_key: str,
    shock: str | None,
    steps: int,
    step_days: int,
    transmission_key: str,
    node_labels: dict[str, str],
) -> None:
    """企业版专属第 5 页签：8 大高客单价战略咨询赛道 + 董事会/投委会一键交付报告导出。"""
    from . import consulting_kit

    st.caption(
        "面向企业战略咨询师、CFO、董秘与 PE/VC 投委会：内置 8 条高客单价实战咨询赛道，"
        "一键把当前沙盘（内置情景或上传的自有 ERP/BOM CSV）打包成可打印 PDF 的董事会交付件。"
    )
    track_keys = [t.key for t in consulting_kit.CONSULTING_TRACKS]
    track_map = consulting_kit.TRACK_BY_KEY
    chosen_track_key = st.selectbox(
        "选择战略咨询服务包赛道",
        track_keys,
        format_func=lambda k: f"{track_map[k].title}（买单人：{track_map[k].buyer_persona}）",
        key="consult_track_pick",
    )
    track = track_map[chosen_track_key]
    st.info(
        f"**核心商业痛点**：{track.pain_point}\n\n"
        f"**标准交付范围**：{track.typical_scope} · 推荐底座卡片：`{track.default_card}`"
    )
    if st.button(f"📥 一键载入该咨询赛道默认沙盘（{track.default_card}）", key=f"consult_load_{chosen_track_key}"):
        all_cards, _ = card_store.load_cards(card_store.CARDS_DIR, include_draft=True, kb=_active_kb())
        target_card = next((c for c in all_cards if c.key == track.default_card), None)
        if target_card is not None:
            st.session_state["_enable_feedback_next"] = True
            _load_card_into_sandbox(target_card, profile)
            st.rerun()
        else:
            st.warning(f"未找到默认卡片：{track.default_card}")

    st.markdown("---")
    st.markdown("##### 📑 一键生成董事会 / 投委会级咨询交付报告（基于当前沙盘）")
    nodes = data.get("nodes") or []
    actor_ids = [str(n["id"]) for n in nodes if n.get("id")]
    if len(actor_ids) < 2:
        st.info("当前图谱节点不足 2 个，请先载入咨询赛道或导入企业 CSV。")
        return

    c1, c2 = st.columns(2)
    with c1:
        client_name = st.text_input("委托客户 / 汇报对象", value="目标客户董事会 / 战略投资委员会", key="consult_client_name")
        default_ini = shock if shock in actor_ids else actor_ids[0]
        ini_id = st.selectbox(
            "施压源 / 外部冲击节点",
            actor_ids,
            index=actor_ids.index(default_ini),
            format_func=lambda nid: node_labels.get(nid, nid),
            key=f"consult_ini_{card_key or 'live'}",
        )
    with c2:
        custom_title = st.text_input(
            "咨询报告标题（留空自动生成）",
            value="",
            placeholder=track.deliverable_title,
            key="consult_custom_title",
        )
        default_tgt = (
            track.default_target
            if track.default_target in actor_ids and track.default_target != ini_id
            else next((nid for nid in actor_ids if nid != ini_id), actor_ids[0])
        )
        tgt_id = st.selectbox(
            "焦点服务企业 / 尽调标的",
            actor_ids,
            index=actor_ids.index(default_tgt),
            format_func=lambda nid: node_labels.get(nid, nid),
            key=f"consult_tgt_{card_key or 'live'}",
        )

    rep_state_key = f"consult_rep_{card_key or 'live'}_{chosen_track_key}_{ini_id}_{tgt_id}"
    if st.button("📑 生成完整咨询交付报告（Markdown + 可打印 PDF HTML）", key="consult_gen_btn", width="stretch"):
        with st.spinner("正在执行全栈企业排雷、咽喉消融、悬崖扫频、攻防矩阵与多方排他博弈…"):
            st.session_state[rep_state_key] = consulting_kit.generate_consulting_report(
                track_key=chosen_track_key,
                client_name=client_name,
                project_title=custom_title,
                card_key=card_key,
                graph_data=data,
                profile=profile,
                initiator=ini_id,
                target=tgt_id,
                steps=steps,
                step_days=step_days,
                model_key=transmission_key,
                check_robust=False,
            )

    rep = st.session_state.get(rep_state_key)
    if rep is not None:
        st.success(f"已生成《{rep.project_title}》—— 共识别 {len(rep.health_rows)} 家企业、{len(rep.defensive_options)} 项战略杠杆。")
        for line in rep.executive_summary:
            st.markdown(f"- {line}")
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            st.markdown("**🚀 30–90 天高杠杆优先行动**")
            for item in (*rep.roadmap_30d, *rep.roadmap_90d)[:4]:
                st.markdown(f"- {item}")
        with col_r2:
            st.markdown("**🛑 立即叫停清单（防白忙活惰性陷阱）**")
            for item in rep.stop_doing[:4]:
                st.markdown(f"- {item}")

        md_out = consulting_kit.format_markdown(rep)
        html_out = consulting_kit.format_html(rep)
        dl1, dl2 = st.columns(2)
        with dl1:
            st.download_button(
                "⬇ 下载咨询交付报告（Markdown）",
                md_out,
                file_name=f"consulting_{rep.track_key}_{rep.target_id.lower()}.md",
                mime="text/markdown",
                key=f"consult_dl_md_{rep_state_key}",
                width="stretch",
            )
        with dl2:
            st.download_button(
                "⬇ 下载商务排版报告（HTML → 浏览器 Ctrl+P 导出 PDF）",
                html_out,
                file_name=f"consulting_{rep.track_key}_{rep.target_id.lower()}.html",
                mime="text/html",
                key=f"consult_dl_html_{rep_state_key}",
                width="stretch",
            )
        with st.expander("展开完整 Markdown 交付稿全文预览"):
            st.markdown(md_out)


def _render_policy_warroom(
    profile: Profile,
    data: dict[str, Any],
    model: StrategicSandboxModel,
    *,
    card_key: str,
    shock: str | None,
    steps: int,
    seed: int,
    step_days: int,
    transmission_key: str,
    feedback_default: bool,
    node_labels: dict[str, str],
) -> None:
    """攻防政策推演室：实时自定义两轮博弈实验室 + 卡片完整参谋简报（3×3 矩阵 + 历史教训 + 导出）。"""
    from . import policy_advisor

    nodes = data.get("nodes") or []
    actor_ids = [str(n["id"]) for n in nodes if n.get("id")]
    if len(actor_ids) < 2:
        st.info("当前图谱节点不足 2 个，无法展开攻防政策推演。")
        return

    st.caption(
        "以历史同构与确定性传导仿真为底座，同时服务于**主动/攻势方案设计（含反噬与误伤账）**"
        "与**防御/韧性护盾筛选（剔除惰性白忙活）**；情景假设一律披露事实闸，不作事实预测。"
    )

    default_ini = shock if shock in actor_ids else actor_ids[0]
    default_tgt = next((nid for nid in actor_ids if nid != default_ini), actor_ids[0])
    if model.step_count > 0:
        victims = [
            r for r in model.damage_report()
            if r["id"] != default_ini and float(r.get("damage_pct", 0.0)) > 0
        ]
        if victims and str(victims[0]["id"]) in actor_ids:
            default_tgt = str(victims[0]["id"])

    scope_tag = card_key or f"live_{len(actor_ids)}"
    c1, c2, c3 = st.columns(3)
    with c1:
        initiator = st.selectbox(
            "发起 / 施压主体",
            actor_ids,
            index=actor_ids.index(default_ini),
            key=f"war_ini_{scope_tag}",
            format_func=lambda nid: node_labels.get(nid, nid),
        )
    with c2:
        target = st.selectbox(
            "焦点受压主体",
            actor_ids,
            index=actor_ids.index(default_tgt),
            key=f"war_tgt_{scope_tag}",
            format_func=lambda nid: node_labels.get(nid, nid),
        )
    with c3:
        stance = st.selectbox(
            "参谋视角",
            ["both", "offensive", "defensive"],
            key=f"war_stance_{scope_tag}",
            format_func=lambda v: {
                "both": "攻防双视角 + 两轮博弈",
                "offensive": "主动 / 攻势视角",
                "defensive": "防御 / 韧性视角",
            }[v],
        )

    war_fb = st.checkbox(
        "在推演室中启用双向需求回流级联（export_loss / demand_loss 并行入图）",
        value=True if (feedback_default or data.get("export_loss") or data.get("feedback_edges")) else False,
        key=f"war_fb_{scope_tag}",
    )

    st.markdown("##### 🎛️ 第一区：自定义两轮攻防实验室（直接作用于当前沙盘图谱）")
    col_m1, col_m2 = st.columns(2)
    with col_m1:
        st.markdown("**第一拍｜主动 / 攻势杠杆**")
        control_scale = st.slider(
            "发起方核心控制力倍数（control）",
            0.5,
            1.6,
            1.2,
            0.1,
            key=f"war_ctrl_{scope_tag}",
        )
        has_price = float((data.get("price_shock") or {}).get("multiple") or 0.0) > 1.0
        price_scale = (
            st.slider(
                "价格冲击倍数调整（price_shock）",
                0.8,
                1.6,
                1.0,
                0.1,
                key=f"war_price_{scope_tag}",
            )
            if has_price
            else 1.0
        )
        plug_trans = st.checkbox(
            "封堵目标关联的替代/转单路径（加许可禁运）",
            value=False,
            key=f"war_plug_{scope_tag}",
        )
    with col_m2:
        st.markdown("**第二拍｜守方防御 / 韧性对冲**")
        diversify_boost = st.slider(
            "多元化市场拓展力度（减单一市场依赖）",
            0.0,
            0.8,
            0.4,
            0.1,
            key=f"war_div_{scope_tag}",
        )
        rigidity_cut = st.slider(
            "压降固定成本/财政刚性（fixed_cost_share）",
            0.0,
            0.5,
            0.2,
            0.05,
            key=f"war_rig_{scope_tag}",
        )
        stock_scale = st.slider(
            "战略储备/缓冲天数扩容倍数",
            1.0,
            2.0,
            1.0,
            0.1,
            key=f"war_stk_{scope_tag}",
        )
        self_suff_add = st.slider(
            "提升国内自给与本土替代（+绝对值）" if profile.country_scale else "提升核心部件自研/自产率（+绝对值）",
            0.0,
            0.35,
            0.0,
            0.05,
            key=f"war_ss_{scope_tag}",
        )
        leverage_cut = 0.0
        cash_scale = 1.0
        single_source_cut = 0.0
        if not profile.country_scale:
            leverage_cut = st.slider(
                "资产负债表去杠杆幅度（权益乘数压降）",
                0.0,
                0.5,
                0.2,
                0.05,
                key=f"war_lev_{scope_tag}",
            )
            cash_scale = st.slider(
                "现金跑道扩容倍数（增资 / 银团授信）",
                1.0,
                2.5,
                1.3,
                0.1,
                key=f"war_cash_{scope_tag}",
            )
            single_source_cut = st.slider(
                "二供分流幅度（单一主供占比压降）",
                0.0,
                0.6,
                0.25,
                0.05,
                key=f"war_dual_{scope_tag}",
            )

    lab_state_key = f"war_lab_res_{scope_tag}_{initiator}_{target}"
    if st.button("▶ 执行自定义双轮攻防推演", key=f"war_lab_btn_{scope_tag}", width="stretch"):
        with st.spinner("正在执行两轮博弈与单/双向回流对照…"):
            st.session_state[lab_state_key] = policy_advisor.simulate_custom_two_turn(
                data,
                profile,
                epicenter=shock or initiator,
                initiator=initiator,
                target=target,
                steps=steps,
                step_days=step_days,
                model_key=transmission_key,
                seed=seed,
                feedback_cascade=war_fb,
                control_scale=control_scale,
                price_scale=price_scale,
                plug_transshipment=plug_trans,
                diversify_boost=diversify_boost,
                rigidity_cut=rigidity_cut,
                stock_scale=stock_scale,
                self_suff_add=self_suff_add,
                leverage_cut=leverage_cut,
                cash_scale=cash_scale,
                single_source_cut=single_source_cut,
            )

    war_anchor = _model_anchor(model)
    lab_res = st.session_state.get(lab_state_key)
    if isinstance(lab_res, dict):
        b = lab_res["baseline"]
        o = lab_res["after_offense"]
        f = lab_res["after_counter"]
        ow = lab_res["oneway_after_counter"]
        k1_lbl = "目标基线脆弱度" if war_anchor.tier == "unanchored_index" else "目标基线受损"
        k1_help = war_anchor.human_summary or None
        k1, k2, k3, k4 = st.columns(4)
        k1.metric(k1_lbl, f"{b['target_damage']:.1f}%", help=k1_help)
        k2.metric(
            "第一拍攻势后",
            f"{o['target_damage']:.1f}%",
            f"{o['target_damage'] - b['target_damage']:+.1f}pp",
            delta_color="inverse",
            help=k1_help,
        )
        k3.metric(
            "第二拍对冲后净结果",
            f"{f['target_damage']:.1f}%",
            f"{f['target_damage'] - b['target_damage']:+.1f}pp",
            delta_color="inverse",
            help=k1_help,
        )
        k4.metric(
            "发起方回流反噬",
            f"-{f['initiator_blowback_rev']:.1f}%",
            f"最高误伤 {f['collateral_max_node']} {f['collateral_max_pp']:.1f}%",
            delta_color="off",
        )
        if war_anchor.tier != "none":
            st.caption(f"📏 物理口径：**{war_anchor.badge}** — {war_anchor.human_summary}")
        if lab_res["feedback_edge_count"] > 0:
            st.caption(
                f"单向 vs 双向回流对照（挂载 {lab_res['feedback_edge_count']} 条有向回流边）："
                f"单向模式发起方反噬 -{ow['initiator_blowback_rev']:.1f}% → "
                f"双向模式发起方出口/渠道反噬 -{f['initiator_blowback_rev']:.1f}%"
                + (
                    f"（折合实体口径 -{f['initiator_blowback_gdp']:.3f}%）"
                    if f["initiator_blowback_gdp"] > 0
                    else ""
                )
                + "；正向主图边未被覆盖。"
            )
        _table(lab_res["rows"])

    st.markdown("---")
    st.markdown("##### 📋 第二区：卡片完整攻防参谋简报（3×3 博弈矩阵 + 历史可迁移教训）")
    if not card_key:
        st.info(
            "当前为自由采集/贸易建图图谱，第一区「自定义两轮实验室」与下方第三区「多方策略博弈」均已直接可用；"
            "载入或保存事件卡片后，本区还将解锁 3×3 预置博弈矩阵与历史可迁移教训（lessons.yaml）。"
        )
    else:
        robust_check = st.checkbox(
            "启用 5 模型历史锚点稳健性核验（更严谨，首次约需 5–10 秒）",
            value=False,
            key=f"war_robust_{card_key}",
        )
        brief_state_key = f"war_brief_{card_key}_{initiator}_{target}_{stance}_{transmission_key}_{int(war_fb)}_{int(robust_check)}"
        if st.button("♟️ 生成完整攻防政策参谋简报", key=f"war_brief_btn_{card_key}", width="stretch"):
            with st.spinner("正在计算攻防杠杆、3×3 两轮矩阵与历史可迁移教训…"):
                st.session_state[brief_state_key] = policy_advisor.advise_policy(
                    card_key,
                    initiator=initiator,
                    target=target,
                    stance=stance,
                    model_key=transmission_key,
                    allow_fact=True,
                    check_robust=robust_check,
                    feedback_cascade=war_fb,
                )

        brief = st.session_state.get(brief_state_key)
        if brief is not None:
            md_text = policy_advisor.format_markdown(brief)
            if getattr(brief, "anchor_badge", ""):
                st.info(f"**📏 物理口径｜{brief.anchor_badge}**\n\n{getattr(brief, 'anchor_summary', '')}")
            elif war_anchor.tier != "none":
                st.caption(f"📏 物理口径：**{war_anchor.badge}** — {war_anchor.human_summary}")
            for tip in brief.inspirations:
                st.success(tip)
            for warn in brief.cautions:
                st.warning(warn)

            if brief.stance in ("both", "offensive"):
                st.markdown("**主动 / 攻势政策杠杆对照**")
                _table(
                    [
                        {
                            "政策选项": o.label,
                            "目标损害%": f"{o.target_damage:.1f}%" + (" ⚠封顶" if o.saturated else ""),
                            "相对基线": f"{o.target_delta_pp:+.1f}pp",
                            "发起方反噬": f"-{o.self_blowback_pct:.1f}% ({o.self_blowback_delta_pp:+.1f})",
                            "第三方最高误伤": f"{o.collateral_max_node} {o.collateral_max_pp:.1f}%",
                            "判读": "✅ 显著" if o.effective else ("基线" if o.key == "base" else "⚪ <5pp"),
                        }
                        for o in brief.offensive_options
                    ]
                )

            if brief.stance in ("both", "defensive"):
                st.markdown("**防御 / 韧性政策护盾对照**")
                _table(
                    [
                        {
                            "防御选项": o.label,
                            "目标损害%": f"{o.target_damage:.1f}%",
                            "减损幅度": f"{o.target_delta_pp:+.1f}pp",
                            "判读": "✅ 高杠杆护盾"
                            if o.effective
                            else ("基线" if o.key == "none" else ("⚪ 惰性(<1pp)" if abs(o.target_delta_pp) < 1.0 else "🟡 温和")),
                            "机制说明": o.mechanism,
                        }
                        for o in brief.defensive_options
                    ]
                )

            st.markdown("**两轮博弈矩阵（第一拍攻方 × 第二拍守方 → 目标最终损害% / 净变化）**")
            cell_map = {(c.move_key, c.counter_key): c for c in brief.matrix_cells}
            col_labels = [
                next(c.counter_label.split("（")[0] for c in brief.matrix_cells if c.counter_key == ck)
                for ck in brief.matrix_counters
            ]
            mat_rows = []
            for mk in brief.matrix_moves:
                row_dict: dict[str, Any] = {
                    "第一拍攻方 \\ 第二拍守方": next(
                        c.move_label.split("（")[0] for c in brief.matrix_cells if c.move_key == mk
                    )
                }
                for ck, cl in zip(brief.matrix_counters, col_labels):
                    cell = cell_map[(mk, ck)]
                    sat = " ⚠" if cell.saturated else ""
                    row_dict[cl] = f"{cell.target_damage:.1f}%{sat}（{cell.net_delta_pp:+.1f}pp）"
                mat_rows.append(row_dict)
            _table(mat_rows)

            with st.expander(
                f"📚 历史可迁移教训（可用 {len(brief.usable_lessons)} 条 / 已过滤伪类比 {len(brief.rejected_lessons)} 条）"
            ):
                if brief.usable_lessons:
                    st.markdown("**✅ 可直接启发本局**")
                    for item in brief.usable_lessons[:8]:
                        st.write(
                            f"- **《{item.source_label[:22]}》**（d={item.distance:.3f}）："
                            f"{item.claim}（前提 `{item.holds_when}` 成立）"
                        )
                else:
                    st.caption("同机制历史池中暂无同时满足前提成立与锚点稳健的可迁移教训。")
                if brief.rejected_lessons:
                    st.markdown("**⚠ 已过滤的伪类比（勿盲搬）**")
                    for item in brief.rejected_lessons[:5]:
                        why = "前提不成立" if not item.condition_holds else f"锚点不稳({item.model_hits}/{item.model_total})"
                        st.write(f"- 《{item.source_label[:20]}》[{why}]：{item.claim}（`{item.holds_when}`）")

            st.download_button(
                "⬇ 导出攻防政策参谋简报（Markdown）",
                md_text,
                file_name=f"policy_brief_{brief.card_key}_{brief.target_id}.md",
                mime="text/markdown",
                key=f"war_dl_{brief_state_key}",
                width="stretch",
            )

    st.markdown("---")
    is_micro_game = not profile.country_scale
    st.markdown(
        "##### 🌐 第三区：企业供应链排他博弈与生态稳固度（纳什 / 斯塔克尔伯格均衡 + 商业威慑临界点）"
        if is_micro_game
        else "##### 🌐 第三区：多方策略博弈与动态选边（纳什 / 斯塔克尔伯格均衡 + 次级威慑临界点）"
    )
    from . import game_theory

    candidates = [nid for nid in actor_ids if nid not in (initiator, target)]
    if not candidates:
        st.caption("当前图谱除攻守双方外无第三方节点，无法展开多方摇摆博弈。")
        return
    default_swings = game_theory.identify_swing_actors(
        data,
        profile,
        epicenter=shock or initiator,
        initiator=initiator,
        target=target,
        steps=steps,
        step_days=step_days,
        max_swings=min(2, len(candidates)),
    )
    g_col1, g_col2 = st.columns([2, 1])
    with g_col1:
        picked_swings = st.multiselect(
            (
                "选择关键第三方摇摆企业（最多 3 家：站队排他 / 骑墙双供 / 趁机抢单扩产）"
                if is_micro_game
                else "选择关键第三方摇摆主体（最多 3 个：配合制裁 / 骑墙 / 趁机套利）"
            ),
            candidates,
            default=[s for s in default_swings if s in candidates],
            max_selections=3,
            format_func=lambda nid: node_labels.get(nid, nid),
            key=f"war_swings_{scope_tag}_{initiator}_{target}",
        )
    with g_col2:
        enforce_lvl = st.slider(
            "商业排他/断供威慑强度" if is_micro_game else "次级制裁威慑强度",
            0.0,
            1.0,
            0.8,
            0.1,
            key=f"war_enforce_{scope_tag}",
        )

    preset_keys = list(game_theory.UTILITY_PRESETS.keys()) + ["custom"]
    preset_labels = {
        **{k: v["label"] for k, v in game_theory.UTILITY_PRESETS.items()},
        "custom": "🎛 自定义微调（手动拖动下方效用权重滑块）",
    }
    p_col1, p_col2 = st.columns([2, 1])
    with p_col1:
        picked_preset = st.selectbox(
            "决策者性格与效用权重预设（告别隐式默认值，支持当场切换检验稳健性）",
            preset_keys,
            index=0,
            format_func=lambda k: preset_labels[k],
            key=f"war_preset_{scope_tag}",
        )
    p_base = game_theory.UTILITY_PRESETS.get(picked_preset) or game_theory.UTILITY_PRESETS["neutral"]
    with p_col2:
        st.caption(
            f"当前口吻：{p_base['desc']}"
            if picked_preset != "custom"
            else "已切换自定义模式：下方所有权重滑块实时生效。"
        )

    with st.expander(
        "🎛 展开微调效用权重与实时算账公式（透明防黑箱：0.8 / 0.35 / 0.4 全可调）",
        expanded=(picked_preset == "custom"),
    ):
        wc1, wc2, wc3, wc4, wc5 = st.columns(5)
        if picked_preset == "custom":
            w_blow = wc1.slider(
                "发起方自损权重",
                0.0,
                1.5,
                0.8,
                0.05,
                help="扣分项：越低越像鹰派（不怕本国丢单），越高越像务实商人。",
                key=f"war_w_blow_{scope_tag}",
            )
            w_coll = wc2.slider(
                "误伤旁人权重",
                0.0,
                1.0,
                0.35,
                0.05,
                help="扣分项：越低越不在乎盟友与第三方受波及。",
                key=f"war_w_coll_{scope_tag}",
            )
            w_ret = wc3.slider(
                "守方反制威慑权重",
                0.0,
                1.2,
                0.4,
                0.05,
                help="受压方把“让对手吃痛”看得有多重（对照自保权重 1.0）。",
                key=f"war_w_ret_{scope_tag}",
            )
            w_swg = wc4.slider(
                "第三方套利红利权重",
                0.5,
                4.0,
                2.5,
                0.1,
                help="第三方趁机抢单/转口赚取稀缺红利的权重。",
                key=f"war_w_swg_{scope_tag}",
            )
            w_enf_scale = wc5.slider(
                "执法外交成本倍率",
                0.0,
                2.0,
                1.0,
                0.1,
                help="设为 0.0 即测试“挥大棒零执法成本”的极端假设。",
                key=f"war_w_enf_{scope_tag}",
            )
        else:
            w_blow = float(p_base["ini_blowback"])
            w_coll = float(p_base["ini_collateral"])
            w_ret = float(p_base["tgt_retaliate"])
            w_swg = float(p_base["swing_gain"])
            w_enf_scale = float(p_base["ini_enforce_cost_scale"])
            wc1.metric("发起方自损权重", f"{w_blow:.2f}")
            wc2.metric("误伤旁人权重", f"{w_coll:.2f}")
            wc3.metric("守方反制权重", f"{w_ret:.2f}")
            wc4.metric("第三方套利权重", f"{w_swg:.1f}")
            wc5.metric("执法成本倍率", f"{w_enf_scale:.1f}×")
            st.caption("提示：将上方性格下拉框切到「🎛 自定义微调」，即可逐项拖动全部 5 个滑块。")

        st.code(
            f"发起方总账 = 1.0×目标受损 − {w_blow:.2f}×自身反向丢单 − {w_coll:.2f}×旁观误伤 − {w_enf_scale:.1f}×执法外交成本\n"
            f"受压方总账 = −1.0×自身受损 + {w_ret:.2f}×给对方造成的反噬威慑 − 政策成本\n"
            f"第三方总账 = {w_swg:.1f}×套利转单红利 − 1.0×自身受损 − 0.6×需求回流 − 配合摩擦成本(1.5)",
            language="text",
        )

    active_weights = game_theory.UtilityWeights(
        ini_blowback=w_blow,
        ini_collateral=w_coll,
        tgt_retaliate=w_ret,
        swing_gain=w_swg,
        secondary_enforcement_strength=enforce_lvl,
        ini_enforce_cost_scale=w_enf_scale,
    )
    w_sig = f"{int(round(w_blow*100))}_{int(round(w_coll*100))}_{int(round(w_ret*100))}_{int(round(w_swg*10))}_{int(round(w_enf_scale*10))}"
    game_state_key = f"war_game_{scope_tag}_{initiator}_{target}_{'_'.join(picked_swings)}_{int(enforce_lvl * 10)}_{w_sig}"
    sweep_state_key = f"war_game_sweep_{scope_tag}_{initiator}_{target}_{'_'.join(picked_swings)}_{int(enforce_lvl * 10)}"

    gb1, gb2 = st.columns([2, 1])
    with gb1:
        run_game_now = st.button("🌐 求解多方纳什 / 斯塔克尔伯格均衡与临界点", key=f"war_game_btn_{scope_tag}", width="stretch")
    with gb2:
        run_sweep_now = st.button("🧪 一键跑 4 种性格稳健性对照", key=f"war_game_sweep_btn_{scope_tag}", width="stretch")

    if run_game_now:
        with st.spinner("正在基于确定性网络仿真穷举多方策略组合并求解均衡…"):
            st.session_state[game_state_key] = game_theory.solve_game_on_graph(
                data,
                profile,
                label=str(data.get("label") or card_key or "当前沙盘"),
                card_key=card_key,
                epicenter=shock or initiator,
                initiator=initiator,
                target=target,
                swing_actors=picked_swings or default_swings,
                steps=steps,
                step_days=step_days,
                model_key=transmission_key,
                weights=active_weights,
            )
    if run_sweep_now:
        with st.spinner("正在依次测试中性 / 极度鹰派 / 务实商派 / 强硬守方 4 组性格均衡是否翻转…"):
            sweep_rows = []
            for pk, pmeta in game_theory.UTILITY_PRESETS.items():
                pw = game_theory.preset_weights(pk, secondary_enforcement_strength=enforce_lvl)
                pr = game_theory.solve_game_on_graph(
                    data,
                    profile,
                    label=str(data.get("label") or card_key or "当前沙盘"),
                    card_key=card_key,
                    epicenter=shock or initiator,
                    initiator=initiator,
                    target=target,
                    swing_actors=picked_swings or default_swings,
                    steps=steps,
                    step_days=step_days,
                    model_key=transmission_key,
                    weights=pw,
                    run_tipping_scan=False,
                )
                st_eq = pr.stackelberg
                sweep_rows.append(
                    {
                        "决策者性格预设": pmeta["short"],
                        "权重(自损/误伤/反制)": f"{pmeta['ini_blowback']}/{pmeta['ini_collateral']}/{pmeta['tgt_retaliate']}",
                        "发起方先手": game_theory.move_short_label(st_eq.ini_move, is_micro=is_micro_game),
                        "受压方最优": game_theory.move_short_label(st_eq.tgt_move, is_micro=is_micro_game),
                        "摇摆方选边": " / ".join(
                            f"{sid}:{game_theory.move_short_label(m, is_micro=is_micro_game)}"
                            for sid, m in st_eq.swing_moves
                        ),
                        "配合率": f"{st_eq.compliance_rate:.0%}",
                        "发起方得分": f"{st_eq.ini_utility:+.1f}",
                    }
                )
            st.session_state[sweep_state_key] = sweep_rows

    sweep_rows_cached = st.session_state.get(sweep_state_key)
    if sweep_rows_cached:
        unique_eqs = {(r["发起方先手"], r["受压方最优"], r["摇摆方选边"]) for r in sweep_rows_cached}
        if len(unique_eqs) == 1:
            st.success("✅ **性格权重稳健性通过**：在中性、极度鹰派、务实商业派与强硬反制守方 4 组极端权重下，均衡策略完全一致（结构结论稳如磐石）！")
        else:
            st.warning(f"⚠ **权重敏感提醒**：4 组性格预设下出现了 {len(unique_eqs)} 种不同均衡策略，请结合下方对照表判断哪种决策者假设更贴近现实。")
        _table(sweep_rows_cached)
    g_res = st.session_state.get(game_state_key)
    if g_res is not None:
        st.info(f"**联盟稳固度判读**：{g_res.coalition_verdict}")
        for ins in g_res.insights:
            st.success(ins)
        gk1, gk2, gk3 = st.columns(3)
        gk1_lbl = "先手最优目标脆弱度" if war_anchor.tier == "unanchored_index" else "先手最优目标受损"
        gk1.metric(
            gk1_lbl,
            f"{g_res.stackelberg.target_damage:.1f}%",
            help=war_anchor.human_summary or None,
        )
        gk2.metric("均衡联盟配合率", f"{g_res.stackelberg.compliance_rate:.0%}")
        gk3.metric("纯策略纳什均衡数", f"{len(g_res.nash_equilibria)} 个")
        if war_anchor.tier != "none":
            st.caption(f"📏 博弈受损口径：**{war_anchor.badge}**")
        if g_res.stackelberg.swing_details:
            st.markdown("**斯塔克尔伯格均衡下的摇摆方选边明细**")
            _table(
                [
                    {
                        "摇摆方": f"{r['entity']} ({r['id']})",
                        "均衡策略": r["stance_zh"],
                        "总受损%": f"{r['damage_pct']:.1f}%",
                        "金融/清算冲击%": f"{r['finance_pct']:.1f}%",
                        "转单套利收益%": f"+{r['gain_pct']:.1f}%",
                        "净效用": f"{r['utility']:+.1f}",
                    }
                    for r in g_res.stackelberg.swing_details
                ]
            )
        if g_res.tipping_scan:
            st.markdown("**次级制裁威慑临界点扫描（Tipping-Point Audit）**")
            _table(
                [
                    {
                        "次级威慑强度": f"{r.enforcement:.0%}",
                        "摇摆方最优响应": " / ".join(
                            f"{sid}:{game_theory.move_short_label(st_k, is_micro=is_micro_game)}"
                            for sid, st_k in r.swing_choices
                        ),
                        "联盟配合率": f"{r.compliance_rate:.0%}",
                        "目标受损%": f"{r.target_damage:.1f}%",
                        "发起方净效用": f"{r.ini_utility:+.1f}",
                    }
                    for r in g_res.tipping_scan
                ]
            )
        st.download_button(
            "⬇ 导出多方策略博弈分析（Markdown）",
            game_theory.format_markdown(g_res),
            file_name=f"game_analysis_{card_key or 'live'}_{target}.md",
            mime="text/markdown",
            key=f"war_game_dl_{game_state_key}",
            width="stretch",
        )

    st.markdown("---")
    st.markdown("##### 📐 第四区：参数扰动稳健性体检（±20% 误差带与头号护盾抗扰动验证）")
    st.caption(
        "自动对节点控制力、自给率、库存天数、出口市场数与边权做 ±10%~±30% 随机扰动采样，"
        "检验「头号承压方排序、误差带 P10–P90、头号防御护盾是否真稳健」，杜绝单点参数巧合。"
    )
    from . import sensitivity

    s_col1, s_col2 = st.columns([1, 1])
    with s_col1:
        sens_pct = st.slider(
            "参数扰动幅度",
            0.10,
            0.30,
            0.20,
            0.05,
            format="±%.0f%%",
            key=f"war_sens_pct_{scope_tag}",
        )
    with s_col2:
        sens_draws = st.slider(
            "扰动采样次数",
            20,
            60,
            36,
            4,
            key=f"war_sens_draws_{scope_tag}",
        )
    sens_key = f"war_sens_{scope_tag}_{initiator}_{target}_{int(sens_pct * 100)}_{sens_draws}"
    if st.button("📐 运行参数扰动误差带体检", key=f"war_sens_btn_{scope_tag}", width="stretch"):
        with st.spinner("正在执行多组参数扰动采样并校验头号护盾稳健性…"):
            st.session_state[sens_key] = sensitivity.audit_graph_sensitivity(
                data,
                profile,
                card_key=card_key,
                card_label=str(data.get("label") or card_key or "当前沙盘"),
                epicenter=shock or initiator,
                steps=steps,
                step_days=step_days,
                perturbation=sens_pct,
                n_draws=sens_draws,
                model_key=transmission_key,
                target=target,
                initiator=initiator,
                check_policy=True,
            )
    s_res = st.session_state.get(sens_key)
    if s_res is not None:
        sk1, sk2, sk3, sk4 = st.columns(4)
        sk1.metric("稳健分档", s_res.verdict_tier)
        sk2.metric(f"头号承压保持率 ({s_res.rank1_actor})", f"{s_res.rank1_stability:.0%}")
        sk3.metric("全网排序 Spearman", f"{s_res.spearman_mean:.2f}")
        sk4.metric("前三集合重合度", f"{s_res.top3_jaccard_mean:.0%}")
        for ins in s_res.insights:
            st.success(ins)
        _table(
            [
                {
                    "节点": f"{b.entity.split('（')[0]} ({b.actor_id})",
                    "基线%": "震中触发源" if b.is_epicenter else f"{b.baseline_pct:.1f}%",
                    "误差带 P10–P90": "—" if b.is_epicenter else f"[{b.p10_pct:.1f}%, {b.p90_pct:.1f}%]",
                    "中位 P50": "—" if b.is_epicenter else f"{b.p50_pct:.1f}%",
                    "排第一概率": "—" if b.is_epicenter else f"{b.rank1_prob:.0%}",
                    "进前三概率": "—" if b.is_epicenter else f"{b.top3_prob:.0%}",
                }
                for b in s_res.node_bands
            ]
        )
        if s_res.lever_bands:
            st.markdown(f"**防御杠杆抗扰动抽检（焦点受压方 `{target}`）**")
            _table(
                [
                    {
                        "防御选项": l.label,
                        "基线减损": f"{l.baseline_delta_pp:+.1f}pp",
                        "减损区间 P10–P90": f"[{l.p10_delta_pp:+.1f}pp, {l.p90_delta_pp:+.1f}pp]",
                        "跨过 5pp 概率": f"{l.effective_prob:.0%}",
                        "保持头号护盾率": f"{l.rank1_prob:.0%}",
                    }
                    for l in s_res.lever_bands
                ]
            )
        st.download_button(
            "⬇ 导出参数扰动误差带体检报告（Markdown）",
            sensitivity.format_markdown(s_res),
            file_name=f"sensitivity_{card_key or 'live'}_{target}.md",
            mime="text/markdown",
            key=f"war_sens_dl_{sens_key}",
            width="stretch",
        )

    if profile.country_scale:
        st.markdown("---")
        st.markdown("##### ♟️ 第五区：状态继承连环多回合兵棋（Round 1 → Round 2 复利双杀推演）")
        st.caption(
            "把多张关联情景卡按时间串联：上一回合受损节点的残余消耗按「状态继承系数」压缩下一回合实力与缓冲余量，"
            "实算跨回合复利双杀与非对称美元卫星总账。"
        )
        from . import multi_round

        all_camp_cards = [c for c in card_store.load_cards(include_draft=True)[0] if c.profile != "micro"]
        camp_map = {c.key: c.label for c in all_camp_cards}
        default_pair = [
            k
            for k in ("2026_us_s6088_ecma_chip_act", "2026_us_s6088_rare_earth_counterstrike")
            if k in camp_map
        ]
        if len(default_pair) < 2 and len(all_camp_cards) >= 2:
            default_pair = [all_camp_cards[0].key, all_camp_cards[1].key]
        mc1, mc2 = st.columns([2, 1])
        with mc1:
            picked_rounds = st.multiselect(
                "按顺序选择连环推演回合（2～4 张卡，默认：S.6088 芯片锁喉 → 中方稀土反制）",
                list(camp_map.keys()),
                default=default_pair,
                max_selections=4,
                format_func=lambda k: camp_map.get(k, k),
                key=f"war_camp_cards_{scope_tag}",
            )
        with mc2:
            carry_decay = st.slider(
                "回合间状态继承系数",
                0.0,
                1.0,
                0.50,
                0.10,
                help="0% = 独立并排零继承；50% = 上轮一半创伤与缓冲消耗延续到下轮；100% = 满额延续",
                key=f"war_camp_decay_{scope_tag}",
            )
        camp_state_key = f"war_camp_{scope_tag}_{'_'.join(picked_rounds)}_{int(carry_decay * 100)}"
        if st.button(
            "♟️ 运行连环多回合状态继承推演",
            key=f"war_camp_btn_{scope_tag}",
            disabled=len(picked_rounds) < 2,
            width="stretch",
        ):
            with st.spinner("正在按回合串联仿真并继承残余缓冲状态…"):
                st.session_state[camp_state_key] = multi_round.run_campaign(
                    picked_rounds,
                    carryover_decay=carry_decay,
                    model_key=transmission_key,
                )
        c_res = st.session_state.get(camp_state_key)
        if c_res is not None:
            for ins in c_res.insights:
                st.success(ins)
            camp_rows = []
            for s in c_res.actor_summaries:
                row_d: dict[str, Any] = {"节点": f"{s.entity.split('（')[0]} ({s.actor_id})"}
                for r_i, val in s.per_round_damage:
                    row_d[f"R{r_i}"] = "震中/未入局" if val is None else f"{val:.1f}%"
                row_d["复利累计脆弱度"] = f"{s.compound_damage_pct:.1f}%"
                row_d["继承放大"] = f"{s.carryover_amplification_pp:+.1f}pp"
                row_d["卫星出口账(亿美元)"] = f"-{s.total_satellite_usd_bn * 10:.1f}" if s.total_satellite_usd_bn > 0 else "—"
                row_d["轨迹判读"] = s.trajectory_note
                camp_rows.append(row_d)
            _table(camp_rows)
            st.download_button(
                "⬇ 导出连环多回合兵棋报告（Markdown）",
                multi_round.format_markdown(c_res),
                file_name=f"campaign_{'_'.join(picked_rounds[:2])}.md",
                mime="text/markdown",
                key=f"war_camp_dl_{camp_state_key}",
                width="stretch",
            )


def _render_backtest() -> None:
    with st.expander("🧪 历史回测台（1973 石油危机 / 2021 芯片荒 / 2022 欧洲能源）"):
        st.caption(
            "基准集用史料构图并冻结在 benchmarks/*.json，与当前沙盘无关；"
            "只检验传导机制能否复现史实的受损方向。"
        )
        if st.button("▶ 运行全部基准案例", width="stretch"):
            with st.spinner("正在重跑历史案例..."):
                st.session_state["backtest_report"] = backtest.run(backtest.load_cases())
        report = st.session_state.get("backtest_report")
        if isinstance(report, backtest.BacktestReport):
            _table(report.rows())
            st.markdown("**模型排行**")
            # 档位必须跟着榜单一起出现：只给均值，读者一定会读成「第一比第二好」。
            # 判据是逐案例配对 + 精确符号检验（见报告 §12.1），同一档内不许排优劣。
            power = test_power.summarise(report)
            tier_of = {row["label"]: row["tier"] + 1 for row in power["board"]}
            _table([{"档位": tier_of.get(row["传导模型"], 1), **row} for row in report.by_model()])
            if power["lead_is_tied"]:
                lead = power["lead"]
                closest = power["closest"]
                detail = ""
                if closest and closest["needed"] is not None:
                    detail = (
                        f" 最接近显著的一对是 {closest['wins']} 胜 {closest['losses']} 负 "
                        f"{closest['ties']} 平（p={closest['p']:.3f}），"
                        f"还差 {closest['needed']} 个同向案例才够 α=0.05。"
                    )
                st.warning(
                    f"**第一档有 {len(lead)} 个模型并列"
                    f"（{lead[0]['trimmed']:.2f} vs {lead[-1]['trimmed']:.2f}），"
                    f"这个均值差不构成排序。**{detail}"
                    "判据是逐案例配对胜负 + 双边精确符号检验：两模型给出同一答案的案例"
                    "不投票，剩余票数才是真正的样本量。详见回测报告 §12.1。"
                )
            st.caption(report.verdict())


# ==========================================
# 历史同构检索（只读面板）
# ==========================================
#: 类型中文名统一从 analogue.TYPE_TEXT 取，避免新增类型时各处标签表漏标
_TYPE_TEXT = dict(analogue.TYPE_TEXT)

#: 坐标维度的中文名（面板与"超极差被截断"列共用）
_FEATURE_TEXT = {
    "price_share": "价格份额",
    "conflict_share": "对峙成本",
    "regulatory_share": "监管成本",
    "buffer": "缓冲",
    "substitute_rate": "补偿供给",
}


def _cards_stamp() -> float:
    """卡片目录最新修改时间。只用于让缓存失效，避免改完卡片还读到旧坐标。"""
    paths = sorted(Path(card_store.CARDS_DIR).glob("*.yaml"))
    return max((p.stat().st_mtime for p in paths), default=0.0)


@st.cache_data(show_spinner="正在计算机制坐标（静态，不跑仿真）…", ttl=3600)
def _analogue_pool(stamp: float) -> tuple[list, dict]:
    """全部卡片的五维坐标与归一化极差。stamp 不参与计算，只用来区分缓存代。"""
    pool = analogue.fingerprints(include_scenario=True)
    spans = analogue.feature_ranges([fp for fp in pool if analogue.is_historical(fp)])
    return pool, spans


@st.cache_data(show_spinner=False, ttl=3600)
def _group_gate(impact_kind: str, phenomenon: str, model_key: str, stamp: float):
    """判据的第二道闸所需的参照组证据。

    为什么要缓存：它要跑 5 个历史案例 × 9 个种子，每次重绘沙盘都现算会卡住界面；
    而它只随卡片目录与所选传导模型变化，这两样都已进缓存键。

    为什么必须传 ``model_key``：参照组回答的是"**在这种算法下**这类问题的答案
    稳不稳"。用 ``expectation`` 的证据去给 ``economic`` 背书，正好把要测的差别抹掉。
    """
    from . import prior

    return prior.best_group(impact_kind, phenomenon, model_key=model_key)


@st.cache_data(show_spinner=False, ttl=3600)
def _price_scopes(stamp: float) -> dict[str, dict]:
    """每张卡「价格排序在哪些节点上成立」。缓存的是**小字典**而不是 Card 对象：
    缓存对象需要可序列化，而 Card 带 Path 与推导列表，缓存它迟早会出问题。
    """
    from . import cards as card_store

    return {
        card.key: card_store.price_scope(card)
        for card in card_store.load_cards(include_draft=True)[0]
    }


def _price_scope_of(model: StrategicSandboxModel) -> dict:
    """当前沙盘对应的价格限域。取不到就返回 na（不限制，与改造前一致）。"""
    provenance = (st.session_state.get("original_data") or {}).get("provenance") or {}
    key = str(provenance.get("card") or "")
    if not key:
        return {"mode": "na", "eligible": [], "unbacked": [], "note": ""}
    try:
        return _price_scopes(_cards_stamp()).get(
            key, {"mode": "na", "eligible": [], "unbacked": [], "note": ""}
        )
    except Exception:
        return {"mode": "na", "eligible": [], "unbacked": [], "note": ""}


@st.cache_data(show_spinner=False, ttl=3600)
def _prior_warnings(card_key: str, stamp: float) -> tuple[str, ...]:
    """这张卡的数值与同类案例（留一）比的偏离。

    这是历史同构**驱动输入**的那一层：参照组闸门决定"名次能不能印"，
    这里决定"这个数该不该是这个数"。只对史料卡有意义（情景卡没有
    ``phenomenon``，``prior_warnings`` 自己会返回空）。

    为什么走缓存：每次重绘都要读全部卡文件并算分布；它只随卡片目录变化，
    ``stamp`` 只用来区分缓存代。为什么按 key 查而不是缓存 ``Card``：
    ``Card`` 带 Path 与推导列表，缓存对象迟早出问题（同 ``_price_scopes``）。
    """
    from . import prior

    if not card_key:
        return ()
    cards, _ = card_store.load_cards(include_draft=True)
    card = next((item for item in cards if item.key == card_key), None)
    if card is None:
        return ()
    return tuple(prior.prior_warnings(card))


@st.cache_data(show_spinner=False, ttl=3600)
def _analogue_band_of(
    card_key: str, model_key: str, stamp: float
) -> tuple[tuple[float, str, str, str, float | None, str, str], ...]:
    """这张卡的同构并列带 + 当前模型下的锚点分档（只读、缓存）。

    复现度必须用**当前传导模型**算：同一个锚点在 expectation / economic /
    sir 下的 overlap 可以不同，拿默认模型的分数冒充当前模型，是另一种口径混用。
    末尾的 key 是给「5 模型命中」按钮用的，不参与默认渲染。
    """
    from . import analogue

    if not card_key:
        return ()
    rows: list[tuple[float, str, str, str, float | None, str, str]] = []
    for distance, fp in analogue.analogue_band(card_key):
        anchor = analogue.outcome_overlap(fp.key, model_key)
        rows.append(
            (
                round(float(distance), 4),
                fp.label,
                fp.shock_type,
                fp.instrument,
                anchor,
                analogue.anchor_label(anchor),
                fp.key,
            )
        )
    return tuple(rows)


@st.cache_data(show_spinner=False, ttl=3600)
def _model_hits_of(keys: tuple[str, ...]) -> tuple[tuple[str, int, int], ...]:
    """一组锚点在 5 个传导模型下的方向命中数（按需求值，缓存）。

    为什么按需：默认只算当前模型，展开带时秒出；5 模型 × N 候选要十几秒，
    不能挂在每次重绘上。按钮触发一次，结果存 session_state。
    """
    from . import analogue

    rows: list[tuple[str, int, int]] = []
    for key in keys:
        hits, total = analogue.anchor_hits(analogue.outcome_profile(key))
        rows.append((key, int(hits), int(total)))
    return tuple(rows)


@st.cache_data(show_spinner=False, ttl=3600)
def _pool_size_of(card_key: str, stamp: float) -> int:
    """生产检索对该卡可用的历史候选数（缓存；stamp 只用来区分缓存代）。"""
    from . import analogue

    return analogue.pool_size(card_key) if card_key else 0


def _group_of(model: StrategicSandboxModel):
    """从当前沙盘的溯源信息取参照组。

    取不到就返回 ``None``：判据退回单闸，行为与改造前完全一致。
    **不做"猜一个参照组"的兜底**——猜错比缺省更糟，因为它会让判据看起来在工作。
    """
    provenance = (st.session_state.get("original_data") or {}).get("provenance") or {}
    impact_kind = str(provenance.get("impact_kind") or "")
    if not impact_kind:
        return None
    try:
        return _group_gate(
            impact_kind,
            str(provenance.get("phenomenon") or ""),
            model.transmission.key,
            _cards_stamp(),
        )
    except Exception:  # 参照组算不出来不该让整页崩掉
        return None


def _render_analogue_panel() -> None:
    with st.expander("🔍 历史同构检索（按机制坐标，不比文本相似）"):
        st.caption(
            "机制坐标：价格份额 / 劳资对峙成本 / 监管成本 / 缓冲厚度 / 补偿供给。"
            "冲击类型不同直接排除；同组内按极差归一化的平均绝对差排序。"
            "参照库里整列为零的维度不参与比对——「双方都没有」不是同构。"
            "**列头带问号，悬停可看每一维怎么算、多大算厚。**"
        )
        try:
            pool, spans = _analogue_pool(_cards_stamp())
        except Exception as exc:  # 卡片写坏时不能拖垮整个页面
            st.error(f"机制坐标计算失败：{exc}")
            return
        if not pool:
            st.info("卡片目录为空，无坐标可算。")
            return

        by_key = {fp.key: fp for fp in pool}
        order = [fp.key for fp in pool if not analogue.is_historical(fp)]
        order += [fp.key for fp in pool if analogue.is_historical(fp)]

        def _fmt(k: str) -> str:
            fp = by_key[k]
            if fp.draft:
                #: 草稿要单列一类：它坐标齐全、看着像史料，但**数值没核过**。
                #: 和"情景"混在一起会让人以为它和情景卡同性质（其实情景卡是设计的，草稿是待核的）。
                kind = "草稿（不可引用）" if fp.phenomenon else "情景卡"
            else:
                kind = "史料"
            return f"{fp.label} · {kind} · {_TYPE_TEXT.get(fp.shock_type, fp.shock_type)}"

        left, right = st.columns([3, 1])
        key = left.selectbox("检索对象", order, format_func=_fmt, key="analogue_target")
        k = right.slider("候选数", 1, 5, 3, key="analogue_k")

        target = by_key[key]
        v = target.values
        st.markdown("**本案例的机制坐标**")
        _table(
            [
                {
                    "价格份额": f"{v['price_share']:.3f}",
                    #: 列名必须写全「劳资对峙」：只写「对峙」，模型会在能源语境里
                    #: 补成「地缘对峙」（2026-11-21 实测），而模型没有这个机制。
                    "劳资对峙成本": f"{v['conflict_share']:.3f}",
                    "监管成本": f"{v['regulatory_share']:.3f}",
                    "缓冲（年）": f"{v['buffer']:.3f}",
                    "补偿供给": f"{v['substitute_rate']:.3f}",
                }
            ]
        )
        #: 2026-11-22：用户实测「这些数字看不懂」。列头悬停只够放两三行，
        #: 完整解释（公式 / 档位 / 实例 / 两种误读）单独成节，界面与报告共用一份文字。
        with st.expander("📖 这五个数字怎么读（公式、档位、实例、常见误读）"):
            st.markdown(glossary.coordinate_guide_markdown())

        hist = [fp for fp in pool if analogue.is_historical(fp)]
        same = [fp for fp in hist if fp.shock_type == target.shock_type and fp.key != target.key]
        if not same:
            st.warning(
                f"历史库里没有其它「{_TYPE_TEXT.get(target.shock_type, target.shock_type)}」"
                "案例——这不是「没找到」，而是「库里没有同类」。应当补史料案例，不要放宽类型门槛。"
            )
            return

        pairs = [
            a.distance(b, spans)
            for i, a in enumerate(same)
            for b in same[i + 1 :]
        ]
        if pairs:
            mid = sorted(pairs)[len(pairs) // 2]
            st.caption(
                f"本组同类之间的距离参考：{min(pairs):.3f} – {max(pairs):.3f}（中位 {mid:.3f}）。"
                "距离只在同一组内可比——两组量级可以差三倍。"
            )

        rows = []
        for dist, fp in analogue.neighbours(target, same, k=k, ranges=spans):
            #: 传卡片名：差异项里直接写「俄禁令 vs 芯片荒」，
            #: 而不是「本案例 / 对方」——读者不必回头翻候选表才知道谁是谁。
            same_items, diff_items = analogue.compare(
                target, fp, spans, left_label=target.label, right_label=fp.label
            )
            clipped = []
            for name in analogue.FEATURES:
                span = spans.get(name) or 0.0
                delta = abs(target.values[name] - fp.values[name])
                if span > 0:
                    if delta / span > 1.0:
                        clipped.append(f"{_FEATURE_TEXT[name]}（{delta / span:.1f}× 极差）")
                elif delta > 0:
                    # 参照库这一维全是零：没有极差可归一，只能直说"库里没有参照"
                    clipped.append(f"{_FEATURE_TEXT[name]}（本库无参照）")
            if not pairs:
                grade = "—"
            elif dist <= max(pairs):
                grade = "组内正常"
            elif dist <= 2 * max(pairs):
                grade = "偏大"
            else:
                grade = "超出历史范围"
            rows.append(
                {
                    "候选": fp.label,
                    "距离": round(dist, 3),
                    "相对本组": grade,
                    "同构项": "、".join(same_items) or "无",
                    "差异项": _numbered(diff_items),
                    "超极差被截断": "、".join(clipped) or "",
                }
            )
        _table(rows)
        st.caption(
            "「超极差被截断」的行说明场景落在了历史包围盒之外：那几维的差异按 1.0 计，"
            "再大也不再增大，须回到差异项看原始数值。"
        )


# ==========================================
# AI 历史同构（启发式）
# ==========================================
def _render_ai_analogue(
    profile: Profile,
    data: dict[str, Any],
    *,
    shock: str | None,
    steps: int,
    seed: int,
    step_days: int,
    transmission_key: str,
    api_key: str,
) -> None:
    """先把当前沙盘换算成机制坐标，再按需让 AI 做论证。

    为什么坐标部分**不用按钮**：重跑一次 0.001 秒，距离是纯算术，没有理由
    藏起来。藏起来反而让读者以为"点了 AI 才有结论"。按钮只触发 AI 那一步，
    因为它要花一次调用。
    """
    with st.expander("🧠 AI 历史同构（启发式：为什么像、在哪失效、库里缺什么）"):
        st.caption(
            "坐标、距离、同构项 / 差异项全部由代码算出，可复算；AI 只回答代码答不了的三件事——"
            "**为什么像**、**这个类比在哪里失效**、**库里没有但值得一比的是哪个**。"
            "两者分区呈现，不混进同一张表。"
        )
        if shock is None:
            st.info("先选一个震中，才有机制坐标可算。")
            return
        try:
            pool, spans = _analogue_pool(_cards_stamp())
            scene = ai_analogue.scene_profile(
                data,
                profile,
                shock=shock,
                steps=int(steps),
                seed=int(seed),
                step_days=int(step_days),
                transmission_key=transmission_key,
            )
            cands = ai_analogue.candidates(scene, pool, spans, k=3)
            decoys = ai_analogue.cross_reference(scene, pool, spans, k=2)
        except Exception as exc:  # 坐标算不出来不能拖垮沙盘页
            st.error(f"机制坐标计算失败：{exc}")
            return

        # --- 第一段：代码算的，可复算 ---
        if scene.shock_source != "card":
            st.warning(
                f"冲击类型「{_TYPE_TEXT.get(scene.shock_type, scene.shock_type)}」"
                "是**从通道占比推断**的（这张图没有卡片声明）。推断错会让候选整体跑偏——"
                "如果下面的类型与你自己的判断不符，请主要看「诱饵」区。"
            )
        if scene.missing:
            missing = "、".join(ai_analogue.FEATURE_TEXT[name] for name in scene.missing)
            st.warning(
                f"以下维度没有观测、**不参与距离计算**：{missing}。"
                "距离是在更少的维度上算出来的，与其它沙盘的数值不可直接比。"
            )

        st.markdown("**机制坐标（代码）**")
        _table(
            [
                {
                    "价格份额": f"{scene.values['price_share']:.3f}",
                    "劳资对峙成本": f"{scene.values['conflict_share']:.3f}",
                    "监管成本": f"{scene.values['regulatory_share']:.3f}",
                    "缓冲（年）": "无观测" if "buffer" in scene.missing else f"{scene.values['buffer']:.3f}",
                    "补偿供给": "无观测" if "substitute_rate" in scene.missing else f"{scene.values['substitute_rate']:.3f}",
                    "主通道": ai_analogue.CHANNEL_TEXT.get(scene.main_channel, scene.main_channel),
                }
            ]
        )
        with st.expander("📖 这五个数字怎么读（公式、档位、实例、常见误读）"):
            st.markdown(glossary.coordinate_guide_markdown())
        if cands:
            st.markdown("**同类型候选（代码算的距离与差异）**")
            _table(
                [
                    {
                        "候选": item.label,
                        "距离": f"{item.distance:.3f}",
                        "同构项": "、".join(item.same_items) or "无",
                        "差异项": _numbered(item.diff_items),
                        "超极差被截断": "、".join(item.clipped) or "",
                    }
                    for item in cands
                ]
            )
        st.caption(ai_analogue.library_gap(scene, pool))

        # --- 第二段：AI 的论证 ---
        signature = (
            scene.card_key,
            scene.shock_type,
            scene.shock_source,
            tuple(round(scene.values[name], 3) for name in ai_analogue.FEATURES),
            int(steps),
            int(seed),
            int(step_days),
            transmission_key,
        )
        stored = st.session_state.get("ai_analogue_result") or {}
        if stored.get("signature") != signature:
            stored = {}  # 参数变了，旧论证不能继续挂在页面上

        if not api_key:
            st.info(
                "AI 论证需要 API Key（左侧边栏）。上面的坐标与候选已经算出来了，"
                "没有 key 时它们是完整的——只是少了「为什么像 / 在哪失效」这一层。"
            )
        elif st.button("🔮 让 AI 找历史同构", width="stretch"):
            prompt = ai_analogue.build_prompt(
                scene, cands, decoys, ai_analogue.library_gap(scene, pool), library=pool
            )
            with st.spinner("AI 正在做历史类比演算…"):
                try:
                    text = llm.generate(api_key, prompt, temperature=0.3)
                    verdict = ai_analogue.parse_verdict(
                        text, [item.key for item in cands], library=pool
                    )
                except Exception as exc:
                    st.error(f"AI 论证失败（{exc}）。上面的代码候选仍然有效。")
                    return
            stored = {
                "signature": signature,
                "verdict": verdict,
                "provider": llm.provider_label(),
            }
            st.session_state["ai_analogue_result"] = stored

        if not stored:
            return
        verdict = stored["verdict"]
        labels = {item.key: item.label for item in cands}
        labels.update({item.key: item.label for item in decoys})

        if verdict.get("mechanism"):
            st.markdown(f"**主传导路径（AI）**：{verdict['mechanism']}")

        if verdict.get("matches"):
            st.markdown("**库内论证（AI）**")
            for item in verdict["matches"]:
                st.markdown(
                    f"- **{labels.get(item['case_key'], item['case_key'])}**\n"
                    f"  - 为什么像：{item['why']}\n"
                    f"  - 在哪里失效：{item['limits']}"
                    + (f"\n  - 可迁移的教训：{item['lesson']}" if item.get("lesson") else "")
                )
        elif not cands:
            st.info("同类型候选为空，AI 的库内论证必然为空——这不是模型没答，是库里没有同类。")

        if verdict.get("decoys"):
            st.markdown("**诱饵：看起来像、实际不同构（AI）**")
            for item in verdict["decoys"]:
                name = labels.get(item.get("case_key") or "", item.get("case_key") or "未命名")
                st.markdown(
                    f"- **{name}**：看起来像是因为 {item['looks_like']}；"
                    f"但它不是同构，因为 {item['why_not']}"
                )

        if verdict.get("outside_library"):
            st.markdown("**库外联想（AI，未经坐标校验）**")
            for item in verdict["outside_library"]:
                period = f"（{item['period']}）" if item.get("period") else ""
                st.markdown(f"- **{item['event']}**{period}：{item.get('why') or '（未说明理由）'}")
                if item["missing_fields"]:
                    st.caption(f"要入库还缺：{'、'.join(item['missing_fields'])}")
                else:
                    st.caption("未说明缺哪些字段 ⇒ 这个联想目前不可用。")

        # 越界与丢弃必须显形：静默过滤会让人以为模型很守规矩
        if verdict.get("numeric_claims"):
            st.warning(
                "AI 输出里出现了数字（" + "、".join(verdict["numeric_claims"][:6]) + "）。"
                "本工具的数字一律由代码给出，这些数字未经复算，不应引用。"
            )
        if verdict.get("duplicates"):
            st.info(
                "以下「库外联想」其实是库内案例（只是没进候选），已剔出："
                + "、".join(verdict["duplicates"])
            )
        if verdict.get("dropped"):
            st.warning(
                "以下条目被丢弃（引用了不存在的案例，或缺 why/limits）："
                + "、".join(verdict["dropped"])
            )

        stamp = scene.card_key or "scene"
        st.download_button(
            "⬇ 导出本次检索（Markdown）",
            ai_analogue.render_markdown(scene, cands, verdict, provider=stored.get("provider", "")),
            file_name=f"analogue_{stamp}.md",
            mime="text/markdown",
            width="stretch",
        )
        if stored.get("provider"):
            st.caption(f"论证模型：{stored['provider']}。坐标与距离由代码计算，未经模型改写。")


def _render_comparison(outcomes: list[Outcome] | None) -> None:
    if not outcomes:
        return
    st.markdown("##### 🧪 传导模型对照实验（同一张图 / 同一震中 / 同一种子）")
    _table([outcome.as_row() for outcome in outcomes])
    note = verdict(outcomes)
    if note:
        st.caption(note)
    st.caption("受创节点含震中；级联深度 = 震中到最远受创节点的跳数；「已出清」仅 SIR 模型会出现。")


def _render_report(
    profile: Profile,
    graph: nx.Graph,
    report: TopologyReport,
    model: StrategicSandboxModel,
) -> None:
    st.subheader(profile.audit_title)
    original = st.session_state.get("original_data") or {}
    provenance = original.get("provenance") or {}
    is_card = bool(provenance.get("card")) or provenance.get("source") == "事件卡片"
    summary = original.get("analytical_summary") or "未生成摘要。"
    if is_card:
        st.markdown("##### 📖 卡片叙事（非 LLM 分析）")
    else:
        st.markdown("##### 🧠 AI 基准分析摘要")
    st.info(summary)

    st.markdown("---")
    st.markdown("##### ⚙️ 拓扑结构计算 (基于连线权重)")
    st.caption(
        "结构社区由连边权重聚类得到，表示拓扑耦合，不是政治阵营；"
        "与「战略意图分组」不是同一概念。"
    )
    if report.communities:
        for index, camp in enumerate(report.communities):
            names = ", ".join(str(graph.nodes[node].get("label", node)) for node in camp)
            st.write(f"- **结构社区 {index + 1}（按权重）**: {names}")
    else:
        st.write("- 无可用社区（图为空）")

    grouped: dict[str, list[str]] = {}
    for node in graph.nodes:
        group = graph.nodes[node].get("strategic_intent_group")
        if group is not None:
            grouped.setdefault(str(group), []).append(
                str(graph.nodes[node].get("label", node))
            )
    if grouped:
        source_note = "卡片标注，非 LLM" if is_card else "数据来源标注"
        st.markdown(f"**战略意图分组（{source_note}）**")
        for group, names in sorted(grouped.items(), key=lambda item: item[0]):
            st.write(f"- **意图组 {group}**: {', '.join(names)}")

    st.markdown(f"**结构中介度（介数中心性 Top 3；仅图内参考）**")
    st.caption(
        "口径：无向图，边权按 distance = 1/weight 折算后算归一化介数；"
        "衡量的是**这张卡片图里的结构中介性**，不代表真实战略重要性；权重为卡片判断值。"
    )
    if provenance.get("card") == "1973_oil_crisis":
        st.caption("多指标审计（结构/有向流量/进口依赖/政策层/敏感性）见 reports/hub_audit_1973.md。")
    if report.star_center:
        center = report.star_center
        center_label = graph.nodes[center].get("label", center)
        st.warning(
            f"图为星型连接：**{center_label}** 连接 {report.degrees.get(center, 0)}/"
            f"{max(0, graph.number_of_nodes() - 1)} 个节点（介数 "
            f"{report.betweenness.get(center, 0.0):.3f}）。这个高值是连边构造的结果，"
            "不能当作‘客观战略枢纽’或‘介数最高=最重要’的结论。"
        )
    for node_id, value in report.top_hubs(3):
        degree = report.degrees.get(node_id, 0)
        st.write(
            f"- **{graph.nodes[node_id].get('label', node_id)}**: "
            f"{profile.hub_label} {value:.3f}（度 {degree}/{max(0, graph.number_of_nodes() - 1)}）"
        )

    if model.step_count:
        st.markdown("---")
        st.markdown("##### 💥 推演损害评估（发起方与受害方分账）")
        rows = model.damage_report()
        shock_id = str(model.shock_target or "")
        epicenter_row = next((row for row in rows if str(row.get("id") or "") == shock_id), None) if shock_id else None
        # 发起方/震中与受害方严格分账：震中节点不进受害排序，避免把内部点火常数误读为发起方自我反噬
        damaged = [
            row for row in rows
            if str(row.get("id") or "") != shock_id and row["damage_pct"] > 0.05
        ][:5]
        anchor = ledger.classify_damage_anchor(
            rows,
            shock_target=shock_id,
            country_scale=bool(model.profile.country_scale),
            step_days=getattr(model, "step_days", None),
        )
        if epicenter_row is not None:
            epi_gain = f" · 同时受益（{_gain_sources(epicenter_row)}）" if _gained(epicenter_row) else ""
            epi_fb = ""
            if float(epicenter_row.get("feedback_rev_pct", 0.0) or 0.0) > 0.0:
                epi_fb = (
                    f" · 反向渠道回流 **-{epicenter_row['feedback_rev_pct']:.1f}%**"
                    f"（实体口径 -{epicenter_row['feedback_pct']:.3f}%）"
                )
            st.caption(
                f"⚡ **冲击发起源 / 震中**：**{epicenter_row['entity']}**"
                f"（不计入下方受害排行；发起方真实代价单见反向需求回流 / 独立卫星账{epi_fb}{epi_gain}）"
            )
        if damaged:
            if anchor.tier == "anchored_bill":
                st.success(f"**📏 物理口径｜{anchor.badge}** — {anchor.human_summary}")
            elif anchor.tier != "none":
                st.info(f"**📏 物理口径｜{anchor.badge}**\n\n{anchor.human_summary}")
            for row in damaged:
                buffer = row.get("buffer") or {}
                sat_text = ""
                if (
                    buffer
                    and buffer.get("hit_to_buffer") is not None
                    and buffer.get("saturation") is not None
                    and anchor.tier != "anchored_bill"
                ):
                    sat_text = (
                        f"，冲击 ≈ {float(buffer['hit_to_buffer']):.1f}×缓冲"
                        f" · 饱和 {float(buffer['saturation']) * 100:.0f}%"
                    )
                buf_kind = str(buffer.get("kind") or "")
                buf_prefix = (
                    "等效缓冲"
                    if buf_kind in ("market_access", "tech_substitution", "approved_capacity", "approved_pipeline")
                    else "缓冲"
                )
                buffer_text = (
                    f"，{buf_prefix} {buffer['days']:.0f} 天（"
                    f"{_BUFFER_KIND.get(buf_kind, buf_kind)}/"
                    f"{_BUFFER_BASIS.get(str(buffer['basis']), buffer['basis'])}{sat_text}）"
                    if buffer
                    else ""
                )
                gain_text = (
                    f"，同时受益（{_gain_sources(row)}）" if _gained(row) else ""
                )
                dmg_disp = (
                    f"脆弱度指数 {row['damage_pct']}%"
                    if anchor.tier == "unanchored_index"
                    else f"-{row['damage_pct']}%"
                )
                st.write(
                    f"- **{row['entity']}**: {row['power_initial']} → {row['power_now']}"
                    f"（{dmg_disp}，{STATUS_LABELS.get(row['status'], row['status'])}）"
                    f"{buffer_text}{gain_text}"
                )
        else:
            st.write("- 暂无受波及节点受到实质冲击。")

        #: ★ 复合量不是「总损失」。它把物价、实物、GDI 三根**不可相加**的轴乘在一起，
        #: 于是同一个人可以在三张表上排第 1、第 3、第 8（霍尔木兹的中国就是这样）。
        #: 这里不只贴警告，还把 `core.verdict` 的判据跑一遍：极差过不了门槛时
        #: **直接说明名次不成立**，而不是留一句「仅供参考」让人照样引用。
        if damaged:
            from . import verdict as _verdict

            #: 价格通道**限域**（2026-12-05）：只在交出账单的节点之间排序。
            #: 这与参照组闸门性质不同——那道是否决，这道是缩小范围。
            scope = _price_scope_of(model)
            current_data = state.get_mutated() or {}
            card_key = str((current_data.get("provenance") or {}).get("card") or "")
            fact_block = ""
            if card_key:
                cards_, _ = card_store.load_cards(include_draft=True)
                card_row = next((c for c in cards_ if c.key == card_key), None)
                if card_row is not None:
                    fact_block = "；".join(card_store.fact_gate(card_row))
            judged = _verdict.verdict(
                rows,
                group=_group_of(model),
                eligible=scope["eligible"] if scope["mode"] in ("partial", "none") else None,
                scope_note=str(scope.get("note") or ""),
                fact_gate=fact_block,
            )
            if judged.get("gate") == "fact":
                gate = (
                    f"**事实闸拦截**：{judged.get('fact_gate')} ⇒ 默认不印名次，"
                    "只能看等价类；如要情景排序需显式允许"
                )
            elif judged.get("gate") == "analogue":
                gate = (
                    f"极差 {judged['span_pp']:.2f}pp 本身够大，但**历史参照组拦下了名次**"
                    " ⇒ 本表的先后顺序不可引用，只能看等价类"
                )
            elif judged["level"] == "flat":
                gate = f"低于区分门槛 {judged['flat_gap']:g}pp ⇒ **名次不成立**，只能看等价类"
            else:
                gate = f"高于门槛 {judged['flat_gap']:g}pp ⇒ 跨等价类才可比较先后"
            if anchor.tier == "unanchored_index":
                prefix = "上方百分比为**无量纲结构脆弱度指数（非 GDP/营收%）**，仅作跨节点排序与政策对比。"
            elif anchor.tier == "anchored_bill":
                prefix = "上方百分比由**实体账单/财务通道**驱动，可按对应物理口径与统计/财报对账。"
            else:
                prefix = "上面的百分比是**复合量**，不是「总损失」：三根轴（物价 / 实物 / 实际收入）不可相加，乘起来只是一个排序键。"
            st.caption(f"{prefix}{gate}。")
            if judged.get("scope_excluded"):
                st.warning(
                    f"**价格通道的适用范围**：名次只在 "
                    f"{'、'.join(judged.get('eligible') or []) or '（无）'} 之间成立；"
                    f"已排除 {len(judged['scope_excluded'])} 个无账单节点——"
                    "它们的进口占比是手填比值，2026-12-05 抽验显示普遍偏高 1.5—8 倍。"
                )
            if judged.get("gate") == "analogue":
                st.warning(
                    f"**参照组：{judged.get('group_label') or '同类案例'}**\n\n"
                    f"{judged.get('group_note')}\n\n"
                    "这不是保守设置：本库 20 个历史案例里，默认模型下有 17 个换种子后"
                    "受损前三就会变。**名次不成立**时仍可引用等价类与三科归因。"
                )
            if judged.get("gate") == "fact":
                st.warning(
                    f"**事实闸拦截**：{judged.get('fact_gate')}。\n\n"
                    "本卡是草稿/反事实/情景或证据缺口卡，默认不输出具名排名；"
                    "如需情景排序，请在 CLI 显式加 `--allow-draft`，且不得把它当事实结论。"
                )

        saturated = [row for row in rows if row.get("saturated")]
        if saturated:
            names = "、".join(row["entity"] for row in saturated)
            st.warning(
                f"**{len(saturated)} 个节点已触到利润率下限**：{names}。\n\n"
                "它们显示的是**封顶值**，彼此之间的先后顺序不代表强弱——"
                "想分出高低，需要下调强制成本占比或固定成本占比，或换一个口径来读。"
            )

        feedback_rows = [
            row
            for row in rows
            if float(row.get("feedback_rev_pct", 0.0) or 0.0) > 0.0
            or float(row.get("feedback_pct", 0.0) or 0.0) > 0.0
        ]
        if feedback_rows:
            st.markdown("##### 🔄 定向反向需求 / 出口回流（平行有向通道）")
            for row in feedback_rows[:5]:
                sources = row.get("feedback_sources") or []
                src_note = (
                    "；来源 " + "、".join(f"{s['source']}({s['share']:.0%})" for s in sources[:3])
                    if sources
                    else ""
                )
                st.write(
                    f"- **{row['entity']}**: 出口/渠道收入 -{row['feedback_rev_pct']:.1f}% · "
                    f"实体口径 -{row['feedback_pct']:.3f}%{src_note}"
                )
            st.caption("该通道与无向主图平行结算，不覆盖正向制裁/供给边，也不改写三科记账恒等式。")

        finance_rows = [
            row
            for row in rows
            if float(row.get("finance_loss_pct", 0.0) or 0.0) > 0.0
            or float(row.get("fx_depreciation_pct", 0.0) or 0.0) > 0.0
        ]
        if finance_rows:
            st.markdown("##### 💱 金融、汇率与次级清算（SWIFT）冲击")
            for row in sorted(finance_rows, key=lambda r: -float(r.get("finance_loss_pct", 0.0)))[:5]:
                st.write(
                    f"- **{row['entity']}**: 金融复合损失 **-{row['finance_loss_pct']:.2f}%**"
                    f"（贬值 {row['fx_depreciation_pct']:.1f}% · 利差 +{row['spread_bps']:.0f}bp · "
                    f"外币债错配 -{row['fx_balance_pct']:.2f}% · 融资收缩 -{row['financing_pct']:.2f}% · "
                    f"清算冻结 -{row['settlement_pct']:.2f}%）"
                )
            st.caption("储备货币发行国免疫外币债错配；金融分项独立记账，不破坏三科恒等式。")

        gainers = [row for row in rows if _gained(row)][:5]
        if gainers:
            st.markdown("##### 📈 结构性受益方（承接转单 / 稀缺租金 / 涨价收益）")
            for row in gainers:
                st.write(
                    f"- **{row['entity']}**: {row['power_initial']} → {row['power_now']}"
                    f"（{_gain_summary(row)}）"
                )
            st.caption(
                "三类收益不是一回事，**不合并成一个百分数**："
                "**承接转单**是接到别人让出的订单（量）；"
                "**稀缺租金**是替代边附带的溢价与震中的延迟租金（价）；"
                "**涨价收益**是出口占比 × 账单涨幅（价，上限 60%）。"
                "1973 卡的沙特一条订单都没接，它拿的是租金与涨价收益。"
            )

    provenance = (st.session_state.get("original_data") or {}).get("provenance")
    if provenance:
        with st.expander("🔎 数据溯源（可审计）"):
            st.json(provenance)


def _decision_of(model: StrategicSandboxModel, card_key: str) -> dict:
    """本次判据、先验偏离、同构并列带与标定状态——只读，交给璇玑解释。

    为什么要它：璇玑原来的上下文只有拓扑、仿真与三科拆分，能讲「谁受损」，
    讲不了「这个名次能不能引用」。判据块不让它重算，只让它引用。
    算不出来就返回空：参谋少一段上下文可以，整页崩掉不行。
    """
    if not card_key:
        return {}
    try:
        from .advisor import decision_context

        scope = _price_scope_of(model)
        return decision_context(
            card_key,
            model,
            group=_group_of(model),
            eligible=scope["eligible"] if scope["mode"] in ("partial", "none") else None,
            scope_note=str(scope.get("note") or ""),
        )
    except Exception:
        return {}


def _render_chat(
    profile: Profile,
    api_key: str,
    model: StrategicSandboxModel,
    graph: nx.Graph,
    report: TopologyReport,
    *,
    card_key: str = "",
) -> None:
    st.subheader(profile.chat_header)
    st.caption(
        "内置全系统概念知识库（无需 API Key 即可直接提问如「什么是 0pp / 惰性陷阱 / 双向需求回流 / 斯塔克尔伯格均衡 / 有哪些概念」，或在右侧按分类浏览）；"
        "输入 API Key 后可结合当前沙盘做深度推演分析。"
    )
    chat_col, guide_col = st.columns([13, 7])
    with guide_col:
        st.markdown("##### 📚 璇玑概念知识库（全系统离线直查）")
        catalog_map = glossary_qa.catalog()
        try:
            m_stats = manual_kb.stats()
            m_info = f" · 系统手册 {m_stats['documents']} 篇 / {m_stats['chunks']} 段"
        except Exception:
            m_info = ""
        st.caption(f"已收录 **{len(catalog_map)}** 个核心概念{m_info}（固定口径，不经模型改写）")
        group_names = [name for name, _ in glossary.GROUPS]
        picked_group = st.selectbox("概念分类", group_names, key="xuanji_kb_group")
        group_terms = [
            t for t in dict(glossary.GROUPS).get(picked_group, ()) if t in catalog_map
        ]
        if group_terms:
            picked_term = st.selectbox("选择概念查看定义与常见误读", group_terms, key="xuanji_kb_term")
            body = catalog_map.get(picked_term) or glossary.explain(picked_term)
            with st.container(border=True, height=215):
                st.markdown(f"**{picked_term}**\n\n{body}")
            b1, b2 = st.columns(2)
            with b1:
                if st.button("💬 发给璇玑讲解", key="xuanji_kb_ask", width="stretch"):
                    q_text = f"什么是 {picked_term}？"
                    ans_text = glossary_qa.answer(q_text) or f"### {picked_term}\n\n{body}"
                    st.session_state.chat_messages.append({"role": "user", "content": q_text})
                    st.session_state.chat_messages.append({"role": "assistant", "content": ans_text})
                    st.rerun()
            with b2:
                if st.button("📋 全部概念目录", key="xuanji_kb_all", width="stretch"):
                    st.session_state.chat_messages.append({"role": "user", "content": "这个系统有哪些概念？"})
                    st.session_state.chat_messages.append(
                        {"role": "assistant", "content": glossary_qa.catalog_overview_markdown()}
                    )
                    st.rerun()

    with chat_col:
        container = st.container(height=360)
        with container:
            for message in st.session_state.chat_messages:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])

        question = st.chat_input(profile.chat_placeholder)
        if not question:
            return
        #: 术语题**不需要 API Key**：定义是固定文本，不该因为没配密钥就答不了，
        #: 也不该交给模型改写。必须在 Key 检查之前。
        quick = glossary_qa.answer(question)
        if quick:
            st.session_state.chat_messages.append({"role": "user", "content": question})
            st.session_state.chat_messages.append({"role": "assistant", "content": quick})
            with container:
                with st.chat_message("user"):
                    st.markdown(question)
                with st.chat_message("assistant"):
                    st.markdown(quick)
            return

        if not api_key:
            # 未配 API Key 时再检索系统概念手册库（data/manual/*.md），让全部机制问答离线可用
            manual_hits = manual_kb.search(question, limit=2)
            if manual_hits:
                lines = ["### 📖 系统手册知识库直查（无需 API Key）", ""]
                for hit in manual_hits:
                    lines.append(f"**[{hit.ref}] 《{hit.title}》**\n\n{hit.body.strip()}")
                lines.append(
                    "\n> 以上摘自系统概念手册库；若需结合当前沙盘数据做定制分析，请在左侧边栏输入 API Key。"
                )
                offline_ans = "\n\n".join(lines)
                st.session_state.chat_messages.append({"role": "user", "content": question})
                st.session_state.chat_messages.append({"role": "assistant", "content": offline_ans})
                with container:
                    with st.chat_message("user"):
                        st.markdown(question)
                    with st.chat_message("assistant"):
                        st.markdown(offline_ans)
                return
            st.error("请先在左侧边栏输入 API Key！")
            return

        st.session_state.chat_messages.append({"role": "user", "content": question})
        with container:
            with st.chat_message("user"):
                st.markdown(question)
            with st.chat_message("assistant"):
                with st.spinner("璇玑正在汇总攻防杠杆、多方博弈与历史同构并推演..."):
                    try:
                        # 优先复用推演室已算好的缓存结果，未算过则由 strategic_context 自动快速实算
                        cached_brief = None
                        cached_game = None
                        cached_diag = None
                        if card_key:
                            for sk, sv in st.session_state.items():
                                if sv is None:
                                    continue
                                if cached_brief is None and sk.startswith(f"war_brief_{card_key}_"):
                                    cached_brief = sv
                                elif cached_game is None and sk.startswith(f"war_game_{card_key}_"):
                                    cached_game = sv
                                elif cached_diag is None and sk.startswith(f"exposure_diag_{card_key}_"):
                                    cached_diag = sv
                        strat_cache_key = (
                            f"_strat_ctx_{profile.key}_{card_key}_{model.transmission.key}_"
                            f"{model.step_count}_{model.shock_target}_"
                            f"{id(cached_brief)}_{id(cached_game)}_{id(cached_diag)}"
                        )
                        strat_ctx = st.session_state.get(strat_cache_key)
                        if strat_ctx is None:
                            strat_ctx = strategic_context(
                                model,
                                graph,
                                profile,
                                card_key=card_key,
                                graph_data=state.get_mutated() or state.get_original(),
                                policy_brief=cached_brief,
                                game_result=cached_game,
                                exposure_diag=cached_diag,
                            )
                            st.session_state[strat_cache_key] = strat_ctx
                        context = build_context(
                            model,
                            graph,
                            report,
                            profile,
                            decision=_decision_of(model, card_key),
                            strategic=strat_ctx or None,
                        )
                        entities = [str(graph.nodes[node].get("label", node)) for node in list(graph.nodes)[:12]]
                        # 手册回答「系统怎么用」，史料回答「世界上发生了什么」——两条道同时检索，分开编号
                        manual_hits = manual_kb.search(question, limit=3)
                        answer = ask_xuanji(
                            api_key,
                            question,
                            context,
                            profile,
                            evidence=_retrieve(question, entities),
                            manual_hits=manual_hits,
                            model=st.session_state.get("_advisor_model_id"),
                        )
                    except Exception as exc:
                        st.error(f"连接通讯网络失败：请检查 API Key 或网络连通性。错误详情: {exc}")
                        return
                    st.markdown(answer)
        st.session_state.chat_messages.append({"role": "assistant", "content": answer})


# ==========================================
# 待机屏
# ==========================================
def _quickstart_examples(profile: Profile) -> list[tuple[Any, str]]:
    """待机屏上的示例卡片：返回 (card, 短按钮文案) 列表。

    地缘宏观版首推「中美 AI 竞争」专题卡（2026 BIS 远程算力新规 / 2022 对华芯片管制 / 2019 华为实体清单）
    与经典能源危机基准卡；企业版覆盖 AI 算力 GPU 断链、价格战账期挤兑与出海建厂关税穿透。
    """
    preferred: tuple[tuple[str, str], ...] = (
        (
            ("2026_us_s6088_ecma_chip_act", "⚖️ 2026 美国 S.6088 芯片法案"),
            ("2026_us_s6088_rare_earth_counterstrike", "🪨 2026 中方稀土矿产反制"),
            ("2026_bis_remote_compute_rule", "🤖 2026 中美 AI 算力新规"),
            ("2022_us_chip_export_control", "🤖 2022 对华芯片管制"),
            ("2019_huawei_entity_list", "🤖 2019 华为实体清单"),
            ("2026_global_tariff_origin_audit", "🌐 2026 全球关税原产地穿透"),
            ("1973_oil_crisis", "📥 1973 第一次石油危机"),
            ("2022_europe_energy", "📥 2022 欧洲能源危机"),
        )
        if profile.country_scale
        else (
            ("2026_ai_gpu_supply_crunch", "🤖 2026 AI 算力断链"),
            ("2026_ev_price_war_payment_squeeze", "📥 2026 价格战账期挤兑"),
            ("2026_outbound_mexico_vietnam_tariff", "📥 2026 出海关税穿透"),
            ("2026_big_customer_dependency_churn", "📥 2026 果链大客户砍单"),
            ("2021_chip_shortage", "📥 2021 全球芯片荒"),
        )
    )
    cards, _ = card_store.load_cards(card_store.CARDS_DIR, include_draft=True, kb=_active_kb())
    loadable = [
        card
        for card in cards
        if card.serves(profile.key)
        and (card.usable or (card.status == "draft" and not card.errors and not card.ground_truth))
    ]
    by_key = {card.key: card for card in loadable}
    picked = [(by_key[key], btn_label) for key, btn_label in preferred if key in by_key]
    if picked:
        return picked
    fallback = [c for c in loadable if c.usable][:2] or loadable[:2]
    return [(c, f"📥 {c.label}") for c in fallback]


def _load_card_into_sandbox(card: Any, profile: Profile) -> None:
    """载入卡片并与时间尺度对齐（与侧栏卡片面板共用同一套动作）。"""
    st.session_state["_sim_epoch"] = int(st.session_state.get("_sim_epoch", 0)) + 1
    st.session_state["_card_time"] = {
        "steps": card.steps,
        "step_days": card.step_days,
        "label": card.label,
    }
    st.session_state["_autorun"] = bool(st.session_state.get("autorun_enabled", True))
    st.session_state["_card_shock"] = card.epicenter
    state.set_original(card_store.as_sandbox_data(card, profile), profile)


def _render_quickstart(profile: Profile) -> None:
    """第一次使用时的三步引导：点一下就跑到"看得见结果"的状态。"""
    st.divider()
    st.markdown("##### 👋 第一次使用？点一个示例，30 秒看到完整结果")
    st.caption("不需要理解机制、不需要 API Key——直接点选「美国 S.6088 芯片法案 / 稀土反制」或经典历史基准卡，一键运行完整沙盘。")

    examples = _quickstart_examples(profile)
    # 每行最多 3 个按钮（最后一项始终为「自己描述一个情景」），兼顾清晰度与视觉对称
    items: list[tuple[str, Any]] = [(btn_label, card) for card, btn_label in examples]
    items.append(("✍️ 自己描述一个情景", None))
    cols_per_row = 3 if len(items) >= 3 else max(1, len(items))
    for row_start in range(0, len(items), cols_per_row):
        row = items[row_start : row_start + cols_per_row]
        columns = st.columns(cols_per_row)
        for idx, (btn_label, card) in enumerate(row):
            with columns[idx]:
                if card is not None:
                    if st.button(btn_label, key=f"quick_{card.key}", width="stretch"):
                        _load_card_into_sandbox(card, profile)
                        st.rerun()
                else:
                    if st.button(btn_label, key="quick_custom", width="stretch"):
                        st.session_state["_quickstart_custom"] = True
                        st.rerun()

    if st.session_state.get("_quickstart_custom"):
        if profile.country_scale:
            st.info(
                f"在左侧「{profile.collector_header}」里，把「{profile.query_label}」改成你要的情景"
                f"（例如「{profile.default_query}」），然后点「{profile.search_button}」；"
                "或者直接在侧栏「🌐 真实贸易矩阵一键建图」载入内置多跳产业贸易网络。"
            )
        else:
            st.info(
                f"在左侧「{profile.collector_header}」里输入目标企业（如「{profile.default_query}」）"
                f"并点击「{profile.search_button}」；也可直接在侧栏「🏭 真实企业供应链矩阵一键建图」"
                "一键载入 AI 算力 / 新能源锂电 / 果链多跳矩阵，或上传本公司供应商-客户 CSV。"
            )
    st.caption("载入后在主界面选「🎯 引爆危机的中心节点」，再点「▶ 运行平行宇宙沙盘」。")


def _render_standby(profile: Profile) -> None:
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.write("")
        if os.path.exists(LOCAL_LOGO):
            st.image(LOCAL_LOGO, width="stretch")
        else:
            st.markdown(
                "<h1 style='text-align:center;color:gray;font-size:60px;'>GRAPH</h1>",
                unsafe_allow_html=True,
            )
        st.markdown(
            f"<h3 style='text-align:center;color:gray;'>{profile.standby_title}</h3>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<p style='text-align:center;color:gray;'>Developed by Python History Strategy Lab</p>",
            unsafe_allow_html=True,
        )
        st.info(profile.standby_hint)
        _render_quickstart(profile)
