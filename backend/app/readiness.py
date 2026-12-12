"""Launch-readiness checklist (Phase 8), computed from the running system, never asserted.

Each item is `ok`, `warn` (fix before launch, not dangerous now), `blocked` (must be resolved
before real client money) or `pending` (needs a human sign-off the system cannot observe).
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.api.datasources import ecodata_status
from app.config import Settings, get_settings
from app.models import (Candle, Company, CorporateEvent, Financial, NewsItem, ReconBreak, SyncRun,
                        TaxRule, Transcript, utcnow)

DEFAULT_CAPS = {"per_order_cap": 500000, "daily_cap": 1000000}


def _item(area, label, status, detail, action=""):
    return {"area": area, "label": label, "status": status, "detail": detail, "action": action}


def checklist(db: Session, s: Settings | None = None) -> dict:
    s = s or get_settings()
    out = []
    add = out.append

    # Security and configuration
    add(_item("Security", "Sign-in required", "blocked" if s.demo_no_login else "ok",
              "Demo mode lets anyone act as the fund manager" if s.demo_no_login
              else "Password + TOTP for every user", "Set FMP_DEMO_NO_LOGIN=false"))
    add(_item("Security", "Secure cookies", "ok" if s.cookie_secure else "warn",
              "Session cookie sent over HTTPS only" if s.cookie_secure
              else "FMP_COOKIE_SECURE is off", "Set FMP_COOKIE_SECURE=true behind HTTPS"))
    add(_item("Security", "Broker token encryption key", "ok" if s.token_enc_key else "blocked",
              "Fernet key set" if s.token_enc_key else "FMP_TOKEN_ENC_KEY is empty",
              "Generate a Fernet key and keep it in the secret store"))
    chain = audit.verify_chain(db)
    add(_item("Security", "Audit log integrity", "ok" if chain["ok"] else "blocked",
              f"{chain['rows_checked']} rows, hash chain intact" if chain["ok"]
              else f"Chain broken at row {chain['broken_at_id']}", "Investigate before launch"))
    pg = s.database_url.startswith("postgresql")
    add(_item("Data", "Production database", "ok" if pg else "warn",
              "PostgreSQL" if pg else "SQLite (development only)",
              "Use managed PostgreSQL with daily backups"))

    # Brokerage
    kite = s.broker == "kite" and bool(s.kite_api_key and s.kite_api_secret)
    add(_item("Zerodha", "Kite Connect app configured", "ok" if kite else "blocked",
              "Kite keys set" if kite else f"Broker is '{s.broker}'; no Zerodha account connected",
              "Create the Kite Connect app; set FMP_BROKER=kite and FMP_KITE_*"))
    add(_item("Zerodha", "Read-only validation on a real account", "pending",
              "Holdings, positions, orders and trades must match Kite for 20 trading days "
              "(PRD Gate 2). Not yet done.", "Run sync daily on a staging account"))
    add(_item("Zerodha", "Live order sending",
              "ok" if not s.live_orders_enabled else "warn",
              "Disabled (FMP_LIVE_ORDERS_ENABLED=false): approved proposals go to paper only"
              if not s.live_orders_enabled else
              "ENABLED: authorised confirmers: " + ", ".join(sorted(s.live_authorised)),
              "Enable only after 4 weeks of paper trading, a pen test and compliance sign-off"))
    add(_item("Compliance", "SEBI registration and compliance sign-off", "pending",
              "Managing client money needs the right SEBI registration (PRD §1). The system "
              "cannot verify this.", "Compliance officer to confirm in writing"))
    placeholder = (s.per_order_cap == DEFAULT_CAPS["per_order_cap"]
                   and s.daily_cap == DEFAULT_CAPS["daily_cap"])
    add(_item("Risk", "Order limits set by the firm", "warn" if placeholder else "ok",
              f"Per order ₹{s.per_order_cap:,.0f}, daily ₹{s.daily_cap:,.0f}, LIMIT band "
              f"±{s.limit_band_pct}%" + (" (placeholder defaults)" if placeholder else ""),
              "Set FMP_PER_ORDER_CAP, FMP_DAILY_CAP, FMP_LIMIT_BAND_PCT"))
    open_breaks = db.scalar(select(func.count()).select_from(ReconBreak)
                            .where(ReconBreak.resolved_at.is_(None))) or 0
    add(_item("Risk", "Reconciliation breaks", "ok" if not open_breaks else "warn",
              f"{open_breaks} open" if open_breaks else "None open",
              "Resolve on the Operations page"))
    last_sync = db.scalar(select(func.max(SyncRun.started_at)))
    fresh = last_sync is not None and last_sync >= utcnow() - timedelta(days=1)
    add(_item("Operations", "Broker sync in the last 24 h", "ok" if fresh else "warn",
              f"Last sync {last_sync.isoformat()}Z" if last_sync else "Never run",
              "Run the scheduler (python -m app.jobs run)"))

    # Tax
    rules = list(db.scalars(select(TaxRule)))
    unverified = [r for r in rules if not r.verified_by]
    add(_item("Tax", "Capital-gains rules verified by a CA",
              "ok" if rules and not unverified else "blocked",
              f"{len(unverified)} of {len(rules)} rule versions unverified" if unverified
              else (f"{len(rules)} verified" if rules else "No rules configured"),
              "A chartered accountant reviews Admin → Tax rules"))

    # Research data
    eco = ecodata_status(db)
    add(_item("Data", "EcoData connected", "ok" if eco["status"] == "connected" else "blocked",
              eco["detail"], "Obtain EcoData API documentation, credentials and licence terms"))
    sample = sum(db.scalar(select(func.count()).select_from(m).where(m.source == "sample")) or 0
                 for m in (Company, Financial, CorporateEvent, NewsItem, Transcript))
    mock_px = db.scalar(select(func.count()).select_from(Candle)
                        .where(Candle.source.in_(("sample", "mock")))) or 0
    add(_item("Data", "No sample or simulated data", "ok" if not (sample or mock_px) else "warn",
              f"{sample} sample research rows, {mock_px} simulated price rows"
              if sample or mock_px else "All data from real sources",
              "Start production with an empty database (no demo seed)"))

    counts = {k: sum(1 for x in out if x["status"] == k) for k in ("ok", "warn", "blocked",
                                                                   "pending")}
    return {"items": out, "counts": counts,
            "ready": counts["blocked"] == 0 and counts["pending"] == 0,
            "checked_at": utcnow().isoformat() + "Z"}
