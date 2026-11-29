"""Seam diagnostics (history-probe workflow)."""
import os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history, main
D = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%a %Y-%m-%d %H:%M")
for tf in ("1m", "5m", "1h"):
    try:
        x = main.get_xau_candles(tf)
        print(f"XAUS {tf}: {len(x)} candles {D(x[0]['t'])} -> {D(x[-1]['t'])}", flush=True)
    except Exception as exc:
        print(f"XAUS {tf}: {type(exc).__name__}: {exc}", flush=True)
k = history.basis("eur", lambda tf: main.get_candles(tf, "eur", 1))
for tf in ("1m", "1h"):
    kr = main.get_eur_candles(tf)
    bn = {r[0]: r for r in history._bn_rows("EURUSDT", tf, (kr[60]["t"] + 1) * 1000, 200)}
    print(f"Kraken EUR {tf}: {len(kr)} candles from {D(kr[0]['t'])}; basis {k:.5f}", flush=True)
    for p in kr[:6] + kr[200:203]:
        b = bn.get(p["t"])
        print(f"  {D(p['t'])} kraken o {p['o']:.5f} h {p['h']:.5f} l {p['l']:.5f} c {p['c']:.5f} v {p['v']:.2f}   "
              f"binance*k {'o %.5f c %.5f' % (b[1] * k, b[4] * k) if b else '-'}", flush=True)
    diffs = sorted((p["c"] - bn[p["t"]][4] * k) / p["c"] for p in kr if p["t"] in bn)
    if diffs:
        print(f"  close diff kraken vs binance*k over {len(diffs)}: median {diffs[len(diffs)//2]:+.4%}, "
              f"5% {diffs[len(diffs)//20]:+.4%}, 95% {diffs[len(diffs)*19//20]:+.4%}", flush=True)
