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
import math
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

#: 疑问虚词：检索时剔掉。
#:
#: 为什么必须剔（2026-11-14 实测）：中文问句的骨架几乎全是虚词。
#: ``tokenize("MIN_SPAN 是什么")`` 产出 ``['是什','什么','是什么','min_span']``——
#: 光「是什么」三个字就占了四个 token 里的三个，于是任何正文里出现过「什么」的段落
#: 覆盖率都能到 0.75，与真正讲 MIN_SPAN 的段落同分，排序退化成按插入顺序定。
#: 表现是「问了 A，召回的是三篇不相干的文档开头」。
#:
#: 只剔纯疑问骨架，剔掉后仍带语义的词（几种、哪些、区别）保留——它们本身就区分文档。
_QUERY_STOP = frozenset({
    "是什", "什么", "是什么", "怎么", "为什", "如何", "的", "了", "吗", "呢",
    "可以", "能否", "是不是", "是不", "请问", "一下", "这个", "那个",
})

#: 查询词里**必须在语料中真实存在**的比例下限，低于它就判「库里没有这个主题」。
#:
#: 口径来源（2026-11-22 实测）：问「碳边境调节 机制 CBAM」时，五个词里三个库里没有，
#: 只剩「机制」这类通用词 → 含「机制」的段落拿到满覆盖 3.50 分，返回三条错配，
#: 而界面完全看不出它们是巧合。取 0.5 意味着**一半以上的查询词得能落地**，
#: 才承认这次检索有效；剩下的那一半允许是分词噪声（中文二元切分的常态）。
MIN_TERM_KEEP = 0.5

#: 标题里带这些词的文件是**格式样例**，不是史料，检索时排除。
#:
#: 实测 `00_史料录入模板.md` 在「1973 石油禁运」「CBAM」等查询里排到第 2–3 位：
#: 它同样含「事件时间线」「出处」这些高质量词，得分自然高，但它只是告诉你怎么写卡片。
#: **检索到模板 = 拿格式冒充证据**，比检索不到更有害。
_NON_EVIDENCE_TITLE = ("模板",)


def _is_template(title: str) -> bool:
    """标题是否属于「格式样例」类文档（模板）。检索与引用都应排除。"""
    return any(word in str(title) for word in _NON_EVIDENCE_TITLE)


def _char_coverage(query: str, kept: Sequence[str], all_terms: Sequence[str] = ()) -> float:
    """查询里**有效词**覆盖的字符中，有多少落在「真实存在的词」上（0–1）。

    为什么按字符而不是按词数：中文查询会切出大量**重叠 n-gram**——
    「石油危机」切出 石油 / 油危 / 危机 / 石油危 / 油危机 / 石油危机 六项，
    其中四项是纯跨词噪声。按词数做分母，一次正常查询会被压到 0.17，
    于是「库里有这条史料」被判成「库里没有」。

    为什么分母取「全部查询词覆盖的字符」而不是「整个问句」：问句里的
    「是什么意思」属于提问脚手架，``query_terms`` 已经把它们剔出检索词，
    但它们仍占着问句的字数——按整句算分母，「超极差是什么意思」只剩 3/8，
    一条完全正常的提问会被判成「库里没有」。分母跟着**实际参与检索的词**走，
    才是同一把尺子。

    两种失败因此可区分：
      · 「石油危机」→ 命中「石油」→ 2/4 = 0.50 → 放行（部分词命中，够了）
      · 「碳边境调节 机制 CBAM」→ 只剩「调节/机制」→ 4/10 = 0.40 → 判无
    """
    #: 统一小写：分词把 ``OAPEC`` 归一成 ``oapec``，若这里还按原大小写查找，
    #: 覆盖率会算成 0，把一条**完全命中**的英文查询判成「库里没有」。
    text = re.sub(r"\s+", "", str(query)).lower()
    if not text:
        return 0.0

    def _covered(terms: Sequence[str]) -> list[bool]:
        mask = [False] * len(text)
        for term in terms:
            needle = str(term).lower()
            start = text.find(needle)
            while needle and start >= 0:
                for index in range(start, start + len(needle)):
                    mask[index] = True
                start = text.find(needle, start + 1)
        return mask

    kept_mask = _covered(kept)
    total_mask = _covered(all_terms) if all_terms else kept_mask
    denominator = sum(total_mask)
    if not denominator:
        return 1.0
    return sum(1 for keep, total in zip(kept_mask, total_mask) if keep and total) / denominator

