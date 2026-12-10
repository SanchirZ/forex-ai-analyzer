"""Momentum-setups agent (inspired by Linda Bradford Raschke's published setups).

Works on CLOSED 15m candles; every setup is labelled "adapted" (I-R3: daily setups on 15m bars).
Role: setup (proposes only when a codified setup triggers).

Implemented:
  R1   3-10 oscillator: SMA(3) - SMA(10), signal line SMA(16) of it. Definition documented
       (RAS-02); usage rules are NOT verified, so it is confirmation/contradiction evidence only.
  I-R1 regime: momentum when ADX(14) >= 30 and rising; reversion when ADX < 20 and falling;
       in between -> WAIT (ours)
  R4   Holy Grail @15m (adapted)  EXPERIMENTAL: ADX > 30 and rising, the signal bar pulls back to
       touch EMA20 and closes on the trend side; buy stop one tick above its high (mirror for
       shorts); stop beyond the signal bar; target the recent 20-bar extreme (ours)
  R5   Turtle Soup @15m (adapted) EXPERIMENTAL, reversion regime only: a new 20-bar low whose prior
       20-bar low is >= 4 bars old; buy stop one tick above the prior low; stop beyond the new
       low (+ spread); target the nearest confirmed swing on the other side (ours)
  I-R2 time stop: 6 closed 15m bars without reaching the target (ours)
  I-R4 scratch: exit near breakeven if the entry bar closes against the trade (ours)
  min reward/risk after costs 1.0: a POLICY, no Raschke threshold is documented
Disabled:
  R6 80-20 (entry rule unverified), R7 The Anti (parameters conflict across sources).
Holy Grail and Turtle Soup stay EXPERIMENTAL until the original text (Street Smarts p. 58 / p. 12
per TOC) is verified and Phase 3 out-of-sample tests are done.
"""
from .. import config as C
from .. import indicators as I
from ..report import evidence as ev
from ..report import make

AGENT_ID = "raschke_inspired"
P = C.RASCHKE
EVIDENCE = ("Medium. 3-10 oscillator definition consistent across sources (RAS-02, search summary). Holy Grail "
            "and Turtle Soup rules come from secondary sources only (book pages known from the table of "
            "contents, not read): EXPERIMENTAL. Regime thresholds, time stop, scratch rule and targets are ours.")
RULES = ["R1 (evidence only)", "I-R1", "R4 Holy Grail (experimental, adapted)", "R5 Turtle Soup (experimental, adapted)",
         "I-R2", "I-R4", "min R:R 1.0 (policy)"]
DISABLED = [{"rule": "R6 80-20", "why": "entry rule unverified"},
            {"rule": "R7 The Anti", "why": "parameters conflict (%D 10 vs 12); evidence Low"},
            {"rule": "3-10 usage rules (divergences, signal crosses as entries)", "why": "not verified"}]


