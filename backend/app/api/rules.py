from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, candles
from app import rules as svc
from app.api.deps import accessible_portfolio_ids, current_user, get_portfolio, require_roles
from app.api.serialize import s
from app.db import get_db
from app.domain import fib
from app.domain.rules import NEEDS_BACKTEST, backtest
from app.models import Alert, Portfolio, Rule, RuleBacktest, TriggerEvent, User, utcnow
from app.services import broker_for, load_state

router = APIRouter(prefix="/api", tags=["rules"])
FM = require_roles("fund_manager")
ANALYSTS = require_roles("fund_manager", "analyst")


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    params: dict


def _params(raw: dict) -> dict:
    try:
        return svc.rule_params.validate_python(raw).model_dump(mode="json")
    except ValidationError as e:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc'][1:]))}: {x['msg']}"
                                           for x in e.errors())) from e


def rule_out(db: Session, r: Rule) -> dict:
    so = svc.signed_off(db, r)
    return {"id": r.id, "portfolio_id": r.portfolio_id, "name": r.name, "type": r.type,
            "params": r.params, "version": r.version, "enabled": r.enabled,
            "created_by": r.created_by, "updated_by": r.updated_by,
            "enabled_by": r.enabled_by,
            "last_evaluated_at": r.last_evaluated_at.isoformat() + "Z"
            if r.last_evaluated_at else None,
            "needs_backtest": r.type in NEEDS_BACKTEST,
            "signed_off_backtest": so.id if so else None,
            "enable_blocked": svc.can_enable(db, r)}


def _rule(db: Session, user: User, rid: int) -> Rule:
    r = db.get(Rule, rid)
    if r is None:
        raise HTTPException(404, "Rule not found")
    get_portfolio(db, user, r.portfolio_id)
    return r


@router.get("/portfolios/{pid}/rules")
def list_rules(pid: int, db: Session = Depends(get_db), user: User = Depends(ANALYSTS)):
    get_portfolio(db, user, pid)
    return [rule_out(db, r) for r in db.scalars(select(Rule).where(Rule.portfolio_id == pid)
                                                .order_by(Rule.id))]


@router.post("/portfolios/{pid}/rules", status_code=201)
def create_rule(pid: int, body: RuleIn, db: Session = Depends(get_db),
                user: User = Depends(ANALYSTS)):
    get_portfolio(db, user, pid)
    params = _params(body.params)
    r = Rule(portfolio_id=pid, name=body.name, type=params["type"], params=params, version=1,
             enabled=False, created_by=user.email, updated_by=user.email)
    db.add(r)
    db.flush()
    audit.record(db, user.email, "rule.create", f"rule:{r.id}", after=params)
    db.commit()
    return rule_out(db, r)


@router.put("/rules/{rid}")
def update_rule(rid: int, body: RuleIn, db: Session = Depends(get_db),
                user: User = Depends(ANALYSTS)):
    """Any change makes a new version and switches the rule off until it's re-tested."""
    r = _rule(db, user, rid)
    params = _params(body.params)
    if params["type"] != r.type:
        raise HTTPException(422, "Rule type can't change; create a new rule")
    before = {"version": r.version, "params": r.params, "enabled": r.enabled}
    r.name, r.params, r.version = body.name, params, r.version + 1
    r.enabled, r.updated_by, r.updated_at = False, user.email, utcnow()
    audit.record(db, user.email, "rule.update", f"rule:{r.id}", before=before,
                 after={"version": r.version, "params": params})
    db.commit()
    return rule_out(db, r)


@router.get("/rules/{rid}")
def rule_detail(rid: int, db: Session = Depends(get_db), user: User = Depends(ANALYSTS)):
    r = _rule(db, user, rid)
    bts = db.scalars(select(RuleBacktest).where(RuleBacktest.rule_id == rid)
                     .order_by(RuleBacktest.id.desc()))
    trig = db.scalars(select(TriggerEvent).where(TriggerEvent.rule_id == rid)
                      .order_by(TriggerEvent.id.desc()).limit(50))
    return {**rule_out(db, r),
            "backtests": [{"id": b.id, "rule_version": b.rule_version,
                           "data_source": b.data_source, "result": b.result, "run_by": b.run_by,
                           "run_at": b.run_at.isoformat() + "Z", "signed_off_by": b.signed_off_by,
                           "sign_off_comment": b.sign_off_comment} for b in bts],
            "triggers": [{"id": t.id, "symbol": t.symbol, "action": t.action,
                          "message": t.message, "outcome": t.outcome,
                          "outcome_detail": t.outcome_detail, "proposal_id": t.proposal_id,
                          "session_day": t.session_day.isoformat(),
                          "rule_version": t.rule_version} for t in trig]}


class BacktestIn(BaseModel):
    horizon: int = Field(default=20, ge=1, le=120)


@router.post("/rules/{rid}/backtest", status_code=201)
def run_backtest(rid: int, body: BacktestIn, db: Session = Depends(get_db),
                 user: User = Depends(ANALYSTS)):
    r = _rule(db, user, rid)
    params = svc.rule_params.validate_python(r.params)
    p = db.get(Portfolio, r.portfolio_id)
    syms = ([params.symbol] if getattr(params, "symbol", None)
            else [x.symbol for x in load_state(db, p).valuation.rows if x.qty])
    data = candles.series(db, syms)
    if not any(len(v) > body.horizon + 1 for v in data.values()):
        raise HTTPException(409, "Not enough price history; refresh candles first")
    result = backtest(params, data, body.horizon)
    src = candles.sources(db, syms)
    b = RuleBacktest(rule_id=r.id, rule_version=r.version, params=r.params,
                     data_source="+".join(sorted(src)) or "none", result=result,
                     run_by=user.email, sign_off_comment="")
    db.add(b)
    db.flush()
    audit.record(db, user.email, "rule.backtest", f"rule:{r.id}",
                 after={"backtest": b.id, "summary": result["summary"]})
    db.commit()
    return {"id": b.id, "data_source": b.data_source, "result": result}


