"""当前沙盘的历史同构检索：数字由代码给，AI 只做论证。

三层分工，别搅在一起：

    analogue.py       度量本身（五维 Gower 距离、类型硬门槛、留一验证）
    ai_analogue.py    度量对象的适配（卡 → 运行时沙盘）+ AI 论证层
    ui.py             按钮、缓存、无 key 降级

为什么不能直接调 ``analogue.fingerprint()``：
    它要一个 ``Card``。沙盘里的图可能是 LLM 现造的，也可能是「上帝之手」
    改过的，根本没有卡片对象；即便来自卡片，用户改了震中 / 时间尺度 /
    传导模型之后机制坐标也变了。所以这一层从**运行结果**反推五维，
    归一化与距离仍复用 ``analogue``，只是输入换成了 damage_report 与 edges。

三个必须披露的断层（不披露就是把不同口径的数字摆进同一列）：

    1. ``shock_type``：卡片沙盘可读 ``provenance.impact_kind``（"card"）；
       自由沙盘只能从通道占比推断（"inferred"）。推断错会让候选整体跑偏，
       所以界面必须显示来源——用户至少有机会怀疑它。

    2. 缺维：补偿供给要 ``edge["semantics"]``，而 GDELT / LLM 生成的图没有
       这个字段。缺就标 ``missing``、**不参与距离分母**。绝不能按空串当
       relief：那会把「没标」算成「有承接」，系统性压低距离，让任何沙盘
       都显得与历史很像。

    3. AI 不给数字：提示词禁止，代码再用正则扫一遍并**原样报出来**。
       静默过滤会让人以为模型很守规矩，而实际上只是没人看见。

AI 的定位是「提出代码提不出的假设」，不是「重新排序」。排序、距离、
同构项 / 差异项全部由代码算，因为那些是可复算的；AI 负责的是
「为什么像」「在哪里失效」「库里没有但值得一比」——这几件事代码做不了。
"""

from __future__ import annotations

import json
import re
import statistics
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from . import analogue
from .engine import StrategicSandboxModel

#: 与卡库完全共用，避免"两边各列一份维度名"这种经典漂移
FEATURES = analogue.FEATURES

FEATURE_TEXT = {
    "price_share": "价格份额",
    #: 限定词不能省：只写「对峙」时，模型在能源/中东语境里会补成「地缘对峙」，
    #: 而模型里没有这个机制（2026-11-21 实测，见 reports/ 里的截图复盘）。
    "conflict_share": "劳资对峙成本",
    "regulatory_share": "监管成本",
    "buffer": "缓冲（年）",
    "substitute_rate": "补偿供给",
}

CHANNEL_TEXT = {
    "price": "价格（贸易条件）",
    #: 原先写作「对峙（停产 / 制裁）」——「制裁」不在这一通道里，
    #: 它属于 access（市场准入）。多列一个词，模型就会拿它编机制。
    "conflict": "劳资对峙（罢工 / 停产）",
    "regulatory": "监管（固定成本刚性）",
    "none": "无显著通道",
}

SHOCK_SOURCE_TEXT = {
    "card": "卡片声明（可信）",
    "inferred": "由通道占比推断（可能错）",
    "unknown": "未知",
}


@dataclass(frozen=True)
class SceneProfile:
    """一次推演的机制坐标，与 ``analogue.Fingerprint`` 同构但来源不同。"""

    label: str
    values: dict[str, float]
    missing: tuple[str, ...]
    shock_type: str
    shock_source: str
    epicenter: str
    steps: int
    step_days: int
    top_damaged: tuple[tuple[str, float], ...]
    saturated: tuple[str, ...]
    #: 沙盘来自哪张卡（空 = 自由沙盘）。同构检索要把它排除掉——
    #: 一张卡不能当自己的同构候选，这就是留一验证。
    card_key: str = ""

    @property
    def main_channel(self) -> str:
        keys = ("price_share", "conflict_share", "regulatory_share")
        best = max(keys, key=lambda name: self.values.get(name, 0.0))
        if self.values.get(best, 0.0) < 0.10:
            return "none"
        return {"price_share": "price", "conflict_share": "conflict", "regulatory_share": "regulatory"}[
            best
        ]


