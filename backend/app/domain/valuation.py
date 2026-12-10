"""Portfolio valuation and allocation (PRD §2).

weight_i    = market_value_i / (sum of market values + cash) * 100     (cash counted: assumption)
deviation_i = weight_i - target_i, in percentage points
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from app.domain.ledger import LedgerTrade, Position
from app.domain.money import ZERO, pct

CASH = "CASH"


@dataclass(frozen=True)
class Row:
    symbol: str
    qty: int
    avg_price: Decimal
    invested: Decimal
    ltp: Decimal | None
    market_value: Decimal
    unrealised: Decimal
    unrealised_pct: Decimal
    realised: Decimal
    weight: Decimal
    target: Decimal | None
    deviation: Decimal | None
    outside_band: bool


@dataclass(frozen=True)
class Valuation:
    rows: list[Row]
    cash: Row
    total_value: Decimal
    equity_invested: Decimal
    equity_value: Decimal
    unrealised: Decimal
    unrealised_pct: Decimal  # on equity cost
    realised: Decimal
    band_pp: Decimal
    missing_prices: list[str]

    def row(self, symbol: str) -> Row:
        if symbol == CASH:
            return self.cash
        return next(r for r in self.rows if r.symbol == symbol)


def trade_cash_flow(trades: Iterable[LedgerTrade]) -> Decimal:
    """Net cash effect of trades: sells add, buys subtract, charges always subtract."""
    total = ZERO
    for t in trades:
        value = t.price * t.qty
        total += (value if t.side == "SELL" else -value) - t.charges
    return total


def value_portfolio(
    positions: list[Position],
    prices: Mapping[str, Decimal],
    cash: Decimal,
    targets: Mapping[str, Decimal],
    cash_target: Decimal,
    band_pp: Decimal,
) -> Valuation:
    """Value positions at the given prices. A stock with no price is valued at cost and listed in
    missing_prices, so the screen can say so rather than silently show a wrong number.
    Pass closed positions too: they add realised P&L but no row."""
    realised_all = sum((p.realised_avg for p in positions), ZERO)
    positions = [p for p in positions if p.qty]
    held = {p.symbol for p in positions}
    missing = sorted(sym for sym in held | set(targets) if sym not in prices)
    mv = {p.symbol: (prices[p.symbol] * p.qty if p.symbol in prices else p.invested)
          for p in positions}
    equity_value = sum(mv.values(), ZERO)
    total = equity_value + cash

    def dev(weight: Decimal, target: Decimal | None) -> tuple[Decimal | None, bool]:
        if target is None:
            return None, False
        d = weight - target
        return d, abs(d) > band_pp

    rows = []
    for p in positions:
        w = pct(mv[p.symbol], total)
        t = targets.get(p.symbol)
        d, out = dev(w, t)
        unreal = mv[p.symbol] - p.invested
        rows.append(Row(p.symbol, p.qty, p.avg_price, p.invested, prices.get(p.symbol),
                        mv[p.symbol], unreal, pct(unreal, p.invested), p.realised_avg,
                        w, t, d, out))
    # Targets for stocks not held yet still show, as 0% weight.
    for sym, t in targets.items():
        if sym not in mv:
            d, out = dev(ZERO, t)
            rows.append(Row(sym, 0, ZERO, ZERO, prices.get(sym), ZERO, ZERO, ZERO, ZERO,
                            ZERO, t, d, out))

    cw = pct(cash, total)
    cd, cout = dev(cw, cash_target)
    cash_row = Row(CASH, 0, ZERO, cash, None, cash, ZERO, ZERO, ZERO, cw, cash_target, cd, cout)
    invested = sum((p.invested for p in positions), ZERO)
    unreal = equity_value - invested
    return Valuation(rows, cash_row, total, invested, equity_value, unreal, pct(unreal, invested),
                     realised_all, band_pp, missing)
