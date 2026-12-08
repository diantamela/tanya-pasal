"""Repositori PostgreSQL + pgvector untuk penyimpanan dokumen dan potongan pasal idempoten."""

from __future__ import annotations

import json
from typing import Protocol

from tanyapasal.ingest.models import DocumentMeta, PasalChunk


class IngestRepository(Protocol):
    """Kontrak penyimpanan hasil ingest korpus."""

    def upsert_document_chunks(
        self,
        doc: DocumentMeta,
        file_hash: str,
        total_pages: int,
        chunks: list[PasalChunk],
        embeddings: list[list[float]],
    ) -> int:
        """Menyimpan dokumen dan potongan secara idempoten tanpa duplikat."""


class PostgresIngestRepository:
    """Implementasi repositori menggunakan psycopg3 dan pgvector."""

    def __init__(self, database_url: str) -> None:
        if not database_url:
            raise ValueError("DATABASE_URL wajib diisi untuk PostgresIngestRepository.")
        self._database_url = database_url

    def upsert_document_chunks(
        self,
        doc: DocumentMeta,
        file_hash: str,
        total_pages: int,
        chunks: list[PasalChunk],
        embeddings: list[list[float]],
    ) -> int:
        if len(chunks) != len(embeddings):
            raise ValueError("Jumlah chunks harus sama dengan jumlah vektor embedding.")

        import psycopg

        with psycopg.connect(self._database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.documents (
                    id, code, jenis, nomor, tahun, judul, topik,
                    sumber_url, status_peraturan, file_hash, total_pages, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    code = EXCLUDED.code,
                    jenis = EXCLUDED.jenis,
                    nomor = EXCLUDED.nomor,
                    tahun = EXCLUDED.tahun,
                    judul = EXCLUDED.judul,
                    topik = EXCLUDED.topik,
                    sumber_url = EXCLUDED.sumber_url,
                    status_peraturan = EXCLUDED.status_peraturan,
                    file_hash = EXCLUDED.file_hash,
                    total_pages = EXCLUDED.total_pages,
                    updated_at = NOW();
                """,
                (
                    doc.id,
                    doc.code,
                    doc.jenis,
                    doc.nomor,
                    doc.tahun,
                    doc.judul,
                    doc.topik,
                    doc.sumber_url,
                    doc.status_peraturan,
                    file_hash,
                    total_pages,
                ),
            )

            # Hapus potongan usang dokumen ini yang tidak lagi ada di versi terbaru
            chunk_keys = [c.chunk_key for c in chunks]
            if chunk_keys:
                cur.execute(
                    """
                    DELETE FROM public.chunks
                    WHERE document_id = %s
                      AND NOT (chunk_key = ANY(%s));
                    """,
                    (doc.id, chunk_keys),
                )
            else:
                cur.execute("DELETE FROM public.chunks WHERE document_id = %s;", (doc.id,))

            for chunk, vector in zip(chunks, embeddings, strict=True):
                vector_literal = "[" + ",".join(f"{v:.8f}" for v in vector) + "]"
                cur.execute(
                    """
                    INSERT INTO public.chunks (
                        document_id, chunk_key, bab, bagian, pasal, ayat,
                        is_penjelasan, page_number, content, embedding, metadata, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s::jsonb, NOW())
                    ON CONFLICT (chunk_key) DO UPDATE SET
                        bab = EXCLUDED.bab,
                        bagian = EXCLUDED.bagian,
                        pasal = EXCLUDED.pasal,
                        ayat = EXCLUDED.ayat,
                        is_penjelasan = EXCLUDED.is_penjelasan,
                        page_number = EXCLUDED.page_number,
                        content = EXCLUDED.content,
                        embedding = EXCLUDED.embedding,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW();
                    """,
                    (
                        chunk.document_id,
                        chunk.chunk_key,
                        chunk.bab,
                        chunk.bagian,
                        chunk.pasal,
                        chunk.ayat,
                        chunk.is_penjelasan,
                        chunk.page_number,
                        chunk.content,
                        vector_literal,
                        json.dumps(chunk.metadata, ensure_ascii=False),
                    ),
                )

            conn.commit()
        return len(chunks)
