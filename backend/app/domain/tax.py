"""Capital-gains estimates for listed equity, under configurable rules (never hard-coded rates).

Indicative only: a chartered accountant must confirm. Model, per financial year (1 Apr - 31 Mar):

    term          long-term if held MORE than rule.long_term_min_days, else short-term (FIFO lots)
    set-off       a net short-term loss reduces long-term gains; a net long-term loss offsets
                  nothing here (it is carried forward, not modelled)
    exemption     rule.ltcg_exemption is deducted from net long-term gains once per year
    tax           (STCG x stcg_rate + taxable LTCG x ltcg_rate) x (1 + cess)
    sale estimate tax(year's realised + this sale) - tax(year's realised): the extra tax the
                  sale causes, so the exemption is used only once.

Not modelled: surcharge, grandfathering of pre-2018 purchases (s.112A), STT, a client's slab or
other income, losses brought forward, F&O.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.domain.ledger import Ledger, LotMatch
from app.domain.money import HUNDRED, ZERO


@dataclass(frozen=True)
class Rules:
    name: str
    effective_from: date
    long_term_min_days: int
    stcg_rate_pct: Decimal
    ltcg_rate_pct: Decimal
    ltcg_exemption: Decimal
    cess_pct: Decimal
    verified: bool = False


def rule_for(rules: list[Rules], on: date) -> Rules | None:
    live = [r for r in rules if r.effective_from <= on]
    return max(live, key=lambda r: r.effective_from) if live else None


def fy_start(on: date) -> date:
    return date(on.year if on.month >= 4 else on.year - 1, 4, 1)


def fy_label(on: date) -> str:
    s = fy_start(on).year
    return f"FY {s}-{str(s + 1)[2:]}"


def is_long(days_held: int, rule: Rules) -> bool:
    return days_held > rule.long_term_min_days


@dataclass(frozen=True)
class YearTax:
    stcg: Decimal  # net short-term after set-off
    ltcg: Decimal  # net long-term after set-off, before exemption
    exemption_used: Decimal
    taxable_ltcg: Decimal
    tax: Decimal


def year_tax(st: Decimal, lt: Decimal, rule: Rules) -> YearTax:
    if st < ZERO:  # short-term loss offsets long-term gain
        lt, st = lt + st, ZERO
    lt = max(lt, ZERO)
    exempt = min(lt, rule.ltcg_exemption)
    taxable_lt = lt - exempt
    base = st * rule.stcg_rate_pct / HUNDRED + taxable_lt * rule.ltcg_rate_pct / HUNDRED
    return YearTax(st, lt, exempt, taxable_lt, base * (1 + rule.cess_pct / HUNDRED))


def realised_in_year(matches: list[LotMatch], on: date, rule: Rules) -> tuple[Decimal, Decimal]:
    """(short-term, long-term) realised gains from sells in the financial year containing `on`."""
    start = fy_start(on)
    end = date(start.year + 1, 3, 31)
    st = lt = ZERO
    for m in matches:
        if m.sold_on and start <= m.sold_on <= end:
            if is_long(m.holding_days, rule):
                lt += m.realised_pnl
            else:
                st += m.realised_pnl
    return st, lt


@dataclass(frozen=True)
class LotPart:
    lot_id: str
    bought_on: date
    qty: int
    cost_per_share: Decimal
    days_held: int
    term: str  # short | long
    gain: Decimal
    long_term_on: date  # first day this lot counts as long-term


@dataclass(frozen=True)
class SaleEstimate:
    symbol: str
    qty: int
    price: Decimal
    on: date
    rule_name: str
    rule_verified: bool
    parts: list[LotPart]
    stcg: Decimal
    ltcg: Decimal
    year_realised_st: Decimal
    year_realised_lt: Decimal
    tax: Decimal  # extra tax caused by this sale
    post_tax_proceeds: Decimal
    effective_rate_pct: Decimal | None  # tax / total gain
    # If every short-term lot in this sale were held until it turns long-term:
    wait_until: date | None
    tax_if_wait: Decimal | None
    saving_if_wait: Decimal | None


def estimate_sale(ledger: Ledger, symbol: str, qty: int, price: Decimal, on: date,
                  rule: Rules) -> SaleEstimate:
    """FIFO lots for selling `qty` at `price` (charges not included) and the tax it adds."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    held = ledger.open_qty(symbol)
    if qty > held:
        raise ValueError(f"only {held} {symbol} held")
    parts: list[LotPart] = []
    left = qty
    for lot in ledger.open_lots(symbol):
        if left == 0:
            break
        take = min(lot.open_qty, left)
        days = (on - lot.opened_at).days
        parts.append(LotPart(lot.lot_id, lot.opened_at, take, lot.cost_per_share, days,
                             "long" if is_long(days, rule) else "short",
                             (price - lot.cost_per_share) * take,
                             lot.opened_at + timedelta(days=rule.long_term_min_days + 1)))
        left -= take
    st = sum((p.gain for p in parts if p.term == "short"), ZERO)
    lt = sum((p.gain for p in parts if p.term == "long"), ZERO)
    yst, ylt = realised_in_year(ledger.matches, on, rule)
    before = year_tax(yst, ylt, rule).tax
    extra = year_tax(yst + st, ylt + lt, rule).tax - before
    gain = st + lt
    eff = extra / gain * HUNDRED if gain > ZERO else None

    wait_until = tax_wait = saving = None
    shorts = [p for p in parts if p.term == "short"]
    if shorts and st > ZERO:
        wait_until = max(p.long_term_on for p in shorts)
        # Same price assumed; the later date may fall in the next financial year.
        if fy_start(wait_until) == fy_start(on):
            w_before = before
            w_after = year_tax(yst, ylt + gain, rule).tax
        else:
            w_before = ZERO
            w_after = year_tax(ZERO, gain, rule).tax
        tax_wait = w_after - w_before
        saving = extra - tax_wait
    return SaleEstimate(symbol, qty, price, on, rule.name, rule.verified, parts, st, lt, yst, ylt,
                        extra, price * qty - extra, eff, wait_until, tax_wait, saving)


