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
from . import llm
from . import manual as manual_kb
from . import backtest, gdelt, state
from . import test_power
from . import transmission as tx
from . import cards as card_store
from .kb import DEFAULT_DOCS_DIR, DEFAULT_PATH, Hit, KnowledgeBase
from .advisor import ask_xuanji, build_context
from .compare import Outcome, run_comparison, verdict
from .config import api_key_from_secrets, configure_network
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
    # approved_capacity 之前漏在这张表里：成本型卡明明在用，界面上却显示英文 key
    "approved_capacity": "监管已批容量口径",
    "approved_pipeline": "准入已批容量口径",
    "not_applicable": "不适用",
}
_BUFFER_BASIS = {"observed": "实测", "computed": "推算", "fallback": "声明值"}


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

        _render_glossary(profile)

    return api_key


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
            options = {
                f"{card.label} · {_STATUS_TEXT.get(card.status, card.status)} v{card.version}": card
                for card in mine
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
        title = st.text_input("事件名称（用于起草）", key=f"card_title_{profile.key}", placeholder="如：2026 台海半导体断供")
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
    ).model

    # 载入卡片后自动跑一次：点一下卡片就直接落在"有结果"的页面上
    if st.session_state.get("_autorun") and shock is not None and model.step_count == 0:
        st.session_state.pop("_autorun", None)
        with st.spinner("已按卡片假设自动推演…"):
            model.run(int(steps))
        card_label = (st.session_state.get("_card_time") or {}).get("label", "")
        shock_label = next(
            (node.get("label", node["id"]) for node in data["nodes"] if node["id"] == shock),
            shock,
        )
        st.info(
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
    if card_time and (
        int(steps) != int(card_time.get("steps", steps))
        or int(step_days) != int(card_time.get("step_days", step_days))
    ):
        st.warning(
            f"当前是 {int(steps)} 步 × {int(step_days)} 天（合计 {int(steps) * int(step_days)} 天），"
            f"与卡片《{card_time.get('label', '')}》的假设（{int(card_time['steps'])} 步 × "
            f"{int(card_time['step_days'])} 天）不一致——结果不能直接与该卡片的结论对照。"
        )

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
        tab_net, tab_map = st.tabs(["🕸 关系图谱", "🗺 沙盘地图"])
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
            )
    with col_report:
        _render_report(profile, graph, report, model)

    _render_chat(profile, api_key, model, graph, report)


