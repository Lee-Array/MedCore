from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized, environment-driven settings for MedCore."""

    model_config = SettingsConfigDict(
        env_prefix="MEDCORE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Storage backend
    storage_backend: Literal["sqlite", "postgres"] = "sqlite"
    sqlite_path: Path = Path("./data/medcore_pubmed.db")
    postgres_dsn: str = "postgresql://medcore:medcore@localhost:5432/medcore"

    # NCBI E-utilities
    ncbi_api_key: str = ""
    ncbi_email: str = "research@example.com"
    ncbi_tool: str = "MedCore"
    ncbi_timeout_seconds: float = 30.0

    # Optional LLM for medical query understanding & PICO expansion (OpenAI-compatible)
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"

    # Optional dense embedding endpoint (OpenAI /embeddings compatible)
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024

    # Optional cross-encoder reranker endpoint (Cohere / Jina / SiliconFlow compatible)
    rerank_base_url: str = ""
    rerank_api_key: str = ""
    rerank_model: str = "BAAI/bge-reranker-v2-m3"

    # Retrieval defaults
    default_recall_k: int = Field(default=60, ge=10, le=300)
    default_top_k: int = Field(default=10, ge=1, le=100)

    @property
    def has_llm(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key)

    @property
    def has_embedding(self) -> bool:
        return bool(self.embedding_base_url and self.embedding_api_key)

    @property
    def has_rerank(self) -> bool:
        return bool(self.rerank_base_url and self.rerank_api_key)


def get_settings() -> Settings:
    return Settings()
