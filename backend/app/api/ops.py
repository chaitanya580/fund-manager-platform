"""Sync, reconciliation breaks, corporate actions and CSV reports (PRD §9.5, S15)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, reports, sync
from app.api.deps import accessible_portfolio_ids, current_user, get_portfolio, require_roles
from app.db import get_db
from app.domain.ledger import Ledger, LedgerError
from app.models import (CorporateActionRow, HoldingSnapshot, Portfolio, ReconBreak, SyncRun,
                        User, utcnow)
from app.services import corporate_actions, ledger_trades, load_state

router = APIRouter(prefix="/api", tags=["operations"])
FM = require_roles("fund_manager")
FM_ADMIN = require_roles("fund_manager", "admin")
STAFF = require_roles("admin", "fund_manager", "analyst")


def _run_out(r: SyncRun) -> dict:
    return {"id": r.id, "portfolio_id": r.portfolio_id, "started_at": r.started_at.isoformat() + "Z",
            "status": r.status, "by": r.by, "trades_added": r.trades_added,
            "trades_skipped": r.trades_skipped, "breaks": r.breaks, "message": r.message}


def _break_out(b: ReconBreak) -> dict:
    return {"id": b.id, "portfolio_id": b.portfolio_id, "kind": b.kind, "symbol": b.symbol,
            "expected": b.expected, "actual": b.actual, "detail": b.detail,
            "opened_at": b.opened_at.isoformat() + "Z", "resolved_by": b.resolved_by,
            "resolved_at": b.resolved_at.isoformat() + "Z" if b.resolved_at else None,
            "resolution": b.resolution}


# ------------------------------------------------------------------ sync
@router.post("/portfolios/{pid}/sync")
def run_sync(pid: int, db: Session = Depends(get_db), user: User = Depends(FM)):
    p = get_portfolio(db, user, pid)
    run = sync.sync_portfolio(db, p, user.email)
    db.commit()
    return _run_out(run)


@router.get("/portfolios/{pid}/sync-runs")
def sync_runs(pid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    get_portfolio(db, user, pid)
    rows = db.scalars(select(SyncRun).where(SyncRun.portfolio_id == pid)
                      .order_by(SyncRun.id.desc()).limit(50))
    return [_run_out(r) for r in rows]


@router.get("/sync-runs/{rid}/holdings")
def snapshot(rid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    run = db.get(SyncRun, rid)
    if run is None:
        raise HTTPException(404, "Not found")
    get_portfolio(db, user, run.portfolio_id)
    return [{"symbol": h.symbol, "quantity": h.quantity, "t1_quantity": h.t1_quantity,
             "free_quantity": h.free_quantity, "average_price": str(h.average_price),
             "last_price": str(h.last_price)}
            for h in db.scalars(select(HoldingSnapshot).where(HoldingSnapshot.sync_run_id == rid))]


# ------------------------------------------------------------------ breaks
@router.get("/recon/breaks")
def breaks(status: Literal["open", "all"] = "open", db: Session = Depends(get_db),
           user: User = Depends(STAFF)):
    ids = accessible_portfolio_ids(db, user)
    q = select(ReconBreak).where(ReconBreak.portfolio_id.in_(ids)).order_by(ReconBreak.id.desc())
    if status == "open":
        q = q.where(ReconBreak.resolved_at.is_(None))
    return [_break_out(b) for b in db.scalars(q.limit(200))]


class ResolveIn(BaseModel):
    resolution: str = Field(min_length=5, max_length=1000)


@router.post("/recon/breaks/{bid}/resolve")
def resolve(bid: int, body: ResolveIn, db: Session = Depends(get_db), user: User = Depends(FM)):
    """A person explains the difference (e.g. "bonus entered as corporate action 3"). Resolving
    doesn't change the ledger: fix the trades or corporate actions first, then sync again."""
    b = db.get(ReconBreak, bid)
    if b is None:
        raise HTTPException(404, "Not found")
    get_portfolio(db, user, b.portfolio_id)
    if b.resolved_at:
        raise HTTPException(409, "Already resolved")
    b.resolved_by, b.resolved_at, b.resolution = user.email, utcnow(), body.resolution
    audit.record(db, user.email, "recon.resolve", f"break:{b.id}",
                 after={"kind": b.kind, "symbol": b.symbol, "resolution": b.resolution})
    db.commit()
    return _break_out(b)


# ------------------------------------------------------------------ corporate actions
class ActionIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9&\-]+$")
    kind: Literal["split", "bonus"]
    ex_date: date
    ratio_new: int = Field(gt=0, le=1000)
    ratio_old: int = Field(gt=0, le=1000)
    note: str = Field(default="", max_length=500)


def _action_out(a: CorporateActionRow) -> dict:
    return {"id": a.id, "symbol": a.symbol, "kind": a.kind, "ex_date": a.ex_date.isoformat(),
            "ratio_new": a.ratio_new, "ratio_old": a.ratio_old, "note": a.note,
            "created_by": a.created_by}


@router.get("/corporate-actions")
def list_actions(db: Session = Depends(get_db), user: User = Depends(STAFF)):
    return [_action_out(a) for a in db.scalars(
        select(CorporateActionRow).order_by(CorporateActionRow.ex_date.desc()))]


@router.post("/corporate-actions", status_code=201)
def add_action(body: ActionIn, db: Session = Depends(get_db), user: User = Depends(FM_ADMIN)):
    """Applies to every portfolio holding the symbol. Split new:old = 2:1 doubles quantity and
    halves cost per share; bonus new:old = 1:1 adds one free share per share held."""
    if body.kind == "split" and body.ratio_new == body.ratio_old:
        raise HTTPException(422, "A 1:1 split changes nothing")
    row = CorporateActionRow(symbol=body.symbol, kind=body.kind, ex_date=body.ex_date,
                             ratio_new=body.ratio_new, ratio_old=body.ratio_old, note=body.note,
                             created_by=user.email)
    db.add(row)
    db.flush()
    actions = corporate_actions(db)
    for pid in db.scalars(select(Portfolio.id)):  # every ledger must still build
        try:
            Ledger.from_trades(ledger_trades(db, pid), actions=actions)
        except LedgerError as e:
            db.rollback()
            raise HTTPException(422, f"Portfolio {pid}: {e}") from e
    audit.record(db, user.email, "corporate_action.create", f"corporate_action:{row.id}",
                 after=_action_out(row))
    db.commit()
    return _action_out(row)


# ------------------------------------------------------------------ reports
@router.get("/portfolios/{pid}/reports/{kind}.csv")
def report(pid: int, kind: Literal["holdings", "capital-gains", "trades"], fy: int | None = None,
           db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Clients can download their own portfolio's reports (get_portfolio checks access)."""
    p = get_portfolio(db, user, pid)
    st = load_state(db, p)
    if kind == "holdings":
        if st.valuation.missing_prices:
            raise HTTPException(409, "Prices missing for " + ", ".join(st.valuation.missing_prices))
        body = reports.holdings_csv(st)
    elif kind == "capital-gains":
        body = reports.capital_gains_csv(st, fy)
    else:
        body = reports.trades_csv(st)
    name = f"portfolio-{pid}-{kind}{f'-FY{fy}' if fy else ''}.csv"
    audit.record(db, user.email, "report.download", f"portfolio:{pid}", after={"kind": kind, "fy": fy})
    db.commit()
    return Response(body, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
