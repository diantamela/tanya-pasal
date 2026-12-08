"""Pencarian hibrida (vektor + FTS + RRF) dan pencocokan langsung metadata pasal (F-04)."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import Protocol

from tanyapasal.ingest.embeddings import EmbeddingProvider
from tanyapasal.ingest.models import DocumentMeta, PasalChunk
from tanyapasal.retrieval.models import (
    ExplicitPasalRef,
    RetrievedChunk,
    SearchQuery,
    SearchResponse,
)

_PASAL_REF_RE = re.compile(
    r"\bPasal\s+(\d+[A-Z]?|[IVXLCDM]+)\b",
    re.IGNORECASE,
)
_DOC_SLASH_RE = re.compile(
    r"\b(UU|PP|PM|PERMENHUB|KP|SE)(?:\s+(?:NO\.?|NOMOR|DJPL|HUBLA|DIRJEN\s+HUBLA))*"
    r"\s*(?:NO\.?|NOMOR)?\s*(\d+)\s*/\s*(\d{4})\b",
    re.IGNORECASE,
)
_DOC_TAHUN_RE = re.compile(
    r"\b(UU|PP|PM|PERMENHUB|KP|SE)(?:\s+(?:NO\.?|NOMOR|DJPL|HUBLA|DIRJEN\s+HUBLA))*"
    r"\s*(?:NO\.?|NOMOR)?\s*(\d+)\s+Tahun\s+(\d{4})\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)


def _normalize_jenis(raw_jenis: str) -> str:
    upper = raw_jenis.upper()
    if upper == "PERMENHUB":
        return "PM"
    return upper


def _build_doc_id(jenis: str, nomor: str, tahun: str, raw_match: str) -> str:
    norm_jenis = _normalize_jenis(jenis)
    upper_match = raw_match.upper()
    if norm_jenis == "KP" and ("DJPL" in upper_match or nomor == "342"):
        return f"KP-DJPL-{nomor}-{tahun}"
    if norm_jenis == "SE" and ("HUBLA" in upper_match or nomor == "14"):
        return f"SE-HUBLA-{nomor}-{tahun}"
    return f"{norm_jenis}-{nomor}-{tahun}"


def extract_explicit_pasal_ref(query: str) -> ExplicitPasalRef | None:
    """Mengekstrak rujukan eksplisit seperti 'Pasal 14 PP 31/2021' atau 'PM No. 52 Tahun 2021'."""
    pasal_match = _PASAL_REF_RE.search(query)
    pasal_value: str | None = None
    if pasal_match:
        raw_num = pasal_match.group(1)
        # Normalisasi huruf kapital untuk pasal sisipan/romawi (12a -> 12A, i -> I)
        pasal_value = f"Pasal {raw_num.upper()}"

    doc_id: str | None = None
    for pattern in (_DOC_TAHUN_RE, _DOC_SLASH_RE):
        doc_match = pattern.search(query)
        if doc_match:
            jenis, nomor, tahun = doc_match.group(1), doc_match.group(2), doc_match.group(3)
            doc_id = _build_doc_id(jenis, nomor, tahun, doc_match.group(0))
            break

    if pasal_value is None and doc_id is None:
        return None
    return ExplicitPasalRef(document_id=doc_id, pasal=pasal_value)


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Menghitung cosine similarity antara dua vektor berdimensi sama."""
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def tokenize_indonesian(text: str) -> set[str]:
    """Tokenisasi ringan untuk skor kata kunci in-memory."""
    return {t.lower() for t in _TOKEN_RE.findall(text)}


