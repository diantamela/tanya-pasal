"""Konfigurasi aplikasi berbasis environment variables."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Pengaturan TanyaPasal yang dimuat dari environment atau file .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    groq_api_key: str | None = Field(default=None, alias="GROQ_API_KEY")

    embedding_provider: str = Field(default="gemini", alias="EMBEDDING_PROVIDER")
    gemini_embedding_model: str = Field(
        default="text-embedding-004",
        alias="GEMINI_EMBEDDING_MODEL",
    )
    embedding_dim: int = Field(default=768, alias="EMBEDDING_DIM")

    llm_primary_provider: str = Field(default="gemini", alias="LLM_PRIMARY_PROVIDER")
    gemini_llm_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_LLM_MODEL")
    llm_fallback_provider: str = Field(default="groq", alias="LLM_FALLBACK_PROVIDER")
    groq_llm_model: str = Field(default="llama-3.3-70b-versatile", alias="GROQ_LLM_MODEL")

    ocr_language: str = Field(default="ind", alias="OCR_LANGUAGE")
    ocr_min_chars_per_page: int = Field(default=80, alias="OCR_MIN_CHARS_PER_PAGE")
    max_chars_per_chunk: int = Field(default=1800, alias="MAX_CHARS_PER_CHUNK")

    similarity_threshold: float = Field(default=0.65, alias="SIMILARITY_THRESHOLD")
    rate_limit_per_minute: int = Field(default=20, alias="RATE_LIMIT_PER_MINUTE")
    api_key: str | None = Field(default=None, alias="API_KEY")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        alias="CORS_ORIGINS",
    )


def load_settings() -> Settings:
    """Memuat konfigurasi saat runtime."""
    return Settings()
