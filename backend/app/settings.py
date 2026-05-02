"""
Settings: 12-factor env vars (secrets, environment-specific) fused with config.yaml
(behavioral knobs that should be version-controlled and editable at runtime).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# ---------- config.yaml schema (behavioral knobs) ----------


class GigConfig(BaseModel):
    title: str
    description: str
    duration: str


class NegotiationConfig(BaseModel):
    budget_ceiling: int
    min_rate: int
    opening_offer: int
    walk_away_threshold: int = 8
    max_reschedules: int = 3


class AgentConfig(BaseModel):
    tone: str
    signature: str
    sender_name: str
    company_name: str = ""


class EmailBehaviorConfig(BaseModel):
    reply_to: str
    default_subject_prefix: str = ""


class StubSlot(BaseModel):
    id: str
    start: str
    label: str | None = None


class CalendarBehaviorConfig(BaseModel):
    timezone: str = "America/Los_Angeles"
    stub_slots: list[StubSlot] = Field(default_factory=list)


class LLMConfig(BaseModel):
    model: str = "gemini-2.0-flash"
    temperature: float = 0.4
    summary_temperature: float = 0.2
    summarize_every_n_turns: int = 4
    max_recent_messages: int = 6
    max_response_tokens: int = 800


class PollingConfig(BaseModel):
    gmail_interval_seconds: int = 30
    gmail_initial_lookback_days: int = 1


class ConfidenceConfig(BaseModel):
    cancel_intent_threshold: float = 0.7


class AppConfig(BaseModel):
    """The contents of config.yaml — agent behavior."""

    gig: GigConfig
    negotiation: NegotiationConfig
    agent: AgentConfig
    email: EmailBehaviorConfig
    calendar: CalendarBehaviorConfig
    llm: LLMConfig = Field(default_factory=LLMConfig)
    polling: PollingConfig = Field(default_factory=PollingConfig)
    confidence: ConfidenceConfig = Field(default_factory=ConfidenceConfig)


# ---------- environment variables (secrets + deploy-specific) ----------


class Settings(BaseSettings):
    """Reads `.env` and process env. Never put behavioral knobs here — those go in config.yaml."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    env: Literal["local", "staging", "production"] = "local"
    log_level: str = "INFO"

    # LLM
    anthropic_api_key: str = ""

    # Outbound email
    resend_api_key: str = ""
    resend_from_email: str = "onboarding@resend.dev"
    resend_reply_to: str = "agenticemail2026@gmail.com"

    # Inbound email
    gmail_credentials_path: str = "/app/credentials.json"
    gmail_token_path: str = "/app/data/gmail_token.json"
    oauth_callback_url: str = "http://localhost:8000/oauth/callback"

    # Calendar
    calendar_mode: Literal["stub", "calcom"] = "stub"
    calcom_api_key: str = ""
    calcom_api_base: str = "https://api.cal.com/v2"
    calcom_event_type_id: str = ""

    # Storage
    database_url: str = "postgresql+asyncpg://app:app@postgres:5432/autoemail"
    database_url_sync: str = "postgresql+psycopg://app:app@postgres:5432/autoemail"
    redis_url: str = "redis://redis:6379/0"

    # Config file path
    config_yaml_path: str = "/app/config.yaml"

    # CORS
    cors_allow_origins: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


# ---------- config.yaml loader ----------

# We keep a module-level cache that can be invalidated when /api/config writes.
_app_config_cache: AppConfig | None = None


def load_app_config(path: str | None = None) -> AppConfig:
    """Load (or reload) config.yaml into a typed AppConfig."""

    global _app_config_cache
    cfg_path = Path(path or get_settings().config_yaml_path)
    with cfg_path.open("r", encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f) or {}
    _app_config_cache = AppConfig.model_validate(raw)
    return _app_config_cache


def get_app_config() -> AppConfig:
    """Return the cached AppConfig, loading on first access."""

    if _app_config_cache is None:
        return load_app_config()
    return _app_config_cache


def write_app_config(cfg: AppConfig, path: str | None = None) -> None:
    """Persist a new AppConfig to config.yaml and refresh the cache."""

    global _app_config_cache
    cfg_path = Path(path or get_settings().config_yaml_path)
    with cfg_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(cfg.model_dump(mode="json"), f, sort_keys=False, allow_unicode=True)
    _app_config_cache = cfg
