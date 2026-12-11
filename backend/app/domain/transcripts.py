"""Conference-call transcripts: forward-looking statements, management commitments, and whether
they were kept. Rule-based and explainable; every extraction is a CANDIDATE an analyst confirms.

Extraction
    sentence     split on . ! ? followed by a space and a capital/digit (keeps "Rs. 5" intact
                 mostly; good enough for review)
    forward      the sentence has a forward cue (will, expect, target, guidance, plan, aim, by
                 FY27, over the next two years, ...)
    commitment   forward AND names a quantity (number with a unit, or double/triple/halve)
    metric       first topic word found (capacity, revenue, margin, branches, AUM, debt, ...)
    deadline     "by FY27" -> 31 Mar 2027; "by March 2028" -> 31 Mar 2028; "by 2028" -> 31 Dec 2028;
                 "in/within/over the next N years" -> call date + N years; "next quarter" ->
                 + 3 months; "this year/fiscal" -> end of the current financial year
    confidence   high: metric + target + deadline; medium: two of them; low: otherwise

Tracking
    overdue      open past its deadline (needs a verdict)
    revised      a later call states a different target or a later deadline for the same metric
                 while the earlier promise is still open: flagged as an inconsistency
    credibility  (achieved + 0.5 x partly) / judged, judged = achieved + partly + missed
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.domain.behaviour import sentiment

FORWARD = re.compile(
    r"\b(will|shall|expect(s|ed)?|target(s|ing)?|guid(e|ance)|plan(s|ning)?|aim(s|ing)?|intend(s)?|"
    r"anticipate(s)?|going forward|outlook|aspire|commit(ted)?|on track|by (fy|march|december|"
    r"the end)|over the next|in the next|within (the next )?\w+ (years?|quarters?|months?)|"
    r"next (year|quarter|fiscal))\b", re.I)
NUMBER = re.compile(
    r"(?P<num>\d+(?:,\d{2,3})*(?:\.\d+)?)\s*(?:(?:new|more|additional|service|retail|own)\s+)?(?P<unit>%|per ?cent|percent|bps|basis points|crore|cr\b|"
    r"lakh|mw|gw|mtpa|tonnes|x\b|times|stores|branches|outlets|centres|centers|plants|units|customers|bn|billion|"
    r"million)", re.I)
MULT = {"double": Decimal(2), "doubling": Decimal(2), "triple": Decimal(3), "tripling": Decimal(3),
        "halve": Decimal("0.5"), "halving": Decimal("0.5")}
TOPICS = [
    ("capacity", r"capacit"), ("revenue", r"revenue|top ?line|sales|turnover"),
    ("ebitda margin", r"ebitda margin"), ("margin", r"margin"), ("ebitda", r"ebitda"),
    ("profit", r"profit|pat\b|bottom ?line|earnings"), ("aum", r"\baum\b|assets under management"),
    ("loan book", r"loan book|loan portfolio|disbursement"), ("gnpa", r"gnpa|gross npa|npa"),
    ("debt", r"\bdebt\b|borrowing|leverage"), ("branches", r"branch|centre|center"), ("stores", r"store|outlet"),
    ("market share", r"market share"), ("capex", r"capex|capital expenditure"),
    ("order book", r"order book|order inflow"), ("exports", r"export"),
    ("cost", r"\bcost"), ("dividend", r"dividend|payout"), ("volume", r"volume"),
    ("customers", r"customer|client"), ("roe", r"\broe\b|return on equity"),
]
UNIT_ALIASES = {"percent": "%", "percent.": "%", "cr": "crore",
                "times": "x", "basispoints": "bps", "bn": "billion"}
WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a": 1, "an": 1}
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    return [s.strip() for s in _SPLIT.split(text) if len(s.strip()) > 3]


def fy_end(year: int) -> date:
    return date(year, 3, 31)


def current_fy_end(on: date) -> date:
    return fy_end(on.year + 1 if on.month >= 4 else on.year)


def add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + n, day=28)


def month_end(y: int, m: int) -> date:
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return nxt - timedelta(days=1)


def deadline(s: str, call_date: date) -> tuple[date | None, str]:
    t = s.lower()
    m = re.search(r"\bby (?:the end of )?fy ?'?(\d{2,4})\b", t) or re.search(r"\bin fy ?'?(\d{2,4})\b", t)
    if m:
        y = int(m.group(1))
        y = y + 2000 if y < 100 else y
        return fy_end(y), m.group(0)
    m = re.search(r"\bby (?:the end of )?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* "
                  r"(\d{4})\b", t)
    if m:
        return month_end(int(m.group(2)), MONTHS[m.group(1)]), m.group(0)
    m = re.search(r"\bby (?:the end of )?(?:calendar )?(20\d{2})\b", t)
    if m:
        return date(int(m.group(1)), 12, 31), m.group(0)
    m = re.search(r"\b(?:in|within|over)(?: the)?(?: next)? (\d+|one|two|three|four|five|six|a|an) "
                  r"(years?|quarters?|months?)\b", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else WORD_NUM[m.group(1)]
        unit = m.group(2)
        if unit.startswith("year"):
            return add_years(call_date, n), m.group(0)
        months = n * (3 if unit.startswith("quarter") else 1)
        y, mo = divmod(call_date.month - 1 + months, 12)
        return month_end(call_date.year + y, mo + 1), m.group(0)
    if re.search(r"\bnext quarter\b", t):
        y, mo = divmod(call_date.month - 1 + 3, 12)
        return month_end(call_date.year + y, mo + 1), "next quarter"
    if re.search(r"\bnext (year|fiscal|financial year)\b", t):
        return add_years(current_fy_end(call_date), 1), "next year"
    if re.search(r"\b(this|current) (year|fiscal|financial year)\b", t):
        return current_fy_end(call_date), "this year"
    return None, ""


def metric_of(s: str) -> str:
    t = s.lower()
    for name, pat in TOPICS:
        if re.search(pat, t):
            return name
    return ""


def target_of(s: str) -> tuple[Decimal | None, str, str]:
    """(value, unit, matched text). Multipliers ('double') win over plain numbers."""
    t = s.lower()
    for w, v in MULT.items():
        if re.search(rf"\b{w}\b", t):
            return v, "x", w
    best = None
    for m in NUMBER.finditer(s):
        raw = re.sub(r"\s+", "", m.group("unit").lower())
        unit = UNIT_ALIASES.get(raw, raw)
        best = (Decimal(m.group("num").replace(",", "")), unit, m.group(0))
        # prefer a number that follows "to" / "of" / "reach" (the target, not the baseline)
        before = s[max(0, m.start() - 12):m.start()].lower()
        if re.search(r"\b(to|reach|of|at|around|about)\s*(₹|rs\.?|inr)?\s*$", before):
            return best
    return (best if best else (None, "", ""))


@dataclass(frozen=True)
class Statement:
    index: int
    text: str
    forward: bool
    is_commitment: bool
    metric: str
    target: Decimal | None
    unit: str
    due_by: date | None
    deadline_text: str
    confidence: str  # high | medium | low
    tone: float  # lexicon sentiment, -1..1


def analyse(text: str, call_date: date) -> list[Statement]:
    out = []
    for i, s in enumerate(sentences(text)):
        fwd = bool(FORWARD.search(s))
        metric = metric_of(s)
        val, unit, _ = target_of(s)
        due, dtext = deadline(s, call_date)
        commit = fwd and val is not None
        n = sum(x is not None and x != "" for x in (metric or None, val, due))
        out.append(Statement(i, s, fwd or due is not None, commit, metric, val, unit, due, dtext,
                             "high" if n == 3 else "medium" if n == 2 else "low",
                             sentiment(s).score))
    return out


def summary(stmts: list[Statement], n: int = 5) -> list[str]:
    """Extractive: the n most informative sentences, in call order (commitments first in rank)."""
    def score(x: Statement) -> float:
        return (3 if x.is_commitment else 0) + (1 if x.forward else 0) + (1 if x.metric else 0) \
            + (1 if x.target is not None else 0) + abs(x.tone)
    informative = [x for x in stmts if score(x) > 0] or stmts[:1]  # skip greetings
    ranked = sorted(informative, key=lambda x: (-score(x), x.index))[:n]
    return [x.text for x in sorted(ranked, key=lambda x: x.index)]


@dataclass(frozen=True)
class Promise:
    id: int
    symbol: str
    statement: str
    metric: str
    target: Decimal | None
    unit: str
    made_on: date
    due_by: date | None
    status: str  # candidate | open | achieved | partly | missed | withdrawn
    period: str = ""


@dataclass
class Flag:
    kind: str  # overdue | revised | deadline_moved
    commitment_id: int
    message: str
    related_id: int | None = None


@dataclass
class Scorecard:
    counts: dict[str, int]
    judged: int
    credibility_pct: float | None
    flags: list[Flag] = field(default_factory=list)


def track(promises: list[Promise], today: date) -> Scorecard:
    counts: dict[str, int] = {}
    for p in promises:
        counts[p.status] = counts.get(p.status, 0) + 1
    judged = sum(counts.get(k, 0) for k in ("achieved", "partly", "missed"))
    cred = None if judged == 0 else round(
        (counts.get("achieved", 0) + 0.5 * counts.get("partly", 0)) / judged * 100, 1)
    flags: list[Flag] = []
    live = [p for p in promises if p.status in ("open", "candidate")]
    for p in live:
        if p.status == "open" and p.due_by and p.due_by < today:
            flags.append(Flag("overdue", p.id, f"Due {p.due_by:%d %b %Y} and still open: record "
                              f"whether “{p.metric or 'this'}” was achieved."))
    by_metric: dict[str, list[Promise]] = {}
    for p in promises:
        if p.metric and p.status != "withdrawn":
            by_metric.setdefault(p.metric, []).append(p)
    for metric, ps in by_metric.items():
        ps.sort(key=lambda p: (p.made_on, p.id))
        for a, b in zip(ps, ps[1:]):
            if a.status not in ("open", "candidate") or a.made_on == b.made_on:
                continue
            fmt = lambda p: (f"{p.target.normalize():f}{'' if p.unit in ('%', 'x') else ' '}"  # noqa: E731
                             f"{p.unit}" if p.target is not None else "an unquantified goal") + \
                (f" by {p.due_by:%b %Y}" if p.due_by else "")
            if a.target is not None and b.target is not None and a.unit == b.unit \
                    and a.target != b.target:
                flags.append(Flag("revised", a.id, f"{metric.capitalize()} target changed from "
                                  f"{fmt(a)} ({a.period or a.made_on}) to {fmt(b)} "
                                  f"({b.period or b.made_on}).", b.id))
            elif a.due_by and b.due_by and b.due_by > a.due_by and (
                    a.target is None or b.target is None or a.target == b.target):
                flags.append(Flag("deadline_moved", a.id, f"{metric.capitalize()} deadline moved "
                                  f"from {a.due_by:%b %Y} to {b.due_by:%b %Y} "
                                  f"({b.period or b.made_on}).", b.id))
    return Scorecard(counts, judged, cred, flags)


def judge(target: Decimal | None, actual: Decimal | None, higher_is_better: bool = True,
          partly_at_pct: Decimal = Decimal(80)) -> str | None:
    """Suggested verdict from numbers: achieved, partly (>= 80% of the way), missed. The analyst
    confirms; None when either number is missing."""
    if target is None or actual is None or target == 0:
        return None
    ratio = actual / target * 100 if higher_is_better else target / actual * 100 if actual else None
    if ratio is None:
        return None
    return "achieved" if ratio >= 100 else "partly" if ratio >= partly_at_pct else "missed"
