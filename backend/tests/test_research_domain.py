"""Behavioural, technical, fundamental and transcript analytics: hand-checked numbers."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.domain.behaviour import (Event, profile, reaction, sentiment, surprise_pct,
                                  volume_regime, volume_spikes)
from app.domain.fundamentals import Period, ratios
from app.domain.technical import Bar, ema, max_drawdown_pct, rsi, sma, technicals
from app.domain.transcripts import Promise, analyse, deadline, judge, track


def days(n, start=date(2026, 1, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def flat_bars(n, close=100.0, vol=1000, wiggle=True):
    # alternate volume 900/1100 so stdev is defined (=100.25...)
    return [Bar(d, close, close, close, close, (vol - 100 if i % 2 else vol + 100) if wiggle else vol)
            for i, d in enumerate(days(n))]


# ---------------------------------------------------------------- technical
def test_sma_ema_rsi_basics():
    xs = [1.0, 2, 3, 4, 5]
    assert sma(xs, 3) == [None, None, 2.0, 3.0, 4.0]
    e = ema(xs, 3)  # seed 2.0, then 0.5*4+0.5*2=3, 0.5*5+0.5*3=4
    assert e == [None, None, 2.0, 3.0, 4.0]
    assert rsi([float(i) for i in range(20)])[-1] == 100.0  # only gains
    assert rsi([float(20 - i) for i in range(20)])[-1] == 0.0
    assert max_drawdown_pct([100, 120, 90, 130]) == pytest.approx(-25.0)


def test_technicals_signals_and_returns():
    bars = [Bar(d, 100 + i, 101 + i, 99 + i, 100 + i, 1000) for i, d in enumerate(days(260))]
    t = technicals(bars)
    assert t.close == 359 and t.sma50 > t.sma200
    assert any("uptrend" in s for s in t.signals) and any("overbought" in s for s in t.signals)
    assert t.returns_pct["1m"] > 0 and t.high_52w == 360 and t.from_52w_high_pct < 0


# ---------------------------------------------------------------- behaviour
def test_sentiment_lexicon_with_negation():
    s = sentiment("Record profit and strong growth, but margin pressure.")
    assert s.positive == ["record", "profit", "strong", "growth"] and s.negative == ["pressure"]
    assert s.score == 0.6 and s.label == "positive"
    assert sentiment("Results were not strong.").negative == ["not strong"]
    assert sentiment("The board met today.").label == "neutral"


def test_surprise():
    assert surprise_pct(D("10"), D("11")) == 10.0
    assert surprise_pct(D("-10"), D("-5")) == 50.0
    assert surprise_pct(None, D("1")) is None


def test_volume_spike_and_regime():
    bars = flat_bars(60)
    bars[40] = Bar(bars[40].day, 100, 106, 100, 105, 5000)
    sp = volume_spikes(bars)
    assert [s.day for s in sp] == [bars[40].day] and sp[0].move_pct == 5.0 and sp[0].z > 30
    assert volume_regime(bars).label == "normal"
    hot = flat_bars(200)
    hot[-20:] = [Bar(b.day, 100, 100, 100, 100, 3000) for b in hot[-20:]]
    assert volume_regime(hot).label == "elevated" and volume_regime(hot).ratio == 3.0


def test_event_reaction_windows():
    ds = days(40)
    closes = [100.0] * 20 + [110.0] + [121.0] * 19  # event day index 20 (+10%), D+5 = 121
    vols = [1000] * 20 + [3000, 3000, 3000] + [1000] * 17
    bars = [Bar(d, c, c, c, c, v) for d, c, v in zip(ds, closes, vols)]
    ev = Event(1, ds[20], "results", "Profit beat estimates", D("10"), D("12"), "eps")
    r = reaction(bars, ev)
    assert r.trading_day == ds[20] and r.day_pct == 10.0 and r.short_pct == 21.0
    assert r.pre_drift_pct == 0.0 and r.volume_ratio == 3.0 and r.surprise_pct == 20.0
    assert "20.0% above expectations" in r.reading and "+10.0% on the day" in r.reading
    # weekend event maps to the next trading day
    sat = ds[20] - timedelta(days=(ds[20].weekday() + 2) % 7 or 7)
    assert reaction(bars, Event(2, sat, "news", "x")).trading_day >= sat
    # benchmark excess
    bench = {d: 100.0 for d in ds}
    bench[ds[25]] = 110.0
    assert reaction(bars, ev, bench).excess_short_pct == 11.0


def test_profile_flags_reaction_against_surprise_and_unexplained_spike():
    ds = days(80)
    closes = [100.0] * 30 + [95.0] * 50
    vols = [1000 + (i % 2) * 200 for i in range(80)]
    vols[60] = 9000
    bars = [Bar(d, c, c, c, c, v) for d, c, v in zip(ds, closes, vols)]
    p = profile("X", bars, [Event(1, ds[30], "results", "Beat", D("10"), D("11"), "eps")])
    assert any("ran against" in s for s in p.insights)
    assert [s.day for s in p.unexplained_spikes] == [ds[60]]
    assert any("no recorded event" in s for s in p.insights)


# ---------------------------------------------------------------- fundamentals
def test_ratios_ttm_from_quarters():
    qs = [Period(date(2026, m, 30 if m in (6, 9) else 31), "Q", f"Q{i}", revenue=D(100),
                 ebitda=D(25), net_profit=D(10), eps=D(5))
          for i, m in enumerate((3, 6, 9, 12), start=1)]
    qs[0] = Period(date(2026, 3, 31), "Q", "Q1", revenue=D(100), ebitda=D(25), net_profit=D(10),
                   eps=D(5), equity=D(400), debt=D(200))
    fy = [Period(date(2025, 3, 31), "FY", "FY25", revenue=D(300), net_profit=D(30),
                 dividend_per_share=D(4)),
          Period(date(2026, 3, 31), "FY", "FY26", revenue=D(360), net_profit=D(36),
                 dividend_per_share=D(5))]
    r = ratios(qs + fy, price=D(200), shares=20_000_000)
    assert r.basis.startswith("TTM")
    assert r.pe == D("10.00")  # 200 / 20
    assert r.market_cap_cr == D("400.00") and r.pb == D("1.00")
    assert r.roe_pct == D("10.00") and r.debt_equity == D("0.50")
    assert r.ebitda_margin_pct == D("25.00") and r.net_margin_pct == D("10.00")
    assert r.revenue_growth_pct == D("20.00") and r.dividend_yield_pct == D("2.50")
    assert r.missing == []


def test_ratios_missing_inputs():
    r = ratios([Period(date(2026, 3, 31), "FY", revenue=D(10), eps=D(-1))], None, None)
    assert r.pe is None and {"price", "shares outstanding", "equity"} <= set(r.missing)
    assert ratios([], D(1), 1).missing == ["financials"]


# ---------------------------------------------------------------- transcripts
CALL = date(2026, 11, 10)


@pytest.mark.parametrize("text,due", [
    ("We will double capacity in two years.", date(2028, 11, 10)),
    ("Margin should reach 20% by FY28.", date(2028, 3, 31)),
    ("We target 500 stores by March 2027.", date(2027, 3, 31)),
    ("Debt to be cut by 2029.", date(2029, 12, 31)),
    ("Launch expected next quarter.", date(2027, 2, 28)),
    ("We aim for this within 18 months.", date(2028, 5, 31)),
])
def test_deadlines(text, due):
    assert deadline(text, CALL)[0] == due


def test_commitment_extraction():
    st = analyse("Revenue grew 12%. We plan to double our capacity in two years. "
                 "We expect EBITDA margin to reach 22% by FY28. Thank you.", CALL)
    c = [x for x in st if x.is_commitment]
    assert [(x.metric, x.target, x.unit, x.confidence) for x in c] == [
        ("capacity", D(2), "x", "high"), ("ebitda margin", D(22), "%", "high")]
    assert not st[0].is_commitment  # past tense, no forward cue


def test_tracking_overdue_revised_and_credibility():
    ps = [
        Promise(1, "X", "double capacity", "capacity", D(2), "x", date(2024, 5, 1), date(2026, 5, 1), "open", "Q4 FY24"),
        Promise(2, "X", "1.5x capacity", "capacity", D("1.5"), "x", date(2025, 5, 1), date(2027, 5, 1), "open", "Q4 FY25"),
        Promise(3, "X", "margin 20%", "margin", D(20), "%", date(2024, 5, 1), date(2025, 3, 31), "achieved"),
        Promise(4, "X", "500 stores", "stores", D(500), "stores", date(2024, 5, 1), date(2025, 3, 31), "missed"),
        Promise(5, "X", "debt", "debt", None, "", date(2024, 5, 1), date(2026, 3, 31), "partly"),
    ]
    sc = track(ps, date(2026, 12, 1))
    kinds = {(f.kind, f.commitment_id) for f in sc.flags}
    assert ("overdue", 1) in kinds and ("revised", 1) in kinds
    assert "from 2x by May 2026" in next(f.message for f in sc.flags if f.kind == "revised")
    assert sc.judged == 3 and sc.credibility_pct == 50.0


def test_judge():
    assert judge(D(100), D(100)) == "achieved"
    assert judge(D(100), D(85)) == "partly"
    assert judge(D(100), D(50)) == "missed"
    assert judge(D(5), D(4), higher_is_better=False) == "achieved"  # e.g. GNPA 4% vs target 5%
    assert judge(None, D(1)) is None
