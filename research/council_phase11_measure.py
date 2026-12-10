"""
Phase 1.1 measurements for the Trading Council research. Research only: nothing here is used by
the website, and it changes no signal rule.

Run: python research/council_phase11_measure.py <dir with xau_5m/15m/1h/4h.json.gz> [out.json]
(the files are on the bt-data branch; the same data as research/backtest_costs.py)

What it measures (FREQUENCY and OVERLAP only, no profit/loss, no win rates):
  A. The existing engine's intraday XAU signals (engine.all_signals, as the site runs them) as the
     base set of intraday trades, and how many would survive the proposed "Jones-style" filters:
       A1 daily close vs 200-day SMA (several variants), A2 reward/risk to the nearest structural
       level (4H swing) at 2R / 3R / 5R, A3 both together. Trades per week before and after.
  B. Independence of the price-based "agent" states: simple, clearly labelled PROXIES (they are not
     the agents, which do not exist yet), evaluated on every closed 15m candle:
       soros_proxy   daily close vs 50-day SMA AND 20-day slope of that SMA in the same direction
       ptj_proxy     daily close vs 200-day SMA
       brooks_proxy  15m: last 3 closes on the same side of EMA20 ("always-in" stand-in)
       raschke_proxy 15m: 3-10 oscillator vs its 16-period signal line
       analyze_rule  15m: the site's /analyze timeframe rule (EMA20/50, MACD, RSI band)
     -> pairwise agreement, correlation and how often each pair takes the same side.
  C. Setup overlap: a Holy-Grail-style trigger on 15m (ADX(14) > 30 and rising, touch of EMA20,
     entry above/below the prior bar) vs the engine's own 15m/5m signals in the same direction.
  D. Gold vs EURUSD daily-return correlation (if eur_1h.json.gz is present), to document why
     EURUSD is not a dollar index substitute.
Daily candles are built from 1H candles in UTC days (as backtest_costs.daily); only closed days
are used at each decision time.
"""
import bisect
import gzip
import json
import math
import os
import sys
from statistics import mean

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import engine as E  # noqa: E402

DATA = sys.argv[1] if len(sys.argv) > 1 else "bt-data"
OUT = sys.argv[2] if len(sys.argv) > 2 else None
WEEK = 7 * 86400


def load(name, tf):
    path = os.path.join(DATA, f"{name}_{tf}.json.gz")
    if not os.path.exists(path):
        return None
    rows = json.load(gzip.open(path, "rt"))
    sec = E.TF_SEC[tf]
    return [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]),
             "v": float(r[5] or 0)} for r in rows if int(r[0]) % sec == 0]