@dataclass(frozen=True)
class HoldingGain:
    symbol: str
    qty: int
    short_qty: int
    long_qty: int
    unrealised_short: Decimal
    unrealised_long: Decimal
    next_long_term_on: date | None  # earliest date a short-term lot turns long-term


def unrealised_split(ledger: Ledger, prices: dict[str, Decimal], on: date,
                     rule: Rules) -> list[HoldingGain]:
    out = []
    for p in ledger.positions():
        px = prices.get(p.symbol)
        sq = lq = 0
        us = ul = ZERO
        nxt = None
        for lot in ledger.open_lots(p.symbol):
            g = (px - lot.cost_per_share) * lot.open_qty if px is not None else ZERO
            if is_long((on - lot.opened_at).days, rule):
                lq += lot.open_qty
                ul += g
            else:
                sq += lot.open_qty
                us += g
                d = lot.opened_at + timedelta(days=rule.long_term_min_days + 1)
                nxt = d if nxt is None or d < nxt else nxt
        out.append(HoldingGain(p.symbol, p.qty, sq, lq, us, ul, nxt))
    return out


def estimate_many(ledger: Ledger, sells: list[tuple[str, int, Decimal]], on: date,
                  rule: Rules) -> tuple[list[SaleEstimate], Decimal]:
    """Each sell on its own, plus the extra tax of all of them together (exemption used once)."""
    ests = [estimate_sale(ledger, s, q, p, on, rule) for s, q, p in sells]
    if not ests:
        return [], ZERO
    yst, ylt = ests[0].year_realised_st, ests[0].year_realised_lt
    st = sum((e.stcg for e in ests), ZERO)
    lt = sum((e.ltcg for e in ests), ZERO)
    return ests, year_tax(yst + st, ylt + lt, rule).tax - year_tax(yst, ylt, rule).tax
