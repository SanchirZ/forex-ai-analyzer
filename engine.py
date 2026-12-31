"""
BUY/SELL signal engines, computed on the server so that only paying users
receive them. These are line-by-line ports of the functions that used to run
in the browser (index.html), and must give the same results:

  trend   EMA20/EMA50 + MACD(12,26,9) + RSI(14) agree on a closed candle,
          never against the H1 EMA20/EMA50 trend (1m-30m charts) nor the H4
          trend (1m-1h charts), and never chasing: the close must be within
          1.25 ATR of EMA20 (backtest, Nov 2026: losing trades 47% -> 42% on
          BTC, 51% -> 37% on gold H1; result per trade x5 BTC, x3 gold)
  lit     liquidity sweep of a recent swing, then a close beyond the pullback
          extreme within 8 candles (CHoCH); same H1/H4 trend rule, and the same
          no-chasing rule (backtest, Nov 2026, BTC 5m/15m/1h + gold: per trade
          -0.01R -> +0.11R out-of-sample, losing trades 50% -> 45%)
  london  breakout of the Asian range (00-07 UTC) between 07 and 12 UTC, gold

Long backtest (Nov 30 2026: BTC 2015-2026, gold 2020-2026, EUR 2016-2026, with
spreads), which set the rules below:
  * 1m-30m signals lose after spreads as they were; 5m and 15m keep an edge
    only in a trending market (ADX(14) >= 25 on the chart, OWN_TFS), so they
    make their own signals then, and every 1m-30m chart also shows the 1H
    signals (SOURCE_TF)
  * the daily trend (EMA20 vs EMA50 of daily closes) must agree, and the stop
    must be at least MIN_RISK_COST spreads wide
  * TP1 at 0.75R (close a third, stop to entry), TP2 at 3R: about 62-65% of
    trades end in profit instead of 56-61% with TP1 at 1R; profit per trade
    stays the same on BTC and is about a quarter lower on gold
  * EDGE: trend on BTC and gold, LIT on gold only; EUR and London showed no
    lasting edge, so they give no signals

Stops and targets (trend, lit): stop beyond the last swing, PART closed at
TP1 = TP1_R with the stop moved to entry, the rest closed at TP2 = TP2_R.
Only closed candles are used, so a signal never repaints.
"""
import hashlib
import math

TF_SEC = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}
HTF_TFS = ("1m", "5m", "15m", "30m")
H4_TFS = ("1m", "5m", "15m", "30m", "1h")       # charts that must also follow the H4 trend
# timeframe whose signals each chart shows: the long backtest found no edge below 1H,
# so 1m-30m charts show the 1H signals; 1D charts show none
SOURCE_TF = {"1m": "1h", "5m": "1h", "15m": "1h", "30m": "1h", "1h": "1h", "4h": "4h"}
# 5m/15m trend signals of their own, only when ADX(14) on the chart is at least this (backtest
# Dec 2 2026, with spreads and the daily trend: gold 5m +0.05R, 15m +0.06R, BTC 5m +0.08R,
# 15m +0.09R per trade, 61-70% of trades in profit; without it all four lose)
OWN_TFS = {"5m": 25, "15m": 25}
OWN_ADX = {("btc", "5m"): 18}           # BTC 5m: ADX >= 18 kept its edge with 2-3x the signals
                                        # (+0.03R, 63%, ~16 a month, every year positive); gold 5m lost below 25


def own_adx(symbol, tf):
    """ADX(14) a 5m/15m chart needs for its own trend signals (None: no own signals)."""
    return OWN_ADX.get((symbol, tf), OWN_TFS.get(tf))
# volume profile: a close beyond the previous UTC day's value area (70% of its volume), on 1.5x the
# average volume, with the daily and H4 trend. Backtest Dec 2 2026 (with spreads): BTC 15m
# +0.10R per trade, 61% in profit, ~8 a month, both halves and 4 of 5 years positive; gold 5m/15m
# and BTC 5m showed no edge, and buying/selling the value area edges (rejection) lost everywhere
VP_MARKETS = {("btc", "15m")}
VP_STEP_BP = 5                            # profile row height: 5 basis points of the day's open
VP_VALUE_AREA = 0.70
EDGE = {"trend": ("btc", "xau"), "lit": ("xau",), "london": (), "pb": ("xau",)}   # markets with a backtested edge
CHASE_ATR = 1.25                                  # max distance of the entry from EMA20, in ATR
COST = {"xau": 0.35, "btc": 25.0, "eur": 0.0001}        # spread paid on every trade, in price units
COST_PCT = {"btc": 0.0003, "xau": 0.0001}   # ... as a share of the price (the backtest's spreads)


def cost_at(symbol, price):
    """Spread at this price: BTC's spread in dollars moves with its price."""
    if symbol in COST_PCT and price:
        return COST_PCT[symbol] * price
    return COST.get(symbol, 0)


def cost_fn(symbol):
    """The spread as a function of the price, for the signal rules: each signal's minimum stop
    (MIN_RISK_COST spreads) is measured with the spread at ITS OWN entry price.

    RESEARCH-ONLY OPT-IN (PR #14), a look-ahead correction, not a refactor. Before, every rule
    used one spread, the one at the NEWEST price (cost_at(symbol, newest close)), so the minimum stop
    of a signal given days ago depended on today's price: a later price could add or remove an older
    signal (a repaint on the live chart, a look-ahead in backtests). Premium signal eligibility
    therefore DIFFERS from the previous implementation for every signal whose stop lies between
    MIN_RISK_COST x the spread at its own price and MIN_RISK_COST x the spread at the newest price
    (gold and BTC: the spread is a share of the price, COST_PCT), and a signal let in or kept out
    that way can change the signals after it. It matters when the price level has moved since the
    signal and stops sit near the floor (a quiet market); on ordinary history it often changes
    nothing. The /analyze rule (EMA/MACD/RSI) does not use this filter and is unchanged.
    Production compute/all_signals default to the legacy spread. Research callers may explicitly use
    research_per_entry_cost=True. Pinned by tests/test_engine_no_lookahead.py."""
    return lambda price: cost_at(symbol, price)


def _cost(cost, price):
    return cost(price) if callable(cost) else cost
STRONG_ADX = 25                           # "+" signals: trend strength ADX(14) at the signal candle
TP1_R = 0.75             # first target, in R: close PART of the trade there and move the stop to entry
TP2_R = 3.0              # final target, in R
PART = 1 / 3             # share of the trade closed at TP1
MIN_RISK_COST = 10       # skip trades whose stop is closer than this many spreads (0 = off)
NOTES = {
    "eur": "EURUSD дээр сигнал гаргахгүй: 2016–2026 оны туршилтад энэ стратеги spread-ийн дараа ашиг өгөөгүй.",
    "london": "London стратегийн сигнал түр зогссон: 2020–2026 оны туршилтад тогтвортой ашиг өгөөгүй.",
    "lit": "LIT сигнал зөвхөн XAUUSD дээр: BTC дээр 2015–2026 оны туршилтад ашиг өгөөгүй.",
    "1d": "1D дээр сигнал гаргахгүй. Сигнал 1H, 4H дээр гарна; 1m–30m график дээр 1H сигнал харагдана.",
}


def outcome_r(result):
    """R of a finished trend/LIT trade (before the spread)."""
    return {"SL": -1.0, "BE": PART * TP1_R, "TP2": PART * TP1_R + (1 - PART) * TP2_R}.get(result)


def targets(entry, d, risk):
    """[TP1, halfway, TP2] price levels."""
    return [entry + d * risk * TP1_R, entry + d * risk * (TP1_R + TP2_R) / 2, entry + d * risk * TP2_R]


def rules():
    """Exit rules, for the chart and the alerts."""
    return {"tp1_r": TP1_R, "tp2_r": TP2_R, "part": round(PART, 4)}


# ------------------------------------------------------------------ indicators
def ema(values, period):
    a = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(a * v + (1 - a) * out[-1])
    return out


def rsi(values, period=14):
    out = [None] * len(values)
    if len(values) <= period:
        return out
    g = l = 0.0
    for i in range(1, period + 1):
        d = values[i] - values[i - 1]
        g += max(d, 0)
        l += max(-d, 0)
    g /= period
    l /= period

    def val():
        if g == 0 and l == 0:
            return 50.0
        if l == 0:
            return 100.0
        return 100 - 100 / (1 + g / l)

    out[period] = val()
    for i in range(period + 1, len(values)):
        d = values[i] - values[i - 1]
        g = (g * (period - 1) + max(d, 0)) / period
        l = (l * (period - 1) + max(-d, 0)) / period
        out[i] = val()
    return out


