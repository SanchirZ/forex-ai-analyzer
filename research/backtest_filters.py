"""
Backtest of the trend signal with extra filters (run: python research/backtest_filters.py <bt-data dir>).
Data: the bt-data branch, made by .github/workflows/research.yml.
Each data set is split by time: first 60% in-sample, last 40% out-of-sample.
Result (Nov 2026) that chose the live rules (H4 trend agrees + entry within 1.25 ATR of EMA20):
  BTC 5m+15m+1h  losing 46.9% -> 42.4%, +31.4R -> +54.0R, per trade +0.022R -> +0.115R
  XAU 1h         losing 50.6% -> 37.0%,  +7.9R ->  +8.7R, per trade +0.095R -> +0.324R
"""
"""Backtest harness: trend signals + optional filters, IS/OOS split, metrics."""
import json, math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import engine as E

DATA = sys.argv[1] if len(sys.argv) > 1 else "bt-data"
COST = {"btc": 25.0, "xau": 0.35, "paxg": 0.6}
TF_SEC = E.TF_SEC

def load(name):
    p = os.path.join(DATA, name + ".json")
    if not os.path.exists(p): return None
    pts = json.load(open(p))
    return [{"t": int(x["t"]), "o": float(x["o"]), "h": float(x["h"]), "l": float(x["l"]), "c": float(x["c"]), "v": float(x.get("v") or 0)} for x in pts]

def trend_dirs(h):
    """EMA20/50 direction of closed higher-timeframe candles, as (times, dirs)."""
    if not h or len(h) < 60: return None
    cl = [c["c"] for c in h]; a, b = E.ema(cl, 20), E.ema(cl, 50)
    return {"t": [c["t"] for c in h], "dir": [0 if i < 50 else (1 if a[i] > b[i] else -1) for i in range(len(h))]}

def dir_at(t, H, span):
    if not H: return 0
    import bisect
    # last candle with t_k + span <= t
    k = bisect.bisect_right(H["t"], t - span) - 1
    return 0 if k < 0 else H["dir"][k]

class Ctx:
    def __init__(self, p, tf, h1, h4):
        self.p, self.tf = p, tf
        cl = [c["c"] for c in p]
        self.cl = cl
        self.e20, self.e50, self.e200 = E.ema(cl, 20), E.ema(cl, 50), E.ema(cl, 200)
        e26 = E.ema(cl, 26)
        self.m = [x - y for x, y in zip(E.ema(cl, 12), e26)]
        self.sg = E.ema(self.m, 9)
        self.r = E.rsi(cl)
        self.at = E.atr(p)
        self.at100 = E.atr(p, 100)
        self.adx = E.adx(p)
        vol = [c["v"] for c in p]
        self.vma = [None] * len(p)
        s = 0
        for i, v in enumerate(vol):
            s += v
            if i >= 20: s -= vol[i - 20]
            if i >= 19: self.vma[i] = s / 20
        self.H1, self.H4 = trend_dirs(h1), trend_dirs(h4)
        self.sec = TF_SEC[tf]

