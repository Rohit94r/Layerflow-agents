"""Runtime configuration. Every value can be set from the environment or `.env` (see `.env.example`)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_content_root() -> Path:
    env = os.environ.get("CONTENT_ROOT")
    if env:
        return Path(env)
    # apps/api/app/core/config.py -> repository root (the folder holding config/catalog/agents.json)
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config" / "catalog").is_dir():
            return parent
    return here.parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../../.env"), extra="ignore", case_sensitive=False)

    # Core
    app_env: str = "development"
    app_secret_key: str = "dev-insecure-secret-change-me-0000000000"
    app_base_url: str = "http://localhost:3000"
    platform_name: str = "LayerFlow"  # shown in emails and as the home workspace's name
    tenant_default: str = "main"  # slug of the platform's home workspace (created by `python -m app.cli bootstrap`)
    log_level: str = "info"
    content_root: Path = Field(default_factory=_default_content_root)

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/dev.db"
    db_echo: bool = False

    # Model
    model_provider: str = "ollama"  # ollama | openai_compat | mock
    ollama_base_url: str = "http://localhost:11434"
    model_writer: str = "qwen2.5:7b-instruct"
    model_fast: str = "qwen2.5:3b-instruct"
    model_embed: str = "nomic-embed-text"
    # Optional vision model (e.g. "moondream", "llava") for image alt text; empty = alt text from captions/context.
    model_vision: str = ""
    model_timeout_s: int = 600
    model_concurrency: int = 1
    model_num_ctx: int = 8192
    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""

    # Fetching (scrapers, site audits, lead research). Polite by default: robots.txt, per-domain rate limit, cache.
    fetch_user_agent: str = "LayerFlowBot/1.0 (+https://layerflow.ai/bot)"
    fetch_max_per_domain: int = 1
    fetch_global_concurrency: int = 4
    fetch_timeout_s: float = 15.0
    fetch_max_bytes: int = 3 * 1024 * 1024
    fetch_cache_dir: Path = Path("./data/cache")
    fetch_cache_days: int = 7
    fetch_min_interval_s: float = 1.0

    artifacts_dir: Path = Path("./data/artifacts")  # disk-usage probe and exported files

    # Platform connections (client websites). Outbound calls refuse private/loopback addresses unless this is
    # on, e.g. to reach a Next.js dev server on localhost. Keep it off on shared hosts.
    connections_allow_private: bool = False
    # Self-service sign-up (POST /auth/register). Off by default: the operator invites workspaces instead.
    allow_signup: bool = False
    public_api_rate_per_min: int = 120
    public_chat_rate_per_min: int = 20

    # Lead Room outreach: hard per-workspace daily cap on emails, whatever a workflow asks for (protects the
    # client's sending domain). Every email carries an unsubscribe link served from PUBLIC_API_URL.
    outreach_daily_cap: int = 200
    public_api_url: str = ""  # e.g. https://agents.example.com ; defaults to APP_BASE_URL

    # Channels
    linkedin_api_version: str = "202606"
    token_encryption_key: str = ""  # Fernet key for stored connection secrets; derived from APP_SECRET_KEY if empty

    # Auth
    # Local-only escape hatch: when true, every request runs as the first active user and
    # CSRF/rate-limit/session checks are skipped. Never enable on a shared or public host.
    disable_auth: bool = False
    admin_email: str = ""
    admin_password: str = ""
    # "Continue with Google" (OAuth 2.0 authorization-code flow). Leave empty to hide the button.
    # Authorized redirect URI to register in Google Cloud Console: <APP_BASE_URL>/api/v1/auth/google/callback
    google_client_id: str = ""
    google_client_secret: str = ""
    session_days: int = 7
    cookie_secure: bool | None = None
    login_attempts_per_15min: int = 5
    rate_limit_mutations_per_min: int = 60
    rate_limit_reads_per_min: int = 600

    # Worker
    worker_poll_interval_s: float = 2.0
    worker_visibility_timeout_s: int = 600
    worker_heartbeat_s: int = 20
    scheduler_tick_s: int = 60
    io_concurrency: int = 2

    # Ops
    backup_dir: Path = Path("./data/backups")
    alert_webhook_url: str = ""
    disk_alert_pct: float = 85.0

    @model_validator(mode="after")
    def _check(self) -> Settings:
        if self.is_production and (
            len(self.app_secret_key) < 32 or self.app_secret_key.startswith("dev-insecure")
        ):
            raise ValueError("APP_SECRET_KEY must be set to 32+ random characters in production")
        if self.disable_auth and self.is_production:
            raise ValueError("DISABLE_AUTH=true is only allowed outside production")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_production and self.app_base_url.startswith("https://")

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id.strip() and self.google_client_secret.strip())

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.app_base_url.rstrip('/')}/api/v1/auth/google/callback"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def config_dir(self) -> Path:
        return self.content_root / "config"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
