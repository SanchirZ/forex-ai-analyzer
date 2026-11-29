"""
Live check of history.py against the real sources (run by the history-probe workflow).
Prints what each source returns so the chart's scroll-back can be trusted.
"""
import lzma
import os
import struct
import sys
import time
from datetime import datetime, timezone

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history  # noqa: E402
import main  # noqa: E402

D = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: E731
NOW = int(time.time())
fails = []


def check(name, ok, info=""):
    print(("OK   " if ok else "FAIL ") + name + (" · " + info if info else ""), flush=True)
    if not ok:
        fails.append(name)


def series_ok(pts, sec):
    ts = [p["t"] for p in pts]
    inc = all(b > a for a, b in zip(ts, ts[1:]))
    grid = all(t % sec == 0 for t in ts) if sec < 86400 else True
    ohlc = sum(1 for p in pts if p["h"] >= max(p["o"], p["c"]) - 1e-9 and p["l"] <= min(p["o"], p["c"]) + 1e-9)
    return inc, grid, ohlc


# ---------------------------------------------------------------- 1. raw Dukascopy files, field order
def raw_file(inst, path):
    for attempt in range(3):
        t0 = time.time()
        try:
            r = requests.get(history.DK_URL.format(inst, path), headers=history.HEADERS, timeout=(10, 40))
            print(f"     {path}: HTTP {r.status_code}, {len(r.content)} bytes, {time.time() - t0:.1f}s", flush=True)
            return r.status_code, r.content
        except Exception as exc:
            print(f"     {path}: {type(exc).__name__} after {time.time() - t0:.1f}s", flush=True)
    return 0, b""


