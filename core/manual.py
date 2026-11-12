"""璇玑的系统手册库：与史料库分开，引用前缀为 M。

为什么要单独一套：
    史料回答「世界上发生了什么」，手册回答「这个系统怎么用、指标怎么读」。
    混在一个库里，问「overlap@3 是什么」会召回史料段落，
    问「1973 年日本储备多少」又会召回使用说明——两条道互相污染。

用法：
    hits = manual.search("稳定性的阈值")
    for hit in hits: print(hit.ref, hit.snippet)
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from .kb import Hit, KnowledgeBase, format_evidence

ROOT = Path(__file__).resolve().parents[1]
MANUAL_DIR = ROOT / "data" / "manual"
MANUAL_DB = ROOT / "data" / "manual.sqlite3"

#: 进程内单例：手册很小，不必每次重建连接
_cache: KnowledgeBase | None = None


def kb(path: str | Path | None = None) -> KnowledgeBase:
    """取手册库；首次调用时把 data/manual 下的文档扫进去。"""
    global _cache
    if _cache is not None and path is None:
        return _cache
    store = KnowledgeBase(path or MANUAL_DB, prefix="M")
    if store.stats()["chunks"] == 0 and MANUAL_DIR.exists():
        store.add_directory(MANUAL_DIR)
    if path is None:
        _cache = store
    return store


def refresh(path: str | Path | None = None) -> tuple[int, int]:
    """重新扫描手册目录，返回 (文档数, 新增分块数)。"""
    store = kb(path)
    return store.add_directory(MANUAL_DIR)


def search(query: str, limit: int = 3, path: str | Path | None = None) -> list[Hit]:
    """按问题检索手册；空问题或空库时返回空列表。"""
    if not (query or "").strip():
        return []
    store = kb(path)
    if not store.stats()["chunks"]:
        return []
    return store.search(query, limit=limit)


def format_for_prompt(hits: Sequence[Hit], limit_chars: int = 400) -> str:
    """拼成提示词片段（复用史料库的格式化，保证编号样式一致）。"""
    return format_evidence(hits, limit_chars=limit_chars)


def stats(path: str | Path | None = None) -> dict[str, object]:
    return kb(path).stats()
