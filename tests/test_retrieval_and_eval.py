"""Unit tests untuk hybrid search RRF, pencocokan metadata pasal, dan evaluasi CSV."""

import csv
from pathlib import Path

from tanyapasal.eval.evaluator import evaluate_retrieval, write_eval_csv
from tanyapasal.ingest.embeddings import DeterministicMockEmbeddingProvider
from tanyapasal.ingest.models import DocumentMeta, PasalChunk
from tanyapasal.ingest.pipeline import EvalQuestion
from tanyapasal.retrieval.models import SearchQuery
from tanyapasal.retrieval.searcher import (
    HybridRetriever,
    InMemoryHybridSearchRepository,
    extract_explicit_pasal_ref,
)


def _build_sample_corpus() -> tuple[
    list[DocumentMeta],
    list[PasalChunk],
    DeterministicMockEmbeddingProvider,
    InMemoryHybridSearchRepository,
]:
    docs = [
        DocumentMeta(
            id="PP-31-2021",
            code="PP No. 31 Tahun 2021",
            jenis="PP",
            nomor="31",
            tahun=2021,
            judul="Penyelenggaraan Bidang Pelayaran",
            topik="Kepelabuhanan",
            local_pdf="data/pdfs/PP-31-2021.pdf",
        ),
        DocumentMeta(
            id="PP-15-2016",
            code="PP No. 15 Tahun 2016",
            jenis="PP",
            nomor="15",
            tahun=2016,
            judul="Jenis dan Tarif atas Jenis PNBP Kementerian Perhubungan",
            topik="Tarif PNBP",
            local_pdf="data/pdfs/PP-15-2016.pdf",
        ),
    ]
    chunks = [
        PasalChunk(
            document_id="PP-31-2021",
            chunk_key="pp-31-2021-pasal-14-p9",
            pasal="Pasal 14",
            page_number=9,
            content=(
                "[PP No. 31 Tahun 2021 · Pasal 14]\n"
                "Permohonan perpanjangan izin TUKS wajib diajukan paling lambat 30 hari kalender "
                "sebelum jangka waktu izin berakhir."
            ),
        ),
        PasalChunk(
            document_id="PP-15-2016",
            chunk_key="pp-15-2016-lampiran-p24",
            pasal="Lampiran I",
            page_number=24,
            content=(
                "[PP No. 15 Tahun 2016 · Lampiran I]\n"
                "Tarif PNBP jasa labuh kapal niaga angkutan laut dalam negeri Rp 85,00 per GT."
            ),
        ),
    ]
    embedder = DeterministicMockEmbeddingProvider(dimension=64)
    vectors = embedder.embed_documents([c.content for c in chunks])
    repo = InMemoryHybridSearchRepository(docs, chunks, vectors)
    return docs, chunks, embedder, repo


def test_extract_explicit_pasal_ref_variants() -> None:
    ref1 = extract_explicit_pasal_ref("Apa isi Pasal 14 PP 31/2021?")
    assert ref1 is not None
    assert ref1.document_id == "PP-31-2021"
    assert ref1.pasal == "Pasal 14"

    ref2 = extract_explicit_pasal_ref("Jelaskan PM No. 52 Tahun 2021 Pasal 12a")
    assert ref2 is not None
    assert ref2.document_id == "PM-52-2021"
    assert ref2.pasal == "Pasal 12A"

    ref3 = extract_explicit_pasal_ref("Bagaimana aturan di KP DJPL No. 342/2022?")
    assert ref3 is not None
    assert ref3.document_id == "KP-DJPL-342-2022"
    assert ref3.pasal is None


def test_hybrid_retriever_exact_ref_filter_and_trap_threshold() -> None:
    _, _, embedder, repo = _build_sample_corpus()
    retriever = HybridRetriever(embedder, repo, similarity_threshold=0.65)

    # Pertanyaan rujukan eksplisit harus selalu mengangkat Pasal 14 PP-31-2021
    res = retriever.retrieve(SearchQuery(query="Pasal 14 PP 31/2021", top_k=5))
    assert res.passed_threshold is True
    assert res.chunks[0].document_id == "PP-31-2021"
    assert res.chunks[0].exact_metadata_match is True

    # Filter dokumen harus membatasi hasil ke PP-15-2016 saja
    filtered = retriever.retrieve(
        SearchQuery(
            query="perpanjangan izin TUKS tarif labuh",
            filter_document_ids=["PP-15-2016"],
            top_k=5,
        )
    )
    assert all(c.document_id == "PP-15-2016" for c in filtered.chunks)

    # Pertanyaan jebakan di luar korpus tidak boleh lolos ambang batas
    trap = retriever.retrieve(
        SearchQuery(query="Syarat mengurus PBG IMB rumah tinggal dan paspor", top_k=5)
    )
    assert trap.passed_threshold is False


def test_evaluate_retrieval_and_write_csv(tmp_path: Path) -> None:
    _, _, embedder, repo = _build_sample_corpus()
    retriever = HybridRetriever(embedder, repo, similarity_threshold=0.65)
    questions = [
        EvalQuestion(
            id="Q01",
            topic="Perizinan Perairan",
            is_trap=False,
            question="Apa syarat perpanjangan izin TUKS dalam Pasal 14 PP 31/2021?",
            expected_doc_ids=["PP-31-2021"],
            expected_pasal="Pasal 14",
        ),
        EvalQuestion(
            id="Q41",
            topic="Jebakan",
            is_trap=True,
            question="Apa syarat mengurus IMB rumah tinggal dua lantai?",
        ),
    ]

    summary = evaluate_retrieval(questions, retriever)
    assert summary.evaluated_in_corpus == 1
    assert summary.hit_at_5_rate == 100.0
    assert summary.trap_total == 1
    assert summary.trap_rejection_rate == 100.0

    csv_path = write_eval_csv(summary, tmp_path / "eval_out.csv")
    assert csv_path.exists()
    with csv_path.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert rows[0]["hit_at_5"] == "True"
    assert rows[1]["trap_rejected_correctly"] == "True"
