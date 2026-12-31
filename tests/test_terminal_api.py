"""Backend parts the redesigned terminal reads: ADX next to the /analyze indicators (shown only:
the BUY/SELL/WAIT rule is unchanged) and the economic calendar's freshness (/news says when it was
fetched and whether that copy is old or missing, instead of showing old events as current)."""
import math
import time

import pytest
import requests

import main
from test_analyzer import DOWN, UP, candles


@pytest.mark.parametrize("f", [UP, DOWN, lambda i: 2000 + 5 * math.sin(i / 3)])
def test_adx_shown_and_signal_rule_unchanged(f):
    pts = candles(f, "15m")
    r = main.analyze_timeframe("15m", points=pts, symbol="xau")
    ind = r["indicators"]
    assert ind["ADX"] == round(main.engine.adx(main._clean_points(pts))[-1], 2)
    assert 0 <= ind["ADX"] <= 100
    # the decision is still EMA20/EMA50 + MACD + RSI band only
    if ind["EMA20"] > ind["EMA50"] and ind["MACD"] > ind["MACD_signal"] and 50 < ind["RSI"] < 70:
        want = "BUY"
    elif ind["EMA20"] < ind["EMA50"] and ind["MACD"] < ind["MACD_signal"] and 30 < ind["RSI"] < 50:
        want = "SELL"
    else:
        want = "WAIT"
    assert r["signal"] == want


def test_known_signals_did_not_move():
    assert main.analyze_timeframe("5m", points=candles(UP, "5m"), symbol="xau")["signal"] == "BUY"
    assert main.analyze_timeframe("5m", points=candles(DOWN, "5m"), symbol="xau")["signal"] == "SELL"


class _Resp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


@pytest.fixture
def news_cache(monkeypatch):
    monkeypatch.setattr(main, "_news_cache", {"t": 0, "items": [], "fail_t": 0})


def test_news_unavailable_is_said(api, news_cache, monkeypatch):
    def down(*a, **k):
        raise requests.ConnectTimeout("timed out")
    monkeypatch.setattr(main.requests, "get", down)
    d = api.client.get("/news").json()
    assert d["events"] == [] and d["status"] == "unavailable" and d["stale"] is True and d["updated"] is None


def test_news_fields_and_filter(api, news_cache, monkeypatch):
    feed = [
        {"title": "CPI m/m", "country": "USD", "impact": "High", "date": "2026-12-10T08:30:00-05:00",
         "forecast": "0.3%", "previous": "0.2%"},
        {"title": "Retail Sales", "country": "USD", "impact": "Medium", "date": "2026-12-10T08:30:00-05:00"},
        {"title": "ECB Rate", "country": "EUR", "impact": "High", "date": "2026-12-11T08:15:00-05:00"},
        {"title": "bad date", "country": "USD", "impact": "High", "date": "tomorrow"},
    ]
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: _Resp(feed))
    d = api.client.get("/news").json()
    assert d["status"] == "ok" and d["stale"] is False and abs(d["updated"] - time.time()) < 5
    assert len(d["events"]) == 1
    ev = d["events"][0]
    assert ev == {"title": "CPI m/m", "country": "USD", "time": 1796909400, "impact": "High",
                  "forecast": "0.3%", "previous": "0.2%", "actual": ""}


def test_news_old_copy_is_stale(api, news_cache):
    main._news_cache.update(t=time.time() - 7 * 3600, fail_t=time.time(),
                            items=[{"title": "NFP", "country": "USD", "time": 1, "forecast": "", "previous": ""}])
    d = api.client.get("/news").json()
    assert d["status"] == "stale" and d["stale"] is True and len(d["events"]) == 1


CACHED = [{"title": "NFP", "country": "USD", "time": 1, "forecast": "", "previous": ""}]


@pytest.mark.parametrize("age_h", [3.1, 4.5, 5.9])
def test_news_failed_refresh_with_cached_events_is_stale(api, news_cache, monkeypatch, age_h):
    """A 3-6 hour old copy (younger than NEWS_STALE_SEC) whose refresh then fails: the events are
    still served, but marked stale, not "ok"."""
    t = time.time() - age_h * 3600
    main._news_cache.update(t=t, fail_t=0, items=list(CACHED))
    calls = []

    def down(*a, **k):
        calls.append(1)
        raise requests.ConnectTimeout("timed out")
    monkeypatch.setattr(main.requests, "get", down)
    d = api.client.get("/news").json()
    assert calls, "the 3 h cache should have tried a refresh"
    assert main._news_cache["fail_t"] > main._news_cache["t"]
    assert d["events"] == CACHED
    assert d["status"] == "stale" and d["stale"] is True and d["updated"] == int(t)


def test_news_status_failure_after_success():
    now = time.time()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(main, "_news_cache", {"t": now - 4 * 3600, "fail_t": now - 60, "items": list(CACHED)})
        assert main.news_status(now)["status"] == "stale"
        m.setattr(main, "_news_cache", {"t": now - 4 * 3600, "fail_t": now - 5 * 3600, "items": list(CACHED)})
        assert main.news_status(now)["status"] == "ok"            # the failure was before the last success
        m.setattr(main, "_news_cache", {"t": now - 600, "fail_t": now - 60, "items": []})
        assert main.news_status(now)["status"] == "stale"


@pytest.mark.parametrize("payload", [{}, {"events": []}, [None]])
def test_malformed_calendar_payload_not_fresh(api, news_cache, monkeypatch, payload):
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: _Resp(payload))
    d = api.client.get("/news").json()
    assert d["status"] == "unavailable" and d["stale"] is True


def test_calendar_does_not_guess_timezone(api, news_cache, monkeypatch):
    feed = [{"title": "CPI", "country": "USD", "impact": "High", "date": "2026-12-10T08:30:00"},
            {"title": "NFP", "country": "USD", "impact": "High", "date": "2026-12-10T08:30:00-05:00"}]
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: _Resp(feed))
    assert [e["title"] for e in api.client.get("/news").json()["events"]] == ["NFP"]
