"""Adapter embedding (Gemini Embedding + Mock deterministik untuk test offline)."""

from __future__ import annotations

import hashlib
import math
from typing import Protocol


class EmbeddingQuotaError(RuntimeError):
    """Dilempar saat kuota penyedia embedding gratis habis (HTTP 429 / RESOURCE_EXHAUSTED)."""


class EmbeddingProvider(Protocol):
    """Kontrak seragam agar ganti penyedia embedding cukup lewat konfigurasi."""

    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Menghasilkan vektor embedding untuk batch potongan teks dokumen."""

    def embed_query(self, text: str) -> list[float]:
        """Menghasilkan vektor embedding untuk kueri pengguna."""


class DeterministicMockEmbeddingProvider:
    """Provider embedding deterministik tanpa jaringan untuk unit test & dry-run."""

    def __init__(self, dimension: int = 768) -> None:
        self.dimension = dimension

    def _hash_to_vector(self, text: str) -> list[float]:
        values: list[float] = []
        seed = text.encode("utf-8")
        counter = 0
        while len(values) < self.dimension:
            digest = hashlib.sha256(seed + counter.to_bytes(4, "big")).digest()
            for idx in range(0, len(digest), 4):
                if len(values) >= self.dimension:
                    break
                raw_int = int.from_bytes(digest[idx : idx + 4], "big", signed=False)
                values.append((raw_int / 0xFFFFFFFF) * 2.0 - 1.0)
            counter += 1

        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._hash_to_vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._hash_to_vector(text)


class LocalEmbeddingProvider:
    """Embedding lokal via sentence-transformers, tanpa kuota API."""

    def __init__(
        self,
        model_name: str = "intfloat/multilingual-e5-base",
        dimension: int = 768,
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)
        self.dimension = dimension

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prefixed = [f"passage: {t}" for t in texts]
        vectors = self._model.encode(prefixed, normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        vector = self._model.encode(f"query: {text}", normalize_embeddings=True)
        return vector.tolist()


class GeminiEmbeddingProvider:
    """Implementasi embedding memakai Gemini API (paket gratis)."""

    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-004",
        dimension: int = 768,
        batch_size: int = 32,
    ) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY wajib diisi untuk GeminiEmbeddingProvider.")
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model
        self.dimension = dimension
        self._batch_size = batch_size

    def _call_embed(
        self, contents: list[str], task_type: str, max_retries: int = 3
    ) -> list[list[float]]:
        import time

        from google.genai import types

        for attempt in range(max_retries + 1):
            try:
                response = self._client.models.embed_content(
                    model=self._model,
                    contents=contents,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=self.dimension,
                    ),
                )
                return [list(item.values) for item in response.embeddings]
            except Exception as exc:
                message = str(exc).lower()
                is_quota = (
                    "429" in message or "resource_exhausted" in message or "quota" in message
                )
                if not is_quota:
                    raise
                if attempt < max_retries:
                    time.sleep(65)
                    continue
                raise EmbeddingQuotaError(
                    "Kuota gratis Gemini Embedding habis sementara. Coba lagi nanti atau "
                    "jalankan dengan --mock-embeddings untuk pengujian lokal."
                ) from exc

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        import time

        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            if start > 0:
                time.sleep(0.7)
            vectors.extend(self._call_embed(batch, task_type="RETRIEVAL_DOCUMENT"))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._call_embed([text], task_type="RETRIEVAL_QUERY")[0]


def create_embedding_provider(settings: object) -> "EmbeddingProvider":
    """Factory: pilih provider embedding berdasarkan EMBEDDING_PROVIDER di settings."""
    provider = getattr(settings, "embedding_provider", "gemini")
    dimension = getattr(settings, "embedding_dim", 768)

    if provider == "local":
        return LocalEmbeddingProvider(dimension=dimension)

    api_key = getattr(settings, "gemini_api_key", None)
    if not api_key:
        raise ValueError("GEMINI_API_KEY wajib diisi untuk EMBEDDING_PROVIDER=gemini.")
    return GeminiEmbeddingProvider(
        api_key=api_key,
        model=getattr(settings, "gemini_embedding_model", "text-embedding-004"),
        dimension=dimension,
    )
