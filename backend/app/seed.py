"""Create demo data: the PRD §2 sample portfolio, a second portfolio, one user per role.

    python -m app.seed            # into the configured database (refuses if users exist)

Passwords are random, printed once, and must be changed at first login. Every user enrols TOTP
at first login.
"""

from __future__ import annotations

import os
import secrets
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.db import SessionLocal, prepare_dev_schema
from app.sample_research import seed_sample_research
from app.taxrules import ensure_defaults
from app.models import (BrokerAccount, CashMovement, Client, Portfolio, TargetAllocation, Trade,
                        User, UserPortfolio)
from app.security import hash_password, password_problem

USERS = [  # email, name, role, portfolios (by index)
    ("admin@example.test", "Admin", "admin", []),
    ("fm@example.test", "Fund Manager", "fund_manager", [0, 1]),
    ("fm2@example.test", "Second Fund Manager", "fund_manager", [0, 1]),
    ("analyst@example.test", "Analyst", "analyst", [0]),
    ("client@example.test", "Client One", "client", [0]),
]

PORTFOLIOS = [
    {"client": "Sample Client One", "name": "Growth (PRD sample)", "floor": "5", "cash": "5",
     "deposit": ("320000", date(2026, 1, 15)),
     "trades": [("A-1", "STOCKA", 50, "1000", date(2026, 1, 15)),
                ("B-1", "STOCKB", 200, "500", date(2026, 2, 15)),
                ("C-1", "STOCKC", 50, "1800", date(2026, 3, 15)),
                ("A-2", "STOCKA", 50, "1200", date(2026, 4, 15))],
     "targets": {"STOCKA": "35", "STOCKB": "30", "STOCKC": "30"}},
    {"client": "Sample Client Two", "name": "Balanced", "floor": "10", "cash": "10",
     "deposit": ("150000", date(2026, 5, 4)),
     "trades": [("A-1", "STOCKA", 30, "1250", date(2026, 5, 4)),
                ("B-1", "STOCKB", 100, "430", date(2026, 5, 4)),
                ("C-1", "STOCKC", 20, "2000", date(2026, 6, 1))],
     "targets": {"STOCKA": "30", "STOCKB": "40", "STOCKC": "20"}},
]


def seed(db: Session, passwords: dict[str, str] | None = None,
         starting: dict[str, str] | None = None) -> dict[str, str]:
    """passwords: fixed passwords for tests (no forced change). starting: passwords chosen by
    the operator for first sign-in; like random ones, they must be changed at first login."""
    if db.scalar(select(User).limit(1)):
        raise SystemExit("Database already has users; not seeding.")
    pids = []
    for spec in PORTFOLIOS:
        c = Client(name=spec["client"], risk_profile="unspecified")
        db.add(c)
        db.flush()
        acct = BrokerAccount(client_id=c.id, broker="zerodha", status="not_linked")
        db.add(acct)
        db.flush()
        p = Portfolio(client_id=c.id, broker_account_id=acct.id, name=spec["name"],
                      cash_floor_pct=Decimal(spec["floor"]), cash_target_pct=Decimal(spec["cash"]),
                      rebalance_band_pp=Decimal("2"), analyst_review_required=False,
                      client_consent_required=False)
        db.add(p)
        db.flush()
        amount, on = spec["deposit"]
        db.add(CashMovement(portfolio_id=p.id, kind="deposit", amount=Decimal(amount), on=on))
        for ref, sym, qty, price, d in spec["trades"]:
            db.add(Trade(portfolio_id=p.id, broker_trade_id=ref, symbol=sym, exchange="NSE",
                         side="BUY", qty=qty, price=Decimal(price), charges=Decimal("0"),
                         trade_date=d, source="manual"))
        for sym, t in spec["targets"].items():
            db.add(TargetAllocation(portfolio_id=p.id, version=1, symbol=sym,
                                    target_pct=Decimal(t)))
        audit.record(db, "seed", "portfolio.create", f"portfolio:{p.id}",
                     after={"name": spec["name"]})
        pids.append(p.id)

    out = {}
    for email, name, role, idx in USERS:
        pw = (passwords or {}).get(email) or (starting or {}).get(email) \
            or secrets.token_urlsafe(12)
        u = User(email=email, name=name, role=role, password_hash=hash_password(pw),
                 must_change_password=passwords is None, totp_enabled=False, status="active",
                 failed_logins=0)
        db.add(u)
        db.flush()
        for i in idx:
            db.add(UserPortfolio(user_id=u.id, portfolio_id=pids[i]))
        audit.record(db, "seed", "user.create", f"user:{u.id}", after={"email": email,
                                                                        "role": role})
        out[email] = pw
    ensure_defaults(db)
    seed_sample_research(db)
    db.commit()
    return out


if __name__ == "__main__":
    import sys

    prepare_dev_schema()
    with SessionLocal() as db:
        # --if-empty: used at every deploy start; seeds a fresh database once, then does nothing.
        if "--if-empty" in sys.argv and db.scalar(select(User).limit(1)):
            print("Database already has users; not seeding.")
            sys.exit(0)
        starting = {}
        chosen = os.environ.get("FMP_SEED_FM_PASSWORD", "")
        if chosen:
            if problem := password_problem(chosen):
                print(f"FMP_SEED_FM_PASSWORD ignored: {problem} Using a random password.")
            else:
                starting["fm@example.test"] = chosen
        creds = seed(db, starting=starting)
    print("Seeded. Temporary passwords (shown once; change at first login):")
    for email, pw in creds.items():
        shown = "(the password you set in FMP_SEED_FM_PASSWORD)" if email in starting else pw
        print(f"  {email:24} {shown}")
