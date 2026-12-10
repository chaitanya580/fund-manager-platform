from datetime import timedelta

from app.models import Portfolio, Proposal, ReconBreak, utcnow
from tests.conftest import login

REBAL = {"params": {"kind": "rebalance"}, "rationale": "Quarterly check"}


def make(c, body=REBAL, pid=1):
    r = c.post(f"/api/portfolios/{pid}/proposals", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_maker_checker(fm, fm2, analyst):
    pid = make(fm)
    d = fm.get(f"/api/proposals/{pid}").json()
    assert d["status"] == "draft" and d["actions"] == ["submit", "cancel"]
    assert [(ln["symbol"], ln["qty"]) for ln in d["lines_detail"]] == [("STOCKA", 7), ("STOCKB", 26)]
    assert fm.post(f"/api/proposals/{pid}/submit", json={}).json() == {"status": "submitted"}
    # The maker can't approve their own proposal
    r = fm.post(f"/api/proposals/{pid}/approve", json={})
    assert r.status_code == 409 and "maker" in r.json()["detail"]
    assert analyst.post(f"/api/proposals/{pid}/approve", json={}).status_code == 409  # role
    assert fm2.post(f"/api/proposals/{pid}/approve", json={"comment": "ok"}).json() == {
        "status": "approved"}
    d = fm.get(f"/api/proposals/{pid}").json()
    assert d["ready_to_send"] and d["decided_by"] == "fm2@example.test"
    assert [e["action"] for e in d["events"]] == ["created", "submitted", "approved"]


def test_reject_needs_reason_and_is_final(fm, analyst):
    pid = make(analyst)
    analyst.post(f"/api/proposals/{pid}/submit", json={})
    assert fm.post(f"/api/proposals/{pid}/reject", json={}).status_code == 422
    assert fm.post(f"/api/proposals/{pid}/reject", json={"comment": "too small"}).json()[
        "status"] == "rejected"
    assert fm.post(f"/api/proposals/{pid}/approve", json={}).status_code == 409


def test_analyst_review_and_client_consent(app, db_factory, fm, fm2, analyst):
    with db_factory() as db:
        p = db.get(Portfolio, 1)
        p.analyst_review_required = p.client_consent_required = True
        db.commit()
    pid = make(fm)
    fm.post(f"/api/proposals/{pid}/submit", json={})
    assert fm2.post(f"/api/proposals/{pid}/approve", json={}).status_code == 409  # needs review
    assert analyst.post(f"/api/proposals/{pid}/review", json={"comment": "checked"}).json()[
        "status"] == "reviewed"
    fm2.post(f"/api/proposals/{pid}/approve", json={})
    assert not fm.get(f"/api/proposals/{pid}").json()["ready_to_send"]
    client = login(app, "client@example.test")
    assert client.post(f"/api/proposals/{pid}/consent", json={}).status_code == 200
    assert fm.get(f"/api/proposals/{pid}").json()["ready_to_send"]


def test_client_sees_only_approved(app, fm):
    pid = make(fm)
    client = login(app, "client@example.test")
    assert client.get(f"/api/proposals/{pid}").status_code == 404
    assert client.get("/api/proposals").json() == []


def test_expiry(fm, db_factory):
    pid = make(fm)
    fm.post(f"/api/proposals/{pid}/submit", json={})
    with db_factory() as db:
        db.get(Proposal, pid).expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert fm.get(f"/api/proposals/{pid}").json()["status"] == "expired"
    assert fm.get("/api/proposals").json() == []
    assert len(fm.get("/api/proposals?status=all").json()) == 1


def test_open_break_blocks_new_proposals(fm, db_factory):
    with db_factory() as db:
        db.add(ReconBreak(portfolio_id=1, kind="quantity", symbol="STOCKA", expected="100",
                          actual="90"))
        db.commit()
    r = fm.post("/api/portfolios/1/proposals", json=REBAL)
    assert r.status_code == 409 and "reconciliation" in r.json()["detail"]


def test_empty_preview_cannot_become_proposal(fm):
    r = fm.post("/api/portfolios/1/proposals", json={"params": {
        "kind": "partial_sell", "taken": {"STOCKA": 2, "STOCKC": 2}}})
    assert r.status_code == 422
