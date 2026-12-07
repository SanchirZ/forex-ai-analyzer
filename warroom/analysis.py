"""
The AI War Room's specialists, as deterministic Python: every number in a report comes from the
candles the website itself uses (main.market_data / engine.all_signals). The language model only
writes commentary on these reports afterwards (warroom/llm.py) and is not allowed to add numbers.

Each agent returns a JSON-able dict:
    {"agent": id, "ok": bool, "stance": "bullish"|"bearish"|"neutral"|..., "data": {...},
     "findings": ["...", ...]  (Mongolian sentences built from the data)}
Missing inputs give "DATA UNAVAILABLE" instead of a guess.
"""
import math
import time

import engine

NA = "DATA UNAVAILABLE"
TFS = ("5m", "10m", "15m", "1h", "4h")           # primary 5m, confirmation 10m/15m, context 1H/4H
WEIGHT = {"5m": 1.0, "10m": 1.0, "15m": 1.5, "1h": 2.0, "4h": 2.0}
SPAN = {"5m": 300, "10m": 600, "15m": 900, "1h": 3600, "4h": 14400}
LABEL = {"5m": "5M", "10m": "10M", "15m": "15M", "1h": "1H", "4h": "4H"}
STALE = {"5m": 1800, "10m": 2400, "15m": 3600, "1h": 3 * 3600, "4h": 9 * 3600}


def r2(v, d=2):
    return None if v is None or not math.isfinite(v) else round(v, d)


def side_word(d):
    return "өсөх" if d > 0 else "буурах" if d < 0 else "тодорхойгүй"


def aggregate(points, sec):
    out, cur = [], None
    for p in points:
        b = p["t"] // sec * sec
        if cur and cur["t"] == b:
            cur["h"], cur["l"], cur["c"] = max(cur["h"], p["h"]), min(cur["l"], p["l"]), p["c"]
        else:
            cur = {"t": b, "o": p["o"], "h": p["h"], "l": p["l"], "c": p["c"]}
            out.append(cur)
    return out


# ------------------------------------------------------------------ verified snapshot
def snapshot(market_signals, get_price, get_news, now=None):
    """Everything the agents may use, taken once per meeting so they all see the same data."""
    now = now or time.time()
    snap = {"symbol": "XAUUSD", "taken": int(now), "candles": {}, "missing": [], "signals": [], "price": None,
            "price_as_of": None, "news": []}
    try:
        _, data, sigs = market_signals("xau")
    except Exception as exc:
        data, sigs = None, []
        snap["missing"].append(f"candles: {type(exc).__name__}")
    if data:
        for tf in ("5m", "15m", "1h", "4h", "1d"):
            p = data.get(tf) or []
            if len(p) >= 60:
                snap["candles"][tf] = p
            else:
                snap["missing"].append(f"{tf} candles")
        if "5m" in snap["candles"]:
            snap["candles"]["10m"] = aggregate(snap["candles"]["5m"], 600)
        snap["signals"] = sigs or []
    try:
        pr = get_price("xau")
        snap["price"], snap["price_as_of"] = pr.get("price"), pr.get("price_as_of")
    except Exception as exc:
        snap["missing"].append(f"price: {type(exc).__name__}")
    try:
        snap["news"] = [e for e in get_news() if -6 * 3600 <= e["time"] - now <= 24 * 3600]
    except Exception:
        snap["missing"].append("news")
    for tf in TFS:                                   # a feed that stopped: its candles are not "live"
        p = snap["candles"].get(tf)
        if p and now - p[-1]["t"] > STALE[tf] and market_open(now):
            snap["missing"].append(f"{tf} candles stale")
    return snap


def market_open(t):
    """Gold trades Sunday 22:00 to Friday 21:00 UTC (approximately; DST shifts one hour)."""
    g = time.gmtime(t)
    wd, h = g.tm_wday, g.tm_hour
    if wd == 5:
        return False
    if wd == 6:
        return h >= 22
    if wd == 4:
        return h < 21
    return True


def last_price(snap):
    if snap.get("price"):
        return float(snap["price"])
    p = snap["candles"].get("5m")
    return p[-1]["c"] if p else None