def analyze(snap):
    tf = P["tf"]
    dq = {tf: snap.status(tf)}
    common = dict(rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="setup",
                  rules_implemented=RULES, rules_disabled=DISABLED,
                  sources=["RAS-01", "RAS-02", "RAS-08", "RAS-09"],
                  features_used=["15m.adx14", "15m.ema20", "15m.sma3_10_16", "15m.bars", "15m.swings"],
                  data_quality=dq)
    p = list(snap.bars(tf))
    if not snap.ok(tf) or len(p) < 60:
        st = snap.status(tf)
        return make(AGENT_ID, snap, status="STALE" if st == "STALE" else "DATA_UNAVAILABLE", market_regime="unknown",
                    thesis=f"15m candles {st} ({len(p)} bars).", missing_data=[f"15m candles: {st}"], **common)
    src = f"candles.{tf}"
    cl = I.closes(p)
    e = I.ema(cl, P["ema"])
    a = I.adx(p, P["adx"])
    line, sig_line = I.osc_3_10(cl, P["osc_fast"], P["osc_slow"], P["osc_signal"])
    s = len(p) - 1
    bar = p[s]
    sup, con, risk = [], [], []
    if a[s] is None or a[s - 1] is None:
        return make(AGENT_ID, snap, status="DATA_UNAVAILABLE", market_regime="unknown",
                    thesis="ADX(14) not yet defined on the 15m candles.", missing_data=["15m ADX(14)"], **common)
    rising = a[s] > a[s - 1]
    if a[s] >= P["adx_trend"] and rising:
        regime = "momentum"
    elif a[s] < P["adx_range"] and not rising:
        regime = "reversion"
    else:
        regime = "transition"
    sup.append(ev("ADX(14) 15m", I.r2(a[s]), src, "I-R1"))
    sup.append(ev("ADX rising vs the previous bar", rising, src, "I-R1"))
    osc = None
    if line[s] is not None and sig_line[s] is not None:
        osc = 1 if line[s] > sig_line[s] else -1 if line[s] < sig_line[s] else 0
        sup.append(ev("3-10 fast line minus signal line", I.r2(line[s] - sig_line[s], 3), src, "R1"))

    setup = None
    if regime == "momentum":
        prior = p[s - P["extreme_bars"]:s]
        if cl[s] > e[s] and bar["l"] <= e[s]:
            entry, stop = bar["h"] + C.TICK, bar["l"] - (C.TICK + C.SPREAD)
            target = max(c["h"] for c in prior)
            setup = {"name": "holy_grail", "direction": "LONG", "entry": entry, "stop": stop,
                     "target": target if target > entry else None,
                     "target_basis": "recent 20-bar high (ours)"}
        elif cl[s] < e[s] and bar["h"] >= e[s]:
            entry, stop = bar["l"] - C.TICK, bar["h"] + (C.TICK + C.SPREAD)
            target = min(c["l"] for c in prior)
            setup = {"name": "holy_grail", "direction": "SHORT", "entry": entry, "stop": stop,
                     "target": target if target < entry else None,
                     "target_basis": "recent 20-bar low (ours)"}
    elif regime == "reversion":
        n, gap = P["soup_bars"], P["soup_gap"]
        prior = p[s - n:s]
        k_lo = min(range(n), key=lambda i: prior[i]["l"])
        k_hi = max(range(n), key=lambda i: prior[i]["h"])
        hs, ls = I.pivots(p, P["pivot"])
        lo_i = max(0, len(p) - P["pivot_lookback"])
        if bar["l"] < prior[k_lo]["l"] and (n - k_lo) >= gap:
            entry = prior[k_lo]["l"] + C.TICK
            stop = bar["l"] - (C.TICK + C.SPREAD)
            setup = {"name": "turtle_soup", "direction": "LONG", "entry": entry, "stop": stop,
                     "target": I.nearest_beyond(hs, entry, +1, lo_i),
                     "target_basis": "nearest confirmed 15m swing high (ours)",
                     "prior_extreme_bars_ago": n - k_lo}
        elif bar["h"] > prior[k_hi]["h"] and (n - k_hi) >= gap:
            entry = prior[k_hi]["h"] - C.TICK
            stop = bar["h"] + (C.TICK + C.SPREAD)
            setup = {"name": "turtle_soup", "direction": "SHORT", "entry": entry, "stop": stop,
                     "target": I.nearest_beyond(ls, entry, -1, lo_i),
                     "target_basis": "nearest confirmed 15m swing low (ours)",
                     "prior_extreme_bars_ago": n - k_hi}

    regime_txt = f"15m {regime} (ADX {I.r2(a[s])}, {'rising' if rising else 'falling'})"
    common_wait = dict(entry_conditions={"type": "none"}, invalidation_conditions=["Not applicable: no setup."],
                       stop_loss_reasoning="No trade.")
    if not setup:
        why = {"momentum": "momentum regime but no pullback to EMA20 on the last closed bar",
               "reversion": "reversion regime but no Turtle Soup pattern",
               "transition": "ADX between the regime thresholds: uncertainty -> WAIT (I-R1)"}[regime]
        return make(AGENT_ID, snap, decision="WAIT", market_regime=regime_txt, thesis=f"No codified setup: {why}.",
                    supporting=sup, contradicting=con, risk_notes=risk, **common_wait, **common)

    d = setup["direction"]
    sgn = 1 if d == "LONG" else -1
    risk_oz = abs(setup["entry"] - setup["stop"])
    rr = (I.rr_after_costs(setup["entry"], setup["stop"], setup["target"], C.ROUND_TRIP_COST)
          if setup["target"] is not None else None)
    setup.update(tf=tf, experimental=True, adapted=True, signal_bar_t=bar["t"], valid_until=bar["t"] + 2 * 900,
                 risk=I.r2(risk_oz), rr_after_costs=I.r2(rr, 3),
                 cost_share=I.r2(C.ROUND_TRIP_COST / risk_oz, 3) if risk_oz > 0 else None,
                 time_stop_bars=P["time_stop_bars"], reasons=[f"{setup['name']} trigger (R4/R5, adapted)", f"{regime} regime (I-R1)"])
    for k in ("entry", "stop", "target"):
        setup[k] = I.r2(setup[k])
    if osc is not None:
        (sup if osc == sgn else con).append(
            ev(f"3-10 oscillator {'agrees' if osc == sgn else 'disagrees'} with {d}", osc, src, "R1"))
    why = []
    if setup["target"] is None:
        why.append("no target beyond the entry")
    elif rr is None or rr < P["min_rr"]:
        why.append(f"reward/risk after costs {I.r2(rr)} < {P['min_rr']} (policy)")
    if why:
        con.append(ev(f"{setup['name']} {d} rejected", "; ".join(why), src, "policy"))
        return make(AGENT_ID, snap, decision="WAIT", market_regime=regime_txt,
                    thesis=f"{setup['name']} (experimental) seen but rejected: {'; '.join(why)}.",
                    supporting=sup, contradicting=con, risk_notes=risk, setup={"rejected": [dict(setup, why=why)]},
                    **common_wait, **common)
    word = "above" if d == "LONG" else "below"
    risk += [f"EXPERIMENTAL setup ({setup['name']} adapted to 15m): original rule text not verified.",
             f"Time stop: exit after {P['time_stop_bars']} closed 15m bars without the target (I-R2, ours).",
             "Scratch: exit near breakeven if the entry bar closes against the trade (I-R4, ours)."]
    return make(AGENT_ID, snap, decision=d, market_regime=regime_txt,
                thesis=f"{setup['name']} (experimental, adapted @15m): {d} on a stop {word} {setup['entry']}, stop "
                       f"{setup['stop']}, target {setup['target']} ({setup['target_basis']}); reward/risk after costs "
                       f"{setup['rr_after_costs']}.",
                supporting=sup, contradicting=con,
                entry_conditions={"type": "stop", "level": setup["entry"], "timeframe": tf,
                                  "valid_until": setup["valid_until"],
                                  "rule": "stop order one tick beyond the trigger level; cancel after the next bar"},
                invalidation_conditions=[f"Price trades through the stop {setup['stop']}.",
                                         f"No target after {P['time_stop_bars']} closed 15m bars (time stop).",
                                         "Entry bar closes against the trade (scratch)."],
                stop_loss_reasoning=("Beyond the pullback bar's extreme plus one tick and the spread."
                                     if setup["name"] == "holy_grail" else
                                     "Beyond the new 20-bar extreme plus one tick and the spread."),
                risk_notes=risk, setup=setup, **common)
