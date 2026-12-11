"""Central configuration. All secrets come from environment variables; nothing is hard-coded
for production. Missing integrations are reported as "not configured" rather than faked."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _sqlalchemy_url(url: str) -> str:
    """Hosting providers hand out postgres:// or postgresql:// URLs; the app uses the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: _env("NEXORA_ENV", "development"))
    database_url: str = field(
        default_factory=lambda: _sqlalchemy_url(_env(
            "DATABASE_URL", "postgresql+psycopg://nexora:nexora@localhost:5432/nexora"
        ))
    )
    secret_key: str = field(default_factory=lambda: _env("NEXORA_SECRET_KEY", "dev-insecure-change-me"))
    access_token_minutes: int = field(default_factory=lambda: int(_env("ACCESS_TOKEN_MINUTES", "720")))
    download_token_seconds: int = field(default_factory=lambda: int(_env("DOWNLOAD_TOKEN_SECONDS", "300")))
    storage_dir: Path = field(
        default_factory=lambda: Path(_env("STORAGE_DIR", str(Path(__file__).resolve().parents[2] / "storage")))
    )
    max_upload_mb: int = field(default_factory=lambda: int(_env("MAX_UPLOAD_MB", "200")))
    # RENDER_EXTERNAL_URL is set by Render on web services (see render.yaml)
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", "")
                                 or _env("RENDER_EXTERNAL_URL", "") or "http://localhost:3000")
    base_currency: str = field(default_factory=lambda: _env("BASE_CURRENCY", "USD"))
    cors_origins: list[str] = field(
        default_factory=lambda: (_env("CORS_ORIGINS", "http://localhost:3000") or "").split(",")
    )

    # Payments (Stripe). Without these, checkout refuses with 503: payment is never simulated.
    stripe_secret_key: str | None = field(default_factory=lambda: _env("STRIPE_SECRET_KEY"))
    stripe_webhook_secret: str | None = field(default_factory=lambda: _env("STRIPE_WEBHOOK_SECRET"))

    # AI provider. Without a key, AI features report "not configured" and produce nothing.
    ai_provider: str = field(default_factory=lambda: _env("AI_PROVIDER", "openai"))
    openai_api_key: str | None = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4.1-mini"))
    # USD cost per 1M tokens, used for cost tracking. Update to match your provider contract.
    ai_cost_in_per_m: float = field(default_factory=lambda: float(_env("AI_COST_IN_PER_M", "0.40")))
    ai_cost_out_per_m: float = field(default_factory=lambda: float(_env("AI_COST_OUT_PER_M", "1.60")))

    # Infrastructure
    redis_url: str | None = field(default_factory=lambda: _env("REDIS_URL"))
    storage_backend: str = field(default_factory=lambda: _env("STORAGE_BACKEND", "local"))  # local | s3
    s3_bucket: str | None = field(default_factory=lambda: _env("S3_BUCKET"))
    s3_region: str | None = field(default_factory=lambda: _env("S3_REGION"))
    s3_endpoint_url: str | None = field(default_factory=lambda: _env("S3_ENDPOINT_URL"))  # for R2 / MinIO / GCS interop
    sentry_dsn: str | None = field(default_factory=lambda: _env("SENTRY_DSN"))
    log_format: str = field(default_factory=lambda: _env("LOG_FORMAT", "text"))  # text | json

    # Email (SMTP). Without SMTP_HOST, emails are recorded in the outbox as not_configured.
    smtp_host: str | None = field(default_factory=lambda: _env("SMTP_HOST"))
    smtp_port: int = field(default_factory=lambda: int(_env("SMTP_PORT", "587")))
    smtp_user: str | None = field(default_factory=lambda: _env("SMTP_USER"))
    smtp_password: str | None = field(default_factory=lambda: _env("SMTP_PASSWORD"))
    smtp_starttls: bool = field(default_factory=lambda: _env("SMTP_STARTTLS", "true") == "true")
    email_from: str = field(default_factory=lambda: _env("EMAIL_FROM", "NEXORA AI <no-reply@example.com>"))

    # Security policy
    require_staff_mfa: bool = field(
        default_factory=lambda: _env("REQUIRE_STAFF_MFA", "true" if _env("NEXORA_ENV") == "production" else "false") == "true"
    )
    password_reset_minutes: int = field(default_factory=lambda: int(_env("PASSWORD_RESET_MINUTES", "30")))

    # Stripe Tax: set true once Stripe Tax is activated and registrations are configured in your Stripe account.
    stripe_automatic_tax: bool = field(default_factory=lambda: _env("STRIPE_AUTOMATIC_TAX", "false") == "true")

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_host)

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def secure_cookies(self) -> bool:
        return self.is_production or self.public_base_url.startswith("https://")

    @property
    def payments_configured(self) -> bool:
        return bool(self.stripe_secret_key and self.stripe_webhook_secret)

    @property
    def ai_configured(self) -> bool:
        return bool(self.openai_api_key)

    def validate_for_production(self) -> list[str]:
        problems = []
        if self.secret_key == "dev-insecure-change-me" or len(self.secret_key) < 32:
            problems.append("NEXORA_SECRET_KEY must be a random value of at least 32 characters")
        if not self.payments_configured:
            problems.append("STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET are required to accept orders")
        if self.storage_backend == "s3" and not self.s3_bucket:
            problems.append("S3_BUCKET is required when STORAGE_BACKEND=s3")
        if not self.redis_url:
            problems.append("REDIS_URL is required in production so rate limits are shared across instances")
        if self.stripe_secret_key and self.stripe_secret_key.startswith("sk_test_") and self.env == "production" \
                and _env("ALLOW_STRIPE_TEST_MODE", "false") != "true":
            problems.append("STRIPE_SECRET_KEY is a test key; use a live key (or set ALLOW_STRIPE_TEST_MODE=true for staging)")
        if not self.public_base_url.startswith("https://"):
            problems.append("PUBLIC_BASE_URL must be the public https:// address of the site")
        if any("localhost" in o or o.startswith("http://") for o in self.cors_origins):
            problems.append("CORS_ORIGINS must list only https:// production origins")
        if not self.email_configured:
            problems.append("SMTP_HOST is required: receipts and password resets must actually be delivered")
        if not self.require_staff_mfa:
            problems.append("REQUIRE_STAFF_MFA must not be disabled in production")
        return problems


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    """Used by tests after changing environment variables."""
    global _settings
    _settings = None
