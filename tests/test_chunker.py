"""Unit tests untuk chunking peraturan Indonesia (minimal 5 format pasal)."""

from tanyapasal.ingest.chunker import chunk_document_pages
from tanyapasal.ingest.models import DocumentMeta, PageText


def _sample_doc(doc_id: str = "PP-31-2021", code: str = "PP No. 31 Tahun 2021") -> DocumentMeta:
    return DocumentMeta(
        id=doc_id,
        code=code,
        jenis="PP",
        nomor="31",
        tahun=2021,
        judul="Penyelenggaraan Bidang Pelayaran",
        topik="Kepelabuhanan",
        local_pdf=f"data/pdfs/{doc_id}.pdf",
    )


def test_chunker_standard_and_lettered_pasal_with_bab_metadata() -> None:
    """Format 1 & 2: Pasal standar (Pasal 12) dan Pasal sisipan huruf (Pasal 12A)."""
    pages = [
        PageText(
            page_number=9,
            source="pymupdf",
            text=(
                "BAB III KEPELABUHANAN\n"
                "Bagian Keempat — Terminal untuk Kepentingan Sendiri\n\n"
                "Pasal 12\n"
                "(1) Pembangunan TUKS wajib memenuhi standar keselamatan.\n\n"
                "Pasal 12A\n"
                "Pemegang izin TUKS wajib menyampaikan laporan tahunan secara elektronik."
            ),
        )
    ]
    chunks = chunk_document_pages(_sample_doc(), pages, max_chars_per_chunk=1800)

    assert len(chunks) == 2
    assert chunks[0].pasal == "Pasal 12"
    assert chunks[0].bab == "BAB III KEPELABUHANAN"
    assert chunks[0].bagian == "Bagian Keempat — Terminal untuk Kepentingan Sendiri"
    assert chunks[0].page_number == 9
    assert chunks[0].is_penjelasan is False

    assert chunks[1].pasal == "Pasal 12A"
    assert "Pasal 12A" in chunks[1].content


def test_chunker_splits_long_pasal_by_ayat() -> None:
    """Format 3: Pasal panjang dipecah per ayat dengan tetap menyertakan konteks pasal."""
    long_ayat_1 = "(1) " + ("Permohonan perpanjangan izin TUKS wajib dilengkapi laporan. " * 8)
    long_ayat_2 = "(2) " + ("Survei batimetri kolam dermaga berlaku paling lama 6 bulan. " * 8)
    pages = [
        PageText(
            page_number=14,
            source="pymupdf",
            text=f"Pasal 14\n{long_ayat_1}\n{long_ayat_2}",
        )
    ]

    chunks = chunk_document_pages(_sample_doc(), pages, max_chars_per_chunk=600)

    assert len(chunks) == 2
    assert chunks[0].pasal == "Pasal 14"
    assert chunks[0].ayat == "Ayat (1)"
    assert chunks[1].pasal == "Pasal 14"
    assert chunks[1].ayat == "Ayat (2)"
    assert "Pasal 14" in chunks[1].content
    assert chunks[0].chunk_key != chunks[1].chunk_key


def test_chunker_roman_numeral_amendment_pasal() -> None:
    """Format 4: Angka Romawi pada peraturan perubahan (Pasal I, Pasal II)."""
    pages = [
        PageText(
            page_number=3,
            source="pymupdf",
            text=(
                "Pasal I\n"
                "Beberapa ketentuan dalam Peraturan Menteri Nomor 20 Tahun 2017 diubah.\n\n"
                "Pasal II\n"
                "Peraturan Menteri ini mulai berlaku pada tanggal diundangkan."
            ),
        )
    ]
    chunks = chunk_document_pages(
        _sample_doc(doc_id="PM-52-2021", code="PM No. 52 Tahun 2021"),
        pages,
    )

    assert [c.pasal for c in chunks] == ["Pasal I", "Pasal II"]


def test_chunker_penjelasan_and_lampiran_and_idempotency() -> None:
    """Format 5 & 6: Bagian PENJELASAN ditandai terpisah + Lampiran tarif + kunci idempoten."""
    pages = [
        PageText(
            page_number=20,
            source="pymupdf",
            text="Pasal 14\nKetentuan perpanjangan izin TUKS.",
        ),
        PageText(
            page_number=35,
            source="pymupdf",
            text="PENJELASAN\nATAS\nPP NO 31 TAHUN 2021\n\nPasal 14\nCukup jelas.",
        ),
        PageText(
            page_number=40,
            source="pymupdf",
            text="LAMPIRAN I\nTarif jasa labuh kapal niaga dalam negeri: Rp 85,00 per GT.",
        ),
    ]
    doc = _sample_doc()
    first_run = chunk_document_pages(doc, pages)
    second_run = chunk_document_pages(doc, pages)

    assert len(first_run) == 3
    assert first_run[0].is_penjelasan is False
    assert first_run[1].is_penjelasan is True
    assert first_run[1].pasal == "Pasal 14"
    assert first_run[2].pasal == "Lampiran"
    assert [c.chunk_key for c in first_run] == [c.chunk_key for c in second_run]
