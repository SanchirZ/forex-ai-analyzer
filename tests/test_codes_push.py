"""Review fixes: one-time codes are keyed HMACs, each account has its own code limits, and push
subscriptions made before a password change or reset get no more signals.

No network, no MongoDB (tests/fakedb.py), mail captured (tests/conftest.py), push sending faked."""
import hashlib
import threading
import time

import pytest

import accounts
import push

EMAIL = "holder@example.com"
PW = "correct-horse-1"


def h(tok, ip="198.51.100.120"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


def forgot(api, ip="198.51.100.121"):
    api.db["users"].update_one({"email": EMAIL}, {"$set": {"reset_sent": 0, "verify_sent": 0}})   # skip the 60 s wait
    return api.client.post("/auth/forgot", json={"login": EMAIL}, headers={"X-Forwarded-For": ip})


def reset(api, code, password="new-password-1", ip="198.51.100.122"):
    return api.client.post("/auth/reset", json={"login": EMAIL, "code": code, "password": password},
                           headers={"X-Forwarded-For": ip})


def user():
    return accounts.users().find_one({"email": EMAIL})


def wrong(code):
    return str((int(code) + 1) % 10 ** 6).zfill(6)


# ---------------------------------------------------------------- 1. keyed hashes
def test_codes_are_keyed_hmac_not_plain_sha256(api):
    tok = api.register(EMAIL)
    forgot(api)
    api.client.post("/auth/verify/send", headers=h(tok))
    d = user()
    rcode = next(w for w in [m for m in api.mailbox if "сэргээх" in m["subject"]][-1]["text"].split()
                 if w.isdigit() and len(w) == 6)
    for field in ("reset_hash", "verify_hash"):
        assert d[field].startswith("h1:") and len(d[field]) == 67
    # the database alone no longer gives the code away
    assert hashlib.sha256((d["_id"] + rcode).encode()).hexdigest() != d["reset_hash"][3:]
    assert not any(hashlib.sha256((d["_id"] + f"{c:06d}").encode()).hexdigest() == d["reset_hash"][3:]
                   for c in range(0, 10 ** 6, 997))
    assert rcode not in str(d) and "verify|" not in str(d)


def test_code_hash_depends_on_secret_and_purpose(api, monkeypatch):
    doc = {"_id": "u1", "email": EMAIL}
    a = accounts._code_hash("reset", doc, "123456")
    assert a != accounts._code_hash("verify", doc, "123456")
    monkeypatch.setenv("AUTH_SECRET", "another-secret-0123456789abcdef")
    assert accounts._code_hash("reset", doc, "123456") != a


@pytest.mark.parametrize("auth,lic", [("", ""), ("short", ""), ("", "short-too")])
def test_no_key_no_codes(api, monkeypatch, auth, lic):
    api.register(EMAIL)
    forgot(api)
    good_code_before = api.last_code(EMAIL)
    api.db["users"].update_one({"email": EMAIL}, {"$set": {"reset_sent": 0}})
    monkeypatch.setenv("AUTH_SECRET", auth)
    monkeypatch.setenv("LICENSE_SECRET", lic)
    n = len(api.mailbox)
    with pytest.raises(accounts.AuthError) as e:
        accounts.reset_request(EMAIL)
    assert e.value.status == 503 and len(api.mailbox) == n         # nothing sent
    with pytest.raises(accounts.AuthError) as e:
        accounts.reset_confirm(EMAIL, good_code_before, "new-password-1")
    assert e.value.status == 503
    assert user()["pw"] != "" and user()["reset_hash"]               # unchanged, no try counted
    assert user()["code_fails"] == 0


def test_reset_right_wrong_expired(api):
    old = api.register(EMAIL)
    forgot(api)
    code = api.last_code(EMAIL)
    assert reset(api, wrong(code)).status_code == 400
    assert reset(api, code).status_code == 200
    assert api.client.get("/auth/me", headers=h(old)).status_code == 401          # old token is gone
    assert api.login(EMAIL, "new-password-1", ip="198.51.100.123").status_code == 200
    assert reset(api, code).status_code == 400                                   # a code works once
    forgot(api)
    code = api.last_code(EMAIL)
    api.db["users"].update_one({"email": EMAIL}, {"$set": {"reset_until": int(time.time()) - 1}})
    assert reset(api, code).status_code == 400                                   # expired


def test_legacy_plain_sha256_code_is_refused_safely(api):
    api.register(EMAIL)
    uid = user()["_id"]
    api.db["users"].update_one({"_id": uid}, {"$set": {      # as written before this change
        "reset_hash": hashlib.sha256((uid + "424242").encode()).hexdigest(),
        "reset_until": int(time.time()) + 600, "reset_sent": int(time.time()), "reset_tries": 0}})
    r = reset(api, "424242")
    assert r.status_code == 410 and "Шинэ код" in r.json()["detail"]
    assert api.login(EMAIL, PW).status_code == 200                               # password unchanged
    assert user().get("code_fails", 0) == 0                                      # not counted
    forgot(api)
    assert reset(api, api.last_code(EMAIL)).status_code == 200                   # a new code works


# ---------------------------------------------------------------- 2. per-account limits
def test_new_code_does_not_reset_wrong_count(api):
    api.register(EMAIL)
    forgot(api)
    for i in range(3):
        assert reset(api, wrong(api.last_code(EMAIL)), ip=f"203.0.113.{i + 1}").status_code == 400
    forgot(api, ip="198.51.100.124")
    for i in range(2):
        assert reset(api, wrong(api.last_code(EMAIL)), ip=f"203.0.113.{i + 10}").status_code == 400
    r = reset(api, api.last_code(EMAIL), ip="203.0.113.50")                     # even the right code
    assert r.status_code == 429 and "1 цагийн" in r.json()["detail"]


def test_account_limit_holds_across_ips_and_both_flows(api):
    tok = api.register(EMAIL)
    forgot(api)
    api.client.post("/auth/verify/send", headers=h(tok, "198.51.100.125"))
    codes = []
    for i in range(4):                                                           # 4 wrong reset codes
        codes.append(reset(api, "000001", ip=f"203.0.114.{i + 1}").status_code)
    codes.append(api.client.post("/auth/verify/confirm", json={"code": "000001"},
                                 headers=h(tok, "203.0.114.20")).status_code)   # 5th: via verification
    codes.append(api.client.post("/auth/verify/confirm", json={"code": "000002"},
                                 headers=h(tok, "203.0.114.21")).status_code)
    codes.append(reset(api, "000003", ip="203.0.114.22").status_code)
    assert codes == [400] * 5 + [429, 429]


def test_sends_capped_per_account_across_ips_and_flows(api):
    tok = api.register(EMAIL)
    got = []
    for i in range(3):
        got.append(forgot(api, ip=f"203.0.115.{i + 1}").status_code)
    for i in range(3):
        api.db["users"].update_one({"email": EMAIL}, {"$set": {"verify_sent": 0}})
        got.append(api.client.post("/auth/verify/send", headers=h(tok, f"203.0.115.{i + 10}")).status_code)
    assert got == [200] * 5 + [429]
    assert len(api.mailbox) == 5


def test_lockout_ends_after_the_window(api):
    api.register(EMAIL)
    forgot(api)
    for i in range(5):
        reset(api, "000009", ip=f"203.0.116.{i + 1}")
    code = api.last_code(EMAIL)
    assert reset(api, code, ip="203.0.116.20").status_code == 429
    api.db["users"].update_one({"email": EMAIL}, {"$inc": {"code_win": -(accounts.CODE_WINDOW + 1)}})   # an hour later
    assert reset(api, code, ip="203.0.116.21").status_code == 200
    assert user()["code_fails"] == 0


def test_owner_keeps_working_after_a_typo(api):
    api.register(EMAIL)
    forgot(api)
    code = api.last_code(EMAIL)
    assert reset(api, wrong(code)).status_code == 400
    assert reset(api, code).status_code == 200
    assert user()["code_fails"] == 0                                             # a success clears the count


def test_short_new_password_does_not_use_a_try(api):
    api.register(EMAIL)
    forgot(api)
    assert reset(api, api.last_code(EMAIL), password="abc").status_code == 400
    assert user()["code_fails"] == 0
    assert reset(api, api.last_code(EMAIL)).status_code == 200


def test_parallel_guesses_capped(api):
    api.register(EMAIL)
    forgot(api)
    out, gate = [], threading.Barrier(25)

    def go(i):
        gate.wait()
        out.append(reset(api, f"{i:06d}" if f"{i:06d}" != api.last_code(EMAIL) else "999999",
                         ip=f"203.0.117.{i + 1}").status_code)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(25)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out.count(400) == 5 and out.count(429) == 20
    assert user()["code_fails"] == 5


def test_code_take_is_atomic_under_threads(api):
    api.register(EMAIL)
    uid = user()["_id"]
    got, gate = [], threading.Barrier(30)

    def go():
        gate.wait()
        got.append(accounts._code_take(uid, "code_fails", accounts.CODE_FAILS))
    ts = [threading.Thread(target=go) for _ in range(30)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert got.count(True) == accounts.CODE_FAILS


# ---------------------------------------------------------------- 3. push after a password change
SUB_OLD = {"endpoint": "https://push.example.invalid/old-holder", "keys": {"p256dh": "x", "auth": "y"}}
SUB_NEW = {"endpoint": "https://push.example.invalid/new-holder", "keys": {"p256dh": "x", "auth": "y"}}


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(push, "send", lambda sub, payload: out.append(sub["endpoint"]) or True)
    return out


def _with_plan(api, tok):
    r = api.client.post("/admin/users/plan", json={"login": EMAIL, "plan": "premium", "days": 30},
                        headers=h(api.owner_token(ip="198.51.100.1"), "198.51.100.1"))
    assert r.status_code == 200
    assert api.client.post("/push/subscribe", json={"subscription": SUB_OLD}, headers=h(tok)).status_code == 200


def _status(api, sub):
    return api.client.post("/push/status", json={"subscription": sub}).json()


def _check(api):
    """push.check() with one fresh XAU 5m signal (no market data needed)."""
    now = time.time()
    api.db["meta"].update_one({"_id": "push_lock"}, {"$set": {"at": 0, "last": {"xau_5m": 1}}}, upsert=True)
    ev = {"tf": "5m", "kind": "trend", "t": int(now) - 300, "dir": 1, "entry": 1.0, "sl": 0.5, "tps": [2.0]}
    return push.check(lambda sym, tf: {"events": [ev] if (sym, tf) == ("xau", "5m") else []}, now=now)


def test_reset_stops_old_subscriptions(api, sent):
    squatter = api.register(EMAIL)
    _with_plan(api, squatter)
    push.broadcast({"title": "t"}, 1.0)
    assert sent == [SUB_OLD["endpoint"]]                                         # works before
    forgot(api)
    assert reset(api, api.last_code(EMAIL)).status_code == 200
    sent.clear()
    assert push.broadcast({"title": "t"}, 1.0) == 0
    assert _check(api) == 1 and sent == []                                       # signal checker skips it too
    assert _status(api, SUB_OLD) == {"on": False}
    assert api.db["push"].count_documents({}) == 1                               # nothing deleted
    assert api.client.post("/push/subscribe", json={"subscription": SUB_OLD},
                           headers=h(squatter)).status_code == 401              # old token cannot re-enable


def test_owner_turns_push_on_again_after_login(api, sent):
    tok = api.register(EMAIL)
    _with_plan(api, tok)
    forgot(api)
    reset(api, api.last_code(EMAIL))
    new = api.login(EMAIL, "new-password-1", ip="198.51.100.126").json()["token"]
    assert api.client.post("/push/subscribe", json={"subscription": SUB_NEW}, headers=h(new)).status_code == 200
    assert _status(api, SUB_NEW)["on"] is True
    sent.clear()
    assert push.broadcast({"title": "t"}, 1.0) == 1 and sent == [SUB_NEW["endpoint"]]
    assert _check(api) == 1 and sent[-1] == SUB_NEW["endpoint"]
    # the same browser as before can also be turned on again
    assert api.client.post("/push/subscribe", json={"subscription": SUB_OLD}, headers=h(new)).status_code == 200
    sent.clear()
    assert push.broadcast({"title": "t"}, 1.0) == 2
    r = api.client.post("/push/test", headers=h(new))
    assert r.json() == {"sent": 2}


def test_password_change_and_admin_set_password_also_stop_old_subscriptions(api, sent):
    tok = api.register(EMAIL)
    _with_plan(api, tok)
    r = api.client.post("/auth/password", json={"old": PW, "new": "changed-pass-1"}, headers=h(tok))
    assert r.status_code == 200
    assert push.broadcast({"title": "t"}, 1.0) == 0
    new = r.json()["token"]
    api.client.post("/push/subscribe", json={"subscription": SUB_NEW}, headers=h(new))
    assert push.broadcast({"title": "t"}, 1.0) == 1
    r = api.client.post("/admin/users/password", json={"login": EMAIL, "password": "admin-set-pass-1"},
                        headers=h(api.owner_token(ip="198.51.100.1"), "198.51.100.1"))
    assert r.status_code == 200
    assert push.broadcast({"title": "t"}, 1.0) == 0


def test_old_subscriptions_without_tv_keep_working_until_a_change(api, sent):
    tok = api.register(EMAIL)
    _with_plan(api, tok)
    api.db["push"].update_many({}, {"$set": {"tv": 0}})
    d = next(iter(api.db["push"].docs.values()))
    d.pop("tv"); d.pop("revoked")                                                # as stored before this change
    assert _status(api, SUB_OLD)["on"] is True
    assert push.broadcast({"title": "t"}, 1.0) == 1
    api.client.post("/auth/password", json={"old": PW, "new": "changed-pass-1"}, headers=h(tok))
    assert push.broadcast({"title": "t"}, 1.0) == 1 - 1


def test_stale_tv_subscription_skipped_even_without_revoke_flag(api, sent):
    """A subscription made with a cached old token on another server, after the change."""
    tok = api.register(EMAIL)
    _with_plan(api, tok)
    api.db["users"].update_one({"email": EMAIL}, {"$inc": {"tv": 1}})
    accounts._cache.clear()
    assert push.broadcast({"title": "t"}, 1.0) == 0