@dataclass(frozen=True)
class Candidate:
    distance: float
    fingerprint: analogue.Fingerprint
    same_items: tuple[str, ...]
    diff_items: tuple[str, ...]
    clipped: tuple[str, ...]

    @property
    def key(self) -> str:
        return self.fingerprint.key

    @property
    def label(self) -> str:
        return self.fingerprint.label


# --------------------------------------------------------------------------
# 一、把运行时沙盘换算成机制坐标
# --------------------------------------------------------------------------
def _buffer_median(rows: Sequence[dict[str, Any]]) -> float | None:
    days = [
        row["buffer"]["days"]
        for row in rows
        if row.get("buffer") and row["buffer"].get("days")
    ]
    if not days:
        return None
    return statistics.median(days) / 365.0


def _substitute_rate(edges: Sequence[dict[str, Any]]) -> float | None:
    """承接边占比。**任一缺 semantics 就返回 None**（见模块 docstring 第 2 条）。"""
    if not edges or any("semantics" not in edge for edge in edges):
        return None
    counted = sum(
        1
        for edge in edges
        if edge.get("type") in ("substitute", "competition")
        and (edge.get("semantics") or "relief") in ("relief", "reroute")
    )
    return counted / max(len(edges), 1)


def _infer_shock_type(
    data: dict[str, Any], values: dict[str, float]
) -> tuple[str, str]:
    """推断冲击类型，并说明来源。

    顺序刻意与 ``Card.impact_kind`` 保持一致：先看输入侧的缓冲口径
    （approved_capacity 是"对参与权收费"，与是否涨价无关），再看结果侧的
    价格占比，最后落到 physical。顺序不一致会让同一张卡片在两条路径上
    得到不同类型，那比"不知道类型"更糟。
    """
    provenance = dict(data.get("provenance") or {})
    declared = str(provenance.get("impact_kind") or "")
    if declared:
        return declared, "card"

    buffers = {str(edge.get("buffer")) for edge in data.get("edges") or [] if edge.get("buffer")}
    if "approved_capacity" in buffers:
        return "regulatory_cost", "inferred"
    if values.get("price_share", 0.0) >= 0.5:
        return "price", "inferred"
    if "market_access" in buffers:
        return "access", "inferred"
    if values.get("regulatory_share", 0.0) >= 0.10:
        return "regulatory_cost", "inferred"
    return "physical", "inferred"


def scene_profile(
    data: dict[str, Any],
    profile: Any,
    *,
    shock: str | None,
    steps: int,
    seed: int = 7,
    step_days: int | None = None,
    transmission_key: str | None = None,
) -> SceneProfile:
    """跑一遍当前沙盘，把损失拆成机制坐标。

    重跑而不是读 ``model`` 的当前状态：五维要的是**整条轨迹的累积归因**，
    而 ``StrategicSandboxModel`` 的 agent 只保留当前状态（price_damage 等
    是累加后的存量，不是逐通道分账）。0.001 秒/案例，重跑比给状态机加
    历史缓存安全得多——后者会被回测和参数审计反复踩。
    """
    model = StrategicSandboxModel(
        data,
        profile,
        shock_target=shock,
        seed=seed,
        transmission_key=transmission_key,
        step_days=step_days,
    )
    model.run(max(int(steps), 1))
    rows = [row for row in model.damage_report() if row["id"] != shock]

    #: 三条通道的占比走 **静态** 口径（``analogue.static_components``），与参照库
    #: 的坐标同源。原来用 ``Σ通道折损 / Σ总折损``，分母含级联 ⇒ 同一个沙盘
    #: 换个种子或改一处传导强度，坐标就变——而库里那些坐标是静态的，
    #: 两者不可比，且距离不会报错，只会静默偏移（2026-12-04）。
    price_sum, conflict_sum, regulatory_sum, buffer = analogue.static_components(
        data, profile, exclude=shock
    )
    total = price_sum + conflict_sum + regulatory_sum
    values: dict[str, float] = {
        "price_share": round(price_sum / total, 4) if total > 0 else 0.0,
        "conflict_share": round(conflict_sum / total, 4) if total > 0 else 0.0,
        "regulatory_share": round(regulatory_sum / total, 4) if total > 0 else 0.0,
    }
    missing: list[str] = []

    if buffer is None:
        missing.append("buffer")
        values["buffer"] = 0.0
    else:
        values["buffer"] = round(buffer, 4)

    substitute = _substitute_rate(data.get("edges") or [])
    if substitute is None:
        missing.append("substitute_rate")
        values["substitute_rate"] = 0.0
    else:
        values["substitute_rate"] = round(substitute, 4)

    shock_type, source = _infer_shock_type(data, values)
    top = tuple(
        (row["entity"], row["damage_pct"])
        for row in sorted(rows, key=lambda item: -item["damage_pct"])[:5]
        if row["damage_pct"] > 0
    )
    return SceneProfile(
        label=str(data.get("label") or "当前沙盘"),
        values=values,
        missing=tuple(missing),
        shock_type=shock_type,
        shock_source=source,
        epicenter=str(shock or ""),
        steps=int(steps),
        step_days=int(step_days or getattr(profile, "step_days", 0) or 0),
        top_damaged=top,
        saturated=tuple(row["entity"] for row in rows if row.get("saturated")),
        card_key=str((data.get("provenance") or {}).get("card") or ""),
    )


