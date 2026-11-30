from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import numpy as np

from medcore.ingestion.pubmed_client import classify_journal_tier, detect_animal_only
from medcore.retrieval.store_base import PubMedStore
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle, SearchFilters


class SQLitePubMedStore(PubMedStore):
    """Zero-infrastructure local PubMed store powered by SQLite FTS5 (BM25) + float32 cosine vector recall."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS pubmed_articles (
                    pmid            TEXT PRIMARY KEY,
                    pmcid           TEXT,
                    doi             TEXT,
                    title           TEXT NOT NULL,
                    abstract        TEXT NOT NULL DEFAULT '',
                    journal         TEXT NOT NULL DEFAULT '',
                    journal_iso     TEXT NOT NULL DEFAULT '',
                    pub_year        INTEGER,
                    pub_date        TEXT,
                    authors_json    TEXT NOT NULL DEFAULT '[]',
                    pub_types_json  TEXT NOT NULL DEFAULT '[]',
                    mesh_terms_json TEXT NOT NULL DEFAULT '[]',
                    keywords_json   TEXT NOT NULL DEFAULT '[]',
                    language        TEXT NOT NULL DEFAULT 'eng',
                    evidence_level  TEXT NOT NULL DEFAULT 'other',
                    journal_tier    TEXT NOT NULL DEFAULT 'standard',
                    is_retracted    INTEGER NOT NULL DEFAULT 0,
                    is_animal_only  INTEGER NOT NULL DEFAULT 0,
                    citation_count  INTEGER NOT NULL DEFAULT 0,
                    source          TEXT NOT NULL DEFAULT 'pubmed',
                    raw_url         TEXT NOT NULL DEFAULT '',
                    embedding_blob  BLOB,
                    embedding_dim   INTEGER DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_articles_filter
                    ON pubmed_articles (is_retracted, pub_year, evidence_level);

                CREATE VIRTUAL TABLE IF NOT EXISTS pubmed_fts USING fts5(
                    pmid UNINDEXED,
                    title,
                    abstract,
                    mesh_terms,
                    keywords,
                    tokenize = 'porter unicode61'
                );
                """
            )
            # Seamless schema migration for existing local SQLite databases
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(pubmed_articles)").fetchall()}
            if "is_animal_only" not in cols:
                conn.execute("ALTER TABLE pubmed_articles ADD COLUMN is_animal_only INTEGER NOT NULL DEFAULT 0")
                rows = conn.execute(
                    "SELECT pmid, title, journal, journal_iso, mesh_terms_json FROM pubmed_articles"
                ).fetchall()
                for row in rows:
                    mesh_terms = json.loads(row["mesh_terms_json"])
                    animal = 1 if detect_animal_only(mesh_terms, row["title"], row["journal"], row["journal_iso"]) else 0
                    tier = classify_journal_tier(row["journal"], row["journal_iso"]).value
                    conn.execute(
                        "UPDATE pubmed_articles SET is_animal_only = ?, journal_tier = ? WHERE pmid = ?",
                        (animal, tier, row["pmid"]),
                    )

            if "pmcid" not in cols:
                conn.execute("ALTER TABLE pubmed_articles ADD COLUMN pmcid TEXT")
            if "citation_count" not in cols:
                conn.execute("ALTER TABLE pubmed_articles ADD COLUMN citation_count INTEGER NOT NULL DEFAULT 0")

    def upsert_articles(
        self,
        articles: list[PubMedArticle],
        embeddings: list[list[float]] | None = None,
    ) -> int:
        if not articles:
            return 0

        with self._connect() as conn:
            for idx, art in enumerate(articles):
                emb_blob: bytes | None = None
                emb_dim = 0
                if embeddings and idx < len(embeddings) and embeddings[idx]:
                    arr = np.asarray(embeddings[idx], dtype=np.float32)
                    norm = float(np.linalg.norm(arr))
                    if norm > 0:
                        arr = arr / norm
                    emb_blob = arr.tobytes()
                    emb_dim = int(arr.shape[0])

                conn.execute(
                    """
                    INSERT INTO pubmed_articles (
                        pmid, pmcid, doi, title, abstract, journal, journal_iso,
                        pub_year, pub_date, authors_json, pub_types_json,
                        mesh_terms_json, keywords_json, language,
                        evidence_level, journal_tier, is_retracted, is_animal_only,
                        citation_count, source, raw_url, embedding_blob, embedding_dim
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(pmid) DO UPDATE SET
                        pmcid = COALESCE(excluded.pmcid, pubmed_articles.pmcid),
                        doi = COALESCE(excluded.doi, pubmed_articles.doi),
                        title = excluded.title,
                        abstract = CASE WHEN length(excluded.abstract) >= length(pubmed_articles.abstract) THEN excluded.abstract ELSE pubmed_articles.abstract END,
                        journal = excluded.journal,
                        journal_iso = excluded.journal_iso,
                        pub_year = COALESCE(excluded.pub_year, pubmed_articles.pub_year),
                        pub_date = COALESCE(excluded.pub_date, pubmed_articles.pub_date),
                        authors_json = excluded.authors_json,
                        pub_types_json = excluded.pub_types_json,
                        mesh_terms_json = excluded.mesh_terms_json,
                        keywords_json = excluded.keywords_json,
                        language = excluded.language,
                        evidence_level = excluded.evidence_level,
                        journal_tier = excluded.journal_tier,
                        is_retracted = excluded.is_retracted,
                        is_animal_only = excluded.is_animal_only,
                        citation_count = MAX(excluded.citation_count, pubmed_articles.citation_count),
                        source = excluded.source,
                        raw_url = excluded.raw_url,
                        embedding_blob = COALESCE(excluded.embedding_blob, pubmed_articles.embedding_blob),
                        embedding_dim = CASE
                            WHEN excluded.embedding_dim > 0 THEN excluded.embedding_dim
                            ELSE pubmed_articles.embedding_dim
                        END
                    """,
                    (
                        art.pmid,
                        art.pmcid,
                        art.doi,
                        art.title,
                        art.abstract,
                        art.journal,
                        art.journal_iso,
                        art.pub_year,
                        art.pub_date,
                        json.dumps(art.authors, ensure_ascii=False),
                        json.dumps(art.pub_types, ensure_ascii=False),
                        json.dumps(art.mesh_terms, ensure_ascii=False),
                        json.dumps(art.keywords, ensure_ascii=False),
                        art.language,
                        art.evidence_level.value,
                        art.journal_tier.value,
                        1 if art.is_retracted else 0,
                        1 if art.is_animal_only else 0,
                        art.citation_count,
                        art.source,
                        art.raw_url,
                        emb_blob,
                        emb_dim,
                    ),
                )

                # Sync FTS5 row
                conn.execute("DELETE FROM pubmed_fts WHERE pmid = ?", (art.pmid,))
                conn.execute(
                    """
                    INSERT INTO pubmed_fts (pmid, title, abstract, mesh_terms, keywords)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        art.pmid,
                        art.title,
                        art.abstract,
                        " ".join(art.mesh_terms),
                        " ".join(art.keywords),
                    ),
                )
        return len(articles)

    @staticmethod
    def _build_filter_sql(filters: SearchFilters, table_alias: str = "a") -> tuple[str, list[object]]:
        clauses: list[str] = []
        params: list[object] = []

        if not filters.include_retracted:
            clauses.append(f"{table_alias}.is_retracted = 0")
        if filters.humans_only:
            clauses.append(f"{table_alias}.is_animal_only = 0")
        if filters.year_gte is not None:
            clauses.append(f"{table_alias}.pub_year >= ?")
            params.append(filters.year_gte)
        if filters.year_lte is not None:
            clauses.append(f"{table_alias}.pub_year <= ?")
            params.append(filters.year_lte)
        if filters.evidence_levels:
            placeholders = ",".join("?" for _ in filters.evidence_levels)
            clauses.append(f"{table_alias}.evidence_level IN ({placeholders})")
            params.extend([ev.value for ev in filters.evidence_levels])
        if filters.journals:
            journal_clauses = []
            for j in filters.journals:
                journal_clauses.append(
                    f"(LOWER({table_alias}.journal) LIKE ? OR LOWER({table_alias}.journal_iso) LIKE ?)"
                )
                like_val = f"%{j.lower()}%"
                params.extend([like_val, like_val])
            clauses.append(f"({' OR '.join(journal_clauses)})")

        sql = " AND ".join(clauses) if clauses else "1=1"
        return sql, params

    @staticmethod
    def _extract_safe_tokens(terms: list[str]) -> list[str]:
        safe_tokens: list[str] = []
        seen: set[str] = set()
        for raw in terms:
            cleaned = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", " ", raw).strip()
            for part in cleaned.split():
                low = part.lower()
                if len(part) >= 2 and low not in seen:
                    seen.add(low)
                    safe_tokens.append(f'"{part}"')
        return safe_tokens[:12]

    def search_bm25(
        self,
        terms: list[str],
        filters: SearchFilters,
        limit: int = 60,
    ) -> list[tuple[PubMedArticle, float]]:
        tokens = self._extract_safe_tokens(terms)
        if not tokens:
            return []

        where_sql, where_params = self._build_filter_sql(filters, table_alias="a")
        # FTS5 bm25() returns negative numbers where more negative = better match.
        # Weight: title (5.0), abstract (1.0), mesh_terms (3.0), keywords (2.0)
        sql = f"""
            SELECT a.*, (-bm25(pubmed_fts, 0.0, 5.0, 1.0, 3.0, 2.0)) AS score
            FROM pubmed_fts
            JOIN pubmed_articles AS a ON a.pmid = pubmed_fts.pmid
            WHERE pubmed_fts MATCH ? AND {where_sql}
            ORDER BY score DESC
            LIMIT ?
        """
        results: list[tuple[PubMedArticle, float]] = []
        seen_pmids: set[str] = set()

        with self._connect() as conn:
            # Tier 1: Strict AND on core clinical terms (prevents single generic word noise like "shock")
            if len(tokens) >= 2:
                strict_query = " AND ".join(tokens[:6])
                strict_rows = conn.execute(sql, [strict_query, *where_params, limit]).fetchall()
                for r in strict_rows:
                    art = self._row_to_article(r)
                    seen_pmids.add(art.pmid)
                    results.append((art, float(r["score"]) + 100.0))

            # Tier 2: Only fall back to OR if strict AND returned very few hits (< 3)
            if len(results) < min(3, limit):
                or_query = " OR ".join(tokens)
                or_rows = conn.execute(sql, [or_query, *where_params, limit]).fetchall()
                for r in or_rows:
                    art = self._row_to_article(r)
                    if art.pmid not in seen_pmids:
                        seen_pmids.add(art.pmid)
                        results.append((art, float(r["score"])))
                        if len(results) >= limit:
                            break

        return results

    def search_vector(
        self,
        query_vector: list[float],
        filters: SearchFilters,
        limit: int = 60,
    ) -> list[tuple[PubMedArticle, float]]:
        q = np.asarray(query_vector, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))
        if q_norm == 0:
            return []
        q = q / q_norm

        where_sql, where_params = self._build_filter_sql(filters, table_alias="a")
        sql = f"""
            SELECT a.*
            FROM pubmed_articles AS a
            WHERE a.embedding_blob IS NOT NULL AND a.embedding_dim = ? AND {where_sql}
        """
        with self._connect() as conn:
            rows = conn.execute(sql, [int(q.shape[0]), *where_params]).fetchall()

        if not rows:
            return []

        matrix = np.vstack([np.frombuffer(r["embedding_blob"], dtype=np.float32) for r in rows])
        sims = matrix @ q
        top_indices = np.argsort(-sims)[:limit]
        return [(self._row_to_article(rows[int(i)]), float(sims[int(i)])) for i in top_indices]

    def get_by_pmids(self, pmids: list[str]) -> list[PubMedArticle]:
        if not pmids:
            return []
        placeholders = ",".join("?" for _ in pmids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM pubmed_articles WHERE pmid IN ({placeholders})",
                pmids,
            ).fetchall()
        return [self._row_to_article(r) for r in rows]

    def list_articles(
        self,
        *,
        source: str | None = None,
        evidence_level: str | None = None,
        year_gte: int | None = None,
        humans_only: bool = True,
        keyword: str | None = None,
        limit: int = 30,
        offset: int = 0,
    ) -> tuple[list[PubMedArticle], int]:
        clauses = ["is_retracted = 0"]
        params: list[object] = []

        if humans_only:
            clauses.append("is_animal_only = 0")
        if source:
            clauses.append("source = ?")
            params.append(source)
        if evidence_level:
            clauses.append("evidence_level = ?")
            params.append(evidence_level)
        if year_gte is not None:
            clauses.append("pub_year >= ?")
            params.append(year_gte)
        if keyword and keyword.strip():
            like_val = f"%{keyword.strip().lower()}%"
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(abstract) LIKE ? OR LOWER(journal) LIKE ? OR pmid LIKE ?)"
            )
            params.extend([like_val, like_val, like_val, like_val])

        where_sql = " AND ".join(clauses)
        with self._connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM pubmed_articles WHERE {where_sql}",
                params,
            ).fetchone()
            total = int(total_row["cnt"]) if total_row else 0
            rows = conn.execute(
                f"""
                SELECT * FROM pubmed_articles
                WHERE {where_sql}
                ORDER BY COALESCE(pub_year, 0) DESC, CAST(pmid AS INTEGER) DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return [self._row_to_article(r) for r in rows], total

    def count_articles(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM pubmed_articles").fetchone()
            return int(row["cnt"]) if row else 0

    @staticmethod
    def _row_to_article(row: sqlite3.Row) -> PubMedArticle:
        keys = row.keys()
        return PubMedArticle(
            pmid=row["pmid"],
            pmcid=row["pmcid"] if "pmcid" in keys else None,
            doi=row["doi"],
            title=row["title"],
            abstract=row["abstract"],
            journal=row["journal"],
            journal_iso=row["journal_iso"],
            pub_year=row["pub_year"],
            pub_date=row["pub_date"],
            authors=json.loads(row["authors_json"]),
            pub_types=json.loads(row["pub_types_json"]),
            mesh_terms=json.loads(row["mesh_terms_json"]),
            keywords=json.loads(row["keywords_json"]),
            language=row["language"],
            evidence_level=EvidenceLevel(row["evidence_level"]),
            journal_tier=JournalTier(row["journal_tier"]),
            is_retracted=bool(row["is_retracted"]),
            is_animal_only=bool(row["is_animal_only"]),
            citation_count=int(row["citation_count"]) if "citation_count" in keys and row["citation_count"] is not None else 0,
            source=row["source"],
            raw_url=row["raw_url"],
        )