def daily(h1):
    b = {}
    for p in h1:
        b.setdefault(p["t"] // 86400 * 86400, []).append(p)
    return [{"t": t, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"]}
            for t, g in sorted(b.items())][:-1]


def sma(v, n):
    out, s = [None] * len(v), 0.0
    for i, x in enumerate(v):
        s += x
        if i >= n:
            s -= v[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def closed_day_index(dts, t):
    """Index of the newest daily candle whose day ended at or before t."""
    return bisect.bisect_right(dts, t - 86400) - 1


def pivots(p, L=3):
    hi, lo = [], []
    for i in range(L, len(p) - L):
        if all(p[i]["h"] >= p[j]["h"] for j in range(i - L, i + L + 1)):
            hi.append(i)
        if all(p[i]["l"] <= p[j]["l"] for j in range(i - L, i + L + 1)):
            lo.append(i)
    return hi, lo


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


# ----------------------------------------------------------------------------- A
def part_a(data, D):
    sigs = E.all_signals("xau", data)
    dts, dc = [d["t"] for d in D], [d["c"] for d in D]
    s200, s50 = sma(dc, 200), sma(dc, 50)
    p4 = data["4h"]
    t4 = [x["t"] for x in p4]
    hi4, lo4 = pivots(p4, 3)
    rows = []
    for s in sigs:
        t = s["t"] + E.TF_SEC[s["tf"]]           # decision time: the signal candle has closed
        k = closed_day_index(dts, t)
        if k < 0 or s200[k] is None:
            continue
        d, e, sl = s["dir"], s["entry"], s["sl"]
        risk = abs(e - sl)
        if not risk:
            continue
        above = dc[k] > s200[k]
        slope = s200[k] - s200[k - 20] if k >= 20 and s200[k - 20] is not None else 0.0
        # nearest structural level in the trade direction: a confirmed 4H swing (pivot confirmed 3 bars
        # later, so only pivots whose confirmation candle closed before t) within the last 120 4H bars
        j = bisect.bisect_right(t4, t - 4 * 14400) - 1         # pivot index must be <= j (confirmed)
        cand = []
        for idx in (hi4 if d > 0 else lo4):
            if idx > j:
                break
            if j - idx > 120:
                continue
            lvl = p4[idx]["h"] if d > 0 else p4[idx]["l"]
            if (lvl - e) * d > 0:
                cand.append(abs(lvl - e))
        rr = (min(cand) / risk) if cand else None              # None: no structure ahead (at/after a new extreme)
        rows.append({"t": t, "tf": s["tf"], "kind": s["kind"], "dir": d, "with200": (d > 0) == above,
                     "with200_slope": ((d > 0) == above) and ((slope > 0) == (d > 0)),
                     "with50": (d > 0) == (dc[k] > s50[k]) if s50[k] else None, "rr_struct": rr})
    n = len(rows)
    if not n:
        return {"n": 0}
    span_w = (rows[-1]["t"] - rows[0]["t"]) / WEEK
    out = {"base": {"signals": n, "first": rows[0]["t"], "last": rows[-1]["t"], "weeks": round(span_w, 1),
                    "per_week": round(n / span_w, 2),
                    "by_set": {k: sum(1 for r in rows if r["kind"] + " " + r["tf"] == k)
                               for k in sorted({r["kind"] + " " + r["tf"] for r in rows})}}}

    def keep(name, f):
        m = sum(1 for r in rows if f(r))
        out[name] = {"kept": m, "kept_pct": pct(m, n), "per_week": round(m / span_w, 2)}

    keep("A1_200d_side", lambda r: r["with200"])
    keep("A1b_200d_side_and_slope", lambda r: r["with200_slope"])
    keep("A1c_50d_side (comparison)", lambda r: r["with50"])
    out["A2_no_structure_ahead_pct"] = pct(sum(1 for r in rows if r["rr_struct"] is None), n)
    for x in (2, 3, 5):
        keep(f"A2_struct_rr>={x}", lambda r, x=x: r["rr_struct"] is not None and r["rr_struct"] >= x)
        keep(f"A2_struct_rr>={x}_or_no_structure", lambda r, x=x: r["rr_struct"] is None or r["rr_struct"] >= x)
    keep("A3_200d_and_rr>=5", lambda r: r["with200"] and r["rr_struct"] is not None and r["rr_struct"] >= 5)
    keep("A3_200d_and_rr>=3", lambda r: r["with200"] and r["rr_struct"] is not None and r["rr_struct"] >= 3)
    for side, dv in (("long", 1), ("short", -1)):
        g = [r for r in rows if r["dir"] == dv]
        out[f"by_direction_{side}"] = {"signals": len(g), "kept_by_200d_pct": pct(sum(1 for r in g if r["with200"]), len(g)),
                                       "kept_by_rr5_pct": pct(sum(1 for r in g if r["rr_struct"] is not None and r["rr_struct"] >= 5), len(g))}
    above = sum(1 for k in range(len(dc)) if s200[k] is not None and dc[k] > s200[k])
    out["days_above_200d_pct"] = pct(above, sum(1 for v in s200 if v is not None))
    rrs = sorted(r["rr_struct"] for r in rows if r["rr_struct"] is not None)
    if rrs:
        out["A2_struct_rr_quantiles"] = {q: round(rrs[int(q / 100 * (len(rrs) - 1))], 2) for q in (10, 25, 50, 75, 90)}
    return out


# ----------------------------------------------------------------------------- B
def osc310(cl):
    a, b = sma(cl, 3), sma(cl, 10)
    o = [None if x is None or y is None else x - y for x, y in zip(a, b)]
    first = next(i for i, x in enumerate(o) if x is not None)
    sig = [None] * first + sma(o[first:], 16)
    return o, sig


def analyze_sides(p):
    cl = [c["c"] for c in p]
    e20, e50 = E.ema(cl, 20), E.ema(cl, 50)
    m = [a - b for a, b in zip(E.ema(cl, 12), E.ema(cl, 26))]
    sg, r = E.ema(m, 9), E.rsi(cl)
    out = []
    for i in range(len(p)):
        s = 0
        if i >= 99 and r[i] is not None:
            if e20[i] > e50[i] and m[i] > sg[i] and 50 < r[i] < 70:
                s = 1
            elif e20[i] < e50[i] and m[i] < sg[i] and 30 < r[i] < 50:
                s = -1
        out.append(s)
    return out


def part_b(p15, D):
    dts, dc = [d["t"] for d in D], [d["c"] for d in D]
    s200, s50 = sma(dc, 200), sma(dc, 50)
    cl = [x["c"] for x in p15]
    e20 = E.ema(cl, 20)
    o, sg = osc310(cl)
    an = analyze_sides(p15)
    states = {k: [] for k in ("soros_proxy", "ptj_proxy", "brooks_proxy", "raschke_proxy", "analyze_rule")}
    for i in range(100, len(p15)):
        t = p15[i]["t"] + 900
        k = closed_day_index(dts, t)
        if k < 20 or s200[k] is None or s50[k - 20] is None or o[i] is None or sg[i] is None:
            continue
        slope50 = s50[k] - s50[k - 20]
        sor = 1 if dc[k] > s50[k] and slope50 > 0 else -1 if dc[k] < s50[k] and slope50 < 0 else 0
        ptj = 1 if dc[k] > s200[k] else -1
        side = [1 if cl[j] > e20[j] else -1 for j in (i - 2, i - 1, i)]
        bro = side[0] if side[0] == side[1] == side[2] else 0
        ras = 1 if o[i] > sg[i] else -1 if o[i] < sg[i] else 0
        for name, v in (("soros_proxy", sor), ("ptj_proxy", ptj), ("brooks_proxy", bro), ("raschke_proxy", ras),
                        ("analyze_rule", an[i])):
            states[name].append(v)
    names = list(states)
    n = len(states[names[0]])
    res = {"bars_15m": n, "nonzero_share_pct": {k: pct(sum(1 for v in states[k] if v), n) for k in names},
           "pairs": {}}
    for a in range(len(names)):
        for b in range(a + 1, len(names)):
            x, y = states[names[a]], states[names[b]]
            both = [(u, v) for u, v in zip(x, y) if u and v]
            same = sum(1 for u, v in both if u == v)
            mx, my = mean(x), mean(y)
            cov = sum((u - mx) * (v - my) for u, v in zip(x, y))
            vx = sum((u - mx) ** 2 for u in x)
            vy = sum((v - my) ** 2 for v in y)
            corr = cov / math.sqrt(vx * vy) if vx and vy else None
            res["pairs"][f"{names[a]} ~ {names[b]}"] = {
                "corr": None if corr is None else round(corr, 3),
                "both_have_a_side_pct": pct(len(both), n),
                "same_side_when_both_pct": pct(same, len(both))}
    return res


# ----------------------------------------------------------------------------- C
def part_c(data, p15):
    cl = [x["c"] for x in p15]
    e20, a = E.ema(cl, 20), E.adx(p15)
    trig = []
    for i in range(30, len(p15) - 1):
        if a[i] is None or a[i - 1] is None or a[i] <= 30 or a[i] <= a[i - 1]:
            continue
        up = cl[i] > e20[i] and p15[i]["l"] <= e20[i]          # pullback touches EMA20 in an uptrend
        dn = cl[i] < e20[i] and p15[i]["h"] >= e20[i]
        nxt = p15[i + 1]
        if up and nxt["h"] > p15[i]["h"]:
            trig.append((nxt["t"], 1))
        elif dn and nxt["l"] < p15[i]["l"]:
            trig.append((nxt["t"], -1))
    sigs = [s for s in E.all_signals("xau", data) if s["tf"] in ("15m", "5m")]
    st = sorted((s["t"], s["dir"], s["kind"] + " " + s["tf"]) for s in sigs)
    ts = [x[0] for x in st]
    first, last = (st[0][0], st[-1][0]) if st else (0, 0)
    trig = [x for x in trig if first <= x[0] <= last]
    hit = 0
    for t, d in trig:
        k0, k1 = bisect.bisect_left(ts, t - 4 * 3600), bisect.bisect_right(ts, t + 4 * 3600)
        if any(st[k][1] == d for k in range(k0, k1)):
            hit += 1
    rev = 0
    tt = [x[0] for x in trig]
    for t, d, _ in st:
        k0, k1 = bisect.bisect_left(tt, t - 4 * 3600), bisect.bisect_right(tt, t + 4 * 3600)
        if any(trig[k][1] == d for k in range(k0, k1)):
            rev += 1
    return {"holy_grail_style_triggers_15m": len(trig), "engine_signals_5m_15m": len(st),
            "hg_with_same_dir_engine_signal_within_4h_pct": pct(hit, len(trig)),
            "engine_with_same_dir_hg_within_4h_pct": pct(rev, len(st)),
            "window": [first, last]}


# ----------------------------------------------------------------------------- E
def part_e(data):
    """Stop distance of the live intraday signals vs the round-trip cost of backtest_costs.py."""
    rt = 0.35 + 2 * 0.10 + 0.07
    out = {"round_trip_cost_usd_per_oz": round(rt, 2)}
    for tf in ("5m", "15m"):                     # a one-bar "signal bar" stop: bar range + 0.02
        rg = sorted(x["h"] - x["l"] + 0.02 for x in data[tf][-60000:] if x["h"] > x["l"])
        med = rg[len(rg) // 2]
        out[f"signal_bar_stop_{tf}"] = {"bars": len(rg), "median_usd": round(med, 2),
                                        "cost_as_pct_of_median": round(rt / med * 100, 1),
                                        "cost_ge_20pct_share_pct": pct(sum(1 for x in rg if rt / x >= 0.2), len(rg))}
    sigs = E.all_signals("xau", data)
    for tf in ("5m", "15m", "1h"):
        r = sorted(abs(s["entry"] - s["sl"]) for s in sigs if s["tf"] == tf and s["entry"] != s["sl"])
        if r:
            q = lambda x: r[int(x / 100 * (len(r) - 1))]  # noqa: E731
            out[tf] = {"n": len(r), "stop_usd_p25": round(q(25), 2), "stop_usd_median": round(q(50), 2),
                       "stop_usd_p75": round(q(75), 2), "cost_as_pct_of_median_stop": round(rt / q(50) * 100, 1),
                       "cost_ge_20pct_of_stop_share_pct": pct(sum(1 for x in r if rt / x >= 0.2), len(r))}
    return out


# ----------------------------------------------------------------------------- D
def part_d(D):
    e1 = load("eur", "1h")
    if not e1:
        return {"status": "DATA UNAVAILABLE (eur_1h.json.gz not in the data directory)"}
    ED = daily(e1)
    em = {d["t"]: d["c"] for d in ED}
    pairs = []
    for a, b in zip(D, D[1:]):
        if a["t"] in em and b["t"] in em:
            pairs.append((b["t"], math.log(b["c"] / a["c"]), math.log(em[b["t"]] / em[a["t"]])))

    def corr(rows):
        if len(rows) < 20:
            return None
        x, y = [r[1] for r in rows], [r[2] for r in rows]
        mx, my = mean(x), mean(y)
        c = sum((u - mx) * (v - my) for u, v in zip(x, y))
        return round(c / math.sqrt(sum((u - mx) ** 2 for u in x) * sum((v - my) ** 2 for v in y)), 3)
    by_q = {}
    import datetime as dt
    for r in pairs:
        d = dt.datetime.fromtimestamp(r[0], dt.timezone.utc)
        by_q.setdefault(f"{d.year}Q{(d.month - 1) // 3 + 1}", []).append(r)
    qs = {k: corr(v) for k, v in sorted(by_q.items())}
    vals = [v for v in qs.values() if v is not None]
    return {"days": len(pairs), "corr_all": corr(pairs), "corr_by_quarter": qs,
            "quarter_min": min(vals) if vals else None, "quarter_max": max(vals) if vals else None}


if __name__ == "__main__":
    p5, p15, p1h, p4h = (load("xau", tf) for tf in ("5m", "15m", "1h", "4h"))
    D = daily(p1h)
    data = {"5m": p5, "15m": p15, "1h": p1h, "4h": p4h, "1d": D}
    res = {"data": {tf: {"n": len(p), "first": p[0]["t"], "last": p[-1]["t"]} for tf, p in
                    (("5m", p5), ("15m", p15), ("1h", p1h), ("4h", p4h), ("1d_from_1h", D))},
           "A_jones_filters_on_engine_signals": part_a(data, D),
           "B_independence_15m_proxies": part_b(p15, D),
           "C_holy_grail_vs_engine_overlap": part_c(data, p15),
           "D_gold_vs_eurusd_daily_corr": part_d(D),
           "E_stop_size_vs_costs": part_e(data)}
    txt = json.dumps(res, indent=1)
    print(txt)
    if OUT:
        with open(OUT, "w") as f:
            f.write(txt + "\n")
