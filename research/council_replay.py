"""Replay the Elite Trading Council over historical XAUUSD candles (Phase 3 preparation).

It records, for every closed 15m bar, what the five agents and the Council WOULD have decided from
the closed candles available at that moment, plus the cost model and the in-/out-of-sample label.
It does NOT compute trade outcomes, profit, win rates or any performance figure: that is Phase 3
(walk-forward, out-of-sample run once per frozen rule version), and no result may be claimed
before it is done.

  python research/council_replay.py <bt-data dir> <start unix> <end unix> <out.jsonl> [step_sec=900]

Data: the bt-data branch (research/fetch_long.py). Daily candles are UTC days from 1h candles.
Split: the first 60% of the replayed span is labelled in_sample, the rest out_of_sample, as in
research/backtest_costs.py. Thresholds may be studied on in_sample rows only.
Costs written with every proposal: spread 0.35 + slippage 0.10 per side + commission 0.07
(council/config.py ROUND_TRIP_COST), so a later outcome study uses the same numbers.
"""
import bisect
import gzip
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from council import config as C  # noqa: E402
from council import snapshot as S  # noqa: E402
from council.council import decide  # noqa: E402
from council.runner import run_agents  # noqa: E402
from main import market_closed  # noqa: E402  the site's own XAUUSD market hours (one definition)

SEC = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}


def load(src, tf):
    rows = json.load(gzip.open(os.path.join(src, f"xau_{tf}.json.gz"), "rt"))
    return [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4])}
            for r in rows if int(r[0]) % SEC[tf] == 0]


def daily(h1):
    b = {}
    for p in h1:
        b.setdefault(p["t"] // 86400 * 86400, []).append(p)
    return [{"t": t, "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"]}
            for t, g in sorted(b.items())]


def main(src, start, end, out, step=900):
    data = {tf: load(src, tf) for tf in SEC}
    data["1d"] = daily(data["1h"])
    ts = {tf: [x["t"] for x in v] for tf, v in data.items()}
    cut = start + 0.6 * (end - start)
    n = 0
    with open(out, "w") as f:
        for now in range(start - start % step, end, step):
            w = {}
            for tf, p in data.items():
                sec = 86400 if tf == "1d" else SEC[tf]
                k = bisect.bisect_right(ts[tf], now - sec)           # closed candles only
                w[tf] = p[max(0, k - C.MAX_BARS[tf]):k]
            # no historical economic calendar exists in the repository: news_status "unavailable"
            # would veto everything (C-J4 policy), so the replay marks it explicitly instead
            snap = S.build(w, now, market_open=not market_closed("xau", now), news=[], news_status="ok")
            if not snap.market_open:
                continue
            reps = run_agents(snap)
            d = decide(snap, reps, now=now)                  # historical replay: decided at that moment
            f.write(json.dumps({
                "t": now, "split": "in_sample" if now < cut else "out_of_sample",
                "decision": d["decision"], "reason": d["reason_code"], "rule": d["decided_by_rule"],
                "proposer": d.get("proposer"), "experimental": d.get("experimental", False),
                "risk": d.get("risk"), "stances": d.get("stances"), "vetoes": d.get("vetoes"),
                "event_calendar": "NOT AVAILABLE HISTORICALLY (C-J4 not applied)",
                "costs": {"round_trip": C.ROUND_TRIP_COST, "spread": C.SPREAD, "slippage_per_side": C.SLIPPAGE,
                          "commission": C.COMMISSION},
                "council_version": d["council_version"]}) + "\n")
            n += 1
    print(f"{n} decisions written to {out} (no outcomes computed)")


if __name__ == "__main__":
    a = sys.argv
    main(a[1], int(a[2]), int(a[3]), a[4], int(a[5]) if len(a) > 5 else 900)
