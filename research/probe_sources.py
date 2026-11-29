"""
How fast and how deep the free candle sources answer from a server (history-probe workflow).
Short timeouts, one line per request, so a slow source shows up instead of hanging the run.
"""
import json
import lzma
import struct
import time
from datetime import datetime, timezone

import requests

NOW = int(time.time())
D = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: E731
UA = {"plain": {"User-Agent": "forex-ai-analyzer/1.0 (chart history)"},
      "browser": {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                                "Chrome/131.0 Safari/537.36", "Accept": "*/*", "Referer": "https://www.dukascopy.com/"}}


def get(session, url, headers, params=None, timeout=(5, 15)):
    t0 = time.time()
    try:
        r = session.get(url, headers=headers, params=params, timeout=timeout)
        return r, time.time() - t0, None
    except Exception as exc:
        return None, time.time() - t0, type(exc).__name__


def line(name, r, dt, err, extra=""):
    if r is None:
        print(f"{name:60} {err} after {dt:.1f}s", flush=True)
    else:
        print(f"{name:60} HTTP {r.status_code} {len(r.content):>8} B {dt:5.1f}s {extra}", flush=True)


# ---------------------------------------------------------------- Dukascopy: speed, headers, sessions
day = NOW - 9 * 86400
while datetime.fromtimestamp(day, timezone.utc).weekday() >= 5:
    day -= 86400
dd = datetime.fromtimestamp(day, timezone.utc)
mm = datetime.fromtimestamp(NOW - 40 * 86400, timezone.utc)
paths = [f"{dd.year}/{dd.month - 1:02d}/{dd.day:02d}/BID_candles_min_1.bi5",
         f"{mm.year}/{mm.month - 1:02d}/BID_candles_hour_1.bi5",
         f"{dd.year - 1}/BID_candles_day_1.bi5"]
for host in ("https://datafeed.dukascopy.com/datafeed",):
    for ua in ("plain", "browser"):
        s = requests.Session()
        for inst in ("XAUUSD", "EURUSD"):
            for path in paths:
                r, dt, err = get(s, f"{host}/{inst}/{path}", UA[ua])
                extra = ""
                if r is not None and r.status_code == 200 and r.content:
                    try:
                        data = lzma.decompress(r.content)
                        recs = [x for x in struct.iter_unpack(">5if", data[:len(data) // 24 * 24]) if x[5] > 0]
                        extra = f"{len(recs)} traded records"
                    except Exception as exc:
                        extra = f"decode {type(exc).__name__}"
                line(f"dukascopy {ua} {inst} {path}", r, dt, err, extra)
# ten minute files in a row on one session: steady speed?
s = requests.Session()
t_all = time.time()
for k in range(10):
    d = datetime.fromtimestamp(day - k * 86400, timezone.utc)
    path = f"{d.year}/{d.month - 1:02d}/{d.day:02d}/BID_candles_min_1.bi5"
    r, dt, err = get(s, f"https://datafeed.dukascopy.com/datafeed/XAUUSD/{path}", UA["browser"])
    line(f"dukascopy sequential XAUUSD {path}", r, dt, err)
print(f"ten sequential files: {time.time() - t_all:.1f}s", flush=True)

# ---------------------------------------------------------------- alternatives for gold and EUR history
s = requests.Session()
for sym, rng, iv in (("GC=F", "max", "1d"), ("GC=F", "730d", "1h"), ("GC=F", "60d", "5m"), ("EURUSD=X", "max", "1d"),
                     ("EURUSD=X", "730d", "1h"), ("EURUSD=X", "60d", "5m"), ("XAUUSD=X", "5d", "1h")):
    r, dt, err = get(s, f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}", UA["browser"],
                     {"range": rng, "interval": iv})
    extra = ""
    if r is not None and r.status_code == 200:
        try:
            res = r.json()["chart"]["result"][0]
            ts = res.get("timestamp") or []
            closes = res["indicators"]["quote"][0]["close"]
            extra = f"{len(ts)} candles {D(ts[0]) if ts else '-'} → {D(ts[-1]) if ts else '-'} last {closes[-1] if closes else '-'}"
        except Exception as exc:
            extra = f"parse {type(exc).__name__}"
    line(f"yahoo {sym} {rng} {iv}", r, dt, err, extra)

for sym in ("PAXGUSDT", "EURUSDT"):
    for iv in ("5m", "1h", "1d"):
        r, dt, err = get(s, "https://data-api.binance.vision/api/v3/klines", UA["plain"],
                         {"symbol": sym, "interval": iv, "limit": 1000, "endTime": (NOW - 400 * 86400) * 1000})
        extra = ""
        if r is not None and r.status_code == 200:
            rows = r.json()
            extra = f"{len(rows)} candles {D(rows[0][0] // 1000) if rows else '-'} → {D(rows[-1][0] // 1000) if rows else '-'}"
        line(f"binance vision {sym} {iv} (400 days ago)", r, dt, err, extra)
    r, dt, err = get(s, "https://data-api.binance.vision/api/v3/klines", UA["plain"],
                     {"symbol": sym, "interval": "1d", "limit": 1000, "startTime": 0})
    if r is not None and r.status_code == 200 and r.json():
        print(f"{'binance vision ' + sym + ' first daily candle':60} {D(r.json()[0][0] // 1000)}", flush=True)

for pair in ("XAUUSD", "PAXGUSD", "EURUSD"):
    r, dt, err = get(s, "https://api.kraken.com/0/public/OHLC", UA["plain"], {"pair": pair, "interval": 60, "since": NOW - 400 * 86400})
    extra = ""
    if r is not None and r.status_code == 200:
        js = r.json()
        rows = next((v for k, v in js.get("result", {}).items() if k != "last"), [])
        extra = f"{len(rows)} candles {D(int(rows[0][0])) if rows else '-'} → {D(int(rows[-1][0])) if rows else '-'} {js.get('error')}"
    line(f"kraken {pair} 1h since 400 days", r, dt, err, extra)

r, dt, err = get(s, "https://api.exchange.coinbase.com/products/PAXG-USD/candles", UA["plain"],
                 {"granularity": 86400, "start": datetime.fromtimestamp(NOW - 3000 * 86400, timezone.utc).isoformat(),
                  "end": datetime.fromtimestamp(NOW - 2700 * 86400, timezone.utc).isoformat()})
line("coinbase PAXG-USD daily, 3000 days ago", r, dt, err, (f"{len(r.json())} candles" if r is not None and r.status_code == 200 else ""))
print("done", flush=True)
