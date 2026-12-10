"""Daily candle store (PRD §6: back-fill at 18:00). Source is the broker: Kite historical data, or
the mock's labelled sample series in development."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Candle
from app.services import mock_broker


def refresh(db: Session, broker, symbols: list[str], days: int = 450) -> dict[str, int]:
    end = date.today()
    start = end - timedelta(days=days)
    source = "sample" if broker.name == "mock" else "kite"
    out = {}
    for sym in symbols:
        rows = broker.daily_candles(sym, start, end)
        db.execute(delete(Candle).where(Candle.symbol == sym, Candle.day >= start))
        for d, o, h, lo, c, v in rows:
            db.add(Candle(symbol=sym, exchange="NSE", day=d, open=o, high=h, low=lo, close=c,
                          volume=v, source=source))
        out[sym] = len(rows)
    db.flush()
    return out


def series(db: Session, symbols: list[str], limit: int = 400):
    out = {}
    for sym in symbols:
        rows = list(db.scalars(select(Candle).where(Candle.symbol == sym)
                               .order_by(Candle.day.desc()).limit(limit)))
        out[sym] = [(c.day, c.close) for c in reversed(rows)]
    return out


def sources(db: Session, symbols: list[str]) -> set[str]:
    return set(db.scalars(select(Candle.source).where(Candle.symbol.in_(symbols)).distinct()))


def latest_close(db: Session, symbol: str):
    c = db.scalar(select(Candle).where(Candle.symbol == symbol).order_by(Candle.day.desc())
                  .limit(1))
    return (c.day, c.close) if c else None


__all__ = ["refresh", "series", "sources", "latest_close", "mock_broker"]
