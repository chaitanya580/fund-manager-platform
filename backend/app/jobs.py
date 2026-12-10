"""Background jobs (PRD §6), on the IST schedule. A small in-process scheduler for now:

    python -m app.jobs run            # loop forever, running jobs when due
    python -m app.jobs once <job>     # run one job now (sync, rules, paper, token_check, ...)

Each job is safe to re-run. Swap in Celery beat when there are several workers; the functions
below are the task bodies.
"""

from __future__ import annotations

import logging
import sys
import time as systime
from collections.abc import Callable
from datetime import datetime, time

from sqlalchemy import select

from app import audit, candles, oms, rules, sync
from app.clock import is_trading_day, market_open, to_ist, to_utc_naive
from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.models import Alert, BrokerAccount, Portfolio, PortfolioValuation, utcnow
from app.services import broker_for, live_broker_session, load_state

log = logging.getLogger("fmp.jobs")


def token_check(db) -> str:
    """08:45: list linked accounts with no valid Zerodha session; alert so someone logs in."""
    if get_settings().broker == "mock":
        return "mock broker: nothing to check"
    missing = []
    for p in db.scalars(select(Portfolio)):
        if p.broker_account_id and live_broker_session(db, p) is None:
            acct = db.get(BrokerAccount, p.broker_account_id)
            missing.append(p.name)
            db.add(Alert(portfolio_id=p.id, kind="token", channel="in_app",
                         message=f"{p.name}: Zerodha not logged in today"
                                 f" ({acct.broker_user_id or 'account not linked'})."))
    return f"{len(missing)} without a session"


def sync_all(db) -> str:
    out = []
    for p in db.scalars(select(Portfolio)):
        run = sync.sync_portfolio(db, p, "job:sync")
        out.append(f"{p.id}:{run.status}/{run.breaks}")
        if run.breaks:
            db.add(Alert(portfolio_id=p.id, kind="recon", channel="in_app",
                         message=f"{p.name}: {run.breaks} new reconciliation break(s)."))
    return " ".join(out)


def rules_all(db) -> str:
    fired = sum(len(rules.evaluate_portfolio(db, p, "job:rules"))
                for p in db.scalars(select(Portfolio)))
    return f"{fired} trigger(s)"


def paper(db) -> str:
    return f"{oms.match_paper_orders(db)} order(s) changed"


def valuations(db) -> str:
    """15:45: store each portfolio's closing value, for P&L over time."""
    today = to_ist(utcnow()).date()
    n = 0
    for p in db.scalars(select(Portfolio)):
        st = load_state(db, p)
        if st.valuation.missing_prices:
            continue
        row = db.scalar(select(PortfolioValuation).where(
            PortfolioValuation.portfolio_id == p.id, PortfolioValuation.day == today))
        row = row or PortfolioValuation(portfolio_id=p.id, day=today)
        row.total_value, row.equity_cost = st.valuation.total_value, st.valuation.equity_invested
        row.cash, row.price_kind, row.at = st.valuation.cash.market_value, st.price_source, utcnow()
        db.add(row)
        n += 1
    return f"{n} valued"


def candle_backfill(db) -> str:
    out = {}
    for p in db.scalars(select(Portfolio)):
        broker, _ = broker_for(db, p)
        if broker is None:
            continue
        syms = sorted({r.symbol for r in load_state(db, p).valuation.rows} - set(out))
        out |= candles.refresh(db, broker, syms) if syms else {}
    return f"{len(out)} symbols"


JOBS: dict[str, Callable] = {"token_check": token_check, "sync": sync_all, "rules": rules_all,
                             "paper": paper, "valuations": valuations, "candles": candle_backfill}

# (job, times in IST or None, every-N-minutes during market hours or None)
SCHEDULE = [
    ("token_check", [time(8, 45)], None),
    ("sync", [time(9, 20), time(16, 30)], 15),
    ("paper", None, 1),
    ("rules", [time(15, 35)], None),
    ("valuations", [time(15, 45)], None),
    ("candles", [time(18, 0)], None),
]


def run_job(name: str) -> str:
    with SessionLocal() as db:
        result = JOBS[name](db)
        audit.record(db, f"job:{name}", "job.run", f"job:{name}", after={"result": result})
        db.commit()
    return result


def due(now_ist: datetime, last: dict[str, datetime]) -> list[str]:
    out = []
    for name, times, every in SCHEDULE:
        prev = last.get(name)
        for t in times or []:
            at = datetime.combine(now_ist.date(), t, tzinfo=now_ist.tzinfo)
            if now_ist >= at and (prev is None or prev < at) and is_trading_day(now_ist.date()):
                out.append(name)
                break
        else:
            if every and market_open(to_utc_naive(now_ist)) and (
                    prev is None or (now_ist - prev).total_seconds() >= every * 60):
                out.append(name)
    return out


def loop() -> None:
    last: dict[str, datetime] = {}
    start = to_ist(utcnow())
    for name, times, _ in SCHEDULE:  # don't replay slots that passed before we started
        if times:
            last[name] = start
    while True:
        now = to_ist(utcnow())
        for name in due(now, last):
            try:
                log.info("%s: %s", name, run_job(name))
            except Exception:  # keep the scheduler alive; the job will retry next slot
                log.exception("job %s failed", name)
            last[name] = now
        systime.sleep(20)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    Base.metadata.create_all(engine)
    if len(sys.argv) >= 3 and sys.argv[1] == "once":
        print(run_job(sys.argv[2]))
    elif len(sys.argv) == 2 and sys.argv[1] == "run":
        loop()
    else:
        print(__doc__)
        sys.exit(2)

