"""Buy/sell by percentage for one or many holdings (domain.tools.percent_trade)."""

from decimal import Decimal as D

import pytest

from app.domain.tools import PercentLeg, ToolError, percent_trade
from tests.sample import sample_valuation

FLOOR = D("5")


def test_sell_percent_of_several_holdings():
    # A 100 @1320, C 50 @2160: sell 25% of each -> 25 A and 12 C (12.5 rounds down)
    p = percent_trade(sample_valuation(), [PercentLeg("A", "SELL", D("25")),
                                           PercentLeg("C", "SELL", D("25"))], FLOOR)
    assert [(ln.symbol, ln.side, ln.qty) for ln in p.lines] == [("A", "SELL", 25), ("C", "SELL", 12)]
    assert p.cash_after == D("20000") + 25 * D("1320") + 12 * D("2160")
    assert p.lines[0].expected_realised == 25 * (D("1320") - D("1100"))


def test_buy_percent_of_portfolio_capped_by_cash_floor():
    # 2% of 350000 = 7000 -> 15 B @450. Floor 17500 leaves 2500 of 20000 -> 5 shares only
    p = percent_trade(sample_valuation(), [PercentLeg("B", "BUY", D("2"), "portfolio")], FLOOR)
    assert [(ln.symbol, ln.qty) for ln in p.lines] == [("B", 5)]
    assert any("cut from 15 to 5" in n for n in p.notes)
    # With a sale funding it, the full 15 fit
    p = percent_trade(sample_valuation(), [PercentLeg("A", "SELL", D("10")),
                                           PercentLeg("B", "BUY", D("2"), "portfolio")], FLOOR)
    assert [(ln.symbol, ln.qty) for ln in p.lines] == [("A", 10), ("B", 15)]


@pytest.mark.parametrize("legs,msg", [
    ([PercentLeg("Z", "SELL", D("10"))], "not held"),
    ([PercentLeg("A", "SELL", D("10")), PercentLeg("A", "BUY", D("5"))], "same stock"),
    ([PercentLeg("A", "SELL", D("120"))], "at most 100"),
])
def test_refusals(legs, msg):
    with pytest.raises(ToolError, match=msg):
        percent_trade(sample_valuation(), legs, FLOOR)


def test_percent_trade_api_creates_proposal(fm):
    body = {"kind": "percent_trade", "legs": [{"symbol": "STOCKA", "side": "SELL", "pct": "10"}]}
    r = fm.post("/api/portfolios/1/tools", json=body)
    assert r.status_code == 200, r.text
    assert [(ln["symbol"], ln["qty"]) for ln in r.json()["preview"]["lines"]] == [("STOCKA", 10)]
    r = fm.post("/api/portfolios/1/proposals", json={"params": body, "rationale": "trim"})
    assert r.status_code == 201
    assert fm.get(f"/api/proposals/{r.json()['id']}").json()["kind_label"] == "Buy/sell by %"
