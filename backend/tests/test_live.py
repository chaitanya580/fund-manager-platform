"""Live Zerodha order tickets (Phase 7). No test touches the network: the Kite adapter is driven
through httpx.MockTransport and the send path through a fake broker that records calls.

Field names in the samples below follow Zerodha's published API responses (checked against the
official pykiteconnect client and kiteconnect-mocks, Dec 2026)."""

from decimal import Decimal

import httpx
import pytest

import app.live as live_mod
from app.broker import kite
from app.broker.base import BrokerError, OrderUnknown
from app.config import Settings, get_settings
from app.services import mock_broker
from tests.test_orders import approved


@pytest.fixture(autouse=True)
def any_time(monkeypatch):
    monkeypatch.setattr(get_settings(), "paper_ignore_market_hours", True)
    prices = dict(mock_broker().prices)
    yield
    mock_broker().prices = prices


def authorise(monkeypatch, *emails):
    monkeypatch.setattr(get_settings(), "live_authorised_users", ",".join(emails))


class FakeKite:
    """Stands in for KiteBroker. Records every order request; never touches the network."""

    def __init__(self, fail=None, funds="1000000"):
        self.sent, self.fail, self.funds, self.book = [], fail, Decimal(funds), []

    def place_order(self, **kw):
        self.sent.append(kw)
        if self.fail:
            raise self.fail
        oid = str(151220000000000 + len(self.sent))
        self.book.append({"order_id": oid, "tag": kw["tag"], "status": "OPEN",
                          "filled_quantity": 0, "average_price": Decimal(0),
                          "status_message": ""})
        return oid

    def margins(self):
        return {"net": self.funds}

    def orders(self):
        return self.book


@pytest.fixture
def enabled(monkeypatch):
    """Live sending switched on with a fake broker (bypassing the start-up guard on purpose)."""
    fake = FakeKite()
    monkeypatch.setattr(get_settings(), "live_orders_enabled", True)
    monkeypatch.setattr(live_mod, "broker_for", lambda db, p: (fake, "kite"))
    authorise(monkeypatch, "fm2@example.test")
    return fake


def prepared(fm, fm2):
    pid = approved(fm, fm2)
    r = fm.post(f"/api/proposals/{pid}/live-tickets")
    assert r.status_code == 201, r.text
    return pid, r.json()


# ------------------------------------------------------------------ default: disabled
def test_disabled_by_default_nothing_is_sent(fm, fm2, admin, monkeypatch):
    st = fm.get("/api/live/status").json()
    assert st["enabled"] is False and st["validated_on_real_account"] is False
    assert any("FMP_LIVE_ORDERS_ENABLED" in r for r in st["reasons"])
    assert fm.get("/api/health").json()["live_orders"] is False

    pid, tickets = prepared(fm, fm2)
    assert [(t["symbol"], t["side"], t["qty"], t["status"], t["order_type"], t["product"])
            for t in tickets] == [("STOCKA", "SELL", 7, "PREPARED", "LIMIT", "CNC"),
                                  ("STOCKB", "BUY", 26, "PREPARED", "LIMIT", "CNC")]
    t = tickets[0]
    assert t["phrase"] == "SELL 7 STOCKA AT 1320.00" and t["tag"].isalnum()
    # idempotent
    assert [x["id"] for x in fm.post(f"/api/proposals/{pid}/live-tickets").json()] == [
        x["id"] for x in tickets]

    # nobody is authorised yet
    r = fm2.post(f"/api/live-orders/{t['id']}/confirm", json={"phrase": t["phrase"]})
    assert r.status_code == 403
    authorise(monkeypatch, "fm2@example.test")
    r = fm2.post(f"/api/live-orders/{t['id']}/confirm", json={"phrase": t["phrase"]})
    assert r.status_code == 409 and "disabled" in r.json()["detail"]
    after = fm.get(f"/api/live-orders/{t['id']}").json()
    assert after["status"] == "PREPARED" and after["broker_order_id"] is None
    assert [e["status"] for e in after["events"]] == ["PREPARED", "BLOCKED", "BLOCKED"]
    audit = [a["action"] for a in admin.get("/api/admin/audit").json()]
    assert "live.prepare" in audit and audit.count("live.blocked") == 2


def test_paper_and_live_are_exclusive(fm, fm2):
    pid, tickets = prepared(fm, fm2)
    assert fm2.post(f"/api/proposals/{pid}/send").status_code == 409
    for t in tickets:
        assert fm.post(f"/api/live-orders/{t['id']}/cancel",
                       json={"reason": "use paper"}).status_code == 200
    assert fm2.post(f"/api/proposals/{pid}/send").status_code == 200
    pid2 = approved(fm, fm2)
    fm2.post(f"/api/proposals/{pid2}/send")
    assert fm.post(f"/api/proposals/{pid2}/live-tickets").status_code == 409


