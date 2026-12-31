
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
import requests
import os
import json
import ipaddress
import math
import time
import threading
import hmac
import bisect
import contextlib
from datetime import datetime, timezone
from typing import Optional

import engine
import history
import licensing
import accounts
import push
import warroom
import audit
from council import runner as council_runner
import ratelimit
import spotrec
import opportunity
import xaufreeze
app = FastAPI(title="Forex AI Analyzer")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://sanchirz.github.io"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
CHART_URL = "https://xaus.com/api/v1/chart"
PRICE_URL = "https://xaus.com/api/v1/spot?compact=1"
COINBASE_URL = "https://api.exchange.coinbase.com/products/BTC-USD"
COINBASE_PAXG_URL = "https://api.exchange.coinbase.com/products/PAXG-USD"
_CB_POOL = __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers=3)
KRAKEN_URL = "https://api.kraken.com/0/public"
HTTP_HEADERS = {"User-Agent": "forex-ai-analyzer/1.0", "Accept": "application/json"}
# XAUS sometimes refuses unknown clients; fall back to a browser-like and a plain request
XAUS_HEADER_SETS = [
    {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
     "Accept": "application/json,text/plain,*/*", "Referer": "https://xaus.com/"},
    None,
    HTTP_HEADERS,
]
CACHE_TTL = {"1m": 15, "5m": 30, "15m": 60, "30m": 60, "1h": 120, "4h": 300, "1d": 600}
_candle_cache = {}
_price_cache = {}
_backoff = {}          # symbol -> time until which we do not call the source
# What the cached copy of each (symbol, interval, pages) is: which feed it came from, when it was
# fetched, and the last refresh error (when get_candles serves an older copy after a failure).
# /analyze reports it per timeframe so a stale 5m can be traced to its source. No secrets here:
# only feed names and exception class names.
_feed_meta = {}
_src_note = threading.local()


def _note_source(text):
    """Set by the gold feed (get_xau_candles / _live_tail) for the fetch running in this thread."""
    _src_note.text = text


def feed_info(symbol, interval, pages=1, now=None):
    """Where the candles get_candles serves for this key came from, and how old that copy is."""
    now = time.time() if now is None else now
    key = (symbol, interval, pages)
    with _cache_lock:
        meta = dict(_feed_meta.get(key) or {})
        hit = _candle_cache.get(key)
    out = {"source": meta.get("source") or SYMBOLS.get(symbol, {}).get("source")}
    if hit:
        out["copy_age_sec"] = max(0, int(now - hit[0]))
    if meta.get("error") and meta.get("error_at", 0) >= (hit[0] if hit else 0):
        out["refresh_error"] = meta["error"]          # the newest refresh failed: older copy served
    return out
_cache_lock = threading.Lock()
PRICE_TTL = {"xau": 5, "btc": 2, "eur": 3}
_key_locks = {}


def _key_lock(key):
    with _cache_lock:
        if key not in _key_locks:
            _key_locks[key] = threading.Lock()
        return _key_locks[key]

APP_VERSION = "2026.12.08-warroom"
INTERVALS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]
# M1 was dropped: backtests showed spread costs turn its signals into losses
ANALYZE_TFS = ["5m", "15m", "1h"]
SYMBOLS = {
    "xau": {"name": "XAUUSD", "source": "COMEX→spot"},
    "btc": {"name": "BTCUSD", "source": "Coinbase"},
    "eur": {"name": "EURUSD", "source": "Kraken"},
}


def pages_needed(interval, limit):
    """How many 300-candle Coinbase pages are needed for `limit` candles."""
    factor = {"30m": 2, "4h": 4}.get(interval, 1)
    return math.ceil(limit * factor / 300)


def check_symbol(symbol):
    symbol = (symbol or "xau").lower()
    if symbol not in SYMBOLS:
        raise HTTPException(status_code=400, detail="Use symbol=xau, btc or eur")
    return symbol


