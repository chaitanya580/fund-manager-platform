from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import proposals as svc
from app.api.deps import accessible_portfolio_ids, current_user, get_portfolio, require_roles
from app.api.serialize import s
from app.api.tax import sale_tax
from app.db import get_db
from app.domain.tools import ToolError
from app.models import Order, Portfolio, Proposal, ProposalEvent, ProposalLine, User
from app.config import get_settings
from app.domain.impact import LineIn, proposal_impact
from app.oms import OPEN_STATES
from app.services import load_state
from app.toolrun import KIND_LABELS, ToolParams

router = APIRouter(prefix="/api", tags=["proposals"])
ANALYSTS = require_roles("fund_manager", "analyst")


class CreateIn(BaseModel):
    params: ToolParams
    rationale: str = Field(default="", max_length=2000)


class ActIn(BaseModel):
    comment: str = Field(default="", max_length=2000)


def execution_status(orders: list[Order]) -> str | None:
    """How the proposal's paper orders stand: None until sent."""
    if not orders:
        return None
    if all(o.status == "FILLED" for o in orders):
        return "executed"
    if any(o.filled_qty > 0 for o in orders):
        return "partially_filled"
    if any(o.status in OPEN_STATES for o in orders):
        return "working"
    if all(o.status == "REJECTED" for o in orders):
        return "rejected"
    return "cancelled"  # cancelled or expired without a fill


def impact_out(db: Session, p: Proposal, lines: list[ProposalLine]) -> dict | None:
    """Before/after weights and risks at current prices; None once the proposal is closed."""
    if p.status not in svc.OPEN:
        return None
    port = db.get(Portfolio, p.portfolio_id)
    st = load_state(db, port)
    try:
        im = proposal_impact(
            st.valuation, st.ledger,
            [LineIn(ln.symbol, ln.side, ln.qty, ln.ref_price) for ln in lines],
            max_stock_pct=port.max_stock_pct, cash_floor_pct=port.cash_floor_pct,
            limit_band_pct=get_settings().limit_band_pct, on=date.today())
    except Exception:  # noqa: BLE001 - impact is advisory; never block the proposal screen
        return None
    try:
        tax = sale_tax(db, st.ledger, [(ln.symbol, ln.qty, ln.ref_price) for ln in lines
                                       if ln.side == "SELL"])
    except ValueError:
        tax = None
    return {
        "tax": tax,
        "lines": [{"symbol": x.symbol, "side": x.side, "qty": x.qty, "price": s(x.price),
                   "price_basis": x.price_basis, "value": s(x.value), "qty_before": x.qty_before,
                   "qty_after": x.qty_after, "weight_before": s(x.weight_before),
                   "weight_after": s(x.weight_after), "target": s(x.target),
                   "deviation_before": s(x.deviation_before),
                   "deviation_after": s(x.deviation_after), "drift_pct": s(x.drift_pct),
                   "short_term_qty": x.short_term_qty, "long_term_qty": x.long_term_qty,
                   "turns_long_soon_qty": x.turns_long_soon_qty,
                   "fifo_realised": s(x.fifo_realised)} for x in im.lines],
        "cash_before": s(im.cash_before), "cash_after": s(im.cash_after),
        "cash_pct_before": s(im.cash_pct_before), "cash_pct_after": s(im.cash_pct_after),
        "total_before": s(im.total_before), "total_after": s(im.total_after),
        "buys": s(im.buys), "sells": s(im.sells), "costs_note": im.costs_note,
        "risks": [{"level": r.level, "code": r.code, "message": r.message, "symbol": r.symbol}
                  for r in im.risks],
        "price_source": st.price_source,
    }


