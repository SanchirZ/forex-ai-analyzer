"""Trade execution on 1-minute BID/ASK rows.

A signal is a dict:
  id, strategy, t_emit   UTC second at which the signal is known (its bar's close)
  side                   +1 BUY / -1 SELL
  sl, tp1, tp2           absolute prices as the alert states them (tp1 None = single target)
  part                   share closed at tp1 (0 when tp1 is None); the stop moves to the entry fill after it
  time_exit              UTC second at which an open trade is closed at market (None = never)

Rules (Phase-2 spec, Ethan/Adrian requirement 1):
  entry   first minute opening at or after t_emit + latency, at its open:
          BUY at ASK open + slippage, SELL at BID open - slippage
  stop    BUY: when BID low <= stop; fill at stop (BID open if the minute opened beyond it) - slippage
          SELL: when ASK high >= stop; fill at stop (ASK open if beyond) + slippage
  target  limit: BUY when BID high >= target + penetration, fill at target (no slippage)
          SELL when ASK low <= target - penetration, fill at target
  same minute: a stop and a target both reachable -> the stop (we cannot see the order inside a minute)
  after tp1 the stop moves to the entry fill from the NEXT minute on
  time exit at the close of the minute that ends at or after time_exit: BID close - slip / ASK close + slip
Skipped: no tradable minute within MAX_ENTRY_DELAY; stop or target already passed at the entry fill.

R of a trade, for the same fills priced four ways (so the cost lines add up exactly):
  gross   at MID prices (no spread, no slippage)
  spread  gross minus the BID/ASK prices
  slip    BID/ASK minus BID/ASK with slippage
  comm    commission (USD per lot round turn / CONTRACT_OZ) / risk
  net     gross - spread - slip - comm
risk = |entry fill (with slippage) - stop|, the same for every view.
"""
from dataclasses import dataclass

import numpy as np

from . import config


@dataclass(frozen=True)
class Costs:
    slippage: float = config.SLIPPAGE_BASE                     # USD/oz per market fill
    commission_rt_lot: float = config.COMMISSION_SCENARIOS[config.COMMISSION_BASE]
    penetration: float = config.TP_PENETRATION
    latency: int = 0                                           # seconds after t_emit
    max_entry_delay: int = config.MAX_ENTRY_DELAY


def _half_spread(m, j, at="open"):
    if at == "open":
        return (m["ao"][j] - m["bo"][j]) / 2
    return (m["ac"][j] - m["bc"][j]) / 2


