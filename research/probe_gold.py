"""Which gold feed matches spot XAUUSD (TradingView)? Latest price and today's 15m high/low
from each source the backend could use, side by side."""
import json
import os
import sys
import time

import requests

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/130.0 Safari/537.36", "Accept": "application/json,text/plain,*/*"}
day0 = int(time.time()) // 86400 * 86400
rep = {"checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}


def summary(rows):
    """rows: [(t, o, h, l, c)] -> last close, today's high/low, last 6 candles."""
    rows = sorted(rows)
    today = [r for r in rows if r[0] >= day0]
    return {"last_t": time.strftime("%H:%M", time.gmtime(rows[-1][0])), "last": rows[-1][4],
            "day_high": max(r[2] for r in today) if today else None,
            "day_low": min(r[3] for r in today) if today else None,
            "tail": [[time.strftime("%H:%M", time.gmtime(r[0])), round(r[2], 2), round(r[3], 2), round(r[4], 2)] for r in rows[-6:]]}


def probe(name, fn):
    try:
        rep[name] = fn()
    except Exception as exc:
        rep[name] = f"{type(exc).__name__}: {str(exc)[:160]}"


def xaus():
    r = requests.get("https://xaus.com/api/v1/chart", params={"symbol": "xau", "range": "5d", "interval": "15m"},
                     headers={**UA, "Referer": "https://xaus.com/"}, timeout=15).json()
    pts = r.get("points", [])
    res = summary([(p["t"], p["o"], p["h"], p["l"], p["c"]) for p in pts])
    res["meta"] = {k: v for k, v in r.items() if k != "points"}
    s = requests.get("https://xaus.com/api/v1/spot?compact=1", headers={**UA, "Referer": "https://xaus.com/"}, timeout=10).json()
    res["spot"] = s
    return res


def kraken(pair):
    def f():
        r = requests.get("https://api.kraken.com/0/public/OHLC", params={"pair": pair, "interval": 15}, timeout=15).json()
        if r.get("error"):
            raise ValueError(r["error"])
        key = [k for k in r["result"] if k != "last"][0]
        return summary([(int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4])) for x in r["result"][key]])
    return f


def coinbase(product):
    def f():
        r = requests.get(f"https://api.exchange.coinbase.com/products/{product}/candles",
                         params={"granularity": 900}, headers=UA, timeout=15).json()
        return summary([(x[0], x[3], x[2], x[1], x[4]) for x in r])
    return f


def yahoo(sym):
    def f():
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
                         params={"range": "5d", "interval": "15m"}, headers=UA, timeout=15).json()
        res = r["chart"]["result"][0]
        q = res["indicators"]["quote"][0]
        rows = [(t, o, h, l, c) for t, o, h, l, c in zip(res["timestamp"], q["open"], q["high"], q["low"], q["close"]) if c]
        return summary(rows)
    return f


def swissquote():
    r = requests.get("https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD", headers=UA, timeout=10).json()
    p = r[0]["spreadProfilePrices"][0]
    return {"bid": p["bid"], "ask": p["ask"], "mid": (p["bid"] + p["ask"]) / 2, "ts": r[0].get("ts")}


def goldprice():
    r = requests.get("https://data-asg.goldprice.org/dbXRates/USD", headers=UA, timeout=10).json()
    return r["items"][0]


def ours():
    base = "https://forex-ai-analyzer-3.onrender.com"
    for _ in range(6):
        try:
            v = requests.get(f"{base}/health", params={"v": int(time.time())}, timeout=60).json()
            break
        except Exception:
            time.sleep(15)
    c = requests.get(f"{base}/candles", params={"symbol": "xau", "interval": "15m", "limit": 200}, timeout=60).json()["points"]
    pr = requests.get(f"{base}/price", params={"symbol": "xau"}, timeout=30).json()
    res = summary([(p["t"], p["o"], p["h"], p["l"], p["c"]) for p in c])
    res["version"] = v.get("version"); res["price"] = pr.get("price")
    return res


probe("ours", ours)
probe("xaus", xaus)
probe("kraken_PAXGUSD", kraken("PAXGUSD"))
probe("kraken_XAUTUSD", kraken("XAUTUSD"))
probe("coinbase_PAXG-USD", coinbase("PAXG-USD"))
probe("yahoo_XAUUSD=X", yahoo("XAUUSD=X"))
probe("yahoo_GC=F", yahoo("GC=F"))
probe("swissquote_spot", swissquote)
probe("goldprice_spot", goldprice)
print(json.dumps(rep, indent=1), flush=True)
with open(os.path.join(out, "probe_gold.json"), "w") as f:
    json.dump(rep, f, indent=1)
