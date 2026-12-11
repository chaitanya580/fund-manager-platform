"""Portfolio value over time, rebuilt from the ledger (no stored or invented numbers).

For each trading day D (a day with stored closes):

    holdings_D  = the ledger replayed with every trade and corporate action dated <= D
    cash_D      = every cash movement dated <= D + the cash flow of every trade dated <= D
    value_D     = sum(qty_D(s) * close_D(s)) + cash_D      close_D = last close on or before D
    contrib_D   = deposits - withdrawals dated <= D        (external money only; dividends and
                                                            charges are part of the return)

A day on which a held stock has no close on or before it is left out (not guessed).

Returns:

    daily return r_t   = (value_t - flow_t) / value_(t-1) - 1     flow_t = external money that
                                                                   arrived after point t-1, up
                                                                   to and including day t
    time-weighted      = prod(1 + r_t) - 1 over the window        (cancels deposits/withdrawals)
    overall return     = (value - contrib) / contrib              (simple money return to date)
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.domain.ledger import CorporateAction, Ledger, LedgerTrade
from app.domain.money import HUNDRED, ZERO

EXTERNAL = {"deposit": 1, "withdrawal": -1}
CASH_SIGN = {"deposit": 1, "dividend": 1, "withdrawal": -1, "charge": -1}


@dataclass(frozen=True)
class CashMove:
    on: date
    kind: str  # deposit | withdrawal | dividend | charge
    amount: Decimal


@dataclass(frozen=True)
class Point:
    day: date
    value: Decimal
    equity: Decimal
    cash: Decimal
    contributions: Decimal  # net external money to date
    flow: Decimal = ZERO  # external money since the previous point (set by `with_flows`)


@dataclass(frozen=True)
class Summary:
    start_day: date | None
    end_day: date | None
    start_value: Decimal | None
    end_value: Decimal | None
    change: Decimal | None  # end - start - external flows in the window
    twr_pct: Decimal | None
    daily_return_pct: Decimal | None
    daily_change: Decimal | None
    overall_return_pct: Decimal | None
    contributions: Decimal | None


def daily_points(
    trades: Iterable[LedgerTrade],
    moves: Iterable[CashMove],
    actions: Iterable[CorporateAction],
    closes: Mapping[str, list[tuple[date, Decimal]]],
    start: date | None = None,
) -> list[Point]:
    trades = sorted(trades, key=lambda t: t.trade_date)  # stable: same-day order kept
    moves = sorted(moves, key=lambda m: m.on)
    actions = sorted(actions, key=lambda a: a.ex_date)
    if not trades and not moves:
        return []
    first = min([t.trade_date for t in trades] + [m.on for m in moves])
    days = sorted({d for series in closes.values() for d, _ in series if d >= first})
    if start is not None:
        days = [d for d in days if d >= start]
    close_days = {s: [d for d, _ in v] for s, v in closes.items()}
    close_vals = {s: [c for _, c in v] for s, v in closes.items()}

    led = Ledger()
    ti = mi = ai = 0
    cash = contrib = ZERO
    out: list[Point] = []
    for d in days:
        # Corporate actions first on their ex-date, then trades (as Ledger.from_trades does).
        while True:
            next_a = actions[ai].ex_date if ai < len(actions) else None
            next_t = trades[ti].trade_date if ti < len(trades) else None
            if next_a is not None and next_a <= d and (next_t is None or next_a <= next_t):
                led.apply(actions[ai])
                ai += 1
            elif next_t is not None and next_t <= d:
                t = trades[ti]
                led.book(t)
                v = t.price * t.qty
                cash += (v if t.side == "SELL" else -v) - t.charges
                ti += 1
            else:
                break
        while mi < len(moves) and moves[mi].on <= d:
            m = moves[mi]
            cash += CASH_SIGN[m.kind] * m.amount
            contrib += EXTERNAL.get(m.kind, 0) * m.amount
            mi += 1
        equity = ZERO
        complete = True
        for p in led.positions():
            i = bisect_right(close_days.get(p.symbol, []), d)
            if i == 0:
                complete = False
                break
            equity += close_vals[p.symbol][i - 1] * p.qty
        if complete:
            out.append(Point(d, equity + cash, equity, cash, contrib))
    return with_flows(out)


def with_flows(points: list[Point]) -> list[Point]:
    out = []
    prev = None
    for p in points:
        flow = p.contributions - (prev.contributions if prev else ZERO)
        out.append(Point(p.day, p.value, p.equity, p.cash, p.contributions,
                         flow if prev else ZERO))
        prev = p
    return out


def combine(series: list[list[Point]]) -> list[Point]:
    """Sum several portfolios day by day, keeping only days every non-empty series has."""
    series = [s for s in series if s]
    if not series:
        return []
    common = set.intersection(*({p.day for p in s} for s in series))
    by_day: dict[date, list[Point]] = {}
    for s in series:
        for p in s:
            if p.day in common:
                by_day.setdefault(p.day, []).append(p)
    pts = [Point(d, sum((p.value for p in ps), ZERO), sum((p.equity for p in ps), ZERO),
                 sum((p.cash for p in ps), ZERO), sum((p.contributions for p in ps), ZERO))
           for d, ps in sorted(by_day.items())]
    return with_flows(pts)


def summarise(points: list[Point]) -> Summary:
    if not points:
        return Summary(None, None, None, None, None, None, None, None, None, None)
    first, last = points[0], points[-1]
    growth = Decimal(1)
    for prev, p in zip(points, points[1:]):
        if prev.value > ZERO:
            growth *= (p.value - p.flow) / prev.value
    daily = daily_change = None
    if len(points) >= 2 and points[-2].value > ZERO:
        daily_change = last.value - last.flow - points[-2].value
        daily = daily_change / points[-2].value * HUNDRED
    flows = sum((p.flow for p in points[1:]), ZERO)
    overall = ((last.value - last.contributions) / last.contributions * HUNDRED
               if last.contributions > ZERO else None)
    return Summary(first.day, last.day, first.value, last.value,
                   last.value - first.value - flows,
                   (growth - 1) * HUNDRED if len(points) >= 2 else None,
                   daily, daily_change, overall, last.contributions)
