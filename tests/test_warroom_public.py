"""Publication boundary: admin-only research must never surface as a user signal."""
import warroom


def _premium(api):
    login = "premium@example.test"
    token = api.register(login)
    owner = {"Authorization": "Bearer " + api.owner_token()}
    r = api.client.post("/admin/users/plan", json={"login": login, "plan": "premium", "days": 30}, headers=owner)
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + token}, owner


def _row(mid, created, **fields):
    return {"_id": mid, "created": created, "decision": "BUY", "entry": 2000, **fields}


def test_public_returns_newest_published_not_private(api):
    premium, owner = _premium(api)
    c = api.db["wr_decisions"]
    c.insert_one(_row("legacy", 1, signal_key="5m_pb_1", status="closed"))
    c.insert_one(_row("new-public", 2, signal_key="5m_pb_2", published=True, kind_meeting="scheduled"))
    c.insert_one(_row("command", 3, decision="SELL", entry=9999, published=False, kind_meeting="command"))
    c.insert_one(_row("unpublished", 4, signal_key="5m_pb_4", published=False))
    c.insert_one(_row("command-key", 5, signal_key="5m_pb_5", kind_meeting="command"))
    c.insert_one(_row("missing-key", 6, published=True))
    c.insert_one(_row("empty-key", 7, signal_key="", published=True))
    c.insert_one(_row("wait", 8, decision="WAIT", signal_key="5m_pb_8"))
    r = api.client.get("/warroom/latest", headers=premium)
    assert r.status_code == 200, r.text
    assert r.json()["latest"]["created"] == 2
    # Admin history is unchanged and private reports remain accessible.
    r = api.client.get("/warroom/decisions", headers=owner)
    assert r.status_code == 200
    assert len(r.json()["decisions"]) == 8
    assert api.client.get("/warroom/decisions", headers=premium).status_code == 401


def test_legacy_public_and_no_public(api):
    premium, _ = _premium(api)
    c = api.db["wr_decisions"]
    c.insert_one(_row("private", 2, decision="SELL", published=False, kind_meeting="command"))
    assert api.client.get("/warroom/latest", headers=premium).json() == {"latest": None}
    c.insert_one(_row("legacy", 1, signal_key="5m_pb_1", status="closed"))
    assert api.client.get("/warroom/latest", headers=premium).json()["latest"]["created"] == 1
    assert api.client.get("/warroom/latest").status_code == 401


def test_publish_records_provenance_and_deduplicates(api, monkeypatch):
    sent = []
    monkeypatch.setitem(warroom._deps, "push_send", sent.append)
    final = {"decision": "BUY", "tf": "5m", "kind": "pb", "signal_t": 123,
             "entry": 2000, "sl": 1990, "tp1": 2010, "tp2": 2020, "dir": 1}
    assert warroom._publish("test-scheduled", final) is True
    d = api.db["wr_decisions"].find_one({"_id": "test-scheduled"})
    assert d["published"] is True and d["kind_meeting"] == "scheduled"
    assert warroom.latest_public()["entry"] == 2000
    assert warroom._publish("duplicate", final) is False
    assert len(sent) == 1
