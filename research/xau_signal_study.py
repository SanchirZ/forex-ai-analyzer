"""Signal accuracy study on real XAUUSD (Dukascopy 1-minute BID and ASK), for the /analyze rule.

Usage: python research/xau_signal_study.py OUT [start=2021-01-01] [end=2026-07-01] [workers=8]

Data: Dukascopy's free 1m BID/ASK candles, downloaded into this runner's memory only. Nothing of the raw
data is written to OUT or published (Adrian, decision 2: Dukascopy data only in private storage); OUT gets
aggregate numbers and indicator snapshots. Rows inside a sealed holdout range (research/xauresearch/
config.SEALED) are refused by data.guard, so the window must avoid them (default 2021-01 .. 2026-06).

What it measures (all on BID bars; trades filled on BID/ASK by xauresearch.execution):
1. The /analyze rule exactly as main.analyze_timeframe computes it (EMA20/50, MACD 12/26/9, RSI 14, BUY if
   EMA20>EMA50 and MACD>signal and 50<RSI<70, SELL mirrored with 30<RSI<50; overall: 2 of 5m/15m/1H and
   none opposite) evaluated two ways:
     forming  - on the forming candle, recomputed every minute (what the site does: provisional)
     closed   - on closed candles only (confirmed)
   -> share of time BUY/SELL/WAIT, flips per day, why a timeframe says WAIT.
2. Pre-registered variants of the rule (below), each in both modes, as trades with two exit schemes,
   spread from the data, slippage $0.10 (+ sensitivity), commission as a separate line (scenario, not
   approved), chronological in-sample (start..2023-12) and out-of-sample (2024-01..end) and a yearly
   walk-forward whose choice rule is fixed in advance (best in-sample expectancy with >= 200 trades).
3. Missed opportunities: 5m moves of >= 2 x ATR(1H) (zigzag, judged after the fact) and whether each
   rule caught them early (first half of the move), late or not at all; for the current rule every miss
   is classified (data gap, volatility/news window, trend conflict, confirmation too strict, too late)
   with the indicator values of each timeframe at 25% of the move.
"""
import json
import lzma
import os
import random
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import numpy as np
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xauresearch import config, data, execution, metrics, sessions  # noqa: E402

OUT = sys.argv[1]
START = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date(2021, 1, 1)
END = date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else date(2026, 7, 1)
WORKERS = int(sys.argv[4]) if len(sys.argv) > 4 else 8
SPLIT = config.ts(2024, 1, 1)
os.makedirs(OUT, exist_ok=True)
T_START = time.time()
LOG = []


def log(*a):
    s = f"[{time.time() - T_START:7.0f}s] " + " ".join(str(x) for x in a)
    LOG.append(s)
    print(s, flush=True)


# =============================================================== 1. data (memory only)
URL = "https://datafeed.dukascopy.com/datafeed/XAUUSD/{y}/{m:02d}/{d:02d}/{side}_candles_min_1.bi5"
_tls = threading.local()
STATS = {"requests": 0, "retries": 0, "failed": []}
_lk = threading.Lock()


def _get(day, side):
    if not hasattr(_tls, "s"):
        _tls.s = requests.Session()
        _tls.s.headers["User-Agent"] = "forex-ai-analyzer research (historical candles)"
    url = URL.format(y=day.year, m=day.month - 1, d=day.day, side=side)
    for k in range(10):
        try:
            r = _tls.s.get(url, timeout=45)
            with _lk:
                STATS["requests"] += 1
            if r.status_code == 404:
                return {}
            if r.status_code == 200:
                if not r.content:
                    return {}
                buf = lzma.decompress(r.content)
                base = int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())
                return {base + t: (o, h, lo, c, v) for t, o, c, lo, h, v in
                        (struct.unpack(">5if", buf[j:j + 24]) for j in range(0, len(buf), 24))}
        except (requests.RequestException, lzma.LZMAError, struct.error):
            pass
        with _lk:
            STATS["retries"] += 1
        time.sleep(min(90, 2 ** k) + random.random() * 2)
    with _lk:
        STATS["failed"].append(f"{day} {side}")
    return None


