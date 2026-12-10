"""Indian market clock. Weekends are closed; exchange holidays are NOT modelled yet (needs the
NSE holiday list each year) — treat a holiday as open only for paper trading."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
OPEN, CLOSE = time(9, 15), time(15, 30)


def to_ist(utc_naive: datetime) -> datetime:
    return utc_naive.replace(tzinfo=UTC).astimezone(IST)


def to_utc_naive(ist: datetime) -> datetime:
    return ist.astimezone(UTC).replace(tzinfo=None)


def is_trading_day(d) -> bool:
    return d.weekday() < 5


def market_open(now_utc: datetime) -> bool:
    n = to_ist(now_utc)
    return is_trading_day(n.date()) and OPEN <= n.time() < CLOSE


def next_close(now_utc: datetime) -> datetime:
    """The next 15:30 IST close on a weekday, as naive UTC. Proposals expire then (PRD §9.2)."""
    n = to_ist(now_utc)
    d = n.date()
    if not is_trading_day(d) or n.time() >= CLOSE:
        d += timedelta(days=1)
        while not is_trading_day(d):
            d += timedelta(days=1)
    return to_utc_naive(datetime.combine(d, CLOSE, tzinfo=IST))


def session_day(now_utc: datetime):
    """The trading session a moment belongs to (IST date)."""
    return to_ist(now_utc).date()
