"""Trade ledger: the source of truth for cost and realised P&L (PRD §2, §7).

Every buy opens a tax lot. Every sell consumes open lots oldest-first (FIFO) and also
reduces an average-cost position, so both views exist side by side:

* average cost: shown on the dashboard; matches how Kite reports `average_price`;
* FIFO: used for tax reports (a CA must confirm; PRD §10).

Kite holdings carry no realised-P&L field [Verified], so the platform keeps its own ledger.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.domain.money import ZERO, D

# Listed equity held more than 12 months is long-term. Indicative only; CA to confirm.
LONG_TERM_MIN_DAYS = 365


class LedgerError(ValueError):
    pass


@dataclass(frozen=True)
class LedgerTrade:
    trade_id: str
    symbol: str
    side: str  # BUY | SELL
    qty: int
    price: Decimal
    trade_date: date
    charges: Decimal = ZERO

    def __post_init__(self) -> None:
        object.__setattr__(self, "price", D(self.price))
        object.__setattr__(self, "charges", D(self.charges))
        if self.side not in ("BUY", "SELL"):
            raise LedgerError(f"{self.trade_id}: side must be BUY or SELL")
        if not isinstance(self.qty, int) or isinstance(self.qty, bool) or self.qty <= 0:
            raise LedgerError(f"{self.trade_id}: qty must be a positive whole number")
        if self.price <= ZERO:
            raise LedgerError(f"{self.trade_id}: price must be positive")
        if self.charges < ZERO:
            raise LedgerError(f"{self.trade_id}: charges cannot be negative")


@dataclass
class TaxLot:
    lot_id: str
    symbol: str
    opened_at: date
    orig_qty: int
    open_qty: int
    cost_per_share: Decimal


@dataclass(frozen=True)
class CorporateAction:
    """split: every `old` shares become `new` (e.g. 5:1); lots keep their dates, cost spreads.
    bonus: `new` extra shares for every `old` held; a new zero-cost lot dated the ex-date.
    Entitlements that aren't whole shares are refused (cash in lieu is entered by hand)."""

    action_id: str
    symbol: str
    kind: str  # split | bonus
    ex_date: date
    new: int
    old: int


@dataclass(frozen=True)
class LotMatch:
    sell_trade_id: str
    lot_id: str
    symbol: str
    qty: int
    cost: Decimal
    proceeds: Decimal
    realised_pnl: Decimal
    holding_days: int
    bought_on: date | None = None
    sold_on: date | None = None

    @property
    def long_term(self) -> bool:
        return self.holding_days > LONG_TERM_MIN_DAYS


@dataclass(frozen=True)
class Position:
    symbol: str
    qty: int
    avg_price: Decimal  # average-cost method
    invested: Decimal  # qty * avg_price
    fifo_cost: Decimal  # cost of open FIFO lots
    realised_avg: Decimal
    realised_fifo: Decimal

    @property
    def fifo_avg_price(self) -> Decimal:
        return self.fifo_cost / self.qty if self.qty else ZERO


@dataclass
class _Avg:
    qty: int = 0
    cost: Decimal = ZERO
    realised: Decimal = ZERO