def pivots(p, L, upto=None):
    """Confirmed swing highs/lows: [(i, price)] each."""
    n = len(p) if upto is None else upto
    hs, ls = [], []
    for c in range(L, n - L):
        hi, lo = p[c]["h"], p[c]["l"]
        if all(p[k]["h"] < hi for k in range(c - L, c + L + 1) if k != c):
            hs.append((c, hi))
        if all(p[k]["l"] > lo for k in range(c - L, c + L + 1) if k != c):
            ls.append((c, lo))
    return hs, ls


# ------------------------------------------------------------------ 1. chart analyst
def chart_analyst(snap):
    out = {"agent": "chart", "ok": True, "data": {"tf": {}}, "findings": []}
    score, weight = 0.0, 0.0
    for tf in TFS:
        p = snap["candles"].get(tf)
        if not p or len(p) < 60:
            out["data"]["tf"][tf] = NA
            continue
        closes = [x["c"] for x in p]
        e20, e50 = engine.ema(closes, 20), engine.ema(closes, 50)
        a, x, rs = engine.atr(p), engine.adx(p), engine.rsi(closes)
        c = closes[-1]
        d = 1 if c > e20[-1] > e50[-1] else -1 if c < e20[-1] < e50[-1] else 0
        hs, ls = pivots(p, 3)
        struct = None
        if len(hs) >= 2 and len(ls) >= 2:
            hh, hl = hs[-1][1] > hs[-2][1], ls[-1][1] > ls[-2][1]
            struct = "HH/HL" if hh and hl else "LH/LL" if not hh and not hl else "холимог"
        row = {"close": r2(c), "ema20": r2(e20[-1]), "ema50": r2(e50[-1]), "trend": d, "adx": r2(x[-1], 1),
               "rsi": r2(rs[-1], 1), "atr": r2(a[-1]), "structure": struct, "candle_t": p[-1]["t"]}
        out["data"]["tf"][tf] = row
        score += WEIGHT[tf] * d
        weight += WEIGHT[tf]
    price = last_price(snap)
    levels = {"resistance": [], "support": []}
    for tf in ("1h", "4h"):
        p = snap["candles"].get(tf)
        if not p or price is None:
            continue
        hs, ls = pivots(p, 3)
        for i, v in hs:
            if v > price and all(q["h"] < v for q in p[i + 1:]):
                levels["resistance"].append({"price": r2(v), "tf": tf})
        for i, v in ls:
            if v < price and all(q["l"] > v for q in p[i + 1:]):
                levels["support"].append({"price": r2(v), "tf": tf})
    levels["resistance"] = sorted(levels["resistance"], key=lambda z: z["price"])[:3]
    levels["support"] = sorted(levels["support"], key=lambda z: -z["price"])[:3]
    out["data"]["levels"] = levels
    out["data"]["price"] = r2(price)
    if not weight:
        out.update(ok=False, stance="neutral")
        out["findings"].append(f"Графикийн өгөгдөл: {NA}.")
        return out
    s = score / weight
    out["data"]["score"] = r2(s)
    out["stance"] = "bullish" if s >= 0.35 else "bearish" if s <= -0.35 else "neutral"
    ctx = [out["data"]["tf"].get(t) for t in ("1h", "4h")]
    for tf in TFS:
        row = out["data"]["tf"].get(tf)
        if isinstance(row, dict):
            out["findings"].append(f"{LABEL[tf]}: хаалт {row['close']}, EMA20 {row['ema20']}, EMA50 {row['ema50']} → {side_word(row['trend'])}"
                                   f"{', бүтэц ' + row['structure'] if row['structure'] else ''}, ADX {row['adx']}, RSI {row['rsi']}.")
    if levels["resistance"]:
        out["findings"].append("Ойрын эсэргүүцэл: " + ", ".join(f"{z['price']} ({LABEL[z['tf']]})" for z in levels["resistance"]) + ".")
    if levels["support"]:
        out["findings"].append("Ойрын дэмжлэг: " + ", ".join(f"{z['price']} ({LABEL[z['tf']]})" for z in levels["support"]) + ".")
    if all(isinstance(r, dict) for r in ctx) and ctx[0]["trend"] and ctx[0]["trend"] == ctx[1]["trend"]:
        out["findings"].append(f"1H ба 4H хоёулаа {side_word(ctx[0]['trend'])} чиглэлтэй: контекст тодорхой.")
    return out