def atr(p, period=14):
    tr = [
        (max(c["h"] - c["l"], abs(c["h"] - p[i - 1]["c"]), abs(c["l"] - p[i - 1]["c"])) if i else c["h"] - c["l"])
        for i, c in enumerate(p)
    ]
    out = [None] * len(p)
    s = 0.0
    for i in range(len(p)):
        s += tr[i]
        if i >= period:
            s -= tr[i - period]
        if i >= period - 1:
            out[i] = s / period
    return out


def adx(p, period=14):
    """Wilder's ADX; None until enough candles."""
    n = len(p)
    out = [None] * n
    if n < 2 * period + 1:
        return out
    tr, pdm, mdm = [0.0] * n, [0.0] * n, [0.0] * n
    for i in range(1, n):
        up = p[i]["h"] - p[i - 1]["h"]
        dn = p[i - 1]["l"] - p[i]["l"]
        pdm[i] = up if up > dn and up > 0 else 0.0
        mdm[i] = dn if dn > up and dn > 0 else 0.0
        tr[i] = max(p[i]["h"] - p[i]["l"], abs(p[i]["h"] - p[i - 1]["c"]), abs(p[i]["l"] - p[i - 1]["c"]))
    atr_s = sum(tr[1:period + 1])
    p_s = sum(pdm[1:period + 1])
    m_s = sum(mdm[1:period + 1])
    dx = []
    for i in range(period, n):
        if i > period:
            atr_s = atr_s - atr_s / period + tr[i]
            p_s = p_s - p_s / period + pdm[i]
            m_s = m_s - m_s / period + mdm[i]
        pdi = 100 * p_s / atr_s if atr_s else 0.0
        mdi = 100 * m_s / atr_s if atr_s else 0.0
        dx.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0)
        k = len(dx)
        if k == period:
            out[i] = sum(dx) / period
        elif k > period:
            out[i] = (out[i - 1] * (period - 1) + dx[-1]) / period
    return out


def js_round(v, d=1):
    """Math.round(v*10^d)/10^d like the browser (halves round up)."""
    f = 10 ** d
    return math.floor(v * f + 0.5) / f


# ------------------------------------------------------------------ H1 filter
def build_htf(h, span=3600):
    if not h or len(h) < 60:
        return None
    cl = [c["c"] for c in h]
    e20, e50 = ema(cl, 20), ema(cl, 50)
    return {"t": [c["t"] for c in h], "span": span,
            "dir": [0 if i < 50 else (1 if e20[i] > e50[i] else -1) for i in range(len(h))]}


def htf_dir_at(t, H):
    if not H:
        return 0
    span = H.get("span", 3600)
    lo, hi, k = 0, len(H["t"]) - 1, -1
    while lo <= hi:                         # last higher-timeframe candle closed by time t
        m = (lo + hi) >> 1
        if H["t"][m] + span <= t:
            k = m
            lo = m + 1
        else:
            hi = m - 1
    return 0 if k < 0 else H["dir"][k]


# ------------------------------------------------------------------ stops and trade management
def structure_stop(p, i, d, atr_val, entry=None):
    if entry is None:
        entry = p[i]["c"]
    ext = math.inf if d > 0 else -math.inf
    for k in range(max(0, i - 9), i + 1):
        ext = min(ext, p[k]["l"]) if d > 0 else max(ext, p[k]["h"])
    a = atr_val or abs(p[i]["h"] - p[i]["l"]) or 1
    dist = (entry - (ext - d * 0.25 * a)) * d
    dist = min(max(dist, 0.75 * a), 3.5 * a)
    return entry - d * dist


def manage_trade(p, i, d, entry, sl, tps):
    """SL = -1R; BE = PART at TP1, the rest back at entry; TP2 = PART at TP1 + the rest at TP2."""
    stop, half = sl, False
    for j in range(i + 1, len(p)):
        c = p[j]
        if (c["l"] <= stop) if d > 0 else (c["h"] >= stop):        # stop first (conservative)
            res = "BE" if half else "SL"
            return {"result": res, "r": outcome_r(res), "exit": j}
        if not half and ((c["h"] >= tps[0]) if d > 0 else (c["l"] <= tps[0])):
            half = True
            stop = entry
        if half and ((c["h"] >= tps[2]) if d > 0 else (c["l"] <= tps[2])):
            return {"result": "TP2", "r": outcome_r("TP2"), "exit": j}
    return {"result": "TP1" if half else "open", "r": None, "exit": len(p)}


# ------------------------------------------------------------------ strategies
def trend_signals(p, tf, H=None, active=True, H4=None, chase=None, cost=0.0, D1=None, closed=False,
                  min_adx=None):
    """H: H1 trend, H4: H4 trend, D1: daily trend (build_htf), chase: max |close - EMA20| in ATR
    (None = off), cost: the spread, in price (trades with a stop under MIN_RISK_COST spreads are
    skipped), closed: the last candle is closed too (otherwise it is taken as still forming),
    min_adx: only when ADX(14) at the signal candle is at least this (None = off)."""
    n = len(p)
    use_h = H is not None and tf in HTF_TFS
    use_h4 = H4 is not None and tf in H4_TFS
    sec = TF_SEC[tf]
    if n < 60:
        return []
    cl = [c["c"] for c in p]
    e20, e50, e26 = ema(cl, 20), ema(cl, 50), ema(cl, 26)
    m = [x - y for x, y in zip(ema(cl, 12), e26)]
    sg = ema(m, 9)
    r = rsi(cl)
    at = atr(p)
    ax = adx(p) if min_adx else None
    ev = []
    last = prev = None
    busy_until = -1
    for i in range(50, n if closed else n - 1):     # closed candles only
        if r[i] is None or at[i] is None:
            prev = None
            continue
        side = None
        if e20[i] > e50[i] and m[i] > sg[i] and 50 < r[i] < 75:
            side = "BUY"
        elif e20[i] < e50[i] and m[i] < sg[i] and 25 < r[i] < 50:
            side = "SELL"
        rising = side is not None and side != prev
        prev = side
        if not rising:
            continue
        if not active and side == last and i <= busy_until:
            continue
        d = 1 if side == "BUY" else -1
        if use_h:
            hd = htf_dir_at(p[i]["t"] + sec, H)
            if hd != 0 and hd != d:
                continue
        if use_h4:                                  # the bigger trend must agree too
            hd = htf_dir_at(p[i]["t"] + sec, H4)
            if hd != 0 and hd != d:
                continue
        if D1 is not None and htf_dir_at(p[i]["t"] + sec, D1) != d:
            continue                                # only with the daily trend
        if chase is not None and abs(cl[i] - e20[i]) > chase * at[i]:
            continue                                # price ran away from EMA20: do not chase it
        if ax is not None and (ax[i] is None or ax[i] < min_adx):
            continue                                # no clear trend on this chart
        entry = p[i]["c"]
        sl = structure_stop(p, i, d, at[i])
        risk = abs(entry - sl)
        if MIN_RISK_COST and risk < MIN_RISK_COST * _cost(cost, entry):
            continue                                # the spread would eat too much of this small stop
        last = side
        tps = targets(entry, d, risk)
        mt = manage_trade(p, i, d, entry, sl, tps)
        busy_until = mt["exit"]
        ev.append({"i": i, "side": side, "dir": d, "entry": entry, "sl": sl, "tps": tps,
                   "result": mt["result"], "r": mt["r"], "exit": mt["exit"]})
    return ev


