"""Research only. Input must be real executed trades with known aggressor side.
Never infer order flow from OHLC or treat venue volume as global volume.
"""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Trade:
    timestamp: float
    price: float
    quantity: float
    side: str  # aggressor: buy or sell

def aggregate(trades, interval=60):
    """Aggregate venue-specific executed volume into UTC buckets.
    Caller must deduplicate trades and exclude incomplete buckets.
    """
    if interval <= 0:
        raise ValueError("invalid interval")
    buckets = {}
    for t in sorted(trades, key=lambda t: t.timestamp):
        if not all(isfinite(v) for v in (t.timestamp, t.price, t.quantity)):
            raise ValueError("non-finite trade")
        if t.price <= 0 or t.quantity <= 0 or t.side not in ("buy", "sell"):
            raise ValueError("invalid trade")
        key = int(t.timestamp // interval) * interval
        b = buckets.setdefault(key, dict(timestamp=key, open=t.price, high=t.price,
            low=t.price, close=t.price, buy=0.0, sell=0.0))
        b["high"] = max(b["high"], t.price)
        b["low"] = min(b["low"], t.price)
        b["close"] = t.price
        b[t.side] += t.quantity
    cvd = 0.0
    for b in buckets.values():
        b["volume"] = b["buy"] + b["sell"]
        b["delta"] = b["buy"] - b["sell"]
        b["imbalance"] = b["delta"] / b["volume"]
        cvd += b["delta"]
        b["cvd"] = cvd
    return list(buckets.values())
