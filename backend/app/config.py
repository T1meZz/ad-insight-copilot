"""Application configuration, loaded from environment variables / .env.

API keys live only here (server side). They are never returned by any API,
written to the database, or logged.
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AdInsight Copilot"
    app_version: str = "0.2.0"
    environment: Literal["dev", "test", "prod"] = "dev"

    # Storage
    database_url: str = Field(default=f"sqlite:///{BACKEND_DIR / 'storage' / 'adinsight.db'}")
    chroma_dir: Path = BACKEND_DIR / "storage" / "chroma"

    # CORS
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # LLM
    llm_provider: Literal["mock", "openai_compat", "anthropic"] = "mock"
    llm_model: str = "mock-template-v1"
    llm_base_url: str | None = None  # for OpenAI-compatible endpoints (DeepSeek, Qwen, Ollama...)
    llm_api_key: str | None = None
    llm_temperature: float = 0.2          # OpenAI-compatible only; current Claude models reject sampling params
    llm_timeout_s: float = 60.0
    llm_effort: str = "medium"            # Anthropic output_config.effort
    llm_refusal_fallback: bool = True     # Anthropic server-side refusal fallback (supported models only)
    llm_json_mode: bool = True            # OpenAI-compatible response_format=json_object

    # Embeddings
    # local = Chroma's default all-MiniLM-L6-v2 (ONNX, ~80 MB download on first use)
    # hash  = dependency-free hashed bag-of-words, for tests / fully offline use (lower quality)
    embedding_provider: Literal["local", "hash"] = "local"

    # V2
    connector_backoff_s: float = 0.2          # first retry delay; doubles each time
    sync_scheduler_enabled: bool = False      # opt-in: periodic read-only sync inside the API process

    @property
    def llm_is_mock(self) -> bool:
        return self.llm_provider == "mock"

    @property
    def llm_configured(self) -> bool:
        # Anthropic can also resolve credentials from the environment / `ant auth login`.
        return self.llm_is_mock or bool(self.llm_api_key) or self.llm_provider == "anthropic"


@lru_cache
def get_settings() -> Settings:
    return Settings()
