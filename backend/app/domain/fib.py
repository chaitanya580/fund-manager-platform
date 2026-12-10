"""Fibonacci retracement levels (PRD §5). A charting convention, not a proven edge: rules built on
it must be back-tested and signed off before they're switched on.

Up-swing from low L to high H:
    retracement(r) = H - (H - L) * r      r in 0.236, 0.382, 0.5, 0.618, 0.786
    extension(r)   = L + (H - L) * r      r in 1.272, 1.618
(0.5 isn't a Fibonacci ratio but is conventionally included.)
"""

from __future__ import annotations

from decimal import Decimal

from app.domain.money import D

RETRACEMENTS = [D("0.236"), D("0.382"), D("0.5"), D("0.618"), D("0.786")]
EXTENSIONS = [D("1.272"), D("1.618")]


def retracement(low: Decimal, high: Decimal, r: Decimal) -> Decimal:
    return D(high) - (D(high) - D(low)) * D(r)


def extension(low: Decimal, high: Decimal, r: Decimal) -> Decimal:
    return D(low) + (D(high) - D(low)) * D(r)


def levels(low: Decimal, high: Decimal) -> dict[str, Decimal]:
    low, high = D(low), D(high)
    if not low < high:
        raise ValueError("swing low must be below swing high")
    out = {f"{r * 100:.1f}%": retracement(low, high, r) for r in RETRACEMENTS}
    out |= {f"{r * 100:.1f}% ext": extension(low, high, r) for r in EXTENSIONS}
    return out


def zone(close: Decimal, low: Decimal, high: Decimal, zone_from: Decimal = D("0.382"),
         zone_to: Decimal = D("0.618"), invalid: Decimal = D("0.786"),
         target: Decimal = D("1.272")) -> str:
    """Where a close sits: 'above_target', 'above_zone', 'buy_zone', 'below_zone' (between the zone
    and invalidation) or 'invalidated'."""
    close = D(close)
    if close >= extension(low, high, target):
        return "above_target"
    top, bottom = retracement(low, high, zone_from), retracement(low, high, zone_to)
    if close > top:
        return "above_zone"
    if close >= bottom:
        return "buy_zone"
    if close >= retracement(low, high, invalid):
        return "below_zone"
    return "invalidated"
