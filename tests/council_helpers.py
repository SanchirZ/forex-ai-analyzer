"""Shared helpers for the Council tests.

REAL fixtures: tests/fixtures/council/*.json.gz are real XAUUSD candles from the bt-data branch
(see make_fixtures.py). What each window shows when the Council runs on it (verified when the
fixtures were made, and asserted by the tests):
  xau_20260101_0545  Raschke Holy Grail (experimental) LONG -> Council LONG
  xau_20260112_1315  Brooks trend pullback LONG on 15m      -> Council LONG
  xau_20260102_0900  Brooks failed-breakout SHORT (5m)      -> Council WAIT (Soros C-S6 veto)
  xau_20260105_2315  Raschke Turtle Soup SHORT              -> Council WAIT (Soros C-S6 veto)

SYNTHETIC patterns (synth_* below) are artificial candle shapes built only to exercise one rule
(e.g. a tight range). They are labelled as such and are never presented as market history.
"""
import gzip
import json
import os

from council import snapshot as S

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "council")
HG_LONG, BROOKS_LONG, FADE_VETOED, SOUP_VETOED = ("xau_20260101_0545", "xau_20260112_1315",
                                                  "xau_20260102_0900", "xau_20260105_2315")
ALL = (HG_LONG, BROOKS_LONG, FADE_VETOED, SOUP_VETOED)


def load(name):
    d = json.load(gzip.open(os.path.join(FIX, name + ".json.gz"), "rt"))
    candles = {tf: [dict(zip("tohlcv", r)) for r in rows] for tf, rows in d["candles"].items()}
    return candles, d["now"]


def open_at(t):
    """The site's own XAUUSD market hours (main.market_closed): the one trusted definition."""
    import main
    return not main.market_closed("xau", t)


def snap(name, **kw):
    candles, now = load(name)
    kw.setdefault("news", [])
    kw.setdefault("news_status", "ok")
    t = kw.pop("now", now)
    kw.setdefault("market_open", open_at(t))
    return S.build(candles, t, **kw)


def synth(closes, start, sec, wick=1.0):
    """SYNTHETIC candles from a list of closes (open = previous close)."""
    out, prev = [], closes[0]
    for i, c in enumerate(closes):
        o = prev
        out.append({"t": start + i * sec, "o": o, "h": max(o, c) + wick, "l": min(o, c) - wick, "c": c})
        prev = c
    return out


def synth_flat(n, start, sec, level=2000.0):
    """SYNTHETIC tight range: overlapping dojis around one level (barbwire shape)."""
    out = []
    for i in range(n):
        o = level + (0.05 if i % 2 else -0.05)
        c = level - (0.05 if i % 2 else -0.05)
        out.append({"t": start + i * sec, "o": o, "h": level + 1.0, "l": level - 1.0, "c": c})
    return out
