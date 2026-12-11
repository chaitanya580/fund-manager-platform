"""Glue between research tables and the pure analytics in domain/{behaviour, technical,
fundamentals, transcripts}. Data comes only from what is stored (manual entry, uploads, sample,
or a future EcoData feed); nothing is fetched from the web or invented here."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import candles
from app.config import get_settings
from app.domain.behaviour import Event, profile
from app.domain.fundamentals import Period, ratios
from app.domain.technical import Bar, bars_from, technicals
from app.domain.transcripts import Promise, track
from app.models import (Candle, Commitment, Company, CompanySegment, CorporateEvent, Financial,
                        NewsItem)
from app.services import mock_broker

SOURCE_LABEL = {
    "sample": "Sample (fictional demo data)", "manual": "Entered by staff",
    "upload": "Uploaded file", "ecodata": "EcoData", "ai": "AI-extracted (needs review)",
    "kite": "Zerodha Kite historical data", "rules": "Rule-based extraction (needs review)",
}


def bars(db: Session, symbol: str, days: int = 450) -> tuple[list[Bar], set[str]]:
    """Stored daily candles. In development (mock broker) a missing series is filled from the
    mock's labelled sample walk; with Zerodha, candles come only from a refresh."""
    since = date.today() - timedelta(days=days)
    q = select(Candle).where(Candle.symbol == symbol, Candle.day >= since).order_by(Candle.day)
    rows = list(db.scalars(q))
    if not rows and get_settings().broker == "mock" and symbol in mock_broker().prices:
        candles.refresh(db, mock_broker(), [symbol], days=max(days, 450))
        db.commit()
        rows = list(db.scalars(q))
    return bars_from(rows), {c.source for c in rows}


def events(db: Session, symbol: str, include_news: bool = True) -> list[Event]:
    out = [Event(e.id, e.event_date, e.kind, e.title, e.expected, e.actual, e.metric, e.detail)
           for e in db.scalars(select(CorporateEvent).where(CorporateEvent.symbol == symbol))]
    if include_news:
        out += [Event(-n.id, n.published_at.date(), "news", n.headline, text=n.summary)
                for n in db.scalars(select(NewsItem).where(NewsItem.symbol == symbol))]
    return sorted(out, key=lambda e: e.day)


def periods(db: Session, symbol: str) -> list[Period]:
    return [Period(f.period_end, f.period_type, f.label, f.revenue, f.ebitda, f.net_profit, f.eps,
                   f.total_assets, f.equity, f.debt, f.operating_cash_flow, f.dividend_per_share)
            for f in db.scalars(select(Financial).where(Financial.symbol == symbol)
                                .order_by(Financial.period_end))]


def company(db: Session, symbol: str) -> Company | None:
    return db.scalar(select(Company).where(Company.symbol == symbol))


def behaviour_profile(db: Session, symbol: str, days: int = 450):
    bs, src = bars(db, symbol, days)
    c = company(db, symbol)
    bench = None
    if c and c.benchmark:
        bb, _ = bars(db, c.benchmark, days)
        bench = {b.day: b.close for b in bb} or None
    return profile(symbol, bs, events(db, symbol), bench), bs, src


def technical_view(db: Session, symbol: str):
    bs, src = bars(db, symbol)
    return technicals(bs), src


def fundamental_view(db: Session, symbol: str):
    bs, _ = bars(db, symbol, 30)
    price = None
    if bs:
        from decimal import Decimal
        price = Decimal(str(bs[-1].close))
    c = company(db, symbol)
    return ratios(periods(db, symbol), price, c.shares_outstanding if c else None), price


def segments(db: Session, symbol: str) -> dict[str, list[CompanySegment]]:
    out: dict[str, list[CompanySegment]] = {}
    for s in db.scalars(select(CompanySegment).where(CompanySegment.symbol == symbol)
                        .order_by(CompanySegment.period, CompanySegment.revenue.desc())):
        out.setdefault(s.period, []).append(s)
    return out


def scorecard(db: Session, symbol: str | None = None, today: date | None = None):
    q = select(Commitment)
    if symbol:
        q = q.where(Commitment.symbol == symbol)
    rows = list(db.scalars(q.order_by(Commitment.made_on, Commitment.id)))
    from app.models import Transcript
    periods_by_t = {t.id: t.period for t in db.scalars(select(Transcript))}
    ps = [Promise(c.id, c.symbol, c.statement, c.metric, c.target, c.unit, c.made_on, c.due_by,
                  c.status, periods_by_t.get(c.transcript_id, "")) for c in rows]
    by_sym: dict[str, list[Promise]] = {}
    for p in ps:
        by_sym.setdefault(p.symbol, []).append(p)
    today = today or date.today()
    return rows, {s: track(v, today) for s, v in by_sym.items()}
