"""How long the backend takes for each chart's candles (first call, then cached)."""
import json, os, sys, time
import requests
out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
B = "https://forex-ai-analyzer-3.onrender.com"
rep = {"checked": time.strftime("%H:%M UTC", time.gmtime()), "t": []}
requests.get(f"{B}/health", timeout=90)
for rnd in range(2):
    for sym in ("xau", "btc"):
        for tf in ("1m", "5m", "15m", "30m", "1h", "4h", "1d"):
            t0 = time.time()
            try:
                r = requests.get(f"{B}/candles", params={"symbol": sym, "interval": tf, "limit": 1000}, timeout=90)
                n = len(r.json().get("points", [])) if r.ok else r.status_code
            except Exception as exc:
                n = type(exc).__name__
            rep["t"].append([rnd, sym, tf, round(time.time() - t0, 2), n])
            print(rep["t"][-1], flush=True)
    time.sleep(70)                      # caches expire (1m: 15 s ... 1d: 600 s)
json.dump(rep, open(os.path.join(out, "time_candles.json"), "w"))
