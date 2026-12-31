"""PR #14 review: the gold feed's remaining correctness issues, one section per fix.

1. Closed candles survive a restart (xaufreeze: MongoDB), and history that is not persisted is never
   called confirmed.
2. Swissquote quotes are checked and aged by their own timestamp (missing / stale / future rejected).
3. Warm-up after a start at an arbitrary time, per timeframe (5m, 15m, 1h, 4h): no spot candle before
   the delayed futures reach the first WHOLE recorded candle, and no confirmed reading while a closed
   candle still waits for its source.
4. The PAXG fallback (XAUS down): a forming PAXG candle never enters the closed reading, and PAXG
   history (rescaled every minute) is never confirmed.
6. XAU_SPOT_MODE: the default is the legacy production path; shadow records old vs new and changes
   nothing that production serves or decides.
(5, the engine's cost filter, is in test_engine_no_lookahead.py.)
No network: Swissquote, XAUS, PAXG and MongoDB are faked."""
import math
from datetime import datetime, timezone

import pytest

import fakedb
import main
import spotrec
import xaufreeze
from test_spot_feed import Clock, bars, gold, now, record  # noqa: F401 - gold is a fixture

REAL_PAXG = main.get_paxg_spot_candles          # before any fixture replaces it


def ts(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())


T_ODD = ts("2026-12-08T10:07:13")              # a Tuesday; on no 5m / 15m / 1h / 4h boundary
T_EDGE = ts("2026-12-08T12:00:13")             # 13 s after a boundary of every timeframe (12:00 starts a 4h candle)


def mid_at(t):
    return 1990.0 + 2.5 * math.sin(t / 700.0)


class Poller:
    """The recorder's loop on a test clock: one Swissquote quote every POLL seconds from `start`, its
    source timestamp 1.5 s before this server receives it."""
    def __init__(self, rec, start):
        self.rec, self.next, self.quotes = rec, start, []

    def advance(self, clock, to):
        while self.next <= to:
            qt = self.next - 1.5
            m = mid_at(qt)
            self.rec.add(qt, m - 0.2, m + 0.2, received=self.next)
            self.quotes.append(qt)
            self.next += spotrec.POLL
        clock.t = to


@pytest.fixture
def clock(monkeypatch):
    c = Clock(T_ODD)
    monkeypatch.setattr(main, "time", c)
    return c


# ================================================================ 1. frozen candles across restarts
def restart(gold, monkeypatch):
    """A new process: nothing in memory survives (frozen candles, the recording, caches, the measured
    basis); MongoDB (gold.coll) does."""
    monkeypatch.setattr(main, "FROZEN", gold.store())
    rec = spotrec.Recorder(clock=now)
    monkeypatch.setattr(spotrec, "RECORDER", rec)
    gold.rec = rec
    monkeypatch.setattr(main, "_rec_basis", {"b": None, "t": 0.0, "n": 0})
    for name in ("_candle_cache", "_feed_meta"):
        monkeypatch.setattr(main, name, {})


