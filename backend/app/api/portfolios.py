from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import accessible_portfolio_ids, current_user, get_portfolio, require_roles
from app.api.serialize import preview_out, s, summary_out, valuation_out
from app.api.tax import sale_tax
from app.db import get_db
from app.domain.ledger import Ledger, LedgerError, LedgerTrade
from app.domain.money import HUNDRED, ZERO
from app.domain.tools import ToolError
from app.models import (BrokerAccount, CashMovement, Portfolio, TargetAllocation, Trade, User,
                        utcnow)
from app.config import get_settings
from app.domain.performance import combine, summarise
from app.performance import points_out, portfolio_points, summary_dict, window_start
from app.oms import active_halt, paper_fill_count
from app.proposals import open_breaks
from app.services import corporate_actions, load_state
from app.toolrun import ToolParams, fifo_annotations, run_tool

router = APIRouter(prefix="/api/portfolios", tags=["portfolios"])
overview_router = APIRouter(prefix="/api", tags=["portfolios"])
FM = require_roles("fund_manager")
STAFF = require_roles("admin", "fund_manager", "analyst")
ANALYSTS = require_roles("fund_manager", "analyst")


@router.get("")
def list_portfolios(db: Session = Depends(get_db), user: User = Depends(current_user)):
    out = []
    for pid in sorted(accessible_portfolio_ids(db, user)):
        out.append(summary_out(load_state(db, db.get(Portfolio, pid))))
    return out


