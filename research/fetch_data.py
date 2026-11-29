"""
Download as much candle history as the free sources give, for backtests.
Run by .github/workflows/research.yml (manual); writes JSON files to OUT_DIR.

  BTC  Coinbase Exchange candles, paged back 300 at a time
  XAU  XAUS chart API (the site's gold source), widest range it accepts
  PAXG Binance.US / Kraken klines as a longer gold proxy, if reachable
"""
import json
import os
import sys
import time
from datetime import datetime, timezone

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import main  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "bt-data"
os.makedirs(OUT, exist_ok=True)
H = {"User-Agent": "forex-ai-analyzer-research/1.0", "Accept": "application/json"}
report = {}


def save(name, pts, note=""):
    pts = sorted({int(p["t"]): p for p in pts}.values(), key=lambda p: p["t"])
    with open(os.path.join(OUT, name + ".json"), "w") as f:
        json.dump(pts, f, separators=(",", ":"))
    span = (pts[-1]["t"] - pts[0]["t"]) / 86400 if pts else 0
    report[name] = {"n": len(pts), "days": round(span, 1), "note": note}
    print(f"{name}: {len(pts)} candles, {span:.1f} days {note}", flush=True)


def coinbase(product, gran, pages):
    rows, end = [], int(time.time())
    for _ in range(pages):
        start = end - gran * 300
        r = requests.get(f"https://api.exchange.coinbase.com/products/{product}/candles",
                         params={"granularity": gran,
                                 "start": datetime.fromtimestamp(start, timezone.utc).isoformat(),
                                 "end": datetime.fromtimestamp(end, timezone.utc).isoformat()},
                         headers=H, timeout=20)
        if r.status_code == 429:
            time.sleep(2)
            continue
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        rows.extend(batch)
        end = start
        time.sleep(0.4)
    return [{"t": int(x[0]), "l": float(x[1]), "h": float(x[2]), "o": float(x[3]), "c": float(x[4]), "v": float(x[5])}
            for x in rows]


# ---------------------------------------------------------------- BTC
for tf, gran, pages in (("1m", 60, 20), ("5m", 300, 40), ("15m", 900, 40), ("1h", 3600, 30)):
    try:
        save(f"btc_{tf}", coinbase("BTC-USD", gran, pages))
    except Exception as exc:
        print("btc", tf, "failed", exc)
try:
    h = coinbase("BTC-USD", 3600, 30)
    save("btc_4h", main.aggregate(h, 14400), "(from 1h)")
except Exception as exc:
    print("btc 4h failed", exc)

# ---------------------------------------------------------------- XAU (XAUS)
def xaus(interval, rng):
    for headers in main.XAUS_HEADER_SETS:
        try:
            r = requests.get(main.CHART_URL, params={"symbol": "xau", "range": rng, "interval": interval},
                             headers=headers, timeout=20)
            if r.status_code == 429:
                time.sleep(5)
                continue
            r.raise_for_status()
            pts = r.json().get("points", [])
            if pts:
                return pts
        except Exception as exc:
            last = exc
    return []


for tf, ranges in (("1m", ["1mo", "5d"]), ("5m", ["3mo", "1mo", "5d"]), ("15m", ["6mo", "3mo", "1mo", "5d"]),
                   ("1h", ["2y", "1y", "6mo", "3mo"])):
    best = []
    used = ""
    for rng in ranges:
        pts = xaus(tf, rng)
        print(f"xau {tf} range {rng}: {len(pts)}", flush=True)
        if len(pts) > len(best):
            best, used = pts, rng
        time.sleep(1.5)
    if best:
        save(f"xau_{tf}", [{"t": int(p["t"]), "o": float(p["o"]), "h": float(p["h"]), "l": float(p["l"]),
                            "c": float(p["c"]), "v": float(p.get("v") or 0)} for p in best], f"(range {used})")
if os.path.exists(os.path.join(OUT, "xau_1h.json")):
    with open(os.path.join(OUT, "xau_1h.json")) as f:
        save("xau_4h", main.aggregate(json.load(f), 14400), "(from 1h)")

# ---------------------------------------------------------------- PAXG (longer gold proxy)
def binance_us(interval, total):
    out, end = [], None
    while len(out) < total:
        params = {"symbol": "PAXGUSDT", "interval": interval, "limit": 1000}
        if end:
            params["endTime"] = end
        r = requests.get("https://api.binance.us/api/v3/klines", params=params, headers=H, timeout=20)
        r.raise_for_status()
        rows = r.json()
        if not rows:
            break
        out = [{"t": int(x[0]) // 1000, "o": float(x[1]), "h": float(x[2]), "l": float(x[3]), "c": float(x[4]),
                "v": float(x[5])} for x in rows] + out
        end = int(rows[0][0]) - 1
        time.sleep(0.3)
    return out


for tf, total in (("5m", 9000), ("15m", 9000), ("1h", 6000)):
    try:
        pts = binance_us(tf, total)
        if len(pts) > 500:
            save(f"paxg_{tf}", pts, "(Binance.US PAXGUSDT)")
        else:
            print("paxg", tf, "too few", len(pts))
    except Exception as exc:
        print("paxg", tf, "failed", exc)

with open(os.path.join(OUT, "report.json"), "w") as f:
    json.dump({"fetched": int(time.time()), "sets": report}, f, indent=1)
print("done")
