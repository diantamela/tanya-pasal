-- TanyaPasal Initial Schema (Supabase PostgreSQL + pgvector + Full-Text Search)
-- Migrasi aditif pertama untuk korpus regulasi kepelabuhanan, perizinan perairan, dan tarif PNBP.

-- 1. Ekstensi pgvector
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Tabel metadata dokumen peraturan
CREATE TABLE IF NOT EXISTS public.documents (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    jenis TEXT NOT NULL,
    nomor TEXT NOT NULL,
    tahun INTEGER NOT NULL CHECK (tahun >= 1945 AND tahun <= 2100),
    judul TEXT NOT NULL,
    topik TEXT NOT NULL,
    sumber_url TEXT,
    status_peraturan TEXT NOT NULL DEFAULT 'berlaku'
        CHECK (status_peraturan IN ('berlaku', 'diubah', 'dicabut')),
    file_hash TEXT,
    total_pages INTEGER NOT NULL DEFAULT 0 CHECK (total_pages >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_documents_topik ON public.documents (topik);
CREATE INDEX IF NOT EXISTS idx_documents_tahun ON public.documents (tahun DESC);

-- 3. Tabel potongan pasal/ayat (chunks)
CREATE TABLE IF NOT EXISTS public.chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    chunk_key TEXT NOT NULL UNIQUE,
    bab TEXT,
    bagian TEXT,
    pasal TEXT,
    ayat TEXT,
    is_penjelasan BOOLEAN NOT NULL DEFAULT FALSE,
    page_number INTEGER NOT NULL CHECK (page_number >= 1),
    content TEXT NOT NULL,
    content_tsv TSVECTOR GENERATED ALWAYS AS (
        to_tsvector(
            'indonesian',
            coalesce(pasal, '') || ' ' || coalesce(ayat, '') || ' ' || content
        )
    ) STORED,
    embedding VECTOR(768),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON public.chunks (document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_pasal_doc ON public.chunks (document_id, pasal);
CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON public.chunks USING GIN (content_tsv);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw
    ON public.chunks USING hnsw (embedding vector_cosine_ops);

-- 4. Row Level Security (korpus publik: baca publik saja, tulis hanya via backend/service role)
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chunks ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS documents_public_read ON public.documents;
CREATE POLICY documents_public_read
    ON public.documents
    FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS chunks_public_read ON public.chunks;
CREATE POLICY chunks_public_read
    ON public.chunks
    FOR SELECT
    TO anon, authenticated
    USING (true);

-- 5. Fungsi Hybrid Search (pgvector + FTS dengan Reciprocal Rank Fusion)
CREATE OR REPLACE FUNCTION public.hybrid_search_chunks(
    query_text TEXT,
    query_embedding VECTOR(768),
    match_count INTEGER DEFAULT 10,
    filter_document_ids TEXT[] DEFAULT NULL,
    filter_topic TEXT DEFAULT NULL,
    rrf_k INTEGER DEFAULT 60
)
RETURNS TABLE (
    chunk_id BIGINT,
    document_id TEXT,
    doc_code TEXT,
    doc_judul TEXT,
    doc_tahun INTEGER,
    doc_topik TEXT,
    status_peraturan TEXT,
    chunk_key TEXT,
    bab TEXT,
    bagian TEXT,
    pasal TEXT,
    ayat TEXT,
    is_penjelasan BOOLEAN,
    page_number INTEGER,
    content TEXT,
    vector_similarity FLOAT8,
    fts_rank FLOAT8,
    rrf_score FLOAT8
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    WITH filtered AS (
        SELECT
            c.id AS chunk_id,
            c.document_id,
            d.code AS doc_code,
            d.judul AS doc_judul,
            d.tahun AS doc_tahun,
            d.topik AS doc_topik,
            d.status_peraturan,
            c.chunk_key,
            c.bab,
            c.bagian,
            c.pasal,
            c.ayat,
            c.is_penjelasan,
            c.page_number,
            c.content,
            1.0 - (c.embedding <=> query_embedding) AS vector_similarity,
            ts_rank_cd(c.content_tsv, websearch_to_tsquery('indonesian', query_text)) AS fts_rank
        FROM public.chunks c
        INNER JOIN public.documents d ON d.id = c.document_id
        WHERE c.embedding IS NOT NULL
          AND (filter_document_ids IS NULL OR c.document_id = ANY(filter_document_ids))
          AND (filter_topic IS NULL OR d.topik = filter_topic)
    ),
    vec_ranked AS (
        SELECT
            chunk_id,
            ROW_NUMBER() OVER (ORDER BY vector_similarity DESC) AS vec_rank
        FROM filtered
        ORDER BY vector_similarity DESC
        LIMIT GREATEST(match_count * 4, 20)
    ),
    fts_ranked AS (
        SELECT
            chunk_id,
            ROW_NUMBER() OVER (ORDER BY fts_rank DESC) AS kw_rank
        FROM filtered
        WHERE fts_rank > 0
        ORDER BY fts_rank DESC
        LIMIT GREATEST(match_count * 4, 20)
    ),
    combined AS (
        SELECT
            f.*,
            COALESCE(1.0 / (rrf_k + v.vec_rank), 0.0)
            + COALESCE(1.0 / (rrf_k + k.kw_rank), 0.0) AS rrf_score
        FROM filtered f
        LEFT JOIN vec_ranked v ON v.chunk_id = f.chunk_id
        LEFT JOIN fts_ranked k ON k.chunk_id = f.chunk_id
        WHERE v.chunk_id IS NOT NULL OR k.chunk_id IS NOT NULL
    )
    SELECT
        chunk_id,
        document_id,
        doc_code,
        doc_judul,
        doc_tahun,
        doc_topik,
        status_peraturan,
        chunk_key,
        bab,
        bagian,
        pasal,
        ayat,
        is_penjelasan,
        page_number,
        content,
        vector_similarity,
        fts_rank,
        rrf_score
    FROM combined
    ORDER BY rrf_score DESC, vector_similarity DESC
    LIMIT match_count;
$$;
