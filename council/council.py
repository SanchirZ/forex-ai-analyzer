"""The Council: compares the five agent reports and returns LONG / SHORT / WAIT.

No majority vote and no count of agreeing agents: all five read the same gold prices, so their
agreement is not independent confirmation (Phase 1.1 measured correlations up to 0.65). Agreement
is reported for transparency only. Default is WAIT; the Council can and usually does reject every
trade. Rules, in order (research/trading_council_architecture.md section 4):

  1  data gate      snapshot too old, market closed, decision timeframes not OK -> WAIT
  1b contract       a report that breaks the output contract is treated as unreliable
  2  setup needed   Brooks or Raschke must propose LONG/SHORT with entry, stop and target -> else WAIT
  3  conflict       setup agents propose opposite directions -> WAIT
  4  vetoes         any valid agent's veto on the direction -> WAIT (a single veto suffices)
  5  regime         a valid regime agent whose thesis is invalidated against the direction -> WAIT
                    (Soros failed test / counter-trend veto arrive as vetoes in rule 4)
  6  agreement      listed, never counted
  7  risk           R:R after costs >= the proposing agent's own threshold; cost <= 15% of the stop;
                    2R / 3R / 5R against the 4H structure reported, none imposed
  -> LONG / SHORT, flagged experimental when the setup is experimental (Raschke R4/R5)
"""
import math
import time

from . import config as C
from . import indicators as I
from .report import ContractError, validate

SETUP_AGENTS = ("brooks_inspired", "raschke_inspired")
SETUP_PRIORITY = ("brooks_inspired", "raschke_inspired")     # documented order, not a quality ranking
MIN_RR = {"brooks_inspired": C.BROOKS["min_rr"], "raschke_inspired": C.RASCHKE["min_rr"]}
# measured on XAUUSD 15m history in Phase 1.1 (research/phase_1_1_measurements.json, proxies of each
# agent's view): agreement between these pairs is the SAME information, not extra confirmation
MEASURED_CORRELATION = [
    {"pair": ["brooks_inspired", "existing /analyze rule"], "corr": 0.65, "source": "phase_1_1_measurements.json B"},
    {"pair": ["soros_inspired", "ptj_inspired"], "corr": 0.54, "source": "phase_1_1_measurements.json B"},
    {"pair": ["brooks_inspired", "raschke_inspired"], "corr": 0.23, "source": "phase_1_1_measurements.json B"},
]
OPP = {"LONG": "SHORT", "SHORT": "LONG"}


def _out(decision, rule, reason, summary, **kw):
    d = {"decision": decision, "decided_by_rule": rule, "reason_code": reason, "summary": summary,
         "council_version": C.council_version(), "shadow_only": True,
         "counted_agreement_as_confirmation": False, "majority_vote": False}
    d.update(kw)
    return d


def _shared_features(reports, ids):
    out = []
    ids = list(ids)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a = set(reports[ids[i]].get("features_used") or [])
            b = set(reports[ids[j]].get("features_used") or [])
            sh = sorted(a & b)
            if sh:
                out.append({"agents": [ids[i], ids[j]], "shared_features": sh})
    return out


