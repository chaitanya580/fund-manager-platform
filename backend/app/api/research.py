"""Company research: profiles, financials, events, news, transcripts, commitments, and the
behavioural / technical / fundamental analytics computed from them.

Every stored row carries a `source`; every response repeats it so the screen can label sample or
unreviewed data. Analytics are descriptive, never trade instructions.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import audit
from app import research as rs
from app.api.deps import accessible_portfolio_ids, get_portfolio, require_roles
from app.api.serialize import s
from app.db import get_db
from app.domain.behaviour import Reaction, correlation, sentiment
from app.domain.fundamentals import Ratios
from app.domain.technical import Technicals, log_returns
from app.domain.transcripts import analyse, judge, summary as call_summary
from app.models import (Commitment, Company, CompanySegment, CorporateEvent, Financial, NewsItem,
                        Portfolio, Transcript, User, utcnow)
from app.services import load_state

router = APIRouter(prefix="/api", tags=["research"])
STAFF = require_roles("admin", "fund_manager", "analyst")
WRITERS = require_roles("admin", "fund_manager", "analyst")  # research is analysts' work
SYMBOL = r"^[A-Z0-9&\-]{1,40}$"
Source = Literal["manual", "upload", "sample", "ecodata"]


def sym_ok(symbol: str) -> str:
    import re
    sym = symbol.upper()
    if not re.match(SYMBOL, sym):
        raise HTTPException(422, "Bad symbol")
    return sym


# ------------------------------------------------------------------ serialisers
def company_out(c: Company | None, symbol: str) -> dict:
    if c is None:
        return {"symbol": symbol, "name": "", "exchange": "NSE", "country": "IN", "sector": "",
                "industry": "", "business_model": "", "competitive_advantages": "",
                "key_risks": "", "shares_outstanding": None, "benchmark": None, "source": None,
                "source_label": "No profile yet", "updated_by": "", "updated_at": None}
    return {"symbol": c.symbol, "name": c.name, "exchange": c.exchange, "country": c.country,
            "sector": c.sector, "industry": c.industry, "business_model": c.business_model,
            "competitive_advantages": c.competitive_advantages, "key_risks": c.key_risks,
            "shares_outstanding": c.shares_outstanding, "benchmark": c.benchmark,
            "source": c.source, "source_label": rs.SOURCE_LABEL.get(c.source, c.source),
            "updated_by": c.updated_by, "updated_at": c.updated_at.isoformat() + "Z"}


def technical_out(t: Technicals | None) -> dict | None:
    if t is None:
        return None
    d = dict(t.__dict__)
    d["as_of"] = t.as_of.isoformat()
    return d


def ratios_out(r: Ratios) -> dict:
    return {k: (s(v) if isinstance(v, Decimal) else v) for k, v in r.__dict__.items()}


def reaction_out(x: Reaction) -> dict:
    e = x.event
    return {"event_id": e.id, "kind": e.kind, "title": e.title, "date": e.day.isoformat(),
            "trading_day": x.trading_day.isoformat(), "metric": e.metric,
            "expected": s(e.expected), "actual": s(e.actual), "surprise_pct": x.surprise_pct,
            "pre_drift_pct": x.pre_drift_pct, "day_pct": x.day_pct, "short_pct": x.short_pct,
            "excess_short_pct": x.excess_short_pct, "volume_ratio": x.volume_ratio,
            "sentiment": None if x.sentiment is None else {
                "score": x.sentiment.score, "label": x.sentiment.label,
                "positive": x.sentiment.positive, "negative": x.sentiment.negative},
            "reading": x.reading}


def financial_out(f: Financial) -> dict:
    return {"id": f.id, "period_end": f.period_end.isoformat(), "period_type": f.period_type,
            "label": f.label, **{k: s(getattr(f, k)) for k in FIN_FIELDS}, "source": f.source}


FIN_FIELDS = ("revenue", "ebitda", "net_profit", "eps", "total_assets", "equity", "debt",
              "operating_cash_flow", "dividend_per_share")


def event_out(e: CorporateEvent) -> dict:
    return {"id": e.id, "symbol": e.symbol, "kind": e.kind, "event_date": e.event_date.isoformat(),
            "title": e.title, "detail": e.detail, "metric": e.metric, "expected": s(e.expected),
            "actual": s(e.actual), "url": e.url, "source": e.source, "created_by": e.created_by}


def news_out(n: NewsItem) -> dict:
    st = sentiment(f"{n.headline}. {n.summary}")
    return {"id": n.id, "symbol": n.symbol, "published_at": n.published_at.isoformat() + "Z",
            "headline": n.headline, "summary": n.summary, "publisher": n.publisher, "url": n.url,
            "source": n.source, "sentiment": {"score": st.score, "label": st.label,
                                              "positive": st.positive, "negative": st.negative}}


def commitment_out(c: Commitment, period: str = "") -> dict:
    today = date.today()
    return {"id": c.id, "symbol": c.symbol, "transcript_id": c.transcript_id, "period": period,
            "statement": c.statement, "metric": c.metric, "baseline": s(c.baseline),
            "target": s(c.target), "unit": c.unit, "made_on": c.made_on.isoformat(),
            "due_by": c.due_by.isoformat() if c.due_by else None, "status": c.status,
            "actual": s(c.actual), "evidence": c.evidence, "confidence": c.confidence,
            "extracted_by": c.extracted_by, "reviewed_by": c.reviewed_by,
            "reviewed_at": c.reviewed_at.isoformat() + "Z" if c.reviewed_at else None,
            "overdue": c.status == "open" and c.due_by is not None and c.due_by < today,
            "suggested_verdict": judge(c.target, c.actual) if c.unit not in ("", "x") else None}


# ------------------------------------------------------------------ companies
def universe(db: Session, user: User) -> list[str]:
    """Symbols with a profile, plus everything held or targeted in the user's portfolios."""
    syms = set(db.scalars(select(Company.symbol)))
    for pid in accessible_portfolio_ids(db, user):
        st = load_state(db, db.get(Portfolio, pid))
        syms |= {r.symbol for r in st.valuation.rows}
    return sorted(syms)


