"""Regular users are not affected by the C3-1 changes: sign-up, login, tokens, plans, password
change and reset, push subscriptions, history, access codes, and their rate limits."""
import hashlib

import pytest

import licensing

EMAIL = "trader@example.com"
PW = "correct-horse-1"


def h(tok, ip="198.51.100.30"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


def give_plan(api, login, plan="pro", days=30):
    r = api.client.post("/admin/users/plan", json={"login": login, "plan": plan, "days": days},
                        headers=h(api.owner_token()))
    assert r.status_code == 200, r.text


def test_register_login_me(api):
    tok = api.register(EMAIL)
    me = api.client.get("/auth/me", headers=h(tok)).json()["user"]
    assert me == {"email": EMAIL, "phone": None, "plan": None, "admin": False, "email_verified": False, "role": "user"}
    assert api.login(EMAIL, PW).status_code == 200
    assert api.login(EMAIL, "nope-nope-1").status_code == 401


def test_plan_token_push_and_history(api):
    tok = api.register(EMAIL)
    give_plan(api, EMAIL)
    me = api.client.get("/auth/me", headers=h(tok)).json()["user"]      # old token still valid
    assert me["plan"]["plan"] == "pro"
    sub = {"endpoint": "https://push.example.invalid/abc", "keys": {"p256dh": "x", "auth": "y"}}
    r = api.client.post("/push/subscribe", json={"subscription": sub}, headers=h(tok))
    assert r.status_code == 200 and r.json()["ok"]
    assert api.db["push"].count_documents({}) == 1
    r = api.client.get("/history", headers=h(tok))
    assert r.status_code == 200 and "signals" in r.json()


def test_password_change_limits_wrong_old_only(api):
    tok = api.register(EMAIL)
    for _ in range(3):
        r = api.client.post("/auth/password", json={"old": PW, "new": "short"}, headers=h(tok))
        assert r.status_code == 400                                       # bad new password: not counted
    for _ in range(10):
        assert api.client.post("/auth/password", json={"old": "wrong-old-1", "new": "new-password-9"},
                               headers=h(tok)).status_code == 401
    assert api.client.post("/auth/password", json={"old": PW, "new": "new-password-9"},
                           headers=h(tok)).status_code == 429
    r = api.client.post("/auth/password", json={"old": PW, "new": "new-password-9"}, headers=h(tok, "198.51.100.31"))
    assert r.status_code == 200
    assert api.client.get("/auth/me", headers=h(tok)).status_code == 401  # old token ends with the password


def test_reset_with_code(api, monkeypatch):
    import mail
    sent = {}
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "send", lambda to, subject, text: sent.update(text=text))
    api.register(EMAIL)
    ip = {"X-Forwarded-For": "198.51.100.40"}
    assert api.client.post("/auth/forgot", json={"login": EMAIL}, headers=ip).json() == {"sent": "email"}
    code = next(w for w in sent["text"].split() if w.isdigit() and len(w) == 6)
    bad = str((int(code) + 1) % 10 ** 6).zfill(6)
    assert api.client.post("/auth/reset", json={"login": EMAIL, "code": bad, "password": "reset-pass-1"},
                           headers=ip).status_code == 400
    r = api.client.post("/auth/reset", json={"login": EMAIL, "code": code, "password": "reset-pass-1"}, headers=ip)
    assert r.status_code == 200
    assert api.login(EMAIL, "reset-pass-1").status_code == 200


def test_forgot_limit_counts_every_ask(api, monkeypatch):
    import mail
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "send", lambda *a: None)
    ip = {"X-Forwarded-For": "198.51.100.41"}
    codes = [api.client.post("/auth/forgot", json={"login": f"n{i}@example.com"}, headers=ip).status_code
             for i in range(7)]
    assert codes == [200] * 6 + [429]


def test_signup_limit_counts_only_new_accounts(api):
    ip = {"X-Forwarded-For": "198.51.100.42"}
    api.register(EMAIL, ip="198.51.100.42")
    for _ in range(10):                                                  # taken address: refunded
        assert api.client.post("/auth/register", json={"login": EMAIL, "password": PW}, headers=ip).status_code == 409
    for i in range(7):
        assert api.client.post("/auth/register", json={"login": f"u{i}@example.com", "password": PW},
                               headers=ip).status_code == 200
    assert api.client.post("/auth/register", json={"login": "late@example.com", "password": PW},
                           headers=ip).status_code == 429


def test_access_codes_still_work_and_wrong_ones_are_limited(api):
    good = licensing.create("pro", 30)["code"]
    ip = "198.51.100.43"
    for _ in range(25):                                                  # valid code: never counted
        assert api.client.get("/license", headers={"X-Access-Code": good, "X-Forwarded-For": ip}).status_code == 200
    for _ in range(20):
        assert api.client.get("/license", headers={"X-Access-Code": "AAAAA-AAAAA-AAAAA-AAAAA",
                                                   "X-Forwarded-For": ip}).status_code == 401
    assert api.client.get("/license", headers={"X-Access-Code": good, "X-Forwarded-For": ip}).status_code == 429


def test_user_token_format_unchanged(api):
    tok = api.register(EMAIL)
    import base64, json
    b = tok.split(".")[0]
    body = json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
    assert set(body) == {"u", "v", "e"} and body["v"] == 0
