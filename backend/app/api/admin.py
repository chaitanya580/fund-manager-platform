"""Admin: users, portfolio access, clients and portfolios, audit log. Admins cannot trade."""

from __future__ import annotations

import secrets
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import require_roles
from app.db import get_db
from app.models import AuditLog, BrokerAccount, Client, Portfolio, User, UserPortfolio
from app.security import hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"])
ADMIN = require_roles("admin")
Role = Literal["admin", "fund_manager", "analyst", "client"]


def user_out(db: Session, u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "status": u.status,
            "totp_enabled": u.totp_enabled, "must_change_password": u.must_change_password,
            "portfolio_ids": sorted(db.scalars(select(UserPortfolio.portfolio_id)
                                               .where(UserPortfolio.user_id == u.id)))}


@router.get("/users")
def users(db: Session = Depends(get_db), _: User = Depends(ADMIN)):
    return [user_out(db, u) for u in db.scalars(select(User).order_by(User.id))]


class UserIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    name: str = Field(min_length=1, max_length=200)
    role: Role
    portfolio_ids: list[int] = []


def _set_access(db: Session, u: User, ids: list[int]) -> None:
    for pid in ids:
        if db.get(Portfolio, pid) is None:
            raise HTTPException(422, f"No portfolio {pid}")
    db.execute(delete(UserPortfolio).where(UserPortfolio.user_id == u.id))
    for pid in sorted(set(ids)):
        db.add(UserPortfolio(user_id=u.id, portfolio_id=pid))


@router.post("/users", status_code=201)
def create_user(body: UserIn, db: Session = Depends(get_db), admin: User = Depends(ADMIN)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Email already in use")
    temp = secrets.token_urlsafe(12)
    u = User(email=email, name=body.name, role=body.role, password_hash=hash_password(temp),
             must_change_password=True, totp_enabled=False, status="active", failed_logins=0)
    db.add(u)
    db.flush()
    _set_access(db, u, body.portfolio_ids)
    audit.record(db, admin.email, "user.create", f"user:{u.id}",
                 after={"email": email, "role": body.role, "portfolio_ids": body.portfolio_ids})
    db.commit()
    # Shown once to the admin to pass on; the user must change it at first login.
    return {**user_out(db, u), "temporary_password": temp}


class UserPatch(BaseModel):
    role: Role | None = None
    status: Literal["active", "disabled"] | None = None
    portfolio_ids: list[int] | None = None
    reset_totp: bool = False


@router.patch("/users/{uid}")
def update_user(uid: int, body: UserPatch, db: Session = Depends(get_db),
                admin: User = Depends(ADMIN)):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "No such user")
    if u.id == admin.id and (body.status == "disabled" or (body.role and body.role != "admin")):
        raise HTTPException(422, "You cannot disable or demote yourself")
    before = user_out(db, u)
    if body.role:
        u.role = body.role
    if body.status:
        u.status = body.status
    if body.portfolio_ids is not None:
        _set_access(db, u, body.portfolio_ids)
    if body.reset_totp:
        u.totp_enabled, u.totp_secret, u.totp_last_step = False, None, None
    db.flush()
    audit.record(db, admin.email, "user.update", f"user:{u.id}", before=before,
                 after=user_out(db, u))
    db.commit()
    return user_out(db, u)


class PortfolioIn(BaseModel):
    client_name: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    cash_floor_pct: Decimal = Field(default=Decimal("5"), ge=0, le=100)
    cash_target_pct: Decimal = Field(default=Decimal("5"), ge=0, le=100)
    rebalance_band_pp: Decimal = Field(default=Decimal("2"), gt=0, le=50)


@router.post("/portfolios", status_code=201)
def create_portfolio(body: PortfolioIn, db: Session = Depends(get_db),
                     admin: User = Depends(ADMIN)):
    """One client, one Zerodha account, one portfolio [Assumption, PRD F3; client to confirm]."""
    c = Client(name=body.client_name, risk_profile="unspecified")
    db.add(c)
    db.flush()
    acct = BrokerAccount(client_id=c.id, broker="zerodha", status="not_linked")
    db.add(acct)
    db.flush()
    p = Portfolio(client_id=c.id, broker_account_id=acct.id, name=body.name,
                  cash_floor_pct=body.cash_floor_pct, cash_target_pct=body.cash_target_pct,
                  rebalance_band_pp=body.rebalance_band_pp, analyst_review_required=False,
                  client_consent_required=False)
    db.add(p)
    db.flush()
    audit.record(db, admin.email, "portfolio.create", f"portfolio:{p.id}",
                 after=body.model_dump())
    db.commit()
    return {"id": p.id}


@router.get("/audit")
def audit_log(limit: int = 200, db: Session = Depends(get_db), _: User = Depends(ADMIN)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000)))
    return [{"id": r.id, "at": r.at.isoformat() + "Z", "actor": r.actor, "action": r.action,
             "entity": r.entity, "before": r.before, "after": r.after} for r in rows]


@router.get("/audit/verify")
def audit_verify(db: Session = Depends(get_db), _: User = Depends(ADMIN)):
    return audit.verify_chain(db)


@router.get("/readiness")
def readiness(db: Session = Depends(get_db),
              _: User = Depends(require_roles("admin", "fund_manager"))):
    """Launch-readiness checklist computed from the running configuration and data."""
    from app.readiness import checklist
    return checklist(db)