# --------------------------------------------------------------------------
# 二、与卡库比距离（复用 analogue 的归一化与截断规则）
# --------------------------------------------------------------------------
def _distance(
    scene: SceneProfile,
    other: analogue.Fingerprint,
    spans: dict[str, float],
    *,
    ignore_type: bool = False,
) -> float:
    if not ignore_type and scene.shock_type != other.shock_type:
        return 1.0
    parts: list[float] = []
    for name in FEATURES:
        if name in scene.missing:
            continue
        diff, counted = analogue._dim_diff(scene.values[name], other.values[name], spans.get(name) or 0.0)
        if counted:
            parts.append(diff)
    return sum(parts) / len(parts) if parts else 0.0


def _clipped(scene: SceneProfile, other: analogue.Fingerprint, spans: dict[str, float]) -> tuple[str, ...]:
    """落在历史包围盒之外的维度：差异按 1.0 封顶，再大也不再增大。"""
    out: list[str] = []
    for name in FEATURES:
        if name in scene.missing:
            continue
        span = spans.get(name) or 0.0
        delta = abs(scene.values[name] - other.values[name])
        if span > 0:
            if delta / span > 1.0:
                out.append(f"{FEATURE_TEXT[name]}（{delta / span:.1f}× 极差）")
        elif delta > 0:
            out.append(f"{FEATURE_TEXT[name]}（本库无参照）")
    return tuple(out)


def _compare(
    scene: SceneProfile, other: analogue.Fingerprint, spans: dict[str, float]
) -> tuple[list[str], list[str]]:
    """同构项 / 差异项。**不能直接调 ``analogue.compare``**：它会把 missing 维
    当成 0.0 去翻译，于是「这一维没观测」被说成「价格可忽略」，凭空多出一条
    同构（或少一条差异）。判定口径与 ``compare`` 一致，只是跳过缺维。
    """
    left = analogue.conditions(_as_fingerprint(scene))
    same: list[str] = []
    diff: list[str] = []
    for name in FEATURES:
        if name in scene.missing:
            continue
        ratio, counted = analogue._dim_diff(scene.values[name], other.values[name], spans.get(name) or 0.0)
        if not counted:
            continue
        if ratio <= analogue.SAME_TOLERANCE:
            same.append(left[name])
            continue
        #: 差异项统一走 ``analogue.describe_diff``：名字 + 档位 + 原始值 + 门槛，
        #: 四处口径（报告、检索面板、AI 面板、md 导出）共用一份写法，
        #: 免得改了一处、另外三处还在说「本案例/对方」。
        diff.append(
            analogue.describe_diff(
                name,
                scene.values[name],
                other.values[name],
                scene.label,
                other.label,
            )
        )
    return same, diff