@router.get("/companies")
def list_companies(db: Session = Depends(get_db), user: User = Depends(STAFF)):
    held: dict[str, list[str]] = {}
    for pid in accessible_portfolio_ids(db, user):
        p = db.get(Portfolio, pid)
        for r in load_state(db, p).valuation.rows:
            if r.qty > 0:
                held.setdefault(r.symbol, []).append(p.name)
    out = []
    for sym in universe(db, user):
        c = rs.company(db, sym)
        n_tr = len(list(db.scalars(select(Transcript.id).where(Transcript.symbol == sym))))
        n_fin = len(list(db.scalars(select(Financial.id).where(Financial.symbol == sym))))
        n_ev = len(list(db.scalars(select(CorporateEvent.id).where(CorporateEvent.symbol == sym))))
        n_news = len(list(db.scalars(select(NewsItem.id).where(NewsItem.symbol == sym))))
        out.append({**company_out(c, sym), "held_in": held.get(sym, []),
                    "counts": {"financials": n_fin, "events": n_ev, "news": n_news,
                               "transcripts": n_tr}})
    return out


class CompanyIn(BaseModel):
    name: str = Field(default="", max_length=200)
    exchange: Literal["NSE", "BSE", "NYSE", "NASDAQ"] = "NSE"
    country: Literal["IN", "US"] = "IN"
    sector: str = Field(default="", max_length=100)
    industry: str = Field(default="", max_length=100)
    business_model: str = Field(default="", max_length=8000)
    competitive_advantages: str = Field(default="", max_length=8000)
    key_risks: str = Field(default="", max_length=8000)
    shares_outstanding: int | None = Field(default=None, ge=0)
    benchmark: str | None = Field(default=None, pattern=SYMBOL)