def aggregate(points, seconds):
    """Merge smaller candles into bigger ones (e.g. 1h -> 4h)."""
    buckets = {}
    for p in points:
        bucket_time = (int(p["t"]) // seconds) * seconds
        buckets.setdefault(bucket_time, []).append(p)

    result = []
    for timestamp, group in sorted(buckets.items()):
        group.sort(key=lambda x: x["t"])
        result.append({
            "t": timestamp,
            "o": float(group[0]["o"]),
            "h": max(float(x["h"]) for x in group),
            "l": min(float(x["l"]) for x in group),
            "c": float(group[-1]["c"]),
            "v": sum(float(x.get("v", 0) or 0) for x in group)
        })
    return result


SWISSQUOTE_URL = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD"
_xau_k = {"k": None, "t": 0.0}


# ---------------------------------------------------------------- gold feed mode (deployment switch)
def xau_spot_mode():
    """Which gold data path serves the site, from the env var XAU_SPOT_MODE (read on every call):
    off     DEFAULT. The production path as it was before PR #14, unchanged: COMEX futures candles
            moved to spot by the measured basis (xau_shift) with the PAXG live tail, the xaus.com spot
            price (Swissquote as fallback) cached 5 s; the Swissquote recorder does not run.
    shadow  Production stays exactly "off". The Swissquote recorder runs and a background job
            (shadow_once, every 60 s) computes the new path beside it and stores old vs new prices,
            closes and signals (MongoDB xau_feed_shadow, 30 days; GET /admin/xau-shadow). Nothing it
            computes is served, cached for requests or used for a signal, alert or decision.
    on      The new path: recorded Swissquote spot candles joined to the futures, closed candles
            frozen across restarts (xaufreeze), quotes checked and aged by their source time.
    Anything else counts as "off"."""
    v = (os.getenv("XAU_SPOT_MODE") or "off").strip().lower()
    return v if v in ("off", "shadow", "on") else "off"


def _price_ttl(symbol):
    if symbol == "xau" and xau_spot_mode() == "on":
        return 2                                    # the recorder holds a fresh quote: no fetch per request
    return PRICE_TTL[symbol]


def spot_gold_legacy():
    """Spot XAUUSD per troy ounce: xaus.com spot, else the Swissquote bid/ask middle (the production
    price before PR #14, kept unchanged for XAU_SPOT_MODE off/shadow)."""
    try:
        r = requests.get(PRICE_URL, headers=XAUS_HEADER_SETS[0], timeout=6)
        r.raise_for_status()
        v = float(r.json().get("spot_usd_oz") or 0)
        if v > 0:
            return v
    except (requests.RequestException, ValueError, TypeError) as exc:
        print("xaus spot failed:", type(exc).__name__, exc)
    r = requests.get(SWISSQUOTE_URL, headers=XAUS_HEADER_SETS[0], timeout=6)
    r.raise_for_status()
    p = r.json()[0]["spreadProfilePrices"][0]
    return (float(p["bid"]) + float(p["ask"])) / 2


def spot_quote():
    """Spot XAUUSD now (new path): {price (bid/ask middle), bid, ask, spread, source, as_of, received}.
    as_of is the SOURCE quote time (Swissquote's own timestamp), received when this server got it.
    1. the spot recorder's newest quote, if its source time is at most 15 s old;
    2. a fresh Swissquote quote, if its timestamp passes spotrec.check_quote_time (present, at most
       QUOTE_MAX_AGE s old, at most QUOTE_MAX_AHEAD s in the future);
    3. xaus.com spot (no bid/ask, no quote time: as_of None; measured 1-3 minutes behind Swissquote in
       fast moves, so last)."""
    q = spotrec.RECORDER.quote(max_age=15)
    if q:
        return {"price": q["mid"], "bid": q["bid"], "ask": q["ask"], "spread": q["spread"],
                "source": "Swissquote spot (bid/ask middle)", "as_of": q["quote_time"], "received": q["received"]}
    try:
        bid, ask, qt = spotrec.fetch_quote()
        received = time.time()
        bad = spotrec.check_quote_time(qt, received)
        if bad:
            raise ValueError(f"Swissquote quote time {bad}")
        spotrec.RECORDER.add(qt, bid, ask, received=received)
        return {"price": (bid + ask) / 2, "bid": bid, "ask": ask, "spread": ask - bid,
                "source": "Swissquote spot (bid/ask middle)", "as_of": qt, "received": received}
    except Exception as exc:                          # noqa: BLE001
        print("Swissquote spot failed:", type(exc).__name__, exc)
    r = requests.get(PRICE_URL, headers=XAUS_HEADER_SETS[0], timeout=6)
    r.raise_for_status()
    v = float(r.json().get("spot_usd_oz") or 0)
    if v <= 0:
        raise ValueError("no spot gold price")
    return {"price": v, "bid": None, "ask": None, "spread": None, "source": "xaus.com spot (no bid/ask)",
            "as_of": None, "received": time.time()}


def spot_gold():
    """Spot XAUUSD per troy ounce: the new path's quote when XAU_SPOT_MODE=on, else the legacy price."""
    if xau_spot_mode() == "on":
        return spot_quote()["price"]
    return spot_gold_legacy()


def xau_basis():
    """Spot gold / PAXG (Coinbase): PAXG candles times this sit at the spot price. Refreshed every
    minute while gold trades; kept through the weekend, when spot is shut and PAXG still moves."""
    now = time.time()
    k = _xau_k["k"]
    if k and (now - _xau_k["t"] < 60 or history._closed(now, 18)):
        return k
    try:
        tok = requests.get(f"{COINBASE_PAXG_URL}/ticker", headers=HTTP_HEADERS, timeout=8)
        tok.raise_for_status()
        ratio = spot_gold() / float(tok.json()["price"])
        if 0.97 < ratio < 1.03:                      # a sane premium/discount of the token
            _xau_k.update(k=ratio, t=now)
            return ratio
        print("xau basis out of range:", ratio)
    except Exception as exc:
        print("xau basis failed:", type(exc).__name__, exc)
    if not k:                                        # never measured: no made-up 1.0, PAXG is not spot
        raise ValueError("no spot/PAXG ratio measured yet")
    return k


def xaus_chart(interval):
    """COMEX gold futures candles (front month, as xaus.com serves them), unshifted."""
    ranges = {"1m": "5d", "5m": "5d", "15m": "5d", "30m": "1mo", "1h": "3mo", "4h": "3mo", "1d": "1y"}
    params = {"symbol": "xau", "range": ranges[interval], "interval": "1h" if interval == "4h" else interval}
    last_error = None
    for headers in XAUS_HEADER_SETS:
        try:
            response = requests.get(CHART_URL, params=params, headers=headers, timeout=8)
            if getattr(response, "status_code", 200) == 429:
                raise requests.HTTPError("429 Too Many Requests")
            response.raise_for_status()
            points = response.json().get("points", [])
            if points:
                pts = [{"t": int(p["t"]), "o": float(p["o"]), "h": float(p["h"]), "l": float(p["l"]),
                        "c": float(p["c"]), "v": float(p.get("v") or 0)} for p in points]
                if interval == "4h":
                    return aggregate(pts, 14400)
                if interval != "1d":                 # the forming candle carries its last trade's time
                    pts = aggregate(pts, {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600}[interval])
                return pts
        except requests.HTTPError as exc:
            last_error = exc
            if "429" in str(exc):
                break
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            last_error = exc
    raise ValueError(f"XAUS chart unavailable: {last_error}")


_xau_fut = {"b": None, "t": 0.0}


def xau_futures_basis():
    """PAXG-at-spot minus the front-month future, as the median over the 5m candles both have in the
    last 3 hours (the futures feed is ~10 minutes late, so the newest prices can't be compared).
    Refreshed every minute while gold trades; None if it can't be measured yet."""
    now = time.time()
    b = _xau_fut["b"]
    if b is not None and (now - _xau_fut["t"] < 60 or history._closed(now, 18)):
        return b
    try:
        fut = {p["t"]: p["c"] for p in xaus_chart("5m") if p["t"] > now - 3 * 3600}
        tok = {p["t"]: p["c"] for p in get_paxg_spot_candles("5m", 1) if p["t"] in fut}
        diffs = sorted(tok[t] - fut[t] for t in tok)
        if len(diffs) >= 6:
            diff = diffs[len(diffs) // 2]
            if abs(diff) < 0.03 * max(fut.values()):
                _xau_fut.update(b=diff, t=now)
                return diff
            print("xau futures basis out of range:", diff)
    except Exception as exc:
        print("xau futures basis failed:", type(exc).__name__, exc)
    return b


_xau_curve = {"t": 0.0, "hours": [], "vals": []}


def xau_basis_curve():
    """Spot minus future hour by hour over the last ~75 days (median of the 13 hours around each).
    The futures feed is the front month and is not back-adjusted, so spot - future jumps by $20-40
    at every contract roll and drifts between rolls: one value for the whole history moved older
    candles (and their signals) by up to the roll gap. Refreshed every 10 minutes while gold trades."""
    now = time.time()
    if _xau_curve["hours"] and (now - _xau_curve["t"] < 600 or history._closed(now, 18)):
        return _xau_curve
    try:
        k = xau_basis()
        fut = {p["t"]: p["c"] for p in xaus_chart("1h") if p["t"] + 3600 <= now - 600}   # closed hours
        pax = {p["t"]: p["c"] * k for p in get_coinbase_candles("PAXG-USD", "1h", 6, aggregate_to=False)}
        raw = [(t, pax[t] - fut[t]) for t in sorted(fut) if t in pax]
        if len(raw) >= 24:
            hours, vals = [], []
            for j, (t, _) in enumerate(raw):
                win = sorted(v for _, v in raw[max(0, j - 6):j + 7])
                hours.append(t)
                vals.append(win[len(win) // 2])
            _xau_curve.update(t=now, hours=hours, vals=vals)
    except Exception as exc:
        print("xau basis curve failed:", type(exc).__name__, exc)
    return _xau_curve


def xau_shift(t, live):
    """Spot minus future for a futures candle that starts at t: from the hourly curve, and the live
    value (xau_futures_basis) after its last hour or if there is no curve."""
    c = xau_basis_curve()
    hours = c["hours"]
    if not hours or (live is not None and t >= hours[-1] + 3600):
        return live
    return c["vals"][max(0, bisect.bisect_right(hours, t) - 1)]


def _live_tail(pts, interval):
    """The futures feed is ~10 minutes late: extend its last candle and add the newer ones from PAXG
    at spot, filling minutes without PAXG trades with flat candles so the chart has no holes."""
    try:
        tail = get_paxg_spot_candles(interval, 1)
    except Exception as exc:
        print(f"xau {interval}: live tail failed: {type(exc).__name__}: {exc}")
        _note_source(f"XAUS futures→spot; PAXG live tail failed ({type(exc).__name__})")
        return pts
    if not pts or not tail:
        _note_source("XAUS futures→spot; PAXG live tail empty")
        return pts
    _note_source("XAUS futures→spot + PAXG live tail")
    sec = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}[interval]
    out = [dict(p) for p in pts]
    last = out[-1]
    by_t = {c["t"]: c for c in tail}
    same = by_t.get(last["t"])
    if same:                                            # the futures candle still forming: finish it live
        last.update(h=max(last["h"], same["h"]), l=min(last["l"], same["l"]), c=same["c"], src="fut+paxg", final=False, kept=False)
    for c in tail:
        if c["t"] <= last["t"] or c["t"] > time.time():
            continue
        prev = out[-1]
        t = prev["t"] + sec
        while t < c["t"] and c["t"] - t <= 30 * sec:
            if history.in_session(t, sec, 18):
                out.append({"t": t, "o": prev["c"], "h": prev["c"], "l": prev["c"], "c": prev["c"], "v": 0.0,
                            "src": "fill", "final": False, "kept": False})   # no PAXG trade in this slot: a copy of the last price
            t += sec
        out.append(dict(c, src="paxg", final=False, kept=False))
    return out


def get_xau_candles(interval, pages=1):
    """Gold candles from the path XAU_SPOT_MODE selects: "on" the new spot path (xau_candles_spot),
    otherwise the legacy production path (xau_candles_legacy). Every candle carries
        src    "fut" futures moved to spot, "spot" recorded Swissquote spot, "paxg" PAXG at spot,
               "fut+paxg" the newest futures candle finished with PAXG, "fill" a flat copy (no trade)
        final  False while its source can still revise it (forming, the delayed futures' newest
               candle, the PAXG tail)
        kept   True only if its value is frozen in MongoDB and survives a restart (xaufreeze)."""
    if xau_spot_mode() == "on":
        return xau_candles_spot(interval, pages)
    return xau_candles_legacy(interval, pages)


def xau_candles_legacy(interval, pages=1):
    """The production path before PR #14, prices unchanged: COMEX futures candles (liquid, smooth,
    like TradingView) moved by spot - future of their own hour (xau_shift), with the PAXG live tail;
    if those are unavailable, PAXG candles scaled to spot. Daily candles: PAXG at spot (a year of
    futures spans six contract rolls). The shift is measured again every 10 minutes and applied to
    every candle, so no candle here is kept (closed history can move)."""
    if interval == "1d":
        _note_source("PAXG→spot")
        return get_paxg_spot_candles("1d", max(2, pages))
    try:
        pts = xaus_chart(interval)
        b = xau_futures_basis()
        if b is None:
            raise ValueError("no spot/futures basis yet")
        moved = []
        newest = pts[-1]["t"] if pts else None
        for p in pts:
            s = xau_shift(p["t"], b)
            moved.append({"t": p["t"], "o": p["o"] + s, "h": p["h"] + s, "l": p["l"] + s, "c": p["c"] + s, "v": p["v"],
                          "src": "fut", "final": p["t"] != newest, "kept": False})
        return _live_tail(moved, interval)
    except Exception as exc:
        print(f"xau {interval}: futures feed failed ({type(exc).__name__}: {exc}), using PAXG")
        _note_source(f"PAXG→spot (XAUS futures failed: {type(exc).__name__})")
        return get_paxg_spot_candles(interval, pages)


def xau_candles_spot(interval, pages=1):
    """The new path (XAU_SPOT_MODE=on; also computed by the shadow job): COMEX futures moved to spot by
    the basis measured from recorded spot (else xau_futures_basis), the newest candles from the
    Swissquote recorder once its coverage reaches the futures (_spot_join; the PAXG tail until then),
    and every final candle frozen at its first value (_freeze_closed). Falls back to PAXG at spot."""
    if interval == "1d":
        _note_source("PAXG→spot")
        return get_paxg_spot_candles("1d", max(2, pages))
    try:
        pts = xaus_chart(interval)
        b = _recorded_basis(interval, pts)
        if b is None:
            b = xau_futures_basis()
        if b is None:
            raise ValueError("no spot/futures basis yet")
        now = time.time()
        newest = pts[-1]["t"] if pts else None          # the futures feed's newest candle: still forming there
        fut, shifts, moved = {}, {}, []
        for p in pts:
            s = xau_shift(p["t"], b)
            fut[p["t"]], shifts[p["t"]] = p, s
            moved.append({"t": p["t"], "o": p["o"] + s, "h": p["h"] + s, "l": p["l"] + s, "c": p["c"] + s, "v": p["v"],
                          "src": "fut", "final": p["t"] != newest})
        joined = _spot_join(moved, interval, now)
        if joined is not None:
            _note_source("XAUS futures→spot + Swissquote spot (live)")
            series = joined
        else:
            series = _live_tail(moved, interval)
        return _freeze_closed(interval, series, fut, shifts)
    except Exception as exc:
        print(f"xau {interval}: futures feed failed ({type(exc).__name__}: {exc}), using PAXG")
        _note_source(f"PAXG→spot (XAUS futures failed: {type(exc).__name__})")
        return get_paxg_spot_candles(interval, pages)


# ---------------------------------------------------------------- no repainted history
# Every 10 minutes xau_basis_curve() is measured again; applying the new curve to old candles moved the
# whole chart by up to $12 (live audit: all 299 5m candles changed 3 times in 30 minutes) and flipped
# signals computed on candles that had already closed. On the new path a final candle keeps the value it
# was first served with, also across restarts (xaufreeze: MongoDB, else memory only and marked so).
FROZEN = xaufreeze.Store(lambda: _log_coll("xau_frozen"), clock=lambda: time.time())


def _freeze_closed(interval, series, fut, shifts):
    """Give every candle that was ever served as final its first value back: a futures candle its
    first shift, a spot candle its first OHLC (a frozen spot candle stays spot when the recorder no
    longer has it: after a restart the last closed spot candles would otherwise turn into the PAXG
    tail). New final candles are frozen now. Sets `kept` (True: frozen in MongoDB)."""
    offers = []
    for c in series:
        if c.get("final") is False:
            continue
        if c.get("src") == "spot":
            offers.append((c["t"], {"kind": "spot", "o": c["o"], "h": c["h"], "l": c["l"], "c": c["c"]}))
        elif c["t"] in shifts and shifts[c["t"]] is not None:
            offers.append((c["t"], {"kind": "shift", "shift": shifts[c["t"]]}))
    stored = FROZEN.freeze_many(interval, offers) if offers else {}
    out = []
    for c in series:
        c = dict(c)
        rec = stored.get(c["t"])
        if rec is None:
            rec = FROZEN.get(interval, c["t"])          # served as final before (e.g. before a restart, when
        if rec is None:                                 # it was recorded spot and is the PAXG tail now)
            c["kept"] = False
        elif rec["kind"] == "spot":
            c.update(o=rec["o"], h=rec["h"], l=rec["l"], c=rec["c"], v=0.0, src="spot", final=True,
                     kept=rec["persisted"])
        elif c["t"] in fut:
            f, s = fut[c["t"]], rec["shift"]
            c = {"t": c["t"], "o": f["o"] + s, "h": f["h"] + s, "l": f["l"] + s, "c": f["c"] + s, "v": f["v"],
                 "src": "fut", "final": True, "kept": rec["persisted"]}
        else:
            c["kept"] = False
        out.append(c)
    return out


_rec_basis = {"b": None, "t": 0.0, "n": 0}


def _recorded_basis(interval, fut):
    """Spot minus futures measured directly: recorded Swissquote spot closes against the closes of
    the same closed futures candles (median, >= 3 candles); the 5m value is shared with the other
    timeframes for 10 minutes. None until the recorder overlaps the futures feed."""
    sec = engine.TF_SEC[interval]
    since = spotrec.RECORDER.covered_since()
    if since is not None and fut:
        spot = {c["t"]: c for c in spotrec.RECORDER.candles(sec, -(-since // sec) * sec) if c["minutes"] * 60 >= sec}
        diffs = sorted(spot[p["t"]]["c"] - p["c"] for p in fut[:-1] if p["t"] in spot)
        if len(diffs) >= 3:
            b = diffs[len(diffs) // 2]
            if abs(b) < 0.03 * fut[-1]["c"]:
                _rec_basis.update(b=b, t=time.time(), n=len(diffs))
                return b
    if _rec_basis["b"] is not None and time.time() - _rec_basis["t"] < 600:
        return _rec_basis["b"]
    return None


def _spot_join(moved, interval, now=None):
    """The newest candles from the recorded Swissquote spot minutes, when the recorder's unbroken
    coverage reaches back to the newest futures candle (no hole between the two). The futures part
    keeps its candles; from the first WHOLE recorded candle on, every candle is real spot. That first
    candle starts at the first timeframe boundary inside the coverage, so after a start at an arbitrary
    time the join comes per timeframe: once the delayed futures (~11 min) reach that boundary (a 1h
    chart needs up to ~71 minutes, a 4h chart up to ~4 h 11 min). None until then: warming up.
    A spot candle is final once no quote for it can still arrive (spotrec.Recorder.settled_until)."""
    if not moved:
        return None
    sec = engine.TF_SEC[interval]
    since = spotrec.RECORDER.covered_since(now)
    if since is None:
        return None
    start = -(-since // sec) * sec                  # first whole candle inside the coverage
    if start > moved[-1]["t"]:
        return None                                 # the recording does not reach the futures yet
    now = time.time() if now is None else now
    settled = spotrec.RECORDER.settled_until(now)
    spot = [dict(c, final=c["t"] + sec <= settled) for c in spotrec.RECORDER.candles(sec, start) if c["t"] >= start]
    if not spot:
        return None
    return [p for p in moved if p["t"] < start] + spot


def get_paxg_spot_candles(interval, pages=1):
    """Gold: Coinbase PAXG-USD candles (the token backed 1:1 by gold) scaled to the spot price, with
    the weekend (spot gold closed) left out. Same source as the long backtest; thin on 1m."""
    sec = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}[interval]
    base = get_coinbase_candles("PAXG-USD", interval, pages, aggregate_to=False)
    base_sec = {"30m": 900, "4h": 3600}.get(interval, sec)
    base = [p for p in base if history.in_session(p["t"], base_sec, 18)]
    if sec != base_sec:
        base = aggregate(base, sec)
    k = xau_basis()
    now = time.time()
    # a forming PAXG candle is not final; none is kept: the spot/PAXG ratio k is measured again every
    # minute and rescales the whole history
    return [{"t": p["t"], "o": p["o"] * k, "h": p["h"] * k, "l": p["l"] * k, "c": p["c"] * k, "v": p["v"],
             "src": "paxg", "final": p["t"] + sec <= now, "kept": False} for p in base]


def get_btc_candles(interval, pages=1):
    return get_coinbase_candles("BTC-USD", interval, pages)


def get_coinbase_candles(product, interval, pages=1, aggregate_to=True):
    # Coinbase supports 60, 300, 900, 3600, 21600, 86400 seconds (max 300 candles)
    granularity = {
        "1m": 60, "5m": 300, "15m": 900, "30m": 900,
        "1h": 3600, "4h": 3600, "1d": 86400
    }[interval]

    now = int(time.time())
    n = max(1, min(pages, 10 if interval == "15m" else 6))    # 15m: BTC volume breakout needs ~30 days

    def fetch(k):
        """Page k: the 300 candles ending k*300 candles ago (newest first, as Coinbase sends them)."""
        params = {"granularity": granularity}
        if pages > 1:
            end = now - k * granularity * 300
            params["start"] = datetime.fromtimestamp(end - granularity * 300, timezone.utc).isoformat()
            params["end"] = datetime.fromtimestamp(end, timezone.utc).isoformat()
        for attempt in range(3):
            response = requests.get(f"https://api.exchange.coinbase.com/products/{product}/candles",
                                    params=params, headers=HTTP_HEADERS, timeout=20)
            if response.status_code == 429 and attempt < 2:
                time.sleep(0.5 * (attempt + 1))        # Coinbase: ~10 requests a second per IP
                continue
            response.raise_for_status()
            return response.json() or []
        return []

    # pages in parallel (3 at a time): a 4H or 1D chart needs 4-6 pages, one after another took seconds
    pages_rows = list(_CB_POOL.map(fetch, range(n))) if n > 1 else [fetch(0)]
    rows = []
    for batch in pages_rows:
        if not batch:
            break                                      # nothing older on Coinbase
        rows.extend(batch)

    # drop duplicates that can appear at page edges
    rows = list({int(r[0]): r for r in rows}.values())

    # each row: [time, low, high, open, close, volume], newest first
    points = sorted(
        [
            {"t": int(r[0]), "l": float(r[1]), "h": float(r[2]),
             "o": float(r[3]), "c": float(r[4]), "v": float(r[5])}
            for r in rows
        ],
        key=lambda x: x["t"]
    )

    if not aggregate_to:
        return points
    if interval == "30m":
        points = aggregate(points, 1800)
    elif interval == "4h":
        points = aggregate(points, 14400)
    return points


def get_eur_candles(interval):
    """EUR/USD from Kraken (public, no key): the newest 720 candles of any timeframe."""
    minutes = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440}[interval]
    response = requests.get(f"{KRAKEN_URL}/OHLC", params={"pair": "EURUSD", "interval": minutes},
                            headers=HTTP_HEADERS, timeout=15)
    if response.status_code == 429:
        raise requests.HTTPError("429 Too Many Requests")
    response.raise_for_status()
    data = response.json()
    if data.get("error"):
        raise ValueError(f"Kraken: {data['error']}")
    rows = next(v for k, v in data["result"].items() if k != "last")
    # each row: [time, open, high, low, close, vwap, volume, count], oldest first
    return [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]),
             "c": float(r[4]), "v": float(r[6])} for r in rows]


def get_candles(interval="5m", symbol="xau", pages=1):
    if interval not in INTERVALS:
        raise ValueError("Unsupported timeframe")

    if symbol == "eur":
        pages = 1                                    # only Coinbase (BTC, gold) pages back; Kraken ignores it
    # short cache: many visitors and the alert job ask for the same candles
    key = (symbol, interval, pages)
    now = time.time()
    with _cache_lock:
        hit = _candle_cache.get(key)
        fresh = hit and now - hit[0] < CACHE_TTL[interval]
        cooling = now < _backoff.get(symbol, 0)
        if fresh or (hit and cooling):
            return [dict(p) for p in hit[1]]
    if cooling:
        raise ValueError(f"{symbol} source is rate-limiting, retry shortly")
    lock = _key_lock(key)
    if not lock.acquire(blocking=hit is None, timeout=15 if hit is None else -1):
        if hit:                                      # someone else is fetching: use the last data
            return [dict(p) for p in hit[1]]
        raise ValueError("candles are being fetched, retry shortly")
    try:
        with _cache_lock:                            # maybe another thread just refreshed it
            again = _candle_cache.get(key)
            if again and time.time() - again[0] < CACHE_TTL[interval]:
                return [dict(p) for p in again[1]]
        _src_note.text = None
        try:
            points = _fetch_candles(interval, symbol, pages)
        except Exception as exc:
            if "429" in str(exc):
                _backoff[symbol] = time.time() + 90  # the source asked us to slow down
            with _cache_lock:
                _feed_meta.setdefault(key, {}).update(error=type(exc).__name__, error_at=time.time())
            if hit and now - hit[0] < 3600:          # serve the last good candles
                print(f"candles {symbol} {interval}: refresh failed ({type(exc).__name__}), "
                      f"serving the copy from {int(now - hit[0])}s ago")
                return [dict(p) for p in hit[1]]
            raise
        with _cache_lock:
            _candle_cache[key] = (time.time(), points)
            _feed_meta[key] = {"source": getattr(_src_note, "text", None)}
        return [dict(p) for p in points]
    finally:
        lock.release()


def _fetch_candles(interval, symbol, pages):
    if symbol == "btc":
        points = get_btc_candles(interval, pages)
    elif symbol == "eur":
        points = get_eur_candles(interval)
    else:
        points = get_xau_candles(interval, pages)

    if len(points) < 50:
        raise ValueError("Not enough candle data")
    return points


def get_price(symbol="xau"):
    """Cached a few seconds; on errors the last price (up to 10 min old) is returned."""
    now = time.time()
    with _cache_lock:
        hit = _price_cache.get(symbol)
        if hit and (now - hit[0] < _price_ttl(symbol) or now < _backoff.get(symbol, 0)):
            return dict(hit[1])
    lock = _key_lock(("price", symbol))
    if not lock.acquire(blocking=hit is None, timeout=10 if hit is None else -1):
        if hit:
            return dict(hit[1])
        raise ValueError("price is being fetched, retry shortly")
    try:
        try:
            data = _fetch_price(symbol)
        except Exception as exc:
            if "429" in str(exc):
                _backoff[symbol] = time.time() + 90
            if hit and now - hit[0] < 600:
                return dict(hit[1])
            raise
        data["fetched"] = time.time()                # when this server got it (for /price age_sec)
        with _cache_lock:
            _price_cache[symbol] = (time.time(), data)
        return dict(data)
    finally:
        lock.release()


def _fetch_price(symbol):
    if symbol == "eur":
        response = requests.get(f"{KRAKEN_URL}/Ticker", params={"pair": "EURUSD"}, headers=HTTP_HEADERS, timeout=10)
        response.raise_for_status()
        data = response.json()
        if data.get("error"):
            raise ValueError(f"Kraken: {data['error']}")
        t = next(iter(data["result"].values()))
        bid, ask = float(t["b"][0]), float(t["a"][0])
        return {"price": round((bid + ask) / 2, 6),
                "price_as_of": datetime.now(timezone.utc).isoformat()}
    if symbol == "btc":
        response = requests.get(f"{COINBASE_URL}/ticker", headers=HTTP_HEADERS, timeout=10)
        response.raise_for_status()
        data = response.json()
        return {"price": float(data["price"]), "price_as_of": data.get("time")}

    if xau_spot_mode() != "on":                     # the production price before PR #14, unchanged
        return {"price": round(spot_gold_legacy(), 2), "price_as_of": datetime.now(timezone.utc).isoformat()}
    q = spot_quote()
    t = q["as_of"] if q["as_of"] is not None else q["received"]
    return {"price": round(q["price"], 2), "bid": q["bid"], "ask": q["ask"],
            "spread": None if q["spread"] is None else round(q["spread"], 2), "feed": q["source"],
            "price_as_of": datetime.fromtimestamp(t, timezone.utc).isoformat(),
            "quote_time": q["as_of"], "received": q["received"]}


def ema(values, period):
    alpha = 2 / (period + 1)
    result = [values[0]]

    for value in values[1:]:
        result.append(
            alpha * value + (1 - alpha) * result[-1]
        )

    return result


def rsi(values, period=14):
    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(changes)):
        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period
        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

    if avg_gain == 0 and avg_loss == 0:
        return 50.0

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


# ---------------------------------------------------------------- data freshness
# A decision is only made on fresh, complete candles. Candles can be old because the source is
# down (get_candles then serves its last good copy for up to an hour) or the market is shut; in
# both cases the analysis says so instead of computing BUY/SELL from old prices.
MIN_ANALYZE_CANDLES = 100          # EMA50 / MACD need history before their values settle
FEED_SLACK = {"xau": 900, "eur": 300, "btc": 300}   # gold futures arrive ~10 min late (see _live_tail)


class StaleData(ValueError):
    """The newest candle is too old (or there are too few) to analyse."""

    def __init__(self, msg, **data):
        super().__init__(msg)
        self.data = data                           # last_candle, age_sec, limit_sec, candles


def market_closed(symbol, now=None):
    """Gold and EUR/USD: the weekend (history._closed); gold also its daily 17:00-18:00 New York
    break. BTC trades all the time."""
    if symbol == "btc":
        return False
    now = time.time() if now is None else now
    reopen = 18 if symbol == "xau" else 17
    if history._closed(now, reopen):
        return True
    if symbol == "xau":
        ny = datetime.fromtimestamp(now + history._ny_offset(now) * 3600, timezone.utc)
        return ny.weekday() < 5 and ny.hour == 17
    return False


def candle_age(points, interval, now=None):
    """Seconds since the newest candle ended (0 while it is still forming)."""
    now = time.time() if now is None else now
    return max(0, int(now - (int(points[-1]["t"]) + engine.TF_SEC[interval])))


def check_fresh(points, interval, symbol, now=None):
    """Raise StaleData unless there are enough candles and the newest is recent."""
    limit = engine.TF_SEC[interval] + FEED_SLACK.get(symbol, 300)
    if len(points) < MIN_ANALYZE_CANDLES:
        last = {"last_candle": int(points[-1]["t"]), "age_sec": candle_age(points, interval, now)} if points else {}
        raise StaleData(f"only {len(points)} candles (needs {MIN_ANALYZE_CANDLES})",
                        candles=len(points), limit_sec=limit, **last)
    age = candle_age(points, interval, now)
    if age > limit:
        raise StaleData(f"newest {interval} candle is {age // 60} min old (limit {limit // 60} min)",
                        last_candle=int(points[-1]["t"]), age_sec=age, limit_sec=limit, candles=len(points))
    return age


def _rule(closes):
    """The /analyze rule on a list of closes (the newest last): BUY if EMA20 > EMA50, MACD above its
    signal line and 50 < RSI < 70; SELL mirrored with 30 < RSI < 50; else WAIT, with the reasons."""
    ema20 = ema(closes, 20)
    ema50 = ema(closes, 50)
    macd_line = [fast - slow for fast, slow in zip(ema(closes, 12), ema(closes, 26))]
    signal_line = ema(macd_line, 9)
    r = rsi(closes)
    e20, e50, m, sg = ema20[-1], ema50[-1], macd_line[-1], signal_line[-1]
    if e20 > e50 and m > sg and 50 < r < 70:
        sig = "BUY"
    elif e20 < e50 and m < sg and 30 < r < 50:
        sig = "SELL"
    else:
        sig = "WAIT"
    why = []
    if sig == "WAIT":
        if e20 == e50:
            why.append({"code": "trend_flat", "text": "EMA20 = EMA50: чиглэл алга"})
        elif e20 > e50:
            if m <= sg:
                why.append({"code": "macd_against", "text": "EMA20 > EMA50 (өсөх) боловч MACD signal-аас доор"})
            if r >= 70:
                why.append({"code": "rsi_overbought", "text": f"RSI {r:.1f} ≥ 70: дүрэм хэт өссөн үед BUY өгдөггүй"})
            elif r <= 50:
                why.append({"code": "rsi_weak", "text": f"RSI {r:.1f} ≤ 50: өсөлтийг дэмжихгүй"})
        else:
            if m >= sg:
                why.append({"code": "macd_against", "text": "EMA20 < EMA50 (буурах) боловч MACD signal-аас дээр"})
            if r <= 30:
                why.append({"code": "rsi_oversold", "text": f"RSI {r:.1f} ≤ 30: дүрэм хэт унасан үед SELL өгдөггүй"})
            elif r >= 50:
                why.append({"code": "rsi_weak", "text": f"RSI {r:.1f} ≥ 50: уналтыг дэмжихгүй"})
    return sig, why, {"RSI": r, "EMA20": e20, "EMA50": e50, "MACD": m, "MACD_signal": sg}


SETTLE_SEC = spotrec.QUOTE_MAX_AGE   # a candle closed this long ago is no longer "just closed"


def analyze_timeframe(interval, points=None, symbol="xau", now=None):
    """The rule on two readings of the same candles:
    signal            on all candles, the forming one included (what the site has always shown; it can
                      change until the candle closes)
    closed_signal     on the closed candles that their source no longer revises (`final`); the prefix
                      stops at the first candle that is not final (gold: the delayed futures' newest
                      candle, the PAXG tail, a forming PAXG candle)
    confirmed_signal  closed_signal, but only when it can be trusted as confirmed, else None:
                      - history stable: every closed candle is `kept` (gold: frozen in MongoDB, so a
                        restart or a re-measured basis cannot change it; candles without the flag, BTC
                        and EUR from their exchanges, are stable);
                      - source coverage complete: no candle that closed more than SETTLE_SEC ago is
                        still waiting for its source (gold: the recorder has not reached the futures
                        for this timeframe yet);
                      - at least MIN_ANALYZE_CANDLES - 1 closed candles.
    signal_state      "confirmed" / "provisional" (confirmed_signal equals / differs from signal),
                      "warming_up" (only the source coverage is missing: comes by itself),
                      "unconfirmed" (history not guaranteed stable, e.g. no MongoDB, the legacy feed
                      or the PAXG fallback; or too few closed candles).
    confirmation      {history_stable, coverage_complete, reasons} behind the state."""
    if points is None:
        points = get_candles(interval, symbol)
    points = _clean_points(points)                 # non-numbers / non-finite prices are dropped
    now = time.time() if now is None else now
    age = check_fresh(points, interval, symbol, now)
    closes = [float(p["c"]) for p in points]
    dp = 5 if symbol == "eur" else 2               # price decimals
    sec = engine.TF_SEC[interval]

    signal, why, ind = _rule(closes)
    adx_now = engine.adx(points)[-1]               # trend strength: shown, not part of this rule
    closed = []
    for p in points:
        if int(p["t"]) + sec > now or p.get("final") is False:
            break
        closed.append(p)
    late = [p for p in points[len(closed):] if int(p["t"]) + sec + SETTLE_SEC <= now]
    stable = all(p.get("kept", True) for p in closed)
    reasons = []
    if len(closed) < MIN_ANALYZE_CANDLES - 1:
        reasons.append("too_few_closed_candles")
    if late:
        reasons.append("source_coverage_incomplete")
    if not stable:
        reasons.append("history_not_persisted")
    if len(closed) >= MIN_ANALYZE_CANDLES - 1:
        closed_signal, _, _ = _rule([float(p["c"]) for p in closed])
        closed_at = int(closed[-1]["t"]) + sec
    else:
        closed_signal, closed_at = None, None
    if not reasons:
        confirmed = closed_signal
        state = "confirmed" if confirmed == signal else "provisional"
    else:
        confirmed = None
        state = "warming_up" if reasons == ["source_coverage_incomplete"] else "unconfirmed"
    sources = sorted({p.get("src") for p in points[-12:] if p.get("src")})

    return {
        "timeframe": interval,
        "price": round(closes[-1], dp),
        "signal": signal,
        "confirmed_signal": confirmed,
        "closed_signal": closed_signal,
        "signal_state": state,
        "confirmed_at": closed_at if confirmed is not None else None,
        "closed_at": closed_at,
        "confirmation": {"history_stable": stable, "coverage_complete": not late, "reasons": reasons},
        "wait_reason": why,
        "data": {"status": "ok", "last_candle": int(points[-1]["t"]), "age_sec": age,
                 "limit_sec": sec + FEED_SLACK.get(symbol, 300), "candles": len(points),
                 "recent_candle_sources": sources},
        "indicators": {
            "RSI": round(ind["RSI"], 2),
            "EMA20": round(ind["EMA20"], dp),
            "EMA50": round(ind["EMA50"], dp),
            "MACD": round(ind["MACD"], dp + 2),
            "MACD_signal": round(ind["MACD_signal"], dp + 2),
            "ADX": round(adx_now, 2) if adx_now is not None else None
        }
    }


def combine(signals):
    """The overall rule: BUY if 2+ timeframes say BUY and none SELL; SELL mirrored; else WAIT."""
    if signals.count("BUY") >= 2 and "SELL" not in signals:
        return "BUY"
    if signals.count("SELL") >= 2 and "BUY" not in signals:
        return "SELL"
    return "WAIT"


def wait_summary(results):
    """Why the overall answer is WAIT, timeframe by timeframe, in one line."""
    parts = []
    for tf in ANALYZE_TFS:
        r = results.get(tf) or {}
        sig = r.get("signal")
        why = "; ".join(w["text"] for w in r.get("wait_reason") or [])
        parts.append(f"{engine.TF_LABEL.get(tf, tf)} {sig}" + (f" ({why})" if why else ""))
    return " · ".join(parts)


@app.get("/")
def home():
    return {
        "app": "Forex AI Analyzer",
        "status": "online",
        "version": APP_VERSION,
        "symbols": [v["name"] for v in SYMBOLS.values()]
    }


NEWS_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
_news_cache = {"t": 0, "items": [], "fail_t": 0}


def get_news():
    """High-impact USD events of this week (Forex Factory calendar), cached 30 min."""
    with _cache_lock:
        if time.time() - _news_cache["t"] < 3 * 3600 or time.time() - _news_cache["fail_t"] < 900:
            return list(_news_cache["items"])
    items = []
    try:
        r = requests.get(NEWS_URL, headers=XAUS_HEADER_SETS[0], timeout=15)
        r.raise_for_status()
        for ev in r.json():
            if ev.get("impact") != "High" or ev.get("country") != "USD":
                continue
            try:
                ts = int(datetime.fromisoformat(ev["date"]).timestamp())
            except (KeyError, ValueError, TypeError):
                continue
            items.append({
                "title": ev.get("title", ""),
                "country": "USD",
                "time": ts,
                "impact": "High",
                "forecast": ev.get("forecast", ""),
                "previous": ev.get("previous", ""),
                "actual": ev.get("actual", ""),
            })
        items.sort(key=lambda x: x["time"])
    except (requests.RequestException, ValueError) as exc:
        print("news unavailable:", type(exc).__name__, exc)
        with _cache_lock:
            _news_cache["fail_t"] = time.time()      # wait 15 min before asking again
            if _news_cache["items"]:
                return list(_news_cache["items"])
        return []
    with _cache_lock:
        _news_cache.update(t=time.time(), items=items)
    return items


def news_near(ts, window_min=30):
    """First high-impact event within +-window minutes of ts, or None."""
    for ev in get_news():
        if abs(ev["time"] - ts) <= window_min * 60:
            return ev
    return None


NEWS_STALE_SEC = 6 * 3600          # the calendar is refreshed every 3 hours; twice that is old


def news_status(now=None):
    """When the calendar was last fetched and whether that copy is still current: "ok",
    "stale" or "unavailable" (never fetched). Stale: older than NEWS_STALE_SEC, or a refresh
    failed after the last successful fetch, whether or not that fetch left events in the cache
    (forecasts and times may have changed since)."""
    now = time.time() if now is None else now
    with _cache_lock:
        t, fail_t = _news_cache["t"], _news_cache["fail_t"]
    if not t:
        return {"status": "unavailable", "updated": None, "stale": True}
    stale = now - t > NEWS_STALE_SEC or fail_t > t
    return {"status": "stale" if stale else "ok", "updated": int(t), "stale": stale}


@app.get("/news")
def news():
    events = get_news()
    return {"events": events, "source": "Forex Factory (High impact, USD)", **news_status()}


@app.get("/health")
async def health():                                  # async: answers even when every worker thread is busy
    return {"status": "healthy", "version": APP_VERSION, "telegram": push.telegram_on()}


@app.get("/price")
def price(symbol: str = "xau"):
    symbol = check_symbol(symbol)
    try:
        data = get_price(symbol)
        now = time.time()
        fetched_age = max(0, int(now - data.get("fetched", now)))
        # age: from the source's own quote time when there is one (gold, XAU_SPOT_MODE=on: Swissquote's
        # timestamp), else from when this server fetched the price
        src_t = data.get("quote_time")
        age = max(0, int(now - src_t)) if src_t else fetched_age
        out = {
            "symbol": SYMBOLS[symbol]["name"],
            "price": data["price"],
            "currency": "USD",
            "source": data.get("feed") or SYMBOLS[symbol]["source"],
            "bid": data.get("bid"), "ask": data.get("ask"), "spread": data.get("spread"),
            "price_as_of": data["price_as_of"],
            "age_sec": age,                             # > a minute: the source is down, this is the last price
            "age_basis": "source quote time" if src_t else "server fetch time",
            "stale": age > 60,
            "market_open": not market_closed(symbol),
        }
        if symbol == "xau":
            out["feed_mode"] = xau_spot_mode()
            if "received" in data:
                out["received_at"] = datetime.fromtimestamp(data["received"], timezone.utc).isoformat()
                out["fetched_age_sec"] = fetched_age
        return out
    except (requests.RequestException, ValueError, KeyError, TypeError):
        raise HTTPException(status_code=502, detail="Price unavailable")


HISTORY_HITS = ratelimit.Limiter("history", 90, 300, shared=False)   # history pages per IP per 5 minutes (memory: busy path)


@app.get("/candles")
def candles(request: Request, interval: str = "5m", symbol: str = "xau", limit: int = 200,
            before: Optional[int] = None):
    symbol = check_symbol(symbol)
    limit = max(50, min(int(limit), 1500))
    if interval not in INTERVALS:
        raise HTTPException(
            status_code=400,
            detail="Use 1m, 5m, 15m, 30m, 1h, 4h or 1d"
        )

    if before is not None:                          # older candles for the chart's scroll-back
        ip = client_ip(request)
        if HISTORY_HITS.reserve(ip) is None:
            raise HTTPException(status_code=429, detail="Too many history requests, slow down")
        try:
            page = history.page(symbol, interval, before, min(limit, history.PAGE_MAX),
                                live=lambda tf: get_candles(tf, symbol, pages_needed(tf, 1000)))
        except Exception as exc:
            print(f"history {symbol} {interval} before {before} failed: {type(exc).__name__}: {exc}")
            raise HTTPException(status_code=502, detail=f"History unavailable ({type(exc).__name__})")
        return {"symbol": SYMBOLS[symbol]["name"], "timeframe": interval, **page}

    try:
        return {
            "symbol": SYMBOLS[symbol]["name"],
            "timeframe": interval,
            "points": get_candles(interval, symbol, pages_needed(interval, limit))[-limit:]
        }
    except Exception as exc:
        print(f"candles {symbol} {interval} failed: {type(exc).__name__}: {exc}")
        if symbol in history.TOKEN:                 # XAUS / Kraken short or down: the token's newest candles
            try:
                sec = engine.TF_SEC[interval]
                page = history.page(symbol, interval, (int(time.time()) // sec + 1) * sec, min(limit, history.PAGE_MAX),
                                    live=lambda tf: get_candles(tf, symbol, pages_needed(tf, 1000)), cache=False)
                if len(page["points"]) >= 50:
                    return {"symbol": SYMBOLS[symbol]["name"], "timeframe": interval, "points": page["points"],
                            "source": page["source"]}
            except Exception as exc2:
                print(f"candles {symbol} {interval} token fallback failed: {type(exc2).__name__}: {exc2}")
        raise HTTPException(
            status_code=502,
            detail=f"Candle data unavailable ({type(exc).__name__})"
        )


def _unavailable_reason(exc):
    """A short, safe reason for a feed failure: our own messages, else only the exception class
    (request errors can carry URLs and headers, which are not shown to users)."""
    text = str(exc)
    for known in ("source is rate-limiting", "candles are being fetched", "no spot/PAXG ratio",
                  "XAUS chart unavailable", "Unsupported timeframe"):
        if known in text:
            return known if known != "XAUS chart unavailable" else "XAUS futures feed unavailable"
    if isinstance(exc, requests.Timeout):
        return f"source timeout ({type(exc).__name__})"
    return f"source error ({type(exc).__name__})"


@app.get("/analyze")
def analyze(request: Request, symbol: str = "xau"):
    plan = require_plan(request)
    symbol = check_symbol(symbol)
    out = analyze_core(symbol)
    out["plan"] = plan["plan"]
    return out


def analyze_core(symbol):
    """The /analyze answer without the plan check (also written to the decision log)."""
    results = {}
    closed = market_closed(symbol)

    for interval in ANALYZE_TFS:
        try:
            results[interval] = analyze_timeframe(interval, symbol=symbol)
            results[interval]["data"].update(feed_info(symbol, interval))
        except StaleData as exc:
            feed = feed_info(symbol, interval)
            print(f"analyze {symbol} {interval}: stale data ({exc}); source {feed}")
            results[interval] = {"signal": "UNAVAILABLE", "error": "Data stale",
                                 "data": {"status": "stale", "reason": str(exc), **exc.data, **feed}}
        except Exception as exc:
            feed = feed_info(symbol, interval)
            print(f"analyze {symbol} {interval}: {type(exc).__name__}; source {feed}")
            results[interval] = {"signal": "UNAVAILABLE", "error": "Data unavailable",
                                 "data": {"status": "unavailable", "reason": _unavailable_reason(exc), **feed}}

    signals = [results[tf]["signal"] for tf in ANALYZE_TFS]
    missing = [tf for tf in ANALYZE_TFS if signals[ANALYZE_TFS.index(tf)] == "UNAVAILABLE"]

    if closed:
        for r in results.values():                 # last week's candles are no setup
            if r["signal"] in ("BUY", "SELL"):
                r["signal"] = "WAIT"
            r.setdefault("data", {})["market_closed"] = True
        signals = [results[tf]["signal"] for tf in ANALYZE_TFS]
        overall = "WAIT"
        data_status = "market_closed"
        reason = "Зах зээл хаалттай: шинэ үнэ ирэхгүй тул BUY/SELL гаргахгүй."
    elif missing:
        overall = "DATA UNAVAILABLE"
        data_status = "unavailable"
        reason = ("Өгөгдөл хуучирсан эсвэл ирээгүй (" + ", ".join(missing) +
                  "): BUY/SELL гаргахгүй. Эх сурвалж сэргэхэд автоматаар шинэчлэгдэнэ.")

    else:
        overall = combine(signals)
        if overall == "BUY":
            reason = "Олон timeframe өсөх чиглэлийг дэмжиж байна."
        elif overall == "SELL":
            reason = "Олон timeframe буурах чиглэлийг дэмжиж байна."
        else:
            reason = "WAIT: " + wait_summary(results)
    if not closed and not missing:
        data_status = "ok"
    confirmed = [results[tf].get("confirmed_signal") for tf in ANALYZE_TFS]
    overall_confirmed = combine(confirmed) if overall in ("BUY", "SELL", "WAIT") and None not in confirmed else None
    if closed:
        overall_confirmed = "WAIT" if overall_confirmed else None
    states = [results[tf].get("signal_state") for tf in ANALYZE_TFS]
    if overall_confirmed is not None:
        overall_state = "confirmed" if overall_confirmed == overall else "provisional"
    elif "unconfirmed" in states:
        overall_state = "unconfirmed"
    elif "warming_up" in states:
        overall_state = "warming_up"
    else:
        overall_state = None                       # a timeframe has no data

    return {
        "symbol": SYMBOLS[symbol]["name"],
        "overall_signal": overall,
        "overall_confirmed": overall_confirmed,
        "overall_state": overall_state,
        "data_status": data_status,
        "timeframes": results,
        "reason": reason,
        "data_source": SYMBOLS[symbol]["source"],
        "confidence": None,
    }
def get_atr(points, period=14):
    if len(points) < period + 1:
        return None

    ranges = []
    for i in range(1, len(points)):
        high = float(points[i]["h"])
        low = float(points[i]["l"])
        prev = float(points[i - 1]["c"])
        ranges.append(max(high - low, abs(high - prev), abs(low - prev)))

    return round(sum(ranges[-period:]) / period, 6)


AI_LOCK = threading.Lock()
AI_CACHE = {}          # symbol -> (timestamp, response)
AI_CALLS = {}          # client ip -> last call timestamp
AI_HOURLY = []         # timestamps of real OpenAI calls
AI_CACHE_SECONDS = 60
AI_IP_COOLDOWN = 30
AI_MAX_PER_HOUR = 40


def _ip(value):
    """A clean IP address string, or None (ports, brackets and junk are refused)."""
    try:
        return str(ipaddress.ip_address(str(value).strip().strip('"')))
    except ValueError:
        return None


def _trusted_hops():
    try:
        return min(max(int(os.getenv("TRUSTED_PROXY_HOPS", "1")), 1), 5)
    except ValueError:
        return 1


def client_ip(request):
    """The caller's IP for rate limits and the audit log; a client cannot choose it.

    X-Forwarded-For is "<whatever the client sent>, <added by proxy 1>, ..., <added by the last proxy>":
    proxies append, so every entry left of the ones our own proxies added may be forged. The address
    is taken TRUSTED_PROXY_HOPS entries from the RIGHT (default 1: the one the nearest proxy, Render,
    added). Forged entries only grow the list on the left and never move that position. If there
    are fewer entries than hops, the leftmost one is used (all of them came from our proxies).
    CLIENT_IP_HEADER (e.g. CF-Connecting-IP) is used instead only when set on purpose, for a
    header the platform always overwrites. Owner check: GET /admin/ip-check."""
    name = os.getenv("CLIENT_IP_HEADER", "").strip()
    if name:
        ip = _ip(request.headers.get(name, ""))
        if ip:
            return ip
    entries = [e for e in ",".join(request.headers.getlist("x-forwarded-for")).split(",") if e.strip()]
    if entries:
        ip = _ip(entries[max(len(entries) - _trusted_hops(), 0)])
        if ip:
            return ip
    peer = request.client.host if request.client else ""
    return _ip(peer) or "unknown"


@app.get("/ai-analyze")
def ai_analyze(request: Request, symbol: str = "xau"):
    require_plan(request)
    symbol = check_symbol(symbol)
    now = time.time()
    ip = client_ip(request)

    with AI_LOCK:
        cached = AI_CACHE.get(symbol)
        if cached and now - cached[0] < AI_CACHE_SECONDS:
            return {**cached[1], "cached": True}

        if now - AI_CALLS.get(ip, 0) < AI_IP_COOLDOWN:
            raise HTTPException(
                status_code=429,
                detail="Хэт олон хүсэлт. 30 секундын дараа дахин оролдоно уу."
            )

        AI_HOURLY[:] = [t for t in AI_HOURLY if now - t < 3600]
        if len(AI_HOURLY) >= AI_MAX_PER_HOUR:
            raise HTTPException(
                status_code=429,
                detail="AI шинжилгээний цагийн хязгаар дууслаа. Дараа дахин оролдоно уу."
            )

        AI_CALLS[ip] = now
        AI_HOURLY.append(now)

    result = run_ai_analysis(symbol)
    with AI_LOCK:
        AI_CACHE[symbol] = (time.time(), result)
    return result


def run_ai_analysis(symbol):
    name = SYMBOLS[symbol]["name"]
    source = SYMBOLS[symbol]["source"]
    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="AI API түлхүүр тохируулаагүй байна."
        )

    if market_closed(symbol):
        raise HTTPException(status_code=503, detail="Зах зээл хаалттай: AI шинжилгээ хийхгүй.")
    try:
        market = {}

        for interval in ANALYZE_TFS:
            points = get_candles(interval, symbol)

            market[interval] = {
                "analysis": analyze_timeframe(interval, points, symbol),
                "atr14": get_atr(points),
                "recent_candles": [
                    {
                        "open": p["o"],
                        "high": p["h"],
                        "low": p["l"],
                        "close": p["c"]
                    }
                    for p in points[-12:]
                ]
            }

        price_data = get_price(symbol)

        market_data = {
            "symbol": name,
            "price": price_data.get("price"),
            "price_as_of": price_data.get("price_as_of"),
            "source": source,
            "timeframes": market
        }

        schema = {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["BUY", "SELL", "WAIT"]
                },
                "summary": {"type": "string"},
                "reasons": {
                    "type": "array",
                    "items": {"type": "string"}
                },
                "entry_price": {
                    "anyOf": [
                        {"type": "number"},
                        {"type": "null"}
                    ]
                },
                "stop_loss": {
                    "anyOf": [
                        {"type": "number"},
                        {"type": "null"}
                    ]
                },
                "take_profit": {
                    "anyOf": [
                        {"type": "number"},
                        {"type": "null"}
                    ]
                },
                "risk_reward": {"type": "string"},
                "risk_level": {
                    "type": "string",
                    "enum": ["LOW", "MEDIUM", "HIGH"]
                },
                "invalidation": {"type": "string"},
                "caution": {"type": "string"}
            },
            "required": [
                "action",
                "summary",
                "reasons",
                "entry_price",
                "stop_loss",
                "take_profit",
                "risk_reward",
                "risk_level",
                "invalidation",
                "caution"
            ],
            "additionalProperties": False
        }

        instructions = f"""
You are a careful {name} scalping analysis assistant.
Analyze the supplied 5m, 15m and 1h candles and indicators.
Respond in Mongolian.

Compare all three timeframes. If signals conflict,
data is incomplete, or the setup is unclear, choose WAIT.

Never invent news, spread, commission or broker prices.
Only provide entry, stop loss and take profit when a
defensible setup exists. Otherwise return null for all three.

For BUY: stop loss below entry and take profit above entry.
For SELL: stop loss above entry and take profit below entry.

Do not state any confidence or win probability: there is
no measured statistic for it. Explain the reasons and risks.
The {source} price is not the exact XM execution quote.
Never promise profit.
"""

        ai_response = requests.post(
            "https://api.openai.com/v1/responses",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": os.getenv("OPENAI_MODEL", "gpt-5.5"),
                "instructions": instructions,
                "input": json.dumps(market_data, ensure_ascii=False),
                "text": {
                    "format": {
                        "type": "json_schema",
                        "name": "scalping_analysis",
                        "strict": True,
                        "schema": schema
                    }
                },
                "max_output_tokens": 900
            },
            timeout=45
        )

        ai_response.raise_for_status()
        response_data = ai_response.json()

        output_text = ""

        for item in response_data.get("output", []):
            if item.get("type") == "message":
                for part in item.get("content", []):
                    if part.get("type") == "output_text":
                        output_text += part.get("text", "")

        if not output_text:
            raise ValueError("AI response is empty")

        result = json.loads(output_text)

        return {
            "symbol": name,
            "data_source": source,
            "broker_quote": False,
            "price_as_of": price_data.get("price_as_of"),
            "analysis": result,
            "disclaimer": "AI-ийн дүгнэлт баталгаатай арилжааны дохио биш."
        }

  
    except StaleData as exc:
        print(f"AI analysis skipped: stale data ({exc})", flush=True)
        raise HTTPException(status_code=503, detail="DATA UNAVAILABLE: өгөгдөл хуучирсан тул AI шинжилгээ хийхгүй.")

    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "unknown"
        body = exc.response.text[:1000] if exc.response is not None else str(exc)
        print(f"OpenAI HTTP error {status}: {body}", flush=True)
        raise HTTPException(
            status_code=502,
            detail="AI үйлчилгээний хүсэлт амжилтгүй боллоо."
        )

    except requests.RequestException as exc:
        print(f"AI/network error: {type(exc).__name__}: {str(exc)[:500]}", flush=True)
        raise HTTPException(
            status_code=502,
            detail="Зах зээлийн өгөгдөл эсвэл AI хариунд алдаа гарлаа."
        )

    except (ValueError, KeyError, TypeError) as exc:
        print(f"AI data error: {type(exc).__name__}: {str(exc)[:500]}", flush=True)
        raise HTTPException(
            status_code=502,
            detail="Зах зээлийн өгөгдөл эсвэл AI хариунд алдаа гарлаа."
        )


