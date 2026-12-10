"""Gold feed → /analyze per timeframe: the real get_candles / get_xau_candles / _live_tail path with
the two sources (XAUS futures, Coinbase PAXG) faked. Production showed 5m UNAVAILABLE next to real
15m / 1H signals; the cases here are the ways that happens (futures late + PAXG live tail failing,
5m source missing, source timeout, an older cached copy served after a failed refresh), plus the
market-closed state and the rule that gold is never priced with a made-up spot/PAXG ratio.

In every case the other timeframes keep their own real result, the overall signal is never BUY/SELL
while a timeframe is missing, and the missing timeframe carries no price or indicators."""
import math
import time

import pytest
import requests

import main

UP = lambda i: 2000 + 0.3 * i + 4 * math.sin(i / 2 + 4.5)


def bars(tf, end, n=300, f=UP):
    """n candles of timeframe tf, the newest starting in the slot that holds time `end`."""
    sec = main.engine.TF_SEC[tf]
    last = (int(end) // sec) * sec
    return [{"t": last - (n - 1 - i) * sec, "o": f(i), "h": f(i) + 1, "l": f(i) - 1, "c": f(i), "v": 1.0}
            for i in range(n)]


@pytest.fixture
def feed(monkeypatch):
    """Fake XAUS + PAXG sources. Set .lag (futures delay, sec), .tail (None = works, or an exception
    to raise), .futures_error / .paxg_error (per timeframe: exception to raise)."""
    class Feed:
        lag = 12 * 60                                  # the futures feed's normal delay
        tail = None
        futures_error = {}
        paxg_error = {}
        calls = []

    f = Feed()
    monkeypatch.delenv("XAU_SPOT_MODE", raising=False)  # the default: the legacy production path
    for name in ("_candle_cache", "_feed_meta", "_backoff"):
        monkeypatch.setattr(main, name, {})
    monkeypatch.setattr(main, "_key_locks", {}, raising=False)
    monkeypatch.setattr(main, "_rec_basis", {"b": None, "t": 0.0, "n": 0})
    monkeypatch.setattr(main, "FROZEN", main.xaufreeze.Store(lambda: None))
    monkeypatch.setattr(main.spotrec, "RECORDER", main.spotrec.Recorder())   # empty: no spot recording

    def xaus_chart(tf):
        f.calls.append(("xaus", tf))
        if tf in f.futures_error:
            raise f.futures_error[tf]
        return bars(tf, time.time() - f.lag)

    def paxg(tf, pages=1):
        f.calls.append(("paxg", tf, pages))
        if tf in f.paxg_error:
            raise f.paxg_error[tf]
        if pages == 1 and f.tail is not None and tf in ("5m", "15m", "1h") and ("xaus", tf) in f.calls[-2:]:
            raise f.tail                               # the live tail call made right after xaus_chart
        return bars(tf, time.time())

    monkeypatch.setattr(main, "xaus_chart", xaus_chart)
    monkeypatch.setattr(main, "get_paxg_spot_candles", paxg)
    monkeypatch.setattr(main, "xau_futures_basis", lambda: 5.0)
    monkeypatch.setattr(main, "xau_basis_curve", lambda: {"t": 0, "hours": [], "vals": []})
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)
    return f


@pytest.fixture
def premium(api):
    tok = api.register("gold@example.com")
    r = api.client.post("/admin/users/plan", json={"login": "gold@example.com", "plan": "premium", "days": 30},
                        headers={"Authorization": "Bearer " + api.owner_token(), "X-Forwarded-For": "198.51.100.1"})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + tok}


def analyze(api, premium):
    r = api.client.get("/analyze", headers=premium)
    assert r.status_code == 200
    return r.json()


def assert_real(tf_result):
    """A timeframe analysed from fresh candles: its own signal, price and indicators."""
    assert tf_result["signal"] in ("BUY", "SELL", "WAIT")
    assert tf_result["data"]["status"] == "ok"
    assert tf_result["data"]["age_sec"] <= tf_result["data"]["limit_sec"]
    assert isinstance(tf_result["price"], float) and tf_result["indicators"]["RSI"] is not None


def assert_missing(tf_result, status):
    assert tf_result["signal"] == "UNAVAILABLE" and tf_result["data"]["status"] == status
    assert "price" not in tf_result and "indicators" not in tf_result


def test_all_fresh_with_live_tail(api, premium, feed):
    d = analyze(api, premium)
    assert d["data_status"] == "ok" and d["overall_signal"] in ("BUY", "SELL", "WAIT")
    for tf in main.ANALYZE_TFS:
        assert_real(d["timeframes"][tf])
        assert d["timeframes"][tf]["data"]["age_sec"] == 0
        assert d["timeframes"][tf]["data"]["source"] == "XAUS futures→spot + PAXG live tail"


def test_5m_stale_when_futures_late_and_live_tail_fails(api, premium, feed, capsys):
    """The production picture: futures ~30 min late and the PAXG tail failing makes only 5m stale
    (limit 5 + 15 min); 15m (30 min) and 1H (75 min) are still within theirs."""
    feed.lag = 30 * 60
    feed.tail = requests.ReadTimeout("read timed out")
    d = analyze(api, premium)
    t5 = d["timeframes"]["5m"]
    assert_missing(t5, "stale")
    assert t5["error"] == "Data stale" and t5["data"]["age_sec"] > t5["data"]["limit_sec"] == 1200
    assert t5["data"]["source"] == "XAUS futures→spot; PAXG live tail failed (ReadTimeout)"
    assert "min old" in t5["data"]["reason"]
    assert_real(d["timeframes"]["15m"])
    assert_real(d["timeframes"]["1h"])
    assert d["overall_signal"] == "DATA UNAVAILABLE" and d["data_status"] == "unavailable"
    assert "5m" in d["reason"] and "15m" not in d["reason"]
    log = capsys.readouterr().out
    assert "xau 5m: live tail failed: ReadTimeout" in log and "analyze xau 5m: stale data" in log