def _day(day):
    return day, _get(day, "BID"), _get(day, "ASK")


def synthetic():
    """Random-walk minutes for a dry run of the whole script (SYNTH=1); never used for results."""
    rng = np.random.default_rng(1)
    t0 = int(datetime(START.year, START.month, START.day, tzinfo=timezone.utc).timestamp())
    ts = np.arange(t0, t0 + 120 * 86400, 60)
    ts = ts[[sessions.label(int(x))[0] != "break" and datetime.fromtimestamp(int(x), timezone.utc).weekday() < 5 for x in ts]]
    px = 2000 + np.cumsum(rng.normal(0, 0.35, len(ts)))
    o = np.r_[px[0], px[:-1]]
    h = np.maximum(o, px) + rng.exponential(0.15, len(ts))
    lo = np.minimum(o, px) - rng.exponential(0.15, len(ts))
    sp = rng.uniform(0.15, 0.4, len(ts))
    m = {"t": ts.astype(np.int64), "bo": o, "bh": h, "bl": lo, "bc": px, "ao": o + sp, "ah": h + sp, "al": lo + sp,
         "ac": px + sp, "v": np.ones(len(ts))}
    return data.guard(m), 120


def download():
    if os.environ.get("SYNTH"):
        return synthetic()
    days = [START + timedelta(k) for k in range((END - START).days)]
    days = [d for d in days if d.weekday() != 5]
    rows = []
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for day, b, a in pool.map(_day, days):
            done += 1
            if done % 100 == 0:
                log(f"download {done}/{len(days)} days, {STATS['requests']} requests, {STATS['retries']} retries")
            if not b or not a:
                continue
            for t in sorted(b):
                if t in a and (b[t][4] > 0 or a[t][4] > 0):
                    rows.append((t, *b[t][:4], *a[t][:4], b[t][4] + a[t][4]))
    arr = np.array(rows, dtype=np.float64)
    m = {"t": arr[:, 0].astype(np.int64)}
    for k, c in enumerate(data.PRICE_COLS, start=1):
        m[c] = arr[:, k] / 1000.0
    m["v"] = arr[:, 9]
    return data.guard(m), len(days)


# =============================================================== 2. indicators on closed bars
def ema_arr(x, n):
    a = 2 / (n + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def rsi_state(c, n=14):
    """Wilder averages of gains/losses after each bar (NaN before bar n) and the RSI."""
    d = np.diff(c, prepend=c[0])
    g, lo = np.maximum(d, 0), np.maximum(-d, 0)
    G, L = np.full(len(c), np.nan), np.full(len(c), np.nan)
    if len(c) > n:
        G[n], L[n] = g[1:n + 1].mean(), lo[1:n + 1].mean()
        for i in range(n + 1, len(c)):
            G[i] = (G[i - 1] * (n - 1) + g[i]) / n
            L[i] = (L[i - 1] * (n - 1) + lo[i]) / n
    return G, L


def rsi_from(G, L):
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 100 - 100 / (1 + G / L)
    r = np.where((G == 0) & (L == 0), 50.0, r)
    r = np.where((L == 0) & (G > 0), 100.0, r)
    return r


def wilder_atr(b, n=14):
    h, lo, c = b["bh"], b["bl"], b["bc"]
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - lo, np.maximum(abs(h - pc), abs(lo - pc)))
    out = np.full(len(c), np.nan)
    if len(c) > n:
        out[n - 1] = tr[:n].mean()
        for i in range(n, len(c)):
            out[i] = (out[i - 1] * (n - 1) + tr[i]) / n
    return out


def adx_arr(b, n=14):
    h, lo, c = b["bh"], b["bl"], b["bc"]
    up = np.r_[0, h[1:] - h[:-1]]
    dn = np.r_[0, lo[:-1] - lo[1:]]
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - lo, np.maximum(abs(h - pc), abs(lo - pc)))
    out = np.full(len(c), np.nan)
    if len(c) < 2 * n + 1:
        return out
    a, p, m_ = tr[1:n + 1].sum(), pdm[1:n + 1].sum(), mdm[1:n + 1].sum()
    dx = []
    for i in range(n, len(c)):
        if i > n:
            a, p, m_ = a - a / n + tr[i], p - p / n + pdm[i], m_ - m_ / n + mdm[i]
        pdi, mdi = (100 * p / a, 100 * m_ / a) if a else (0, 0)
        dx.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0)
        if len(dx) == n:
            out[i] = np.mean(dx)
        elif len(dx) > n:
            out[i] = (out[i - 1] * (n - 1) + dx[-1]) / n
    return out