# ------------------------------------------------------------------ 2. liquidity analyst
def smc(p, L=5):
    """Swings, BOS/CHoCH, order blocks, liquidity and sweeps on closed candles (as the website)."""
    n = len(p) - 1
    st, obs, sweeps = [], [], []
    trend, lastH, lastL = 0, None, None
    H, Lo = [], []
    for i in range(2 * L, n):
        c = i - L
        if all(p[k]["h"] < p[c]["h"] for k in range(c - L, c + L + 1) if k != c):
            lastH = {"i": c, "v": p[c]["h"], "broken": False, "taken": None}
            H.append(lastH)
        if all(p[k]["l"] > p[c]["l"] for k in range(c - L, c + L + 1) if k != c):
            lastL = {"i": c, "v": p[c]["l"], "broken": False, "taken": None}
            Lo.append(lastL)
        q = p[i]
        for s in H:
            if s["taken"] is None and s["i"] < i and q["h"] > s["v"]:
                s["taken"] = i
                if q["c"] < s["v"]:
                    sweeps.append({"dir": -1, "level": s["v"], "t": q["t"]})   # highs swept: bearish hint
        for s in Lo:
            if s["taken"] is None and s["i"] < i and q["l"] < s["v"]:
                s["taken"] = i
                if q["c"] > s["v"]:
                    sweeps.append({"dir": 1, "level": s["v"], "t": q["t"]})
        for o in obs:
            if o["broken"] is None and i > o["brk"] and (q["c"] < o["low"] if o["dir"] > 0 else q["c"] > o["high"]):
                o["broken"] = i
        if lastH and not lastH["broken"] and q["c"] > lastH["v"]:
            lastH["broken"] = True
            st.append({"kind": "CHoCH" if trend < 0 else "BOS", "dir": 1, "level": lastH["v"], "t": q["t"]})
            trend = 1
            j = min(range(lastH["i"], i), key=lambda k: p[k]["l"])
            obs.append({"dir": 1, "high": p[j]["h"], "low": p[j]["l"], "t": p[j]["t"], "brk": i, "broken": None})
        if lastL and not lastL["broken"] and q["c"] < lastL["v"]:
            lastL["broken"] = True
            st.append({"kind": "CHoCH" if trend > 0 else "BOS", "dir": -1, "level": lastL["v"], "t": q["t"]})
            trend = -1
            j = max(range(lastL["i"], i), key=lambda k: p[k]["h"])
            obs.append({"dir": -1, "high": p[j]["h"], "low": p[j]["l"], "t": p[j]["t"], "brk": i, "broken": None})
    bsl = [s["v"] for s in H if s["taken"] is None]
    ssl = [s["v"] for s in Lo if s["taken"] is None]
    return {"trend": trend, "structure": st[-4:], "obs": [o for o in obs if o["broken"] is None][-4:],
            "bsl": bsl[-1] if bsl else None, "ssl": ssl[-1] if ssl else None, "sweeps": sweeps[-3:]}


