import pytest

from app.config import get_settings
from app.models import Portfolio
from app.services import mock_broker
from tests.test_proposals import REBAL, make


@pytest.fixture(autouse=True)
def paper_any_time(monkeypatch):
    monkeypatch.setattr(get_settings(), "paper_ignore_market_hours", True)
    prices = dict(mock_broker().prices)
    yield
    mock_broker().prices = prices


def approved(fm, fm2, body=REBAL):
    pid = make(fm, body)
    fm.post(f"/api/proposals/{pid}/submit", json={})
    assert fm2.post(f"/api/proposals/{pid}/approve", json={}).status_code == 200
    return pid


def test_send_fills_paper_and_leaves_real_ledger_alone(fm, fm2):
    pid = approved(fm, fm2)
    r = fm2.post(f"/api/proposals/{pid}/send")
    assert r.status_code == 200, r.text
    orders = r.json()
    assert [(o["symbol"], o["side"], o["qty"], o["mode"], o["status"]) for o in orders] == [
        ("STOCKA", "SELL", 7, "paper", "FILLED"), ("STOCKB", "BUY", 26, "paper", "FILLED")]
    assert orders[0]["tag"] == f"P{pid}L1" and orders[0]["idempotency_key"] == "pl-1"
    # Idempotent: a second send returns the same orders, creates nothing
    assert [o["id"] for o in fm2.post(f"/api/proposals/{pid}/send").json()] == [
        o["id"] for o in orders]
    assert fm.get(f"/api/proposals/{pid}").json()["status"] == "sent"
    real = fm.get("/api/portfolios/1").json()["valuation"]
    paper = fm.get("/api/portfolios/1?book=paper").json()["valuation"]
    rows = lambda v: {r["symbol"]: r["qty"] for r in v["rows"]}  # noqa: E731
    assert rows(real) == {"STOCKA": 100, "STOCKB": 200, "STOCKC": 50}
    assert rows(paper) == {"STOCKA": 93, "STOCKB": 226, "STOCKC": 50}
    assert paper["cash"]["market_value"] == "17540.00"
    detail = fm.get(f"/api/orders/{orders[0]['id']}").json()
    assert [e["status"] for e in detail["events"]] == ["PENDING_SEND", "SENT", "OPEN", "FILLED"]


def test_only_approved_proposals_send(fm, fm2, analyst):
    pid = make(fm)
    assert fm2.post(f"/api/proposals/{pid}/send").status_code == 409
    fm.post(f"/api/proposals/{pid}/submit", json={})
    fm2.post(f"/api/proposals/{pid}/approve", json={})
    assert analyst.post(f"/api/proposals/{pid}/send").status_code == 403


def test_price_drift_blocks_everything(fm, fm2):
    pid = approved(fm, fm2)
    mock_broker().prices["STOCKB"] = mock_broker().prices["STOCKB"] * 103 / 100
    r = fm2.post(f"/api/proposals/{pid}/send")
    assert r.status_code == 409
    failed = [c for c in r.json()["detail"]["checks"] if not c["ok"]]
    # +3% breaches the ±2% drift limit, and 26 B no longer fit above the cash floor
    assert [(c["name"], c["symbol"]) for c in failed] == [("price drift", "STOCKB"),
                                                          ("cash", "STOCKB")]
    assert fm.get("/api/orders").json() == []  # all-or-nothing: the A sale wasn't sent either


def test_cash_and_concentration_checks(fm, fm2, db_factory):
    with db_factory() as db:
        db.get(Portfolio, 1).max_stock_pct = 25
        db.commit()
    pid = approved(fm, fm2, {"params": {"kind": "position_size", "symbol": "STOCKB",
                                        "stop": "405", "extra_cash": "9240"}})
    r = fm2.post(f"/api/proposals/{pid}/send")
    failed = {c["name"] for c in r.json()["detail"]["checks"] if not c["ok"]}
    assert failed == {"cash", "concentration"}


def test_kill_switch_blocks_and_cancels(fm, fm2, admin, monkeypatch):
    # An order that rests (limit below price) so the halt has something to cancel
    pid = approved(fm, fm2)
    sent = fm2.post(f"/api/proposals/{pid}/send").json()
    assert all(o["status"] == "FILLED" for o in sent)
    pid2 = approved(fm, fm2, {"params": {"kind": "partial_sell", "symbol": "STOCKC"}})
    h = fm.post("/api/halts", json={"portfolio_id": 1, "reason": "market event"}).json()
    r = fm2.post(f"/api/proposals/{pid2}/send")
    assert r.status_code == 409
    assert [c["name"] for c in r.json()["detail"]["checks"] if not c["ok"]] == ["kill switch"]
    assert fm.get("/api/portfolios/1").json()["halted"] is True
    assert fm.post(f"/api/halts/{h['id']}/resume").status_code == 200
    assert fm2.post(f"/api/proposals/{pid2}/send").status_code == 200
    # Firm-wide halt: admin only to lift
    g = admin.post("/api/halts", json={"reason": "drill"}).json()
    assert fm.post(f"/api/halts/{g['id']}/resume").status_code == 403
    assert admin.post(f"/api/halts/{g['id']}/resume").status_code == 200


def test_resting_order_fills_when_price_crosses_and_can_be_cancelled(fm, fm2, monkeypatch):
    import app.oms as oms
    real_match = oms.match_paper_orders
    monkeypatch.setattr(oms, "match_paper_orders", lambda db, now=None: 0)  # hold at send
    pid = approved(fm, fm2, {"params": {"kind": "partial_sell"}})
    orders = fm2.post(f"/api/proposals/{pid}/send").json()
    assert [(o["symbol"], o["status"]) for o in orders] == [("STOCKA", "OPEN"), ("STOCKC", "OPEN")]
    monkeypatch.setattr(oms, "match_paper_orders", real_match)
    a, c = orders
    mock_broker().prices["STOCKA"] -= 1  # below the sell limit: A must not fill
    assert {o["symbol"]: o["status"] for o in fm.get("/api/orders").json()} == {
        "STOCKA": "OPEN", "STOCKC": "FILLED"}
    assert fm.post(f"/api/orders/{a['id']}/cancel", json={"reason": "changed view"}).json()[
        "status"] == "CANCELLED"
    assert fm.post(f"/api/orders/{c['id']}/cancel", json={"reason": "x"}).status_code == 409


def test_market_hours_enforced(fm, fm2, monkeypatch):
    monkeypatch.setattr(get_settings(), "paper_ignore_market_hours", False)
    import app.oms as oms
    monkeypatch.setattr(oms, "market_open", lambda now: False)
    pid = approved(fm, fm2)
    r = fm2.post(f"/api/proposals/{pid}/send")
    assert [c["name"] for c in r.json()["detail"]["checks"] if not c["ok"]] == ["market hours"]


def test_execution_status_follows_paper_orders(fm, fm2):
    pid = approved(fm, fm2)
    d = fm.get(f"/api/proposals/{pid}").json()
    assert d["execution"] is None and d["rationale"] == "Quarterly check"
    assert d["impact"] is not None  # open proposal: before/after shown
    fm2.post(f"/api/proposals/{pid}/send")
    d = fm.get(f"/api/proposals/{pid}").json()
    assert d["execution"] == "executed" and d["impact"] is None
    assert all(o["mode"] == "paper" for o in fm.get("/api/orders").json())
