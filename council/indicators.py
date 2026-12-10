"""Small, pure indicator helpers on closed candles (mappings with t, o, h, l, c).

ATR and ADX reuse engine.py's read-only functions, so the Council measures them as the site does
(engine.atr is a simple average of true range; engine.adx is Wilder's ADX). Nothing in engine.py
is changed or patched.
"""
import math

import engine


def finite(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def r2(v, d=2):
    return round(float(v), d) if finite(v) else None


def closes(p):
    return [c["c"] for c in p]


def sma(values, n):
    out, s = [None] * len(values), 0.0
    for i, x in enumerate(values):
        s += x
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(values, n):
    return engine.ema(list(values), n) if values else []


def atr(p, n=14):
    return engine.atr(list(p), n) if p else []


def adx(p, n=14):
    return engine.adx(list(p), n) if p else []


def pivots(p, width, upto=None):
    """Confirmed swing highs / lows as [(index, price)]. A pivot at i needs `width` closed bars on
    both sides, so the newest possible pivot is width bars old (no look-ahead)."""
    n = len(p) if upto is None else upto
    hs, ls = [], []
    for i in range(width, n - width):
        hi, lo = p[i]["h"], p[i]["l"]
        if all(p[k]["h"] < hi for k in range(i - width, i + width + 1) if k != i):
            hs.append((i, hi))
        if all(p[k]["l"] > lo for k in range(i - width, i + width + 1) if k != i):
            ls.append((i, lo))
    return hs, ls


def nearest_beyond(levels, ref, direction, min_index=0):
    """The nearest level strictly above (direction>0) or below (direction<0) ref."""
    c = [lv for i, lv in levels if i >= min_index and (lv - ref) * direction > 0]
    if not c:
        return None
    return min(c) if direction > 0 else max(c)


def body_share(c):
    rng = c["h"] - c["l"]
    return abs(c["c"] - c["o"]) / rng if rng > 0 else 0.0


def overlap_share(a, b):
    """How much of the smaller bar's range overlaps the other bar (0..1)."""
    lo, hi = max(a["l"], b["l"]), min(a["h"], b["h"])
    small = min(a["h"] - a["l"], b["h"] - b["l"])
    if small <= 0:
        return 1.0 if lo <= hi else 0.0
    return max(0.0, hi - lo) / small


def osc_3_10(values, fast=3, slow=10, signal=16):
    """Raschke 3-10 oscillator (R1): SMA(fast) - SMA(slow), signal line SMA(signal) of it."""
    a, b = sma(values, fast), sma(values, slow)
    line = [None if x is None or y is None else x - y for x, y in zip(a, b)]
    first = next((i for i, x in enumerate(line) if x is not None), None)
    if first is None:
        return line, [None] * len(values)
    sig = [None] * first + sma(line[first:], signal)
    return line, sig


def rr_after_costs(entry, stop, target, cost):
    """Reward:risk after the round-trip cost: (reward - cost) / (risk + cost)."""
    risk, reward = abs(entry - stop), abs(target - entry)
    if risk <= 0:
        return None
    return (reward - cost) / (risk + cost)
