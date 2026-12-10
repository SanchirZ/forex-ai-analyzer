"""Shadow-mode runner and kill switch.

The Council runs only when BOTH are on:
  1. the environment variable COUNCIL_SHADOW_ENABLED=1 (default: off; set by the owner on the
     server, never by this code), and
  2. the database switch council_meta/switch (default on; any admin can turn it OFF instantly
     with POST /council/switch; only the owner can turn it back on).
Optional automatic runs: COUNCIL_SHADOW_AUTO=1 as well starts a background loop that processes the
newest closed 5m snapshot every COUNCIL_SHADOW_EVERY seconds (default 300). Duplicate snapshots are
skipped by the store. Nothing is pushed, published or traded.
"""
import hashlib
import os
import threading
import time
import traceback

from . import config as C
from . import candidate, council, metrics, snapshot, store
from .agents import AGENTS
from .evidence import ANALYSTS
from .report import make
from .snapshot import thaw

ENV, AUTO_ENV, EVERY_ENV = "COUNCIL_SHADOW_ENABLED", "COUNCIL_SHADOW_AUTO", "COUNCIL_SHADOW_EVERY"
_deps = {}
_loop = {"thread": None, "stop": threading.Event()}
_lock = threading.Lock()
_clock = time.time                                  # replaced in tests to pin the snapshot time


def configure(**deps):
    """market_signals, get_price, get_news, news_status, market_closed: main.py's own read-only
    functions (market_closed is the site's XAUUSD market-hours rule, used for the snapshot)."""
    _deps.update(deps)


def env_enabled():
    return os.getenv(ENV, "").strip() == "1"


def state():
    sw = store.get_switch()
    return {"enabled": env_enabled() and bool(sw.get("enabled")), "env_enabled": env_enabled(),
            "switch": {"enabled": bool(sw.get("enabled")), "by": sw.get("by"), "at": sw.get("at")},
            "auto": os.getenv(AUTO_ENV, "").strip() == "1", "auto_running": bool(_loop["thread"] and _loop["thread"].is_alive()),
            "council_version": C.council_version(),
            "agents": {a.AGENT_ID: C.rule_version(a.AGENT_ID) for a in AGENTS},
            "runs": store.count(), "mode": "shadow (admin-only, never published, no orders)"}


def enabled():
    return env_enabled() and bool(store.get_switch().get("enabled"))


def run_agents(snap):
    """Each agent gets the same frozen snapshot and nothing else. An agent that crashes gives a
    DATA_UNAVAILABLE report instead of stopping the others."""
    reports = {}
    for agent in AGENTS:
        try:
            reports[agent.AGENT_ID] = agent.analyze(snap)
        except Exception as exc:
            traceback.print_exc()
            reports[agent.AGENT_ID] = make(agent.AGENT_ID, snap, rule_version=C.rule_version(agent.AGENT_ID),
                                           evidence_level="n/a", status="DATA_UNAVAILABLE",
                                           thesis=f"Agent error: {type(exc).__name__}.",
                                           missing_data=[f"agent error: {type(exc).__name__}"])
    return reports


def run_evidence(snap):
    """The three evidence analysts (Data Quality, Volume Profile, Order Flow), same isolation as the
    agents. Their reports never reach council.decide."""
    reports = {}
    for a in ANALYSTS:
        try:
            reports[a.AGENT_ID] = a.analyze(snap)
        except Exception as exc:
            traceback.print_exc()
            reports[a.AGENT_ID] = make(a.AGENT_ID, snap, rule_version=C.rule_version(a.AGENT_ID),
                                       evidence_level="n/a", status="DATA_UNAVAILABLE",
                                       thesis=f"Analyst error: {type(exc).__name__}.",
                                       missing_data=[f"analyst error: {type(exc).__name__}"])
    return reports


def fresh_signals(sigs, taken_at):
    """Engine signals whose bar closed at most two bars before the snapshot: the ones a person
    would have seen at that moment. (Older ones were decided with data the snapshot no longer is.)"""
    out = []
    for s in sigs or []:
        if not isinstance(s, dict) or s.get("t") is None or s.get("tf") not in snapshot.TF_SEC:
            continue
        sec = snapshot.TF_SEC[s["tf"]]
        decided = int(s["t"]) + sec
        if decided <= taken_at and taken_at - decided <= 2 * sec:
            out.append(s)
    return out


def record_candidates(sigs, snap, ev, now):
    """Shadow Mode: store old vs candidate for each fresh engine signal (once), and fill in the
    outcome of earlier ones that the engine has since closed. Never changes the engine signal."""
    added = 0
    for s in fresh_signals(sigs, snap.taken_at):
        doc = candidate.evaluate(s, ev)
        doc.update({"_id": doc["old"]["id"], "recorded_at": int(now), "snapshot_key": snap.content_key,
                    "evidence": {k: {"status": r.get("status"), "context": r.get("context"),
                                     "missing_data": r.get("missing_data")} for k, r in thaw(ev).items()},
                    "outcome": None})
        added += bool(store.record_candidate(doc))
    closed = 0
    by_id = {candidate.signal_id(s): s for s in sigs or [] if isinstance(s, dict) and s.get("t") is not None}
    for d in store.open_candidates():
        s = by_id.get(d["_id"])
        if s and s.get("result") in metrics.CLOSED and s.get("r") is not None:
            risk = abs((s.get("entry") or 0) - (s.get("sl") or 0))
            store.set_outcome(d["_id"], s["result"], s["r"], s.get("exit_t"), risk)
            closed += 1
    return {"recorded": added, "outcomes": closed}


