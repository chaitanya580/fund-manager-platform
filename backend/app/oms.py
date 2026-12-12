"""Paper order management (PRD §9). Nothing here can reach a broker: orders are mode='paper',
enforced by a database CHECK, and fills are simulated against live (or mock) prices.

Paper fills live in paper_fills, never in trades, so the real ledger and reconciliation are
untouched; the "paper book" view overlays them on the real ledger.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, time
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import audit
from app import proposals as props
from app.clock import IST, market_open, next_close, session_day, to_utc_naive
from app.config import get_settings
from app.domain.money import HUNDRED, ZERO
from app.models import (LiveOrder, Order, OrderEvent, PaperFill, Portfolio, Proposal, ProposalLine,
                        TradingHalt, User, utcnow)
from app.services import load_state
from app.toolrun import trend_and_volume

OPEN_STATES = ("PENDING_SEND", "SENT", "OPEN")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    symbol: str | None = None


def active_halt(db: Session, portfolio_id: int) -> TradingHalt | None:
    return db.scalar(select(TradingHalt).where(
        TradingHalt.resumed_at.is_(None),
        or_(TradingHalt.portfolio_id.is_(None), TradingHalt.portfolio_id == portfolio_id))
        .limit(1))


def _today_value(db: Session, portfolio_id: int, now: datetime) -> Decimal:
    """Value of today's paper orders that are live or filled, for the daily cap."""
    start = to_utc_naive(datetime.combine(session_day(now), time.min, tzinfo=IST))
    rows = db.scalars(select(Order).where(Order.portfolio_id == portfolio_id,
                                          Order.created_at >= start,
                                          Order.status.in_([*OPEN_STATES, "FILLED"])))
    return sum((o.limit_price * o.qty for o in rows), ZERO)


def pre_trade_checks(db: Session, prop: Proposal, lines: list[ProposalLine],
                     now: datetime) -> tuple[list[Check], dict[int, Decimal]]:
    """Run every PRD §9.1 check for every line, on fresh prices. Returns checks and the limit
    price per line. Sells are checked first and their proceeds may fund the buys (assumption:
    Zerodha credits same-day sale proceeds for buying; client to confirm)."""
    s = get_settings()
    p = db.get(Portfolio, prop.portfolio_id)
    paper = load_state(db, p, paper=True)
    v = paper.valuation
    checks: list[Check] = []
    add = lambda name, ok, detail, sym=None: checks.append(Check(name, ok, detail, sym))  # noqa

    halt = active_halt(db, p.id)
    add("kill switch", halt is None, f"halted by {halt.by}: {halt.reason}" if halt else "off")
    hours_ok = market_open(now) or s.paper_ignore_market_hours
    add("market hours", hours_ok, "09:15–15:30 IST, weekdays" + (
        " (bypassed for paper in development)" if s.paper_ignore_market_hours else ""))
    add("prices", not v.missing_prices and paper.price_error is None,
        f"live prices from {paper.price_source}" if not v.missing_prices
        else "missing: " + ", ".join(v.missing_prices))

    open_sells: dict[str, int] = {}
    for o in db.scalars(select(Order).where(Order.portfolio_id == p.id, Order.side == "SELL",
                                            Order.status.in_(OPEN_STATES))):
        open_sells[o.symbol] = open_sells.get(o.symbol, 0) + o.qty - o.filled_qty
    open_buys = sum((o.limit_price * (o.qty - o.filled_qty) for o in db.scalars(
        select(Order).where(Order.portfolio_id == p.id, Order.side == "BUY",
                            Order.status.in_(OPEN_STATES)))), ZERO)

    rows = {r.symbol: r for r in v.rows}
    floor_value = v.total_value * p.cash_floor_pct / HUNDRED
    cash = v.cash.market_value - open_buys
    batch = ZERO
    prices: dict[int, Decimal] = {}
    for ln in sorted(lines, key=lambda x: x.side != "SELL"):
        r = rows.get(ln.symbol)
        ltp = r.ltp if r else None
        if ltp is None:
            add("price", False, "no live price", ln.symbol)
            continue
        prices[ln.id] = ltp  # LIMIT at the current LTP
        value = ltp * ln.qty
        batch += value
        drift = abs(ltp - ln.ref_price) / ln.ref_price * HUNDRED
        add("price drift", drift <= s.limit_band_pct,
            f"LTP ₹{ltp} vs approved ₹{ln.ref_price} ({drift:.2f}%, limit ±{s.limit_band_pct}%)"
            + ("; re-approve" if drift > s.limit_band_pct else ""), ln.symbol)
        add("order type", True, "LIMIT, CNC (delivery), DAY; NSE cash equity", ln.symbol)
        add("order value", value <= s.per_order_cap,
            f"₹{value:,.2f} vs per-order cap ₹{s.per_order_cap:,.0f}", ln.symbol)
        if ln.side == "SELL":
            free = (r.qty if r else 0) - open_sells.get(ln.symbol, 0)
            add("quantity", ln.qty <= free, f"sell {ln.qty} of {free} free (never short)",
                ln.symbol)
            open_sells[ln.symbol] = open_sells.get(ln.symbol, 0) + ln.qty
            cash += value
        else:
            room = cash - floor_value
            add("cash", value <= room, f"₹{value:,.2f} vs ₹{room:,.2f} above the cash floor",
                ln.symbol)
            cash -= value
            post = (r.market_value + value) / v.total_value * HUNDRED
            add("concentration", post <= p.max_stock_pct,
                f"weight after {post:.2f}% vs max {p.max_stock_pct}%", ln.symbol)
        _, vol = trend_and_volume(db, ln.symbol, ltp)
        if vol:
            cap = int(Decimal(vol) * Decimal("0.05"))
            add("liquidity", ln.qty <= cap, f"{ln.qty} vs 5% of 20-day volume ({cap})",
                ln.symbol)
        else:
            add("liquidity", True, "not checked: no volume history", ln.symbol)
        add("circuit limits", True, "not checked in paper mode (needs /quote)", ln.symbol)
    today = _today_value(db, p.id, now)
    add("daily cap", today + batch <= s.daily_cap,
        f"₹{today + batch:,.2f} today vs cap ₹{s.daily_cap:,.0f}")
    return checks, prices


