"""Rule evaluation: signals become triggers, alerts and DRAFT proposals (never orders)."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_FLOOR, Decimal

from fastapi import HTTPException
from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, proposals
from app.clock import is_trading_day, session_day
from app.domain import fib
from app.domain.money import to_tick
from app.domain.rules import NEEDS_BACKTEST, RuleParams, Signal, evaluate
from app.domain.tools import ToolError
from app.models import Alert, Portfolio, Rule, RuleBacktest, TriggerEvent, utcnow
from app.services import load_state
from app.toolrun import PartialSell, PositionSize, Rebalance, run_tool

rule_params = TypeAdapter(RuleParams)


def sessions_between(a: date, b: date) -> int:
    n, d = 0, a
    while d < b:
        d = date.fromordinal(d.toordinal() + 1)
        n += is_trading_day(d)
    return n


def signed_off(db: Session, rule: Rule) -> RuleBacktest | None:
    return db.scalar(select(RuleBacktest).where(
        RuleBacktest.rule_id == rule.id, RuleBacktest.rule_version == rule.version,
        RuleBacktest.signed_off_by.is_not(None)).order_by(RuleBacktest.id.desc()).limit(1))


def can_enable(db: Session, rule: Rule) -> str | None:
    if rule.type in NEEDS_BACKTEST and not signed_off(db, rule):
        return f"Version {rule.version} needs a back-test signed off by a fund manager first"
    return None


def _proposal_params(rule, sig: Signal):
    if sig.action == "rebalance":
        return Rebalance(kind="rebalance")
    if sig.action == "sell":
        if rule.type == "gain":
            levels = [(rule.threshold_pct, rule.sell_fraction)]
        else:  # fib profit / risk exit: the fib condition already decided; sell regardless of gain
            levels = [(Decimal("-100"), rule.sell_fraction)]
        return PartialSell(kind="partial_sell", levels=levels, symbol=sig.symbol)
    if sig.action == "buy" and rule.type == "fib":
        stop = fib.retracement(rule.swing_low, rule.swing_high, Decimal("0.786"))
        return PositionSize(kind="position_size", symbol=rule.symbol,
                            stop=to_tick(stop, ROUND_FLOOR), risk_pct=rule.risk_pct)
    return None


def evaluate_portfolio(db: Session, portfolio: Portfolio, actor: str) -> list[TriggerEvent]:
    rules = list(db.scalars(select(Rule).where(Rule.portfolio_id == portfolio.id,
                                               Rule.enabled.is_(True))))
    if not rules:
        return []
    st = load_state(db, portfolio)
    v = st.valuation
    holdings = {r.symbol: {"qty": r.qty, "avg_price": r.avg_price} for r in v.rows if r.qty}
    closes = {r.symbol: r.ltp for r in v.rows if r.ltp is not None}
    outside = [r.symbol for r in [*v.rows, v.cash] if r.outside_band]
    now = utcnow()
    today = session_day(now)
    fired = []
    for rule in rules:
        rule.last_evaluated_at = now
        if can_enable(db, rule):  # version changed without a new sign-off: don't act on it
            continue
        params = rule_params.validate_python(rule.params)
        for sig in evaluate(params, holdings, closes, outside):
            last = db.scalar(select(TriggerEvent).where(
                TriggerEvent.rule_id == rule.id, TriggerEvent.symbol == sig.symbol)
                .order_by(TriggerEvent.id.desc()).limit(1))
            if last and sessions_between(last.session_day, today) <= params.cooldown_sessions:
                continue  # cooldown; also stops repeats within the same session
            t = TriggerEvent(rule_id=rule.id, rule_version=rule.version,
                             portfolio_id=portfolio.id, symbol=sig.symbol, action=sig.action,
                             message=sig.message, inputs={**sig.inputs, "price_kind":
                                                          st.price_source},
                             session_day=today, fired_at=now, outcome="alert")
            db.add(t)
            db.flush()
            pp = _proposal_params(params, sig)
            prop = None
            if pp is not None:
                try:
                    if v.missing_prices:
                        raise HTTPException(409, "prices missing")
                    prop = proposals.create_from_preview(
                        db, portfolio, pp, run_tool(db, st, pp), f"rule:{rule.id}", "system",
                        f"Raised by rule #{rule.id} “{rule.name}” v{rule.version}: {sig.message}.",
                        trigger_id=t.id)
                    t.outcome, t.proposal_id = "proposal", prop.id
                except (HTTPException, ToolError) as e:
                    t.outcome = "blocked"
                    t.outcome_detail = str(getattr(e, "detail", e))
            msg = f"Rule “{rule.name}”: {sig.message}."
            if prop:
                msg += f" Draft proposal #{prop.id} to review."
            elif t.outcome == "blocked":
                msg += f" No proposal: {t.outcome_detail}."
            db.add(Alert(portfolio_id=portfolio.id, kind="trigger", message=msg, trigger_id=t.id,
                         proposal_id=prop.id if prop else None, channel="in_app"))
            audit.record(db, f"rule:{rule.id}", "rule.trigger", f"trigger:{t.id}",
                         after={"message": sig.message, "outcome": t.outcome})
            fired.append(t)
    return fired
