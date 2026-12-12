"""Live Zerodha order tickets (Phase 7). The ONLY code path that can call Broker.place_order.

Gates, in order (each refusal is recorded in the ticket history and the audit log):
  1. An approved proposal (maker != checker, client consent if required) that was not already
     sent as paper orders. A fund manager prepares one ticket per line (LIMIT, CNC, DAY).
  2. Confirmation by a person listed in FMP_LIVE_AUTHORISED_USERS who did not prepare the ticket,
     typing the exact order phrase (e.g. "SELL 12 STOCKA AT 1320.00").
  3. FMP_LIVE_ORDERS_ENABLED must be on (default OFF), with the Zerodha broker and a valid daily
     login. With it off, confirmation is refused and nothing is sent.
  4. Fresh pre-trade checks (kill switch, market hours, price drift, caps, quantity, cash floor)
     plus available funds from /user/margins for buys.
Then the ticket is committed as SENDING before the request (PRD §9.3), and Kite's answer is
recorded. A successful answer means Kite accepted the order, not that it executed; status comes
from `refresh` (GET /orders). A timeout is UNKNOWN: never re-sent automatically.

[Verified] Not exercised against a real Zerodha account. Do not enable before that validation and
compliance sign-off.
"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, oms
from app import proposals as props
from app.broker.base import BrokerError, OrderUnknown, TokenExpired
from app.clock import next_close
from app.config import get_settings
from app.models import (Alert, LiveOrder, LiveOrderEvent, Order, Portfolio, Proposal, ProposalLine,
                        User, utcnow)
from app.services import broker_for

ACTIVE = ("SENDING", "SENT", "OPEN", "UNKNOWN")
DONE = ("CANCELLED", "EXPIRED", "COMPLETE", "REJECTED")
KITE_STATUS = {"COMPLETE": "COMPLETE", "REJECTED": "REJECTED", "CANCELLED": "CANCELLED"}


def phrase(t: LiveOrder) -> str:
    return f"{t.side} {t.qty} {t.symbol} AT {t.limit_price:.2f}"


def status(user: User | None = None) -> dict:
    s = get_settings()
    reasons = []
    if not s.live_orders_enabled:
        reasons.append("FMP_LIVE_ORDERS_ENABLED is off (default). Live sending is disabled.")
    if s.broker != "kite":
        reasons.append(f"Broker is '{s.broker}', not Zerodha: no real account is connected.")
    if not s.live_authorised:
        reasons.append("No one is listed in FMP_LIVE_AUTHORISED_USERS.")
    return {"enabled": s.live_orders_enabled and s.broker == "kite", "broker": s.broker,
            "authorised": bool(user and user.email.lower() in s.live_authorised),
            "reasons": reasons, "validated_on_real_account": False}


def _event(db: Session, t: LiveOrder, st: str, actor: str, msg: str = "") -> None:
    db.add(LiveOrderEvent(live_order_id=t.id, status=st, message=msg, actor=actor, at=utcnow()))


def expire_due(db: Session, tickets: list[LiveOrder]) -> None:
    now = utcnow()
    for t in tickets:
        if t.status == "PREPARED" and t.expires_at <= now:
            t.status, t.status_message = "EXPIRED", "Not confirmed before the 15:30 close"
            _event(db, t, "EXPIRED", "system", t.status_message)


def prepare(db: Session, prop: Proposal, user: User) -> list[LiveOrder]:
    existing = list(db.scalars(select(LiveOrder).where(LiveOrder.proposal_id == prop.id,
                                                       LiveOrder.status != "CANCELLED")))
    if existing:
        return existing
    if user.role != "fund_manager":
        raise HTTPException(403, "Only a fund manager can prepare live order tickets")
    if db.scalar(select(Order.id).where(Order.proposal_id == prop.id).limit(1)):
        raise HTTPException(409, "This proposal was already sent as paper orders")
    props.expire_if_due(db, prop)
    if not props.ready_to_send(db, prop):
        raise HTTPException(409, f"Proposal is {prop.status}; it must be approved"
                                 " (and consented, if required)")
    now = utcnow()
    lines = list(db.scalars(select(ProposalLine).where(ProposalLine.proposal_id == prop.id)))
    checks, prices = oms.pre_trade_checks(db, prop, lines, now)
    report = [asdict(c) for c in checks]
    # Market hours are re-checked at confirmation; every other check must pass now.
    failed = [c for c in report if not c["ok"] and c["name"] != "market hours"]
    if failed:
        audit.record(db, user.email, "live.prepare_blocked", f"proposal:{prop.id}", after=failed)
        db.commit()
        raise HTTPException(409, {"message": "Pre-trade checks failed; no ticket was prepared.",
                                  "checks": report})
    out = []
    for ln in lines:
        t = LiveOrder(portfolio_id=prop.portfolio_id, proposal_id=prop.id, proposal_line_id=ln.id,
                      idempotency_key=f"live-pl-{ln.id}", tag=f"FMPL{ln.id}"[:20],
                      status="PREPARED", symbol=ln.symbol, exchange="NSE", side=ln.side,
                      qty=ln.qty, filled_qty=0, order_type="LIMIT", product="CNC", validity="DAY",
                      limit_price=prices[ln.id],
                      checks=[c for c in report if c["symbol"] in (None, ln.symbol)],
                      status_message="Awaiting confirmation by an authorised person",
                      prepared_by=user.email, prepared_at=now, expires_at=next_close(now))
        db.add(t)
        db.flush()
        _event(db, t, "PREPARED", user.email, f"limit ₹{t.limit_price}")
        out.append(t)
    props.event(db, prop, "live_prepared", user.email, user.role, checks=report)
    audit.record(db, user.email, "live.prepare", f"proposal:{prop.id}",
                 after=[(t.symbol, t.side, t.qty, str(t.limit_price)) for t in out])
    db.commit()
    return out


def _refuse(db: Session, t: LiveOrder, user: User, code: int, msg: str, detail=None):
    _event(db, t, "BLOCKED", user.email, msg)
    audit.record(db, user.email, "live.blocked", f"live_order:{t.id}", after={"reason": msg})
    db.commit()
    raise HTTPException(code, detail or msg)


def confirm(db: Session, t: LiveOrder, user: User, typed: str) -> LiveOrder:
    s = get_settings()
    expire_due(db, [t])
    if t.status != "PREPARED":
        db.commit()
        raise HTTPException(409, f"Ticket is {t.status}")
    if user.email.lower() not in s.live_authorised:
        _refuse(db, t, user, 403, "You are not authorised to confirm live orders")
    if user.email == t.prepared_by:
        _refuse(db, t, user, 409, "A second authorised person must confirm the ticket")
    if typed.strip().upper() != phrase(t).upper():
        raise HTTPException(422, f"Type exactly: {phrase(t)}")
    if not s.live_orders_enabled:
        _refuse(db, t, user, 409, "Live orders are disabled (FMP_LIVE_ORDERS_ENABLED is off). "
                                  "Nothing was sent to Zerodha.")
    p = db.get(Portfolio, t.portfolio_id)
    broker, st = broker_for(db, p)
    if st != "kite" or not hasattr(broker, "place_order"):
        _refuse(db, t, user, 409, "No live Zerodha session for this portfolio; log in first")
    prop = db.get(Proposal, t.proposal_id)
    line = db.get(ProposalLine, t.proposal_line_id)
    now = utcnow()
    checks, prices = oms.pre_trade_checks(db, prop, [line], now)
    report = [asdict(c) for c in checks]
    if t.side == "BUY":
        try:
            funds = broker.margins()["net"]
            need = prices.get(line.id, t.limit_price) * t.qty
            report.append({"name": "funds", "ok": need <= funds, "symbol": t.symbol,
                           "detail": f"₹{need:,.2f} vs ₹{funds:,.2f} available (Kite margins)"})
        except BrokerError as e:
            report.append({"name": "funds", "ok": False, "symbol": t.symbol,
                           "detail": f"could not read funds: {e}"})
    if not all(c["ok"] for c in report):
        t.checks = report
        _refuse(db, t, user, 409, "Pre-trade checks failed at confirmation",
                {"message": "Pre-trade checks failed; nothing was sent.", "checks": report})
    t.limit_price = prices.get(line.id, t.limit_price)
    t.checks, t.status, t.confirmed_by, t.confirmed_at = report, "SENDING", user.email, now
    t.status_message = "Sending to Zerodha"
    _event(db, t, "SENDING", user.email, phrase(t))
    audit.record(db, user.email, "live.confirm", f"live_order:{t.id}",
                 after={"order": phrase(t), "tag": t.tag})
    db.commit()  # the row exists before the request leaves (PRD §9.3)
    try:
        t.broker_order_id = broker.place_order(symbol=t.symbol, exchange=t.exchange, side=t.side,
                                               qty=t.qty, price=t.limit_price, tag=t.tag)
        t.status, t.status_message = "SENT", "Accepted by Kite; not yet executed"
    except OrderUnknown as e:
        t.status = "UNKNOWN"
        t.status_message = f"{e}. Do NOT resend: refresh to look the order up by tag {t.tag}."
        db.add(Alert(portfolio_id=t.portfolio_id, kind="order",
                     message=f"Live order {t.tag} state unknown; check Kite before any action"))
    except TokenExpired as e:
        t.status, t.status_message = "REJECTED", f"Zerodha session expired: {e}"
    except BrokerError as e:
        t.status, t.status_message = "REJECTED", f"Kite refused: {e}"
    _event(db, t, t.status, "kite", t.status_message)
    audit.record(db, user.email, f"live.{t.status.lower()}", f"live_order:{t.id}",
                 after={"broker_order_id": t.broker_order_id, "message": t.status_message})
    db.commit()
    return t


def cancel(db: Session, t: LiveOrder, user: User, reason: str) -> None:
    if t.status != "PREPARED":
        raise HTTPException(409, f"Ticket is {t.status}; a sent order is cancelled in Kite")
    t.status, t.status_message = "CANCELLED", reason
    _event(db, t, "CANCELLED", user.email, reason)
    audit.record(db, user.email, "live.cancel", f"live_order:{t.id}", after={"reason": reason})
    db.commit()


def refresh(db: Session, p: Portfolio, actor: str) -> int:
    """Update active tickets from GET /orders. UNKNOWN tickets are matched by tag."""
    tickets = list(db.scalars(select(LiveOrder).where(LiveOrder.portfolio_id == p.id,
                                                      LiveOrder.status.in_(ACTIVE))))
    expire_due(db, list(db.scalars(select(LiveOrder).where(LiveOrder.portfolio_id == p.id,
                                                           LiveOrder.status == "PREPARED"))))
    if not tickets:
        db.commit()
        return 0
    broker, st = broker_for(db, p)
    if st != "kite":
        db.commit()
        raise HTTPException(409, "No live Zerodha session for this portfolio")
    rows = broker.orders()
    by_id = {r["order_id"]: r for r in rows}
    by_tag = {r["tag"]: r for r in rows if r["tag"]}
    changed = 0
    for t in tickets:
        r = by_id.get(t.broker_order_id or "") or by_tag.get(t.tag)
        if r is None:
            if t.status == "UNKNOWN":
                t.status_message = (f"Not found in today's Kite orders by tag {t.tag}. Check Kite "
                                    "manually; do not resend.")
            continue
        new = KITE_STATUS.get(r["status"], "OPEN")
        t.broker_order_id = t.broker_order_id or r["order_id"]
        if (new, r["filled_quantity"]) != (t.status, t.filled_qty):
            t.status, t.filled_qty = new, r["filled_quantity"]
            t.avg_fill_price = r["average_price"] or None
            t.status_message = r["status_message"] or r["status"]
            _event(db, t, new, "kite", f"{r['status']}; filled {r['filled_quantity']}/{t.qty}")
            changed += 1
    if changed:
        audit.record(db, actor, "live.refresh", f"portfolio:{p.id}", after={"changed": changed})
    db.commit()
    return changed
