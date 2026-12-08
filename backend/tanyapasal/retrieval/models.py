"""Model data untuk pencarian hibrida dan hasil pengambilan potongan pasal."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExplicitPasalRef(BaseModel):
    """Referensi eksplisit peraturan/pasal yang diekstrak dari pertanyaan pengguna."""

    document_id: str | None = None
    pasal: str | None = None


class SearchQuery(BaseModel):
    """Permintaan pencarian hibrida terhadap korpus peraturan."""

    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    filter_document_ids: list[str] | None = None
    filter_topic: str | None = None


class RetrievedChunk(BaseModel):
    """Satu potongan pasal hasil pencarian beserta skor relevansi."""

    chunk_key: str
    document_id: str
    doc_code: str
    doc_judul: str
    doc_tahun: int
    doc_topik: str
    status_peraturan: str = "berlaku"
    bab: str | None = None
    bagian: str | None = None
    pasal: str | None = None
    ayat: str | None = None
    is_penjelasan: bool = False
    page_number: int = Field(ge=1)
    content: str
    vector_similarity: float = 0.0
    fts_rank: float = 0.0
    rrf_score: float = 0.0
    exact_metadata_match: bool = False


class SearchResponse(BaseModel):
    """Hasil pencarian hibrida beserta status kelayakan untuk dijawab LLM."""

    effective_query: str
    explicit_ref: ExplicitPasalRef | None = None
    chunks: list[RetrievedChunk] = Field(default_factory=list)
    passed_threshold: bool = False
    max_vector_similarity: float = 0.0
