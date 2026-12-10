"""CSV reports (PRD S15). Capital gains are FIFO, as is usual for demat shares; a CA must confirm
the treatment, and the long/short split here is indicative (held > 365 days)."""

from __future__ import annotations

import csv
import io
from datetime import date

from app.domain.money import q2
from app.services import PortfolioState


def financial_year(d: date) -> int:
    """Indian FY starting 1 April: FY2026 = 1 Apr 2026 - 31 Mar 2027."""
    return d.year if d.month >= 4 else d.year - 1


def _csv(header: list[str], rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def holdings_csv(st: PortfolioState) -> str:
    v = st.valuation
    rows = [[r.symbol, r.qty, q2(r.avg_price), q2(r.invested), q2(r.ltp) if r.ltp else "",
             q2(r.market_value), q2(r.unrealised), q2(r.unrealised_pct), q2(r.weight),
             q2(r.target) if r.target is not None else ""] for r in v.rows if r.qty]
    rows.append(["CASH", "", "", "", "", q2(v.cash.market_value), "", "", q2(v.cash.weight),
                 q2(v.cash.target) if v.cash.target is not None else ""])
    rows.append(["TOTAL", "", "", q2(v.equity_invested), "", q2(v.total_value), q2(v.unrealised),
                 q2(v.unrealised_pct), "100.00", ""])
    return _csv(["symbol", "qty", "avg_price", "invested", "ltp", "market_value", "unrealised",
                 "unrealised_pct", "weight_pct", "target_pct"], rows)


def capital_gains_csv(st: PortfolioState, fy: int | None = None) -> str:
    rows = []
    for m in st.ledger.matches:
        if fy is not None and m.sold_on and financial_year(m.sold_on) != fy:
            continue
        rows.append([m.symbol, m.lot_id, m.bought_on, m.sold_on, m.qty, q2(m.cost),
                     q2(m.proceeds), q2(m.realised_pnl), m.holding_days,
                     "long" if m.long_term else "short",
                     financial_year(m.sold_on) if m.sold_on else ""])
    return _csv(["symbol", "lot", "bought_on", "sold_on", "qty", "cost", "proceeds", "gain",
                 "holding_days", "term_indicative", "fy_start_year"], rows)


def trades_csv(st: PortfolioState) -> str:
    return _csv(["trade_id", "date", "symbol", "side", "qty", "price", "charges"],
                [[t.trade_id, t.trade_date, t.symbol, t.side, t.qty, t.price, t.charges]
                 for t in sorted(st.trades, key=lambda t: t.trade_date)])
