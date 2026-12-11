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

from app.domain.money import HUNDRED, ZERO, D, ceil_int, floor_int, pct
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


def _finish(val: Valuation, lines: list[Line], notes: list[str],
            withdrawn: Decimal = ZERO) -> Preview:
    """withdrawn: cash leaving the portfolio (target withdrawal); it shrinks the total."""
    lines = [ln for ln in lines if ln.qty > 0]
    delta: dict[str, Decimal] = {}
    cash = val.cash.market_value - withdrawn
    total = val.total_value - withdrawn
    for ln in lines:
        sign = 1 if ln.side == "BUY" else -1
        delta[ln.symbol] = delta.get(ln.symbol, ZERO) + sign * ln.value
        cash -= sign * ln.value
    post = {r.symbol: pct(r.market_value + delta.get(r.symbol, ZERO), total) for r in val.rows}
    post["CASH"] = pct(cash, total)
    return Preview(lines, val.cash.market_value, cash, total, post, notes)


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


def _merge(lines: list[Line]) -> list[Line]:
    """Combine lines for the same stock and side (e.g. a withdrawal selling A in two steps)."""
    out: dict[tuple[str, str], Line] = {}
    for ln in lines:
        if ln.qty <= 0:
            continue
        k = (ln.symbol, ln.side)
        if k in out:
            o = out[k]
            out[k] = Line(o.symbol, o.side, o.qty + ln.qty, o.price, o.value + ln.value,
                          o.expected_realised + ln.expected_realised, f"{o.reason}; {ln.reason}")
        else:
            out[k] = ln
    return list(out.values())


# ------------------------------------------------------------------ target withdrawal (§3.2)
def withdrawal(
    val: Valuation,
    amount: Decimal,
    cash_floor_pct: Decimal,
    method: Method | str = Method.P2,
    free_qty: Mapping[str, int] | None = None,
) -> Preview:
    """Raise `amount` of cash to pay out, in the PRD's order:
    1. free cash above the floor; 2. overweight stocks, down to target; 3. the rest by a
    cash-denominated profit-booking rule (P2 by gainers' value, or P4 pro-rata trim).
    Steps 2-3 round *up* so the amount is actually covered. Tax-lot detail is added by the caller
    (FIFO is fixed; it can't be steered toward long-term lots, only reported).
    """
    amount = D(amount)
    if amount <= ZERO:
        raise ToolError("amount must be positive")
    method = Method(method)
    if method not in (Method.P2, Method.P4):
        raise ToolError("withdrawal needs a cash-based rule: P2 or P4")
    floor_value = val.total_value * D(cash_floor_pct) / HUNDRED
    notes: list[str] = []
    lines: list[Line] = []
    need = amount
    left = {r.symbol: _sellable(r, free_qty) for r in _priced(val)}

    free_cash = max(val.cash.market_value - floor_value, ZERO)
    used = min(free_cash, need)
    need -= used
    notes.append(f"Step 1: ₹{used:,.2f} from cash above the floor.")

    over = sorted((r for r in _priced(val) if r.target is not None and r.deviation is not None
                   and r.deviation > ZERO), key=lambda r: -r.deviation)
    for r in over:
        if need <= ZERO:
            break
        excess = r.market_value - val.total_value * r.target / HUNDRED
        qty = min(floor_int(excess / r.ltp), ceil_int(need / r.ltp), left[r.symbol])
        if qty > 0:
            lines.append(_sell(r, qty, "overweight: sell down to target"))
            left[r.symbol] -= qty
            need -= r.ltp * qty
    if lines:
        notes.append(f"Step 2: ₹{sum(ln.value for ln in lines):,.2f} from overweight stocks.")

    if need > ZERO:
        rows = [r for r in _priced(val) if left[r.symbol] > 0]
        pool = [r for r in rows if r.unrealised > ZERO] if method is Method.P2 else rows
        if not pool:
            notes.append("No holding with a gain to sell for the rest.")
        else:
            base = sum((r.market_value for r in pool), ZERO)
            label = f"rest by {method}: " + METHOD_LABELS[method].lower()
            step3 = ZERO
            for r in pool:
                qty = min(ceil_int(need * r.market_value / base / r.ltp), left[r.symbol])
                if qty > 0:
                    lines.append(_sell(r, qty, label))
                    left[r.symbol] -= qty
                    step3 += r.ltp * qty
            notes.append(f"Step 3: ₹{step3:,.2f} by {method}.")
            need -= step3

    raised = sum((ln.value for ln in lines), ZERO) + used
    if raised < amount:
        notes.append(f"Short by ₹{amount - raised:,.2f}: needs a manual decision.")
        return _finish(val, _merge(lines), notes, withdrawn=ZERO)
    prev = _finish(val, _merge(lines), notes, withdrawn=amount)
    if prev.cash_after < prev.total_value * D(cash_floor_pct) / HUNDRED:
        prev.notes.append("Cash ends below the floor of the smaller portfolio; flag for review.")
    return prev


