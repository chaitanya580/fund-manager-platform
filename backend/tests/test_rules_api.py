from app.services import mock_broker

GAIN = {"name": "Scale out at +15%", "params": {"type": "gain", "symbol": "STOCKA",
                                                "threshold_pct": "15", "sell_fraction": "0.25"}}


def test_rule_lifecycle(fm, fm2, analyst):
    r = analyst.post("/api/portfolios/1/rules", json=GAIN).json()
    assert (r["enabled"], r["version"], r["enable_blocked"] is not None) == (False, 1, True)
    rid = r["id"]
    assert fm.post(f"/api/rules/{rid}/enable").status_code == 409  # no back-test yet
    assert analyst.post(f"/api/rules/{rid}/backtest", json={}).status_code == 409  # no candles
    c = analyst.post("/api/portfolios/1/candles/refresh").json()
    assert c["source"] == "sample" and c["counts"]["STOCKA"] > 300
    bt = analyst.post(f"/api/rules/{rid}/backtest", json={"horizon": 20}).json()
    assert bt["data_source"] == "sample" and bt["result"]["summary"]["signals"] >= 0
    assert analyst.post(f"/api/rules/{rid}/backtests/{bt['id']}/signoff",
                        json={"comment": "ok"}).status_code == 403  # FM only
    so = fm.post(f"/api/rules/{rid}/backtests/{bt['id']}/signoff", json={"comment": "reviewed"})
    assert so.json()["enable_blocked"] is None
    assert fm.post(f"/api/rules/{rid}/enable").json()["enabled"] is True

    fired = analyst.post("/api/rules/evaluate").json()
    assert [(t["symbol"], t["outcome"]) for t in fired] == [("STOCKA", "proposal")]
    prop = fm.get(f"/api/proposals/{fired[0]['proposal_id']}").json()
    assert (prop["status"], prop["created_by"]) == ("draft", f"rule:{rid}")
    assert [(ln["symbol"], ln["qty"]) for ln in prop["lines_detail"]] == [("STOCKA", 25)]
    # Cooldown: evaluating again the same session fires nothing
    assert analyst.post("/api/rules/evaluate").json() == []
    alerts = fm.get("/api/alerts").json()
    assert "Draft proposal" in alerts[0]["message"]
    assert fm.post(f"/api/alerts/{alerts[0]['id']}/ack").json() == {"ok": True}
    assert fm.get("/api/alerts").json() == []

    # The analyst submitted the rule's draft -> analyst is the maker; FM can approve
    analyst.post(f"/api/proposals/{prop['id']}/submit", json={})
    assert fm.get(f"/api/proposals/{prop['id']}").json()["maker"] == "analyst@example.test"
    assert fm.post(f"/api/proposals/{prop['id']}/approve", json={}).status_code == 200

    # Editing makes a new version and switches it off until re-tested
    upd = analyst.put(f"/api/rules/{rid}", json={**GAIN, "params": {**GAIN["params"],
                                                                     "threshold_pct": "18"}})
    assert (upd.json()["version"], upd.json()["enabled"]) == (2, False)
    assert fm.post(f"/api/rules/{rid}/enable").status_code == 409
    old = fm.post(f"/api/rules/{rid}/backtests/{bt['id']}/signoff", json={"comment": "x"})
    assert old.status_code == 409


def test_band_rule_needs_no_backtest_and_fib_entry_sizes_with_stop(fm, analyst, db_factory):
    band = fm.post("/api/portfolios/1/rules", json={"name": "Band", "params": {"type": "band"}}).json()
    assert fm.post(f"/api/rules/{band['id']}/enable").json()["enabled"]
    # Fib entry on STOCKB: swing 400 -> 480, zone 449.44..434.40; mock LTP 450 is just above
    fibr = fm.post("/api/portfolios/1/rules", json={"name": "B fib", "params": {
        "type": "fib", "symbol": "STOCKB", "swing_low": "400", "swing_high": "480",
        "intent": "entry"}}).json()
    from app.models import RuleBacktest
    with db_factory() as db:  # sign-off shortcut for this test
        db.add(RuleBacktest(rule_id=fibr["id"], rule_version=1, params={}, data_source="test",
                            result={}, run_by="t", signed_off_by="fm2@example.test"))
        db.commit()
    assert fm.post(f"/api/rules/{fibr['id']}/enable").json()["enabled"]
    prices = dict(mock_broker().prices)
    try:
        mock_broker().prices["STOCKB"] = mock_broker().prices["STOCKB"] - 10  # 440: in zone
        fired = analyst.post("/api/rules/evaluate").json()
    finally:
        mock_broker().prices = prices
    outcomes = {t["rule_id"]: t for t in fired}
    assert outcomes[band["id"]]["outcome"] == "proposal"
    fp = fm.get(f"/api/proposals/{outcomes[fibr['id']]['proposal_id']}").json()
    assert fp["kind"] == "position_size" and fp["params"]["stop"] == "417.10"  # 417.12 rounded down to the 0.05 tick


def test_bad_rule_params_rejected(fm):
    r = fm.post("/api/portfolios/1/rules", json={"name": "x", "params": {
        "type": "fib", "symbol": "A", "swing_low": "500", "swing_high": "400", "intent": "entry"}})
    assert r.status_code == 422
    assert fm.get("/api/fib?low=1000&high=1400").json()["61.8%"] == "1152.80"
