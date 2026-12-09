"""1-minute XAUUSD BID/ASK rows -> research arrays and bars of any timeframe.

Row format of the yearly files (scripts/fetch_dukascopy.py): t,bo,bh,bl,bc,ao,ah,al,ac,v with t the UTC
second the minute opens and prices in 1/1000 USD (Dukascopy's own scale for XAUUSD).

Signals are computed on BID bars (what MetaTrader-style charts show); fills use BID or ASK (execution.py).
"""
import gzip
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np

from . import config

COLS = ("t", "bo", "bh", "bl", "bc", "ao", "ah", "al", "ac", "v")
PRICE_COLS = COLS[1:9]
NY = ZoneInfo("America/New_York")


class SealedDataError(RuntimeError):
    """Raised when research code is handed rows from a sealed holdout range."""


def read_rows(path):
    """Raw yearly file -> dict of numpy arrays (prices in USD). No guard: use load_research()."""
    with gzip.open(path, "rt") as f:
        header = f.readline().strip().split(",")
        if tuple(header) != COLS:
            raise ValueError(f"{path}: unexpected header {header}")
        arr = np.loadtxt(f, delimiter=",", dtype=np.float64, ndmin=2)
    out = {"t": arr[:, 0].astype(np.int64)}
    for k, c in enumerate(PRICE_COLS, start=1):
        out[c] = arr[:, k] / 1000.0
    out["v"] = arr[:, 9]
    return out


def guard(m, what="rows"):
    """Refuse any row inside a sealed range (config.SEALED)."""
    t = m["t"]
    for name, a, b in config.SEALED:
        k = int(np.count_nonzero((t >= a) & (t < b)))
        if k:
            raise SealedDataError(f"{k} {what} fall in sealed range {name}; research may not read them")
    return m


def concat(parts):
    parts = [p for p in parts if len(p["t"])]
    if not parts:
        return {c: np.empty(0) for c in COLS}
    out = {c: np.concatenate([p[c] for p in parts]) for c in COLS}
    order = np.argsort(out["t"], kind="stable")
    return {c: v[order] for c, v in out.items()}


def load_research(folder, years=None, start=None, end=None):
    """Research 1m rows from the yearly research files in `folder`, optionally cut to [start, end).
    Raises SealedDataError if any row is in a sealed range (the research files must not hold one)."""
    names = sorted(n for n in os.listdir(folder) if n.startswith("xau1m_") and n.endswith("_research.csv.gz"))
    if years is not None:
        names = [n for n in names if int(n.split("_")[1]) in set(years)]
    m = guard(concat([read_rows(os.path.join(folder, n)) for n in names]))
    if start is not None or end is not None:
        keep = np.ones(len(m["t"]), bool)
        if start is not None:
            keep &= m["t"] >= start
        if end is not None:
            keep &= m["t"] < end
        m = {c: v[keep] for c, v in m.items()}
    return m


def cut(m, T):
    """The 1m rows a trader has at second T: minutes that closed by T (t + 60 <= T)."""
    k = int(np.searchsorted(m["t"], T - 60, side="right"))
    return {c: v[:k] for c, v in m.items()}


# ---------------------------------------------------------------- bars
def _trading_day_keys(t):
    """Gold trading day of each UTC second: the day starts at 17:00 New York (DST-aware).
    Key = UTC second at which that trading day starts."""
    hours = t // 3600
    uh, inv = np.unique(hours, return_inverse=True)
    starts = np.empty(len(uh), np.int64)
    for i, h in enumerate(uh):
        local = datetime.fromtimestamp(int(h) * 3600, timezone.utc).astimezone(NY)
        day = local.date() if local.hour < 17 else local.date() + timedelta(days=1)
        start_local = datetime(day.year, day.month, day.day, tzinfo=NY) - timedelta(hours=7)
        starts[i] = int(start_local.timestamp())
    return starts[inv]


def bars(m, sec):
    """Bars of `sec` seconds (60 .. 14400, aligned to UTC multiples of sec; 86400 = gold trading day).
    Each bar: open time t, close time end, BID and ASK OHLC, volume v, minutes n. The last bar may be
    incomplete if the rows end inside it (see closed_bars)."""
    t = m["t"]
    if not len(t):
        return {c: np.empty(0) for c in COLS + ("end", "n")}
    if sec == 86400:
        key = _trading_day_keys(t)
    else:
        key = t // sec * sec
    starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    ends = np.r_[starts[1:], len(t)]
    out = {"t": key[starts]}
    for side in ("b", "a"):
        out[side + "o"] = m[side + "o"][starts]
        out[side + "c"] = m[side + "c"][ends - 1]
        out[side + "h"] = np.maximum.reduceat(m[side + "h"], starts)
        out[side + "l"] = np.minimum.reduceat(m[side + "l"], starts)
    out["v"] = np.add.reduceat(m["v"], starts)
    out["n"] = ends - starts
    if sec == 86400:                                  # a trading day ends at the next 17:00 New York
        ends_t = []
        for s in out["t"]:
            local = datetime.fromtimestamp(int(s), timezone.utc).astimezone(NY)
            nxt = local + timedelta(days=1)
            ends_t.append(int(datetime(nxt.year, nxt.month, nxt.day, 17, tzinfo=NY).timestamp()))
        out["end"] = np.array(ends_t, np.int64)
    else:
        out["end"] = out["t"] + sec
    return out


def closed_bars(b, T):
    """Bars that closed by second T (end <= T): what a decision at T may use."""
    k = int(np.searchsorted(b["end"], T, side="right"))
    return {c: v[:k] for c, v in b.items()}
