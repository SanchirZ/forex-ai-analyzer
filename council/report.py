"""The agent output contract, and its validation.

Every agent returns exactly the fields of FIELDS (plus the optional EXTRA ones). There is no field
for a confidence percentage, a probability or a win rate, and validate() rejects any key that
looks like one anywhere in a report.
"""
DECISIONS = ("LONG", "SHORT", "WAIT")
STATUSES = ("VALID", "DATA_UNAVAILABLE", "STALE")
FIELDS = ("agent_id", "decision", "status", "market_regime", "thesis", "supporting_evidence",
          "contradicting_evidence", "entry_conditions", "invalidation_conditions", "stop_loss_reasoning",
          "risk_notes", "missing_data", "evidence_level", "rule_version", "snapshot_timestamp")
EXTRA = ("role", "veto", "setup", "context", "features_used", "rules_implemented", "rules_disabled",
         "sources", "data_quality", "disclosure")
FORBIDDEN = ("confidence", "probab", "win_rate", "winrate", "certainty")
DISCLOSURE = ("Algorithmic model of publicly documented methods; not affiliated with or endorsed by the "
              "person named; not investment advice. Shadow mode: admin-only, never published.")


class ContractError(ValueError):
    pass


def evidence(fact, value=None, source=None, rule=None):
    return {"fact": fact, "value": value, "source": source, "rule": rule}


def make(agent_id, snapshot, *, rule_version, evidence_level, decision="WAIT", status="VALID",
         market_regime="unknown", thesis="", supporting=(), contradicting=(), entry_conditions=None,
         invalidation_conditions=(), stop_loss_reasoning="", risk_notes=(), missing_data=(), **extra):
    if status != "VALID":
        decision = "WAIT"                       # an agent without valid data never takes a side
    rep = {
        "agent_id": agent_id,
        "decision": decision,
        "status": status,
        "market_regime": market_regime,
        "thesis": thesis,
        "supporting_evidence": list(supporting),
        "contradicting_evidence": list(contradicting),
        "entry_conditions": entry_conditions or {"type": "none"},
        "invalidation_conditions": list(invalidation_conditions),
        "stop_loss_reasoning": stop_loss_reasoning,
        "risk_notes": list(risk_notes),
        "missing_data": list(missing_data),
        "evidence_level": evidence_level,
        "rule_version": rule_version,
        "snapshot_timestamp": snapshot.taken_at,
    }
    extra.setdefault("veto", {"active": False, "directions": [], "code": None})
    extra.setdefault("disclosure", DISCLOSURE)
    for k, v in extra.items():
        if k not in EXTRA:
            raise ContractError(f"unknown report field {k}")
        rep[k] = v
    validate(rep)
    return rep


def _walk_keys(v, path=""):
    if isinstance(v, dict):
        for k, x in v.items():
            yield f"{path}.{k}", str(k)
            yield from _walk_keys(x, f"{path}.{k}")
    elif isinstance(v, (list, tuple)):
        for i, x in enumerate(v):
            yield from _walk_keys(x, f"{path}[{i}]")


def validate(rep):
    """Raise ContractError when a report breaks the contract."""
    if not isinstance(rep, dict):
        raise ContractError("report is not a dict")
    missing = [f for f in FIELDS if f not in rep]
    if missing:
        raise ContractError(f"missing fields: {missing}")
    unknown = [k for k in rep if k not in FIELDS and k not in EXTRA]
    if unknown:
        raise ContractError(f"unknown fields: {unknown}")
    if rep["decision"] not in DECISIONS:
        raise ContractError(f"bad decision {rep['decision']!r}")
    if rep["status"] not in STATUSES:
        raise ContractError(f"bad status {rep['status']!r}")
    if rep["status"] != "VALID" and rep["decision"] != "WAIT":
        raise ContractError("an agent without valid data must say WAIT")
    for path, k in _walk_keys(rep):
        if any(w in k.lower() for w in FORBIDDEN):
            raise ContractError(f"forbidden field {path} (no confidence or probability numbers)")
    veto = rep.get("veto") or {}
    if veto.get("active") and not set(veto.get("directions") or ()) <= {"LONG", "SHORT"}:
        raise ContractError("veto directions must be LONG and/or SHORT")
    setup = rep.get("setup")
    if rep["decision"] in ("LONG", "SHORT") and rep.get("role") == "setup":
        if not setup or not all(setup.get(k) is not None for k in ("entry", "stop", "target")):
            raise ContractError("a setup agent's LONG/SHORT needs entry, stop and target")
    return rep
