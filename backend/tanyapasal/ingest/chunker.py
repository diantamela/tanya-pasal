"""Pure chunking engine untuk memecah dokumen peraturan per Pasal, Ayat, dan Penjelasan."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from tanyapasal.ingest.models import DocumentMeta, PageText, PasalChunk

_BAB_RE = re.compile(r"^\s*(BAB\s+[IVXLCDM]+(?:\s+[^\n]+)?)\s*$", re.MULTILINE)
_BAGIAN_RE = re.compile(
    r"^\s*((?:Bagian|Paragraf)\s+(?:Ke\w+|[IVXLCDM]+|\d+)(?:\s*[-—:]\s*[^\n]+)?)\s*$",
    re.MULTILINE,
)
_PENJELASAN_RE = re.compile(r"^\s*PENJELASAN(?:\s+ATAS)?\b", re.IGNORECASE | re.MULTILINE)
_LAMPIRAN_RE = re.compile(
    r"^\s*(LAMPIRAN(?:\s+[IVXLCDM\d]+)?(?:\s*[^\n]*)?)\s*$",
    re.MULTILINE,
)
# Mendukung "Pasal 14", "Pasal 12A", serta angka Romawi "Pasal I"/"Pasal II" (perubahan).
_PASAL_HEADER_RE = re.compile(
    r"(?m)^\s*(Pasal\s+(?:\d+[A-Z]?|[IVXLCDM]+))\s*(?:\n|$)"
)
_AYAT_RE = re.compile(r"(?m)^\s*(\(\d+\))\s+")


@dataclass
class _SectionBlock:
    bab: str | None
    bagian: str | None
    pasal: str | None
    is_penjelasan: bool
    page_number: int
    body: str


def normalize_whitespace(text: str) -> str:
    """Merapikan spasi berlebih dan jeda baris tanpa menghilangkan struktur ayat."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    compact = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", compact).strip()


