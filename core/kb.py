"""本地史料库（L1）：SQLite + FTS5，零运维、可 diff、可随项目走。

为什么不用向量库：
    项目规模是几十到几百篇史料，真正的痛点是「能不能指到原文」，不是「语义召回」。
    SQLite 单文件 + 全文索引已经够用，且没有 embedding 服务、没有额外密钥、没有运维。

中文检索的关键处理：
    SQLite 的 unicode61 分词器不切中文，trigram 分词器又不支持 2 字词（"德国""日本"全部失效）。
    因此这里自己做 CJK 二元切分（bigram）后入库，查询同样切分再用 OR 组合——
    这是中文全文检索的经典做法，2 字实体、长句、英文缩写都能命中。
    小语料下 bm25 的区分度很差，所以最终排序用「词覆盖率 + bm25 + 实体命中」的混合分。

引用契约：
    每个分块有稳定的 ``chunk_id``，对外暴露为 ``E12`` 形式。
    抽取与参谋的输出都要求用 ``[E12]`` 标注依据，回答落盘前会校验编号是否真实存在。
    注意：``clear()`` 会重置自增 id，旧的引用编号随之失效。
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Sequence

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "data" / "kb.sqlite3"
DEFAULT_DOCS_DIR = ROOT / "data" / "docs"

MAX_CHARS = 700
OVERLAP = 80

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_\-.]*")
_REF = re.compile(r"\[?E(\d+)\]?")

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    source TEXT DEFAULT '',
    published TEXT DEFAULT '',
    tags TEXT DEFAULT '',
    sha TEXT NOT NULL UNIQUE,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL,
    body TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    search_text, title, tokenize='unicode61'
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
"""

SEARCH_SQL = """
SELECT c.id, c.doc_id, c.body, d.title, d.source, d.published,
       bm25(chunks_fts, 1.0, 2.5) AS rank
FROM chunks_fts
JOIN chunks c ON c.id = chunks_fts.rowid
JOIN documents d ON d.id = c.doc_id
WHERE chunks_fts MATCH ?
ORDER BY rank
LIMIT ?
"""


def tokenize(text: str) -> list[str]:
    """CJK 二元切分 + 英文词，保留短词组以提高精确命中。"""
    tokens: list[str] = []
    for run in _CJK_RUN.findall(text):
        if len(run) == 1:
            tokens.append(run)
            continue
        tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
        if len(run) <= 6:
            tokens.append(run)
    tokens.extend(word.lower() for word in _WORD.findall(text))
    return list(dict.fromkeys(tokens))


def split_text(text: str, max_chars: int = MAX_CHARS, overlap: int = OVERLAP) -> list[str]:
    paragraphs = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    chunks: list[str] = []
    buffer = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            start = 0
            while start < len(paragraph):
                chunks.append(paragraph[start : start + max_chars])
                start += max_chars - overlap
        elif len(buffer) + len(paragraph) + 1 <= max_chars:
            buffer = f"{buffer}\n{paragraph}" if buffer else paragraph
        else:
            chunks.append(buffer)
            buffer = paragraph
    if buffer:
        chunks.append(buffer)
    if not chunks and text.strip():
        chunks.append(text.strip()[:max_chars])
    return chunks


@dataclass(frozen=True)
class Hit:
    chunk_id: int
    doc_id: int
    title: str
    source: str
    published: str
    body: str
    score: float
    #: 引用前缀：史料库用 E，系统手册用 M——两套证据不能混编号
    prefix: str = "E"

    @property
    def ref(self) -> str:
        return f"{self.prefix}{self.chunk_id}"

    @property
    def snippet(self) -> str:
        text = self.body.strip().replace("\n", " ")
        return text[:160] + ("…" if len(text) > 160 else "")


def format_evidence(hits: Sequence[Hit], limit_chars: int = 420) -> str:
    lines = []
    for hit in hits:
        origin = "，".join(part for part in (hit.source, hit.published) if part) or "出处未标注"
        body = hit.body.strip().replace("\n", " ")
        lines.append(f"[{hit.ref}]《{hit.title}》（{origin}）：{body[:limit_chars]}")
    return "\n".join(lines)