class SignOffIn(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)


@router.post("/rules/{rid}/backtests/{bid}/signoff")
def sign_off(rid: int, bid: int, body: SignOffIn, db: Session = Depends(get_db),
             user: User = Depends(FM)):
    r = _rule(db, user, rid)
    b = db.get(RuleBacktest, bid)
    if b is None or b.rule_id != rid:
        raise HTTPException(404, "Back-test not found")
    if b.rule_version != r.version:
        raise HTTPException(409, "That back-test is for an older version of the rule")
    if b.data_source == "sample":
        body.comment += " [signed off on SAMPLE data: development only]"
    b.signed_off_by, b.signed_off_at, b.sign_off_comment = user.email, utcnow(), body.comment
    audit.record(db, user.email, "rule.backtest_sign_off", f"rule:{r.id}",
                 after={"backtest": b.id, "comment": body.comment})
    db.commit()
    return rule_out(db, r)


@router.post("/rules/{rid}/enable")
def enable(rid: int, db: Session = Depends(get_db), user: User = Depends(FM)):
    r = _rule(db, user, rid)
    if why := svc.can_enable(db, r):
        raise HTTPException(409, why)
    r.enabled, r.enabled_by, r.enabled_at = True, user.email, utcnow()
    audit.record(db, user.email, "rule.enable", f"rule:{r.id}", after={"version": r.version})
    db.commit()
    return rule_out(db, r)


@router.post("/rules/{rid}/disable")
def disable(rid: int, db: Session = Depends(get_db), user: User = Depends(ANALYSTS)):
    r = _rule(db, user, rid)
    r.enabled = False
    audit.record(db, user.email, "rule.disable", f"rule:{r.id}")
    db.commit()
    return rule_out(db, r)


@router.post("/rules/evaluate")
def evaluate_now(db: Session = Depends(get_db), user: User = Depends(ANALYSTS)):
    fired = []
    for pid in accessible_portfolio_ids(db, user):
        fired += svc.evaluate_portfolio(db, db.get(Portfolio, pid), user.email)
    audit.record(db, user.email, "rules.evaluate", "portfolio:accessible",
                 after={"fired": len(fired)})
    db.commit()
    return [{"id": t.id, "rule_id": t.rule_id, "symbol": t.symbol, "message": t.message,
             "outcome": t.outcome, "proposal_id": t.proposal_id} for t in fired]


# ------------------------------------------------------------------ candles & fib levels
@router.post("/portfolios/{pid}/candles/refresh")
def refresh_candles(pid: int, db: Session = Depends(get_db), user: User = Depends(ANALYSTS)):
    p = get_portfolio(db, user, pid)
    broker, status = broker_for(db, p)
    if broker is None:
        raise HTTPException(409, "No live Zerodha session for this portfolio")
    st = load_state(db, p)
    syms = sorted({r.symbol for r in st.valuation.rows})
    counts = candles.refresh(db, broker, syms)
    audit.record(db, user.email, "candles.refresh", f"portfolio:{pid}",
                 after={"source": broker.name, "counts": counts})
    db.commit()
    return {"source": "sample" if broker.name == "mock" else "kite", "counts": counts}


@router.get("/portfolios/{pid}/candles/{symbol}")
def get_candles(pid: int, symbol: str, days: int = 250, db: Session = Depends(get_db),
                user: User = Depends(ANALYSTS)):
    get_portfolio(db, user, pid)
    rows = candles.series(db, [symbol], min(days, 1000))[symbol]
    return {"symbol": symbol, "source": sorted(candles.sources(db, [symbol])),
            "closes": [[d.isoformat(), s(c)] for d, c in rows]}


@router.get("/fib")
def fib_levels(low: Decimal, high: Decimal, _: User = Depends(current_user)):
    try:
        return {k: s(v) for k, v in fib.levels(low, high).items()}
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


# ------------------------------------------------------------------ alerts
@router.get("/alerts")
def alerts(unacked: bool = True, db: Session = Depends(get_db),
           user: User = Depends(current_user)):
    ids = accessible_portfolio_ids(db, user)
    q = select(Alert).where((Alert.portfolio_id.in_(ids)) | (Alert.portfolio_id.is_(None)))
    if unacked:
        q = q.where(Alert.ack_at.is_(None))
    if user.role == "client":
        return []
    return [{"id": a.id, "portfolio_id": a.portfolio_id, "kind": a.kind, "message": a.message,
             "proposal_id": a.proposal_id, "created_at": a.created_at.isoformat() + "Z",
             "ack_by": a.ack_by} for a in db.scalars(q.order_by(Alert.id.desc()).limit(200))]


@router.post("/alerts/{aid}/ack")
def ack(aid: int, db: Session = Depends(get_db), user: User = Depends(ANALYSTS)):
    a = db.get(Alert, aid)
    if a is None or (a.portfolio_id and a.portfolio_id not in accessible_portfolio_ids(db, user)):
        raise HTTPException(404, "Alert not found")
    a.ack_by, a.ack_at = user.email, utcnow()
    db.commit()
    return {"ok": True}