def candidates(
    scene: SceneProfile,
    pool: Sequence[analogue.Fingerprint],
    spans: dict[str, float],
    k: int = 3,
) -> list[Candidate]:
    """同类型史料里最近的 k 个。情景卡（draft）不进候选：那不是历史。"""
    history = [
        fp
        for fp in pool
        if analogue.is_historical(fp) and fp.key != scene.card_key
    ]
    same = [fp for fp in history if fp.shock_type == scene.shock_type]
    ranked = sorted(same, key=lambda fp: _distance(scene, fp, spans))
    out: list[Candidate] = []
    for fp in ranked[:k]:
        same_items, diff_items = _compare(scene, fp, spans)
        out.append(
            Candidate(
                distance=round(_distance(scene, fp, spans), 3),
                fingerprint=fp,
                same_items=tuple(same_items),
                diff_items=tuple(diff_items),
                clipped=_clipped(scene, fp, spans),
            )
        )
    return out


def cross_reference(
    scene: SceneProfile,
    pool: Sequence[analogue.Fingerprint],
    spans: dict[str, float],
    k: int = 2,
) -> list[Candidate]:
    """**跨类型**最近的几个。不给它们排"同构"，只用来提示"这最容易被人误用"。

    为什么需要：项目已经吃过一次亏——1979 与红海拓扑同形，一个价格一个物理
    中断，硬类比会得出方向相反的结论。让 AI 主动点名诱饵，比让它多找三个
    "同构"有用得多。
    """
    history = [fp for fp in pool if analogue.is_historical(fp) and fp.key != scene.card_key]
    others = [fp for fp in history if fp.shock_type != scene.shock_type]
    ranked = sorted(others, key=lambda fp: _distance(scene, fp, spans, ignore_type=True))
    out: list[Candidate] = []
    for fp in ranked[:k]:
        same_items, diff_items = _compare(scene, fp, spans)
        out.append(
            Candidate(
                distance=round(_distance(scene, fp, spans, ignore_type=True), 3),
                fingerprint=fp,
                same_items=tuple(same_items),
                diff_items=tuple(diff_items),
                clipped=_clipped(scene, fp, spans),
            )
        )
    return out


def _as_fingerprint(scene: SceneProfile) -> analogue.Fingerprint:
    """``analogue.compare`` 只认 Fingerprint，这里做一次无副作用的包装。

    ``compare`` 用的是"同构项 / 差异项"的**条件翻译**（价格主导 / 薄缓冲 /
    有承接），不看 key，所以包装一个空 key 不会出错。
    """
    return analogue.Fingerprint(
        key="__scene__",
        label=scene.label,
        shock_type=scene.shock_type,
        values=dict(scene.values),
    )


def library_gap(scene: SceneProfile, pool: Sequence[analogue.Fingerprint]) -> str:
    """卡库在这一类型上有几个史料案例——候选池有多大，读者得知道。"""
    same = [
        fp
        for fp in pool
        if analogue.is_historical(fp) and fp.shock_type == scene.shock_type and fp.key != scene.card_key
    ]
    if not same:
        return (
            f"历史库里没有其它「{analogue.TYPE_TEXT.get(scene.shock_type, scene.shock_type)}」"
            "案例。这不是「没找到」，而是「库里没有同类」——此时 AI 的库内论证必然为空，"
            "只能看它的库外联想，而库外联想无法用同一套坐标验证。"
        )
    return (
        f"同类型史料共 {len(same)} 例可作候选。候选池就这么大，"
        "排序精度的上限由它决定，不由模型能力决定。"
    )


# --------------------------------------------------------------------------
# 三、AI 论证层
# --------------------------------------------------------------------------
def _fmt_profile(scene: SceneProfile) -> str:
    lines = [
        f"- 沙盘：{scene.label}",
        f"- 震中：{scene.epicenter or '（未设）'}；周期：{scene.steps} 步 × {scene.step_days} 天",
        f"- 冲击类型：{scene.shock_type}（来源：{SHOCK_SOURCE_TEXT.get(scene.shock_source, scene.shock_source)}）",
        f"- 主通道：{CHANNEL_TEXT.get(scene.main_channel, scene.main_channel)}",
    ]
    for name in FEATURES:
        if name in scene.missing:
            lines.append(f"- {FEATURE_TEXT[name]}：**无观测（不参与比对）**")
        else:
            lines.append(f"- {FEATURE_TEXT[name]}：{scene.values[name]:.4f}")
    if scene.top_damaged:
        injured = "、".join(f"{name} {pct:.1f}%" for name, pct in scene.top_damaged)
        lines.append(f"- 受损最重：{injured}")
    if scene.saturated:
        lines.append(f"- 触顶（数字是压出来的下限）：{'、'.join(scene.saturated)}")
    return "\n".join(lines)


