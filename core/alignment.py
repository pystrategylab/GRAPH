"""阵营一致度（bloc）与禁运（embargo）的来源层。

背景（2026-11-22）：地缘通道引入 `align` 时，它是卡片里手填的 0–1 判断值。
一个能改变读数、却没有任何出处的参数，与这个库「每个数字有出处」的底线冲突。

**第二轮（同日）把它拆成两个字段**，因为审计暴露出它其实混了两件事：

    bloc     同盟：战时会不会站一边    ← 依据：共同防御条约
    embargo  禁运：现在能不能卖货给对方 ← 依据：制裁清单 / 出口管制

对「替代/转单边」起作用的是 **embargo**。若不拆，`CHN→VNM`
（越南承接从中国转出的订单）会因为「中越无共同防御条约」被拦掉——
而那是普通贸易，填任何值都错。

三条纪律：

  1. **不猜**：表里没有的对，bloc→1.0（不限制）、embargo→False（不禁运），
     并在审计里列为缺口；
  2. **离散**：bloc 是五档枚举，embargo 是**是非题**（有/没有制裁）；
  3. **对称 + 有时效**：A–B 等价；表写的是当下口径，2000 年前的卡片
     标为「历史案例，不适用」——1973 年的沙特与伊朗和 2023 年复交后不是一回事。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

import yaml

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
#: 按 (绝对路径, mtime_ns, size) 缓存已解析的阵营/禁运表，避免在仿真内循环重复读盘解析 YAML。
_LOAD_CACHE: dict[tuple[str, int, int], dict[tuple[str, str], dict[str, Any]]] = {}

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "data" / "alignment.yaml"

#: 表里查不到时，bloc 回落到 1.0（**不限制**替代边）。
DEFAULT_ALIGN = 1.0
#: 表里查不到时，embargo 回落到 False（**不禁运**）。缺省必须保持既有行为。
DEFAULT_EMBARGO = False

#: 2000 年前的卡片视为「历史案例」：静态的当下关系表不适用（时代错置）。
HISTORICAL_BEFORE = 2000


def _key(a: str, b: str) -> tuple[str, str]:
    left, right = str(a).upper(), str(b).upper()
    return (left, right) if left <= right else (right, left)


def _load_cached(path: str | Path | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    """带 mtime 校验的内部只读缓存，避免热循环反复读盘。"""
    target = Path(path) if path else REGISTRY
    try:
        st = target.stat()
    except OSError:
        return {}
    cache_key = (str(target.resolve()), st.st_mtime_ns, st.st_size)
    cached = _LOAD_CACHE.get(cache_key)
    if cached is not None:
        return cached
    payload = yaml.load(target.read_text(encoding="utf-8"), Loader=_YAML_LOADER) or {}
    table: dict[tuple[str, str], dict[str, Any]] = {}
    for item in payload.get("pairs") or []:
        if not isinstance(item, dict):
            continue
        a, b = str(item.get("a") or ""), str(item.get("b") or "")
        if not a or not b:
            continue
        table[_key(a, b)] = {
            "value": float(item.get("value", DEFAULT_ALIGN)),
            "bloc": str(item.get("bloc") or ""),
            "embargo": bool(item.get("embargo", False)),
            "since": str(item.get("since") or ""),
            "source": str(item.get("source") or ""),
            "url": str(item.get("url") or ""),
        }
    if len(_LOAD_CACHE) > 32:
        _LOAD_CACHE.clear()
    _LOAD_CACHE[cache_key] = table
    return table


def load(path: str | Path | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    """读取来源表。文件缺失时返回空表（缺数据不该让沙盘起不来）。"""
    return dict(_load_cached(path))


def value(a: str, b: str, path: str | Path | None = None) -> float | None:
    """查一对实体的**阵营一致度**；表里没有返回 None（由调用方决定缺省）。"""
    if not a or not b or str(a).upper() == str(b).upper():
        return None
    entry = _resolve(a, b, _load_cached(path))
    return None if entry is None else float(entry["value"])


def embargo(a: str, b: str, path: str | Path | None = None) -> bool | None:
    """查这一对之间**是否存在禁运/制裁**（阻断供货）；表里没有返回 None。"""
    if not a or not b or str(a).upper() == str(b).upper():
        return None
    entry = _resolve(a, b, _load_cached(path))
    return None if entry is None else bool(entry["embargo"])


def _resolve(a: str, b: str, table: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any] | None:
    """先按原样查，查不到再按「子主体 → 母国」归一化查一次。

    为什么需要（2026-11-22）：卡片里存在 ``RUS_AGRI``（俄方农业主体）这类节点，
    它是俄国的子主体，不是另一个国家。若不做归一化，``POL→RUS_AGRI`` 永远
    查不到 ``POL–RUS`` 那条记录，于是一张卡里同一个国家出现两种答案。

    归一化规则刻意保守：只取 ``_`` 之前的部分再查一次，**不做模糊匹配**。
    查不到就是查不到——猜一个 UZB 出来比缺数据更糟。
    """
    entry = table.get(_key(a, b))
    if entry is not None:
        return entry
    left, right = str(a).upper(), str(b).upper()
    head_l, head_r = left.split("_")[0], right.split("_")[0]
    if (head_l, head_r) == (left, right):
        return None
    return table.get(_key(head_l, head_r))


def lookup(a: str, b: str, path: str | Path | None = None) -> dict[str, Any] | None:
    """返回整条记录（含出处），供审计与界面显示。"""
    if not a or not b or str(a).upper() == str(b).upper():
        return None
    return _resolve(a, b, _load_cached(path))


def _node_kind(card: Any, node_id: str) -> str:
    """卡片里某个节点的实体类型；缺省按档案推断（micro=firm、其余=state）。"""
    for actor in getattr(card, "actors", ()) or ():
        if actor.id == node_id:
            explicit = (getattr(actor, "attrs", {}) or {}).get("kind")
            if explicit:
                return str(explicit)
            break
    return "firm" if getattr(card, "profile_key", "") == "micro" else "state"


def _card_year(card: Any) -> int | None:
    """从卡片 key 前缀取年份（``1973_oil_crisis`` → 1973）。取不到返回 None。"""
    match = re.match(r"^(\d{4})_", str(getattr(card, "key", "")))
    return int(match.group(1)) if match else None


def audit(cards: Iterable[Any], path: str | Path | None = None) -> list[dict[str, Any]]:
    """逐条列出替代/竞争边的**两个维度**来源：merger（bloc）与 embargo（禁运）。

    三档「来源」：
      条约表 / 缺省 / 不适用（非国家间）/ 不适用（历史案例）

    为什么历史案例要单列：静态表写的是当下关系。1973 年的沙特与伊朗是对立阵营，
    2023 年复交——把今天的值套到 1973 年，是**时代错置**，比缺数据更糟。
    """
    table = load(path)
    rows: list[dict[str, Any]] = []
    for card in cards:
        year = _card_year(card)
        for rel in getattr(card, "relations", ()) or ():
            if str(getattr(rel, "type", "")) not in ("substitute", "competition"):
                continue
            left_kind = _node_kind(card, rel.source)
            right_kind = _node_kind(card, rel.target)
            entry = _resolve(rel.source, rel.target, table)

            if left_kind != "state" or right_kind != "state":
                origin, detail = "不适用（非国家间）", f"{left_kind}→{right_kind}"
            elif year is not None and year < HISTORICAL_BEFORE:
                origin, detail = "不适用（历史案例）", f"{year} 年的关系，静态表不覆盖"
            elif getattr(rel, "embargo", None) is not None:
                #: 边级显式：卡片自己说「这条补给线上有没有禁运」。
                #: 用于国家对查表会答错方向的情形（2022 能源卡：问的是承接方能不能卖）。
                origin, detail = "边级显式", "卡片 embargo 字段"
            elif entry is not None:
                origin, detail = "条约表", entry["source"]
            else:
                origin, detail = "缺省", "（表中无此对）"

            #: 通道判定：relief / reroute 是「谁给谁供货」→ 看禁运；
            #: relay / comp 是「同阵营一起涨价 / 竞争」→ 看同盟。
            semantics = (getattr(rel, "semantics", "") or "relief").lower()
            channel = "禁运" if semantics in ("relief", "reroute") else "同盟"

            rows.append(
                {
                    "卡片": getattr(card, "key", ""),
                    "边": f"{rel.source}→{rel.target}",
                    "语义": semantics,
                    "通道": channel,
                    "类型": f"{left_kind}→{right_kind}",
                    "值": entry["value"] if entry else DEFAULT_ALIGN,
                    "禁运": (
                        getattr(rel, "embargo", None)
                        if getattr(rel, "embargo", None) is not None
                        else (entry["embargo"] if entry else DEFAULT_EMBARGO)
                    ),
                    "来源": origin,
                    "出处": detail,
                }
            )
    return rows


def summary(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["来源"]] = counts.get(row["来源"], 0) + 1
    return counts