def _seconds(v):
    """A finite number of seconds, or None (bool, NaN, inf, text are not times)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def decide(snapshot, reports, now=None):
    """now: the current time in Unix seconds when the decision is made. Defaults to the wall
    clock; it is NEVER the snapshot's own time. Tests and historical replays pass it explicitly."""
    now = _seconds(time.time() if now is None else now)
    taken = _seconds(snapshot.taken_at)
    age = None if now is None or taken is None else now - taken
    dq = {tf: snapshot.status(tf) for tf in C.TIMEFRAMES}
    base = {"data_quality": {"timeframes": dq, "market_open": snapshot.market_open,
                             "snapshot_age_sec": None if age is None else round(age, 3),
                             "news_status": snapshot.news_status},
            "snapshot_key": snapshot.content_key}

    # ---- rule 1: freshness first (age = now - snapshot.taken_at; 0 <= age <= 120 s is fresh)
    if age is None:
        return _out("WAIT", 1, "snapshot_time_invalid", "Snapshot or decision time is not a valid time.", **base)
    if age < 0:
        return _out("WAIT", 1, "snapshot_future", f"Snapshot is dated {round(-age, 3)}s in the future.", **base)
    if age > C.SNAPSHOT_MAX_AGE:
        return _out("WAIT", 1, "snapshot_stale", f"Snapshot is {round(age, 3)}s old (max {C.SNAPSHOT_MAX_AGE}s).", **base)
    if not snapshot.market_open:
        return _out("WAIT", 1, "market_closed", "Gold market closed: no decision.", **base)
    bad = [tf for tf in C.DECISION_TFS if not snapshot.ok(tf)]
    if bad:
        return _out("WAIT", 1, "data", "Decision timeframes not usable: " +
                    ", ".join(f"{tf} {snapshot.status(tf)}" for tf in bad) + ".", **base)

    # ---- rule 1b: missing or unreliable inputs
    valid, unreliable, missing = {}, [], []
    for aid, rep in reports.items():
        try:
            validate(rep)
        except ContractError as exc:
            unreliable.append({"agent": aid, "why": f"contract: {exc}"})
            continue
        if rep.get("snapshot_timestamp") != snapshot.taken_at:
            unreliable.append({"agent": aid, "why": "report is for a different snapshot"})
            continue
        if rep["status"] != "VALID":
            unreliable.append({"agent": aid, "why": rep["status"]})
        for m in rep.get("missing_data") or []:
            missing.append(f"{aid}: {m}")
        valid[aid] = rep
    ok = {a: r for a, r in valid.items() if r["status"] == "VALID"}
    stances = {a: r["decision"] for a, r in valid.items()}
    base.update(missing_inputs=missing, unreliable_inputs=unreliable, stances=stances,
                correlated_signals={"shared_features": _shared_features(valid, valid.keys()),
                                    "measured": MEASURED_CORRELATION})
    vetoes = [{"agent": a, "directions": list(r["veto"]["directions"]), "code": r["veto"].get("code"),
               "rule": r["veto"].get("rule")} for a, r in ok.items() if (r.get("veto") or {}).get("active")]
    base["vetoes"] = vetoes

    # ---- rule 2: a setup agent must propose a concrete trade
    props = {a: ok[a] for a in SETUP_AGENTS if a in ok and ok[a]["decision"] in ("LONG", "SHORT")
             and ok[a].get("role") == "setup"}
    if not props:
        return _out("WAIT", 2, "no_setup", "No setup agent proposes a trade with entry, stop and target.", **base)

    # ---- rule 3: conflicting setups
    dirs = {r["decision"] for r in props.values()}
    if len(dirs) > 1:
        return _out("WAIT", 3, "setup_conflict",
                    "Setup agents disagree: " + ", ".join(f"{a} {r['decision']}" for a, r in props.items()) + ".", **base)
    d = dirs.pop()
    proposer = next(a for a in SETUP_PRIORITY if a in props)
    setup = dict(props[proposer]["setup"])

    agree = [a for a, s in stances.items() if s == d]
    oppose = [a for a, s in stances.items() if s == OPP[d]]
    abstain = [a for a, s in stances.items() if s == "WAIT"]
    base.update(direction_considered=d, proposer=proposer,
                agreement={"agents": agree, "counted_as_confirmation": False,
                           "note": "Agents share the same price data; agreement is reported, never counted."},
                disagreement=[{"agent": a, "stance": stances[a], "thesis": valid[a]["thesis"]} for a in oppose],
                abstained=abstain)

    # ---- rule 4: vetoes (one is enough; never outvoted)
    against = [v for v in vetoes if d in v["directions"]]
    if against:
        return _out("WAIT", 4, "veto", f"{d} vetoed by " +
                    ", ".join(f"{v['agent']} ({v['code']})" for v in against) + ".", **base)

    # ---- rule 5: regime invalidation (only valid regime agents with complete required data)
    reg = ok.get("soros_inspired")
    if reg and (reg.get("context") or {}).get("stage") == "failed test" and reg["decision"] != d:
        side = (reg.get("context") or {}).get("side")
        if (side == 1 and d == "LONG") or (side == -1 and d == "SHORT"):
            return _out("WAIT", 5, "regime_invalidated", "Reflexivity thesis invalidated (failed test) against the proposal.",
                        **base)

    # ---- rule 7: risk check, recomputed here
    entry, stop, target = setup.get("entry"), setup.get("stop"), setup.get("target")
    if None in (entry, stop, target):
        return _out("WAIT", 7, "incomplete_setup", "Proposed setup lacks entry, stop or target.", **base)
    sgn = 1 if d == "LONG" else -1
    if (entry - stop) * sgn <= 0 or (target - entry) * sgn <= 0:
        return _out("WAIT", 7, "inconsistent_levels", "Stop or target on the wrong side of the entry.", **base)
    risk_oz = abs(entry - stop)
    rr = I.rr_after_costs(entry, stop, target, C.ROUND_TRIP_COST)
    cost_share = C.ROUND_TRIP_COST / risk_oz
    ptj = ok.get("ptj_inspired")
    pctx = (ptj or {}).get("context") or {}
    struct = pctx.get("resistance_4h") if d == "LONG" else pctx.get("support_4h")
    struct_rr = I.rr_after_costs(entry, stop, struct, C.ROUND_TRIP_COST) if struct is not None and (struct - entry) * sgn > 0 else None
    tiers = {f"{t:g}R": (None if struct_rr is None else struct_rr >= t) for t in C.PTJ["rr_tiers"]}
    risk = {"entry": entry, "stop": stop, "target": target, "timeframe": setup.get("tf"), "setup": setup.get("name"),
            "risk_per_oz": I.r2(risk_oz), "round_trip_cost": C.ROUND_TRIP_COST, "cost_share_of_stop": I.r2(cost_share, 3),
            "rr_after_costs": I.r2(rr, 3), "min_rr_of_proposer": MIN_RR[proposer],
            "structure_4h": struct, "rr_to_4h_structure_after_costs": I.r2(struct_rr, 3),
            "asymmetry_tiers_4h": tiers, "asymmetry_note": "C-J2 tiers reported side by side; no threshold imposed (no mandatory 5:1).",
            "risk_multiplier": pctx.get("risk_multiplier", 1.0),
            "usd_risk_per_0_01_lot": I.r2(risk_oz + C.ROUND_TRIP_COST),
            "lot": None, "lot_rule": "site calcPosition: 0.01 steps, never above the user's risk %, never rounded up",
            "time_stop_bars": setup.get("time_stop_bars"), "valid_until": setup.get("valid_until")}
    base["risk"] = risk
    if rr is None or rr < MIN_RR[proposer]:
        return _out("WAIT", 7, "rr_below_threshold", f"Reward/risk after costs {I.r2(rr)} below {MIN_RR[proposer]}.", **base)
    if cost_share > C.BROOKS["max_cost_share"]:
        return _out("WAIT", 7, "cost_too_large", f"Cost is {I.r2(100 * cost_share, 1)}% of the stop (max 15%).", **base)

    experimental = bool(setup.get("experimental"))
    summary = (f"{d} ({proposer} {setup.get('name')} on {setup.get('tf')}): entry {entry}, stop {stop}, target {target}, "
               f"reward/risk after costs {I.r2(rr)}. No veto. Agreement of {len(agree)} agent(s) reported, not counted.")
    if experimental:
        summary += " EXPERIMENTAL setup (unverified rule text)."
    return _out(d, 8, "all_checks_passed", summary, experimental=experimental, **base)
