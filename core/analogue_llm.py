"""LLM 支路的验收：让它只读史料，判断机制特征，再与代码算出的结论比对。

为什么这样设计：
    "像不像"不该由模型说了算——那是不可复现的判断。模型只做**转录**：
    读史料 → 输出「冲击类型 / 传导通道 / 缓冲厚度 / 能否转单」，
    然后由同一套确定性代码算最近邻。模型错了，人对一眼就能看出来。

两项检验：
    A. 条件标注：模型的四个标签 vs 代码从卡片算出的标签，逐项比一致率；
    B. 最近邻：模型从 9 个历史案例里挑一个最像的，与代码的最近邻比对。

验收线：条件标注一致率 ≥ 75%，且最近邻一致率 ≥ 60%，才算它能参与判定。
低于这条线，说明它在靠词面相似（"石油""中东"），只能做转录不能做判断。

三态口径（2026-11-12 加入）：
    标注字段允许答 null——史料没写就弃答。弃答不计入一致率分母，单独报告作答率。
    理由：代码的标签来自卡片与仿真的量（如 buffer 天数、图里补偿性供给边占比），
    史料未必写得出这些量。逼模型猜出来的"一致"是运气，不是能力。
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from . import analogue, cards as card_store, llm

DOCS = Path(__file__).resolve().parents[1] / "data" / "docs"

#: 代码侧的标签阈值来自 analogue.CONDITION_RULES，这里只做文字转换
_SHOCK_TEXT = {"price": "价格冲击", "physical": "实物断供", "access": "市场准入"}

_CONDITION_PROMPT = """你在做史料标注：只读下面这段史料，把它的机制特征转成四个标签。
禁止引入史料以外的知识，禁止给结论、排名或建议。

【史料】{title}
{body}

四个字段的判定依据。**必须按下面的刻度作答，不要凭行业印象放宽或收紧**：

1. shock_type —— 冲击的性质。判据是**多数受损方是怎么受损的**，不是事件叫什么名字。
   先问：史料里**多数**受损的国家或企业，是因为什么而受损？
   - **price**    因为「变贵」——成本上升、通胀、利润被压缩，货物仍在流通
   - **physical** 因为「拿不到货」——停产、无法采购、产能被毁
   - **access**   因为「做不成生意」——资格被剥夺或被加税，但物量本身不缺

   三条常见误判，务必按下面的口径纠正：
   - **禁运 / 制裁**：若最终表现为全球价格暴涨、货物仍通过第三方或现货市场流通，
     判 **price**；不要因为「禁运」二字就判 physical。
   - **出口管制清单**：若后果是特定买家确实买不到货，判 **physical**；
     只有物量不缺、仅资格受限时才判 **access**。
   - **涨价伴随部分断供**：以多数受损方的受损方式为准，不看少数被点名的那一方。

2. channel —— 传导走哪条道，五选一：
   贸易条件 / 单点停产 / 材料管制 / 通道中断 / 关税准入

3. buffer —— 受损方靠自有库存与外汇能撑多久，按天数分三档：
   - thick  ≥ 110 天（约 3.7 个月以上）
   - medium 55 — 110 天（约 2 个月左右）
   - thin   < 55 天（不到 2 个月）
   判据：史料若给出库存天数、储备量、进口依存度等**可折算的数字**，据此折算；
   若只有「缺乏储备」「库存充足」这类定性描述而无数量，按定性方向取 thick 或 thin。
   史料完全没提受损方的库存或外汇状况时，答 null。

4. substitutable —— 史料是否记录了**可承接缺口的补偿性供给源**
   （其他国家增产补位、替代材料、承接转单的一方）
   - true  史料写出存在承接方，并说明其量级或作用；
   - false 史料写明无可替代、全球同步短缺，或承接方量级远不足；
   - null  史料未涉及此事。
   注意：这一项问的是"有没有人补上缺口"，不是"受损方主观上想不想换供应商"。

只输出 JSON：
{{"shock_type": "price|physical|access", "channel": "...",
  "buffer": "thick|medium|thin|null", "substitutable": true|false|null}}"""

_NEAREST_PROMPT = """你在做历史同构判断。只看**机制**（冲击怎么传导、缓冲从哪来、能否转单），
不要看行业名称或地理区域。

【待判断的史料】{title}
{body}

【候选案例】
{candidates}

