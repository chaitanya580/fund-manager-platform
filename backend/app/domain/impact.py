"""What a proposal would do to the portfolio, explained line by line (read-only).

Prices: each line is valued at the latest price (LTP) when one is known, else at the price the
proposal was made with. Trading costs (brokerage, STT, stamp duty, GST, exchange fees) are NOT
modelled here: the contract note is the source for those, so the screen says so rather than
show an invented number.

    cash_after      = cash + sells - buys
    weight_after(s) = (qty_now(s) +/- qty) * price(s) / (equity_after + cash_after) * 100
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.domain.ledger import Ledger, fifo_what_if
from app.domain.money import ZERO, pct
from app.domain.valuation import Valuation


@dataclass(frozen=True)
class LineIn:
    symbol: str
    side: str  # BUY | SELL
    qty: int
    ref_price: Decimal


@dataclass(frozen=True)
class LineImpact:
    symbol: str
    side: str
    qty: int
    price: Decimal
    price_basis: str  # ltp | proposal
    value: Decimal
    qty_before: int
    qty_after: int
    weight_before: Decimal
    weight_after: Decimal
    target: Decimal | None
    deviation_before: Decimal | None
    deviation_after: Decimal | None
    drift_pct: Decimal | None  # LTP vs the proposal's price, %
    short_term_qty: int = 0
    long_term_qty: int = 0
    turns_long_soon_qty: int = 0
    fifo_realised: Decimal | None = None


@dataclass(frozen=True)
class Risk:
    level: str  # info | warning | critical
    code: str
    message: str
    symbol: str | None = None


@dataclass(frozen=True)
class Impact:
    lines: list[LineImpact]
    cash_before: Decimal
    cash_after: Decimal
    cash_pct_before: Decimal
    cash_pct_after: Decimal
    total_before: Decimal
    total_after: Decimal
    buys: Decimal
    sells: Decimal
    risks: list[Risk] = field(default_factory=list)
    costs_note: str = ("Brokerage, STT, stamp duty, GST and exchange charges are not modelled; "
                       "they come from the contract note after execution.")


def proposal_impact(val: Valuation, ledger: Ledger, lines: list[LineIn], *, max_stock_pct:
                    Decimal, cash_floor_pct: Decimal, limit_band_pct: Decimal,
                    on: date) -> Impact:
    rows = {r.symbol: r for r in val.rows}
    qty_after = {s: r.qty for s, r in rows.items()}
    price: dict[str, tuple[Decimal, str]] = {}
    buys = sells = ZERO
    for ln in lines:
        r = rows.get(ln.symbol)
        p = (r.ltp, "ltp") if r is not None and r.ltp is not None else (ln.ref_price, "proposal")
        price[ln.symbol] = p
        v = p[0] * ln.qty
        if ln.side == "BUY":
            buys += v
            qty_after[ln.symbol] = qty_after.get(ln.symbol, 0) + ln.qty
        else:
            sells += v
            qty_after[ln.symbol] = qty_after.get(ln.symbol, 0) - ln.qty

    def mv_after(sym: str) -> Decimal:
        if sym in price:
            return price[sym][0] * qty_after[sym]
        r = rows[sym]
        return r.market_value  # untouched holding keeps its current value

    cash_after = val.cash.market_value + sells - buys
    equity_after = sum((mv_after(s) for s in qty_after), ZERO)
    total_after = equity_after + cash_after

    risks: list[Risk] = []
    out: list[LineImpact] = []
    for ln in lines:
        r = rows.get(ln.symbol)
        p, basis = price[ln.symbol]
        w_after = pct(mv_after(ln.symbol), total_after)
        target = r.target if r else None
        dev_after = w_after - target if target is not None else None
        drift = ((r.ltp - ln.ref_price) / ln.ref_price * 100
                 if r is not None and r.ltp is not None and ln.ref_price else None)
        fifo = None
        if ln.side == "SELL" and ledger.open_qty(ln.symbol) >= ln.qty:
            fifo = fifo_what_if(ledger, ln.symbol, ln.qty, p, on)
        out.append(LineImpact(
            ln.symbol, ln.side, ln.qty, p, basis, p * ln.qty, r.qty if r else 0,
            qty_after[ln.symbol], r.weight if r else ZERO, w_after, target,
            r.deviation if r else None, dev_after, drift,
            fifo.short_term_qty if fifo else 0, fifo.long_term_qty if fifo else 0,
            fifo.turns_long_soon_qty if fifo else 0, fifo.realised if fifo else None))

        if ln.side == "SELL" and qty_after[ln.symbol] < 0:
            risks.append(Risk("critical", "oversell", f"Sells {ln.qty} {ln.symbol} but only "
                              f"{r.qty if r else 0} are held.", ln.symbol))
        if ln.side == "BUY" and w_after > max_stock_pct:
            risks.append(Risk("warning", "concentration",
                              f"{ln.symbol} would be {w_after:.2f}% of the portfolio, above the "
                              f"{max_stock_pct:.2f}% single-stock limit.", ln.symbol))
        if dev_after is not None and abs(dev_after) > val.band_pp:
            risks.append(Risk("info", "band", f"{ln.symbol} would still be {dev_after:+.2f} pp "
                              f"from target (band ±{val.band_pp:.2f} pp).", ln.symbol))
        if fifo and fifo.short_term_qty:
            msg = f"{fifo.short_term_qty} of the {ln.qty} {ln.symbol} shares sold are held " \
                  "12 months or less (short-term under FIFO)."
            if fifo.turns_long_soon_qty:
                msg += f" {fifo.turns_long_soon_qty} turn long-term within 30 days."
            risks.append(Risk("warning", "short_term", msg, ln.symbol))
        if drift is not None and abs(drift) > limit_band_pct:
            risks.append(Risk("warning", "price_drift",
                              f"{ln.symbol} has moved {drift:+.2f}% since the proposal; the LIMIT "
                              f"price check (±{limit_band_pct:.2f}%) may refuse it at send.",
                              ln.symbol))
        if r is None or r.ltp is None:
            risks.append(Risk("info", "no_price", f"No live price for {ln.symbol}; valued at "
                              "the proposal's price.", ln.symbol))

    cash_pct_after = pct(cash_after, total_after)
    if cash_after < ZERO:
        risks.insert(0, Risk("critical", "cash", "Buys exceed available cash."))
    elif cash_pct_after < cash_floor_pct:
        risks.append(Risk("warning", "cash_floor", f"Cash would be {cash_pct_after:.2f}%, below "
                          f"the {cash_floor_pct:.2f}% floor."))
    return Impact(out, val.cash.market_value, cash_after, val.cash.weight, cash_pct_after,
                  val.total_value, total_after, buys, sells, risks)