@router.get("/companies/{symbol}")
def get_company(symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    segs = rs.segments(db, sym)
    return {**company_out(rs.company(db, sym), sym),
            "segments": {p: [{"segment": x.segment, "revenue": s(x.revenue), "source": x.source}
                             for x in v] for p, v in segs.items()}}


@router.put("/companies/{symbol}")
def put_company(symbol: str, body: CompanyIn, db: Session = Depends(get_db),
                user: User = Depends(WRITERS)):
    sym = sym_ok(symbol)
    c = rs.company(db, sym)
    before = company_out(c, sym) if c else None
    if c is None:
        c = Company(symbol=sym)
        db.add(c)
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    c.source, c.updated_by, c.updated_at = "manual", user.email, utcnow()
    db.flush()
    audit.record(db, user.email, "company.update", f"company:{sym}", before=before,
                 after=body.model_dump())
    db.commit()
    return company_out(c, sym)


# ------------------------------------------------------------------ data entry
class FinancialIn(BaseModel):
    period_end: date
    period_type: Literal["Q", "FY"]
    label: str = Field(default="", max_length=20)
    revenue: Decimal | None = None
    ebitda: Decimal | None = None
    net_profit: Decimal | None = None
    eps: Decimal | None = None
    total_assets: Decimal | None = None
    equity: Decimal | None = None
    debt: Decimal | None = None
    operating_cash_flow: Decimal | None = None
    dividend_per_share: Decimal | None = None


class EventIn(BaseModel):
    kind: Literal["results", "dividend", "guidance", "news", "agm", "rating", "other"]
    event_date: date
    title: str = Field(min_length=3, max_length=300)
    detail: str = Field(default="", max_length=8000)
    metric: str = Field(default="", max_length=60)
    expected: Decimal | None = None
    actual: Decimal | None = None
    url: str = Field(default="", max_length=500)


class NewsIn(BaseModel):
    published_at: datetime
    headline: str = Field(min_length=3, max_length=500)
    summary: str = Field(default="", max_length=8000)
    publisher: str = Field(default="", max_length=100)
    url: str = Field(default="", max_length=500)


class SegmentIn(BaseModel):
    period: str = Field(min_length=2, max_length=20)
    segment: str = Field(min_length=1, max_length=100)
    revenue: Decimal = Field(ge=0)


def _upsert_financial(db: Session, sym: str, f: FinancialIn, source: str) -> None:
    row = db.scalar(select(Financial).where(Financial.symbol == sym,
                                            Financial.period_end == f.period_end,
                                            Financial.period_type == f.period_type))
    if row is None:
        row = Financial(symbol=sym, period_end=f.period_end, period_type=f.period_type)
        db.add(row)
    for k, v in f.model_dump().items():
        setattr(row, k, v)
    row.source = source


def _add_event(db, sym, e: EventIn, user, source):
    db.add(CorporateEvent(symbol=sym, **e.model_dump(), source=source, created_by=user.email))


def _add_news(db, sym, n: NewsIn, user, source):
    db.add(NewsItem(symbol=sym, **{**n.model_dump(), "published_at": n.published_at.replace(
        tzinfo=None)}, source=source))


def _upsert_segment(db, sym, g: SegmentIn, source):
    row = db.scalar(select(CompanySegment).where(
        CompanySegment.symbol == sym, CompanySegment.period == g.period,
        CompanySegment.segment == g.segment))
    if row is None:
        db.add(CompanySegment(symbol=sym, **g.model_dump(), source=source))
    else:
        row.revenue, row.source = g.revenue, source


@router.post("/companies/{symbol}/financials", status_code=201)
def add_financials(symbol: str, body: list[FinancialIn], db: Session = Depends(get_db),
                   user: User = Depends(WRITERS)):
    sym = sym_ok(symbol)
    for f in body:
        _upsert_financial(db, sym, f, "manual")
    audit.record(db, user.email, "financials.upsert", f"company:{sym}", after={"rows": len(body)})
    db.commit()
    return {"saved": len(body)}


@router.post("/companies/{symbol}/events", status_code=201)
def add_event(symbol: str, body: EventIn, db: Session = Depends(get_db),
              user: User = Depends(WRITERS)):
    sym = sym_ok(symbol)
    _add_event(db, sym, body, user, "manual")
    audit.record(db, user.email, "event.add", f"company:{sym}", after=body.model_dump(mode="json"))
    db.commit()
    return {"ok": True}


@router.post("/companies/{symbol}/news", status_code=201)
def add_news(symbol: str, body: NewsIn, db: Session = Depends(get_db),
             user: User = Depends(WRITERS)):
    sym = sym_ok(symbol)
    _add_news(db, sym, body, user, "manual")
    audit.record(db, user.email, "news.add", f"company:{sym}", after=body.model_dump(mode="json"))
    db.commit()
    return {"ok": True}


@router.post("/companies/{symbol}/segments", status_code=201)
def add_segments(symbol: str, body: list[SegmentIn], db: Session = Depends(get_db),
                 user: User = Depends(WRITERS)):
    sym = sym_ok(symbol)
    for g in body:
        _upsert_segment(db, sym, g, "manual")
    audit.record(db, user.email, "segments.upsert", f"company:{sym}", after={"rows": len(body)})
    db.commit()
    return {"saved": len(body)}


@router.delete("/events/{eid}")
def delete_event(eid: int, db: Session = Depends(get_db), user: User = Depends(WRITERS)):
    e = db.get(CorporateEvent, eid)
    if e is None:
        raise HTTPException(404, "Not found")
    audit.record(db, user.email, "event.delete", f"event:{eid}", before=event_out(e))
    db.delete(e)
    db.commit()
    return {"ok": True}


@router.delete("/news/{nid}")
def delete_news(nid: int, db: Session = Depends(get_db), user: User = Depends(WRITERS)):
    n = db.get(NewsItem, nid)
    if n is None:
        raise HTTPException(404, "Not found")
    audit.record(db, user.email, "news.delete", f"news:{nid}", before={"headline": n.headline})
    db.delete(n)
    db.commit()
    return {"ok": True}


class UploadIn(BaseModel):
    kind: Literal["financials", "events", "news", "segments"]
    csv: str = Field(min_length=1, max_length=5_000_000)
    dry_run: bool = True


UPLOAD_MODEL = {"financials": FinancialIn, "events": EventIn, "news": NewsIn,
                "segments": SegmentIn}


@router.post("/research/upload")
def upload(body: UploadIn, db: Session = Depends(get_db), user: User = Depends(WRITERS)):
    """CSV with a `symbol` column plus the fields of the chosen kind. All rows are validated;
    nothing is saved unless all are valid and dry_run is false. Source is recorded as 'upload'."""
    model = UPLOAD_MODEL[body.kind]
    reader = csv.DictReader(io.StringIO(body.csv.lstrip("﻿")))
    if "symbol" not in [c.strip().lower() for c in (reader.fieldnames or [])]:
        raise HTTPException(422, "CSV needs a symbol column")
    rows, errors = [], []
    for n, raw in enumerate(reader, start=2):
        r = {k.strip().lower(): (v.strip() if v else None) for k, v in raw.items() if k}
        if not any(r.values()):
            continue
        try:
            sym = sym_ok(r.pop("symbol") or "")
            rows.append((sym, model(**{k: v for k, v in r.items() if v not in (None, "")})))
        except (ValidationError, HTTPException) as e:
            msg = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()) \
                if isinstance(e, ValidationError) else e.detail
            errors.append({"line": n, "error": msg})
        if len(rows) + len(errors) > 20000:
            raise HTTPException(422, "At most 20,000 rows per upload")
    out = {"kind": body.kind, "rows": len(rows), "errors": errors[:200], "saved": False,
           "symbols": sorted({x for x, _ in rows})}
    if errors or body.dry_run or not rows:
        return out
    for sym, m in rows:
        if body.kind == "financials":
            _upsert_financial(db, sym, m, "upload")
        elif body.kind == "events":
            _add_event(db, sym, m, user, "upload")
        elif body.kind == "news":
            _add_news(db, sym, m, user, "upload")
        else:
            _upsert_segment(db, sym, m, "upload")
    audit.record(db, user.email, f"research.upload.{body.kind}", "research",
                 after={"rows": len(rows), "symbols": out["symbols"][:50]})
    db.commit()
    return {**out, "saved": True}