def make_chunk_key(
    document_id: str,
    pasal: str | None,
    ayat: str | None,
    is_penjelasan: bool,
    page_number: int,
    occurrence: int,
) -> str:
    """Membuat kunci unik deterministik agar proses ingest idempoten."""
    raw = (
        f"{document_id}|{int(is_penjelasan)}|{pasal or 'NONE'}|"
        f"{ayat or 'FULL'}|{page_number}|{occurrence}"
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    pasal_slug = re.sub(r"[^A-Za-z0-9]+", "-", (pasal or "lampiran")).strip("-").lower()
    return f"{document_id.lower()}-{pasal_slug}-p{page_number}-{digest}"


def _split_pasal_by_ayat(
    doc: DocumentMeta,
    block: _SectionBlock,
    max_chars: int,
    occurrence_counter: dict[tuple[str | None, str | None, bool, int], int],
) -> list[PasalChunk]:
    """Memecah blok pasal panjang per ayat dengan mempertahankan konteks kepala pasal."""
    clean_body = normalize_whitespace(block.body)
    if not clean_body:
        return []

    header_prefix = f"[{doc.code}"
    if block.is_penjelasan:
        header_prefix += " · Penjelasan"
    if block.pasal:
        header_prefix += f" · {block.pasal}"
    header_prefix += "]\n"

    def _next_occurrence(ayat_label: str | None) -> int:
        key = (block.pasal, ayat_label, block.is_penjelasan, block.page_number)
        count = occurrence_counter.get(key, 0) + 1
        occurrence_counter[key] = count
        return count

    if len(clean_body) <= max_chars:
        occ = _next_occurrence(None)
        return [
            PasalChunk(
                document_id=doc.id,
                chunk_key=make_chunk_key(
                    doc.id, block.pasal, None, block.is_penjelasan, block.page_number, occ
                ),
                bab=block.bab,
                bagian=block.bagian,
                pasal=block.pasal,
                ayat=None,
                is_penjelasan=block.is_penjelasan,
                page_number=block.page_number,
                content=f"{header_prefix}{clean_body}",
                metadata={
                    "jenis": doc.jenis,
                    "nomor": doc.nomor,
                    "tahun": doc.tahun,
                    "judul": doc.judul,
                    "topik": doc.topik,
                    "status_peraturan": doc.status_peraturan,
                },
            )
        ]

    ayat_matches = list(_AYAT_RE.finditer(clean_body))
    if not ayat_matches:
        return _split_long_plain_text(
            doc=doc,
            block=block,
            clean_body=clean_body,
            header_prefix=header_prefix,
            max_chars=max_chars,
            next_occurrence=_next_occurrence,
        )

    chunks: list[PasalChunk] = []
    preamble = clean_body[: ayat_matches[0].start()].strip()

    for idx, match in enumerate(ayat_matches):
        ayat_label = f"Ayat {match.group(1)}"
        end = ayat_matches[idx + 1].start() if idx + 1 < len(ayat_matches) else len(clean_body)
        ayat_body = clean_body[match.start() : end].strip()
        if preamble and idx == 0:
            ayat_body = f"{preamble}\n{ayat_body}"

        if len(ayat_body) > max_chars:
            sub_chunks = _split_long_plain_text(
                doc=doc,
                block=block,
                clean_body=ayat_body,
                header_prefix=f"[{doc.code} · {block.pasal or 'Bagian'} · {ayat_label}]\n",
                max_chars=max_chars,
                next_occurrence=lambda a=ayat_label: _next_occurrence(a),
                ayat_label=ayat_label,
            )
            chunks.extend(sub_chunks)
            continue

        occ = _next_occurrence(ayat_label)
        penjelasan_tag = " · Penjelasan" if block.is_penjelasan else ""
        ayat_prefix = f"[{doc.code}{penjelasan_tag} · {block.pasal or 'Pasal'} {ayat_label}]\n"
        chunks.append(
            PasalChunk(
                document_id=doc.id,
                chunk_key=make_chunk_key(
                    doc.id, block.pasal, ayat_label, block.is_penjelasan, block.page_number, occ
                ),
                bab=block.bab,
                bagian=block.bagian,
                pasal=block.pasal,
                ayat=ayat_label,
                is_penjelasan=block.is_penjelasan,
                page_number=block.page_number,
                content=f"{ayat_prefix}{ayat_body}",
                metadata={
                    "jenis": doc.jenis,
                    "nomor": doc.nomor,
                    "tahun": doc.tahun,
                    "judul": doc.judul,
                    "topik": doc.topik,
                    "status_peraturan": doc.status_peraturan,
                },
            )
        )
    return chunks


def _split_long_plain_text(
    doc: DocumentMeta,
    block: _SectionBlock,
    clean_body: str,
    header_prefix: str,
    max_chars: int,
    next_occurrence: object,
    ayat_label: str | None = None,
) -> list[PasalChunk]:
    """Memecah teks non-ayat yang melebihi batas karakter pada batas paragraf/kalimat."""
    chunks: list[PasalChunk] = []
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", clean_body) if p.strip()]
    buffer = ""

    def _flush(buf: str) -> None:
        if not buf:
            return
        occ = next_occurrence(ayat_label) if callable(next_occurrence) else 1
        chunks.append(
            PasalChunk(
                document_id=doc.id,
                chunk_key=make_chunk_key(
                    doc.id, block.pasal, ayat_label, block.is_penjelasan, block.page_number, occ
                ),
                bab=block.bab,
                bagian=block.bagian,
                pasal=block.pasal,
                ayat=ayat_label,
                is_penjelasan=block.is_penjelasan,
                page_number=block.page_number,
                content=f"{header_prefix}{buf}",
                metadata={
                    "jenis": doc.jenis,
                    "nomor": doc.nomor,
                    "tahun": doc.tahun,
                    "judul": doc.judul,
                    "topik": doc.topik,
                    "status_peraturan": doc.status_peraturan,
                },
            )
        )

    for para in paragraphs:
        candidate = f"{buffer}\n\n{para}".strip() if buffer else para
        if len(candidate) <= max_chars:
            buffer = candidate
            continue
        if buffer:
            _flush(buffer)
        if len(para) <= max_chars:
            buffer = para
        else:
            for start in range(0, len(para), max_chars):
                _flush(para[start : start + max_chars].strip())
            buffer = ""

    _flush(buffer)
    return chunks


def chunk_document_pages(
    doc: DocumentMeta,
    pages: list[PageText],
    max_chars_per_chunk: int = 1800,
) -> list[PasalChunk]:
    """Memecah daftar halaman teks peraturan menjadi potongan Pasal/Ayat ber-metadata."""
    current_bab: str | None = None
    current_bagian: str | None = None
    in_penjelasan = False
    blocks: list[_SectionBlock] = []

    for page in pages:
        text = page.text.strip()
        if not text:
            continue

        if _PENJELASAN_RE.search(text):
            in_penjelasan = True

        bab_matches = list(_BAB_RE.finditer(text))
        bagian_matches = list(_BAGIAN_RE.finditer(text))
        pasal_matches = list(_PASAL_HEADER_RE.finditer(text))

        if not pasal_matches:
            lampiran_match = _LAMPIRAN_RE.search(text)
            if lampiran_match:
                current_bab = lampiran_match.group(1).strip()
            if bab_matches:
                current_bab = bab_matches[-1].group(1).strip()
            if bagian_matches:
                current_bagian = bagian_matches[-1].group(1).strip()

            is_lampiran = bool(current_bab and "LAMPIRAN" in current_bab.upper())
            pasal_label = "Lampiran" if is_lampiran else None
            blocks.append(
                _SectionBlock(
                    bab=current_bab,
                    bagian=current_bagian,
                    pasal=pasal_label,
                    is_penjelasan=in_penjelasan,
                    page_number=page.page_number,
                    body=text,
                )
            )
            continue

        # Teks pengantar sebelum Pasal pertama pada halaman (bila ada isi substansial)
        leading_text = text[: pasal_matches[0].start()].strip()
        if leading_text:
            for m in bab_matches:
                if m.start() < pasal_matches[0].start():
                    current_bab = m.group(1).strip()
            for m in bagian_matches:
                if m.start() < pasal_matches[0].start():
                    current_bagian = m.group(1).strip()

            # Jika blok sebelumnya ada di halaman sebelumnya tanpa penutup, tempelkan kelanjutannya
            if blocks and blocks[-1].pasal is not None and not _BAB_RE.match(leading_text):
                blocks[-1].body = f"{blocks[-1].body}\n{leading_text}".strip()

        for idx, match in enumerate(pasal_matches):
            pasal_title = re.sub(r"\s+", " ", match.group(1)).strip()
            start = match.start()
            end = pasal_matches[idx + 1].start() if idx + 1 < len(pasal_matches) else len(text)

            for m in bab_matches:
                if m.start() < start:
                    current_bab = m.group(1).strip()
            for m in bagian_matches:
                if m.start() < start:
                    current_bagian = m.group(1).strip()

            penjelasan_here = in_penjelasan
            penjelasan_match = _PENJELASAN_RE.search(text)
            if penjelasan_match and start < penjelasan_match.start():
                penjelasan_here = False

            pasal_body = text[start:end].strip()
            blocks.append(
                _SectionBlock(
                    bab=current_bab,
                    bagian=current_bagian,
                    pasal=pasal_title,
                    is_penjelasan=penjelasan_here,
                    page_number=page.page_number,
                    body=pasal_body,
                )
            )

    occurrence_counter: dict[tuple[str | None, str | None, bool, int], int] = {}
    all_chunks: list[PasalChunk] = []
    for block in blocks:
        all_chunks.extend(
            _split_pasal_by_ayat(
                doc=doc,
                block=block,
                max_chars=max_chars_per_chunk,
                occurrence_counter=occurrence_counter,
            )
        )
    return all_chunks
