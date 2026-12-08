"""Skrip evaluasi hit@5, tingkat penolakan jebakan, dan ekspor CSV (F-09)."""

from __future__ import annotations

import csv
import statistics
import time
from pathlib import Path

from pydantic import BaseModel, Field

from tanyapasal.ingest.pipeline import EvalQuestion
from tanyapasal.retrieval.models import RetrievedChunk, SearchQuery
from tanyapasal.retrieval.searcher import HybridRetriever


class QuestionEvalRow(BaseModel):
    """Hasil evaluasi satu pertanyaan uji."""

    question_id: str
    topic: str
    is_trap: bool
    expected_doc_ids: list[str]
    expected_pasal: str | None
    passed_threshold: bool
    max_vector_similarity: float
    hit_at_5: bool | None = None
    trap_rejected_correctly: bool | None = None
    top_5_refs: list[str] = Field(default_factory=list)
    latency_ms: float


class EvalSummary(BaseModel):
    """Ringkasan metrik evaluasi set uji TanyaPasal."""

    total_questions: int
    evaluated_in_corpus: int
    skipped_unverified: int
    hit_at_5_count: int
    hit_at_5_rate: float
    trap_total: int
    trap_rejected_count: int
    trap_rejection_rate: float
    median_latency_ms: float
    rows: list[QuestionEvalRow]


def _matches_expected(
    chunk: RetrievedChunk,
    expected_doc_ids: list[str],
    expected_pasal: str | None,
) -> bool:
    if expected_doc_ids and chunk.document_id not in expected_doc_ids:
        return False
    if not expected_pasal or expected_pasal == "TBD_ON_PDF":
        return True
    chunk_pasal = (chunk.pasal or "").lower()
    target = expected_pasal.lower()
    return target in chunk_pasal or chunk_pasal in target


def evaluate_retrieval(
    questions: list[EvalQuestion],
    retriever: HybridRetriever,
    include_unverified: bool = False,
    top_k: int = 5,
) -> EvalSummary:
    """Menjalankan evaluasi hit@5 dan penolakan jebakan pada daftar pertanyaan uji."""
    rows: list[QuestionEvalRow] = []
    latencies: list[float] = []

    in_corpus_evaluated = 0
    skipped_unverified = 0
    hit_count = 0
    trap_total = 0
    trap_rejected = 0

    for q in questions:
        start = time.perf_counter()
        response = retriever.retrieve(SearchQuery(query=q.question, top_k=top_k))
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        latencies.append(elapsed_ms)

        top_refs = [f"{c.document_id}:{c.pasal or 'Lampiran'}" for c in response.chunks[:top_k]]

        if q.is_trap:
            trap_total += 1
            rejected = not response.passed_threshold
            if rejected:
                trap_rejected += 1
            rows.append(
                QuestionEvalRow(
                    question_id=q.id,
                    topic=q.topic,
                    is_trap=True,
                    expected_doc_ids=[],
                    expected_pasal=None,
                    passed_threshold=response.passed_threshold,
                    max_vector_similarity=response.max_vector_similarity,
                    hit_at_5=None,
                    trap_rejected_correctly=rejected,
                    top_5_refs=top_refs,
                    latency_ms=elapsed_ms,
                )
            )
            continue

        if q.needs_pdf_verification and not include_unverified:
            skipped_unverified += 1
            rows.append(
                QuestionEvalRow(
                    question_id=q.id,
                    topic=q.topic,
                    is_trap=False,
                    expected_doc_ids=q.expected_doc_ids,
                    expected_pasal=q.expected_pasal,
                    passed_threshold=response.passed_threshold,
                    max_vector_similarity=response.max_vector_similarity,
                    hit_at_5=None,
                    trap_rejected_correctly=None,
                    top_5_refs=top_refs,
                    latency_ms=elapsed_ms,
                )
            )
            continue

        in_corpus_evaluated += 1
        is_hit = any(
            _matches_expected(c, q.expected_doc_ids, q.expected_pasal)
            for c in response.chunks[:top_k]
        )
        if is_hit:
            hit_count += 1

        rows.append(
            QuestionEvalRow(
                question_id=q.id,
                topic=q.topic,
                is_trap=False,
                expected_doc_ids=q.expected_doc_ids,
                expected_pasal=q.expected_pasal,
                passed_threshold=response.passed_threshold,
                max_vector_similarity=response.max_vector_similarity,
                hit_at_5=is_hit,
                trap_rejected_correctly=None,
                top_5_refs=top_refs,
                latency_ms=elapsed_ms,
            )
        )

    hit_rate = round((hit_count / in_corpus_evaluated) * 100.0, 2) if in_corpus_evaluated else 0.0
    trap_rate = round((trap_rejected / trap_total) * 100.0, 2) if trap_total else 0.0
    median_ms = round(statistics.median(latencies), 2) if latencies else 0.0

    return EvalSummary(
        total_questions=len(questions),
        evaluated_in_corpus=in_corpus_evaluated,
        skipped_unverified=skipped_unverified,
        hit_at_5_count=hit_count,
        hit_at_5_rate=hit_rate,
        trap_total=trap_total,
        trap_rejected_count=trap_rejected,
        trap_rejection_rate=trap_rate,
        median_latency_ms=median_ms,
        rows=rows,
    )


def write_eval_csv(summary: EvalSummary, output_path: Path) -> Path:
    """Menyimpan detail hasil evaluasi per pertanyaan ke berkas CSV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "question_id",
        "topic",
        "is_trap",
        "expected_doc_ids",
        "expected_pasal",
        "passed_threshold",
        "max_vector_similarity",
        "hit_at_5",
        "trap_rejected_correctly",
        "top_5_refs",
        "latency_ms",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in summary.rows:
            writer.writerow(
                {
                    "question_id": row.question_id,
                    "topic": row.topic,
                    "is_trap": row.is_trap,
                    "expected_doc_ids": "|".join(row.expected_doc_ids),
                    "expected_pasal": row.expected_pasal or "",
                    "passed_threshold": row.passed_threshold,
                    "max_vector_similarity": row.max_vector_similarity,
                    "hit_at_5": "" if row.hit_at_5 is None else row.hit_at_5,
                    "trap_rejected_correctly": (
                        ""
                        if row.trap_rejected_correctly is None
                        else row.trap_rejected_correctly
                    ),
                    "top_5_refs": "|".join(row.top_5_refs),
                    "latency_ms": row.latency_ms,
                }
            )
    return output_path
