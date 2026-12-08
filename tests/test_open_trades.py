"""C1-B: open Premium trades (entry, SL, TP) are kept in MongoDB only and shown to the site owner
only (/admin/trades). The public journal on the `data` branch never gets them. No network."""
import json
import os

import pytest

import fakedb
import push

ADMIN = "boss@example.com"
USER = "client@example.com"
PW = "correct-horse-1"
OPEN = {"sym": "xau", "tf": "15m", "t": push.HISTORY_FROM + 900, "kind": "trend", "dir": 1, "side": "BUY",
        "entry": 4012.5, "sl": 4004.1, "tps": [4021.0, 4029.4], "result": "open"}
CLOSED = dict(OPEN, t=push.HISTORY_FROM + 1800, result="TP2", r=2.1)


def h(tok, ip="198.51.100.150"):
    return {"Authorization": "Bearer " + tok, "X-Forwarded-For": ip}


@pytest.fixture
def team(api):
    api.db["signals"].insert_one(dict(OPEN, _id="xau_15m_open"))
    api.db["signals"].insert_one(dict(CLOSED, _id="xau_15m_closed"))
    owner = api.owner_token()
    api.verify_email(api.register(ADMIN), ADMIN)
    assert api.client.post("/admin/users/admin", json={"login": ADMIN, "admin": True}, headers=h(owner)).status_code == 200
    admin = api.login(ADMIN, PW, ip="198.51.100.151").json()["token"]
    user = api.register(USER, ip="198.51.100.152")
    return {"owner": owner, "admin": admin, "user": user}


def test_owner_sees_open_trades_only(api, team):
    r = api.client.get("/admin/trades", headers=h(team["owner"]))
    assert r.status_code == 200, r.text
    rows = r.json()["trades"]
    assert len(rows) == 1 and rows[0]["entry"] == 4012.5 and rows[0]["sl"] == 4004.1
    assert rows[0]["tps"] == [4021.0, 4029.4] and "result" not in rows[0] and "_id" not in rows[0]
    assert [a["status"] for a in api.audit() if a["action"] == "open_trades_view"] == ["ok"]


def test_owner_by_admin_key(api, team):
    from conftest import OWNER_KEY
    r = api.client.get("/admin/trades", headers={"X-Admin-Key": OWNER_KEY, "X-Forwarded-For": "198.51.100.153"})
    assert r.status_code == 200 and r.json()["count"] == 1


@pytest.mark.parametrize("who,code", [("admin", 403), ("user", 401), (None, 401)])
def test_others_refused(api, team, who, code):
    hdr = h(team[who]) if who else {"X-Forwarded-For": "198.51.100.154"}
    r = api.client.get("/admin/trades", headers=hdr)
    assert r.status_code == code
    assert "4012.5" not in r.text and "4004.1" not in r.text


def test_wrong_key_refused(api, team):
    r = api.client.get("/admin/trades", headers={"X-Admin-Key": "x" * 32, "X-Forwarded-For": "198.51.100.155"})
    assert r.status_code == 401 and "4012.5" not in r.text


def test_no_audit_no_trades(api, team):
    """Who looked is written first; with the audit log down nothing is shown."""
    api.db["audit"].fail = fakedb.ServerSelectionTimeoutError("down")
    r = api.client.get("/admin/trades", headers=h(team["owner"]))
    assert r.status_code == 503 and "4012.5" not in r.text


# ------------------------------------------------------------- public journal (alerts/notify.py)
KEY = "k" * 40


