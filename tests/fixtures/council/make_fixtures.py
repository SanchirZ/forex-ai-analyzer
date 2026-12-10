"""Rebuild the Council test fixtures from REAL XAUUSD history (no invented prices).

Source: the repository's `bt-data` branch (made by .github/workflows/research.yml with
research/fetch_long.py: the same candle sources as the site's chart history). Daily candles are
UTC days aggregated from the 1h candles, as in research/council_phase11_measure.py.

Each fixture is the window the live snapshot would hold at time `now` (the newest 400 5m/15m/1h
candles, 300 4h, 300 1d, closed or forming), stored as rows [t, o, h, l, c].

Run:  git show origin/bt-data:xau_5m.json.gz > /tmp/btdata/xau_5m.json.gz  (and 15m, 1h, 4h)
      python tests/fixtures/council/make_fixtures.py /tmp/btdata
"""
import bisect
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SEC = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}
KEEP = {"5m": 400, "15m": 400, "1h": 400, "4h": 300, "1d": 300}
# name -> (decision time, what the window shows when the Council runs on it; checked by the tests)
WINDOWS = {
    "xau_20260101_0545": 1767246300,
    "xau_20260112_1315": 1768223700,
    "xau_20260102_0900": 1767344400,
    "xau_20260105_2315": 1767654900,
}


def load(src, tf):
    rows = json.load(gzip.open(os.path.join(src, f"xau_{tf}.json.gz"), "rt"))
    return [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5] or 0)]
            for r in rows if int(r[0]) % SEC[tf] == 0]


def daily(h1):
    b = {}
    for r in h1:
        b.setdefault(r[0] // 86400 * 86400, []).append(r)
    return [[t, g[0][1], max(x[2] for x in g), min(x[3] for x in g), g[-1][4], round(sum(x[5] for x in g), 6)]
            for t, g in sorted(b.items())]


def main(src):
    data = {tf: load(src, tf) for tf in SEC}
    data["1d"] = daily(data["1h"])
    for name, now in WINDOWS.items():
        out = {}
        for tf, rows in data.items():
            ts = [r[0] for r in rows]
            if tf == "1d":
                k = bisect.bisect_right(ts, now - 86400)          # closed days only
            else:
                k = bisect.bisect_right(ts, now - 1)               # up to the forming candle
            out[tf] = rows[max(0, k - KEEP[tf]):k]
        doc = {"symbol": "XAUUSD", "now": now, "source": "bt-data branch (research/fetch_long.py)",
               "note": "real historical candles; 1d = UTC days aggregated from 1h", "candles": out}
        with gzip.open(os.path.join(HERE, name + ".json.gz"), "wt") as f:
            json.dump(doc, f, separators=(",", ":"))
        print(name, {tf: len(v) for tf, v in out.items()})


if __name__ == "__main__":
    main(sys.argv[1])
