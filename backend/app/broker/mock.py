"""Mock broker for development and tests. Never touches the network."""

from __future__ import annotations

from decimal import Decimal

from app.broker.base import BrokerHolding
from app.domain.money import to_tick

# PRD §2 sample prices, so the demo portfolio reproduces the PRD's numbers exactly.
DEFAULT_PRICES = {"STOCKA": Decimal("1320"), "STOCKB": Decimal("450"), "STOCKC": Decimal("2160")}


class MockBroker:
    name = "mock"

    def __init__(self, prices: dict[str, Decimal] | None = None,
                 holdings: list[BrokerHolding] | None = None):
        self.prices = dict(DEFAULT_PRICES if prices is None else prices)
        self._holdings = holdings or []

    def ltp(self, symbols: list[str], exchange: str = "NSE") -> dict[str, Decimal]:
        return {s: self.prices[s] for s in symbols if s in self.prices}

    def holdings(self) -> list[BrokerHolding]:
        return list(self._holdings)

    def trades(self) -> list[dict]:
        return []

    def positions(self) -> list[dict]:
        return []

    def orders(self) -> list[dict]:
        return []

    def margins(self) -> dict | None:
        return None  # no funds data without a real account

    # Deliberately no place_order: the mock can never pretend to send a live order.

    def daily_candles(self, symbol: str, start, end, exchange: str = "NSE"):
        """A repeatable random walk ending at today's mock price: sample data for back-tests in
        development only. Clearly labelled 'sample' wherever stored."""
        import random
        from datetime import timedelta

        if symbol not in self.prices:
            return []
        rnd = random.Random(symbol)
        days = []
        d = end
        while d >= start:
            if d.weekday() < 5:
                days.append(d)
            d -= timedelta(days=1)
        price = self.prices[symbol]
        out = []
        for d in days:  # newest first, walking back in time
            move = Decimal(str(round(rnd.gauss(0, 0.014), 5)))
            close = to_tick(price)
            hi = to_tick(close * (1 + abs(move) / 2))
            lo = to_tick(close * (1 - abs(move) / 2))
            out.append((d, close, hi, lo, close, rnd.randint(80_000, 160_000)))
            price = price / (1 + move)
        return sorted(out)
