"""Simulators (PRD §3). Each returns a *proposal preview*: lines with quantities, reasons and
expected P&L. Nothing here places or queues an order.

Shared conventions: whole shares, always rounded down; priced at LTP; charges ignored in the
preview (the order ticket fetches real charges later); expected realised P&L uses average cost.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from app.domain.money import HUNDRED, ZERO, D, floor_int, pct
from app.domain.valuation import Row, Valuation


class ToolError(ValueError):
    pass


@dataclass(frozen=True)
class Line:
    symbol: str
    side: str
    qty: int
    price: Decimal
    value: Decimal
    expected_realised: Decimal
    reason: str


@dataclass
class Preview:
    lines: list[Line]
    cash_before: Decimal
    cash_after: Decimal
    total_value: Decimal
    post_weights: dict[str, Decimal]
    notes: list[str] = field(default_factory=list)

    @property
    def cash_raised(self) -> Decimal:
        return sum((ln.value for ln in self.lines if ln.side == "SELL"), ZERO)

    @property
    def realised(self) -> Decimal:
        return sum((ln.expected_realised for ln in self.lines), ZERO)


def _sell(row: Row, qty: int, reason: str) -> Line:
    assert row.ltp is not None
    return Line(row.symbol, "SELL", qty, row.ltp, row.ltp * qty, (row.ltp - row.avg_price) * qty,
                reason)


def _buy(row: Row, qty: int, reason: str) -> Line:
    assert row.ltp is not None
    return Line(row.symbol, "BUY", qty, row.ltp, row.ltp * qty, ZERO, reason)


def _finish(val: Valuation, lines: list[Line], notes: list[str]) -> Preview:
    lines = [ln for ln in lines if ln.qty > 0]
    delta: dict[str, Decimal] = {}
    cash = val.cash.market_value
    for ln in lines:
        sign = 1 if ln.side == "BUY" else -1
        delta[ln.symbol] = delta.get(ln.symbol, ZERO) + sign * ln.value
        cash -= sign * ln.value
    post = {r.symbol: pct(r.market_value + delta.get(r.symbol, ZERO), val.total_value)
            for r in val.rows}
    post["CASH"] = pct(cash, val.total_value)
    return Preview(lines, val.cash.market_value, cash, val.total_value, post, notes)


def _sellable(row: Row, free_qty: Mapping[str, int] | None) -> int:
    """Shares that may be sold: free quantity if the broker gave one (excludes T1, pledged,
    used), else the ledger quantity."""
    return min(row.qty, free_qty[row.symbol]) if free_qty and row.symbol in free_qty else row.qty


def _priced(val: Valuation) -> list[Row]:
    return [r for r in val.rows if r.qty and r.ltp is not None]


# ------------------------------------------------------------------ rebalancing (§3.3)
def rebalance(
    val: Valuation,
    cash_floor_pct: Decimal,
    min_ticket: Decimal = ZERO,
    free_qty: Mapping[str, int] | None = None,
) -> Preview:
    """Threshold rebalance: trade only stocks outside the band, back to target.

    Buys are funded from cash plus same-run sale proceeds, but never below the cash floor.
    (PRD §3.3's worked example buys 33 B and ends at 4.11% cash, under its own 5% floor; this
    caps the buy instead. Whether sale proceeds can fund same-day buys is still to be confirmed.)
    """
    floor_value = val.total_value * D(cash_floor_pct) / HUNDRED
    lines: list[Line] = []
    notes: list[str] = []

    for r in val.rows:
        if r.target is None or not r.outside_band or r.ltp is None:
            continue
        target_value = val.total_value * r.target / HUNDRED
        gap = target_value - r.market_value
        if gap < ZERO:  # overweight -> sell
            qty = min(floor_int(-gap / r.ltp), _sellable(r, free_qty))
            if qty and r.ltp * qty >= min_ticket:
                lines.append(_sell(r, qty, f"{r.deviation:+.2f} pp over target; sell to target"))

    budget = val.cash.market_value + sum((ln.value for ln in lines), ZERO) - floor_value
    under = sorted(
        (r for r in val.rows
         if r.target is not None and r.outside_band and r.ltp is not None
         and r.deviation is not None and r.deviation < ZERO),
        key=lambda r: r.deviation,  # most underweight first
    )
    for r in under:
        gap = val.total_value * r.target / HUNDRED - r.market_value
        wanted = floor_int(gap / r.ltp)
        affordable = max(floor_int(budget / r.ltp), 0)
        qty = min(wanted, affordable)
        if qty < wanted:
            notes.append(f"{r.symbol}: buy cut from {wanted} to {qty} shares to keep cash at or "
                         f"above the {D(cash_floor_pct).normalize():f}% floor")
        if qty and r.ltp * qty >= min_ticket:
            lines.append(_buy(r, qty, f"{r.deviation:+.2f} pp under target; buy toward target"))
            budget -= r.ltp * qty
    if any(r.ltp is None and r.outside_band for r in val.rows):
        notes.append("Some out-of-band stocks have no price and were skipped.")
    notes.append("Charges are not included; the order ticket will show them.")
    return _finish(val, lines, notes)


# ------------------------------------------------------------------ profit booking (§3.1)
class Method(StrEnum):
    P1 = "P1"  # realise `amount` of profit, split by each gainer's share of total gain
    P2 = "P2"  # raise `amount` of cash, split by gainers' market value
    P3 = "P3"  # sell the gain, keep the principal (no amount)
    P4 = "P4"  # trim every holding by the same % so the total sold is `amount`


METHOD_LABELS = {
    Method.P1: "Realise a profit amount, split by share of gains",
    Method.P2: "Raise a cash amount, split by gainers' value",
    Method.P3: "Sell the gain, keep the principal",
    Method.P4: "Trim every holding by the same percentage",
}


def profit_booking(
    val: Valuation,
    method: Method | str,
    amount: Decimal | None = None,
    locked: set[str] | frozenset[str] = frozenset(),
    free_qty: Mapping[str, int] | None = None,
) -> Preview:
    method = Method(method)
    if method is not Method.P3:
        if amount is None or D(amount) <= ZERO:
            raise ToolError(f"{method} needs a positive amount")
        amount = D(amount)
    rows = [r for r in _priced(val) if r.symbol not in locked]
    gainers = [r for r in rows if r.unrealised > ZERO]
    lines: list[Line] = []
    notes = ["Whole shares, rounded down; expected profit uses average cost."]
    label = METHOD_LABELS[method]

    if method is Method.P1:
        total_gain = sum((r.unrealised for r in gainers), ZERO)
        for r in gainers:
            gps = r.ltp - r.avg_price
            qty = min(floor_int(amount * r.unrealised / total_gain / gps), _sellable(r, free_qty))
            lines.append(_sell(r, qty, label))
        # Rounding shortfall goes to the largest gainer, if a whole share fits (PRD §3.1).
        short = amount - sum((ln.expected_realised for ln in lines), ZERO)
        if gainers and short > ZERO:
            big = max(gainers, key=lambda r: r.unrealised)
            i = next(i for i, ln in enumerate(lines) if ln.symbol == big.symbol)
            extra = min(floor_int(short / (big.ltp - big.avg_price)),
                        _sellable(big, free_qty) - lines[i].qty)
            if extra > 0:
                lines[i] = _sell(big, lines[i].qty + extra, label)
        if total_gain < amount:
            notes.append(f"Total unrealised gain (₹{total_gain:,.2f}) is below the target.")
    elif method is Method.P2:
        total_mv = sum((r.market_value for r in gainers), ZERO)
        for r in gainers:
            qty = min(floor_int(amount * r.market_value / total_mv / r.ltp),
                      _sellable(r, free_qty))
            lines.append(_sell(r, qty, label))
    elif method is Method.P3:
        for r in gainers:
            lines.append(_sell(r, min(floor_int(r.unrealised / r.ltp), _sellable(r, free_qty)),
                               label))
    else:  # P4
        equity = sum((r.market_value for r in rows), ZERO)
        if amount > equity:
            raise ToolError("amount is larger than the equity value")
        frac = amount / equity
        for r in rows:
            lines.append(_sell(r, min(floor_int(r.qty * frac), _sellable(r, free_qty)), label))
        notes.append(f"Trims each holding by {frac * HUNDRED:.2f}%, including losers.")

    if not gainers and method is not Method.P4:
        notes.append("No holding has an unrealised gain; nothing to book.")
    return _finish(val, lines, notes)