for inst, factor in (("XAUUSD", 1000.0), ("EURUSD", 100000.0)):
    day = NOW - 9 * 86400
    while datetime.fromtimestamp(day, timezone.utc).weekday() >= 5:
        day -= 86400
    for kind, t in (("min", day), ("hour", NOW - 40 * 86400), ("day", NOW - 400 * 86400)):
        start, end, path = history._period(kind, t)
        code, raw = raw_file(inst, path)
        if code != 200 or not raw:
            check(f"dukascopy {inst} {kind} file", False, f"HTTP {code}, {len(raw)} bytes, {path}")
            continue
        data = lzma.decompress(raw)
        recs = list(struct.iter_unpack(">5if", data[:len(data) // 24 * 24]))
        step = {"min": 60, "hour": 3600, "day": 86400}[kind]
        offs_ok = all(r[0] % step == 0 and 0 <= r[0] < end - start for r in recs)
        traded = [r for r in recs if r[5] > 0]
        # field order: offset, open, close, low, high, volume
        oclh = sum(1 for r in traded if r[4] >= max(r[1], r[2]) and r[3] <= min(r[1], r[2]))
        ohlc = sum(1 for r in traded if r[2] >= max(r[1], r[4]) and r[3] <= min(r[1], r[4]))
        last = traded[-1] if traded else None
        check(f"dukascopy {inst} {kind} {path}", offs_ok and traded and oclh == len(traded),
              f"{len(recs)} records, {len(traded)} traded, OCLH-consistent {oclh}, OHLC-consistent {ohlc}, "
              f"last {D(start + last[0]) if last else '-'} close {last[2] / factor if last else '-'}")

# hour by hour on one day: XAUS vs Dukascopy minutes bucketed into hours
try:
    live = {p["t"]: p for p in main.get_xau_candles("1h")}
    day = NOW - 9 * 86400
    while datetime.fromtimestamp(day, timezone.utc).weekday() >= 5:
        day -= 86400
    start, end, path = history._period("min", day)
    rows = history.decode_bi5(raw_file("XAUUSD", path)[1], start, 1000.0)
    for b in history._bucket(rows, 3600)[::3]:
        q = live.get(b[0])
        print(f"     {D(b[0])}  dukascopy o {b[1]:.2f} h {b[2]:.2f} l {b[3]:.2f} c {b[4]:.2f}   "
              f"xaus {'o %.2f h %.2f l %.2f c %.2f' % (q['o'], q['h'], q['l'], q['c']) if q else '-'}", flush=True)
except Exception as exc:
    check("hourly comparison", False, f"{type(exc).__name__}: {exc}")

# ---------------------------------------------------------------- 2. Dukascopy pages per timeframe
for sym in ("xau", "eur"):
    for tf in ("1m", "5m", "15m", "30m", "1h", "4h", "1d"):
        sec = history.TF_SEC[tf]
        before = (NOW - 8 * 86400) // sec * sec
        t0 = time.time()
        try:
            pts, done, nxt = history.dukascopy_page(sym, tf, before, 1000)
        except Exception as exc:
            check(f"dukascopy page {sym} {tf}", False, f"{type(exc).__name__}: {exc}")
            continue
        inc, grid, ohlc = series_ok(pts, sec)
        check(f"dukascopy page {sym} {tf}", len(pts) >= 900 and inc and grid and pts[-1]["t"] < before,
              f"{len(pts)} candles {D(pts[0]['t'])} → {D(pts[-1]['t'])}, close {pts[-1]['c']}, ohlc ok {ohlc}, "
              f"done {done}, {time.time() - t0:.1f}s" if pts else "empty")

# very old: the start of the data
for sym in ("xau", "eur"):
    pts, done, nxt = history.dukascopy_page(sym, "1d", history._ts(2004), 1000)
    check(f"dukascopy start {sym}", done and pts and pts[0]["t"] >= history.DK_FIRST - 86400 * 400,
          f"{len(pts)} daily candles from {D(pts[0]['t']) if pts else '-'}, done {done}")

# ---------------------------------------------------------------- 3. seams with the live sources
def seam(name, live, hist_pts):
    by_t = {p["t"]: p for p in hist_pts}
    diffs = [p["c"] - by_t[p["t"]]["c"] for p in live if p["t"] in by_t]
    if not diffs:
        check(f"seam {name}", False, "no overlapping candles")
        return
    diffs.sort()
    med = diffs[len(diffs) // 2]
    rel = abs(med) / live[-1]["c"]
    check(f"seam {name}", rel < 0.002, f"{len(diffs)} shared candles, median close difference {med:+.5f} ({rel:.4%})")


for tf in ("5m", "1h"):
    try:
        live = main.get_xau_candles(tf)
        pts, _, _ = history.dukascopy_page("xau", tf, live[-1]["t"], 1000)
        seam(f"XAUS vs Dukascopy {tf}", live, pts)
    except Exception as exc:
        check(f"seam xau {tf}", False, f"{type(exc).__name__}: {exc}")
    try:
        live = main.get_eur_candles(tf)
        pts, _, _ = history.dukascopy_page("eur", tf, live[-1]["t"], 1000)
        seam(f"Kraken vs Dukascopy EUR {tf}", live, pts)
    except Exception as exc:
        check(f"seam eur {tf}", False, f"{type(exc).__name__}: {exc}")

# ---------------------------------------------------------------- 4. Coinbase pages
for tf in ("1m", "5m", "15m", "30m", "1h", "4h", "1d"):
    sec = history.TF_SEC[tf]
    for label, before in (("recent", NOW // sec * sec - 1000 * sec), ("2016", history._ts(2016, 6))):
        t0 = time.time()
        try:
            pts, done, nxt = history.coinbase_page("BTC-USD", tf, before, 1000)
        except Exception as exc:
            check(f"coinbase {tf} {label}", False, f"{type(exc).__name__}: {exc}")
            continue
        inc, grid, ohlc = series_ok(pts, sec)
        check(f"coinbase {tf} {label}", len(pts) >= 900 and inc and grid,
              f"{len(pts)} candles {D(pts[0]['t'])} → {D(pts[-1]['t'])}, close {pts[-1]['c']}, ohlc ok {ohlc}, "
              f"done {done}, {time.time() - t0:.1f}s" if pts else "empty")
pts, done, nxt = history.coinbase_page("BTC-USD", "1d", history._ts(2015, 12), 1000)
check("coinbase start", done and pts, f"{len(pts)} daily candles from {D(pts[0]['t']) if pts else '-'}, done {done}")

# ---------------------------------------------------------------- 5. end to end, as the endpoint calls it
for sym in ("xau", "eur", "btc"):
    for tf in ("5m", "1h", "1d"):
        try:
            live = main.get_candles(tf, sym, main.pages_needed(tf, 1000))
            first = live[-min(1000, len(live))]["t"]
            t0 = time.time()
            res = history.page(sym, tf, first, 1000, recent=lambda: main.get_candles(tf, sym, main.pages_needed(tf, 1000)))
            pts = res["points"]
            inc, grid, ohlc = series_ok(pts, history.TF_SEC[tf])
            joined = pts and pts[-1]["t"] < first
            check(f"page {sym} {tf}", len(pts) >= 500 and inc and joined,
                  f"{len(pts)} candles {D(pts[0]['t'])} → {D(pts[-1]['t'])} (live starts {D(first)}), "
                  f"next {D(res['next_before'])}, done {res['done']}, {time.time() - t0:.1f}s" if pts else "empty")
            again = time.time()
            history.page(sym, tf, first, 1000, recent=lambda: [])
            check(f"page cache {sym} {tf}", time.time() - again < 0.05)
        except Exception as exc:
            check(f"page {sym} {tf}", False, f"{type(exc).__name__}: {exc}")

print("\nFAILED:" if fails else "\nALL OK", ", ".join(fails))
