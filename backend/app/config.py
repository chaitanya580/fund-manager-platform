"""Settings, read from FMP_* environment variables or backend/.env (see .env.example)."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, model_validator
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

    # EcoData (Phase 6). No EcoData API documentation was available when this was built, so no
    # endpoint is assumed: each kind's path is configured, e.g.
    # FMP_ECODATA_ENDPOINTS={"financials": "/companies/{symbol}/financials", ...}
    # Responses must use the platform's documented record format (docs/ecodata-integration.md).
    ecodata_url: str = ""
    ecodata_key: str = ""
    ecodata_auth_header: str = "Authorization"
    ecodata_auth_scheme: str = "Bearer"  # sent as "<scheme> <key>"; empty sends the key alone
    ecodata_endpoints: str = ""

    # Live orders through Zerodha (Phase 7). OFF by default. Even when on, every order needs an
    # approved proposal, a prepared ticket and a typed confirmation by a person listed here.
    # Must stay off until validated on a real account with compliance sign-off.
    live_orders_enabled: bool = False
    live_authorised_users: str = ""  # comma-separated emails allowed to confirm live orders

    @property
    def live_authorised(self) -> set[str]:
        return {e.strip().lower() for e in self.live_authorised_users.split(",") if e.strip()}

    @model_validator(mode="after")
    def _live_guard(self):
        """Refuse to start with live orders on in a configuration that could never be safe."""
        if self.live_orders_enabled:
            if self.broker != "kite":
                raise ValueError("FMP_LIVE_ORDERS_ENABLED needs FMP_BROKER=kite")
            if self.demo_no_login:
                raise ValueError("FMP_LIVE_ORDERS_ENABLED cannot be used with FMP_DEMO_NO_LOGIN")
            if not self.live_authorised:
                raise ValueError("FMP_LIVE_ORDERS_ENABLED needs FMP_LIVE_AUTHORISED_USERS")
            if self.paper_ignore_market_hours:
                raise ValueError("FMP_PAPER_IGNORE_MARKET_HOURS must be off with live orders")
        return self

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
