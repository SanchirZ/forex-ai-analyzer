"""Gold data reliability (live audit 2026-12-09, research/live_feed_audit.py):
- the newest candles come from recorded Swissquote spot quotes, not from the PAXG token;
- a closed candle is never rewritten later (no repainted history when the basis is measured again);
- /price says what it is (Swissquote spot, bid, ask, spread) and how old;
- /analyze tells a provisional reading (forming candle) from a confirmed one (closed candles) and says
  why a timeframe is WAIT.
These run the new path (XAU_SPOT_MODE=on); the default is the legacy path (test_gold_feed_safety.py).
No network: Swissquote, XAUS and PAXG are faked."""
import math
import time

import pytest

import fakedb
import main
import spotrec
import xaufreeze

UP = lambda i: 2000 + 0.3 * i + 4 * math.sin(i / 2 + 4.5)


def bars(tf, end, n=300, f=UP, base=0.0):
    sec = main.engine.TF_SEC[tf]
    last = (int(end) // sec) * sec
    return [{"t": last - (n - 1 - i) * sec, "o": f(i) + base, "h": f(i) + base + 1, "l": f(i) + base - 1,
             "c": f(i) + base, "v": 1.0} for i in range(n)]


# ---------------------------------------------------------------- the recorder
def test_quote_parser_takes_the_tightest_valid_profile():
    js = [{"ts": 1_700_000_000_000, "spreadProfilePrices": [
        {"bid": 2000.0, "ask": 2001.0}, {"bid": 2000.2, "ask": 2000.5}, {"bid": 0, "ask": 1}]}]
    bid, ask, qt = spotrec.parse_quote(js)
    assert (bid, ask) == (2000.2, 2000.5) and qt == 1_700_000_000
    assert spotrec.parse_quote([{"spreadProfilePrices": [{"bid": 5, "ask": 4}]}]) is None


def test_recorder_builds_minutes_and_candles():
    r = spotrec.Recorder()
    t0 = 1_800_000_000 // 300 * 300
    for k in range(0, 600, 5):                               # 10 minutes, a quote every 5 s
        r.add(t0 + k, 2000 + k / 100, 2000.4 + k / 100)
    c5 = r.candles(300, t0)
    assert [c["t"] for c in c5] == [t0, t0 + 300]
    assert c5[0]["minutes"] == 5 and c5[0]["quotes"] == 60 and c5[0]["src"] == "spot"
    assert c5[0]["o"] == pytest.approx(2000.2) and c5[0]["c"] == pytest.approx(2000.2 + 2.95)
    assert c5[0]["v"] == 0.0                                 # quotes are not traded volume


def test_coverage_is_the_unbroken_run_up_to_now():
    r = spotrec.Recorder(clock=lambda: 1_800_000_000 + 59)
    now_min = 1_800_000_000 // 60 * 60
    for m in (now_min - 600, now_min - 300, now_min - 240, now_min - 180, now_min - 120, now_min - 60, now_min):
        r.add(m + 1, 2000, 2000.4)
    assert r.covered_since() == now_min - 300                # the gap at -540..-360 breaks the run
    r2 = spotrec.Recorder(clock=lambda: 1_800_000_000 + 500)
    r2.add(1_800_000_000 - 3600, 2000, 2000.4)
    assert r2.covered_since() is None                        # nothing recent: no coverage


def test_failed_quote_is_a_gap_never_a_price():
    def down():
        raise ValueError("no quote")
    r = spotrec.Recorder(fetch=down)
    assert r.poll_once() is False and r.minutes == {} and r.quote() is None


# ---------------------------------------------------------------- joining spot to the futures
class Clock:
    """Stands in for the time module inside main: time() is what the test sets, the rest is real."""
    def __init__(self, t):
        self.t = float(t)

    def time(self):
        return self.t

    def __getattr__(self, name):
        return getattr(time, name)


def now():
    return main.time.time()                    # the real clock, or a test's Clock


def paxg_bars(tf, end):
    """PAXG at spot as get_paxg_spot_candles marks it: the forming candle not final, none kept."""
    sec = main.engine.TF_SEC[tf]
    return [dict(p, src="paxg", final=p["t"] + sec <= end, kept=False) for p in bars(tf, end, base=-20)]


@pytest.fixture
def gold(monkeypatch):
    """The new path (XAU_SPOT_MODE=on) on faked sources: XAUS futures `lag` seconds late, PAXG $20
    below, a basis of -20, a MongoDB collection for frozen candles (g.coll; None: no database)."""
    class G:
        curve = {"t": 0, "hours": [], "vals": []}
        lag = 11 * 60
        coll = fakedb.Database()["xau_frozen"]
    g = G()
    monkeypatch.setenv("XAU_SPOT_MODE", "on")
    for name in ("_candle_cache", "_feed_meta", "_backoff"):
        monkeypatch.setattr(main, name, {})
    monkeypatch.setattr(main, "_key_locks", {}, raising=False)
    monkeypatch.setattr(main, "_rec_basis", {"b": None, "t": 0.0, "n": 0})
    monkeypatch.setattr(main, "xaus_chart", lambda tf: bars(tf, now() - g.lag))
    monkeypatch.setattr(main, "get_paxg_spot_candles", lambda tf, pages=1: paxg_bars(tf, now()))
    monkeypatch.setattr(main, "xau_futures_basis", lambda: -20.0)
    monkeypatch.setattr(main, "xau_basis_curve", lambda: g.curve)
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)
    g.store = lambda: xaufreeze.Store(lambda: g.coll, clock=now)     # a new process: nothing in memory
    monkeypatch.setattr(main, "FROZEN", g.store())
    rec = spotrec.Recorder(clock=now)
    monkeypatch.setattr(spotrec, "RECORDER", rec)
    g.rec = rec
    return g


