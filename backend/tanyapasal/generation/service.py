"""Orkestrator end-to-end RAG TanyaPasal (rewrite -> hybrid search -> LLM -> validate)."""

from __future__ import annotations

from collections.abc import Iterator

from pydantic import BaseModel, Field

from tanyapasal.generation.llm import LLMProvider, LLMQuotaError
from tanyapasal.generation.prompts import (
    DISCLAIMER_TEXT,
    ChatTurn,
    build_rag_prompts,
    rewrite_followup_query,
)
from tanyapasal.generation.validator import CitationCard, validate_and_sanitize_citations
from tanyapasal.retrieval.models import SearchQuery
from tanyapasal.retrieval.searcher import HybridRetriever

DEFAULT_SUGGESTED_KEYWORDS = [
    "Syarat perpanjangan izin TUKS",
    "Tarif PNBP jasa labuh kapal",
    "Survei batimetri kolam dermaga",
    "Kewajiban pemanduan kapal di pelabuhan",
]


class ChatResponse(BaseModel):
    """Respons terstruktur untuk endpoint /api/chat dan /api/chat/stream."""

    found: bool
    effective_query: str
    answer: str
    citations: list[CitationCard] = Field(default_factory=list)
    reasoning_steps: list[str] = Field(default_factory=list)
    suggested_keywords: list[str] = Field(default_factory=list)
    removed_hallucinated_citations: list[int] = Field(default_factory=list)
    provider_used: str | None = None
    disclaimer: str = DISCLAIMER_TEXT


class TanyaPasalService:
    """Layanan utama tanya-jawab peraturan berbasis RAG dengan aturan 'tidak ditemukan'."""

    def __init__(self, retriever: HybridRetriever, llm: LLMProvider) -> None:
        self._retriever = retriever
        self._llm = llm

    def answer(
        self,
        question: str,
        history: list[ChatTurn] | None = None,
        filter_document_ids: list[str] | None = None,
        filter_topic: str | None = None,
        top_k: int = 5,
    ) -> ChatResponse:
        history_list = history or []
        effective_query = rewrite_followup_query(question, history_list, llm=self._llm)
        search_res = self._retriever.retrieve(
            SearchQuery(
                query=effective_query,
                top_k=top_k,
                filter_document_ids=filter_document_ids,
                filter_topic=filter_topic,
            )
        )

        steps = [
            f'Mencari pasal relevan via Hybrid Search (pgvector + FTS): "{effective_query}"',
        ]

        if not search_res.passed_threshold:
            steps.append(
                f"Skor relevansi tertinggi ({search_res.max_vector_similarity:.2f}) di bawah "
                "ambang batas -> hentikan pemanggilan LLM"
            )
            return ChatResponse(
                found=False,
                effective_query=effective_query,
                answer=(
                    "Dasar hukum untuk pertanyaan ini tidak ditemukan dalam korpus peraturan "
                    "TanyaPasal (kepelabuhanan, perizinan perairan, dan tarif PNBP). "
                    "Coba gunakan kata kunci peraturan atau topik berikut:"
                ),
                reasoning_steps=steps,
                suggested_keywords=DEFAULT_SUGGESTED_KEYWORDS,
            )

        steps.append(
            f"Ditemukan {len(search_res.chunks)} potongan relevan "
            f"(skor kemiripan tertinggi {search_res.max_vector_similarity:.2f})"
        )

        system_prompt, user_prompt = build_rag_prompts(question, search_res.chunks)
        try:
            raw_answer = self._llm.generate(system_prompt, user_prompt, temperature=0.1)
        except LLMQuotaError as exc:
            return ChatResponse(
                found=False,
                effective_query=effective_query,
                answer=str(exc),
                reasoning_steps=[*steps, "Kuota penyedia LLM habis sementara"],
                suggested_keywords=DEFAULT_SUGGESTED_KEYWORDS,
            )

        validation = validate_and_sanitize_citations(raw_answer, search_res.chunks)
        steps.append(
            f"Memverifikasi {len(validation.citations)} kutipan terhadap konteks pasal"
        )
        if validation.removed_hallucinated_indices:
            steps.append(
                f"Membuang {len(validation.removed_hallucinated_indices)} kutipan fiktif "
                f"{validation.removed_hallucinated_indices}"
            )

        return ChatResponse(
            found=True,
            effective_query=effective_query,
            answer=validation.sanitized_answer,
            citations=validation.citations,
            reasoning_steps=steps,
            removed_hallucinated_citations=validation.removed_hallucinated_indices,
            provider_used=self._llm.provider_name,
        )

    def stream_events(
        self,
        question: str,
        history: list[ChatTurn] | None = None,
        filter_document_ids: list[str] | None = None,
        filter_topic: str | None = None,
        top_k: int = 5,
    ) -> Iterator[dict[str, object]]:
        """Menghasilkan event SSE terstruktur: reasoning -> token -> done."""
        history_list = history or []
        effective_query = rewrite_followup_query(question, history_list, llm=self._llm)
        search_res = self._retriever.retrieve(
            SearchQuery(
                query=effective_query,
                top_k=top_k,
                filter_document_ids=filter_document_ids,
                filter_topic=filter_topic,
            )
        )

        if not search_res.passed_threshold:
            resp = ChatResponse(
                found=False,
                effective_query=effective_query,
                answer=(
                    "Dasar hukum untuk pertanyaan ini tidak ditemukan dalam korpus peraturan "
                    "TanyaPasal (kepelabuhanan, perizinan perairan, dan tarif PNBP)."
                ),
                reasoning_steps=[
                    f'Pencarian hibrida: "{effective_query}"',
                    f"Skor tertinggi ({search_res.max_vector_similarity:.2f}) di bawah ambang",
                ],
                suggested_keywords=DEFAULT_SUGGESTED_KEYWORDS,
            )
            yield {"event": "done", "data": resp.model_dump()}
            return

        yield {
            "event": "status",
            "data": {
                "effective_query": effective_query,
                "chunks_found": len(search_res.chunks),
            },
        }

        system_prompt, user_prompt = build_rag_prompts(question, search_res.chunks)
        collected: list[str] = []
        try:
            for token in self._llm.stream(system_prompt, user_prompt, temperature=0.1):
                collected.append(token)
                yield {"event": "token", "data": {"text": token}}
        except LLMQuotaError as exc:
            err_resp = ChatResponse(
                found=False,
                effective_query=effective_query,
                answer=str(exc),
                reasoning_steps=["Kuota penyedia LLM habis sementara"],
            )
            yield {"event": "done", "data": err_resp.model_dump()}
            return

        full_text = "".join(collected)
        validation = validate_and_sanitize_citations(full_text, search_res.chunks)
        done_resp = ChatResponse(
            found=True,
            effective_query=effective_query,
            answer=validation.sanitized_answer,
            citations=validation.citations,
            reasoning_steps=[
                f'Pencarian hibrida: "{effective_query}"',
                f"Ditemukan {len(search_res.chunks)} potongan relevan",
                f"Terverifikasi {len(validation.citations)} kutipan pasal",
            ],
            removed_hallucinated_citations=validation.removed_hallucinated_indices,
            provider_used=self._llm.provider_name,
        )
        yield {"event": "done", "data": done_resp.model_dump()}
