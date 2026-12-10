"""Central configuration. All secrets come from environment variables; nothing is hard-coded
for production. Missing integrations are reported as "not configured" rather than faked."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: _env("NEXORA_ENV", "development"))
    database_url: str = field(
        default_factory=lambda: _env(
            "DATABASE_URL", "postgresql+psycopg://nexora:nexora@localhost:5432/nexora"
        )
    )
    secret_key: str = field(default_factory=lambda: _env("NEXORA_SECRET_KEY", "dev-insecure-change-me"))
    access_token_minutes: int = field(default_factory=lambda: int(_env("ACCESS_TOKEN_MINUTES", "720")))
    download_token_seconds: int = field(default_factory=lambda: int(_env("DOWNLOAD_TOKEN_SECONDS", "300")))
    storage_dir: Path = field(
        default_factory=lambda: Path(_env("STORAGE_DIR", str(Path(__file__).resolve().parents[2] / "storage")))
    )
    max_upload_mb: int = field(default_factory=lambda: int(_env("MAX_UPLOAD_MB", "200")))
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", "http://localhost:3000"))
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

    @property
    def is_production(self) -> bool:
        return self.env == "production"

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
