"""Price-action agent (inspired by Al Brooks's published price-action method).

Works on CLOSED 15m candles first and 5m second (I-B6: 15m preferred; 5m only when the cost filter
passes). Role: setup (it may propose an entry with a structural stop and target).

Implemented:
  B5   always-in proxy: 3 consecutive closes on one side of EMA20 (OUR definition)   context
  I-B1 bar classes: trend bar body >= 50% of range; doji body <= 25%                interpretation
  I-B2 tight range / barbwire: median overlap >= 70% over 10 bars and >= 3 dojis     candidate (veto)
  B6   trading range = 20 bars with >= 3 EMA20 crossings (ours); breakouts of it are
       reported; a FAILED breakout (close back inside) may be faded to the other side candidate
  trend pullback: always-in context, pullback touching EMA20 within 3 bars, then a
       with-trend trend bar closing beyond EMA20 (a first entry; NOT H2/L2 counting)  candidate
  B3   stop beyond the signal bar: extreme -/+ (0.01 + spread)                       candidate
  B1/B2 trader's equation: reward/risk after costs >= 2.0 (50% heuristic); no
       probability is printed                                                       candidate
  B4   two reasons from different families (context + bar pattern)                  candidate
  I-B5 round-trip cost <= 15% of the stop distance                                  policy
  Targets: nearest confirmed swing on the signal timeframe (or the opposite edge of
       the range for a failed breakout). No structure ahead -> no trade.
Disabled:
  B7 second entries (H2/L2): counting rules not verified (book chapter not read).
  B2-strong (accepting about 1x risk): the book's "strong" criteria not verified.
  Breakout entries: entry criteria not verified (breakouts are reported as context only).
"""
import statistics

from .. import config as C
from .. import indicators as I
from ..report import evidence as ev
from ..report import make

AGENT_ID = "brooks_inspired"
P = C.BROOKS
EVIDENCE = ("High/Medium for the trader's equation and stops beyond the signal bar (BRO-01, BRO-04: search "
            "summaries and titles only; no book text read). Bar classes, barbwire, range and always-in "
            "definitions are OUR interpretations with proposed parameters.")
RULES = ["B1/B2", "B3", "B4", "B5 (context, ours)", "B6", "I-B1", "I-B2", "I-B5 (policy)", "I-B6"]
DISABLED = [{"rule": "B7 H2/L2 second entries", "why": "counting rules unverified (Ch. 10 not read)"},
            {"rule": "B2-strong (about 1x risk)", "why": "the book's 'strong setup' criteria unverified"},
            {"rule": "breakout entries", "why": "entry criteria unverified; breakouts reported as context"}]


def _classify(c):
    b = I.body_share(c)
    if b <= P["doji_body"]:
        return "doji"
    if b >= P["trend_body"]:
        return "bull" if c["c"] > c["o"] else "bear"
    return "other"


def _always_in(cl, e, i, n):
    """+1 / -1 when the n closes ending at i are all above / below EMA20, else 0 (B5 proxy, ours)."""
    if i - n + 1 < 0:
        return 0
    s = [1 if cl[k] > e[k] else -1 if cl[k] < e[k] else 0 for k in range(i - n + 1, i + 1)]
    return s[0] if s[0] and all(x == s[0] for x in s) else 0


