"""EcoData connector: configuration checks, status, and the all-or-nothing import, against a fake
EcoData server (httpx.MockTransport). No network is used."""

import json

import httpx
import pytest

from app.api import datasources
from app.config import Settings, get_settings
from app.ecodata import EcoDataClient, EcoDataConfig, EcoDataError

ENDPOINTS = {"financials": "/v1/{symbol}/fin", "events": "/v1/{symbol}/events",
             "prices": "/v1/{symbol}/prices", "profile": "/v1/{symbol}"}


def cfg(**kw) -> EcoDataConfig:
    base = dict(ecodata_url="https://eco.example", ecodata_key="k",
                ecodata_endpoints=json.dumps(ENDPOINTS))
    return EcoDataConfig.from_settings(Settings(**{**base, **kw}))


def fake(routes: dict[str, object], seen: list | None = None):
    def handler(req: httpx.Request):
        if seen is not None:
            seen.append(req)
        body = routes.get(req.url.path)
        if body is None:
            return httpx.Response(404)
        if isinstance(body, int):
            return httpx.Response(body)
        return httpx.Response(200, json=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_not_configured_lists_every_problem():
    c = EcoDataConfig.from_settings(Settings())
    assert not c.configured and len(c.problems) == 3
    assert any("documentation" in p for p in c.problems)
    bad = cfg(ecodata_url="http://eco.example", ecodata_endpoints='{"fin": "/x", "news": "/n"}')
    assert "must use https" in " ".join(bad.problems)
    assert "unknown kind 'fin'" in " ".join(bad.problems)
    assert "{symbol}" in " ".join(bad.problems)
    with pytest.raises(EcoDataError, match="not configured"):
        EcoDataClient(EcoDataConfig.from_settings(Settings()))


def test_client_sends_key_and_unwraps_data():
    seen = []
    c = EcoDataClient(cfg(), fake({"/v1/A&B/fin": {"data": [{"x": 1}]}}, seen))
    assert c.fetch("financials", "A&B") == [{"x": 1}]
    assert seen[0].headers["Authorization"] == "Bearer k"
    assert seen[0].url.raw_path == b"/v1/A%26B/fin"  # the symbol is URL-encoded
    assert c.fetch("events", "A&B") == []  # 404 = nothing for this symbol
    with pytest.raises(EcoDataError, match="no EcoData endpoint"):
        c.fetch("news", "A")
    with pytest.raises(EcoDataError, match="refused the key"):
        EcoDataClient(cfg(), fake({"/v1/A/fin": 401})).fetch("financials", "A")


@pytest.fixture
def eco(monkeypatch):
    s = get_settings()
    for k, v in dict(ecodata_url="https://eco.example", ecodata_key="k",
                     ecodata_endpoints=json.dumps(ENDPOINTS)).items():
        monkeypatch.setattr(s, k, v)

    def use(routes):
        monkeypatch.setattr(datasources, "_http_client", fake(routes))
    return use


GOOD = {
    "/v1/STOCKA/fin": [{"period_end": "2026-09-30", "period_type": "Q", "label": "Q2 FY27",
                        "revenue": "1000.5", "net_profit": "120"}],
    "/v1/STOCKA/events": [{"kind": "dividend", "event_date": "2026-08-01",
                           "title": "Final dividend Rs 5", "actual": "5"}],
    "/v1/STOCKA/prices": [{"day": "2026-12-01", "open": "100", "high": "105", "low": "99",
                           "close": "104", "volume": 1000}],
}


def test_status_not_configured_by_default(fm):
    r = fm.get("/api/data-sources").json()
    eco = r["sources"][0]
    assert eco["id"] == "ecodata" and eco["status"] == "not_configured"
    sample = next(x for x in r["sources"] if x["id"] == "sample")
    assert sample["status"] == "in_use" and sample["rows"]["companies"] >= 3
    assert fm.post("/api/data-sources/ecodata/import",
                   json={"symbols": ["STOCKA"], "kinds": ["financials"]}).status_code == 409


def test_import_dry_run_then_save_labelled_ecodata(fm, eco):
    eco(GOOD)
    body = {"symbols": ["STOCKA"], "kinds": ["financials", "events", "prices"]}
    r = fm.post("/api/data-sources/ecodata/import", json=body).json()
    assert r["valid"] == 3 and r["saved"] == 0 and r["dry_run"]
    assert fm.get("/api/data-sources").json()["sources"][0]["status"] == "connected"
    r = fm.post("/api/data-sources/ecodata/import", json={**body, "dry_run": False}).json()
    assert r["saved"] == 3 and not r["errors"]
    fins = fm.get("/api/companies/STOCKA/fundamentals").json()
    assert any(p["source"] == "ecodata" and p["label"] == "Q2 FY27" for p in fins["financials"])
    # re-import: the event is not duplicated
    r = fm.post("/api/data-sources/ecodata/import", json={**body, "dry_run": False}).json()
    assert r["duplicates"] == 1
    rows = fm.get("/api/data-sources").json()["sources"][0]["rows"]
    assert rows == {"financials": 1, "events": 1, "prices": 1}


def test_invalid_record_saves_nothing(fm, eco):
    bad = dict(GOOD)
    bad["/v1/STOCKA/prices"] = [{"day": "2026-12-01", "open": "100", "high": "90", "low": "99",
                                 "close": "104", "volume": 1000}]
    eco(bad)
    r = fm.post("/api/data-sources/ecodata/import",
                json={"symbols": ["STOCKA"], "kinds": ["financials", "prices"],
                      "dry_run": False}).json()
    assert r["saved"] == 0 and r["errors"][0]["kind"] == "prices"
    assert fm.get("/api/data-sources").json()["sources"][0]["rows"] == {}


def test_upstream_failure_is_reported(fm, eco):
    eco({"/v1/STOCKA/fin": 500})
    r = fm.post("/api/data-sources/ecodata/import",
                json={"symbols": ["STOCKA"], "kinds": ["financials"]})
    assert r.status_code == 502 and "HTTP 500" in r.json()["detail"]
    st = fm.get("/api/data-sources").json()["sources"][0]
    assert st["status"] == "error" and "500" in st["detail"]


def test_client_role_cannot_import(app):
    from tests.conftest import login
    c = login(app, "client@example.test")
    assert c.get("/api/data-sources").status_code == 403
