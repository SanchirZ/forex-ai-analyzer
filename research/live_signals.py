"""What a Premium chart shows right now: the backend version, then the signals that
engine.compute gives on live candles (same code and data functions as /signals)."""
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine  # noqa: E402
import main  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
report = {"checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
for attempt in range(8):
    try:
        report["health"] = requests.get("https://forex-ai-analyzer-3.onrender.com/health",
                                        params={"v": int(time.time())}, timeout=60).json()
        break
    except Exception as exc:
        report["health"] = f"{type(exc).__name__}: {exc}"
        time.sleep(20)


def closed(points):
    return main._clean_points(points)[:-1]


for sym in ("btc", "xau"):
    h1 = closed(main.get_candles("1h", sym, main.pages_needed("1h", 600))[-600:])
    h4 = closed(main.get_candles("4h", sym, main.pages_needed("4h", 300))[-300:])
    d1 = closed(main.get_candles("1d", sym, main.pages_needed("1d", 300))[-300:])
    for tf in ("5m", "15m", "1h", "4h"):
        pts = main._clean_points(main.get_candles(tf, sym, main.pages_needed(tf, 1000))[-1000:])
        res = engine.compute(pts, tf, sym, "trend", h1=h1, share=1.0, h4=h4, d1=d1)
        evs = [{"tf": e["tf"], "kind": e.get("kind"), "side": e["side"], "at": time.strftime("%m-%d %H:%M", time.gmtime(e["t"])),
                "result": e["result"], "r": e["r"]} for e in res["events"]]
        report[f"{sym}_{tf}"] = {"window_from": time.strftime("%m-%d %H:%M", time.gmtime(pts[0]["t"])),
                                 "signals": len(evs), "stats": res["stats"], "events": evs[-8:], "profile": res.get("profile", [])[-1:],
                                 "setup": res.get("setup")}
        time.sleep(1)

print(json.dumps(report, indent=1, ensure_ascii=False), flush=True)
with open(os.path.join(out, "live_signals.json"), "w") as f:
    json.dump(report, f, indent=1, ensure_ascii=False)
