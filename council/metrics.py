"""Trade metrics, after transaction costs (used by the replay backtest and the forward shadow test).

A trade: {"r": R before costs (engine result), "risk": |entry - stop| in USD/oz, "result": engine code}.
Net R = r - cost / risk, with cost = council.config.ROUND_TRIP_COST (spread 0.35 + slippage 2 x 0.10
+ commission 0.07 = 0.62 USD/oz).
  win rate        share of trades with net R > 0
  profit factor   sum of net wins / |sum of net losses|
  expectancy      mean net R per trade
  max drawdown    largest fall of cumulative net R from a peak (trades in time order)
  false signals   share of trades that hit the full stop loss ("SL") before any target
No figure here is a forecast; every one is a count over the trades given.
"""
import random

from . import config as C

CLOSED = ("SL", "BE", "TP2", "TIME")


def net_r(tr, cost=None):
    cost = C.ROUND_TRIP_COST if cost is None else cost
    return tr["r"] - (cost / tr["risk"] if tr["risk"] else 0.0)


def summary(trades, cost=None):
    rs = [net_r(t, cost) for t in trades]
    n = len(rs)
    if not n:
        return {"n": 0, "win_rate": None, "profit_factor": None, "expectancy_r": None, "total_r": 0.0,
                "max_drawdown_r": 0.0, "false_signal_rate": None}
    gp = sum(x for x in rs if x > 0)
    gl = -sum(x for x in rs if x < 0)
    cum = peak = dd = 0.0
    for x in rs:
        cum += x
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    return {"n": n, "win_rate": round(sum(1 for x in rs if x > 0) / n, 4),
            "profit_factor": round(gp / gl, 3) if gl else None, "expectancy_r": round(sum(rs) / n, 4),
            "total_r": round(sum(rs), 3), "max_drawdown_r": round(dd, 3),
            "false_signal_rate": round(sum(1 for t in trades if t.get("result") == "SL") / n, 4)}


def bootstrap_diff(kept, old, iters=2000, seed=7, cost=None):
    """95% interval of (expectancy of the kept trades - expectancy of all old trades), resampling
    trades with replacement. Deterministic (fixed seed)."""
    a = [net_r(t, cost) for t in kept]
    b = [net_r(t, cost) for t in old]
    if len(a) < 2 or len(b) < 2:
        return None
    rnd = random.Random(seed)
    diffs = []
    for _ in range(iters):
        sa = [a[rnd.randrange(len(a))] for _ in a]
        sb = [b[rnd.randrange(len(b))] for _ in b]
        diffs.append(sum(sa) / len(sa) - sum(sb) / len(sb))
    diffs.sort()
    return {"diff": round(sum(a) / len(a) - sum(b) / len(b), 4), "lo95": round(diffs[int(0.025 * iters)], 4),
            "hi95": round(diffs[int(0.975 * iters) - 1], 4)}
