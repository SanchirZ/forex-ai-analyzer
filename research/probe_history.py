"""
Live check of history.py against the real sources (history-probe workflow): every
symbol and timeframe pages back, seams line up with the live price, no weekend candles.
"""
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history  # noqa: E402
import main  # noqa: E402

D = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: E731
fails = []


def check(name, ok, info=""):
    print(("OK   " if ok else "FAIL ") + name + (" · " + info if info else ""), flush=True)
    if not ok:
        fails.append(name)


def live(symbol):
    return lambda tf: main.get_candles(tf, symbol, main.pages_needed(tf, 1000))


def shape(pts, sec):
    ts = [p["t"] for p in pts]
    inc = all(b > a for a, b in zip(ts, ts[1:]))
    grid = all(t % sec == 0 for t in ts) if sec < 86400 else True
    ohlc = all(p["h"] >= max(p["o"], p["c"]) and p["l"] <= min(p["o"], p["c"]) for p in pts)
    return inc and grid and ohlc


# ---------------------------------------------------------------- price basis: live source / token
for sym in ("xau", "eur"):
    t0 = time.time()
    k = history.basis(sym, live(sym))
    check(f"basis {sym}", 0.97 < k < 1.03, f"{k:.5f} ({time.time() - t0:.1f}s)")

# ---------------------------------------------------------------- every page, end to end
for sym in ("xau", "eur", "btc"):
    reopen = history.TOKEN[sym]["reopen"] if sym != "btc" else None
    for tf in ("1m", "5m", "15m", "30m", "1h", "4h", "1d"):
        sec = history.TF_SEC[tf]
        try:
            try:
                cur = live(sym)(tf)
            except Exception as exc:                 # live source short (XAUS 1m after the weekend open)
                print(f"     live {sym} {tf}: {type(exc).__name__}: {exc}", flush=True)
                cur = [{"t": int(time.time()) // sec * sec, "o": 0, "h": 0, "l": 0, "c": 0}]
            first = cur[-min(1000, len(cur))]["t"]
            time.sleep(1.5)                          # gentle, like a person scrolling
            seen, before, pages = [], first, 0
            for _ in range(3):                       # three pages back, as a user scrolling would
                t0 = time.time()
                res = history.page(sym, tf, before, 1000, live=live(sym))
                pages += 1
                pts = res["points"]
                if not pts:
                    break
                ok = shape(pts, sec) and pts[-1]["t"] < before
                weekend = [p for p in pts if reopen and not history.in_session(p["t"], sec, reopen)]
                check(f"page {sym} {tf} #{pages}", ok and not weekend and len(pts) >= 300,
                      f"{len(pts)} candles {D(pts[0]['t'])} → {D(pts[-1]['t'])}, {res['source']}, "
                      f"done {res['done']}, {time.time() - t0:.1f}s" + (f", {len(weekend)} weekend!" if weekend else ""))
                seen = pts + seen
                if res["done"]:
                    break
                before = res["next_before"]
            # seam with the live candles: the jump between the last history candle and the first live one
            if seen and cur[0]["c"]:
                gap = abs(cur[-min(1000, len(cur))]["o"] - seen[-1]["c"]) / seen[-1]["c"]
                moves = sorted(abs(b["c"] - a["c"]) / a["c"] for a, b in zip(seen[-300:], seen[-299:]))
                typical = moves[len(moves) * 9 // 10] if moves else 0
                check(f"seam {sym} {tf}", gap <= max(3 * typical, 0.001),
                      f"jump {gap:.4%} vs 90th percentile move {typical:.4%}")
        except Exception as exc:
            check(f"page {sym} {tf}", False, f"{type(exc).__name__}: {exc}")

# ---------------------------------------------------------------- the start of the data
for sym in ("xau", "eur", "btc"):
    try:
        before, last, res, n = int(time.time()) // 86400 * 86400, None, None, 0
        for n in range(40):
            res = history.page(sym, "1d", before, 1000, live=live(sym))
            if res["points"]:
                last = res
            if res["done"] or not res["points"]:
                break
            before = res["next_before"]
        pts = last["points"] if last else []
        check(f"start {sym} 1d", bool(pts) and res["done"],
              f"oldest {D(pts[0]['t'])} close {pts[0]['c']}, {n + 1} pages, {last['source'] if last else '-'}")
    except Exception as exc:
        check(f"start {sym} 1d", False, f"{type(exc).__name__}: {exc}")

# where Yahoo meets the proxy: the daily close should not jump
for sym in ("xau", "eur"):
    try:
        k = history.basis(sym, live(sym))
        y = history.yahoo_daily(sym)
        first = history.proxy_first(sym)
        tok = [r for r in history.TOKEN[sym]["rows"]("1d", first + 10 * 86400, 10) if history.in_session(r[0], 86400, 18)]
        jump = abs(tok[0][4] - y[-1][4]) / y[-1][4]
        check(f"yahoo seam {sym}", jump < 0.03, f"proxy from {D(first)}; {len(y)} yahoo daily from {D(y[0][0])}; "
              f"last yahoo {D(y[-1][0])} {y[-1][4] * k:.4f}, first proxy {D(tok[0][0])} {tok[0][4] * k:.4f}, jump {jump:.2%}")
    except Exception as exc:
        check(f"yahoo seam {sym}", False, f"{type(exc).__name__}: {exc}")

# the chart's first load when the live source has too few candles (XAUS 1m right after the weekend open)
class Req:
    headers, client = {}, type("C", (), {"host": "1.1.1.1"})()


for sym in ("xau", "eur"):
    try:
        r = main.candles(Req(), interval="1m", symbol=sym, limit=1000)
        pts = r["points"]
        check(f"first load {sym} 1m", len(pts) >= 50, f"{len(pts)} candles, last {D(pts[-1]['t'])}, source {r.get('source', 'live')}")
    except Exception as exc:
        check(f"first load {sym} 1m", False, f"{type(exc).__name__}: {getattr(exc, 'detail', exc)}")

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK", flush=True)