def _fmt_candidates(cands: Sequence[Candidate], with_type: bool = False) -> str:
    if not cands:
        return "（无候选）"
    lines = []
    for item in cands:
        kind = f"[{analogue.TYPE_TEXT.get(item.fingerprint.shock_type, item.fingerprint.shock_type)}] " if with_type else ""
        lines.append(
            f"- {item.key}｜{kind}{item.label}｜同构项：{'、'.join(item.same_items) or '无'}"
            f"｜差异项：{'；'.join(item.diff_items) or '无'}"
        )
    return "\n".join(lines)


def build_prompt(
    scene: SceneProfile,
    cands: Sequence[Candidate],
    decoys: Sequence[Candidate],
    gap_note: str,
    library: Sequence[analogue.Fingerprint] = (),
) -> str:
    """提示词的三条硬约束与 ``analogue.condition_prompt`` 同源：只做标注，不产结论。

    区别在于这次允许它"联想"（库外案例），但联想必须自带缺口说明——
    「要入库还缺哪些字段」这一问，本身就是对联想可信度的自检。

    ``library`` 必须给**全库清单**，不能只给候选：实测只给 3 个同类型候选时，
    模型会把「2011 泰国水灾」当成库外事件推荐——它确实不在候选里，但它就在库里。
    这不是幻觉，是我们没告诉它库有多大。
    """
    keys = "、".join(item.key for item in cands) or "（无）"
    known = "\n".join(f"- {fp.key}｜{fp.label}" for fp in library) or "（空）"
    return (
        "你是战略推演的历史类比顾问。下面是一次**已经跑完**的沙盘推演，以及系统用"
        "机制坐标算出的历史候选。你的任务不是重新排序——排序与距离已经由代码算好——"
        "而是回答代码答不了的问题。\n\n"
        f"## 本次推演的机制画像\n{_fmt_profile(scene)}\n\n"
        f"## 代码算出的同类型候选\n{_fmt_candidates(cands)}\n\n"
        f"## 最容易被误用的跨类型类比（类型不同，不算同构，仅供警示）\n"
        f"{_fmt_candidates(decoys, with_type=True)}\n\n"
        f"## 候选池实况\n{gap_note}\n\n"
        f"## 库里已有的全部案例（key｜名称）\n{known}\n\n"
        "## 维度语义（读数字之前必须先看，写错就会被判为机制幻觉）\n"
        "- **劳资对峙成本**：罢工 / 收入政策谈崩导致的停产损失。"
        "**与地缘对抗、军事冲突、经济制裁无关**——那三类本模型都不建模。\n"
        "- **价格份额**：贸易条件损失（进口账单变贵）占该节点总折损的比例。\n"
        "- **监管成本**：与收入无关的强制支出（合规费、配额溢价）经固定成本刚性放大后的损失。\n"
        "- **缓冲（年）**：受损方缓冲天数的中位数。\n"
        "- **补偿供给**：能承接缺口的替代边（替代供给源 / 受害转单）占比。\n\n"
        "## 硬约束\n"
        "1. **禁止输出任何数字**：不写距离、百分比、分数、排名序号、年份以外的量。"
        "所有数值由代码给出，你只解释机制。\n"
        f"2. 库内引用只能从这些 key 里选：{keys}。编造的 key 会被丢弃，不会报错。\n"
        "3. matches 每条必须写 why（机制上为什么像）、limits（这个类比在哪里失效）、"
        "lesson（若类比成立，对当下最有用的一条教训）。limits 若确实想不到，"
        "明确写「找不到明确的失效点」——不许留空，空着等于没有论证。\n"
        "4. decoys 只放「看起来像、实际不同构」的案例，说清为什么危险。\n"
        "5. outside_library 放**库里没有**、但机制上值得一比的历史事件。"
        "上面「库里已有的全部案例」里出现过的，一律不许放进 outside_library——"
        "那是库内案例，只是没进候选。每条必须写 missing_fields：把它做成一张可比的"
        "卡片还缺哪些字段。写不出就说明这个联想目前不可用。\n"
        "6. **只许使用上面「维度语义」里出现过的机制名**。禁止发明模型里不存在的机制，"
        "例如「地缘对峙成本」「制裁溢价」「军事风险溢价」——本模型没有这些变量，"
        "写出来就是编造。需要一个词时，用「劳资对峙」或「市场准入」。\n"
        "7. 只输出 JSON，不要任何解释性文字。\n\n"
        "## 输出格式\n"
        '{"mechanism": "一句话说清这次冲击的主传导路径",\n'
        ' "matches": [{"case_key": "", "why": "", "limits": "", "lesson": ""}],\n'
        ' "outside_library": [{"event": "", "period": "", "why": "", "missing_fields": ["..."]}],\n'
        ' "decoys": [{"case_key": "", "looks_like": "", "why_not": ""}]}'
    )


