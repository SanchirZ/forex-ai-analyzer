"""USD vs USDT: how far the USDT-quoted tokens drift from USD prices (history-probe workflow)."""
import time, requests
from datetime import datetime, timezone
D = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%a %Y-%m-%d %H:%M")
H = {"User-Agent": "forex-ai-analyzer/1.0"}
NOW = int(time.time()) // 3600 * 3600
def bn(pair, end, n=1000, iv="1h"):
    r = requests.get("https://data-api.binance.vision/api/v3/klines", params={"symbol": pair, "interval": iv, "endTime": end * 1000, "limit": n}, headers=H, timeout=15)
    return {int(x[0]) // 1000: float(x[4]) for x in r.json()}
def cb(prod, start, end, g=3600):
    out = {}
    e = end
    while e > start:
        s = max(start, e - 300 * g)
        r = requests.get(f"https://api.exchange.coinbase.com/products/{prod}/candles", params={"granularity": g, "start": datetime.fromtimestamp(s, timezone.utc).isoformat(), "end": datetime.fromtimestamp(e, timezone.utc).isoformat()}, headers=H, timeout=15)
        for x in r.json(): out[int(x[0])] = float(x[4])
        e = s; time.sleep(0.2)
    return out
def yh(sym, rng="60d", iv="1h"):
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}", params={"range": rng, "interval": iv}, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    res = r.json()["chart"]["result"][0]; q = res["indicators"]["quote"][0]
    return {t // 3600 * 3600: c for t, c in zip(res["timestamp"], q["close"]) if c}
def weekly(name, a, b):
    rows = sorted((t, a[t] / b[t]) for t in a if t in b and b[t])
    print(f"{name}: {len(rows)} shared hours", flush=True)
    wk = {}
    for t, r in rows: wk.setdefault(t // (7 * 86400), []).append(r)
    for w in sorted(wk):
        xs = sorted(wk[w]); print(f"   week of {D(w * 7 * 86400)[4:14]}: median {xs[len(xs)//2]:.4f}  min {xs[0]:.4f}  max {xs[-1]:.4f}", flush=True)
start = NOW - 60 * 86400
btc_usdt = {**bn("BTCUSDT", NOW - 1000 * 3600), **bn("BTCUSDT", NOW)}
btc_usd = cb("BTC-USD", start, NOW)
weekly("BTCUSDT / Coinbase BTC-USD  (= USD per USDT)", btc_usd, btc_usdt)
usdt = cb("USDT-USD", start, NOW)
print("Coinbase USDT-USD:", len(usdt), "hours; min", min(usdt.values()) if usdt else "-", "max", max(usdt.values()) if usdt else "-", flush=True)
paxg_usd = cb("PAXG-USD", start, NOW)
paxg_usdt = {**bn("PAXGUSDT", NOW - 1000 * 3600), **bn("PAXGUSDT", NOW)}
weekly("Coinbase PAXG-USD / Binance PAXGUSDT", paxg_usd, paxg_usdt)
eur_usdt = {**bn("EURUSDT", NOW - 1000 * 3600), **bn("EURUSDT", NOW)}
try:
    eur_y = yh("EURUSD=X")
    weekly("Yahoo EURUSD=X / Binance EURUSDT", eur_y, eur_usdt)
except Exception as e: print("yahoo eur", e)
try:
    gc = yh("GC=F")
    weekly("Yahoo GC=F / Coinbase PAXG-USD", gc, paxg_usd)
except Exception as e: print("yahoo gc", e)
# Coinbase PAXG-USD and USDT-USD: first daily candles
for prod in ("PAXG-USD", "USDT-USD", "EURC-USD"):
    first = None
    for y in range(2018, 2027):
        r = requests.get(f"https://api.exchange.coinbase.com/products/{prod}/candles", params={"granularity": 86400, "start": f"{y}-01-01T00:00:00Z", "end": f"{y}-10-27T00:00:00Z"}, headers=H, timeout=15)
        rows = r.json() if r.status_code == 200 else []
        if isinstance(rows, list) and rows:
            first = min(int(x[0]) for x in rows); break
        time.sleep(0.2)
    print(f"Coinbase {prod}: first daily candle {D(first) if first else 'none'} (HTTP {r.status_code})", flush=True)
r = requests.get("https://www.bitstamp.net/api/v2/ohlc/eurusd/", params={"step": 3600, "limit": 1000, "end": NOW - 3 * 365 * 86400}, headers=H, timeout=15)
try:
    d = r.json()["data"]["ohlc"]; print(f"Bitstamp eurusd 1h 3 years ago: {len(d)} candles {D(int(d[0]['timestamp']))} -> {D(int(d[-1]['timestamp']))}", flush=True)
    bs = {int(x["timestamp"]): float(x["close"]) for x in requests.get("https://www.bitstamp.net/api/v2/ohlc/eurusd/", params={"step": 3600, "limit": 1000}, headers=H, timeout=15).json()["data"]["ohlc"]}
    weekly("Yahoo EURUSD=X / Bitstamp eurusd", eur_y, bs)
except Exception as e: print("bitstamp", r.status_code, type(e).__name__, e)
