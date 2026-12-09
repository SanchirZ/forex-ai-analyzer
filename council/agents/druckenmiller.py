"""Liquidity agent (inspired by Stanley Druckenmiller's published views on liquidity and macro).

It uses ONLY actual macro data in the snapshot. The site has no feed for any of them today, so it
returns status DATA_UNAVAILABLE, decision WAIT, and lists every missing input. It never fills a
gap with a proxy: EURUSD is NOT a dollar index (Phase 1.1: correlation with gold 0.36, -0.29 to
0.71 by quarter) and never produces a macro confirmation or veto.

Disabled until point-in-time macro data exists and is validated:
  I-D1 liquidity regime, I-D2 cross-market confirmation, I-D3 aligned-regime entries.
With every input present it still decides WAIT and reports the inputs as context only.
"""
from .. import config as C
from ..report import evidence as ev
from ..report import make

AGENT_ID = "druckenmiller_inspired"
EVIDENCE = ("High for the idea that liquidity and the Fed drive markets (DRU-01, DRU-03, search summaries "
            "only); no gold-specific rule was found. I-D1..I-D3 are entirely our interpretation and are "
            "disabled until real macro data exists.")
DISABLED = [{"rule": "I-D1", "why": "policy rate, real yield, broad dollar, Fed balance sheet: no data feed"},
            {"rule": "I-D2", "why": "dollar and real-yield series missing"},
            {"rule": "I-D3", "why": "depends on I-D1"},
            {"rule": "EURUSD as dollar proxy", "why": "not a substitute; never a confirmation or veto"}]


def analyze(snap):
    have = {k: v for k, v in snap.macro.items() if v is not None}
    missing = [f"macro.{k}: DATA UNAVAILABLE" for k in C.MACRO_INPUTS if k not in have]
    common = dict(rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="macro_regime",
                  rules_implemented=[], rules_disabled=DISABLED, sources=["DRU-01", "DRU-03", "DRU-06"],
                  features_used=[f"macro.{k}" for k in C.MACRO_INPUTS],
                  entry_conditions={"type": "none", "note": "macro agent: never proposes an entry"},
                  stop_loss_reasoning="Not applicable: no position is proposed.",
                  invalidation_conditions=["Not applicable while the macro inputs are unavailable."])
    if missing:
        return make(AGENT_ID, snap, status="DATA_UNAVAILABLE", market_regime="DATA UNAVAILABLE",
                    thesis="Macro liquidity regime cannot be assessed: required inputs are DATA UNAVAILABLE. "
                           "No proxy is substituted (EURUSD is not used).",
                    risk_notes=["No macro confirmation and no macro veto exist for this decision."],
                    missing_data=missing, data_quality={"macro": "DATA_UNAVAILABLE"}, **common)
    sup = [ev(f"macro.{k} (as provided, context only)", v if not isinstance(v, dict) else dict(v), "macro", "I-D1 (disabled)")
           for k, v in have.items()]
    return make(AGENT_ID, snap, status="VALID", decision="WAIT", market_regime="macro inputs present (rules disabled)",
                thesis="Macro inputs are present but I-D1..I-D3 are disabled until validated; reported as context only.",
                supporting=sup, risk_notes=["Macro inputs carry no decision weight until validated (Phase 3)."],
                missing_data=[], data_quality={"macro": "PRESENT_UNVALIDATED"}, **common)
