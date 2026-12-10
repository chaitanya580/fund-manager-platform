"""The PRD §2 sample portfolio: ₹3,50,000 with stocks A, B, C and ₹20,000 cash."""

from datetime import date
from decimal import Decimal

from app.domain.ledger import Ledger, LedgerTrade
from app.domain.valuation import value_portfolio

TRADES = [
    LedgerTrade("A-1", "A", "BUY", 50, Decimal("1000"), date(2026, 1, 15)),
    LedgerTrade("B-1", "B", "BUY", 200, Decimal("500"), date(2026, 2, 15)),
    LedgerTrade("C-1", "C", "BUY", 50, Decimal("1800"), date(2026, 3, 15)),
    LedgerTrade("A-2", "A", "BUY", 50, Decimal("1200"), date(2026, 4, 15)),
]
PRICES = {"A": Decimal("1320"), "B": Decimal("450"), "C": Decimal("2160")}
TARGETS = {"A": Decimal("35"), "B": Decimal("30"), "C": Decimal("30")}
CASH = Decimal("20000")


def sample_valuation(prices=PRICES):
    led = Ledger.from_trades(TRADES)
    return value_portfolio(led.positions(include_closed=True), prices, CASH, TARGETS,
                           Decimal("5"), Decimal("2"))
