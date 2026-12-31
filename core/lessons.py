"""历史可迁移经验库：检验类比案例的经验前提（``holds_when``）在当前局势下是否成立。

由原 ``run_lesson_audit.py`` 下沉至 ``core/``，供审计脚本、政策参谋引擎（``policy_advisor``）
与璇玑参谋（``advisor``）共用同一套条件求值口径，避免「只看相似度就乱搬历史经验」。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from . import analogue
from . import cards as card_store

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
ROOT = Path(__file__).resolve().parent.parent
LESSONS_PATH = ROOT / "data" / "lessons.yaml"

_CACHE: dict[tuple[str, int, int], dict[str, list[dict[str, str]]]] = {}


@dataclass(frozen=True)
class TransferableLesson:
    """一条经过前提条件与锚点稳健性双重检验的历史经验。"""

    source_key: str
    source_label: str
    distance: float
    model_hits: int | None
    model_total: int | None
    model_verdict: str
    claim: str
    holds_when: str
    condition_holds: bool
    anchor_credible: bool

    @property
    def usable(self) -> bool:
        """前提成立且来源锚点稳健（或未检）时才可直接引用。"""
        return bool(self.condition_holds and self.anchor_credible)


def load_lessons(path: Path | str | None = None) -> dict[str, list[dict[str, str]]]:
    target = Path(path) if path else LESSONS_PATH
    try:
        st = target.stat()
    except OSError:
        return {}
    key = (str(target.resolve()), st.st_mtime_ns, st.st_size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    payload = yaml.load(target.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
    result = {item["key"]: list(item.get("lessons") or []) for item in payload.get("cases") or []}
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[key] = result
    return result


def env_of(fp: analogue.Fingerprint, card: card_store.Card | None = None) -> dict[str, float]:
    """把一张卡的五维坐标 + 卡片级特征摊成求值变量。"""
    v = fp.values
    env = {
        "price": float(v["price_share"]),
        "conflict": float(v["conflict_share"]),
        "regulatory": float(v["regulatory_share"]),
        "buffer": float(v["buffer"]),
        "substitute": float(v["substitute_rate"]),
        "control": 0.0,
        "fixed_cost": 0.0,
        "weight": 0.0,
    }
    if card is not None:
        env["control"] = max(
            (float(a.attrs.get("control") or 0) for a in card.actors), default=0.0
        )
        env["fixed_cost"] = max(
            (float(a.attrs.get("fixed_cost_share") or 0) for a in card.actors), default=0.0
        )
        if card.relations:
            env["weight"] = sum(r.weight for r in card.relations) / len(card.relations)
    return env


def holds(expr: str, env: dict[str, float]) -> bool:
    """只允许四则与比较，禁用内建函数——表达式来自本仓库的 yaml。"""
    try:
        return bool(eval(expr, {"__builtins__": {}}, env))  # noqa: S307
    except Exception:
        return False


def transferable_lessons(
    card_or_key: card_store.Card | str,
    *,
    limit_anchors: int = 5,
    check_robust: bool = True,
) -> list[TransferableLesson]:
    """为目标卡片筛选同机制池内历史锚点的可迁移经验，并逐条验证前提与锚点稳健性。"""
    if isinstance(card_or_key, card_store.Card):
        card = card_or_key
    else:
        all_cards, _ = card_store.load_cards(include_draft=True)
        card = next((c for c in all_cards if c.key == str(card_or_key)), None)
        if card is None:
            return []

    lessons = load_lessons()
    if not lessons:
        return []

    target_fp = analogue.static_fingerprint(card)
    tenv = env_of(target_fp, card)

    # 优先用同主工具近邻（tier=0，与生产同构口径一致），不足时按多工具声明的次级工具族
    # （tier=1）补齐，最后再退回同 shock_type 有经验的历史卡（tier=2）。
    # 排序保留 tier 优先级，防止跨工具回退卡以更小欧氏距离反超同工具锚点。
    candidates = analogue.analogue_for(card.key, k=max(limit_anchors, 8))
    seen_keys: set[str] = set()
    ordered: list[tuple[int, float, analogue.Fingerprint]] = []
    for dist, fp in candidates:
        if fp.key in lessons and fp.key != card.key and fp.key not in seen_keys:
            seen_keys.add(fp.key)
            ordered.append((0, dist, fp))

    if len(ordered) < limit_anchors:
        pool = [fp for fp in analogue.fingerprints(include_scenario=False) if analogue.is_historical(fp)]
        spans = analogue.feature_ranges(pool)

        # Tier 1: 多工具卡声明的次级工具族（排除已命中的主工具）
        primary_fam = analogue.instrument_family(target_fp.instrument) if target_fp.instrument else ""
        secondary_fams = {
            analogue.instrument_family(name)
            for name in target_fp.instruments
            if name and analogue.instrument_family(name) != primary_fam
        }
        if secondary_fams:
            sec_matches = [
                fp
                for fp in pool
                if fp.key in lessons
                and fp.key != card.key
                and fp.key not in seen_keys
                and secondary_fams
                & {
                    analogue.instrument_family(name)
                    for name in (fp.instruments or ((fp.instrument,) if fp.instrument else ()))
                }
            ]
            sec_matches.sort(key=lambda fp: fp.coordinate_distance(target_fp, spans))
            for fp in sec_matches:
                seen_keys.add(fp.key)
                ordered.append((1, fp.coordinate_distance(target_fp, spans), fp))
                if len(ordered) >= limit_anchors:
                    break

    if len(ordered) < limit_anchors:
        pool = [fp for fp in analogue.fingerprints(include_scenario=False) if analogue.is_historical(fp)]
        spans = analogue.feature_ranges(pool)
        same_type = [
            fp
            for fp in pool
            if fp.shock_type == target_fp.shock_type
            and fp.key in lessons
            and fp.key != card.key
            and fp.key not in seen_keys
        ]
        same_type.sort(key=lambda fp: fp.distance(target_fp, spans))
        for fp in same_type:
            ordered.append((2, fp.distance(target_fp, spans), fp))
            if len(ordered) >= limit_anchors:
                break

    ranked: list[tuple[int, TransferableLesson]] = []
    for tier, dist, fp in ordered[:limit_anchors]:
        hits: int | None = None
        total: int | None = None
        m_verdict = "未检"
        anchor_ok = True
        if check_robust:
            prof = analogue.outcome_profile(fp.key)
            hits, total = analogue.anchor_hits(prof)
            m_verdict = analogue.anchor_verdict(hits, total)
            anchor_ok = hits >= analogue.ANCHOR_MIN_HITS
        for item in lessons.get(fp.key) or []:
            claim = str(item.get("claim") or "").strip()
            expr = str(item.get("holds_when") or "").strip()
            if not claim or not expr:
                continue
            ranked.append(
                (
                    tier,
                    TransferableLesson(
                        source_key=fp.key,
                        source_label=fp.label,
                        distance=round(float(dist), 4),
                        model_hits=hits,
                        model_total=total,
                        model_verdict=m_verdict,
                        claim=claim,
                        holds_when=expr,
                        condition_holds=holds(expr, tenv),
                        anchor_credible=anchor_ok,
                    ),
                )
            )
    ranked.sort(key=lambda pair: (not pair[1].usable, not pair[1].condition_holds, pair[0], pair[1].distance))
    return [pair[1] for pair in ranked]
