from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import proposals as svc
from app.api.deps import accessible_portfolio_ids, current_user, get_portfolio, require_roles
from app.api.serialize import s
from app.db import get_db
from app.domain.tools import ToolError
from app.models import Order, Portfolio, Proposal, ProposalEvent, ProposalLine, User
from app.services import load_state
from app.toolrun import KIND_LABELS, ToolParams

router = APIRouter(prefix="/api", tags=["proposals"])
ANALYSTS = require_roles("fund_manager", "analyst")


class CreateIn(BaseModel):
    params: ToolParams
    rationale: str = Field(default="", max_length=2000)


class ActIn(BaseModel):
    comment: str = Field(default="", max_length=2000)


def summary(db: Session, p: Proposal) -> dict:
    lines = list(db.scalars(select(ProposalLine).where(ProposalLine.proposal_id == p.id)))
    return {
        "id": p.id, "portfolio_id": p.portfolio_id,
        "portfolio": db.get(Portfolio, p.portfolio_id).name, "kind": p.kind,
        "kind_label": KIND_LABELS.get(p.kind, p.kind), "status": p.status,
        "created_by": p.created_by, "created_at": p.created_at.isoformat() + "Z",
        "expires_at": p.expires_at.isoformat() + "Z" if p.expires_at else None,
        "lines": len(lines), "value": s(svc.lines_value(lines)),
        "expected_realised": s(sum((ln.expected_realised for ln in lines), 0)),
        "ready_to_send": svc.ready_to_send(db, p),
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
    lines = db.scalars(select(ProposalLine).where(ProposalLine.proposal_id == p.id)
                       .order_by(ProposalLine.id))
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
    }


@router.post("/proposals/{prop_id}/{action}")
def act(prop_id: int, action: Literal["submit", "review", "approve", "reject", "cancel",
                                      "consent"],
        body: ActIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = _get(db, user, prop_id)
    svc.act(db, p, user, action, body.comment)
    db.commit()
    return {"status": p.status}
