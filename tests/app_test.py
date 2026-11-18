"""端到端界面回归（Streamlit AppTest，不联网）。

    python tests/app_test.py

用假的 LLM / GDELT 函数替换网络调用，依次点击：采集 → 推演 → 累加推演 → 重置 →
注入变量 → 切断连线 → 对话 → 撤销干涉 → 切换传导模型 → 并行对比 →
GDELT 建图 → 混合赋权，覆盖三个入口。
"""

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from streamlit.testing.v1 import AppTest  # noqa: E402

import core.ui as ui  # noqa: E402
from core import backtest as _backtest  # noqa: E402
from smoke_test import SAMPLE  # noqa: E402

FAKE_PROVENANCE = {"source": "GDELT 2.0 Event Export", "windows": [{"url": "fake", "rows": 1, "events": 1, "error": None}]}
FAKE_ATTRIBUTES = {
    "nodes": [
        {**node, "power": min(100, int(node["power"]) + 1)} for node in SAMPLE["nodes"]
    ],
    "analytical_summary": "赋权后的摘要。",
}

CALLS = {"llm": 0}


def _fake_fetch(*args, **kwargs):
    CALLS["llm"] += 1
    return SAMPLE


ui.fetch_intelligence_graph = _fake_fetch
ui.ask_xuanji = lambda *args, **kwargs: "**敌方**拓扑已塌陷，衢地节点为台积电。"
ui.gdelt.fetch_event_graph = lambda *args, **kwargs: {**SAMPLE, "provenance": dict(FAKE_PROVENANCE)}
ui.fetch_node_attributes = lambda *args, **kwargs: FAKE_ATTRIBUTES


def click(elements, label):
    for element in elements:
        if element.label == label:
            return element.click()
    raise AssertionError(f"未找到按钮: {label} | 现有: {[e.label for e in elements]}")


def select(elements, label, value):
    for element in elements:
        if element.label == label:
            return element.set_value(value)
    raise AssertionError(f"未找到下拉框: {label} | 现有: {[e.label for e in elements]}")


ENTRIES = {
    "Graph.py": "🔍 检索全网并生成图谱",
    "Graph_Macro.py": "🔍 穿越并生成战略图谱",
    "Graph_Micro.py": "🔍 链接财报库并提取图谱",
}

KB_DIR = tempfile.mkdtemp(prefix="graph_kb_")
KB_PATH = str(Path(KB_DIR) / "kb.sqlite3")

