"""Read-only, venue-scoped Volume Intelligence research. No signal/engine integration.

Coinbase Exchange BTC-USD REST snapshots: /trades and /book?level=2.
Coinbase documents that trade side is the maker side; taker side is the opposite.
A bounded REST trade sample is NOT a complete time window or a session CVD.
An L2 snapshot is resting depth, NOT executed trade volume or order-flow imbalance
over time. Do not publish or redistribute market data without checking its terms.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import argparse
import json
from urllib.request import Request, urlopen

VENUE = "Coinbase Exchange"
INSTRUMENT = "BTC-USD"
BASE = "https://api.exchange.coinbase.com/products/BTC-USD"
ZERO = Decimal("0")
ONE = Decimal("1")
FRESH_TRADE_SECONDS = 10
FRESH_BOOK_SECONDS = 5
TOP_LEVELS = 10


def now_utc():
    return datetime.now(timezone.utc)


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError("timestamp missing")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timezone missing")
    return dt.astimezone(timezone.utc)


def timestamp(dt):
    return dt.astimezone(timezone.utc).isoformat()


def positive(value):
    if isinstance(value, bool):
        raise ValueError("invalid numeric value")
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("invalid numeric value") from None
    if not d.is_finite() or d <= ZERO:
        raise ValueError("non-positive or non-finite value")
    return d


def identifier(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("invalid trade ID or sequence")
    return value


def ratio(a, b):
    return str(a / b) if b > ZERO else None


def status(kind, state, reason):
    # Never return a numeric zero in the place of missing evidence.
    return {"kind": kind, "venue": VENUE, "instrument": INSTRUMENT,
            "status": state, "reason": reason, "metrics": None}


def freshness(as_of, received_at, max_age):
    age = (received_at - as_of).total_seconds()
    if age < -1:
        return "UNAVAILABLE", "exchange timestamp is in the future"
    if age > max_age:
        return "STALE", f"exchange timestamp is {age:.3f}s old"
    return "OK", None


def summarize_trades(raw, received_at, requested_limit=100):
    kind = "EXECUTED_TRADES_SAMPLE"
    try:
        if not isinstance(raw, list) or not raw:
            raise ValueError("no trades")
        if not isinstance(requested_limit, int) or requested_limit <= 0 or len(raw) > requested_limit:
            raise ValueError("unexpected sample size")
        ids = set()
        data = []
        for r in raw:
            if not isinstance(r, dict):
                raise ValueError("invalid trade")
            tid = identifier(r["trade_id"])
            if tid in ids:
                raise ValueError("duplicate trade ID")
            ids.add(tid)
            if r["side"] not in ("buy", "sell"):
                raise ValueError("unknown maker side")
            # Aggressive BUY crosses resting SELL, and vice versa.
            side = "sell" if r["side"] == "buy" else "buy"
            ts = parse_time(r["time"])
            if (received_at - ts).total_seconds() < -1:
                raise ValueError("future trade timestamp")
            data.append((ts, tid, positive(r["price"]), positive(r["size"]), side))
        data.sort(key=lambda t: (t[0], t[1]))
        if any(a[1] >= b[1] for a, b in zip(data, data[1:])):
            raise ValueError("trade ID/timestamp ordering inconsistent")
        first, last = data[0][0], data[-1][0]
        state, reason = freshness(last, received_at, FRESH_TRADE_SECONDS)
        if reason:
            return status(kind, state, reason)
        buy = sum((t[3] for t in data if t[4] == "buy"), ZERO)
        sell = sum((t[3] for t in data if t[4] == "sell"), ZERO)
        buy_usd = sum((t[2]*t[3] for t in data if t[4] == "buy"), ZERO)
        sell_usd = sum((t[2]*t[3] for t in data if t[4] == "sell"), ZERO)
        total = buy + sell
        return {"kind": kind, "venue": VENUE, "instrument": INSTRUMENT, "status": "OK",
                "window": {"first_trade_at": timestamp(first), "last_trade_at": timestamp(last),
                           "received_at": timestamp(received_at), "seconds": (last-first).total_seconds(),
                           "trade_count": len(data), "requested_limit": requested_limit,
                           "coverage": "bounded REST sample; not verified complete interval",
                           "contiguous_trade_ids": max(ids)-min(ids)+1 == len(ids)},
                "metrics": {"aggressor_buy_btc": str(buy), "aggressor_sell_btc": str(sell),
                            "executed_btc": str(total), "sample_delta_btc": str(buy-sell),
                            "sample_delta_ratio": ratio(buy-sell,total),
                            "aggressor_buy_notional_usd": str(buy_usd),
                            "aggressor_sell_notional_usd": str(sell_usd)},
                "interpretation": "Context only; sample delta is not session CVD.",
                "decision_weight": "none"}
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError, InvalidOperation) as exc:
        return status(kind, "UNAVAILABLE", str(exc))


def summarize_book(raw, received_at, levels=TOP_LEVELS):
    kind = "RESTING_DEPTH_SNAPSHOT"
    try:
        if not isinstance(raw, dict):
            raise ValueError("invalid order book")
        if not isinstance(levels, int) or levels < 1:
            raise ValueError("invalid depth")
        if raw.get("auction_mode") is True or raw.get("auction_state") not in (None, "complete"):
            raise ValueError("auction book is not continuous trading depth")
        seq = identifier(raw["sequence"])
        as_of = parse_time(raw["time"])
        state, reason = freshness(as_of, received_at, FRESH_BOOK_SECONDS)
        if reason:
            return status(kind, state, reason)
        books = []
        for name, reverse in (("bids",True),("asks",False)):
            rs = raw[name]
            if not isinstance(rs,list) or len(rs) < levels:
                raise ValueError(f"insufficient {name} levels")
            book = []
            for r in rs:
                if not isinstance(r,list) or len(r) < 2:
                    raise ValueError("malformed price level")
                book.append((positive(r[0]),positive(r[1])))
            prices = [x[0] for x in book]
            if prices != sorted(prices,reverse=reverse) or len(set(prices)) != len(prices):
                raise ValueError("order book is not strictly sorted")
            books.append(book)
        all_bids, all_asks = books
        bids, asks = all_bids[:levels], all_asks[:levels]
        if bids[0][0] >= asks[0][0]:
            raise ValueError("crossed or locked book")
        bid_total = sum((b[1] for b in bids),ZERO)
        ask_total = sum((a[1] for a in asks),ZERO)
        mid = (bids[0][0] + asks[0][0])/2
        spread = asks[0][0] - bids[0][0]
        # Symmetric price bands are more interpretable than arbitrary top-N levels.
        # They describe only visible size at one time, not future orders or executions.
        bands = []
        for bps in (5, 10):
            half = mid * Decimal(bps) / Decimal(10000)
            near_bid = [v for v in all_bids if v[0] >= mid-half]
            near_ask = [v for v in all_asks if v[0] <= mid+half]
            bv = sum((v[1] for v in near_bid), ZERO)
            av = sum((v[1] for v in near_ask), ZERO)
            def largest(rows):
                if not rows:
                    return None
                px, size = max(rows, key=lambda v:v[1])
                return {"price_usd":str(px),"displayed_btc":str(size)}
            bands.append({"band_bps_each_side":bps,"bid_level_count":len(near_bid),
                          "ask_level_count":len(near_ask),"bid_depth_btc":str(bv),
                          "ask_depth_btc":str(av),"depth_imbalance":ratio(bv-av,bv+av),
                          "largest_bid_level":largest(near_bid),"largest_ask_level":largest(near_ask)})
        return {"kind":kind,"venue":VENUE,"instrument":INSTRUMENT,"status":"OK",
                "as_of":timestamp(as_of),"received_at":timestamp(received_at),"sequence":seq,
                "metrics":{"levels_per_side":levels,"bid_depth_btc":str(bid_total),
                           "ask_depth_btc":str(ask_total),"depth_imbalance":ratio(bid_total-ask_total,bid_total+ask_total),
                           "spread_usd":str(spread),"spread_bps":str(spread/mid*10000),
                           "symmetric_price_bands":bands},
                "interpretation":"Resting displayed depth only; orders can change or be cancelled.",
                "decision_weight":"none"}
    except (KeyError,ValueError,TypeError,AttributeError,OverflowError,InvalidOperation) as exc:
        return status(kind,"UNAVAILABLE",str(exc))


def get_public(path):
    request=Request(BASE+path,headers={"User-Agent":"ForexAnalyzerResearch/1.0","Accept":"application/json"})
    with urlopen(request,timeout=10) as resp:
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        return json.load(resp), now_utc()


def live_snapshot():
    # Separate timestamps rather than pretending these responses are synchronized.
    result={"research_only":True,"venue":VENUE,"instrument":INSTRUMENT,
            "scope":"one exchange; never gold/XM/global FX order flow", "decision_weight":"none"}
    for key,path,func in (("trades","/trades?limit=100",summarize_trades),("book","/book?level=2",summarize_book)):
        try:
            raw, received=get_public(path)
            result[key]=func(raw,received)
        except Exception as exc:
            result[key]=status("EXECUTED_TRADES_SAMPLE" if key=="trades" else "RESTING_DEPTH_SNAPSHOT",
                               "UNAVAILABLE",type(exc).__name__)
    result["xauusd"]={"status":"UNAVAILABLE","reason":"no validated gold-specific L2/aggressor feed"}
    result["eurusd"]={"status":"UNAVAILABLE","reason":"no validated venue-specific FX L2/aggressor feed"}
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true",help="one read-only BTC-USD exchange snapshot")
    args=parser.parse_args()
    if not args.live:
        parser.error("explicit --live required; no network is used when imported")
    print(json.dumps(live_snapshot(),indent=2))