class TF:
    """One timeframe: closed-bar indicator states and the bar each minute belongs to."""

    def __init__(self, m, sec):
        self.sec = sec
        self.b = data.bars(m, sec)
        c = self.b["bc"]
        self.c = c
        self.E = {n: ema_arr(c, n) for n in (12, 20, 26, 50)}
        self.macd = self.E[12] - self.E[26]
        self.sig = ema_arr(self.macd, 9)
        self.G, self.L = rsi_state(c)
        self.rsi = rsi_from(self.G, self.L)
        self.k = np.searchsorted(self.b["t"], m["t"], side="right") - 1     # forming bar of each minute
        self.warm = 120

    def closed_view(self):
        """Indicator values of the newest CLOSED bar at the start of each minute (index k-1)."""
        j = self.k - 1
        ok = j >= self.warm
        jj = np.maximum(j, 0)
        return ok, self.E[20][jj], self.E[50][jj], self.macd[jj], self.sig[jj], self.rsi[jj]

    def forming_view(self, close_now):
        """Values on the forming bar with its close = the minute's close (what the site computes)."""
        j = self.k - 1
        ok = j >= self.warm
        jj = np.maximum(j, 0)
        a = {n: 2 / (n + 1) for n in (12, 20, 26, 50)}
        e = {n: a[n] * close_now + (1 - a[n]) * self.E[n][jj] for n in a}
        macd = e[12] - e[26]
        sig = (2 / 10) * macd + (1 - 2 / 10) * self.sig[jj]
        d = close_now - self.c[jj]
        G = (self.G[jj] * 13 + np.maximum(d, 0)) / 14
        L = (self.L[jj] * 13 + np.maximum(-d, 0)) / 14
        return ok, e[20], e[50], macd, sig, rsi_from(G, L)


# =============================================================== 3. the rule and its variants
VARIANTS = {   # pre-registered before any result was seen
    "V0_current":   {"rsi": (50, 70, 30, 50), "macd": True, "tfs": ("5m", "15m", "1h"), "need": 2},
    "V1_no_rsi_cap": {"rsi": (50, 101, -1, 50), "macd": True, "tfs": ("5m", "15m", "1h"), "need": 2},
    "V2_no_rsi":    {"rsi": None, "macd": True, "tfs": ("5m", "15m", "1h"), "need": 2},
    "V3_15m_1h":    {"rsi": (50, 101, -1, 50), "macd": True, "tfs": ("15m", "1h"), "need": 2},
    "V4_all_three": {"rsi": (50, 101, -1, 50), "macd": True, "tfs": ("5m", "15m", "1h"), "need": 3},
}


def tf_code(view, var):
    ok, e20, e50, macd, sig, r = view
    up, dn = e20 > e50, e20 < e50
    if var["macd"]:
        up, dn = up & (macd > sig), dn & (macd < sig)
    if var["rsi"] is not None:
        bl, bh, sl, sh = var["rsi"]
        up, dn = up & (r > bl) & (r < bh), dn & (r > sl) & (r < sh)
    code = np.where(up, 1, np.where(dn, -1, 0)).astype(np.int8)
    return np.where(ok, code, 0).astype(np.int8), ok


def overall(codes, need):
    s = np.zeros(len(codes[0]), np.int16)
    pos = sum((c == 1).astype(np.int16) for c in codes)
    neg = sum((c == -1).astype(np.int16) for c in codes)
    return np.where((pos >= need) & (neg == 0), 1, np.where((neg >= need) & (pos == 0), -1, 0)).astype(np.int8)


