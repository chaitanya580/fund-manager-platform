"""One entry point for every simulator, used by the preview API and by proposal creation (which
re-runs the tool server-side rather than trusting lines sent by the browser)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.ledger import fifo_what_if
from app.domain.money import ZERO
from app.domain.tools import (Method, PercentLeg, Preview, average_down, partial_sell,
                              percent_trade, position_size, profit_booking, rebalance, withdrawal)
from app.models import Candle
from app.services import PortfolioState

Pct = Annotated[Decimal, Field(ge=-100, le=100)]
Money = Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=4)]


class Rebalance(BaseModel):
    kind: Literal["rebalance"]
    min_ticket: Decimal = Field(default=Decimal("0"), ge=0)


class ProfitBooking(BaseModel):
    kind: Literal["profit_booking"]
    method: Method
    amount: Money | None = None
    locked: list[str] = []


class Withdrawal(BaseModel):
    kind: Literal["withdrawal"]
    amount: Money
    method: Literal["P2", "P4"] = "P2"


class AverageDown(BaseModel):
    kind: Literal["average_down"]
    symbol: str
    tranches: list[Pct] = [Decimal("-10"), Decimal("-20")]
    max_weight_pct: Pct = Decimal("40")
    thesis_intact: bool = False


class PartialSell(BaseModel):
    kind: Literal["partial_sell"]
    levels: list[tuple[Pct, Annotated[Decimal, Field(gt=0, le=1)]]] = [
        (Decimal("20"), Decimal("0.25")), (Decimal("35"), Decimal("0.25"))]
    symbol: str | None = None
    taken: dict[str, int] = {}


class PositionSize(BaseModel):
    kind: Literal["position_size"]
    symbol: str
    stop: Money
    risk_pct: Annotated[Decimal, Field(gt=0, le=10)] = Decimal("1")
    extra_cash: Decimal = Field(default=Decimal("0"), ge=0)
    liquidity_pct: Annotated[Decimal, Field(gt=0, le=100)] = Decimal("5")


class PercentLegIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=40)
    side: Literal["BUY", "SELL"]
    pct: Annotated[Decimal, Field(gt=0, le=100)]
    basis: Literal["holding", "portfolio"] = "holding"


class PercentTrade(BaseModel):
    kind: Literal["percent_trade"]
    legs: list[PercentLegIn] = Field(min_length=1, max_length=50)


ToolParams = Annotated[Rebalance | ProfitBooking | Withdrawal | AverageDown | PartialSell
                       | PositionSize | PercentTrade, Field(discriminator="kind")]
tool_params = TypeAdapter(ToolParams)

KIND_LABELS = {
    "rebalance": "Rebalance", "profit_booking": "Profit booking", "withdrawal": "Withdrawal",
    "average_down": "Average down", "partial_sell": "Partial sell",
    "position_size": "Risk-aware buy", "percent_trade": "Buy/sell by %",
}


def trend_and_volume(db: Session, symbol: str, ltp: Decimal | None
                     ) -> tuple[bool | None, int | None]:
    """(price below its 200-day average?, 20-day average volume) from stored daily candles;
    None where there isn't enough history."""
    rows = list(db.scalars(select(Candle).where(Candle.symbol == symbol)
                           .order_by(Candle.day.desc()).limit(200)))
    below = None
    if ltp is not None and len(rows) == 200:
        below = ltp < sum((c.close for c in rows), ZERO) / 200
    vol = int(sum(c.volume for c in rows[:20]) / 20) if len(rows) >= 20 else None
    return below, vol


def run_tool(db: Session, st: PortfolioState, params: ToolParams) -> Preview:
    p, v = st.portfolio, st.valuation
    match params:
        case Rebalance():
            return rebalance(v, p.cash_floor_pct, params.min_ticket)
        case ProfitBooking():
            return profit_booking(v, params.method, params.amount, set(params.locked))
        case Withdrawal():
            return withdrawal(v, params.amount, p.cash_floor_pct, params.method)
        case AverageDown():
            row = next((r for r in v.rows if r.symbol == params.symbol), None)
            below, _ = trend_and_volume(db, params.symbol, row.ltp if row else None)
            buys = sum(1 for lot in st.ledger.lots.get(params.symbol, []))
            return average_down(v, params.symbol, p.cash_floor_pct, params.max_weight_pct,
                                list(params.tranches), max(buys - 1, 0), params.thesis_intact,
                                below)
        case PartialSell():
            return partial_sell(v, list(params.levels), params.taken, params.symbol)
        case PositionSize():
            row = next((r for r in v.rows if r.symbol == params.symbol), None)
            _, vol = trend_and_volume(db, params.symbol, row.ltp if row else None)
            return position_size(v, params.symbol, params.stop, params.risk_pct,
                                 p.cash_floor_pct, params.extra_cash, vol, params.liquidity_pct)
        case PercentTrade():
            return percent_trade(v, [PercentLeg(x.symbol.upper(), x.side, x.pct, x.basis)
                                     for x in params.legs], p.cash_floor_pct)
    raise ValueError(params)


def fifo_annotations(st: PortfolioState, prev: Preview, on: date | None = None) -> dict:
    """FIFO realised P&L and long/short-term split for each sell line (PRD §3.2 step 4)."""
    on = on or date.today()
    out = {}
    for ln in prev.lines:
        if ln.side == "SELL":
            w = fifo_what_if(st.ledger, ln.symbol, ln.qty, ln.price, on)
            out[ln.symbol] = w
    return out