def reciprocal_rank_fusion(
    vector_ranked: list[RetrievedChunk],
    fts_ranked: list[RetrievedChunk],
    exact_matches: list[RetrievedChunk] | None = None,
    rrf_k: int = 60,
    top_k: int = 5,
) -> list[RetrievedChunk]:
    """Menggabungkan peringkat vektor, FTS, dan metadata exact-match memakai RRF."""
    by_key: dict[str, RetrievedChunk] = {}
    scores: dict[str, float] = {}

    for rank, item in enumerate(vector_ranked, start=1):
        by_key[item.chunk_key] = item
        scores[item.chunk_key] = scores.get(item.chunk_key, 0.0) + (1.0 / (rrf_k + rank))

    for rank, item in enumerate(fts_ranked, start=1):
        if item.chunk_key not in by_key:
            by_key[item.chunk_key] = item
        else:
            existing = by_key[item.chunk_key]
            existing.fts_rank = max(existing.fts_rank, item.fts_rank)
        scores[item.chunk_key] = scores.get(item.chunk_key, 0.0) + (1.0 / (rrf_k + rank))

    for item in exact_matches or []:
        if item.chunk_key not in by_key:
            by_key[item.chunk_key] = item
        by_key[item.chunk_key].exact_metadata_match = True
        # Beri dorongan RRF yang kuat agar rujukan eksplisit masuk top-5
        scores[item.chunk_key] = scores.get(item.chunk_key, 0.0) + 0.05

    merged: list[RetrievedChunk] = []
    for key, chunk in by_key.items():
        merged.append(chunk.model_copy(update={"rrf_score": round(scores[key], 6)}))

    merged.sort(
        key=lambda c: (c.exact_metadata_match, c.rrf_score, c.vector_similarity),
        reverse=True,
    )
    return merged[:top_k]


class SearchRepository(Protocol):
    """Kontrak repositori pencarian hibrida."""

    def search_hybrid(
        self,
        query_text: str,
        query_embedding: list[float],
        top_k: int,
        filter_document_ids: list[str] | None = None,
        filter_topic: str | None = None,
        explicit_ref: ExplicitPasalRef | None = None,
    ) -> list[RetrievedChunk]:
        """Mengembalikan daftar potongan pasal terurut dari yang paling relevan."""

    def list_documents_summary(self) -> list[dict[str, object]]:
        """Mengembalikan daftar dokumen dalam korpus beserta jumlah potongannya."""


