"""Data sources (Phase 6): where research data comes from, and the EcoData import.

Every research row records its source. This module reports how many rows each source supplied and
whether EcoData is configured, and imports from EcoData through the same validation as the CSV
research upload. It never presents a source as connected before an import has succeeded.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import require_roles
from app.api.research import (CompanyIn, EventIn, FinancialIn, NewsIn, SegmentIn, _upsert_financial,
                              _upsert_segment, sym_ok)
from app.config import get_settings
from app.db import get_db
from app.ecodata import KINDS, EcoDataClient, EcoDataConfig, EcoDataError
from app.models import (AuditLog, Candle, Company, CompanySegment, CorporateEvent, Financial,
                        NewsItem, Transcript, User, utcnow)

router = APIRouter(prefix="/api", tags=["data-sources"])
STAFF = require_roles("admin", "fund_manager", "analyst")
IMPORTERS = require_roles("admin", "fund_manager", "analyst")
TABLES = {"companies": Company, "financials": Financial, "events": CorporateEvent,
          "news": NewsItem, "segments": CompanySegment, "transcripts": Transcript,
          "prices": Candle}
LABELS = {"manual": "Entered by staff", "upload": "CSV upload", "sample": "Sample (fictional)",
          "ecodata": "EcoData", "kite": "Zerodha historical prices"}
IMPORT_ACTION = "datasource.ecodata.import"

# Test seam: the HTTP client used for EcoData (None = a real httpx client).
_http_client = None


class PriceIn(BaseModel):
    day: date
    open: Decimal = Field(gt=0)
    high: Decimal = Field(gt=0)
    low: Decimal = Field(gt=0)
    close: Decimal = Field(gt=0)
    volume: int = Field(ge=0)

    @model_validator(mode="after")
    def _range(self):
        if not (self.low <= min(self.open, self.close) and self.high >= max(self.open, self.close)):
            raise ValueError("low/high do not bracket open/close")
        return self


MODELS = {"profile": CompanyIn, "financials": FinancialIn, "events": EventIn, "news": NewsIn,
          "segments": SegmentIn, "prices": PriceIn}


def _counts(db: Session) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for name, model in TABLES.items():
        for src, n in db.execute(select(model.source, func.count()).group_by(model.source)):
            out.setdefault(src, {})[name] = n
    return out


def ecodata_status(db: Session) -> dict:
    cfg = EcoDataConfig.from_settings(get_settings())
    last = db.scalar(select(AuditLog).where(AuditLog.action == IMPORT_ACTION)
                     .order_by(AuditLog.id.desc()).limit(1))
    last_ok = db.scalar(select(AuditLog).where(AuditLog.action == IMPORT_ACTION,
                                               AuditLog.entity == "ecodata:ok")
                        .order_by(AuditLog.id.desc()).limit(1))
    if not cfg.configured:
        state, detail = "not_configured", "; ".join(cfg.problems)
    elif last is None:
        state, detail = "configured_untested", "Configured; no import has been run yet"
    elif last.entity == "ecodata:ok":
        state, detail = "connected", "Last import succeeded"
    else:
        state, detail = "error", (last.after or {}).get("error", "Last import failed")
    return {"id": "ecodata", "label": "EcoData", "status": state, "detail": detail,
            "endpoints": sorted(cfg.endpoints), "kinds": list(KINDS),
            "last_import_at": last.at.isoformat() + "Z" if last else None,
            "last_success_at": last_ok.at.isoformat() + "Z" if last_ok else None}


@router.get("/data-sources")
def data_sources(db: Session = Depends(get_db), user: User = Depends(STAFF)):
    counts = _counts(db)
    s = get_settings()
    rows = [ecodata_status(db)]
    for src in ("manual", "upload", "sample", "kite"):
        c = counts.get(src, {})
        rows.append({"id": src, "label": LABELS[src], "status": "in_use" if c else "unused",
                     "detail": "", "rows": c})
    rows[0]["rows"] = counts.get("ecodata", {})
    return {"sources": rows, "broker": s.broker,
            "note": "Rows are labelled with their source on every research screen. Sample rows "
                    "are fictional demo data."}


class ImportIn(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=50)
    kinds: list[str] = Field(min_length=1)
    dry_run: bool = True


def _save(db: Session, kind: str, sym: str, m, user: User) -> bool:
    """Write one validated record with source 'ecodata'. Returns False for an exact duplicate."""
    if kind == "profile":
        c = db.scalar(select(Company).where(Company.symbol == sym))
        if c is None:
            c = Company(symbol=sym)
            db.add(c)
        for k, v in m.model_dump().items():
            setattr(c, k, v)
        c.source, c.updated_by, c.updated_at = "ecodata", user.email, utcnow()
    elif kind == "financials":
        _upsert_financial(db, sym, m, "ecodata")
    elif kind == "segments":
        _upsert_segment(db, sym, m, "ecodata")
    elif kind == "events":
        if db.scalar(select(CorporateEvent.id).where(
                CorporateEvent.symbol == sym, CorporateEvent.event_date == m.event_date,
                CorporateEvent.kind == m.kind, CorporateEvent.title == m.title)):
            return False
        db.add(CorporateEvent(symbol=sym, **m.model_dump(), source="ecodata",
                              created_by=user.email))
    elif kind == "news":
        at = m.published_at.replace(tzinfo=None)
        if db.scalar(select(NewsItem.id).where(NewsItem.symbol == sym, NewsItem.published_at == at,
                                               NewsItem.headline == m.headline)):
            return False
        db.add(NewsItem(symbol=sym, **{**m.model_dump(), "published_at": at}, source="ecodata"))
    elif kind == "prices":
        row = db.scalar(select(Candle).where(Candle.symbol == sym, Candle.day == m.day))
        if row is None:
            row = Candle(symbol=sym, day=m.day, exchange="NSE")
            db.add(row)
        for k in ("open", "high", "low", "close", "volume"):
            setattr(row, k, getattr(m, k))
        row.source = "ecodata"
    return True


@router.post("/data-sources/ecodata/import")
def ecodata_import(body: ImportIn, db: Session = Depends(get_db),
                   user: User = Depends(IMPORTERS)):
    """Pull records for the given symbols and kinds. All records are validated first; nothing is
    saved unless every record is valid and dry_run is false (all or nothing)."""
    bad = [k for k in body.kinds if k not in KINDS]
    if bad:
        raise HTTPException(422, f"Unknown kinds: {', '.join(bad)}")
    syms = [sym_ok(x) for x in body.symbols]
    cfg = EcoDataConfig.from_settings(get_settings())
    try:
        client = EcoDataClient(cfg, _http_client)
    except EcoDataError as e:
        raise HTTPException(409, str(e)) from e
    rows, errors, fetched = [], [], {}
    try:
        for sym in syms:
            for kind in body.kinds:
                recs = client.fetch(kind, sym)
                fetched[f"{sym}:{kind}"] = len(recs)
                for i, r in enumerate(recs):
                    try:
                        rows.append((kind, sym, MODELS[kind](**r)))
                    except ValidationError as e:
                        errors.append({"symbol": sym, "kind": kind, "record": i, "error": "; ".join(
                            f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())})
    except EcoDataError as e:
        audit.record(db, user.email, IMPORT_ACTION, "ecodata:failed",
                     after={"error": str(e), "symbols": syms, "kinds": body.kinds})
        db.commit()
        raise HTTPException(502, str(e)) from e
    out = {"fetched": fetched, "valid": len(rows), "errors": errors[:200], "saved": 0,
           "duplicates": 0, "dry_run": body.dry_run}
    if errors or body.dry_run:
        audit.record(db, user.email, IMPORT_ACTION, "ecodata:ok",
                     after={"symbols": syms, "kinds": body.kinds, "dry_run": True,
                            "valid": len(rows), "invalid": len(errors)})
        db.commit()
        return out
    for kind, sym, m in rows:
        if _save(db, kind, sym, m, user):
            out["saved"] += 1
        else:
            out["duplicates"] += 1
    audit.record(db, user.email, IMPORT_ACTION, "ecodata:ok",
                 after={"symbols": syms, "kinds": body.kinds, "saved": out["saved"],
                        "duplicates": out["duplicates"]})
    db.commit()
    return out
