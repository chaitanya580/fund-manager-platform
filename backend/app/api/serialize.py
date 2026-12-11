"""JSON shapes. Money and percentages go out as strings (2 dp) so no float ever touches them."""

from __future__ import annotations

from decimal import Decimal

from app.domain.money import q2
from app.domain.tools import Preview
from app.domain.valuation import Row, Valuation
from app.services import PortfolioState


def s(d: Decimal | None) -> str | None:
    return None if d is None else str(q2(d))


def row_out(r: Row) -> dict:
    return {
        "symbol": r.symbol, "qty": r.qty, "avg_price": s(r.avg_price), "invested": s(r.invested),
        "ltp": s(r.ltp), "market_value": s(r.market_value), "unrealised": s(r.unrealised),
        "unrealised_pct": s(r.unrealised_pct), "realised": s(r.realised), "weight": s(r.weight),
        "target": s(r.target), "deviation": s(r.deviation), "outside_band": r.outside_band,
    }


def valuation_out(v: Valuation) -> dict:
    return {
        "rows": [row_out(r) for r in v.rows], "cash": row_out(v.cash),
        "total_value": s(v.total_value), "equity_invested": s(v.equity_invested),
        "equity_value": s(v.equity_value), "unrealised": s(v.unrealised),
        "unrealised_pct": s(v.unrealised_pct), "realised": s(v.realised),
        "band_pp": s(v.band_pp), "missing_prices": v.missing_prices,
    }


def summary_out(st: PortfolioState) -> dict:
    v = st.valuation
    devs = [abs(r.deviation) for r in [*v.rows, v.cash] if r.deviation is not None]
    p = st.portfolio
    return {
        "id": p.id, "name": p.name, "total_value": s(v.total_value),
        "unrealised": s(v.unrealised), "unrealised_pct": s(v.unrealised_pct),
        "cash_pct": s(v.cash.weight), "cash": s(v.cash.market_value),
        "equity_invested": s(v.equity_invested), "equity_value": s(v.equity_value),
        "realised": s(v.realised), "max_deviation": s(max(devs) if devs else None),
        "outside_band": sum(r.outside_band for r in [*v.rows, v.cash]),
        "missing_prices": v.missing_prices, "price_source": st.price_source,
        "price_error": st.price_error,
    }


def _fifo(w) -> dict | None:
    if w is None:
        return None
    return {"realised": s(w.realised), "long_term_qty": w.long_term_qty,
            "short_term_qty": w.short_term_qty, "turns_long_soon_qty": w.turns_long_soon_qty}


def preview_out(p: Preview, fifo: dict | None = None) -> dict:
    fifo = fifo or {}
    return {
        "lines": [{"symbol": ln.symbol, "side": ln.side, "qty": ln.qty, "price": s(ln.price),
                   "value": s(ln.value), "expected_realised": s(ln.expected_realised),
                   "reason": ln.reason,
                   "fifo": _fifo(fifo.get(ln.symbol)) if ln.side == "SELL" else None}
                  for ln in p.lines],
        "cash_before": s(p.cash_before), "cash_after": s(p.cash_after),
        "cash_raised": s(p.cash_raised), "realised": s(p.realised),
        "total_value": s(p.total_value),
        "post_weights": {k: s(v) for k, v in p.post_weights.items()}, "notes": p.notes,
    }
