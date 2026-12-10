"""Mock broker for development and tests. Never touches the network."""

from __future__ import annotations

from decimal import Decimal

from app.broker.base import BrokerHolding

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