class InMemoryHybridSearchRepository:
    """Implementasi in-memory pencarian hibrida untuk unit test & evaluasi lokal."""

    def __init__(
        self,
        documents: list[DocumentMeta],
        chunks: list[PasalChunk],
        embeddings: list[list[float]],
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("Jumlah chunks dan embeddings harus sama.")
        self._docs_by_id = {d.id: d for d in documents}
        self._entries = list(zip(chunks, embeddings, strict=True))

    def _to_retrieved(
        self,
        chunk: PasalChunk,
        vector_sim: float,
        fts_rank: float,
        exact_match: bool = False,
    ) -> RetrievedChunk:
        doc = self._docs_by_id[chunk.document_id]
        return RetrievedChunk(
            chunk_key=chunk.chunk_key,
            document_id=doc.id,
            doc_code=doc.code,
            doc_judul=doc.judul,
            doc_tahun=doc.tahun,
            doc_topik=doc.topik,
            status_peraturan=doc.status_peraturan,
            bab=chunk.bab,
            bagian=chunk.bagian,
            pasal=chunk.pasal,
            ayat=chunk.ayat,
            is_penjelasan=chunk.is_penjelasan,
            page_number=chunk.page_number,
            content=chunk.content,
            vector_similarity=round(vector_sim, 6),
            fts_rank=round(fts_rank, 6),
            exact_metadata_match=exact_match,
        )

    def search_hybrid(
        self,
        query_text: str,
        query_embedding: list[float],
        top_k: int,
        filter_document_ids: list[str] | None = None,
        filter_topic: str | None = None,
        explicit_ref: ExplicitPasalRef | None = None,
    ) -> list[RetrievedChunk]:
        q_tokens = tokenize_indonesian(query_text)
        candidates: list[RetrievedChunk] = []
        exact_matches: list[RetrievedChunk] = []

        for chunk, vec in self._entries:
            doc = self._docs_by_id.get(chunk.document_id)
            if doc is None:
                continue
            if filter_document_ids and doc.id not in filter_document_ids:
                continue
            if filter_topic and doc.topik != filter_topic:
                continue

            vec_sim = cosine_similarity(query_embedding, vec)
            c_tokens = tokenize_indonesian(
                f"{chunk.pasal or ''} {chunk.ayat or ''} {chunk.content}"
            )
            overlap = len(q_tokens & c_tokens) / max(len(q_tokens), 1)

            is_exact = False
            if explicit_ref is not None:
                doc_ok = (
                    explicit_ref.document_id is None
                    or doc.id == explicit_ref.document_id
                )
                pasal_ok = (
                    explicit_ref.pasal is None
                    or (chunk.pasal or "").lower() == explicit_ref.pasal.lower()
                )
                is_exact = doc_ok and pasal_ok and (
                    explicit_ref.document_id is not None or explicit_ref.pasal is not None
                )

            item = self._to_retrieved(chunk, vec_sim, overlap, exact_match=is_exact)
            candidates.append(item)
            if is_exact:
                exact_matches.append(item)

        vector_ranked = sorted(candidates, key=lambda c: c.vector_similarity, reverse=True)[
            : max(top_k * 4, 20)
        ]
        fts_ranked = sorted(
            (c for c in candidates if c.fts_rank > 0),
            key=lambda c: c.fts_rank,
            reverse=True,
        )[: max(top_k * 4, 20)]

        return reciprocal_rank_fusion(
            vector_ranked=vector_ranked,
            fts_ranked=fts_ranked,
            exact_matches=exact_matches,
            top_k=top_k,
        )

    def list_documents_summary(self) -> list[dict[str, object]]:
        counts: dict[str, int] = {}
        for chunk, _ in self._entries:
            counts[chunk.document_id] = counts.get(chunk.document_id, 0) + 1
        return [
            {
                "id": doc.id,
                "code": doc.code,
                "judul": doc.judul,
                "topik": doc.topik,
                "tahun": doc.tahun,
                "status_peraturan": doc.status_peraturan,
                "chunks_count": counts.get(doc.id, 0),
                "updated_at": None,
            }
            for doc in self._docs_by_id.values()
        ]


class PostgresHybridSearchRepository:
    """Implementasi pencarian hibrida terhadap PostgreSQL / Supabase via fungsi SQL RRF."""

    def __init__(self, database_url: str) -> None:
        if not database_url:
            raise ValueError("DATABASE_URL wajib diisi untuk PostgresHybridSearchRepository.")
        self._database_url = database_url

    def search_hybrid(
        self,
        query_text: str,
        query_embedding: list[float],
        top_k: int,
        filter_document_ids: list[str] | None = None,
        filter_topic: str | None = None,
        explicit_ref: ExplicitPasalRef | None = None,
    ) -> list[RetrievedChunk]:
        import psycopg

        vector_literal = "[" + ",".join(f"{v:.8f}" for v in query_embedding) + "]"
        results: list[RetrievedChunk] = []
        exact_matches: list[RetrievedChunk] = []

        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            if explicit_ref and (explicit_ref.document_id or explicit_ref.pasal):
                cur.execute(
                    """
                    SELECT
                        c.chunk_key, c.document_id, d.code, d.judul, d.tahun, d.topik,
                        d.status_peraturan, c.bab, c.bagian, c.pasal, c.ayat,
                        c.is_penjelasan, c.page_number, c.content
                    FROM public.chunks c
                    INNER JOIN public.documents d ON d.id = c.document_id
                    WHERE (%s::text IS NULL OR c.document_id = %s)
                      AND (%s::text IS NULL OR LOWER(c.pasal) = LOWER(%s))
                      AND (%s::text[] IS NULL OR c.document_id = ANY(%s))
                      AND (%s::text IS NULL OR d.topik = %s)
                    ORDER BY c.page_number ASC
                    LIMIT %s;
                    """,
                    (
                        explicit_ref.document_id,
                        explicit_ref.document_id,
                        explicit_ref.pasal,
                        explicit_ref.pasal,
                        filter_document_ids,
                        filter_document_ids,
                        filter_topic,
                        filter_topic,
                        top_k,
                    ),
                )
                for row in cur.fetchall():
                    exact_matches.append(
                        RetrievedChunk(
                            chunk_key=row[0],
                            document_id=row[1],
                            doc_code=row[2],
                            doc_judul=row[3],
                            doc_tahun=row[4],
                            doc_topik=row[5],
                            status_peraturan=row[6],
                            bab=row[7],
                            bagian=row[8],
                            pasal=row[9],
                            ayat=row[10],
                            is_penjelasan=row[11],
                            page_number=row[12],
                            content=row[13],
                            vector_similarity=1.0,
                            fts_rank=1.0,
                            exact_metadata_match=True,
                        )
                    )

            cur.execute(
                """
                SELECT
                    chunk_key, document_id, doc_code, doc_judul, doc_tahun, doc_topik,
                    status_peraturan, bab, bagian, pasal, ayat, is_penjelasan,
                    page_number, content, vector_similarity, fts_rank, rrf_score
                FROM public.hybrid_search_chunks(%s, %s::vector, %s, %s, %s);
                """,
                (
                    query_text,
                    vector_literal,
                    top_k,
                    filter_document_ids,
                    filter_topic,
                ),
            )
            for row in cur.fetchall():
                results.append(
                    RetrievedChunk(
                        chunk_key=row[0],
                        document_id=row[1],
                        doc_code=row[2],
                        doc_judul=row[3],
                        doc_tahun=row[4],
                        doc_topik=row[5],
                        status_peraturan=row[6],
                        bab=row[7],
                        bagian=row[8],
                        pasal=row[9],
                        ayat=row[10],
                        is_penjelasan=row[11],
                        page_number=row[12],
                        content=row[13],
                        vector_similarity=float(row[14] or 0.0),
                        fts_rank=float(row[15] or 0.0),
                        rrf_score=float(row[16] or 0.0),
                    )
                )

        if exact_matches:
            return reciprocal_rank_fusion(
                vector_ranked=results,
                fts_ranked=[],
                exact_matches=exact_matches,
                top_k=top_k,
            )
        return results[:top_k]

    def list_documents_summary(self) -> list[dict[str, object]]:
        import psycopg

        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    d.id, d.code, d.judul, d.topik, d.tahun, d.status_peraturan,
                    COUNT(c.id) AS chunks_count, MAX(d.updated_at) AS updated_at
                FROM public.documents d
                LEFT JOIN public.chunks c ON c.document_id = d.id
                GROUP BY d.id
                ORDER BY d.tahun DESC, d.code ASC;
                """
            )
            rows = cur.fetchall()

        return [
            {
                "id": r[0],
                "code": r[1],
                "judul": r[2],
                "topik": r[3],
                "tahun": r[4],
                "status_peraturan": r[5],
                "chunks_count": int(r[6]),
                "updated_at": r[7].isoformat() if r[7] else None,
            }
            for r in rows
        ]


class HybridRetriever:
    """Orkestrator pencarian hibrida dengan ambang batas relevansi anti-halusinasi."""

    def __init__(
        self,
        embedding_provider: EmbeddingProvider,
        repository: SearchRepository,
        similarity_threshold: float = 0.65,
    ) -> None:
        self._embedder = embedding_provider
        self._repo = repository
        self._threshold = similarity_threshold

    def retrieve(self, request: SearchQuery) -> SearchResponse:
        explicit_ref = extract_explicit_pasal_ref(request.query)
        query_vec = self._embedder.embed_query(request.query)
        chunks = self._repo.search_hybrid(
            query_text=request.query,
            query_embedding=query_vec,
            top_k=request.top_k,
            filter_document_ids=request.filter_document_ids,
            filter_topic=request.filter_topic,
            explicit_ref=explicit_ref,
        )

        max_sim = max((c.vector_similarity for c in chunks), default=0.0)
        has_exact = any(c.exact_metadata_match for c in chunks)
        has_strong_fts = any(c.fts_rank >= 0.30 for c in chunks)
        passed = bool(chunks) and (
            has_exact or max_sim >= self._threshold or has_strong_fts
        )

        return SearchResponse(
            effective_query=request.query,
            explicit_ref=explicit_ref,
            chunks=chunks,
            passed_threshold=passed,
            max_vector_similarity=round(max_sim, 4),
        )
