"""
Older candles for the chart's scroll-back, so every timeframe can be paged back
to the start of its data:

  BTC  Coinbase Exchange BTC-USD, 300 candles per request (from 2015)
  XAU  what XAUS still has, then PAXG (a token backed by 1 oz of gold) scaled onto the
       XAUS price: Coinbase PAXG-USD (from May 2025), older Binance PAXG/USDT (from
       Aug 2020, where Binance answers), then for daily candles Yahoo gold futures
       (GC=F, from 2000) scaled onto that
  EUR  what Kraken still has, then Bitstamp EUR/USD (tracks interbank within ~0.05%)
       scaled onto the Kraken price, then for daily candles Yahoo EURUSD=X (from 2003)

PAXG and Bitstamp trade around the clock; their candles from the hours when gold and
forex are closed (Friday 17:00 to Sunday 17:00/18:00 New York time) are left out.
A page is the `limit` newest candles that opened before `before`. Closed candles
never change, so finished pages are cached.
"""
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

TF_SEC = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}
HEADERS = {"User-Agent": "forex-ai-analyzer/1.0 (chart history)", "Accept": "application/json"}
PAGE_MAX = 1000                        # candles per page
_pool = ThreadPoolExecutor(max_workers=4)
_busy = threading.BoundedSemaphore(3)  # pages built at the same time (protects the sources and this server)


def _ts(y, m=1, d=1):
    return int(datetime(y, m, d, tzinfo=timezone.utc).timestamp())


class LRU:
    def __init__(self, size, ttl):
        self.size, self.ttl = size, ttl
        self.data = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            hit = self.data.get(key)
            if hit is None:
                return None
            if time.time() - hit[0] > self.ttl:
                del self.data[key]
                return None
            self.data.move_to_end(key)
            return hit[1]

    def put(self, key, value):
        with self.lock:
            self.data[key] = (time.time(), value)
            self.data.move_to_end(key)
            while len(self.data) > self.size:
                self.data.popitem(last=False)


_pages = LRU(150, 3600)              # finished pages
_basis = LRU(10, 3600)               # price ratio live source / token, per symbol
_daily = LRU(10, 12 * 3600)          # Yahoo daily history, per symbol


