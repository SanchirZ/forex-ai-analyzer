"""
Older candles for the chart's scroll-back, so every timeframe can be paged back
to the start of its data ("all time"):

  BTC  Coinbase Exchange BTC-USD, 300 candles per request (data from 2015)
  XAU  what XAUS still has, then Dukascopy XAU/USD bid candles (from 2003)
  EUR  what Kraken still has, then Dukascopy EUR/USD bid candles (from 2003)

A page is the `limit` newest candles that opened before `before`. Closed candles
never change, so source files and finished pages are cached.
"""
import lzma
import struct
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests

TF_SEC = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}
HEADERS = {"User-Agent": "forex-ai-analyzer/1.0 (chart history)", "Accept": "*/*"}
PAGE_MAX = 1000                      # candles per page
_pool = ThreadPoolExecutor(max_workers=6)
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


_pages = LRU(120, 3600)              # finished pages
_files = LRU(900, 12 * 3600)         # raw Dukascopy files (compressed, ~5-40 KB each)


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


def _as_points(rows, dp):
    return [{"t": int(t), "o": round(o, dp), "h": round(h, dp), "l": round(l, dp), "c": round(c, dp),
             "v": round(v, 4)} for t, o, h, l, c, v in rows]


# ------------------------------------------------------------------ Coinbase (BTC)
CB_URL = "https://api.exchange.coinbase.com/products/{}/candles"
CB_BASE = {"1m": 60, "5m": 300, "15m": 900, "30m": 900, "1h": 3600, "4h": 3600, "1d": 86400}
CB_FIRST = {"BTC-USD": _ts(2015)}    # nothing older exists
CB_MAX_REQ = 15                      # requests per page (4h needs 4000 hourly candles)


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def _cb_window(product, gran, start, end):
    params = {"granularity": gran, "start": _iso(start), "end": _iso(end)}
    for attempt in range(4):
        r = requests.get(CB_URL.format(product), params=params, headers=HEADERS, timeout=15)
        if r.status_code == 429:                     # public limit: a few requests per second
            time.sleep(0.5 * (attempt + 1))
            continue
        r.raise_for_status()
        # row: [time, low, high, open, close, volume]
        return [(int(x[0]), float(x[3]), float(x[2]), float(x[1]), float(x[4]), float(x[5])) for x in r.json()]
    raise requests.HTTPError("Coinbase is rate-limiting")


