"""Live order tickets and read-only broker views (Phase 7). See app/live.py for the gates."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import live
from app.api.deps import accessible_portfolio_ids, current_user, get_portfolio, require_roles
from app.api.serialize import s
from app.broker.base import BrokerError, TokenExpired
from app.db import get_db
from app.models import LiveOrder, LiveOrderEvent, Portfolio, Proposal, User, utcnow
from app.services import broker_for

router = APIRouter(prefix="/api", tags=["live"])
STAFF = require_roles("admin", "fund_manager", "analyst")
FM = require_roles("fund_manager")
CONFIRMERS = require_roles("admin", "fund_manager")


def ticket_out(db: Session, t: LiveOrder, events: bool = False) -> dict:
    out = {"id": t.id, "portfolio_id": t.portfolio_id,
           "portfolio": db.get(Portfolio, t.portfolio_id).name, "proposal_id": t.proposal_id,
           "status": t.status, "symbol": t.symbol, "exchange": t.exchange, "side": t.side,
           "qty": t.qty, "filled_qty": t.filled_qty, "order_type": t.order_type,
           "product": t.product, "validity": t.validity, "limit_price": s(t.limit_price),
           "avg_fill_price": s(t.avg_fill_price), "tag": t.tag,
           "broker_order_id": t.broker_order_id, "status_message": t.status_message,
           "checks": t.checks, "phrase": live.phrase(t), "prepared_by": t.prepared_by,
           "prepared_at": t.prepared_at.isoformat() + "Z", "confirmed_by": t.confirmed_by,
           "confirmed_at": t.confirmed_at.isoformat() + "Z" if t.confirmed_at else None,
           "expires_at": t.expires_at.isoformat() + "Z"}
    if events:
        out["events"] = [{"status": e.status, "message": e.message, "actor": e.actor,
                          "at": e.at.isoformat() + "Z"} for e in db.scalars(
            select(LiveOrderEvent).where(LiveOrderEvent.live_order_id == t.id)
            .order_by(LiveOrderEvent.id))]
    return out


def _ticket(db: Session, user: User, tid: int) -> LiveOrder:
    t = db.get(LiveOrder, tid)
    if t is None:
        raise HTTPException(404, "Ticket not found")
    get_portfolio(db, user, t.portfolio_id)
    return t


def _proposal(db: Session, user: User, prop_id: int) -> Proposal:
    prop = db.get(Proposal, prop_id)
    if prop is None:
        raise HTTPException(404, "Proposal not found")
    get_portfolio(db, user, prop.portfolio_id)
    return prop


@router.get("/live/status")
def live_status(user: User = Depends(current_user)):
    return live.status(user)


@router.get("/proposals/{prop_id}/live-tickets")
def proposal_tickets(prop_id: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    prop = _proposal(db, user, prop_id)
    rows = list(db.scalars(select(LiveOrder).where(LiveOrder.proposal_id == prop.id)
                           .order_by(LiveOrder.id)))
    live.expire_due(db, rows)
    db.commit()
    return [ticket_out(db, t, events=True) for t in rows]


@router.post("/proposals/{prop_id}/live-tickets", status_code=201)
def prepare(prop_id: int, db: Session = Depends(get_db), user: User = Depends(FM)):
    return [ticket_out(db, t, events=True)
            for t in live.prepare(db, _proposal(db, user, prop_id), user)]


@router.get("/live-orders")
def list_tickets(portfolio_id: int | None = None, db: Session = Depends(get_db),
                 user: User = Depends(STAFF)):
    ids = accessible_portfolio_ids(db, user)
    if portfolio_id is not None:
        ids = [i for i in ids if i == portfolio_id]
    rows = list(db.scalars(select(LiveOrder).where(LiveOrder.portfolio_id.in_(ids))
                           .order_by(LiveOrder.id.desc()).limit(500)))
    live.expire_due(db, rows)
    db.commit()
    return [ticket_out(db, t) for t in rows]


@router.get("/live-orders/{tid}")
def get_ticket(tid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    return ticket_out(db, _ticket(db, user, tid), events=True)


class ConfirmIn(BaseModel):
    phrase: str = Field(min_length=1, max_length=100)


@router.post("/live-orders/{tid}/confirm")
def confirm(tid: int, body: ConfirmIn, db: Session = Depends(get_db),
            user: User = Depends(CONFIRMERS)):
    return ticket_out(db, live.confirm(db, _ticket(db, user, tid), user, body.phrase), events=True)


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/live-orders/{tid}/cancel")
def cancel(tid: int, body: Reason, db: Session = Depends(get_db),
           user: User = Depends(CONFIRMERS)):
    t = _ticket(db, user, tid)
    live.cancel(db, t, user, body.reason)
    return ticket_out(db, t, events=True)


@router.post("/portfolios/{pid}/live-orders/refresh")
def refresh(pid: int, db: Session = Depends(get_db), user: User = Depends(CONFIRMERS)):
    p = get_portfolio(db, user, pid)
    try:
        return {"changed": live.refresh(db, p, user.email)}
    except BrokerError as e:
        raise HTTPException(502, str(e)) from e


# ------------------------------------------------------------- read-only broker views
VIEWS = ("positions", "orders", "margins")


@router.get("/portfolios/{pid}/broker/{view}")
def broker_view(pid: int, view: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    """Positions, today's orders or funds straight from the broker, with the time they were read.
    Under the mock broker these are empty: no real account is connected."""
    if view not in VIEWS:
        raise HTTPException(404, "Unknown view")
    p = get_portfolio(db, user, pid)
    broker, st = broker_for(db, p)
    fetched = utcnow().isoformat() + "Z"
    if broker is None:
        return {"source": st, "fetched_at": fetched, "data": None,
                "note": "Zerodha login required for this portfolio (daily)."}
    try:
        data = getattr(broker, view)()
    except TokenExpired:
        return {"source": "login_required", "fetched_at": fetched, "data": None,
                "note": "Zerodha session expired; log in again."}
    except BrokerError as e:
        raise HTTPException(502, str(e)) from e
    note = ("Mock broker: no Zerodha account is connected, so there is nothing to show."
            if st == "mock" else "Read from Zerodha Kite at the time shown.")
    def clean(r: dict) -> dict:
        return {k: s(v) if isinstance(v, Decimal) else v for k, v in r.items()}
    if isinstance(data, dict):
        data = clean(data)
    elif isinstance(data, list):
        data = [clean(r) for r in data]
    return {"source": st, "fetched_at": fetched, "data": data, "note": note}
