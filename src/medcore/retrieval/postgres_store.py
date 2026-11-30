from __future__ import annotations

import json
from typing import Any

from medcore.retrieval.store_base import PubMedStore
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle, SearchFilters


class PostgresPubMedStore(PubMedStore):
    """Production PostgreSQL (pgvector + tsvector GIN) backend matching migrations/001_init_pubmed.sql."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _connect(self) -> Any:
        try:
            import psycopg
            from pgvector.psycopg import register_vector
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL backend requires optional dependencies: `uv pip install -e '.[postgres]'`"
            ) from exc

        conn = psycopg.connect(self._dsn)
        register_vector(conn)
        return conn

    def upsert_articles(
        self,
        articles: list[PubMedArticle],
        embeddings: list[list[float]] | None = None,
    ) -> int:
        if not articles:
            return 0
        with self._connect() as conn:
            with conn.cursor() as cur:
                for idx, art in enumerate(articles):
                    emb = embeddings[idx] if embeddings and idx < len(embeddings) else None
                    cur.execute(
                        """
                        INSERT INTO pubmed_articles (
                            pmid, doi, title, abstract, journal, journal_iso,
                            pub_year, pub_date, authors, pub_types, mesh_terms,
                            keywords, language, evidence_level, journal_tier,
                            is_retracted, is_animal_only, source, raw_url, embedding
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s::jsonb, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s, %s, %s
                        )
                        ON CONFLICT (pmid) DO UPDATE SET
                            doi = EXCLUDED.doi,
                            title = EXCLUDED.title,
                            abstract = EXCLUDED.abstract,
                            journal = EXCLUDED.journal,
                            journal_iso = EXCLUDED.journal_iso,
                            pub_year = EXCLUDED.pub_year,
                            pub_date = EXCLUDED.pub_date,
                            authors = EXCLUDED.authors,
                            pub_types = EXCLUDED.pub_types,
                            mesh_terms = EXCLUDED.mesh_terms,
                            keywords = EXCLUDED.keywords,
                            evidence_level = EXCLUDED.evidence_level,
                            journal_tier = EXCLUDED.journal_tier,
                            is_retracted = EXCLUDED.is_retracted,
                            is_animal_only = EXCLUDED.is_animal_only,
                            source = EXCLUDED.source,
                            raw_url = EXCLUDED.raw_url,
                            embedding = COALESCE(EXCLUDED.embedding, pubmed_articles.embedding),
                            updated_at = NOW()
                        """,
                        (
                            art.pmid,
                            art.doi,
                            art.title,
                            art.abstract,
                            art.journal,
                            art.journal_iso,
                            art.pub_year,
                            art.pub_date,
                            json.dumps(art.authors, ensure_ascii=False),
                            art.pub_types,
                            art.mesh_terms,
                            art.keywords,
                            art.language,
                            art.evidence_level.value,
                            art.journal_tier.value,
                            art.is_retracted,
                            art.is_animal_only,
                            art.source,
                            art.raw_url,
                            emb,
                        ),
                    )
            conn.commit()
        return len(articles)

    @staticmethod
    def _build_filter_sql(filters: SearchFilters) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not filters.include_retracted:
            clauses.append("is_retracted = FALSE")
        if filters.humans_only:
            clauses.append("is_animal_only = FALSE")
        if filters.year_gte is not None:
            clauses.append("pub_year >= %s")
            params.append(filters.year_gte)
        if filters.year_lte is not None:
            clauses.append("pub_year <= %s")
            params.append(filters.year_lte)
        if filters.evidence_levels:
            clauses.append("evidence_level = ANY(%s)")
            params.append([ev.value for ev in filters.evidence_levels])
        if filters.journals:
            j_clauses = []
            for j in filters.journals:
                j_clauses.append("(journal ILIKE %s OR journal_iso ILIKE %s)")
                params.extend([f"%{j}%", f"%{j}%"])
            clauses.append(f"({' OR '.join(j_clauses)})")
        return (" AND ".join(clauses) if clauses else "TRUE"), params

    def search_bm25(
        self,
        terms: list[str],
        filters: SearchFilters,
        limit: int = 60,
    ) -> list[tuple[PubMedArticle, float]]:
        query_str = " ".join(terms).strip()
        if not query_str:
            return []
        where_sql, params = self._build_filter_sql(filters)
        sql = f"""
            SELECT pmid, doi, title, abstract, journal, journal_iso, pub_year, pub_date,
                   authors, pub_types, mesh_terms, keywords, language, evidence_level,
                   journal_tier, is_retracted, is_animal_only, source, raw_url,
                   ts_rank_cd(search_tsv, websearch_to_tsquery('english', %s)) AS score
            FROM pubmed_articles
            WHERE search_tsv @@ websearch_to_tsquery('english', %s) AND {where_sql}
            ORDER BY score DESC
            LIMIT %s
        """
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(sql, [query_str, query_str, *params, limit])
            rows = cur.fetchall()
        return [(self._tuple_to_article(r), float(r[-1])) for r in rows]

    def search_vector(
        self,
        query_vector: list[float],
        filters: SearchFilters,
        limit: int = 60,
    ) -> list[tuple[PubMedArticle, float]]:
        where_sql, params = self._build_filter_sql(filters)
        sql = f"""
            SELECT pmid, doi, title, abstract, journal, journal_iso, pub_year, pub_date,
                   authors, pub_types, mesh_terms, keywords, language, evidence_level,
                   journal_tier, is_retracted, is_animal_only, source, raw_url,
                   1 - (embedding <=> %s::vector) AS similarity
            FROM pubmed_articles
            WHERE embedding IS NOT NULL AND {where_sql}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(sql, [query_vector, *params, query_vector, limit])
            rows = cur.fetchall()
        return [(self._tuple_to_article(r), float(r[-1])) for r in rows]

    def get_by_pmids(self, pmids: list[str]) -> list[PubMedArticle]:
        if not pmids:
            return []
        sql = """
            SELECT pmid, doi, title, abstract, journal, journal_iso, pub_year, pub_date,
                   authors, pub_types, mesh_terms, keywords, language, evidence_level,
                   journal_tier, is_retracted, is_animal_only, source, raw_url
            FROM pubmed_articles
            WHERE pmid = ANY(%s)
        """
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(sql, [pmids])
            rows = cur.fetchall()
        return [self._tuple_to_article(r) for r in rows]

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
        clauses = ["is_retracted = FALSE"]
        params: list[Any] = []
        if humans_only:
            clauses.append("is_animal_only = FALSE")
        if source:
            clauses.append("source = %s")
            params.append(source)
        if evidence_level:
            clauses.append("evidence_level = %s")
            params.append(evidence_level)
        if year_gte is not None:
            clauses.append("pub_year >= %s")
            params.append(year_gte)
        if keyword and keyword.strip():
            like_val = f"%{keyword.strip()}%"
            clauses.append("(title ILIKE %s OR abstract ILIKE %s OR journal ILIKE %s OR pmid ILIKE %s)")
            params.extend([like_val, like_val, like_val, like_val])

        where_sql = " AND ".join(clauses)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM pubmed_articles WHERE {where_sql}", params)
            total = int(cur.fetchone()[0])
            cur.execute(
                f"""
                SELECT pmid, doi, title, abstract, journal, journal_iso, pub_year, pub_date,
                       authors, pub_types, mesh_terms, keywords, language, evidence_level,
                       journal_tier, is_retracted, is_animal_only, source, raw_url
                FROM pubmed_articles
                WHERE {where_sql}
                ORDER BY COALESCE(pub_year, 0) DESC, pmid DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            )
            rows = cur.fetchall()
        return [self._tuple_to_article(r) for r in rows], total

    def count_articles(self) -> int:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM pubmed_articles")
            row = cur.fetchone()
            return int(row[0]) if row else 0

    @staticmethod
    def _tuple_to_article(r: tuple[Any, ...]) -> PubMedArticle:
        return PubMedArticle(
            pmid=r[0],
            doi=r[1],
            title=r[2],
            abstract=r[3],
            journal=r[4],
            journal_iso=r[5],
            pub_year=r[6],
            pub_date=r[7],
            authors=list(r[8] or []),
            pub_types=list(r[9] or []),
            mesh_terms=list(r[10] or []),
            keywords=list(r[11] or []),
            language=r[12],
            evidence_level=EvidenceLevel(r[13]),
            journal_tier=JournalTier(r[14]),
            is_retracted=bool(r[15]),
            is_animal_only=bool(r[16]),
            source=r[17],
            raw_url=r[18],
        )
