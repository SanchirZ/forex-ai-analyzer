"""Volume Profile Analyst: the prior trading day's volume profile (POC, VAH, VAL) on closed 15m bars.
The reference day is the last complete UTC trading day (Monday uses Friday; Sunday's short evening
session and holiday half-days are skipped).

It uses engine.day_profiles read-only, so the levels are the same as the engine's value-area code
and the chart's daily VP lines (rows of VP_STEP_BP basis points, 70% value area). Role: context.
It never proposes a trade; it reports levels and where the last close sits relative to them.
council/candidate.py turns that into the candidate rules VP-1 / VP-2.

Volume is a VENUE-SPECIFIC proxy (PAXG on Coinbase historically, COMEX futures live), not spot
gold volume. Without volume for the prior day -> DATA_UNAVAILABLE. Whether the day's volume is
reliable (venue change, missing bars) is judged independently by the Data Quality Analyst; the
candidate signal ignores this analyst when that grade is not OK.
"""
import engine

from .. import config as C
from .. import indicators as I
from ..report import evidence as ev
from ..report import make
from . import volume as V

AGENT_ID = "volume_profile_analyst"
EVIDENCE = ("Profile construction is standard market-profile practice (POC, 70% value area); the levels "
            "are the engine's own day_profiles. No VP-based entry or filter has been validated on this data: "
            "candidate rules VP-1/VP-2 are hypotheses measured in research/backtest_orderflow_vp.py.")


def location(close, poc, vah, val):
    if close > vah:
        return "above_value"
    if close < val:
        return "below_value"
    return "in_value_above_poc" if close >= poc else "in_value_below_poc"


def analyze(snap):
    tf = C.VOLUME_PROFILE["tf"]
    sec = 900
    p = list(snap.bars(tf))
    common = dict(rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="context",
                  rules_implemented=["VP-levels (prior UTC day)", "VP-location"],
                  rules_disabled=[{"rule": "VP entries", "why": "no validated VP entry; context and candidate filter only"}],
                  sources=["engine.day_profiles", "research/orderflow_volume_profile.md"],
                  features_used=["15m.volume", "15m.bars"], data_quality={tf: snap.status(tf)},
                  entry_conditions={"type": "none", "note": "volume-profile analyst: never proposes"},
                  stop_loss_reasoning="Not applicable.")
    day = snap.taken_at // V.DAY
    ref = V.reference_day(p, day, sec, C.VOLUME_PROFILE["min_day_bars"])
    prior = [c for c in p if ref is not None and c["t"] // V.DAY == ref]
    if snap.status(tf) in ("MISSING", "INSUFFICIENT") or not prior or not any(V.vol(c) for c in prior):
        return make(AGENT_ID, snap, status="DATA_UNAVAILABLE", market_regime="DATA UNAVAILABLE",
                    thesis="No complete prior trading day with volume: no profile.",
                    missing_data=["prior-day 15m volume"], invalidation_conditions=["Not applicable."], **common)
    if snap.status(tf) == "STALE":
        return make(AGENT_ID, snap, status="STALE", market_regime="unknown", thesis="15m candles stale.",
                    missing_data=["fresh 15m candles"], invalidation_conditions=["Not applicable."], **common)
    prof = engine.day_profiles([dict(c, v=V.vol(c)) for c in prior], sec).get(ref)
    if not prof:
        return make(AGENT_ID, snap, status="DATA_UNAVAILABLE", market_regime="DATA UNAVAILABLE",
                    thesis="Profile could not be built.", missing_data=["prior-day profile"],
                    invalidation_conditions=["Not applicable."], **common)
    poc, vah, val = prof
    last = p[-1]["c"]
    loc = location(last, poc, vah, val)
    a = I.atr(p, 14)[-1]
    today = [c for c in p if c["t"] // V.DAY == day]
    dev = engine.day_profiles([dict(c, v=V.vol(c)) for c in today], sec).get(day) if today else None
    ctx = {"day": ref * V.DAY, "poc": I.r2(poc), "vah": I.r2(vah), "val": I.r2(val), "close": I.r2(last),
           "location": loc, "close_minus_poc_atr": I.r2((last - poc) / a) if a else None,
           "developing_poc": I.r2(dev[0]) if dev else None, "volume_venue_note":
           "venue-specific proxy volume (PAXG / COMEX futures), not spot gold volume"}
    sup = [ev(f"Prior-day {k.upper()}", ctx[k], f"candles.{tf}", "VP-levels") for k in ("poc", "vah", "val")]
    sup.append(ev("Last close relative to the prior-day value area", loc, f"candles.{tf}", "VP-location"))
    return make(AGENT_ID, snap, status="VALID", decision="WAIT", market_regime=f"prior-day value: {loc}",
                thesis=f"Prior-day POC {ctx['poc']}, value area {ctx['val']}-{ctx['vah']}; last close {ctx['close']} is {loc}.",
                supporting=sup, invalidation_conditions=["A new UTC day replaces the reference profile."],
                risk_notes=["Volume is a venue proxy; levels are hypotheses until Phase 3 shows an out-of-sample effect."],
                missing_data=[], context=ctx, **common)
