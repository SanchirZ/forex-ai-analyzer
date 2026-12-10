"""Reflexivity agent (inspired by George Soros's published theory of reflexivity).

Implemented (all on CLOSED daily candles; rule IDs: research/rule_evidence_matrix.md):
  C-S1 persistence   close vs SMA50 and the sign of SMA50's 20-day change      candidate
  C-S2 acceleration  ROC 10/20/40 days, per-day rate increasing               context
  C-S3 test          a counter-move >= 1.5 x daily ATR(14) within 20 days     candidate; 1.5 ATR is a
                     PROPOSED parameter, not a Soros rule
  C-S4 passed/failed a new 20-day closing extreme after the test (passed) or a
                     daily close beyond the last confirmed swing (failed)     candidate
  C-S6 no counter-trend view unless the test failed                          candidate (a veto)
  C-S7 stage labels  ours                                                     context
Disabled:
  C-S5 bias vs fundamentals: needs real yields, dollar, Fed liquidity, COT -> DATA UNAVAILABLE.

Role: regime. It can say LONG/SHORT (the regime favours that side) but never gives an entry;
timing belongs to the setup agents. Vetoes: failed test blocks the trend side; C-S6 blocks the
counter-trend side while the trend is intact.
"""
from .. import config as C
from .. import indicators as I
from ..report import evidence as ev
from ..report import make

AGENT_ID = "soros_inspired"
P = C.SOROS
EVIDENCE = ("Medium. Theory (reflexivity, boom-bust) from search summaries of published sources "
            "(SOR-01, SOR-04/06); no full text read. Every threshold (SMA50, 20-day slope, 1.5 x ATR, "
            "pivot width 3) is OUR proposed parameter, not Soros's.")
RULES = ["C-S1", "C-S2 (context)", "C-S3 (PROPOSED parameter)", "C-S4", "C-S6", "C-S7 (labels, ours)"]
DISABLED = [{"rule": "C-S5", "why": "macro inputs (real yields, dollar, Fed liquidity, COT) DATA UNAVAILABLE"}]


def _base(snap, **kw):
    return make(AGENT_ID, snap, rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="regime",
                rules_implemented=RULES, rules_disabled=DISABLED, sources=["SOR-01", "SOR-04", "SOR-05", "SOR-06"],
                features_used=["1d.close", "1d.sma50", "1d.atr14", "1d.swings"], **kw)


