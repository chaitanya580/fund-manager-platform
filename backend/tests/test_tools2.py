"""PRD §3.2 and §3.4–3.6 on the sample portfolio."""

from datetime import date
from decimal import Decimal as Dm

import pytest

from app.domain.ledger import Ledger, fifo_what_if
from app.domain.money import q2
from app.domain.tools import (ToolError, average_down, partial_sell, position_size, withdrawal)
from tests.sample import TRADES, sample_valuation


def test_withdrawal_follows_prd_order():
    """25,000: ₹2,500 free cash. Step 2 sells every overweight stock down to target: A 7 (₹9,240)
    and C 1 (₹2,160; C is ₹3,000 over target, which the PRD's §3.2 example leaves out).
    Rest ₹11,100 by P2, split by gainers' value and rounded up: A 5, C 3."""
    p = withdrawal(sample_valuation(), Dm("25000"), Dm("5"), "P2")
    assert {ln.symbol: ln.qty for ln in p.lines} == {"A": 12, "C": 4}
    assert p.cash_raised == Dm("24480")
    assert p.cash_after == Dm("19480") and p.total_value == Dm("325000")
    assert p.notes[:3] == ["Step 1: ₹2,500.00 from cash above the floor.",
                           "Step 2: ₹11,400.00 from overweight stocks.",
                           "Step 3: ₹13,080.00 by P2."]


def test_withdrawal_small_amount_uses_cash_only():
    p = withdrawal(sample_valuation(), Dm("2000"), Dm("5"))
    assert p.lines == [] and p.cash_after == Dm("18000")


def test_withdrawal_too_large_is_flagged_not_forced():
    p = withdrawal(sample_valuation(), Dm("400000"), Dm("5"), "P4")
    assert any(n.startswith("Short by") for n in p.notes)
    assert p.total_value == Dm("350000")  # nothing withdrawn in the preview
    with pytest.raises(ToolError):
        withdrawal(sample_valuation(), Dm("1000"), Dm("5"), "P1")


def test_average_down_prd_example():
    """B at ₹450, −10%: with a 0% floor the target gap binds at 33 shares, new average ₹492.92."""
    v = sample_valuation()
    p = average_down(v, "B", Dm("0"), Dm("40"), [Dm("-10"), Dm("-20")], 0, True)
    assert [(ln.symbol, ln.qty) for ln in p.lines] == [("B", 33)]
    assert "₹492.92" in p.notes[1] and "binding: target gap" in p.notes[0]
    # With the 5% floor, cash binds: 2,500 / 450 = 5 shares
    p = average_down(v, "B", Dm("5"), Dm("40"), [Dm("-10"), Dm("-20")], 0, True)
    assert p.lines[0].qty == 5 and "binding: cash above floor" in p.notes[0]


@pytest.mark.parametrize("kwargs, why", [
    ({"thesis_intact": False}, "thesis"),
    ({"adds_done": 1}, "next add needs -20"),
    ({"adds_done": 2}, "adds already used"),
    ({"below_trend": True}, "200-day"),
])
def test_average_down_guard_rails(kwargs, why):
    args = {"cash_floor_pct": Dm("0"), "max_weight_pct": Dm("40"), "tranches": [Dm("-10"), Dm("-20")],
            "adds_done": 0, "thesis_intact": True} | kwargs
    p = average_down(sample_valuation(), "B", **args)
    assert p.lines == [] and why in p.notes[0]


def test_partial_sell_prd_example():
    levels = [(Dm("20"), Dm("0.25")), (Dm("35"), Dm("0.25"))]
    p = partial_sell(sample_valuation(), levels)
    assert {ln.symbol: ln.qty for ln in p.lines} == {"A": 25, "C": 12}
    assert partial_sell(sample_valuation(), levels, taken={"A": 1, "C": 1}).lines == []
    assert [ln.symbol for ln in partial_sell(sample_valuation(), levels, symbol="A").lines] == ["A"]


def test_position_size_prd_example():
    """B at ₹450, stop ₹405, 1% risk: caps 33 / 77 / 5 → 5. Counting A's ₹9,240 sale → 26."""
    v = sample_valuation()
    p = position_size(v, "B", Dm("405"), Dm("1"), Dm("5"))
    assert p.lines[0].qty == 5
    assert p.notes[0] == ("Caps: target gap 33 sh, risk budget 77 sh, cash above floor 5 sh; "
                          "binding: cash above floor.")
    assert position_size(v, "B", Dm("405"), Dm("1"), Dm("5"), extra_cash=Dm("9240")).lines[0].qty == 26
    assert position_size(v, "B", Dm("405"), Dm("1"), Dm("0"), extra_cash=Dm("9240"),
                         avg_volume=400).lines[0].qty == 20  # 5% of 400
    with pytest.raises(ToolError):
        position_size(v, "B", Dm("460"), Dm("1"), Dm("5"))


def test_fifo_what_if_tax_split():
    led = Ledger.from_trades(TRADES)
    w = fifo_what_if(led, "A", 70, Dm("1320"), date(2027, 1, 10))
    # 50 from lot A-1 (bought 15 Jan 2026: 360 days, short-term, turns long in 6 days) + 20 from A-2
    assert (w.realised, w.long_term_qty, w.short_term_qty, w.turns_long_soon_qty) == (
        Dm("18400"), 0, 70, 50)
    w = fifo_what_if(led, "A", 20, Dm("1320"), date(2027, 2, 1))
    assert (w.long_term_qty, q2(w.realised)) == (20, Dm("6400.00"))
