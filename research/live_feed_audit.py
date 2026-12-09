"""Live gold feed audit: what the site's backend serves, next to its sources, poll by poll.

Usage: python research/live_feed_audit.py OUT [minutes=25] [backend=https://forex-ai-analyzer-3.onrender.com]

Every POLL seconds it reads
  backend   /candles?symbol=xau (5m, 15m, 1h, 4h, 1d, limit 300) and /price
  XAUS      the futures chart (1m, 5m) and the spot price the backend uses
  Swissquote XAU/USD bid/ask (spot reference; sampled every 10 s between polls)
  Coinbase  PAXG-USD 1m/5m candles and ticker (the backend's live-tail source)
and records, without storing whole candle series:
  - fetch time and errors per source;
  - newest candle open time and age (now - candle end), gaps, duplicates, invalid OHLC, flat zero-volume
    filler candles, candles newer than the newest futures candle (the PAXG tail);
  - every CLOSED backend candle whose OHLC changed between polls (data repaint), with the size of the change;
  - the backend 5m/15m/1h close vs the Swissquote mid at the same moment (instrument consistency);
  - the /analyze rule (main.analyze_timeframe: EMA20/50, MACD 12/26/9, RSI 14) on the forming candle
    (what the site does) and on the last closed candle, the freshness verdict (main.check_fresh), and
    how often each flips while the candle is still forming.
Writes OUT/live_feed_audit.json. Read-only: it calls only public GET endpoints.
"""
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone

import requests

OUT = sys.argv[1]
MINUTES = float(sys.argv[2]) if len(sys.argv) > 2 else 25
BACKEND = sys.argv[3] if len(sys.argv) > 3 else "https://forex-ai-analyzer-3.onrender.com"
POLL = 30
TFS = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
ANALYZE = ("5m", "15m", "1h")
FEED_SLACK = 900                                   # main.FEED_SLACK["xau"]
UA = {"User-Agent": "forex-ai-analyzer feed audit (research)", "Accept": "application/json"}
SWQ = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD"
XAUS_CHART = "https://xaus.com/api/v1/chart"
XAUS_SPOT = "https://xaus.com/api/v1/spot?compact=1"
CB = "https://api.exchange.coinbase.com/products/PAXG-USD"
os.makedirs(OUT, exist_ok=True)


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def get(url, **kw):
    t0 = time.time()
    try:
        r = requests.get(url, headers=UA, timeout=20, **kw)
        return r.status_code, (r.json() if r.status_code == 200 else None), round(time.time() - t0, 3)
    except Exception as exc:                        # noqa: BLE001 - recorded, never fatal
        return type(exc).__name__, None, round(time.time() - t0, 3)


# ------------------------------------------------------------------ the /analyze rule (main.py, verbatim logic)
def ema(values, period):
    alpha = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(alpha * v + (1 - alpha) * out[-1])
    return out


def rsi(values, period=14):
    ch = [values[i] - values[i - 1] for i in range(1, len(values))]
    g = [max(x, 0) for x in ch]
    lo = [max(-x, 0) for x in ch]
    ag, al = sum(g[:period]) / period, sum(lo[:period]) / period
    for i in range(period, len(ch)):
        ag = (ag * (period - 1) + g[i]) / period
        al = (al * (period - 1) + lo[i]) / period
    if ag == 0 and al == 0:
        return 50.0
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def rule(closes):
    e20, e50 = ema(closes, 20), ema(closes, 50)
    macd = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
    sig = ema(macd, 9)
    r = rsi(closes)
    if e20[-1] > e50[-1] and macd[-1] > sig[-1] and 50 < r < 70:
        s = "BUY"
    elif e20[-1] < e50[-1] and macd[-1] < sig[-1] and 30 < r < 50:
        s = "SELL"
    else:
        s = "WAIT"
    why = []
    if s == "WAIT":
        up = e20[-1] > e50[-1]
        if up and not macd[-1] > sig[-1]:
            why.append("trend up, MACD below signal")
        if not up and not macd[-1] < sig[-1]:
            why.append("trend down, MACD above signal")
        if up and not 50 < r < 70:
            why.append(f"trend up, RSI {r:.1f} outside 50-70")
        if not up and not 30 < r < 50:
            why.append(f"trend down, RSI {r:.1f} outside 30-50")
    return s, {"rsi": round(r, 2), "ema20_gt_ema50": e20[-1] > e50[-1], "macd_gt_signal": macd[-1] > sig[-1],
               "why_wait": why}


