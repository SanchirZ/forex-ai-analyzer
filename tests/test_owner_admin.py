"""C3-2: owner and admins are separate roles, owner/admin logins last 12 hours, and the owner can
end every admin session at once. Users' logins are not affected. No network, no MongoDB."""
import base64
import hashlib
import hmac
import json
import time

import pytest

import accounts
from conftest import OWNER_KEY

ADMIN = "boss@example.com"
USER = "client@example.com"
PW = "correct-horse-1"


def h(tok, ip="198.51.100.140"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


def body(tok):
    b = tok.split(".")[0]
    return json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))


@pytest.fixture
def team(api):
    """owner token, a DB admin's token, a user's token."""
    owner = api.owner_token()
    api.verify_email(api.register(ADMIN), ADMIN)
    assert api.client.post("/admin/users/admin", json={"login": ADMIN, "admin": True}, headers=h(owner)).status_code == 200
    admin = api.login(ADMIN, PW, ip="198.51.100.141").json()["token"]
    user = api.register(USER, ip="198.51.100.142")
    return {"owner": owner, "admin": admin, "user": user}


def test_token_lifetimes(api, team):
    now = time.time()
    for who in ("owner", "admin"):
        b = body(team[who])
        assert b["e"] - now <= 12 * 3600 + 5 and "ae" in b
    b = body(team["user"])
    assert b["e"] - now > 59 * 86400 and "ae" not in b


def test_roles_in_public(api, team):
    roles = {k: api.client.get("/auth/me", headers=h(t)).json()["user"]["role"] for k, t in team.items()}
    assert roles == {"owner": "owner", "admin": "admin", "user": "user"}


def _sign(data):
    b = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(accounts.secret(), b.encode(), hashlib.sha256).digest()[:18]
    return b + "." + base64.urlsafe_b64encode(sig).decode().rstrip("=")


def test_long_admin_tokens_refused(api, team):
    """A 60-day owner/admin token (as issued before C3-2) no longer works; a user's does."""
    uid = api.db["users"].find_one({"email": ADMIN})["_id"]
    tv = api.db["users"].find_one({"email": ADMIN}).get("tv", 0)
    long_admin = _sign({"u": uid, "v": tv, "e": int(time.time()) + 60 * 86400, "ae": accounts.admin_epoch()})
    long_owner = _sign({"u": "admin", "v": accounts.admin_ver(), "e": int(time.time()) + 60 * 86400})
    for tok in (long_admin, long_owner):
        assert api.client.get("/auth/me", headers=h(tok)).status_code == 401
        assert api.client.get("/admin/users", headers=h(tok)).status_code == 401
    assert api.client.get("/auth/me", headers=h(team["user"])).status_code == 200


def test_expired_admin_token_refused(api, team, monkeypatch):
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 12 * 3600 + 10)
    assert api.client.get("/admin/users", headers=h(team["admin"])).status_code == 401
    assert api.client.get("/admin/users", headers=h(team["owner"])).status_code == 401
    assert api.client.get("/auth/me", headers=h(team["user"])).status_code == 200


OWNER_ONLY = [
    ("POST", "/admin/users/admin", {"login": USER, "admin": True}),
    ("POST", "/admin/users/delete", {"login": USER}),
    ("GET", "/admin/push", None),
    ("GET", "/admin/audit", None),
    ("POST", "/admin/sessions/revoke", {}),
]


def call(api, method, path, data, headers):
    return api.client.get(path, headers=headers) if method == "GET" else api.client.post(path, json=data, headers=headers)


def test_admin_cannot_do_owner_actions(api, team):
    for method, path, data in OWNER_ONLY:
        r = call(api, method, path, data, h(team["admin"]))
        assert r.status_code == 403, path
        assert call(api, method, path, data, h(team["user"])).status_code == 401, path
    assert api.db["users"].find_one({"email": USER}) is not None             # not deleted
    assert not api.db["users"].find_one({"email": USER}).get("admin")         # not promoted
    assert api.db["meta"].find_one({"_id": "admin_epoch"}) is None            # sessions not ended


def test_admin_can_do_admin_work(api, team):
    a = h(team["admin"])
    assert api.client.get("/admin/users", headers=a).status_code == 200
    assert api.client.post("/admin/users/plan", json={"login": USER, "plan": "pro", "days": 30}, headers=a).status_code == 200
    assert api.client.post("/admin/users/password", json={"login": USER, "password": "support-set-1"},
                           headers=a).status_code == 200
    assert api.client.post("/warroom/command", json={"task": "x"}, headers=a).status_code == 200
    e = [e for e in api.audit() if e["action"] == "user_plan"][-1]
    assert e["actor"] == api.db["users"].find_one({"email": ADMIN})["_id"] and e["via"] == "token"


def test_admin_cannot_set_an_admins_password(api, team):
    pw_before = api.db["users"].find_one({"email": ADMIN})["pw"]
    r = api.client.post("/admin/users/password", json={"login": ADMIN, "password": "takeover-123"}, headers=h(team["admin"]))
    assert r.status_code == 403
    assert api.db["users"].find_one({"email": ADMIN})["pw"] == pw_before
    (e,) = [e for e in api.audit() if e["action"] == "user_password"]
    assert e["status"] == "error" and e["error"] == "403"
    r = api.client.post("/admin/users/password", json={"login": ADMIN, "password": "owner-set-123"}, headers=h(team["owner"]))
    assert r.status_code == 200


def test_owner_with_admin_key_is_owner(api, team):
    k = {"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": "198.51.100.143"}
    assert api.client.get("/admin/audit", headers=k).status_code == 200


def test_revoke_ends_every_admin_session_but_not_users(api, team):
    r = api.client.post("/admin/sessions/revoke", json={}, headers=h(team["owner"]))
    assert r.status_code == 200
    for who in ("owner", "admin"):
        assert api.client.get("/admin/users", headers=h(team[who])).status_code == 401, who
        assert api.client.get("/auth/me", headers=h(team[who])).status_code == 401, who
    assert api.client.get("/auth/me", headers=h(team["user"])).status_code == 200
    (e,) = [e for e in api.audit() if e["action"] == "admin_sessions_revoke"]
    assert e["status"] == "ok" and e["actor"] == "owner"
    owner = api.owner_token(ip="198.51.100.144")                              # logging in again works
    assert api.client.get("/admin/users", headers=h(owner)).status_code == 200
    admin = api.login(ADMIN, PW, ip="198.51.100.145").json()["token"]
    assert api.client.get("/admin/users", headers=h(admin)).status_code == 200


def test_revoke_reaches_other_servers_at_once(api, team):
    """Another server ended the admin sessions (only MongoDB changed): refused here at once."""
    assert api.client.get("/admin/users", headers=h(team["admin"])).status_code == 200   # warm
    api.db["meta"].update_one({"_id": "admin_epoch"}, {"$inc": {"n": 1}}, upsert=True)
    assert api.client.get("/admin/users", headers=h(team["admin"])).status_code == 401
    assert api.client.get("/admin/users", headers=h(team["owner"])).status_code == 401


def test_revoke_refused_without_audit(api, team):
    import fakedb
    api.db["audit"].fail = fakedb.ServerSelectionTimeoutError("down")
    assert api.client.post("/admin/sessions/revoke", json={}, headers=h(team["owner"])).status_code == 503
    assert api.db["meta"].find_one({"_id": "admin_epoch"}) is None
    assert api.client.get("/admin/users", headers=h(team["admin"])).status_code == 200
