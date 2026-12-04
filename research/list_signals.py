"""Every signal of BTC and gold right now (main.market_signals: what the charts show), as JSON."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine  # noqa: E402
import main  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
rep = {"checked": int(time.time())}
for sym in ("btc", "xau"):
    _, data, sigs = main.market_signals(sym)
    rows = []
    for s in sigs:
        lab = {"vp": "VP", "lit": "LIT " + engine.TF_LABEL[s["tf"]]}.get(s["kind"], engine.TF_LABEL[s["tf"]])
        rows.append({**s, "label": lab, "given": s["t"] + engine.TF_SEC[s["tf"]],
                     "cost_r": engine.cost_at(sym, s["entry"]) / (abs(s["entry"] - s["sl"]) or 1)})
    rep[sym] = {"price": data["5m"][-1]["c"], "signals": rows}
    print(sym, len(sigs), flush=True)
with open(os.path.join(out, "list_signals.json"), "w") as f:
    json.dump(rep, f)
