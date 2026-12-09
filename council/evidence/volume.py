"""Shared, pure volume helpers (used by the analysts, the shadow recorder and the replay).

Volume in this project is NOT gold market volume (research/orderflow_volume_profile.md section 1):
  - history (bt-data) : PAXG token volume on Coinbase, then COMEX futures volume (xaus.com) for the
                        newest 1h/4h months and 15m days: a ~200-800x scale change between venues;
  - live              : COMEX futures volume for candles older than ~10 min, PAXG volume for the
                        live tail, and 0 for flat filler candles where PAXG had no trade.
Profiles are therefore only meaningful within one venue: a day whose volume changes scale, or has
too many bars without volume, is not used.
"""
import statistics

DAY = 86400


def by_day(p):
    days = {}
    for c in p:
        days.setdefault(c["t"] // DAY, []).append(c)
    return days


def vol(c):
    v = c.get("v")
    return v if isinstance(v, (int, float)) and v > 0 else 0.0


def day_quality(p, day, sec, P):
    """Quality of one UTC day's volume: OK / UNRELIABLE / UNAVAILABLE, with the reasons."""
    days = by_day(p)
    cs = days.get(day) or []
    full = DAY // sec
    why = []
    if not cs or all(c.get("v") is None for c in cs):
        return "UNAVAILABLE", ["no volume for the day"], {}
    zero = sum(1 for c in cs if vol(c) == 0) / len(cs)
    med = statistics.median(vol(c) for c in cs)
    prev = [statistics.median(vol(c) for c in days[d]) for d in sorted(days) if day - P["ref_days"] <= d < day
            and days[d]]
    prev = [x for x in prev if x > 0]
    ref = statistics.median(prev) if prev else None
    ratio = (max(med, ref) / max(min(med, ref), 1e-12)) if ref and med else None
    if len(cs) < 0.5 * full:
        why.append(f"only {len(cs)} of {full} bars")
    if zero > P["max_zero_vol"]:
        why.append(f"{round(100 * zero, 1)}% of bars without volume")
    if ratio is not None and ratio > P["break_ratio"]:
        why.append(f"volume scale changed {round(ratio)}x vs the previous {P['ref_days']} days (venue change)")
    if med == 0:
        why.append("median volume 0")
    stats = {"bars": len(cs), "zero_share": round(zero, 3), "median": med, "ref_median": ref,
             "scale_ratio": None if ratio is None else round(ratio, 1)}
    return ("UNRELIABLE" if why else "OK"), why, stats


def reference_day(p, day, sec, min_share):
    """The most recent complete UTC trading day before `day` (at least min_share of its bars):
    Monday -> Friday; Sunday's short evening session and holiday half-days are skipped."""
    full = DAY // sec
    days = by_day(p)
    for d in sorted((d for d in days if d < day), reverse=True):
        if len(days[d]) >= min_share * full:
            return d
    return None
