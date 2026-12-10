"""Money helpers. All money is Decimal (NUMERIC(20,4) in the database), never float (PRD §1)."""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

ZERO = Decimal("0")
HUNDRED = Decimal("100")


def D(value: Decimal | int | str) -> Decimal:
    """Convert to Decimal, refusing floats so rounding error can't enter the ledger."""
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError(f"{type(value).__name__} is not allowed for money; pass str or Decimal")
    return value if isinstance(value, Decimal) else Decimal(value)


def q4(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def floor_int(value: Decimal) -> int:
    """Whole shares: always round down so we never propose more than the rule allows."""
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def pct(part: Decimal, whole: Decimal) -> Decimal:
    return ZERO if whole == ZERO else part / whole * HUNDRED


def ceil_int(value: Decimal) -> int:
    """Whole shares rounded up: only where an amount must actually be covered (withdrawals)."""
    return int(value.to_integral_value(rounding=ROUND_CEILING))


TICK = Decimal("0.05")  # NSE equity tick size (most stocks)


def to_tick(value: Decimal, rounding=ROUND_HALF_UP, tick: Decimal = TICK) -> Decimal:
    """Round to a multiple of the tick. (Decimal.quantize(0.05) only rounds to 2 dp.)"""
    return (value / tick).to_integral_value(rounding=rounding) * tick
