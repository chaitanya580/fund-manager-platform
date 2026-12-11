"""Tax rules from the database, and the defaults the platform starts with (UNVERIFIED)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.tax import Rules
from app.models import TaxRule

DEFAULTS = [
    dict(name="India listed equity, pre-23 Jul 2024", effective_from=date(2018, 4, 1),
         long_term_min_days=365, stcg_rate_pct=Decimal("15"), ltcg_rate_pct=Decimal("10"),
         ltcg_exemption=Decimal("100000"), cess_pct=Decimal("4"),
         source_reference="Income-tax Act s.111A, s.112A (as introduced by Finance Act 2018)",
         notes="Platform default, NOT verified. Surcharge and grandfathering not modelled."),
    dict(name="India listed equity, from 23 Jul 2024", effective_from=date(2024, 7, 23),
         long_term_min_days=365, stcg_rate_pct=Decimal("20"), ltcg_rate_pct=Decimal("12.5"),
         ltcg_exemption=Decimal("125000"), cess_pct=Decimal("4"),
         source_reference="Income-tax Act s.111A, s.112A as amended by Finance (No. 2) Act 2024",
         notes="Platform default, NOT verified. Surcharge and grandfathering not modelled."),
]


def ensure_defaults(db: Session) -> None:
    if db.scalar(select(TaxRule.id).limit(1)) is None:
        for d in DEFAULTS:
            db.add(TaxRule(**d, created_by="system"))
        db.flush()


def to_rules(r: TaxRule) -> Rules:
    return Rules(r.name, r.effective_from, r.long_term_min_days, r.stcg_rate_pct, r.ltcg_rate_pct,
                 r.ltcg_exemption, r.cess_pct, r.verified_by is not None)


def all_rules(db: Session) -> list[Rules]:
    return [to_rules(r) for r in db.scalars(select(TaxRule).order_by(TaxRule.effective_from, TaxRule.id.desc()))]