def coinbase_page(product, interval, before, limit):
    sec, gran = TF_SEC[interval], CB_BASE[interval]
    first = CB_FIRST[product]
    end = before // sec * sec                        # windows stay on the timeframe grid
    span = gran * 300                                # Coinbase returns at most 300 candles
    want = limit * sec // gran
    rows, used, edge = {}, 0, end
    while len(rows) < want and edge > first and used < CB_MAX_REQ:
        batch, size = [], min(3, -(-(want - len(rows)) // 300))      # parallel requests, no more than needed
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


# ------------------------------------------------------------------ Dukascopy (XAU, EUR)
DK_URL = "https://datafeed.dukascopy.com/datafeed/{}/{}"
DK = {"xau": ("XAUUSD", 1000.0, 3), "eur": ("EURUSD", 100000.0, 5)}    # instrument, price factor, decimals
DK_FIRST = _ts(2003, 5, 5)           # start of the Dukascopy history for both
DK_MAX_FILES = 48                    # files per page (30m needs about a month of minute files)


def _period(kind, t):
    """The file period that holds time t: (start, end, path suffix)."""
    d = datetime.fromtimestamp(t, timezone.utc)
    if kind == "min":
        start = _ts(d.year, d.month, d.day)
        return start, start + 86400, f"{d.year}/{d.month - 1:02d}/{d.day:02d}/BID_candles_min_1.bi5"
    if kind == "hour":
        start = _ts(d.year, d.month)
        end = _ts(d.year + (d.month == 12), d.month % 12 + 1)
        return start, end, f"{d.year}/{d.month - 1:02d}/BID_candles_hour_1.bi5"
    start = _ts(d.year)
    return start, _ts(d.year + 1), f"{d.year}/BID_candles_day_1.bi5"


def _dk_file(inst, path, period_end):
    url = DK_URL.format(inst, path)
    data = _files.get(url)
    if data is not None:
        return data
    r = None
    for attempt in range(4):
        try:
            r = requests.get(url, headers=HEADERS, timeout=(10, 30))
        except (requests.ConnectionError, requests.Timeout):
            time.sleep(1.0 * (attempt + 1))         # the feed is slow at times: try again
            continue
        if r.status_code == 404:                     # no file for this period (not published, or no data)
            data = b""
            break
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(0.6 * (attempt + 1))
            continue
        r.raise_for_status()
        data = r.content
        break
    else:
        raise requests.HTTPError(f"Dukascopy {r.status_code if r is not None else 'timeout'}")
    if period_end < time.time() - 2 * 86400:         # finished period: keep it
        _files.put(url, data)
    return data


def decode_bi5(raw, base, factor):
    """Dukascopy candle file: LZMA, then 24-byte records: second offset, open, close, low, high (int32,
    big-endian, price x factor) and volume (float32). Periods without trades (weekends, the daily
    break) are left out."""
    if not raw:
        return []
    try:
        data = lzma.decompress(raw)
    except lzma.LZMAError:
        return []
    out = []
    for off, o, c, l, h, v in struct.iter_unpack(">5if", data[:len(data) // 24 * 24]):
        if v > 0:
            out.append((base + off, o / factor, h / factor, l / factor, c / factor, v))
    return out


def dukascopy_page(symbol, interval, before, limit):
    inst, factor, dp = DK[symbol]
    sec = TF_SEC[interval]
    kind = "min" if sec < 3600 else "hour" if sec < 86400 else "day"
    base_sec = {"min": 60, "hour": 3600, "day": 86400}[kind]
    want = limit * sec // base_sec
    rows, files, edge = [], 0, min(before, int(time.time()))
    per_file = {"min": 1300, "hour": 480, "day": 250}[kind]          # traded candles in a typical file
    while len(rows) < want and edge > DK_FIRST and files < DK_MAX_FILES:
        batch, size = [], min(6, -(-(want - len(rows)) // per_file) + 1)
        while len(batch) < size and edge > DK_FIRST and files + len(batch) < DK_MAX_FILES:
            start, end, path = _period(kind, edge - 1)
            batch.append((start, end, path))
            edge = start
        files += len(batch)
        raws = list(_pool.map(lambda p: _dk_file(inst, p[2], p[1]), batch))
        for (start, end, path), raw in zip(batch, raws):
            rows.extend(r for r in decode_bi5(raw, start, factor) if r[0] < before)
    rows.sort()
    candles = _bucket(rows, sec) if sec != base_sec else rows
    done = edge <= DK_FIRST and len(candles) <= limit
    candles = candles[-limit:]
    return _as_points(candles, dp), done, (candles[0][0] if candles else edge)


# ------------------------------------------------------------------ pages
def page(symbol, interval, before, limit, recent=None):
    """Up to `limit` candles that opened before `before`, oldest first.
    recent(): the live source's candles (XAUS, Kraken); history continues behind them."""
    limit = max(1, min(int(limit), PAGE_MAX))
    before = int(before)
    key = (symbol, interval, before, limit)
    hit = _pages.get(key)
    if hit is not None:
        return hit
    if not _busy.acquire(timeout=25):
        raise TimeoutError("history is busy, retry shortly")
    try:
        if symbol == "btc":
            pts, done, nxt = coinbase_page("BTC-USD", interval, before, limit)
            source = "Coinbase"
        else:
            try:
                live = recent() if recent else []
            except Exception as exc:                 # live source down: history alone still works
                print(f"history {symbol} {interval}: live source failed: {type(exc).__name__}: {exc}")
                live = []
            pts = [p for p in live if p["t"] < before][-limit:]
            done, nxt, source = False, (pts[0]["t"] if pts else before), "Dukascopy"
            if len(pts) < limit:
                edge = min([before] + [p["t"] for p in live[:1]])
                older, done, nxt = dukascopy_page(symbol, interval, edge, limit - len(pts))
                pts = older + pts
                if pts:
                    nxt = pts[0]["t"]
        result = {"points": pts, "done": bool(done), "next_before": int(nxt), "source": source}
        _pages.put(key, result)
        return result
    finally:
        _busy.release()
