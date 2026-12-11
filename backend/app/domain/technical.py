"""Technical indicators from daily candles. Pure functions; no I/O.

Prices arrive as Decimal; indicator maths (ratios, averages, volatility) is statistics rather than
money, so it runs in float and results are rounded for display. Nothing here is advice: every
figure is descriptive of past prices.

Definitions (standard; parameters fixed here so results are reproducible):
    SMA(n)        mean of the last n closes
    EMA(n)        alpha = 2/(n+1), seeded with the SMA of the first n closes
    RSI(14)       Wilder's smoothing of average gain / average loss
    MACD          EMA12 - EMA26; signal = EMA9 of MACD; histogram = MACD - signal
    volatility    stdev of daily log returns over 20 days x sqrt(252), in %
    drawdown      largest peak-to-trough fall in closes, in %
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class Bar:
    day: date
    open: float
    high: float
    low: float
    close: float
    volume: int


def bars_from(rows) -> list[Bar]:
    """rows: iterables of (day, open, high, low, close, volume) or Candle-like objects."""
    out = []
    for r in rows:
        if hasattr(r, "day"):
            out.append(Bar(r.day, float(r.open), float(r.high), float(r.low), float(r.close),
                           int(r.volume)))
        else:
            d, o, h, lo, c, v = r
            out.append(Bar(d, float(o), float(h), float(lo), float(c), int(v)))
    return sorted(out, key=lambda b: b.day)


def sma(xs: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    run = 0.0
    for i, x in enumerate(xs):
        run += x
        if i >= n:
            run -= xs[i - n]
        out.append(run / n if i >= n - 1 else None)
    return out


def ema(xs: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(xs)
    if len(xs) < n:
        return out
    a = 2 / (n + 1)
    e = sum(xs[:n]) / n
    out[n - 1] = e
    for i in range(n, len(xs)):
        e = a * xs[i] + (1 - a) * e
        out[i] = e
    return out


def rsi(xs: list[float], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(xs)
    if len(xs) <= n:
        return out
    gains = [max(xs[i] - xs[i - 1], 0) for i in range(1, len(xs))]
    losses = [max(xs[i - 1] - xs[i], 0) for i in range(1, len(xs))]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n

    def val(g, lo):
        return 100.0 if lo == 0 else 100 - 100 / (1 + g / lo)

    out[n] = val(ag, al)
    for i in range(n + 1, len(xs)):
        ag = (ag * (n - 1) + gains[i - 1]) / n
        al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = val(ag, al)
    return out


def macd(xs: list[float]) -> tuple[list[float | None], list[float | None], list[float | None]]:
    e12, e26 = ema(xs, 12), ema(xs, 26)
    line = [a - b if a is not None and b is not None else None for a, b in zip(e12, e26)]
    start = next((i for i, x in enumerate(line) if x is not None), None)
    signal: list[float | None] = [None] * len(xs)
    if start is not None:
        sig = ema([x for x in line[start:]], 9)  # type: ignore[misc]
        signal[start:] = sig
    hist = [a - b if a is not None and b is not None else None for a, b in zip(line, signal)]
    return line, signal, hist


def log_returns(xs: list[float]) -> list[float]:
    return [math.log(xs[i] / xs[i - 1]) for i in range(1, len(xs)) if xs[i - 1] > 0 and xs[i] > 0]


def stdev(xs: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def volatility_pct(xs: list[float], n: int = 20) -> float | None:
    sd = stdev(log_returns(xs[-(n + 1):]))
    return None if sd is None else sd * math.sqrt(252) * 100


def max_drawdown_pct(xs: list[float]) -> float | None:
    if not xs:
        return None
    peak, worst = xs[0], 0.0
    for x in xs:
        peak = max(peak, x)
        if peak > 0:
            worst = min(worst, x / peak - 1)
    return worst * 100


def return_since(bars: list[Bar], days: int) -> float | None:
    """% change from the last close on or before (latest day - days) to the latest close."""
    if not bars:
        return None
    cutoff = bars[-1].day - timedelta(days=days)
    base = next((b for b in reversed(bars) if b.day <= cutoff), None)
    if base is None or base.close == 0:
        return None
    return (bars[-1].close / base.close - 1) * 100


def r(x: float | None, nd: int = 2) -> float | None:
    return None if x is None else round(x, nd)


@dataclass(frozen=True)
class Technicals:
    as_of: date
    close: float
    sma20: float | None
    sma50: float | None
    sma200: float | None
    ema20: float | None
    rsi14: float | None
    macd: float | None
    macd_signal: float | None
    macd_hist: float | None
    volatility_20d_pct: float | None
    max_drawdown_1y_pct: float | None
    high_52w: float
    low_52w: float
    from_52w_high_pct: float
    returns_pct: dict[str, float | None]
    avg_volume_20d: float | None
    signals: list[str]  # plain-language, descriptive observations


def technicals(bars: list[Bar]) -> Technicals | None:
    if len(bars) < 2:
        return None
    closes = [b.close for b in bars]
    last = bars[-1]
    year = [b for b in bars if b.day > last.day - timedelta(days=365)]
    s20, s50, s200 = sma(closes, 20)[-1], sma(closes, 50)[-1], sma(closes, 200)[-1]
    rs = rsi(closes)[-1]
    m, sg, h = (x[-1] for x in macd(closes))
    hi, lo = max(b.high for b in year), min(b.low for b in year)
    vols = [b.volume for b in bars[-20:]]
    sig: list[str] = []
    if s50 is not None and s200 is not None:
        sig.append(f"50-day average is {'above' if s50 > s200 else 'below'} the 200-day average"
                   f" ({'uptrend' if s50 > s200 else 'downtrend'} by this measure).")
    if s20 is not None:
        sig.append(f"Price is {abs(last.close / s20 - 1) * 100:.1f}% "
                   f"{'above' if last.close >= s20 else 'below'} its 20-day average.")
    if rs is not None:
        if rs >= 70:
            sig.append(f"RSI {rs:.0f}: overbought territory (≥ 70).")
        elif rs <= 30:
            sig.append(f"RSI {rs:.0f}: oversold territory (≤ 30).")
    if m is not None and sg is not None:
        sig.append(f"MACD is {'above' if m > sg else 'below'} its signal line.")
    return Technicals(
        last.day, last.close, r(s20), r(s50), r(s200), r(ema(closes, 20)[-1]), r(rs), r(m, 3),
        r(sg, 3), r(h, 3), r(volatility_pct(closes)), r(max_drawdown_pct([b.close for b in year])),
        hi, lo, round((last.close / hi - 1) * 100, 2) if hi else 0.0,
        {k: r(return_since(bars, d)) for k, d in
         (("1m", 30), ("3m", 91), ("6m", 182), ("1y", 365))},
        round(sum(vols) / len(vols), 0) if vols else None, sig)


def dec(x: float | None) -> Decimal | None:
    return None if x is None else Decimal(str(x))