# ---------------------------------------------------------------- paid plans
# Every plan gets BUY/SELL signals in real time on every timeframe; Premium sees all
# of them, Pro about 70%, Elite about 40%. Free visitors get the chart and prices only.
# See licensing.py and engine.visible.
# Rate limits (ratelimit.py): an attempt is counted before it is checked and given back when it
# should not count, so parallel requests cannot slip past a limit. Shared ones are also kept in
# MongoDB (all servers, across restarts); every one also works from memory alone.
LICENSE_FAILS = ratelimit.Limiter("license", 20, 600, shared=False)   # wrong codes per IP per 10 min (memory: polled path)
ADMIN_FAILS = ratelimit.Limiter("admin", 5, 900)         # wrong owner passwords / admin keys per IP per 15 minutes
STRATEGIES = ("all", "trend", "lit", "london")   # "all": the website; the rest for old pages
SIGNAL_CACHE = {}
SIGNAL_CACHE_LOCK = threading.Lock()


AUTH_FAILS = ratelimit.Limiter("auth", 10, 600)          # wrong passwords / reset codes per IP per 10 minutes
SIGNUPS = ratelimit.Limiter("signup", 8, 3600)           # new accounts per IP per hour
MSG_10MIN = "Хэт олон буруу оролдлого. 10 минутын дараа дахин оролдоно уу."
MSG_15MIN = "Хэт олон буруу оролдлого. 15 минутын дараа дахин оролдоно уу."


