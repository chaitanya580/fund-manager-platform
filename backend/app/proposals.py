"""Proposal workflow (PRD §9.2): draft -> submitted -> [reviewed] -> approved -> [consented].

Maker-checker: whoever made the proposal (the creator, or for a rule-raised draft the person who
submitted it) can never approve it. Approval is not an order: orders are a separate, paper-only
step (app/oms.py).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.clock import next_close
from app.domain.tools import Preview
from app.models import (Portfolio, Proposal, ProposalEvent, ProposalLine, ReconBreak, User,
                        utcnow)
from app.services import PortfolioState
from app.toolrun import ToolParams, run_tool

OPEN = ("draft", "submitted", "reviewed", "approved")
FINAL = ("rejected", "cancelled", "expired", "sent")


def open_breaks(db: Session, portfolio_id: int) -> list[ReconBreak]:
    return list(db.scalars(select(ReconBreak).where(ReconBreak.portfolio_id == portfolio_id,
                                                    ReconBreak.resolved_at.is_(None))))


def event(db: Session, prop: Proposal, action: str, actor: str, role: str, comment: str = "",
          checks=None) -> None:
    db.add(ProposalEvent(proposal_id=prop.id, action=action, actor=actor, actor_role=role,
                         comment=comment, checks=checks))


def create_from_preview(db: Session, portfolio: Portfolio, params: ToolParams, prev: Preview,
                        actor: str, role: str, rationale: str = "",
                        trigger_id: int | None = None) -> Proposal:
    if breaks := open_breaks(db, portfolio.id):
        raise HTTPException(409, f"Portfolio has {len(breaks)} open reconciliation break(s); "
                                 "resolve them before new proposals")
    if not prev.lines:
        raise HTTPException(422, "Nothing to propose: the simulator returned no trades")
    prop = Proposal(portfolio_id=portfolio.id, kind=params.kind,
                    params=params.model_dump(mode="json"), status="draft", created_by=actor,
                    notes=[*([rationale] if rationale else []), *prev.notes],
                    trigger_id=trigger_id)
    db.add(prop)
    db.flush()
    for ln in prev.lines:
        db.add(ProposalLine(proposal_id=prop.id, symbol=ln.symbol, side=ln.side, qty=ln.qty,
                            ref_price=ln.price, reason=ln.reason,
                            expected_realised=ln.expected_realised))
    event(db, prop, "created", actor, role, rationale)
    audit.record(db, actor, "proposal.create", f"proposal:{prop.id}",
                 after={"kind": params.kind, "lines": [(ln.symbol, ln.side, ln.qty)
                                                      for ln in prev.lines]})
    return prop


def create(db: Session, st: PortfolioState, params: ToolParams, user: User,
           rationale: str) -> Proposal:
    if st.valuation.missing_prices:
        raise HTTPException(409, "Prices missing for " + ", ".join(st.valuation.missing_prices))
    return create_from_preview(db, st.portfolio, params, run_tool(db, st, params), user.email,
                               user.role, rationale)


def maker(db: Session, prop: Proposal) -> str:
    """The person accountable for the proposal: its human creator, else whoever submitted it."""
    if not prop.created_by.startswith("rule:"):
        return prop.created_by
    sub = db.scalar(select(ProposalEvent).where(ProposalEvent.proposal_id == prop.id,
                                                ProposalEvent.action == "submitted"))
    return sub.actor if sub else prop.created_by


def expire_if_due(db: Session, prop: Proposal, now: datetime | None = None) -> None:
    if prop.status in OPEN and prop.expires_at and prop.expires_at <= (now or utcnow()):
        prop.status = "expired"
        event(db, prop, "expired", "system", "system")
        audit.record(db, "system", "proposal.expire", f"proposal:{prop.id}")


def allowed_actions(db: Session, prop: Proposal, user: User) -> list[str]:
    p = db.get(Portfolio, prop.portfolio_id)
    r, me, mk = user.role, user.email, maker(db, prop)
    acts = []
    if prop.status == "draft" and r in ("fund_manager", "analyst"):
        acts.append("submit")
    if prop.status == "submitted" and p.analyst_review_required and r == "analyst" and me != mk:
        acts.append("review")
    ready = prop.status == "reviewed" or (prop.status == "submitted"
                                          and not p.analyst_review_required)
    if ready and r == "fund_manager" and me != mk:
        acts.append("approve")
    if prop.status in ("submitted", "reviewed") and r in ("fund_manager", "analyst") and me != mk:
        acts.append("reject")
    if prop.status in OPEN and r in ("fund_manager", "analyst") and (
            me == mk or me == prop.created_by or r == "fund_manager"):
        acts.append("cancel")
    if (prop.status == "approved" and p.client_consent_required and r == "client"
            and not consented(db, prop)):
        acts.append("consent")
    return acts


def consented(db: Session, prop: Proposal) -> bool:
    return db.scalar(select(ProposalEvent.id).where(ProposalEvent.proposal_id == prop.id,
                                                    ProposalEvent.action == "consented")) is not None


def ready_to_send(db: Session, prop: Proposal) -> bool:
    p = db.get(Portfolio, prop.portfolio_id)
    return prop.status == "approved" and (not p.client_consent_required or consented(db, prop))


def act(db: Session, prop: Proposal, user: User, action: str, comment: str) -> None:
    expire_if_due(db, prop)
    if action not in allowed_actions(db, prop, user):
        why = ("the maker of a proposal cannot approve or reject it"
               if action in ("approve", "reject", "review") and user.email == maker(db, prop)
               else f"cannot {action} a {prop.status} proposal as {user.role}")
        raise HTTPException(409, why[0].upper() + why[1:])
    if action == "reject" and not comment.strip():
        raise HTTPException(422, "Give a reason when rejecting")
    now = utcnow()
    before = prop.status
    if action == "submit":
        if open_breaks(db, prop.portfolio_id):
            raise HTTPException(409, "Portfolio has open reconciliation breaks")
        prop.status, prop.submitted_at, prop.expires_at = "submitted", now, next_close(now)
    elif action == "review":
        prop.status = "reviewed"
    elif action == "approve":
        prop.status, prop.decided_at, prop.decided_by = "approved", now, user.email
    elif action == "reject":
        prop.status, prop.decided_at, prop.decided_by = "rejected", now, user.email
    elif action == "cancel":
        prop.status = "cancelled"
    # "consent" keeps status approved; the event is the record.
    event(db, prop, {"submit": "submitted", "review": "reviewed", "approve": "approved",
                     "reject": "rejected", "cancel": "cancelled",
                     "consent": "consented"}[action], user.email, user.role, comment)
    audit.record(db, user.email, f"proposal.{action}", f"proposal:{prop.id}",
                 before={"status": before}, after={"status": prop.status, "comment": comment})


def lines_value(lines: list[ProposalLine]) -> Decimal:
    return sum((ln.ref_price * ln.qty for ln in lines), Decimal(0))
