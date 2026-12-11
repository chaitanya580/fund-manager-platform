"""Glue between the database and domain.performance: gathers trades, cash movements, corporate
actions and stored daily closes for a portfolio."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import candles
from app.api.serialize import s
from app.domain.performance import CashMove, Point, Summary, daily_points
from app.models import CashMovement, Portfolio
from app.services import broker_for, corporate_actions, ledger_trades


def portfolio_points(db: Session, portfolio: Portfolio, start: date | None) -> tuple[
        list[Point], set[str]]:
    trades = ledger_trades(db, portfolio.id)
    moves = [CashMove(m.on, m.kind, m.amount) for m in db.scalars(
        select(CashMovement).where(CashMovement.portfolio_id == portfolio.id))]
    symbols = sorted({t.symbol for t in trades})
    if not symbols and not moves:
        return [], set()
    history = candles.series(db, symbols, limit=2000)
    broker, source = broker_for(db, portfolio)
    # Development only: the mock broker's labelled sample series fills in missing history.
    # With Zerodha, history is fetched only when someone asks (Rules → refresh candles).
    if source == "mock" and any(not history.get(sym) for sym in symbols):
        candles.refresh(db, broker, [sym for sym in symbols if not history.get(sym)])
        db.commit()
        history = candles.series(db, symbols, limit=2000)
    pts = daily_points(trades, moves, corporate_actions(db), history, start=start)
    return pts, candles.sources(db, symbols) if symbols else set()


def window_start(days: int | None) -> date | None:
    return date.today() - timedelta(days=days) if days else None


def points_out(points: list[Point]) -> list[dict]:
    return [{"day": p.day.isoformat(), "value": s(p.value), "equity": s(p.equity),
             "cash": s(p.cash), "contributions": s(p.contributions), "flow": s(p.flow)}
            for p in points]


def summary_dict(sm: Summary) -> dict:
    return {
        "start_day": sm.start_day.isoformat() if sm.start_day else None,
        "end_day": sm.end_day.isoformat() if sm.end_day else None,
        "start_value": s(sm.start_value), "end_value": s(sm.end_value), "change": s(sm.change),
        "twr_pct": s(sm.twr_pct), "daily_return_pct": s(sm.daily_return_pct),
        "daily_change": s(sm.daily_change), "overall_return_pct": s(sm.overall_return_pct),
        "contributions": s(sm.contributions),
    }
