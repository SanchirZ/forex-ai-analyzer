"""Live check of the deployed backend (run by .github/workflows/research.yml):
the version it runs, and the candles the signal filters need (1H, 4H and daily
for BTC and gold). /signals itself needs a plan code, so it is only checked to
answer 401 without one."""
import json
import os
import sys
import time

import requests

BASE = "https://forex-ai-analyzer-3.onrender.com"
out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
report = {"checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}

for attempt in range(8):                     # a sleeping Render service takes a while to wake up
    try:
        r = requests.get(f"{BASE}/health", params={"v": int(time.time())}, timeout=60)
        report["health"] = r.json()
        break
    except Exception as exc:
        report["health_error"] = f"{type(exc).__name__}: {exc}"
        time.sleep(20)

r = requests.get(f"{BASE}/signals", params={"symbol": "btc", "interval": "5m"}, timeout=60)
report["signals_without_code"] = r.status_code

for sym in ("btc", "xau"):
    for tf, n in (("1h", 600), ("4h", 300), ("1d", 300)):
        try:
            c = requests.get(f"{BASE}/candles", params={"symbol": sym, "interval": tf, "limit": n}, timeout=60)
            pts = c.json().get("points", []) if c.ok else []
            report[f"{sym}_{tf}"] = {"status": c.status_code, "candles": len(pts),
                                     "last": time.strftime("%Y-%m-%d %H:%M", time.gmtime(pts[-1]["t"])) if pts else None}
        except Exception as exc:
            report[f"{sym}_{tf}"] = f"{type(exc).__name__}: {exc}"

print(json.dumps(report, indent=1), flush=True)
with open(os.path.join(out, "backend_check.json"), "w") as f:
    json.dump(report, f, indent=1)
