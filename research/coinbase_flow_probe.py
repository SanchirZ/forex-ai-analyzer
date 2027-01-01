"""Run from repo root: python research/coinbase_flow_probe.py.
Snapshot probe, not a backtest or continuous collector.
Coinbase Exchange trade side is maker side, so invert it.
"""
import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from liquidity_volume_v1 import Trade, aggregate

PRODUCTS = ("BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "PAXG-USD")

def probe(product):
    req = Request("https://api.exchange.coinbase.com/products/" + product + "/trades?limit=100",
                  headers={"User-Agent": "forex-ai-analyzer-research/1.0"})
    with urlopen(req, timeout=15) as response:
        raw = json.load(response)
    trades = []
    seen = set()
    for row in raw:
        if row["trade_id"] in seen:
            continue
        seen.add(row["trade_id"])
        if row["side"] not in ("buy", "sell"):
            raise ValueError("unknown maker side")
        trades.append(Trade(datetime.fromisoformat(row["time"].replace("Z", "+00:00")).timestamp(),
                            float(row["price"]), float(row["size"]),
                            "sell" if row["side"] == "buy" else "buy"))
    buckets = aggregate(trades)
    now = datetime.now(timezone.utc).timestamp()
    # First bucket may be truncated by the snapshot limit.
    complete = [b for b in buckets[1:] if b["timestamp"] + 60 <= now]
    return {"product": product, "source": "Coinbase Exchange", "trade_count": len(trades),
            "closed_candidate_buckets": complete, "status": "snapshot_only",
            "note": "Continuity not verified; CVD is snapshot-relative, not session CVD."}

if __name__ == "__main__":
    for product in PRODUCTS:
        try:
            print(json.dumps(probe(product)))
        except Exception as exc:
            print(json.dumps({"product": product, "status": "unavailable", "error": str(exc)}))
