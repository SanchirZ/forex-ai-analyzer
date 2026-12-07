"""Deployed gold candles vs PAXG at spot, hour by hour: does the level stay right across the history?"""
import os, sys, time, statistics
import requests
out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
API = "https://forex-ai-analyzer-3.onrender.com"
lines = []
for _ in range(20):
    h = requests.get(f"{API}/health", timeout=90).json()
    if h.get("version") == "2026.12.07-gold-basis":
        break
    time.sleep(30)
lines.append(f"health {h}")
spot = requests.get(f"{API}/price", params={"symbol": "xau"}, timeout=60).json()["price"]
pax_now = float(requests.get("https://api.exchange.coinbase.com/products/PAXG-USD/ticker", timeout=30).json()["price"])
k = spot / pax_now
pax = {}
end = int(time.time()) // 3600 * 3600
for page in range(6):
    r = requests.get("https://api.exchange.coinbase.com/products/PAXG-USD/candles",
                     params={"granularity": 3600, "start": end - (page + 1) * 300 * 3600, "end": end - page * 300 * 3600}, timeout=30)
    for c in r.json():
        pax[c[0]] = c[4] * k
for tf in ("1h", "4h", "1d", "15m"):
    j = requests.get(f"{API}/candles", params={"symbol": "xau", "interval": tf, "limit": 1000}, timeout=90).json()
    pts = j["points"]
    sec = {"1h": 3600, "4h": 14400, "1d": 86400, "15m": 900}[tf]
    diffs = []
    for p in pts:
        tc = p["t"] + sec - 3600                     # the hour holding the candle's close
        if tf == "15m":
            tc = (p["t"] + sec) // 3600 * 3600 - 3600
        if tc in pax:
            diffs.append((p["t"], p["c"] - pax[tc]))
    if not diffs:
        lines.append(f"{tf}: no overlap"); continue
    by_week = {}
    for t, d in diffs:
        by_week.setdefault(time.strftime("%m-%d", time.gmtime(t - t % (7 * 86400))), []).append(d)
    lines.append(f"{tf}: {len(pts)} candles, {len(diffs)} compared; close - PAXG@spot by week (median): " +
                 " ".join(f"{w}:{statistics.median(v):+.1f}" for w, v in sorted(by_week.items())))
print("\n".join(lines))
open(os.path.join(out, "gold_align.txt"), "w").write("\n".join(lines))
