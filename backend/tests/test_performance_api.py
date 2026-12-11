from datetime import date

from tests.test_proposals import make


def test_performance_is_rebuilt_from_the_ledger(fm):
    r = fm.get("/api/portfolios/1/performance?days=400")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sources"] == ["sample"]  # mock broker: labelled sample closes
    pts = body["points"]
    assert pts and pts[0]["day"] >= "2026-01-15"
    assert pts[-1]["contributions"] == "320000.00"
    if date.today().weekday() < 5:  # the sample series ends at today's mock price
        assert pts[-1]["value"] == "350000.00"
        assert body["summary"]["overall_return_pct"] == "9.38"  # 30000 / 320000
    firm = fm.get("/api/performance?days=30").json()
    assert firm["points"] and firm["summary"]["end_value"] is not None


def test_overview_and_limits(fm):
    o = fm.get("/api/overview").json()
    assert {"equity_value", "realised", "cash", "cash_pct"} <= set(o)
    lim = fm.get("/api/limits").json()
    assert lim["order_mode"] == "paper" and lim["order_types"] == ["LIMIT"]
    assert fm.get("/api/portfolios/1").json()["settings"]["max_stock_pct"] == "40.00"


def test_proposal_impact_in_detail(fm):
    pid = make(fm)
    im = fm.get(f"/api/proposals/{pid}").json()["impact"]
    assert im["total_before"] == "350000.00"
    a = next(x for x in im["lines"] if x["symbol"] == "STOCKA")
    assert a["qty_before"] == 100 and a["qty_after"] == 93 and a["price_basis"] == "ltp"
    assert "contract note" in im["costs_note"]


def test_firm_holdings_and_activity(fm):
    o = fm.get("/api/overview").json()
    a = next(h for h in o["holdings"] if h["symbol"] == "STOCKA")
    assert a["qty"] == 130 and a["portfolios"] == 2  # 100 in Growth + 30 in Balanced
    assert a["invested"] == "147500.00"  # 110000 + 37500
    act = fm.get("/api/activity?limit=5").json()
    assert len(act) == 5 and act[0]["on"] >= act[-1]["on"]
    assert {x["type"] for x in fm.get("/api/activity?limit=50").json()} == {"trade", "cash"}
