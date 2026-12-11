"""Value series and returns rebuilt from the ledger (domain.performance), and proposal impact
(domain.impact). Expected numbers are worked by hand in the comments."""

from datetime import date
from decimal import Decimal as D

import pytest

from app.domain.impact import LineIn, proposal_impact
from app.domain.ledger import CorporateAction, Ledger, LedgerTrade
from app.domain.performance import CashMove, combine, daily_points, summarise
from tests.sample import TRADES, sample_valuation

D1, D2, D3 = date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)


def test_value_series_and_returns():
    trades = [LedgerTrade("t1", "A", "BUY", 10, D("100"), D1)]
    moves = [CashMove(D1, "deposit", D("2000")), CashMove(D3, "deposit", D("1000"))]
    closes = {"A": [(D1, D("100")), (D2, D("110")), (D3, D("99"))]}
    pts = daily_points(trades, moves, [], closes)
    # D1: cash 2000-1000 = 1000, equity 1000.  D2: equity 1100.  D3: 990 + cash 2000.
    assert [(p.value, p.equity, p.cash) for p in pts] == [
        (D("2000"), D("1000"), D("1000")), (D("2100"), D("1100"), D("1000")),
        (D("2990"), D("990"), D("2000"))]
    assert [p.flow for p in pts] == [D("0"), D("0"), D("1000")]
    sm = summarise(pts)
    # r2 = 2100/2000 - 1 = 5%; r3 = (2990-1000)/2100 - 1.  TWR = 1.05 * 1990/2100 - 1 = -0.5%
    assert sm.twr_pct.quantize(D("0.0001")) == D("-0.5000")
    assert sm.daily_change == D("-110")
    assert sm.daily_return_pct.quantize(D("0.0001")) == D("-5.2381")
    # Overall: (2990 - 3000 contributed) / 3000 = -0.3333%
    assert sm.overall_return_pct.quantize(D("0.0001")) == D("-0.3333")
    assert sm.change == D("-10")  # 2990 - 2000 - 1000 deposited in the window


def test_dividends_and_charges_are_return_not_contribution():
    trades = [LedgerTrade("t1", "A", "BUY", 10, D("100"), D1, D("5"))]
    moves = [CashMove(D1, "deposit", D("1005")), CashMove(D2, "dividend", D("50")),
             CashMove(D2, "charge", D("10"))]
    closes = {"A": [(D1, D("100")), (D2, D("100"))]}
    pts = daily_points(trades, moves, [], closes)
    assert pts[-1].contributions == D("1005")
    assert pts[-1].cash == D("40")  # 1005 - 1000 - 5 + 50 - 10
    assert pts[-1].flow == D("0")
    assert summarise(pts).daily_change == D("40")


def test_day_without_a_close_is_left_out_not_guessed():
    trades = [LedgerTrade("a", "A", "BUY", 1, D("100"), D1),
              LedgerTrade("b", "B", "BUY", 1, D("50"), D2)]
    closes = {"A": [(D1, D("100")), (D2, D("100")), (D3, D("100"))], "B": [(D3, D("60"))]}
    pts = daily_points(trades, [CashMove(D1, "deposit", D("150"))], [], closes)
    assert [p.day for p in pts] == [D1, D3]  # D2: B held, no close yet
    assert pts[-1].value == D("160")


def test_split_applies_from_ex_date():
    trades = [LedgerTrade("a", "A", "BUY", 10, D("100"), D1)]
    split = CorporateAction("CA1", "A", "split", D2, 2, 1)
    closes = {"A": [(D1, D("100")), (D2, D("55"))]}
    pts = daily_points(trades, [CashMove(D1, "deposit", D("1000"))], [split], closes)
    assert [p.equity for p in pts] == [D("1000"), D("1100")]  # 20 shares x 55


def test_combine_sums_common_days_only():
    a = daily_points([], [CashMove(D1, "deposit", D("100"))], [], {"X": [(D1, D(1)), (D2, D(1))]})
    b = daily_points([], [CashMove(D2, "deposit", D("50"))], [], {"X": [(D1, D(1)), (D2, D(1))]})
    c = combine([a, b])
    assert [(p.day, p.value) for p in c] == [(D2, D("150"))]
    assert summarise([]).end_value is None


def test_proposal_impact_weights_cash_and_risks():
    val = sample_valuation()  # A 100 @ 1320, B 200 @ 450, C 50 @ 2160, cash 20000; 350000
    led = Ledger.from_trades(TRADES)
    im = proposal_impact(val, led, [LineIn("A", "SELL", 10, D("1320")),
                                    LineIn("B", "BUY", 20, D("450"))],
                         max_stock_pct=D("25"), cash_floor_pct=D("5"), limit_band_pct=D("2"),
                         on=date(2026, 12, 20))
    assert (im.sells, im.buys) == (D("13200"), D("9000"))
    assert im.cash_after == D("24200") and im.total_after == D("350000")
    a, b = im.lines
    assert a.qty_after == 90 and a.weight_after.quantize(D("0.01")) == D("33.94")  # 118800/350000
    assert b.weight_after.quantize(D("0.01")) == D("28.29")  # 99000/350000
    # FIFO: the 10 come from the lot bought 2026-01-15: 339 days, short-term, long within 30.
    assert (a.short_term_qty, a.turns_long_soon_qty, a.fifo_realised) == (10, 10, D("3200"))
    codes = {r.code for r in im.risks}
    assert {"concentration", "short_term"} <= codes and "cash_floor" not in codes
    assert "Brokerage" in im.costs_note


@pytest.mark.parametrize("line,code,level", [
    (LineIn("C", "SELL", 60, D("2160")), "oversell", "critical"),
    (LineIn("A", "SELL", 1, D("1200")), "price_drift", "warning"),  # LTP 1320 is +10%
    (LineIn("B", "BUY", 50, D("450")), "cash", "critical"),  # 22500 > 20000 cash
])
def test_proposal_impact_flags(line, code, level):
    im = proposal_impact(sample_valuation(), Ledger.from_trades(TRADES), [line],
                         max_stock_pct=D("40"), cash_floor_pct=D("5"), limit_band_pct=D("2"),
                         on=date(2026, 12, 20))
    assert any(r.code == code and r.level == level for r in im.risks)


def test_buy_into_cash_floor_is_flagged():
    im = proposal_impact(sample_valuation(), Ledger.from_trades(TRADES),
                         [LineIn("B", "BUY", 30, D("450"))], max_stock_pct=D("40"),
                         cash_floor_pct=D("5"), limit_band_pct=D("2"), on=date(2026, 12, 20))
    assert im.cash_after == D("6500")  # 20000 - 13500; 1.86% of 350000
    assert any(r.code == "cash_floor" for r in im.risks)
