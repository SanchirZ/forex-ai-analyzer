"""C2: e-mail verification, and admin rights only for an account whose address is proven.

Mail is captured by tests/conftest.py (never sent); no network, no MongoDB."""
import json

EMAIL = "future.admin@example.com"
PW = "correct-horse-1"


def h(tok, ip="198.51.100.80"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


def make_admin(api, login, on=True):
    return api.client.post("/admin/users/admin", json={"login": login, "admin": on}, headers=h(api.owner_token()))


def test_unverified_account_cannot_be_made_admin(api):
    api.register(EMAIL)                                   # e.g. someone who signed up with this address first
    r = make_admin(api, EMAIL)
    assert r.status_code == 409 and "баталгаажаагүй" in r.json()["detail"]
    assert not api.db["users"].find_one({"email": EMAIL}).get("admin")
    (e,) = [e for e in api.audit() if e["action"] == "user_admin"]
    assert e["status"] == "error" and e["error"] == "409"


def test_phone_account_cannot_be_made_admin(api):
    api.register("99112233")
    assert make_admin(api, "99112233").status_code == 409


def test_verified_account_can_be_made_admin(api):
    tok = api.register(EMAIL)
    api.verify_email(tok, EMAIL)
    assert make_admin(api, EMAIL).status_code == 200
    # C3-2: the 60-day user login does not carry admin rights; a new 12-hour admin login does
    assert api.client.get("/auth/me", headers=h(tok)).status_code == 401
    tok = api.login(EMAIL, PW, ip="198.51.100.82").json()["token"]
    me = api.client.get("/auth/me", headers=h(tok)).json()["user"]
    assert me["admin"] is True and me["email_verified"] is True and me["role"] == "admin"


def test_removing_admin_needs_no_verification(api):
    tok = api.register(EMAIL)
    api.verify_email(tok, EMAIL)
    make_admin(api, EMAIL)
    api.db["users"].update_one({"email": EMAIL}, {"$set": {"email_verified": False}})   # e.g. an older admin
    api.main.accounts._cache.clear()
    assert make_admin(api, EMAIL, on=False).status_code == 200


def test_existing_admins_keep_their_rights(api):
    tok = api.register(EMAIL)
    api.db["users"].update_one({"email": EMAIL}, {"$set": {"admin": True}})   # made admin before C2
    api.main.accounts._cache.clear()
    assert api.client.get("/admin/users", headers=h(tok)).status_code == 401   # old 60-day login: log in again
    tok = api.login(EMAIL, PW, ip="198.51.100.82").json()["token"]
    assert api.client.get("/admin/users", headers=h(tok)).status_code == 200
    me = api.client.get("/auth/me", headers=h(tok)).json()["user"]
    assert me["admin"] is True and me["email_verified"] is False          # the page asks to verify


def test_wrong_code_and_tries(api):
    tok = api.register(EMAIL)
    assert api.client.post("/auth/verify/send", headers=h(tok)).json() == {"sent": "sent"}
    good = api.last_code(EMAIL)
    bad = str((int(good) + 1) % 10 ** 6).zfill(6)
    for _ in range(5):
        assert api.client.post("/auth/verify/confirm", json={"code": bad}, headers=h(tok)).status_code == 400
    r = api.client.post("/auth/verify/confirm", json={"code": good}, headers=h(tok, "198.51.100.81"))
    assert r.status_code == 429                                            # 5 wrong: ask for a new code
    assert not api.db["users"].find_one({"email": EMAIL}).get("email_verified")


def test_expired_code(api, monkeypatch):
    tok = api.register(EMAIL)
    api.client.post("/auth/verify/send", headers=h(tok))
    code = api.last_code(EMAIL)
    api.db["users"].update_one({"email": EMAIL}, {"$set": {"verify_until": 1}})
    assert api.client.post("/auth/verify/confirm", json={"code": code}, headers=h(tok)).status_code == 400


def test_code_is_bound_to_the_account(api):
    a = api.register(EMAIL)
    b = api.register("someone.else@example.com", ip="198.51.100.51")
    api.client.post("/auth/verify/send", headers=h(a))
    code = api.last_code(EMAIL)
    assert api.client.post("/auth/verify/confirm", json={"code": code}, headers=h(b)).status_code == 400


def test_resend_waits_a_minute_and_send_needs_login(api):
    tok = api.register(EMAIL)
    assert api.client.post("/auth/verify/send", headers=h(tok)).status_code == 200
    assert api.client.post("/auth/verify/send", headers=h(tok)).status_code == 429
    assert api.client.post("/auth/verify/send").status_code == 401
    assert api.client.post("/auth/verify/confirm", json={"code": "123456"}).status_code == 401


def test_already_verified_and_phone(api):
    tok = api.register(EMAIL)
    api.verify_email(tok, EMAIL)
    assert api.client.post("/auth/verify/send", headers=h(tok)).json() == {"sent": "verified"}
    ptok = api.register("88112233", ip="198.51.100.52")
    assert api.client.post("/auth/verify/send", headers=h(ptok)).status_code == 400


def test_mail_not_configured(api, monkeypatch):
    import mail
    monkeypatch.setattr(mail, "configured", lambda: False)
    tok = api.register(EMAIL)
    r = api.client.post("/auth/verify/send", headers=h(tok))
    assert r.status_code == 503


def test_owner_needs_no_verification(api):
    tok = api.owner_token()
    me = api.client.get("/auth/me", headers=h(tok)).json()["user"]
    assert me["email_verified"] is True
    assert api.client.post("/auth/verify/send", headers=h(tok)).status_code == 400


def test_password_reset_proves_the_address_and_takes_the_account_back(api):
    squatter = api.register(EMAIL)                         # someone else registered the real owner's address
    ip = {"X-Forwarded-For": "198.51.100.90"}
    api.client.post("/auth/forgot", json={"login": EMAIL}, headers=ip)
    r = api.client.post("/auth/reset", json={"login": EMAIL, "code": api.last_code(EMAIL), "password": "mine-now-123"},
                        headers=ip)
    assert r.status_code == 200 and r.json()["user"]["email_verified"] is True
    assert api.client.get("/auth/me", headers=h(squatter)).status_code == 401   # the squatter is out
    assert make_admin(api, EMAIL).status_code == 200


def test_verification_fields_not_leaked(api):
    tok = api.register(EMAIL)
    api.client.post("/auth/verify/send", headers=h(tok))
    code = api.last_code(EMAIL)
    r = api.client.get("/admin/users", headers=h(api.owner_token()))
    body = json.dumps(r.json())
    assert "verify_hash" not in body and code not in body
    assert r.json()["users"][0]["email_verified"] is False
    assert "verify_hash" not in api.client.get("/auth/me", headers=h(tok)).text
    stored = api.db["users"].find_one({"email": EMAIL})
    assert code not in json.dumps(stored)                  # only a hash of the code is kept
