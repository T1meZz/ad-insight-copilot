"""Application configuration, loaded from environment variables / .env.

API keys live only here (server side). They are never returned by any API,
written to the database, or logged.
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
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
    app_version: str = "0.3.0"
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

    # Uploads. The public demo lowers these: it has little memory and takes files from strangers.
    upload_max_mb: int = 20
    upload_max_rows: int = 100_000
    upload_max_campaigns: int | None = None
    upload_max_span_days: int | None = None
    upload_excel: bool = True

    # Public demo (deploy/Dockerfile). Every visitor gets a private, temporary copy of the seeded database.
    public_demo: bool = False
    demo_template_db: Path | None = None
    demo_sandbox_dir: Path = Path("/tmp/adinsight-demo")
    demo_max_visitors: int = 30
    demo_idle_minutes: int = 60
    frontend_dist: Path | None = None         # serve the built frontend from this process

    @model_validator(mode="after")
    def _safe_public_demo(self) -> "Settings":
        if self.public_demo:
            if self.llm_provider != "mock" or self.llm_api_key:
                raise ValueError("PUBLIC_DEMO allows only LLM_PROVIDER=mock and no API key: visitors would spend your quota.")
            if not self.demo_template_db or not self.demo_template_db.exists():
                raise ValueError("PUBLIC_DEMO needs DEMO_TEMPLATE_DB. Create it with scripts/seed_public_demo.py.")
            self.sync_scheduler_enabled = False
            self.cors_origins = []
            self.upload_max_mb = min(self.upload_max_mb, 2)
            self.upload_max_rows = min(self.upload_max_rows, 20_000)
            self.upload_max_campaigns, self.upload_max_span_days = 50, 800
            self.upload_excel = False             # a small workbook can unpack to gigabytes
        return self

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