def send_proposal(db: Session, prop: Proposal, user: User) -> list[Order]:
    """Create paper orders for an approved proposal. Idempotent: one order per proposal line,
    keyed by the line, so a double-click or retry returns the same orders."""
    existing = list(db.scalars(select(Order).where(Order.proposal_id == prop.id)))
    if existing:
        return existing
    if user.role != "fund_manager":
        raise HTTPException(403, "Only a fund manager can send orders")
    if db.scalar(select(LiveOrder.id).where(LiveOrder.proposal_id == prop.id,
                                            LiveOrder.status != "CANCELLED").limit(1)):
        raise HTTPException(409, "Live order tickets exist for this proposal; cancel them first")
    props.expire_if_due(db, prop)
    if not props.ready_to_send(db, prop):
        raise HTTPException(409, f"Proposal is {prop.status}"
                                 + ("; waiting for client consent" if prop.status == "approved"
                                    else ""))
    now = utcnow()
    lines = list(db.scalars(select(ProposalLine).where(ProposalLine.proposal_id == prop.id)))
    checks, prices = pre_trade_checks(db, prop, lines, now)
    report = [asdict(c) for c in checks]
    if not all(c.ok for c in checks):
        props.event(db, prop, "send_blocked", user.email, user.role, checks=report)
        audit.record(db, user.email, "orders.blocked", f"proposal:{prop.id}",
                     after=[c for c in report if not c["ok"]])
        db.commit()
        raise HTTPException(409, {"message": "Pre-trade checks failed; nothing was sent.",
                                  "checks": report})
    orders = []
    expires = next_close(now)
    for ln in lines:
        o = Order(portfolio_id=prop.portfolio_id, proposal_id=prop.id, proposal_line_id=ln.id,
                  idempotency_key=f"pl-{ln.id}", tag=f"P{prop.id}L{ln.id}"[:20], mode="paper",
                  status="OPEN", symbol=ln.symbol, exchange="NSE", side=ln.side, qty=ln.qty,
                  filled_qty=0, order_type="LIMIT", product="CNC", validity="DAY",
                  limit_price=prices[ln.id],
                  checks=[c for c in report if c["symbol"] in (None, ln.symbol)],
                  status_message="", created_by=user.email, created_at=now, expires_at=expires)
        db.add(o)
        db.flush()
        for st in ("PENDING_SEND", "SENT", "OPEN"):
            db.add(OrderEvent(order_id=o.id, status=st, message="paper", source="paper", at=now))
        orders.append(o)
    prop.status = "sent"
    props.event(db, prop, "sent", user.email, user.role, checks=report)
    audit.record(db, user.email, "orders.send_paper", f"proposal:{prop.id}",
                 after=[(o.symbol, o.side, o.qty, str(o.limit_price)) for o in orders])
    db.commit()
    match_paper_orders(db)
    return orders


