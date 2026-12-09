"""Report numbers for a list of simulated trades (execution.run). Only closed trades enter the ratios;
open and skipped ones are counted and listed by reason."""
from collections import Counter

import numpy as np

from . import config, sessions


def trading_days(m1_t):
    """Distinct gold trading days (17:00 New York boundaries) present in the 1m data."""
    from .data import _trading_day_keys
    if not len(m1_t):
        return 0
    return int(len(np.unique(_trading_day_keys(np.asarray(m1_t)))))


def max_drawdown(r):
    cum = np.cumsum(r)
    peak = np.maximum.accumulate(np.r_[0.0, cum])[1:]
    return float(np.min(np.r_[0.0, cum - peak]))


def longest_losing_streak(r):
    best = cur = 0
    for x in r:
        cur = cur + 1 if x < -config.BE_BAND else 0
        best = max(best, cur)
    return best


def bootstrap_ci(r, n=2000, seed=12345, level=0.95):
    """Percentile bootstrap of the mean (fixed seed: the report reproduces exactly)."""
    r = np.asarray(r, float)
    if len(r) < 2:
        return (None, None)
    rng = np.random.default_rng(seed)
    means = r[rng.integers(0, len(r), size=(n, len(r)))].mean(axis=1)
    a = (1 - level) / 2
    return float(np.quantile(means, a)), float(np.quantile(means, 1 - a))


def summary(trades, days=None):
    closed = [t for t in trades if t["status"] == "closed"]
    closed.sort(key=lambda t: t["t_entry"])
    r = np.array([t["net_r"] for t in closed], float)
    out = {
        "signals": len(trades),
        "closed": len(closed),
        "open": sum(1 for t in trades if t["status"] == "open"),
        "skipped": dict(Counter(t["reason"] for t in trades if t["status"] == "skipped")),
    }
    if not len(r):
        return out
    win, loss = r > config.BE_BAND, r < -config.BE_BAND
    pos, neg = r[r > 0].sum(), -r[r < 0].sum()
    lo, hi = bootstrap_ci(r)
    out.update({
        "win_rate": float(win.mean()), "loss_rate": float(loss.mean()), "be_rate": float(1 - win.mean() - loss.mean()),
        "exit_types": dict(Counter(t["exit_type"] for t in closed)),
        "profit_factor": float(pos / neg) if neg > 0 else None,
        "expectancy_r": float(r.mean()), "ci95_r": [lo, hi],
        "gross_r": float(np.mean([t["gross_r"] for t in closed])),
        "spread_r": float(np.mean([t["spread_r"] for t in closed])),
        "slip_r": float(np.mean([t["slip_r"] for t in closed])),
        "comm_r": float(np.mean([t["comm_r"] for t in closed])),
        "total_r": float(r.sum()), "max_drawdown_r": max_drawdown(r),
        "longest_losing_streak": longest_losing_streak(r),
        "median_risk_usd": float(np.median([t["risk"] for t in closed])),
    })
    if days:
        out["trading_days"] = days
        out["signals_per_day"] = len(trades) / days
        out["closed_per_day"] = len(closed) / days
    return out


def by(trades, key):
    """summary() per group; key(trade) -> group name (closed and open trades; skipped ones excluded)."""
    groups = {}
    for t in trades:
        if t["status"] == "skipped":
            continue
        groups.setdefault(key(t), []).append(t)
    return {g: summary(v) for g, v in sorted(groups.items(), key=lambda kv: str(kv[0]))}


def session_of(trade):
    return sessions.label(trade["t_entry"])[0]