def wait_reasons(view):
    """Why a timeframe is not BUY/SELL under the current rule, counted per minute."""
    ok, e20, e50, macd, sig, r = view
    up = e20 > e50
    out = {
        "trend_up_rsi_ge_70": int(np.sum(ok & up & (r >= 70))),
        "trend_up_rsi_le_50": int(np.sum(ok & up & (r <= 50))),
        "trend_up_macd_below": int(np.sum(ok & up & (macd <= sig))),
        "trend_down_rsi_le_30": int(np.sum(ok & ~up & (r <= 30))),
        "trend_down_rsi_ge_50": int(np.sum(ok & ~up & (r >= 50))),
        "trend_down_macd_above": int(np.sum(ok & ~up & (macd >= sig))),
    }
    return out


# =============================================================== 4. trades from a signal series
def flips(code, m, mode):
    """Entries where the overall code turns to +1/-1, and for each the time it leaves that side.
    closed: known at the start of minute j (t[j]); forming: known at the end of minute j (t[j]+60)."""
    t = m["t"]
    lag = 0 if mode == "closed" else 60
    prev = np.r_[0, code[:-1]]
    starts = np.flatnonzero((code != 0) & (code != prev))
    change = np.flatnonzero(code != prev)                 # every change, to find each exit
    out = []
    for j in starts:
        k = np.searchsorted(change, j, side="right")
        jx = change[k] if k < len(change) else None
        out.append((int(j), int(code[j]), int(t[j]) + lag, None if jx is None else int(t[jx]) + lag))
    return out


def signals_for(entries, atr1h_at, exit_scheme, name):
    """closed mode decides at the start of minute j (newest known price: minute j-1's close); forming
    mode at its end (minute j's close). Stop and target are set from that price."""
    sigs = []
    closed = "|closed|" in name
    for j, d, t_emit, t_leave in entries:
        a = atr1h_at[j]
        if not np.isfinite(a) or a <= 0 or (closed and j == 0):
            continue
        ref = REF_PRICE[j - 1] if closed else REF_PRICE[j]
        if exit_scheme == "follow":                       # out when the overall signal leaves the side
            sl, tp2, tx = ref - d * 2.0 * a, ref + d * 100 * a, t_leave
        else:                                             # bracket 1 x ATR stop, 1.5 x ATR target, 8 h
            sl, tp2, tx = ref - d * 1.0 * a, ref + d * 1.5 * a, t_emit + 8 * 3600
        sigs.append({"id": f"{name}:{t_emit}", "strategy": name, "t_emit": t_emit, "side": d, "sl": float(sl),
                     "tp1": None, "tp2": float(tp2), "part": 0.0, "time_exit": tx})
    return sigs


def split_summary(trades, m):
    ins = [t for t in trades if t["t_emit"] < SPLIT]
    oos = [t for t in trades if t["t_emit"] >= SPLIT]
    di = metrics.trading_days(m["t"][m["t"] < SPLIT])
    do = metrics.trading_days(m["t"][m["t"] >= SPLIT])
    return {"in_sample": metrics.summary(ins, di), "out_of_sample": metrics.summary(oos, do)}


def p_value_mean_gt0(r):
    """One-sided p of mean > 0 (normal approximation)."""
    r = np.asarray(r, float)
    if len(r) < 30 or r.std(ddof=1) == 0:
        return None
    z = r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))
    from math import erfc, sqrt
    return 0.5 * erfc(z / sqrt(2))