def test_prepare_rules(fm, fm2, analyst):
    from tests.test_proposals import make
    pid = make(fm)
    assert fm.post(f"/api/proposals/{pid}/live-tickets").status_code == 409  # not approved
    pid = approved(fm, fm2)
    assert analyst.post(f"/api/proposals/{pid}/live-tickets").status_code == 403


# ------------------------------------------------------------------ gates when enabled
def test_confirmation_gates(fm, fm2, enabled, monkeypatch):
    _, tickets = prepared(fm, fm2)
    t = tickets[0]
    r = fm2.post(f"/api/live-orders/{t['id']}/confirm", json={"phrase": "SELL 7 STOCKA"})
    assert r.status_code == 422 and t["phrase"] in r.json()["detail"]
    authorise(monkeypatch, "fm@example.test", "fm2@example.test")
    r = fm.post(f"/api/live-orders/{t['id']}/confirm", json={"phrase": t["phrase"]})
    assert r.status_code == 409 and "second" in r.json()["detail"]  # preparer can't confirm
    assert enabled.sent == []


def test_enabled_send_then_refresh(fm, fm2, enabled):
    _, tickets = prepared(fm, fm2)
    t = tickets[0]
    r = fm2.post(f"/api/live-orders/{t['id']}/confirm", json={"phrase": t["phrase"].lower()})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "SENT" and out["broker_order_id"] == "151220000000001"
    assert out["confirmed_by"] == "fm2@example.test"
    assert enabled.sent == [{"symbol": "STOCKA", "exchange": "NSE", "side": "SELL", "qty": 7,
                             "price": Decimal("1320.0000"), "tag": t["tag"]}]
    assert [e["status"] for e in out["events"]] == ["PREPARED", "SENDING", "SENT"]
    # A second confirm cannot resend
    assert fm2.post(f"/api/live-orders/{t['id']}/confirm",
                    json={"phrase": t["phrase"]}).status_code == 409
    enabled.book[0].update(status="COMPLETE", filled_quantity=7, average_price=Decimal("1321"))
    assert fm.post("/api/portfolios/1/live-orders/refresh").json() == {"changed": 1}
    done = fm.get(f"/api/live-orders/{t['id']}").json()
    assert (done["status"], done["filled_qty"], done["avg_fill_price"]) == (
        "COMPLETE", 7, "1321.00")


def test_timeout_is_unknown_and_adopted_by_tag(fm, fm2, enabled):
    _, tickets = prepared(fm, fm2)
    t = tickets[0]
    enabled.fail = OrderUnknown("Kite did not answer: ReadTimeout")
    out = fm2.post(f"/api/live-orders/{t['id']}/confirm", json={"phrase": t["phrase"]}).json()
    assert out["status"] == "UNKNOWN" and "Do NOT resend" in out["status_message"]
    # The order did reach Kite: refresh finds it by tag and adopts its id
    enabled.book.append({"order_id": "999", "tag": t["tag"], "status": "OPEN",
                         "filled_quantity": 0, "average_price": Decimal(0),
                         "status_message": ""})
    fm.post("/api/portfolios/1/live-orders/refresh")
    got = fm.get(f"/api/live-orders/{t['id']}").json()
    assert (got["status"], got["broker_order_id"]) == ("OPEN", "999")
    assert len(enabled.sent) == 1  # never re-sent


def test_rejection_and_funds_check(fm, fm2, enabled):
    _, tickets = prepared(fm, fm2)
    sell, buy = tickets
    enabled.funds = Decimal("100")
    r = fm2.post(f"/api/live-orders/{buy['id']}/confirm", json={"phrase": buy["phrase"]})
    assert r.status_code == 409
    # Confirmed alone, the buy can't count the unexecuted sale's proceeds (conservative), and Kite
    # reports too little money: both checks fail.
    assert [c["name"] for c in r.json()["detail"]["checks"] if not c["ok"]] == ["cash", "funds"]
    enabled.fail = BrokerError("Kite 400: Insufficient holdings")
    out = fm2.post(f"/api/live-orders/{sell['id']}/confirm", json={"phrase": sell["phrase"]}).json()
    assert out["status"] == "REJECTED" and "Insufficient" in out["status_message"]


def test_kill_switch_blocks_confirmation(fm, fm2, enabled):
    _, tickets = prepared(fm, fm2)
    fm.post("/api/halts", json={"portfolio_id": 1, "reason": "stop"})
    r = fm2.post(f"/api/live-orders/{tickets[0]['id']}/confirm",
                 json={"phrase": tickets[0]["phrase"]})
    assert r.status_code == 409 and enabled.sent == []


