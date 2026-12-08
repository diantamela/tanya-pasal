"""Unit tests untuk integritas R0 (manifest + 50 soal uji) dan pipeline ingest R1."""

from pathlib import Path

import pymupdf

from tanyapasal.ingest.embeddings import DeterministicMockEmbeddingProvider
from tanyapasal.ingest.models import DocumentMeta, PasalChunk
from tanyapasal.ingest.pipeline import (
    audit_r0_assets,
    ingest_single_document,
    load_corpus_manifest,
)


class _FakeRepository:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int, list[PasalChunk], list[list[float]]]] = []

    def upsert_document_chunks(
        self,
        doc: DocumentMeta,
        file_hash: str,
        total_pages: int,
        chunks: list[PasalChunk],
        embeddings: list[list[float]],
    ) -> int:
        self.calls.append((doc.id, total_pages, chunks, embeddings))
        return len(chunks)


def test_r0_manifest_and_50_eval_questions_integrity() -> None:
    root = Path(__file__).resolve().parents[1]
    summary = audit_r0_assets(
        manifest_path=root / "data" / "corpus_manifest.json",
        eval_path=root / "data" / "eval_questions.json",
        workspace_root=root,
    )

    assert summary.total_documents == 18
    assert summary.total_eval_questions == 50
    assert summary.trap_questions == 10
    assert summary.in_corpus_questions == 40


def test_ingest_single_document_end_to_end_with_mock_embeddings(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    docs = load_corpus_manifest(root / "data" / "corpus_manifest.json")
    sample_doc = docs[0].model_copy(update={"local_pdf": "data/pdfs/PP-31-2021.pdf"})

    pdf_dir = tmp_path / "data" / "pdfs"
    pdf_dir.mkdir(parents=True)
    pdf_path = tmp_path / sample_doc.local_pdf

    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text(
        (72, 72),
        "BAB III KEPELABUHANAN\n\nPasal 14\n"
        "Pemegang perizinan berusaha TUKS wajib mengajukan permohonan perpanjangan "
        "paling lambat 30 hari kalender sebelum jangka waktu izin berakhir.",
    )
    pdf.save(pdf_path)
    pdf.close()

    repo = _FakeRepository()
    embedder = DeterministicMockEmbeddingProvider(dimension=768)

    report = ingest_single_document(
        doc=sample_doc,
        workspace_root=tmp_path,
        embedding_provider=embedder,
        repository=repo,
        dry_run=False,
    )

    assert report.document_id == "PP-31-2021"
    assert report.total_pages == 1
    assert report.chunks_count == 1
    assert report.persisted is True
    assert len(repo.calls) == 1
    _, total_pages, saved_chunks, saved_vectors = repo.calls[0]
    assert total_pages == 1
    assert saved_chunks[0].pasal == "Pasal 14"
    assert len(saved_vectors[0]) == 768
