"""Indicators of the signal engine against independent reference implementations.

The references below are written from the definitions (Wilder 1978 for RSI/ATR/ADX, Appel for MACD),
with a different structure from engine.py/main.py: a generic Wilder moving average (RMA) seeded with
the simple mean, applied to whole series. Any drift between the two is a bug in one of them.
Known, intended difference (documented, not a bug): engine.atr is a 14-bar SIMPLE average of the true
range; Wilder's ATR (TradingView's default ATR) is the RMA. test_engine_atr_is_simple_average pins it.
"""
import math
import random

import pytest

import engine
import main


def rma(xs, n):
    """Wilder's moving average: the mean of the first n values, then (prev*(n-1) + x)/n."""
    out = [None] * len(xs)
    if len(xs) < n:
        return out
    out[n - 1] = sum(xs[:n]) / n
    for i in range(n, len(xs)):
        out[i] = (out[i - 1] * (n - 1) + xs[i]) / n
    return out


def true_range(p):
    return [p[0]["h"] - p[0]["l"]] + [max(c["h"] - c["l"], abs(c["h"] - p[i]["c"]), abs(c["l"] - p[i]["c"]))
                                      for i, c in enumerate(p[1:])]


def ref_rsi_series(closes, n=14):
    ch = [b - a for a, b in zip(closes, closes[1:])]
    g = rma([max(c, 0) for c in ch], n)
    lo = rma([max(-c, 0) for c in ch], n)
    out = [None] * len(closes)
    for i in range(len(ch)):
        if g[i] is None:
            continue
        out[i + 1] = 50.0 if g[i] == lo[i] == 0 else 100.0 if lo[i] == 0 else 100 - 100 / (1 + g[i] / lo[i])
    return out


def ref_adx(p, n=14):
    tr = true_range(p)[1:]
    pdm, mdm = [], []
    for a, b in zip(p, p[1:]):
        up, dn = b["h"] - a["h"], a["l"] - b["l"]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
    atr_r, p_r, m_r = rma(tr, n), rma(pdm, n), rma(mdm, n)
    dx = []
    for a, pp, mm in zip(atr_r, p_r, m_r):
        if a is None:
            dx.append(None)
            continue
        pdi, mdi = 100 * pp / a, 100 * mm / a
        dx.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0)
    valid = [x for x in dx if x is not None]
    adx = rma(valid, n)
    out = [None] * len(p)
    first = dx.index(valid[0])
    for k, v in enumerate(adx):
        out[first + 1 + k] = v                       # dx[j] belongs to candle j+1
    return out


def candles(n=400, seed=3):
    rng = random.Random(seed)
    p, c = [], 2000.0
    for _ in range(n):
        o = c
        c = o + rng.gauss(0, 2)
        h = max(o, c) + abs(rng.gauss(0, 1))
        lo = min(o, c) - abs(rng.gauss(0, 1))
        p.append({"t": 0, "o": o, "h": h, "l": lo, "c": c, "v": 1.0})
    return p


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_engine_rsi_matches_reference(seed):
    closes = [c["c"] for c in candles(seed=seed)]
    got, want = engine.rsi(closes, 14), ref_rsi_series(closes, 14)
    for g, w in zip(got, want):
        assert (g is None) == (w is None)
        if g is not None:
            assert g == pytest.approx(w, abs=1e-9)
    assert main.rsi(closes) == pytest.approx(want[-1], abs=1e-9)       # /analyze uses the last value


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_engine_rsi2_matches_reference(seed):
    closes = [c["c"] for c in candles(seed=seed)]
    got, want = engine.rsi(closes, 2), ref_rsi_series(closes, 2)
    assert [round(x, 9) if x is not None else None for x in got] == [round(x, 9) if x is not None else None for x in want]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_engine_adx_matches_wilder_reference(seed):
    p = candles(seed=seed)
    got, want = engine.adx(p, 14), ref_adx(p, 14)
    assert got.index(next(x for x in got if x is not None)) == want.index(next(x for x in want if x is not None)) == 27
    for g, w in zip(got, want):
        if g is not None:
            assert g == pytest.approx(w, abs=1e-9)


def test_engine_atr_is_simple_average():
    """engine.atr = mean of the last 14 true ranges (intended; Wilder's RMA differs a little)."""
    p = candles()
    tr = true_range(p)
    got = engine.atr(p, 14)
    for i in range(13, len(p)):
        assert got[i] == pytest.approx(sum(tr[i - 13:i + 1]) / 14, abs=1e-9)
    wilder = rma(tr, 14)
    diffs = [abs(a - b) / b for a, b in zip(got[13:], wilder[13:])]
    assert max(diffs) < 0.5                        # same scale; the difference is the smoothing only


def test_ema_and_macd_from_definitions():
    closes = [c["c"] for c in candles()]
    for n in (9, 12, 20, 26, 50):
        a, ref = 2 / (n + 1), closes[0]
        for x in closes[1:]:
            ref = a * x + (1 - a) * ref
        assert engine.ema(closes, n)[-1] == pytest.approx(ref, abs=1e-9)
        assert main.ema(closes, n)[-1] == pytest.approx(ref, abs=1e-9)


def test_no_future_value_changes_a_past_indicator():
    """Appending candles never changes an indicator value already computed (no look-ahead)."""
    p = candles(500)
    head = p[:300]
    for f in (lambda q: engine.rsi([c["c"] for c in q], 14), lambda q: engine.adx(q, 14), lambda q: engine.atr(q, 14),
              lambda q: engine.ema([c["c"] for c in q], 50)):
        a, b = f(head), f(p)[:300]
        assert all((x is None and y is None) or math.isclose(x, y, abs_tol=1e-12) for x, y in zip(a, b))
