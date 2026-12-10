import csv
import io
from datetime import date
from decimal import Decimal

import pytest

from app import jobs, services
from app.broker.base import BrokerHolding
from app.models import Alert, ReconBreak
from app.reports import financial_year
from tests.conftest import login
from tests.test_proposals import REBAL


def H(sym, qty, avg, t1=0):
    return BrokerHolding(sym, "NSE", "", qty, t1, 0, 0, Decimal(avg), Decimal(avg))


@pytest.fixture
def broker_state():
    """Configure the shared mock broker's holdings and trades; reset afterwards."""
    mock = services.mock_broker()
    saved = mock._holdings, mock.trades
    yield mock
    mock._holdings, mock.trades = saved


def test_clean_sync_mirrors_ledger(fm):
    r = fm.post("/api/portfolios/1/sync").json()
    assert r["status"] == "ok" and r["breaks"] == 0
    rows = fm.get(f"/api/sync-runs/{r['id']}/holdings").json()
    assert {x["symbol"]: x["quantity"] for x in rows} == {"STOCKA": 100, "STOCKB": 200,
                                                         "STOCKC": 50}
    assert fm.get("/api/portfolios/1/sync-runs").json()[0]["id"] == r["id"]


def test_breaks_block_proposals_until_resolved(fm, analyst, broker_state):
    # T1 shares count: 90 settled + 10 T1 = 100 matches. STOCKB short by 10; STOCKC avg off.
    broker_state._holdings = [H("STOCKA", 90, "1100", t1=10), H("STOCKB", 190, "500"),
                              H("STOCKC", 50, "1800.10")]
    r = fm.post("/api/portfolios/1/sync").json()
    assert r["breaks"] == 2
    open_ = fm.get("/api/recon/breaks").json()
    assert {(b["kind"], b["symbol"], b["expected"], b["actual"]) for b in open_} == {
        ("quantity", "STOCKB", "200", "190"), ("avg_price", "STOCKC", "1800.0000", "1800.1000")}
    # Syncing again doesn't duplicate open breaks
    assert fm.post("/api/portfolios/1/sync").json()["breaks"] == 0
    assert len(fm.get("/api/recon/breaks").json()) == 2

    assert fm.post("/api/portfolios/1/proposals", json=REBAL).status_code == 409
    b = open_[0]["id"]
    assert analyst.post(f"/api/recon/breaks/{b}/resolve",
                        json={"resolution": "checked"}).status_code == 403
    assert fm.post(f"/api/recon/breaks/{b}/resolve", json={"resolution": "x"}).status_code == 422
    for x in open_:
        assert fm.post(f"/api/recon/breaks/{x['id']}/resolve",
                       json={"resolution": "Checked with contract notes"}).status_code == 200
    assert fm.post(f"/api/recon/breaks/{b}/resolve",
                   json={"resolution": "again please"}).status_code == 409
    assert fm.get("/api/recon/breaks").json() == []
    assert fm.post("/api/portfolios/1/proposals", json=REBAL).status_code == 201


def test_broker_trades_import_once(fm, broker_state):
    today = date.today().isoformat()
    broker_state.trades = lambda: [
        {"trade_id": "K1", "symbol": "STOCKA", "exchange": "NSE", "side": "BUY", "qty": 5,
         "price": Decimal("1310"), "time": f"{today} 10:01:02"}]
    broker_state._holdings = [H("STOCKA", 100, "1100", t1=5), H("STOCKB", 200, "500"),
                              H("STOCKC", 50, "1800")]
    r = fm.post("/api/portfolios/1/sync").json()
    assert (r["trades_added"], r["breaks"]) == (1, 1)  # avg price moved: 1110 vs 1100
    assert fm.post("/api/portfolios/1/sync").json()["trades_added"] == 0
    t = [x for x in fm.get("/api/portfolios/1/trades").json() if x["ref"] == "K1"]
    assert len(t) == 1 and t[0]["source"] == "broker"


