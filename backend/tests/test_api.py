import time
from decimal import Decimal

from fastapi.testclient import TestClient

from app.security import totp_at
from tests.conftest import login


def test_health(app):
    assert TestClient(app).get("/api/health").json() == {"ok": True, "broker": "mock",
                                                         "live_orders": False, "demo": False}


def test_login_requires_totp_and_blocks_replay(app):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": "fm@example.test", "password": "a-long-test-password"})
    assert r.json()["next"] == "enroll"
    assert c.get("/api/portfolios").status_code == 401  # pending session is not enough
    code = totp_at(r.json()["secret"], int(time.time() // 30))
    assert c.post("/api/auth/totp", json={"code": code}).status_code == 200
    assert c.get("/api/auth/me").json()["role"] == "fund_manager"
    # Second login: same code can't be reused
    c2 = TestClient(app)
    assert c2.post("/api/auth/login", json={"email": "fm@example.test",
                                            "password": "a-long-test-password"}).json()["next"] == "totp"
    assert c2.post("/api/auth/totp", json={"code": code}).status_code == 401


def test_wrong_password_locks_after_five(app):
    c = TestClient(app)
    for _ in range(5):
        assert c.post("/api/auth/login", json={"email": "fm@example.test",
                                               "password": "nope"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "fm@example.test",
                                           "password": "a-long-test-password"}).status_code == 423


def test_prd_portfolio_numbers_over_api(fm):
    [p1, p2] = fm.get("/api/portfolios").json()
    assert (p1["name"], p1["total_value"], p1["unrealised"], p1["outside_band"]) == (
        "Growth (PRD sample)", "350000.00", "30000.00", 2)
    d = fm.get(f"/api/portfolios/{p1['id']}").json()
    rows = {r["symbol"]: r for r in d["valuation"]["rows"]}
    assert (rows["STOCKA"]["weight"], rows["STOCKA"]["deviation"]) == ("37.71", "2.71")
    assert d["valuation"]["cash"]["market_value"] == "20000.00"


def test_overview_totals(fm, app):
    o = fm.get("/api/overview").json()
    assert (o["aum"], o["outside_band"], len(o["portfolios"])) == (
        str(Decimal("350000.00") + Decimal(o["portfolios"][1]["total_value"])), 2, 2)
    client = login(app, "client@example.test")
    assert [p["id"] for p in client.get("/api/overview").json()["portfolios"]] == [1]


def test_rebalance_and_profit_booking(fm):
    r = fm.post("/api/portfolios/1/tools", json={"kind": "rebalance"}).json()["preview"]
    assert [(ln["symbol"], ln["side"], ln["qty"]) for ln in r["lines"]] == [
        ("STOCKA", "SELL", 7), ("STOCKB", "BUY", 26)]
    assert r["cash_after"] == "17540.00"
    r = fm.post("/api/portfolios/1/tools",
                json={"kind": "profit_booking", "method": "P1", "amount": "10000"}).json()["preview"]
    assert (r["cash_raised"], r["realised"]) == ("58920.00", "9820.00")
    # FIFO: 25 A come from lot A-1 at ₹1,000 -> ₹8,000; avg-cost view says ₹5,500
    a = next(ln for ln in r["lines"] if ln["symbol"] == "STOCKA")
    assert (a["expected_realised"], a["fifo"]["realised"]) == ("5500.00", "8000.00")
    assert fm.post("/api/portfolios/1/tools",
                   json={"kind": "profit_booking", "method": "P2"}).status_code == 422
    for body in ({"kind": "withdrawal", "amount": "25000"},
                 {"kind": "average_down", "symbol": "STOCKB", "thesis_intact": True},
                 {"kind": "partial_sell"},
                 {"kind": "position_size", "symbol": "STOCKB", "stop": "405"}):
        assert fm.post("/api/portfolios/1/tools", json=body).status_code == 200, body
    assert fm.post("/api/portfolios/1/tools", json={"kind": "nope"}).status_code == 422


def test_role_and_portfolio_access(app):
    analyst = login(app, "analyst@example.test")
    assert [p["id"] for p in analyst.get("/api/portfolios").json()] == [1]
    assert analyst.get("/api/portfolios/2").status_code == 404  # not assigned
    assert analyst.put("/api/portfolios/1/targets", json={
        "targets": {"STOCKA": "35", "STOCKB": "30", "STOCKC": "30"},
        "cash_target_pct": "5"}).status_code == 403
    client = login(app, "client@example.test")
    assert client.get("/api/portfolios/1").status_code == 200
    assert client.get("/api/portfolios/1/trades").status_code == 403
    assert client.post("/api/portfolios/1/tools", json={"kind": "rebalance"}).status_code == 403


def test_trades_targets_and_audit(app, fm):
    # A sell larger than holdings is refused
    r = fm.post("/api/portfolios/1/trades", json={"symbol": "STOCKA", "side": "SELL", "qty": 101,
                                                  "price": "1320", "trade_date": "2026-11-20"})
    assert r.status_code == 422 and "never goes short" in r.json()["detail"]
    r = fm.post("/api/portfolios/1/trades", json={"symbol": "STOCKA", "side": "SELL", "qty": 20,
                                                  "price": "1320", "trade_date": "2026-11-20"})
    assert r.status_code == 201
    h = fm.get("/api/portfolios/1/holdings/STOCKA").json()
    assert (h["realised_avg"], h["realised_fifo"], h["fifo_avg_price"]) == (
        "4400.00", "6400.00", "1125.00")
    # Targets must sum to 100 with cash; a new version is written
    bad = {"targets": {"STOCKA": "40", "STOCKB": "30", "STOCKC": "30"}, "cash_target_pct": "5"}
    assert fm.put("/api/portfolios/1/targets", json=bad).status_code == 422
    ok = {"targets": {"STOCKA": "35", "STOCKB": "30", "STOCKC": "25", "STOCKD": "5"},
          "cash_target_pct": "5"}
    assert fm.put("/api/portfolios/1/targets", json=ok).json() == {"version": 2}
    assert [v["version"] for v in fm.get("/api/portfolios/1/targets/history").json()] == [2, 1]
    # STOCKD has a target but no mock price -> simulator refuses rather than guess
    assert fm.post("/api/portfolios/1/tools", json={"kind": "rebalance"}).status_code == 409

    admin = login(app, "admin@example.test")
    actions = [a["action"] for a in admin.get("/api/admin/audit").json()]
    assert {"trade.add", "targets.set", "auth.login"} <= set(actions)
    assert admin.get("/api/admin/audit/verify").json()["ok"] is True
    assert fm.get("/api/admin/users").status_code == 403


def test_tampering_breaks_audit_chain(app, admin, db_factory):
    from app.models import AuditLog
    with db_factory() as db:
        row = db.get(AuditLog, 2)
        row.after = {"name": "edited"}
        db.commit()
    v = admin.get("/api/admin/audit/verify").json()
    assert v == {"ok": False, "rows_checked": 2, "broken_at_id": 2}


def test_admin_creates_user_who_must_change_password(app, admin):
    r = admin.post("/api/admin/users", json={"email": "new@example.test", "name": "New",
                                             "role": "analyst", "portfolio_ids": [2]})
    assert r.status_code == 201
    temp = r.json()["temporary_password"]
    c = login(app, "new@example.test", temp)
    assert c.get("/api/portfolios").json()["detail"] == "password_change_required"
    assert c.post("/api/auth/password", json={"current_password": temp,
                                              "new_password": "short"}).status_code == 400
    assert c.post("/api/auth/password", json={"current_password": temp,
                                              "new_password": "a-much-longer-password"}).status_code == 200
    assert [p["id"] for p in c.get("/api/portfolios").json()] == [2]


def test_broker_connect_needs_config(fm):
    assert fm.get("/api/portfolios/1/broker").json()["status"] == "mock"
    assert fm.post("/api/portfolios/1/broker/connect").status_code == 409


def test_cash_withdrawal_cannot_overdraw(fm):
    assert fm.post("/api/portfolios/1/cash", json={"kind": "withdrawal", "amount": "20000.01",
                                                   "on": "2026-12-01"}).status_code == 422
    assert fm.post("/api/portfolios/1/cash", json={"kind": "deposit", "amount": "5000",
                                                   "on": "2026-12-01"}).status_code == 201
    assert Decimal(fm.get("/api/portfolios/1").json()["valuation"]["cash"]["market_value"]) == 25000


def test_demo_mode_skips_sign_in(app, monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import get_settings
    c = TestClient(app)
    assert c.get("/api/auth/me").status_code == 401
    monkeypatch.setattr(get_settings(), "demo_no_login", True)
    me = c.get("/api/auth/me").json()
    assert (me["email"], me["demo"], me["must_change_password"]) == ("fm@example.test", True, False)
    assert c.get("/api/portfolios").status_code == 200
    assert c.post("/api/admin/users", json={}).status_code == 403  # still the fund manager's role