for entry, search_label in ENTRIES.items():
    at = AppTest.from_file(str(ROOT / entry), default_timeout=60).run()
    # 史料库指向临时库，避免测试污染用户的 data/kb.sqlite3
    at.session_state["kb_path"] = KB_PATH
    at.run()
    assert not at.exception, at.exception

    # 0) 待机屏必须有"第一次使用"引导与示例按钮（新手入口不能悄悄消失）
    assert any("第一次使用" in md.value for md in at.markdown), entry
    assert any(button.label.startswith("📥 ") for button in at.button), entry

    # 1) 采集情报
    at.sidebar.text_input[0].set_value("fake-key")
    click(at.sidebar.button, search_label).run()
    assert not at.exception, at.exception
    assert at.session_state["original_data"]["nodes"]

    # 2) 推演 6 个周期
    click(at.button, "🚀 运转平行宇宙沙盘").run()
    assert not at.exception, at.exception
    assert at.session_state["sim"].model.step_count == 6

    # 3) 再次点击应累加（模型在 session 中持久化）
    click(at.button, "🚀 运转平行宇宙沙盘").run()
    assert at.session_state["sim"].model.step_count == 12

    # 4) 重置推演（rerun 后会重建一个 0 步的新会话）
    click(at.button, "⏪ 重置推演").run()
    assert at.session_state["sim"].model.step_count == 0

    # 5) 修改节点属性
    click(at.sidebar.button, "💾 注入变量").run()
    assert not at.exception, at.exception

    # 6) 切断连线
    before = len(at.session_state["mutated_data"]["edges"])
    click(at.sidebar.button, "🚫 切断此关系").run()
    assert len(at.session_state["mutated_data"]["edges"]) == before - 1

    # 7) 对话
    assert at.chat_input, "未找到 chat_input"
    at.chat_input[0].set_value("分析当前脆弱性").run()
    assert not at.exception, at.exception
    assert any("衢地" in message["content"] for message in at.session_state["chat_messages"])

    # 8) 撤销干涉
    click(at.sidebar.button, "⏪ 撤销干涉 (回归正史)").run()
    assert len(at.session_state["mutated_data"]["edges"]) == len(SAMPLE["edges"])

    # 9) 切换传导模型 → 状态重建
    select(at.selectbox, "⚙️ 传导模型", "SIR 仓室传播").run()
    assert not at.exception, at.exception
    assert at.session_state["sim"].model.transmission.key == "sir"
    assert at.session_state["sim"].model.step_count == 0

    # 10) 并行对比：同一张图上跑全部可用模型
    select(at.selectbox, "🎯 引爆危机的中心节点 (遭受极端制裁/断供/违约)", "TW").run()
    click(at.button, "🔀 并行对比全部模型").run()
    assert not at.exception, at.exception
    outcomes = at.session_state["comparison"]["outcomes"]
    assert len(outcomes) >= 3, outcomes
    assert {outcome.key for outcome in outcomes} >= {"sir", "threshold"}

    # 11) 历史回测台
    click(at.button, "▶ 运行全部基准案例").run()
    assert not at.exception, at.exception
    report = at.session_state["backtest_report"]
    # 不写死案例数：卡片库会长（10 → 12 → …），钉死数字的后果是每加一张卡就要改一次测试，
    # 而「改测试让它过」正是这类回归最容易被顺手做坏的地方。这里钉的是**对齐关系**：
    # 回测台跑到的案例数必须等于基准库里的案例数。
    expected = len(_backtest.load_cases())
    assert expected >= 10, f"基准库只剩 {expected} 个案例，回测已失去统计意义"
    assert len(report.cases) == expected and report.scores, (
        f"回测台跑了 {len(report.cases)} 个案例，基准库有 {expected} 个"
    )

    # 12) 本地史料库面板（L1，可选）：能开关且不破坏主流程
    assert at.sidebar.checkbox, "未找到史料库开关"
    at.sidebar.checkbox[0].check().run()
    assert not at.exception, at.exception
    assert at.session_state["kb_enabled"] is True
    click(at.sidebar.button, "📂 扫描 data/docs 目录").run()
    assert not at.exception, at.exception

    # 13) 事件卡片：载入沙盘（该档案有已签核卡片时）
    load_buttons = [button for button in at.sidebar.button if button.label == "📥 载入"]
    if load_buttons:
        load_buttons[0].click().run()
        assert not at.exception, at.exception
        assert at.session_state["original_data"]["provenance"]["source"] == "事件卡片"
        assert at.session_state["mutated_data"]["nodes"]

    # 13b) 卡片优先：查询命中已签核卡片时不再调用模型
    if entry == "Graph_Macro.py":
        at.sidebar.text_area[0].set_value("1973 石油危机").run()
        before = CALLS["llm"]
        click(at.sidebar.button, "🔍 穿越并生成战略图谱").run()
        assert not at.exception, at.exception
        assert CALLS["llm"] == before, "命中卡片时不应调用模型"
        assert at.session_state["original_data"]["provenance"]["source"] == "事件卡片"

    # 14) GDELT 情报源（仅地缘/宏观入口提供）
    if at.sidebar.radio and at.sidebar.radio[0].options and "GDELT 事件库" in at.sidebar.radio[0].options:
        at.sidebar.radio[0].set_value("GDELT 事件库").run()
        click(at.sidebar.button, "📡 构建事件图谱").run()
        assert not at.exception, at.exception
        assert at.session_state["original_data"]["provenance"]["source"].startswith("GDELT")

        # 15) 混合模式：事件库拓扑 + 模型赋权
        at.sidebar.radio[0].set_value("GDELT + LLM 赋权").run()
        click(at.sidebar.button, "📡 构建事件图谱").run()
        assert not at.exception, at.exception
        provenance = at.session_state["original_data"]["provenance"]
        assert "attribute_model" in provenance

    print(f"[ok] {entry}")

shutil.rmtree(KB_DIR, ignore_errors=True)
print("APPTEST PASSED")
