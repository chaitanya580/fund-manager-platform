"""CSV import of past trades: all-or-nothing, FIFO-checked, audited, dry run by default."""

HEAD = "symbol,side,qty,price,trade_date,charges,ref\n"


def test_dry_run_then_save(fm, admin):
    csv = HEAD + "stockb,buy,5,100.5,2026-01-05,1.2,IMP-1\nSTOCKB,SELL,2,110,2026-02-05,,IMP-2\n"
    before = len(fm.get("/api/portfolios/1/trades").json())
    r = fm.post("/api/portfolios/1/trades/import", json={"csv": csv})
    assert r.status_code == 200, r.text
    assert r.json()["rows"] == 2 and r.json()["errors"] == [] and r.json()["saved"] is False
    assert len(fm.get("/api/portfolios/1/trades").json()) == before
    r = fm.post("/api/portfolios/1/trades/import", json={"csv": csv, "dry_run": False})
    assert r.json()["saved"] is True
    trades = fm.get("/api/portfolios/1/trades").json()
    assert len(trades) == before + 2
    assert {t["source"] for t in trades if t["ref"].startswith("IMP-")} == {"import"}
    assert "trade.import" in [a["action"] for a in admin.get("/api/admin/audit").json()]
    # the same refs again are refused
    r = fm.post("/api/portfolios/1/trades/import", json={"csv": csv, "dry_run": False})
    assert r.json()["saved"] is False and len(r.json()["errors"]) == 2


def test_bad_rows_save_nothing(fm):
    before = len(fm.get("/api/portfolios/1/trades").json())
    csv = HEAD + "STOCKB,BUY,5,100,2026-01-05,,X1\nSTOCKB,HOLD,5,100,2026-01-05,,X2\n" \
                 "STOCKB,BUY,-1,100,2026-01-05,,X3\nSTOCKB,BUY,1,100,2999-01-01,,X4\n"
    r = fm.post("/api/portfolios/1/trades/import", json={"csv": csv, "dry_run": False})
    assert r.json()["saved"] is False
    assert [e["line"] for e in r.json()["errors"]] == [3, 4, 5]
    assert len(fm.get("/api/portfolios/1/trades").json()) == before


def test_oversell_fails_fifo_and_missing_columns(fm, analyst):
    r = fm.post("/api/portfolios/1/trades/import",
                json={"csv": HEAD + "STOCKB,SELL,999999,100,2026-01-05,,Y1\n", "dry_run": False})
    assert r.json()["saved"] is False and "FIFO" in r.json()["errors"][0]["error"]
    assert fm.post("/api/portfolios/1/trades/import",
                   json={"csv": "symbol,qty\nA,1\n"}).status_code == 422
    assert analyst.post("/api/portfolios/1/trades/import", json={"csv": HEAD}).status_code == 403


def test_tools_preview_includes_tax(fm):
    body = {"kind": "percent_trade", "legs": [{"symbol": "STOCKA", "side": "SELL", "pct": "20"}]}
    r = fm.post("/api/portfolios/1/tools", json=body).json()
    assert r["tax"]["lines"][0]["symbol"] == "STOCKA" and r["tax"]["rule_verified"] is False