def _scan(p, tf):
    """Analyse one timeframe. Returns a dict with regime, setup (or None), evidence lists."""
    cl = I.closes(p)
    e = I.ema(cl, P["ema"])
    a = I.atr(p, 14)
    s = len(p) - 1
    sig = p[s]
    out = {"tf": tf, "setup": None, "sup": [], "con": [], "notes": [], "veto": None}
    src = f"candles.{tf}"

    # I-B2 barbwire
    w = p[-P["barbwire_bars"]:]
    ov = statistics.median(I.overlap_share(w[k - 1], w[k]) for k in range(1, len(w)))
    dojis = sum(1 for c in w if _classify(c) == "doji")
    barbwire = ov >= P["barbwire_overlap"] and dojis >= P["barbwire_dojis"]

    # always-in and range context
    ai_now = _always_in(cl, e, s, P["always_in_bars"])
    ctx_lo = s - P["context_bars"]
    ai_ctx = 0
    for k in range(s - P["pullback_bars"] - 1, ctx_lo - 1, -1):
        ai_ctx = _always_in(cl, e, k, P["always_in_bars"])
        if ai_ctx:
            break
    R = P["range_bars"]
    win = range(s - R, s)                          # the 20 bars before the signal bar
    crosses = sum(1 for k in win if k > 0 and (cl[k] - e[k]) * (cl[k - 1] - e[k - 1]) < 0)
    trading_range = crosses >= P["range_crosses"]

    if barbwire:
        regime = "tight trading range (barbwire)"
    elif trading_range:
        regime = "trading range"
    elif ai_ctx > 0 or ai_now > 0:
        regime = "trend up (always-in long proxy)"
    elif ai_ctx < 0 or ai_now < 0:
        regime = "trend down (always-in short proxy)"
    else:
        regime = "unclear"
    out["regime"] = regime
    out["sup"].append(ev("Median bar overlap, last 10 bars", I.r2(ov), src, "I-B2"))
    out["sup"].append(ev("Dojis in the last 10 bars", dojis, src, "I-B2"))
    out["sup"].append(ev("EMA20 crossings in the 20 bars before the signal bar", crosses, src, "B6"))
    if barbwire:
        out["veto"] = "tight_range"
        out["con"].append(ev("Barbwire: overlapping bars and dojis, no intraday entry", True, src, "I-B2"))
        return out

    hs, ls = I.pivots(p, P["pivot"])
    lo_i = max(0, len(p) - P["pivot_lookback"])
    kind = _classify(sig)
    setup = None

    # trend pullback (first entry after a pullback to EMA20; not H2/L2)
    pb = range(s - P["pullback_bars"], s + 1)
    if not trading_range and ai_ctx > 0 and any(p[k]["l"] <= e[k] for k in pb) \
            and kind == "bull" and sig["c"] > e[s]:
        entry = sig["h"] + C.TICK
        stop = sig["l"] - (C.TICK + C.SPREAD)
        target = I.nearest_beyond(hs, entry, +1, lo_i)
        setup = {"name": "trend_pullback", "direction": "LONG", "entry": entry, "stop": stop, "target": target,
                 "reasons": ["always-in long context (B5 proxy)", "bull trend bar after a pullback to EMA20 (I-B1)"],
                 "target_basis": f"nearest confirmed {tf} swing high above entry"}
    elif not trading_range and ai_ctx < 0 and any(p[k]["h"] >= e[k] for k in pb) \
            and kind == "bear" and sig["c"] < e[s]:
        entry = sig["l"] - C.TICK
        stop = sig["h"] + (C.TICK + C.SPREAD)
        target = I.nearest_beyond(ls, entry, -1, lo_i)
        setup = {"name": "trend_pullback", "direction": "SHORT", "entry": entry, "stop": stop, "target": target,
                 "reasons": ["always-in short context (B5 proxy)", "bear trend bar after a pullback to EMA20 (I-B1)"],
                 "target_basis": f"nearest confirmed {tf} swing low below entry"}

    # B6 failed breakout of a trading range (breakout bar = signal bar or the bar before it)
    if setup is None and trading_range:
        for b in (s, s - 1):
            rng = p[b - R:b]
            hi, lo = max(c["h"] for c in rng), min(c["l"] for c in rng)
            if p[b]["h"] > hi and sig["c"] < hi and kind == "bear":
                ext = max(p[b]["h"], sig["h"])
                setup = {"name": "failed_breakout_fade", "direction": "SHORT", "entry": sig["l"] - C.TICK,
                         "stop": ext + C.TICK + C.SPREAD, "target": lo,
                         "reasons": ["trading range context (B6)", "breakout above the range failed: bear close back inside"],
                         "target_basis": "opposite edge of the 20-bar range", "range": [I.r2(lo), I.r2(hi)]}
                break
            if p[b]["l"] < lo and sig["c"] > lo and kind == "bull":
                ext = min(p[b]["l"], sig["l"])
                setup = {"name": "failed_breakout_fade", "direction": "LONG", "entry": sig["h"] + C.TICK,
                         "stop": ext - C.TICK - C.SPREAD, "target": hi,
                         "reasons": ["trading range context (B6)", "breakout below the range failed: bull close back inside"],
                         "target_basis": "opposite edge of the 20-bar range", "range": [I.r2(lo), I.r2(hi)]}
                break

    # breakout context only (entries disabled)
    rng = p[s - R:s]
    if sig["c"] > max(c["h"] for c in rng) and kind == "bull":
        out["notes"].append("Bull breakout bar above the 20-bar range (context only; breakout entries disabled).")
    elif sig["c"] < min(c["l"] for c in rng) and kind == "bear":
        out["notes"].append("Bear breakout bar below the 20-bar range (context only; breakout entries disabled).")

    if setup:
        setup["tf"] = tf
        setup["signal_bar_t"] = sig["t"]
        setup["valid_until"] = sig["t"] + 2 * (p[1]["t"] - p[0]["t"] if len(p) > 1 else 0)
        risk = abs(setup["entry"] - setup["stop"])
        setup["risk"] = risk
        setup["cost_share"] = C.ROUND_TRIP_COST / risk if risk > 0 else None
        setup["rr_after_costs"] = (I.rr_after_costs(setup["entry"], setup["stop"], setup["target"], C.ROUND_TRIP_COST)
                                   if setup["target"] is not None else None)
        setup["atr14"] = a[s]
    out["setup"] = setup
    out["ai"] = ai_ctx or ai_now
    return out


