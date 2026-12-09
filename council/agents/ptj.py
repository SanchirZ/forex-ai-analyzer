"""Capital-preservation agent (inspired by Paul Tudor Jones's published statements).

Role: risk gate. It NEVER proposes a trade (decision is always WAIT); it reports which directions
it permits, its vetoes, and context for the Council's risk check.

Implemented:
  C-J1 200-day SMA       daily close vs SMA200 and its 20-day change           CONTEXT ONLY, never a veto
  C-J2 asymmetry         nearest confirmed 4H swing above / below, for the Council
                         to report reward at 2R / 3R / 5R side by side           context; no threshold imposed
                         (no mandatory 5:1: that came from one interview, J3)
  C-J3 drawdown governor journal R series: -3R from the peak -> half risk,
                         -6R -> no new trades until a new high                  candidate; journal not wired
                                                                                  yet -> DATA UNAVAILABLE
  C-J4 event window      high-impact USD event within +-30 min -> no new entry   POLICY (veto)
                         calendar stale or unavailable -> no new entry           POLICY (veto)
  stale data             decision candles stale/missing -> no new entry          POLICY (veto)
  C-J5 time stop, C-J6 no averaging: reported as risk rules for every trade.
"""
from .. import config as C
from .. import indicators as I
from ..report import evidence as ev
from ..report import make

AGENT_ID = "ptj_inspired"
P = C.PTJ
EVIDENCE = ("Medium for the philosophy (defence first, J1); the 200-day and 5:1 statements come from ONE "
            "interview (PTJ-01, search summary only), so both are context here, not rules. The event window "
            "is a product policy, not attributed to Jones.")
RULES = ["C-J1 (context)", "C-J2 (context)", "C-J3 (candidate)", "C-J4 (policy)", "C-J5", "C-J6", "stale_data (policy)"]
DISABLED = [{"rule": "C-J2 as a filter", "why": "no R:R threshold validated out of sample; 5:1 is not imposed"},
            {"rule": "C-J1 as a veto", "why": "one-interview statement; context until Phase 3 supports a filter"}]


