"""Orkestrator pipeline ingest dan validasi korpus/set uji R0."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from tanyapasal.ingest.chunker import chunk_document_pages
from tanyapasal.ingest.embeddings import EmbeddingProvider
from tanyapasal.ingest.extractor import compute_file_sha256, extract_pdf_pages
from tanyapasal.ingest.models import DocumentMeta, IngestReport
from tanyapasal.ingest.repository import IngestRepository


class EvalQuestion(BaseModel):
    """Satu item pertanyaan evaluasi pada data/eval_questions.json."""

    id: str
    topic: str
    is_trap: bool
    question: str
    expected_doc_ids: list[str] = Field(default_factory=list)
    expected_pasal: str | None = None
    needs_pdf_verification: bool = False


class CorpusAuditSummary(BaseModel):
    """Ringkasan kelengkapan korpus dan set uji R0."""

    total_documents: int
    available_pdfs: int
    available_corrected_txt: int
    total_eval_questions: int
    trap_questions: int
    in_corpus_questions: int
    pending_pdf_verification: int


def load_corpus_manifest(manifest_path: Path) -> list[DocumentMeta]:
    """Membaca daftar dokumen peraturan dari JSON manifest."""
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [DocumentMeta.model_validate(item) for item in payload.get("documents", [])]


def load_eval_questions(eval_path: Path) -> list[EvalQuestion]:
    """Membaca daftar pertanyaan uji dari JSON."""
    payload = json.loads(eval_path.read_text(encoding="utf-8"))
    return [EvalQuestion.model_validate(item) for item in payload.get("questions", [])]


def audit_r0_assets(
    manifest_path: Path,
    eval_path: Path,
    workspace_root: Path,
) -> CorpusAuditSummary:
    """Memvalidasi konsistensi manifest korpus 18 dokumen dan set uji 50 pertanyaan."""
    docs = load_corpus_manifest(manifest_path)
    doc_ids = {d.id for d in docs}
    questions = load_eval_questions(eval_path)

    for q in questions:
        unknown_docs = [doc_id for doc_id in q.expected_doc_ids if doc_id not in doc_ids]
        if unknown_docs:
            raise ValueError(
                f"Pertanyaan {q.id} merujuk document_id yang tidak ada di manifest: {unknown_docs}"
            )
        if q.is_trap and q.expected_doc_ids:
            raise ValueError(f"Pertanyaan jebakan {q.id} tidak boleh memiliki expected_doc_ids.")

    available_pdfs = sum(1 for d in docs if (workspace_root / d.local_pdf).exists())
    corrected_dir = workspace_root / "data" / "corrected_txt"
    available_corrected = sum(
        1 for d in docs if (corrected_dir / f"{d.id}.txt").exists()
    )
    trap_count = sum(1 for q in questions if q.is_trap)

    return CorpusAuditSummary(
        total_documents=len(docs),
        available_pdfs=available_pdfs,
        available_corrected_txt=available_corrected,
        total_eval_questions=len(questions),
        trap_questions=trap_count,
        in_corpus_questions=len(questions) - trap_count,
        pending_pdf_verification=sum(1 for q in questions if q.needs_pdf_verification),
    )


def ingest_single_document(
    doc: DocumentMeta,
    workspace_root: Path,
    embedding_provider: EmbeddingProvider | None = None,
    repository: IngestRepository | None = None,
    min_chars_for_text: int = 80,
    ocr_lang: str = "ind",
    max_chars_per_chunk: int = 1800,
    dry_run: bool = False,
) -> IngestReport:
    """Menjalankan ekstraksi, chunking, embedding, dan penyimpanan untuk satu dokumen."""
    pdf_path = workspace_root / doc.local_pdf
    corrected_path = workspace_root / "data" / "corrected_txt" / f"{doc.id}.txt"
    effective_corrected = corrected_path if corrected_path.exists() else None

    if effective_corrected is not None:
        file_hash = compute_file_sha256(effective_corrected)
    elif pdf_path.exists():
        file_hash = compute_file_sha256(pdf_path)
    else:
        raise FileNotFoundError(
            f"Sumber dokumen {doc.id} belum tersedia di {pdf_path} maupun {corrected_path}."
        )

    pages = extract_pdf_pages(
        pdf_path=pdf_path,
        corrected_txt_path=effective_corrected,
        min_chars_for_text=min_chars_for_text,
        ocr_lang=ocr_lang,
    )
    chunks = chunk_document_pages(
        doc=doc,
        pages=pages,
        max_chars_per_chunk=max_chars_per_chunk,
    )

    persisted = False
    if not dry_run:
        if embedding_provider is None or repository is None:
            raise ValueError(
                "Mode live membutuhkan embedding_provider dan repository "
                "(atau gunakan dry_run=True)."
            )
        vectors = embedding_provider.embed_documents([c.content for c in chunks])
        repository.upsert_document_chunks(
            doc=doc,
            file_hash=file_hash,
            total_pages=len(pages),
            chunks=chunks,
            embeddings=vectors,
        )
        persisted = True

    return IngestReport(
        document_id=doc.id,
        total_pages=len(pages),
        ocr_pages=sum(1 for p in pages if p.source == "ocr"),
        corrected_pages=sum(1 for p in pages if p.source == "corrected_txt"),
        chunks_count=len(chunks),
        file_hash=file_hash,
        persisted=persisted,
    )
