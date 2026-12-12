"""Launch-readiness checklist and security headers (Phase 8)."""

from app.config import get_settings


def by_label(r):
    return {i["label"]: i for i in r["items"]}


def test_demo_setup_is_not_ready(admin):
    r = admin.get("/api/admin/readiness").json()
    items = by_label(r)
    assert r["ready"] is False and r["counts"]["blocked"] >= 3
    assert items["Kite Connect app configured"]["status"] == "blocked"
    assert items["EcoData connected"]["status"] == "blocked"
    assert items["Capital-gains rules verified by a CA"]["status"] == "blocked"
    assert items["Live order sending"]["status"] == "ok"  # disabled is the safe state
    assert items["SEBI registration and compliance sign-off"]["status"] == "pending"
    assert items["No sample or simulated data"]["status"] == "warn"
    assert items["Audit log integrity"]["status"] == "ok"
    assert all(i["action"] or i["status"] == "ok" for i in r["items"])


def test_demo_mode_and_live_flags_are_reported(admin, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "demo_no_login", True)
    assert by_label(admin.get("/api/admin/readiness").json())["Sign-in required"]["status"] \
        == "blocked"
    monkeypatch.setattr(s, "live_orders_enabled", True)
    monkeypatch.setattr(s, "live_authorised_users", "fm2@example.test")
    live = by_label(admin.get("/api/admin/readiness").json())["Live order sending"]
    assert live["status"] == "warn" and "fm2@example.test" in live["detail"]


def test_tax_rules_verified_clears_the_tax_block(admin):
    for r in admin.get("/api/tax-rules").json():
        assert admin.post(f"/api/tax-rules/{r['id']}/verify",
                          json={"verifier": "CA A. Sharma"}).status_code == 200
    assert by_label(admin.get("/api/admin/readiness").json())[
        "Capital-gains rules verified by a CA"]["status"] == "ok"


def test_readiness_roles(fm, analyst):
    assert fm.get("/api/admin/readiness").status_code == 200
    assert analyst.get("/api/admin/readiness").status_code == 403


def test_security_headers(fm):
    h = fm.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert h["cache-control"] == "no-store" and h["referrer-policy"] == "no-referrer"
