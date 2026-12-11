"""Settings, read from FMP_* environment variables or backend/.env (see .env.example)."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FMP_", env_file=BACKEND_DIR / ".env", extra="ignore"
    )

    # SQLite for local development; PostgreSQL in staging/production (PRD §11).
    database_url: str = f"sqlite:///{BACKEND_DIR / 'fmp.db'}"
    broker: str = "mock"  # "mock" or "kite"
    kite_api_key: str = ""
    kite_api_secret: str = ""
    kite_redirect_url: str = "http://127.0.0.1:8010/api/broker/kite/callback"
    token_enc_key: str = ""  # Fernet key for broker access tokens at rest
    frontend_origin: str = "http://localhost:3010"

    session_hours: int = 12
    pending_login_minutes: int = 5
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    cookie_secure: bool = False  # set True behind HTTPS

    # Pre-trade limits for paper orders (PRD §9.1). Client to set real values.
    per_order_cap: Decimal = Decimal("500000")
    daily_cap: Decimal = Decimal("1000000")
    limit_band_pct: Decimal = Decimal("2")  # LIMIT price within ±2% of LTP
    paper_ignore_market_hours: bool = False  # dev only: allow paper orders outside 09:15-15:30
    # DEMO ONLY: no sign-in; every visitor acts as the seeded fund manager. Never with real data.
    demo_no_login: bool = False
    demo_user: str = "fm@example.test"

    @field_validator("database_url")
    @classmethod
    def _psycopg3(cls, v: str) -> str:
        """Hosts (Render, Heroku) hand out postgres:// or postgresql:// URLs, which SQLAlchemy
        would open with psycopg2. We ship psycopg 3, so name that driver explicitly."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