def simulate(m, sig, costs=Costs()):
    """One signal on 1m rows m (dict of arrays, sorted by t). Returns a trade dict; trade["status"] is
    "closed", "open" (data ended first) or "skipped" with trade["reason"]."""
    t = m["t"]
    d = int(sig["side"])
    base = {"id": sig.get("id"), "strategy": sig.get("strategy"), "t_emit": int(sig["t_emit"]), "side": d}
    want = int(sig["t_emit"]) + costs.latency
    i = int(np.searchsorted(t, want, side="left"))
    if i >= len(t) or t[i] - want > costs.max_entry_delay:
        return {**base, "status": "skipped", "reason": "no_market"}
    s = costs.slippage
    if d > 0:
        e_ba = m["ao"][i]
        e_mid = e_ba - _half_spread(m, i)
        e_fill = e_ba + s
    else:
        e_ba = m["bo"][i]
        e_mid = e_ba + _half_spread(m, i)
        e_fill = e_ba - s
    sl, tp1, tp2 = float(sig["sl"]), sig.get("tp1"), float(sig["tp2"])
    if (sl - e_fill) * d >= 0:
        return {**base, "status": "skipped", "reason": "stop_passed_at_entry", "t_entry": int(t[i])}
    if (e_fill - tp2) * d >= 0 or (tp1 is not None and (e_fill - float(tp1)) * d >= 0):
        return {**base, "status": "skipped", "reason": "target_passed_at_entry", "t_entry": int(t[i])}
    risk = abs(e_fill - sl)
    part = float(sig.get("part") or 0.0) if tp1 is not None else 0.0
    time_exit = sig.get("time_exit")
    pen = costs.penetration

    qty = 1.0
    stop = sl
    stop_from = i                  # first minute index at which `stop` is active
    moved = None                   # (new stop, active from index)
    fills = []                     # (qty, ba price, mid price, slip price, t, kind)
    hit_tp1 = False
    kind = None
    j = i
    n = len(t)
    while j < n:
        if moved is not None and j >= moved[1]:
            stop, moved = moved[0], None
        if d > 0:
            gap = m["bo"][j] <= stop
            stop_hit = m["bl"][j] <= stop
            px_stop = m["bo"][j] if gap else stop
            mid_stop = px_stop + (_half_spread(m, j) if gap else (m["ao"][j] - m["bo"][j] + m["ac"][j] - m["bc"][j]) / 4)
            tp_hit = lambda lvl: m["bh"][j] >= lvl + pen   # noqa: E731
        else:
            gap = m["ao"][j] >= stop
            stop_hit = m["ah"][j] >= stop
            px_stop = m["ao"][j] if gap else stop
            mid_stop = px_stop - (_half_spread(m, j) if gap else (m["ao"][j] - m["bo"][j] + m["ac"][j] - m["bc"][j]) / 4)
            tp_hit = lambda lvl: m["al"][j] <= lvl - pen   # noqa: E731
        hs = (m["ao"][j] - m["bo"][j] + m["ac"][j] - m["bc"][j]) / 4        # half spread, minute average
        if stop_hit:                                  # conservative: the stop first
            fills.append((qty, px_stop, mid_stop, px_stop - d * s, int(t[j]), "stop"))
            kind = "BE" if hit_tp1 else "SL"
            qty = 0.0
            break
        if tp1 is not None and not hit_tp1 and tp_hit(float(tp1)):
            q = part
            fills.append((q, float(tp1), float(tp1) + d * hs, float(tp1), int(t[j]), "tp1"))
            qty -= q
            hit_tp1 = True
            moved = (e_fill, j + 1)                   # stop to the entry fill from the next minute
            if qty <= 1e-12:
                kind = "TP1"
                break
        if tp_hit(tp2):
            fills.append((qty, tp2, tp2 + d * hs, tp2, int(t[j]), "tp2"))
            kind = "TP2"
            qty = 0.0
            break
        if time_exit is not None and t[j] + 60 >= time_exit:
            px = m["bc"][j] if d > 0 else m["ac"][j]
            fills.append((qty, px, px + d * _half_spread(m, j, "close"), px - d * s, int(t[j]), "time"))
            kind = "TP1_TIME" if hit_tp1 else "TIME"
            qty = 0.0
            break
        j += 1
    trade = {**base, "t_entry": int(t[i]), "entry_ba": float(e_ba), "entry_mid": float(e_mid),
             "entry_fill": float(e_fill), "sl": sl, "tp1": None if tp1 is None else float(tp1), "tp2": tp2,
             "risk": float(risk), "fills": fills, "hit_tp1": hit_tp1}
    if qty > 1e-12:
        trade.update(status="open", exit_type="OPEN")
        return trade
    r_mid = sum(q * d * (pm - e_mid) for q, _, pm, _, _, _ in fills) / risk
    r_ba = sum(q * d * (pb - e_ba) for q, pb, _, _, _, _ in fills) / risk
    r_slip = sum(q * d * (ps - e_fill) for q, _, _, ps, _, _ in fills) / risk
    comm = costs.commission_rt_lot / config.CONTRACT_OZ / risk
    trade.update(status="closed", exit_type=kind, t_exit=fills[-1][4],
                 gross_r=r_mid, spread_r=r_mid - r_ba, slip_r=r_ba - r_slip, comm_r=comm,
                 net_r=r_slip - comm)
    return trade


def run(m, signals, costs=Costs(), one_at_a_time=False):
    """Simulate signals in emission order. one_at_a_time: skip a signal while an earlier trade of the
    same strategy is still open (reason "busy")."""
    out, busy_until = [], {}
    for sig in sorted(signals, key=lambda s: (s["t_emit"], str(s.get("id")))):
        key = sig.get("strategy")
        if one_at_a_time and busy_until.get(key, -1) > sig["t_emit"]:
            out.append({"id": sig.get("id"), "strategy": key, "t_emit": int(sig["t_emit"]), "side": sig["side"],
                        "status": "skipped", "reason": "busy"})
            continue
        tr = simulate(m, sig, costs)
        out.append(tr)
        if tr["status"] == "closed":
            busy_until[key] = tr["t_exit"] + 60
        elif tr["status"] == "open":
            busy_until[key] = 2 ** 62
    return out
