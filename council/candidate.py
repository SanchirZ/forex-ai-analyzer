"""Candidate signal: the EXISTING engine signal, kept or blocked by the evidence analysts.

The old signal is never changed. Next to it, each pre-registered rule set ("variant") gives its own
candidate decision, so old and candidate can be compared on exactly the same trades (historical
replay: research/backtest_orderflow_vp.py; forward shadow test: council_candidates).

Pre-registered rules (candidate-1.0.0; fixed BEFORE any out-of-sample result was seen):
  DQ-1  Data Quality vetoes the price data (stale, holes, price far from the last close) -> block
  VP-1  value side: BUY blocked if the entry is below the prior-day POC, SELL if above it
  VP-2  room: blocked if a prior-day POC/VAH/VAL lies between the entry and TP1, closer than 0.5R
  OF-1  order flow: no validated rule -> never applied (recorded as "disabled" / "unavailable")
A rule whose input is DATA_UNAVAILABLE (or volume graded unreliable) is "unavailable" and does not
change the signal; how often that happens is reported with every result.
Variants: DQ, VP1, VP2, VP1+VP2, ALL (= DQ + VP1 + VP2).
"""
from . import config as C

VARIANTS = {"DQ": ("DQ-1",), "VP1": ("VP-1",), "VP2": ("VP-2",), "VP1+VP2": ("VP-1", "VP-2"),
            "ALL": ("DQ-1", "VP-1", "VP-2")}
PRIMARY = "ALL"


def signal_id(sig):
    return f"{sig.get('kind')}|{sig.get('tf')}|{int(sig['t'])}"


def old_view(sig):
    d = sig.get("dir")
    return {"id": signal_id(sig), "t": int(sig["t"]), "tf": sig.get("tf"), "kind": sig.get("kind"),
            "decision": "BUY" if d == 1 else "SELL" if d == -1 else "WAIT",
            "entry": sig.get("entry"), "sl": sig.get("sl"), "tps": list(sig.get("tps") or [])}


def rules(sig, ev):
    """{rule id: {"result": "pass"|"block"|"unavailable"|"disabled", "why": str}}"""
    dq, vp, of = ev.get("data_quality_analyst"), ev.get("volume_profile_analyst"), ev.get("order_flow_analyst")
    d, entry, sl = sig.get("dir"), sig.get("entry"), sig.get("sl")
    tps = list(sig.get("tps") or [])
    out = {}
    # DQ-1
    if not dq or dq.get("status") != "VALID":
        out["DQ-1"] = {"result": "unavailable", "why": "no data-quality report"}
    elif (dq.get("veto") or {}).get("active"):
        out["DQ-1"] = {"result": "block", "why": "; ".join((dq.get("context") or {}).get("issues") or []) or "price data"}
    else:
        out["DQ-1"] = {"result": "pass", "why": "price inputs usable"}
    # VP-1 / VP-2 need a valid profile AND volume graded OK by the independent Data Quality Analyst
    vol_ok = bool(dq and dq.get("status") == "VALID" and (dq.get("context") or {}).get("volume") == "OK")
    vctx = (vp or {}).get("context") or {}
    if not vp or vp.get("status") != "VALID" or not vol_ok or None in (entry, sl, d):
        why = ("volume profile " + ((vp or {}).get("status") or "missing")) if not vp or vp.get("status") != "VALID" \
            else "volume not graded OK by Data Quality" if not vol_ok else "signal lacks entry/stop"
        out["VP-1"] = out["VP-2"] = {"result": "unavailable", "why": why}
    else:
        poc = vctx["poc"]
        bad = (d > 0 and entry < poc) or (d < 0 and entry > poc)
        out["VP-1"] = {"result": "block" if bad else "pass",
                       "why": f"entry {entry} {'below' if entry < poc else 'above'} prior-day POC {poc}"}
        risk = abs(entry - sl)
        tp1 = tps[0] if tps else None
        if not risk or tp1 is None:
            out["VP-2"] = {"result": "unavailable", "why": "no risk or TP1"}
        else:
            lim = C.CANDIDATE["room_r"] * risk
            near = [lv for lv in (vctx["poc"], vctx["vah"], vctx["val"])
                    if (lv - entry) * d > 0 and (tp1 - lv) * d > 0 and abs(lv - entry) < lim]
            out["VP-2"] = {"result": "block" if near else "pass",
                           "why": (f"profile level {near[0]} within {C.CANDIDATE['room_r']}R ahead" if near
                                   else "no profile level within 0.5R before TP1")}
    # OF-1
    out["OF-1"] = {"result": "disabled" if of and of.get("status") == "VALID" else "unavailable",
                   "why": "no validated order-flow rule" if of and of.get("status") == "VALID"
                   else "no Level 2 order flow (DATA UNAVAILABLE)"}
    return out


def evaluate(sig, ev):
    """The old signal and every variant's candidate decision for it."""
    old = old_view(sig)
    rs = rules(sig, ev)
    variants = {}
    for name, ids in VARIANTS.items():
        blocked = [i for i in ids if rs[i]["result"] == "block"]
        unavailable = [i for i in ids if rs[i]["result"] == "unavailable"]
        variants[name] = {"decision": "WAIT" if blocked else old["decision"], "blocked_by": blocked,
                          "unavailable": unavailable}
    return {"old": old, "rules": rs, "variants": variants, "candidate": variants[PRIMARY],
            "candidate_version": C.candidate_version(), "shadow_only": True}