def test_closed_candles_survive_a_restart_with_a_new_basis(gold, clock, monkeypatch):
    clock.t = T_ODD + 3 * 3600
    record(gold.rec, 120, price=mid_at)                       # 2 h of Swissquote spot: 5m/15m/1h joined
    first = {tf: main.get_xau_candles(tf) for tf in ("5m", "15m", "1h")}
    assert any(p["src"] == "spot" and p["final"] for p in first["5m"])
    assert all(p["kept"] for p in first["5m"] if p["final"])  # every final candle is in MongoDB

    restart(gold, monkeypatch)
    monkeypatch.setattr(main, "xau_futures_basis", lambda: -31.5)   # the basis is measured again: -$11.5
    gold.curve = {"t": 0, "hours": [int(clock.t) // 3600 * 3600 - 3600 * k for k in range(120, 0, -1)],
                  "vals": [-31.5] * 120}
    clock.t += 20                                             # the same candles, still the same minute

    for tf, old in first.items():
        again = {p["t"]: p for p in main.get_xau_candles(tf)}
        closed = [p for p in old if p["final"]]
        assert closed
        for p in closed:
            q = again[p["t"]]
            assert (q["o"], q["h"], q["l"], q["c"]) == (p["o"], p["h"], p["l"], p["c"]), (tf, p["t"])
            assert q["src"] == p["src"] and q["final"] and q["kept"]
        r = main.analyze_timeframe(tf, list(again.values()), "xau", now=clock.t)
        assert r["confirmation"]["history_stable"]


def test_without_a_database_history_is_marked_unconfirmed(gold, clock, monkeypatch):
    gold.coll = None                                          # MongoDB not configured
    monkeypatch.setattr(main, "FROZEN", gold.store())
    clock.t = T_ODD + 3 * 3600
    record(gold.rec, 120, price=mid_at)
    first = main.get_xau_candles("5m")
    assert not any(p["kept"] for p in first)
    r = main.analyze_timeframe("5m", first, "xau", now=clock.t)
    assert r["signal_state"] == "unconfirmed" and r["confirmed_signal"] is None
    assert "history_not_persisted" in r["confirmation"]["reasons"]
    assert r["closed_signal"] in ("BUY", "SELL", "WAIT")      # the reading is still shown, not as confirmed

    restart(gold, monkeypatch)                                 # ... and this is why: after a restart
    monkeypatch.setattr(main, "xau_futures_basis", lambda: -31.5)
    again = {p["t"]: p for p in main.get_xau_candles("5m")}
    moved = [p for p in first if p["final"] and p["src"] == "fut" and again[p["t"]]["c"] != p["c"]]
    assert moved                                              # closed futures candles moved by the new basis


def test_failed_database_write_is_unconfirmed_then_retried(gold, clock, monkeypatch):
    clock.t = T_ODD + 3 * 3600
    record(gold.rec, 60, price=mid_at)
    gold.coll.fail = fakedb.ServerSelectionTimeoutError("no MongoDB server")
    pts = main.get_xau_candles("5m")
    assert not any(p["kept"] for p in pts)
    assert main.analyze_timeframe("5m", pts, "xau", now=clock.t)["signal_state"] == "unconfirmed"
    gold.coll.fail = None
    clock.t += xaufreeze.RETRY_SEC + 1
    record(gold.rec, 2, price=mid_at)
    pts = main.get_xau_candles("5m")
    assert all(p["kept"] for p in pts if p["final"])
    assert main.analyze_timeframe("5m", pts, "xau", now=clock.t)["signal_state"] in ("confirmed", "provisional")
    assert {d["kind"] for d in gold.coll.docs.values()} == {"shift", "spot"}
    assert any(kw.get("expireAfterSeconds") == 0 for _, _, kw in gold.coll.indexes.values())   # TTL index


def test_first_record_wins_between_two_processes(gold, clock):
    a = xaufreeze.Store(lambda: gold.coll, clock=now)
    b = xaufreeze.Store(lambda: gold.coll, clock=now)
    a.freeze_many("5m", [(1000, {"kind": "shift", "shift": -20.0})])
    got = b.freeze_many("5m", [(1000, {"kind": "shift", "shift": -31.5})])   # b loads a's record first
    assert got[1000]["shift"] == -20.0 and got[1000]["persisted"]
    c = xaufreeze.Store(lambda: gold.coll, clock=now)
    c.loaded.add("5m")                                        # c read the collection before a wrote
    got = c.freeze_many("5m", [(1000, {"kind": "shift", "shift": -31.5})])
    assert got[1000]["shift"] == -20.0                        # duplicate key: a's record adopted


# ================================================================ 2. quote timestamps
def poller_rec(fetch, t):
    c = Clock(t)
    return spotrec.Recorder(fetch=fetch, clock=c.time), c


def test_valid_quote_is_recorded_under_its_source_time():
    t = ts("2026-12-08T10:05:01")
    rec, _ = poller_rec(lambda: (2000.0, 2000.4, t - 1.5), t)   # quoted 10:04:59.5, received 10:05:01
    assert rec.poll_once() is True
    assert list(rec.minutes) == [int(ts("2026-12-08T10:04:00"))]  # the minute of the quote, not of receipt
    q = rec.quote()
    assert q["quote_time"] == t - 1.5 and q["received"] == t and q["age_sec"] == pytest.approx(1.5)


def test_missing_timestamp_is_rejected():
    t = T_ODD
    rec, _ = poller_rec(lambda: (2000.0, 2000.4, None), t)
    assert rec.poll_once() is False and rec.minutes == {} and rec.rejected["missing"] == 1
    js = [{"spreadProfilePrices": [{"bid": 2000.0, "ask": 2000.4}]}]   # Swissquote without "ts"
    assert spotrec.parse_quote(js)[2] is None


def test_future_timestamp_is_rejected_beyond_the_tolerance():
    t = T_ODD
    rec, _ = poller_rec(lambda: (2000.0, 2000.4, t + spotrec.QUOTE_MAX_AHEAD + 55), t)
    assert rec.poll_once() is False and rec.rejected["future"] == 1 and rec.minutes == {}
    rec2, _ = poller_rec(lambda: (2000.0, 2000.4, t + 3), t)  # a clock 3 s apart: accepted
    assert rec2.poll_once() is True


def test_stale_cached_quote_is_rejected_and_ages_by_source_time():
    t0 = T_ODD
    rec, c = poller_rec(lambda: (2000.0, 2000.4, t0), t0 + 1)
    assert rec.poll_once() is True
    c.t = t0 + 6
    assert rec.poll_once() is False and rec.minutes[int(t0) // 60 * 60]["n"] == 1   # same quote again: once
    c.t = t0 + 16
    assert rec.quote(max_age=15) is None                      # received 10 s ago, but quoted 16 s ago
    c.t = t0 + spotrec.QUOTE_MAX_AGE + 1
    assert rec.poll_once() is False and rec.rejected["stale"] == 1
    old, _ = poller_rec(lambda: (2000.0, 2000.4, t0 - 120), t0)   # a cached quote from 2 minutes ago
    assert old.poll_once() is False and old.rejected["stale"] == 1 and old.minutes == {}


def test_spot_quote_skips_a_stale_fresh_quote_and_says_it_has_no_quote_time(gold, clock, monkeypatch):
    monkeypatch.setattr(spotrec, "fetch_quote", lambda: (2000.0, 2000.4, clock.t - 90))

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"spot_usd_oz": 1999.5}
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: R())
    q = main.spot_quote()
    assert q["source"].startswith("xaus.com") and q["price"] == 1999.5 and q["as_of"] is None
    assert gold.rec.minutes == {}                             # the stale quote was not recorded
    monkeypatch.setattr(spotrec, "fetch_quote", lambda: (2000.0, 2000.4, clock.t - 2))
    q = main.spot_quote()
    assert q["source"].startswith("Swissquote") and q["as_of"] == clock.t - 2 and q["received"] == clock.t


