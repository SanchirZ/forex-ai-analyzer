"""What the deployed backend answers for EURUSD (candles of every timeframe, price), and Kraken itself."""
import os
import sys
import time

import requests

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
lines = []
API = "https://forex-ai-analyzer-3.onrender.com"
for tf in ("1m", "5m", "15m", "30m", "1h", "4h", "1d"):
    try:
        t0 = time.time()
        r = requests.get(f"{API}/candles", params={"symbol": "eur", "interval": tf}, timeout=90)
        j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        pts = j.get("points") or []
        last = time.strftime("%m-%d %H:%M", time.gmtime(pts[-1]["t"])) if pts else "-"
        lines.append(f"{tf}: {r.status_code} {time.time() - t0:.1f}s {len(pts)} candles, last {last} UTC {'' if pts else r.text[:200]}")
    except Exception as exc:
        lines.append(f"{tf}: {type(exc).__name__} {exc}")
for path in ("/price?symbol=eur",):
    r = requests.get(API + path, timeout=60)
    lines.append(f"{path}: {r.status_code} {r.text[:200]}")
r = requests.get("https://api.kraken.com/0/public/OHLC", params={"pair": "EURUSD", "interval": 5}, timeout=30)
lines.append(f"kraken direct: {r.status_code} {r.text[:300]}")
print("\n".join(lines))
open(os.path.join(out, "eur_check.txt"), "w").write("\n".join(lines))
