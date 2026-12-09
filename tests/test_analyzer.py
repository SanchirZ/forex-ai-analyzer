"""The /analyze decision (RSI, EMA20, EMA50, MACD on 5m, 15m, 1h) and its data checks: no
BUY/SELL from old, missing or too few candles, or while the market is shut; /price says when
its price is old. No network: candles are made here (fresh, aligned to the current time)."""
import math
import time

import pytest

import main

NOW = time.time()


def candles(f, tf="5m", n=300, end=NOW, gap=0):
    sec = main.engine.TF_SEC[tf]
    last = (int(end) // sec) * sec - gap
    return [{"t": last - (n - 1 - i) * sec, "o": f(i), "h": f(i) + 1, "l": f(i) - 1, "c": f(i), "v": 1.0}
            for i in range(n)]


UP = lambda i: 2000 + 0.3 * i + 4 * math.sin(i / 2 + 4.5)       # rising, RSI ~59: BUY
DOWN = lambda i: 2000 - 0.3 * i + 4 * math.sin(i / 2 + 1.5)     # falling, RSI ~42: SELL
RALLY = lambda i: 2000 + 3 * i                                   # straight up, RSI 100: overbought


# ---------------------------------------------------------------- indicators against references
def ref_ema(xs, n):
    a, out = 2 / (n + 1), [xs[0]]
    for x in xs[1:]:
        out.append(out[-1] + a * (x - out[-1]))
    return out


def ref_rsi(xs, n=14):
    ch = [b - a for a, b in zip(xs, xs[1:])]
    g = sum(max(c, 0) for c in ch[:n]) / n
    l = sum(max(-c, 0) for c in ch[:n]) / n
    for c in ch[n:]:
        g, l = (g * (n - 1) + max(c, 0)) / n, (l * (n - 1) + max(-c, 0)) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def test_rsi_wilder_textbook_example():
    # Wilder's 14-period example data; first RSI by hand: avg gain 3.34/14, avg loss 1.40/14
    xs = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28]
    assert main.rsi(xs) == pytest.approx(100 - 100 / (1 + 3.34 / 1.40), abs=1e-9)
    assert main.rsi(xs) == pytest.approx(70.46, abs=0.01)
    more = xs + [46.00, 46.03, 46.41, 46.22, 45.64]
    assert main.rsi(more) == pytest.approx(ref_rsi(more), abs=1e-9)


def test_rsi_edges():
    assert main.rsi([1.0] * 30) == 50.0
    assert main.rsi([float(i) for i in range(30)]) == 100.0
    assert main.rsi([float(-i) for i in range(30)]) == 0.0


def test_ema_and_macd_match_reference():
    xs = [UP(i) for i in range(300)]
    for n in (12, 20, 26, 50):
        assert main.ema(xs, n) == pytest.approx(ref_ema(xs, n))
    r = main.analyze_timeframe("5m", candles(UP), "xau", now=NOW)["indicators"]
    macd = [a - b for a, b in zip(ref_ema(xs, 12), ref_ema(xs, 26))]
    assert r["EMA20"] == pytest.approx(ref_ema(xs, 20)[-1], abs=0.01)
    assert r["EMA50"] == pytest.approx(ref_ema(xs, 50)[-1], abs=0.01)
    assert r["MACD"] == pytest.approx(macd[-1], abs=1e-4)
    assert r["MACD_signal"] == pytest.approx(ref_ema(macd, 9)[-1], abs=1e-4)
    assert r["RSI"] == pytest.approx(ref_rsi(xs), abs=0.01)


def test_ema_seed_settles_within_the_window():
    """The EMA starts from the first close (not an SMA); by the last of 300 candles the start no
    longer matters (EMA50 weight of the first close: (49/51)^299 < 1e-5)."""
    xs = [UP(i) for i in range(300)]
    sma_seeded = ref_ema([sum(xs[:50]) / 50] + xs[1:], 50)
    assert abs(main.ema(xs, 50)[-1] - sma_seeded[-1]) < 0.01


# ---------------------------------------------------------------- decision rules
@pytest.mark.parametrize("f,want", [(UP, "BUY"), (DOWN, "SELL"), (RALLY, "WAIT")])
def test_decision(f, want):
    r = main.analyze_timeframe("5m", candles(f), "xau", now=NOW)
    ind = r["indicators"]
    assert r["signal"] == want
    if want == "BUY":
        assert ind["EMA20"] > ind["EMA50"] and ind["MACD"] > ind["MACD_signal"] and 50 < ind["RSI"] < 70
    if want == "SELL":
        assert ind["EMA20"] < ind["EMA50"] and ind["MACD"] < ind["MACD_signal"] and 30 < ind["RSI"] < 50
    if f is RALLY:
        assert ind["RSI"] >= 70                     # overbought: no BUY


# ---------------------------------------------------------------- data checks
@pytest.mark.parametrize("tf", ["1m", "5m", "15m", "1h"])
def test_fresh_candles_pass_every_timeframe(tf):
    assert main.analyze_timeframe(tf, candles(UP, tf), "xau", now=NOW)["data"]["age_sec"] == 0


@pytest.mark.parametrize("tf,gap", [("1m", 30 * 60), ("5m", 40 * 60), ("15m", 60 * 60), ("1h", 3 * 3600)])
def test_old_candles_refused(tf, gap):
    with pytest.raises(main.StaleData):
        main.analyze_timeframe(tf, candles(UP, tf, gap=gap), "xau", now=NOW)


