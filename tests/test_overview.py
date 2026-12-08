"""The «Чиглэлийн тойм» card: admins and the owner get Premium from the server by themselves, and
/analyze gives one overall signal computed on the server from the real 5m/15m/1H analysis (2 of 3
agree, no BUY against SELL; all WAIT is WAIT; old or missing data is DATA UNAVAILABLE).
The page side runs in a browser: tests/test_overview_ui.py."""
import pytest

import main
from test_analyzer import DOWN, UP, candles

ADMIN, USER, PW = "boss@example.com", "free@example.com", "correct-horse-1"


def h(tok, ip="198.51.100.190"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


@pytest.fixture
def logins(api):
    owner = api.owner_token()
    api.verify_email(api.register(ADMIN), ADMIN)
    assert api.client.post("/admin/users/admin", json={"login": ADMIN, "admin": True},
                           headers=h(owner, "198.51.100.1")).status_code == 200
    admin = api.login(ADMIN, PW, ip="198.51.100.191").json()["token"]
    user = api.register(USER, ip="198.51.100.192")
    return {"owner": owner, "admin": admin, "user": user}


@pytest.mark.parametrize("who,role", [("owner", "owner"), ("admin", "admin")])
def test_admin_and_owner_get_premium(api, logins, who, role):
    u = api.client.get("/auth/me", headers=h(logins[who])).json()["user"]
    assert u["admin"] is True and u["role"] == role
    assert u["plan"]["plan"] == "premium" and u["plan"]["share"] == 1.0


def test_admin_login_answer_has_premium(api, logins):
    d = api.login(ADMIN, PW, ip="198.51.100.193").json()
    assert d["user"]["admin"] is True and d["user"]["plan"]["plan"] == "premium"
    d = api.login("admin", main.licensing.admin_key(), ip="198.51.100.194").json()
    assert d["user"]["role"] == "owner" and d["user"]["plan"]["plan"] == "premium"


def test_user_without_plan_has_none(api, logins):
    u = api.client.get("/auth/me", headers=h(logins["user"])).json()["user"]
    assert u["admin"] is False and u["plan"] is None


def _per_tf(monkeypatch, sig):
    """Real analysis per timeframe: candles that make BUY (UP), SELL (DOWN), or flat (WAIT)."""
    shape = {"BUY": UP, "SELL": DOWN, "WAIT": lambda i: 2000.0}
    monkeypatch.setattr(main, "get_candles", lambda tf, symbol="xau", pages=1: candles(shape[sig[tf]], tf))
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)


@pytest.mark.parametrize("sig,overall", [
    ({"5m": "SELL", "15m": "SELL", "1h": "WAIT"}, "SELL"),        # the case on the site
    ({"5m": "BUY", "15m": "WAIT", "1h": "BUY"}, "BUY"),
    ({"5m": "SELL", "15m": "SELL", "1h": "SELL"}, "SELL"),
    ({"5m": "WAIT", "15m": "WAIT", "1h": "WAIT"}, "WAIT"),
    ({"5m": "BUY", "15m": "SELL", "1h": "SELL"}, "WAIT"),          # BUY against SELL: no direction
    ({"5m": "SELL", "15m": "WAIT", "1h": "WAIT"}, "WAIT"),
])
@pytest.mark.parametrize("who", ["owner", "admin"])
def test_overall_from_real_analysis(api, logins, monkeypatch, sig, overall, who):
    _per_tf(monkeypatch, sig)
    r = api.client.get("/analyze", headers=h(logins[who]))
    assert r.status_code == 200, r.text
    d = r.json()
    assert {tf: d["timeframes"][tf]["signal"] for tf in main.ANALYZE_TFS} == sig   # the analysis itself
    assert d["overall_signal"] == overall and d["data_status"] == "ok" and d["reason"]
    assert d["plan"] == "premium" and d["confidence"] is None


def test_stale_timeframe_is_data_unavailable(api, logins, monkeypatch):
    monkeypatch.setattr(main, "get_candles", lambda tf, symbol="xau", pages=1:
                        candles(DOWN, tf, gap=3 * 3600 if tf == "1h" else 0))
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)
    d = api.client.get("/analyze", headers=h(logins["owner"])).json()
    assert d["overall_signal"] == "DATA UNAVAILABLE" and d["timeframes"]["1h"]["signal"] == "UNAVAILABLE"


def test_too_few_candles_is_data_unavailable(api, logins, monkeypatch):
    monkeypatch.setattr(main, "get_candles", lambda tf, symbol="xau", pages=1: candles(DOWN, tf, n=40))
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)
    d = api.client.get("/analyze", headers=h(logins["admin"])).json()
    assert d["overall_signal"] == "DATA UNAVAILABLE" and d["data_status"] == "unavailable"


@pytest.mark.parametrize("hdr", [None, "user", "bad"])
def test_analyze_401_without_a_plan(api, logins, hdr):
    headers = {} if hdr is None else h(logins["user"]) if hdr == "user" else h("not-a-token")
    r = api.client.get("/analyze", headers=headers)
    assert r.status_code == 401 and "overall_signal" not in r.text
