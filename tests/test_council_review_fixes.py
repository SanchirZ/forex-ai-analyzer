"""PR #9 review fixes.

FIX 1: the Council judges snapshot freshness against the REAL decision time (wall clock, or an
       injected clock / explicit `now` in tests and replays), never against the snapshot's own time.
FIX 2: XAUUSD market hours come from the site's own rule (main.market_closed: the weekend and the
       daily 17:00-18:00 New York break, New York DST via history._ny_offset); the Council has no
       second market-hours definition.

All times are built with timezone-aware UTC datetimes, so the machine's local timezone never matters.
Run: python -m pytest tests/test_council_review_fixes.py
"""
import time
from datetime import datetime, timezone

import pytest

import main
from council import council as CO
from council import runner
from council import snapshot as S
from council.council import decide
from council.runner import run_agents
from council_helpers import HG_LONG, load, open_at, snap

MAX = 120


def utc(*a):
    return int(datetime(*a, tzinfo=timezone.utc).timestamp())


@pytest.fixture
def hg():
    s = snap(HG_LONG)
    return s, run_agents(s)


# ================================================================= FIX 1: real freshness
@pytest.mark.parametrize("age", [0, 1, 60, 119.9, MAX])
def test_fresh_snapshot_up_to_and_including_120s(hg, age):
    s, reps = hg
    d = decide(s, reps, now=s.taken_at + age)
    assert d["decision"] == "LONG" and d["data_quality"]["snapshot_age_sec"] == pytest.approx(age)


@pytest.mark.parametrize("age", [MAX + 0.001, MAX + 1, 3600])
def test_snapshot_older_than_120s_is_wait(hg, age):
    s, reps = hg
    d = decide(s, reps, now=s.taken_at + age)
    assert (d["decision"], d["decided_by_rule"], d["reason_code"]) == ("WAIT", 1, "snapshot_stale")


@pytest.mark.parametrize("ahead", [0.001, 1, 5, 600])
def test_future_dated_snapshot_is_wait(hg, ahead):
    s, reps = hg
    d = decide(s, reps, now=s.taken_at - ahead)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "snapshot_future")


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), "1767246300", True])
def test_invalid_decision_time_is_wait(hg, bad):
    s, reps = hg
    d = decide(s, reps, now=bad)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "snapshot_time_invalid")


def test_default_now_is_the_wall_clock_not_the_snapshot_time(hg, monkeypatch):
    s, reps = hg
    assert decide(s, reps)["reason_code"] == "snapshot_stale"            # real clock: months later
    monkeypatch.setattr(CO.time, "time", lambda: s.taken_at + 30)       # injected clock
    assert decide(s, reps)["decision"] == "LONG"


def test_runner_decides_with_its_clock_not_snapshot_time(api, monkeypatch):
    s = snap(HG_LONG)
    monkeypatch.setattr(runner, "_clock", lambda: s.taken_at + 500)     # decided 500 s after the snapshot
    res = runner.process(s)
    dec = res["run"]["decision"]
    assert res["status"] == "done" and dec["decision"] == "WAIT" and dec["reason_code"] == "snapshot_stale"
    assert dec["data_quality"]["snapshot_age_sec"] == 500


def test_runner_explicit_now_for_deterministic_runs(api):
    s = snap(HG_LONG)
    assert runner.process(s, now=s.taken_at + 45)["run"]["decision"]["decision"] == "LONG"


def test_slow_fetch_makes_the_snapshot_stale(api, monkeypatch):
    """run_once: snapshot dated when the fetch began; the decision is made after it returned."""
    candles, now = load(HG_LONG)
    monkeypatch.setenv(runner.ENV, "1")
    ticks = iter([now, now + 121, now + 121])
    monkeypatch.setattr(runner, "_clock", lambda: next(ticks))
    monkeypatch.setitem(runner._deps, "market_signals", lambda symbol: (now, candles, []))
    monkeypatch.setitem(runner._deps, "get_price", lambda symbol: {"price": None, "price_as_of": None})   # no network
    monkeypatch.setitem(runner._deps, "get_news", lambda: [])
    monkeypatch.setitem(runner._deps, "news_status", lambda: {"status": "ok"})
    monkeypatch.setitem(runner._deps, "market_closed", main.market_closed)
    res = runner.run_once()
    assert res["run"]["decision"]["reason_code"] == "snapshot_stale"


