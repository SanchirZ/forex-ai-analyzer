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
@pytest.fixture
def notify(tmp_path, monkeypatch):
    import importlib
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "alerts"))
    monkeypatch.setenv("JOURNAL", str(tmp_path / "data" / "journal.json"))
    monkeypatch.delenv("STATE", raising=False)
    monkeypatch.chdir(tmp_path)
    mod = importlib.import_module("notify")
    mod = importlib.reload(mod)
    yield mod
    sys.modules.pop("notify", None)


def _journal():
    sig = {"id": "a", "sym": "xau", "tf": "15m", "side": "BUY", "entry": 4012.5, "sl": 4004.1,
           "tps": [4021.0], "status": "open", "alerted": True}
    return {"started": 1, "rules": 1, "signals": [sig, dict(sig, id="b", status="SL", entry=3990.0),
                                                   dict(sig, id="c", status=None, entry=3995.5)]}


def test_public_journal_without_state_setting(notify, tmp_path):
    """Before C1-B a run without STATE wrote open trades to the public file."""
    notify.save_journal(_journal())
    pub = (tmp_path / "data" / "journal.json").read_text()
    assert "4012.5" not in pub and "3995.5" not in pub and "alerted" not in pub
    assert [s["id"] for s in json.loads(pub)["signals"]] == ["b"]
    state = json.loads((tmp_path / "state" / "journal_state.json").read_text())
    assert {s["id"] for s in state["signals"]} == {"a", "b", "c"}
    assert not str(notify.STATE).startswith("data")


def test_state_cannot_be_the_journal(notify, monkeypatch):
    monkeypatch.setattr(notify, "STATE", notify.JOURNAL)
    with pytest.raises(SystemExit):
        notify.save_journal(_journal())
