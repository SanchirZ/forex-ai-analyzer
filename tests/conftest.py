"""Shared setup for the pytest suite: no network, no real MongoDB, no Render.

- every outgoing socket connection and DNS lookup is refused (an accidental call to MongoDB
  Atlas, Render, Swissquote, OpenAI or Telegram fails the test instead of leaving the machine)
- test-only stand-in secrets are set before the backend is imported (never real values)
- `api` gives each test a fresh in-memory database (tests/fakedb.py) behind accounts.py, push,
  the War Room, audit.py and ratelimit.py, empty rate limits, and a FastAPI TestClient used
  without `with`, so startup jobs (push checker, War Room worker, keep-awake) never start
"""
import os
import socket
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

# ---------------------------------------------------------------- no network
NET_ATTEMPTS = []
_LOCAL = {"localhost", "127.0.0.1", "::1", "testserver"}
_real_connect = socket.socket.connect
_real_gai = socket.getaddrinfo


def _guard_connect(self, addr):
    host = addr[0] if isinstance(addr, tuple) else addr
    if host not in _LOCAL:
        NET_ATTEMPTS.append(addr)
        raise OSError(f"network disabled in tests: {addr!r}")
    return _real_connect(self, addr)


def _guard_gai(host, *a, **k):
    if host not in _LOCAL:
        NET_ATTEMPTS.append(("dns", host))
        raise socket.gaierror(f"DNS disabled in tests: {host!r}")
    return _real_gai(host, *a, **k)


socket.socket.connect = _guard_connect
socket.getaddrinfo = _guard_gai

# ---------------------------------------------------------------- stand-in configuration
OWNER_KEY = "test-owner-key-" + "k" * 17          # 32 characters; a test value, not a real secret
os.environ.update(
    MONGODB_URI="mongodb://fake-db.invalid/fxa",
    MONGODB_DB="fxa",
    AUTH_SECRET="test-auth-secret-0123456789abcdef",
    LICENSE_SECRET="test-license-secret-0123456789",
    ADMIN_KEY=OWNER_KEY,
)
for name in ("RENDER_EXTERNAL_URL", "TELEGRAM_BOT_TOKEN", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
             "SMTP_USER", "SMTP_PASS", "VAPID_PRIVATE_KEY"):
    os.environ.pop(name, None)

import fakedb  # noqa: E402


class Api:
    """One test's backend: .client (TestClient), .db (fakedb.Database), .main and helpers."""

    def __init__(self, main, db, client, mailbox):
        self.main, self.db, self.client, self.mailbox = main, db, client, mailbox

    def last_code(self, to):
        """The 6-digit code in the newest mail sent to `to` (mail is captured, never sent)."""
        text = [m for m in self.mailbox if m["to"] == to][-1]["text"]
        return next(w for w in text.split() if w.isdigit() and len(w) == 6)

    def verify_email(self, token, email, ip="198.51.100.70"):
        h = {"Authorization": "Bearer " + token, "X-Forwarded-For": ip}
        assert self.client.post("/auth/verify/send", headers=h).json() == {"sent": "sent"}
        r = self.client.post("/auth/verify/confirm", json={"code": self.last_code(email)}, headers=h)
        assert r.status_code == 200 and r.json()["user"]["email_verified"] is True, r.text

    def login(self, name, password, ip="198.51.100.1"):
        return self.client.post("/auth/login", json={"login": name, "password": password},
                                headers={"X-Forwarded-For": ip})

    def owner_token(self, ip="198.51.100.1"):
        r = self.login("admin", os.environ["ADMIN_KEY"], ip)
        assert r.status_code == 200, r.text
        return r.json()["token"]

    def register(self, login, password="correct-horse-1", ip="198.51.100.50"):
        r = self.client.post("/auth/register", json={"login": login, "password": password},
                             headers={"X-Forwarded-For": ip})
        assert r.status_code == 200, r.text
        return r.json()["token"]

    def audit(self):
        return sorted(self.db["audit"].docs.values(), key=lambda d: d["_id"])


@pytest.fixture
def api(monkeypatch):
    from fastapi.testclient import TestClient
    import accounts
    import mail
    import main
    import ratelimit
    import warroom

    monkeypatch.setenv("ADMIN_KEY", OWNER_KEY)
    db = fakedb.Database()
    monkeypatch.setattr(accounts, "_coll", db["users"])
    ratelimit.set_collection(db["ratelimit"])
    monkeypatch.setattr(warroom, "_kick", lambda: None)          # no War Room worker thread
    mailbox = []                                                  # mail is captured, never sent
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "send", lambda to, subject, text: mailbox.append({"to": to, "subject": subject, "text": text}))
    for lim in (main.LICENSE_FAILS, main.ADMIN_FAILS, main.AUTH_FAILS, main.SIGNUPS, main.RESETS, main.HISTORY_HITS):
        lim.clear()
    NET_ATTEMPTS.clear()
    yield Api(main, db, TestClient(main.app), mailbox)
    ratelimit.reset()
    assert not NET_ATTEMPTS, f"test tried to use the network: {NET_ATTEMPTS}"


# ---------------------------------------------------------------- CI: a skip is not a pass
def pytest_sessionfinish(session, exitstatus):
    """With FXA_NO_SKIPS set (the GitHub workflow), any skipped test fails the run, so a browser
    check that could not start is never counted as passed."""
    if not os.environ.get("FXA_NO_SKIPS"):
        return
    rep = session.config.pluginmanager.get_plugin("terminalreporter")
    skipped = rep.stats.get("skipped", []) if rep else []
    if skipped:
        names = ", ".join(r.nodeid for r in skipped[:10])
        print(f"\nFXA_NO_SKIPS: {len(skipped)} skipped test(s) count as failures: {names}")
        session.exitstatus = 1
