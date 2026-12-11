"""Behavioural analytics: how investors reacted, in volume and price, and to what.

Pure functions over daily bars and dated events; every output carries the numbers behind it so
an analyst can check the claim. Methods (deliberately simple and explainable):

volume spike     z = (volume - mean of the previous 20 days) / stdev of those days; a spike is
                 z >= SPIKE_Z. The day's close-to-close move is reported alongside.
volume regime    mean volume of the last 20 days / mean of the 120 days before them. >= 1.5
                 "elevated", <= 0.67 "subdued", else "normal".
event reaction   for an event dated D (if D is not a trading day, the next trading day):
                   pre-drift   close(D-6) -> close(D-1)    (did the price move before the news?)
                   day         close(D-1) -> close(D)
                   short       close(D-1) -> close(D+5)
                   volume x    mean volume D..D+2 / mean volume of the 20 days before D
                 Raw returns: no market benchmark is applied unless one is passed (then excess =
                 stock return - benchmark return over the same window).
sentiment        a finance word lexicon (positive / negative / uncertainty). score = (pos - neg) /
                 (pos + neg), in [-1, 1]; 0 when no lexicon word appears. Matched words returned.
surprise         (actual - expected) / |expected| x 100.

Not a prediction of future prices. Correlation between an event and a move is not causation; the
insight text says "coincided with", never "caused".
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.domain.technical import Bar, stdev

SPIKE_Z = 2.0
LOOKBACK = 20

POSITIVE = frozenset("""
beat beats exceeded exceed record strong stronger robust growth grew expand expanded expansion
improve improved improvement upgrade upgraded outperform outperformed gain gains profit profitable
surge surged rise rose higher increase increased accelerate accelerated momentum resilient healthy
win won order orders approval approved launch launched dividend bonus buyback raised raise
opportunity optimistic confident confidence milestone efficient margin-accretive tailwind tailwinds
""".split())
NEGATIVE = frozenset("""
miss missed misses weak weaker decline declined declining fall fell lower decrease decreased loss
losses downgrade downgraded underperform slowdown slowed slow pressure pressures headwind headwinds
default defaults delinquency npa impairment writeoff write-off fraud probe penalty fine litigation
resign resigned resignation cut cuts reduced reduce shortfall delay delayed disappoint disappointing
disappointed concern concerns risk risks stress stressed volatile volatility challenging
""".split())
UNCERTAIN = frozenset("""
uncertain uncertainty may might could possibly approximately anticipate expect expects depend
depends subject unclear unpredictable volatile tentative preliminary
""".split())
_WORD = re.compile(r"[a-z][a-z\-]+")


@dataclass(frozen=True)
class Sentiment:
    score: float  # -1..1
    label: str  # positive | negative | neutral | mixed
    positive: list[str]
    negative: list[str]
    uncertain: list[str]
    method: str = "lexicon"


def sentiment(text: str) -> Sentiment:
    words = _WORD.findall(text.lower())
    neg_ctx = {"not", "no", "never", "without"}
    pos, neg, unc = [], [], []
    for i, w in enumerate(words):
        flipped = i > 0 and words[i - 1] in neg_ctx
        if w in POSITIVE:
            (neg if flipped else pos).append(("not " if flipped else "") + w)
        elif w in NEGATIVE:
            (pos if flipped else neg).append(("not " if flipped else "") + w)
        if w in UNCERTAIN:
            unc.append(w)
    n = len(pos) + len(neg)
    score = 0.0 if n == 0 else (len(pos) - len(neg)) / n
    if n == 0:
        label = "neutral"
    elif pos and neg and abs(score) < 0.34:
        label = "mixed"
    else:
        label = "positive" if score > 0 else "negative" if score < 0 else "neutral"
    return Sentiment(round(score, 2), label, pos, neg, unc)


def surprise_pct(expected: Decimal | None, actual: Decimal | None) -> float | None:
    if expected is None or actual is None or expected == 0:
        return None
    return round(float((actual - expected) / abs(expected) * 100), 2)


@dataclass(frozen=True)
class Spike:
    day: date
    volume: int
    avg_volume: float
    z: float
    move_pct: float | None


def volume_spikes(bars: list[Bar], z_min: float = SPIKE_Z) -> list[Spike]:
    out = []
    for i in range(LOOKBACK, len(bars)):
        prev = [b.volume for b in bars[i - LOOKBACK:i]]
        m = sum(prev) / LOOKBACK
        sd = stdev([float(v) for v in prev])
        if not sd:
            continue
        z = (bars[i].volume - m) / sd
        if z >= z_min:
            mv = (bars[i].close / bars[i - 1].close - 1) * 100 if bars[i - 1].close else None
            out.append(Spike(bars[i].day, bars[i].volume, round(m), round(z, 2),
                             None if mv is None else round(mv, 2)))
    return out


@dataclass(frozen=True)
class Regime:
    recent_avg: float | None
    base_avg: float | None
    ratio: float | None
    label: str  # elevated | normal | subdued | unknown


def volume_regime(bars: list[Bar]) -> Regime:
    if len(bars) < LOOKBACK + 40:
        return Regime(None, None, None, "unknown")
    recent = [b.volume for b in bars[-LOOKBACK:]]
    base = [b.volume for b in bars[-(LOOKBACK + 120):-LOOKBACK]]
    ra, ba = sum(recent) / len(recent), sum(base) / len(base)
    ratio = ra / ba if ba else None
    label = ("unknown" if ratio is None else "elevated" if ratio >= 1.5
             else "subdued" if ratio <= 0.67 else "normal")
    return Regime(round(ra), round(ba), None if ratio is None else round(ratio, 2), label)


@dataclass(frozen=True)
class Event:
    id: int | None
    day: date
    kind: str
    title: str
    expected: Decimal | None = None
    actual: Decimal | None = None
    metric: str = ""
    text: str = ""


@dataclass(frozen=True)
class Reaction:
    event: Event
    trading_day: date
    pre_drift_pct: float | None
    day_pct: float | None
    short_pct: float | None  # D-1 -> D+5
    volume_ratio: float | None
    excess_short_pct: float | None  # vs benchmark, when one is given
    surprise_pct: float | None
    sentiment: Sentiment | None
    reading: str  # one plain sentence


def _idx_on_or_after(bars: list[Bar], d: date) -> int | None:
    for i, b in enumerate(bars):
        if b.day >= d:
            return i
    return None


def _ret(bars: list[Bar], a: int, b: int) -> float | None:
    if a < 0 or b >= len(bars) or a >= b or bars[a].close == 0:
        return None
    return (bars[b].close / bars[a].close - 1) * 100


def _bench_ret(bench: dict[date, float] | None, d0: date, d1: date) -> float | None:
    if not bench or d0 not in bench or d1 not in bench or not bench[d0]:
        return None
    return (bench[d1] / bench[d0] - 1) * 100


def reaction(bars: list[Bar], ev: Event, bench: dict[date, float] | None = None) -> Reaction | None:
    i = _idx_on_or_after(bars, ev.day)
    if i is None or i < 1:
        return None
    pre = _ret(bars, i - 6, i - 1)
    day = _ret(bars, i - 1, i)
    short = _ret(bars, i - 1, min(i + 5, len(bars) - 1)) if i + 1 < len(bars) else day
    prior = [b.volume for b in bars[max(0, i - LOOKBACK):i]]
    after = [b.volume for b in bars[i:i + 3]]
    vr = (sum(after) / len(after)) / (sum(prior) / len(prior)) if prior and after and sum(prior) \
        else None
    end = min(i + 5, len(bars) - 1)
    b_ret = _bench_ret(bench, bars[i - 1].day, bars[end].day)
    excess = short - b_ret if short is not None and b_ret is not None else None
    sp = surprise_pct(ev.expected, ev.actual)
    st = sentiment(f"{ev.title}. {ev.text}") if (ev.title or ev.text) else None
    return Reaction(ev, bars[i].day, _r(pre), _r(day), _r(short),
                    None if vr is None else round(vr, 2), _r(excess), sp, st,
                    _reading(ev, _r(day), _r(short), vr, sp, _r(pre)))


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def _reading(ev: Event, day, short, vr, sp, pre) -> str:
    parts = []
    if sp is not None:
        parts.append(f"{ev.metric or 'outcome'} came in {abs(sp):.1f}% "
                     f"{'above' if sp > 0 else 'below' if sp < 0 else 'in line with'} expectations")
    if day is not None:
        parts.append(f"the stock moved {day:+.1f}% on the day")
    if short is not None:
        parts.append(f"{short:+.1f}% over the following week")
    if vr is not None:
        parts.append(f"on {vr:.1f}x normal volume")
    s = (", ".join(parts) or "No price data around this date") + "."
    s = s[0].upper() + s[1:]
    if sp is not None and short is not None and (sp > 0) != (short > 0) and abs(short) >= 1:
        s += " The price reaction ran against the surprise: investors may have expected more " \
             "(or less), or other news dominated."
    if pre is not None and day is not None and abs(pre) >= 3 and abs(day) < abs(pre) / 2:
        s += f" Much of the move came before the event ({pre:+.1f}% in the prior week)."
    return s


@dataclass(frozen=True)
class KindSummary:
    kind: str
    count: int
    avg_day_pct: float | None
    avg_short_pct: float | None
    avg_volume_ratio: float | None
    up_share_pct: float | None  # share of events followed by a positive week


def summarise_by_kind(rs: list[Reaction]) -> list[KindSummary]:
    out = []
    for k in sorted({x.event.kind for x in rs}):
        xs = [x for x in rs if x.event.kind == k]

        def avg(vals):
            vals = [v for v in vals if v is not None]
            return round(sum(vals) / len(vals), 2) if vals else None

        shorts = [x.short_pct for x in xs if x.short_pct is not None]
        out.append(KindSummary(k, len(xs), avg(x.day_pct for x in xs),
                               avg(x.short_pct for x in xs), avg(x.volume_ratio for x in xs),
                               round(sum(1 for v in shorts if v > 0) / len(shorts) * 100, 1)
                               if shorts else None))
    return out


@dataclass
class Profile:
    symbol: str
    regime: Regime
    spikes: list[Spike]
    reactions: list[Reaction]
    by_kind: list[KindSummary]
    unexplained_spikes: list[Spike]  # spikes with no event within 2 trading days
    insights: list[str] = field(default_factory=list)


def profile(symbol: str, bars: list[Bar], events: list[Event],
            bench: dict[date, float] | None = None) -> Profile:
    rs = [x for x in (reaction(bars, e, bench) for e in sorted(events, key=lambda e: e.day)) if x]
    spikes = volume_spikes(bars)
    days = [b.day for b in bars]

    def near(d: date) -> bool:
        if d not in days:
            return False
        i = days.index(d)
        window = set(days[max(0, i - 2):i + 1])
        return any(x.trading_day in window for x in rs)

    unexplained = [s for s in spikes if not near(s.day)]
    p = Profile(symbol, volume_regime(bars), spikes, rs, summarise_by_kind(rs), unexplained)
    p.insights = insights(p)
    return p


def insights(p: Profile) -> list[str]:
    out = []
    g = p.regime
    if g.label in ("elevated", "subdued"):
        out.append(f"Trading activity is {g.label}: the last 20 sessions averaged "
                   f"{g.ratio:.2f}x the volume of the previous 120.")
    for k in p.by_kind:
        if k.count >= 2 and k.avg_short_pct is not None:
            out.append(f"Across {k.count} {k.kind} events, the stock moved {k.avg_short_pct:+.1f}%"
                       f" on average over the following week"
                       + (f" (up after {k.up_share_pct:.0f}% of them)" if k.up_share_pct is not None
                          else "")
                       + (f", on {k.avg_volume_ratio:.1f}x normal volume" if k.avg_volume_ratio
                          else "") + ".")
    div = [x for x in p.reactions if x.event.kind == "dividend" and x.day_pct is not None]
    if div:
        last = div[-1]
        out.append(f"Latest dividend announcement ({last.trading_day:%d %b %Y}) coincided with a "
                   f"{last.day_pct:+.1f}% move on the day.")
    against = [x for x in p.reactions if x.surprise_pct is not None and x.short_pct is not None
               and (x.surprise_pct > 0) != (x.short_pct > 0) and abs(x.short_pct) >= 1]
    if against:
        out.append(f"{len(against)} result(s) where the price reaction ran against the earnings "
                   "surprise: expectations may have been higher than the published estimate.")
    if p.unexplained_spikes:
        last = p.unexplained_spikes[-1]
        out.append(f"{len(p.unexplained_spikes)} volume spike(s) with no recorded event nearby; "
                   f"latest {last.day:%d %b %Y} ({last.z:.1f} standard deviations, "
                   f"{(last.move_pct or 0):+.1f}% price move). Check news for that date.")
    news = [x for x in p.reactions if x.sentiment and x.event.kind == "news"]
    if len(news) >= 2:
        pos = [x.day_pct for x in news if x.sentiment.score > 0 and x.day_pct is not None]
        neg = [x.day_pct for x in news if x.sentiment.score < 0 and x.day_pct is not None]
        if pos and neg:
            out.append(f"Positive-toned news days averaged {sum(pos) / len(pos):+.1f}%, "
                       f"negative-toned {sum(neg) / len(neg):+.1f}% (lexicon sentiment; "
                       f"{len(pos) + len(neg)} items).")
    return out


def correlation(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 3:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = math.sqrt(sum((x - ma) ** 2 for x in a))
    vb = math.sqrt(sum((y - mb) ** 2 for y in b))
    return None if not va or not vb else round(cov / (va * vb), 3)