def test_broker_trade_matching_manual_entry_is_skipped(fm, broker_state):
    today = date.today().isoformat()
    assert fm.post("/api/portfolios/1/trades", json={
        "symbol": "STOCKB", "side": "BUY", "qty": 10, "price": "450",
        "trade_date": today}).status_code == 201
    broker_state.trades = lambda: [
        {"trade_id": "K9", "symbol": "STOCKB", "exchange": "NSE", "side": "BUY", "qty": 10,
         "price": Decimal("450"), "time": f"{today} 11:00:00"}]
    r = fm.post("/api/portfolios/1/sync").json()
    assert (r["trades_added"], r["trades_skipped"]) == (0, 1) and "K9" in r["message"]


def test_corporate_action_split(fm, analyst):
    body = {"symbol": "STOCKB", "kind": "split", "ex_date": "2026-06-01", "ratio_new": 2,
            "ratio_old": 1, "note": "2-for-1"}
    assert analyst.post("/api/corporate-actions", json=body).status_code == 403
    assert fm.post("/api/corporate-actions", json={**body, "ratio_new": 1}).status_code == 422
    assert fm.post("/api/corporate-actions", json=body).status_code == 201
    h = fm.get("/api/portfolios/1/holdings/STOCKB").json()
    assert (h["qty"], Decimal(h["avg_price"])) == (400, Decimal("250"))
    assert fm.get("/api/corporate-actions").json()[0]["symbol"] == "STOCKB"


def test_reports(app, fm):
    fm.post("/api/portfolios/1/trades", json={"symbol": "STOCKA", "side": "SELL", "qty": 60,
                                              "price": "1320", "trade_date": "2026-07-01"})
    r = fm.get("/api/portfolios/1/reports/capital-gains.csv?fy=2026")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    # FIFO: 50 from the Jan lot at 1000, then 10 from the Apr lot at 1200
    assert [(x["lot"], x["qty"], x["gain"], x["term_indicative"]) for x in rows] == [
        ("A-1", "50", "16000.00", "short"), ("A-2", "10", "1200.00", "short")]
    assert list(csv.DictReader(io.StringIO(
        fm.get("/api/portfolios/1/reports/capital-gains.csv?fy=2025").text))) == []
    hold = list(csv.DictReader(io.StringIO(fm.get("/api/portfolios/1/reports/holdings.csv").text)))
    assert hold[-1]["symbol"] == "TOTAL"
    assert len(fm.get("/api/portfolios/1/reports/trades.csv").text.splitlines()) == 6
    client = login(app, "client@example.test")
    assert client.get("/api/portfolios/1/reports/holdings.csv").status_code == 200
    assert client.get("/api/portfolios/2/reports/holdings.csv").status_code in (403, 404)


def test_financial_year():
    assert financial_year(date(2026, 3, 31)) == 2025
    assert financial_year(date(2026, 4, 1)) == 2026


def test_jobs_run(db_factory, broker_state):
    broker_state._holdings = [H("STOCKA", 99, "1100")]
    with db_factory() as db:
        assert "1:ok/3" in jobs.sync_all(db)
        db.commit()
        assert db.query(ReconBreak).count() >= 3
        assert db.query(Alert).filter(Alert.kind == "recon").count() >= 1
        assert jobs.valuations(db) == "2 valued"
        assert jobs.token_check(db).startswith("mock")


def test_schedule_due():
    from datetime import datetime

    from app.clock import IST
    thu = datetime(2026, 12, 10, 8, 46, tzinfo=IST)
    assert "token_check" in jobs.due(thu, {})
    assert "token_check" not in jobs.due(thu, {"token_check": thu})
    sat = datetime(2026, 12, 12, 8, 46, tzinfo=IST)
    assert jobs.due(sat, {}) == []
    mid = datetime(2026, 12, 10, 11, 0, tzinfo=IST)
    assert set(jobs.due(mid, {"sync": mid, "token_check": mid})) == {"paper"}
