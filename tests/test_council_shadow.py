"""Council shadow mode: admin-only routes, kill switch, separate storage, duplicate snapshots, and
no effect on Premium, /analyze, push or the War Room. In-memory database (tests/fakedb.py), no
network; market data comes from the REAL XAUUSD fixtures.

Run: python -m pytest tests/test_council_shadow.py
"""
import json

import pytest

from conftest import OWNER_KEY
from council import runner, store
from council import snapshot as S
from council_helpers import open_at, HG_LONG, load

ROUTES = [("GET", "/council/state", None), ("GET", "/council/runs", None), ("GET", "/council/run?id=x", None),
          ("GET", "/council/snapshot?key=x", None), ("GET", "/council/candidates", None),
          ("POST", "/council/run", {}),
          ("POST", "/council/switch", {"enabled": False})]


def call(api, method, path, body=None, ip="198.51.100.9", **headers):
    headers["X-Forwarded-For"] = ip
    if method == "GET":
        return api.client.get(path, headers=headers)
    return api.client.post(path, json=body, headers=headers)


def bearer(tok):
    return {"Authorization": "Bearer " + tok}


@pytest.fixture
def feed(monkeypatch):
    """The Council reads the REAL fixture through main's functions; time is pinned to the fixture."""
    candles, now = load(HG_LONG)
    calls = {"market": 0}

    def market_signals(symbol):
        calls["market"] += 1
        return now, candles, [{"t": now - 1800, "tf": "15m", "kind": "pb", "dir": 1, "entry": 1.0, "sl": 0.5}]
    monkeypatch.setitem(runner._deps, "market_signals", market_signals)
    monkeypatch.setitem(runner._deps, "get_price", lambda symbol: {"price": candles["5m"][-1]["c"], "price_as_of": "fixture"})
    monkeypatch.setitem(runner._deps, "get_news", lambda: [])
    monkeypatch.setitem(runner._deps, "news_status", lambda: {"status": "ok"})
    monkeypatch.setattr(runner, "_clock", lambda: now)
    return calls


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(runner.ENV, "1")


# ---------------------------------------------------------------- authorization
def test_every_council_route_is_listed_here(api):
    paths = {r.path for r in api.main.app.routes if getattr(r, "path", "").startswith("/council")}
    assert paths == {p.split("?")[0] for _, p, _ in ROUTES}


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_anonymous_is_refused(api, method, path, body):
    assert call(api, method, path, body).status_code == 401


def test_regular_and_premium_users_are_refused(api):
    tok = api.register("user@example.com")
    prem = api.register("rich@example.com")
    r = api.client.post("/admin/users/plan", json={"login": "rich@example.com", "plan": "premium", "days": 30},
                        headers={**bearer(api.owner_token()), "X-Forwarded-For": "198.51.100.1"})
    assert r.status_code == 200
    for t in (tok, prem):
        for method, path, body in ROUTES:
            assert call(api, method, path, body, **bearer(t)).status_code == 401, path


def test_wrong_admin_key_is_refused_and_counted(api):
    for i, (method, path, body) in enumerate(ROUTES):
        assert call(api, method, path, body, ip=f"203.0.113.{i + 1}", **{"X-Admin-Key": "wrong"}).status_code == 401
    assert any(e["action"] == "admin_key" and e["status"] == "failed" for e in api.audit())


def test_owner_key_and_owner_token_are_accepted(api):
    assert call(api, "GET", "/council/state", **{"X-Admin-Key": OWNER_KEY}).status_code == 200
    assert call(api, "GET", "/council/state", **bearer(api.owner_token())).status_code == 200


# ---------------------------------------------------------------- off by default
def test_disabled_by_default(api, feed):
    h = bearer(api.owner_token())
    st = call(api, "GET", "/council/state", **h).json()
    assert st["enabled"] is False and st["env_enabled"] is False and "shadow" in st["mode"]
    assert call(api, "POST", "/council/run", {}, **h).status_code == 409
    assert feed["market"] == 0 and not api.db["council_runs"].docs
    assert runner.start() is False                                  # no background loop either


