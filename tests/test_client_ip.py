"""client_ip(): the address rate limits and the audit log use. Forged X-Forwarded-For entries
(which a client puts on the left; proxies append on the right) must never change it."""
import pytest
from starlette.requests import Request

import main
from conftest import OWNER_KEY

REAL = "203.0.113.7"


def req(xff=None, peer="10.0.0.9", extra=None):
    headers = []
    for v in ([xff] if isinstance(xff, str) else xff or []):
        headers.append((b"x-forwarded-for", v.encode()))
    for k, v in (extra or {}).items():
        headers.append((k.lower().encode(), v.encode()))
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers,
                    "client": (peer, 1234) if peer else None})


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.delenv("CLIENT_IP_HEADER", raising=False)


def test_one_proxy_real_ip():
    assert main.client_ip(req(REAL)) == REAL


@pytest.mark.parametrize("forged", ["1.2.3.4", "1.2.3.4, 5.6.7.8", "8.8.8.8,9.9.9.9,  4.4.4.4",
                                    "garbage", "127.0.0.1", "::1", ", , "])
def test_forged_entries_ignored(forged):
    assert main.client_ip(req(f"{forged}, {REAL}")) == REAL


def test_forged_in_a_second_header_line_ignored():
    assert main.client_ip(req(["6.6.6.6", REAL])) == REAL


def test_two_proxies(monkeypatch):
    """Render behind another proxy (e.g. a CDN): client, cdn edge -> TRUSTED_PROXY_HOPS=2."""
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")
    assert main.client_ip(req(f"{REAL}, 198.51.100.200")) == REAL
    assert main.client_ip(req(f"1.2.3.4, 5.6.7.8, {REAL}, 198.51.100.200")) == REAL
    assert main.client_ip(req(REAL)) == REAL                 # fewer entries than hops: leftmost


@pytest.mark.parametrize("bad", ["0", "-3", "x", "99"])
def test_bad_hops_setting_is_bounded(monkeypatch, bad):
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", bad)
    assert main._trusted_hops() in range(1, 6)


def test_no_header_uses_peer():
    assert main.client_ip(req(None, peer="192.0.2.44")) == "192.0.2.44"


def test_no_header_no_peer():
    assert main.client_ip(req(None, peer=None)) == "unknown"


def test_invalid_last_entry_falls_back_to_peer():
    assert main.client_ip(req(f"{REAL}, not-an-ip", peer="192.0.2.45")) == "192.0.2.45"


def test_ipv6_normalised():
    assert main.client_ip(req("1.2.3.4, 2001:DB8::0001")) == "2001:db8::1"


def test_cdn_header_only_when_configured(monkeypatch):
    forged = {"CF-Connecting-IP": "1.2.3.4", "True-Client-IP": "1.2.3.4", "X-Real-IP": "1.2.3.4"}
    assert main.client_ip(req(REAL, extra=forged)) == REAL       # not trusted unless set on purpose
    monkeypatch.setenv("CLIENT_IP_HEADER", "CF-Connecting-IP")
    assert main.client_ip(req("9.9.9.9", extra={"CF-Connecting-IP": REAL})) == REAL
    assert main.client_ip(req(REAL, extra={"CF-Connecting-IP": "junk"})) == REAL   # bad value: XFF


# ----------------------------------------------------------------- end to end: rate limits
def test_rotating_forged_ips_do_not_reset_the_admin_limit(api):
    """Before: a new left entry per try did not help either (last entry), and it must stay so."""
    for i in range(5):
        r = api.client.get("/admin/users", headers={"X-Admin-Key": "wrong", "X-Forwarded-For": f"1.1.1.{i}, {REAL}"})
        assert r.status_code == 401
    r = api.client.get("/admin/users", headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": f"9.9.9.9, {REAL}"})
    assert r.status_code == 429


def test_rotating_forged_ips_do_not_reset_the_login_limit(api):
    api.register("victim@example.com")
    codes = [api.client.post("/auth/login", json={"login": "victim@example.com", "password": "wrong-pw-123"},
                             headers={"X-Forwarded-For": f"10.{i}.0.1, {REAL}"}).status_code for i in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]


def test_other_ip_not_blocked(api):
    for i in range(5):
        api.client.get("/admin/users", headers={"X-Admin-Key": "wrong", "X-Forwarded-For": REAL})
    r = api.client.get("/admin/users", headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": "203.0.113.8"})
    assert r.status_code == 200


def test_ip_check_owner_only(api):
    r = api.client.get("/admin/ip-check", headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": f"1.2.3.4, {REAL}"})
    assert r.status_code == 200
    d = r.json()
    assert d["client_ip"] == REAL and d["x_forwarded_for"] == ["1.2.3.4", REAL] and d["trusted_proxy_hops"] == 1
    assert OWNER_KEY not in r.text
    tok = api.register("u@example.com")
    assert api.client.get("/admin/ip-check", headers={"Authorization": "Bearer " + tok}).status_code == 401