#: 虚字表。一个 token 若**每个字**都在这里，它对区分文档没有任何贡献，直接丢。
#:
#: 比逐条列停用词更稳的地方：中文分词没有边界，问句会不断产出新的跨词碎片
#: （「超极差是什么意思」会切出 ``什么意``、``么意思``）。逐个往 stop 表里加，
#: 下一个问法又会漏一个。按「全由虚字组成」判定则是**闭集**，一次覆盖所有碎片。
#: 实测这三个碎片拿到过 5.28 的最高权重（因为最稀有），把真正讲「超极差」的
#: 段落覆盖率压到 0.32——检索有结果，答的却是另一个问题。
_FILLER_CHARS = frozenset("是什么的了吗呢怎为何如哪些个这那么可以能否请问一下意思样呢吧啊呀")


def _is_filler(term: str) -> bool:
    """整个 token 都由虚字组成 ⇒ 无信息量。"""
    return bool(term) and all(ch in _FILLER_CHARS for ch in term)

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_\-.]*")
#: 引用编号。前缀要连史料（E）之外的库一起认——系统手册是 M，
#: 只写死 E 会让 `get("M3")` 恒为 None，手册引用点不开原文。
_REF = re.compile(r"\[?([A-Za-z])(\d+)\]?")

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
       bm25(chunks_fts, 1.0, 0.8) AS rank
