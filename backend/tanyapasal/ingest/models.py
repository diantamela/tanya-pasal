"""Model data untuk ekstraksi PDF, chunking pasal, dan pelaporan ingest."""

from typing import Literal

from pydantic import BaseModel, Field


class DocumentMeta(BaseModel):
    """Metadata dokumen peraturan dari corpus_manifest.json."""

    id: str
    code: str
    jenis: str
    nomor: str
    tahun: int
    judul: str
    topik: str
    status_peraturan: Literal["berlaku", "diubah", "dicabut"] = "berlaku"
    local_pdf: str
    jdih_query: str | None = None
    sumber_url: str | None = None
    downloaded: bool = False


class PageText(BaseModel):
    """Teks satu halaman PDF beserta sumber ekstraksinya."""

    page_number: int = Field(ge=1)
    text: str
    source: Literal["pymupdf", "ocr", "corrected_txt"]


class PasalChunk(BaseModel):
    """Satu potongan pasal/ayat/lampiran yang siap di-embed dan disimpan."""

    document_id: str
    chunk_key: str
    bab: str | None = None
    bagian: str | None = None
    pasal: str | None = None
    ayat: str | None = None
    is_penjelasan: bool = False
    page_number: int = Field(ge=1)
    content: str
    metadata: dict[str, str | int | bool] = Field(default_factory=dict)


class IngestReport(BaseModel):
    """Ringkasan hasil proses ingest satu dokumen."""

    document_id: str
    total_pages: int
    ocr_pages: int
    corrected_pages: int
    chunks_count: int
    file_hash: str
    persisted: bool
