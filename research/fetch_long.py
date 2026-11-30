"""
Years of candles for backtests, from the same sources as the chart's scroll-back
(history.py): BTC from Coinbase, gold from XAUS then PAXG, EUR from Kraken then
Bitstamp. Writes <sym>_<tf>.json.gz (rows [t, o, h, l, c, v]) to OUT_DIR.
Run by .github/workflows/research.yml (manual).
"""
import gzip
import json
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history  # noqa: E402
import main  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "bt-data"
os.makedirs(OUT, exist_ok=True)
YEARS = {"5m": 2.2, "15m": 4.2, "1h": 12, "4h": 12}          # how far back, capped by each source
D = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")  # noqa: E731
report = {}


def live(sym):
    return lambda tf: main.get_candles(tf, sym, main.pages_needed(tf, 1000))


for sym in ("btc", "xau", "eur"):
    for tf, years in YEARS.items():
        sec = history.TF_SEC[tf]
        stop = int(time.time() - years * 365 * 86400)
        t0 = time.time()
        try:
            pts = list(live(sym)(tf))
        except Exception as exc:
            print(f"{sym} {tf}: live source failed ({type(exc).__name__}), history only", flush=True)
            pts = []
        before = pts[0]["t"] if pts else (int(time.time()) // sec + 1) * sec
        pages = 0
        while before > stop and pages < 600:
            res = history.page(sym, tf, before, 1000, live=live(sym), cache=False)
            pages += 1
            got = [p for p in res["points"] if p["t"] < before]
            pts = got + pts
            nxt = res["next_before"]
            if res["done"] or nxt >= before:
                break
            before = nxt
        rows = sorted({p["t"]: [p["t"], p["o"], p["h"], p["l"], p["c"], p["v"]] for p in pts if p["t"] >= stop}.values())
        with gzip.open(os.path.join(OUT, f"{sym}_{tf}.json.gz"), "wt") as f:
            json.dump(rows, f, separators=(",", ":"))
        report[f"{sym}_{tf}"] = {"n": len(rows), "from": D(rows[0][0]) if rows else None, "to": D(rows[-1][0]) if rows else None}
        print(f"{sym} {tf}: {len(rows)} candles {report[f'{sym}_{tf}']['from']} → {report[f'{sym}_{tf}']['to']}, "
              f"{pages} pages, {time.time() - t0:.0f}s", flush=True)

with open(os.path.join(OUT, "report_long.json"), "w") as f:
    json.dump(report, f, indent=1)
