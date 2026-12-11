"""Tax rules (versioned, verifiable) and estimate endpoints."""

from decimal import Decimal as D


def test_rules_seeded_unverified(fm):
    rules = fm.get("/api/tax-rules").json()
    assert [r["name"] for r in rules][0] == "India listed equity, from 23 Jul 2024"
    assert all(r["verified_by"] is None for r in rules)
    assert D(rules[0]["stcg_rate_pct"]) == 20 and D(rules[0]["ltcg_exemption"]) == 125000


def test_add_and_verify_rule(fm, admin, analyst):
    body = {"name": "Test rule", "effective_from": "2026-12-01", "long_term_min_days": 365,
            "stcg_rate_pct": "25", "ltcg_rate_pct": "15", "ltcg_exemption": "150000",
            "cess_pct": "4", "source_reference": "test"}
    assert analyst.post("/api/tax-rules", json=body).status_code == 403
    r = fm.post("/api/tax-rules", json=body)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert fm.post(f"/api/tax-rules/{rid}/verify", json={"verifier": "X CA"}).status_code == 403
    r = admin.post(f"/api/tax-rules/{rid}/verify", json={"verifier": "A. Sharma, CA"})
    assert r.json()["verified_by"] == "A. Sharma, CA"
    summ = fm.get("/api/portfolios/1/tax/summary").json()
    assert summ["rule"] == "Test rule" and summ["rule_verified"] is True
    assert D(summ["rates"]["stcg_rate_pct"]) == 25
    actions = [a["action"] for a in admin.get("/api/admin/audit").json()]
    assert {"tax_rule.create", "tax_rule.verify"} <= set(actions)
    assert admin.get("/api/admin/audit/verify").json()["ok"] is True


def test_estimate_and_summary(fm):
    r = fm.get("/api/portfolios/1/tax/estimate", params={"symbol": "STOCKA", "qty": 5,
                                                         "price": "2000"})
    assert r.status_code == 200, r.text
    e = r.json()
    assert sum(p["qty"] for p in e["lots"]) == 5
    assert D(e["stcg"]) + D(e["ltcg"]) == sum(D(p["gain"]) for p in e["lots"])
    assert e["rule_verified"] is False and e["caveats"]
    assert fm.get("/api/portfolios/1/tax/estimate",
                  params={"symbol": "STOCKA", "qty": 10 ** 7, "price": "1"}).status_code == 422
    s = fm.get("/api/portfolios/1/tax/summary").json()
    assert s["fy"].startswith("FY ") and s["holdings"]
    assert all(h["short_qty"] + h["long_qty"] == h["qty"] for h in s["holdings"])


def test_proposal_impact_has_tax(fm):
    body = {"kind": "percent_trade", "legs": [{"symbol": "STOCKA", "side": "SELL", "pct": "10"}]}
    pid = fm.post("/api/portfolios/1/proposals", json={"params": body, "rationale": "trim"}).json()["id"]
    tax = fm.get(f"/api/proposals/{pid}").json()["impact"]["tax"]
    assert tax is not None and tax["lines"][0]["symbol"] == "STOCKA" and "tax" in tax
