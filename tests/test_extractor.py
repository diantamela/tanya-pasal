"""Unit tests untuk ekstraksi PDF PyMuPDF, fallback OCR, dan koreksi manual."""

from pathlib import Path

import pymupdf

from tanyapasal.ingest.extractor import extract_pdf_pages, parse_corrected_text_file


def test_extract_pdf_pages_uses_pymupdf_and_ocr_fallback(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample.pdf"
    doc = pymupdf.open()

    # Halaman 1: teks native cukup panjang (>= 80 karakter)
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "Pasal 14\nPemegang perizinan berusaha TUKS wajib mengajukan permohonan perpanjangan "
        "paling lambat 30 hari kalender sebelum jangka waktu izin berakhir.",
    )

    # Halaman 2: kosong/scan (0 karakter native) -> harus memicu ocr_runner
    doc.new_page()
    doc.save(pdf_path)
    doc.close()

    ocr_calls: list[tuple[int, str]] = []

    def fake_ocr(png_bytes: bytes, lang: str) -> str:
        ocr_calls.append((len(png_bytes), lang))
        return "Pasal 15\nHasil ekstraksi OCR bahasa Indonesia dari halaman scan."

    pages = extract_pdf_pages(
        pdf_path=pdf_path,
        min_chars_for_text=80,
        ocr_lang="ind",
        ocr_runner=fake_ocr,
    )

    assert len(pages) == 2
    assert pages[0].page_number == 1
    assert pages[0].source == "pymupdf"
    assert "Pasal 14" in pages[0].text

    assert pages[1].page_number == 2
    assert pages[1].source == "ocr"
    assert "Pasal 15" in pages[1].text
    assert len(ocr_calls) == 1
    assert ocr_calls[0][0] > 0
    assert ocr_calls[0][1] == "ind"


def test_corrected_txt_overrides_pdf_and_preserves_page_numbers(tmp_path: Path) -> None:
    txt_path = tmp_path / "PP-31-2021.txt"
    txt_path.write_text(
        "--- HALAMAN 9 ---\nPasal 14\nTeks hasil koreksi manual halaman 9.\n"
        "--- HALAMAN 10 ---\nPasal 16\nTeks hasil koreksi manual halaman 10.\n",
        encoding="utf-8",
    )

    parsed = parse_corrected_text_file(txt_path)
    assert [(p.page_number, p.source) for p in parsed] == [
        (9, "corrected_txt"),
        (10, "corrected_txt"),
    ]

    extracted = extract_pdf_pages(
        pdf_path=tmp_path / "missing.pdf",
        corrected_txt_path=txt_path,
    )
    assert len(extracted) == 2
    assert "halaman 9" in extracted[0].text