# =============================================================== 5. moves (judged after the fact)
def zigzag(b5, atr_at_bar, mult=2.0, max_bars=96):
    """Legs of the 5m BID close series: a leg ends when price comes back mult x ATR(1H) (ATR of the
    leg's starting bar) from its extreme. Kept: legs of <= max_bars bars. Judged after the fact: this
    labels history for the study, it is never a signal."""
    c, t = b5["bc"], b5["t"]
    legs = []
    i0 = int(np.argmax(np.isfinite(atr_at_bar)))
    hi = lo = c[i0]
    hi_i = lo_i = i0
    direction, piv_i, ext, ext_i = 0, i0, c[i0], i0
    for i in range(i0 + 1, len(c)):
        th = mult * atr_at_bar[piv_i] if np.isfinite(atr_at_bar[piv_i]) else np.inf
        if direction == 0:
            if c[i] > hi:
                hi, hi_i = c[i], i
            if c[i] < lo:
                lo, lo_i = c[i], i
            if c[i] - lo >= th:
                direction, piv_i, ext, ext_i = 1, lo_i, c[i], i
            elif hi - c[i] >= th:
                direction, piv_i, ext, ext_i = -1, hi_i, c[i], i
            continue
        if (c[i] - ext) * direction > 0:
            ext, ext_i = c[i], i
        elif (ext - c[i]) * direction >= th:
            legs.append((piv_i, ext_i, direction))
            direction, piv_i, ext, ext_i = -direction, ext_i, c[i], i
    out = []
    for a_i, b_i, d in legs:
        a = atr_at_bar[a_i]
        size = abs(c[b_i] - c[a_i])
        if 0 < b_i - a_i <= max_bars and np.isfinite(a) and size >= mult * a:
            out.append({"t0": int(t[a_i] + 300), "t1": int(t[b_i] + 300), "p0": float(c[a_i]), "p1": float(c[b_i]),
                        "dir": d, "size": float(size), "atr1h": float(a)})
    return out


NEWS_LOCAL = ((8, 30), (10, 0), (14, 0))          # New York times of scheduled US releases / FOMC (proxy)


def news_window(t):
    from zoneinfo import ZoneInfo
    ny = datetime.fromtimestamp(t, timezone.utc).astimezone(ZoneInfo("America/New_York"))
    if ny.weekday() >= 5:
        return False
    mins = ny.hour * 60 + ny.minute
    return any(abs(mins - (h * 60 + mm)) <= 15 for h, mm in NEWS_LOCAL)


# =============================================================== main
log("window", START, END, "workers", WORKERS)
M, n_days = download()
log("rows", len(M["t"]), "days requested", n_days, "requests", STATS["requests"], "retries", STATS["retries"],
    "failed", len(STATS["failed"]))
t = M["t"]
REF_PRICE = (M["bc"] + M["ac"]) / 2                       # mid at the minute's close: stop/target reference

tfs = {name: TF(M, sec) for name, sec in (("5m", 300), ("15m", 900), ("1h", 3600))}
h4 = data.bars(M, 14400)
adx4 = adx_arr(h4)
atr1h_bar = wilder_atr(tfs["1h"].b)
k1 = tfs["1h"].k - 1
ATR1H = np.where(k1 >= 14, atr1h_bar[np.maximum(k1, 0)], np.nan)        # ATR(1H) of the newest closed hour
log("bars", {k: len(v.b["t"]) for k, v in tfs.items()})

# regimes known at the entry: 4H ADX (closed bars) and 1H ATR against its trailing 2000-hour mean
atr_cum = np.r_[0, np.cumsum(np.nan_to_num(atr1h_bar))]
trail = np.full(len(atr1h_bar), np.nan)
for i in range(2014, len(atr1h_bar)):
    trail[i] = (atr_cum[i] - atr_cum[i - 2000]) / 2000


def regime_of(trade):
    te = trade["t_entry"]
    k4 = int(np.searchsorted(h4["t"], te, side="right")) - 2
    kh = int(np.searchsorted(tfs["1h"].b["t"], te, side="right")) - 2
    a = adx4[k4] if k4 >= 0 else np.nan
    trend = "trend" if a >= 25 else "range" if a < 20 else "neutral" if np.isfinite(a) else "unknown"
    hv = kh >= 0 and np.isfinite(trail[kh]) and atr1h_bar[kh] > 1.5 * trail[kh]
    return trend + ("+high_vol" if hv else "")


views = {}
for name, tf in tfs.items():
    views[(name, "closed")] = tf.closed_view()
    views[(name, "forming")] = tf.forming_view(M["bc"])