def _reserve(limiter, ip, detail):
    """Count one attempt now (429 if over the limit); the caller refunds attempts that should not count."""
    ticket = limiter.reserve(ip)
    if ticket is None:
        raise HTTPException(status_code=429, detail=detail)
    return ticket


def bearer(request):
    auth = request.headers.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def current_user(request):
    """The logged-in user (Authorization: Bearer <token>), or None."""
    token = bearer(request)
    if not token:
        return None
    try:
        return accounts.user_from_token(token)
    except accounts.AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    except Exception as exc:
        print("auth: database error:", exc)
        raise HTTPException(status_code=503, detail="Бүртгэлийн сервер түр ажиллахгүй байна. Дахин оролдоно уу.")


def access(request):
    """Plan of the caller: the logged-in account's plan, else an old X-Access-Code, else None."""
    if bearer(request):
        return accounts.plan_info(current_user(request))
    code = request.headers.get("x-access-code", "").strip()
    if not code:
        return None
    ticket = _reserve(LICENSE_FAILS, client_ip(request), "Хэт олон буруу код. 10 минутын дараа дахин оролдоно уу.")
    info = licensing.verify(code)
    if info:
        ticket.refund()                                # only wrong codes count
    return info


def require_plan(request):
    info = access(request)
    if not info:
        raise HTTPException(status_code=401, detail="BUY/SELL сигнал зөвхөн идэвхтэй багцтай хэрэглэгчид харагдана.")
    return info


