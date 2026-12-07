"""Real XAUUSD history for research: Dukascopy's free 1-minute BID and ASK candles, one file per year
(xau1m_<year>.csv.gz, rows "t,bo,bh,bl,bc,ao,ah,al,ac,v": UTC minute, bid and ask OHLC in 1/1000 USD,
volume), plus duka_<years>.json (days, minutes, missing days, retries, median spread).
Only minutes with volume are kept. Usage: fetch_duka.py OUT 2008-2013 [workers]"""
import gzip
import json
import lzma
import os
import random
import statistics
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import requests

OUT = sys.argv[1]
Y0, Y1 = (int(x) for x in sys.argv[2].split("-"))
WORKERS = int(sys.argv[3]) if len(sys.argv) > 3 else 4
DEADLINE = time.time() + 330 * 60                    # leave the runner time to publish
os.makedirs(OUT, exist_ok=True)
URL = "https://datafeed.dukascopy.com/datafeed/XAUUSD/{y}/{m:02d}/{d:02d}/{side}_candles_min_1.bi5"
HEAD = {"User-Agent": "forex-ai-analyzer research (historical candles)"}
_tls = threading.local()
stats = {"requests": 0, "retries": 0, "failed": []}
lock = threading.Lock()


def session():
    if not hasattr(_tls, "s"):
        _tls.s = requests.Session()
        _tls.s.headers.update(HEAD)
    return _tls.s


def get(dt, side):
    """Rows of one UTC day and side: {t: (o, h, l, c, v)} in 1/1000 USD; None if it could not be read."""
    url = URL.format(y=dt.year, m=dt.month - 1, d=dt.day, side=side)
    for k in range(9):
        try:
            r = session().get(url, timeout=40)
            with lock:
                stats["requests"] += 1
            if r.status_code == 404:
                return {}
            if r.status_code == 200:
                if not r.content:
                    return {}
                raw = lzma.decompress(r.content)
                base = int(datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc).timestamp())
                rows = {}
                for j in range(0, len(raw), 24):
                    t, o, c, lo, hi, v = struct.unpack(">5if", raw[j:j + 24])
                    rows[base + t] = (o, hi, lo, c, v)
                return rows
        except (requests.RequestException, lzma.LZMAError, struct.error):
            pass
        with lock:
            stats["retries"] += 1
        time.sleep(min(90, 2 ** k) + random.random() * 2)      # 503 and timeouts: back off, try again
    with lock:
        stats["failed"].append(f"{dt} {side}")
    return None


def one_day(dt):
    bid, ask = get(dt, "BID"), get(dt, "ASK")
    if bid is None or ask is None:
        return dt, None
    out = []
    for t in sorted(bid):
        b, a = bid[t], ask.get(t)
        if a is None or (b[4] <= 0 and a[4] <= 0):
            continue                                    # no trading this minute (break, holiday filler)
        out.append((t, *b[:4], *a[:4], round(b[4] + a[4], 4)))
    return dt, out


report = {"years": {}}
for y in range(Y0, Y1 + 1):
    if time.time() > DEADLINE:
        report["stopped_at"] = y
        break
    days = [date(y, 1, 1) + timedelta(d) for d in range((date(y + 1, 1, 1) - date(y, 1, 1)).days)]
    days = [d for d in days if d.weekday() != 5 and d < date.today()]      # gold is shut on Saturdays
    t0 = time.time()
    with ThreadPoolExecutor(WORKERS) as pool:
        res = dict(pool.map(one_day, days))
    rows = [r for d in sorted(res) if res[d] for r in res[d]]
    missing = [str(d) for d in sorted(res) if res[d] is None]
    empty_weekdays = [str(d) for d in sorted(res) if res[d] == [] and d.weekday() < 5]
    path = os.path.join(OUT, f"xau1m_{y}.csv.gz")
    with gzip.open(path, "wt", compresslevel=6) as f:
        f.write("t,bo,bh,bl,bc,ao,ah,al,ac,v\n")
        for r in rows:
            f.write(",".join(str(x) for x in r) + "\n")
    sp = [(r[8] - r[4]) / 1000 for r in rows[::50]]
    report["years"][y] = {"days": len(days), "minutes": len(rows), "unread_days": missing,
                          "empty_weekdays": empty_weekdays[:40], "n_empty_weekdays": len(empty_weekdays),
                          "spread_median": round(statistics.median(sp), 3) if sp else None,
                          "first": rows[0][0] if rows else None, "last": rows[-1][0] if rows else None,
                          "seconds": round(time.time() - t0)}
    print(y, json.dumps(report["years"][y])[:300], flush=True)
report.update(stats)
json.dump(report, open(os.path.join(OUT, f"duka_{Y0}-{Y1}.json"), "w"), indent=1)
