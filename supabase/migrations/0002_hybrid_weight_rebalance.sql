-- Rebalance hybrid_search_chunks RRF: perbesar bobot FTS, perkecil bobot vektor.
-- Alasan: embedding lokal (multilingual-e5-base) kurang diskriminatif untuk teks hukum
-- Indonesia (selisih similarity relevan vs tidak relevan ~0.05 di baseline ~0.8), sehingga
-- FTS (kecocokan kata kunci literal pasal/istilah hukum) dijadikan sinyal utama.

CREATE OR REPLACE FUNCTION public.hybrid_search_chunks(
    query_text TEXT,
    query_embedding VECTOR(768),
    match_count INTEGER DEFAULT 10,
    filter_document_ids TEXT[] DEFAULT NULL,
    filter_topic TEXT DEFAULT NULL,
    rrf_k INTEGER DEFAULT 60,
    vec_weight FLOAT8 DEFAULT 0.3,
    kw_weight FLOAT8 DEFAULT 1.0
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
            COALESCE(vec_weight / (rrf_k + v.vec_rank), 0.0)
            + COALESCE(kw_weight / (rrf_k + k.kw_rank), 0.0) AS rrf_score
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