FROM chunks_fts
JOIN chunks c ON c.id = chunks_fts.rowid
JOIN documents d ON d.id = c.doc_id
WHERE chunks_fts MATCH ?
ORDER BY rank
LIMIT ?
"""

#: 词频查询：某个词在多少分块里出现过。用于剔除跨词噪声（见 ``search``）。
DF_SQL = "SELECT COUNT(*) AS n FROM chunks_fts WHERE chunks_fts MATCH ?"


def tokenize(text: str) -> list[str]:
    """CJK 二元 + 三元切分，外加英文词。

    为什么要有三元（2026-11-14 补）：
        纯二元切分下，「超极差」被拆成 ``超极`` + ``极差``，与跨词噪声 ``么意``（来自
        「什么意思」）同处一个量级。查询时噪声词照样命中别的段落，把真正讲这件事的段落
        挤出前列——检索有结果，但答的是另一个问题。
        三元能原样保留「超极差」「留一验证」这类术语；噪声三元（``么意思``、``差是什``）
        在语料里一个分块都不命中，随后被 ``_drop_absent`` 丢掉。
        代价是索引变大，几十到几百段的语料无所谓，这一条不适用大库。
    """
    tokens: list[str] = []
    for run in _CJK_RUN.findall(text):
        if len(run) == 1:
            tokens.append(run)
            continue
        tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
        if len(run) >= 3:
            tokens.extend(run[index : index + 3] for index in range(len(run) - 2))
        if len(run) <= 6:
            tokens.append(run)
    tokens.extend(word.lower() for word in _WORD.findall(text))
    return list(dict.fromkeys(tokens))


def query_terms(text: str) -> list[str]:
    """查询侧分词：在 :func:`tokenize` 的基础上去掉疑问虚词。

    索引侧不做这个过滤——文档里的「什么」是正文，剔它没有意义。
    只有查询需要，因为问句的虚词比例远高于正文。

    兜底：剔完一个词都不剩时（用户只打了「为什么」），退回原始分词，
    否则会返回空结果，看起来像「库里没有」。
    """
    terms = tokenize(text)
    kept = [term for term in terms if term not in _QUERY_STOP and not _is_filler(term)]
    return kept or terms


def split_text(text: str, max_chars: int = MAX_CHARS, overlap: int = OVERLAP) -> list[str]:
    """按 Markdown 小节切块，而不是纯按字数灌满。

    为什么小节边界必须强制断开（2026-11-14 实测）：
        原来只按空行聚合、灌满 700 字才出块，于是一个块里塞了「五个模型怎么排」的
        后半段和「缓冲有七种口径」的前半段。检索命中这个块之后，读者（和喂给璇玑的
        证据段）看到的是开头那半截——问缓冲、答模型。这不是排序问题，是**块的边界
        没有语义**：块越大，块内主题越多，命中后的答非所问越严重。
        小标题是文档自带的主题边界，用它切块等于让作者控制检索粒度。
    """
    paragraphs = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    chunks: list[str] = []
    buffer = ""
    for paragraph in paragraphs:
        heading = paragraph.startswith("## ") or paragraph.startswith("### ")
        if heading and buffer:
            chunks.append(buffer)
            buffer = ""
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
        """入库一个文件。内容没变就跳过；同一文件改了内容则**替换**旧版本。

        为什么按 source 替换而不只是追加：
            ``add_document`` 按内容 sha 去重，这只能保证「同一份内容不重复入库」。
            一旦文档被编辑，sha 变了，就会**新增**一篇同名文档，而旧版本的分块留在库里
            继续被检索命中——问「缓冲有几种口径」会同时召回改前和改后的说法。
            替换是唯一让「知识库 = 目录当前状态」成立的做法。
        """
        file_path = Path(path)
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        # 优先用 Markdown 一级标题作为题名，引用里可读性更好
        heading = re.search(r"^#\s+(.+)$", text, flags=re.MULTILINE)
        title = heading.group(1).strip() if heading else file_path.stem
        body = (text or "").strip()
        if not body:
            return 0, 0

        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        with self._session() as con:
            row = con.execute("SELECT id FROM documents WHERE sha = ?", (digest,)).fetchone()
        if row:  # 内容一字未变，直接用现成的
            return int(row["id"]), 0

        # 内容变了（或是新文件）⇒ 先清掉同名来源的旧版本，避免新旧说法同时被召回
        self.drop_source(file_path.name)
        return self.add_document(title=title, text=text, source=file_path.name)

    def drop_source(self, source: str) -> int:
        """删掉某个来源文件对应的全部文档、分块与全文索引，返回删除的分块数。"""
        with self._session() as con:
            doc_ids = [
                int(row["id"])
                for row in con.execute("SELECT id FROM documents WHERE source = ?", (source,))
            ]
            if not doc_ids:
                return 0
            marks = ",".join("?" * len(doc_ids))
            chunk_ids = [
                int(row["id"])
                for row in con.execute(
                    f"SELECT id FROM chunks WHERE doc_id IN ({marks})", doc_ids
                )
            ]
            if chunk_ids:
                cmarks = ",".join("?" * len(chunk_ids))
                # chunks_fts 是普通 FTS5 表（非 external content），可直接按 rowid 删
                con.execute(f"DELETE FROM chunks_fts WHERE rowid IN ({cmarks})", chunk_ids)
                con.execute(f"DELETE FROM chunks WHERE id IN ({cmarks})", chunk_ids)
            con.execute(f"DELETE FROM documents WHERE id IN ({marks})", doc_ids)
            return len(chunk_ids)

    def add_directory(self, directory: str | Path = DEFAULT_DOCS_DIR) -> tuple[int, int]:
        """扫描目录做**增量**入库：内容没变的跳过，改过的替换，新文件新增。

        注意它不删除「目录里已经不存在的文件」留下的旧文档——史料库可能由多个目录
        共同供养，这里没有立场判断谁的旧版本该消失。要连删除一起同步，用
        :meth:`sync_directory`。
        """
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

    def sync_directory(self, directory: str | Path) -> dict[str, int]:
        """让库与目录**完全一致**：新增、替换、并删除源文件已消失的旧文档。

        用于「知识库目录就是事实来源」的场合（系统手册库）。返回值给出四类计数，
        便于把「刷新了但没生效」这类问题在读数上暴露出来，而不是靠感觉。
        """
        folder = Path(directory)
        if not folder.exists():
            return {"files": 0, "added": 0, "replaced": 0, "removed": 0, "chunks": 0}

        present = {
            path.name
            for pattern in ("*.md", "*.txt")
            for path in folder.glob(pattern)
        }
        known = {str(doc["source"]) for doc in self.documents() if doc["source"]}
        stale = sorted(known - present)

        removed = 0
        for source in stale:
            removed += self.drop_source(source)

        added = replaced = chunks = 0
        for name in sorted(present):
            path = folder / name
            before = self._source_chunk_count(name)
            doc_id, new_chunks = self.add_file(path)
            if doc_id and new_chunks:
                chunks += new_chunks
                if before:
                    replaced += 1
                else:
                    added += 1

        if removed or replaced:
            # 删除/替换只会把页标记为可复用，文件本身不会缩小。不整理的话，
            # 一个几百 KB 的小库会随编辑次数涨到几 MB，失去「单文件可随项目走」的意义。
            self.compact()

        return {
            "files": len(present),
            "added": added,
            "replaced": replaced,
            "removed": removed,
            "chunks": chunks,
        }

    def compact(self) -> None:
        """回收删除留下的空闲页（VACUUM 不能在事务内跑，故单独开连接）。"""
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            connection.execute("VACUUM")
        finally:
            connection.close()

    def _source_chunk_count(self, source: str) -> int:
        with self._session() as con:
            row = con.execute(
                "SELECT COUNT(c.id) AS n FROM chunks c "
                "JOIN documents d ON d.id = c.doc_id WHERE d.source = ?",
                (source,),
            ).fetchone()
        return int(row["n"]) if row else 0

    # ---- 读取 ----
    def search(self, query: str, limit: int = 6, entities: Iterable[str] = ()) -> list[Hit]:
        terms = query_terms(query)
        if not terms:
            return []
        names = [name for name in entities if name]

        with self._session() as con:
            all_terms = list(terms)
            terms = self._drop_absent(con, terms)
            #: ★ 2026-11-22 修：**「库里没有」必须与「命中得很稳」长得不一样**。
            #:
            #: 修之前实测：问「碳边境调节 机制 CBAM」（库里确实没有 CBAM 文档），
            #: 五个查询词里三个被丢掉，只剩「机制」这种通用词，于是含「机制」的段落
            #: 拿到**满覆盖 3.50 分**，返回 NEM3 / 贸易战 / 模板三条错配——
            #: 而界面上它们和真命中完全同款。这种「有出处但答错题」比没有结果更糟。
            if not terms:
                return []
            if _char_coverage(query, terms, all_terms) < MIN_TERM_KEEP:
                return []
            weights = self._idf(con, terms)
            match = " OR ".join(f'"{term}"' for term in terms)
            # 候选池要够大才轮得到重排。小语料下 bm25 会把「标题命中」的段落顶上来
            # （同篇所有段落共用一个 title），只取 4 倍 limit 会把真正讲这件事的段落
            # 直接挤出去——那时重排再准也没用，它没进候选。
            pool = max(limit * 8, 40)
            rows = con.execute(SEARCH_SQL, (match, pool)).fetchall()

        total_weight = sum(weights.values()) or 1.0
        hits: list[Hit] = []
        for row in rows:
            #: 模板类文档（``00_史料录入模板.md``）是**格式样例**，不是史料。
            #: 实测它会在「1973 石油禁运」「CBAM」这类查询里排到第 2–3 位——
            #: 被检索到等于拿格式冒充证据，比检索不到更有害。
            if _is_template(row["title"]):
                continue
            body = row["body"]
            lowered = body.lower()
            # 覆盖率按 IDF 加权：命中「超极差」与命中「意思」不该同分。
            coverage = sum(w for term, w in weights.items() if term in lowered) / total_weight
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
                    # bm25 只作小幅排序修正：它的 title 列是**文档级**的，
                    # 同篇每个段落共享同一个 title，权重一大就会把整篇都顶上来。
                    score=round(coverage * 3.0 + min(bm25, 1.0) * 0.5 + boost * 1.5, 4),
                )
            )
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits[:limit]

    @staticmethod
    def _idf(con: sqlite3.Connection, terms: Sequence[str]) -> dict[str, float]:
        """按词频给每个查询词一个权重：越稀有越重要。

        不这么做的后果（2026-11-14 实测）：问「超极差是什么意思」时，
        「意思」这种到处都有的词与「超极差」同权，于是只要某段含「意思」
        （比如「separated 是什么意思」）就能拿到与真正讲超极差的段落相同甚至更高的分。
        检索看起来「有结果」，但结果答的是另一个问题。
        """
        n = con.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"] or 1
        weights: dict[str, float] = {}
        for term in terms:
            try:
                df = con.execute(DF_SQL, (f'"{term}"',)).fetchone()["n"]
            except sqlite3.OperationalError:
                df = 0
            weight = math.log((n + 1) / (df + 1)) + 0.1
            # 长词是术语，短词是碎片。纯 IDF 会在小语料上把「只出现一次」的
            # 跨词碎片捧成金句（实测 ``么意`` 的权重一度高过 ``超极差``），
            # 所以要按长度再抬一次：三元及以上才是一个完整的词。
            if len(term) >= 3 and _CJK_RUN.fullmatch(term):
                weight *= 1.8
            weights[term] = weight
        return weights

    @staticmethod
    def _drop_absent(con: sqlite3.Connection, terms: Sequence[str]) -> list[str]:
        """丢掉语料里根本没出现过的词。

        为什么需要：中文没有分词器，二元切分会在词边界上产生**跨词噪声**。
        问「缓冲有几种口径」会切出 ``冲有``、``种口`` 这种不存在的词——它们在库里
        一个分块都不命中，却被算进覆盖率的分母，把真正的关键词稀释成 2/6。
        剔掉之后分母回到 4，含「缓冲 / 几种 / 口径」的段落才浮得上来。

        **2026-11-22 删掉了旧兜底**（原来是「全部落空时返回原词组」）：
        那个兜底是为了「别让空结果看起来像库里没有」，但它反过来制造了更坏的东西——
        词组全部落空时仍拿去检索，命中若干个「碰巧含某个通用词」的段落，
        看起来像有证据。正确做法是**老实返回空**，由调用方说「库里没有这个主题」。
        """
        kept: list[str] = []
        for term in terms:
            try:
                n = con.execute(DF_SQL, (f'"{term}"',)).fetchone()["n"]
            except sqlite3.OperationalError:  # FTS 语法不接受该词，按不命中处理
                n = 0
            if n:
                kept.append(term)
        return kept

    def get(self, ref: str) -> Hit | None:
        """按 E12、M3 或 ``[M3]`` 形式取回分块，用于校验引用是否真实存在。

        前缀必须与库自己的 ``prefix`` 一致：拿 ``M3`` 去史料库取会返回 None，
        反之亦然——两套编号是独立的，串了就等于把手册当史料。
        """
        match = _REF.fullmatch(str(ref).strip())
        if not match:
            return None
        mark, number = match.group(1).upper(), int(match.group(2))
        if mark != str(self.prefix).upper():
            return None
        chunk_id = number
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