class KnowledgeBase:
    """本地史料库。每次操作开一个短连接并确保关闭，避免 Windows 下文件锁与连接泄漏。"""

    def __init__(self, path: str | Path = DEFAULT_PATH, prefix: str = "E"):
        self.path = Path(path)
        self.prefix = prefix
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._session() as con:
            con.executescript(SCHEMA)
            con.commit()

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    # ---- 写入 ----
    def add_document(
        self,
        title: str,
        text: str,
        source: str = "",
        published: str = "",
        tags: str = "",
    ) -> tuple[int, int]:
        """入库一篇文档，返回 (doc_id, 新增分块数)。相同内容重复入库是幂等的。"""
        body = (text or "").strip()
        if not body:
            return 0, 0
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        chunks = split_text(body)
        display_title = title.strip() or "未命名史料"

        with self._session() as con:
            existing = con.execute("SELECT id FROM documents WHERE sha = ?", (digest,)).fetchone()
            if existing:
                return int(existing["id"]), 0
            cursor = con.execute(
                "INSERT INTO documents(title, source, published, tags, sha, added_at) VALUES (?,?,?,?,?,?)",
                (
                    display_title,
                    source,
                    published,
                    tags,
                    digest,
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )
            doc_id = int(cursor.lastrowid)
            for ordinal, chunk in enumerate(chunks):
                chunk_cursor = con.execute(
                    "INSERT INTO chunks(doc_id, ordinal, body) VALUES (?,?,?)", (doc_id, ordinal, chunk)
                )
                con.execute(
                    "INSERT INTO chunks_fts(rowid, search_text, title) VALUES (?,?,?)",
                    (int(chunk_cursor.lastrowid), " ".join(tokenize(chunk)), display_title),
                )
        return doc_id, len(chunks)

    def add_file(self, path: str | Path) -> tuple[int, int]:
        file_path = Path(path)
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        # 优先用 Markdown 一级标题作为题名，引用里可读性更好
        heading = re.search(r"^#\s+(.+)$", text, flags=re.MULTILINE)
        title = heading.group(1).strip() if heading else file_path.stem
        return self.add_document(title=title, text=text, source=file_path.name)

    def add_directory(self, directory: str | Path = DEFAULT_DOCS_DIR) -> tuple[int, int]:
        folder = Path(directory)
        if not folder.exists():
            return 0, 0
        documents = chunks = 0
        for pattern in ("*.md", "*.txt"):
            for file_path in sorted(folder.glob(pattern)):
                doc_id, added = self.add_file(file_path)
                documents += 1 if doc_id else 0
                chunks += added
        return documents, chunks

    # ---- 读取 ----
    def search(self, query: str, limit: int = 6, entities: Iterable[str] = ()) -> list[Hit]:
        terms = tokenize(query)
        if not terms:
            return []
        match = " OR ".join(f'"{term}"' for term in terms)
        names = [name for name in entities if name]

        with self._session() as con:
            rows = con.execute(SEARCH_SQL, (match, max(limit * 4, limit))).fetchall()

        hits: list[Hit] = []
        for row in rows:
            body = row["body"]
            lowered = body.lower()
            coverage = sum(1 for term in terms if term in lowered) / len(terms)
            boost = sum(1.0 for name in names if name in body)
            bm25 = -float(row["rank"]) if float(row["rank"]) < 0 else 0.0
            hits.append(
                Hit(
                    chunk_id=int(row["id"]),
                    doc_id=int(row["doc_id"]),
                    prefix=self.prefix,
                    title=row["title"],
                    source=row["source"] or "",
                    published=row["published"] or "",
                    body=body,
                    score=round(coverage * 3.0 + min(bm25, 1.0) + boost * 1.5, 4),
                )
            )
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits[:limit]

    def get(self, ref: str) -> Hit | None:
        """按 E12 或 [E12] 形式取回分块，用于校验引用是否真实存在。"""
        match = _REF.fullmatch(str(ref).strip())
        if not match:
            return None
        chunk_id = int(match.group(1))
        with self._session() as con:
            row = con.execute(
                "SELECT c.id, c.doc_id, c.body, d.title, d.source, d.published "
                "FROM chunks c JOIN documents d ON d.id = c.doc_id WHERE c.id = ?",
                (chunk_id,),
            ).fetchone()
        if row is None:
            return None
        return Hit(
            int(row["id"]), int(row["doc_id"]), row["title"],
            row["source"] or "", row["published"] or "", row["body"], 0.0,
            self.prefix,
        )

    def stats(self) -> dict[str, object]:
        with self._session() as con:
            documents = con.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
            chunks = con.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
        size = self.path.stat().st_size if self.path.exists() else 0
        return {
            "documents": int(documents),
            "chunks": int(chunks),
            "path": str(self.path),
            "size_kb": round(size / 1024, 1),
        }

    def documents(self) -> list[dict[str, object]]:
        with self._session() as con:
            rows = con.execute(
                "SELECT d.id, d.title, d.source, d.published, d.added_at, COUNT(c.id) AS chunks "
                "FROM documents d LEFT JOIN chunks c ON c.doc_id = d.id GROUP BY d.id ORDER BY d.id DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def clear(self) -> None:
        with self._session() as con:
            con.execute("DELETE FROM chunks_fts")
            con.execute("DELETE FROM chunks")
            con.execute("DELETE FROM documents")