def _strip_fence(text: str) -> str:
    body = text.strip()
    if body.startswith("```"):
        body = re.sub(r"^```[a-zA-Z]*\n?", "", body)
        body = re.sub(r"\n?```$", "", body)
    start, end = body.find("{"), body.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return body
    return body[start : end + 1]


#: 只抓「数字 + 百分号」和「距离：数字」两类——这是模型最容易越界写的东西。
#: 不追求覆盖所有数字：宁可漏检几条，也不要为了完备去猜中文数词（"三成"）。
_NUMERIC = re.compile(r"\d+(?:\.\d+)?\s*%|距离\s*[:：]?\s*\d|相似度\s*[:：]?\s*\d")

#: 模型里**不存在**的机制名。命中即「机制幻觉」，与数字幻觉同级。
#:
#: 为什么需要它（2026-11-21 实例）：代码把 `conflict_share` 标成「对峙成本」，
#: AI 在能源/中东语境下把它扩写成「存在**明确的**地缘对峙成本」——
#: 模型里没有这个变量，而且那张卡的 `conflict_share` 只有 0.006。
#: **数字幻觉有正则抓，机制幻觉此前没有任何人抓**，而后者更危险：
#: 它读起来通顺、专业，没人会去查模型里到底有没有这个变量。
#:
#: 只收**确定不存在**的词（地缘/军事/制裁溢价这类）。语义相近但合法的说法
#: （"供应链中断""替代供给"）一律不收——否则会退化成关键词警察，
#: 误报一多，真信号就没人看了。
_MECHANISM_TERMS = re.compile(
    r"地缘对峙|地缘对抗成本|地缘溢价|制裁成本|制裁溢价|"
    r"军事风险|军事冲突|战争溢价|政治风险溢价|主权风险溢价|汇率战|货币战"
)


def _library_echo(event: str, library: Sequence[analogue.Fingerprint]) -> str:
    """这条"库外联想"是不是其实是库内案例。

    只做粗判（标签去数字后的前两三个字是否出现在事件名里），因为它的用途是
    **提示**而不是删除：模型把库内案例当库外推荐，实测发生过（2011 泰国水灾），
    而它的标签里有「泰国」、事件名里也有——这种重叠已经足够让人自己核对。
    误报的代价只是一句多余提醒，漏报的代价是读者以为找到了新案例。
    """
    plain = re.sub(r"\d+", "", event)
    for fp in library:
        head = re.sub(r"\d+", "", fp.label).replace(" ", "")
        if len(head) < 2:
            continue
        if head[:2] in plain or head[:3] in plain:
            return fp.key
    return None


