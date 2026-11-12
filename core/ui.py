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
from . import backtest, gdelt, state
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

SOURCE_GEMINI = "Gemini 检索"
SOURCE_GDELT = "GDELT 事件库"
SOURCE_HYBRID = "GDELT + LLM 赋权"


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
def run_app(profile: Profile) -> None:
    st.set_page_config(layout="wide", page_title=profile.page_title)
    configure_network()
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

    return api_key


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
                st.dataframe(kb.documents(), hide_index=True)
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
        if problems:
            st.warning("；".join(problems[:3]) + ("…" if len(problems) > 3 else ""))

        mine = [card for card in cards if card.serves(profile.key)]
        if not mine:
            st.info("当前档案还没有卡片，可从下方沙盘起草一张。")
        else:
            options = {f"{card.label} · {card.status} v{card.version}": card for card in mine}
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
    sources = [SOURCE_GEMINI]
    if profile.supports_gdelt:
        sources += [SOURCE_GDELT, SOURCE_HYBRID]
    source = st.radio("情报源", sources, key="intel_source") if len(sources) > 1 else SOURCE_GEMINI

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
    if not profile.supports_time_window:
        query = st.text_input(profile.query_label, profile.default_query, key="query")
        return CollectorInput(source=SOURCE_GEMINI, query=query)

    mode = st.radio("选择分析模式", ["实时动态嗅探", "历史事件回溯"], key="intel_mode")
    if mode == "历史事件回溯":
        time_window = st.text_input("历史时间窗口", profile.default_time_window, key="time_window")
        query = st.text_area(profile.query_label, profile.default_query, key="query_history")
        return CollectorInput(source=SOURCE_GEMINI, query=query, time_window=time_window)
    query = st.text_area(profile.query_label, profile.default_query, key="query_live")
    return CollectorInput(source=SOURCE_GEMINI, query=query)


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
        options = {f"{e['source']} ↔ {e['target']} ({e['type']})": index for index, e in enumerate(edges)}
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

    updates: dict[str, float] = {
        "power": st.slider(
            profile.power_label,
            1,
            100,
            int(round(float(node.get("power", 50)))),
            key=f"edit_power_{version}_{node['id']}",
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


def _field_slider(field: NodeField, node: dict[str, Any], version: int) -> float:
    current = field.read(node)
    label = f"{field.tooltip}（{field.unit}）" if field.unit else field.tooltip
    if field.type == "int":
        return float(
            st.slider(
                label,
                int(field.slider_min),
                int(field.slider_max),
                int(current),
                int(field.slider_step),
                key=f"edit_{field.name}_{version}_{node['id']}",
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
        target = st.selectbox(
            "🎯 引爆危机的中心节点 (遭受极端制裁/断供/违约)",
            ["无"] + [node["id"] for node in data["nodes"]],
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

    graph = model.snapshot()
    report = analyze(graph)

    col_graph, col_report = st.columns([13, 7])
    with col_graph:
        _embed_html(render_network_html(graph, report, profile), height=620)
    with col_report:
        _render_report(profile, graph, report, model)

    _render_chat(profile, api_key, model, graph, report)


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
            st.dataframe(report.rows(), hide_index=True)
            st.markdown("**模型排行**")
            st.dataframe(report.by_model(), hide_index=True)
            st.caption(report.verdict())


# ==========================================
# 历史同构检索（只读面板）
# ==========================================
_TYPE_TEXT = {"price": "价格冲击", "physical": "物理断供", "access": "市场准入", "mixed": "混合"}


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
            "四维坐标：价格份额 / 对峙成本 / 缓冲厚度 / 补偿供给。"
            "冲击类型不同直接排除；同组内按极差归一化的平均绝对差排序。"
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
        st.dataframe(
            [
                {
                    "价格份额": f"{v['price_share']:.3f}",
                    "对峙成本": f"{v['conflict_share']:.3f}",
                    "缓冲（年）": f"{v['buffer']:.3f}",
                    "补偿供给": f"{v['substitute_rate']:.3f}",
                }
            ],
            hide_index=True,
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
            clipped = [
                f"{name}（{ratio:.1f}× 极差）"
                for name in analogue.FEATURES
                if (ratio := abs(target.values[name] - fp.values[name]) / (spans.get(name) or 1.0)) > 1.0
            ]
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
        st.dataframe(rows, hide_index=True)
        st.caption(
            "「超极差被截断」的行说明场景落在了历史包围盒之外：那几维的差异按 1.0 计，"
            "再大也不再增大，须回到差异项看原始数值。"
        )


def _render_comparison(outcomes: list[Outcome] | None) -> None:
    if not outcomes:
        return
    st.markdown("##### 🧪 传导模型对照实验（同一张图 / 同一震中 / 同一种子）")
    st.dataframe([outcome.as_row() for outcome in outcomes], hide_index=True)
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
                    f"，缓冲 {buffer['days']:.0f} 天（{buffer['kind']}/{buffer['basis']}）"
                    if buffer
                    else ""
                )
                gain_text = f"，承接转单 +{row['gain_pct']}%" if row.get("gain_pct", 0) > 0 else ""
                st.write(
                    f"- **{row['entity']}**: {row['power_initial']} → {row['power_now']}"
                    f"（-{row['damage_pct']}%，{STATUS_LABELS.get(row['status'], row['status'])}）"
                    f"{buffer_text}{gain_text}"
                )
        else:
            st.write("- 暂无节点受到实质冲击。")

        gainers = [row for row in rows if row.get("gain_pct", 0) > 0.05][:5]
        if gainers:
            st.markdown("##### 📈 结构性受益方（替代/转单）")
            for row in gainers:
                st.write(
                    f"- **{row['entity']}**: {row['power_initial']} → {row['power_now']}"
                    f"（+{row['gain_pct']}%，承接受损方让出的份额）"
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
                        answer = ask_xuanji(
                            api_key, question, context, profile, evidence=_retrieve(question, entities)
                        )
                    except Exception as exc:
                        st.error(f"连接通讯网络失败：请检查 API Key 或网络连通性。错误详情: {exc}")
                        return
                    st.markdown(answer)
        st.session_state.chat_messages.append({"role": "assistant", "content": answer})


# ==========================================
# 待机屏
# ==========================================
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
