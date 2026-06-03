"""Centralized configuration.

All paths and environment-driven settings live here. Other modules import
from `backend.config` rather than reading os.environ directly so we have a
single place to change defaults, and a single Pydantic model that documents
every knob.

Phase 1 only uses a small subset; later phases add more fields to ``Settings``
without breaking earlier code.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Load .env once, eagerly, so even non-Pydantic readers (e.g. langchain's
# OpenAI client) see the values.
load_dotenv(override=True)


# --- Paths -------------------------------------------------------------------

WORKDIR: Path = Path.cwd()
"""Project working directory. Tools, tasks, and worktrees are scoped to this."""

# Runtime artifacts (gitignored). Created lazily by the services that own them.
TASKS_DIR: Path = WORKDIR / ".tasks"
WORKTREES_DIR: Path = WORKDIR / ".worktrees"
MAILBOX_DIR: Path = WORKDIR / ".mailboxes"
TRANSCRIPT_DIR: Path = WORKDIR / ".transcripts"
TOOL_RESULTS_DIR: Path = WORKDIR / ".task_outputs" / "tool-results"
CHECKPOINT_DIR: Path = WORKDIR / ".checkpoints"
DURABLE_CRON_PATH: Path = WORKDIR / ".scheduled_tasks.json"

# Source-controlled directories
SKILLS_DIR: Path = WORKDIR / "skills"
MEMORY_DIR: Path = WORKDIR / ".memory"
MEMORY_INDEX: Path = MEMORY_DIR / "MEMORY.md"


# --- Settings ----------------------------------------------------------------


class Settings(BaseSettings):
    """Strongly-typed wrapper around environment variables.

    Reads from ``.env`` (loaded above) and process environment. Unknown env
    vars are ignored.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Model selection ---
    # Two ways to specify the model:
    #   1. MODEL_NAME = "deepseek-chat"  + MODEL_PROVIDER = "deepseek"
    #   2. MODEL_NAME = "deepseek:deepseek-chat" (provider prefix wins)
    model_name: str = Field(default="gpt-4o-mini", alias="MODEL_NAME")
    model_provider: str | None = Field(default=None, alias="MODEL_PROVIDER")

    # Optional fallback (Phase 8)
    fallback_model_name: str | None = Field(default=None, alias="FALLBACK_MODEL_NAME")
    fallback_model_provider: str | None = Field(default=None, alias="FALLBACK_MODEL_PROVIDER")

    # --- API keys & endpoints (only the relevant one is used) ---
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str | None = Field(default=None, alias="OPENAI_BASE_URL")
    deepseek_api_key: str = Field(default="", alias="DEEPSEEK_API_KEY")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")

    # --- Web search (Phase F9 — Tavily) ---
    # When set, the lead and teammate agents both gain `web_search` and
    # `fetch_url` tools backed by https://tavily.com. When empty, the
    # tools are simply not registered, so the model never sees them.
    tavily_api_key: str = Field(default="", alias="TAVILY_API_KEY")

    # --- Tracing ---
    langsmith_tracing: bool = Field(default=False, alias="LANGSMITH_TRACING")

    # --- Web server (Phase 9) ---
    host: str = Field(default="127.0.0.1", alias="HOST")
    port: int = Field(default=8000, alias="PORT")

    # --- Agent loop budgets ---
    default_max_tokens: int = 8000
    escalated_max_tokens: int = 16000
    context_compact_trigger_tokens: int = 50_000
    context_compact_keep_messages: int = 20
    persist_tool_result_threshold: int = 30_000

    # --- Cron / background polling ---
    cron_tick_seconds: float = 1.0


def _build_settings() -> Settings:
    return Settings()


settings: Settings = _build_settings()
"""Singleton settings object. Importable as ``from backend.config import settings``."""


def ensure_runtime_dirs() -> None:
    """Create gitignored runtime directories on demand.

    Called by services on first use so a fresh checkout doesn't fail.
    """
    for path in (
        TASKS_DIR,
        WORKTREES_DIR,
        MAILBOX_DIR,
        TRANSCRIPT_DIR,
        TOOL_RESULTS_DIR,
        CHECKPOINT_DIR,
        MEMORY_DIR,
        SKILLS_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


# --- Model spec resolution ---------------------------------------------------


def resolve_model_spec(name: str | None, provider: str | None) -> tuple[str, str]:
    """Split a user-provided model spec into (provider, model_name).

    Accepts:

    * ``"deepseek-chat"``, provider=``"deepseek"`` → ("deepseek", "deepseek-chat")
    * ``"deepseek:deepseek-chat"``, provider=anything → ("deepseek", "deepseek-chat")
    * ``"anthropic/claude-3.5-sonnet"`` (OpenRouter convention) with
      provider=``"openai"`` → ("openai", "anthropic/claude-3.5-sonnet")
    * provider=``None`` and no prefix → fallback to ``"openai"`` (the most
      common case for OpenAI-compatible endpoints).

    Returns ``(provider, model_name)``. Raises ``ValueError`` on empty input.
    """
    if not name:
        raise ValueError("MODEL_NAME is empty; set it in .env")
    if ":" in name:
        prefix, _, rest = name.partition(":")
        return prefix.strip(), rest.strip()
    return (provider or "openai").strip(), name.strip()


def model_identifier() -> str:
    """Return the LangChain identifier ``<provider>:<model>`` for the lead model."""
    provider, model = resolve_model_spec(settings.model_name, settings.model_provider)
    return f"{provider}:{model}"


def fallback_model_identifier() -> str | None:
    """Same as :func:`model_identifier` for the optional fallback model."""
    if not settings.fallback_model_name:
        return None
    provider, model = resolve_model_spec(
        settings.fallback_model_name, settings.fallback_model_provider
    )
    return f"{provider}:{model}"


def has_api_key_for(provider: str) -> bool:
    """Whether *some* credential exists for the chosen provider.

    DeepSeek can also work via OPENAI_API_KEY when MODEL_PROVIDER=openai with
    a custom base URL, so we accept either of the two relevant keys for that
    case.
    """
    p = provider.lower()
    if p == "openai":
        return bool(settings.openai_api_key) or bool(os.getenv("OPENAI_API_KEY"))
    if p == "deepseek":
        return bool(settings.deepseek_api_key) or bool(os.getenv("DEEPSEEK_API_KEY"))
    if p == "anthropic":
        return bool(settings.anthropic_api_key) or bool(os.getenv("ANTHROPIC_API_KEY"))
    if p in ("google_genai", "google"):
        return bool(settings.google_api_key) or bool(os.getenv("GOOGLE_API_KEY"))
    # Unknown provider: defer to LangChain's init_chat_model to surface the error.
    return True


def has_api_key() -> bool:
    """Whether the configured lead-model provider has a credential."""
    provider, _ = resolve_model_spec(settings.model_name, settings.model_provider)
    return has_api_key_for(provider)
