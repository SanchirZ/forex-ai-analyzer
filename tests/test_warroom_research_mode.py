"""War Room defaults to private/manual research, including old queued scheduled jobs."""
import pytest
import warroom


def test_no_schedule_without_explicit_opt_in(api, monkeypatch):
    monkeypatch.delenv("WARROOM_AUTO_PUBLISH", raising=False)
    # Previously configured hours alone must not opt into public scheduled signals.
    monkeypatch.setenv("WARROOM_TIMES", "15:30,21:30")
    assert warroom.schedule_times() == []
    assert warroom.next_slot() is None
    resolved = []
    monkeypatch.setattr(warroom, "resolve_open", lambda: resolved.append(True))
    monkeypatch.setattr(warroom, "submit", lambda *a, **kw: pytest.fail("scheduled a meeting"))
    warroom.tick()
    assert resolved == [True]  # keep tracking historical open decisions
    monkeypatch.setenv("WARROOM_AUTO_PUBLISH", "1")
    assert warroom.schedule_times() == [(15, 30), (21, 30)]


@pytest.mark.parametrize("kind,enabled,expected", [
    ("command", False, False), ("command", True, False),
    ("scheduled", False, False), ("scheduled", True, True),
])
def test_meeting_publication_boundary(api, monkeypatch, kind, enabled, expected):
    monkeypatch.setenv("WARROOM_AUTO_PUBLISH", "1" if enabled else "0")
    for k in ("market_signals", "get_price", "get_news"):
        monkeypatch.setitem(warroom._deps, k, None)
    monkeypatch.setattr(warroom.A, "snapshot", lambda *a: {
        "taken": 1, "price": 2000, "price_as_of": 1, "missing": [],
        "candles": {"5m": [{"t": 1}]}, "signals": []})
    proposal = {"tf": "5m", "kind": "pb", "entry": 2000, "sl": 1990,
                "tps": [2010, 2020], "t": 1, "dir": 1}
    monkeypatch.setattr(warroom, "_timed", lambda *a: {"findings": [], "data": {"proposal": proposal}})
    monkeypatch.setattr(warroom.A, "chief", lambda *a: {"decision": "BUY", "reason": "fixture", "timeline": []})
    monkeypatch.setattr(warroom.llm, "discuss", lambda *a: (None, {}))
    sent = []
    monkeypatch.setitem(warroom._deps, "push_send", sent.append)
    mid = warroom.submit("test", kind=kind)
    doc = api.db["wr_meetings"].find_one({"_id": mid})
    warroom.run_meeting(doc)
    result = api.db["wr_meetings"].find_one({"_id": mid})
    assert result["status"] == "done"
    assert result["published"] is expected
    decision = api.db["wr_decisions"].find_one({"_id": mid})
    assert decision["decision"] == "BUY"
    assert bool(decision.get("signal_key")) is expected
    assert len(sent) == int(expected)
    if not expected:
        assert decision["published"] is False
