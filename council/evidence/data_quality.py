"""Data Quality Analyst: can the price, volume and order-flow inputs of this snapshot be trusted?

Role: data_quality. It never proposes a trade (decision WAIT). It vetoes both directions when the
PRICE data a signal depends on is not usable, and it grades the VOLUME and ORDER FLOW inputs, which
the candidate signal uses to decide whether the Volume Profile / Order Flow evidence may count.

Checks (parameters: council/config.py DATA_QUALITY; all policy, not trading rules):
  price     decision timeframes (5m, 15m, 1h) status OK; <= 10% of the last 96 bars missing inside
            the session (holes shorter than one hour); live price vs last close <= 3 x ATR
  volume    the reference day (the last complete UTC trading day: what the Volume Profile uses): present, <= 20% bars without volume, no
            scale change > 20x vs the previous 10 days (a venue change PAXG <-> COMEX);
            recent window: flat filler bars (o=h=l=c, no volume) share
  orderflow present and declared as real Level 2 (checked in detail by the Order Flow Analyst)
"""
from .. import config as C
from .. import indicators as I
from ..report import evidence as ev
from ..report import make
from . import volume as V

AGENT_ID = "data_quality_analyst"
P = C.DATA_QUALITY
EVIDENCE = "Policy checks on the inputs; no trading rule and no attribution to any trader."


def _gaps(p, sec, n):
    """Bars missing inside the trading session among the last n bars: holes shorter than one hour.
    A pause of an hour or more is a session break (gold's daily 17:00-18:00 New York break, the
    weekend, a holiday), so no second market-hours definition is needed here."""
    w = p[-n:]
    if len(w) < 2:
        return 0, 0
    miss = 0
    for a, b in zip(w, w[1:]):
        step = b["t"] - a["t"]
        if sec < step < 3600:
            miss += step // sec - 1
    return miss, len(w) + miss


def analyze(snap):
    sup, con, missing, issues = [], [], [], []
    ctx = {}
    # ---- price
    price_ok = True
    for tf in C.DECISION_TFS:
        st = snap.status(tf)
        if st != "OK":
            price_ok = False
            issues.append(f"{tf} candles {st}")
            continue
        sec = {"5m": 300, "15m": 900, "1h": 3600}[tf]
        miss, exp = _gaps(list(snap.bars(tf)), sec, P["window"])
        share = miss / exp if exp else 0
        ctx[f"gap_share_{tf}"] = round(share, 3)
        if share > P["max_gap_share"]:
            price_ok = False
            issues.append(f"{tf}: {miss} of {exp} in-session bars missing")
    p15 = list(snap.bars("15m"))
    if snap.price is not None and len(p15) >= 15:
        a = I.atr(p15, 14)[-1]
        dev = abs(float(snap.price) - p15[-1]["c"])
        ctx["price_vs_close_atr"] = I.r2(dev / a) if a else None
        if a and dev > P["price_dev_atr"] * a:
            price_ok = False
            issues.append(f"live price {I.r2(dev)} away from the last close ({I.r2(dev / a)} ATR)")
    (sup if price_ok else con).append(ev("Price inputs usable", price_ok, "snapshot", "DQ-price"))

    # ---- volume (what the Volume Profile uses: the prior UTC day of 15m bars)
    tf = C.VOLUME_PROFILE["tf"]
    p = list(snap.bars(tf))
    vstat, vwhy, vstats = ("UNAVAILABLE", ["no candles"], {})
    if p:
        ref = V.reference_day(p, snap.taken_at // V.DAY, 900, C.VOLUME_PROFILE["min_day_bars"])
        if ref is None:
            vstat, vwhy, vstats = "UNAVAILABLE", ["no complete prior trading day"], {}
        else:
            vstat, vwhy, vstats = V.day_quality(p, ref, 900, P)
            vstats["day"] = ref * V.DAY
        w = p[-P["window"]:]
        flat = sum(1 for c in w if c["o"] == c["h"] == c["l"] == c["c"] and V.vol(c) == 0) / len(w)
        vstats["flat_share_window"] = round(flat, 3)
        if flat > P["max_flat"]:
            vwhy = vwhy + [f"{round(100 * flat, 1)}% flat filler bars in the last {len(w)}"]
            vstat = "UNRELIABLE" if vstat == "OK" else vstat
    if vstat != "OK":
        missing.append(f"reliable volume ({vstat}): " + "; ".join(vwhy))
    (sup if vstat == "OK" else con).append(ev("Prior-day volume usable for a profile", vstat, f"candles.{tf}", "DQ-volume"))

    # ---- order flow
    of = snap.orderflow
    of_stat = "UNAVAILABLE" if of is None else ("DECLARED_L2" if of.get("kind") == "L2" else "NOT_L2")
    if of_stat != "DECLARED_L2":
        missing.append("Level 2 order book and aggressor-side trades: DATA UNAVAILABLE" if of is None
                       else f"order-flow input is {of.get('kind')!r}, not Level 2")
    ctx.update(price=("OK" if price_ok else "BAD"), volume=vstat, volume_issues=vwhy, volume_stats=vstats,
               orderflow=of_stat, issues=issues)
    veto = {"active": not price_ok, "directions": [] if price_ok else ["LONG", "SHORT"],
            "code": None if price_ok else "price_data_unusable", "rule": None if price_ok else "DQ-price (policy)"}
    return make(AGENT_ID, snap, rule_version=C.rule_version(AGENT_ID), evidence_level=EVIDENCE, role="data_quality",
                decision="WAIT", status="VALID",
                market_regime=f"price {ctx['price']}, volume {vstat}, order flow {of_stat}",
                thesis=("Inputs: price " + ctx["price"] + f", prior-day volume {vstat}, order flow {of_stat}."
                        + (f" Issues: {'; '.join(issues + vwhy)}." if issues or vwhy else "")),
                supporting=sup, contradicting=con,
                entry_conditions={"type": "none", "note": "data-quality analyst: never proposes"},
                invalidation_conditions=["Any input check above failing."],
                stop_loss_reasoning="Not applicable.", risk_notes=[], missing_data=missing, veto=veto,
                context=ctx, rules_implemented=["DQ-price", "DQ-volume", "DQ-orderflow"], rules_disabled=[],
                sources=["research/orderflow_volume_profile.md"],
                features_used=["5m.bars", "15m.bars", "1h.bars", "15m.volume", "orderflow"],
                data_quality={tf: snap.status(tf) for tf in C.TIMEFRAMES})