# ------------------------------------------------------------------ pullback (gold 5m/15m)
# Dec 5 2026: more day-trade signals. With the daily and 1H trend (4H not against them), a short
# dip on the chart: RSI(2) under PB_RSI for BUY (over 100 - PB_RSI for SELL); structure stop, the
# usual exits, one trade at a time. Backtest (bt/scalp_rsi2b.py, bt/pb_guard.py, gold, spread
# 0.01% taken off), 5m (RSI2 < 5) 2024-26 and 15m (< 10) 2022-26 together: 1.6/day, +0.10R a
# trade, both halves positive, worst drawdown -19R; median trade 20 min (5m) / 50 min (15m), stop
# ~0.15% of price. Without the daily trend: 2.5/day but drawdowns to -34R, and Dec 4 2026 had ten
# stopped BUYs in a row while gold fell $110 against the daily trend, so the daily trend is required.
# BTC lost money with it (-0.02 to -0.07R), so gold only.
PB_RSI = {"5m": 5, "15m": 15}
# Dec 7 2026, after the team study (bt/team, validated on the hidden Sep-Nov 2026 data with entries
# at the next candle's open, as a trader acting on the alert gets them): the structure stop sat at
# its 0.75 ATR floor on most dips and was under the 10-spread minimum 70% of the time on 5m, and the
# old edge came mostly from filling at the dip candle's close (gold's closes bounce back). A stop of
# 2 ATR(14) keeps those signals: 5m (site exits) research +0.05R both halves, hidden months +0.13R
# (161 trades); 15m with RSI(2) < 15 and one target at 1.5R (out at the UTC day's end if neither
# is hit): research +0.06 / +0.12R, hidden months +0.11R (128 trades).
PB_STOP_ATR = 2.0
PB_TARGET_R = {"15m": 1.5}


def manage_fixed(p, i, d, entry, sl, target):
    """All out at the target or the stop (the stop first within a candle), otherwise at the close of
    the UTC day's last candle. result: "TP2" (target), "SL", "TIME" (day's end) or "open"."""
    risk = abs(entry - sl) or 1e-9
    day = p[i]["t"] // 86400
    for k in range(i + 1, len(p)):
        c = p[k]
        if (c["l"] <= sl) if d > 0 else (c["h"] >= sl):
            return {"result": "SL", "r": -1.0, "exit": k}
        if (c["h"] >= target) if d > 0 else (c["l"] <= target):
            return {"result": "TP2", "r": (target - entry) * d / risk, "exit": k}
        if k + 1 < len(p) and p[k + 1]["t"] // 86400 != day:
            return {"result": "TIME", "r": (c["c"] - entry) * d / risk, "exit": k}
    return {"result": "open", "r": None, "exit": len(p)}


def pb_signals(p, tf, H, H4=None, cost=0.0, closed=False, D1=None):
    """Pullback signals (see PB_RSI). H: 1H trend, H4: 4H trend, D1: daily trend (build_htf)."""
    if tf not in PB_RSI:
        return []
    return _pullbacks(p, tf, H, H4, D1, cost, closed, PB_RSI[tf], "with", PB_TARGET_R.get(tf))


def _pullbacks(p, tf, H, H4, D1, cost, closed, lo, d1_mode, target_r):
    """RSI(2) dips with the 1H trend (4H not against it); d1_mode "with": only with the daily trend,
    "not_with": only when the daily trend does not agree (the fast gold signals), "any": no daily
    filter. Stop 2 ATR; site exits, or one target at target_r R (out at the UTC day's end)."""
    n = len(p)
    if n < 60 or H is None or (D1 is None and d1_mode != "any"):
        return []
    sec = TF_SEC[tf]
    cl = [c["c"] for c in p]
    r2, at = rsi(cl, 2), atr(p)
    ev, busy = [], -1
    for i in range(60, n if closed else n - 1):     # closed candles only
        if i <= busy or r2[i] is None or at[i] is None:
            continue
        t = p[i]["t"] + sec
        d = htf_dir_at(t, H)
        if d == 0:
            continue
        h4 = htf_dir_at(t, H4) if H4 else 0
        if h4 and h4 != d:
            continue
        if d1_mode != "any" and (htf_dir_at(t, D1) == d) != (d1_mode == "with"):
            continue
        if not (r2[i] < lo if d > 0 else r2[i] > 100 - lo):
            continue
        entry = cl[i]
        sl = entry - d * PB_STOP_ATR * at[i]
        risk = abs(entry - sl)
        if not risk or (MIN_RISK_COST and risk < MIN_RISK_COST * _cost(cost, entry)):
            continue
        if target_r:
            tgt = entry + d * target_r * risk
            tps, mode = [tgt, tgt, tgt], "fixed"
            mt = manage_fixed(p, i, d, entry, sl, tgt)
        else:
            tps, mode = targets(entry, d, risk), "site"
            mt = manage_trade(p, i, d, entry, sl, tps)
        busy = mt["exit"]
        ev.append({"i": i, "side": "BUY" if d > 0 else "SELL", "dir": d, "entry": entry, "sl": sl, "tps": tps,
                   "result": mt["result"], "r": mt["r"], "exit": mt["exit"], "exit_mode": mode})
    return ev


# ------------------------------------------------------------------ fast signals (⚡)
# Dec 8 2026, the owner's choice: more signals than the validated ones, knowing they did not pass.
# They show as "⚡ 5m" / "⚡ 15m", can be switched off in the settings, and carry their real record
# (next-open entries, spread off, all data to Nov 2026; bt/loose2.py):
#   gold 5m / 15m: RSI(2) < 10 pullbacks with the 1H trend (4H not against) when the daily trend does
#     NOT agree (the validated pullbacks cover the rest): -0.05R / -0.03R a signal, 8.8 / 3.2 a week
#   BTC 5m: the trend signal without the daily filter: +0.04R, 4.6 a week
#   BTC 15m: RSI(2) < 5 pullbacks with the 1H trend (4H not against), no daily filter: +0.03R, 8.8 a week
FAST = {("xau", "5m"): ("pb", 10, "not_with"), ("xau", "15m"): ("pb", 10, "not_with"),
        ("btc", "5m"): ("trend", None, None), ("btc", "15m"): ("pb", 5, "any")}


def fast_signals(symbol, p, tf, H1, H4, D1, cost=0.0, closed=False):
    how = FAST.get((symbol, tf))
    if not how:
        return []
    if how[0] == "trend":
        return trend_signals(p, tf, H1, True, H4=H4, chase=CHASE_ATR, cost=cost, D1=None, closed=closed,
                             min_adx=own_adx(symbol, tf) or 25)
    return _pullbacks(p, tf, H1, H4, D1, cost, closed, how[1], how[2], None)


# ------------------------------------------------------------------ volume-level breakout (BTC 15m)
# Dec 7 2026 (team study bt/team/liquidity, validated on the hidden Sep-Nov 2026 data with next-open
# entries: research +0.07 / +0.13R, hidden months +0.12R on 42 trades, 0.36 signals a day). It
# replaces the value-area breakout (vp_signals) on BTC 15m, which it contains.
# Levels of the day, from the previous full trading day: its value-area high/low (day_profiles) and
# its high/low. BUY when a close crosses above VAH or the high, SELL below VAL or the low, on volume
# at least VLB_VOL x the average of the same time-of-day candle over the last VLB_DAYS days; the
# first such cross per level and side a day, and only with the daily trend. Site exits.
VLB_MARKETS = {("btc", "15m")}
VLB_VOL = 1.5
VLB_DAYS = 20