def _get(url, params, attempts=3, timeout=(5, 15)):
    for attempt in range(attempts):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout):
            if attempt == attempts - 1:
                raise
            time.sleep(0.5 * (attempt + 1))
            continue
        if r.status_code in (418, 429, 500, 502, 503, 504) and attempt < attempts - 1:
            time.sleep(0.7 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise requests.HTTPError(f"{url} kept failing")


def _bucket(rows, sec):
    """rows: (t, o, h, l, c, v) sorted by time -> candles of `sec` seconds on the UTC grid."""
    out = []
    for t, o, h, l, c, v in rows:
        b = t // sec * sec
        if out and out[-1][0] == b:
            q = out[-1]
            out[-1] = (b, q[1], max(q[2], h), min(q[3], l), c, q[5] + v)
        else:
            out.append((b, o, h, l, c, v))
    return out


def _as_points(rows, dp, k=1.0):
    return [{"t": int(t), "o": round(o * k, dp), "h": round(h * k, dp), "l": round(l * k, dp),
             "c": round(c * k, dp), "v": round(v, 4)} for t, o, h, l, c, v in rows]


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return (xs[n // 2] + xs[(n - 1) // 2]) / 2


# ------------------------------------------------------------------ market hours
def _ny_offset(t):
    """Hours from UTC to New York time (DST: 2nd Sunday of March to 1st Sunday of November)."""
    d = datetime.fromtimestamp(t, timezone.utc)
    mar = datetime(d.year, 3, 1, 7, tzinfo=timezone.utc)
    nov = datetime(d.year, 11, 1, 6, tzinfo=timezone.utc)
    start = mar + timedelta(days=(6 - mar.weekday()) % 7 + 7)
    end = nov + timedelta(days=(6 - nov.weekday()) % 7)
    return -4 if start <= d < end else -5


def _closed(t, reopen):
    d = datetime.fromtimestamp(t + _ny_offset(t) * 3600, timezone.utc)   # New York wall clock
    wd, h = d.weekday(), d.hour
    return (wd == 4 and h >= 17) or wd == 5 or (wd == 6 and h < reopen)


def in_session(t, sec, reopen):
    """Gold and forex are closed from Friday 17:00 to Sunday 17:00 (forex) / 18:00 (gold) in New York."""
    if sec >= 86400:
        return datetime.fromtimestamp(t, timezone.utc).weekday() < 5
    return not (_closed(t, reopen) and _closed(t + sec - 60, reopen))


# ------------------------------------------------------------------ Coinbase (BTC)
CB_URL = "https://api.exchange.coinbase.com/products/{}/candles"
CB_BASE = {"1m": 60, "5m": 300, "15m": 900, "30m": 900, "1h": 3600, "4h": 3600, "1d": 86400}
CB_FIRST = {"BTC-USD": _ts(2015), "PAXG-USD": _ts(2025, 5, 8)}    # nothing older exists
CB_MAX_REQ = 15                      # requests per page (4h needs 4000 hourly candles)


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


_cb_pace = threading.Lock()
_cb_last = [0.0]
CB_GAP = 0.25                        # seconds between history requests: Coinbase allows ~10/s per IP,
                                     # and the live chart needs the rest


def _cb_window(product, gran, start, end):
    with _cb_pace:
        wait = _cb_last[0] + CB_GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        _cb_last[0] = time.time()
    rows = _get(CB_URL.format(product), {"granularity": gran, "start": _iso(start), "end": _iso(end)}, attempts=4)
    # row: [time, low, high, open, close, volume]
    return [(int(x[0]), float(x[3]), float(x[2]), float(x[1]), float(x[4]), float(x[5])) for x in rows]


def coinbase_page(product, interval, before, limit):
    sec, gran = TF_SEC[interval], CB_BASE[interval]
    first = CB_FIRST[product]
    end = before // sec * sec                        # windows stay on the timeframe grid
    span = gran * 300                                # Coinbase returns at most 300 candles
    want = limit * sec // gran
    rows, used, edge = {}, 0, end
    while len(rows) < want and edge > first and used < CB_MAX_REQ:
        batch, size = [], min(2, -(-(want - len(rows)) // 300))      # two at a time, no more than needed
        while len(batch) < size and edge > first and used + len(batch) < CB_MAX_REQ:
            start = max(edge - span, first)
            batch.append((start, edge))
            edge = start
        used += len(batch)
        for (start, stop), res in zip(batch, _pool.map(lambda w: _cb_window(product, gran, *w), batch)):
            for row in res:
                if start <= row[0] < stop:
                    rows[row[0]] = row
    candles = sorted(rows.values())
    if sec != gran:
        candles = _bucket(candles, sec)
    done = edge <= first and len(candles) <= limit
    candles = candles[-limit:]
    return _as_points(candles, 2), done, (candles[0][0] if candles else edge)


# ------------------------------------------------------------------ proxies: PAXG (XAU), Bitstamp (EUR)
BN_URL = "https://data-api.binance.vision/api/v3/klines"      # public market data, no key
BS_URL = "https://www.bitstamp.net/api/v2/ohlc/{}/"
PROXY_MAX_REQ = 6


def binance_rows(pair, interval, end, limit=1000, quick=False):
    """Candles that opened before `end`, oldest first. quick: one short try (a source that may refuse us)."""
    rows = _get(BN_URL, {"symbol": pair, "interval": interval, "endTime": end * 1000 - 1, "limit": limit},
                **({"attempts": 1, "timeout": (3, 8)} if quick else {}))
    # row: [open time ms, open, high, low, close, volume, ...]
    return [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])) for r in rows]


def bitstamp_rows(pair, interval, end, limit=1000):
    """Candles that opened before `end`, oldest first (steps without trades left out)."""
    js = _get(BS_URL.format(pair), {"step": TF_SEC[interval], "limit": limit, "end": end - 1})
    rows = (js.get("data") or {}).get("ohlc") or []
    out = [(int(x["timestamp"]), float(x["open"]), float(x["high"]), float(x["low"]), float(x["close"]),
            float(x["volume"])) for x in rows]
    return sorted(r for r in out if r[0] < end and r[5] > 0)


def coinbase_rows(product, interval, end, limit=1000):
    pts, _, _ = coinbase_page(product, interval, end, limit)
    return [(p["t"], p["o"], p["h"], p["l"], p["c"], p["v"]) for p in pts]


def paxg_rows(interval, end, limit=1000):
    """PAXG candles before `end`: Coinbase PAXG-USD (the site's live gold feed) as far as it goes,
    then Binance PAXG/USDT, which some servers cannot reach."""
    if end > CB_FIRST["PAXG-USD"]:
        rows = coinbase_rows("PAXG-USD", interval, end, limit)
        if rows:
            return rows
        end = CB_FIRST["PAXG-USD"]
    if time.time() < _bn_down[0]:
        return []
    try:
        return binance_rows("PAXGUSDT", interval, end, limit, quick=True)
    except Exception as exc:
        print(f"history xau: Binance unavailable, skipped for 6 h: {type(exc).__name__}: {exc}")
        _bn_down[0] = time.time() + 6 * 3600
        return []


_bn_down = [0.0]                     # Binance refused this server: skip it until then


def bitstamp_first(pair):
    end = int(time.time())
    for _ in range(12):                              # 1000 days per request, back to the first candle
        js = _get(BS_URL.format(pair), {"step": 86400, "limit": 1000, "end": end})
        rows = (js.get("data") or {}).get("ohlc") or []
        if not rows:
            return end
        first = min(int(x["timestamp"]) for x in rows)
        if len(rows) < 1000:
            return first
        end = first - 1
    return end


TOKEN = {"xau": {"pair": "PAXG", "rows": paxg_rows, "reopen": 18, "dp": 2, "yahoo": "GC=F",
                 "starts": lambda: [_ts(2020, 8, 28), CB_FIRST["PAXG-USD"]]},
         "eur": {"pair": "Bitstamp EURUSD", "rows": lambda tf, end, n=1000: bitstamp_rows("eurusd", tf, end, n),
                 "reopen": 17, "dp": 5, "yahoo": "EURUSD=X", "starts": lambda: [bitstamp_first("eurusd")]}}
_start = {}                          # symbol -> (oldest proxy day we can reach, its first 200 daily candles)


def proxy_start(symbol):
    """Open time of the oldest proxy daily candle this server can reach (looked up once)."""
    if symbol in _start:
        return _start[symbol][0]
    try:
        starts = TOKEN[symbol]["starts"]()
    except Exception as exc:
        print(f"history {symbol}: start lookup failed: {type(exc).__name__}: {exc}")
        starts = []
    for first in starts:                             # oldest candidate first
        try:
            rows = TOKEN[symbol]["rows"]("1d", first + 200 * 86400, 200)
        except Exception:
            rows = []
        if rows:
            _start[symbol] = (rows[0][0], rows)
            return rows[0][0]
    return int(time.time())                          # nothing reachable now: ask again next time


def token_page(symbol, interval, before, limit):
    """Proxy candles before `before`, market hours only (unscaled)."""
    tok, sec = TOKEN[symbol], TF_SEC[interval]
    end = before // sec * sec
    out, used, done, edge = [], 0, False, before
    while len(out) < limit and used < PROXY_MAX_REQ:
        rows = tok["rows"](interval, end)
        used += 1
        if rows:
            edge = rows[0][0]
            out = [r for r in rows if r[0] < before and in_session(r[0], sec, tok["reopen"])] + out
        if not rows or edge <= proxy_start(symbol):
            done = True                              # reached the proxy's first candle
            break
        end = edge
    done = done and len(out) <= limit
    out = out[-limit:]
    return out, done, (out[0][0] if out else edge)


def basis(symbol, live):
    """Live source price / token price, from the hourly candles both have (median)."""
    k = _basis.get(symbol)
    if k is not None:
        return k
    hourly = live("1h") if live else []
    if not hourly:
        return 1.0
    rows = TOKEN[symbol]["rows"]("1h", hourly[-1]["t"] + 1)
    tok = {r[0]: r[4] for r in rows}
    ratios = [p["c"] / tok[p["t"]] for p in hourly if tok.get(p["t"])]
    if len(ratios) < 24:
        return 1.0
    k = _median(ratios)
    _basis.put(symbol, k)
    return k


# ------------------------------------------------------------------ Yahoo daily (older than the proxies)
YH_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}"


def yahoo_daily(symbol):
    """Yahoo daily candles from before the proxy's first candle, scaled onto the proxy's first
    200 days so the two meet without a jump."""
    hit = _daily.get(symbol)
    if hit is not None:
        return hit
    tok = TOKEN[symbol]
    edge = proxy_start(symbol)
    if symbol not in _start:
        return []
    js = _get(YH_URL.format(tok["yahoo"]), {"period1": _ts(1999), "period2": edge + 200 * 86400, "interval": "1d"},
              attempts=2, timeout=(4, 12))
    res = js["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    days = {}
    for i, t in enumerate(res.get("timestamp") or []):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        d = (t + 43200) // 86400 * 86400              # the trading date (stamps fall near midnight)
        if None in (o, h, l, c) or datetime.fromtimestamp(d, timezone.utc).weekday() >= 5:
            continue
        days[d] = (d, o, max(h, o, c), min(l, o, c), c, float(q["volume"][i] or 0))
    rows = sorted(days.values())
    proxy = {r[0] // 86400 * 86400: r[4] for r in _start[symbol][1]}
    ratios = [proxy[r[0]] / r[4] for r in rows if proxy.get(r[0]) and r[4]]
    k = _median(ratios) if len(ratios) >= 20 else 1.0
    out = [(t, o * k, h * k, l * k, c * k, v) for t, o, h, l, c, v in rows if t < edge]
    _daily.put(symbol, out)
    return out


# ------------------------------------------------------------------ pages
def page(symbol, interval, before, limit, live=None, cache=True):
    """Up to `limit` candles that opened before `before`, oldest first.
    live(tf): the live source's candles (XAUS, Kraken); history continues behind them.
    cache=False for pages that hold a candle still forming."""
    limit = max(1, min(int(limit), PAGE_MAX))
    before = int(before)
    key = (symbol, interval, before, limit)
    hit = _pages.get(key) if cache else None
    if hit is not None:
        return hit
    if not _busy.acquire(timeout=25):
        raise TimeoutError("history is busy, retry shortly")
    try:
        if symbol == "btc":
            pts, done, nxt = coinbase_page("BTC-USD", interval, before, limit)
            source = "Coinbase"
        else:
            pts, done, nxt, source, notes = _token_history(symbol, interval, before, limit, live)
        result = {"points": pts, "done": bool(done), "next_before": int(nxt), "source": source}
        if symbol != "btc" and notes:
            result["note"] = "; ".join(notes)        # why the history stops here
        if cache:
            _pages.put(key, result)
        return result
    finally:
        _busy.release()


def _token_history(symbol, interval, before, limit, live):
    tok = TOKEN[symbol]
    try:
        recent = live(interval) if live else []
    except Exception as exc:                         # live source down: history alone still works
        print(f"history {symbol} {interval}: live source failed: {type(exc).__name__}: {exc}")
        recent = []
    pts = [p for p in recent if p["t"] < before][-limit:]
    sources = ["live"] if pts else []
    notes = []
    edge = min([before] + [p["t"] for p in recent[:1]])
    done = False
    if len(pts) < limit:
        try:
            k = basis(symbol, live)
        except Exception as exc:
            print(f"history {symbol}: basis failed: {type(exc).__name__}: {exc}")
            k = 1.0
        rows, done, edge = token_page(symbol, interval, edge, limit - len(pts))
        if rows:
            sources.append(tok["pair"])
        pts = _as_points(rows, tok["dp"], k) + pts
        if done and interval == "1d" and len(pts) < limit:
            try:
                older = [r for r in yahoo_daily(symbol) if r[0] < edge]
            except Exception as exc:                 # Yahoo unreachable: daily history ends with the proxy
                print(f"history {symbol}: Yahoo daily failed: {type(exc).__name__}: {exc}")
                notes.append(f"{tok['yahoo']} daily unavailable ({type(exc).__name__}: {str(exc)[:100]})")
                older = []
            take = older[-(limit - len(pts)):]
            if take:
                sources.append(tok["yahoo"])
            pts = _as_points(take, tok["dp"], k) + pts
            done = len(older) <= len(take)
            edge = take[0][0] if take else edge
    nxt = pts[0]["t"] if pts else edge
    if symbol == "xau" and done and time.time() < _bn_down[0]:
        notes.append("Binance PAXGUSDT unavailable from this server")
    return pts, done, nxt, " + ".join(sources) or tok["pair"], notes
