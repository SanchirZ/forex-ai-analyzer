"""audit.py and the audited admin routes: write-ahead for high-privilege actions, best-effort
notes, no raw personal data, passwords, codes or keys in the log. No real MongoDB."""
import json

import pytest

import fakedb
from conftest import OWNER_KEY

EMAIL = "client.person@example.com"


def bearer(tok, ip="198.51.100.1"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


@pytest.fixture
def owner(api):
    api.register(EMAIL)
    return api.owner_token()


def test_plan_change_is_logged_masked(api, owner):
    r = api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30},
                        headers=bearer(owner, "203.0.113.45"))
    assert r.status_code == 200
    (e,) = [e for e in api.audit() if e["action"] == "user_plan"]
    uid = api.db["users"].find_one({"email": EMAIL})["_id"]
    assert e["status"] == "ok" and e["actor"] == "owner" and e["via"] == "token"
    assert e["target_uid"] == uid and e["target_masked"] == "c***@e***.com"
    assert e["params"] == {"plan": "pro", "days": 30}
    assert e["ip_net"] == "203.0.113.0/24" and "203.0.113.45" not in json.dumps(e)
    assert EMAIL not in json.dumps(e) and e["kv"] == "1"


def test_audit_down_means_no_change(api, owner):
    api.db["audit"].fail = fakedb.ServerSelectionTimeoutError("down")
    r = api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30}, headers=bearer(owner))
    assert r.status_code == 503
    assert api.db["users"].find_one({"email": EMAIL})["plan"] is None
    r = api.client.post("/admin/users/delete", json={"login": EMAIL}, headers=bearer(owner))
    assert r.status_code == 503
    assert api.db["users"].find_one({"email": EMAIL}) is not None   # not deleted
    r = api.client.post("/admin/codes", json={"plan": "pro", "days": 30},
                        headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": "198.51.100.3"})
    assert r.status_code == 503 and "code" not in r.json()


def test_write_ahead_uses_majority(api, owner):
    api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30}, headers=bearer(owner))
    wc = api.db["audit"].write_concerns
    assert wc and wc[0].document.get("w") == "majority"


def test_finalize_failure_leaves_pending_but_action_stands(api, owner, capsys):
    api.db["audit"].fail = fakedb.ServerSelectionTimeoutError("down")
    api.db["audit"].fail_ops = {"update_one"}
    r = api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30}, headers=bearer(owner))
    assert r.status_code == 200
    assert api.db["users"].find_one({"email": EMAIL})["plan"] == "pro"
    (e,) = [e for e in api.audit() if e["action"] == "user_plan"]
    assert e["status"] == "pending"
    assert f"entry {e['_id']} left pending" in capsys.readouterr().out


def test_failed_action_is_logged_as_error(api, owner):
    r = api.client.post("/admin/users/plan", json={"login": "nobody@example.com", "plan": "pro", "days": 30},
                        headers=bearer(owner))
    assert r.status_code == 404
    (e,) = [e for e in api.audit() if e["action"] == "user_plan"]
    assert e["status"] == "error" and e["error"] == "404"


def test_password_reset_by_admin_never_logs_the_password(api, owner):
    pw = "brand-new-password-77"
    r = api.client.post("/admin/users/password", json={"login": EMAIL, "password": pw}, headers=bearer(owner))
    assert r.status_code == 200
    dump = json.dumps(api.audit())
    assert pw not in dump and "user_password" in dump


def test_access_code_never_logged(api):
    r = api.client.post("/admin/codes", json={"plan": "pro", "days": 30},
                        headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": "198.51.100.3"})
    assert r.status_code == 200
    code = r.json()["code"]
    dump = json.dumps(api.audit())
    assert code not in dump and code.replace("-", "") not in dump and OWNER_KEY not in dump
    (e,) = [e for e in api.audit() if e["action"] == "code_create"]
    assert e["via"] == "x-admin-key" and e["status"] == "ok"


def test_cron_link_view_is_audited_without_the_key(api, owner):
    r = api.client.get("/admin/push", headers=bearer(owner))
    assert r.status_code == 200
    key = r.json()["cron_url"].split("key=")[1]
    (e,) = [e for e in api.audit() if e["action"] == "cron_link_view"]
    assert e["status"] == "ok" and key not in json.dumps(e)


def test_tier2_notes_never_block(api, owner):
    api.db["audit"].fail = fakedb.ServerSelectionTimeoutError("down")
    assert api.client.get("/admin/users", headers=bearer(owner)).status_code == 200
    assert api.login("admin", "wrong").status_code == 401
    assert api.login("admin", OWNER_KEY).status_code == 200


def test_wrong_owner_password_noted_without_the_password(api):
    api.login("admin", "guess-" + "q" * 30, ip="198.51.100.200")
    (e,) = [e for e in api.audit() if e["action"] == "owner_login"]
    assert e["status"] == "failed" and "guess-" not in json.dumps(e)


def test_user_search_query_is_not_kept(api, owner):
    api.client.get("/admin/users?q=client.person", headers=bearer(owner))
    (e,) = [e for e in api.audit() if e["action"] == "user_search"]
    assert e["params"] == {"found": 1} and "client.person" not in json.dumps(e)


def test_lookup_by_login_also_after_delete(api, owner):
    api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30}, headers=bearer(owner))
    api.client.post("/admin/users/delete", json={"login": EMAIL}, headers=bearer(owner))
    api.register("other@example.com")
    api.client.post("/admin/users/plan", json={"login": "other@example.com", "plan": "pro", "days": 30},
                    headers=bearer(owner))
    r = api.client.get("/admin/audit", params={"login": EMAIL.upper()}, headers=bearer(owner))
    assert r.status_code == 200
    acts = sorted(e["action"] for e in r.json()["entries"])
    assert acts == ["user_delete", "user_plan"]
    assert EMAIL not in r.text


def test_audit_view_needs_admin(api):
    tok = api.register("plain@example.com", ip="198.51.100.60")
    assert api.client.get("/admin/audit", headers=bearer(tok)).status_code == 401
    assert api.client.get("/admin/audit").status_code == 401


def test_warroom_command_audited_with_length_only(api, owner):
    task = "Secret plan text for the war room"
    r = api.client.post("/warroom/command", json={"task": task}, headers=bearer(owner))
    assert r.status_code == 200
    (e,) = [e for e in api.audit() if e["action"] == "warroom_command"]
    assert e["params"]["task_len"] == len(task) and e["params"]["meeting"] == r.json()["id"]
    assert task not in json.dumps(e)


def test_ipv6_is_cut_to_48(api, owner):
    api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30},
                    headers=bearer(owner, "2001:db8:abcd:1234::5"))
    (e,) = [e for e in api.audit() if e["action"] == "user_plan"]
    assert e["ip_net"] == "2001:db8:abcd::/48"