def test_5m_missing_when_both_sources_fail(api, premium, feed):
    feed.futures_error = {"5m": ValueError("XAUS chart unavailable: 503")}
    feed.paxg_error = {"5m": requests.HTTPError("502 Bad Gateway")}
    d = analyze(api, premium)
    t5 = d["timeframes"]["5m"]
    assert_missing(t5, "unavailable")
    assert t5["error"] == "Data unavailable" and t5["data"]["reason"] == "source error (HTTPError)"
    assert_real(d["timeframes"]["15m"])
    assert_real(d["timeframes"]["1h"])
    assert d["overall_signal"] == "DATA UNAVAILABLE"


def test_5m_source_timeout(api, premium, feed):
    feed.futures_error = {"5m": ValueError("XAUS chart unavailable: timed out")}
    feed.paxg_error = {"5m": requests.ConnectTimeout("https://api.example.invalid/x?token=abc timed out")}
    d = analyze(api, premium)
    t5 = d["timeframes"]["5m"]
    assert_missing(t5, "unavailable")
    assert t5["data"]["reason"] == "source timeout (ConnectTimeout)"
    assert "example.invalid" not in str(d) and "token" not in str(d)     # no URL / query leaks out
    assert_real(d["timeframes"]["15m"])
    assert_real(d["timeframes"]["1h"])
    assert d["overall_signal"] == "DATA UNAVAILABLE"


def test_futures_down_uses_paxg_and_says_so(api, premium, feed):
    feed.futures_error = {tf: ValueError("XAUS chart unavailable: 429") for tf in main.ANALYZE_TFS}
    d = analyze(api, premium)
    for tf in main.ANALYZE_TFS:
        assert_real(d["timeframes"][tf])
        assert d["timeframes"][tf]["data"]["source"] == "PAXG→spot (XAUS futures failed: ValueError)"


def test_market_closed(api, premium, feed, monkeypatch):
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: True)
    feed.lag = 50 * 3600                             # the weekend: the newest candle is Friday's
    feed.paxg_error = {tf: ValueError("XAUS chart unavailable") for tf in main.ANALYZE_TFS}
    d = analyze(api, premium)
    assert d["overall_signal"] == "WAIT" and d["data_status"] == "market_closed"
    for tf in main.ANALYZE_TFS:
        r = d["timeframes"][tf]
        assert r["signal"] not in ("BUY", "SELL") and r["data"]["market_closed"] is True


def test_older_cached_copy_after_failed_refresh(api, premium, feed):
    """get_candles serves its last good copy (< 1 hour) when a refresh fails: the answer says so,
    and once that copy is too old for 5m the 5m result is stale while 15m / 1H go on."""
    analyze(api, premium)                            # fills the cache from working sources
    for key, (t, pts) in list(main._candle_cache.items()):
        main._candle_cache[key] = (t - 25 * 60, [dict(p, t=p["t"] - 25 * 60) for p in pts])
    feed.futures_error = {tf: ValueError("XAUS chart unavailable") for tf in main.ANALYZE_TFS}
    feed.paxg_error = {tf: requests.ReadTimeout("timed out") for tf in main.ANALYZE_TFS}
    d = analyze(api, premium)
    t5 = d["timeframes"]["5m"]
    assert_missing(t5, "stale")
    assert t5["data"]["refresh_error"] == "ReadTimeout" and t5["data"]["copy_age_sec"] >= 25 * 60
    for tf in ("15m", "1h"):
        assert_real(d["timeframes"][tf])
        assert d["timeframes"][tf]["data"]["refresh_error"] == "ReadTimeout"
    assert d["overall_signal"] == "DATA UNAVAILABLE"
    # older than an hour: no copy is served at all
    for key, (t, pts) in list(main._candle_cache.items()):
        main._candle_cache[key] = (t - 3600, pts)
    d = analyze(api, premium)
    assert {r["signal"] for r in d["timeframes"].values()} == {"UNAVAILABLE"}


def test_no_made_up_spot_paxg_ratio(monkeypatch):
    """Before the first successful spot/PAXG measurement gold has no spot price: PAXG candles are
    not passed off as spot with a ratio of 1.0."""
    monkeypatch.setattr(main, "_xau_k", {"k": None, "t": 0.0})

    def down(*a, **k):
        raise requests.ConnectTimeout("timed out")
    monkeypatch.setattr(main.requests, "get", down)
    with pytest.raises(ValueError, match="no spot/PAXG ratio"):
        main.xau_basis()
    monkeypatch.setattr(main, "get_coinbase_candles", lambda *a, **k: bars("5m", time.time()))
    with pytest.raises(ValueError):
        main.get_paxg_spot_candles("5m")
    # a measured ratio is kept (and used) while a refresh fails
    monkeypatch.setattr(main, "_xau_k", {"k": 1.004, "t": 0.0})
    assert main.xau_basis() == 1.004
