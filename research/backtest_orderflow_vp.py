"""Historical replay + out-of-sample test of the evidence analysts (Data Quality, Volume Profile,
Order Flow) as FILTERS on the existing XAUUSD engine signals. Research only: production unchanged.

Run: python research/backtest_orderflow_vp.py <dir with xau_5m/15m/1h/4h.json.gz> [out.json]

1. engine.all_signals("xau", ...) on the whole bt-data history, exactly as the site runs it
   (LIVE_FAST is NOT changed here, so the "fast" set stays off as it is live).
2. For each closed signal, a council Snapshot as of the moment the signal's bar closed
   (T = t + bar seconds): only candles closed by T, the site's own market hours at T, price = last
   closed 5m close. No order-flow input exists in the history -> Order Flow is DATA_UNAVAILABLE.
3. The three analysts and council.candidate.evaluate on that snapshot: old decision vs each variant.
4. Metrics after transaction costs (council.metrics, 0.62 USD/oz round trip) for the old signals and
   for the trades each variant keeps; per set and ALL; in-sample = first 60% of each set's time,
   out-of-sample = the last 40%. The rules were fixed (candidate-1.0.0) before this was run; the IS
   part is reported only for comparison, nothing was tuned on it.
"""
import bisect
import gzip
import json
import os
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import engine as E  # noqa: E402
from council import candidate, metrics  # noqa: E402
from council import config as C  # noqa: E402
from council import snapshot as S  # noqa: E402
from council.evidence import ANALYSTS  # noqa: E402

DATA = sys.argv[1] if len(sys.argv) > 1 else "bt-data"
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "research", "orderflow_vp_results.json")
IS_SHARE = 0.6


def market_closed():
    try:
        import main
        return main.market_closed
    except Exception as exc:                 # pragma: no cover - research convenience only
        sys.exit(f"cannot import main.market_closed ({type(exc).__name__}): run with the app's environment")


def load(tf):
    rows = json.load(gzip.open(os.path.join(DATA, f"xau_{tf}.json.gz"), "rt"))
    sec = E.TF_SEC[tf]
    return [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]),
             "v": None if len(r) < 6 or r[5] is None else float(r[5])}
            for r in rows if int(r[0]) % sec == 0]


