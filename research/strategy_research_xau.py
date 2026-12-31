"""
XAUUSD strategy research: five strategies on the bt-data PROXY history (no XM data exists in the repo).
Research only: imports engine.py read-only, changes nothing in production, uses no network or database.

Run:  python research/strategy_research_xau.py <dir with xau_5m/15m/1h/4h.json.gz> [out.json]
Default out: research/strategy_research_xau_results.json

Strategies (rules in research/strategy_research_xau.md):
  1 trend      EMA20/EMA50 + RSI + MACD: engine.trend_signals exactly as engine.all_signals calls it
  2 ema9_21    EMA9/EMA21 cross + EMA200 side                 PROPOSED, NOT VALIDATED
  3 vwap_pb    VWAP pullback, VWAP reset 00:00 UTC daily      PROPOSED, NOT VALIDATED
  4 london     engine.london_signals (disabled in production)
  5 brk_retest prior-UTC-day high/low break, retest within 10 candles, rejection  PROPOSED, NOT VALIDATED

Two execution modes:
  native  - the engine's own function and exit, entry at the signal candle's CLOSE (only 1 and 4)
  next    - common simulator: entry at the NEXT candle's open, closed candles only, stop first when a
            candle touches stop and target, a gap through the stop fills at the open, no entry while the
            market is closed, one position at a time, trades still open at the data's end excluded.
Costs: round trip 0.62 USD/oz (spread 0.35 + 2 x 0.10 slippage + 0.07 commission, as
research/backtest_costs.py); net R = R - cost / |entry - stop|; stress at 1.5x and 2x.
"""
import gzip
import json
import math
import os
import random
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import engine as E  # noqa: E402
import history  # noqa: E402  (market-hours helpers only, no network at import)

DATA = sys.argv[1] if len(sys.argv) > 1 else "bt-data"
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                          "strategy_research_xau_results.json")
COST = 0.35 + 2 * 0.10 + 0.07          # 0.62 USD/oz round trip
STRESS = (1.0, 1.5, 2.0)
SEED = 20261216
BOOT = 2000
TFS = ("5m", "15m", "1h")
RETEST_N = 10                          # strategy 5: the retest must come within 10 candles after the break candle
VWAP_ANCHOR_UTC_SEC = 0                # strategy 3: VWAP resets at 00:00 UTC each day
VWAP_SLOPE = 12                        # strategy 3: VWAP slope look-back, bars
VWAP_MIN_BARS = 12                     # strategy 3: bars into the UTC day before a signal
D = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: E731


def market_closed(t):
    """Same rule as main.market_closed("xau", t) (main.py:586), without importing main."""
    if history._closed(t, 18):
        return True
    ny = datetime.fromtimestamp(t + history._ny_offset(t) * 3600, timezone.utc)
    return ny.weekday() < 5 and ny.hour == 17


def load(tf):
    rows = json.load(gzip.open(os.path.join(DATA, f"xau_{tf}.json.gz"), "rt"))
    sec = E.TF_SEC[tf]
    return [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]),
             "v": float(r[5] or 0)} for r in rows if int(r[0]) % sec == 0]