def test_spot_candle_is_final_only_once_no_quote_for_it_can_still_arrive(gold, clock):
    end = ts("2026-12-08T11:05:00")                           # the 11:00 5m candle ends here
    for q in range(end - 2400, end - 2, 5):                   # 40 minutes of quotes, the last at 11:04:55
        gold.rec.add(q, mid_at(q) - 0.2, mid_at(q) + 0.2, received=q + 1.5)
    clock.t = end + 1                                         # closed by the clock, but a quote may be on its way
    pts = main.get_xau_candles("5m")
    c = next(p for p in pts if p["t"] == end - 300)
    assert c["src"] == "spot" and c["final"] is False and c["kept"] is False
    r = main.analyze_timeframe("5m", pts, "xau", now=clock.t)
    assert r["closed_at"] == end - 300 and r["signal_state"] in ("confirmed", "provisional")   # just closed: no warning
    gold.rec.add(end - 0.5, 2099.8, 2100.2, received=end + 2)  # quoted 11:04:59.5, arrives late
    gold.rec.add(end + 1, 2100.3, 2100.7, received=end + 3)
    clock.t = end + 3
    c = next(p for p in main.get_xau_candles("5m") if p["t"] == end - 300)
    assert c["final"] and c["kept"] and c["c"] == pytest.approx(2100.0)   # frozen with its real close


def test_price_age_is_the_source_quote_age(api, monkeypatch):
    monkeypatch.setenv("XAU_SPOT_MODE", "on")
    import time as real_time
    t = real_time.time()
    rec = spotrec.Recorder()
    rec.add(t - 8, 2001.10, 2001.50, received=t - 1)          # quoted 8 s ago, received 1 s ago
    monkeypatch.setattr(spotrec, "RECORDER", rec)
    monkeypatch.setattr(main, "_price_cache", {})
    d = api.client.get("/price", params={"symbol": "xau"}).json()
    assert 7 <= d["age_sec"] <= 10 and d["age_basis"] == "source quote time"
    assert d["price_as_of"] == datetime.fromtimestamp(t - 8, timezone.utc).isoformat()
    assert d["received_at"] == datetime.fromtimestamp(t - 1, timezone.utc).isoformat()
    assert d["feed_mode"] == "on" and d["stale"] is False


