from datetime import date
from decimal import Decimal as Dm

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.ledger import Ledger, LedgerError, LedgerTrade
from tests.sample import TRADES


def sell20():
    return LedgerTrade("S-1", "A", "SELL", 20, Dm("1320"), date(2026, 11, 20))


def test_average_price_from_lots():
    p = Ledger.from_trades(TRADES).position("A")
    assert (p.qty, p.avg_price, p.invested) == (100, Dm("1100"), Dm("110000"))


def test_prd_sell_20_average_vs_fifo():
    """PRD §2 table: average cost realises +4,400; FIFO realises +6,400."""
    led = Ledger.from_trades([*TRADES, sell20()])
    p = led.position("A")
    assert p.realised_avg == Dm("4400")
    assert p.invested == Dm("88000") and p.avg_price == Dm("1100")
    assert p.realised_fifo == Dm("6400")
    assert p.fifo_cost == Dm("90000") and p.fifo_avg_price == Dm("1125")
    [m] = led.matches
    assert (m.lot_id, m.qty, m.holding_days, m.long_term) == ("A-1", 20, 309, False)


def test_fifo_sell_spans_two_lots():
    led = Ledger.from_trades(
        [*TRADES, LedgerTrade("S-1", "A", "SELL", 70, Dm("1320"), date(2026, 11, 20))]
    )
    assert [(m.lot_id, m.qty) for m in led.matches] == [("A-1", 50), ("A-2", 20)]
    assert led.position("A").realised_fifo == Dm("16000") + Dm("2400")


def test_charges_go_into_cost_and_reduce_proceeds():
    led = Ledger.from_trades([
        LedgerTrade("b", "X", "BUY", 10, Dm("100"), date(2026, 1, 1), Dm("20")),
        LedgerTrade("s", "X", "SELL", 10, Dm("120"), date(2026, 2, 1), Dm("20")),
    ])
    assert led.position("X").realised_avg == Dm("160")  # 1200-20 - (1000+20)
    led2 = Ledger(include_charges=False)
    led2.book(LedgerTrade("b", "X", "BUY", 10, Dm("100"), date(2026, 1, 1), Dm("20")))
    assert led2.position("X").avg_price == Dm("100")


def test_never_short():
    with pytest.raises(LedgerError, match="never goes short"):
        Ledger.from_trades([LedgerTrade("s", "A", "SELL", 1, Dm("1"), date(2026, 1, 1))])


def test_rejects_duplicates_floats_and_out_of_order():
    led = Ledger()
    led.book(TRADES[0])
    with pytest.raises(LedgerError, match="duplicate"):
        led.book(TRADES[0])
    with pytest.raises(LedgerError, match="date order"):
        led.book(LedgerTrade("old", "A", "BUY", 1, Dm("1"), date(2025, 1, 1)))
    with pytest.raises(TypeError):
        LedgerTrade("f", "A", "BUY", 1, 1.5, date(2026, 1, 1))
    with pytest.raises(LedgerError):
        LedgerTrade("q", "A", "BUY", 0, Dm("1"), date(2026, 1, 1))


ops = st.lists(
    st.tuples(st.booleans(), st.integers(1, 50), st.integers(1, 5000)), min_size=1, max_size=40
)


@given(ops)
def test_properties_quantities_and_totals(seq):
    """Quantities never go negative; FIFO and average realised P&L agree once a stock is fully
    sold; realised + remaining cost always equals proceeds minus total cost under both methods."""
    led = Ledger(include_charges=False)
    bought = sold = Dm(0)
    for i, (is_buy, qty, price) in enumerate(seq):
        side = "BUY" if is_buy or led.open_qty("X") < qty else "SELL"
        led.book(LedgerTrade(str(i), "X", side, qty, Dm(price), date(2026, 1, 1)))
        if side == "BUY":
            bought += qty * price
        else:
            sold += qty * price
        p = led.position("X")
        assert p.qty == led.open_qty("X") >= 0
        assert abs((sold - bought) - (p.realised_avg - p.invested)) < Dm("1e-12")
        assert abs((sold - bought) - (p.realised_fifo - p.fifo_cost)) < Dm("1e-12")
    p = led.position("X")
    if p.qty == 0:
        assert abs(p.realised_avg - p.realised_fifo) < Dm("1e-12")


def test_split_rescales_lots_and_keeps_dates():
    from app.domain.ledger import CorporateAction
    split = CorporateAction("CA1", "A", "split", date(2026, 6, 1), 5, 1)
    led = Ledger.from_trades([*TRADES, LedgerTrade("s", "A", "SELL", 100, Dm("264"),
                                                   date(2026, 11, 20))], actions=[split])
    p = led.position("A")
    assert (p.qty, p.avg_price, p.invested) == (400, Dm("220"), Dm("88000"))
    # 100 post-split shares sold come from lot A-1 (250 shares at ₹200), bought in January
    [m] = led.matches
    assert (m.lot_id, m.qty, m.cost, m.bought_on) == ("A-1", 100, Dm("20000"), date(2026, 1, 15))
    assert p.realised_fifo == Dm("6400")  # same as the unsplit PRD example


def test_bonus_adds_zero_cost_lot_dated_ex_date():
    from app.domain.ledger import CorporateAction
    bonus = CorporateAction("CA2", "A", "bonus", date(2026, 6, 1), 1, 1)  # 1 for 1
    led = Ledger.from_trades(TRADES, actions=[bonus])
    p = led.position("A")
    assert (p.qty, p.avg_price) == (200, Dm("550"))
    assert [(lot.lot_id, lot.open_qty, lot.cost_per_share, lot.opened_at)
            for lot in led.open_lots("A")][-1] == ("CA2:bonus", 100, Dm("0"), date(2026, 6, 1))


def test_fractional_entitlement_refused():
    from app.domain.ledger import CorporateAction
    with pytest.raises(LedgerError, match="fractional"):
        Ledger.from_trades(TRADES, actions=[CorporateAction("CA3", "A", "bonus",
                                                            date(2026, 6, 1), 1, 3)])