def daily(h1):
    b = {}
    for p in h1:
        b.setdefault(p["t"] // 86400 * 86400, []).append(p)
    return [{"t": t, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"],
             "v": sum(x["v"] for x in g)} for t, g in sorted(b.items())][:-1]


# ------------------------------------------------------------------ data quality
def day_volumes(p):
    dv, dz, dn = {}, {}, {}
    for c in p:
        d = c["t"] // 86400
        dv[d] = dv.get(d, 0.0) + c["v"]
        dz[d] = dz.get(d, 0) + (c["v"] <= 0)
        dn[d] = dn.get(d, 0) + 1
    return dv, dz, dn


def scale_breaks(p, k=10, ratio=20.0):
    """Days where the median daily volume of the next k days is >= ratio x (or <= 1/ratio) that of the
    previous k days: a change of venue, not of market activity."""
    dv, _, _ = day_volumes(p)
    days = sorted(dv)
    out, last = [], -99
    for j in range(k, len(days) - k):
        a = sorted(dv[d] for d in days[j - k:j])[k // 2]
        b = sorted(dv[d] for d in days[j:j + k])[k // 2]
        if a > 0 and b > 0 and (b / a >= ratio or a / b >= ratio) and j - last > k:
            out.append({"day": D(days[j] * 86400)[:10], "ratio_after_vs_before": round(b / a, 3)})
            last = j
    return out


def quality(tf, p, raw_n):
    sec = E.TF_SEC[tf]
    now = time.time()
    ts = [c["t"] for c in p]
    gaps, missing, longest = 0, 0, (0, None)
    for a, b in zip(ts, ts[1:]):
        if b - a <= sec:
            continue
        miss = sum(1 for t in range(a + sec, b, sec) if not market_closed(t))
        if miss:
            gaps += 1
            missing += miss
            if miss > longest[0]:
                longest = (miss, D(a + sec))
    expected = len(p) + missing
    zero = sum(1 for c in p if c["v"] <= 0)
    bad = sum(1 for c in p if not (c["l"] <= min(c["o"], c["c"]) <= max(c["o"], c["c"]) <= c["h"]))
    in_closed = sum(1 for c in p if market_closed(c["t"]) and market_closed(c["t"] + sec - 60))
    return {"tf": tf, "rows_in_file": raw_n, "bars": len(p), "from": D(ts[0]), "to": D(ts[-1]),
            "sorted": all(a < b for a, b in zip(ts, ts[1:])), "unique": len(set(ts)) == len(ts),
            "future_bars": sum(1 for t in ts if t + sec > now),
            "gaps_while_open": gaps, "missing_open_bars": missing,
            "missing_share": round(missing / expected, 4) if expected else None,
            "longest_gap_bars": longest[0], "longest_gap_at": longest[1],
            "bars_inside_closed_market": in_closed, "ohlc_inconsistent": bad,
            "zero_volume_share": round(zero / len(p), 4), "volume_scale_breaks": scale_breaks(p)}


# ------------------------------------------------------------------ common simulator (entry next open)
def manage(p, j0, d, entry, sl):
    """From candle j0 (the entry candle, entered at its open): stop first; TP1 (TP1_R) closes PART and
    moves the stop to entry; TP2 (TP2_R) closes the rest. A candle opening beyond the stop fills at
    its open. Returns (result, gross R, exit index) or None while still open."""
    risk = abs(entry - sl)
    tp1, tp2 = entry + d * risk * E.TP1_R, entry + d * risk * E.TP2_R
    stop, half = sl, False
    for j in range(j0, len(p)):
        c = p[j]
        hit = (c["l"] <= stop) if d > 0 else (c["h"] >= stop)
        if hit:
            fill = stop
            if j > j0 and ((c["o"] < stop) if d > 0 else (c["o"] > stop)):
                fill = c["o"]                                  # gapped through the stop
            rest = (fill - entry) * d / risk
            if half:
                return "BE", E.PART * E.TP1_R + (1 - E.PART) * rest, j
            return "SL", rest, j
        if not half and ((c["h"] >= tp1) if d > 0 else (c["l"] <= tp1)):
            half, stop = True, entry
        if half and ((c["h"] >= tp2) if d > 0 else (c["l"] <= tp2)):
            return "TP2", E.PART * E.TP1_R + (1 - E.PART) * E.TP2_R, j
    return None


def london_manage(p, j0, d, entry, sl, i_sig):
    """London exits as engine.london_signals (TPs 1/2/3R, out at 2R; stop = range midpoint; time exit at
    the open of the first candle at/after 16 UTC or of the next day), entry at the next open."""
    risk = abs(entry - sl)
    tps = [entry + d * risk * k for k in (1, 2, 3)]
    day0, hit = p[i_sig]["t"] // 86400, 0
    for j in range(j0, len(p)):
        c = p[j]
        if j > j0 and (c["t"] // 86400 != day0 or E._utc_hour(c["t"]) >= 16):
            return "TIME", (c["o"] - entry) * d / risk, j
        if (c["l"] <= sl) if d > 0 else (c["h"] >= sl):
            fill = c["o"] if j > j0 and ((c["o"] < sl) if d > 0 else (c["o"] > sl)) else sl
            return "SL", (fill - entry) * d / risk, j
        while hit < 3 and ((c["h"] >= tps[hit]) if d > 0 else (c["l"] <= tps[hit])):
            hit += 1
        if hit >= 2:
            return "TP2", 2.0, j
    return None


def run_next(p, tf, sigs, stop_fn, manager=None, min_risk=True):
    """sigs: [(i, d)] decided at candle i's close. stop_fn(i, d, entry) -> stop price.
    Returns trades and counts of skipped signals by reason."""
    sec = E.TF_SEC[tf]
    trades, skip, busy = [], {"no_next_bar": 0, "market_closed": 0, "position_open": 0, "bad_stop": 0,
                              "min_risk": 0, "still_open": 0}, -1
    for i, d in sigs:
        j = i + 1
        if j >= len(p) or p[j]["t"] != p[i]["t"] + sec:
            skip["no_next_bar"] += 1
            continue
        if market_closed(p[j]["t"]):
            skip["market_closed"] += 1
            continue
        if j <= busy:
            skip["position_open"] += 1
            continue
        entry = p[j]["o"]
        sl = stop_fn(i, d, entry)
        risk = (entry - sl) * d
        if not risk > 0:
            skip["bad_stop"] += 1
            continue
        if min_risk and risk < E.MIN_RISK_COST * E.cost_at("xau", entry):
            skip["min_risk"] += 1
            continue
        res = manager(p, j, d, entry, sl, i) if manager else manage(p, j, d, entry, sl)
        if res is None:
            skip["still_open"] += 1
            break
        result, r, x = res
        busy = x
        trades.append({"t": p[j]["t"], "d": d, "entry": entry, "sl": sl, "risk": abs(entry - sl),
                       "result": result, "r": r})
    return trades, skip


# ------------------------------------------------------------------ strategies
def s1_native(p, tf, H1, H4, D1):
    cost = E.cost_at("xau", p[-1]["c"])
    ev = E.trend_signals(p, tf, H1, True, H4=H4, chase=E.CHASE_ATR, cost=cost, D1=D1,
                         min_adx=E.own_adx("xau", tf))
    tr = [{"t": p[e["i"]]["t"] + E.TF_SEC[tf], "d": e["dir"], "entry": e["entry"], "sl": e["sl"],
           "risk": abs(e["entry"] - e["sl"]), "result": e["result"], "r": e["r"]} for e in ev if e["r"] is not None]
    return tr, {"signals": len(ev), "excluded_open_or_tp1_open": len(ev) - len(tr)}


def s1_next(p, tf, H1, H4, D1):
    """Same signal candles as engine.trend_signals (all its filters), entered at the next open."""
    cost = E.cost_at("xau", p[-1]["c"])
    ev = E.trend_signals(p, tf, H1, True, H4=H4, chase=E.CHASE_ATR, cost=cost, D1=D1,
                         min_adx=E.own_adx("xau", tf))
    at = E.atr(p)
    sigs = [(e["i"], e["dir"]) for e in ev]
    return run_next(p, tf, sigs, lambda i, d, en: E.structure_stop(p, i, d, at[i], entry=en))


def s2_signals(p):
    cl = [c["c"] for c in p]
    e9, e21, e200 = E.ema(cl, 9), E.ema(cl, 21), E.ema(cl, 200)
    out = []
    for i in range(200, len(p) - 1):
        if e9[i] > e21[i] and e9[i - 1] <= e21[i - 1] and cl[i] > e200[i]:
            out.append((i, 1))
        elif e9[i] < e21[i] and e9[i - 1] >= e21[i - 1] and cl[i] < e200[i]:
            out.append((i, -1))
    return out


def s2_next(p, tf):
    at = E.atr(p)
    return run_next(p, tf, s2_signals(p), lambda i, d, en: E.structure_stop(p, i, d, at[i], entry=en))


def bar_stop(p, at, i, d, entry):
    """Beyond candle i's extreme by 0.25 ATR, distance clamped to [0.75, 3.5] ATR (as structure_stop)."""
    a = at[i] or abs(p[i]["h"] - p[i]["l"]) or 1
    ext = p[i]["l"] if d > 0 else p[i]["h"]
    dist = min(max((entry - (ext - d * 0.25 * a)) * d, 0.75 * a), 3.5 * a)
    return entry - d * dist


def daily_vwap(p):
    """VWAP that resets at 00:00 UTC every day (candle times are UTC epoch seconds, so the UTC day is
    (t - VWAP_ANCHOR_UTC_SEC) // 86400). Returns (vwap per candle or None while the day has no volume yet,
    candle number within its UTC day, 1 = first candle at/after 00:00 UTC)."""
    vw, nb = [None] * len(p), [0] * len(p)
    cur, pv, vv, k = None, 0.0, 0.0, 0
    for i, c in enumerate(p):
        d = (c["t"] - VWAP_ANCHOR_UTC_SEC) // 86400
        if d != cur:
            cur, pv, vv, k = d, 0.0, 0.0, 0
        k += 1
        nb[i] = k
        pv += (c["h"] + c["l"] + c["c"]) / 3 * c["v"]
        vv += c["v"]
        vw[i] = pv / vv if vv > 0 else None
    return vw, nb


def s3_signals(p, tf):
    """Daily VWAP reset at 00:00 UTC (daily_vwap) on typical price x candle volume (PROXY venue volume). Volume gate per UTC day: zero-volume
    candles <= 20% and day volume within 1/20..20x the median of the previous 20 days."""
    dv, dz, dn = day_volumes(p)
    days = sorted(dv)
    ok_day = {}
    for k, d in enumerate(days):
        prev = sorted(dv[x] for x in days[max(0, k - 20):k])
        med = prev[len(prev) // 2] if prev else None
        ok_day[d] = (dz[d] / dn[d] <= 0.20 and med is not None and med > 0 and 1 / 20 <= dv[d] / med <= 20)
    vw, nb = daily_vwap(p)
    out, gated = [], 0
    for i in range(VWAP_SLOPE + 3, len(p) - 1):
        if nb[i] < VWAP_MIN_BARS or vw[i] is None or vw[i - VWAP_SLOPE] is None:
            continue
        if p[i - VWAP_SLOPE]["t"] // 86400 != p[i]["t"] // 86400:
            continue
        c = p[i]
        up = vw[i] > vw[i - VWAP_SLOPE] and all(vw[k] is not None and p[k]["c"] > vw[k] for k in range(i - 3, i))
        dn_ = vw[i] < vw[i - VWAP_SLOPE] and all(vw[k] is not None and p[k]["c"] < vw[k] for k in range(i - 3, i))
        d = 1 if (up and c["l"] <= vw[i] < c["c"]) else (-1 if (dn_ and c["h"] >= vw[i] > c["c"]) else 0)
        if not d:
            continue
        if not ok_day[c["t"] // 86400]:
            gated += 1
            continue
        out.append((i, d))
    return out, gated, sum(1 for d in days if not ok_day[d]), len(days)


def s3_next(p, tf):
    at = E.atr(p)
    sigs, gated, bad_days, n_days = s3_signals(p, tf)
    tr, skip = run_next(p, tf, sigs, lambda i, d, en: bar_stop(p, at, i, d, en))
    skip.update({"signals_dropped_by_volume_gate": gated, "days_failing_volume_gate": bad_days, "days": n_days})
    return tr, skip


def s4_native(p, tf):
    ev, _ = E.london_signals(p, tf)
    tr = [{"t": p[e["i"]]["t"] + E.TF_SEC[tf], "d": e["dir"], "entry": e["entry"], "sl": e["sl"],
           "risk": abs(e["entry"] - e["sl"]), "result": e["result"], "r": e["r"]} for e in ev if e["r"] is not None]
    return tr, {"signals": len(ev), "excluded_open": len(ev) - len(tr)}


def s4_next(p, tf):
    ev, ranges = E.london_signals(p, tf)
    mid = {e["i"]: e["sl"] for e in ev}
    sigs = [(e["i"], e["dir"]) for e in ev]
    return run_next(p, tf, sigs, lambda i, d, en: mid[i], manager=london_manage, min_risk=False)


def s5_signals(p, D1):
    """Level = previous UTC day's high / low (daily candles from 1h). First close beyond it that day =
    break; then within RETEST_N (= 10) candles after the break candle (same UTC day) a candle touching the level and closing back beyond
    it = signal. A close back through the level before the retest cancels it. One signal per level per day."""
    prev = {}
    for a, b in zip(D1, D1[1:]):
        if b["t"] - a["t"] <= 4 * 86400:                       # previous trading day (skips weekends)
            prev[b["t"] // 86400] = (a["h"], a["l"])
    out, state = [], {}
    for i in range(1, len(p) - 1):
        c = p[i]
        day = c["t"] // 86400
        lv = prev.get(day)
        if not lv:
            continue
        for key, level, d in (("H", lv[0], 1), ("L", lv[1], -1)):
            st = state.setdefault((day, key), {"broke": None, "done": False})
            if st["done"]:
                continue
            if st["broke"] is None:
                if (c["c"] > level) if d > 0 else (c["c"] < level):
                    st["broke"] = i
                continue
            if i - st["broke"] > RETEST_N:
                st["done"] = True
                continue
            if (c["c"] < level) if d > 0 else (c["c"] > level):
                st["done"] = True                              # failed break
                continue
            if (c["l"] <= level) if d > 0 else (c["h"] >= level):
                out.append((i, d))
                st["done"] = True
    return out


def s5_next(p, tf, D1):
    at = E.atr(p)
    return run_next(p, tf, s5_signals(p, D1), lambda i, d, en: bar_stop(p, at, i, d, en))


# ------------------------------------------------------------------ metrics
def net(tr, mult):
    return [t["r"] - COST * mult / t["risk"] for t in tr]


def boot_ci(xs, rng):
    if len(xs) < 30:
        return None
    n, means = len(xs), []
    for _ in range(BOOT):
        means.append(sum(xs[rng.randrange(n)] for _ in range(n)) / n)
    means.sort()
    return [round(means[int(0.025 * BOOT)], 4), round(means[int(0.975 * BOOT) - 1], 4)]


def metrics(tr, mult, rng, ci=False):
    xs = net(tr, mult)
    n = len(xs)
    if not n:
        return {"n": 0}
    gp, gl = sum(x for x in xs if x > 0), -sum(x for x in xs if x < 0)
    cum = peak = dd = 0.0
    for x in xs:
        cum += x
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    return {"n": n, "win_rate": round(sum(1 for x in xs if x > 0) / n, 4),
            "pf": round(gp / gl, 3) if gl else "N/A (no losses)", "total_r": round(sum(xs), 2),
            "expectancy": round(sum(xs) / n, 4), "max_dd_r": round(dd, 2),
            "false_signal_rate": round(sum(1 for t in tr if t["result"] == "SL") / n, 4),
            "ci95": boot_ci(xs, rng) if ci else "not computed (only for net 1x)", "median_risk_usd": round(sorted(t["risk"] for t in tr)[n // 2], 3)}


def evaluate(tr, rng):
    tr = sorted(tr, key=lambda t: t["t"])
    if not tr:
        return {"all": {"n": 0}}
    t0, t1 = tr[0]["t"], tr[-1]["t"]
    cut = t0 + (t1 - t0) * 0.6
    parts = {"all": tr, "is": [t for t in tr if t["t"] < cut], "oos": [t for t in tr if t["t"] >= cut]}
    res = {"period": [D(t0), D(t1)], "oos_from": D(cut)}
    for name, sub in parts.items():
        res[name] = {"gross": metrics(sub, 0.0, rng)}
        for m in STRESS:
            res[name][f"net_{m}x"] = metrics(sub, m, rng, ci=(m == 1.0))
    oos = parts["oos"]
    if oos:
        mid = oos[0]["t"] + (oos[-1]["t"] - oos[0]["t"]) / 2
        halves = [sum(net([t for t in oos if t["t"] < mid], 1.0)), sum(net([t for t in oos if t["t"] >= mid], 1.0))]
        months = {}
        for t, x in zip(oos, net(oos, 1.0)):
            k = D(t["t"])[:7]
            months[k] = months.get(k, 0.0) + x
        tot = sum(months.values())
        top = max(months.items(), key=lambda kv: kv[1])
        res["oos_halves_net_r"] = [round(h, 2) for h in halves]
        res["oos_top_month"] = {"month": top[0], "net_r": round(top[1], 2),
                                "share_of_total": round(top[1] / tot, 3) if tot > 0 else None}
    years = {}
    for t, x, g in zip(tr, net(tr, 1.0), net(tr, 0.0)):
        y = years.setdefault(D(t["t"])[:4], {"n": 0, "net_r": 0.0, "gross_r": 0.0, "risk": []})
        y["n"] += 1
        y["net_r"] += x
        y["gross_r"] += g
        y["risk"].append(t["risk"])
    res["years"] = {k: {"n": v["n"], "net_r": round(v["net_r"], 2), "gross_r": round(v["gross_r"], 2),
                        "net_exp": round(v["net_r"] / v["n"], 4), "median_risk_usd": round(sorted(v["risk"])[v["n"] // 2], 2)}
                    for k, v in sorted(years.items())}
    hours = {}
    for t, x in zip(tr, net(tr, 1.0)):
        hours.setdefault(E._utc_hour(t["t"]), []).append(x)
    res["hours_utc"] = {h: {"n": len(v), "expectancy": round(sum(v) / len(v), 4), "low_sample": len(v) < 30}
                        for h, v in sorted(hours.items())}
    return res


def verdict(res):
    o = res.get("oos", {})
    n = o.get("net_1.0x", {}).get("n", 0)
    a = res.get("all", {}).get("net_1.0x", {}).get("n", 0)
    if a < 100 or n < 100:
        return "Inconclusive (INSUFFICIENT SAMPLE: no performance conclusion)", [f"n all {a}, OOS {n} (< 100)"]
    m, s = o["net_1.0x"], o["net_1.5x"]
    gates = {
        "oos_n>=100": n >= 100,
        "oos_exp>0": m["expectancy"] > 0,
        "oos_ci_lo>0": bool(m["ci95"] and m["ci95"][0] > 0),
        "oos_pf>1": isinstance(m["pf"], str) or m["pf"] > 1,
        "survives_1.5x": s["expectancy"] > 0,
        "both_oos_halves>0": all(h > 0 for h in res["oos_halves_net_r"]),
        "no_month_majority": (res["oos_top_month"]["share_of_total"] or 1) <= 0.5,
    }
    failed = [k for k, v in gates.items() if not v]
    if not failed:
        return "Meets gates: forward shadow test candidate (XM confirmation still required)", []
    if m["expectancy"] <= 0:
        return "Negative after costs", failed
    return "Not supported by evidence", failed


# ------------------------------------------------------------------ main
def main():
    P, raw = {}, {}
    for tf in ("5m", "15m", "1h", "4h"):
        raw[tf] = len(json.load(gzip.open(os.path.join(DATA, f"xau_{tf}.json.gz"), "rt")))
        P[tf] = load(tf)
    P["1d"] = daily(P["1h"])
    out = {"data_dir_files": sorted(f for f in os.listdir(DATA) if f.startswith("xau_")),
           "cost_round_trip_usd_oz": COST, "seed": SEED, "bootstrap": BOOT, "data_label": "PROXY (no XM data)",
           "rules": {"vwap_reset": "00:00 UTC daily", "vwap_anchor_utc_sec": VWAP_ANCHOR_UTC_SEC,
                     "retest_max_candles_after_break": RETEST_N, "vwap_slope_bars": VWAP_SLOPE,
                     "vwap_min_bars_into_day": VWAP_MIN_BARS},
           "quality": {tf: quality(tf, P[tf], raw[tf]) for tf in ("5m", "15m", "1h", "4h")},
           "daily_from_1h": {"bars": len(P["1d"]), "from": D(P["1d"][0]["t"]), "to": D(P["1d"][-1]["t"])},
           "runs": {}}
    D1 = E.build_htf(P["1d"], 86400)
    H1 = E.build_htf(P["1h"])
    H4 = E.build_htf(P["4h"], 14400)
    jobs = []
    for tf in TFS:
        p = P[tf]
        jobs += [("1_trend_ema20_50_rsi_macd", "native_close", tf, lambda p=p, tf=tf: s1_native(p, tf, H1, H4, D1)),
                 ("1_trend_ema20_50_rsi_macd", "next_open", tf, lambda p=p, tf=tf: s1_next(p, tf, H1, H4, D1)),
                 ("2_ema9_21_ema200 (proposed)", "next_open", tf, lambda p=p, tf=tf: s2_next(p, tf)),
                 ("3_vwap_pullback (proposed)", "next_open", tf, lambda p=p, tf=tf: s3_next(p, tf)),
                 ("4_london_breakout", "native_close", tf, lambda p=p, tf=tf: s4_native(p, tf)),
                 ("4_london_breakout", "next_open", tf, lambda p=p, tf=tf: s4_next(p, tf)),
                 ("5_breakout_retest (proposed)", "next_open", tf, lambda p=p, tf=tf: s5_next(p, tf, P["1d"]))]
    for name, mode, tf, fn in jobs:
        tr, info = fn()
        rng = random.Random(f"{SEED}|{name}|{tf}|{mode}")   # own seed per run: CIs do not depend on run order
        res = evaluate(tr, rng)
        v, failed = verdict(res)
        res.update({"info": info, "verdict": v, "failed_gates": failed})
        out["runs"][f"{name} | {tf} | {mode}"] = res
        a, o = res["all"].get("net_1.0x", {}), res.get("oos", {}).get("net_1.0x", {})
        print(f"{name:30} {tf:4} {mode:12} n {a.get('n', 0):5}  exp {a.get('expectancy', 'N/A')!s:>8}  "
              f"OOS n {o.get('n', 0):5} exp {o.get('expectancy', 'N/A')!s:>8}  -> {v}", flush=True)
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