@pytest.fixture
def notify(tmp_path, monkeypatch):
    import importlib
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "alerts"))
    monkeypatch.setenv("JOURNAL", str(tmp_path / "data" / "journal.json"))
    monkeypatch.delenv("STATE", raising=False)
    monkeypatch.delenv("STATE_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    mod = importlib.reload(importlib.import_module("notify"))
    yield mod
    sys.modules.pop("notify", None)


def _journal():
    sig = {"id": "a", "sym": "xau", "tf": "15m", "side": "BUY", "entry": 4012.5, "sl": 4004.1,
           "tps": [4021.0], "status": "open", "alerted": True}
    return {"started": 1, "rules": 1, "signals": [sig, dict(sig, id="b", status="SL", entry=3990.0),
                                                   dict(sig, id="c", status=None, entry=3995.5)]}


def _all_files(root):
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_public_journal_closed_only(notify, tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_KEY", KEY)
    notify.save_journal(_journal())
    pub = (tmp_path / "data" / "journal.json").read_text()
    assert "4012.5" not in pub and "3995.5" not in pub and "alerted" not in pub
    assert [s["id"] for s in json.loads(pub)["signals"]] == ["b"]
    assert notify.STATE == "state/journal_state.enc"


def test_state_encrypted_and_readable_with_key(notify, tmp_path, monkeypatch):
    """What goes to the Actions cache is ciphertext: no prices, ids or JSON in it."""
    monkeypatch.setenv("STATE_KEY", KEY)
    notify.save_journal(_journal())
    blob = (tmp_path / "state" / "journal_state.enc").read_bytes()
    for s in (b"4012.5", b"4004.1", b"\"open\"", b"signals", b"\"entry\""):
        assert s not in blob
    assert {s["id"] for s in notify.load_journal()["signals"]} == {"a", "b", "c"}


def test_state_unreadable_without_the_key(notify, tmp_path, monkeypatch):
    """A pull request workflow gets the cache but no secrets: wrong or no key reads nothing."""
    monkeypatch.setenv("STATE_KEY", KEY)
    notify.save_journal(_journal())
    for other in ("x" * 40, ""):
        monkeypatch.setenv("STATE_KEY", other)
        assert [s["id"] for s in notify.load_journal()["signals"]] == ["b"]   # public journal only


def test_no_key_no_private_state(notify, tmp_path):
    """Without STATE_KEY nothing private is written anywhere (nothing for the cache to keep)."""
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "journal_state.enc").write_bytes(b"old")
    notify.save_journal(_journal())
    files = _all_files(tmp_path)
    assert not (tmp_path / "state" / "journal_state.enc").exists()
    assert all(b"4012.5" not in v and b"3995.5" not in v for v in files.values())


def test_short_key_refused(notify, tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_KEY", "short-key")
    notify.save_journal(_journal())
    assert not (tmp_path / "state" / "journal_state.enc").exists()


def test_state_cannot_be_the_journal(notify, monkeypatch):
    monkeypatch.setattr(notify, "STATE", notify.JOURNAL)
    with pytest.raises(SystemExit):
        notify.save_journal(_journal())


# ------------------------------------------------------------- workflows
WF = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows")


def _wf(name):
    return open(os.path.join(WF, name), encoding="utf-8").read()


def test_signals_workflow_caches_ciphertext_only():
    w = _wf("signals.yml")
    assert "STATE_KEY: ${{ secrets.STATE_KEY }}" in w and "STATE: state/journal_state.enc" in w
    paths = [l.split("path:")[1].strip() for l in w.splitlines() if l.strip().startswith("path:")]
    assert paths == ["state/journal_state.enc", "state/journal_state.enc"]
    keys = [l.split(":", 1)[1].strip() for l in w.splitlines() if l.strip().startswith(("key:", "restore-keys:"))]
    assert keys and all(k.startswith("signal-state-v2-") for k in keys)
    assert "github.event.inputs" not in "".join(l for l in w.splitlines() if "python " in l)


def test_no_workflow_runs_on_pull_request_target():
    """pull_request_target / workflow_run run fork code with this repository's secrets."""
    for name in os.listdir(WF):
        w = _wf(name)
        assert "pull_request_target" not in w and "workflow_run" not in w, name


def test_pull_request_workflows_have_no_secrets_or_writes():
    for name in os.listdir(WF):
        w = _wf(name)
        if "pull_request" in w:
            assert "secrets." not in w and "contents: write" not in w and "actions/cache" not in w, name


def test_fast_signals_off_live():
    import engine
    assert engine.LIVE_FAST is False
    for sym in ("xau", "btc"):
        for tf in ("5m", "15m"):
            assert not engine.source_ok(sym, tf, "fast")
    assert callable(engine.fast_signals)                       # research code kept
    assert engine.source_ok("xau", "5m", "pb") and engine.source_ok("xau", "1h", "lit")


def test_admin_codes_key_only(api, team):
    """Access codes: X-Admin-Key only. A DB admin's or a user's login, or none, makes no code."""
    for i, tok in enumerate((team["admin"], team["user"], None)):
        hdr = h(tok, ip=f"198.51.100.{160 + i}") if tok else {"X-Forwarded-For": "198.51.100.169"}
        r = api.client.post("/admin/codes", json={"plan": "pro", "days": 30}, headers=hdr)
        assert r.status_code == 401 and "code" not in r.json()
    assert not [a for a in api.audit() if a["action"] == "code_create"]


def test_untracked_kinds_marked(api, team):
    """An old open fast trade is no longer followed (fast is off live): shown, but marked."""
    api.db["signals"].insert_one(dict(OPEN, _id="xau_5m_fast", tf="5m", kind="fast", t=OPEN["t"] + 60))
    api.db["signals"].insert_one(dict(OPEN, _id="xau_5m_pb", tf="5m", kind="pb", t=OPEN["t"] + 120))
    rows = api.client.get("/admin/trades", headers=h(team["owner"])).json()["trades"]
    tracked = {r["kind"]: r["tracked"] for r in rows if r["tf"] == "5m"}
    assert tracked == {"fast": False, "pb": True}