# ================================================================ 3. warm-up at arbitrary start times
FIRST_WHOLE = {                                    # first whole recorded candle, per start and timeframe
    (T_ODD, "5m"): "10:10", (T_ODD, "15m"): "10:15", (T_ODD, "1h"): "11:00", (T_ODD, "4h"): "12:00",
    # started 13 s into 12:00: the 12:00 minute has no open, coverage starts at 12:01
    (T_EDGE, "5m"): "12:05", (T_EDGE, "15m"): "12:15", (T_EDGE, "1h"): "13:00", (T_EDGE, "4h"): "16:00",
}


@pytest.mark.parametrize("start,tf", list(FIRST_WHOLE), ids=[f"{'odd' if s == T_ODD else 'edge'}-{tf}" for s, tf in FIRST_WHOLE])
def test_warm_up_after_a_start_at_an_arbitrary_time(gold, clock, start, tf):
    sec = main.engine.TF_SEC[tf]
    first = ts(f"2026-12-08T{FIRST_WHOLE[(start, tf)]}:00")
    join = first + gold.lag                        # the delayed futures' newest candle reaches it
    poller = Poller(gold.rec, start)
    seen = set()
    t = start
    while t <= join + min(2 * sec, 3600):
        t += 60
        poller.advance(clock, t)
        pts = main.get_xau_candles(tf)
        r = main.analyze_timeframe(tf, pts, "xau", now=t)
        spot = [p for p in pts if p["src"] == "spot"]
        newest_fut = (t - gold.lag) // sec * sec
        seen.add(r["signal_state"])
        if t < join:
            assert not spot, f"{tf} spot-backed at +{(t - start) / 60:.0f} min, before the futures reach it"
            if newest_fut + sec + main.SETTLE_SEC <= t:   # a closed candle still waits for its source
                assert r["signal_state"] == "warming_up" and r["confirmed_signal"] is None
                assert r["confirmation"]["reasons"] == ["source_coverage_incomplete"]
            else:                                         # every closed candle is final futures
                assert r["signal_state"] in ("confirmed", "provisional")
        else:
            assert spot and spot[0]["t"] == first and [p["t"] for p in spot] == list(range(first, spot[-1]["t"] + 1, sec))
            q0 = min(q for q in poller.quotes if q >= first)     # a whole candle: opens at its first quote
            assert spot[0]["o"] == pytest.approx(mid_at(q0)) and q0 - first <= spotrec.POLL
            assert r["signal_state"] in ("confirmed", "provisional") and r["confirmed_signal"] is not None
        if r["confirmed_signal"] is not None:             # never a confirmed claim on unsettled candles
            settled = [p for p in pts if p["t"] + sec + main.SETTLE_SEC <= t]
            assert all(p["final"] and p["kept"] for p in settled)
        if t == start + 11 * 60 and tf in ("1h", "4h"):
            assert not spot                               # 11 minutes are not enough for 1h / 4h
    assert "warming_up" in seen


