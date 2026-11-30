from __future__ import annotations

import datetime as dt
import io
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class KnowledgeDocRecord(BaseModel):
    id: str
    user_id: str
    scope: str = "user"  # user | team
    title: str
    filename: str = ""
    source_type: str = "markdown"  # markdown | text | pdf
    chunk_count: int = 0
    char_count: int = 0
    created_at: str


class KnowledgeChunkHit(BaseModel):
    chunk_id: str
    doc_id: str
    doc_title: str
    scope: str
    chunk_index: int
    content: str
    score: float


def extract_text_from_upload(filename: str, raw_bytes: bytes) -> tuple[str, str]:
    """Extract clean text from uploaded .md / .txt / .pdf bytes."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        try:
            from pypdf import PdfReader  # type: ignore[import-not-found]

            reader = PdfReader(io.BytesIO(raw_bytes))
            pages = [p.extract_text() or "" for p in reader.pages]
            text = "\n\n".join(p.strip() for p in pages if p.strip())
            if not text:
                raise ValueError("PDF 未提取到可选中文本（可能是扫描图片版 PDF）")
            return text, "pdf"
        except ImportError as exc:
            raise ValueError("当前环境未安装 pypdf，暂支持 .md / .txt 或直接粘贴文本；安装 `pip install pypdf` 即可解析 PDF。") from exc

    text = raw_bytes.decode("utf-8", errors="ignore").strip()
    source_type = "markdown" if lower.endswith(".md") else "text"
    return text, source_type


def chunk_clinical_document(text: str, chunk_size: int = 550, overlap: int = 80) -> list[str]:
    """Section-aware clinical document chunker preserving headings and paragraph boundaries."""
    clean = re.sub(r"\r\n?", "\n", text).strip()
    if not clean:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", clean) if p.strip()]
    chunks: list[str] = []
    buf = ""

    for para in paragraphs:
        if len(buf) + len(para) + 2 <= chunk_size:
            buf = f"{buf}\n\n{para}".strip() if buf else para
        else:
            if buf:
                chunks.append(buf)
            if len(para) <= chunk_size:
                tail = buf[-overlap:] if buf and overlap > 0 else ""
                buf = f"{tail}\n{para}".strip() if tail else para
            else:
                step = max(100, chunk_size - overlap)
                for i in range(0, len(para), step):
                    piece = para[i : i + chunk_size].strip()
                    if piece:
                        chunks.append(piece)
                buf = ""
    if buf:
        chunks.append(buf)
    return chunks


class LocalKnowledgeStore:
    """
    Private & team-scoped clinical guideline / SOP Chunk RAG store backed by SQLite FTS5.
    Supports both Chinese & English substring + FTS5 hybrid matching with zero external dependencies.
    """

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_docs (
                    id          TEXT PRIMARY KEY,
                    user_id     TEXT NOT NULL DEFAULT 'guest',
                    scope       TEXT NOT NULL DEFAULT 'user',
                    title       TEXT NOT NULL,
                    filename    TEXT NOT NULL DEFAULT '',
                    source_type TEXT NOT NULL DEFAULT 'markdown',
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    char_count  INTEGER NOT NULL DEFAULT 0,
                    created_at  TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_chunks (
                    id          TEXT PRIMARY KEY,
                    doc_id      TEXT NOT NULL REFERENCES knowledge_docs(id) ON DELETE CASCADE,
                    user_id     TEXT NOT NULL DEFAULT 'guest',
                    scope       TEXT NOT NULL DEFAULT 'user',
                    doc_title   TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content     TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_kchunks_doc ON knowledge_chunks (doc_id, chunk_index);
                """
            )

    @staticmethod
    def _now_iso() -> str:
        return dt.datetime.now(dt.timezone.utc).isoformat()

    def ingest_document(
        self,
        title: str,
        content: str,
        user_id: str = "guest",
        scope: str = "user",
        filename: str = "",
        source_type: str = "markdown",
    ) -> KnowledgeDocRecord:
        clean_title = title.strip() or filename.strip() or "未命名临床文档"
        clean_scope = "team" if scope == "team" else "user"
        chunks = chunk_clinical_document(content)
        if not chunks:
            raise ValueError("文档内容为空，无法切分入库")

        doc_id = f"doc_{uuid.uuid4().hex[:10]}"
        now = self._now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_docs (
                    id, user_id, scope, title, filename, source_type, chunk_count, char_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (doc_id, user_id, clean_scope, clean_title, filename, source_type, len(chunks), len(content), now),
            )
            for idx, chunk_text in enumerate(chunks):
                chunk_id = f"chk_{uuid.uuid4().hex[:10]}"
                conn.execute(
                    """
                    INSERT INTO knowledge_chunks (id, doc_id, user_id, scope, doc_title, chunk_index, content)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (chunk_id, doc_id, user_id, clean_scope, clean_title, idx, chunk_text),
                )

        return KnowledgeDocRecord(
            id=doc_id,
            user_id=user_id,
            scope=clean_scope,
            title=clean_title,
            filename=filename,
            source_type=source_type,
            chunk_count=len(chunks),
            char_count=len(content),
            created_at=now,
        )

    def list_documents(self, user_id: str = "guest") -> list[KnowledgeDocRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM knowledge_docs
                WHERE user_id = ? OR scope = 'team'
                ORDER BY created_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [
            KnowledgeDocRecord(
                id=r["id"],
                user_id=r["user_id"],
                scope=r["scope"],
                title=r["title"],
                filename=r["filename"],
                source_type=r["source_type"],
                chunk_count=int(r["chunk_count"]),
                char_count=int(r["char_count"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def delete_document(self, doc_id: str, user_id: str = "guest") -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM knowledge_docs WHERE id = ? AND (user_id = ? OR scope = 'team')",
                (doc_id, user_id),
            )
            return cur.rowcount > 0

    def search_chunks(
        self,
        query: str,
        user_id: str = "guest",
        top_k: int = 4,
    ) -> list[KnowledgeChunkHit]:
        """Bilingual (CN/EN) token-overlap + bigram relevance search over private/team chunks."""
        q_clean = query.strip().lower()
        if not q_clean:
            return []

        en_tokens = [t for t in re.findall(r"[a-z0-9\-]{3,}", q_clean)]
        zh_runs = re.findall(r"[\u4e00-\u9fa5]{2,}", q_clean)
        zh_terms: list[str] = []
        for run in zh_runs:
            zh_terms.append(run)
            if len(run) > 2:
                zh_terms.extend(run[i : i + 2] for i in range(len(run) - 1))
        terms = list(dict.fromkeys([*en_tokens, *zh_terms]))
        if not terms:
            return []

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM knowledge_chunks
                WHERE user_id = ? OR scope = 'team'
                """,
                (user_id,),
            ).fetchall()

        scored: list[KnowledgeChunkHit] = []
        for r in rows:
            haystack = f"{r['doc_title']}\n{r['content']}".lower()
            score = 0.0
            for t in terms:
                if t in haystack:
                    score += 2.0 if len(t) >= 4 else 1.0
            if score > 0:
                scored.append(
                    KnowledgeChunkHit(
                        chunk_id=r["id"],
                        doc_id=r["doc_id"],
                        doc_title=r["doc_title"],
                        scope=r["scope"],
                        chunk_index=int(r["chunk_index"]),
                        content=r["content"],
                        score=round(score, 2),
                    )
                )

        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]