def analyze(snap):
    missing = [f"macro.{k}: DATA UNAVAILABLE (C-S5 disabled)" for k in C.MACRO_INPUTS]
    dq = {"1d": snap.status("1d")}
    st = snap.status("1d")
    d = list(snap.bars("1d"))
    need = P["sma"] + P["slope_days"] + 1
    if st in ("MISSING", "INSUFFICIENT") or len(d) < need:
        return _base(snap, status="DATA_UNAVAILABLE", market_regime="unknown",
                     thesis=f"Not enough closed daily candles ({len(d)}; {need} needed).",
                     missing_data=missing + [f"1d candles ({len(d)} of {need})"], data_quality=dq)
    if st == "STALE":
        return _base(snap, status="STALE", market_regime="unknown", thesis="Daily candles are stale.",
                     missing_data=missing + ["fresh 1d candles"], data_quality=dq)

    cl = I.closes(d)
    s50 = I.sma(cl, P["sma"])
    a = I.atr(d, P["atr"])
    last, sm, atr = cl[-1], s50[-1], a[-1]
    slope = sm - s50[-1 - P["slope_days"]]
    side = 1 if last > sm and slope > 0 else -1 if last < sm and slope < 0 else 0
    sup, con, inv, risk = [], [], [], []
    sup_src = "candles.1d"

    # C-S2 acceleration (context)
    roc = {n: (cl[-1] / cl[-1 - n] - 1) * 100 for n in P["roc"] if len(cl) > n}
    per_day = [roc[n] / n for n in P["roc"] if n in roc]
    accel = None
    if len(per_day) == 3:
        if side > 0 and per_day[0] > per_day[1] > per_day[2] > 0:
            accel = True
        elif side < 0 and per_day[0] < per_day[1] < per_day[2] < 0:
            accel = True
        else:
            accel = False

    # C-S4 swings, confirmed (pivot width W needs W later daily closes)
    hs, ls = I.pivots(d, P["pivot"])
    last_low = ls[-1] if ls else None
    last_high = hs[-1] if hs else None

    # C-S3 test: the counter-move from the 20-day extreme, in daily ATRs
    look = d[-P["test_lookback"]:]
    stage, veto_dirs, veto_code = "near-equilibrium", [], None
    test_depth = None
    if side != 0 and I.finite(atr) and atr > 0:
        if side > 0:
            k = max(range(len(look)), key=lambda i: look[i]["h"])
            ext = look[k]["h"]
            deepest = min(c["l"] for c in look[k:])
            test_depth = (ext - deepest) / atr
            broke = last_low is not None and last < last_low[1]
            new_ext = last >= max(cl[-P["test_lookback"]:])
            ref = last_low
        else:
            k = min(range(len(look)), key=lambda i: look[i]["l"])
            ext = look[k]["l"]
            deepest = max(c["h"] for c in look[k:])
            test_depth = (deepest - ext) / atr
            broke = last_high is not None and last > last_high[1]
            new_ext = last <= min(cl[-P["test_lookback"]:])
            ref = last_high
        tested = test_depth >= P["test_atr"]
        if broke:
            stage = "failed test"
        elif tested and new_ext:
            stage = "test passed"
        elif tested:
            stage = "testing"
        else:
            stage = "reinforcing"
        trend = "LONG" if side > 0 else "SHORT"
        counter = "SHORT" if side > 0 else "LONG"
        if stage == "failed test":
            veto_dirs, veto_code = [trend], "failed_test"
        else:
            veto_dirs, veto_code = [counter], "counter_trend_without_failed_test"
        if ref is not None:
            word = "below" if side > 0 else "above"
            inv.append(f"Daily close {word} the last confirmed daily swing {I.r2(ref[1])} (C-S4 failed test).")
    elif side == 0:
        inv.append("No persistent side: wait for daily closes on one side of a sloping SMA50 (C-S1).")

    trend_word = {1: "up", -1: "down", 0: "none"}[side]
    sup.append(ev(f"Daily close vs SMA{P['sma']}", I.r2(last - sm), sup_src, "C-S1"))
    sup.append(ev(f"SMA{P['sma']} change over {P['slope_days']} days", I.r2(slope), sup_src, "C-S1"))
    if test_depth is not None:
        (con if stage in ("testing", "failed test") else sup).append(
            ev("Counter-move from the 20-day extreme, in daily ATR(14)", I.r2(test_depth), sup_src, "C-S3"))
    if accel is not None:
        (sup if accel else con).append(
            ev("Rate of change accelerating (10d > 20d > 40d per day)", accel, sup_src, "C-S2 (context)"))
    for n, v in roc.items():
        sup.append(ev(f"ROC {n} days, %", I.r2(v), sup_src, "C-S2 (context)"))
    if stage == "failed test":
        con.append(ev("Failed test: daily close beyond the last confirmed swing", I.r2(last), sup_src, "C-S4"))

    decision = "WAIT"
    if stage in ("reinforcing", "test passed"):
        decision = "LONG" if side > 0 else "SHORT"
    risk.append("Regime view only: no entry, stop or size; timing must come from a setup agent.")
    risk.append(f"Test threshold {P['test_atr']} x ATR is a proposed parameter (sensitivity 1.0-3.0 untested).")
    thesis = (f"Daily trend {trend_word}; stage '{stage}' (labels ours). Close {I.r2(last)} vs SMA{P['sma']} "
              f"{I.r2(sm)}, slope {I.r2(slope)}.")
    if decision == "WAIT":
        thesis += " No regime side favoured."
    return _base(snap, decision=decision, status="VALID", market_regime=f"daily trend {trend_word}: {stage}",
                 thesis=thesis, supporting=sup, contradicting=con,
                 entry_conditions={"type": "none", "note": "regime agent: no entry of its own"},
                 invalidation_conditions=inv,
                 stop_loss_reasoning="No stop of its own. The thesis is invalidated by the daily swing above.",
                 risk_notes=risk, missing_data=missing,
                 veto={"active": bool(veto_dirs), "directions": veto_dirs, "code": veto_code,
                       "rule": "C-S4" if veto_code == "failed_test" else "C-S6" if veto_code else None},
                 context={"stage": stage, "side": side, "close": I.r2(last), "sma50": I.r2(sm),
                          "slope20": I.r2(slope), "atr14_1d": I.r2(atr),
                          "last_swing_low": I.r2(last_low[1]) if last_low else None,
                          "last_swing_high": I.r2(last_high[1]) if last_high else None},
                 data_quality=dq)