# ================================================================= FIX 2: gold market hours
# (NY wall clock, UTC equivalent) on a Wednesday in daylight-saving time (UTC-4) and standard time (UTC-5)
DST_WED, STD_WED = (2026, 7, 15), (2026, 1, 14)
CASES = [((16, 59), True), ((17, 0), False), ((17, 30), False), ((18, 0), True)]


def at_ny(day, hm, offset):
    return utc(*day, *hm) - offset * 3600


@pytest.mark.parametrize("day,offset", [(DST_WED, -4), (STD_WED, -5)], ids=["daylight-saving", "standard"])
@pytest.mark.parametrize("hm,is_open", CASES, ids=["16:59", "17:00", "17:30", "18:00"])
def test_daily_new_york_break(day, offset, hm, is_open):
    t = at_ny(day, hm, offset)
    candles, _ = load(HG_LONG)
    s, _ = S.from_market(lambda sym: (t, candles, []), now=t, market_closed=main.market_closed)
    assert s.market_open is is_open
    assert s.market_open is (not main.market_closed("xau", t))         # the same rule as the site


def test_utc_hour_differs_between_dst_and_standard_time():
    assert not open_at(utc(2026, 7, 15, 21, 30)) and open_at(utc(2026, 1, 14, 21, 30))   # NY 17:30 vs 16:30
    assert open_at(utc(2026, 7, 15, 22, 30)) and not open_at(utc(2026, 1, 14, 22, 30))   # NY 18:30 vs 17:30


@pytest.mark.parametrize("day,offset", [((2026, 7, 17), -4), ((2026, 1, 16), -5)], ids=["daylight-saving", "standard"])
def test_weekend_closure(day, offset):
    fri = at_ny(day, (16, 59), offset)
    assert open_at(fri) and not open_at(fri + 60)                      # Friday 17:00 New York: closed
    assert not open_at(fri + 86400)                                    # Saturday
    sun = fri + 2 * 86400                                              # Sunday 16:59 New York
    assert not open_at(sun + 60) and not open_at(sun + 3600)           # Sunday 17:00 and 17:59: closed
    assert open_at(sun + 3660)                                         # Sunday 18:00: open


def test_council_waits_during_the_daily_break():
    candles, _ = load(HG_LONG)
    t = at_ny(STD_WED, (17, 30), -5)
    s = S.build(candles, t, market_open=open_at(t), news=[], news_status="ok")
    assert decide(s, run_agents(s), now=t)["reason_code"] == "market_closed"


def test_unknown_market_hours_are_treated_as_closed():
    candles, now = load(HG_LONG)
    s = S.build(candles, now, market_open=None, news=[], news_status="ok")
    assert s.market_open is False and any("market hours unknown" in p for p in s.problems)

    def broken(symbol, now=None):
        raise RuntimeError
    s, _ = S.from_market(lambda sym: (now, candles, []), now=now, market_closed=broken)
    assert s.market_open is False and any("market hours: RuntimeError" in p for p in s.problems)
    s, _ = S.from_market(lambda sym: (now, candles, []), now=now)          # no market-hours function
    assert s.market_open is False


def test_no_second_market_hours_definition_in_the_council():
    assert not callable(getattr(S, "market_open", None))
    assert runner._deps["market_closed"] is main.market_closed          # wired to the site's own rule


def test_result_does_not_depend_on_the_local_timezone(monkeypatch):
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset not available")
    points = [at_ny(d, hm, o) for d, o in ((DST_WED, -4), (STD_WED, -5)) for hm, _ in CASES]
    want = [open_at(t) for t in points]
    try:
        for tz in ("Asia/Ulaanbaatar", "America/Los_Angeles", "UTC"):
            monkeypatch.setenv("TZ", tz)
            time.tzset()
            assert [open_at(t) for t in points] == want, tz
    finally:
        monkeypatch.undo()
        time.tzset()
