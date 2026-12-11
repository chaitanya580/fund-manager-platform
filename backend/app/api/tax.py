"""Capital-gains rules (versioned, editable) and estimates. Indicative; a CA must confirm."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import get_portfolio, require_roles
from app.api.serialize import s
from app.db import get_db
from app.domain.money import ZERO
from app.domain.tax import (SaleEstimate, estimate_many, estimate_sale, fy_label, realised_in_year, rule_for,
                            unrealised_split, year_tax)
from app.models import TaxRule, User, utcnow
from app.services import load_state
from app.taxrules import all_rules

router = APIRouter(prefix="/api", tags=["tax"])
STAFF = require_roles("admin", "fund_manager", "analyst")
EDITORS = require_roles("admin", "fund_manager")
ADMIN = require_roles("admin")


def rule_out(r: TaxRule) -> dict:
    return {"id": r.id, "name": r.name, "effective_from": r.effective_from.isoformat(),
            "long_term_min_days": r.long_term_min_days, "stcg_rate_pct": s(r.stcg_rate_pct),
            "ltcg_rate_pct": s(r.ltcg_rate_pct), "ltcg_exemption": s(r.ltcg_exemption),
            "cess_pct": s(r.cess_pct), "notes": r.notes, "source_reference": r.source_reference,
            "verified_by": r.verified_by,
            "verified_at": r.verified_at.isoformat() + "Z" if r.verified_at else None,
            "created_by": r.created_by, "created_at": r.created_at.isoformat() + "Z"}


class RuleIn(BaseModel):
    name: str = Field(min_length=3, max_length=100)
    effective_from: date
    long_term_min_days: int = Field(ge=1, le=3650)
    stcg_rate_pct: Decimal = Field(ge=0, le=100)
    ltcg_rate_pct: Decimal = Field(ge=0, le=100)
    ltcg_exemption: Decimal = Field(ge=0)
    cess_pct: Decimal = Field(ge=0, le=100)
    notes: str = Field(default="", max_length=2000)
    source_reference: str = Field(default="", max_length=300)


class VerifyIn(BaseModel):
    verifier: str = Field(min_length=3, max_length=100)  # e.g. "A. Sharma, CA (M.No. ...)"


@router.get("/tax-rules")
def list_rules(db: Session = Depends(get_db), user: User = Depends(STAFF)):
    return [rule_out(r) for r in db.scalars(select(TaxRule).order_by(TaxRule.effective_from.desc(),
                                                                      TaxRule.id.desc()))]


@router.post("/tax-rules", status_code=201)
def add_rule(body: RuleIn, db: Session = Depends(get_db), user: User = Depends(EDITORS)):
    """A new version; older rows are kept for sales before its effective date."""
    r = TaxRule(**body.model_dump(), created_by=user.email)
    db.add(r)
    db.flush()
    audit.record(db, user.email, "tax_rule.create", f"tax_rule:{r.id}",
                 after={k: str(v) for k, v in body.model_dump().items()})
    db.commit()
    return rule_out(r)


@router.post("/tax-rules/{rid}/verify")
def verify_rule(rid: int, body: VerifyIn, db: Session = Depends(get_db),
                user: User = Depends(ADMIN)):
    r = db.get(TaxRule, rid)
    if r is None:
        raise HTTPException(404, "Rule not found")
    r.verified_by, r.verified_at = body.verifier, utcnow()
    audit.record(db, user.email, "tax_rule.verify", f"tax_rule:{rid}",
                 after={"verifier": body.verifier})
    db.commit()
    return rule_out(r)


def estimate_out(e: SaleEstimate) -> dict:
    return {
        "symbol": e.symbol, "qty": e.qty, "price": s(e.price), "on": e.on.isoformat(),
        "rule": e.rule_name, "rule_verified": e.rule_verified, "fy": fy_label(e.on),
        "lots": [{"lot_id": p.lot_id, "bought_on": p.bought_on.isoformat(), "qty": p.qty,
                  "cost_per_share": s(p.cost_per_share), "days_held": p.days_held,
                  "term": p.term, "gain": s(p.gain),
                  "long_term_on": p.long_term_on.isoformat()} for p in e.parts],
        "stcg": s(e.stcg), "ltcg": s(e.ltcg), "year_realised_st": s(e.year_realised_st),
        "year_realised_lt": s(e.year_realised_lt), "tax": s(e.tax),
        "proceeds": s(e.price * e.qty), "post_tax_proceeds": s(e.post_tax_proceeds),
        "effective_rate_pct": s(e.effective_rate_pct),
        "wait_until": e.wait_until.isoformat() if e.wait_until else None,
        "tax_if_wait": s(e.tax_if_wait), "saving_if_wait": s(e.saving_if_wait),
        "caveats": ["Indicative; confirm with a chartered accountant.",
                    "Selling charges, STT, surcharge and grandfathering are not included.",
                    "The wait scenario assumes the same price on the later date."],
    }


def _rule(db: Session, on: date):
    r = rule_for(all_rules(db), on)
    if r is None:
        raise HTTPException(409, f"No tax rule is effective on {on}; add one under Tax rules")
    return r


@router.get("/portfolios/{pid}/tax/estimate")
def estimate(pid: int, symbol: str, qty: int = Query(gt=0), price: Decimal | None = None,
             db: Session = Depends(get_db), user: User = Depends(STAFF)):
    st = load_state(db, get_portfolio(db, user, pid))
    on = date.today()
    if price is None:
        row = next((r for r in st.valuation.rows if r.symbol == symbol), None)
        if row is None or row.ltp is None:
            raise HTTPException(409, f"No price for {symbol}; pass price=")
        price = row.ltp
    try:
        return estimate_out(estimate_sale(st.ledger, symbol, qty, price, on, _rule(db, on)))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/portfolios/{pid}/tax/summary")
def summary(pid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    """Realised gains this financial year, tax so far, and unrealised gains split by term."""
    st = load_state(db, get_portfolio(db, user, pid))
    on = date.today()
    rule = _rule(db, on)
    yst, ylt = realised_in_year(st.ledger.matches, on, rule)
    yt = year_tax(yst, ylt, rule)
    prices = {r.symbol: r.ltp for r in st.valuation.rows if r.ltp is not None}
    rows = unrealised_split(st.ledger, prices, on, rule)
    ust = sum((h.unrealised_short for h in rows), ZERO)
    ult = sum((h.unrealised_long for h in rows), ZERO)
    all_sold = year_tax(yst + ust, ylt + ult, rule).tax - yt.tax
    return {
        "fy": fy_label(on), "rule": rule.name, "rule_verified": rule.verified,
        "rates": {"stcg_rate_pct": s(rule.stcg_rate_pct), "ltcg_rate_pct": s(rule.ltcg_rate_pct),
                  "ltcg_exemption": s(rule.ltcg_exemption), "cess_pct": s(rule.cess_pct),
                  "long_term_min_days": rule.long_term_min_days},
        "realised_st": s(yst), "realised_lt": s(ylt), "exemption_used": s(yt.exemption_used),
        "exemption_left": s(max(rule.ltcg_exemption - yt.exemption_used, ZERO)),
        "tax_so_far": s(yt.tax), "unrealised_st": s(ust), "unrealised_lt": s(ult),
        "tax_if_all_sold_today": s(all_sold), "price_source": st.price_source,
        "holdings": [{"symbol": h.symbol, "qty": h.qty, "short_qty": h.short_qty,
                      "long_qty": h.long_qty, "unrealised_short": s(h.unrealised_short),
                      "unrealised_long": s(h.unrealised_long),
                      "next_long_term_on": h.next_long_term_on.isoformat()
                      if h.next_long_term_on else None} for h in rows],
    }


def sale_tax(db: Session, ledger, sells: list[tuple[str, int, Decimal]]) -> dict | None:
    """Combined extra tax of a proposal's sell lines (exemption used once); None if no sells."""
    if not sells:
        return None
    on = date.today()
    rule = rule_for(all_rules(db), on)
    if rule is None:
        return None
    ests, total = estimate_many(ledger, sells, on, rule)
    return {"fy": fy_label(on), "rule": rule.name, "rule_verified": rule.verified,
            "stcg": s(sum((e.stcg for e in ests), ZERO)),
            "ltcg": s(sum((e.ltcg for e in ests), ZERO)), "tax": s(total),
            "lines": [{"symbol": e.symbol, "qty": e.qty, "stcg": s(e.stcg), "ltcg": s(e.ltcg),
                       "tax_alone": s(e.tax),
                       "wait_until": e.wait_until.isoformat() if e.wait_until else None,
                       "saving_if_wait": s(e.saving_if_wait)} for e in ests],
            "note": "Indicative, before charges; confirm with a chartered accountant."}
