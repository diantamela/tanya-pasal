"""Ekstraksi teks PDF per halaman menggunakan PyMuPDF dengan fallback OCR Tesseract."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

from tanyapasal.ingest.models import PageText

_PAGE_MARKER_RE = re.compile(r"^---\s*HALAMAN\s+(\d+)\s*---\s*$", re.IGNORECASE | re.MULTILINE)


def compute_file_sha256(file_path: Path) -> str:
    """Menghitung hash SHA-256 berkas untuk deteksi perubahan korpus."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            hasher.update(block)
    return hasher.hexdigest()


def parse_corrected_text_file(txt_path: Path) -> list[PageText]:
    """Membaca teks hasil koreksi manual OCR; mendukung penanda '--- HALAMAN N ---'."""
    raw = txt_path.read_text(encoding="utf-8")
    matches = list(_PAGE_MARKER_RE.finditer(raw))
    if not matches:
        cleaned = raw.strip()
        return [PageText(page_number=1, text=cleaned, source="corrected_txt")] if cleaned else []

    pages: list[PageText] = []
    for idx, match in enumerate(matches):
        page_num = int(match.group(1))
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
        body = raw[start:end].strip()
        if body:
            pages.append(PageText(page_number=page_num, text=body, source="corrected_txt"))
    return pages


def _default_ocr_runner(png_bytes: bytes, lang: str) -> str:
    """Menjalankan OCR Tesseract pada gambar PNG halaman PDF."""
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Dependensi OCR (pytesseract/pillow) belum terpasang. "
            "Pasang dengan `pip install pytesseract pillow`."
        ) from exc

    try:
        with Image.open(BytesIO(png_bytes)) as img:
            return pytesseract.image_to_string(img, lang=lang)
    except pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError(
            "Binary Tesseract OCR tidak ditemukan di PATH. "
            f"Pasang Tesseract beserta paket bahasa '{lang}', atau simpan teks koreksi "
            "manual di folder data/corrected_txt/."
        ) from exc
    except pytesseract.TesseractError as exc:
        raise RuntimeError(
            f"Gagal menjalankan OCR Tesseract (bahasa '{lang}'): {exc}. "
            "Pastikan traineddata bahasa Indonesia ('ind') tersedia."
        ) from exc


def extract_pdf_pages(
    pdf_path: Path,
    corrected_txt_path: Path | None = None,
    min_chars_for_text: int = 80,
    ocr_lang: str = "ind",
    ocr_runner: Callable[[bytes, str], str] | None = None,
) -> list[PageText]:
    """Mengekstrak teks PDF per halaman sambil mempertahankan nomor halaman asli.

    Prioritas:
    1. File koreksi manual (`corrected_txt_path`) jika tersedia.
    2. Teks native PyMuPDF (`fitz`).
    3. Fallback OCR Tesseract per halaman bila teks halaman < `min_chars_for_text`.
    """
    if corrected_txt_path is not None and corrected_txt_path.exists():
        return parse_corrected_text_file(corrected_txt_path)

    if not pdf_path.exists():
        raise FileNotFoundError(f"File PDF tidak ditemukan: {pdf_path}")

    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF belum terpasang. Pasang dengan `pip install pymupdf`."
        ) from exc

    run_ocr = ocr_runner or _default_ocr_runner
    extracted_pages: list[PageText] = []

    with pymupdf.open(pdf_path) as doc:
        for page_index in range(len(doc)):
            page = doc[page_index]
            page_number = page_index + 1
            native_text = page.get_text("text").strip()

            if len(native_text) >= min_chars_for_text:
                extracted_pages.append(
                    PageText(page_number=page_number, text=native_text, source="pymupdf")
                )
                continue

            pixmap = page.get_pixmap(dpi=250)
            ocr_text = run_ocr(pixmap.tobytes("png"), ocr_lang).strip()
            final_text = ocr_text if len(ocr_text) >= len(native_text) else native_text
            source = "ocr" if ocr_text and len(ocr_text) >= len(native_text) else "pymupdf"
            extracted_pages.append(
                PageText(page_number=page_number, text=final_text, source=source)
            )

    return extracted_pages
