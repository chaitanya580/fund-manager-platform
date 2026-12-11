"""FICTIONAL research data for the demo symbols STOCKA, STOCKB and STOCKC.

Everything here has source='sample' and company names that say "(sample)", so every screen and
report labels it. It exists so the analytics can be demonstrated before real data (EcoData,
uploads) is connected. None of it describes a real company.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal as D

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Commitment, Company, CompanySegment, CorporateEvent, Financial, NewsItem,
                        utcnow)

COMPANIES = [
    dict(symbol="STOCKA", name="Alpha Industrial Works (sample)", sector="Industrials",
         industry="Capital goods", shares_outstanding=100_000_000,
         business_model="Fictional maker of industrial pumps and valves. Sells to water utilities "
         "(tender-driven, lumpy), process industries (recurring), and an after-market spares and "
         "service arm with higher margins.",
         competitive_advantages="Installed base drives spares demand; approved-vendor status "
         "with utilities; in-house foundry.",
         key_risks="Government tender delays; steel prices; working capital in utility orders."),
    dict(symbol="STOCKB", name="Beta Gold Finance (sample)", sector="Financials",
         industry="NBFC: gold loans", shares_outstanding=400_000_000,
         business_model="Fictional non-bank lender. Mostly short-tenor loans against gold "
         "jewellery through a branch network, plus small microfinance and housing books.",
         competitive_advantages="Branch density in the south; fast disbursal; low credit losses "
         "on gold-backed loans.",
         key_risks="Gold price falls (collateral cover); regulatory loan-to-value caps; "
         "competition from banks; asset quality in microfinance."),
    dict(symbol="STOCKC", name="Gamma Consumer Brands (sample)", sector="Consumer staples",
         industry="Packaged foods", shares_outstanding=50_000_000,
         business_model="Fictional packaged-foods company: snacks, staples and a small export "
         "business, sold through general trade, modern trade and e-commerce.",
         competitive_advantages="Brand recall in two states; distributor reach in towns.",
         key_risks="Input-cost inflation (edible oil, wheat); competition from national brands."),
]

SEGMENTS = {
    "STOCKA": [("Utilities", "1650"), ("Process industries", "1240"), ("Spares & service", "780")],
    "STOCKB": [("Gold loans", "3000"), ("Microfinance", "430"), ("Housing", "242")],
    "STOCKC": [("Snacks", "1450"), ("Staples", "1140"), ("Exports", "266")],
}

# symbol: (quarterly revenue base, EBITDA margin, net margin, equity, debt, FY dividend/share,
#          previous FY revenue as a share of the latest)
FIN = {
    "STOCKA": (D("900"), D("0.18"), D("0.115"), D("2100"), D("300"), D("12"), D("0.86")),
    "STOCKB": (D("900"), D("0.62"), D("0.27"), D("7200"), D("21000"), D("16"), D("0.80")),
    "STOCKC": (D("700"), D("0.15"), D("0.11"), D("1500"), D("120"), D("20"), D("0.93")),
}


def _quarters(today: date) -> list[tuple[date, str]]:
    """The four most recent quarter-ends at least 45 days old, oldest first."""
    ends = []
    y = today.year
    for yy in (y - 1, y):
        for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
            q = date(yy, m, d)
            if (today - q).days >= 45:
                ends.append(q)
    ends = ends[-4:]

    def label(q: date) -> str:
        fy = q.year + 1 if q.month >= 4 else q.year
        qn = {6: 1, 9: 2, 12: 3, 3: 4}[q.month]
        return f"Q{qn} FY{str(fy)[2:]}"

    return [(q, label(q)) for q in ends]


def _fy_ends(today: date) -> list[date]:
    last = date(today.year if today.month >= 5 else today.year - 1, 3, 31)
    return [date(last.year - 1, 3, 31), last]


def seed_sample_research(db: Session, today: date | None = None) -> None:
    if db.scalar(select(Company.id).limit(1)):
        return
    today = today or date.today()
    for c in COMPANIES:
        db.add(Company(**c, exchange="NSE", country="IN", source="sample", updated_by="seed"))
    for sym, rows in SEGMENTS.items():
        fy = _fy_ends(today)[-1]
        for seg, rev in rows:
            db.add(CompanySegment(symbol=sym, period=f"FY{str(fy.year)[2:]}", segment=seg,
                                  revenue=D(rev), source="sample"))
    for sym, (q, em, nm, eq, debt, dps, prev) in FIN.items():
        shares = next(c["shares_outstanding"] for c in COMPANIES if c["symbol"] == sym)
        per_cr = D(shares) / D(10) ** 7
        for i, (qe, lab) in enumerate(_quarters(today)):
            rev = (q * (D(1) + D("0.03") * i)).quantize(D("0.01"))
            npf = (rev * nm).quantize(D("0.01"))
            db.add(Financial(symbol=sym, period_end=qe, period_type="Q", label=lab, revenue=rev,
                             ebitda=(rev * em).quantize(D("0.01")), net_profit=npf,
                             eps=(npf / per_cr).quantize(D("0.01")),
                             equity=eq if i == 3 else None, debt=debt if i == 3 else None,
                             source="sample"))
        for j, fe in enumerate(_fy_ends(today)):
            rev = (q * 4 * D("1.02") * (prev if j == 0 else D(1))).quantize(D("0.01"))
            npf = (rev * nm).quantize(D("0.01"))
            db.add(Financial(symbol=sym, period_end=fe, period_type="FY",
                             label=f"FY{str(fe.year)[2:]}", revenue=rev,
                             ebitda=(rev * em).quantize(D("0.01")), net_profit=npf,
                             eps=(npf / per_cr).quantize(D("0.01")),
                             equity=(eq * (D("0.9") if j == 0 else D(1))).quantize(D("0.01")),
                             debt=debt, dividend_per_share=dps - (2 if j == 0 else 0),
                             source="sample"))

    def ago(days: int) -> date:
        d = today - timedelta(days=days)
        return d - timedelta(days=max(0, d.weekday() - 4))  # weekend -> Friday

    events = [
        ("STOCKA", "results", 400, "Results: profit ahead of estimates", "eps", "11.2", "12.1"),
        ("STOCKA", "dividend", 395, "Final dividend of ₹10 per share declared", "dps", None, "10"),
        ("STOCKA", "results", 300, "Results: utility orders delayed, profit misses", "eps",
         "12.0", "10.4"),
        ("STOCKA", "results", 210, "Results: record order book, margin expands", "eps",
         "12.5", "13.6"),
        ("STOCKA", "results", 120, "Q3 results in line; spares business grows", "eps", "13.0",
         "13.1"),
        ("STOCKA", "dividend", 30, "Interim dividend of ₹6 per share", "dps", None, "6"),
        ("STOCKB", "results", 380, "Results: strong AUM growth beats estimates", "eps",
         "6.8", "7.4"),
        ("STOCKB", "dividend", 370, "Dividend of ₹14 per share", "dps", None, "14"),
        ("STOCKB", "rating", 250, "Rating agency upgrades long-term rating to AA+", "", None,
         None),
        ("STOCKB", "results", 190, "Results: microfinance stress, credit costs rise", "eps",
         "7.6", "6.9"),
        ("STOCKB", "results", 100, "Results: gold loan growth offsets microfinance", "eps",
         "7.2", "7.5"),
        ("STOCKC", "results", 330, "Results: input cost pressure hurts margins", "eps",
         "6.0", "5.1"),
        ("STOCKC", "dividend", 320, "Final dividend of ₹18 per share", "dps", None, "18"),
        ("STOCKC", "results", 150, "Q3 results beat on volume growth", "eps", "5.6", "6.2"),
        ("STOCKC", "guidance", 60, "Management guides for double-digit volume growth", "", None,
         None),
    ]
    for sym, kind, d, title, metric, exp, act in events:
        db.add(CorporateEvent(symbol=sym, kind=kind, event_date=ago(d), title=title,
                              metric=metric, expected=D(exp) if exp else None,
                              actual=D(act) if act else None, source="sample",
                              created_by="seed"))
    news = [
        ("STOCKA", 340, "Alpha Industrial wins large municipal water order (sample)"),
        ("STOCKA", 260, "Steel price surge raises cost concerns for pump makers (sample)"),
        ("STOCKA", 75, "Alpha Industrial commissions new foundry line ahead of schedule (sample)"),
        ("STOCKB", 290, "Gold prices fall sharply; lenders face collateral pressure (sample)"),
        ("STOCKB", 160, "Regulator probes microfinance lending practices (sample)"),
        ("STOCKB", 45, "Beta Gold Finance opens 120 new branches, strong growth (sample)"),
        ("STOCKC", 230, "Edible oil prices decline, margin relief for food makers (sample)"),
        ("STOCKC", 90, "Gamma Consumer launches new snack range; distributor expansion (sample)"),
    ]
    for sym, d, h in news:
        db.add(NewsItem(symbol=sym, published_at=datetime.combine(ago(d), datetime.min.time())
                        + timedelta(hours=10), headline=h, publisher="Sample Wire",
                        summary="Fictional headline for the demo.", source="sample"))
    db.flush()
    _seed_calls(db, today)


# (days before seeding, text). The period label is derived from the call date.
CALLS = {
    "STOCKA": [
        (580, "Good afternoon. FY25 was a year of strong execution. We expect EBITDA "
         "margin to reach 18% by FY26. We plan to have 300 service centres by March 2026. "
         "Demand from utilities may remain lumpy."),
        (210, "Thank you all for joining. Revenue grew 14% and margins expanded. We "
         "plan to double our manufacturing capacity in two years. Spares revenue will reach 25% "
         "of sales by FY28. Steel costs remain a concern, but we are confident on pricing."),
        (30, "Good evening. Order book is at a record level. Given tender delays, we "
         "now expect capacity to increase 1.5x by FY29 rather than earlier plans. Spares revenue "
         "will reach 25% of sales by FY28. We will reduce debt to Rs 200 crore over the next "
         "two years."),
    ],
    "STOCKB": [
        (200, "Good morning. AUM growth was strong at 22%. We aim to open 500 branches "
         "over the next two years. We expect gross NPA to stay below 2% this year. Microfinance "
         "remains challenging and we will be cautious."),
    ],
}

# (symbol, call number from oldest, metric) -> (status, actual, evidence), applied after extraction
VERDICTS = {
    ("STOCKA", 0, "ebitda margin"): ("achieved", "18.4", "FY26 results: EBITDA margin 18.4% (sample)"),
    ("STOCKA", 0, "branches"): ("missed", "210", "Only 210 centres by Mar 2026 (sample)"),
    ("STOCKA", 1, "capacity"): ("open", None, ""),
    ("STOCKA", 1, "revenue"): ("open", None, ""),
    ("STOCKB", 0, "branches"): ("open", None, ""),
    ("STOCKB", 0, "gnpa"): ("open", None, ""),
}


QN = {6: 1, 9: 2, 12: 3, 3: 4}


def period_label(call_date: date) -> str:
    """A results call discusses the latest quarter that ended at least 20 days before it."""
    d = call_date - timedelta(days=20)
    ends = [date(y, m, dd) for y in (d.year - 1, d.year)
            for m, dd in ((3, 31), (6, 30), (9, 30), (12, 31))]
    q = max(x for x in ends if x <= d)
    fy = q.year + 1 if q.month >= 4 else q.year
    return f"Q{QN[q.month]} FY{str(fy)[2:]}"


def _seed_calls(db: Session, today: date) -> None:
    from app.api.research import TranscriptIn, ingest_transcript

    order: dict[int, tuple[str, int]] = {}
    for sym, calls in CALLS.items():
        for i, (d, text) in enumerate(calls):
            cd = today - timedelta(days=d)
            tr = ingest_transcript(db, sym, TranscriptIn(period=period_label(cd), call_date=cd,
                                                         text=text), "seed", source="sample")
            order[tr.id] = (sym, i)
    db.flush()
    for c in db.scalars(select(Commitment)):
        key = (*order[c.transcript_id], c.metric)
        if key in VERDICTS:
            st, act, ev = VERDICTS[key]
            c.status, c.actual, c.evidence = st, D(act) if act else None, ev
            c.reviewed_by, c.reviewed_at = "seed", utcnow()
