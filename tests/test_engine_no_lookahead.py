"""Truncation test for the Premium signal rules (engine.all_signals): what happens after time T must
not add, remove or change a signal that was already given at T.

Definition used here. For a cut time T, A = all_signals on the candles that exist at T (the 5m, 15m,
1h, 4h series cut at T, the last one of each possibly still forming; daily candles closed by T) and
B = all_signals on the same history continued 10 days past T. Every signal of A whose candle closed at
least one 5m candle before T must be in B with the same time, timeframe, kind, side, entry, stop and
targets, and B may have no other signal before that point. (Outcomes - result, R - may differ: they
are decided later.) The continuation is a big trend change with a +30% price level, which also moves
the spread estimate (engine.cost_at is a share of the price): before the fix the newest price set the
minimum stop of every older signal."""
import math
import random

import pytest

import engine

SEC = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}


def walk(n, seed, start=2000.0, drift=0.0, t0=1_700_000_000 // 86400 * 86400):
    rng = random.Random(seed)
    out, c = [], start
    for k in range(n):
        o = c
        c = o * (1 + drift) + rng.gauss(0, 1.6) + 2.5 * math.sin(k / 37)
        h, lo = max(o, c) + abs(rng.gauss(0, 0.8)), min(o, c) - abs(rng.gauss(0, 0.8))
        out.append({"t": t0 + k * 300, "o": o, "h": h, "l": lo, "c": c, "v": 1.0})
    return out


def agg(p5, sec):
    out = {}
    for p in p5:
        b = p["t"] // sec * sec
        c = out.get(b)
        if c is None:
            out[b] = dict(p, t=b)
        else:
            c.update(h=max(c["h"], p["h"]), l=min(c["l"], p["l"]), c=p["c"], v=c["v"] + p["v"])
    return [out[k] for k in sorted(out)]


def data_at(p5, T):
    """What exists at T: 5m candles that started before T (the last may be forming), the larger ones
    built from them, and daily candles that closed by T."""
    q = [p for p in p5 if p["t"] < T]
    d = {"5m": q}
    for tf in ("15m", "1h", "4h"):
        d[tf] = agg(q, SEC[tf])
    d["1d"] = [c for c in agg(q, 86400) if c["t"] + 86400 <= T]
    return d


def key(s):
    return (s["t"], s["tf"], s["kind"], s["side"], round(s["entry"], 6), round(s["sl"], 6),
            tuple(round(x, 6) for x in s["tps"]))


@pytest.mark.parametrize("seed", [11, 12])
def test_later_candles_never_change_earlier_signals(seed, monkeypatch):
    monkeypatch.setattr(engine, "LIVE_FAST", True)            # check every rule, the off ones too
    base = walk(130 * 288, seed)                               # 130 days of 5m candles
    T = base[-1]["t"] - 10 * 86400
    head = [p for p in base if p["t"] < T]
    tail = walk(10 * 288, seed + 100, start=head[-1]["c"] * 1.3, drift=0.0004,
                t0=head[-1]["t"] + 300)                        # a new level and trend after T
    full = head + tail
    a = engine.all_signals("xau", data_at(head + [tail[0]], T))
    b = engine.all_signals("xau", data_at(full, full[-1]["t"] + 300))
    settled = T - 300
    ka = {key(s) for s in a if s["t"] + SEC[s["tf"]] <= settled}
    kb = {key(s) for s in b if s["t"] + SEC[s["tf"]] <= settled}
    assert ka, "the test needs signals before the cut"
    assert ka == kb
