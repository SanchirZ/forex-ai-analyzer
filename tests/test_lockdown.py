"""Public demo lockdown (lockdown.py): with PUBLIC_SIGNUP, PUBLIC_LOGIN and BILLING off nobody can
sign up, only admins log in, plans and access codes are paused, and BUY/SELL, the signal journal,
the War Room and push alerts reach admins only. Nothing is deleted or changed in the database,
and turning the switches back on restores every account as it was. No network, no real MongoDB."""
import copy
import os

import pytest

import push

USER = "client@example.com"          # a paying user from before the lockdown
ADMIN = "boss@example.com"           # an admin account (not the owner)
PW = "correct-horse-1"
SUB_USER = {"endpoint": "https://push.example.invalid/user", "keys": {"p256dh": "x", "auth": "y"}}
SUB_ADMIN = {"endpoint": "https://push.example.invalid/admin", "keys": {"p256dh": "x", "auth": "y"}}

PRIVATE = [("GET", "/signals"), ("GET", "/history"), ("GET", "/analyze"), ("GET", "/ai-analyze"),
           ("GET", "/warroom/latest")]


def h(tok, ip="198.51.100.160"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


def lock(monkeypatch, on=False):
    for name in ("PUBLIC_SIGNUP", "PUBLIC_LOGIN", "BILLING"):
        monkeypatch.setenv(name, "on" if on else "off")


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(push, "send", lambda sub, payload: out.append(sub["endpoint"]) or True)
    return out


@pytest.fixture
def site(api):
    """Built while the site is open: a Premium user with push on, and a verified admin account."""
    owner = api.owner_token()
    user = api.register(USER)
    r = api.client.post("/admin/users/plan", json={"login": USER, "plan": "premium", "days": 30}, headers=h(owner, "198.51.100.1"))
    assert r.status_code == 200, r.text
    assert api.client.post("/push/subscribe", json={"subscription": SUB_USER}, headers=h(user)).status_code == 200
    api.verify_email(api.register(ADMIN), ADMIN)
    assert api.client.post("/admin/users/admin", json={"login": ADMIN, "admin": True}, headers=h(owner, "198.51.100.1")).status_code == 200
    admin = api.login(ADMIN, PW, ip="198.51.100.161").json()["token"]
    assert api.client.post("/push/subscribe", json={"subscription": SUB_ADMIN}, headers=h(admin)).status_code == 200
    return {"user": user, "admin": admin}


def snapshot(api):
    return {name: copy.deepcopy(sorted(api.db[name].docs.values(), key=lambda d: str(d["_id"])))
            for name in ("users", "push", "signals")}


def test_signup_closed_and_nothing_written(api, site, monkeypatch):
    lock(monkeypatch)
    before = snapshot(api)
    r = api.client.post("/auth/register", json={"login": "new@example.com", "password": PW},
                        headers={"X-Forwarded-For": "198.51.100.170"})
    assert r.status_code == 403 and "хаалттай" in r.json()["detail"]
    assert snapshot(api) == before


def test_only_admins_log_in(api, site, monkeypatch):
    lock(monkeypatch)
    r = api.login(USER, PW, ip="198.51.100.171")
    assert r.status_code == 403 and "token" not in r.json()
    assert api.login(USER, "wrong-password", ip="198.51.100.172").status_code == 401
    assert api.login(ADMIN, PW, ip="198.51.100.173").status_code == 200
    assert api.owner_token(ip="198.51.100.174")


def test_old_user_session_not_honoured(api, site, monkeypatch):
    lock(monkeypatch)
    assert api.client.get("/auth/me", headers=h(site["user"])).status_code == 403
    for method, path in PRIVATE:
        assert api.client.request(method, path, headers=h(site["user"])).status_code == 403, path
    assert api.client.post("/push/subscribe", json={"subscription": SUB_USER}, headers=h(site["user"])).status_code == 403


def test_private_apis_closed_to_visitors(api, site, monkeypatch):
    lock(monkeypatch)
    for method, path in PRIVATE:
        r = api.client.request(method, path)
        assert r.status_code == 401, path
        assert "entry" not in r.text and "sl" not in r.json()
    assert api.client.get("/warroom/state").status_code == 401
    assert api.client.get("/admin/trades").status_code == 401


def test_admin_keeps_everything(api, site, monkeypatch):
    lock(monkeypatch)
    assert api.client.get("/auth/me", headers=h(site["admin"])).json()["user"]["admin"] is True
    assert api.client.get("/history", headers=h(site["admin"])).status_code == 200
    assert api.client.get("/warroom/latest", headers=h(site["admin"])).status_code == 200
    assert api.client.get("/warroom/state", headers=h(site["admin"])).status_code == 200
    owner = api.owner_token(ip="198.51.100.175")
    found = api.client.get("/admin/users", params={"q": "client"}, headers=h(owner, "198.51.100.175")).json()["users"]
    assert found and found[0]["plan"]["plan"] == "premium"            # the stored plan is still shown to admins


def test_plans_and_codes_paused(api, site, monkeypatch):
    lock(monkeypatch)
    d = api.client.get("/plans").json()
    assert d["plans"] == [] and d["demo"] is True and d["billing"] is False and d["signup"] is False
    assert "price" not in str(d)
    assert api.client.get("/license", headers={"X-Access-Code": "AAAAA-BBBBB-CCCCC-DDDDD"}).status_code == 403
    assert api.client.get("/signals", headers={"X-Access-Code": "AAAAA-BBBBB-CCCCC-DDDDD"}).status_code == 401


def test_password_reset_only_for_admins(api, site, monkeypatch):
    lock(monkeypatch)
    before = snapshot(api)
    api.mailbox.clear()
    r = api.client.post("/auth/forgot", json={"login": USER}, headers={"X-Forwarded-For": "198.51.100.176"})
    assert r.json() == {"sent": "email"}                               # same answer as an unknown address
    assert api.mailbox == [] and snapshot(api) == before               # nothing sent, nothing stored
    r = api.client.post("/auth/reset", json={"login": USER, "code": "123456", "password": "new-password-9"},
                        headers={"X-Forwarded-For": "198.51.100.177"})
    assert r.status_code == 400 and snapshot(api) == before
    assert api.client.post("/auth/forgot", json={"login": ADMIN}, headers={"X-Forwarded-For": "198.51.100.178"}).json() == {"sent": "email"}
    assert [m["to"] for m in api.mailbox] == [ADMIN]


def test_push_reaches_admins_only_and_keeps_subscriptions(api, site, monkeypatch, sent):
    lock(monkeypatch)
    before = snapshot(api)
    assert push.broadcast({"title": "t"}, 1.0) == 1 and sent == [SUB_ADMIN["endpoint"]]
    assert snapshot(api)["push"] == before["push"]


def test_switches_back_on_restore_everything(api, site, monkeypatch, sent):
    before = snapshot(api)
    lock(monkeypatch)
    api.login(USER, PW, ip="198.51.100.179")
    api.client.post("/auth/register", json={"login": "new@example.com", "password": PW}, headers={"X-Forwarded-For": "198.51.100.180"})
    push.broadcast({"title": "t"}, 1.0)
    assert snapshot(api)["users"] == before["users"] and snapshot(api)["push"] == before["push"]
    lock(monkeypatch, on=True)
    assert api.client.get("/auth/me", headers=h(site["user"])).json()["user"]["plan"]["plan"] == "premium"
    assert api.client.get("/history", headers=h(site["user"])).status_code == 200
    sent.clear()
    assert push.broadcast({"title": "t"}, 1.0) == 2
    assert api.client.get("/plans").json()["plans"]


def test_default_is_locked(monkeypatch):
    import lockdown
    for name in ("PUBLIC_SIGNUP", "PUBLIC_LOGIN", "BILLING"):
        monkeypatch.delenv(name, raising=False)
    assert lockdown.state() == {"signup": False, "public_login": False, "billing": False, "demo": True}


# ---------------------------------------------------------------- the page
PAGE = open(os.path.join(os.path.dirname(__file__), "..", "index.html"), encoding="utf-8").read()


def test_page_hides_sales_and_signals_in_demo():
    for sel in ("#plan-btn", "#plan-card", "#setup-card", ".journal-card", "#rules-card", "#sig-toggle",
                "#sig-stats", '#tabs button[data-view="history"]', "#push-card", "#overall"):
        assert f"body.demo {sel}" in PAGE, sel
    assert 'id="rules-card"' in PAGE and 'id="demo-badge"' in PAGE
    assert 'if(demoView()&&["plans","pay","register","code","account"].includes(view))view="closed";' in PAGE
    assert "if(demoView())return;" in PAGE                             # journal not fetched for visitors
    assert '(v==="history"&&demoView())' in PAGE
    assert "const DEMO={on:true" in PAGE                               # nothing for sale until the server answers


# ---------------------------------------------------------------- every route, every way in
# Routes a visitor may still use in the demo; everything else must refuse a visitor and an old
# user session (no 2xx), whatever the method, headers or parameters.
PUBLIC_ROUTES = {"/", "/health", "/news", "/price", "/candles", "/plans", "/push/key", "/push/unsubscribe",
                 "/push/status", "/auth/login", "/auth/forgot", "/auth/reset", "/cron/push",
                 # FastAPI's own API description: endpoint names only, no signals or journal (turning it
                 # off in production is a separate decision)
                 "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def _routes(api):
    for r in api.main.app.routes:
        for m in sorted(getattr(r, "methods", None) or ()):
            if m in ("GET", "POST") and r.path not in PUBLIC_ROUTES:
                yield m, r.path


def test_every_private_route_refuses_visitors_and_old_sessions(api, site, monkeypatch):
    import datastore
    monkeypatch.setattr(datastore, "_fetch", lambda path: {"signals": [{"entry": 1, "sl": 0.5}]})
    datastore.clear()
    lock(monkeypatch)
    routes = list(_routes(api))
    assert len(routes) > 30 and ("GET", "/journal") in routes and ("GET", "/rules") in routes
    ways = {"visitor": {}, "old user session": h(site["user"]),
            "old access code": {"X-Access-Code": "AAAAA-BBBBB-CCCCC-DDDDD"},
            "query token": {}}
    for way, headers in ways.items():
        for method, path in routes:
            params = {"token": site["user"], "key": "x"} if way == "query token" else None
            r = api.client.request(method, path, headers=headers, params=params, json={})
            assert r.status_code >= 400, f"{way}: {method} {path} -> {r.status_code}"
            assert '"entry"' not in r.text and '"sl"' not in r.text, f"{way}: {method} {path} leaked levels"


def test_journal_rules_status_for_admins_only(api, site, monkeypatch):
    import datastore
    import rules_text
    monkeypatch.setattr(datastore, "_fetch", lambda path: {"path": path})
    datastore.clear()
    lock(monkeypatch)
    for path in ("/journal", "/rules", "/admin/status"):
        assert api.client.get(path).status_code == 401, path
        assert api.client.get(path, headers=h(site["user"])).status_code == 403, path
        assert api.client.get(path, headers=h(site["admin"])).status_code == 200, path
    assert api.client.get("/journal", headers=h(site["admin"])).json() == {"path": "journal.json"}
    assert api.client.get("/admin/status", headers=h(site["admin"])).json() == {"path": "admin/status.json"}
    assert api.client.get("/rules", headers=h(site["admin"])).json()["html"] == rules_text.RULES_HTML
    # open site: journal and rules public again (as before the lockdown); the staff report stays admin-only
    lock(monkeypatch, on=True)
    assert api.client.get("/journal").status_code == 200 and api.client.get("/rules").status_code == 200
    assert api.client.get("/admin/status").status_code == 401


def test_journal_missing_and_source_down(api, site, monkeypatch):
    import datastore
    lock(monkeypatch)

    def missing(path):
        raise datastore.Missing(path)
    monkeypatch.setattr(datastore, "_fetch", missing)
    datastore.clear()
    assert api.client.get("/journal", headers=h(site["admin"])).status_code == 404

    def down(path):
        raise OSError("boom https://secret.example/token=abc")
    monkeypatch.setattr(datastore, "_fetch", down)
    r = api.client.get("/journal", headers=h(site["admin"]))
    assert r.status_code == 502 and "secret" not in r.text


def test_page_source_has_no_strategy_or_public_data_urls():
    import rules_text
    for needle in ("RSI(2)", "ADX", "raw.githubusercontent", "data/journal.json", "admin/status.json",
                   "Stop нь spread-ийн", "2 ATR", "TP1</b> (0.75R)"):
        assert needle not in PAGE, needle
    assert "RSI(2)" in rules_text.RULES_HTML and 'id="rules-out"' in PAGE
    assert "fetch(`${API}/rules`" in PAGE and "fetch(`${API}/journal`" in PAGE and "fetch(`${API}/admin/status`" in PAGE