def match_paper_orders(db: Session, now: datetime | None = None) -> int:
    """Fill or expire open paper orders. A LIMIT buy fills when LTP <= limit, a sell when
    LTP >= limit, fully, at the limit price (no partial fills or slippage simulated)."""
    now = now or utcnow()
    open_orders = list(db.scalars(select(Order).where(Order.status.in_(OPEN_STATES))))
    changed = 0
    by_port: dict[int, list[Order]] = {}
    for o in open_orders:
        if o.expires_at <= now:
            o.status, o.status_message = "EXPIRED", "DAY order expired at close"
            db.add(OrderEvent(order_id=o.id, status="EXPIRED", message=o.status_message,
                              source="paper", at=now))
            changed += 1
        else:
            by_port.setdefault(o.portfolio_id, []).append(o)
    for pid, orders in by_port.items():
        if not (market_open(now) or get_settings().paper_ignore_market_hours):
            continue
        st = load_state(db, db.get(Portfolio, pid), paper=True)
        ltp = {r.symbol: r.ltp for r in st.valuation.rows}
        for o in orders:
            p = ltp.get(o.symbol)
            if p is None or (o.side == "BUY" and p > o.limit_price) or (
                    o.side == "SELL" and p < o.limit_price):
                continue
            o.status, o.filled_qty, o.avg_fill_price = "FILLED", o.qty, o.limit_price
            db.add(PaperFill(order_id=o.id, portfolio_id=pid, symbol=o.symbol, side=o.side,
                             qty=o.qty, price=o.limit_price, ltp_at_fill=p, at=now))
            db.add(OrderEvent(order_id=o.id, status="FILLED", message=f"LTP ₹{p}",
                              source="paper", at=now))
            changed += 1
    if changed:
        db.commit()
    return changed


def cancel_order(db: Session, order: Order, actor: str, reason: str) -> None:
    if order.status not in OPEN_STATES:
        raise HTTPException(409, f"Order is {order.status}")
    order.status, order.status_message = "CANCELLED", reason
    db.add(OrderEvent(order_id=order.id, status="CANCELLED", message=reason, source="user"))
    audit.record(db, actor, "order.cancel", f"order:{order.id}", after={"reason": reason})


def halt(db: Session, portfolio_id: int | None, reason: str, user: User) -> TradingHalt:
    """Kill switch: blocks every send in scope and cancels open paper orders."""
    h = TradingHalt(portfolio_id=portfolio_id, reason=reason, by=user.email)
    db.add(h)
    q = select(Order).where(Order.status.in_(OPEN_STATES))
    if portfolio_id is not None:
        q = q.where(Order.portfolio_id == portfolio_id)
    for o in db.scalars(q):
        cancel_order(db, o, user.email, f"kill switch: {reason}")
    db.flush()
    audit.record(db, user.email, "halt.on", f"halt:{h.id}",
                 after={"portfolio_id": portfolio_id, "reason": reason})
    return h


def paper_fill_count(db: Session, portfolio_id: int) -> int:
    return db.scalar(select(func.count(PaperFill.id))
                     .where(PaperFill.portfolio_id == portfolio_id)) or 0