result = {"data": {"source": "Dukascopy XAUUSD 1m BID/ASK (memory only, not stored)", "start": str(START),
                   "end_exclusive": str(END), "minutes": int(len(t)), "days_requested": n_days,
                   "download": {k: (len(v) if isinstance(v, list) else v) for k, v in STATS.items()},
                   "failed_days": STATS["failed"][:50],
                   "trading_days": metrics.trading_days(t), "split_oos_from": "2024-01-01",
                   "sealed_ranges": [[n, a, b] for n, a, b in config.SEALED]},
          "rule": {}, "trades": {}, "walk_forward": {}, "missed": {}}

# ---- 1. state shares, flips, WAIT reasons (current rule)
codes = {}
for vname, var in VARIANTS.items():
    for mode in ("closed", "forming"):
        per = []
        for tfn in var["tfs"]:
            c, ok = tf_code(views[(tfn, mode)], var)
            per.append(c)
            if vname == "V0_current":
                codes[("tf", tfn, mode)] = c
        codes[(vname, mode)] = overall(per, var["need"])
days = result["data"]["trading_days"]
for mode in ("closed", "forming"):
    o = codes[("V0_current", mode)]
    r = {"overall_share": {"BUY": float(np.mean(o == 1)), "SELL": float(np.mean(o == -1)), "WAIT": float(np.mean(o == 0))},
         "overall_changes_per_day": float(np.count_nonzero(np.diff(o)) / days), "tf": {}}
    for tfn in ("5m", "15m", "1h"):
        c = codes[("tf", tfn, mode)]
        r["tf"][tfn] = {"BUY": float(np.mean(c == 1)), "SELL": float(np.mean(c == -1)), "WAIT": float(np.mean(c == 0)),
                        "changes_per_day": float(np.count_nonzero(np.diff(c)) / days),
                        "wait_minutes_by_condition": wait_reasons(views[(tfn, mode)])}
    result["rule"][mode] = r
# forming vs closed: how often the provisional read disagrees with what the candle closes as
for tfn in ("5m", "15m", "1h"):
    f, c = codes[("tf", tfn, "forming")], codes[("tf", tfn, "closed")]
    result["rule"].setdefault("forming_vs_closed", {})[tfn] = float(np.mean(f != c))
log("rule shares done")

# ---- 2. trades
trades_all = {}
for vname, var in VARIANTS.items():
    for mode in ("closed", "forming"):
        ents = flips(codes[(vname, mode)], M, mode)
        for scheme in ("follow", "bracket"):
            key = f"{vname}|{mode}|{scheme}"
            sigs = signals_for(ents, ATR1H, scheme, key)
            tr = execution.run(M, sigs, execution.Costs(slippage=config.SLIPPAGE_BASE, commission_rt_lot=0.0),
                               one_at_a_time=True)
            trades_all[key] = tr
            closed_r = [x["net_r"] for x in tr if x["status"] == "closed"]
            s = split_summary(tr, M)
            s["all"] = metrics.summary(tr, days)
            s["p_mean_gt0_oos"] = p_value_mean_gt0([x["net_r"] for x in tr if x["status"] == "closed" and x["t_emit"] >= SPLIT])
            s["by_session"] = metrics.by([x for x in tr if x["status"] == "closed"], metrics.session_of)
            s["by_regime"] = metrics.by([x for x in tr if x["status"] == "closed"], regime_of)
            result["trades"][key] = s
            log(key, "trades", s["all"].get("closed"), "exp", round(s["all"].get("expectancy_r", 0) or 0, 3))

# Holm adjustment over every configuration tried (multiple testing)
keys = [k for k in result["trades"] if result["trades"][k]["p_mean_gt0_oos"] is not None]
ps = sorted((result["trades"][k]["p_mean_gt0_oos"], k) for k in keys)
for rank, (p, k) in enumerate(ps):
    result["trades"][k]["p_holm"] = min(1.0, max(p * (len(ps) - i) for i, (p, _) in enumerate(ps[:rank + 1])))
result["multiple_testing"] = {"configurations_tested": len(result["trades"]), "method": "Holm on one-sided p(mean net R > 0), out-of-sample trades"}

# cost sensitivity for the current rule and the best out-of-sample configuration
def oos_exp(k):
    return result["trades"][k]["out_of_sample"].get("expectancy_r", -9) if result["trades"][k]["out_of_sample"].get("closed", 0) >= 100 else -9


