"""Order Flow Analyst: real Level 2 order book and aggressor-side trades ONLY.

The site has no such feed for gold today. What exists is NOT order flow and is never used as such:
  - candle volume (any venue): no bid/ask split, no aggressor side;
  - the PAXG best bid/ask stream (Binance bookTicker) in the browser: top of book of a crypto token,
    not a depth-of-book of gold.
So with snapshot.orderflow None (today: always) the analyst returns DATA_UNAVAILABLE and states what
is missing. Nothing is inferred from candles.

Expected input, once a licensed real feed exists (e.g. CME MDP 3.0 depth for GC futures, or a
broker's XAUUSD depth with trade aggressor flags):
  {"kind": "L2", "venue": "...", "instrument": "GC" | "XAUUSD", "as_of": unix_s,
   "bids": [[price, size], ...] best first, "asks": [[price, size], ...] best first,
   "trades": [[t, price, size, "buy"|"sell"], ...]}   # side = aggressor
With a valid input it reports top-of-book depth imbalance and aggressor delta as CONTEXT; no order
flow rule has decision weight until one is validated out of sample (none exists yet; historical L2
is not available, so validation needs forward collection first).
"""
from .. import config as C
from .. import indicators as I
from ..report import evidence as ev
from ..report import make

AGENT_ID = "order_flow_analyst"
P = C.ORDER_FLOW
EVIDENCE = ("No validated order-flow rule exists for this system. Inputs must be real Level 2 depth and "
            "aggressor-flagged trades; no historical L2 is available, so no backtest is possible yet.")
NEEDED = ["Level 2 order book (depth by price, both sides) for gold (GC futures or XAUUSD)",
          "trades with aggressor side (buy/sell initiated)"]


def _validate(of, taken_at):
    why = []
    if of.get("kind") != "L2":
        why.append(f"kind {of.get('kind')!r} is not L2 (top of book / candles are not order flow)")
    inst = str(of.get("instrument", "")).upper()
    if not any(k in inst for k in P["instruments"]) or "PAXG" in inst:
        why.append(f"instrument {inst or '?'} is not gold")
    if not of.get("venue"):
        why.append("venue not declared")
    bids, asks = list(of.get("bids") or []), list(of.get("asks") or [])
    if len(bids) < P["min_levels"] or len(asks) < P["min_levels"]:
        why.append(f"fewer than {P['min_levels']} levels per side")
    try:
        bp = [float(x[0]) for x in bids]
        ap = [float(x[0]) for x in asks]
        if bp != sorted(bp, reverse=True) or ap != sorted(ap) or (bp and ap and bp[0] >= ap[0]):
            why.append("book not ordered or crossed")
    except (TypeError, ValueError, IndexError):
        why.append("malformed book levels")
    try:
        age = taken_at - float(of.get("as_of"))
        if age > P["max_age_sec"] or age < -1:
            why.append(f"book {round(age, 1)}s old")
    except (TypeError, ValueError):
        why.append("as_of missing")
    return why


def analyze(snap):
    common = dict(rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="context",
                  rules_implemented=["OF-validate", "OF-imbalance (context)", "OF-delta (context)"],
                  rules_disabled=[{"rule": "OF decision rules", "why": "no real L2 history; nothing validated"},
                                  {"rule": "candle-derived 'order flow'", "why": "not order flow: never computed"}],
                  sources=["research/orderflow_volume_profile.md"], features_used=["orderflow"],
                  entry_conditions={"type": "none", "note": "order-flow analyst: never proposes"},
                  stop_loss_reasoning="Not applicable.", invalidation_conditions=["Not applicable."])
    of = snap.orderflow
    if of is None:
        return make(AGENT_ID, snap, status="DATA_UNAVAILABLE", market_regime="DATA UNAVAILABLE",
                    thesis="No Level 2 order book or aggressor-side trades for gold: order flow cannot be assessed. "
                           "Nothing is inferred from candles or from the PAXG top of book.",
                    missing_data=[f"{x}: DATA UNAVAILABLE" for x in NEEDED],
                    data_quality={"orderflow": "UNAVAILABLE"}, **common)
    why = _validate(of, snap.taken_at)
    if why:
        return make(AGENT_ID, snap, status="DATA_UNAVAILABLE", market_regime="DATA UNAVAILABLE",
                    thesis="Order-flow input rejected: " + "; ".join(why) + ".",
                    missing_data=[f"valid Level 2 input ({w})" for w in why],
                    data_quality={"orderflow": "REJECTED"}, **common)
    n = P["min_levels"]
    bsz = sum(float(x[1]) for x in of["bids"][:n])
    asz = sum(float(x[1]) for x in of["asks"][:n])
    imb = (bsz - asz) / (bsz + asz) if bsz + asz else None
    t0 = snap.taken_at - P["trade_window_sec"]
    tr = [x for x in (of.get("trades") or []) if float(x[0]) >= t0]
    buy = sum(float(x[2]) for x in tr if x[3] == "buy")
    sell = sum(float(x[2]) for x in tr if x[3] == "sell")
    ctx = {"venue": of["venue"], "instrument": of["instrument"], "book_imbalance_top": I.r2(imb, 3),
           "levels": n, "aggressor_delta": I.r2(buy - sell, 3), "trades_in_window": len(tr),
           "window_sec": P["trade_window_sec"], "weight": "none (context; no validated rule)"}
    return make(AGENT_ID, snap, status="VALID", decision="WAIT", market_regime="order flow (context only)",
                thesis=f"Top-{n} book imbalance {ctx['book_imbalance_top']}, aggressor delta {ctx['aggressor_delta']} "
                       f"over {P['trade_window_sec']}s on {of['venue']}. Context only.",
                supporting=[ev("Top-of-book depth imbalance", ctx["book_imbalance_top"], "orderflow", "OF-imbalance"),
                            ev("Aggressor delta", ctx["aggressor_delta"], "orderflow", "OF-delta")],
                risk_notes=["No order-flow rule is validated; this carries no decision weight."],
                missing_data=[], context=ctx, data_quality={"orderflow": "VALID_L2"}, **common)