def parse_verdict(
    text: str,
    allowed_keys: Iterable[str],
    library: Sequence[analogue.Fingerprint] = (),
) -> dict[str, Any]:
    """解析并**逐条**校验。丢弃的东西要记账，不能悄悄少几条。

    返回值里 ``dropped`` / ``numeric_claims`` 是给界面用的：前者说明模型引用了
    不存在的案例（幻觉），后者说明它违反了"不给数字"。两者都必须显示，
    否则用户看到一份"干净"的结论，实际上只是过滤器在替他满意。
    """
    payload = json.loads(_strip_fence(text))
    if not isinstance(payload, dict):
        raise ValueError(f"模型没有返回 JSON 对象：{type(payload).__name__}")

    allowed = {str(key) for key in allowed_keys}
    dropped: list[str] = []
    matches: list[dict[str, str]] = []
    for item in payload.get("matches") or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("case_key") or "")
        if key not in allowed:
            dropped.append(f"match:{key or '(空)'}")
            continue
        why = str(item.get("why") or "").strip()
        limits = str(item.get("limits") or "").strip()
        if not why or not limits:
            dropped.append(f"match:{key}（缺 why/limits）")
            continue
        matches.append(
            {"case_key": key, "why": why, "limits": limits, "lesson": str(item.get("lesson") or "").strip()}
        )

    decoys: list[dict[str, str]] = []
    for item in payload.get("decoys") or []:
        if not isinstance(item, dict):
            continue
        looks, why_not = str(item.get("looks_like") or "").strip(), str(item.get("why_not") or "").strip()
        if not looks or not why_not:
            continue
        decoys.append(
            {"case_key": str(item.get("case_key") or ""), "looks_like": looks, "why_not": why_not}
        )

    outside: list[dict[str, Any]] = []
    duplicates: list[str] = []
    for item in payload.get("outside_library") or []:
        if not isinstance(item, dict):
            continue
        event = str(item.get("event") or "").strip()
        if not event:
            continue
        echo = _library_echo(event, library)
        if echo:
            duplicates.append(f"{event}（疑似就是库内的 {echo}，不是库外案例）")
            continue
        fields = [str(x) for x in (item.get("missing_fields") or []) if str(x).strip()]
        outside.append(
            {
                "event": event,
                "period": str(item.get("period") or "").strip(),
                "why": str(item.get("why") or "").strip(),
                "missing_fields": fields,
            }
        )

    blobs = [str(payload.get("mechanism") or "")]
    blobs += [f"{m['why']} {m['limits']} {m['lesson']}" for m in matches]
    blobs += [f"{d['looks_like']} {d['why_not']}" for d in decoys]
    blobs += [f"{o['why']}" for o in outside]
    claims = [hit.group(0) for blob in blobs for hit in _NUMERIC.finditer(blob)]
    #: 机制幻觉：模型造了本模型没有的变量名。**不过滤、不改写**，原样报出来。
    invented = sorted({hit.group(0) for blob in blobs for hit in _MECHANISM_TERMS.finditer(blob)})

    return {
        "mechanism": str(payload.get("mechanism") or "").strip(),
        "matches": matches,
        "decoys": decoys,
        "outside_library": outside,
        "dropped": dropped,
        "duplicates": duplicates,
        "numeric_claims": claims,
        "invented_mechanisms": invented,
    }


