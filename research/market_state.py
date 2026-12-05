"""Why a market has no signals now: daily / 4H / 1H trend, the daily EMAs, and the heads-up card of
5m, 15m, 1H (what main.signals_all gives a Premium user)."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine as E  # noqa: E402
import main  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
rep = {"checked": int(time.time())}
for sym in ("xau", "btc"):
    _, data, sigs = main.market_signals(sym)
    d1 = data["1d"]
    cl = [c["c"] for c in d1]
    e20, e50 = E.ema(cl, 20), E.ema(cl, 50)
    h1c, h4c = data["1h"][:-1], data["4h"][:-1]
    H1, H4, D1 = E.build_htf(h1c), E.build_htf(h4c, 14400), E.build_htf(d1, 86400)
    now = int(time.time())
    flips = [i for i in range(51, len(D1["dir"])) if D1["dir"][i] != D1["dir"][i - 1]]
    r = {"price": data["5m"][-1]["c"], "d1_dir": E.htf_dir_at(now, D1), "h4_dir": E.htf_dir_at(now, H4),
         "h1_dir": E.htf_dir_at(now, H1),
         "d1_last": [{"t": c["t"], "c": round(c["c"], 2), "e20": round(a, 2), "e50": round(b, 2)} for c, a, b in zip(d1[-12:], e20[-12:], e50[-12:])],
         "d1_last_flip": d1[flips[-1]]["t"] if flips else None,
         "last_signal": sigs[-1] if sigs else None, "setups": {}}
    for tf in ("5m", "15m", "1h"):
        res = main.signals_all({"plan": "premium", "share": 1.0}, sym, tf, 1000)
        r["setups"][tf] = res.get("setup")
    rep[sym] = r
    print(json.dumps({k: v for k, v in r.items() if k != "d1_last"}, ensure_ascii=False)[:1500], flush=True)
with open(os.path.join(out, "market_state.json"), "w") as f:
    json.dump(rep, f, ensure_ascii=False)