def liquidity_analyst(snap):
    out = {"agent": "liquidity", "ok": True, "data": {}, "findings": []}
    votes = []
    for tf in ("5m", "15m"):
        p = snap["candles"].get(tf)
        if not p:
            out["data"][tf] = NA
            continue
        s = smc(p)
        fvg = engine.fair_value_gaps(p, len(p) - 1)[:3]
        recent = p[-1]["t"] - 24 * SPAN[tf]
        row = {"trend": s["trend"],
               "last_break": ({k: (r2(v) if k == "level" else v) for k, v in s["structure"][-1].items()}
                              if s["structure"] else None),
               "order_blocks": [{"dir": o["dir"], "high": r2(o["high"]), "low": r2(o["low"]), "t": o["t"]} for o in s["obs"]],
               "fvg": [{"dir": f["dir"], "hi": r2(f["hi"]), "lo": r2(f["lo"]), "t": f["t"]} for f in fvg],
               "bsl": r2(s["bsl"]), "ssl": r2(s["ssl"]),
               "recent_sweeps": [{"dir": w["dir"], "level": r2(w["level"]), "t": w["t"]} for w in s["sweeps"] if w["t"] >= recent]}
        out["data"][tf] = row
        lb = row["last_break"]
        if lb:
            votes.append(lb["dir"] * (1.5 if tf == "15m" else 1.0))
            out["findings"].append(f"{LABEL[tf]}: сүүлийн бүтцийн эвдрэл {lb['kind']} {side_word(lb['dir'])} ({lb['level']}).")
        for w in row["recent_sweeps"]:
            out["findings"].append(f"{LABEL[tf]}: {'доод' if w['dir'] > 0 else 'дээд'} liquidity {w['level']}-д sweep хийгдсэн "
                                   f"({'BUY' if w['dir'] > 0 else 'SELL'}-ийн дохио).")
            votes.append(w["dir"] * 0.5)
        if row["order_blocks"]:
            o = row["order_blocks"][-1]
            out["findings"].append(f"{LABEL[tf]}: хүчинтэй {'Bull' if o['dir'] > 0 else 'Bear'} OB {o['low']}–{o['high']}.")
        if row["fvg"]:
            f = row["fvg"][0]
            out["findings"].append(f"{LABEL[tf]}: бөглөгдөөгүй {'bullish' if f['dir'] > 0 else 'bearish'} FVG {f['lo']}–{f['hi']}.")
        if row["bsl"] or row["ssl"]:
            out["findings"].append(f"{LABEL[tf]}: liquidity дээр {row['bsl'] or NA}, доор {row['ssl'] or NA}.")
    if not votes:
        out.update(ok=bool(out["data"]) and any(isinstance(v, dict) for v in out["data"].values()), stance="neutral")
        if not out["ok"]:
            out["findings"].append(f"Liquidity өгөгдөл: {NA}.")
        return out
    v = sum(votes)
    out["data"]["score"] = r2(v)
    out["stance"] = "bullish" if v >= 1 else "bearish" if v <= -1 else "neutral"
    return out


# ------------------------------------------------------------------ 3. strategy researcher
FRESH_CANDLES = 2


def strategy_researcher(snap):
    """The proposal: a fresh signal of the website's own validated engine (never an invented one)."""
    out = {"agent": "strategy", "ok": True, "data": {"proposal": None, "candidates": []}, "findings": []}
    now = snap["taken"]
    fresh = []
    for s in snap.get("signals") or []:
        if s["tf"] not in ("5m", "15m", "1h"):
            continue
        close_t = s["t"] + engine.TF_SEC[s["tf"]]
        age = now - close_t
        if s.get("result") == "open" and age <= FRESH_CANDLES * engine.TF_SEC[s["tf"]] + 120:
            fresh.append(s)
    hist = lambda s: engine.HISTORY.get(("xau", s["tf"], s["kind"]), {})   # noqa: E731
    for s in fresh:
        h = hist(s)
        out["data"]["candidates"].append({"tf": s["tf"], "kind": s["kind"], "side": s["side"], "dir": s["dir"],
                                          "entry": r2(s["entry"]), "sl": r2(s["sl"]), "tps": [r2(x) for x in s["tps"]],
                                          "t": s["t"], "validated": not h.get("fast"), "hist_avg_r": h.get("avg"),
                                          "hist_n": h.get("n")})
    cands = sorted(out["data"]["candidates"], key=lambda c: (not c["validated"], -(c["hist_avg_r"] or -9), -c["t"]))
    if cands:
        out["data"]["proposal"] = cands[0]
        c = cands[0]
        out["stance"] = "bullish" if c["dir"] > 0 else "bearish"
        out["findings"].append(f"Санал: {engine.source_label(c['tf'], c['kind'])} {c['side']} — entry {c['entry']}, SL {c['sl']}, "
                               f"TP1 {c['tps'][0]}, TP2 {c['tps'][-1]} ({'батлагдсан стратеги' if c['validated'] else '⚡ батлагдаагүй'}).")
        if len(cands) > 1:
            out["findings"].append(f"Нийт {len(cands)} шинэ сигнал байна; хамгийн сайн түүхтэйг сонгов.")
    else:
        out["stance"] = "none"
        out["findings"].append("Одоогоор шинэ (сүүлийн 2 лааны) сигнал алга. Шинэ арилжаа санал болгохгүй.")
    ranked = sorted(((k, v) for k, v in engine.HISTORY.items() if k[0] == "xau"), key=lambda kv: -kv[1]["avg"])
    out["data"]["strategies"] = [{"tf": k[1], "kind": k[2], **v} for k, v in ranked]
    out["findings"].append("Урт хугацааны backtest (engine.HISTORY): " + "; ".join(
        f"{engine.source_label(k[1], k[2])} {v['avg']:+.2f}R/сигнал, n={v['n']}" for k, v in ranked) + ".")
    return out