best_oos = max(result["trades"], key=oos_exp)
sens = {}
for k in sorted({"V0_current|closed|follow", "V0_current|forming|follow", best_oos}):
    vname, mode, scheme = k.split("|")
    sigs = signals_for(flips(codes[(vname, mode)], M, mode), ATR1H, scheme, k)
    sens[k] = {}
    for sl in config.SLIPPAGE_GRID:
        for cname, comm in config.COMMISSION_SCENARIOS.items():
            tr = execution.run(M, sigs, execution.Costs(slippage=sl, commission_rt_lot=comm), one_at_a_time=True)
            s = metrics.summary([x for x in tr if x["t_emit"] >= SPLIT])
            sens[k][f"slip {sl:.2f} | commission {cname}"] = {x: s.get(x) for x in
                                                              ("closed", "expectancy_r", "profit_factor", "win_rate", "gross_r", "spread_r", "slip_r", "comm_r")}
result["cost_sensitivity_oos"] = {"note": "commission scenarios are assumptions (Adrian, decision 4: not approved)",
                                  "results": sens, "best_oos_config": best_oos}
log("cost sensitivity done")

# ---- walk-forward by year, choice rule fixed in advance
years = sorted({datetime.fromtimestamp(int(x), timezone.utc).year for x in t})
wf = []
for y in years[2:]:
    lo, hi = config.ts(y), config.ts(y + 1)
    best, best_e = None, -9
    for k, tr in trades_all.items():
        tr_in = [x for x in tr if x["status"] == "closed" and x["t_emit"] < lo]
        if len(tr_in) >= 200:
            e = float(np.mean([x["net_r"] for x in tr_in]))
            if e > best_e:
                best, best_e = k, e
    if best is None:
        continue
    test = [x for x in trades_all[best] if lo <= x["t_emit"] < hi]
    cur = [x for x in trades_all["V0_current|forming|follow"] if lo <= x["t_emit"] < hi]
    wf.append({"year": y, "partial_year": hi > int(t[-1]), "chosen": best, "train_expectancy": round(best_e, 4),
               "test": metrics.summary(test), "current_rule_same_year": metrics.summary(cur)})
result["walk_forward"] = wf
log("walk-forward done")