# ------------------------------------------------------------------ candle checks
def candle_checks(pts, sec, now):
    ts = [p["t"] for p in pts]
    dup = len(ts) - len(set(ts))
    order = sum(1 for a, b in zip(ts, ts[1:]) if b <= a)
    bad = sum(1 for p in pts if not (p["l"] <= min(p["o"], p["c"]) and p["h"] >= max(p["o"], p["c"]) and p["l"] > 0))
    flat = [p["t"] for p in pts if p["o"] == p["h"] == p["l"] == p["c"] and not p.get("v")]
    gaps = [(a, b) for a, b in zip(ts, ts[1:]) if b - a > sec and sec < 86400]
    last = pts[-1]["t"] if pts else None
    return {"n": len(pts), "dup": dup, "out_of_order": order, "invalid_ohlc": bad,
            "flat_zero_volume": len(flat), "flat_in_last_12": sum(1 for t in flat if t in ts[-12:]),
            "gaps": len(gaps), "max_gap_sec": max((b - a for a, b in gaps), default=0),
            "newest_open": last, "newest_age_sec": None if last is None else int(now - (last + sec))}


def mid_swissquote(js):
    try:
        p = js[0]["spreadProfilePrices"][0]
        return (float(p["bid"]) + float(p["ask"])) / 2, float(p["ask"]) - float(p["bid"]), int(js[0].get("ts", 0)) // 1000
    except Exception:                               # noqa: BLE001
        return None, None, None