def candidate_report(limit=200):
    """Forward shadow results: old signal vs each variant, after costs, on closed signals only."""
    docs = store.candidates(limit)
    done = [d for d in docs if d.get("outcome") and d["outcome"].get("risk")]
    trades = lambda keep: [dict(d["outcome"]) for d in sorted(done, key=lambda d: d["old"]["t"]) if keep(d)]
    old = trades(lambda d: True)
    out = {"old": metrics.summary(old), "variants": {}}
    for v in candidate.VARIANTS:
        kept = trades(lambda d, v=v: d["variants"][v]["decision"] != "WAIT")
        out["variants"][v] = dict(metrics.summary(kept), blocked=len(old) - len(kept),
                                  expectancy_diff=metrics.bootstrap_diff(kept, old))
    return {"candidates": [{k: d.get(k) for k in ("_id", "recorded_at", "old", "rules", "variants",
                                                     "candidate_version", "outcome")} for d in docs],
            "closed": len(done), "open": len(docs) - len(done), "forward_metrics": out,
            "note": "shadow only: production signals are unchanged; small samples prove nothing",
            "orderflow": "DATA_UNAVAILABLE unless a validated Level 2 feed is connected"}


def run_key(snap):
    raw = "|".join([snap.content_key, C.council_version()] + [C.rule_version(a.AGENT_ID) for a in AGENTS])
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def _existing(sigs, snap):
    """The engine's newest signal before the snapshot: shown for comparison ONLY."""
    past = [s for s in sigs if isinstance(s, dict) and s.get("t") is not None and s["t"] <= snap.taken_at]
    if not past:
        return {"engine_latest_signal": None, "note": "comparison only; the Council never changes it"}
    s = max(past, key=lambda x: x["t"])
    return {"engine_latest_signal": {k: s.get(k) for k in ("t", "tf", "kind", "dir", "entry", "sl")},
            "note": "comparison only; the Council never changes it"}


def process(snap, existing=None, trigger="admin", now=None, signals=None):
    """Run the agents and the Council on one snapshot and store it once. Returns
    {"status": "done" | "duplicate" | "error", "id", "run"}."""
    rid = run_key(snap)
    created = int(_clock() if now is None else now)       # explicit `now` only in tests and replays
    head = {"created_at": created, "trigger": trigger, "snapshot_key": snap.content_key,
            "snapshot_taken_at": snap.taken_at, "snapshot_meta": snap.meta(),
            "council_version": C.council_version(),
            "rule_versions": {a.AGENT_ID: C.rule_version(a.AGENT_ID) for a in AGENTS},
            "existing_signal": existing or {"engine_latest_signal": None}, "shadow_only": True}
    prior = store.claim(rid, head)
    if prior is not None:
        return {"status": "duplicate", "id": rid, "run": prior}
    try:
        store.save_snapshot(snap.content_key, snap.to_doc())
        reports = run_agents(snap)
        decided_at = _clock() if now is None else now      # the real current time, never snap.taken_at
        decision = council.decide(snap, reports, now=decided_at)
        ev = run_evidence(snap)                            # shadow evidence: never passed to decide()
        cand = record_candidates(signals, snap, ev, decided_at) if signals is not None else None
        store.finish(rid, {"status": "done", "reports": thaw(reports), "decision": thaw(decision),
                           "evidence": thaw(ev), "candidates": cand,
                           "candidate_version": C.candidate_version()})
    except Exception as exc:
        traceback.print_exc()
        store.finish(rid, {"status": "error", "error": type(exc).__name__})
        return {"status": "error", "id": rid, "run": store.run(rid)}
    return {"status": "done", "id": rid, "run": store.run(rid)}


def run_once(trigger="admin", now=None):
    if not enabled():
        return {"status": "disabled", "id": None, "run": None}
    if "market_signals" not in _deps:
        raise RuntimeError("council runner not configured")
    with _lock:
        snap, sigs = snapshot.from_market(_deps["market_signals"], _deps.get("get_price"), _deps.get("get_news"),
                                          _deps.get("news_status"), now=now or _clock(),
                                          market_closed=_deps.get("market_closed"))
        if not enabled():                       # switched off while the candles were fetched
            return {"status": "disabled", "id": None, "run": None}
        return process(snap, _existing(sigs, snap), trigger=trigger, signals=sigs)


def _auto():
    every = max(60, int(os.getenv(EVERY_ENV, "300") or 300))
    while not _loop["stop"].wait(every):
        try:
            if enabled():
                run_once(trigger="auto")
        except Exception as exc:
            print(f"council: auto run failed ({type(exc).__name__})", flush=True)


def start():
    """Called at server start. Does nothing unless COUNCIL_SHADOW_ENABLED=1 and COUNCIL_SHADOW_AUTO=1."""
    if not (env_enabled() and os.getenv(AUTO_ENV, "").strip() == "1"):
        return False
    if _loop["thread"] and _loop["thread"].is_alive():
        return True
    threading.Thread(target=store.ensure_indexes, daemon=True).start()
    _loop["stop"].clear()
    _loop["thread"] = threading.Thread(target=_auto, name="council-shadow", daemon=True)
    _loop["thread"].start()
    return True


def stop():
    _loop["stop"].set()