def record(rec, minutes, price=lambda t: 1990.0):
    end = now()
    for t in range(int(end) - minutes * 60, int(end) + 1, 5):
        rec.add(t, price(t) - 0.2, price(t) + 0.2)


def test_newest_candles_are_recorded_spot_when_the_recording_reaches_the_futures(gold):
    record(gold.rec, 40)
    pts = main.get_xau_candles("5m")
    srcs = [p.get("src") for p in pts]
    assert srcs[-1] == "spot" and "paxg" not in srcs and "fill" not in srcs
    first_spot = srcs.index("spot")
    assert all(s == "fut" for s in srcs[:first_spot]) and all(s == "spot" for s in srcs[first_spot:])
    ts = [p["t"] for p in pts]
    assert all(b - a == 300 for a, b in zip(ts, ts[1:]))       # no hole, no duplicate at the join
    assert pts[-1]["c"] == pytest.approx(1990.0)


def test_paxg_tail_only_while_the_recorder_warms_up(gold):
    record(gold.rec, 3)                                         # 3 minutes: does not reach the futures
    pts = main.get_xau_candles("5m")
    assert "spot" not in {p.get("src") for p in pts}
    assert pts[-1].get("src") in ("paxg", "fut+paxg")


def test_basis_measured_from_recorded_spot(gold):
    # spot is the futures price - 23.5 for the whole recording: the measured basis is -23.5
    fut = {p["t"]: p["c"] for p in bars("5m", time.time() - gold.lag)}
    record(gold.rec, 60, price=lambda t: fut.get(t // 300 * 300, 2000.0) - 23.5)
    pts = main.xaus_chart("5m")
    assert main._recorded_basis("5m", pts) == pytest.approx(-23.5, abs=0.01)


def test_closed_candles_keep_their_shift_when_the_curve_changes(gold):
    gold.curve = {"t": 0, "hours": [int(time.time()) // 3600 * 3600 - 3600 * k for k in range(100, 0, -1)],
                  "vals": [-20.0] * 100}
    first = main.get_xau_candles("15m")
    gold.curve = {"t": 0, "hours": gold.curve["hours"], "vals": [-32.0] * 100}   # measured again: -$12
    again = main.get_xau_candles("15m")
    old = {p["t"]: p["c"] for p in first if p["t"] + 900 <= time.time() - 3600}
    assert old and all(abs(p["c"] - old[p["t"]]) < 1e-9 for p in again if p["t"] in old)


def test_warm_up_candles_are_not_final_and_stay_out_of_the_confirmed_reading(gold):
    # live audit after the fix (2026-12-10): right after a restart the newest closed 15m/1h candle was
    # still the delayed futures one (or the PAXG tail) and changed for ~11 minutes. Such candles are
    # marked not final, and the confirmed reading stops before them.
    record(gold.rec, 3)                                         # warming up: PAXG tail path
    pts = main.get_xau_candles("5m")
    fut = [p for p in pts if p.get("src") == "fut"]
    assert all(p["final"] for p in fut[:-1])
    newest_fut_t = max(p["t"] for p in pts if p.get("src") in ("fut", "fut+paxg"))
    assert all(p.get("final") is False for p in pts if p["t"] >= newest_fut_t)
    r = main.analyze_timeframe("5m", pts, "xau")
    assert r["closed_at"] is not None and r["closed_at"] <= newest_fut_t
    assert set(r["data"]["recent_candle_sources"]) & {"paxg", "fill", "fut+paxg"}
    assert r["signal_state"] == "warming_up" and r["confirmed_signal"] is None   # never a confirmed claim
    assert r["confirmation"]["reasons"] == ["source_coverage_incomplete"]


def test_recorded_spot_candles_are_final_once_closed(gold):
    record(gold.rec, 40)
    pts = main.get_xau_candles("5m")
    assert all(p["final"] for p in pts[:-1]) and pts[-1]["final"] is False   # only the forming candle is not
    r = main.analyze_timeframe("5m", pts, "xau")
    assert r["confirmed_at"] == pts[-1]["t"]                    # confirmed up to the last closed candle
    assert "spot" in r["data"]["recent_candle_sources"]


# ---------------------------------------------------------------- /price
def test_price_is_swissquote_spot_with_bid_ask(api, monkeypatch):
    monkeypatch.setenv("XAU_SPOT_MODE", "on")
    rec = spotrec.Recorder()
    rec.add(time.time(), 2001.10, 2001.50)
    monkeypatch.setattr(spotrec, "RECORDER", rec)
    monkeypatch.setattr(main, "_price_cache", {})
    d = api.client.get("/price", params={"symbol": "xau"}).json()
    assert d["price"] == pytest.approx(2001.30) and d["bid"] == 2001.10 and d["ask"] == 2001.50
    assert d["spread"] == pytest.approx(0.40) and d["source"].startswith("Swissquote")


# ---------------------------------------------------------------- provisional vs confirmed, WAIT reasons
def test_forming_candle_reading_is_marked_provisional():
    now = time.time()
    pts = bars("5m", now, n=300, f=lambda i: 2000 + 0.3 * i + 4 * math.sin(i / 2 + 4.5))
    closed = main.analyze_timeframe("5m", pts, "xau", now=now)
    assert closed["confirmed_signal"] is not None
    crash = [dict(p) for p in pts]
    crash[-1].update(c=crash[-2]["c"] - 60, l=crash[-2]["c"] - 61)    # the forming candle collapses
    r = main.analyze_timeframe("5m", crash, "xau", now=now)
    assert r["confirmed_signal"] == closed["confirmed_signal"]        # closed candles: unchanged
    assert r["signal"] != r["confirmed_signal"] and r["signal_state"] == "provisional"


def test_confirmed_reading_never_uses_the_forming_candle():
    now = time.time()
    pts = bars("15m", now, n=300)
    a = main.analyze_timeframe("15m", pts, "xau", now=now)
    b = main.analyze_timeframe("15m", pts[:-1] + [dict(pts[-1], c=pts[-1]["c"] + 500)], "xau", now=now)
    assert a["confirmed_signal"] == b["confirmed_signal"] and a["confirmed_at"] == b["confirmed_at"]


def test_wait_says_rsi_overbought_in_a_straight_rally():
    now = time.time()
    r = main.analyze_timeframe("5m", bars("5m", now, f=lambda i: 2000 + 3 * i), "xau", now=now)
    assert r["signal"] == "WAIT"
    assert [w["code"] for w in r["wait_reason"]] == ["rsi_overbought"]


def test_combine_is_the_unchanged_overall_rule():
    assert main.combine(["BUY", "BUY", "WAIT"]) == "BUY"
    assert main.combine(["BUY", "BUY", "SELL"]) == "WAIT"
    assert main.combine(["SELL", "WAIT", "SELL"]) == "SELL"
    assert main.combine(["BUY", "WAIT", "WAIT"]) == "WAIT"
