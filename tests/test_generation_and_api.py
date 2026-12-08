"""Unit tests untuk validasi kutipan, fallback Groq, rewrite query, dan endpoint FastAPI."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from pydantic import ValidationError

from tanyapasal.api.app import ChatRequest, create_app
from tanyapasal.api.rate_limit import IpRateLimiter
from tanyapasal.config import Settings
from tanyapasal.generation.llm import FallbackLLMProvider, LLMQuotaError
from tanyapasal.generation.prompts import ChatTurn, rewrite_followup_query
from tanyapasal.generation.service import TanyaPasalService
from tanyapasal.generation.validator import validate_and_sanitize_citations
from tanyapasal.ingest.embeddings import DeterministicMockEmbeddingProvider
from tanyapasal.ingest.models import DocumentMeta, PasalChunk
from tanyapasal.retrieval.models import RetrievedChunk
from tanyapasal.retrieval.searcher import HybridRetriever, InMemoryHybridSearchRepository


class _QuotaExceededLLM:
    provider_name = "gemini"

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        raise LLMQuotaError("Kuota habis")

    def stream(
        self, system_prompt: str, user_prompt: str, temperature: float = 0.1
    ) -> Iterator[str]:
        raise LLMQuotaError("Kuota habis")
        yield ""


class _StubLLM:
    def __init__(self, provider_name: str, reply: str) -> None:
        self.provider_name = provider_name
        self.reply = reply
        self.calls = 0

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        self.calls += 1
        return self.reply

    def stream(
        self, system_prompt: str, user_prompt: str, temperature: float = 0.1
    ) -> Iterator[str]:
        self.calls += 1
        for part in self.reply.split(" "):
            yield part + " "


def _get_route(app: object, path: str, method: str) -> APIRoute:
    for route in app.routes:  # type: ignore[attr-defined]
        if isinstance(route, APIRoute) and route.path == path and method in route.methods:
            return route
    raise AssertionError(f"Route {method} {path} tidak ditemukan.")


def test_validate_and_sanitize_citations_removes_fictitious_tags() -> None:
    chunks = [
        RetrievedChunk(
            chunk_key="k1",
            document_id="PP-31-2021",
            doc_code="PP No. 31 Tahun 2021",
            doc_judul="Pelayaran",
            doc_tahun=2021,
            doc_topik="Kepelabuhanan",
            status_peraturan="berlaku",
            pasal="Pasal 14",
            page_number=9,
            content="[PP No. 31 Tahun 2021 · Pasal 14]\nBatas waktu 30 hari kalender.",
        ),
        RetrievedChunk(
            chunk_key="k2",
            document_id="PP-15-2016",
            doc_code="PP No. 15 Tahun 2016",
            doc_judul="Tarif PNBP",
            doc_tahun=2016,
            doc_topik="Tarif PNBP",
            status_peraturan="berlaku",
            pasal="Lampiran I",
            page_number=24,
            content="[PP No. 15 Tahun 2016 · Lampiran I]\nTarif Rp 85 per GT.",
        ),
    ]

    result = validate_and_sanitize_citations(
        "Izin diajukan paling lambat 30 hari [1], sedangkan tarifnya Rp 85 [2] dan denda [99].",
        chunks,
    )

    assert "[99]" not in result.sanitized_answer
    assert "[1]" in result.sanitized_answer
    assert "[2]" in result.sanitized_answer
    assert result.removed_hallucinated_indices == [99]
    assert len(result.citations) == 2
    assert result.citations[0].needs_update_warning is False
    assert result.citations[1].needs_update_warning is True


def test_fallback_llm_and_followup_rewrite() -> None:
    stub_groq = _StubLLM("groq", "Jawaban cadangan [1].")
    provider = FallbackLLMProvider(primary=_QuotaExceededLLM(), fallback=stub_groq)

    text = provider.generate("sys", "usr")
    assert text == "Jawaban cadangan [1]."
    assert provider.provider_name == "groq"

    rewritten = rewrite_followup_query(
        "Kalau dokumen syaratnya apa?",
        history=[ChatTurn(role="user", content="Batas waktu perpanjangan izin TUKS")],
        llm=None,
    )
    assert "Batas waktu perpanjangan izin TUKS" in rewritten


def test_ip_rate_limiter_and_request_validation() -> None:
    limiter = IpRateLimiter(max_requests_per_minute=3)
    assert limiter.allow("203.0.113.10", now=100.0) is True
    assert limiter.allow("203.0.113.10", now=105.0) is True
    assert limiter.allow("203.0.113.10", now=110.0) is True
    assert limiter.allow("203.0.113.10", now=115.0) is False
    # Setelah lewat jendela 60 detik, permintaan diizinkan kembali
    assert limiter.allow("203.0.113.10", now=161.0) is True

    with pytest.raises(ValidationError):
        ChatRequest(question="a")


def test_service_and_fastapi_routes() -> None:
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
        )
    ]
    chunks = [
        PasalChunk(
            document_id="PP-31-2021",
            chunk_key="pp-31-2021-pasal-14-p9",
            pasal="Pasal 14",
            page_number=9,
            content=(
                "[PP No. 31 Tahun 2021 · Pasal 14]\n"
                "Permohonan perpanjangan izin TUKS wajib diajukan paling lambat 30 hari kalender."
            ),
        )
    ]
    embedder = DeterministicMockEmbeddingProvider(dimension=64)
    repo = InMemoryHybridSearchRepository(
        docs, chunks, embedder.embed_documents([c.content for c in chunks])
    )
    retriever = HybridRetriever(embedder, repo, similarity_threshold=0.65)
    stub_llm = _StubLLM(
        "gemini",
        "Permohonan perpanjangan izin TUKS paling lambat 30 hari kalender [1][42].",
    )
    service = TanyaPasalService(retriever=retriever, llm=stub_llm)

    app = create_app(
        service=service,
        search_repository=repo,
        settings=Settings(rate_limit_per_minute=3),
    )

    health_route = _get_route(app, "/api/health", "GET")
    assert health_route.endpoint()["rag_configured"] is True

    docs_route = _get_route(app, "/api/documents", "GET")
    docs_res = docs_route.endpoint()
    assert docs_res.total_documents == 1

    # Cek proteksi path traversal / ID tidak valid pada endpoint PDF
    pdf_route = _get_route(app, "/api/documents/{doc_id}/pdf", "GET")
    with pytest.raises(HTTPException) as bad_pdf_exc:
        pdf_route.endpoint("../secret")
    assert bad_pdf_exc.value.status_code == 400
    with pytest.raises(HTTPException) as missing_pdf_exc:
        pdf_route.endpoint("PP-31-2021")
    assert missing_pdf_exc.value.status_code == 404

    chat_route = _get_route(app, "/api/chat", "POST")
    # 1. Pertanyaan valid -> LLM dipanggil & kutipan [42] fiktif dibuang
    ok_res = chat_route.endpoint(ChatRequest(question="Apa isi Pasal 14 PP 31/2021?"))
    assert ok_res.found is True
    assert "[42]" not in ok_res.answer
    assert ok_res.removed_hallucinated_citations == [42]
    assert len(ok_res.citations) == 1
    assert "bukan nasihat hukum" in ok_res.disclaimer.lower()
    calls_after_ok = stub_llm.calls

    # 2. Pertanyaan jebakan -> berhenti di "tidak ditemukan" TANPA memanggil LLM
    trap_res = chat_route.endpoint(ChatRequest(question="Berapa tarif pajak PBB rumah?"))
    assert trap_res.found is False
    assert stub_llm.calls == calls_after_ok

    # 3. Streaming SSE endpoint -> cek StreamingResponse & event stream dari service
    stream_route = _get_route(app, "/api/chat/stream", "POST")
    streaming_resp = stream_route.endpoint(ChatRequest(question="Pasal 14 PP 31/2021"))
    assert streaming_resp.media_type == "text/event-stream"
    events = list(service.stream_events(question="Pasal 14 PP 31/2021"))
    event_names = [e["event"] for e in events]
    assert "status" in event_names
    assert "token" in event_names
    assert event_names[-1] == "done"

    # 4. Dependency rate limiter pada route mengembalikan 429 saat kuota menit habis
    rate_dep = chat_route.dependant.dependencies[0].call
    assert rate_dep is not None
    fake_req = SimpleNamespace(client=SimpleNamespace(host="198.51.100.7"))
    for _ in range(3):
        rate_dep(fake_req)
    with pytest.raises(HTTPException) as exc_info:
        rate_dep(fake_req)
    assert exc_info.value.status_code == 429


def test_unconfigured_app_fails_closed_with_503() -> None:
    app = create_app(settings=Settings(DATABASE_URL=None, GEMINI_API_KEY=None))
    health_route = _get_route(app, "/api/health", "GET")
    assert health_route.endpoint()["rag_configured"] is False

    chat_route = _get_route(app, "/api/chat", "POST")
    with pytest.raises(HTTPException) as exc_info:
        chat_route.endpoint(ChatRequest(question="Apa isi Pasal 14?"))
    assert exc_info.value.status_code == 503