def test_too_few_or_broken_candles_refused():
    with pytest.raises(main.StaleData):
        main.analyze_timeframe("5m", candles(UP, n=60), "xau", now=NOW)
    pts = candles(UP)
    for p in pts[-250:]:
        p["c"] = float("nan")                        # broken prices are dropped, not used
    with pytest.raises(main.StaleData):
        main.analyze_timeframe("5m", pts, "xau", now=NOW)


def test_market_hours():
    from datetime import datetime, timezone
    at = lambda *a: datetime(*a, tzinfo=timezone.utc).timestamp()
    sat = at(2026, 12, 12, 15)                        # Saturday
    tue_break = at(2026, 12, 8, 22, 10)               # Tuesday 17:10 New York (winter, UTC-5): gold's daily break
    tue_open = at(2026, 12, 9, 0, 10)                 # Tuesday 19:10 New York
    assert datetime.fromtimestamp(sat, timezone.utc).weekday() == 5
    assert main.market_closed("xau", sat) and main.market_closed("eur", sat)
    assert not main.market_closed("btc", sat)
    assert main.market_closed("xau", tue_break) and not main.market_closed("eur", tue_break)
    assert not main.market_closed("xau", tue_open)


# ---------------------------------------------------------------- the endpoints
@pytest.fixture
def premium(api):
    tok = api.register("analyst@example.com")
    r = api.client.post("/admin/users/plan", json={"login": "analyst@example.com", "plan": "premium", "days": 30},
                        headers={"Authorization": "Bearer " + api.owner_token(), "X-Forwarded-For": "198.51.100.1"})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + tok}


def _feed(monkeypatch, make):
    monkeypatch.setattr(main, "get_candles", lambda tf, symbol="xau", pages=1: make(tf))
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)


def test_analyze_buy_on_fresh_data(api, premium, monkeypatch):
    _feed(monkeypatch, lambda tf: candles(UP, tf))
    d = api.client.get("/analyze", headers=premium).json()
    assert d["overall_signal"] == "BUY" and d["data_status"] == "ok" and d["confidence"] is None
    assert all(d["timeframes"][tf]["data"]["age_sec"] == 0 for tf in main.ANALYZE_TFS)


def test_analyze_one_stale_timeframe_gives_no_signal(api, premium, monkeypatch):
    _feed(monkeypatch, lambda tf: candles(UP, tf, gap=3 * 3600 if tf == "15m" else 0))
    d = api.client.get("/analyze", headers=premium).json()
    assert d["overall_signal"] == "DATA UNAVAILABLE" and d["data_status"] == "unavailable"
    t15 = d["timeframes"]["15m"]
    assert t15["signal"] == "UNAVAILABLE" and t15["error"] == "Data stale"
    assert t15["data"]["status"] == "stale" and t15["data"]["age_sec"] > t15["data"]["limit_sec"]
    assert "price" not in t15 and "indicators" not in t15        # nothing computed from old candles
    assert "15m" in d["reason"]


def test_analyze_source_down(api, premium, monkeypatch):
    def down(tf, symbol="xau", pages=1):
        raise ValueError("XAUS chart unavailable")
    monkeypatch.setattr(main, "get_candles", down)
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)
    d = api.client.get("/analyze", headers=premium).json()
    assert d["overall_signal"] == "DATA UNAVAILABLE"
    assert {r["signal"] for r in d["timeframes"].values()} == {"UNAVAILABLE"}


def test_analyze_market_closed_is_wait(api, premium, monkeypatch):
    monkeypatch.setattr(main, "get_candles", lambda tf, symbol="xau", pages=1: candles(UP, tf))
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: True)
    d = api.client.get("/analyze", headers=premium).json()
    assert d["overall_signal"] == "WAIT" and d["data_status"] == "market_closed"
    assert "BUY" not in {r["signal"] for r in d["timeframes"].values()}


def test_analyze_needs_a_plan(api):
    assert api.client.get("/analyze").status_code == 401


def test_price_says_when_it_is_old(api, monkeypatch):
    main._price_cache.clear()
    monkeypatch.setattr(main, "_fetch_price", lambda symbol: {"price": 2650.5, "price_as_of": "2026-12-08T10:00:00+00:00"})
    d = api.client.get("/price").json()
    assert d["price"] == 2650.5 and d["stale"] is False and d["age_sec"] <= 1
    main._price_cache["xau"] = (time.time() - 300, {**main._price_cache["xau"][1], "fetched": time.time() - 300})

    def down(symbol):
        raise ValueError("source down")
    monkeypatch.setattr(main, "_fetch_price", down)
    d = api.client.get("/price").json()                 # the last price, marked old
    assert d["stale"] is True and d["age_sec"] >= 299
    main._price_cache.clear()
    assert api.client.get("/price").status_code == 502  # nothing to show: an error, not a made-up price


def test_ai_analysis_never_runs_on_old_data_and_states_no_confidence(api, premium, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-not-a-key")
    monkeypatch.setattr(main, "market_closed", lambda symbol, now=None: False)
    monkeypatch.setattr(main, "get_candles", lambda tf, symbol="xau", pages=1: candles(UP, tf, gap=4 * 3600))
    called = []
    monkeypatch.setattr(main.requests, "post", lambda *a, **k: called.append(1))
    main.AI_CACHE.clear(); main.AI_CALLS.clear()
    r = api.client.get("/ai-analyze", headers=premium)
    assert r.status_code == 503 and "DATA UNAVAILABLE" in r.json()["detail"] and not called
    import inspect
    assert "confidence_percent" not in inspect.getsource(main.run_ai_analysis)
