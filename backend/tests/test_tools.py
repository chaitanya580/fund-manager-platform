"""Golden tests: every number below is from the PRD worked examples (§2, §3)."""

from decimal import Decimal as Dm

import pytest

from app.domain.money import q2
from app.domain.tools import ToolError, profit_booking, rebalance
from tests.sample import sample_valuation


def test_prd_holdings_table():
    v = sample_valuation()
    assert v.total_value == Dm("350000")
    assert (v.equity_invested, v.unrealised, q2(v.unrealised_pct)) == (
        Dm("300000"), Dm("30000"), Dm("10.00"))
    got = {r.symbol: (r.market_value, r.unrealised, q2(r.weight), q2(r.deviation))
           for r in [*v.rows, v.cash]}
    assert got == {
        "A": (Dm("132000"), Dm("22000"), Dm("37.71"), Dm("2.71")),
        "B": (Dm("90000"), Dm("-10000"), Dm("25.71"), Dm("-4.29")),
        "C": (Dm("108000"), Dm("18000"), Dm("30.86"), Dm("0.86")),
        "CASH": (Dm("20000"), Dm("0"), Dm("5.71"), Dm("0.71")),
    }
    assert [r.symbol for r in v.rows if r.outside_band] == ["A", "B"]


@pytest.mark.parametrize("method, amount, qty, cash, realised", [
    ("P1", "10000", {"A": 25, "C": 12}, "58920", "9820"),
    ("P2", "10000", {"A": 4, "C": 2}, "9600", "1600"),
    ("P3", None, {"A": 16, "C": 8}, "38400", "6400"),
    ("P4", "10000", {"A": 3, "B": 6, "C": 1}, "8820", "720"),
])
def test_prd_profit_booking_table(method, amount, qty, cash, realised):
    p = profit_booking(sample_valuation(), method, Dm(amount) if amount else None)
    assert {ln.symbol: ln.qty for ln in p.lines} == qty
    assert all(ln.side == "SELL" for ln in p.lines)
    assert (p.cash_raised, p.realised) == (Dm(cash), Dm(realised))


def test_profit_booking_respects_locks_and_free_qty():
    p = profit_booking(sample_valuation(), "P1", Dm("10000"), locked={"C"}, free_qty={"A": 10})
    assert {ln.symbol: ln.qty for ln in p.lines} == {"A": 10}


def test_profit_booking_needs_amount():
    with pytest.raises(ToolError):
        profit_booking(sample_valuation(), "P1", None)


def test_rebalance_respects_cash_floor():
    """PRD §3.3 sells 7 A then buys 33 B, ending at 4.11% cash, under its own 5% floor.
    With the floor enforced: budget = 20,000 + 9,240 - 17,500 = 11,740 -> 26 B (₹11,700)."""
    p = rebalance(sample_valuation(), cash_floor_pct=Dm("5"))
    assert [(ln.symbol, ln.side, ln.qty, ln.value) for ln in p.lines] == [
        ("A", "SELL", 7, Dm("9240")), ("B", "BUY", 26, Dm("11700"))]
    assert p.cash_after == Dm("17540") and q2(p.post_weights["CASH"]) == Dm("5.01")
    assert "cut from 33 to 26" in p.notes[0]


def test_rebalance_with_zero_floor_matches_prd_quantities():
    p = rebalance(sample_valuation(), cash_floor_pct=Dm("0"))
    assert [(ln.symbol, ln.qty) for ln in p.lines] == [("A", 7), ("B", 33)]
    assert p.cash_after == Dm("14390") and q2(p.post_weights["CASH"]) == Dm("4.11")


def test_rebalance_min_ticket_skips_small_trades():
    # ₹10,000 minimum: the A sale (₹9,240) is skipped, so B could only buy 5 (₹2,250): also skipped.
    p = rebalance(sample_valuation(), cash_floor_pct=Dm("5"), min_ticket=Dm("10000"))
    assert p.lines == []
    p = rebalance(sample_valuation(), cash_floor_pct=Dm("5"), min_ticket=Dm("9000"))
    assert [(ln.symbol, ln.qty) for ln in p.lines] == [("A", 7), ("B", 26)]


def test_missing_price_is_flagged_not_guessed():
    from tests.sample import PRICES
    v = sample_valuation({k: v for k, v in PRICES.items() if k != "C"})
    assert v.missing_prices == ["C"] and v.row("C").market_value == Dm("90000")