@dataclass
class Ledger:
    """Books trades in date order.

    include_charges: buy charges raise cost, sell charges cut proceeds. PRD §2 suggests this;
    the client has not confirmed it (PRD §14), so it is a switch.
    """

    include_charges: bool = True
    lots: dict[str, list[TaxLot]] = field(default_factory=lambda: defaultdict(list))
    matches: list[LotMatch] = field(default_factory=list)
    _avg: dict[str, _Avg] = field(default_factory=lambda: defaultdict(_Avg))
    _seen: set[str] = field(default_factory=set)
    _last: date | None = None

    @classmethod
    def from_trades(cls, trades: list[LedgerTrade], include_charges: bool = True,
                    actions: list[CorporateAction] = ()) -> Ledger:
        led = cls(include_charges=include_charges)
        # Corporate actions apply at the start of their ex-date, before that day's trades.
        # Stable sort: same-day trades keep their given order.
        events = [(a.ex_date, 0, a) for a in actions] + [(t.trade_date, 1, t) for t in trades]
        for _, _, e in sorted(events, key=lambda x: (x[0], x[1])):
            if isinstance(e, CorporateAction):
                led.apply(e)
            else:
                led.book(e)
        return led

    def apply(self, a: CorporateAction) -> None:
        if a.new <= 0 or a.old <= 0:
            raise LedgerError(f"{a.action_id}: ratio must be positive")
        lots = self.open_lots(a.symbol)
        if not lots:
            return
        if a.kind == "split":
            for lot in self.lots[a.symbol]:
                if (lot.open_qty * a.new) % a.old or (lot.orig_qty * a.new) % a.old:
                    raise LedgerError(f"{a.action_id}: split gives a fractional share for lot "
                                      f"{lot.lot_id}; enter cash in lieu by hand")
            for lot in self.lots[a.symbol]:
                lot.open_qty = lot.open_qty * a.new // a.old
                lot.orig_qty = lot.orig_qty * a.new // a.old
                lot.cost_per_share = lot.cost_per_share * a.old / a.new
            pos = self._avg[a.symbol]
            pos.qty = pos.qty * a.new // a.old
        elif a.kind == "bonus":
            held = self.open_qty(a.symbol)
            if (held * a.new) % a.old:
                raise LedgerError(f"{a.action_id}: bonus gives a fractional share; "
                                  "enter cash in lieu by hand")
            extra = held * a.new // a.old
            self.lots[a.symbol].append(TaxLot(f"{a.action_id}:bonus", a.symbol, a.ex_date,
                                              extra, extra, ZERO))
            self._avg[a.symbol].qty += extra
        else:
            raise LedgerError(f"{a.action_id}: unknown corporate action {a.kind}")

    def book(self, t: LedgerTrade) -> None:
        if t.trade_id in self._seen:
            raise LedgerError(f"duplicate trade id {t.trade_id}")
        if self._last and t.trade_date < self._last:
            raise LedgerError(f"{t.trade_id}: trades must be booked in date order")
        (self._buy if t.side == "BUY" else self._sell)(t)
        self._seen.add(t.trade_id)
        self._last = t.trade_date

    def _buy(self, t: LedgerTrade) -> None:
        gross = t.price * t.qty + (t.charges if self.include_charges else ZERO)
        self.lots[t.symbol].append(
            TaxLot(f"{t.trade_id}", t.symbol, t.trade_date, t.qty, t.qty, gross / t.qty)
        )
        a = self._avg[t.symbol]
        a.qty += t.qty
        a.cost += gross

    def _sell(self, t: LedgerTrade) -> None:
        held = self.open_qty(t.symbol)
        if t.qty > held:
            raise LedgerError(
                f"{t.trade_id}: selling {t.qty} {t.symbol} but only {held} held; "
                "the ledger never goes short"
            )
        net = t.price * t.qty - (t.charges if self.include_charges else ZERO)
        a = self._avg[t.symbol]
        cost_out = a.cost if t.qty == a.qty else a.cost / a.qty * t.qty
        a.realised += net - cost_out
        a.qty -= t.qty
        a.cost -= cost_out

        per_share = net / t.qty
        left = t.qty
        for lot in self.lots[t.symbol]:
            if left == 0:
                break
            take = min(lot.open_qty, left)
            if take == 0:
                continue
            cost = lot.cost_per_share * take
            proceeds = per_share * take
            self.matches.append(
                LotMatch(t.trade_id, lot.lot_id, t.symbol, take, cost, proceeds,
                         proceeds - cost, (t.trade_date - lot.opened_at).days,
                         lot.opened_at, t.trade_date)
            )
            lot.open_qty -= take
            left -= take

    def open_qty(self, symbol: str) -> int:
        return sum(lot.open_qty for lot in self.lots.get(symbol, []))

    def open_lots(self, symbol: str) -> list[TaxLot]:
        return [lot for lot in self.lots.get(symbol, []) if lot.open_qty]

    def position(self, symbol: str) -> Position:
        a = self._avg[symbol]
        return Position(
            symbol=symbol,
            qty=a.qty,
            avg_price=a.cost / a.qty if a.qty else ZERO,
            invested=a.cost,
            fifo_cost=sum((lot.cost_per_share * lot.open_qty for lot in self.lots[symbol]), ZERO),
            realised_avg=a.realised,
            realised_fifo=sum((m.realised_pnl for m in self.matches if m.symbol == symbol), ZERO),
        )

    def positions(self, include_closed: bool = False) -> list[Position]:
        out = [self.position(s) for s in sorted(self._avg)]
        return out if include_closed else [p for p in out if p.qty]


@dataclass(frozen=True)
class FifoWhatIf:
    realised: Decimal
    long_term_qty: int
    short_term_qty: int
    turns_long_soon_qty: int  # short-term shares that turn long-term within `soon_days`


def fifo_what_if(ledger: Ledger, symbol: str, qty: int, price: Decimal, on: date,
                 soon_days: int = 30) -> FifoWhatIf:
    """What selling `qty` today would realise under FIFO, and its tax split. Read-only."""
    realised = ZERO
    lt = st = soon = 0
    left = qty
    for lot in ledger.open_lots(symbol):
        if left == 0:
            break
        take = min(lot.open_qty, left)
        realised += (price - lot.cost_per_share) * take
        days = (on - lot.opened_at).days
        if days > LONG_TERM_MIN_DAYS:
            lt += take
        else:
            st += take
            if days + soon_days > LONG_TERM_MIN_DAYS:
                soon += take
        left -= take
    return FifoWhatIf(realised, lt, st, soon)