def daily(h1):
    b = {}
    for p in h1:
        b.setdefault(p["t"] // 86400 * 86400, []).append(p)
    return [{"t": t, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"],
             "v": sum(x["v"] or 0 for x in g)} for t, g in sorted(b.items())][:-1]


def snapshot_at(data, times, T, closed_fn):
    cand = {}
    for tf in C.TIMEFRAMES:
        p, ts = data[tf], times[tf]
        i = bisect.bisect_right(ts, T - S.TF_SEC[tf])          # bars with t + sec <= T
        cand[tf] = p[max(0, i - C.MAX_BARS[tf]):i]
    last5 = cand["5m"][-1] if cand["5m"] else None
    return S.build(cand, T, market_open=not closed_fn("xau", T), price=last5["c"] if last5 else None,
                   price_as_of=T if last5 else None, news=[], news_status="unavailable")


def main_():
    t0 = time.time()
    closed_fn = market_closed()
    data = {tf: load(tf) for tf in ("5m", "15m", "1h", "4h")}
    data["1d"] = daily(data["1h"])
    times = {tf: [c["t"] for c in p] for tf, p in data.items()}
    sigs = [s for s in E.all_signals("xau", data) if s.get("result") in metrics.CLOSED and s.get("r") is not None]
    sigs.sort(key=lambda s: s["t"])
    rows = []
    for s in sigs:
        T = int(s["t"]) + S.TF_SEC[s["tf"]]
        snap = snapshot_at(data, times, T, closed_fn)
        ev = {a.AGENT_ID: a.analyze(snap) for a in ANALYSTS}
        res = candidate.evaluate(s, ev)
        rows.append({"set": f"{s['kind']} {s['tf']}", "t": int(s["t"]), "result": s["result"], "r": s["r"],
                     "risk": abs(s["entry"] - s["sl"]), "rules": {k: v["result"] for k, v in res["rules"].items()},
                     "keep": {v: res["variants"][v]["decision"] != "WAIT" for v in candidate.VARIANTS},
                     "dq_price": ev["data_quality_analyst"]["context"].get("price"),
                     "dq_volume": ev["data_quality_analyst"]["context"].get("volume"),
                     "vp_status": ev["volume_profile_analyst"]["status"],
                     "of_status": ev["order_flow_analyst"]["status"]})
    cuts = {}
    for r in rows:
        cuts.setdefault(r["set"], []).append(r["t"])
    cuts = {k: min(v) + (max(v) - min(v)) * IS_SHARE for k, v in cuts.items()}
    for r in rows:
        r["part"] = "IS" if r["t"] < cuts[r["set"]] else "OOS"

    def block(sel):
        old = [r for r in rows if sel(r)]
        out = {"old": {"after_costs": metrics.summary(old), "before_costs": metrics.summary(old, cost=0.0)},
               "variants": {}}
        for v in candidate.VARIANTS:
            kept = [r for r in old if r["keep"][v]]
            blocked = [r for r in old if not r["keep"][v]]
            out["variants"][v] = {"after_costs": metrics.summary(kept),
                                  "before_costs": metrics.summary(kept, cost=0.0),
                                  "blocked": metrics.summary(blocked),
                                  "expectancy_diff_vs_old": metrics.bootstrap_diff(kept, old)}
        return out

    sets = sorted(cuts) + ["ALL"]
    res = {}
    for st in sets:
        res[st] = {part: block(lambda r, st=st, part=part: (st == "ALL" or r["set"] == st) and r["part"] == part)
                   for part in ("IS", "OOS")}
    avail = {}
    for rid in ("DQ-1", "VP-1", "VP-2", "OF-1"):
        c = {}
        for r in rows:
            c[r["rules"][rid]] = c.get(r["rules"][rid], 0) + 1
        avail[rid] = c
    out = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "candidate_version": C.candidate_version(), "round_trip_cost_usd_oz": C.ROUND_TRIP_COST,
           "data": {tf: {"bars": len(p), "from": p[0]["t"] if p else None, "to": p[-1]["t"] if p else None}
                    for tf, p in data.items()},
           "signals_closed": len(rows), "is_oos_cut": cuts, "rule_outcomes": avail,
           "dq_volume_grades": {g: sum(1 for r in rows if r["dq_volume"] == g) for g in {r["dq_volume"] for r in rows}},
           "dq_price_grades": {g: sum(1 for r in rows if r["dq_price"] == g) for g in {r["dq_price"] for r in rows}},
           "orderflow": {"status": "DATA_UNAVAILABLE", "trades_evaluated_with_l2": 0,
                         "why": "no Level 2 / aggressor-side history exists in bt-data or any source the site has"},
           "results": res, "seconds": round(time.time() - t0, 1)}
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(f"{len(rows)} closed signals, {out['seconds']}s -> {OUT}")
    print("rule outcomes:", json.dumps(avail))
    for st in sets:
        for part in ("IS", "OOS"):
            b = res[st][part]
            o = b["old"]["after_costs"]
            print(f"\n[{st}] {part}  OLD  n {o['n']:4} win {o['win_rate']} PF {o['profit_factor']} "
                  f"E {o['expectancy_r']} DD {o['max_drawdown_r']} SL% {o['false_signal_rate']}")
            for v, x in b["variants"].items():
                k = x["after_costs"]
                print(f"   {v:8} kept {k['n']:4} win {k['win_rate']} PF {k['profit_factor']} E {k['expectancy_r']} "
                      f"DD {k['max_drawdown_r']} SL% {k['false_signal_rate']} | blocked {x['blocked']['n']} "
                      f"E {x['blocked']['expectancy_r']} | dE {x['expectancy_diff_vs_old']}")


if __name__ == "__main__":
    main_()
