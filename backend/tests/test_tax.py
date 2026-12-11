"""Capital-gains estimates under configurable rules (domain.tax). Hand-worked numbers."""

from datetime import date
from decimal import Decimal as D

from app.domain.ledger import Ledger, LedgerTrade
from app.domain.tax import Rules, estimate_sale, fy_label, rule_for, unrealised_split, year_tax
from tests.sample import TRADES

R = Rules("test 2024", date(2024, 7, 23), 365, D("20"), D("12.5"), D("125000"), D("4"))


def test_short_term_sale_and_wait_scenario():
    led = Ledger.from_trades([t if t.symbol != "A" else t for t in TRADES])
    est = estimate_sale(led, "A", 60, D("1320"), date(2026, 12, 20), R)
    # FIFO: 50 from the 2026-01-15 lot (+320 each), 10 from the 2026-04-15 lot (+120 each)
    assert [(p.qty, p.term, p.gain) for p in est.parts] == [(50, "short", D("16000")),
                                                            (10, "short", D("1200"))]
    assert est.stcg == D("17200") and est.ltcg == D("0")
    assert est.tax == D("3577.60")  # 17200 x 20% x 1.04
    # Both lots long-term from 2027-04-16 (next FY): the gain then falls inside the exemption
    assert est.wait_until == date(2027, 4, 16)
    assert est.tax_if_wait == D("0") and est.saving_if_wait == D("3577.60")


def test_exemption_is_used_once_per_year():
    led = Ledger.from_trades([
        LedgerTrade("b", "X", "BUY", 100, D("100"), date(2024, 1, 1)),
        LedgerTrade("s", "X", "SELL", 50, D("3100"), date(2026, 5, 1)),  # +150000 long-term
    ])
    est = estimate_sale(led, "X", 50, D("1100"), date(2026, 6, 1), R)  # +50000 long-term
    assert (est.year_realised_lt, est.ltcg) == (D("150000"), D("50000"))
    # before: (150000-125000) x 12.5% x 1.04 = 3250; after: 75000 x 12.5% x 1.04 = 9750
    assert est.tax == D("6500.000")
    assert est.wait_until is None


def test_set_off_and_rule_selection():
    y = year_tax(D("-10000"), D("150000"), R)  # STCL reduces LTCG to 140000
    assert (y.stcg, y.ltcg, y.taxable_ltcg) == (D("0"), D("140000"), D("15000"))
    assert y.tax == D("1950.000")
    assert year_tax(D("5000"), D("-20000"), R).tax == D("1040.000")  # LTCL doesn't offset STCG
    old = Rules("old", date(2018, 4, 1), 365, D("15"), D("10"), D("100000"), D("4"))
    assert rule_for([old, R], date(2024, 7, 22)) is old
    assert rule_for([old, R], date(2024, 7, 23)) is R
    assert rule_for([R], date(2020, 1, 1)) is None
    assert fy_label(date(2027, 3, 31)) == "FY 2026-27" and fy_label(date(2027, 4, 1)) == "FY 2027-28"


def test_unrealised_split():
    led = Ledger.from_trades(TRADES)
    rows = {h.symbol: h for h in unrealised_split(led, {"A": D("1320"), "B": D("450"), "C": D("2160")},
                                                 date(2027, 1, 20), R)}
    a = rows["A"]  # lot 1 bought 2026-01-15 turns long-term 2027-01-16
    assert (a.long_qty, a.short_qty) == (50, 50)
    assert (a.unrealised_long, a.unrealised_short) == (D("16000"), D("6000"))
    assert a.next_long_term_on == date(2027, 4, 16)
