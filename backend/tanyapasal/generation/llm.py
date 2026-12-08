"""Adapter LLM terpadu (Gemini utama + Groq cadangan) untuk TanyaPasal."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Protocol

import httpx


class LLMProviderError(RuntimeError):
    """Kesalahan umum saat memanggil penyedia LLM."""


class LLMQuotaError(LLMProviderError):
    """Dilempar saat kuota gratis penyedia LLM habis (HTTP 429 / RESOURCE_EXHAUSTED)."""


class LLMProvider(Protocol):
    """Kontrak seragam untuk penyedia LLM agar ganti model cukup lewat konfigurasi."""

    provider_name: str

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> str:
        """Menghasilkan jawaban teks penuh."""

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> Iterator[str]:
        """Menghasilkan jawaban secara bertahap (streaming token/potongan teks)."""


def _is_quota_message(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "429" in msg or "resource_exhausted" in msg or "rate limit" in msg or "quota" in msg


class GeminiLLMProvider:
    """Adapter LLM utama memakai Gemini Flash (paket gratis)."""

    provider_name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY wajib diisi untuk GeminiLLMProvider.")
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> str:
        from google.genai import types

        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                ),
            )
            return (response.text or "").strip()
        except Exception as exc:
            if _is_quota_message(exc):
                raise LLMQuotaError("Kuota gratis Gemini habis sementara.") from exc
            raise LLMProviderError(f"Gagal memanggil Gemini API: {exc}") from exc

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> Iterator[str]:
        from google.genai import types

        try:
            for chunk in self._client.models.generate_content_stream(
                model=self._model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                ),
            ):
                if chunk.text:
                    yield chunk.text
        except Exception as exc:
            if _is_quota_message(exc):
                raise LLMQuotaError("Kuota gratis Gemini habis sementara.") from exc
            raise LLMProviderError(f"Gagal melakukan streaming Gemini API: {exc}") from exc


class GroqLLMProvider:
    """Adapter LLM cadangan memakai Groq OpenAI-compatible Chat Completions API."""

    provider_name = "groq"
    _ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.3-70b-versatile",
        timeout_seconds: float = 30.0,
    ) -> None:
        if not api_key:
            raise ValueError("GROQ_API_KEY wajib diisi untuk GroqLLMProvider.")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> str:
        payload = {
            "model": self._model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(self._ENDPOINT, headers=self._headers(), json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Koneksi ke Groq gagal: {exc}") from exc

        if resp.status_code == 429:
            raise LLMQuotaError("Kuota gratis Groq habis sementara (HTTP 429).")
        if resp.status_code >= 400:
            raise LLMProviderError(f"Groq API mengembalikan status {resp.status_code}.")

        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> Iterator[str]:
        payload = {
            "model": self._model,
            "temperature": temperature,
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            with (
                httpx.Client(timeout=self._timeout) as client,
                client.stream("POST", self._ENDPOINT, headers=self._headers(), json=payload) as r,
            ):
                if r.status_code == 429:
                    raise LLMQuotaError("Kuota gratis Groq habis sementara (HTTP 429).")
                if r.status_code >= 400:
                    raise LLMProviderError(f"Groq API mengembalikan status {r.status_code}.")
                for line in r.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    raw = line[6:].strip()
                    if raw == "[DONE]":
                        break
                    chunk_json = json.loads(raw)
                    delta = chunk_json["choices"][0]["delta"].get("content")
                    if delta:
                        yield delta
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Streaming Groq gagal: {exc}") from exc


class FallbackLLMProvider:
    """Mencoba LLM utama lalu otomatis pindah ke cadangan bila kuota habis."""

    def __init__(self, primary: LLMProvider, fallback: LLMProvider | None = None) -> None:
        self._primary = primary
        self._fallback = fallback
        self.last_provider_used: str = primary.provider_name

    @property
    def provider_name(self) -> str:
        return self.last_provider_used

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> str:
        try:
            self.last_provider_used = self._primary.provider_name
            return self._primary.generate(system_prompt, user_prompt, temperature=temperature)
        except LLMQuotaError as primary_exc:
            if self._fallback is None:
                raise LLMQuotaError(
                    "Kuota layanan AI gratis sedang penuh. Silakan coba beberapa saat lagi."
                ) from primary_exc
            try:
                self.last_provider_used = self._fallback.provider_name
                return self._fallback.generate(
                    system_prompt, user_prompt, temperature=temperature
                )
            except LLMQuotaError as fallback_exc:
                raise LLMQuotaError(
                    "Kuota layanan AI utama dan cadangan sedang habis sementara. "
                    "Silakan coba beberapa menit lagi."
                ) from fallback_exc

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> Iterator[str]:
        emitted_any = False
        try:
            self.last_provider_used = self._primary.provider_name
            for token in self._primary.stream(
                system_prompt, user_prompt, temperature=temperature
            ):
                emitted_any = True
                yield token
        except LLMQuotaError as primary_exc:
            if emitted_any or self._fallback is None:
                raise LLMQuotaError(
                    "Kuota layanan AI gratis sedang penuh. Silakan coba beberapa saat lagi."
                ) from primary_exc
            try:
                self.last_provider_used = self._fallback.provider_name
                yield from self._fallback.stream(
                    system_prompt, user_prompt, temperature=temperature
                )
            except LLMQuotaError as fallback_exc:
                raise LLMQuotaError(
                    "Kuota layanan AI utama dan cadangan sedang habis sementara. "
                    "Silakan coba beberapa menit lagi."
                ) from fallback_exc