# ================================================================ 4. PAXG fallback (XAUS down)
@pytest.mark.parametrize("mode", ["off", "on"])
def test_paxg_fallback_never_reaches_the_confirmed_reading(gold, clock, monkeypatch, mode):
    monkeypatch.setenv("XAU_SPOT_MODE", mode)
    clock.t = ts("2026-12-08T11:02:30")                       # inside a 5m candle: the newest one is forming

    def xaus_down(tf):
        raise ValueError("XAUS chart unavailable: 503")
    monkeypatch.setattr(main, "xaus_chart", xaus_down)
    monkeypatch.setattr(main, "get_paxg_spot_candles", REAL_PAXG)
    monkeypatch.setattr(main, "get_coinbase_candles",
                        lambda product, interval, pages=1, aggregate_to=True: bars(interval, now(), base=-25))
    monkeypatch.setattr(main, "xau_basis", lambda: 1.0021)

    pts = main.get_candles("5m", "xau")
    assert {p["src"] for p in pts} == {"paxg"} and not any(p["kept"] for p in pts)
    assert pts[-1]["final"] is False and all(p["final"] for p in pts[:-1])
    assert "PAXG" in main.feed_info("xau", "5m")["source"]
    r = main.analyze_timeframe("5m", pts, "xau", now=clock.t)
    assert r["confirmed_signal"] is None and r["signal_state"] == "unconfirmed"
    assert "history_not_persisted" in r["confirmation"]["reasons"]
    assert r["closed_at"] == pts[-1]["t"]                     # the closed reading stops before the forming candle
    crash = [dict(p) for p in pts]
    crash[-1].update(c=crash[-2]["c"] - 80, l=crash[-2]["c"] - 81)
    r2 = main.analyze_timeframe("5m", crash, "xau", now=clock.t)
    assert r2["closed_signal"] == r["closed_signal"] and r2["closed_at"] == r["closed_at"]

    res = main.analyze_core("xau")
    assert res["overall_confirmed"] is None and res["overall_state"] == "unconfirmed"
    assert all(res["timeframes"][tf]["confirmed_signal"] is None for tf in main.ANALYZE_TFS)


# ================================================================ 6. the deployment switch and shadow mode
def test_mode_switch_defaults_to_the_legacy_path(monkeypatch):
    monkeypatch.delenv("XAU_SPOT_MODE", raising=False)
    assert main.xau_spot_mode() == "off"
    for raw, mode in (("", "off"), ("true", "off"), ("ON ", "on"), ("Shadow", "shadow"), ("off", "off")):
        monkeypatch.setenv("XAU_SPOT_MODE", raw)
        assert main.xau_spot_mode() == mode


def test_default_mode_serves_the_legacy_prices(gold, clock, monkeypatch):
    monkeypatch.delenv("XAU_SPOT_MODE")
    clock.t = T_ODD + 2 * 3600
    record(gold.rec, 90, price=mid_at)                        # a full recording exists, and is not used
    pts = main.get_xau_candles("5m")
    fut = bars("5m", clock.t - gold.lag)
    assert "spot" not in {p["src"] for p in pts} and not any(p["kept"] for p in pts)
    assert [p["c"] for p in pts[:len(fut) - 1]] == [f["c"] - 20.0 for f in fut[:-1]]   # futures + basis, as before
    assert pts[-1]["src"] == "paxg"                           # the PAXG live tail, as before
    assert main.analyze_timeframe("5m", pts, "xau", now=clock.t)["signal_state"] == "unconfirmed"
    monkeypatch.setattr(main, "spot_gold_legacy", lambda: 2001.234)
    d = main._fetch_price("xau")
    assert set(d) == {"price", "price_as_of"} and d["price"] == 2001.23
    assert main._price_ttl("xau") == 5
    assert main.spot_gold() == 2001.234


def test_recorder_and_shadow_job_start_only_when_switched_on(gold, monkeypatch):
    started = []
    monkeypatch.setattr(gold.rec, "start", lambda: started.append("recorder"))
    monkeypatch.setattr(main, "_start_xau_shadow", lambda: started.append("shadow"))
    monkeypatch.delenv("XAU_SPOT_MODE", raising=False)
    assert main._start_gold_feed() == "off" and started == []
    monkeypatch.setenv("XAU_SPOT_MODE", "shadow")
    assert main._start_gold_feed() == "shadow" and started == ["recorder", "shadow"]
    monkeypatch.setenv("XAU_SPOT_MODE", "on")
    assert main._start_gold_feed() == "on" and started == ["recorder", "shadow", "recorder"]


def _cache_prices(cache):
    return {k: [(p["t"], p["o"], p["h"], p["l"], p["c"], p.get("src")) for p in v[1]] for k, v in cache.items()}