# ------------------------------------------------------------------ main loop
end = time.time() + MINUTES * 60
polls, swq_samples = [], []                         # (t, mid, spread, quote_ts)
prev = {tf: {} for tf in TFS}
repaint = {tf: [] for tf in TFS}
flips = {tf: {"forming": [], "closed": []} for tf in ANALYZE}
last_sig = {tf: {"forming": None, "closed": None, "candle": None} for tf in ANALYZE}
errors = {}
next_poll = time.time()
while time.time() < end:
    if time.time() < next_poll:                     # between polls: Swissquote every 10 s
        st, js, lat = get(SWQ)
        if st == 200:
            m, sp, qts = mid_swissquote(js)
            if m:
                swq_samples.append((time.time(), m, sp, qts))
        time.sleep(min(10, max(0, next_poll - time.time())))
        continue
    next_poll += POLL
    now = time.time()
    rec = {"t": int(now), "utc": iso(now), "src": {}, "tf": {}}
    st, js, lat = get(SWQ)
    m, sp, qts = mid_swissquote(js) if st == 200 else (None, None, None)
    if m:
        swq_samples.append((now, m, sp, qts))
    rec["src"]["swissquote"] = {"status": st, "lat": lat, "mid": m, "spread": sp,
                                "quote_age_sec": None if not qts else int(now - qts)}
    st, js, lat = get(XAUS_SPOT)
    rec["src"]["xaus_spot"] = {"status": st, "lat": lat,
                               "spot": (js or {}).get("spot_usd_oz") if isinstance(js, dict) else None}
    fut_newest = {}
    for iv in ("1m", "5m"):
        st, js, lat = get(XAUS_CHART, params={"symbol": "xau", "range": "1d", "interval": iv})
        pts = (js or {}).get("points") or [] if isinstance(js, dict) else []
        newest = max((int(p["t"]) for p in pts), default=None)
        fut_newest[iv] = newest
        rec["src"][f"xaus_fut_{iv}"] = {"status": st, "lat": lat, "n": len(pts), "newest_open": newest,
                                        "delay_sec": None if newest is None else int(now - newest),
                                        "last_close": float(pts[-1]["c"]) if pts else None}
    st, js, lat = get(f"{CB}/ticker")
    rec["src"]["paxg_ticker"] = {"status": st, "lat": lat, "price": float(js["price"]) if isinstance(js, dict) and js.get("price") else None,
                                 "trade_age_sec": None}
    if isinstance(js, dict) and js.get("time"):
        try:
            rec["src"]["paxg_ticker"]["trade_age_sec"] = int(now - datetime.fromisoformat(js["time"].replace("Z", "+00:00")).timestamp())
        except ValueError:
            pass
    for gran in (60, 300):
        st, js, lat = get(f"{CB}/candles", params={"granularity": gran})
        rows = js if isinstance(js, list) else []
        ts = sorted(int(r[0]) for r in rows)
        recent = [t for t in ts if t >= now - 3600]
        rec["src"][f"paxg_{gran // 60}m"] = {"status": st, "lat": lat, "newest_open": ts[-1] if ts else None,
                                             "candles_last_hour": len(recent),
                                             "expected_last_hour": 3600 // gran}
    st, js, lat = get(f"{BACKEND}/price", params={"symbol": "xau"})
    rec["src"]["backend_price"] = {"status": st, "lat": lat, **({k: js.get(k) for k in ("price", "age_sec", "stale", "market_open")} if isinstance(js, dict) else {})}
    for tf, sec in TFS.items():
        st, js, lat = get(f"{BACKEND}/candles", params={"symbol": "xau", "interval": tf, "limit": 300})
        if st != 200 or not isinstance(js, dict):
            rec["tf"][tf] = {"status": st, "lat": lat}
            errors.setdefault(f"backend_{tf}", []).append(str(st))
            continue
        pts = [{"t": int(p["t"]), "o": float(p["o"]), "h": float(p["h"]), "l": float(p["l"]), "c": float(p["c"]),
                "v": float(p.get("v") or 0)} for p in js.get("points", [])]
        info = candle_checks(pts, sec, now)
        info.update(status=st, lat=lat, source=js.get("source"))
        fut = fut_newest.get("5m") if tf != "1d" else None
        if fut is not None and pts:
            info["newer_than_futures"] = sum(1 for p in pts if p["t"] > fut)    # the PAXG live tail
        # data repaint: closed candles that changed since the last poll
        cur = {p["t"]: (p["o"], p["h"], p["l"], p["c"]) for p in pts}
        changed = []
        for t, v in cur.items():
            if t + sec <= now - 60 and t in prev[tf] and prev[tf][t] != v:
                changed.append(max(abs(a - b) for a, b in zip(v, prev[tf][t])))
        if changed:
            repaint[tf].append({"t": int(now), "candles": len(changed), "max_change": round(max(changed), 2)})
        info["closed_changed"] = len(changed)
        prev[tf] = cur
        if m and pts:
            info["forming_close_minus_spot"] = round(pts[-1]["c"] - m, 2)
        if tf in ANALYZE and len(pts) >= 60:
            closes = [p["c"] for p in pts]
            s_form, d_form = rule(closes)
            closed = [p for p in pts if p["t"] + sec <= now]
            s_closed, d_closed = rule([p["c"] for p in closed]) if len(closed) >= 60 else (None, {})
            age = info["newest_age_sec"]
            info["analyze"] = {"forming": s_form, "closed": s_closed, "detail": d_form,
                               "fresh": len(pts) >= 100 and age is not None and age <= sec + FEED_SLACK}
            ls = last_sig[tf]
            if ls["candle"] == pts[-1]["t"] and ls["forming"] is not None and ls["forming"] != s_form:
                flips[tf]["forming"].append({"t": int(now), "candle": pts[-1]["t"], "from": ls["forming"], "to": s_form})
            if ls["closed"] is not None and s_closed is not None and ls["closed"] != s_closed:
                flips[tf]["closed"].append({"t": int(now), "from": ls["closed"], "to": s_closed})
            ls.update(forming=s_form, closed=s_closed, candle=pts[-1]["t"])
        rec["tf"][tf] = info
    polls.append(rec)
    print(rec["utc"], {tf: (rec["tf"][tf].get("newest_age_sec"), rec["tf"][tf].get("analyze", {}).get("forming"))
                       for tf in ANALYZE if tf in rec["tf"]}, flush=True)


# ------------------------------------------------------------------ backend candles vs Swissquote at candle closes
def nearest_mid(t):
    best = min(swq_samples, key=lambda s: abs(s[0] - t), default=None)
    return (best[1], abs(best[0] - t)) if best else (None, None)


closes_vs_spot = {}
for tf in ("5m", "15m"):
    sec = TFS[tf]
    diffs = []
    for t, v in prev[tf].items():
        if t + sec <= time.time() - 60:
            mid, dt = nearest_mid(t + sec)
            if mid is not None and dt <= 15:
                diffs.append(v[3] - mid)
    closes_vs_spot[tf] = {"n": len(diffs), "median": round(statistics.median(diffs), 2) if diffs else None,
                          "mean_abs": round(statistics.mean(abs(d) for d in diffs), 2) if diffs else None,
                          "max_abs": round(max(abs(d) for d in diffs), 2) if diffs else None}


def series(key_fn):
    return [key_fn(p) for p in polls if key_fn(p) is not None]


def stats(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    if not xs:
        return None
    xs = sorted(xs)
    return {"n": len(xs), "min": xs[0], "median": xs[len(xs) // 2], "p90": xs[int(len(xs) * .9) - 1 if len(xs) > 1 else 0], "max": xs[-1]}


summary = {
    "window_utc": [polls[0]["utc"], polls[-1]["utc"]] if polls else None,
    "polls": len(polls), "poll_sec": POLL, "swissquote_samples": len(swq_samples),
    "futures_delay_sec_1m": stats(series(lambda p: p["src"]["xaus_fut_1m"]["delay_sec"])),
    "futures_delay_sec_5m": stats(series(lambda p: p["src"]["xaus_fut_5m"]["delay_sec"])),
    "paxg_1m_candles_last_hour": stats(series(lambda p: p["src"]["paxg_1m"]["candles_last_hour"])),
    "paxg_5m_candles_last_hour": stats(series(lambda p: p["src"]["paxg_5m"]["candles_last_hour"])),
    "paxg_trade_age_sec": stats(series(lambda p: p["src"]["paxg_ticker"]["trade_age_sec"])),
    "swissquote_quote_age_sec": stats(series(lambda p: p["src"]["swissquote"]["quote_age_sec"])),
    "swissquote_spread": stats(series(lambda p: p["src"]["swissquote"]["spread"])),
    "backend_price_age_sec": stats(series(lambda p: p["src"]["backend_price"].get("age_sec"))),
    "tf": {},
    "closed_candle_repaints": repaint,
    "analyze_flips": flips,
    "backend_closes_vs_swissquote_mid": closes_vs_spot,
    "errors": {k: len(v) for k, v in errors.items()},
}
for tf in TFS:
    summary["tf"][tf] = {
        "newest_age_sec": stats(series(lambda p, tf=tf: p["tf"].get(tf, {}).get("newest_age_sec"))),
        "flat_zero_volume_in_last_12": stats(series(lambda p, tf=tf: p["tf"].get(tf, {}).get("flat_in_last_12"))),
        "newer_than_futures": stats(series(lambda p, tf=tf: p["tf"].get(tf, {}).get("newer_than_futures"))),
        "forming_close_minus_spot": stats(series(lambda p, tf=tf: p["tf"].get(tf, {}).get("forming_close_minus_spot"))),
        "dup_max": max(series(lambda p, tf=tf: p["tf"].get(tf, {}).get("dup")) or [0]),
        "invalid_ohlc_max": max(series(lambda p, tf=tf: p["tf"].get(tf, {}).get("invalid_ohlc")) or [0]),
        "gaps_max": max(series(lambda p, tf=tf: p["tf"].get(tf, {}).get("gaps")) or [0]),
        "sources": sorted({str(p["tf"].get(tf, {}).get("source")) for p in polls}),
    }
    if tf in ANALYZE:
        fr = series(lambda p, tf=tf: p["tf"].get(tf, {}).get("analyze", {}).get("fresh"))
        sg = series(lambda p, tf=tf: p["tf"].get(tf, {}).get("analyze", {}).get("forming"))
        summary["tf"][tf]["fresh_share"] = round(sum(1 for x in fr if x) / len(fr), 3) if fr else None
        summary["tf"][tf]["signals_forming"] = {s: sg.count(s) for s in set(sg)}
with open(os.path.join(OUT, "live_feed_audit.json"), "w") as f:
    json.dump({"summary": summary, "polls": polls}, f, indent=1)
print(json.dumps(summary, indent=1)[:6000])