@app.get("/plans")
def plans():
    return {"configured": licensing.configured(), "accounts": accounts.configured(),
            "plans": [{"plan": k, "name": v["name"], "price": v["price"], "share_pct": round(v["share"] * 100)}
                      for k, v in licensing.PLANS.items()]}


@app.get("/license")
def license_check(request: Request):
    if not licensing.configured():
        raise HTTPException(status_code=503, detail="Багцын систем хараахан тохируулагдаагүй байна.")
    info = access(request)
    if not info:
        raise HTTPException(status_code=401, detail="Код буруу эсвэл хугацаа нь дууссан байна.")
    return info


async def _body(request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON body хэрэгтэй.")
    return body


def _auth_call(fn, *args):
    try:
        return fn(*args)
    except accounts.AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    except Exception as exc:
        print("auth: database error:", exc)
        raise HTTPException(status_code=503, detail="Бүртгэлийн сервер түр ажиллахгүй байна. Дахин оролдоно уу.")


@app.post("/auth/register")
async def auth_register(request: Request):
    ticket = _reserve(SIGNUPS, client_ip(request), "Хэт олон бүртгэл. Түр хүлээгээд дахин оролдоно уу.")
    try:
        body = await _body(request)
        doc = _auth_call(accounts.register, body.get("login"), body.get("password"))
    except BaseException:
        ticket.refund()                                # only accounts actually made count
        raise
    print("auth: new account")
    return {"token": accounts.make_token(doc), "user": accounts.public(doc)}


@app.post("/auth/login")
async def auth_login(request: Request):
    ip = client_ip(request)
    body = await _body(request)
    owner = accounts.is_admin_login(body.get("login"))
    # the owner's password is ADMIN_KEY: the stricter admin limit (shared with X-Admin-Key)
    ticket = _reserve(ADMIN_FAILS, ip, MSG_15MIN) if owner else _reserve(AUTH_FAILS, ip, MSG_10MIN)
    try:
        doc = _auth_call(accounts.login, body.get("login"), body.get("password"))
    except HTTPException as exc:
        if exc.status_code != 401:
            ticket.refund()                            # only wrong passwords count
        if owner:
            audit.note({"actor": None, "via": "login"}, "owner_login", ip,
                       status="failed" if exc.status_code == 401 else "error")
        raise
    ticket.refund()
    if owner:
        audit.note({"actor": "owner", "via": "login"}, "owner_login", ip, uid="owner")
    elif doc.get("admin"):
        audit.note({"actor": doc["_id"], "via": "login"}, "admin_login", ip, uid=doc["_id"])
    return {"token": accounts.make_token(doc), "user": accounts.public(doc)}


RESETS = ratelimit.Limiter("reset", 6, 3600)            # reset codes asked per IP per hour


@app.post("/auth/forgot")
async def auth_forgot(request: Request):
    _reserve(RESETS, client_ip(request), "Хэт олон оролдлого. 1 цагийн дараа дахин оролдоно уу.")  # every ask counts
    body = await _body(request)
    try:
        kind = accounts.reset_request(body.get("login"))
    except accounts.AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    except Exception as exc:
        print("auth: reset mail failed:", type(exc).__name__, exc)
        raise HTTPException(status_code=502, detail="Имэйл илгээж чадсангүй. Дахин оролдоно уу.")
    return {"sent": kind}


@app.post("/auth/reset")
async def auth_reset(request: Request):
    ticket = _reserve(AUTH_FAILS, client_ip(request), MSG_10MIN)
    try:
        body = await _body(request)
        doc = _auth_call(accounts.reset_confirm, body.get("login"), body.get("code"), body.get("password"))
    except HTTPException as exc:
        if exc.status_code != 400:
            ticket.refund()                            # wrong or expired codes count
        raise
    ticket.refund()
    return {"token": accounts.make_token(doc), "user": accounts.public(doc)}


@app.get("/auth/me")
def auth_me(request: Request):
    doc = current_user(request)
    if not doc:
        raise HTTPException(status_code=401, detail="Дахин нэвтэрнэ үү.")
    return {"user": accounts.public(doc)}


@app.post("/auth/password")
async def auth_password(request: Request):
    doc = current_user(request)
    if not doc:
        raise HTTPException(status_code=401, detail="Дахин нэвтэрнэ үү.")
    ticket = _reserve(AUTH_FAILS, client_ip(request), MSG_10MIN)
    try:
        body = await _body(request)
        doc = _auth_call(accounts.change_password, doc, body.get("old"), body.get("new"))
    except HTTPException as exc:
        if exc.status_code != 401:
            ticket.refund()                            # only a wrong current password counts
        raise
    ticket.refund()
    return {"token": accounts.make_token(doc), "user": accounts.public(doc)}


@app.post("/auth/verify/send")
def auth_verify_send(request: Request):
    """E-mail a code that proves the logged-in account owns its address (needed to become an admin)."""
    doc = current_user(request)
    if not doc:
        raise HTTPException(status_code=401, detail="Дахин нэвтэрнэ үү.")
    ticket = _reserve(RESETS, client_ip(request), "Хэт олон оролдлого. 1 цагийн дараа дахин оролдоно уу.")
    try:
        kind = accounts.verify_request(doc)
    except accounts.AuthError as exc:
        ticket.refund()                                # nothing was sent
        raise HTTPException(status_code=exc.status, detail=str(exc))
    except Exception as exc:
        print("auth: verify mail failed:", type(exc).__name__, exc)
        raise HTTPException(status_code=502, detail="Имэйл илгээж чадсангүй. Дахин оролдоно уу.")
    if kind != "sent":
        ticket.refund()
    return {"sent": kind}


@app.post("/auth/verify/confirm")
async def auth_verify_confirm(request: Request):
    doc = current_user(request)
    if not doc:
        raise HTTPException(status_code=401, detail="Дахин нэвтэрнэ үү.")
    ticket = _reserve(AUTH_FAILS, client_ip(request), MSG_10MIN)
    try:
        body = await _body(request)
        doc = _auth_call(accounts.verify_confirm, doc, body.get("code"))
    except HTTPException as exc:
        if exc.status_code != 400:
            ticket.refund()                            # wrong or expired codes count
        raise
    ticket.refund()
    return {"user": accounts.public(doc)}


def _check_admin_key(request, need_license=False):
    """X-Admin-Key: the owner's key. Wrong keys count against ADMIN_FAILS (5 per IP per 15 min)."""
    if not licensing.admin_key_ok() or (need_license and not licensing.configured()):
        need = f"ADMIN_KEY ({licensing.MIN_ADMIN_KEY}+ тэмдэгт)" + (", LICENSE_SECRET (16+ тэмдэгт)" if need_license else "")
        raise HTTPException(status_code=503, detail=f"Render дээр {need} тохируулна уу.")
    ip = client_ip(request)
    ticket = _reserve(ADMIN_FAILS, ip, MSG_15MIN)
    if not hmac.compare_digest(request.headers.get("x-admin-key", "").encode(), licensing.admin_key().encode()):
        audit.note({"actor": None, "via": "x-admin-key"}, "admin_key", ip, status="failed")
        raise HTTPException(status_code=401, detail="Админ нууц үг буруу.")
    ticket.refund()
    return {"actor": "owner", "via": "x-admin-key"}


def require_admin(request):
    """Who is acting: {"actor": "owner" or the admin account's _id, "via": "token" or "x-admin-key"}."""
    if bearer(request):                                # logged in as admin on the site
        doc = current_user(request)
        if doc and doc.get("admin"):
            return {"actor": "owner" if doc["_id"] == accounts.ADMIN_ID else doc["_id"], "via": "token"}
        raise HTTPException(status_code=401, detail="Админаар нэвтэрнэ үү.")
    return _check_admin_key(request)


def require_owner(request):
    """The site owner only (login "admin" or X-Admin-Key): admin rights, deleting accounts, the
    cron link, the audit log and ending admin sessions. Admins (accounts with admin=true) manage
    plans, users' passwords and the War Room."""
    actor = require_admin(request)
    if actor["actor"] != "owner":
        raise HTTPException(status_code=403, detail="Энэ үйлдлийг зөвхөн сайтын эзэмшигч хийнэ.")
    return actor


@contextlib.contextmanager
def _audited(actor, name, request, login=None, params=None):
    """A high-privilege action: done only if its audit entry was stored first (audit.action)."""
    try:
        with audit.action(actor, name, client_ip(request), login=login, params=params) as rec:
            yield rec
    except audit.AuditUnavailable:
        raise HTTPException(status_code=503, detail="Аудитын бүртгэл хадгалагдсангүй, үйлдэл хийгдсэнгүй. Дахин оролдоно уу.")


def _short(value, n=40):
    return str(value if value is not None else "")[:n]


@app.get("/admin/users")
def admin_users(request: Request, q: str = ""):
    actor = require_admin(request)
    found = _auth_call(accounts.admin_list, q)
    audit.note(actor, "user_search", client_ip(request), params={"found": len(found)})   # the query itself is not kept
    return {"users": found}


@app.post("/admin/users/plan")
async def admin_user_plan(request: Request):
    actor = require_admin(request)
    body = await _body(request)
    try:
        days = int(body.get("days", 30))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Хоног буруу.")
    plan = str(body.get("plan", ""))
    with _audited(actor, "user_plan", request, login=body.get("login"), params={"plan": _short(plan, 20), "days": days}) as rec:
        doc = _auth_call(accounts.admin_set_plan, body.get("login"), plan, days)
        rec.target(doc["_id"])
    print(f"admin: plan={doc.get('plan')} until={doc.get('plan_expires')}")
    return {"user": accounts.public(doc)}


@app.post("/admin/users/admin")
async def admin_user_admin(request: Request):
    actor = require_owner(request)
    body = await _body(request)
    on = bool(body.get("admin", True))
    with _audited(actor, "user_admin", request, login=body.get("login"), params={"admin": on}) as rec:
        doc = _auth_call(accounts.admin_set_admin, body.get("login"), on)
        rec.target(doc["_id"])
    print(f"admin: admin={doc.get('admin')}")
    return {"user": accounts.public(doc)}


@app.post("/admin/users/delete")
async def admin_user_delete(request: Request):
    actor = require_owner(request)
    body = await _body(request)
    with _audited(actor, "user_delete", request, login=body.get("login")) as rec:
        doc = _auth_call(accounts.admin_delete, body.get("login"))
        rec.target(doc["_id"])
    print("admin: account deleted")
    return {"ok": True, "deleted": doc.get("email") or doc.get("phone")}


@app.post("/admin/users/password")
async def admin_user_password(request: Request):
    actor = require_admin(request)
    body = await _body(request)
    with _audited(actor, "user_password", request, login=body.get("login")) as rec:   # the password is never logged
        doc = _auth_call(accounts.find, body.get("login"))
        if not doc:
            raise HTTPException(status_code=404, detail="Хэрэглэгч олдсонгүй.")
        rec.target(doc["_id"])
        if doc.get("admin") and actor["actor"] != "owner":   # no admin takes over another admin's account
            raise HTTPException(status_code=403, detail="Админы нууц үгийг зөвхөн эзэмшигч солино.")
        _auth_call(accounts.set_password, doc, body.get("password"))
    return {"ok": True}


@app.post("/admin/codes")
async def admin_codes(request: Request):
    actor = _check_admin_key(request, need_license=True)
    try:
        body = await request.json()
        plan, days = str(body.get("plan", "")), int(body.get("days", 30))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail=f"Буруу утга: {exc}")
    with _audited(actor, "code_create", request, params={"plan": _short(plan, 20), "days": days}):   # the code is never logged
        try:
            made = licensing.create(plan, days)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=f"Буруу утга: {exc}")
    print(f"admin: code created plan={made['plan']} expires={made['expires']}")
    return made