def test_shadow_records_old_and_new_and_changes_nothing_served(gold, clock, monkeypatch):
    clock.t = T_ODD + 2 * 3600
    record(gold.rec, 90, price=mid_at)
    monkeypatch.setattr(main, "spot_gold_legacy", lambda: 1991.5)
    shadow = fakedb.Database()["xau_feed_shadow"]
    monkeypatch.setattr(main, "_log_coll", lambda name: shadow if name == "xau_feed_shadow" else None)
    monkeypatch.setattr(main, "_shadow_mem", [])
    monkeypatch.setattr(main, "_price_cache", {})

    monkeypatch.setenv("XAU_SPOT_MODE", "off")
    base = main.analyze_core("xau")
    base_price = main.get_price("xau")
    base_cache = _cache_prices(main._candle_cache)

    for name in ("_candle_cache", "_feed_meta", "_price_cache"):
        monkeypatch.setattr(main, name, {})
    monkeypatch.setenv("XAU_SPOT_MODE", "shadow")
    doc = main.shadow_once()
    assert main.analyze_core("xau") == base                   # the production answer is unchanged
    p = main.get_price("xau")
    assert p["price"] == base_price["price"] == 1991.5 and set(p) == set(base_price)
    assert _cache_prices(main._candle_cache) == base_cache    # only the legacy path's candles are cached
    assert not any(c[5] == "spot" for v in _cache_prices(main._candle_cache).values() for c in v)

    assert doc["mode"] == "shadow" and doc["price"]["old"] == 1991.5
    assert doc["price"]["new"] == pytest.approx(mid_at(clock.t), abs=0.01)
    assert doc["price"]["diff"] == pytest.approx(doc["price"]["new"] - 1991.5, abs=0.011)
    for tf in main.ANALYZE_TFS:
        row = doc["tf"][tf]
        assert row["old"]["signal"] == base["timeframes"][tf]["signal"]
        assert row["new"]["state"] in ("confirmed", "provisional", "warming_up", "unconfirmed")
        assert row["closed_closes"]["candles"] > 0
    assert "spot" in doc["tf"]["5m"]["new"]["sources"]
    assert doc["overall"]["old"] == base["overall_signal"]
    stored = list(shadow.find({}))
    assert len(stored) == 1 and stored[0]["t"] == int(clock.t)
    assert (stored[0]["expire_at"] - datetime.fromtimestamp(stored[0]["t"], timezone.utc)).days == main.SHADOW_DAYS
    assert any(kw.get("expireAfterSeconds") == 0 for _, _, kw in shadow.indexes.values())


def test_admin_reads_the_shadow_comparisons(api, monkeypatch):
    monkeypatch.setattr(main, "_shadow_mem", [])
    coll = api.db["xau_feed_shadow"]
    coll.insert_one({"_id": "xau_1", "t": 1, "price": {"old": 2000.0, "new": 2000.5, "diff": 0.5},
                     "tf": {tf: {"same_signal": tf != "1h", "closed_closes": {"candles": 12, "mean_abs": 0.2, "max_abs": 0.4}}
                            for tf in main.ANALYZE_TFS},
                     "overall": {"old": "WAIT", "new": "WAIT"}})
    h = {"Authorization": "Bearer " + api.owner_token()}
    assert api.client.get("/admin/xau-shadow").status_code in (401, 403)
    d = api.client.get("/admin/xau-shadow", headers=h).json()
    s = d["summary"]
    assert s["comparisons"] == 1 and s["price_gap_mean_abs"] == 0.5 and s["overall_same"] == 1
    assert s["tf"]["1h"]["same_signal"] == 0 and s["tf"]["5m"]["same_signal"] == 1
    assert s["tf"]["5m"]["closed_close_gap_mean_abs"] == 0.2



@pytest.mark.parametrize("setting,enabled", [(None, False), ("0", False), ("1", True)])
def test_decision_log_startup_requires_explicit_opt_in(monkeypatch, setting, enabled):
    if setting is None:
        monkeypatch.delenv("XAU_DECISION_LOG_ENABLED", raising=False)
    else:
        monkeypatch.setenv("XAU_DECISION_LOG_ENABLED", setting)
    started = []
    monkeypatch.setattr(main, "_start_gold_feed", lambda: None)
    monkeypatch.setattr(main, "_start_decision_log", lambda: started.append("decision"))
    monkeypatch.setattr(main.push, "start", lambda *args: None)
    monkeypatch.setattr(main.warroom, "configure", lambda **kwargs: None)
    monkeypatch.setattr(main.warroom, "start", lambda: None)
    monkeypatch.setattr(main, "_keep_awake", lambda: None)
    main._start_push()
    assert started == (["decision"] if enabled else [])