def _render_sandbox_map(
    data: dict[str, Any],
    profile: Profile,
    *,
    shock: str | None,
    steps: int,
    seed: int,
    step_days: int,
    transmission_key: str,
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
    st.caption(
        "示意投影：经纬网 + 点位 + 弧线，**不画国界**。圆内的数字是折损百分比，"
        "拖动滑块或点播放可看逐帧传导；悬停任意点可看精确值与承接份额。"
    )
    if scene.unmapped:
        # 缺口必须可见：未定位的点不是「没有受影响」，而是「我们不知道它在哪」。
        st.warning(f"未定位 {len(scene.unmapped)} 个节点（无经纬度，未上图）：{'、'.join(scene.unmapped)}")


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


@st.cache_data(show_spinner="正在跑基准仿真、计算机制坐标…", ttl=3600)
def _analogue_pool(stamp: float) -> tuple[list, dict]:
    """全部卡片的四维坐标与归一化极差。stamp 不参与计算，只用来区分缓存代。"""
    pool = analogue.fingerprints(include_scenario=True)
    spans = analogue.feature_ranges([fp for fp in pool if fp.key in analogue.PHENOMENON])
    return pool, spans


def _render_analogue_panel() -> None:
    with st.expander("🔍 历史同构检索（按机制坐标，不比文本相似）"):
        st.caption(
            "机制坐标：价格份额 / 对峙成本 / 监管成本 / 缓冲厚度 / 补偿供给。"
            "冲击类型不同直接排除；同组内按极差归一化的平均绝对差排序。"
            "参照库里整列为零的维度不参与比对——「双方都没有」不是同构。"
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
        order = [fp.key for fp in pool if fp.key not in analogue.PHENOMENON]
        order += [fp.key for fp in pool if fp.key in analogue.PHENOMENON]

        def _fmt(k: str) -> str:
            fp = by_key[k]
            kind = "史料" if k in analogue.PHENOMENON else "情景"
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
                    "对峙成本": f"{v['conflict_share']:.3f}",
                    "监管成本": f"{v['regulatory_share']:.3f}",
                    "缓冲（年）": f"{v['buffer']:.3f}",
                    "补偿供给": f"{v['substitute_rate']:.3f}",
                }
            ]
        )

        hist = [fp for fp in pool if fp.key in analogue.PHENOMENON]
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
            same_items, diff_items = analogue.compare(target, fp, spans)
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
                    "差异项": "；".join(diff_items) or "无",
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
                    "对峙成本": f"{scene.values['conflict_share']:.3f}",
                    "监管成本": f"{scene.values['regulatory_share']:.3f}",
                    "缓冲（年）": "无观测" if "buffer" in scene.missing else f"{scene.values['buffer']:.3f}",
                    "补偿供给": "无观测" if "substitute_rate" in scene.missing else f"{scene.values['substitute_rate']:.3f}",
                    "主通道": ai_analogue.CHANNEL_TEXT.get(scene.main_channel, scene.main_channel),
                }
            ]
        )
        if cands:
            st.markdown("**同类型候选（代码算的距离与差异）**")
            _table(
                [
                    {
                        "候选": item.label,
                        "距离": f"{item.distance:.3f}",
                        "同构项": "、".join(item.same_items) or "无",
                        "差异项": "；".join(item.diff_items) or "无",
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
    st.markdown("##### 🧠 AI 基准分析摘要")
    summary = (st.session_state.get("original_data") or {}).get("analytical_summary") or "未生成摘要。"
    st.info(summary)

    st.markdown("---")
    st.markdown("##### ⚙️ 拓扑结构计算 (基于连线权重)")
    st.caption("社区由连边权重聚合而成，代表客观耦合体；与 LLM 给出的战略意图阵营往往相反。")
    if report.communities:
        for index, camp in enumerate(report.communities):
            names = ", ".join(str(graph.nodes[node].get("label", node)) for node in camp)
            st.write(f"- **拓扑阵营 {index + 1}**: {names}")
    else:
        st.write("- 无可用社区（图为空）")

    st.markdown(f"**{profile.hub_label} (介数中心性 Top 3)**")
    for node_id, value in report.top_hubs(3):
        st.write(f"- **{graph.nodes[node_id].get('label', node_id)}**: {profile.hub_label} {value:.3f}")

    if model.step_count:
        st.markdown("---")
        st.markdown("##### 💥 推演损害评估")
        rows = model.damage_report()
        damaged = [row for row in rows if row["damage_pct"] > 0.05][:5]
        if damaged:
            for row in damaged:
                buffer = row.get("buffer") or {}
                buffer_text = (
                    f"，缓冲 {buffer['days']:.0f} 天（"
                    f"{_BUFFER_KIND.get(str(buffer['kind']), buffer['kind'])}/"
                    f"{_BUFFER_BASIS.get(str(buffer['basis']), buffer['basis'])}）"
                    if buffer
                    else ""
                )
                gain_text = (
                    f"，同时受益（{_gain_sources(row)}）" if _gained(row) else ""
                )
                #: 震中的 −30% 是 ``shock_damage = 0.7`` 写死的结构性自伤，
                #: 与史料无关（见 params_audit 的同一条说明）。不标注的话，
                #: 读者会把「沙特 -40%」当成模型算出来的历史损失——
                #: 这正是 1973 卡最容易误读的一行。
                epicenter_text = (
                    f"，含结构性自伤 {row['direct_pct']}%（约定常数，非史料）"
                    if row["id"] == model.shock_target and row.get("direct_pct", 0) > 0
                    else ""
                )
                st.write(
                    f"- **{row['entity']}**: {row['power_initial']} → {row['power_now']}"
                    f"（-{row['damage_pct']}%，{STATUS_LABELS.get(row['status'], row['status'])}）"
                    f"{buffer_text}{epicenter_text}{gain_text}"
                )
        else:
            st.write("- 暂无节点受到实质冲击。")

        #: ★ 复合量不是「总损失」。它把物价、实物、GDI 三根**不可相加**的轴乘在一起，
        #: 于是同一个人可以在三张表上排第 1、第 3、第 8（霍尔木兹的中国就是这样）。
        #: 这里不只贴警告，还把 `core.verdict` 的判据跑一遍：极差过不了门槛时
        #: **直接说明名次不成立**，而不是留一句「仅供参考」让人照样引用。
        if damaged:
            from . import verdict as _verdict

            judged = _verdict.verdict(rows)
            gate = (
                f"低于区分门槛 {judged['flat_gap']:g}pp ⇒ **名次不成立**，只能看等价类"
                if judged["level"] == "flat"
                else f"高于门槛 {judged['flat_gap']:g}pp ⇒ 跨等价类才可比较先后"
            )
            st.caption(
                f"上面的百分比是**复合量**，不是「总损失」：三根轴（物价 / 实物 / 实际收入）"
                f"不可相加，乘起来只是一个排序键。本表极差 {judged['span_pp']:.2f}pp，{gate}。"
            )

        saturated = [row for row in rows if row.get("saturated")]
        if saturated:
            names = "、".join(row["entity"] for row in saturated)
            st.warning(
                f"**{len(saturated)} 个节点已触到利润率下限**：{names}。\n\n"
                "它们显示的是**封顶值**，彼此之间的先后顺序不代表强弱——"
                "想分出高低，需要下调强制成本占比或固定成本占比，或换一个口径来读。"
            )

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


def _render_chat(
    profile: Profile,
    api_key: str,
    model: StrategicSandboxModel,
    graph: nx.Graph,
    report: TopologyReport,
) -> None:
    st.subheader(profile.chat_header)
    chat_col, _ = st.columns([16, 4])
    with chat_col:
        container = st.container(height=350)
        with container:
            for message in st.session_state.chat_messages:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])

        question = st.chat_input(profile.chat_placeholder)
        if not question:
            return
        if not api_key:
            st.error("请先在左侧边栏输入 API Key！")
            return

        st.session_state.chat_messages.append({"role": "user", "content": question})
        with container:
            with st.chat_message("user"):
                st.markdown(question)
            with st.chat_message("assistant"):
                with st.spinner("璇玑正在进行战略演算..."):
                    try:
                        context = build_context(model, graph, report, profile)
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
                        )
                    except Exception as exc:
                        st.error(f"连接通讯网络失败：请检查 API Key 或网络连通性。错误详情: {exc}")
                        return
                    st.markdown(answer)
        st.session_state.chat_messages.append({"role": "assistant", "content": answer})