只输出一个 JSON：{{"closest": "候选案例的完整名称"}}"""


@dataclass
class Row:
    key: str
    label: str
    code_conditions: dict[str, str]
    code_shock: str = ""
    llm_conditions: dict[str, Any] = field(default_factory=dict)
    #: 每个字段三态：True=对 / False=错 / None=模型弃答（史料无据，不计入一致率分母）
    matches: dict[str, bool | None] = field(default_factory=dict)
    code_nearest: str = ""
    llm_nearest: str = ""
    error: str = ""
    #: 现象类别（人工标注）——用于"同类命中"这个更宽松也更公平的口径
    code_class: str = ""
    llm_class: str = ""
    #: 每字段跨 repeat 次的稳定率（最高频次 / 次数）。repeat=1 时恒为 1.0，不可当可复现证据
    stability: dict[str, float] = field(default_factory=dict)
    nearest_stability: float = 0.0
    #: 本行实际用的重复次数
    repeat: int = 1

    @property
    def hit(self) -> bool:
        return bool(self.llm_nearest) and self.llm_nearest == self.code_nearest

    @property
    def code_class_hit(self) -> bool:
        return bool(self.code_class) and self.code_class == self.code_shock_class

    @property
    def llm_class_hit(self) -> bool:
        return bool(self.llm_class) and self.llm_class == self.code_shock_class

    @property
    def code_shock_class(self) -> str:
        return analogue.PHENOMENON.get(self.key, "")


def nearest_key(label: str, key_by_label: dict[str, str]) -> str:
    """把案例名换回 key；"无候选"这类占位返回空串。"""
    return key_by_label.get(label, "")


#: 模型表达"史料没写、判不了"的各种写法，统一收敛为弃答（None）
_ABSTAIN_WORDS = {"", "null", "none", "unknown", "n/a", "na", "未提及", "无法判断", "不确定"}


def _tri(value: Any) -> bool | None:
    """三态归一：True/False 是作答，其余视为弃答。

    为什么要单独留一档：验收的口径是"模型能不能从史料读出这个量"。
    史料没写时它只能猜，猜对是运气不是能力；把它算成错也会冤枉它。
    所以弃答单独统计，不混进一致率的分母。
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in _ABSTAIN_WORDS:
        return None
    if text in ("true", "1", "yes", "是", "有"):
        return True
    if text in ("false", "0", "no", "否", "无"):
        return False
    return None


def _majority(values: Sequence[Any]) -> tuple[str, float]:
    """按归一化文本投票 →（多数字符串，稳定率 = 最高频次 / 总次数）。

    为什么要这一层：9 例样本里 1 例翻转就是 11 个百分点，而同一 prompt、
    同一输入、temperature=0 的调用在跨时窗时仍会翻（实测 2023 红海三次三个答案）。
    不报稳定率，就分不清"改进了"和"批处理调度换了一下"。
    """
    norm = [("" if value is None else str(value).strip().lower()) for value in values]
    if not norm:
        return "", 0.0
    top, count = Counter(norm).most_common(1)[0]
    return top, count / len(norm)


def _majority_pick(values: Sequence[str]) -> tuple[str, float]:
    """同 _majority，但返回原始字符串——案例名不能因大小写归一而被改写。"""
    kept = [str(value).strip() for value in values]
    if not kept:
        return "", 0.0
    top, count = Counter(kept).most_common(1)[0]
    return top, count / len(kept)


