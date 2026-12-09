"""Aplikasi FastAPI TanyaPasal dengan endpoint chat, streaming SSE, dan daftar dokumen."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from tanyapasal.api.rate_limit import IpRateLimiter
from tanyapasal.config import Settings, load_settings
from tanyapasal.generation.llm import (
    FallbackLLMProvider,
    GeminiLLMProvider,
    GroqLLMProvider,
    LLMProvider,
)
from tanyapasal.generation.prompts import ChatTurn
from tanyapasal.generation.service import ChatResponse, TanyaPasalService
from tanyapasal.ingest.embeddings import create_embedding_provider
from tanyapasal.ingest.pipeline import load_corpus_manifest
from tanyapasal.retrieval.searcher import (
    HybridRetriever,
    PostgresHybridSearchRepository,
    SearchRepository,
)

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    """Schema validasi input pertanyaan pengguna pada /api/chat."""

    question: str = Field(min_length=2, max_length=1000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    filter_document_ids: list[str] | None = Field(default=None, max_length=25)
    filter_topic: str | None = Field(default=None, max_length=80)
    top_k: int = Field(default=5, ge=1, le=10)


class DocumentsResponse(BaseModel):
    """Daftar dokumen korpus beserta jumlah potongannya."""

    documents: list[dict[str, object]]
    total_documents: int


def _build_default_dependencies(
    settings: Settings,
) -> tuple[TanyaPasalService | None, SearchRepository | None]:
    """Merakit service & repository dari environment (tanpa gagal saat import)."""
    if not settings.database_url or not settings.gemini_api_key:
        return None, None

    repo = PostgresHybridSearchRepository(settings.database_url)
    embedder = create_embedding_provider(settings)
    retriever = HybridRetriever(
        embedding_provider=embedder,
        repository=repo,
        similarity_threshold=settings.similarity_threshold,
    )
    primary_llm: LLMProvider = GeminiLLMProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_llm_model,
    )
    fallback_llm: LLMProvider | None = None
    if settings.groq_api_key:
        fallback_llm = GroqLLMProvider(
            api_key=settings.groq_api_key,
            model=settings.groq_llm_model,
        )
    llm = FallbackLLMProvider(primary=primary_llm, fallback=fallback_llm)
    return TanyaPasalService(retriever=retriever, llm=llm), repo


def create_app(
    service: TanyaPasalService | None = None,
    search_repository: SearchRepository | None = None,
    settings: Settings | None = None,
    workspace_root: Path | None = None,
) -> FastAPI:
    """Membuat instance FastAPI TanyaPasal dengan dukungan dependency injection untuk test."""
    cfg = settings or load_settings()
    root_dir = (workspace_root or Path.cwd()).resolve()
    resolved_service, resolved_repo = (
        (service, search_repository)
        if service is not None or search_repository is not None
        else _build_default_dependencies(cfg)
    )
    limiter = IpRateLimiter(max_requests_per_minute=cfg.rate_limit_per_minute)
    doc_id_pattern = re.compile(r"^[A-Za-z0-9-]+$")

    app = FastAPI(
        title="TanyaPasal API",
        version="0.1.0",
        description="API RAG Regulasi Kepelabuhanan, Perizinan Perairan, dan Tarif PNBP.",
    )

    allowed_origins = [o.strip() for o in cfg.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    def _check_rate_limit(request: Request) -> None:
        client_host = request.client.host if request.client else "unknown"
        if not limiter.allow(client_host):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Terlalu banyak permintaan dari alamat Anda. Coba lagi dalam 1 menit.",
            )

    def _check_api_key(x_api_key: str | None = Header(default=None)) -> None:
        if cfg.api_key and x_api_key != cfg.api_key:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key tidak valid atau tidak disertakan.",
            )

    def _require_service() -> TanyaPasalService:
        if resolved_service is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Layanan RAG belum terkonfigurasi. Pastikan DATABASE_URL dan "
                    "GEMINI_API_KEY sudah diatur."
                ),
            )
        return resolved_service

    @app.get("/api/health")
    def health() -> dict[str, object]:
        return {
            "status": "ok",
            "rag_configured": resolved_service is not None,
        }

    @app.get("/api/documents", response_model=DocumentsResponse)
    def list_documents() -> DocumentsResponse:
        if resolved_repo is None:
            manifest_path = root_dir / "data" / "corpus_manifest.json"
            if manifest_path.exists():
                docs_meta = load_corpus_manifest(manifest_path)
                docs = [
                    {
                        "id": d.id,
                        "code": d.code,
                        "judul": d.judul,
                        "topik": d.topik,
                        "tahun": d.tahun,
                        "status_peraturan": d.status_peraturan,
                        "chunks_count": 0,
                        "pdf_available": (root_dir / d.local_pdf).exists(),
                        "updated_at": None,
                    }
                    for d in docs_meta
                ]
                return DocumentsResponse(documents=docs, total_documents=len(docs))
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Koneksi database korpus belum terkonfigurasi.",
            )
        try:
            docs = resolved_repo.list_documents_summary()
            return DocumentsResponse(documents=docs, total_documents=len(docs))
        except Exception:
            logger.exception("Gagal membaca daftar dokumen korpus")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Gagal memuat daftar dokumen peraturan.",
            ) from None

    @app.get("/api/documents/{doc_id}/pdf")
    def get_document_pdf(doc_id: str) -> FileResponse:
        if not doc_id_pattern.match(doc_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Format ID dokumen tidak valid.",
            )
        manifest_path = root_dir / "data" / "corpus_manifest.json"
        if not manifest_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Manifest korpus tidak ditemukan.",
            )
        docs_by_id = {d.id: d for d in load_corpus_manifest(manifest_path)}
        doc = docs_by_id.get(doc_id)
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dokumen tidak terdaftar dalam korpus.",
            )
        pdf_path = (root_dir / doc.local_pdf).resolve()
        pdfs_root = (root_dir / "data" / "pdfs").resolve()
        if not pdf_path.is_relative_to(pdfs_root) or not pdf_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Berkas PDF asli belum tersedia di server.",
            )
        return FileResponse(
            path=pdf_path,
            media_type="application/pdf",
            filename=f"{doc.id}.pdf",
        )

    @app.post(
        "/api/chat",
        response_model=ChatResponse,
        dependencies=[Depends(_check_rate_limit), Depends(_check_api_key)],
    )
    def chat(payload: ChatRequest) -> ChatResponse:
        rag_service = _require_service()
        try:
            return rag_service.answer(
                question=payload.question,
                history=payload.history,
                filter_document_ids=payload.filter_document_ids,
                filter_topic=payload.filter_topic,
                top_k=payload.top_k,
            )
        except Exception:
            logger.exception("Kesalahan saat memproses /api/chat")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Terjadi kesalahan internal saat memproses pertanyaan.",
            ) from None

    @app.post(
        "/api/chat/stream",
        dependencies=[Depends(_check_rate_limit), Depends(_check_api_key)],
    )
    def chat_stream(payload: ChatRequest) -> StreamingResponse:
        rag_service = _require_service()

        def _event_generator() -> Iterator[str]:
            try:
                for event in rag_service.stream_events(
                    question=payload.question,
                    history=payload.history,
                    filter_document_ids=payload.filter_document_ids,
                    filter_topic=payload.filter_topic,
                    top_k=payload.top_k,
                ):
                    event_name = event["event"]
                    event_data = json.dumps(event["data"], ensure_ascii=False)
                    yield f"event: {event_name}\ndata: {event_data}\n\n"
            except Exception:
                logger.exception("Kesalahan saat streaming /api/chat/stream")
                err_payload = json.dumps(
                    {"detail": "Terjadi kesalahan internal saat menyusun jawaban."},
                    ensure_ascii=False,
                )
                yield f"event: error\ndata: {err_payload}\n\n"

        return StreamingResponse(_event_generator(), media_type="text/event-stream")

    return app


app = create_app()