# ------------------------------------------------------------------ averaging down (§3.4)
def average_down(
    val: Valuation,
    symbol: str,
    cash_floor_pct: Decimal,
    max_weight_pct: Decimal,
    tranches: list[Decimal],
    adds_done: int,
    thesis_intact: bool,
    below_trend: bool | None = None,
) -> Preview:
    """Buy more of a losing stock only inside hard limits. `tranches` are loss levels from
    average cost (e.g. -10, -20); each add needs the next tranche reached. Quantity is the
    smallest of: gap to target, room under the max weight, cash above the floor."""
    r = next((x for x in val.rows if x.symbol == symbol), None)
    if r is None or r.qty == 0:
        raise ToolError(f"{symbol} is not held")
    if r.ltp is None:
        raise ToolError(f"no price for {symbol}")
    blocked: list[str] = []
    if not thesis_intact:
        blocked.append("analyst has not marked the thesis intact")
    if adds_done >= len(tranches):
        blocked.append(f"all {len(tranches)} adds already used")
    elif r.unrealised_pct > D(tranches[adds_done]):
        blocked.append(f"loss is {r.unrealised_pct:.2f}%; next add needs {tranches[adds_done]}%")
    if below_trend:
        blocked.append("price is below its 200-day average (trend filter)")
    if blocked:
        return _finish(val, [], ["Blocked: " + "; ".join(blocked) + "."])

    p = r.ltp
    caps = {
        "target gap": floor_int((val.total_value * r.target / HUNDRED - r.market_value) / p)
        if r.target is not None else None,
        "max weight": floor_int((val.total_value * D(max_weight_pct) / HUNDRED
                                 - r.market_value) / p),
        "cash above floor": floor_int((val.cash.market_value
                                       - val.total_value * D(cash_floor_pct) / HUNDRED) / p),
    }
    live = {k: max(v, 0) for k, v in caps.items() if v is not None}
    binding = min(live, key=live.get)
    qty = live[binding]
    notes = ["Caps: " + ", ".join(f"{k} {v} sh" for k, v in live.items())
             + f"; binding: {binding}."]
    if qty:
        new_avg = (r.invested + p * qty) / (r.qty + qty)
        notes.append(f"Average falls from ₹{r.avg_price:,.2f} to ₹{new_avg:,.2f}.")
        if below_trend is None:
            notes.append("Trend filter not checked (no 200-day data).")
    return _finish(val, [_buy(r, qty, f"average down, tranche {adds_done + 1}")], notes)


# ------------------------------------------------------------------ partial selling (§3.5)
def partial_sell(
    val: Valuation,
    levels: list[tuple[Decimal, Decimal]],
    taken: Mapping[str, int] | None = None,
    symbol: str | None = None,
    free_qty: Mapping[str, int] | None = None,
) -> Preview:
    """Scale out: `levels` are (gain % from average cost, fraction of current quantity to sell),
    e.g. [(20, 0.25), (35, 0.25)]. `taken` says how many levels each stock has already used;
    the next untaken level that the gain has reached is proposed."""
    levels = sorted((D(g), D(f)) for g, f in levels)
    taken = taken or {}
    lines = []
    notes = ["Fraction is of the current quantity; gain is measured from average cost."]
    for r in _priced(val):
        if symbol and r.symbol != symbol:
            continue
        i = taken.get(r.symbol, 0)
        if i >= len(levels) or r.unrealised_pct < levels[i][0]:
            continue
        gain, frac = levels[i]
        qty = min(floor_int(r.qty * frac), _sellable(r, free_qty))
        lines.append(_sell(r, qty, f"+{r.unrealised_pct:.2f}% reached level {i + 1} "
                                    f"(+{gain}%): sell {frac * HUNDRED:.0f}%"))
    if not lines:
        notes.append("No stock has reached its next level.")
    return _finish(val, lines, notes)


# ------------------------------------------------------------------ risk-aware buying (§3.6)
def position_size(
    val: Valuation,
    symbol: str,
    stop: Decimal,
    risk_pct: Decimal,
    cash_floor_pct: Decimal,
    extra_cash: Decimal = ZERO,
    avg_volume: int | None = None,
    liquidity_pct: Decimal = D("5"),
) -> Preview:
    """q = min(target gap / P, risk budget / (P - stop), (cash - floor) / P, liquidity cap).
    extra_cash: proceeds of sales in the same plan, if they may fund this buy."""
    r = next((x for x in val.rows if x.symbol == symbol), None)
    if r is None or r.ltp is None:
        raise ToolError(f"no price for {symbol}")
    p, stop = r.ltp, D(stop)
    if not ZERO < stop < p:
        raise ToolError("stop must be above zero and below the price")
    risk_budget = val.total_value * D(risk_pct) / HUNDRED
    caps = {
        "target gap": floor_int((val.total_value * r.target / HUNDRED - r.market_value) / p)
        if r.target is not None else None,
        "risk budget": floor_int(risk_budget / (p - stop)),
        "cash above floor": floor_int((val.cash.market_value + D(extra_cash)
                                       - val.total_value * D(cash_floor_pct) / HUNDRED) / p),
        "liquidity": floor_int(D(avg_volume) * D(liquidity_pct) / HUNDRED)
        if avg_volume else None,
    }
    live = {k: max(v, 0) for k, v in caps.items() if v is not None}
    binding = min(live, key=live.get)
    qty = live[binding]
    notes = ["Caps: " + ", ".join(f"{k} {v} sh" for k, v in live.items())
             + f"; binding: {binding}.",
             f"Risk budget ₹{risk_budget:,.2f}; loss at stop ₹{(p - stop) * qty:,.2f}."]
    if avg_volume is None:
        notes.append("Liquidity cap not applied (no 20-day volume).")
    return _finish(val, [_buy(r, qty, f"position size; stop ₹{stop}")], notes)