@app.get("/admin/audit")
def admin_audit(request: Request, login: str = "", limit: int = 200):
    """Newest audit entries; with ?login=, only those about that e-mail/phone."""
    require_owner(request)
    return {"entries": _auth_call(audit.recent, limit, login.strip() or None)}


@app.get("/admin/ip-check")
def admin_ip_check(request: Request):
    """For the owner: how the proxy chain shows the caller, to set TRUSTED_PROXY_HOPS. Shows only
    this request's own headers. Call it once normally and once with a made-up X-Forwarded-For:
    "client_ip" must be your real address both times."""
    require_owner(request)
    xff = [e.strip() for e in ",".join(request.headers.getlist("x-forwarded-for")).split(",") if e.strip()]
    return {"client_ip": client_ip(request), "trusted_proxy_hops": _trusted_hops(),
            "client_ip_header": os.getenv("CLIENT_IP_HEADER", "").strip() or None,
            "x_forwarded_for": xff, "peer": request.client.host if request.client else None,
            "other": {h: request.headers.get(h) for h in ("cf-connecting-ip", "true-client-ip", "x-real-ip")
                      if request.headers.get(h)}}


@app.get("/admin/trades")
def admin_trades(request: Request, limit: int = 200):
    """C1-B: open Premium trades (entry, SL, TP) from MongoDB, for the site owner only. Each look
    is written to the audit log first; with no audit log there is no answer (503)."""
    actor = require_owner(request)
    with _audited(actor, "open_trades_view", request):
        rows = _auth_call(push.open_trades, limit)
    return {"trades": rows, "count": len(rows)}


@app.post("/admin/sessions/revoke")
def admin_sessions_revoke(request: Request):
    """End every owner/admin login on every device (users stay logged in)."""
    actor = require_owner(request)
    with _audited(actor, "admin_sessions_revoke", request) as rec:
        rec.add(id=str(_auth_call(accounts.revoke_admin_sessions)))
    return {"ok": True}


def _clean_points(points):
    out = []
    for p in points:
        try:
            c = {"t": int(p["t"]), "o": float(p["o"]), "h": float(p["h"]), "l": float(p["l"]), "c": float(p["c"])}
        except (KeyError, TypeError, ValueError):
            continue
        if all(math.isfinite(c[k]) for k in ("o", "h", "l", "c")):
            try:
                v = float(p.get("v") or 0)
            except (TypeError, ValueError):
                v = 0.0
            c["v"] = v if math.isfinite(v) and v > 0 else 0.0   # volume: for the volume profile
            for k in ("src", "final", "kept"):              # gold: source tag, "no longer revised", "frozen"
                if hasattr(p, "get") and p.get(k) is not None:
                    c[k] = p[k]
            out.append(c)
    return out


# ---------------------------------------------------------------- one signal list per market
# Every chart shows every signal of its market (engine.all_signals): the candles of each signal
# timeframe are fetched together (same cache keys as the charts themselves) and the signals are
# computed once per market every MARKET_TTL seconds, for every chart, plan and the push checker.
SOURCE_LIMIT = 1000                      # candles per signal timeframe (= the website's CHART_N)
SOURCE_LIMITS = {("btc", "15m"): 2900}   # BTC 15m volume breakout: 20 days of same-time volume first
MARKET_TTL = 10
_MARKET = {}
_MARKET_LOCKS = {s: threading.Lock() for s in SYMBOLS}
_SRC_POOL = __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers=3)


