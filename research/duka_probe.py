"""Can this runner read Dukascopy's free XAUUSD history? A few days of 1-minute BID and ASK candles
from several years: rows, first/last price, spread (ask close - bid close) by UTC hour. Writes
duka_probe.json. Nothing here is used by the site."""
import json
import lzma
import os
import statistics
import struct
import sys
import time
from datetime import date, timedelta

import requests

OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(OUT, exist_ok=True)
URL = "https://datafeed.dukascopy.com/datafeed/XAUUSD/{y}/{m:02d}/{d:02d}/{side}_candles_min_1.bi5"
HEAD = {"User-Agent": "forex-ai-analyzer research (historical candles)"}


def day(dt, side):
    """1-minute candles of one UTC day: [(t, o, h, l, c, v)], prices in USD (stored as 1/1000)."""
    r = requests.get(URL.format(y=dt.year, m=dt.month - 1, d=dt.day, side=side), headers=HEAD, timeout=30)
    info = {"status": r.status_code, "bytes": len(r.content)}
    if r.status_code != 200 or not r.content:
        return [], info
    raw = lzma.decompress(r.content)
    base = int(time.mktime(dt.timetuple())) - time.timezone
    rows = []
    for k in range(0, len(raw), 24):
        t, o, c, lo, hi, v = struct.unpack(">5if", raw[k:k + 24])
        rows.append((base + t, o / 1000, hi / 1000, lo / 1000, c / 1000, round(v, 4)))
    return rows, info


days = [date(2008, 3, 12), date(2012, 6, 13), date(2016, 11, 9), date(2020, 3, 18), date(2024, 5, 15)]
t = date.today() - timedelta(days=1)
while len(days) < 9:
    if t.weekday() < 5:
        days.append(t)
    t -= timedelta(days=1)
rep = {"checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "days": []}
for dt in days:
    bid, ib = day(dt, "BID")
    ask, ia = day(dt, "ASK")
    a = {r[0]: r for r in ask}
    spreads = {}
    for r in bid:
        if r[0] in a and r[5] > 0:
            spreads.setdefault(time.gmtime(r[0]).tm_hour, []).append(a[r[0]][4] - r[4])
    rep["days"].append({
        "day": str(dt), "bid": ib, "ask": ia, "rows": len(bid), "traded_minutes": sum(1 for r in bid if r[5] > 0),
        "first": bid[0] if bid else None, "last": bid[-1] if bid else None,
        "spread_median": round(statistics.median([s for v in spreads.values() for s in v]), 3) if spreads else None,
        "spread_by_hour": {h: round(statistics.median(v), 3) for h, v in sorted(spreads.items())}})
    print(json.dumps(rep["days"][-1])[:400], flush=True)
json.dump(rep, open(os.path.join(OUT, "duka_probe.json"), "w"), indent=1)
