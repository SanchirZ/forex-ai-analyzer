"""Shadow storage: NEW collections only, separate from every existing trading collection.

  council_runs       one document per processed snapshot (_id = run key): reports, decision,
                     versions, timestamps, the engine's signal for comparison only
  council_snapshots  the frozen snapshot itself (_id = snapshot content key), for reproduction
  council_meta       the kill switch ({_id: "switch", enabled: bool, by, at})
  council_candidates one document per engine signal (_id = "kind|tf|t"): the OLD signal next to the
                     candidate decisions of the evidence analysts (shadow only), and later the old
                     signal's outcome, for the forward shadow test

Nothing here reads or writes users, journal, push, audit, wr_* or any other existing collection.
Duplicate processing is prevented by the unique _id of council_runs: the run is claimed with an
insert BEFORE any agent runs, so a second request for the same snapshot gets the first run back.
"""
import time

import accounts

RUNS, SNAPS, META, CANDS = "council_runs", "council_snapshots", "council_meta", "council_candidates"


def db(name):
    return accounts.users().database[name]


def is_duplicate(exc):
    return exc.__class__.__name__ == "DuplicateKeyError" or "duplicate key" in str(exc).lower()


def ensure_indexes():
    try:
        db(RUNS).create_index([("created_at", -1)], name="council_runs_created")
    except Exception as exc:
        print(f"council: indexes not ensured ({type(exc).__name__})", flush=True)


def get_switch():
    doc = db(META).find_one({"_id": "switch"})
    return doc or {"_id": "switch", "enabled": True, "by": None, "at": None}


def set_switch(enabled, by):
    db(META).update_one({"_id": "switch"}, {"$set": {"enabled": bool(enabled), "by": by, "at": int(time.time())}},
                        upsert=True)
    return get_switch()


def claim(run_id, doc):
    """Insert the run as 'running'. Returns None when claimed, else the existing run."""
    try:
        db(RUNS).insert_one(dict(doc, _id=run_id, status="running"))
        return None
    except Exception as exc:
        if not is_duplicate(exc):
            raise
    return db(RUNS).find_one({"_id": run_id})


def finish(run_id, fields):
    db(RUNS).update_one({"_id": run_id}, {"$set": dict(fields, finished_at=int(time.time()))})


def save_snapshot(key, doc):
    try:
        db(SNAPS).insert_one(dict(doc, _id=key))
    except Exception as exc:
        if not is_duplicate(exc):
            raise


def runs(limit=50):
    limit = max(1, min(int(limit or 50), 200))
    out = []
    for d in db(RUNS).find({}, {"reports": 0}).sort("created_at", -1).limit(limit):
        dec = d.get("decision") or {}
        out.append({"id": d["_id"], "status": d.get("status"), "created_at": d.get("created_at"),
                    "trigger": d.get("trigger"), "snapshot_taken_at": d.get("snapshot_taken_at"),
                    "decision": dec.get("decision"), "reason_code": dec.get("reason_code"),
                    "decided_by_rule": dec.get("decided_by_rule"), "experimental": dec.get("experimental", False),
                    "stances": dec.get("stances"), "council_version": d.get("council_version")})
    return out


def run(run_id):
    return db(RUNS).find_one({"_id": str(run_id or "")[:80]})


def snapshot_doc(key):
    return db(SNAPS).find_one({"_id": str(key or "")[:80]})


def count():
    return db(RUNS).count_documents({})


def record_candidate(doc):
    """Insert once per engine signal. Returns True when inserted, False when it already existed."""
    try:
        db(CANDS).insert_one(dict(doc))
        return True
    except Exception as exc:
        if not is_duplicate(exc):
            raise
    return False


def set_outcome(cid, result, r, exit_t, risk):
    """Record the old signal's closed outcome (same for every variant that kept it)."""
    return db(CANDS).update_one({"_id": cid, "outcome": None},
                                {"$set": {"outcome": {"result": result, "r": r, "exit_t": exit_t, "risk": risk}}})


def open_candidates(limit=500):
    return list(db(CANDS).find({"outcome": None}).sort("recorded_at", -1).limit(limit))


def candidates(limit=200):
    limit = max(1, min(int(limit or 200), 1000))
    return list(db(CANDS).find({}).sort("recorded_at", -1).limit(limit))
