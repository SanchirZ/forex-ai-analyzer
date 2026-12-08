"""A deleted account is logged out everywhere at once: its token, password, plan and push
subscriptions stop working; signing up again gives a new, empty account the old token cannot use."""
import os

OWNER_IP = {"X-Forwarded-For": "198.51.100.1"}
EMAIL, PW = "gone@example.com", "correct-horse-1"


def h(tok, ip="198.51.100.9"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


def test_deleted_account_logged_out(api):
    owner = api.owner_token()
    tok = api.register(EMAIL)
    assert api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "pro", "days": 30},
                           headers=h(owner, "198.51.100.1")).status_code == 200
    uid = api.db["users"].find_one({"email": EMAIL})["_id"]
    api.db["push"].insert_one({"_id": "sub1", "uid": uid, "syms": ["xau"], "tfs": ["5m"]})
    assert api.client.get("/auth/me", headers=h(tok)).status_code == 200
    assert api.client.get("/history", headers=h(tok)).status_code == 200

    r = api.client.post("/admin/users/delete", json={"login": EMAIL}, headers=h(owner, "198.51.100.1"))
    assert r.status_code == 200
    for path in ("/auth/me", "/history", "/warroom/latest"):
        assert api.client.get(path, headers=h(tok)).status_code == 401, path
    assert api.client.post("/push/test", headers=h(tok)).status_code == 401
    assert api.login(EMAIL, PW).status_code == 401
    assert api.db["push"].find_one({"uid": uid}) is None
    assert [a for a in api.audit() if a["action"] == "user_delete" and a["status"] == "ok"]

    new = api.register(EMAIL, ip="198.51.100.10")                   # signing up again: a new account
    assert api.client.get("/auth/me", headers=h(new)).json()["user"]["plan"] is None
    assert api.client.get("/auth/me", headers=h(tok)).status_code == 401   # the old token stays dead


def test_page_follows_the_server_soon():
    """The page rechecks the login every 2 minutes and when the tab is opened again."""
    html = open(os.path.join(os.path.dirname(__file__), "..", "index.html"), encoding="utf-8").read()
    assert "setInterval(recheckAccess,2*60000)" in html
    assert 'addEventListener("visibilitychange",()=>{if(!document.hidden)recheckAccess();})' in html
