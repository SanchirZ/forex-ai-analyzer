"""
XAUUSD research: a NEW analyst, "Liquidity Sweep Reversal" (PROPOSED, NOT VALIDATED), on the bt-data
PROXY history (no XM data exists in the repo), plus a 1,000,000-run Monte Carlo of its trades.
Research only: imports engine.py and research/strategy_research_xau.py read-only, no network, no database.

Run:  python research/sweep_reversal_xau.py <dir with xau_5m/15m/1h/4h.json.gz> [out.json]

Rule (fixed before any run, no tuning):
  Level      previous UTC trading day's high (PDH) and low (PDL), daily candles built from 1h.
  Sweep      a closed candle whose wick goes beyond the level and whose close is back inside:
               short: high > PDH and close < PDH;  long: low < PDL and close > PDL.
  Valid only if no candle of the same UTC day has CLOSED beyond that level before (a sweep, not a
  breakout), the candle's UTC hour is 07..16 (London + New York), and it is the first sweep of that
  level that day.
  Entry      next candle's open (common simulator of strategy_research_xau.run_next).
  Stop       beyond the sweep candle's extreme by 0.25 ATR, distance clamped to [0.75, 3.5] ATR.
  Exits      repository rule: TP1 = engine.TP1_R closes engine.PART and moves the stop to entry,
             TP2 = engine.TP2_R closes the rest; stop first when a candle touches both.
Costs 0.62 USD/oz round trip, stress 1.5x / 2x, IS/OOS 60/40, gates: as strategy_research_xau.py.

Monte Carlo (seeded, numpy): MC_RUNS = 1,000,000 bootstrap resamples of the real trade list
(with replacement, same size) -> distribution of win rate and expectancy; and 1,000,000 random
sequences of 100 trades -> distribution of total R and max drawdown over 100 trades. These measure
how much the PAST results could vary by luck; they are not forecasts.
"""
import json
import os
import random
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategy_research_xau as S  # noqa: E402  (reads sys.argv[1] as the data dir, as here)

E = S.E
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                          "sweep_reversal_xau_results.json")
SEED = 20270101
MC_RUNS = 1_000_000
SEQ_LEN = 100
HOURS = range(7, 17)          # UTC hours allowed for the sweep candle
TFS = ("5m", "15m", "1h")


def signals(p, D1):
    prev = {}
    for a, b in zip(D1, D1[1:]):
        if b["t"] - a["t"] <= 4 * 86400:
            prev[b["t"] // 86400] = (a["h"], a["l"])
    out, state = [], {}
    for i in range(1, len(p) - 1):
        c = p[i]
        day = c["t"] // 86400
        lv = prev.get(day)
        if not lv:
            continue
        for key, level, d in (("H", lv[0], -1), ("L", lv[1], 1)):
            st = state.setdefault((day, key), False)          # True = level used up for the day
            if st:
                continue
            closed_beyond = (c["c"] > level) if key == "H" else (c["c"] < level)
            if closed_beyond:
                state[(day, key)] = True                       # a breakout, not a sweep: level dead today
                continue
            wick_beyond = (c["h"] > level) if key == "H" else (c["l"] < level)
            if wick_beyond:
                state[(day, key)] = True
                if E._utc_hour(c["t"]) in HOURS:
                    out.append((i, d))
    return out


def run(p, tf, D1):
    at = E.atr(p)
    sigs = signals(p, D1)
    tr, skip = S.run_next(p, tf, sigs, lambda i, d, en: S.bar_stop(p, at, i, d, en))
    skip["raw_signals"] = len(sigs)
    return tr, skip


def monte_carlo(xs, rng):
    x = np.asarray(xs, dtype=np.float64)
    n = len(x)
    wins = (x > 0).astype(np.int8)
    wr, ex = np.empty(MC_RUNS), np.empty(MC_RUNS)
    tot, mdd = np.empty(MC_RUNS), np.empty(MC_RUNS)
    chunk = max(1, 20_000_000 // max(n, SEQ_LEN))
    for s in range(0, MC_RUNS, chunk):
        k = min(chunk, MC_RUNS - s)
        idx = rng.integers(0, n, size=(k, n))
        wr[s:s + k] = wins[idx].mean(axis=1)
        ex[s:s + k] = x[idx].mean(axis=1)
        seq = x[rng.integers(0, n, size=(k, SEQ_LEN))]
        cum = np.cumsum(seq, axis=1)
        peak = np.maximum.accumulate(np.maximum(cum, 0.0), axis=1)
        tot[s:s + k] = cum[:, -1]
        mdd[s:s + k] = (cum - peak).min(axis=1)

    def q(a):
        return {f"p{p}": round(float(np.percentile(a, p)), 4) for p in (2.5, 5, 50, 95, 97.5)}
    return {"runs": MC_RUNS, "trades_resampled": n,
            "win_rate": q(wr), "expectancy_r": q(ex), "p_expectancy_le_0": round(float((ex <= 0).mean()), 5),
            f"total_r_per_{SEQ_LEN}_trades": q(tot), f"p_loss_over_{SEQ_LEN}_trades": round(float((tot <= 0).mean()), 5),
            f"max_dd_r_per_{SEQ_LEN}_trades": q(mdd)}


def main():
    P = {tf: S.load(tf) for tf in ("5m", "15m", "1h")}
    D1 = S.daily(P["1h"])
    out = {"strategy": "6_liquidity_sweep_reversal (proposed, not validated)", "data_label": "PROXY (no XM data)",
           "data_dir_files": sorted(f for f in os.listdir(S.DATA) if f.startswith("xau_")),
           "cost_round_trip_usd_oz": S.COST, "seed": SEED, "mc_runs": MC_RUNS, "sweep_hours_utc": [7, 16],
           "quality": {tf: S.quality(tf, P[tf], len(P[tf])) for tf in TFS}, "runs": {}}
    for tf in TFS:
        tr, info = run(P[tf], tf, D1)
        res = S.evaluate(tr, random.Random(f"{SEED}|{tf}"))
        v, failed = S.verdict(res)
        tr = sorted(tr, key=lambda t: t["t"])
        cut = res["oos_from"] if tr else None
        mc = {}
        for part, sub in (("all", tr), ("oos", [t for t in tr if S.D(t["t"]) >= cut] if tr else [])):
            if len(sub) >= 30:
                mc[part] = monte_carlo(S.net(sub, 1.0), np.random.default_rng([SEED, TFS.index(tf), len(part)]))
            else:
                mc[part] = f"N/A ({len(sub)} trades < 30)"
        res.update({"info": info, "verdict": v, "failed_gates": failed, "monte_carlo_net_1x": mc,
                    "results_count": {r: sum(1 for t in tr if t["result"] == r) for r in ("SL", "BE", "TP2")}})
        out["runs"][tf] = res
        a, o = res["all"].get("net_1.0x", {}), res.get("oos", {}).get("net_1.0x", {})
        print(f"{tf:4} n {a.get('n', 0):5} wr {a.get('win_rate')} exp {a.get('expectancy')}  "
              f"OOS n {o.get('n', 0)} wr {o.get('win_rate')} exp {o.get('expectancy')} -> {v}", flush=True)
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