def summary(db: Session, p: Proposal) -> dict:
    lines = list(db.scalars(select(ProposalLine).where(ProposalLine.proposal_id == p.id)))
    orders = list(db.scalars(select(Order).where(Order.proposal_id == p.id)))
    return {
        "id": p.id, "portfolio_id": p.portfolio_id,
        "portfolio": db.get(Portfolio, p.portfolio_id).name, "kind": p.kind,
        "kind_label": KIND_LABELS.get(p.kind, p.kind), "status": p.status,
        "created_by": p.created_by, "created_at": p.created_at.isoformat() + "Z",
        "expires_at": p.expires_at.isoformat() + "Z" if p.expires_at else None,
        "lines": len(lines), "value": s(svc.lines_value(lines)),
        "expected_realised": s(sum((ln.expected_realised for ln in lines), 0)),
        "ready_to_send": svc.ready_to_send(db, p),
        "execution": execution_status(orders),
        "rationale": db.scalar(select(ProposalEvent.comment).where(
            ProposalEvent.proposal_id == p.id, ProposalEvent.action == "created")
            .order_by(ProposalEvent.id).limit(1)) or "",
    }


@router.post("/portfolios/{pid}/proposals", status_code=201)
def create(pid: int, body: CreateIn, db: Session = Depends(get_db),
           user: User = Depends(ANALYSTS)):
    st = load_state(db, get_portfolio(db, user, pid))
    try:
        prop = svc.create(db, st, body.params, user, body.rationale)
    except ToolError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return {"id": prop.id}


@router.get("/proposals")
def list_proposals(status: Literal["open", "all"] = "open", db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    ids = accessible_portfolio_ids(db, user)
    q = select(Proposal).where(Proposal.portfolio_id.in_(ids)).order_by(Proposal.id.desc())
    props = list(db.scalars(q.limit(500)))
    for p in props:
        svc.expire_if_due(db, p)
    db.commit()
    if status == "open":
        props = [p for p in props if p.status in svc.OPEN]
    if user.role == "client":  # clients see only what reached approval
        props = [p for p in props if p.status in ("approved", "sent")]
    return [summary(db, p) for p in props]


def _get(db: Session, user: User, prop_id: int) -> Proposal:
    p = db.get(Proposal, prop_id)
    if p is None:
        raise HTTPException(404, "Proposal not found")
    get_portfolio(db, user, p.portfolio_id)  # access check
    if user.role == "client" and p.status not in ("approved", "sent"):
        raise HTTPException(404, "Proposal not found")
    return p


@router.get("/proposals/{prop_id}")
def detail(prop_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = _get(db, user, prop_id)
    svc.expire_if_due(db, p)
    db.commit()
    lines = list(db.scalars(select(ProposalLine).where(ProposalLine.proposal_id == p.id)
                            .order_by(ProposalLine.id)))
    events = db.scalars(select(ProposalEvent).where(ProposalEvent.proposal_id == p.id)
                        .order_by(ProposalEvent.id))
    port = db.get(Portfolio, p.portfolio_id)
    orders = db.scalars(select(Order).where(Order.proposal_id == p.id))
    return {
        **summary(db, p), "params": p.params, "notes": p.notes, "maker": svc.maker(db, p),
        "decided_by": p.decided_by, "trigger_id": p.trigger_id,
        "analyst_review_required": port.analyst_review_required,
        "client_consent_required": port.client_consent_required,
        "consented": svc.consented(db, p),
        "lines_detail": [{"id": ln.id, "symbol": ln.symbol, "side": ln.side, "qty": ln.qty,
                          "ref_price": s(ln.ref_price), "value": s(ln.ref_price * ln.qty),
                          "expected_realised": s(ln.expected_realised), "reason": ln.reason}
                         for ln in lines],
        "events": [{"action": e.action, "actor": e.actor, "role": e.actor_role,
                    "comment": e.comment, "at": e.at.isoformat() + "Z"} for e in events],
        "actions": svc.allowed_actions(db, p, user),
        "orders": [o.id for o in orders],
        "impact": impact_out(db, p, lines),
    }


@router.post("/proposals/{prop_id}/{action}")
def act(prop_id: int, action: Literal["submit", "review", "approve", "reject", "cancel",
                                      "consent"],
        body: ActIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = _get(db, user, prop_id)
    svc.act(db, p, user, action, body.comment)
    db.commit()
    return {"status": p.status}
