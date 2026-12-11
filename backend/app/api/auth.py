"""Login: password, then TOTP (mandatory for every user; PRD F1). First login enrols TOTP."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import (COOKIE, current_session, current_user, open_session, pending_session,
                          set_session_cookie)
from app.config import get_settings
from app.db import get_db
from app.models import AuthSession, User, utcnow
from app.security import (hash_password, new_totp_secret, password_problem, totp_uri,
                          verify_password, verify_totp)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


class CodeIn(BaseModel):
    code: str


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


def me_out(u: User) -> dict:
    demo = get_settings().demo_no_login
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role,
            "must_change_password": u.must_change_password and not demo, "demo": demo}


def _fail(db: Session, user: User | None, email: str, why: str) -> None:
    s = get_settings()
    if user is not None:
        user.failed_logins += 1
        if user.failed_logins >= s.max_failed_logins:
            user.locked_until = utcnow() + timedelta(minutes=s.lockout_minutes)
            user.failed_logins = 0
            audit.record(db, email, "auth.locked", f"user:{user.id}")
    audit.record(db, email[:100], "auth.login_failed", f"user:{user.id if user else '?'}",
                 after={"reason": why})
    db.commit()


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user and user.locked_until and user.locked_until > utcnow():
        raise HTTPException(423, "Too many failed attempts; try again later")
    if user is None or user.status != "active" or not verify_password(body.password,
                                                                      user.password_hash):
        _fail(db, user, email, "password")
        raise HTTPException(401, "Wrong email or password")
    out: dict = {"next": "totp"}
    if not user.totp_enabled:
        user.totp_secret = new_totp_secret()
        out = {"next": "enroll", "secret": user.totp_secret,
               "otpauth_uri": totp_uri(user.totp_secret, user.email)}
    token = open_session(db, user, "pending", request)
    db.commit()
    set_session_cookie(response, token, get_settings().pending_login_minutes / 60)
    return out


@router.post("/totp")
def totp(body: CodeIn, request: Request, response: Response, db: Session = Depends(get_db),
         ps=Depends(pending_session)):
    user, pending = ps
    if user.locked_until and user.locked_until > utcnow():
        raise HTTPException(423, "Too many failed attempts; try again later")
    step = verify_totp(user.totp_secret or "", body.code, user.totp_last_step)
    if step is None:
        _fail(db, user, user.email, "totp")
        raise HTTPException(401, "Wrong or expired code")
    if not user.totp_enabled:
        user.totp_enabled = True
        audit.record(db, user.email, "auth.totp_enrolled", f"user:{user.id}")
    user.totp_last_step = step
    user.failed_logins = 0
    pending.revoked = True
    token = open_session(db, user, "active", request)
    audit.record(db, user.email, "auth.login", f"user:{user.id}")
    db.commit()
    set_session_cookie(response, token, get_settings().session_hours)
    return me_out(user)


@router.post("/logout")
def logout(response: Response, db: Session = Depends(get_db), cs=Depends(current_session)):
    user, sess = cs
    sess.revoked = True
    audit.record(db, user.email, "auth.logout", f"user:{user.id}")
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return me_out(user)


@router.post("/password")
def change_password(body: PasswordIn, db: Session = Depends(get_db),
                    cs=Depends(current_session)):
    user, sess = cs
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong")
    if problem := password_problem(body.new_password):
        raise HTTPException(400, problem)
    if verify_password(body.new_password, user.password_hash):
        raise HTTPException(400, "Choose a different password")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    # Sign out every other session for this user.
    for other in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id,
                                                      AuthSession.id != sess.id)):
        other.revoked = True
    audit.record(db, user.email, "auth.password_changed", f"user:{user.id}")
    db.commit()
    return me_out(user)
