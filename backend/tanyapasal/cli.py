"""CLI admin TanyaPasal untuk ingest korpus dan audit set uji (F-10)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tanyapasal.config import load_settings
from tanyapasal.eval.evaluator import evaluate_retrieval, write_eval_csv
from tanyapasal.ingest.embeddings import (
    DeterministicMockEmbeddingProvider,
    EmbeddingProvider,
    GeminiEmbeddingProvider,
)
from tanyapasal.ingest.pipeline import (
    audit_r0_assets,
    ingest_single_document,
    load_corpus_manifest,
    load_eval_questions,
)
from tanyapasal.ingest.repository import PostgresIngestRepository
from tanyapasal.retrieval.searcher import HybridRetriever, PostgresHybridSearchRepository


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tanyapasal",
        description="CLI Admin TanyaPasal (R0/R1: audit set uji & ingest PDF korpus).",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Path root proyek (default: direktori saat ini).",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "eval-check",
        help="Memvalidasi manifest korpus dan kelengkapan 50 pertanyaan set uji.",
    )

    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Mengekstrak, memotong per pasal, dan meng-embed dokumen dari corpus_manifest.json.",
    )
    ingest_parser.add_argument(
        "--doc-id",
        type=str,
        default=None,
        help="Opsional: proses satu ID dokumen saja (mis. PP-31-2021).",
    )
    ingest_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Jalankan ekstraksi & chunking lokal tanpa memanggil API embedding atau DB.",
    )
    ingest_parser.add_argument(
        "--mock-embeddings",
        action="store_true",
        help="Gunakan embedding deterministik lokal (butuh DATABASE_URL jika tidak --dry-run).",
    )

    eval_parser = subparsers.add_parser(
        "eval",
        help="Menjalankan set uji 50 pertanyaan dan menyimpan metrik ke CSV (F-09).",
    )
    eval_parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/eval_results/eval_latest.csv"),
        help="Lokasi file CSV output hasil evaluasi.",
    )
    eval_parser.add_argument(
        "--include-unverified",
        action="store_true",
        help="Ikut evaluasi pertanyaan yang pasal targetnya masih menunggu verifikasi PDF.",
    )
    return parser


def _cmd_eval_check(root: Path) -> int:
    manifest = root / "data" / "corpus_manifest.json"
    eval_file = root / "data" / "eval_questions.json"
    summary = audit_r0_assets(manifest, eval_file, root)
    print(
        f"Korpus: {summary.total_documents} dokumen "
        f"(PDF tersedia: {summary.available_pdfs}, koreksi teks: {summary.available_corrected_txt})"
    )
    print(
        f"Set uji: {summary.total_eval_questions} pertanyaan "
        f"(dalam korpus: {summary.in_corpus_questions}, jebakan: {summary.trap_questions}, "
        f"menunggu verifikasi PDF: {summary.pending_pdf_verification})"
    )
    return 0


def _cmd_ingest(root: Path, doc_id: str | None, dry_run: bool, mock_embeddings: bool) -> int:
    settings = load_settings()
    manifest = root / "data" / "corpus_manifest.json"
    docs = load_corpus_manifest(manifest)

    if doc_id:
        docs = [d for d in docs if d.id == doc_id]
        if not docs:
            print(f"Error: dokumen '{doc_id}' tidak ditemukan di {manifest}", file=sys.stderr)
            return 1

    embedding_provider: EmbeddingProvider | None = None
    repository: PostgresIngestRepository | None = None

    if not dry_run:
        if not settings.database_url:
            print(
                "Error: DATABASE_URL belum diatur. Isi .env atau jalankan dengan --dry-run.",
                file=sys.stderr,
            )
            return 1
        repository = PostgresIngestRepository(settings.database_url)

        if mock_embeddings:
            embedding_provider = DeterministicMockEmbeddingProvider(
                dimension=settings.embedding_dim
            )
        else:
            if not settings.gemini_api_key:
                print(
                    "Error: GEMINI_API_KEY belum diatur. Isi .env atau gunakan "
                    "--mock-embeddings / --dry-run.",
                    file=sys.stderr,
                )
                return 1
            embedding_provider = GeminiEmbeddingProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_embedding_model,
                dimension=settings.embedding_dim,
            )

    processed = 0
    skipped = 0
    for doc in docs:
        pdf_path = root / doc.local_pdf
        corrected_path = root / "data" / "corrected_txt" / f"{doc.id}.txt"
        if not pdf_path.exists() and not corrected_path.exists():
            skipped += 1
            continue

        report = ingest_single_document(
            doc=doc,
            workspace_root=root,
            embedding_provider=embedding_provider,
            repository=repository,
            min_chars_for_text=settings.ocr_min_chars_per_page,
            ocr_lang=settings.ocr_language,
            max_chars_per_chunk=settings.max_chars_per_chunk,
            dry_run=dry_run,
        )
        processed += 1
        print(
            f"[OK] {report.document_id}: {report.total_pages} hal "
            f"(OCR: {report.ocr_pages}, koreksi: {report.corrected_pages}) -> "
            f"{report.chunks_count} potongan | persisted={report.persisted}"
        )

    print(f"Selesai. Diproses: {processed}, belum ada berkas lokal: {skipped}.")
    return 0


def _cmd_eval(root: Path, output_path: Path, include_unverified: bool) -> int:
    settings = load_settings()
    if not settings.database_url or not settings.gemini_api_key:
        print(
            "Error: DATABASE_URL dan GEMINI_API_KEY wajib diatur untuk evaluasi live.",
            file=sys.stderr,
        )
        return 1

    eval_file = root / "data" / "eval_questions.json"
    questions = load_eval_questions(eval_file)
    embedder = GeminiEmbeddingProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_embedding_model,
        dimension=settings.embedding_dim,
    )
    repo = PostgresHybridSearchRepository(settings.database_url)
    retriever = HybridRetriever(
        embedding_provider=embedder,
        repository=repo,
        similarity_threshold=settings.similarity_threshold,
    )
    summary = evaluate_retrieval(
        questions=questions,
        retriever=retriever,
        include_unverified=include_unverified,
    )
    target_csv = output_path if output_path.is_absolute() else (root / output_path)
    saved = write_eval_csv(summary, target_csv)
    print(
        f"Evaluasi selesai: hit@5={summary.hit_at_5_rate}% "
        f"({summary.hit_at_5_count}/{summary.evaluated_in_corpus}), "
        f"penolakan jebakan={summary.trap_rejection_rate}% "
        f"({summary.trap_rejected_count}/{summary.trap_total}), "
        f"median={summary.median_latency_ms}ms"
    )
    print(f"Hasil CSV disimpan ke: {saved}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.command == "eval-check":
        return _cmd_eval_check(root)
    if args.command == "eval":
        return _cmd_eval(
            root=root,
            output_path=args.output,
            include_unverified=args.include_unverified,
        )
    if args.command == "ingest":
        return _cmd_ingest(
            root=root,
            doc_id=args.doc_id,
            dry_run=args.dry_run,
            mock_embeddings=args.mock_embeddings,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