def _round_setup(st):
    keep = dict(st)
    for k in ("entry", "stop", "target", "risk", "atr14"):
        keep[k] = I.r2(keep.get(k))
    for k in ("cost_share", "rr_after_costs"):
        keep[k] = I.r2(keep.get(k), 3)
    return keep


def analyze(snap):
    dq = {tf: snap.status(tf) for tf in P["tfs"]}
    common = dict(rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="setup",
                  rules_implemented=RULES, rules_disabled=DISABLED, sources=["BRO-01", "BRO-04", "BRO-05", "BRO-07"],
                  features_used=["15m.ema20", "15m.bars", "15m.swings", "5m.ema20", "5m.bars", "5m.swings"],
                  data_quality=dq)
    usable = [tf for tf in P["tfs"] if snap.ok(tf) and len(snap.bars(tf)) >= 60]
    if not usable:
        stale = any(snap.status(tf) == "STALE" for tf in P["tfs"])
        return make(AGENT_ID, snap, status="STALE" if stale else "DATA_UNAVAILABLE", market_regime="unknown",
                    thesis="No usable 15m or 5m candles.", missing_data=[f"{tf} candles: {snap.status(tf)}" for tf in P["tfs"]],
                    **common)
    missing = [f"{tf} candles: {snap.status(tf)}" for tf in P["tfs"] if tf not in usable]
    scans = [_scan(list(snap.bars(tf)), tf) for tf in usable]
    sup, con, risk = [], [], []
    for sc in scans:
        sup += sc["sup"]
        con += sc["con"]
        risk += sc["notes"]
    vetoed = [sc for sc in scans if sc["veto"]]
    primary = scans[0]
    regime = f"{primary['tf']}: {primary['regime']}"

    if any(sc["tf"] == "15m" for sc in vetoed) or (vetoed and len(scans) == 1):
        tf = vetoed[0]["tf"]
        return make(AGENT_ID, snap, decision="WAIT", status="VALID", market_regime=regime,
                    thesis=f"Tight trading range on {tf}: no intraday entry (I-B2).",
                    supporting=sup, contradicting=con,
                    invalidation_conditions=["Barbwire ends: bars stop overlapping and a trend bar closes beyond the range."],
                    stop_loss_reasoning="No trade.", risk_notes=risk, missing_data=missing,
                    veto={"active": True, "directions": ["LONG", "SHORT"], "code": "tight_range", "rule": "I-B2"},
                    **common)

    chosen, rejected = None, []
    for sc in scans:
        st = sc["setup"]
        if not st or sc["veto"]:
            continue
        why = []
        if st["target"] is None:
            why.append("no confirmed structural target ahead")
        elif st["rr_after_costs"] is None or st["rr_after_costs"] < P["min_rr"]:
            why.append(f"reward/risk after costs {I.r2(st['rr_after_costs'])} < {P['min_rr']} (B1/B2)")
        if st["cost_share"] is None or st["cost_share"] > P["max_cost_share"]:
            why.append(f"cost {I.r2(100 * (st['cost_share'] or 0), 1)}% of the stop > {int(P['max_cost_share'] * 100)}% (I-B5)")
        if len(st["reasons"]) < 2:
            why.append("fewer than two reasons (B4)")
        if why:
            rejected.append((st, why))
            continue
        chosen = st
        break

    for st, why in rejected:
        con.append(ev(f"{st['tf']} {st['name']} {st['direction']} rejected", "; ".join(why), f"candles.{st['tf']}", "B1/B2, I-B5"))
    if not chosen:
        thesis = f"No qualifying price-action setup ({regime})."
        if rejected:
            thesis = f"Setup seen but rejected: {rejected[0][0]['tf']} {rejected[0][0]['name']} ({'; '.join(rejected[0][1])})."
        return make(AGENT_ID, snap, decision="WAIT", status="VALID", market_regime=regime, thesis=thesis,
                    supporting=sup, contradicting=con,
                    invalidation_conditions=["Not applicable: no setup."], stop_loss_reasoning="No trade.",
                    risk_notes=risk, missing_data=missing,
                    setup={"rejected": [dict(_round_setup(s), why=w) for s, w in rejected]} if rejected else None,
                    **common)

    st = _round_setup(chosen)
    d = st["direction"]
    sup += [ev(r, True, f"candles.{st['tf']}", "B4") for r in st["reasons"]]
    sup.append(ev("Reward/risk after costs", st["rr_after_costs"], f"candles.{st['tf']}", "B1/B2"))
    sup.append(ev("Round-trip cost as a share of the stop", st["cost_share"], "config", "I-B5"))
    word = "above" if d == "LONG" else "below"
    return make(AGENT_ID, snap, decision=d, status="VALID", market_regime=regime,
                thesis=f"{st['tf']} {st['name']}: {d} on a stop {word} the signal bar ({st['entry']}), stop {st['stop']}, "
                       f"target {st['target']} ({st['target_basis']}); reward/risk after costs {st['rr_after_costs']}.",
                supporting=sup, contradicting=con,
                entry_conditions={"type": "stop", "level": st["entry"], "timeframe": st["tf"],
                                  "valid_until": st["valid_until"],
                                  "rule": f"{'buy' if d == 'LONG' else 'sell'} stop one tick beyond the signal bar; "
                                          "cancel if not filled by the close of the next bar"},
                invalidation_conditions=[f"Price trades through the stop {st['stop']} (beyond the signal bar, B3).",
                                         "Entry not filled by the close of the next bar."],
                stop_loss_reasoning=f"Beyond the signal bar's extreme plus one tick and the spread (B3): {st['stop']}.",
                risk_notes=risk + [f"Risk per ounce {st['risk']} plus round-trip cost {C.ROUND_TRIP_COST}."],
                missing_data=missing, setup=st, **common)
