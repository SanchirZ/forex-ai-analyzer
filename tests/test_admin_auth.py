"""Owner / admin authentication: ADMIN_KEY length, the owner token, key rotation, wrong-key limits.

Run: python -m pytest    (no network, no MongoDB: see tests/conftest.py)
"""
import base64
import hashlib
import json

import pytest

from conftest import OWNER_KEY

# (method, path, body) of every route that needs the owner or an admin
ADMIN_ROUTES = [
    ("GET", "/admin/users", None),
    ("POST", "/admin/users/plan", {"login": "a@b.mn", "plan": "pro", "days": 30}),
    ("POST", "/admin/users/admin", {"login": "a@b.mn", "admin": True}),
    ("POST", "/admin/users/delete", {"login": "a@b.mn"}),
    ("POST", "/admin/users/password", {"login": "a@b.mn", "password": "new-password-1"}),
    ("GET", "/admin/push", None),
    ("GET", "/admin/audit", None),
    ("GET", "/warroom/state", None),
    ("GET", "/warroom/meetings", None),
    ("GET", "/warroom/meeting?id=x", None),
    ("POST", "/warroom/command", {"task": "x"}),
    ("GET", "/warroom/decisions", None),
    ("GET", "/warroom/lab", None),
    ("POST", "/warroom/lab", {"name": "x"}),
    ("POST", "/warroom/lab/promote", {"id": "x", "source": "x"}),
]


def call(api, method, path, body=None, ip="198.51.100.9", **headers):
    headers["X-Forwarded-For"] = ip
    if method == "GET":
        return api.client.get(path, headers=headers)
    return api.client.post(path, json=body, headers=headers)


def bearer(tok):
    return {"Authorization": "Bearer " + tok}


def token_body(tok):
    b = tok.split(".")[0]
    return json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))


def test_owner_login_and_token(api):
    tok = api.owner_token()
    assert call(api, "GET", "/admin/users", **bearer(tok)).status_code == 200
    assert api.client.get("/auth/me", headers=bearer(tok)).json()["user"]["admin"] is True


def test_owner_token_does_not_carry_a_hash_of_the_key(api):
    v = token_body(api.owner_token())["v"]
    assert v.startswith("h") and len(v) == 25
    assert hashlib.sha256(OWNER_KEY.encode()).hexdigest()[:12] not in v
    assert OWNER_KEY not in json.dumps(token_body(api.owner_token()))


@pytest.mark.parametrize("length,ok", [(23, False), (24, True)])
def test_admin_key_minimum_length(api, monkeypatch, length, ok):
    key = "z" * length
    monkeypatch.setenv("ADMIN_KEY", key)
    r = api.login("admin", key)
    assert r.status_code == (200 if ok else 503)
    assert key not in r.text                                         # never echoed
    r = call(api, "GET", "/admin/users", **{"X-Admin-Key": key})
    assert r.status_code == (200 if ok else 503)
    r = api.client.post("/admin/codes", json={"plan": "pro", "days": 30},
                        headers={"X-Admin-Key": key, "X-Forwarded-For": "198.51.100.2"})
    assert r.status_code == (200 if ok else 503)


def test_short_key_also_kills_existing_owner_tokens(api, monkeypatch):
    tok = api.owner_token()
    monkeypatch.setenv("ADMIN_KEY", "short-key")
    assert call(api, "GET", "/admin/users", **bearer(tok)).status_code == 401


def test_sixth_wrong_owner_password_is_refused(api):
    for _ in range(5):
        assert api.login("admin", "wrong-" + "x" * 30).status_code == 401
    assert api.login("admin", "wrong-" + "x" * 30).status_code == 429
    assert api.login("admin", OWNER_KEY).status_code == 429          # blocked for this IP, right key too
    assert api.login("admin", OWNER_KEY, ip="198.51.100.77").status_code == 200   # other IPs are not


def test_wrong_x_admin_key_limit_and_successes_are_free(api):
    for _ in range(12):                                              # right key: never counted
        assert call(api, "GET", "/admin/users", **{"X-Admin-Key": OWNER_KEY}).status_code == 200
    for _ in range(5):
        assert call(api, "GET", "/admin/users", **{"X-Admin-Key": "wrong"}).status_code == 401
    assert call(api, "GET", "/admin/users", **{"X-Admin-Key": OWNER_KEY}).status_code == 429


def test_owner_login_and_admin_key_share_one_limit(api):
    for _ in range(3):
        api.login("admin", "wrong")
    for _ in range(2):
        call(api, "GET", "/admin/users", ip="198.51.100.1", **{"X-Admin-Key": "wrong"})
    assert api.login("admin", OWNER_KEY).status_code == 429


def test_rotation_old_token_and_old_key_refused_everywhere(api, monkeypatch):
    old_tok = api.owner_token()
    new_key = "rotated-owner-key-" + "n" * 20
    monkeypatch.setenv("ADMIN_KEY", new_key)
    for i, (method, path, body) in enumerate(ADMIN_ROUTES):
        assert call(api, method, path, body, **bearer(old_tok)).status_code == 401, path
        assert call(api, method, path, body, ip=f"203.0.113.{i + 1}",
                    **{"X-Admin-Key": OWNER_KEY}).status_code == 401, path
    r = api.client.post("/admin/codes", json={"plan": "pro", "days": 30},
                        headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": "203.0.113.99"})
    assert r.status_code == 401
    assert api.login("admin", OWNER_KEY, ip="203.0.113.100").status_code == 401
    assert api.login("admin", new_key, ip="203.0.113.101").status_code == 200


def test_regular_user_is_not_an_admin(api):
    tok = api.register("user@example.com")
    for method, path, body in ADMIN_ROUTES:
        assert call(api, method, path, body, **bearer(tok)).status_code == 401, path


def test_db_admin_account_acts_as_itself(api):
    api.verify_email(api.register("boss@example.com"), "boss@example.com")
    owner = api.owner_token()
    r = call(api, "POST", "/admin/users/admin", {"login": "boss@example.com", "admin": True}, **bearer(owner))
    assert r.status_code == 200
    tok = api.login("boss@example.com", "correct-horse-1").json()["token"]
    assert call(api, "GET", "/admin/users", **bearer(tok)).status_code == 200
    uid = api.db["users"].find_one({"email": "boss@example.com"})["_id"]
    assert any(e["action"] == "admin_login" and e["actor"] == uid for e in api.audit())