def market_data(symbol):
    """Candles of every signal timeframe (the last one may be forming) and closed daily candles."""
    lim = {tf: SOURCE_LIMITS.get((symbol, tf), SOURCE_LIMIT) for tf in engine.SOURCE_TFS}
    jobs = {tf: _SRC_POOL.submit(get_candles, tf, symbol, pages_needed(tf, lim[tf])) for tf in engine.SOURCE_TFS}
    jobs["1d"] = _SRC_POOL.submit(get_candles, "1d", symbol, pages_needed("1d", 300))
    data = {tf: _clean_points(f.result(timeout=45)) for tf, f in jobs.items()}   # never wait forever
    data = {tf: p[-lim.get(tf, SOURCE_LIMIT):] for tf, p in data.items()}
    data["1d"] = data["1d"][-300:][:-1]
    return data


def market_signals(symbol):
    """(time, candles, every signal) of a market; (0, None, []) for a market without signals.
    While one request computes them, the others get the previous ones (or wait at most 50 s)."""
    if not engine.source_labels(symbol):
        return 0, None, []
    hit = _MARKET.get(symbol)
    if hit and time.time() - hit[0] < MARKET_TTL:
        return hit
    lock = _MARKET_LOCKS[symbol]
    if not lock.acquire(blocking=hit is None, timeout=50 if hit is None else -1):
        if hit:                                      # someone else is updating them: use the last ones
            return hit
        raise ValueError("signals are being computed, retry shortly")
    try:
        again = _MARKET.get(symbol)
        if again and time.time() - again[0] < MARKET_TTL:
            return again
        data = market_data(symbol)
        hit = (time.time(), data, engine.all_signals(symbol, data))
        _MARKET[symbol] = hit
        return hit
    finally:
        lock.release()


def signals_for_push(symbol, interval):
    """Signals of one chart as a Premium user sees them (for push notifications)."""
    _, data, sigs = market_signals(symbol)
    if data is None:
        return {"events": []}
    return engine.compute_all(data[interval], interval, symbol, sigs, 1.0, heads_up=False)


@app.on_event("startup")
def _start_audit():
    if accounts.configured():
        threading.Thread(target=audit.ensure_indexes, daemon=True).start()


# ---------------------------------------------------------------- decision log and missed moves
_missed_mem = []                    # newest cases when MongoDB is not configured
_missed_seen = set()


def _log_coll(name):
    return push.db(name) if accounts.configured() else None


def decision_log_once(now=None):
    """Write the current gold /analyze answer to the decision log (opportunity.py)."""
    now = time.time() if now is None else now
    if market_closed("xau", now):
        return None
    res = analyze_core("xau")
    entry = opportunity.log_entry(now, res)
    try:
        entry["price"] = round(get_price("xau")["price"], 2)
    except Exception:                                 # noqa: BLE001 - the log works without it
        entry["price"] = None
    opportunity.remember(entry, _log_coll("analyze_log"))
    return entry


def detect_missed_once(now=None):
    """Find finished 5m moves of >= 2 x ATR(1H) and store how the overall signal handled each."""
    now = time.time() if now is None else now
    p5 = get_candles("5m", "xau")
    h1 = get_candles("1h", "xau")
    coll = _log_coll("missed_moves")
    new = []
    for mv in opportunity.moves(p5[-300:], h1):
        key = f"xau_{mv['t0']}_{mv['t1']}"
        if key in _missed_seen or mv["t1"] < now - 6 * 3600:
            continue
        log = opportunity.entries(mv["t0"] - 3600, mv["t1"] + 60, _log_coll("analyze_log"))
        if not log:
            continue                                   # the log did not run then: nothing to judge
        status, why, snap = opportunity.classify(mv, log, news=news_near(mv["t0"], 30), p5=p5)
        doc = {"_id": key, "symbol": "xau", **mv, "status": status, "reason": why, "at_25pct": snap,
               "candles_5m": [p for p in p5 if mv["t0"] - 3600 <= p["t"] + 300 <= mv["t1"]],
               "found": int(now)}
        _missed_seen.add(key)
        if coll is not None:
            try:
                coll.update_one({"_id": key}, {"$set": doc}, upsert=True)
            except Exception as exc:                    # noqa: BLE001
                print("missed_moves write failed:", type(exc).__name__)
        _missed_mem.append(doc)
        del _missed_mem[:-200]
        new.append(doc)
    return new


def _start_decision_log():
    def loop():
        k = 0
        while True:
            time.sleep(60)
            try:
                decision_log_once()
                k += 1
                if k % 5 == 0:
                    detect_missed_once()
            except Exception as exc:                    # noqa: BLE001
                print("decision log:", type(exc).__name__)

    threading.Thread(target=loop, name="decision-log", daemon=True).start()


@app.get("/admin/missed-moves")
def admin_missed_moves(request: Request, limit: int = 100):
    """Moves of >= 2 x ATR(1H) the overall signal missed or caught late, with the reason and the
    indicator values at 25% of the move; and the counts by result and reason."""
    require_admin(request)
    limit = max(1, min(int(limit), 500))
    coll = _log_coll("missed_moves")
    docs = None
    if coll is not None:
        try:
            docs = list(coll.find({}).sort("t0", -1).limit(limit))
        except Exception as exc:                        # noqa: BLE001
            print("missed_moves read failed:", type(exc).__name__)
    if docs is None:
        docs = sorted(_missed_mem, key=lambda d: -d["t0"])[:limit]
    counts = {}
    for d in docs:
        counts.setdefault(d["status"], {}).setdefault(d.get("reason") or "-", 0)
        counts[d["status"]][d.get("reason") or "-"] += 1
    return {"cases": docs, "counts": counts,
            "definition": "5m moves >= 2 x ATR(14, 1H) within 8 h; early = overall signal the move's way before half of it"}


# ---------------------------------------------------------------- XAU_SPOT_MODE=shadow: old vs new, recorded only
SHADOW_DAYS = 30
_shadow_mem = []                    # newest comparisons when MongoDB is not configured


def _closes_compare(old_pts, new_pts, sec, now, n=12):
    """Closes of the same closed candles in both series (the newest n): mean and max absolute gap."""
    old = {int(p["t"]): float(p["c"]) for p in old_pts if int(p["t"]) + sec <= now}
    new = {int(p["t"]): float(p["c"]) for p in new_pts if int(p["t"]) + sec <= now}
    both = sorted(set(old) & set(new))[-n:]
    if not both:
        return None
    gaps = [abs(new[t] - old[t]) for t in both]
    return {"candles": len(both), "mean_abs": round(sum(gaps) / len(gaps), 3), "max_abs": round(max(gaps), 3)}


def shadow_once(now=None):
    """One old-vs-new comparison of the gold feed. "old" is exactly what production serves (the
    cached /price and get_candles, the legacy path while XAU_SPOT_MODE is off/shadow); "new" is
    computed here only (spot_quote, xau_candles_spot): it is never put in the request caches
    (_price_cache, _candle_cache, _feed_meta) and never reaches /price, /candles, /analyze, alerts or
    the decision log. Stored in MongoDB xau_feed_shadow (SHADOW_DAYS days), else in memory."""
    now = time.time() if now is None else now
    if market_closed("xau", now):
        return None
    doc = {"t": int(now), "mode": xau_spot_mode(), "tf": {}}
    price = {}
    try:
        price["old"] = round(float(get_price("xau")["price"]), 2)
    except Exception as exc:                          # noqa: BLE001
        price["old_error"] = type(exc).__name__
    try:
        q = spot_quote()
        price["new"] = round(q["price"], 2)
        price["new_source"] = q["source"]
        price["new_age_sec"] = round(now - (q["as_of"] if q["as_of"] is not None else q["received"]), 1)
    except Exception as exc:                          # noqa: BLE001
        price["new_error"] = type(exc).__name__
    if "old" in price and "new" in price:
        price["diff"] = round(price["new"] - price["old"], 2)
    doc["price"] = price
    old_sig, new_sig = [], []
    for tf in ANALYZE_TFS:
        sec = engine.TF_SEC[tf]
        row, old_pts, new_pts = {}, None, None
        try:
            old_pts = get_candles(tf, "xau")           # production: the same call a request makes
            r = analyze_timeframe(tf, old_pts, "xau", now=now)
            row["old"] = {"close": r["price"], "signal": r["signal"], "last_t": r["data"]["last_candle"]}
            old_sig.append(r["signal"])
        except Exception as exc:                      # noqa: BLE001
            row["old"] = {"error": type(exc).__name__}
            old_sig.append("UNAVAILABLE")
        try:
            new_pts = xau_candles_spot(tf)             # computed here only, never cached or served
            r = analyze_timeframe(tf, new_pts, "xau", now=now)
            row["new"] = {"close": r["price"], "signal": r["signal"], "closed_signal": r["closed_signal"],
                          "confirmed_signal": r["confirmed_signal"], "state": r["signal_state"],
                          "reasons": r["confirmation"]["reasons"], "last_t": r["data"]["last_candle"],
                          "sources": r["data"]["recent_candle_sources"]}
            new_sig.append(r["signal"])
        except Exception as exc:                      # noqa: BLE001
            row["new"] = {"error": type(exc).__name__}
            new_sig.append("UNAVAILABLE")
        if old_pts and new_pts:
            row["closed_closes"] = _closes_compare(_clean_points(old_pts), _clean_points(new_pts), sec, now)
        row["same_signal"] = old_sig[-1] == new_sig[-1]
        doc["tf"][tf] = row
    doc["overall"] = {"old": "DATA UNAVAILABLE" if "UNAVAILABLE" in old_sig else combine(old_sig),
                      "new": "DATA UNAVAILABLE" if "UNAVAILABLE" in new_sig else combine(new_sig)}
    _shadow_store(doc)
    return doc


def _shadow_store(doc):
    _shadow_mem.append(doc)
    del _shadow_mem[:-500]
    coll = _log_coll("xau_feed_shadow")
    if coll is None:
        return
    opportunity._ensure_ttl(coll)                      # TTL index on expire_at
    exp = doc["t"] + SHADOW_DAYS * 86400
    try:
        coll.insert_one(dict(doc, _id=f"xau_{doc['t']}", expire_at=datetime.fromtimestamp(exp, timezone.utc)))
    except Exception as exc:                          # noqa: BLE001 - the comparison must never break anything
        print("xau shadow write failed:", type(exc).__name__)


def _start_xau_shadow():
    def loop():
        while True:
            time.sleep(60)
            try:
                shadow_once()
            except Exception as exc:                    # noqa: BLE001
                print("xau shadow:", type(exc).__name__)

    threading.Thread(target=loop, name="xau-shadow", daemon=True).start()


@app.get("/admin/xau-shadow")
def admin_xau_shadow(request: Request, limit: int = 200):
    """The newest old-vs-new gold feed comparisons (XAU_SPOT_MODE=shadow) and a summary: price gap,
    closed-candle close gap and how often the two paths give the same signal, per timeframe."""
    require_admin(request)
    limit = max(1, min(int(limit), 2000))
    coll = _log_coll("xau_feed_shadow")
    docs = None
    if coll is not None:
        try:
            docs = list(coll.find({}).sort("t", -1).limit(limit))
        except Exception as exc:                        # noqa: BLE001
            print("xau shadow read failed:", type(exc).__name__)
    if docs is None:
        docs = sorted(_shadow_mem, key=lambda d: -d["t"])[:limit]
    for d in docs:
        d.pop("expire_at", None)
    gaps = [abs(d["price"]["diff"]) for d in docs if "diff" in (d.get("price") or {})]
    summary = {"comparisons": len(docs), "mode": xau_spot_mode(),
               "price_gap_mean_abs": round(sum(gaps) / len(gaps), 3) if gaps else None,
               "price_gap_max_abs": round(max(gaps), 3) if gaps else None,
               "overall_same": sum(1 for d in docs if d.get("overall", {}).get("old") == d.get("overall", {}).get("new")),
               "tf": {}}
    for tf in ANALYZE_TFS:
        rows = [d["tf"][tf] for d in docs if tf in d.get("tf", {})]
        cc = [r["closed_closes"]["mean_abs"] for r in rows if r.get("closed_closes")]
        summary["tf"][tf] = {"same_signal": sum(1 for r in rows if r.get("same_signal")), "rows": len(rows),
                             "closed_close_gap_mean_abs": round(sum(cc) / len(cc), 3) if cc else None}
    return {"summary": summary, "comparisons": docs}


def _start_gold_feed():
    """Background work for the gold feed by XAU_SPOT_MODE: off (default) nothing (the legacy path needs
    no recorder); shadow the recorder and the comparison job; on the recorder."""
    mode = xau_spot_mode()
    print(f"gold feed: XAU_SPOT_MODE={mode}")
    if mode in ("shadow", "on"):
        spotrec.RECORDER.closed = lambda now: market_closed("xau", now)
        spotrec.RECORDER.start()
    if mode == "shadow":
        _start_xau_shadow()
    return mode


@app.on_event("startup")
def _start_push():
    _start_gold_feed()
    if os.getenv("XAU_DECISION_LOG_ENABLED", "").strip() == "1":
        _start_decision_log()
    push.start(signals_for_push)
    warroom.configure(market_signals=market_signals, get_price=get_price, get_news=get_news,
                      push_send=lambda payload: push.broadcast(payload, 1.0))
    warroom.start()
    _keep_awake()


