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
    # apps/api/aentazo/core/config.py -> repository root (the folder that has prompts/ and config/)
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "prompts").is_dir() and (parent / "config").is_dir():
            return parent
    return here.parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../../.env"), extra="ignore", case_sensitive=False)

    # Core
    app_env: str = "development"
    app_secret_key: str = "dev-insecure-secret-change-me-0000000000"
    app_base_url: str = "http://localhost:3000"
    tenant_default: str = "aentazo"
    log_level: str = "info"
    content_root: Path = Field(default_factory=_default_content_root)

    # Database: Neon (serverless Postgres) in production and for local development; SQLite for offline dev/tests.
    # Paste Neon's connection string as is (postgresql://…?sslmode=require&channel_binding=require); see core/db.py.
    database_url: str = "sqlite+aiosqlite:///./aentazo.db"
    # Neon's direct (non-pooled) connection string for migrations; empty = DATABASE_URL.
    database_url_direct: str = ""
    db_pool_size: int = 10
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
    # Worker model lanes = runs executing at the same time across ALL workspaces. A run spends most of its time fetching
    # pages or waiting for its turn on the model (MODEL_MAX_INFLIGHT), so many lanes are cheap: 16 lets 10+ users each
    # start a run and see it working at once instead of "Queued".
    model_concurrency: int = 16
    # Model requests in flight at once across this process (all lanes and parallel steps share it). Match Ollama's
    # OLLAMA_NUM_PARALLEL. 0 = same as model_concurrency × agent_parallelism.
    model_max_inflight: int = 0
    # Independent model calls one agent may make at the same time (article sections, items of a batch).
    agent_parallelism: int = 2
    ollama_keep_alive: str = "30m"
    model_num_ctx: int = 8192
    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""

    # Discovery / fetching
    fetch_user_agent: str = "AentazoBot/1.0 (+https://github.com/aentazo; set FETCH_USER_AGENT to your contact URL)"
    fetch_max_per_domain: int = 1
    fetch_global_concurrency: int = 4
    # Private web search for the Web Scraper's research (SearXNG, open source, runs next to the app in Docker:
    # http://searxng:8080). Empty = DuckDuckGo where its robots.txt allows us, else Google News.
    searxng_url: str = ""
    # Optional free-to-use stock photo APIs for the image agent (empty = not used). Both licences allow commercial
    # use without attribution; the credit is still recorded.
    pexels_api_key: str = ""
    unsplash_access_key: str = ""
    fetch_timeout_s: float = 15.0
    fetch_max_bytes: int = 3 * 1024 * 1024
    fetch_cache_dir: Path = Path("./data/cache")
    fetch_cache_days: int = 7
    fetch_min_interval_s: float = 1.0

    # Files
    artifacts_dir: Path = Path("./data/artifacts")
    site_root: Path = Path("./data/site")  # workspace media (uploaded images), served at /site/<workspace>/...

    # Platform connections (client websites). Outbound calls refuse private/loopback addresses unless this is
    # on, e.g. to reach a Next.js dev server on localhost. Keep it off on shared hosts.
    connections_allow_private: bool = False
    # Scraper/fetcher: allow private/loopback targets (local dev, internal sites). Off by default.
    fetch_allow_private: bool = False
    # Self-service sign-up (POST /auth/register). Off by default: the operator invites workspaces instead.
    allow_signup: bool = False
    # Website bookings (POST /api/public/v1/site/bookings): the team is emailed each booking and the visitor gets a
    # confirmation. Empty SMTP host = bookings are still stored (Admin > bookings) but no email is sent.
    booking_notify_email: str = ""  # comma-separated; empty = the platform admin emails
    booking_smtp_host: str = ""
    booking_smtp_port: int = 587
    booking_smtp_user: str = ""
    booking_smtp_password: str = ""
    booking_smtp_from: str = ""  # sender address; empty = the SMTP user
    public_api_rate_per_min: int = 120
    public_chat_rate_per_min: int = 20

    # LinkedIn connection: API version header (the access token lives in the connection's encrypted secrets)
    linkedin_api_version: str = "202606"
    token_encryption_key: str = ""

    # Auth
    # Local-only escape hatch: when true, every request runs as the first active user and
    # CSRF/rate-limit/session checks are skipped. Never enable on a shared or public host.
    disable_auth: bool = False
    admin_email: str = ""
    # Comma-separated emails that are always platform admins (the admin console + every workspace), applied on sign-in.
    platform_admin_emails: str = "rjdhav67@gmail.com"
    # "Continue with Google" (OAuth 2.0 authorization-code flow). Leave empty to hide the button.
    # Authorized redirect URI to register in Google Cloud Console: <APP_BASE_URL>/api/v1/auth/google/callback
    google_client_id: str = ""
    google_client_secret: str = ""
    admin_password: str = ""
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
        if self.is_production and self.model_provider.lower() == "mock":
            # The mock model writes deterministic test output; it must never produce content for a real client.
            raise ValueError("MODEL_PROVIDER=mock is for tests only; use ollama or openai_compat when APP_ENV=production")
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
    def prompts_dir(self) -> Path:
        return self.content_root / "prompts"

    @property
    def config_dir(self) -> Path:
        return self.content_root / "config"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