# ------------------------------------------------------------------ 4. backtest specialist
def metrics(rows, cost=0.0):
    done = [r for r in rows if r.get("r") is not None]
    rs = []
    for r in done:
        risk = abs(r["entry"] - r["sl"]) or 1
        rs.append(r["r"] - cost / risk)
    if not rs:
        return {"n": 0}
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x <= 0]
    cum = peak = dd = 0.0
    for x in rs:
        cum += x
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    span = (max(r["t"] for r in done) - min(r["t"] for r in done)) / (7 * 86400) or 1 / 7
    return {"n": len(rs), "win_rate": r2(len(wins) / len(rs) * 100, 1),
            "profit_factor": r2(sum(wins) / abs(sum(losses)), 2) if losses and sum(losses) else None,
            "expectancy": r2(sum(rs) / len(rs), 3), "total_r": r2(sum(rs), 2), "max_dd_r": r2(dd, 2),
            "per_week": r2(len(rs) / span, 1)}


def backtest_specialist(snap, kinds=None):
    """Statistics of the engine's own past signals in the candles on hand (same rules, spread off)."""
    out = {"agent": "backtest", "ok": True, "data": {"window": {}, "by_source": {}}, "findings": []}
    sigs = snap.get("signals") or []
    if not sigs:
        out.update(ok=bool(snap["candles"]), stance="n/a")
        out["findings"].append(f"Энэ цонхонд хаагдсан сигнал алга (эсвэл өгөгдөл: {NA if not snap['candles'] else 'бий'}).")
        return out
    cost = engine.cost_at("xau", last_price(snap) or 0)
    for tf in ("5m", "15m", "1h"):
        p = snap["candles"].get(tf)
        if p:
            out["data"]["window"][tf] = {"from": p[0]["t"], "to": p[-1]["t"], "candles": len(p)}
    groups = {}
    for s in sigs:
        if kinds and s["kind"] not in kinds:
            continue
        groups.setdefault((s["tf"], s["kind"]), []).append(s)
    for (tf, kind), rows in sorted(groups.items()):
        m = metrics(rows, cost)
        h = engine.HISTORY.get(("xau", tf, kind), {})
        out["data"]["by_source"][f"{tf}:{kind}"] = {"window": m, "long_run": h or NA}
        lab = engine.source_label(tf, kind)
        if m["n"]:
            out["findings"].append(f"{lab}: энэ цонхонд n={m['n']}, ашигтай {m['win_rate']}%, PF {m['profit_factor'] if m['profit_factor'] is not None else NA}, "
                                   f"дундаж {m['expectancy']:+.3f}R, нийт {m['total_r']:+.2f}R, max DD {m['max_dd_r']}R"
                                   + (" (n<30: статистик хангалтгүй)" if m["n"] < 30 else "") + ".")
        if h:
            out["findings"].append(f"{lab} урт хугацаанд: n={h['n']}, дундаж {h['avg']:+.2f}R, долоо хоногт {h['per_week']}.")
    out["stance"] = "data"
    return out


