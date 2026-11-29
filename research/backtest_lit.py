"""
Backtest of the LIT signal with extra filters (run: python research/backtest_lit.py <bt-data dir>).
Result (Nov 2026) that chose the live rule "no chasing" (confirmation close within 1.25 ATR of EMA20),
all sets together (BTC 5m/15m/1h, PAXG 1h, XAU 5m/1h), first 60% in-sample / last 40% out-of-sample:
  before  IS n219 losing 48%  +6.7R +0.030R/trade | OOS n138 losing 50%  -1.7R -0.012R/trade
  after   IS n125 losing 40% +28.2R +0.225R/trade | OOS n 82 losing 45%  +9.0R +0.110R/trade
1.0 and 1.5 ATR gave much the same; a chart-trend filter (EMA20 vs EMA50) made it worse.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import backtest_filters as B
import engine as E

B.FILTERS["local"] = lambda X, i, d: (X.e20[i] - X.e50[i]) * d > 0


def lit(X, filters=(), chase=None):
    ev, _ = E.lit_signals(X.p, X.tf, E.build_htf(X.H1raw), True, H4=E.build_htf(X.H4raw, 14400), chase=chase)
    return [{"t": X.p[e["i"]]["t"], "i": e["i"], "dir": e["dir"], "entry": e["entry"], "sl": e["sl"],
             "result": e["result"], "r": e["r"]}
            for e in ev if all(B.FILTERS[f](X, e["i"], e["dir"]) for f in filters)]


if __name__ == "__main__":
    sets = [("btc", "5m"), ("btc", "15m"), ("btc", "1h"), ("paxg", "5m"), ("paxg", "15m"), ("paxg", "1h"), ("xau", "5m"), ("xau", "1h")]
    variants = [("before", (), None), ("chart trend", ("local",), None), ("no chase 1.0", (), 1.0),
                ("no chase 1.25 (live)", (), E.CHASE_ATR), ("no chase 1.5", (), 1.5)]
    for sym, tf in sets:
        p = B.load(f"{sym}_{tf}"); h1 = B.load(f"{sym}_1h")
        if not p or not h1:
            continue
        h4 = B.load(f"{sym}_4h") or B.aggregate(h1, 14400)
        X = B.Ctx(p, tf, h1[:-1], h4[:-1]); X.H1raw, X.H4raw = h1[:-1], h4[:-1]
        cut = p[int(len(p) * 0.6)]["t"]
        print(f"{sym} {tf} ({len(p)} candles)")
        for name, f, ch in variants:
            tr = lit(X, f, ch)
            a = B.metrics([t for t in tr if t["t"] < cut], B.COST[sym]); b = B.metrics([t for t in tr if t["t"] >= cut], B.COST[sym])
            print(f"   {name:22} IS n{a['n']:4} win {a['win']:3.0f}% {a['R']:+6.1f}R | OOS n{b['n']:4} win {b['win']:3.0f}% {b['R']:+6.1f}R")
