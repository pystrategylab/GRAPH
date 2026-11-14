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
#: 目录 mtime 快照。变了就重扫，否则只做一次 stat 比较就返回。
_cache_stamp: float = -1.0
#: 最近一次同步的实际变更计数。`refresh()` 要能报出「这次进了什么」——
#: 否则一旦 `kb()` 先同步过，refresh 的第二次同步必然全零，读数看着像没生效。
_last_sync: dict[str, int] | None = None


def _dir_stamp() -> float:
    """手册目录的最新修改时间，用于让缓存失效（改完 md 不必重启进程）。"""
    if not MANUAL_DIR.exists():
        return 0.0
    stamps = [p.stat().st_mtime for p in MANUAL_DIR.iterdir() if p.suffix in {".md", ".txt"}]
    return max(stamps, default=0.0)


def kb(path: str | Path | None = None) -> KnowledgeBase:
    """取手册库，并保证它与 ``data/manual`` 目录当前状态一致。

    ★ 这里曾经写成「只在库为空时扫一遍」。后果是：往目录里新增文档后，
    索引永远不更新，璇玑答不出新内容，而界面上显示的篇数还是旧的——
    「接了知识库」和「知识库生效」变成两件事。现在每次取库都做增量同步，
    文档改了替换、加了新增、删了移除，且用目录 mtime 挡住多余的重复扫描。
    """
    global _cache, _cache_stamp, _last_sync
    if path is not None:
        store = KnowledgeBase(path, prefix="M")
        store.sync_directory(MANUAL_DIR)
        return store

    stamp = _dir_stamp()
    if _cache is not None and stamp == _cache_stamp:
        return _cache

    store = _cache if _cache is not None else KnowledgeBase(MANUAL_DB, prefix="M")
    _last_sync = store.sync_directory(MANUAL_DIR)
    _cache, _cache_stamp = store, stamp
    return store


def refresh(path: str | Path | None = None) -> dict[str, int]:
    """强制重扫手册目录并与库对齐，返回本次真正发生的变更。

    ``{"files": 目录文件数, "added": 新增篇数, "replaced": 内容变更篇数,
    "removed": 源文件已消失的篇数, "chunks": 写入分块数}``
    """
    global _cache_stamp, _last_sync
    _last_sync = None
    store = kb(path)  # mtime 变了的话，同步已在这里发生
    if _last_sync is None:
        _last_sync = store.sync_directory(MANUAL_DIR)
    if path is None:
        _cache_stamp = _dir_stamp()
    return _last_sync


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
