"""
XAUUSD backtest with trading costs, on the bt-data history (research/fetch_long.py).
Run: python research/backtest_costs.py <dir with xau_5m/15m/1h/4h.json.gz>

1. The live Premium signals: engine.all_signals("xau", ...) on the whole history, exactly as the
   site runs it. Each trade's R (engine.outcome_r, before costs) minus cost / risk.
2. The /analyze rule (EMA20>EMA50, MACD>signal, 50<RSI<70 or the mirror, 2 of 5m/15m/1h): it has no
   stop or target, so it is checked only as a direction: price change N 5m candles after each new
   BUY/SELL, minus the costs. Closed candles only.

Costs per trade (round trip, USD per ounce), set below and printed with the results:
  spread (engine.COST), slippage on entry and on exit, commission.
Data: XAU from XAUS (COMEX futures, shifted to spot), PAXG where XAUS has no history
(see history.py), so not a broker's spot feed. First 60% of each set's time in-sample, last 40% out-of-sample.
"""
import bisect
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import engine as E  # noqa: E402

E.LIVE_FAST = True              # study the ⚡ fast signals too (they are off live)

DATA = sys.argv[1] if len(sys.argv) > 1 else "bt-data"
SPREAD = E.COST["xau"]          # 0.35
SLIP = 0.10                     # per side (entry and exit)
COMMISSION = 0.07               # $7 per 100 oz lot, round trip
COSTS = {"no costs": 0.0, "spread only": SPREAD, "spread+slippage+commission": SPREAD + 2 * SLIP + COMMISSION}
FWD = (3, 12)                   # 5m candles after the signal: 15 min, 1 hour


def load(tf):
    rows = json.load(gzip.open(os.path.join(DATA, f"xau_{tf}.json.gz"), "rt"))
    sec = E.TF_SEC[tf]
    pts = [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]), "v": float(r[5] or 0)}
           for r in rows if int(r[0]) % sec == 0]          # drop the last, still forming candle
    return pts


def daily(h1):
    b = {}
    for p in h1:
        b.setdefault(p["t"] // 86400 * 86400, []).append(p)
    return [{"t": t, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"],
             "v": sum(x["v"] for x in g)} for t, g in sorted(b.items())][:-1]


def summary(rs):
    n = len(rs)
    if not n:
        return "n    0"
    wins = sum(1 for x in rs if x > 0)
    gp, gl = sum(x for x in rs if x > 0), -sum(x for x in rs if x < 0)
    cum = peak = dd = 0.0
    for x in rs:
        cum += x
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    pf = gp / gl if gl else float("inf")
    return f"n {n:4}  win {wins / n * 100:4.1f}%  total {sum(rs):+8.2f}  avg {sum(rs) / n:+.3f}  PF {pf:4.2f}  maxDD {dd:+7.2f}"


def premium(data):
    sigs = [s for s in E.all_signals("xau", data) if s["r"] is not None or s["result"] in ("SL", "BE", "TP2")]
    print(f"\n1) Live Premium signals (engine.all_signals), closed trades {len(sigs)}")
    for kind in sorted({s["kind"] + " " + s["tf"] for s in sigs}) + ["ALL"]:
        group = [s for s in sigs if kind == "ALL" or s["kind"] + " " + s["tf"] == kind]
        start, end = min(s["t"] for s in group), max(s["t"] for s in group)
        cut = start + (end - start) * 0.6          # per set: 5m history is shorter than 1h
        if kind == "ALL":                          # each signal in its own set's part
            cuts = {}
            for s in sigs:
                cuts.setdefault(s["kind"] + s["tf"], []).append(s["t"])
            cuts = {k: min(v) + (max(v) - min(v)) * 0.6 for k, v in cuts.items()}
        for name, cost in COSTS.items():
            is_ = (lambda s: s["t"] < cuts[s["kind"] + s["tf"]]) if kind == "ALL" else (lambda s: s["t"] < cut)
            for part, sel in (("IS ", is_), ("OOS", lambda s: not is_(s))):
                rs = []
                for s in group:
                    if not sel(s):
                        continue
                    r = E.outcome_r(s["result"]) if s["r"] is None else s["r"]
                    risk = abs(s["entry"] - s["sl"]) or 1
                    rs.append(r - cost / risk)
                print(f"   {kind:12} {name:27} {part}  {summary(rs)}  (R)")


def analyze_rule(p5, p15, p1h):
    def sides(p):
        cl = [c["c"] for c in p]
        e20, e50 = E.ema(cl, 20), E.ema(cl, 50)
        m = [a - b for a, b in zip(E.ema(cl, 12), E.ema(cl, 26))]
        sg, r = E.ema(m, 9), E.rsi(cl)
        out = []
        for i in range(len(p)):
            s = 0
            if i >= 99 and r[i] is not None:
                if e20[i] > e50[i] and m[i] > sg[i] and 50 < r[i] < 70:
                    s = 1
                elif e20[i] < e50[i] and m[i] < sg[i] and 30 < r[i] < 50:
                    s = -1
            out.append(s)
        return out
    s5, s15, s1 = sides(p5), sides(p15), sides(p1h)
    t15, t1 = [c["t"] for c in p15], [c["t"] for c in p1h]

    def closed_at(ts, ss, sec, t):      # the newest candle closed by time t
        k = bisect.bisect_right(ts, t - sec) - 1
        return ss[k] if k >= 0 and t - ts[k] < 2 * sec + 3 * 86400 else 0
    events, prev = [], 0
    for i, c in enumerate(p5[:-max(FWD)]):
        t = c["t"] + 300
        votes = [s5[i], closed_at(t15, s15, 900, t), closed_at(t1, s1, 3600, t)]
        d = 1 if votes.count(1) >= 2 else -1 if votes.count(-1) >= 2 else 0
        if d and d != prev:
            ok = all(p5[i + k]["t"] - c["t"] == 300 * k for k in FWD)   # no weekend/break inside the window
            if ok:
                events.append((c["t"], d, c["c"], {k: p5[i + k]["c"] for k in FWD}))
        prev = d
    start, end = events[0][0], events[-1][0]
    cut = start + (end - start) * 0.6
    print(f"\n2) /analyze rule (2 of 5m/15m/1h), new BUY/SELL on 5m: {len(events)} (USD per ounce)")
    for k in FWD:
        for name, cost in COSTS.items():
            for part, sel in (("IS ", lambda e: e[0] < cut), ("OOS", lambda e: e[0] >= cut)):
                rs = [d * (fw[k] - px) - cost for t, d, px, fw in events if sel((t,))]
                print(f"   +{k * 5:3} min {name:27} {part}  {summary(rs)}")


if __name__ == "__main__":
    p5, p15, p1h, p4h = load("5m"), load("15m"), load("1h"), load("4h")
    import datetime as dt
    f = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")  # noqa: E731
    for tf, p in (("5m", p5), ("15m", p15), ("1h", p1h), ("4h", p4h)):
        print(f"xau {tf}: {len(p)} candles {f(p[0]['t'])} -> {f(p[-1]['t'])}")
    print("costs per round trip (USD/oz):", {k: round(v, 2) for k, v in COSTS.items()},
          f"= spread {SPREAD} + slippage 2x{SLIP} + commission {COMMISSION}")
    premium({"5m": p5, "15m": p15, "1h": p1h, "4h": p4h, "1d": daily(p1h)})
    analyze_rule(p5, p15, p1h)
