"""Every login is checked against MongoDB on every request (no copy in memory), so a change made
by ANY server (several Render instances share only the database) takes effect at once, and when
MongoDB cannot be read protected endpoints answer 503 instead of trusting an old copy.

"Another server" is simulated by changing the fake database directly, without this process's
functions: if this process relied on anything kept in memory, the old token would still work."""
import pytest

import accounts
import fakedb
from conftest import OWNER_KEY

EMAIL, PW, NEW_PW = "client@example.com", "correct-horse-1", "battery-staple-9"
ADMIN = "boss@example.com"


def h(tok, ip="198.51.100.180"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


def ok(api, tok, path="/auth/me"):
    return api.client.get(path, headers=h(tok)).status_code


@pytest.fixture
def user(api):
    owner = api.owner_token()
    tok = api.register(EMAIL)
    assert api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30},
                           headers=h(owner, "198.51.100.1")).status_code == 200
    assert ok(api, tok) == 200 and ok(api, tok, "/history") == 200        # used: any cache would be warm now
    return {"owner": owner, "tok": tok, "uid": api.db["users"].find_one({"email": EMAIL})["_id"]}


@pytest.fixture
def admin(api, user):
    api.verify_email(api.register(ADMIN, ip="198.51.100.181"), ADMIN)
    assert api.client.post("/admin/users/admin", json={"login": ADMIN, "admin": True},
                           headers=h(user["owner"], "198.51.100.1")).status_code == 200
    tok = api.login(ADMIN, PW, ip="198.51.100.182").json()["token"]
    assert ok(api, tok, "/admin/users") == 200
    return tok


# ----------------------------------------------------- changes made on another server
def test_deleted_on_another_server(api, user):
    api.db["users"].delete_one({"_id": user["uid"]})
    assert ok(api, user["tok"]) == 401 and ok(api, user["tok"], "/history") == 401


def test_password_changed_on_another_server(api, user):
    api.db["users"].update_one({"_id": user["uid"]}, {"$inc": {"tv": 1}})
    assert ok(api, user["tok"]) == 401 and ok(api, user["tok"], "/history") == 401


def test_plan_removed_on_another_server(api, user):
    api.db["users"].update_one({"_id": user["uid"]}, {"$set": {"plan": None, "plan_expires": None}})
    assert ok(api, user["tok"]) == 200 and ok(api, user["tok"], "/history") == 401


def test_admin_rights_removed_on_another_server(api, admin):
    api.db["users"].update_one({"email": ADMIN}, {"$set": {"admin": False}})
    assert ok(api, admin, "/admin/users") == 401


def test_admin_epoch_raised_on_another_server(api, user, admin):
    api.db["meta"].update_one({"_id": "admin_epoch"}, {"$inc": {"n": 1}}, upsert=True)
    assert ok(api, admin, "/admin/users") == 401 and ok(api, user["owner"], "/admin/users") == 401
    assert ok(api, user["tok"]) == 200                                    # users are not affected


# ----------------------------------------------------- the actions themselves
def test_delete_then_sign_up_again(api, user):
    assert api.client.post("/admin/users/delete", json={"login": EMAIL},
                           headers=h(user["owner"], "198.51.100.1")).status_code == 200
    assert ok(api, user["tok"]) == 401 and api.login(EMAIL, PW).status_code == 401
    new = api.register(EMAIL, ip="198.51.100.183")
    assert ok(api, user["tok"]) == 401                                    # old token: not the new account
    assert api.client.get("/auth/me", headers=h(new)).json()["user"]["plan"] is None
    assert ok(api, new, "/history") == 401                                # the old plan is gone


def test_password_change_ends_other_logins(api, user):
    other = api.login(EMAIL, PW, ip="198.51.100.184").json()["token"]
    r = api.client.post("/auth/password", json={"old": PW, "new": NEW_PW},
                        headers=h(user["tok"]))
    assert r.status_code == 200, r.text
    assert ok(api, other) == 401 and ok(api, user["tok"]) == 401
    assert api.login(EMAIL, NEW_PW, ip="198.51.100.185").status_code == 200


def test_password_reset_ends_logins(api, user):
    assert api.client.post("/auth/forgot", json={"login": EMAIL}, headers={"X-Forwarded-For": "198.51.100.186"}).status_code == 200
    code = api.last_code(EMAIL)
    r = api.client.post("/auth/reset", json={"login": EMAIL, "code": code, "password": NEW_PW},
                        headers={"X-Forwarded-For": "198.51.100.186"})
    assert r.status_code == 200, r.text
    assert ok(api, user["tok"]) == 401


def test_admin_rights_removed_ends_that_login(api, user, admin):
    assert api.client.post("/admin/users/admin", json={"login": ADMIN, "admin": False},
                           headers=h(user["owner"], "198.51.100.1")).status_code == 200
    assert ok(api, admin, "/admin/users") == 401 and ok(api, admin) == 401   # logged out, not demoted
    tok = api.login(ADMIN, PW, ip="198.51.100.187").json()["token"]
    assert ok(api, tok) == 200 and ok(api, tok, "/admin/users") == 401       # a user now


def test_admin_revoke(api, user, admin):
    assert api.client.post("/admin/sessions/revoke", json={}, headers=h(user["owner"], "198.51.100.1")).status_code == 200
    assert ok(api, admin, "/admin/users") == 401 and ok(api, user["owner"], "/admin/users") == 401
    assert ok(api, user["tok"]) == 200


# ----------------------------------------------------- MongoDB down: fail closed
@pytest.mark.parametrize("path", ["/auth/me", "/history", "/warroom/latest"])
def test_users_db_down_is_503_not_old_access(api, user, path):
    api.db["users"].fail = fakedb.ServerSelectionTimeoutError("down")
    r = api.client.get(path, headers=h(user["tok"]))
    assert r.status_code == 503


def test_users_db_down_admin_routes_503(api, user, admin):
    api.db["users"].fail = fakedb.ServerSelectionTimeoutError("down")
    assert ok(api, admin, "/admin/users") == 503


def test_epoch_unreadable_is_503_for_admins(api, user, admin):
    api.db["meta"].fail = fakedb.ServerSelectionTimeoutError("down")
    assert ok(api, admin, "/admin/users") == 503 and ok(api, user["owner"], "/admin/users") == 503
    assert ok(api, user["tok"]) == 200                                    # users need no epoch


def test_no_auth_cache_left():
    for name in ("_cache", "CACHE_SEC", "_epoch", "EPOCH_CACHE_SEC"):
        assert not hasattr(accounts, name), name


def test_x_admin_key_needs_no_db_and_is_unchanged(api):
    """The owner's header key is checked against ADMIN_KEY, not MongoDB (as before)."""
    r = api.client.get("/admin/users", headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": "198.51.100.188"})
    assert r.status_code == 200
