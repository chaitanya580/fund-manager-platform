from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, oms
from app.api.deps import accessible_portfolio_ids, current_user, get_portfolio, require_roles
from app.api.serialize import s
from app.db import get_db
from app.models import Order, OrderEvent, PaperFill, Portfolio, Proposal, TradingHalt, User, utcnow

router = APIRouter(prefix="/api", tags=["orders"])
FM = require_roles("fund_manager")
STOPPERS = require_roles("admin", "fund_manager")  # PRD §8.3: both may use the kill switch


def order_out(db: Session, o: Order) -> dict:
    return {"id": o.id, "portfolio_id": o.portfolio_id,
            "portfolio": db.get(Portfolio, o.portfolio_id).name, "proposal_id": o.proposal_id,
            "mode": o.mode, "status": o.status, "symbol": o.symbol, "exchange": o.exchange,
            "side": o.side, "qty": o.qty, "filled_qty": o.filled_qty, "order_type": o.order_type,
            "product": o.product, "limit_price": s(o.limit_price),
            "avg_fill_price": s(o.avg_fill_price), "tag": o.tag,
            "idempotency_key": o.idempotency_key, "status_message": o.status_message,
            "created_by": o.created_by, "created_at": o.created_at.isoformat() + "Z",
            "expires_at": o.expires_at.isoformat() + "Z"}


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/proposals/{prop_id}/send")
def send(prop_id: int, db: Session = Depends(get_db), user: User = Depends(FM)):
    """Send an approved proposal as PAPER orders. There is no live mode."""
    prop = db.get(Proposal, prop_id)
    if prop is None:
        raise HTTPException(404, "Proposal not found")
    get_portfolio(db, user, prop.portfolio_id)
    return [order_out(db, o) for o in oms.send_proposal(db, prop, user)]


@router.get("/orders")
def orders(db: Session = Depends(get_db), user: User = Depends(require_roles(
        "admin", "fund_manager", "analyst"))):
    oms.match_paper_orders(db)
    ids = accessible_portfolio_ids(db, user)
    rows = db.scalars(select(Order).where(Order.portfolio_id.in_(ids))
                      .order_by(Order.id.desc()).limit(500))
    return [order_out(db, o) for o in rows]


@router.get("/orders/{oid}")
def order(oid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    o = db.get(Order, oid)
    if o is None or user.role == "client":
        raise HTTPException(404, "Order not found")
    get_portfolio(db, user, o.portfolio_id)
    events = db.scalars(select(OrderEvent).where(OrderEvent.order_id == oid)
                        .order_by(OrderEvent.id))
    fills = db.scalars(select(PaperFill).where(PaperFill.order_id == oid))
    return {**order_out(db, o), "checks": o.checks,
            "events": [{"status": e.status, "message": e.message, "source": e.source,
                        "at": e.at.isoformat() + "Z"} for e in events],
            "fills": [{"qty": f.qty, "price": s(f.price), "ltp_at_fill": s(f.ltp_at_fill),
                       "at": f.at.isoformat() + "Z"} for f in fills]}


@router.post("/orders/{oid}/cancel")
def cancel(oid: int, body: Reason, db: Session = Depends(get_db), user: User = Depends(FM)):
    o = db.get(Order, oid)
    if o is None:
        raise HTTPException(404, "Order not found")
    get_portfolio(db, user, o.portfolio_id)
    oms.cancel_order(db, o, user.email, body.reason)
    db.commit()
    return order_out(db, o)


# ------------------------------------------------------------------ kill switch
class HaltIn(Reason):
    portfolio_id: int | None = None  # None = every portfolio


def halt_out(db: Session, h: TradingHalt) -> dict:
    return {"id": h.id, "portfolio_id": h.portfolio_id,
            "portfolio": db.get(Portfolio, h.portfolio_id).name if h.portfolio_id else "ALL",
            "reason": h.reason, "by": h.by, "at": h.at.isoformat() + "Z",
            "resumed_by": h.resumed_by,
            "resumed_at": h.resumed_at.isoformat() + "Z" if h.resumed_at else None}


@router.get("/halts")
def halts(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(select(TradingHalt).order_by(TradingHalt.id.desc()).limit(100))
    ids = set(accessible_portfolio_ids(db, user))
    return [halt_out(db, h) for h in rows if h.portfolio_id is None or h.portfolio_id in ids]


@router.post("/halts", status_code=201)
def halt_on(body: HaltIn, db: Session = Depends(get_db), user: User = Depends(STOPPERS)):
    if body.portfolio_id is not None:
        get_portfolio(db, user, body.portfolio_id)
    elif user.role != "admin" and set(accessible_portfolio_ids(db, user)) != set(
            db.scalars(select(Portfolio.id))):
        raise HTTPException(403, "Only an admin, or a fund manager over every portfolio, "
                                 "can halt everything")
    h = oms.halt(db, body.portfolio_id, body.reason, user)
    db.commit()
    return halt_out(db, h)


@router.post("/halts/{hid}/resume")
def halt_off(hid: int, db: Session = Depends(get_db), user: User = Depends(STOPPERS)):
    h = db.get(TradingHalt, hid)
    if h is None or h.resumed_at:
        raise HTTPException(404, "No active halt with that id")
    if h.portfolio_id is not None:
        get_portfolio(db, user, h.portfolio_id)
    elif user.role != "admin":
        raise HTTPException(403, "Only an admin can lift a firm-wide halt")
    h.resumed_by, h.resumed_at = user.email, utcnow()
    audit.record(db, user.email, "halt.off", f"halt:{h.id}")
    db.commit()
    return halt_out(db, h)
