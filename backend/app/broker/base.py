"""Broker adapter interface (PRD §6). The rest of the app never imports a broker SDK directly."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class BrokerHolding:
    symbol: str
    exchange: str
    isin: str
    quantity: int
    t1_quantity: int
    used_quantity: int
    collateral_quantity: int
    average_price: Decimal
    last_price: Decimal

    @property
    def total_quantity(self) -> int:
        """quantity + t1 (bought, not yet settled) — PRD §2, or weights are wrong after a buy."""
        return self.quantity + self.t1_quantity

    @property
    def free_quantity(self) -> int:
        """Sellable now: excludes T1, used and pledged shares. [Assumption] collateral_quantity is
        part of quantity; confirm against a real account."""
        return max(self.quantity - self.used_quantity - self.collateral_quantity, 0)


class BrokerError(RuntimeError):
    pass


class OrderUnknown(BrokerError):
    """The order request may or may not have reached the exchange (timeout, network error)."""


class TokenExpired(BrokerError):
    """Kite answered 403 TokenException: the user must log in again (PRD §9.4)."""


class Broker(Protocol):
    name: str

    def ltp(self, symbols: list[str], exchange: str = "NSE") -> dict[str, Decimal]: ...

    def holdings(self) -> list[BrokerHolding]: ...