def _keep_awake():
    """Render's free plan stops the server after 15 minutes without visitors, and then no push or
    Telegram alert goes out. A visit to our own public address every 10 minutes keeps it running
    (one server running the whole month uses ~744 of the plan's 750 free hours)."""
    url = os.getenv("RENDER_EXTERNAL_URL")
    if not url:
        return

    def loop():
        while True:
            time.sleep(600)
            try:
                requests.get(url.rstrip("/") + "/health", timeout=30)
            except Exception as exc:
                print("keep-awake:", type(exc).__name__)

    threading.Thread(target=loop, name="keep-awake", daemon=True).start()


@app.get("/push/key")
def push_key():
    if not accounts.configured():
        raise HTTPException(status_code=503, detail="Мэдэгдэл хараахан тохируулагдаагүй.")
    return {"key": _auth_call(push.keys)[0]}


@app.post("/push/subscribe")
async def push_subscribe(request: Request):
    doc = current_user(request)
    if not doc:
        raise HTTPException(status_code=401, detail="Дахин нэвтэрнэ үү.")
    if not accounts.plan_info(doc):
        raise HTTPException(status_code=403, detail="Сигналын мэдэгдэл авахын тулд багц хэрэгтэй.")
    body = await _body(request)
    return {"ok": True, **_auth_call(push.subscribe, doc, body.get("subscription"), body.get("syms"), body.get("tfs"))}


@app.post("/push/unsubscribe")
async def push_unsubscribe(request: Request):
    body = await _body(request)
    _auth_call(push.unsubscribe, body.get("subscription"))
    return {"ok": True}


@app.post("/push/status")
async def push_status(request: Request):
    body = await _body(request)
    return _auth_call(push.prefs, body.get("subscription"))


@app.post("/push/test")
def push_test(request: Request):
    doc = current_user(request)
    if not doc:
        raise HTTPException(status_code=401, detail="Дахин нэвтэрнэ үү.")
    return {"sent": _auth_call(push.test, doc)}


@app.get("/history")
def signal_history(request: Request, since: int = 0):
    plan = require_plan(request)
    return {"from": push.HISTORY_FROM, "signals": _auth_call(push.history, plan["share"], since or None)}


@app.get("/cron/push")
def cron_push(key: str = ""):
    """For an outside 5-minute timer (cron-job.org): runs the signal check and keeps the server awake."""
    if not accounts.configured():
        raise HTTPException(status_code=503, detail="MongoDB not configured")
    if not key or not hmac.compare_digest(key.encode(), _auth_call(push.cron_key).encode()):
        raise HTTPException(status_code=401, detail="bad key")
    def run():
        try:
            push.check(signals_for_push)
        except Exception as exc:
            print(f"push: cron check failed: {type(exc).__name__}: {exc}")
    threading.Thread(target=run, daemon=True).start()   # answer at once: timers give up after ~30 s
    return {"ok": True}


@app.get("/admin/push")
def admin_push(request: Request):
    actor = require_owner(request)
    with _audited(actor, "cron_link_view", request):   # the link holds the cron key: who saw it is kept
        return {"subscribers": _auth_call(push.count),
                "cron_url": f"{str(request.base_url).rstrip('/').replace('http://', 'https://')}/cron/push?key={_auth_call(push.cron_key)}"}


# ---------------------------------------------------------------- AI War Room (admin)
@app.get("/warroom/state")
def wr_state(request: Request):
    require_admin(request)
    return _auth_call(warroom.state)


@app.get("/warroom/meetings")
def wr_meetings(request: Request, kind: str = ""):
    require_admin(request)
    return {"meetings": _auth_call(warroom.meetings, kind or None)}


@app.get("/warroom/meeting")
def wr_meeting(request: Request, id: str = ""):
    require_admin(request)
    m = _auth_call(warroom.meeting, id)
    if not m:
        raise HTTPException(status_code=404, detail="Хурал олдсонгүй.")
    return m


@app.post("/warroom/command")
async def wr_command(request: Request):
    actor = require_admin(request)
    body = await _body(request)
    with _audited(actor, "warroom_command", request, params={"task_len": len(str(body.get("task") or ""))}) as rec:
        mid = _auth_call(warroom.submit, body.get("task"), "command")
        rec.add(meeting=_short(mid))
    return {"id": mid}


@app.get("/warroom/decisions")
def wr_decisions(request: Request):
    require_admin(request)
    return {"decisions": _auth_call(warroom.decisions)}


@app.get("/warroom/lab")
def wr_lab(request: Request):
    require_admin(request)
    return {"experiments": _auth_call(warroom.lab_list),
            "sources": [f"{tf}:{k}" for tf, k in engine.MARKET_SOURCES.get("xau", ())]}


@app.post("/warroom/lab")
async def wr_lab_run(request: Request):
    actor = require_admin(request)
    body = await _body(request)
    src = body.get("sources")
    src = [_short(x) for x in src[:20]] if isinstance(src, list) else _short(src)
    with _audited(actor, "lab_run", request, params={"name": _short(body.get("name"), 60), "sources": src}):
        return _auth_call(warroom.lab_run, body.get("name"), body.get("sources"))


@app.post("/warroom/lab/promote")
async def wr_lab_promote(request: Request):
    actor = require_admin(request)
    body = await _body(request)
    with _audited(actor, "lab_promote", request, params={"id": _short(body.get("id")), "source": _short(body.get("source"))}):
        return {"ok": _auth_call(warroom.lab_promote, body.get("id"), body.get("source"))}


@app.get("/warroom/latest")
def wr_latest(request: Request):
    plan = require_plan(request)
    if plan["share"] < 1.0:
        raise HTTPException(status_code=403, detail="AI War Room-ын шийдвэр Premium багцад.")
    return {"latest": _auth_call(warroom.latest_public)}


# ---------------------------------------------------------------- Elite Trading Council (admin-only shadow mode)
# Five independent deterministic agents and a Council (council/). Shadow mode only: results are
# stored in council_* collections and shown to admins; nothing is published, pushed or traded, and
# the existing signal engine, /analyze and Premium are untouched. Off unless COUNCIL_SHADOW_ENABLED=1
# on the server; any admin can switch it off at once (POST /council/switch), only the owner on.
council_runner.configure(market_signals=market_signals, get_price=get_price, get_news=get_news,
                         news_status=news_status, market_closed=market_closed)


@app.on_event("startup")
def _start_council():
    council_runner.start()                          # no-op unless COUNCIL_SHADOW_ENABLED=1 and COUNCIL_SHADOW_AUTO=1


@app.get("/council/state")
def council_state(request: Request):
    require_admin(request)
    return _auth_call(council_runner.state)


@app.get("/council/runs")
def council_runs(request: Request, limit: int = 50):
    require_admin(request)
    return {"runs": _auth_call(council_runner.store.runs, limit)}


@app.get("/council/run")
def council_run(request: Request, id: str = ""):
    require_admin(request)
    r = _auth_call(council_runner.store.run, id)
    if not r:
        raise HTTPException(status_code=404, detail="Council run not found.")
    return r


@app.get("/council/candidates")
def council_candidates(request: Request, limit: int = 200):
    # Shadow Mode: old engine signal vs evidence-based candidate, with forward metrics. Read only.
    require_admin(request)
    return _auth_call(council_runner.candidate_report, limit)


@app.get("/council/snapshot")
def council_snapshot(request: Request, key: str = ""):
    require_admin(request)
    r = _auth_call(council_runner.store.snapshot_doc, key)
    if not r:
        raise HTTPException(status_code=404, detail="Council snapshot not found.")
    return r


@app.post("/council/run")
def council_run_now(request: Request):
    actor = require_admin(request)
    if not _auth_call(council_runner.enabled):
        raise HTTPException(status_code=409, detail="Council shadow mode is off (COUNCIL_SHADOW_ENABLED / switch).")
    with _audited(actor, "council_run", request) as rec:
        res = _auth_call(council_runner.run_once, "admin")
        rec.add(kind=res["status"], id=_short(res["id"]))
    if res["status"] == "disabled":
        raise HTTPException(status_code=409, detail="Council shadow mode is off (COUNCIL_SHADOW_ENABLED / switch).")
    return res


@app.post("/council/switch")
async def council_switch(request: Request):
    actor = require_admin(request)                  # switching OFF: any admin; switching ON: the owner only
    body = await _body(request)
    on = body.get("enabled")
    if not isinstance(on, bool):
        raise HTTPException(status_code=400, detail="enabled: true or false")
    if on and actor["actor"] != "owner":
        raise HTTPException(status_code=403, detail="Энэ үйлдлийг зөвхөн сайтын эзэмшигч хийнэ.")
    with _audited(actor, "council_switch", request, params={"kind": "on" if on else "off"}):
        sw = _auth_call(council_runner.store.set_switch, on, actor["actor"])
    return {"switch": {"enabled": bool(sw.get("enabled")), "by": sw.get("by"), "at": sw.get("at")},
            "enabled": _auth_call(council_runner.enabled)}


@app.get("/signals")
def signals(request: Request, symbol: str = "xau", interval: str = "5m", strategy: str = "all", limit: int = 200):
    plan = require_plan(request)
    symbol = check_symbol(symbol)
    if interval not in INTERVALS:
        raise HTTPException(status_code=400, detail="Use 1m, 5m, 15m, 30m, 1h, 4h or 1d")
    if strategy not in STRATEGIES:
        raise HTTPException(status_code=400, detail="Use strategy=all")
    limit = max(60, min(int(limit), 1500))
    if strategy == "all":
        return signals_all(plan, symbol, interval, limit)
    src = engine.SOURCE_TF.get(interval)
    live = engine.note_for(symbol, interval, strategy) is None     # this chart gets signals
    try:
        points = _clean_points(get_candles(interval, symbol, pages_needed(interval, limit))[-limit:])
        h1 = h4 = d1 = None
        if live and (src != interval or interval in engine.OWN_TFS):   # 1H signals / 1H trend filter
            h1 = _clean_points(get_candles("1h", symbol, pages_needed("1h", 600))[-600:])[:-1]   # closed H1 candles
        if live and src in engine.H4_TFS:
            h4 = _clean_points(get_candles("4h", symbol, pages_needed("4h", 300))[-300:])[:-1]   # closed H4 candles
        if live:
            d1 = _clean_points(get_candles("1d", symbol, pages_needed("1d", 300))[-300:])[:-1]   # closed daily candles
    except Exception as exc:
        print(f"signals {symbol} {interval} failed: {type(exc).__name__}: {exc}")
        raise HTTPException(status_code=502, detail=f"Candle data unavailable ({type(exc).__name__})")

    key = (symbol, interval, strategy, limit, plan["share"],
           points[-1]["t"] if points else 0, points[-1]["c"] if points else 0,
           h1[-1]["t"] if h1 else 0, h4[-1]["t"] if h4 else 0, d1[-1]["t"] if d1 else 0)
    now = time.time()
    with SIGNAL_CACHE_LOCK:
        hit = SIGNAL_CACHE.get(key)
    if hit and now - hit[0] < 10:
        result = hit[1]
    else:
        try:
            result = engine.compute(points, interval, symbol, strategy, h1=h1, share=plan["share"], h4=h4, d1=d1)
        except ValueError as exc:
            print(f"signals {symbol} {interval} {strategy}: {exc}")
            raise HTTPException(status_code=502, detail="Signal filters unavailable (higher-timeframe candles)")
        with SIGNAL_CACHE_LOCK:
            if len(SIGNAL_CACHE) > 200:
                SIGNAL_CACHE.clear()
            SIGNAL_CACHE[key] = (now, result)
    return {"symbol": SYMBOLS[symbol]["name"], "interval": interval, "strategy": strategy,
            "plan": plan["plan"], "share_pct": round(plan["share"] * 100),
            "candles": len(points), **result,
            "from": result.get("from") or (points[0]["t"] if points else None)}




def signals_all(plan, symbol, interval, limit):
    """Every signal of the market on this chart (see market_signals)."""
    try:
        points = _clean_points(get_candles(interval, symbol, pages_needed(interval, limit))[-limit:])
        made, data, sigs = market_signals(symbol)
    except Exception as exc:
        print(f"signals {symbol} {interval} failed: {type(exc).__name__}: {exc}")
        raise HTTPException(status_code=502, detail=f"Candle data unavailable ({type(exc).__name__})")
    key = ("all", symbol, interval, limit, plan["share"], made,
           points[-1]["t"] if points else 0, points[-1]["c"] if points else 0)
    now = time.time()
    with SIGNAL_CACHE_LOCK:
        hit = SIGNAL_CACHE.get(key)
    if hit and now - hit[0] < 10:
        result = hit[1]
    else:
        h = {} if data is None else {"h1": data["1h"][:-1], "h4": data["4h"][:-1], "d1": data["1d"]}
        result = engine.compute_all(points, interval, symbol, sigs, plan["share"], **h)
        with SIGNAL_CACHE_LOCK:
            if len(SIGNAL_CACHE) > 200:
                SIGNAL_CACHE.clear()
            SIGNAL_CACHE[key] = (now, result)
    return {"symbol": SYMBOLS[symbol]["name"], "interval": interval, "strategy": "all",
            "plan": plan["plan"], "share_pct": round(plan["share"] * 100),
            "candles": len(points), **result,
            "from": result.get("from")}

