"""Validasi dan sanitasi kutipan bernomor [n] pada jawaban LLM (F-06)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from tanyapasal.retrieval.models import RetrievedChunk

_CITATION_TAG_RE = re.compile(r"\[(\d+)\]")


class CitationCard(BaseModel):
    """Kartu kutipan terverifikasi yang dikirim ke UI."""

    index: int = Field(ge=1)
    document_id: str
    doc_code: str
    pasal: str
    ayat: str | None = None
    page_number: int = Field(ge=1)
    doc_tahun: int
    status_peraturan: str
    needs_update_warning: bool
    snippet: str


class CitationValidationResult(BaseModel):
    """Hasil pemeriksaan kutipan jawaban terhadap potongan yang dikirim ke LLM."""

    sanitized_answer: str
    citations: list[CitationCard] = Field(default_factory=list)
    used_indices: list[int] = Field(default_factory=list)
    removed_hallucinated_indices: list[int] = Field(default_factory=list)


def _make_snippet(content: str, max_len: int = 220) -> str:
    lines = content.splitlines()
    # Lewati baris header [PP No. ...] bila ada
    body = "\n".join(lines[1:]).strip() if lines and lines[0].startswith("[") else content.strip()
    compact = re.sub(r"\s+", " ", body)
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1].rstrip() + "…"


def validate_and_sanitize_citations(
    answer_text: str,
    provided_chunks: list[RetrievedChunk],
) -> CitationValidationResult:
    """Membuang kutipan fiktif yang tidak ada di potongan dan menyusun kartu kutipan (F-06)."""
    max_index = len(provided_chunks)
    removed_indices: list[int] = []
    used_order: list[int] = []

    def _replace_match(match: re.Match[str]) -> str:
        idx = int(match.group(1))
        if 1 <= idx <= max_index:
            if idx not in used_order:
                used_order.append(idx)
            return f"[{idx}]"
        if idx not in removed_indices:
            removed_indices.append(idx)
        return ""

    sanitized = _CITATION_TAG_RE.sub(_replace_match, answer_text)
    # Rapikan spasi ganda yang muncul setelah membuang tag fiktif
    sanitized = re.sub(r" {2,}", " ", sanitized)
    sanitized = re.sub(r"\s+([.,;:])", r"\1", sanitized).strip()

    citations: list[CitationCard] = []
    for idx in used_order:
        chunk = provided_chunks[idx - 1]
        pasal_label = chunk.pasal or "Lampiran"
        if chunk.ayat:
            pasal_label = f"{pasal_label} {chunk.ayat}"
        needs_warning = chunk.status_peraturan in {"diubah", "dicabut"} or chunk.doc_tahun < 2020
        citations.append(
            CitationCard(
                index=idx,
                document_id=chunk.document_id,
                doc_code=chunk.doc_code,
                pasal=pasal_label,
                ayat=chunk.ayat,
                page_number=chunk.page_number,
                doc_tahun=chunk.doc_tahun,
                status_peraturan=chunk.status_peraturan,
                needs_update_warning=needs_warning,
                snippet=_make_snippet(chunk.content),
            )
        )

    return CitationValidationResult(
        sanitized_answer=sanitized,
        citations=citations,
        used_indices=used_order,
        removed_hallucinated_indices=removed_indices,
    )
