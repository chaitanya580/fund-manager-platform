"""Broker sync and reconciliation (PRD §6 jobs, §9.5).

1. Import today's broker trades into the ledger (source='broker'); skip any already there, and any
   that exactly match a hand-entered trade (flagged, not doubled).
2. Snapshot holdings.
3. Compare our ledger with the broker: quantity per stock (quantity + T1), and average price
   without charges (Kite's average_price excludes them) beyond ₹0.05. Differences open breaks;
   an open break blocks new proposals until a person resolves it.
Cash isn't compared yet: that needs /user/margins and a rule for cash held outside the portfolio.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.broker.base import BrokerError, BrokerHolding, TokenExpired
from app.domain.ledger import Ledger
from app.models import (HoldingSnapshot, Portfolio, ReconBreak, SyncRun, Trade, utcnow)
from app.services import broker_for, corporate_actions, ledger_trades

AVG_TOLERANCE = Decimal("0.05")


def _mirror(ledger: Ledger) -> list[BrokerHolding]:
    """Mock broker with no configured holdings: mirror the ledger, so development data
    reconciles cleanly."""
    return [BrokerHolding(p.symbol, "NSE", "", p.qty, 0, 0, 0,
                          p.avg_price, p.avg_price) for p in ledger.positions()]


def _open_break(db: Session, pid: int, run: SyncRun, kind: str, symbol: str | None,
                expected: str, actual: str, detail: str) -> bool:
    """Open a break, or refresh the matching open one. Returns True if it's new."""
    existing = db.scalar(select(ReconBreak).where(
        ReconBreak.portfolio_id == pid, ReconBreak.kind == kind, ReconBreak.symbol == symbol,
        ReconBreak.resolved_at.is_(None)))
    if existing:
        existing.expected, existing.actual, existing.detail = expected, actual, detail
        existing.sync_run_id = run.id
        return False
    db.add(ReconBreak(portfolio_id=pid, sync_run_id=run.id, kind=kind, symbol=symbol,
                      expected=expected, actual=actual, detail=detail))
    return True


def sync_portfolio(db: Session, portfolio: Portfolio, actor: str,
                   now: datetime | None = None) -> SyncRun:
    now = now or utcnow()
    run = SyncRun(portfolio_id=portfolio.id, started_at=now, status="running", by=actor,
                  trades_added=0, trades_skipped=0, breaks=0, message="")
    db.add(run)
    db.flush()
    broker, status = broker_for(db, portfolio)
    if broker is None:
        run.status, run.message = "skipped", "No live Zerodha session; log in to sync."
        return run
    notes = []
    try:
        # 1. trades
        known = set(db.scalars(select(Trade.broker_trade_id)
                               .where(Trade.portfolio_id == portfolio.id)))
        manual = {(t.symbol, t.side, t.qty, t.trade_date) for t in db.scalars(
            select(Trade).where(Trade.portfolio_id == portfolio.id,
                   Trade.source.in_(("manual", "import"))))}
        for bt in broker.trades():
            if bt["trade_id"] in known:
                continue
            day = (datetime.fromisoformat(str(bt["time"])).date() if bt.get("time")
                   else now.date())
            if (bt["symbol"], bt["side"], bt["qty"], day) in manual:
                run.trades_skipped += 1
                notes.append(f"Skipped broker trade {bt['trade_id']}: matches a hand-entered "
                             "trade; check it isn't a duplicate.")
                continue
            db.add(Trade(portfolio_id=portfolio.id, broker_trade_id=bt["trade_id"],
                         symbol=bt["symbol"], exchange=bt["exchange"], side=bt["side"],
                         qty=bt["qty"], price=bt["price"], charges=Decimal("0"), trade_date=day,
                         source="broker"))
            run.trades_added += 1
        db.flush()

        # 2. holdings
        actions = corporate_actions(db)
        trades = ledger_trades(db, portfolio.id)
        book = Ledger.from_trades(trades, include_charges=False, actions=actions)
        holdings = broker.holdings()
        if broker.name == "mock" and not holdings:
            holdings = _mirror(book)
        for h in holdings:
            db.add(HoldingSnapshot(sync_run_id=run.id, symbol=h.symbol, exchange=h.exchange,
                                   isin=h.isin, quantity=h.quantity, t1_quantity=h.t1_quantity,
                                   free_quantity=h.free_quantity, average_price=h.average_price,
                                   last_price=h.last_price))

        # 3. reconcile
        theirs = {h.symbol: h for h in holdings}
        ours = {p.symbol: p for p in book.positions()}
        for sym in sorted(set(theirs) | set(ours)):
            q_ours = ours[sym].qty if sym in ours else 0
            q_theirs = theirs[sym].total_quantity if sym in theirs else 0
            if q_ours != q_theirs:
                run.breaks += _open_break(
                    db, portfolio.id, run, "quantity", sym, str(q_ours), str(q_theirs),
                    "Ledger and Zerodha disagree on quantity: a missing trade, a corporate "
                    "action, or a trade made outside the platform.")
            elif sym in ours and q_ours:
                a, b = ours[sym].avg_price, theirs[sym].average_price
                if abs(a - b) > AVG_TOLERANCE:
                    run.breaks += _open_break(
                        db, portfolio.id, run, "avg_price", sym, f"{a:.4f}", f"{b:.4f}",
                        "Average price differs by more than ₹0.05 (often a corporate action "
                        "or a trade entered at a different price).")
        run.status = "ok"
    except TokenExpired as e:
        run.status, run.message = "failed", f"Zerodha session expired: {e}"
    except BrokerError as e:
        run.status, run.message = "failed", str(e)[:500]
    if notes:
        run.message = (run.message + " " + " ".join(notes)).strip()
    audit.record(db, actor, "sync.run", f"portfolio:{portfolio.id}",
                 after={"status": run.status, "trades_added": run.trades_added,
                        "breaks": run.breaks, "source": status})
    return run