@overview_router.get("/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Firm overview (screen S2): totals computed here in Decimal, not in the browser."""
    states = [load_state(db, db.get(Portfolio, pid))
              for pid in sorted(accessible_portfolio_ids(db, user))]
    aum = sum((st.valuation.total_value for st in states), ZERO)
    unreal = sum((st.valuation.unrealised for st in states), ZERO)
    invested = sum((st.valuation.equity_invested for st in states), ZERO)
    equity = sum((st.valuation.equity_value for st in states), ZERO)
    realised = sum((st.valuation.realised for st in states), ZERO)
    cash = sum((st.valuation.cash.market_value for st in states), ZERO)
    portfolios = [summary_out(st) for st in states]
    return {
        "aum": s(aum), "unrealised": s(unreal), "equity_invested": s(invested),
        "equity_value": s(equity), "realised": s(realised), "cash": s(cash),
        "cash_pct": s(cash / aum * HUNDRED if aum else ZERO),
        "unrealised_pct": s(unreal / invested * HUNDRED if invested else ZERO),
        "outside_band": sum(1 for p in portfolios if p["outside_band"]),
        "missing_prices": sum(1 for p in portfolios if p["missing_prices"]),
        "portfolios": portfolios,
        "holdings": _firm_holdings(states, aum),
    }


def _firm_holdings(states, aum) -> list[dict]:
    """Holdings summed across portfolios; weight is of firm AUM (cash counted)."""
    agg: dict[str, dict] = {}
    for st in states:
        for r in st.valuation.rows:
            if not r.qty:
                continue
            a = agg.setdefault(r.symbol, {"qty": 0, "invested": ZERO, "mv": ZERO,
                                          "realised": ZERO, "ltp": r.ltp, "portfolios": 0})
            a["qty"] += r.qty
            a["invested"] += r.invested
            a["mv"] += r.market_value
            a["realised"] += r.realised
            a["portfolios"] += 1
    out = []
    for sym, a in sorted(agg.items()):
        unreal = a["mv"] - a["invested"]
        out.append({
            "symbol": sym, "qty": a["qty"], "invested": s(a["invested"]),
            "avg_price": s(a["invested"] / a["qty"]), "ltp": s(a["ltp"]),
            "market_value": s(a["mv"]), "unrealised": s(unreal),
            "unrealised_pct": s(unreal / a["invested"] * HUNDRED if a["invested"] else ZERO),
            "realised": s(a["realised"]),
            "weight": s(a["mv"] / aum * HUNDRED if aum else ZERO), "portfolios": a["portfolios"],
        })
    return out


@overview_router.get("/activity")
def activity(limit: int = Query(25, ge=1, le=200), db: Session = Depends(get_db),
             user: User = Depends(STAFF)):
    """Recent ledger entries (trades and cash movements) across the user's portfolios."""
    ids = sorted(accessible_portfolio_ids(db, user))
    names = {p.id: p.name for p in db.scalars(select(Portfolio).where(Portfolio.id.in_(ids)))}
    out = [{"type": "trade", "id": t.id, "portfolio_id": t.portfolio_id,
            "portfolio": names[t.portfolio_id], "on": t.trade_date.isoformat(),
            "symbol": t.symbol, "side": t.side, "qty": t.qty, "price": s(t.price),
            "amount": s(t.price * t.qty), "charges": s(t.charges), "source": t.source}
           for t in db.scalars(select(Trade).where(Trade.portfolio_id.in_(ids))
                               .order_by(Trade.trade_date.desc(), Trade.id.desc()).limit(limit))]
    out += [{"type": "cash", "id": m.id, "portfolio_id": m.portfolio_id,
             "portfolio": names[m.portfolio_id], "on": m.on.isoformat(), "kind": m.kind,
             "amount": s(m.amount)}
            for m in db.scalars(select(CashMovement).where(CashMovement.portfolio_id.in_(ids))
                                .order_by(CashMovement.on.desc(), CashMovement.id.desc())
                                .limit(limit))]
    out.sort(key=lambda x: (x["on"], x["type"] == "trade", x["id"]), reverse=True)
    return out[:limit]


@overview_router.get("/performance")
def firm_performance(days: int | None = Query(365, ge=7, le=3650),
                     db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Combined value of every portfolio the user can see, day by day (see domain.performance)."""
    series, sources = [], set()
    for pid in sorted(accessible_portfolio_ids(db, user)):
        pts, src = portfolio_points(db, db.get(Portfolio, pid), window_start(days))
        series.append(pts)
        sources |= src
    pts = combine(series)
    return {"points": points_out(pts), "summary": summary_dict(summarise(pts)),
            "sources": sorted(sources)}


@overview_router.get("/limits")
def limits(user: User = Depends(current_user)):
    """Firm-wide order limits from configuration (read-only)."""
    st = get_settings()
    return {"per_order_cap": s(st.per_order_cap), "daily_cap": s(st.daily_cap),
            "limit_band_pct": s(st.limit_band_pct), "broker": st.broker,
            "order_mode": "paper", "order_types": ["LIMIT"], "products": ["CNC"]}


@router.get("/{pid}/performance")
def performance(pid: int, days: int | None = Query(365, ge=7, le=3650),
                db: Session = Depends(get_db), user: User = Depends(current_user)):
    pts, src = portfolio_points(db, get_portfolio(db, user, pid), window_start(days))
    return {"points": points_out(pts), "summary": summary_dict(summarise(pts)),
            "sources": sorted(src)}


@router.get("/{pid}")
def detail(pid: int, book: Literal["real", "paper"] = "real", db: Session = Depends(get_db),
           user: User = Depends(current_user)):
    """book=paper overlays simulated paper fills on the real ledger."""
    p = get_portfolio(db, user, pid)
    st = load_state(db, p, paper=book == "paper")
    acct = db.get(BrokerAccount, p.broker_account_id) if p.broker_account_id else None
    return {
        **summary_out(st),
        "settings": {"cash_floor_pct": s(p.cash_floor_pct), "cash_target_pct":
                     s(p.cash_target_pct), "rebalance_band_pp": s(p.rebalance_band_pp),
                     "max_stock_pct": s(p.max_stock_pct)},
        "target_version": st.target_version,
        "broker_status": acct.status if acct else "none",
        "priced_at": st.priced_at.isoformat() + "Z",
        "valuation": valuation_out(st.valuation),
        "can_edit": user.role == "fund_manager", "book": book,
        "paper_fills": paper_fill_count(db, p.id),
        "halted": (h := active_halt(db, p.id)) is not None,
        "halt_reason": h.reason if h else None,
        "open_breaks": len(open_breaks(db, p.id)),
    }


@router.get("/{pid}/holdings/{symbol}")
def holding(pid: int, symbol: str, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    p = get_portfolio(db, user, pid)
    led = load_state(db, p).ledger
    pos = led.position(symbol)
    return {
        "symbol": symbol, "qty": pos.qty, "avg_price": s(pos.avg_price),
        "fifo_avg_price": s(pos.fifo_avg_price), "invested": s(pos.invested),
        "fifo_cost": s(pos.fifo_cost), "realised_avg": s(pos.realised_avg),
        "realised_fifo": s(pos.realised_fifo),
        "open_lots": [{"lot_id": lot.lot_id, "opened_at": lot.opened_at.isoformat(),
                       "orig_qty": lot.orig_qty, "open_qty": lot.open_qty,
                       "cost_per_share": s(lot.cost_per_share)} for lot in led.open_lots(symbol)],
        "matches": [{"sell_trade_id": m.sell_trade_id, "lot_id": m.lot_id, "qty": m.qty,
                     "cost": s(m.cost), "proceeds": s(m.proceeds),
                     "realised_pnl": s(m.realised_pnl), "holding_days": m.holding_days,
                     "long_term": m.long_term} for m in led.matches if m.symbol == symbol],
    }


# ------------------------------------------------------------------ trades & cash
class TradeIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9&\-]+$")
    exchange: Literal["NSE", "BSE"] = "NSE"
    side: Literal["BUY", "SELL"]
    qty: int = Field(gt=0)
    price: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    charges: Decimal = Field(default=Decimal("0"), ge=0, max_digits=16, decimal_places=4)
    trade_date: date
    ref: str | None = Field(default=None, max_length=64)


@router.get("/{pid}/trades")
def trades(pid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    get_portfolio(db, user, pid)
    rows = db.scalars(select(Trade).where(Trade.portfolio_id == pid)
                      .order_by(Trade.trade_date.desc(), Trade.id.desc()))
    return [{"id": t.id, "ref": t.broker_trade_id, "symbol": t.symbol, "exchange": t.exchange,
             "side": t.side, "qty": t.qty, "price": s(t.price), "charges": s(t.charges),
             "trade_date": t.trade_date.isoformat(), "source": t.source} for t in rows]


@router.post("/{pid}/trades", status_code=201)
def add_trade(pid: int, body: TradeIn, db: Session = Depends(get_db), user: User = Depends(FM)):
    """Record a trade that already happened (e.g. history before Zerodha sync). Not an order."""
    p = get_portfolio(db, user, pid)
    if body.trade_date > date.today():
        raise HTTPException(422, "Trade date is in the future")
    st = load_state(db, p)
    ref = body.ref or f"M-{utcnow():%Y%m%d%H%M%S%f}"
    new = LedgerTrade(ref, body.symbol, body.side, body.qty, body.price, body.trade_date,
                      body.charges)
    try:  # re-book everything so a back-dated sell can't break FIFO history
        Ledger.from_trades([*st.trades, new], actions=corporate_actions(db))
    except LedgerError as e:
        raise HTTPException(422, str(e)) from e
    t = Trade(portfolio_id=pid, broker_trade_id=ref, symbol=body.symbol, exchange=body.exchange,
              side=body.side, qty=body.qty, price=body.price, charges=body.charges,
              trade_date=body.trade_date, source="manual")
    db.add(t)
    db.flush()
    audit.record(db, user.email, "trade.add", f"trade:{t.id}", after=body.model_dump())
    db.commit()
    return {"id": t.id, "ref": ref}


class ImportIn(BaseModel):
    csv: str = Field(min_length=1, max_length=2_000_000)
    dry_run: bool = True


IMPORT_COLUMNS = ("symbol", "side", "qty", "price", "trade_date")
IMPORT_MAX_ROWS = 5000


@router.post("/{pid}/trades/import")
def import_trades(pid: int, body: ImportIn, db: Session = Depends(get_db),
                  user: User = Depends(FM)):
    """Bulk-record past trades from CSV (columns: symbol, side, qty, price, trade_date; optional
    charges, exchange, ref). All rows are checked and re-booked through FIFO together; nothing is
    saved unless every row is valid and dry_run is false. Records history only: never an order."""
    import csv
    import io

    from pydantic import ValidationError

    p = get_portfolio(db, user, pid)
    reader = csv.DictReader(io.StringIO(body.csv.lstrip("\ufeff")))
    cols = [c.strip().lower() for c in (reader.fieldnames or [])]
    missing = [c for c in IMPORT_COLUMNS if c not in cols]
    if missing:
        raise HTTPException(422, f"CSV is missing column(s): {', '.join(missing)}")
    rows, errors = [], []
    st = load_state(db, p)
    seen = {t.trade_id for t in st.trades}
    today = date.today()
    for n, raw in enumerate(reader, start=2):  # line 1 is the header
        if n - 1 > IMPORT_MAX_ROWS:
            raise HTTPException(422, f"At most {IMPORT_MAX_ROWS} rows per import")
        r = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        if not any(r.values()):
            continue
        try:
            t = TradeIn(symbol=r["symbol"].upper(), side=r["side"].upper(), qty=r["qty"],
                        price=r["price"], trade_date=r["trade_date"],
                        charges=r.get("charges") or "0", exchange=(r.get("exchange") or "NSE").upper(),
                        ref=r.get("ref") or None)
        except ValidationError as e:
            errors.append({"line": n, "error": "; ".join(
                f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())})
            continue
        if t.trade_date > today:
            errors.append({"line": n, "error": "trade_date is in the future"})
            continue
        ref = t.ref or f"CSV-{utcnow():%Y%m%d%H%M%S}-{n}"
        if ref in seen:
            errors.append({"line": n, "error": f"ref {ref} already recorded"})
            continue
        seen.add(ref)
        rows.append((n, ref, t))
    if not rows and not errors:
        raise HTTPException(422, "CSV has no rows")
    if not errors:
        new = [LedgerTrade(ref, t.symbol, t.side, t.qty, t.price, t.trade_date, t.charges)
               for _, ref, t in rows]
        try:
            Ledger.from_trades([*st.trades, *new], actions=corporate_actions(db))
        except LedgerError as e:
            errors.append({"line": None, "error": f"FIFO re-booking failed: {e}"})
    out = {"rows": len(rows), "errors": errors, "saved": False,
           "preview": [{"line": n, "ref": ref, "symbol": t.symbol, "side": t.side, "qty": t.qty,
                        "price": s(t.price), "charges": s(t.charges),
                        "trade_date": t.trade_date.isoformat()} for n, ref, t in rows[:200]]}
    if errors or body.dry_run:
        return out
    for _, ref, t in rows:
        db.add(Trade(portfolio_id=pid, broker_trade_id=ref, symbol=t.symbol, exchange=t.exchange,
                     side=t.side, qty=t.qty, price=t.price, charges=t.charges,
                     trade_date=t.trade_date, source="import"))
    audit.record(db, user.email, "trade.import", f"portfolio:{pid}",
                 after={"rows": len(rows), "refs": [ref for _, ref, _ in rows][:50]})
    db.commit()
    return {**out, "saved": True}


class CashIn(BaseModel):
    kind: Literal["deposit", "withdrawal", "dividend", "charge"]
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    on: date


@router.post("/{pid}/cash", status_code=201)
def add_cash(pid: int, body: CashIn, db: Session = Depends(get_db), user: User = Depends(FM)):
    p = get_portfolio(db, user, pid)
    if body.kind in ("withdrawal", "charge") and body.amount > load_state(db, p).cash:
        raise HTTPException(422, "Not enough cash")
    m = CashMovement(portfolio_id=pid, kind=body.kind, amount=body.amount, on=body.on)
    db.add(m)
    db.flush()
    audit.record(db, user.email, "cash.add", f"cash:{m.id}", after=body.model_dump())
    db.commit()
    return {"id": m.id}


# ------------------------------------------------------------------ targets & settings
class TargetsIn(BaseModel):
    targets: dict[str, Decimal]
    cash_target_pct: Decimal = Field(ge=0, le=100)


@router.get("/{pid}/targets/history")
def target_history(pid: int, db: Session = Depends(get_db), user: User = Depends(STAFF)):
    get_portfolio(db, user, pid)
    out: dict[int, dict] = {}
    for r in db.scalars(select(TargetAllocation).where(TargetAllocation.portfolio_id == pid)
                        .order_by(TargetAllocation.version.desc())):
        v = out.setdefault(r.version, {"version": r.version,
                                       "effective_from": r.effective_from.isoformat() + "Z",
                                       "targets": {}})
        v["targets"][r.symbol] = s(r.target_pct)
    return list(out.values())


@router.put("/{pid}/targets")
def set_targets(pid: int, body: TargetsIn, db: Session = Depends(get_db),
                user: User = Depends(FM)):
    """Writes a new version; earlier versions stay as history (PRD §7)."""
    p = get_portfolio(db, user, pid)
    bad = [k for k, v in body.targets.items() if v < 0 or v > 100 or not k.strip()]
    if bad:
        raise HTTPException(422, f"Invalid targets: {', '.join(bad)}")
    total = sum(body.targets.values(), ZERO) + body.cash_target_pct
    if total != HUNDRED:
        raise HTTPException(422, f"Targets plus cash must add up to 100% (now {total}%)")
    st = load_state(db, p)
    version = st.target_version + 1
    now = utcnow()
    for sym, t in body.targets.items():
        db.add(TargetAllocation(portfolio_id=pid, version=version, symbol=sym.strip().upper(),
                                target_pct=t, effective_from=now))
    before = {"targets": {r.symbol: s(r.target) for r in st.valuation.rows if r.target},
              "cash_target_pct": s(p.cash_target_pct)}
    p.cash_target_pct = body.cash_target_pct
    audit.record(db, user.email, "targets.set", f"portfolio:{pid}", before=before,
                 after={"version": version, **body.model_dump()})
    db.commit()
    return {"version": version}


class SettingsIn(BaseModel):
    cash_floor_pct: Decimal = Field(ge=0, le=100)
    rebalance_band_pp: Decimal = Field(gt=0, le=50)


@router.put("/{pid}/settings")
def set_settings(pid: int, body: SettingsIn, db: Session = Depends(get_db),
                 user: User = Depends(FM)):
    p = get_portfolio(db, user, pid)
    before = {"cash_floor_pct": p.cash_floor_pct, "rebalance_band_pp": p.rebalance_band_pp}
    p.cash_floor_pct, p.rebalance_band_pp = body.cash_floor_pct, body.rebalance_band_pp
    audit.record(db, user.email, "portfolio.settings", f"portfolio:{pid}", before=before,
                 after=body.model_dump())
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ simulators (preview only)
def _priced_state(db: Session, user: User, pid: int):
    p = get_portfolio(db, user, pid)
    st = load_state(db, p)
    if st.valuation.missing_prices:
        raise HTTPException(409, "No live price for " + ", ".join(st.valuation.missing_prices)
                            + (f" ({st.price_error})" if st.price_error else "")
                            + "; the simulator needs current prices.")
    return p, st


@router.post("/{pid}/tools")
def run_simulator(pid: int, body: ToolParams, db: Session = Depends(get_db),
                  user: User = Depends(ANALYSTS)):
    """Preview any simulator. Nothing is saved; see /proposals to save one for approval."""
    _, st = _priced_state(db, user, pid)
    try:
        prev = run_tool(db, st, body)
    except ToolError as e:
        raise HTTPException(422, str(e)) from e
    try:
        tax = sale_tax(db, st.ledger, [(ln.symbol, ln.qty, ln.price) for ln in prev.lines
                                       if ln.side == "SELL"])
    except ValueError:
        tax = None
    return {"preview": preview_out(prev, fifo_annotations(st, prev)), "tax": tax}