# ------------------------------------------------------------------ start-up guard
def test_settings_refuse_unsafe_live_configs():
    with pytest.raises(ValueError, match="FMP_BROKER=kite"):
        Settings(live_orders_enabled=True)
    with pytest.raises(ValueError, match="DEMO"):
        Settings(live_orders_enabled=True, broker="kite", demo_no_login=True,
                 live_authorised_users="a@x.in")
    with pytest.raises(ValueError, match="AUTHORISED"):
        Settings(live_orders_enabled=True, broker="kite")
    ok = Settings(live_orders_enabled=True, broker="kite", live_authorised_users=" A@x.in ,b@x.in")
    assert ok.live_authorised == {"a@x.in", "b@x.in"}


def test_mock_broker_cannot_place_orders():
    assert not hasattr(mock_broker(), "place_order")


# ------------------------------------------------------------------ Kite adapter
def _client(handler):
    return httpx.Client(base_url=kite.API, transport=httpx.MockTransport(handler))


def test_kite_place_order_sends_limit_cnc_day():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"status": "success",
                                         "data": {"order_id": "151220000000000"}})
    b = kite.KiteBroker("key", "tok", client=_client(handler))
    oid = b.place_order(symbol="INFY", exchange="NSE", side="BUY", qty=3,
                        price=Decimal("1500.5"), tag="FMPL12")
    assert oid == "151220000000000"
    req = seen[0]
    assert req.method == "POST" and req.url.path == "/orders/regular"
    form = dict(x.split("=") for x in req.content.decode().split("&"))
    assert form == {"tradingsymbol": "INFY", "exchange": "NSE", "transaction_type": "BUY",
                    "order_type": "LIMIT", "quantity": "3", "product": "CNC", "price": "1500.5",
                    "validity": "DAY", "tag": "FMPL12"}
    with pytest.raises(BrokerError, match="invalid"):
        b.place_order(symbol="INFY", exchange="NSE", side="BUY", qty=3, price=Decimal(1),
                      tag="bad-tag")


@pytest.mark.parametrize("resp,exc", [
    (httpx.Response(503), OrderUnknown),
    (httpx.Response(400, json={"status": "error", "message": "Invalid price"}), BrokerError),
])
def test_kite_order_errors(resp, exc):
    b = kite.KiteBroker("k", "t", client=_client(lambda r: resp))
    with pytest.raises(exc):
        b.place_order(symbol="INFY", exchange="NSE", side="SELL", qty=1, price=Decimal(1),
                      tag="T1")


def test_kite_timeout_is_unknown():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)
    b = kite.KiteBroker("k", "t", client=_client(handler))
    with pytest.raises(OrderUnknown):
        b.place_order(symbol="INFY", exchange="NSE", side="SELL", qty=1, price=Decimal(1),
                      tag="T1")


def test_kite_positions_orders_margins_parsing():
    data = {
        "/portfolio/positions": {"net": [{
            "tradingsymbol": "INFY", "exchange": "NSE", "product": "CNC", "quantity": 5,
            "overnight_quantity": 0, "average_price": 1500.5, "last_price": 1510, "pnl": 47.5,
            "realised": 0, "unrealised": 47.5}], "day": []},
        "/orders": [{
            "order_id": "100000000000000", "status": "COMPLETE", "status_message": None,
            "tag": "FMPL1", "tradingsymbol": "INFY", "exchange": "NSE", "transaction_type": "BUY",
            "order_type": "LIMIT", "product": "CNC", "variety": "regular", "quantity": 5,
            "filled_quantity": 5, "pending_quantity": 0, "price": 1500.5, "average_price": 1500.5,
            "order_timestamp": "2026-12-10 09:18:57"}],
        "/user/margins": {"equity": {"enabled": True, "net": 99725.05, "available": {
            "cash": 245431.6, "live_balance": 99725.05, "collateral": 0}}},
    }
    b = kite.KiteBroker("k", "t", client=_client(lambda r: httpx.Response(
        200, json={"status": "success", "data": data[r.url.path]})))
    [p] = b.positions()
    assert (p["bucket"], p["symbol"], p["quantity"], p["unrealised"]) == (
        "net", "INFY", 5, Decimal("47.5"))
    [o] = b.orders()
    assert (o["order_id"], o["status"], o["tag"], o["filled_quantity"], o["status_message"]) == (
        "100000000000000", "COMPLETE", "FMPL1", 5, "")
    m = b.margins()
    assert m["net"] == Decimal("99725.05") and m["cash"] == Decimal("245431.6")


def test_broker_views_under_mock(fm):
    for view in ("positions", "orders"):
        r = fm.get(f"/api/portfolios/1/broker/{view}").json()
        assert r["source"] == "mock" and r["data"] == [] and "Mock broker" in r["note"]
        assert r["fetched_at"].endswith("Z")
    assert fm.get("/api/portfolios/1/broker/margins").json()["data"] is None
    assert fm.get("/api/portfolios/1/broker/funds").status_code == 404