def vlb_signals(p, tf, D1, cost=0.0, closed=False):
    n = len(p)
    if n < 60 or D1 is None:
        return []
    sec = TF_SEC[tf]
    last = n if closed else n - 1                    # closed candles only
    base, hist = [None] * n, {}
    for i, c in enumerate(p):                        # same time-of-day volume over the previous days
        hv = hist.setdefault((c["t"] % 86400) // sec, [])
        if len(hv) >= VLB_DAYS:
            base[i] = sum(hv[-VLB_DAYS:]) / VLB_DAYS
        hv.append(c.get("v") or 0.0)
    starts = [i for i in range(n) if i == 0 or p[i]["t"] // 86400 != p[i - 1]["t"] // 86400]
    ends = starts[1:] + [n]
    days = [p[i]["t"] // 86400 for i in starts]
    full = 86400 // sec
    prof = day_profiles(p, sec)
    found = set()
    for k in range(1, len(days)):
        s, e = starts[k], min(ends[k], last)
        m = k - 1                                     # the previous full trading day
        while m > 0 and ends[m] - starts[m] < 0.5 * full and days[k] - days[m] <= 4:
            m -= 1
        if ends[m] - starts[m] < 0.5 * full or days[k] - days[m] > 4:
            continue
        lv = []
        pr = prof.get(days[m])
        if pr:
            lv += [(pr[1], 1), (pr[2], -1)]
        s0, e0 = starts[k - 1], ends[k - 1]
        lv.append((max(max(c["h"] for c in p[starts[m]:ends[m]]), max(c["h"] for c in p[s0:e0])), 1))
        lv.append((min(min(c["l"] for c in p[starts[m]:ends[m]]), min(c["l"] for c in p[s0:e0])), -1))
        for x, d in lv:
            for i in range(max(s, 30), e):
                if base[i] is None or (p[i].get("v") or 0) < VLB_VOL * base[i]:
                    continue
                if (p[i - 1]["c"] <= x < p[i]["c"]) if d > 0 else (p[i - 1]["c"] >= x > p[i]["c"]):
                    if htf_dir_at(p[i]["t"] + sec, D1) == d:
                        found.add((i, d))
                    break                             # one try per level and side a day
    at = atr(p)
    ev, busy = [], -1
    for i, d in sorted(found):
        if i <= busy or at[i] is None:
            continue
        entry = p[i]["c"]
        sl = structure_stop(p, i, d, at[i])
        risk = abs(entry - sl)
        if not risk or (MIN_RISK_COST and risk < MIN_RISK_COST * _cost(cost, entry)):
            continue
        tps = targets(entry, d, risk)
        mt = manage_trade(p, i, d, entry, sl, tps)
        busy = mt["exit"]
        ev.append({"i": i, "side": "BUY" if d > 0 else "SELL", "dir": d, "entry": entry, "sl": sl, "tps": tps,
                   "result": mt["result"], "r": mt["r"], "exit": mt["exit"], "exit_mode": "site"})
    return ev


def day_profiles(p, sec):
    """{UTC day: (poc, vah, val)} for each complete day of candles: volume spread evenly over each
    candle's range in rows of VP_STEP_BP, POC = busiest row, value area = 70% of the volume around it."""
    days = {}
    for c in p:
        days.setdefault(c["t"] // 86400, []).append(c)
    full = 86400 // sec
    out = {}
    for d, cs in days.items():
        if len(cs) < 0.8 * full and len(days) > 1 and d == min(days):
            continue                                # the window starts in the middle of this day
        step = cs[0]["o"] * VP_STEP_BP / 10000
        vol = {}
        for c in cs:
            if not c.get("v"):
                continue
            lo, hi = math.floor(c["l"] / step), math.floor(c["h"] / step)
            share = c["v"] / (hi - lo + 1)
            for b in range(lo, hi + 1):
                vol[b] = vol.get(b, 0.0) + share
        if not vol:
            continue
        tot = sum(vol.values())
        poc = max(vol, key=vol.get)
        lo = hi = poc
        acc = vol[poc]
        while acc < VP_VALUE_AREA * tot:
            up, dn = vol.get(hi + 1, 0.0), vol.get(lo - 1, 0.0)
            if up == 0 and dn == 0 and hi - lo > 4000:
                break
            if up >= dn:
                hi += 1
                acc += up
            else:
                lo -= 1
                acc += dn
        out[d] = ((poc + .5) * step, (hi + 1) * step, lo * step)
    return out


def vp_signals(p, tf, H4=None, D1=None, cost=0.0, closed=False):
    """Value-area breakout: the first close beyond the previous day's VAH (BUY) / VAL (SELL) that day,
    on at least 1.5x the 20-candle average volume, with the daily and H4 trend (both required)."""
    n, sec = len(p), TF_SEC[tf]
    if n < 60 or D1 is None or H4 is None:
        return []
    prof = day_profiles(p, sec)
    at = atr(p)
    ev, used = [], set()
    for i in range(30, n if closed else n - 1):
        c, b = p[i], p[i - 1]
        day = c["t"] // 86400
        pr = prof.get(day - 1)
        if pr is None or at[i] is None:
            continue
        _, vah, val = pr
        avgv = sum(x.get("v") or 0 for x in p[i - 20:i]) / 20 or 1e-9
        for d, lvl in ((1, vah), (-1, val)):
            if (day, d) in used:
                continue
            if not ((d > 0 and b["c"] <= lvl < c["c"]) or (d < 0 and b["c"] >= lvl > c["c"])):
                continue
            if (c.get("v") or 0) < 1.5 * avgv:
                continue
            used.add((day, d))                      # one try per side and day
            tc = c["t"] + sec
            if htf_dir_at(tc, D1) != d or htf_dir_at(tc, H4) != d:
                continue
            entry = c["c"]
            sl = structure_stop(p, i, d, at[i])
            risk = abs(entry - sl)
            if MIN_RISK_COST and risk < MIN_RISK_COST * _cost(cost, entry):
                continue
            tps = targets(entry, d, risk)
            mt = manage_trade(p, i, d, entry, sl, tps)
            ev.append({"i": i, "side": "BUY" if d > 0 else "SELL", "dir": d, "entry": entry, "sl": sl,
                       "tps": tps, "result": mt["result"], "r": mt["r"], "exit": mt["exit"]})
    return ev


def _utc_hour(t):
    return int(t // 3600) % 24


def london_signals(p, tf):
    sec, n = TF_SEC.get(tf), len(p)
    ev, ranges = [], []
    if not sec or sec > 3600 or n < 30:
        return ev, ranges
    day = lambda i: int(p[i]["t"] // 86400)           # noqa: E731
    R = {}
    for i in range(n):
        if p[i]["t"] + sec > day(i) * 86400 + 7 * 3600:  # candle must finish before 07 UTC
            continue
        d = day(i)
        rr = R.get(d)
        if rr is None:
            rr = R[d] = {"hi": -math.inf, "lo": math.inf, "from": i, "to": i, "used": False, "sig": None}
        rr["hi"] = max(rr["hi"], p[i]["h"])
        rr["lo"] = min(rr["lo"], p[i]["l"])
        rr["to"] = i
    for i in range(n - 1):                              # closed candles only
        h = _utc_hour(p[i]["t"])
        rg = R.get(day(i))
        if not rg or rg["used"] or h < 7 or h >= 12 or not (rg["hi"] > rg["lo"]):
            continue
        d = 1 if p[i]["c"] > rg["hi"] else (-1 if p[i]["c"] < rg["lo"] else 0)
        if not d:
            continue
        rg["used"] = True
        rg["sig"] = i
        entry = p[i]["c"]
        sl = (rg["hi"] + rg["lo"]) / 2
        risk = abs(entry - sl)
        if not risk > 0:
            continue
        tps = [entry + d * risk * k for k in (1, 2, 3)]
        result, hit, r, exit_i = "open", 0, None, n
        for j in range(i + 1, n):
            exit_i = j
            if day(j) != day(i) or _utc_hour(p[j]["t"]) >= 16:
                r = (p[j]["o"] - entry) * d / risk
                result = "TP2" if hit >= 2 else "TIME"
                if hit >= 2:
                    r = 2
                break
            loss_hit = p[j]["l"] <= sl if d > 0 else p[j]["h"] >= sl
            if loss_hit:
                result = "TP2" if hit >= 2 else "SL"
                r = 2 if hit >= 2 else -1
                break
            while hit < 3 and (p[j]["h"] >= tps[hit] if d > 0 else p[j]["l"] <= tps[hit]):
                hit += 1
            if hit >= 2:
                result = "TP3" if hit == 3 else "TP2"
                r = 2
                break
        else:
            exit_i = n                                  # still open
        ev.append({"i": i, "side": "BUY" if d > 0 else "SELL", "dir": d, "entry": entry, "sl": sl,
                   "tps": tps, "result": result, "r": r, "exit": exit_i})
    for rg in R.values():
        free_to = int(min(n - 1, rg["to"] + js_round(5 * 3600 / sec, 0)))
        to = rg["sig"] if rg["sig"] is not None else free_to
        ranges.append({"from": rg["from"], "to": int(to), "hi": rg["hi"], "lo": rg["lo"],
                       "sig": rg["sig"], "free_to": free_to})
    return ev, ranges


def lit_signals(p, tf, H=None, active=True, K=3, H4=None, chase=None, cost=0.0, D1=None, closed=False):
    """chase: max |close - EMA20| in ATR at the confirmation candle (None = off), D1: daily trend,
    closed: the last candle is closed too (otherwise it is taken as still forming)."""
    n = len(p)
    ev, marks = [], []
    if n < 60:
        return ev, marks
    sec = TF_SEC[tf]
    use_h = H is not None and tf in HTF_TFS
    use_h4 = H4 is not None and tf in H4_TFS
    at = atr(p)
    e20 = ema([c["c"] for c in p], 20)
    hi_p, lo_p = [], []                                 # confirmed swing points
    setup = None
    busy_until = -1
    for i in range(2 * K, n if closed else n - 1):      # closed candles only
        c = i - K                                       # pivot candidate confirmed at i
        is_h = is_l = True
        for k in range(c - K, c + K + 1):
            if k == c:
                continue
            if p[k]["h"] >= p[c]["h"]:
                is_h = False
            if p[k]["l"] <= p[c]["l"]:
                is_l = False
        if is_h:
            hi_p.append({"i": c, "v": p[c]["h"], "used": False})
        if is_l:
            lo_p.append({"i": c, "v": p[c]["l"], "used": False})
        a = at[i]
        if a is None:
            continue
        # confirmation of an open setup
        if setup:
            if i - setup["at"] > 8:
                setup = None
            else:
                s = setup
                s["ext"] = min(s["ext"], p[i]["l"]) if s["dir"] > 0 else max(s["ext"], p[i]["h"])
                if (p[i]["c"] > s["trig"]) if s["dir"] > 0 else (p[i]["c"] < s["trig"]):
                    setup = None
                    d = s["dir"]
                    side = "BUY" if d > 0 else "SELL"
                    if not active and i <= busy_until:
                        continue
                    if use_h:
                        hd = htf_dir_at(p[i]["t"] + sec, H)
                        if hd != 0 and hd != d:
                            continue
                    if use_h4:
                        hd = htf_dir_at(p[i]["t"] + sec, H4)
                        if hd != 0 and hd != d:
                            continue
                    if D1 is not None and htf_dir_at(p[i]["t"] + sec, D1) != d:
                        continue                    # only with the daily trend
                    if chase is not None and abs(p[i]["c"] - e20[i]) > chase * a:
                        continue                    # price ran away from EMA20: do not chase it
                    entry = p[i]["c"]
                    dist = (entry - (s["ext"] - d * 0.1 * a)) * d
                    dist = min(max(dist, 0.5 * a), 3.5 * a)
                    sl = entry - d * dist
                    if MIN_RISK_COST and dist < MIN_RISK_COST * _cost(cost, entry):
                        continue                    # the spread would eat too much of this small stop
                    tps = targets(entry, d, dist)
                    mt = manage_trade(p, i, d, entry, sl, tps)
                    busy_until = mt["exit"]
                    ev.append({"i": i, "side": side, "dir": d, "entry": entry, "sl": sl, "tps": tps,
                               "result": mt["result"], "r": mt["r"], "exit": mt["exit"]})
                    marks.append({"from": s["li"], "to": s["si"], "price": s["lvl"], "dir": d})
                    continue
        # new liquidity sweep on this candle
        recent_lo = [q for q in lo_p if i - 40 <= q["i"] < i - 1][-3:][::-1]
        for q in recent_lo:
            if p[i]["l"] < q["v"] and p[i]["c"] > q["v"] and q["v"] - p[i]["l"] <= 1.5 * a and not q["used"]:
                trig = -math.inf
                for k in range(max(q["i"], i - 6), i + 1):
                    trig = max(trig, p[k]["h"])
                q["used"] = True
                setup = {"dir": 1, "at": i, "si": i, "li": q["i"], "lvl": q["v"], "ext": p[i]["l"], "trig": trig}
                break
        if setup and setup["at"] == i:
            continue
        recent_hi = [q for q in hi_p if i - 40 <= q["i"] < i - 1][-3:][::-1]
        for q in recent_hi:
            if p[i]["h"] > q["v"] and p[i]["c"] < q["v"] and p[i]["h"] - q["v"] <= 1.5 * a and not q["used"]:
                trig = math.inf
                for k in range(max(q["i"], i - 6), i + 1):
                    trig = min(trig, p[k]["l"])
                q["used"] = True
                setup = {"dir": -1, "at": i, "si": i, "li": q["i"], "lvl": q["v"], "ext": p[i]["h"], "trig": trig}
                break
    return ev, marks


def stats(ev, cost):
    done = [e for e in ev if e["r"] is not None]
    cum = peak = dd = 0.0
    wins = 0
    for e in done:
        risk = abs(e["entry"] - e["sl"]) or 1
        r = e["r"] - cost / risk                      # spread is paid on every trade
        if r > 0:
            wins += 1
        cum += r
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    return {"n": len(done), "wins": wins, "rate": (wins / len(done) * 100) if done else 0,
            "total": js_round(cum), "dd": js_round(dd)}


# ------------------------------------------------------------------ public entry point
def visible(symbol, tf, strategy, t, share):
    """Whether a plan that sees `share` of all signals sees this one.
    The choice is a hash of the signal, so it never changes between refreshes,
    does not depend on how good the signal is, and a cheaper plan's signals are
    always a subset of a dearer plan's."""
    if share >= 1:
        return True
    h = hashlib.sha256(f"{symbol}|{tf}|{strategy}|{int(t)}".encode()).digest()
    return int.from_bytes(h[:4], "big") / 2 ** 32 < share


def _chart_index(points, sec, close_t, span):
    """Index of the chart candle that closes when a `span`-second signal candle closes at
    `close_t` (or the last chart candle inside that signal candle); None if there is none."""
    lo, hi, k = 0, len(points) - 1, -1
    while lo <= hi:
        m = (lo + hi) >> 1
        if points[m]["t"] + sec <= close_t:
            k = m
            lo = m + 1
        else:
            hi = m - 1
    if k < 0 or points[k]["t"] < close_t - span:
        return None
    return k


def fair_value_gaps(p, upto, look=150):
    """Unfilled three-candle gaps (FVG) before candle `upto`: [{"lo", "hi", "dir"}], newest first.
    dir 1: gap left by a move up (support below price), -1: by a move down (resistance above)."""
    out = []
    for k in range(max(1, upto - look), upto - 1):
        a, c = p[k - 1], p[k + 1]
        if c["l"] > a["h"]:
            lo, hi, d = a["h"], c["l"], 1
        elif c["h"] < a["l"]:
            lo, hi, d = c["h"], a["l"], -1
        else:
            continue
        later = p[k + 2:upto + 1]
        if d > 0 and any(x["l"] <= lo for x in later):
            continue                                # filled
        if d < 0 and any(x["h"] >= hi for x in later):
            continue
        out.append({"lo": lo, "hi": hi, "dir": d, "t": p[k]["t"]})
    return out[::-1]


def setup_state(points, tf, symbol, h1=None, h4=None, d1=None, last=None):
    """Plain-language heads-up before a trend signal: which way signals may come, which rules are
    met now, and where price may pull back to (EMA20, unfilled gap, previous day's value area).
    `last`: the newest signal on the chart (to tell when one is already open)."""
    n = len(points)
    if n < 60:
        return None
    sec = TF_SEC[tf]
    i = n - 2                                           # the last closed candle
    tc = points[i]["t"] + sec
    cl = [c["c"] for c in points]
    e20, e50 = ema(cl, 20), ema(cl, 50)
    mc = [x - y for x, y in zip(ema(cl, 12), ema(cl, 26))]
    sg = ema(mc, 9)
    r, at, ax = rsi(cl), atr(points), adx(points)
    if r[i] is None or at[i] is None:
        return None
    D1 = build_htf(d1, 86400) if d1 else None
    H4 = build_htf(h4, 14400) if h4 and tf in H4_TFS else None
    H1 = build_htf(h1) if h1 and tf in HTF_TFS else None
    dd = htf_dir_at(tc, D1) if D1 else 0
    word = {1: "өсөх ↑", -1: "буурах ↓", 0: "тодорхойгүй"}
    checks = [{"ok": dd != 0, "text": f"Өдрийн тренд: {word[dd]}"}]
    agree = dd != 0
    for name, H in (("H4", H4), ("H1", H1)):
        if H is None:
            continue
        hd = htf_dir_at(tc, H)
        ok = dd != 0 and hd in (0, dd)
        agree = agree and ok
        checks.append({"ok": ok, "text": f"{name} тренд: {word[hd]}" + ("" if ok or dd == 0 else " (өдрийнхтэй зөрж байна)")})
    side = "BUY" if dd > 0 else "SELL" if dd < 0 else None
    res = {"side": side if agree else None, "stage": "wait", "checks": checks, "zones": [],
           "price": cl[i], "ema20": e20[i], "adx": None if ax[i] is None else round(ax[i], 1), "need_adx": None}
    if last and last.get("result") in ("open", "TP1"):
        res["stage"] = "open"
    if not agree:
        res["headline"] = "Тренд зөрж байна: шинэ сигнал хүлээхгүй, арилжаа хийхгүй."
        return res
    pb = pb_state(points, tf, symbol, i, tc, h1, h4)
    if pb and pb["side"] == side:
        res["pb"] = pb
        checks.append({"ok": pb["ready"], "text": pb["text"]})
    d = dd
    need = own_adx(symbol, tf)
    if need:
        res["need_adx"] = need
        ok = ax[i] is not None and ax[i] >= need
        checks.append({"ok": ok, "text": f"Тренд хүч ADX {ax[i] or 0:.0f} (хэрэгтэй {need}+)" +
                       ("" if ok else f": сул, энэ {tf}-ийн сигнал гарахгүй, 1H сигнал гарч болно")})
    ema_ok = (e20[i] - e50[i]) * d > 0
    macd_ok = (mc[i] - sg[i]) * d > 0
    rsi_ok = (50 < r[i] < 75) if d > 0 else (25 < r[i] < 50)
    dist = abs(cl[i] - e20[i]) / at[i]
    near = dist <= CHASE_ATR
    checks.append({"ok": ema_ok, "text": "EMA20 " + (">" if d > 0 else "<") + " EMA50" + ("" if ema_ok else ": хараахан биш")})
    checks.append({"ok": macd_ok, "text": "MACD " + ("дээшээ" if d > 0 else "доошоо") + (" эргэсэн" if macd_ok else " эргээгүй")})
    checks.append({"ok": rsi_ok, "text": f"RSI {r[i]:.0f} (" + ("50–75" if d > 0 else "25–50") + " хэрэгтэй)"})
    checks.append({"ok": near, "text": f"Үнэ EMA20-оос {dist:.1f} ATR" + ("" if near else ": хэт хол, хөөж орохгүй")})
    # where price may pull back to before the next signal: unfilled gaps and the previous day's value area
    gaps = [g for g in fair_value_gaps(points, i) if (g["lo"] > cl[i] if d < 0 else g["hi"] < cl[i])]
    gaps = sorted(gaps, key=lambda g: abs((g["lo"] + g["hi"]) / 2 - cl[i]))[:2]
    res["zones"] = [{"kind": "FVG", "lo": g["lo"], "hi": g["hi"]} for g in gaps]
    if sec <= 3600:
        prof = day_profiles(points, sec).get(tc // 86400 - 1)
        if prof:
            for name, v in zip(("POC", "VAH", "VAL"), prof):
                if (v > cl[i]) if d < 0 else (v < cl[i]):
                    res["zones"].append({"kind": name, "lo": v, "hi": v})
    pull = "өгсөж" if d < 0 else "уруудаж"
    f2 = lambda v: f"{v:,.2f}"                          # noqa: E731
    where = [f"EMA20 ({f2(e20[i])})"] + [f"gap {f2(z['lo'])}–{f2(z['hi'])}" for z in res["zones"] if z["kind"] == "FVG"] \
        + [f"{z['kind']} {f2(z['lo'])}" for z in res["zones"] if z["kind"] != "FVG"][:1]
    if res["stage"] == "open":
        res["headline"] = f"{last['side']} сигнал нээлттэй. Шинийг нь энэ арилжаа хаагдсаны дараа хүлээнэ."
    elif need and (ax[i] or 0) < need and tf != "1h":
        res["stage"] = "weak"
        res["headline"] = f"{side} талдаа, гэхдээ тренд сул (ADX {ax[i] or 0:.0f}). {tf} сигнал хүлээгдэхгүй; 1H сигнал гарвал энд харагдана."
    elif not ema_ok:
        res["stage"] = "counter"
        res["headline"] = (f"Өдрийн тренд {side} талдаа, гэхдээ {tf} дээр одоо эсрэгээрээ хөдөлж байна. "
                           f"EMA20 EMA50-ыг {'доош' if d < 0 else 'дээш'} огтлоход {side} сигнал гарч эхэлнэ.")
    elif not near:
        res["stage"] = "far"
        res["headline"] = f"{side} талдаа, гэхдээ үнэ хэт холдсон. Үнэ {pull} " + " / ".join(where[:2]) + f" орчим очиход {side} сигнал гарах магадлалтай."
    elif not macd_ok:
        res["stage"] = "ready"
        res["headline"] = f"⚠️ {side} сигнал ойрхон: MACD " + ("дээш" if d > 0 else "доош") + f" эргэхэд {side} гарна. Үнэ " + " / ".join(where[:2]) + f" орчим {pull} очвол илүү сайн entry."
    elif rsi_ok:
        res["stage"] = "late"
        res["headline"] = f"{side} хөдөлгөөн явагдаж байна. Шинэ сигнал дараагийн pullback-ийн дараа: үнэ {pull} " + " / ".join(where[:2]) + " орчим очоод эргэхэд."
    else:
        res["headline"] = f"{side} талдаа. RSI {r[i]:.0f}: " + ("50–75" if d > 0 else "25–50") + f" болоход {side} сигнал гарч болно; хүлээ."
    if res.get("pb") and res["stage"] != "open":       # gold 5m/15m: the pullback signal may come first
        res["headline"] += " " + res["pb"]["headline"]
        if res["pb"]["ready"]:
            res["stage"] = "ready"
    return res


def pb_state(points, tf, symbol, i, tc, h1, h4):
    """Heads-up for the pullback signal (PB_RSI): which way it can come and how far RSI(2) is."""
    if tf not in PB_RSI or not source_ok(symbol, tf, "pb") or not h1:
        return None
    H1, H4 = build_htf(h1), build_htf(h4, 14400) if h4 else None
    d = htf_dir_at(tc, H1)
    h = htf_dir_at(tc, H4) if H4 else 0
    r2 = rsi([c["c"] for c in points], 2)[i]
    if d == 0 or (h and h != d) or r2 is None:
        return {"side": None, "ready": False, "headline": "",
                "text": "PB: 1H, 4H тренд зөрж байна, pullback сигнал гарахгүй"}
    lo = PB_RSI[tf]
    side = "BUY" if d > 0 else "SELL"
    lvl = lo if d > 0 else 100 - lo
    ready = (r2 < lo + 15) if d > 0 else (r2 > 85 - lo)
    return {"side": side, "ready": ready, "rsi2": round(r2), "level": lvl,
            "text": f"PB {side}: 1H, 4H {'өсөх ↑' if d > 0 else 'буурах ↓'} · RSI(2) {r2:.0f} ({'<' if d > 0 else '>'}{lvl} болоход сигнал)",
            "headline": (f"⚠️ PB {side} ойрхон: үнэ бага зэрэг {'унаад' if d > 0 else 'өсөөд'} RSI(2) {lvl}-аас {'доош' if d > 0 else 'дээш'} орвол {tf} дээр {side} гарна."
                         if ready else
                         f"PB {side}: үнэ богино хугацаанд {'унаж' if d > 0 else 'өсөж'} RSI(2) {lvl}-аас {'доош' if d > 0 else 'дээш'} ороход {tf} дээр гарна (одоо {r2:.0f}).")}


def chart_profile(points, tf):
    """Previous-day POC / VAH / VAL for each day on intraday charts (levels to watch that day)."""
    sec = TF_SEC[tf]
    if sec > 3600 or not points:
        return []
    prof = day_profiles(points, sec)
    days = sorted({c["t"] // 86400 for c in points})
    return [{"from": d * 86400, "to": d * 86400 + 86400 - sec, "poc": round(prof[d - 1][0], 5),
             "vah": round(prof[d - 1][1], 5), "val": round(prof[d - 1][2], 5)} for d in days if d - 1 in prof]


def note_for(symbol, tf, strategy):
    """Why a chart gets no signals, or None if it gets them."""
    if strategy == "london":
        return NOTES["london"]
    if symbol not in EDGE.get(strategy, ()):
        return NOTES["eur"] if symbol == "eur" else NOTES.get(strategy)
    if tf not in SOURCE_TF:
        return NOTES["1d"]
    return None


def compute(points, tf, symbol, strategy, h1=None, share=1.0, h4=None, d1=None, *, research_per_entry_cost=False):
    """Signals for one chart, in real time; cheaper plans (`share` < 1) see only part
    of them. Candle indices are converted to candle times. h1/h4/d1: closed candles.
    1m-30m charts show the 1H signals (computed on h1, placed on the chart candle that
    closes with the 1H candle and followed on the chart's own candles); 5m/15m charts
    also have their own trend signals in a trending market (OWN_TFS)."""
    cost = cost_at(symbol, points[-1]["c"] if points else 0)      # for the stats
    rule_cost = cost_fn(symbol) if research_per_entry_cost else cost  # legacy default; research only opt-in
    sec = TF_SEC[tf]
    src = SOURCE_TF.get(tf)
    note = note_for(symbol, tf, strategy)
    t = lambda i: points[i]["t"]                       # noqa: E731
    out, keep_marks, rng = [], [], []
    if strategy == "london":                           # no signals: the Asian ranges stay on the chart
        if symbol == "xau":
            _, ranges = london_signals(points, tf)
            rng = [{"from": t(rg["from"]), "to": t(rg["free_to"]), "hi": rg["hi"], "lo": rg["lo"]} for rg in ranges]
        return {"events": [], "marks": [], "ranges": rng, "stats": stats([], cost), "note": note,
                "src": None, "rules": rules()}
    if note:
        return {"events": [], "marks": [], "ranges": [], "stats": stats([], cost), "note": note,
                "src": src, "rules": rules()}

    H4 = build_htf(h4, 14400) if h4 else None
    D1 = build_htf(d1, 86400) if d1 else None
    base = points if src == tf else (h1 or [])
    if D1 is None or (src in H4_TFS and H4 is None) or len(base) < 60:
        raise ValueError("not enough higher-timeframe candles for the signal filters")
    groups = []                                        # (candles, timeframe, events, swept levels)
    own = strategy == "trend" and tf in OWN_TFS
    if own:                                            # 5m/15m: their own signals in a trending market
        if not h1 or H4 is None or len(points) < 60:
            raise ValueError("not enough higher-timeframe candles for the signal filters")
        ev = trend_signals(points, tf, build_htf(h1), True, H4=H4, chase=CHASE_ATR, cost=rule_cost, D1=D1,
                           min_adx=own_adx(symbol, tf))
        groups.append((points, tf, ev, [], strategy))
    if strategy == "trend" and (symbol, tf) in VP_MARKETS:   # volume-profile breakouts
        groups.append((points, tf, vp_signals(points, tf, H4=H4, D1=D1, cost=rule_cost), [], "vp"))
    done = base is not points                          # h1 holds closed candles only: use the last one too
    if strategy == "lit":                              # the H1 filter is only for 1m-30m signals
        ev, marks = lit_signals(base, src, None, True, H4=H4, chase=CHASE_ATR, cost=rule_cost, D1=D1, closed=done)
    else:
        ev, marks = trend_signals(base, src, None, True, H4=H4, chase=CHASE_ATR, cost=rule_cost, D1=D1, closed=done), []
    groups.append((base, src, ev, marks, strategy))
    for base_c, gtf, ev, marks, kind in groups:
        span = TF_SEC[gtf]
        strength = adx(base_c)
        tb = lambda i, b=base_c: b[i]["t"]             # noqa: E731
        for k, e in enumerate(ev):
            if not visible(symbol, gtf, kind, tb(e["i"]), share):
                continue
            if gtf == tf:
                i, mt = e["i"], e
            else:                                      # place the 1H signal on this chart
                i = _chart_index(points, sec, tb(e["i"]) + span, span)
                if i is None:
                    continue
                mt = manage_trade(points, i, e["dir"], e["entry"], e["sl"], e["tps"])
            a = strength[e["i"]]
            out.append({"t": t(i), "tf": gtf, "kind": kind, "side": e["side"], "dir": e["dir"],
                        "entry": e["entry"], "sl": e["sl"], "tps": e["tps"],
                        "result": mt["result"], "r": mt["r"],
                        "exit_t": t(mt["exit"]) if mt["exit"] < len(points) else None,   # candle where the trade ended
                        "strong": bool(a is not None and a >= STRONG_ADX),
                        "adx": None if a is None else round(a, 1)})
            if marks:                                  # LIT: one swept level per signal
                m = marks[k]
                keep_marks.append({"from": tb(m["from"]), "to": tb(m["to"]), "price": m["price"], "dir": m["dir"]})
    out.sort(key=lambda e: e["t"])
    res = {"events": out, "marks": keep_marks, "ranges": [], "stats": stats(out, cost), "note": None,
           "src": src, "own": tf if own else None, "vp": strategy == "trend" and (symbol, tf) in VP_MARKETS,
           "rules": rules(), "profile": chart_profile(points, tf)}
    if strategy == "trend":
        try:
            res["setup"] = setup_state(points, tf, symbol, h1=h1, h4=h4, d1=d1, last=out[-1] if out else None)
        except Exception as exc:                        # a heads-up must never break the signals
            print("setup failed:", type(exc).__name__, exc)
    if src != tf and not own:                          # signals start where the 1H candles allow
        res["from"] = max(points[0]["t"], base[50]["t"] + TF_SEC[src] - sec) if points else None
    return res


# ------------------------------------------------------------------ one list of signals for every chart
# Dec 5 2026: no strategy picker and no per-timeframe signals any more. Every chart shows every
# signal of its market (trend 5m/15m/1H/4H, volume profile BTC 15m, LIT 1H/4H on gold), drawn on
# the chart candle where it was given and followed on its own timeframe's candles (as the alerts
# journal and the backtests do), so a signal has the same levels and result on every chart.
# Dec 5 2026 (day trading): 5m, 15m and 1H only; 4H signals (stops of 3-8%) are no longer shown,
# the 4H trend is still one of the filters.
# Dec 7 2026: only what held up with next-open entries (bt/team/validation). Removed: trend 5m and
# 1H (BTC, gold), trend 15m (gold), the old pullback (gold) and the value-area breakout (BTC 15m,
# replaced by vlb). Kept: BTC 15m trend and gold 1H LIT (passed the research years, too few hidden-
# month trades to confirm).
MARKET_SOURCES = {"btc": (("15m", "trend"), ("15m", "vlb"), ("5m", "fast"), ("15m", "fast")),
                  "xau": (("5m", "pb"), ("15m", "pb"), ("1h", "lit"), ("5m", "fast"), ("15m", "fast"))}
SOURCES = tuple(dict.fromkeys(s for v in MARKET_SOURCES.values() for s in v))
SOURCE_TFS = ("5m", "15m", "1h", "4h")         # candles fetched: the 4H ones for the filter
# How each kind of signal did (bt/port_check.py: these engine rules on all the data, Sep-Nov 2026
# included, entering at the next candle's open as a trader acting on the alert does, spread taken
# off): % of signals that hit the stop / TP1 then entry ("be") / TP2; for the 1.5R pullback (exit
# "fixed") % at the target ("tp2"), the stop and the UTC day's end ("time"); average R a signal,
# signals a week, median hours until closed.
HISTORY = {
    ("btc", "15m", "trend"): {"n": 150, "sl": 37, "be": 43, "tp2": 20, "avg": 0.13, "per_week": 0.7, "hours": 3.2},
    ("btc", "15m", "vlb"): {"n": 566, "sl": 41, "be": 40, "tp2": 19, "avg": 0.09, "per_week": 2.6, "hours": 5.5},
    ("xau", "5m", "pb"): {"n": 1396, "sl": 41, "be": 40, "tp2": 19, "avg": 0.08, "per_week": 12.2, "hours": 0.8},
    ("xau", "15m", "pb"): {"n": 2051, "sl": 43, "time": 22, "tp2": 35, "avg": 0.08, "per_week": 9.4, "hours": 2.5,
                           "exit": "fixed"},
    ("xau", "1h", "lit"): {"n": 115, "sl": 39, "be": 39, "tp2": 22, "avg": 0.18, "per_week": 0.4, "hours": 12},
    # fast (⚡): not validated, see FAST
    ("xau", "5m", "fast"): {"n": 1012, "sl": 41, "be": 46, "tp2": 13, "avg": -0.05, "per_week": 8.8, "hours": 0.8, "fast": True},
    ("xau", "15m", "fast"): {"n": 703, "sl": 40, "be": 48, "tp2": 13, "avg": -0.03, "per_week": 3.2, "hours": 3.0, "fast": True},
    ("btc", "5m", "fast"): {"n": 532, "sl": 37, "be": 48, "tp2": 15, "avg": 0.04, "per_week": 4.6, "hours": 1.7, "fast": True},
    ("btc", "15m", "fast"): {"n": 1917, "sl": 41, "be": 42, "tp2": 17, "avg": 0.03, "per_week": 8.8, "hours": 3.2, "fast": True},
}
TF_LABEL = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1H", "4h": "4H", "1d": "1D"}


# ⚡ fast signals are not used live (site, push, Telegram): research/backtest_costs.py found them
# losing after spread, slippage and commission (XAU 5m/15m, Sep 2024 - Nov 2026). fast_signals and
# their research stay; True brings them back.
LIVE_FAST = False


def source_ok(symbol, tf, kind):
    """Whether this market gets signals of this kind on this timeframe (validated edge only)."""
    if kind == "fast" and not LIVE_FAST:
        return False
    return (tf, kind) in MARKET_SOURCES.get(symbol, ())


def source_label(tf, kind):
    return {"trend": TF_LABEL[tf], "vp": "VP", "vlb": "VP", "lit": "LIT " + TF_LABEL[tf], "pb": "PB " + TF_LABEL[tf],
            "fast": "⚡" + TF_LABEL[tf]}[kind]


def source_labels(symbol):
    """Short names of the signals a market gets, for the chart: ["5m", "15m", "VP", "1H", ...]."""
    return [source_label(tf, kind) for tf, kind in SOURCES if source_ok(symbol, tf, kind)]


def history(symbol):
    """HISTORY of a market's signals by label: {"5m": {...}, "VP": {...}}."""
    return {source_label(tf, kind): HISTORY[symbol, tf, kind] for tf, kind in SOURCES
            if source_ok(symbol, tf, kind) and (symbol, tf, kind) in HISTORY}


def all_signals(symbol, data, *, research_per_entry_cost=False):
    """Every signal of one market. data: {"5m", "15m", "1h", "4h": candles, the last one may still
    be forming; "1d": closed daily candles}. Times are those of each signal's own candles; a trade is
    followed on its own candles up to the newest (forming) one."""
    D1 = build_htf(data.get("1d"), 86400)
    if D1 is None:
        raise ValueError("not enough daily candles for the signal filters")
    p1, p4 = data.get("1h") or [], data.get("4h") or []
    H1 = build_htf(p1[:-1])                        # closed candles only (the filters never repaint)
    H4 = build_htf(p4[:-1], 14400)
    out = []
    for tf, kind in SOURCES:
        p = data.get(tf)
        if not source_ok(symbol, tf, kind) or not p or len(p) < 60:
            continue
        if (tf in HTF_TFS and H1 is None) or (tf in H4_TFS and H4 is None):
            raise ValueError(f"not enough higher-timeframe candles for the {tf} filters")
        cost = cost_fn(symbol) if research_per_entry_cost else cost_at(symbol, p[-1]["c"])
        marks = []
        if kind == "trend":
            ev = trend_signals(p, tf, H1, True, H4=H4, chase=CHASE_ATR, cost=cost, D1=D1,
                               min_adx=own_adx(symbol, tf))
        elif kind == "vp":
            ev = vp_signals(p, tf, H4=H4, D1=D1, cost=cost)
        elif kind == "pb":
            ev = pb_signals(p, tf, H1, H4=H4, cost=cost, D1=D1)
        elif kind == "vlb":
            ev = vlb_signals(p, tf, D1, cost=cost)
        elif kind == "fast":
            ev = fast_signals(symbol, p, tf, H1, H4, D1, cost=cost)
        else:
            ev, marks = lit_signals(p, tf, None, True, H4=H4, chase=CHASE_ATR, cost=cost, D1=D1)
        strength = adx(p)
        for k, e in enumerate(ev):
            a = strength[e["i"]]
            s = {"t": p[e["i"]]["t"], "tf": tf, "kind": kind, "side": e["side"], "dir": e["dir"],
                 "entry": e["entry"], "sl": e["sl"], "tps": e["tps"], "result": e["result"], "r": e["r"],
                 "exit_t": p[e["exit"]]["t"] if e["exit"] < len(p) else None,
                 "strong": bool(a is not None and a >= STRONG_ADX), "adx": None if a is None else round(a, 1),
                 "exit_mode": e.get("exit_mode", "site")}
            if marks:                                  # LIT: the swept level of this signal
                m = marks[k]
                s["mark"] = {"from": p[m["from"]]["t"], "to": p[m["to"]]["t"], "price": m["price"], "dir": m["dir"]}
            out.append(s)
    out.sort(key=lambda s: s["t"] + TF_SEC[s["tf"]])  # in the order they were given
    return out


def place(t, span, points, sec):
    """Index of the chart candle (`sec` seconds) on which something in the `span`-second candle that
    starts at `t` is drawn: the chart candle closing with it (smaller chart timeframes) or the one it
    falls in (bigger ones). None if the chart has no candle there."""
    end = t + span
    target = end - min(sec, span)
    lo, hi, k = 0, len(points) - 1, -1
    while lo <= hi:
        m = (lo + hi) >> 1
        if points[m]["t"] <= target:
            k = m
            lo = m + 1
        else:
            hi = m - 1
    if k < 0 or points[k]["t"] + sec <= t or points[k]["t"] >= end:
        return None
    return k


def chart_signals(sigs, points, tf, symbol, share=1.0):
    """all_signals() placed on one chart, as a plan that sees `share` of them sees them.
    Returns (events, LIT marks); event times are chart candle times."""
    sec = TF_SEC[tf]
    ev, marks = [], []
    if not points:
        return ev, marks
    for s in sigs:
        if not visible(symbol, s["tf"], s["kind"], s["t"], share):
            continue
        span = TF_SEC[s["tf"]]
        i = place(s["t"], span, points, sec)
        if i is None:
            continue
        exit_t = None
        if s["exit_t"] is not None:
            j = place(s["exit_t"], span, points, sec)
            if j is None:                              # a gap in the chart: the next candle there is
                j = next((k for k in range(i, len(points)) if points[k]["t"] >= s["exit_t"]), len(points) - 1)
            exit_t = points[max(i, j)]["t"]
        e = {k: s[k] for k in ("tf", "kind", "side", "dir", "entry", "sl", "tps", "result", "r", "strong", "adx",
                               "exit_mode")}
        e.update(t=points[i]["t"], exit_t=exit_t, sig_t=s["t"], _o=s["t"] + span)
        ev.append(e)
        if "mark" in s:
            marks.append(s["mark"])
    ev.sort(key=lambda e: (e["t"], e["_o"]))
    for e in ev:
        del e["_o"]
    return ev, marks


def compute_all(points, tf, symbol, sigs, share=1.0, h1=None, h4=None, d1=None, heads_up=True):
    """Result of /signals for one chart with every signal of the market (all_signals).
    h1/h4/d1: closed candles, for the heads-up card (heads_up=False: none)."""
    cost = cost_at(symbol, points[-1]["c"] if points else 0)
    base = {"events": [], "marks": [], "ranges": [], "stats": stats([], cost), "rules": rules(),
            "sources": source_labels(symbol), "src": None, "own": None, "vp": False, "from": None}
    if not base["sources"]:
        return {**base, "note": NOTES["eur"] if symbol == "eur" else "Энэ зах зээл дээр сигнал гаргахгүй."}
    ev, marks = chart_signals(sigs, points, tf, symbol, share)
    res = {**base, "events": ev, "marks": marks, "stats": stats(ev, cost), "note": None,
           "stats_core": stats([e for e in ev if e["kind"] != "fast"], cost),
           "vp": "VP" in base["sources"], "profile": chart_profile(points, tf), "history": history(symbol)}
    if heads_up and tf in SOURCE_TF:                   # 1m-4h: heads-up before the next signal
        try:
            res["setup"] = setup_state(points, tf, symbol, h1=h1, h4=h4, d1=d1, last=ev[-1] if ev else None)
        except Exception as exc:                        # a heads-up must never break the signals
            print("setup failed:", type(exc).__name__, exc)
    return res