# ------------------------------------------------------------------ % buy/sell (management ask)
@dataclass(frozen=True)
class PercentLeg:
    symbol: str
    side: str  # BUY | SELL
    pct: Decimal  # 0 < pct <= 100
    basis: str = "holding"  # holding: % of shares held; portfolio: % of total portfolio value


def percent_trade(val: Valuation, legs: list[PercentLeg], cash_floor_pct: Decimal,
                  free_qty: Mapping[str, int] | None = None) -> Preview:
    """Buy or sell a percentage of one or many holdings.

    holding basis:   qty = floor(shares held x pct / 100)
    portfolio basis: qty = floor(total value x pct / 100 / LTP)
    Sells come first and are capped at the sellable quantity; buys are capped so cash stays at or
    above the floor (sale proceeds count). Rounded down to whole shares."""
    rows = {r.symbol: r for r in val.rows}
    lines: list[Line] = []
    notes: list[str] = []
    seen: set[tuple[str, str]] = set()
    for leg in legs:
        if (leg.symbol, leg.side) in seen:
            raise ToolError(f"{leg.symbol} {leg.side} is listed twice")
        seen.add((leg.symbol, leg.side))
        if not ZERO < leg.pct <= HUNDRED:
            raise ToolError(f"{leg.symbol}: percentage must be above 0 and at most 100")
    both = {s for s, side in seen if side == "BUY"} & {s for s, side in seen if side == "SELL"}
    if both:
        raise ToolError(f"{', '.join(sorted(both))}: can't buy and sell the same stock at once")

    def qty_for(r: Row, leg: PercentLeg) -> int:
        if leg.basis == "portfolio":
            return floor_int(val.total_value * leg.pct / HUNDRED / r.ltp)
        return floor_int(D(r.qty) * leg.pct / HUNDRED)

    for leg in [x for x in legs if x.side == "SELL"]:
        r = rows.get(leg.symbol)
        if r is None or not r.qty:
            raise ToolError(f"{leg.symbol} is not held")
        if r.ltp is None:
            raise ToolError(f"No price for {leg.symbol}")
        want = qty_for(r, leg)
        qty = min(want, _sellable(r, free_qty))
        if qty < want:
            notes.append(f"{leg.symbol}: sell cut from {want} to {qty} (sellable quantity)")
        if qty == 0:
            notes.append(f"{leg.symbol}: {leg.pct}% rounds down to 0 shares")
            continue
        basis = "of the holding" if leg.basis == "holding" else "of portfolio value"
        lines.append(_sell(r, qty, f"Sell {leg.pct.normalize():f}% {basis}; weight now "
                                   f"{r.weight:.2f}%" + (f" vs target {r.target:.2f}%"
                                                         if r.target is not None else "")))
    floor_value = val.total_value * D(cash_floor_pct) / HUNDRED
    budget = val.cash.market_value + sum((ln.value for ln in lines), ZERO) - floor_value
    for leg in [x for x in legs if x.side == "BUY"]:
        r = rows.get(leg.symbol)
        if r is None:
            raise ToolError(f"{leg.symbol} has no price or target in this portfolio; add a "
                            "target first")
        if r.ltp is None:
            raise ToolError(f"No price for {leg.symbol}")
        if leg.basis == "holding" and not r.qty:
            raise ToolError(f"{leg.symbol} is not held; use % of portfolio value to start a "
                            "position")
        want = qty_for(r, leg)
        qty = min(want, max(floor_int(budget / r.ltp), 0))
        if qty < want:
            notes.append(f"{leg.symbol}: buy cut from {want} to {qty} shares to keep cash at or "
                         f"above the {D(cash_floor_pct).normalize():f}% floor")
        if qty == 0:
            continue
        basis = "of the holding" if leg.basis == "holding" else "of portfolio value"
        lines.append(_buy(r, qty, f"Buy {leg.pct.normalize():f}% {basis}; weight now "
                                  f"{r.weight:.2f}%"))
        budget -= r.ltp * qty
    notes.append("Charges are not included; the order ticket will show them.")
    return _finish(val, lines, notes)
