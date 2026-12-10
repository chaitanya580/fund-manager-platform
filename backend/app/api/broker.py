"""Zerodha connection (PRD §4.1, screen S13). Each linked account logs in once per trading day."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import current_user, get_portfolio, require_roles
from app.broker import kite
from app.broker.base import BrokerError
from app.config import get_settings
from app.db import get_db
from app.models import BrokerAccount, BrokerSession, KiteLinkState, User, utcnow
from app.security import TokenCipher, new_token, token_hash
from app.services import live_broker_session

router = APIRouter(prefix="/api", tags=["broker"])
LINKERS = require_roles("admin", "fund_manager", "client")


@router.get("/portfolios/{pid}/broker")
def status(pid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = get_portfolio(db, user, pid)
    acct = db.get(BrokerAccount, p.broker_account_id) if p.broker_account_id else None
    sess = live_broker_session(db, p)
    s = get_settings()
    return {
        "mode": s.broker, "kite_configured": bool(s.kite_api_key and s.kite_api_secret),
        "status": "mock" if s.broker == "mock" else (
            "linked" if sess else (acct.status if acct else "none")),
        "broker_user_id": acct.broker_user_id if acct else None,
        "valid_until": sess.valid_until.isoformat() + "Z" if sess else None,
    }


@router.post("/portfolios/{pid}/broker/connect")
def connect(pid: int, db: Session = Depends(get_db), user: User = Depends(LINKERS)):
    p = get_portfolio(db, user, pid)
    s = get_settings()
    if not (s.kite_api_key and s.kite_api_secret and s.token_enc_key):
        raise HTTPException(409, "Kite Connect is not configured (FMP_KITE_* and "
                                 "FMP_TOKEN_ENC_KEY in backend/.env)")
    if not p.broker_account_id:
        raise HTTPException(409, "Portfolio has no broker account")
    state = new_token()
    db.add(KiteLinkState(state_hash=token_hash(state), user_id=user.id, portfolio_id=pid,
                         expires_at=utcnow() + timedelta(minutes=10), used=False))
    db.commit()
    return {"login_url": kite.login_url(s.kite_api_key, state)}


@router.get("/broker/kite/callback")
def callback(request_token: str = "", status: str = "", state: str = "",
             db: Session = Depends(get_db)):
    """Zerodha redirects here after login. The state ties it to the user who clicked Connect."""
    s = get_settings()
    link = db.scalar(select(KiteLinkState).where(KiteLinkState.state_hash == token_hash(state)))
    if link is None or link.used or link.expires_at <= utcnow():
        raise HTTPException(400, "Login link expired or already used; start again")
    link.used = True
    front = f"{s.frontend_origin}/portfolios/{link.portfolio_id}"
    if status != "success" or not request_token:
        db.commit()
        return RedirectResponse(f"{front}?broker=cancelled", 303)
    user = db.get(User, link.user_id)
    acct = db.get(BrokerAccount, get_portfolio(db, user, link.portfolio_id).broker_account_id)
    try:
        data = kite.exchange_request_token(s.kite_api_key, s.kite_api_secret, request_token)
    except BrokerError as e:
        db.commit()
        audit.record(db, user.email, "broker.link_failed", f"broker_account:{acct.id}",
                     after={"error": str(e)[:300]})
        db.commit()
        return RedirectResponse(f"{front}?broker=failed", 303)
    kite_user = data.get("user_id")
    if acct.broker_user_id and kite_user != acct.broker_user_id:
        audit.record(db, user.email, "broker.link_mismatch", f"broker_account:{acct.id}",
                     after={"expected": acct.broker_user_id, "got": kite_user})
        db.commit()
        return RedirectResponse(f"{front}?broker=wrong_account", 303)
    now = utcnow()
    for old in db.scalars(select(BrokerSession).where(
            BrokerSession.broker_account_id == acct.id, BrokerSession.revoked.is_(False))):
        old.revoked = True
    db.add(BrokerSession(
        broker_account_id=acct.id,
        access_token_enc=TokenCipher(s.token_enc_key).encrypt(data["access_token"]),
        valid_until=kite.token_valid_until(now), login_at=now, kite_user_id=kite_user,
        linked_by=user.email, revoked=False))
    acct.broker_user_id = acct.broker_user_id or kite_user
    acct.status = "linked"
    audit.record(db, user.email, "broker.linked", f"broker_account:{acct.id}",
                 after={"kite_user_id": kite_user})  # never log the token
    db.commit()
    return RedirectResponse(f"{front}?broker=linked", 303)