# ------------------------------------------------------------------ analytics
def _sources(src: set[str]) -> list[dict]:
    return [{"source": x, "label": rs.SOURCE_LABEL.get(x, x)} for x in sorted(src)]


@router.get("/companies/{symbol}/prices")
def prices(symbol: str, days: int = Query(365, ge=30, le=2000), db: Session = Depends(get_db),
           user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    bs, src = rs.bars(db, sym, days)
    evs = rs.events(db, sym)
    return {"symbol": sym, "sources": _sources(src),
            "bars": [{"day": b.day.isoformat(), "open": b.open, "high": b.high, "low": b.low,
                      "close": b.close, "volume": b.volume} for b in bs],
            "events": [{"id": e.id, "date": e.day.isoformat(), "kind": e.kind, "title": e.title}
                       for e in evs if bs and e.day >= bs[0].day]}


@router.get("/companies/{symbol}/technicals")
def get_technicals(symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    t, src = rs.technical_view(db, sym)
    return {"symbol": sym, "sources": _sources(src), "technicals": technical_out(t)}


@router.get("/companies/{symbol}/fundamentals")
def get_fundamentals(symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    r, price = rs.fundamental_view(db, sym)
    fins = list(db.scalars(select(Financial).where(Financial.symbol == sym)
                           .order_by(Financial.period_end.desc())))
    return {"symbol": sym, "price": s(price), "ratios": ratios_out(r),
            "financials": [financial_out(f) for f in fins],
            "sources": _sources({f.source for f in fins})}


@router.get("/companies/{symbol}/behaviour")
def get_behaviour(symbol: str, days: int = Query(450, ge=60, le=2000),
                  db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    p, bs, src = rs.behaviour_profile(db, sym, days)
    ev_src = {e.source for e in db.scalars(select(CorporateEvent).where(
        CorporateEvent.symbol == sym))} | {n.source for n in db.scalars(select(NewsItem).where(
            NewsItem.symbol == sym))}
    g = p.regime
    return {
        "symbol": sym, "price_sources": _sources(src), "event_sources": _sources(ev_src),
        "bars": len(bs), "from": bs[0].day.isoformat() if bs else None,
        "to": bs[-1].day.isoformat() if bs else None,
        "regime": {"label": g.label, "ratio": g.ratio, "recent_avg": g.recent_avg,
                   "base_avg": g.base_avg},
        "spikes": [{"day": x.day.isoformat(), "volume": x.volume, "avg_volume": x.avg_volume,
                    "z": x.z, "move_pct": x.move_pct,
                    "explained": x not in p.unexplained_spikes} for x in p.spikes],
        "reactions": [reaction_out(x) for x in p.reactions],
        "by_kind": [k.__dict__ for k in p.by_kind],
        "insights": p.insights,
        "method": "Raw returns around each event (no market benchmark unless the company "
                  "profile names one). Volume spike = 2+ standard deviations above the prior "
                  "20-day mean. Sentiment = finance word lexicon. Coincidence is not causation.",
    }


@router.get("/portfolios/{pid}/behaviour")
def portfolio_behaviour(pid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    st = load_state(db, get_portfolio(db, user, pid))
    rows, srcs = [], set()
    for r in st.valuation.rows:
        if r.qty <= 0:
            continue
        p, bs, src = rs.behaviour_profile(db, r.symbol)
        srcs |= src
        last_spike = p.spikes[-1] if p.spikes else None
        last_re = p.reactions[-1] if p.reactions else None
        rets = log_returns([b.close for b in bs[-61:]])
        rows.append({
            "symbol": r.symbol, "weight": s(r.weight), "regime": p.regime.label,
            "volume_ratio": p.regime.ratio, "spikes_90d": sum(
                1 for x in p.spikes if (date.today() - x.day).days <= 90),
            "last_spike": None if not last_spike else {
                "day": last_spike.day.isoformat(), "z": last_spike.z,
                "move_pct": last_spike.move_pct},
            "last_event": None if not last_re else reaction_out(last_re),
            "unexplained_spikes": len(p.unexplained_spikes), "insights": p.insights[:3],
            "_rets": rets})
    syms = [x["symbol"] for x in rows]
    corr = [[correlation(a["_rets"], b["_rets"]) if a is not b else 1.0 for b in rows]
            for a in rows]
    for x in rows:
        x.pop("_rets")
    return {"holdings": rows, "symbols": syms, "correlation_60d": corr,
            "price_sources": _sources(srcs)}


@router.get("/compare")
def compare(symbols: str = Query(..., description="Comma-separated, 2 to 6"),
            db: Session = Depends(get_db), user: User = Depends(STAFF)):
    syms = [sym_ok(x.strip()) for x in symbols.split(",") if x.strip()]
    if not 2 <= len(syms) <= 6 or len(set(syms)) != len(syms):
        raise HTTPException(422, "Compare 2 to 6 different symbols")
    out, rets = [], {}
    for sym in syms:
        r, price = rs.fundamental_view(db, sym)
        t, src = rs.technical_view(db, sym)
        p, bs, _ = rs.behaviour_profile(db, sym)
        segs = rs.segments(db, sym)
        latest = max(segs) if segs else None
        seg_rows = segs.get(latest, []) if latest else []
        total = sum((x.revenue for x in seg_rows), Decimal(0))
        top_share = (max(x.revenue for x in seg_rows) / total * 100) if seg_rows and total else None
        rets[sym] = log_returns([b.close for b in bs[-121:]])
        out.append({
            "company": company_out(rs.company(db, sym), sym), "price": s(price),
            "ratios": ratios_out(r), "technicals": technical_out(t),
            "behaviour": {"regime": p.regime.label, "volume_ratio": p.regime.ratio,
                          "by_kind": [k.__dict__ for k in p.by_kind], "insights": p.insights},
            "segments": {"period": latest, "rows": [
                {"segment": x.segment, "revenue": s(x.revenue),
                 "share_pct": s(x.revenue / total * 100) if total else None} for x in seg_rows],
                "largest_share_pct": s(top_share),
                "count": len(seg_rows)},
            "price_sources": _sources(src)})
    corr = {a: {b: (1.0 if a == b else correlation(rets[a], rets[b])) for b in syms} for a in syms}
    return {"symbols": syms, "items": out, "correlation_120d": corr}


# ------------------------------------------------------------------ events & news lists
@router.get("/companies/{symbol}/events")
def list_events(symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    return [event_out(e) for e in db.scalars(select(CorporateEvent).where(
        CorporateEvent.symbol == sym).order_by(CorporateEvent.event_date.desc()))]


@router.get("/companies/{symbol}/news")
def list_news(symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    return [news_out(n) for n in db.scalars(select(NewsItem).where(
        NewsItem.symbol == sym).order_by(NewsItem.published_at.desc()))]


# ------------------------------------------------------------------ transcripts & commitments
class TranscriptIn(BaseModel):
    period: str = Field(min_length=2, max_length=20)
    call_date: date
    media: Literal["text", "audio", "video"] = "text"
    source_url: str = Field(default="", max_length=500)
    text: str = Field(min_length=20, max_length=2_000_000)


def transcript_out(t: Transcript, full: bool = False) -> dict:
    d = {"id": t.id, "symbol": t.symbol, "period": t.period,
         "call_date": t.call_date.isoformat(), "media": t.media, "source_url": t.source_url,
         "summary": t.summary.split("\n") if t.summary else [], "summary_by": t.summary_by,
         "source": t.source, "source_label": rs.SOURCE_LABEL.get(t.source, t.source),
         "uploaded_by": t.uploaded_by, "uploaded_at": t.uploaded_at.isoformat() + "Z",
         "chars": len(t.text)}
    if full:
        st = analyse(t.text, t.call_date)
        d["text"] = t.text
        d["statements"] = [{"index": x.index, "text": x.text, "forward": x.forward,
                            "commitment": x.is_commitment, "metric": x.metric,
                            "target": s(x.target), "unit": x.unit,
                            "due_by": x.due_by.isoformat() if x.due_by else None,
                            "deadline_text": x.deadline_text, "confidence": x.confidence,
                            "tone": x.tone} for x in st]
        tone = sentiment(t.text)
        d["tone"] = {"score": tone.score, "label": tone.label,
                     "positive": len(tone.positive), "negative": len(tone.negative),
                     "uncertain": len(tone.uncertain)}
    return d


def ingest_transcript(db: Session, sym: str, body: TranscriptIn, actor: str,
                      source: str = "upload") -> Transcript:
    if db.scalar(select(Transcript.id).where(Transcript.symbol == sym,
                                             Transcript.period == body.period)):
        raise HTTPException(409, f"{sym} already has a transcript for {body.period}")
    st = analyse(body.text, body.call_date)
    t = Transcript(symbol=sym, **body.model_dump(), summary="\n".join(call_summary(st)),
                   summary_by="rules", source=source, uploaded_by=actor)
    db.add(t)
    db.flush()
    for x in st:
        if x.is_commitment:
            db.add(Commitment(symbol=sym, transcript_id=t.id, statement=x.text,
                              topic=x.metric or "other", metric=x.metric, target=x.target,
                              unit=x.unit, made_on=body.call_date, due_by=x.due_by,
                              status="candidate", confidence=x.confidence, extracted_by="rules"))
    return t


@router.get("/companies/{symbol}/transcripts")
def list_transcripts(symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol)
    return [transcript_out(t) for t in db.scalars(select(Transcript).where(
        Transcript.symbol == sym).order_by(Transcript.call_date.desc()))]


@router.post("/companies/{symbol}/transcripts", status_code=201)
def add_transcript(symbol: str, body: TranscriptIn, db: Session = Depends(get_db),
                   user: User = Depends(WRITERS)):
    sym = sym_ok(symbol)
    t = ingest_transcript(db, sym, body, user.email)
    n = len(list(db.scalars(select(Commitment.id).where(Commitment.transcript_id == t.id))))
    audit.record(db, user.email, "transcript.add", f"transcript:{t.id}",
                 after={"symbol": sym, "period": body.period, "candidates": n})
    db.commit()
    return {**transcript_out(t), "candidates": n}


@router.get("/transcripts/{tid}")
def get_transcript(tid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    t = db.get(Transcript, tid)
    if t is None:
        raise HTTPException(404, "Not found")
    return transcript_out(t, full=True)


@router.delete("/transcripts/{tid}")
def delete_transcript(tid: int, db: Session = Depends(get_db), user: User = Depends(WRITERS)):
    t = db.get(Transcript, tid)
    if t is None:
        raise HTTPException(404, "Not found")
    reviewed = db.scalar(select(Commitment.id).where(Commitment.transcript_id == tid,
                                                     Commitment.status != "candidate"))
    if reviewed:
        raise HTTPException(409, "Commitments from this call have been reviewed; withdraw them "
                                 "instead of deleting the transcript")
    db.execute(delete(Commitment).where(Commitment.transcript_id == tid))
    audit.record(db, user.email, "transcript.delete", f"transcript:{tid}",
                 before={"symbol": t.symbol, "period": t.period})
    db.delete(t)
    db.commit()
    return {"ok": True}


def _periods(db: Session) -> dict[int, str]:
    return {t.id: t.period for t in db.scalars(select(Transcript))}


@router.get("/commitments")
def list_commitments(symbol: str | None = None, status: str | None = None,
                     db: Session = Depends(get_db), user: User = Depends(STAFF)):
    sym = sym_ok(symbol) if symbol else None
    rows, cards = rs.scorecard(db, sym)
    per = _periods(db)
    items = [commitment_out(c, per.get(c.transcript_id, "")) for c in rows
             if status is None or c.status == status]
    return {
        "items": items,
        "scorecards": {k: {"counts": v.counts, "judged": v.judged,
                           "credibility_pct": v.credibility_pct,
                           "flags": [f.__dict__ for f in v.flags]} for k, v in cards.items()},
        "method": "Candidates are extracted by rules from call transcripts and must be "
                  "confirmed by an analyst. Credibility = (achieved + half of partly) / judged.",
    }


class CommitmentIn(BaseModel):
    statement: str = Field(min_length=5, max_length=4000)
    metric: str = Field(default="", max_length=60)
    baseline: Decimal | None = None
    target: Decimal | None = None
    unit: str = Field(default="", max_length=20)
    made_on: date
    due_by: date | None = None


class CommitmentPatch(BaseModel):
    status: Literal["candidate", "open", "achieved", "partly", "missed", "withdrawn"] | None = None
    metric: str | None = Field(default=None, max_length=60)
    target: Decimal | None = None
    unit: str | None = Field(default=None, max_length=20)
    due_by: date | None = None
    actual: Decimal | None = None
    evidence: str | None = Field(default=None, max_length=4000)


@router.post("/companies/{symbol}/commitments", status_code=201)
def add_commitment(symbol: str, body: CommitmentIn, db: Session = Depends(get_db),
                   user: User = Depends(WRITERS)):
    sym = sym_ok(symbol)
    c = Commitment(symbol=sym, **body.model_dump(), topic=body.metric or "other", status="open",
                   extracted_by="manual", confidence="high", reviewed_by=user.email,
                   reviewed_at=utcnow())
    db.add(c)
    db.flush()
    audit.record(db, user.email, "commitment.add", f"commitment:{c.id}",
                 after=body.model_dump(mode="json"))
    db.commit()
    return commitment_out(c)


@router.patch("/commitments/{cid}")
def patch_commitment(cid: int, body: CommitmentPatch, db: Session = Depends(get_db),
                     user: User = Depends(WRITERS)):
    c = db.get(Commitment, cid)
    if c is None:
        raise HTTPException(404, "Not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status") in ("achieved", "partly", "missed") and not (
            changes.get("evidence") or c.evidence):
        raise HTTPException(422, "Give the evidence (e.g. 'Q4 FY27 results: capacity 1.8x') "
                                 "when recording a verdict")
    before = commitment_out(c)
    for k, v in changes.items():
        setattr(c, k, v)
    if "metric" in changes:
        c.topic = c.metric or "other"
    c.reviewed_by, c.reviewed_at = user.email, utcnow()
    audit.record(db, user.email, "commitment.review", f"commitment:{cid}", before=before,
                 after={k: str(v) for k, v in changes.items()})
    db.commit()
    return commitment_out(c)


# ------------------------------------------------------------------ report
def fmt(x, suffix="") -> str:
    return "—" if x is None else f"{x}{suffix}"


@router.get("/companies/{symbol}/report.md", response_class=PlainTextResponse)
def report(symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    """A research note assembled from stored data only. Sections with no data say so."""
    sym = sym_ok(symbol)
    c = rs.company(db, sym)
    co = company_out(c, sym)
    r, price = rs.fundamental_view(db, sym)
    t, psrc = rs.technical_view(db, sym)
    p, _, _ = rs.behaviour_profile(db, sym)
    rows, cards = rs.scorecard(db, sym)
    card = cards.get(sym)
    trs = list(db.scalars(select(Transcript).where(Transcript.symbol == sym)
                          .order_by(Transcript.call_date.desc())))
    segs = rs.segments(db, sym)
    srcs = sorted({x for x in [co["source"], *psrc] if x})
    L = [f"# {co['name'] or sym} ({sym})", "",
         f"_Generated {date.today():%d %b %Y} from data stored in the platform. "
         f"Sources: {', '.join(rs.SOURCE_LABEL.get(x, x) for x in srcs) or 'none'}. "
         "Descriptive analysis, not investment advice._", ""]
    if "sample" in srcs:
        L += ["> **Sample data:** some figures below are fictional demo data, not real market "
              "or company data.", ""]
    L += ["## Business", "", f"**Sector:** {co['sector'] or '—'} · **Industry:** "
          f"{co['industry'] or '—'}", "", co["business_model"] or "_No business description._",
          "", "**Competitive advantages:** " + (co["competitive_advantages"] or "—"), "",
          "**Key risks:** " + (co["key_risks"] or "—"), ""]
    if segs:
        latest = max(segs)
        total = sum((x.revenue for x in segs[latest]), Decimal(0))
        L += [f"### Revenue mix ({latest})", "", "| Segment | ₹ crore | Share |", "|---|---:|---:|"]
        L += [f"| {x.segment} | {x.revenue:,.2f} | {(x.revenue / total * 100):.1f}% |"
              for x in segs[latest]] + [""]
    L += ["## Valuation and quality", "", f"Basis: {r.basis}. Price: {fmt(s(price))}.", "",
          "| Measure | Value |", "|---|---:|",
          f"| Market cap (₹ cr) | {fmt(r.market_cap_cr)} |", f"| P/E | {fmt(r.pe)} |",
          f"| P/B | {fmt(r.pb)} |", f"| ROE | {fmt(r.roe_pct, '%')} |",
          f"| Debt / equity | {fmt(r.debt_equity)} |",
          f"| EBITDA margin | {fmt(r.ebitda_margin_pct, '%')} |",
          f"| Net margin | {fmt(r.net_margin_pct, '%')} |",
          f"| Revenue growth (FY) | {fmt(r.revenue_growth_pct, '%')} |",
          f"| Dividend yield | {fmt(r.dividend_yield_pct, '%')} |", ""]
    if r.missing:
        L += [f"Missing inputs: {', '.join(r.missing)}.", ""]
    L += ["## Price and technicals", ""]
    if t:
        L += [f"As of {t.as_of:%d %b %Y}: close {t.close:,.2f}; 52-week range {t.low_52w:,.2f}–"
              f"{t.high_52w:,.2f} ({t.from_52w_high_pct:+.1f}% from the high). Returns: "
              + ", ".join(f"{k} {fmt(v, '%')}" for k, v in t.returns_pct.items())
              + f". 20-day volatility {fmt(t.volatility_20d_pct, '%')} annualised; RSI "
              f"{fmt(t.rsi14)}.", ""] + [f"- {x}" for x in t.signals] + [""]
    else:
        L += ["_No price history stored._", ""]
    L += ["## Investor behaviour", ""]
    L += [f"- {x}" for x in p.insights] or ["_Not enough events or price history yet._"]
    L += [""]
    if p.reactions:
        L += ["| Date | Event | Surprise | Day | Week | Volume |", "|---|---|---:|---:|---:|---:|"]
        L += [f"| {x.trading_day:%d %b %Y} | {x.event.kind}: {x.event.title[:60]} | "
              f"{fmt(x.surprise_pct, '%')} | {fmt(x.day_pct, '%')} | {fmt(x.short_pct, '%')} | "
              f"{fmt(x.volume_ratio, 'x')} |" for x in p.reactions[-10:]] + [""]
    L += ["## Management commitments", ""]
    if card:
        L += [f"Judged: {card.judged}; credibility "
              f"{fmt(card.credibility_pct, '%')}. "
              + ", ".join(f"{k} {v}" for k, v in sorted(card.counts.items())) + ".", ""]
        L += [f"- **{f.kind.replace('_', ' ')}:** {f.message}" for f in card.flags] + [""]
        L += [f"- [{c.status}] {c.statement}" + (f" (due {c.due_by:%b %Y})" if c.due_by else "")
              for c in rows if c.status != "withdrawn"][:30] + [""]
    else:
        L += ["_No commitments recorded._", ""]
    if trs:
        L += [f"## Latest call: {trs[0].period} ({trs[0].call_date:%d %b %Y})", ""]
        L += [f"- {x}" for x in trs[0].summary.split("\n") if x] + [""]
    return "\n".join(L)
