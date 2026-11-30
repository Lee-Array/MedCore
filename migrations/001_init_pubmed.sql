-- ============================================================================
-- MedCore 生产级 PostgreSQL (pgvector + Full-Text Search) 建表脚本
-- 适用于百万级 PubMed 文献 + 循证医学元数据过滤与混合检索
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS pubmed_articles (
    pmid                TEXT PRIMARY KEY,
    doi                 TEXT,
    title               TEXT NOT NULL,
    abstract            TEXT NOT NULL DEFAULT '',
    journal             TEXT NOT NULL DEFAULT '',
    journal_iso         TEXT NOT NULL DEFAULT '',
    pub_year            INTEGER,
    pub_date            TEXT,
    authors             JSONB NOT NULL DEFAULT '[]'::jsonb,
    pub_types           TEXT[] NOT NULL DEFAULT '{}',
    mesh_terms          TEXT[] NOT NULL DEFAULT '{}',
    keywords            TEXT[] NOT NULL DEFAULT '{}',
    language            TEXT NOT NULL DEFAULT 'eng',
    evidence_level      TEXT NOT NULL DEFAULT 'other',
    journal_tier        TEXT NOT NULL DEFAULT 'standard',
    is_retracted        BOOLEAN NOT NULL DEFAULT FALSE,
    is_animal_only      BOOLEAN NOT NULL DEFAULT FALSE,
    source              TEXT NOT NULL DEFAULT 'pubmed', -- pubmed | epub_ahead
    raw_url             TEXT NOT NULL DEFAULT '',
    embedding           vector(1024),
    search_tsv          tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(abstract, '')), 'B')
    ) STORED,
    ingested_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 1. 全文检索倒排索引 (BM25 / ts_rank)
CREATE INDEX IF NOT EXISTS idx_pubmed_search_tsv
    ON pubmed_articles USING GIN (search_tsv);

-- 2. MeSH 主题词与文献类型数组索引 (支持高效硬过滤)
CREATE INDEX IF NOT EXISTS idx_pubmed_mesh_terms
    ON pubmed_articles USING GIN (mesh_terms);

CREATE INDEX IF NOT EXISTS idx_pubmed_pub_types
    ON pubmed_articles USING GIN (pub_types);

-- 3. 循证等级、年份、撤稿状态复合索引
CREATE INDEX IF NOT EXISTS idx_pubmed_ebm_filter
    ON pubmed_articles (is_retracted, pub_year DESC, evidence_level, journal_tier);

-- 4. HNSW 稠密向量索引 (余弦相似度)
CREATE INDEX IF NOT EXISTS idx_pubmed_embedding_hnsw
    ON pubmed_articles USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 128);