def render_markdown(
    scene: SceneProfile,
    cands: Sequence[Candidate],
    verdict: dict[str, Any],
    *,
    provider: str = "",
) -> str:
    """导出成 md。数字全部来自 scene / cands，AI 段落原样引用。"""
    lines = [
        f"# 历史同构检索：{scene.label}",
        "",
        f"- 震中：{scene.epicenter or '（未设）'}",
        f"- 周期：{scene.steps} 步 × {scene.step_days} 天",
        f"- 冲击类型：{scene.shock_type}（{SHOCK_SOURCE_TEXT.get(scene.shock_source, scene.shock_source)}）",
        f"- 主通道：{CHANNEL_TEXT.get(scene.main_channel, scene.main_channel)}",
    ]
    if provider:
        lines.append(f"- 论证模型：{provider}")
    lines += ["", "## 机制坐标", "", "| 维度 | 值 |", "|---|---|"]
    for name in FEATURES:
        value = "无观测（不参与比对）" if name in scene.missing else f"{scene.values[name]:.4f}"
        lines.append(f"| {FEATURE_TEXT[name]} | {value} |")

    lines += ["", "## 代码算出的候选", "", "| 案例 | 距离 | 同构项 | 差异项 | 超极差被截断 |", "|---|---|---|---|---|"]
    for item in cands:
        lines.append(
            f"| {item.label} | {item.distance:.3f} | {'、'.join(item.same_items) or '无'} | "
            f"{'；'.join(item.diff_items) or '无'} | {'、'.join(item.clipped) or ''} |"
        )

    if verdict.get("mechanism"):
        lines += ["", "## 主传导路径（AI）", "", verdict["mechanism"]]
    if verdict.get("matches"):
        lines += ["", "## 库内论证（AI）", ""]
        for item in verdict["matches"]:
            lines.append(f"### {item['case_key']}")
            lines.append(f"- **为什么像**：{item['why']}")
            lines.append(f"- **在哪里失效**：{item['limits']}")
            if item.get("lesson"):
                lines.append(f"- **可迁移的教训**：{item['lesson']}")
            lines.append("")
    if verdict.get("decoys"):
        lines += ["## 诱饵：看起来像、实际不同构（AI）", ""]
        for item in verdict["decoys"]:
            lines.append(f"- **{item['case_key'] or item['looks_like']}**：{item['why_not']}")
        lines.append("")
    if verdict.get("outside_library"):
        lines += ["## 库外联想（AI，未经坐标校验）", ""]
        for item in verdict["outside_library"]:
            period = f"（{item['period']}）" if item["period"] else ""
            lines.append(f"- **{item['event']}**{period}：{item['why']}")
            if item["missing_fields"]:
                lines.append(f"  - 要入库还缺：{'、'.join(item['missing_fields'])}")
            else:
                lines.append("  - 未说明缺哪些字段 ⇒ 目前不可用")
        lines.append("")
    if verdict.get("numeric_claims"):
        lines += [
            "## 越界提示",
            "",
            f"AI 输出里出现了数字（{'、'.join(verdict['numeric_claims'][:6])}）。"
            "本工具的数字一律由代码给出，这些数字未经复算，不应引用。",
            "",
        ]
    if verdict.get("invented_mechanisms"):
        lines += [
            "> ⚠ **AI 使用了模型里不存在的机制**："
            + "、".join(verdict["invented_mechanisms"])
            + "。本模型只有五类通道——价格（贸易条件）、物理断供、市场准入、"
            "监管成本、劳资对峙。上面这些词是模型自己造的，**不得当作系统结论引用**；"
            "若它出现在论证里，那段论证的因果链需要重写。",
            "",
        ]
    if verdict.get("duplicates"):
        lines += ["## 被剔出的「库外」联想", "", "、".join(verdict["duplicates"]), ""]
    if verdict.get("dropped"):
        lines += ["## 被丢弃的条目", "", "、".join(verdict["dropped"]), ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 四、这里没有「一致率」验收，理由如下
# --------------------------------------------------------------------------
# 项目对 LLM 支路的纪律是「一致率必须配 baseline 与 lift」（见验收纪律）。
# 这条纪律在这里**不适用**，而且不是被豁免：
#
# 本设计明确要求 AI 不要重新排序（排序是可复算的东西，交给代码），于是它的
# 首选永远就是代码给的第一名——一致率恒为 1.0。一个恒为常数的指标没有信息量，
# 跑出来只会让人误以为"验收过了"。
#
# 真正该问的是「AI 有没有产出代码给不了的东西」，而这一问由三处强制：
#   ① limits 缺失即丢弃——每条论证必须自带失效点，写不出就说明没有论证；
#   ② 白名单校验——引用了不存在的案例就丢（实测未出现，但闸必须有）；
#   ③ duplicates 检查——把库内案例当库外推荐要剔出来（实测**出现过**）。
# 这三条都可证伪（变异 ㉙ ㉚ ㉛ 会红），比一个好看的一致率实在。


__all__ = [
    "FEATURES",
    "FEATURE_TEXT",
    "SHOCK_SOURCE_TEXT",
    "CHANNEL_TEXT",
    "SceneProfile",
    "Candidate",
    "scene_profile",
    "candidates",
    "cross_reference",
    "library_gap",
    "build_prompt",
    "parse_verdict",
    "render_markdown",
]
