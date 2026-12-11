from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import AuthSession, Portfolio, User, UserPortfolio, utcnow
from app.security import new_token, token_hash

COOKIE = "fmp_session"
IDLE_MINUTES = 30  # PRD §6: 30-minute session timeout
ROLES = ("admin", "fund_manager", "analyst", "client")


def set_session_cookie(resp: Response, token: str, hours: float) -> None:
    resp.set_cookie(COOKIE, token, max_age=int(hours * 3600), httponly=True, samesite="lax",
                    secure=get_settings().cookie_secure, path="/")


def open_session(db: Session, user: User, stage: str, request: Request) -> str:
    s = get_settings()
    token = new_token()
    life = (timedelta(minutes=s.pending_login_minutes) if stage == "pending"
            else timedelta(hours=s.session_hours))
    db.add(AuthSession(token_hash=token_hash(token), user_id=user.id, stage=stage,
                       expires_at=utcnow() + life,
                       ip=request.client.host if request.client else None, revoked=False))
    return token


def _session(request: Request, db: Session, stage: str) -> tuple[User, AuthSession]:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Not logged in")
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(token)))
    now = utcnow()
    if (sess is None or sess.revoked or sess.stage != stage or sess.expires_at <= now
            or (stage == "active" and sess.last_seen + timedelta(minutes=IDLE_MINUTES) <= now)):
        raise HTTPException(401, "Session expired; log in again")
    user = db.get(User, sess.user_id)
    if user is None or user.status != "active":
        raise HTTPException(401, "Account disabled")
    return user, sess


def pending_session(request: Request, db: Session = Depends(get_db)):
    return _session(request, db, "pending")


def current_session(request: Request, db: Session = Depends(get_db)):
    return _session(request, db, "active")


def demo_user(db: Session) -> User | None:
    """Demo mode (FMP_DEMO_NO_LOGIN): visitors without a session act as the demo user."""
    s = get_settings()
    if not s.demo_no_login:
        return None
    return db.scalar(select(User).where(User.email == s.demo_user, User.status == "active"))


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    if not request.cookies.get(COOKIE) and (demo := demo_user(db)) is not None:
        return demo
    user, sess = _session(request, db, "active")
    sess.last_seen = utcnow()
    db.commit()
    if user.must_change_password and not request.url.path.startswith(
            ("/api/auth/password", "/api/auth/me", "/api/auth/logout")):
        raise HTTPException(403, "password_change_required")
    return user


def require_roles(*roles: str) -> Callable[..., User]:
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Your role cannot do this")
        return user
    return dep


def accessible_portfolio_ids(db: Session, user: User) -> list[int]:
    if user.role == "admin":
        return list(db.scalars(select(Portfolio.id)))
    return list(db.scalars(select(UserPortfolio.portfolio_id)
                           .where(UserPortfolio.user_id == user.id)))


def get_portfolio(db: Session, user: User, portfolio_id: int) -> Portfolio:
    """Row-level authorisation (PRD §6): every portfolio read is checked against assignments."""
    p = db.get(Portfolio, portfolio_id)
    if p is None or portfolio_id not in accessible_portfolio_ids(db, user):
        raise HTTPException(404, "Portfolio not found")
    return p