# ---- 3. missed opportunities
b5 = tfs["5m"].b
k1_of_5m = np.searchsorted(tfs["1h"].b["t"], b5["t"], side="right") - 2
atr_5m_bar = np.where(k1_of_5m >= 14, atr1h_bar[np.maximum(k1_of_5m, 0)], np.nan)
moves = zigzag(b5, atr_5m_bar)
atr5 = wilder_atr(b5)
minute_idx = lambda ts: int(np.searchsorted(t, ts, side="left"))   # noqa: E731
miss = {}
cases = []
for vname in VARIANTS:
    for mode in ("closed", "forming"):
        code = codes[(vname, mode)]
        lag = 0 if mode == "closed" else 60
        res = {"early": 0, "late": 0, "missed": 0}
        for mv in moves:
            j0, j1 = minute_idx(mv["t0"]), minute_idx(mv["t1"])
            seg = code[j0:j1]
            prev = code[j0 - 1] if j0 > 0 else 0
            starts = np.flatnonzero((seg == mv["dir"]) & (np.r_[prev, seg[:-1]] != mv["dir"]))
            already = prev == mv["dir"]
            if already or len(starts):
                je = j0 if already else j0 + int(starts[0])
                px = REF_PRICE[min(je + (1 if lag else 0), len(t) - 1)]
                prog = (px - mv["p0"]) / (mv["p1"] - mv["p0"])
                res["early" if prog <= 0.5 else "late"] += 1
                status = "early" if prog <= 0.5 else "late"
            else:
                res["missed"] += 1
                status = "missed"
            if vname == "V0_current" and status != "early":
                # snapshot at 25% of the move
                target = mv["p0"] + 0.25 * (mv["p1"] - mv["p0"])
                seg_px = REF_PRICE[j0:j1]
                hit = np.flatnonzero((seg_px - target) * mv["dir"] >= 0)
                js = j0 + int(hit[0]) if len(hit) else j0
                snap = {}
                conflict = strict = False
                for tfn in ("5m", "15m", "1h"):
                    ok, e20, e50, macd, sig, r = views[(tfn, mode)]
                    c = int(codes[("tf", tfn, mode)][js])
                    snap[tfn] = {"signal": {1: "BUY", -1: "SELL", 0: "WAIT"}[c], "rsi": round(float(r[js]), 1),
                                 "ema20_gt_ema50": bool(e20[js] > e50[js]), "macd_gt_signal": bool(macd[js] > sig[js])}
                    trend_with = (e20[js] > e50[js]) == (mv["dir"] > 0)
                    if c == -mv["dir"]:
                        conflict = True
                    if tfn == "1h" and not trend_with:
                        conflict = True
                    if c == 0 and trend_with:
                        strict = True
                expected = (j1 - j0) * 60
                # share of the minutes gold was trading (not the daily break, not the weekend) with no data
                expect = sum(1 for x in range(int(t[j0]), int(t[min(js, len(t) - 1)]) + 60, 60)
                             if sessions.label(x)[0] != "break"
                             and datetime.fromtimestamp(x, timezone.utc).weekday() < 5) if js > j0 else 0
                gap = max(0.0, 1 - (js - j0 + 1) / expect) if expect else 0.0
                first30 = (b5["t"] >= mv["t0"]) & (b5["t"] < mv["t0"] + 1800)
                k5 = np.searchsorted(b5["t"], mv["t0"]) - 1
                shock = bool(np.any(first30) and k5 > 14 and np.max((b5["bh"] - b5["bl"])[first30]) >= 3 * atr5[k5])
                if status == "late":
                    why = "d_too_late"
                elif gap > 0.2:
                    why = "a_data_gap"
                elif shock or news_window(mv["t0"]):
                    why = "e_volatility_or_news_window"
                elif conflict:
                    why = "b_trend_conflict"
                elif strict:
                    why = "c_confirmation_too_strict"
                else:
                    why = "c_confirmation_too_strict"
                cases.append({"mode": mode, "status": status, "why": why,
                              "start_utc": datetime.fromtimestamp(mv["t0"], timezone.utc).strftime("%Y-%m-%d %H:%M"),
                              "minutes": int((mv["t1"] - mv["t0"]) / 60), "dir": "up" if mv["dir"] > 0 else "down",
                              "size_usd": round(mv["size"], 2), "size_atr1h": round(mv["size"] / mv["atr1h"], 2),
                              "session": sessions.label(mv["t0"])[0], "at_25pct": snap})
        miss[f"{vname}|{mode}"] = {**res, "moves": len(moves), "caught_early_share": round(res["early"] / max(1, len(moves)), 4)}
from collections import Counter  # noqa: E402
result["missed"] = {"definition": "5m BID-close zigzag legs >= 2.0 x ATR(14, 1H) within 8 hours; early = signal in "
                                  "the move's direction before half of it; d/a/e/b/c precedence as in the docstring",
                    "by_config": miss,
                    "current_rule_reasons": {mode: dict(Counter(c["why"] for c in cases if c["mode"] == mode)) for mode in ("closed", "forming")},
                    "current_rule_reasons_by_session": {mode: {s: dict(Counter(c["why"] for c in cases if c["mode"] == mode and c["session"] == s))
                                                               for s in ("asia", "london", "newyork")} for mode in ("closed", "forming")}}
rng = random.Random(7)
sample = rng.sample(cases, min(60, len(cases)))
with open(os.path.join(OUT, "xau_missed_cases.json"), "w") as f:
    json.dump({"note": "current rule; indicator values at 25% of each move; no raw price series", "cases": cases}, f)
result["missed"]["sample_cases"] = sample[:20]
result["log"] = LOG
result["runtime_sec"] = round(time.time() - T_START)
with open(os.path.join(OUT, "xau_signal_study.json"), "w") as f:
    json.dump(result, f, indent=1, default=float)
log("done")