# ------------------------------------------------------------------ 5. risk manager
def risk_manager(snap, proposal, balance=1000.0, risk_pct=1.0):
    out = {"agent": "risk", "ok": True, "data": {}, "findings": []}
    if not proposal:
        out["stance"] = "n/a"
        out["findings"].append("Тооцох санал алга.")
        return out
    e, sl, tps, d = proposal["entry"], proposal["sl"], proposal["tps"], proposal["dir"]
    risk = abs(e - sl)
    p5 = snap["candles"].get("5m")
    a = engine.atr(p5)[-1] if p5 else None
    price = last_price(snap)
    cost = engine.cost_at("xau", e)
    rr1 = abs(tps[0] - e) / risk if risk else None
    rr2 = abs(tps[-1] - e) / risk if risk else None
    drift = ((price - e) * d / risk) if (price is not None and risk) else None
    lots = (balance * risk_pct / 100) / (risk * 100) if risk else None     # XAU: 1 lot = 100 oz
    news = [n for n in snap.get("news") or [] if abs(n["time"] - snap["taken"]) <= 30 * 60]
    out["data"] = {"entry": r2(e), "sl": r2(sl), "tp1": r2(tps[0]), "tp2": r2(tps[-1]), "risk_usd_per_oz": r2(risk),
                   "rr_tp1": r2(rr1), "rr_tp2": r2(rr2), "sl_atr": r2(risk / a) if a else NA, "spread": r2(cost),
                   "spread_share_of_risk": r2(cost / risk * 100, 1) if risk else NA, "price_now": r2(price),
                   "drift_r": r2(drift), "lots_for_1pct_of_1000": r2(lots, 3), "news_30m": [n["title"] for n in news]}
    flags = []
    if rr2 is not None and rr2 < 1.49:
        flags.append(f"TP2 хүртэл R:R {rr2:.2f} (<1.5)")
    if a and not 0.6 <= risk / a <= 4.0:
        flags.append(f"SL {risk / a:.2f} ATR (хэвийн 0.6–4)")
    if risk and cost / risk > 0.15:
        flags.append(f"spread эрсдэлийн {cost / risk * 100:.0f}%")
    if drift is not None and drift > 0.5:
        flags.append(f"үнэ entry-ээс {drift:.2f}R холдсон (хоцорсон)")
    if drift is not None and drift < -0.8:
        flags.append(f"үнэ SL рүү {abs(drift):.2f}R дөхсөн")
    if news:
        flags.append("30 минутын дотор томоохон мэдээ: " + ", ".join(n["title"] for n in news))
    out["data"]["flags"] = flags
    out["stance"] = "caution" if flags else "ok"
    out["findings"].append(f"Entry {r2(e)}, SL {r2(sl)} ({r2(risk)}$/oz"
                           + (f", {risk / a:.2f} ATR" if a else "") + f"), TP1 {r2(tps[0])} (R:R {rr1:.2f}), TP2 {r2(tps[-1])} (R:R {rr2:.2f}).")
    if lots:
        out["findings"].append(f"$1,000 дансны 1% эрсдэлд {lots:.3f} лот.")
    out["findings"] += [f"Анхааруулга: {f}." for f in flags] or ["Эрсдэлийн үзүүлэлт хэвийн."]
    return out


# ------------------------------------------------------------------ 6. signal auditor
def signal_auditor(snap, proposal):
    """Its own checks, recomputed from the raw candles (does not reuse the other agents' views)."""
    out = {"agent": "auditor", "ok": True, "data": {"checks": []}, "findings": []}
    if not proposal:
        out["stance"] = "n/a"
        out["findings"].append("Шалгах санал алга.")
        return out
    d = proposal["dir"]
    checks = []

    def trend_of(tf):
        p = snap["candles"].get(tf)
        if not p or len(p) < 60:
            return None
        cl = [x["c"] for x in p]
        e20, e50 = engine.ema(cl, 20), engine.ema(cl, 50)
        return 1 if e20[-1] > e50[-1] else -1

    for tf, label in (("1h", "1H чиглэл"), ("4h", "4H чиглэл")):
        t = trend_of(tf)
        checks.append({"name": f"{label} санал болгосон чиглэлтэй нийцэх", "ok": t == d if t is not None else None,
                       "value": side_word(t) if t is not None else NA})
    for tf in ("10m", "15m"):
        p = snap["candles"].get(tf)
        if p and len(p) > 60:
            cl = [x["c"] for x in p[:-1]]                # closed candles only
            e20, e50 = engine.ema(cl, 20)[-1], engine.ema(cl, 50)[-1]
            ok = (e20 - e50) * d > 0                     # EMA20 on the signal's side of EMA50
            checks.append({"name": f"{LABEL[tf]} баталгаа (EMA20 нь EMA50-аас зөв талд)", "ok": ok,
                           "value": f"EMA20 {r2(e20)} / EMA50 {r2(e50)}"})
        else:
            checks.append({"name": f"{LABEL[tf]} баталгаа", "ok": None, "value": NA})
    risk = abs(proposal["entry"] - proposal["sl"])
    rr2 = abs(proposal["tps"][-1] - proposal["entry"]) / risk if risk else 0
    checks.append({"name": "TP2 R:R ≥ 1.5", "ok": rr2 >= 1.49, "value": r2(rr2)})
    news = [n for n in snap.get("news") or [] if abs(n["time"] - snap["taken"]) <= 30 * 60]
    checks.append({"name": "±30 минутад томоохон мэдээгүй", "ok": not news, "value": ", ".join(n["title"] for n in news) or "алга"})
    h = engine.HISTORY.get(("xau", proposal["tf"], proposal["kind"]), {})
    checks.append({"name": "Стратеги урт хугацаанд эерэг (avg R > 0, батлагдсан)", "ok": bool(h) and h["avg"] > 0 and not h.get("fast"),
                   "value": f"{h['avg']:+.2f}R, n={h['n']}" if h else NA})
    price = last_price(snap)
    drift = (price - proposal["entry"]) * d / risk if (price is not None and risk) else None
    checks.append({"name": "Үнэ entry-ээс 0.5R-аас бага холдсон", "ok": drift is not None and drift <= 0.5,
                   "value": r2(drift) if drift is not None else NA})
    stale = [m for m in snap.get("missing") or [] if "stale" in m or "candles" in m]
    checks.append({"name": "Өгөгдөл шинэ, бүрэн", "ok": not stale, "value": ", ".join(stale) or "OK"})
    checks.append({"name": "Зах нээлттэй", "ok": market_open(snap["taken"]), "value": "нээлттэй" if market_open(snap["taken"]) else "хаалттай"})
    out["data"]["checks"] = checks
    failed = [c for c in checks if c["ok"] is False]
    unknown = [c for c in checks if c["ok"] is None]
    verdict = "approve" if not failed and not unknown else "reject"
    out["data"]["verdict"] = verdict
    out["stance"] = verdict
    for c in checks:
        mark = "✓" if c["ok"] else "✗" if c["ok"] is False else "?"
        out["findings"].append(f"{mark} {c['name']}: {c['value']}")
    out["findings"].append("ДҮГНЭЛТ: " + ("БАТЛАВ." if verdict == "approve" else
                                         "ТАТГАЛЗАВ — " + "; ".join(c["name"] for c in failed + unknown) + "."))
    return out