# ==========================================
# 待机屏
# ==========================================
def _quickstart_examples(profile: Profile) -> list[Any]:
    """待机屏上的示例卡片：优先挑有代表性的，缺失时退化为该口径下的任意可用卡片。"""
    preferred = ("1973_oil_crisis", "2022_europe_energy", "2021_chip_shortage", "2023_red_sea_shipping")
    cards, _ = card_store.load_cards(card_store.CARDS_DIR, include_draft=True, kb=_active_kb())
    usable = [card for card in cards if card.serves(profile.key) and card.usable]
    picked = [card for key in preferred for card in usable if card.key == key][:2]
    return picked or usable[:2]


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
    st.caption("不需要理解机制、不需要 API Key——只是把一条已经验证过的链路走完一遍。")

    examples = _quickstart_examples(profile)
    columns = st.columns(len(examples) + 1 if examples else 1)
    for index, card in enumerate(examples):
        with columns[index]:
            if st.button(f"📥 {card.label}", key=f"quick_{card.key}", width="stretch"):
                _load_card_into_sandbox(card, profile)
                st.rerun()
    with columns[len(examples)]:
        if st.button("✍️ 自己描述一个情景", key="quick_custom", width="stretch"):
            st.session_state["_quickstart_custom"] = True
            st.rerun()

    if st.session_state.get("_quickstart_custom"):
        st.info(
            "在左侧「📡 情报网络接入」里，把「战略搜集指令」改成你要的情景（例如"
            "「红海航运中断对中国与欧洲汽车供应链的影响」），然后点「🔍 检索全网并生成图谱」。"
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