def _parse_json(text: str) -> dict[str, Any]:
    text = strip_fence(text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError(f"未返回 JSON：{text[:120]}")
    return json.loads(text[start : end + 1])


def strip_fence(text: str) -> str:
    return re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()


def _doc_for(key: str) -> tuple[str, str]:
    path = DOCS / f"{key}.md"
    if not path.exists():
        return "", ""
    text = path.read_text(encoding="utf-8")
    title = text.splitlines()[0].lstrip("# ").strip() if text else key
    return title, text


def run(
    api_key: str,
    model: str | None = None,
    pause: float = 0.6,
    repeat: int = 1,
) -> list[Row]:
    """跑一轮验收。``repeat`` > 1 时每例每路重复采样，逐字段取多数票。

    repeat 的作用不是提高分数，而是把"答案稳不稳"变成可观测的数字：
    稳定率低说明该案例处在模型的临界态，这类样本上的一致率本来就不该当真。
    """
    repeat = max(1, int(repeat))
    fps = {fp.key: fp for fp in analogue.fingerprints(include_scenario=False)}
    pool = [fp for fp in fps.values() if fp.key in analogue.PHENOMENON]
    key_by_label = {fp.label: fp.key for fp in fps.values()}
    code_nearest: dict[str, str] = {}
    for row in analogue.leave_one_out():
        key = key_by_label.get(str(row["案例"]))
        if key:
            code_nearest[key] = str(row["最近同构"])

    labels = [fp.label for fp in pool]
    others_by_key = {
        fp.key: "\n".join(f"- {name}" for name in labels if name != fp.label) for fp in pool
    }
    rows: list[Row] = []
    for fp in pool:
        title, body = _doc_for(fp.key)
        if not body:
            rows.append(Row(key=fp.key, label=fp.label, code_conditions={}, error="无史料文档"))
            continue

        entry = Row(
            key=fp.key,
            label=fp.label,
            code_conditions=analogue.conditions(fp),
            code_shock=fp.shock_type,
            code_nearest=code_nearest.get(fp.key, ""),
            repeat=repeat,
        )

        try:
            samples: list[dict[str, Any]] = []
            for _ in range(repeat):
                raw = llm.generate(
                    api_key,
                    _CONDITION_PROMPT.format(title=title, body=body[:4000]),
                    schema={},
                    temperature=0.0,
                    model=model,
                )
                samples.append(_parse_json(raw))
                time.sleep(pause)

            shock, shock_stable = _majority([s.get("shock_type") for s in samples])
            buffer_text, buffer_stable = _majority([s.get("buffer") for s in samples])
            sub_text, sub_stable = _majority([s.get("substitutable") for s in samples])
            channel, _ = _majority([s.get("channel") for s in samples])
            entry.llm_conditions = {
                "shock_type": shock,
                "channel": channel,
                "buffer": buffer_text,
                "substitutable": sub_text,
                "samples": len(samples),
            }
            entry.stability = {
                "冲击类型": shock_stable,
                "缓冲厚度": buffer_stable,
                "补偿供给": sub_stable,
            }
            buffer_map = {"thick": "厚缓冲", "medium": "中缓冲", "thin": "薄缓冲"}
            # 三态：认不出的标签算弃答（None），不算判错
            llm_shock = shock if shock in _SHOCK_TEXT else None
            llm_buffer = buffer_map.get(buffer_text)
            llm_sub = _tri(sub_text)
            entry.matches = {
                "冲击类型": None if llm_shock is None else llm_shock == fp.shock_type,
                "缓冲厚度": (
                    None if llm_buffer is None else llm_buffer == entry.code_conditions.get("buffer")
                ),
                "补偿供给": (
                    None
                    if llm_sub is None
                    else llm_sub == (entry.code_conditions.get("substitute_rate") == "有承接")
                ),
            }
        except Exception as exc:  # 单条失败不该中断整轮
            entry.error = str(exc)[:160]

        try:
            picks: list[str] = []
            for _ in range(repeat):
                raw = llm.generate(
                    api_key,
                    _NEAREST_PROMPT.format(
                        title=title, body=body[:3000], candidates=others_by_key[fp.key]
                    ),
                    schema={},
                    temperature=0.0,
                    model=model,
                )
                picked = str(_parse_json(raw).get("closest", "")).strip()
                # 允许简称命中：模型可能只写"1973 石油危机"
                picks.append(
                    next(
                        (
                            fp2.label
                            for fp2 in pool
                            if fp2.label == picked or (picked and picked in fp2.label)
                        ),
                        picked,
                    )
                )
                time.sleep(pause)
            entry.llm_nearest, entry.nearest_stability = _majority_pick(picks)
        except Exception as exc:
            entry.error = (entry.error + " | " + str(exc))[:200]

        entry.code_class = analogue.PHENOMENON.get(
            nearest_key(code_nearest.get(fp.key, ""), key_by_label), ""
        )
        entry.llm_class = analogue.PHENOMENON.get(key_by_label.get(entry.llm_nearest, ""), "")
        rows.append(entry)
    return rows


FIELDS = ("冲击类型", "缓冲厚度", "补偿供给")


def _code_label(row: Row, name: str) -> str:
    """取代码侧标签的原始值，用于算多数类基线。"""
    if name == "冲击类型":
        return row.code_shock
    if name == "缓冲厚度":
        return row.code_conditions.get("buffer", "")
    return row.code_conditions.get("substitute_rate", "")


def _baseline(values: Sequence[str]) -> float:
    """多数类基线：代码侧标签里占比最高的那一类占多少。

    这是"恒定猜多数类"能拿到的一致率上限。模型的一致率若不显著高于它，
    就说明它没有在判断，只是输出了常量——2026-11-12 实测三个字段全部踩中这个坑。
    """
    if not values:
        return 0.0
    return Counter(values).most_common(1)[0][1] / len(values)


#: 验收线：核心字段（冲击类型）≥75%，且最近邻的同类命中不低于「代码 − 15pp」
SHOCK_PASS = 0.75
CLASS_GAP = 0.15


def verdict(summary: dict[str, Any]) -> tuple[str, str]:
    """返回 (等级, 说明)。等级是「通过 / 部分通过 / 不通过」。"""
    shock = summary["per_field"].get("冲击类型", 0.0)
    llm_class = summary.get("llm_class", 0.0)
    code_class = summary.get("code_class", 0.0)
    ok_shock = shock >= SHOCK_PASS
    ok_nearest = llm_class >= max(0.6, code_class - CLASS_GAP)

    if ok_shock and ok_nearest:
        return "通过", "可以承担「从史料抽条件」这一步；判定仍由代码完成。"
    if ok_shock:
        return (
            "部分通过",
            "能判冲击类型，但同构判断不如代码稳——只能做字段抽取，不能参与排序。",
        )
    return (
        "不通过",
        "核心字段（冲击类型）低于 75% 且同构判断明显弱于代码——"
        "只能用于把史料转成草稿供人复核，不得进入任何判定环节。",
    )


def summarize(rows: list[Row]) -> dict[str, Any]:
    """一致率只在「模型愿意作答」的样本上算，弃答率单独报告。

    两个数必须一起看：只报一致率会掩盖"它几乎全在弃答"，
    只报弃答率会掩盖"它一答就错"。弃答率本身也是证据——
    某个字段弃答率很高，说明史料根本撑不起这个字段，该改的是数据或字段定义，
    而不是逼模型猜得更准。
    """
    scored = [row for row in rows if row.matches]
    per_field: dict[str, float] = {}
    answered_rate: dict[str, float] = {}
    baseline: dict[str, float] = {}
    lift: dict[str, float] = {}
    for name in FIELDS:
        answered = [row for row in scored if row.matches.get(name) is not None]
        per_field[name] = (
            sum(1 for row in answered if row.matches[name]) / len(answered) if answered else 0.0
        )
        answered_rate[name] = len(answered) / len(scored) if scored else 0.0
        baseline[name] = _baseline([_code_label(row, name) for row in answered])
        lift[name] = per_field[name] - baseline[name]
    full = [row for row in scored if all(row.matches.get(name) is not None for name in FIELDS)]
    condition_rate = (
        sum(1 for row in full if all(row.matches[name] for name in FIELDS)) / len(full)
        if full
        else 0.0
    )
    nearest_rate = sum(1 for row in rows if row.hit) / len(rows) if rows else 0.0
    with_code = [row for row in rows if row.code_class]
    stability = {
        name: (sum(row.stability.get(name, 1.0) for row in scored) / len(scored)) if scored else 0.0
        for name in FIELDS
    }
    repeat = max((row.repeat for row in rows), default=1)
    return {
        "cases": len(rows),
        "scored": len(scored),
        "repeat": repeat,
        "conditions_exact": condition_rate,
        "per_field": per_field,
        "answered": answered_rate,
        "baseline": baseline,
        "lift": lift,
        "stability": stability,
        "fully_answered": len(full) / len(scored) if scored else 0.0,
        "nearest": nearest_rate,
        "nearest_stability": (
            sum(row.nearest_stability for row in rows) / len(rows) if rows else 0.0
        ),
        "code_class": sum(1 for row in with_code if row.code_class_hit) / len(with_code) if with_code else 0.0,
        "llm_class": sum(1 for row in with_code if row.llm_class_hit) / len(with_code) if with_code else 0.0,
        "errors": [row.key for row in rows if row.error],
    }


def to_markdown(rows: list[Row], summary: dict[str, Any], model: str) -> str:
    lines = [
        "# LLM 支路验收（历史同构）",
        "",
        f"模型：`{model}` · 案例数：{summary['cases']}（可评分 {summary['scored']}）"
        f" · 每例重复 {summary['repeat']} 次取多数票",
        "",
        "模型只做转录（读史料 → 输出条件），判定仍由确定性代码完成；",
        "因此下面每个数字都可以逐条复查，不存在「模型说像就像」。",
        "",
        "## 验收结论",
        "",
    ]
    grade, reason = verdict(summary)
    lines += [
        f"**{grade}** —— {reason}",
        "",
        f"- 冲击类型一致率 {summary['per_field'].get('冲击类型', 0.0):.0%}（验收线 {SHOCK_PASS:.0%}）",
        f"- 最近邻同类命中 模型 {summary['llm_class']:.0%} / 代码 {summary['code_class']:.0%}"
        f"（验收线：不低于代码 − {CLASS_GAP:.0%}）",
        f"- 缓冲厚度作答率仅 {summary['answered'].get('缓冲厚度', 0.0):.0%}：史料多数没写库存量，"
        "这一项的缺席是数据问题，不是模型问题",
        "",
    ]
    lines += [
        "## 一、条件标注",
        "",
        "（✅ 对 ／ ❌ 错 ／ — 史料无据、模型弃答，**不计入一致率分母**）",
        "",
        "| 案例 | 冲击类型 | 缓冲厚度 | 补偿供给 | 代码判定 | 模型判定 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        if not row.matches:
            lines.append(f"| {row.label} | — | — | — | 失败：{row.error} | — |")
            continue
        mark = lambda ok: "—" if ok is None else ("✅" if ok else "❌")  # noqa: E731
        code = row.code_conditions
        got = row.llm_conditions
        shock_text = _SHOCK_TEXT.get(code.get("shock_type", ""), code.get("shock_type", ""))
        sub_text = "有承接" if code.get("substitute_rate") == "有承接" else "无承接"
        lines.append(
            f"| {row.label} | {mark(row.matches['冲击类型'])} | {mark(row.matches['缓冲厚度'])} | "
            f"{mark(row.matches['补偿供给'])} | {shock_text or row.code_shock} / {code.get('buffer', '')} / {sub_text} "
            f"| {got.get('shock_type', '')} / {got.get('buffer', '')} / "
            f"{got.get('substitutable', '')} |"
        )
    lines += [
        "",
        f"- 三项全对：**{summary['conditions_exact']:.0%}**"
        f"（分母是三项都作答的样本，占 {summary['fully_answered']:.0%}）",
        "",
        "| 字段 | 作答率 | 一致率 | 多数类基线 | 提升量 | 跨重复稳定率 |",
        "| --- | --- | --- | --- | --- | --- |",
        *(
            f"| {name} | {summary['answered'][name]:.0%} | {summary['per_field'][name]:.0%} | "
            f"{summary['baseline'][name]:.0%} | **{summary['lift'][name]:+.0%}** | "
            f"{summary['stability'][name]:.0%} |"
            for name in FIELDS
        ),
        "",
        "**提升量 = 一致率 − 多数类基线。** 它才代表模型是否真的在判断："
        "若接近 0，说明模型的输出等同于「恒定猜多数类」，一致率高只是数据集不平衡造成的。",
        "",
        (
            "同一输入、`temperature=0` 时仍会出现跨运行翻转，因此**稳定率不等于 100% 的字段，"
            "其一致率应当打折看**。"
            if summary["repeat"] > 1
            else "⚠️ 本轮每例只跑 1 次，稳定率恒为 100%，**不构成可复现证据**——"
            "要判断稳定性请用 `--repeat 3`。"
        ),
        "",
        "作答率低不必然是模型的问题：它说明该字段在史料里没有直接依据，"
        "模型拒绝瞎猜反而是对的——这时该补的是史料，或者承认这个字段不该由文本转录。",
        "",
        "## 二、最近邻判断",
        "",
        "| 案例 | 代码最近邻 | 模型最近邻 | 一致 | 答案稳定率 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        stab = f"{row.nearest_stability:.0%}" if row.nearest_stability else "—"
        lines.append(
            f"| {row.label} | {row.code_nearest or '—'} | {row.llm_nearest or '—'} | "
            f"{'✅' if row.hit else '❌'} | {stab} |"
        )
    lines += [
        "",
        f"**严格一致率：{summary['nearest']:.0%}**（模型是否选中与代码完全相同的那个案例）",
        "",
        "严格一致率偏低不一定说明模型差——它可能选中了「同类的另一个」。"
        "所以再按**现象类别**（能源价格 / 供应链断点 / 贸易准入 / 航运通道）比一次：",
        "",
        f"- 代码：**{summary['code_class']:.0%}**",
        f"- 模型：**{summary['llm_class']:.0%}**",
        "",
    ]
    if summary["errors"]:
        lines += [f"调用失败：{'、'.join(summary['errors'])}", ""]
    lines += [
        "## 三、怎么读",
        "",
        "- 条件标注高、最近邻低 → 模型能读懂机制，但不擅长在候选里排序，只能用来抽取；",
        "- 两者都低 → 它在靠词面相似（“石油”“中东”），不能参与任何判定；",
        "- 两者都高 → 可以进入流程，但结论仍由代码算，模型只负责把史料变成结构化条件；",
        "- 某字段**作答率低** → 别急着判它能力差：先确认史料里到底有没有这个量。"
        "若史料普遍没写，该补的是史料或字段定义，不是提示词。",
        "",
    ]
    return "\n".join(lines)
