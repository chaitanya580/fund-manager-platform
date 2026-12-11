"""Valuation and quality ratios from reported financials. Pure; Decimal throughout.

Units: statement amounts in ₹ crore (1 crore = 10^7), EPS and DPS in ₹ per share, price in ₹.

    TTM        the last four quarters if all four exist (consecutive, ~3 months apart), else the
               latest financial year
    market cap price x shares outstanding / 10^7 (₹ crore)
    P/E        price / TTM EPS (only when EPS > 0)
    P/B        market cap / latest reported equity
    ROE        TTM net profit / latest equity x 100
    D/E        latest debt / latest equity
    margins    TTM EBITDA (or net profit) / TTM revenue x 100
    growth     latest FY revenue (profit) vs the FY before; latest quarter vs the same quarter a
               year earlier
    yield      TTM dividend per share / price x 100

A ratio is None when an input is missing; the `missing` list says which.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.domain.money import HUNDRED

CRORE = Decimal(10) ** 7
Q2 = Decimal("0.01")


@dataclass(frozen=True)
class Period:
    period_end: date
    period_type: str  # Q | FY
    label: str = ""
    revenue: Decimal | None = None
    ebitda: Decimal | None = None
    net_profit: Decimal | None = None
    eps: Decimal | None = None
    total_assets: Decimal | None = None
    equity: Decimal | None = None
    debt: Decimal | None = None
    operating_cash_flow: Decimal | None = None
    dividend_per_share: Decimal | None = None


@dataclass
class Ratios:
    basis: str  # "TTM (4 quarters to ...)" or "FY ..."
    market_cap_cr: Decimal | None = None
    pe: Decimal | None = None
    pb: Decimal | None = None
    roe_pct: Decimal | None = None
    debt_equity: Decimal | None = None
    ebitda_margin_pct: Decimal | None = None
    net_margin_pct: Decimal | None = None
    revenue_growth_pct: Decimal | None = None
    profit_growth_pct: Decimal | None = None
    quarter_revenue_yoy_pct: Decimal | None = None
    dividend_yield_pct: Decimal | None = None
    earnings_yield_pct: Decimal | None = None
    missing: list[str] = field(default_factory=list)


def _q(x: Decimal | None) -> Decimal | None:
    return None if x is None else x.quantize(Q2)


def _div(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    return None if a is None or b is None or b == 0 else a / b


def _sum(xs: list[Decimal | None]) -> Decimal | None:
    return None if any(x is None for x in xs) else sum(xs, Decimal(0))  # type: ignore[arg-type]


def ttm(periods: list[Period]) -> tuple[str, dict[str, Decimal | None]] | None:
    qs = sorted((p for p in periods if p.period_type == "Q"), key=lambda p: p.period_end)[-4:]
    consecutive = len(qs) == 4 and all(
        60 <= (qs[i + 1].period_end - qs[i].period_end).days <= 120 for i in range(3))
    if consecutive:
        keys = ("revenue", "ebitda", "net_profit", "eps", "dividend_per_share")
        flows = {k: _sum([getattr(q, k) for q in qs]) for k in keys}
        if flows["dividend_per_share"] is None:  # dividends are often only in FY rows
            flows["dividend_per_share"] = _latest_fy_value(periods, "dividend_per_share")
        return f"TTM (4 quarters to {qs[-1].label or qs[-1].period_end})", flows
    fys = sorted((p for p in periods if p.period_type == "FY"), key=lambda p: p.period_end)
    if not fys:
        return None
    f = fys[-1]
    return f"FY {f.label or f.period_end}", {
        "revenue": f.revenue, "ebitda": f.ebitda, "net_profit": f.net_profit, "eps": f.eps,
        "dividend_per_share": f.dividend_per_share}


def _latest_fy_value(periods: list[Period], attr: str) -> Decimal | None:
    fys = sorted((p for p in periods if p.period_type == "FY" and getattr(p, attr) is not None),
                 key=lambda p: p.period_end)
    return getattr(fys[-1], attr) if fys else None


def _latest_balance(periods: list[Period], attr: str) -> Decimal | None:
    ps = sorted((p for p in periods if getattr(p, attr) is not None), key=lambda p: p.period_end)
    return getattr(ps[-1], attr) if ps else None


def growth(new: Decimal | None, old: Decimal | None) -> Decimal | None:
    if new is None or old is None or old <= 0:
        return None
    return (new / old - 1) * HUNDRED


def ratios(periods: list[Period], price: Decimal | None, shares: int | None) -> Ratios:
    t = ttm(periods)
    if t is None:
        return Ratios("no financials", missing=["financials"])
    basis, f = t
    out = Ratios(basis)
    equity = _latest_balance(periods, "equity")
    debt = _latest_balance(periods, "debt")
    mcap = price * shares / CRORE if price is not None and shares else None
    out.market_cap_cr = _q(mcap)
    eps = f["eps"]
    out.pe = _q(price / eps) if price is not None and eps is not None and eps > 0 else None
    out.earnings_yield_pct = _q(eps / price * HUNDRED) if price and eps is not None else None
    out.pb = _q(_div(mcap, equity)) if equity and equity > 0 else None
    np_, rev = f["net_profit"], f["revenue"]
    out.roe_pct = _q(_div(np_, equity) * HUNDRED) if np_ is not None and equity and equity > 0 \
        else None
    out.debt_equity = _q(_div(debt, equity)) if equity and equity > 0 else None
    out.ebitda_margin_pct = _q(_div(f["ebitda"], rev) * HUNDRED) if f["ebitda"] is not None \
        and rev else None
    out.net_margin_pct = _q(_div(np_, rev) * HUNDRED) if np_ is not None and rev else None
    dps = f["dividend_per_share"]
    out.dividend_yield_pct = _q(dps / price * HUNDRED) if dps is not None and price else None

    fys = sorted((p for p in periods if p.period_type == "FY"), key=lambda p: p.period_end)
    if len(fys) >= 2:
        out.revenue_growth_pct = _q(growth(fys[-1].revenue, fys[-2].revenue))
        out.profit_growth_pct = _q(growth(fys[-1].net_profit, fys[-2].net_profit))
    qs = sorted((p for p in periods if p.period_type == "Q"), key=lambda p: p.period_end)
    if qs:
        last = qs[-1]
        prev = next((q for q in qs if 330 <= (last.period_end - q.period_end).days <= 400), None)
        if prev:
            out.quarter_revenue_yoy_pct = _q(growth(last.revenue, prev.revenue))

    for name, val in (("price", price), ("shares outstanding", shares), ("EPS", eps),
                      ("equity", equity), ("revenue", rev)):
        if val is None:
            out.missing.append(name)
    return out