def hour(t): return int(t // 3600) % 24

FILTERS = {
    "adx20":   lambda X, i, d: X.adx[i] is not None and X.adx[i] >= 20,
    "adx25":   lambda X, i, d: X.adx[i] is not None and X.adx[i] >= 25,
    "h4":      lambda X, i, d: dir_at(X.p[i]["t"] + X.sec, X.H4, 14400) in (0, d),
    "h4strict":lambda X, i, d: dir_at(X.p[i]["t"] + X.sec, X.H4, 14400) == d,
    "h1strict":lambda X, i, d: dir_at(X.p[i]["t"] + X.sec, X.H1, 3600) == d,
    "session": lambda X, i, d: 7 <= hour(X.p[i]["t"]) < 20,
    "vol":     lambda X, i, d: X.vma[i] is not None and X.p[i]["v"] >= X.vma[i],
    "nochase1":lambda X, i, d: abs(X.cl[i] - X.e20[i]) <= 1.0 * X.at[i],
    "nochase15":lambda X, i, d: abs(X.cl[i] - X.e20[i]) <= 1.5 * X.at[i],
    "rsiband": lambda X, i, d: (X.r[i] < 65) if d > 0 else (X.r[i] > 35),
    "body":    lambda X, i, d: (X.p[i]["c"] - X.p[i]["o"]) * d > 0,
    "slope":   lambda X, i, d: (X.e50[i] - X.e50[i - 5]) * d > 0,
    "ema200":  lambda X, i, d: (X.cl[i] - X.e200[i]) * d > 0,
    "calmvol": lambda X, i, d: X.at100[i] is not None and X.at[i] <= 1.8 * X.at100[i],
    "macd0":   lambda X, i, d: X.m[i] * d > 0,
}

def trend_trades(X, filters=(), h1filter=True):
    p, n = X.p, len(X.p)
    out = []; prev = None
    for i in range(50, n - 1):
        r = X.r[i]
        if r is None or X.at[i] is None:
            prev = None; continue
        side = None
        if X.e20[i] > X.e50[i] and X.m[i] > X.sg[i] and 50 < r < 75: side = 1
        elif X.e20[i] < X.e50[i] and X.m[i] < X.sg[i] and 25 < r < 50: side = -1
        rising = side is not None and side != prev
        prev = side
        if not rising: continue
        d = side
        if h1filter and X.tf in E.HTF_TFS:
            hd = dir_at(p[i]["t"] + X.sec, X.H1, 3600)
            if hd != 0 and hd != d: continue
        if any(not FILTERS[f](X, i, d) for f in filters): continue
        entry = p[i]["c"]; sl = E.structure_stop(p, i, d, X.at[i]); risk = abs(entry - sl)
        tps = [entry + d * risk * k for k in (1, 2, 3)]
        mt = E.manage_trade(p, i, d, entry, sl, tps)
        out.append({"t": p[i]["t"], "i": i, "dir": d, "entry": entry, "sl": sl, "result": mt["result"], "r": mt["r"]})
    return out

def lit_trades(X, filters=(), h1=True):
    ev, _ = E.lit_signals(X.p, X.tf, E.build_htf(X.H1raw) if h1 and X.H1raw else None, True)
    out = []
    for e in ev:
        if any(not FILTERS[f](X, e["i"], e["dir"]) for f in filters): continue
        out.append({"t": X.p[e["i"]]["t"], "i": e["i"], "dir": e["dir"], "entry": e["entry"], "sl": e["sl"], "result": e["result"], "r": e["r"]})
    return out

def metrics(tr, cost):
    done = [t for t in tr if t["r"] is not None]
    n = len(done)
    if not n: return {"n": 0, "win": 0, "sl": 0, "R": 0.0, "avg": 0.0, "pf": 0.0, "dd": 0.0}
    rs = []
    for t in done:
        risk = abs(t["entry"] - t["sl"]) or 1
        rs.append(t["r"] - cost / risk)
    wins = sum(1 for x in rs if x > 0); sls = sum(1 for t in done if t["result"] == "SL")
    gp = sum(x for x in rs if x > 0); gl = -sum(x for x in rs if x < 0)
    cum = peak = dd = 0
    for x in rs:
        cum += x; peak = max(peak, cum); dd = min(dd, cum - peak)
    return {"n": n, "win": wins / n * 100, "sl": sls / n * 100, "R": sum(rs), "avg": sum(rs) / n, "pf": gp / gl if gl else 99, "dd": dd}

FILTERS.update({
    "nochase075": lambda X, i, d: abs(X.cl[i] - X.e20[i]) <= 0.75 * X.at[i],
    "nochase125": lambda X, i, d: abs(X.cl[i] - X.e20[i]) <= 1.25 * X.at[i],
})

def trend_pullback(X, k=1.25, wait=8, h4=True, confirm=False):
    """Like trend_trades, but an over-extended signal waits up to `wait` candles for price to come
    back within k ATR of EMA20 (trend still intact) instead of entering at once or being skipped."""
    p, n = X.p, len(X.p)
    out = []; prev = None; pend = None
    def htf_ok(i, d):
        if X.tf in E.HTF_TFS:
            hd = dir_at(p[i]["t"] + X.sec, X.H1, 3600)
            if hd != 0 and hd != d: return False
        if h4:
            h = dir_at(p[i]["t"] + X.sec, X.H4, 14400)
            if h != 0 and h != d: return False
        return True
    def enter(i, d):
        entry = p[i]["c"]; sl = E.structure_stop(p, i, d, X.at[i]); risk = abs(entry - sl)
        tps = [entry + d * risk * kk for kk in (1, 2, 3)]
        mt = E.manage_trade(p, i, d, entry, sl, tps)
        out.append({"t": p[i]["t"], "i": i, "dir": d, "entry": entry, "sl": sl, "result": mt["result"], "r": mt["r"]})
    for i in range(50, n - 1):
        r = X.r[i]
        if r is None or X.at[i] is None:
            prev = None; continue
        side = None
        if X.e20[i] > X.e50[i] and X.m[i] > X.sg[i] and 50 < r < 75: side = 1
        elif X.e20[i] < X.e50[i] and X.m[i] < X.sg[i] and 25 < r < 50: side = -1
        rising = side is not None and side != prev
        prev = side
        if pend:
            d, since = pend
            trend_ok = (X.e20[i] > X.e50[i]) if d > 0 else (X.e20[i] < X.e50[i])
            if not trend_ok or i - since > wait:
                pend = None
            elif abs(X.cl[i] - X.e20[i]) <= k * X.at[i] and htf_ok(i, d) and (not confirm or (p[i]["c"] - p[i]["o"]) * d > 0):
                pend = None; enter(i, d); continue
        if not rising: continue
        d = side
        if not htf_ok(i, d): continue
        if abs(X.cl[i] - X.e20[i]) <= k * X.at[i] and (not confirm or (p[i]["c"] - p[i]["o"]) * d > 0):
            pend = None; enter(i, d)
        else:
            pend = (d, i)
    return out


def aggregate(points, seconds):
    b = {}
    for p in points: b.setdefault(int(p["t"]) // seconds * seconds, []).append(p)
    return [{"t": t, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"], "v": sum(x["v"] for x in g)} for t, g in sorted(b.items())]


if __name__ == "__main__":
    sets = [("btc", "5m"), ("btc", "15m"), ("btc", "1h"), ("paxg", "5m"), ("paxg", "15m"), ("paxg", "1h"), ("xau", "1h")]
    variants = [("current", ()), ("h4", ("h4",)), ("nochase125+h4 (live)", ("nochase125", "h4"))]
    for sym, tf in sets:
        p = load(f"{sym}_{tf}"); h1 = load(f"{sym}_1h")
        if not p or not h1:
            continue
        h4 = load(f"{sym}_4h") or aggregate(h1, 14400)
        X = Ctx(p, tf, h1[:-1], h4[:-1]); X.H1raw = h1[:-1]
        cut = p[int(len(p) * 0.6)]["t"]
        print(f"{sym} {tf} ({len(p)} candles)")
        for name, f in variants:
            tr = trend_trades(X, f)
            a = metrics([t for t in tr if t["t"] < cut], COST[sym]); b = metrics([t for t in tr if t["t"] >= cut], COST[sym])
            print(f"   {name:22} IS n{a['n']:4} win {a['win']:3.0f}% {a['R']:+6.1f}R | OOS n{b['n']:4} win {b['win']:3.0f}% {b['R']:+6.1f}R")