def analyze(snap):
    sup, con, risk, missing, inv = [], [], [], [], []
    vetoes = []                                   # (direction list, code, rule)
    dq = {tf: snap.status(tf) for tf in ("5m", "15m", "1h", "4h", "1d")}

    # stale / missing decision data (policy)
    bad = [tf for tf in C.DECISION_TFS if not snap.ok(tf)]
    if bad:
        vetoes.append((["LONG", "SHORT"], "stale_data", "policy"))
        con.append(ev("Decision timeframes not OK", ", ".join(f"{tf}={snap.status(tf)}" for tf in bad),
                      "snapshot.data_status", "policy"))

    # C-J4 event window (policy)
    win = P["event_window_min"] * 60
    near = [e for e in snap.news if abs(e["time"] - snap.taken_at) <= win]
    if snap.news_status != "ok":
        vetoes.append((["LONG", "SHORT"], "event_calendar_unavailable", "C-J4 (policy)"))
        missing.append(f"economic calendar: {snap.news_status}")
        con.append(ev("Economic calendar not current, event risk unknown", snap.news_status, "news", "C-J4 (policy)"))
    elif near:
        vetoes.append((["LONG", "SHORT"], "event_window", "C-J4 (policy)"))
        con.append(ev(f"High-impact USD event within {P['event_window_min']} min", near[0]["title"], "news",
                      "C-J4 (policy)"))
    else:
        sup.append(ev(f"No high-impact USD event within {P['event_window_min']} min", True, "news", "C-J4 (policy)"))

    # C-J3 drawdown governor
    risk_mult = 1.0
    dd = None
    if snap.journal_r is None:
        missing.append("journal R series: DATA UNAVAILABLE (C-J3 drawdown governor not evaluated)")
    else:
        eq = peak = 0.0
        for r in snap.journal_r:
            eq += r
            peak = max(peak, eq)
        dd = eq - peak
        if dd <= P["dd_lock"]:
            vetoes.append((["LONG", "SHORT"], "drawdown_lock", "C-J3"))
            con.append(ev("Drawdown from the equity peak, R", I.r2(dd), "journal", "C-J3"))
        elif dd <= P["dd_half"]:
            risk_mult = 0.5
            risk.append(f"Drawdown {I.r2(dd)}R from the peak: halve risk (C-J3).")
        else:
            sup.append(ev("Drawdown from the equity peak, R", I.r2(dd), "journal", "C-J3"))

    # C-J1 200-day context (never a veto)
    d = list(snap.bars("1d"))
    ctx = {"risk_multiplier": risk_mult, "drawdown_r": I.r2(dd)}
    need = P["sma"] + P["slope_days"]
    if snap.status("1d") in ("OK", "STALE") and len(d) >= need:
        cl = I.closes(d)
        s = I.sma(cl, P["sma"])
        slope = s[-1] - s[-1 - P["slope_days"]]
        side = "above" if cl[-1] > s[-1] else "below"
        ctx.update(sma200_side=side, sma200=I.r2(s[-1]), sma200_slope20=I.r2(slope))
        sup.append(ev(f"Daily close {side} the 200-day SMA (context only, weight none)", I.r2(cl[-1] - s[-1]),
                      "candles.1d", "C-J1 (context)"))
    else:
        missing.append(f"200-day SMA: needs {need} closed daily candles, have {len(d)}")

    # C-J2 structural levels from confirmed 4H swings
    p4 = list(snap.bars("4h"))
    if len(p4) >= 2 * P["pivot_4h"] + 1 and snap.status("4h") != "MISSING":
        hs, ls = I.pivots(p4, P["pivot_4h"])
        lo_i = max(0, len(p4) - P["pivot_4h_lookback"])
        ref = p4[-1]["c"]
        res = I.nearest_beyond(hs, ref, +1, lo_i)
        sup_lv = I.nearest_beyond(ls, ref, -1, lo_i)
        ctx.update(resistance_4h=I.r2(res), support_4h=I.r2(sup_lv), structure_ref_close_4h=I.r2(ref))
        if res is None:
            risk.append("No confirmed 4H swing above: upside structure undefined (at or near a new high).")
        if sup_lv is None:
            risk.append("No confirmed 4H swing below: downside structure undefined.")
    else:
        missing.append("4H swings: not enough 4H candles")
    ctx["rr_tiers"] = list(P["rr_tiers"])

    risk += ["Defence first: every trade needs a stop before entry (J1).",
             "One entry per signal; never add to a losing position (C-J6).",
             "Exit when the time stop expires without progress (C-J5).",
             "Risk per trade never above the user's risk %; lot by the site's calcPosition rule "
             "(0.01 steps, never rounded up)."]
    blocked = sorted({x for dirs, _, _ in vetoes for x in dirs})
    permits = [x for x in ("LONG", "SHORT") if x not in blocked]
    inv.append("Any veto condition above appearing (stale data, event window, drawdown lock).")
    thesis = ("Risk gate: permits " + (", ".join(permits) if permits else "no new trade") +
              (f" (vetoes: {', '.join(c for _, c, _ in vetoes)})." if vetoes else "."))
    first = vetoes[0] if vetoes else None
    return make(AGENT_ID, snap, rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="risk_gate",
                decision="WAIT", status="VALID",
                market_regime=f"daily {ctx.get('sma200_side', 'unknown')} the 200-day SMA (context)",
                thesis=thesis, supporting=sup, contradicting=con,
                entry_conditions={"type": "none", "note": "risk gate: never proposes an entry"},
                invalidation_conditions=inv,
                stop_loss_reasoning="Every trade's stop comes from the setup agent; it must exist before entry.",
                risk_notes=risk, missing_data=missing,
                veto={"active": bool(vetoes), "directions": blocked, "code": first[1] if first else None,
                      "rule": first[2] if first else None, "all": [{"directions": a, "code": b, "rule": c}
                                                                   for a, b, c in vetoes]},
                context=ctx, rules_implemented=RULES, rules_disabled=DISABLED,
                sources=["PTJ-01", "PTJ-06", "PTJ-07"],
                features_used=["1d.sma200", "4h.swings", "news", "journal"], data_quality=dq)