# ------------------------------------------------------------------ 7. chief
def chief(reports, proposal):
    """Challenges between agents (where their data disagree) and the decision: BUY, SELL or WAIT."""
    ch, lq, au, rk = (reports.get(k, {}) for k in ("chart", "liquidity", "auditor", "risk"))
    timeline = []
    dirs = {"bullish": 1, "bearish": -1}
    cd, ld = dirs.get(ch.get("stance")), dirs.get(lq.get("stance"))
    if cd and ld and cd != ld:
        timeline.append({"from": "liquidity", "to": "chart", "type": "challenge",
                         "text": f"Liquidity Analyst: миний бүтцийн дүгнэлт {side_word(ld)}, харин Chart Analyst {side_word(cd)} гэж байна."})
    if proposal:
        pd = proposal["dir"]
        if cd and cd != pd:
            timeline.append({"from": "chart", "to": "strategy", "type": "challenge",
                             "text": f"Chart Analyst: олон timeframe-ийн оноо {side_word(cd)}, санал {proposal['side']} эсрэг байна."})
        if ld and ld != pd:
            timeline.append({"from": "liquidity", "to": "strategy", "type": "challenge",
                             "text": f"Liquidity Analyst: сүүлийн BOS/CHoCH {side_word(ld)}, санал {proposal['side']} эсрэг."})
        for f in (rk.get("data") or {}).get("flags", []):
            timeline.append({"from": "risk", "to": "chief", "type": "flag", "text": f"Risk Manager: {f}."})
    if not proposal:
        decision, reason = "WAIT", "Батлагдсан стратегийн шинэ сигнал алга."
    elif au.get("stance") != "approve":
        failed = [c["name"] for c in (au.get("data") or {}).get("checks", []) if c["ok"] is not True]
        decision, reason = "WAIT", "Signal Auditor татгалзав: " + "; ".join(failed) + "."
    elif cd and ld and cd != proposal["dir"] and ld != proposal["dir"]:
        decision, reason = "WAIT", "Chart ба Liquidity хоёулаа саналын эсрэг."
    else:
        decision = "BUY" if proposal["dir"] > 0 else "SELL"
        reason = "Санал батлагдсан стратегиас, Auditor бүх шалгалтыг баталсан" + (
            ", эсрэг санал байсан ч хамгийн хүчтэй нотолгоо (HTF + backtest) дэмжиж байна." if timeline else ".")
    timeline.append({"from": "chief", "to": "all", "type": "decision", "text": f"Chief AI: {decision}. {reason}"})
    return {"decision": decision, "reason": reason, "timeline": timeline}
