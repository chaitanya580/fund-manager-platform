"""Research API: labelled sample data, analytics endpoints, uploads, transcripts, commitments."""

from datetime import date, timedelta


def test_companies_list_labels_sample(fm):
    cs = {c["symbol"]: c for c in fm.get("/api/companies").json()}
    assert {"STOCKA", "STOCKB", "STOCKC"} <= set(cs)
    a = cs["STOCKA"]
    assert a["source"] == "sample" and "sample" in a["name"].lower()
    assert a["held_in"] and a["counts"]["transcripts"] == 3


def test_client_cannot_read_research(app):
    from tests.conftest import login
    c = login(app, "client@example.test")
    assert c.get("/api/companies").status_code == 403


def test_behaviour_technicals_fundamentals(fm):
    b = fm.get("/api/companies/STOCKA/behaviour").json()
    assert b["price_sources"][0]["source"] == "sample"
    assert b["reactions"] and all("reading" in r for r in b["reactions"])
    res = [r for r in b["reactions"] if r["kind"] == "results"]
    assert res[0]["surprise_pct"] is not None
    assert {k["kind"] for k in b["by_kind"]} >= {"results", "dividend", "news"}
    assert "Coincidence is not causation" in b["method"]
    t = fm.get("/api/companies/STOCKA/technicals").json()["technicals"]
    assert t["close"] == 1320.0 and t["rsi14"] is not None and t["signals"]
    f = fm.get("/api/companies/STOCKA/fundamentals").json()
    assert f["ratios"]["pe"] is not None and f["ratios"]["basis"].startswith("TTM")
    assert f["sources"][0]["source"] == "sample"
    p = fm.get("/api/companies/STOCKA/prices?days=90").json()
    assert len(p["bars"]) > 50 and all(e["date"] >= p["bars"][0]["day"] for e in p["events"])


def test_compare_and_portfolio_behaviour(fm):
    r = fm.get("/api/compare?symbols=STOCKA,STOCKB").json()
    assert r["symbols"] == ["STOCKA", "STOCKB"]
    assert r["items"][1]["segments"]["largest_share_pct"] is not None
    assert r["correlation_120d"]["STOCKA"]["STOCKA"] == 1.0
    assert fm.get("/api/compare?symbols=STOCKA").status_code == 422
    pb = fm.get("/api/portfolios/1/behaviour").json()
    assert len(pb["holdings"]) == 3 and len(pb["correlation_60d"]) == 3


def test_commitments_scorecard_and_flags(fm):
    c = fm.get("/api/commitments?symbol=STOCKA").json()
    card = c["scorecards"]["STOCKA"]
    assert card["judged"] == 2 and card["credibility_pct"] == 50.0
    assert any(f["kind"] == "revised" and "Capacity target changed from 2x" in f["message"]
               for f in card["flags"])
    cap = next(x for x in c["items"] if x["metric"] == "capacity" and x["status"] == "open")
    # a verdict needs evidence
    assert fm.patch(f"/api/commitments/{cap['id']}", json={"status": "missed"}).status_code == 422
    r = fm.patch(f"/api/commitments/{cap['id']}",
                 json={"status": "partly", "actual": "1.6", "evidence": "FY28 capacity 1.6x"})
    assert r.json()["status"] == "partly" and r.json()["reviewed_by"] == "fm@example.test"


def test_transcript_upload_extracts_candidates(fm, analyst):
    body = {"period": "Q3 FY27", "call_date": "2026-12-01",
            "text": "Thank you. We will double our store count to 400 stores by March 2028. "
                    "Margins were stable this quarter."}
    r = analyst.post("/api/companies/STOCKC/transcripts", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["candidates"] == 1 and r.json()["summary"]
    assert analyst.post("/api/companies/STOCKC/transcripts", json=body).status_code == 409
    full = fm.get(f"/api/transcripts/{r.json()['id']}").json()
    assert [s["commitment"] for s in full["statements"]] == [False, True, False]
    items = fm.get("/api/commitments?symbol=STOCKC&status=candidate").json()["items"]
    assert items[0]["due_by"] == "2028-03-31" and items[0]["extracted_by"] == "rules"
    assert fm.delete(f"/api/transcripts/{r.json()['id']}").json()["ok"]


def test_upload_events_dry_run_then_save(fm):
    d = (date.today() - timedelta(days=20)).isoformat()
    csv = ("symbol,kind,event_date,title,metric,expected,actual\n"
           f"STOCKB,results,{d},Results beat,eps,7,8\n"
           f"STOCKB,bogus,{d},Bad row,,,\n")
    r = fm.post("/api/research/upload", json={"kind": "events", "csv": csv}).json()
    assert r["rows"] == 1 and r["errors"][0]["line"] == 3 and not r["saved"]
    good = csv.splitlines()[0] + "\n" + csv.splitlines()[1] + "\n"
    r = fm.post("/api/research/upload", json={"kind": "events", "csv": good, "dry_run": False})
    assert r.json()["saved"]
    evs = fm.get("/api/companies/STOCKB/events").json()
    assert any(e["title"] == "Results beat" and e["source"] == "upload" for e in evs)


def test_company_edit_and_report(fm, admin):
    r = fm.put("/api/companies/NEWCO", json={"name": "New Co", "sector": "IT",
                                             "business_model": "Services"})
    assert r.json()["source"] == "manual"
    rep = fm.get("/api/companies/STOCKA/report.md").text
    assert rep.startswith("# Alpha Industrial Works (sample)") and "Sample data" in rep
    assert "## Management commitments" in rep and "revised" in rep
    nr = fm.get("/api/companies/NEWCO/report.md").text
    assert "_No price history stored._" in nr and "_No commitments recorded._" in nr
    assert "company.update" in [a["action"] for a in admin.get("/api/admin/audit").json()]
