from datetime import date, timedelta
from decimal import Decimal as Dm

import pytest
from pydantic import ValidationError

from app.domain import fib
from app.domain.rules import BandRule, DrawdownRule, FibRule, GainRule, backtest, evaluate


def test_prd_fibonacci_table():
    """PRD §5: swing ₹1,000 -> ₹1,400."""
    lv = {k: v.normalize() for k, v in fib.levels(Dm("1000"), Dm("1400")).items()}
    assert lv == {"23.6%": Dm("1305.6"), "38.2%": Dm("1247.2"), "50.0%": Dm("1200"),
                  "61.8%": Dm("1152.8"), "78.6%": Dm("1085.6"),
                  "127.2% ext": Dm("1508.8"), "161.8% ext": Dm("1647.2")}


@pytest.mark.parametrize("close, z", [("1510", "above_target"), ("1300", "above_zone"),
                                      ("1247.2", "buy_zone"), ("1152.8", "buy_zone"),
                                      ("1100", "below_zone"), ("1085", "invalidated")])
def test_fib_zones(close, z):
    assert fib.zone(Dm(close), Dm("1000"), Dm("1400")) == z


H = {"A": {"qty": 100, "avg_price": Dm("1100")}, "B": {"qty": 200, "avg_price": Dm("500")}}
C = {"A": Dm("1320"), "B": Dm("450")}


def test_gain_drawdown_band():
    [s] = evaluate(GainRule(type="gain", threshold_pct=Dm("15")), H, C, [])
    assert (s.symbol, s.action) == ("A", "sell") and "+20.00%" in s.message
    assert evaluate(GainRule(type="gain", threshold_pct=Dm("25")), H, C, []) == []
    [d] = evaluate(DrawdownRule(type="drawdown", threshold_pct=Dm("-10")), H, C, [])
    assert (d.symbol, d.action) == ("B", "alert")
    assert evaluate(BandRule(type="band"), H, C, [])  == []
    assert evaluate(BandRule(type="band"), H, C, ["A", "B"])[0].action == "rebalance"


def test_fib_intents():
    base = {"type": "fib", "symbol": "A", "swing_low": "1000", "swing_high": "1400"}
    assert evaluate(FibRule(**base, intent="entry"), H, {"A": Dm("1200")}, [])[0].action == "buy"
    assert evaluate(FibRule(**base, intent="entry"), H, {"A": Dm("1300")}, []) == []
    assert evaluate(FibRule(**base, intent="profit"), H, {"A": Dm("1600")}, [])[0].action == "sell"
    assert evaluate(FibRule(**base, intent="risk_exit"), H, {"A": Dm("1050")}, [])[0].action == "sell"
    assert evaluate(FibRule(**base, intent="display"), H, {"A": Dm("1200")}, []) == []
    with pytest.raises(ValidationError):
        FibRule(**{**base, "swing_low": "1500"}, intent="entry")


def test_backtest_counts_hits_and_respects_cooldown():
    # Price rises 1%/day for 30 days, then falls 1%/day for 30 days.
    d0, c, rows = date(2026, 1, 1), Dm("100"), []
    for i in range(60):
        rows.append((d0 + timedelta(days=i), c))
        c = c * (Dm("1.01") if i < 30 else Dm("0.99"))
    r = backtest(GainRule(type="gain", threshold_pct=Dm("10"), cooldown_sessions=5),
                 {"A": rows}, horizon=10)
    days = [s["day"] for s in r["signals"]]
    assert days[0] == "2026-01-11"  # first close >= +10%
    assert all((date.fromisoformat(b) - date.fromisoformat(a)).days > 5 for a, b in zip(days, days[1:]))
    assert r["summary"]["signals"] == len(days) and r["summary"]["judged"] <= len(days)
    assert r["summary"]["baseline"]["A"]["max_drawdown_pct"].startswith("-")