def test_auto_loop_needs_both_flags(monkeypatch, on):
    assert runner.start() is False                                  # COUNCIL_SHADOW_AUTO not set


# ---------------------------------------------------------------- a run
def test_admin_run_is_stored_separately_and_audited(api, feed, on, monkeypatch):
    import push
    import warroom
    sent = []
    monkeypatch.setattr(push, "broadcast", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(warroom, "submit", lambda *a, **k: sent.append(a))
    h = bearer(api.owner_token())
    before = {k: dict(v.docs) for k, v in api.db.colls.items()}
    r = call(api, "POST", "/council/run", {}, **h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "done" and body["run"]["decision"]["decision"] == "LONG"
    run = body["run"]
    assert run["shadow_only"] is True and run["trigger"] == "admin"
    assert set(run["reports"]) == {"soros_inspired", "ptj_inspired", "druckenmiller_inspired", "brooks_inspired",
                                   "raschke_inspired"}
    assert run["rule_versions"]["brooks_inspired"].startswith("price-action-")
    assert run["snapshot_taken_at"] == load(HG_LONG)[1] and run["snapshot_meta"]["data_status"]["15m"]["status"] == "OK"
    assert run["existing_signal"]["engine_latest_signal"]["kind"] == "pb"          # comparison only
    assert len(api.db["council_runs"].docs) == 1 and len(api.db["council_snapshots"].docs) == 1
    assert sent == []                                                             # no push, no War Room
    entry = [e for e in api.audit() if e["action"] == "council_run"][-1]
    assert entry["status"] == "ok" and entry["params"]["kind"] == "done"
    changed = {k for k, v in api.db.colls.items() if v.docs != before.get(k, {})}
    # nothing else was written (council_candidates: the new shadow old-vs-candidate collection)
    assert {"council_runs", "council_snapshots", "audit"} <= changed <= {"council_runs", "council_snapshots",
                                                                         "audit", "council_candidates"}
    assert set(run["evidence"]) == {"data_quality_analyst", "volume_profile_analyst", "order_flow_analyst"}
    assert run["evidence"]["order_flow_analyst"]["status"] == "DATA_UNAVAILABLE"
    text = json.dumps(run)
    assert OWNER_KEY not in text and "confidence" not in text.lower()


def test_same_snapshot_is_processed_once(api, feed, on):
    h = bearer(api.owner_token())
    first = call(api, "POST", "/council/run", {}, **h).json()
    second = call(api, "POST", "/council/run", {}, **h).json()
    assert first["status"] == "done" and second["status"] == "duplicate" and first["id"] == second["id"]
    assert len(api.db["council_runs"].docs) == 1


def test_claim_happens_before_the_agents_run(api, monkeypatch):
    candles, now = load(HG_LONG)
    s = S.build(candles, now, market_open=open_at(now), news=[], news_status="ok")
    ran = []
    monkeypatch.setattr(runner, "run_agents", lambda snap: ran.append(1) or {})
    store.claim(runner.run_key(s), {"created_at": now})               # another worker holds this snapshot
    res = runner.process(s)
    assert res["status"] == "duplicate" and ran == []


def test_new_closed_candle_is_a_new_run(api, feed, on, monkeypatch):
    h = bearer(api.owner_token())
    a = call(api, "POST", "/council/run", {}, **h).json()
    candles, now = load(HG_LONG)
    monkeypatch.setitem(runner._deps, "market_signals", lambda symbol: (now, {**candles, "5m": candles["5m"][:-1]}, []))
    b = call(api, "POST", "/council/run", {}, **h).json()
    assert a["id"] != b["id"] and len(api.db["council_runs"].docs) == 2


def test_runs_listing_and_details(api, feed, on):
    h = bearer(api.owner_token())
    res = call(api, "POST", "/council/run", {}, **h).json()
    runs = call(api, "GET", "/council/runs", **h).json()["runs"]
    assert runs[0]["id"] == res["id"] and runs[0]["decision"] == "LONG" and runs[0]["experimental"] is True
    assert call(api, "GET", f"/council/run?id={res['id']}", **h).json()["decision"]["reason_code"] == "all_checks_passed"
    snap = call(api, "GET", f"/council/snapshot?key={res['run']['snapshot_key']}", **h).json()
    assert len(snap["candles"]["15m"]) == res["run"]["snapshot_meta"]["data_status"]["15m"]["bars"]
    assert call(api, "GET", "/council/run?id=nope", **h).status_code == 404
    assert call(api, "GET", "/council/snapshot?key=nope", **h).status_code == 404


def test_feed_failure_is_stored_as_wait(api, on, monkeypatch, feed):
    def down(symbol):
        raise TimeoutError
    monkeypatch.setitem(runner._deps, "market_signals", down)
    body = call(api, "POST", "/council/run", {}, **bearer(api.owner_token())).json()
    assert body["status"] == "done" and body["run"]["decision"]["decision"] == "WAIT"
    assert body["run"]["decision"]["reason_code"] == "data"


# ---------------------------------------------------------------- kill switch
def test_any_admin_can_switch_off_only_the_owner_on(api, feed, on):
    api.verify_email(api.register("boss@example.com"), "boss@example.com")
    owner = bearer(api.owner_token())
    assert call(api, "POST", "/admin/users/admin", {"login": "boss@example.com", "admin": True}, **owner).status_code == 200
    boss = bearer(api.login("boss@example.com", "correct-horse-1").json()["token"])
    r = call(api, "POST", "/council/switch", {"enabled": False}, **boss)
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert call(api, "POST", "/council/run", {}, **boss).status_code == 409          # off at once
    assert feed["market"] == 0
    assert call(api, "POST", "/council/switch", {"enabled": True}, **boss).status_code == 403
    assert call(api, "POST", "/council/switch", {"enabled": True}, **owner).json()["enabled"] is True
    assert call(api, "POST", "/council/run", {}, **boss).status_code == 200
    acts = [(e["action"], e["params"].get("kind")) for e in api.audit() if e["action"] == "council_switch"]
    assert sorted(acts) == [("council_switch", "off"), ("council_switch", "on")]   # same-second ids: unordered


@pytest.mark.parametrize("body", [{}, {"enabled": "false"}, {"enabled": 0}])
def test_switch_needs_a_boolean(api, body):
    assert call(api, "POST", "/council/switch", body, **bearer(api.owner_token())).status_code == 400


def test_switch_off_while_fetching_stops_the_run(api, on, feed, monkeypatch):
    candles, now = load(HG_LONG)

    def slow_feed(symbol):
        store.set_switch(False, "owner")                            # switched off during the fetch
        return now, candles, []
    monkeypatch.setitem(runner._deps, "market_signals", slow_feed)
    assert runner.run_once()["status"] == "disabled"
    assert not api.db["council_runs"].docs


def test_env_off_beats_the_switch(api, feed, monkeypatch):
    monkeypatch.setenv(runner.ENV, "0")
    store.set_switch(True, "owner")
    assert runner.enabled() is False and runner.run_once()["status"] == "disabled"


# ---------------------------------------------------------------- no effect on users
def test_premium_and_analyze_are_unchanged_by_the_council(api, feed, on, monkeypatch):
    import main
    from test_analyzer import UP, candles as mk
    tok = api.register("analyst@example.com")
    owner = bearer(api.owner_token())
    assert call(api, "POST", "/admin/users/plan", {"login": "analyst@example.com", "plan": "premium", "days": 30},
                **owner).status_code == 200
    monkeypatch.setattr(main, "get_candles", lambda tf, symbol="xau", pages=1: mk(UP, tf))
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)
    h = bearer(tok)

    def strip(d):
        return {k: v for k, v in d.items() if k not in ("time", "updated", "age_sec", "generated", "now")}
    before = api.client.get("/analyze?symbol=xau", headers=h)
    assert call(api, "POST", "/council/run", {}, **owner).json()["status"] == "done"
    after = api.client.get("/analyze?symbol=xau", headers=h)
    assert before.status_code == after.status_code == 200
    assert strip(before.json()) == strip(after.json())
    assert "council" not in after.text.lower()
    assert api.client.get("/auth/me", headers=h).json()["user"]["plan"]["plan"] == "premium"
