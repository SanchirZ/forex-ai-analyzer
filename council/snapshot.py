"""The frozen market snapshot: the one input every agent receives.

- built once per Council run, then read-only: candles are tuples of read-only mappings, and the
  Snapshot itself is a frozen dataclass, so no agent can change what another agent sees;
- CLOSED candles only: an intraday candle is kept only if t + timeframe <= taken_at (the live
  feed's last candle may still be forming); daily candles are already closed in main.market_data;
- market hours are NOT defined here: the caller passes a trusted market-open status from the
  site's own XAUUSD market-hours function (main.market_closed: the weekend and gold's daily
  17:00-18:00 New York break, with New York daylight-saving time via history._ny_offset). Without
  one the market is treated as closed, so the Council can only say WAIT;
- every timeframe carries a data status (OK / STALE / MISSING / INSUFFICIENT), the close time of
  its newest candle and its bar count;
- nothing is filled in: a missing input stays missing (macro inputs, the journal R series);
- content_key: a hash of everything an agent can read (not of the wall clock or the live price),
  so the same closed-candle state is processed once (council.store).
"""
import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from types import MappingProxyType

from . import config as C

TF_SEC = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
OK, STALE, MISSING, INSUFFICIENT = "OK", "STALE", "MISSING", "INSUFFICIENT"


def _freeze(v):
    if isinstance(v, dict):
        return MappingProxyType({k: _freeze(x) for k, x in v.items()})
    if isinstance(v, (list, tuple)):
        return tuple(_freeze(x) for x in v)
    return v


def thaw(v):
    """Plain JSON-able copy (for storage)."""
    if isinstance(v, MappingProxyType) or isinstance(v, dict):
        return {k: thaw(x) for k, x in v.items()}
    if isinstance(v, tuple) or isinstance(v, list):
        return [thaw(x) for x in v]
    return v


def _candle(p):
    try:
        c = {"t": int(p["t"]), "o": float(p["o"]), "h": float(p["h"]), "l": float(p["l"]), "c": float(p["c"])}
    except (KeyError, TypeError, ValueError):
        return None
    if not (c["l"] <= min(c["o"], c["c"]) and c["h"] >= max(c["o"], c["c"]) and c["l"] > 0):
        return None
    try:                                             # volume: None when the feed gave none (never invented)
        v = p.get("v") if hasattr(p, "get") else None
        v = None if v is None else float(v)
        c["v"] = v if v is not None and math.isfinite(v) and v >= 0 else None
    except (TypeError, ValueError):
        c["v"] = None
    return c


@dataclass(frozen=True)
class Snapshot:
    symbol: str
    taken_at: int
    candles: MappingProxyType            # tf -> tuple of read-only candles (closed only)
    data_status: MappingProxyType        # tf -> {"status", "bars", "last_close", "age_sec"}
    market_open: bool
    price: object = None                 # display only; no agent decides on it
    price_as_of: object = None
    news: tuple = ()                     # high-impact USD events (main.get_news)
    news_status: str = "unavailable"     # "ok" / "stale" / "unavailable" (main.news_status)
    macro: MappingProxyType = field(default_factory=lambda: MappingProxyType({}))
    journal_r: object = None             # tuple of closed-trade R values, or None = unavailable
    orderflow: object = None             # real Level 2 / trade data (see council/evidence/order_flow.py),
                                         # or None = DATA UNAVAILABLE; never derived from candles
    problems: tuple = ()                 # what went wrong while building it
    version: str = C.SNAPSHOT_VERSION
    content_key: str = ""

    def bars(self, tf):
        return self.candles.get(tf, ())

    def ok(self, tf):
        return self.data_status.get(tf, {}).get("status") == OK

    def status(self, tf):
        return self.data_status.get(tf, {}).get("status", MISSING)

    def meta(self):
        """Everything except the candles themselves (for listings)."""
        return {"symbol": self.symbol, "taken_at": self.taken_at, "version": self.version,
                "content_key": self.content_key, "market_open": self.market_open,
                "data_status": thaw(self.data_status), "price": self.price, "price_as_of": self.price_as_of,
                "news_status": self.news_status, "news_count": len(self.news),
                "macro_available": sorted(k for k, v in self.macro.items() if v is not None),
                "journal_available": self.journal_r is not None,
                "orderflow_available": self.orderflow is not None, "problems": list(self.problems)}

    def to_doc(self):
        d = self.meta()
        d["candles"] = thaw(self.candles)
        d["news"] = thaw(self.news)
        d["macro"] = thaw(self.macro)
        d["journal_r"] = None if self.journal_r is None else list(self.journal_r)
        d["orderflow"] = thaw(self.orderflow)
        return d


def _content_key(symbol, candles, status, mopen, news_window, news_status, macro, journal_r, orderflow=None):
    h = hashlib.sha256()
    h.update(json.dumps({"symbol": symbol, "version": C.SNAPSHOT_VERSION, "status": status, "open": mopen,
                         "news_window": news_window, "news_status": news_status, "macro": macro,
                         "journal": journal_r, "orderflow": orderflow}, sort_keys=True, default=str).encode())
    for tf in sorted(candles):
        for c in candles[tf]:
            h.update(f"{tf}|{c['t']}|{c['o']}|{c['h']}|{c['l']}|{c['c']}|{c.get('v')};".encode())
    return h.hexdigest()


def build(candles, taken_at, *, market_open, price=None, price_as_of=None, news=None, news_status="unavailable",
          macro=None, journal_r=None, orderflow=None, problems=()):
    """A Snapshot from raw candles {tf: [{t,o,h,l,c}, ...]} as main.market_data returns them.
    market_open: True / False from the trusted market-hours function at taken_at; anything else
    (None, unknown) is treated as closed and recorded as a problem."""
    taken_at = int(taken_at)
    problems = list(problems)
    if isinstance(market_open, bool):
        mopen = market_open
    else:
        mopen = False
        problems.append("market hours unknown: treated as closed")
    out, status = {}, {}
    for tf in C.TIMEFRAMES:
        raw = (candles or {}).get(tf) or []
        clean = [c for c in (_candle(p) for p in raw) if c]
        if len(clean) != len(raw):
            problems.append(f"{tf}: {len(raw) - len(clean)} malformed candles dropped")
        sec = TF_SEC[tf]
        closed = sorted({c["t"]: c for c in clean if c["t"] + sec <= taken_at}.values(), key=lambda c: c["t"])
        closed = closed[-C.MAX_BARS[tf]:]
        if not closed:
            st = {"status": MISSING, "bars": 0, "last_close": None, "age_sec": None}
        else:
            last_close = closed[-1]["t"] + sec
            age = taken_at - last_close
            if len(closed) < C.MIN_BARS[tf]:
                s = INSUFFICIENT
            elif mopen and age > C.STALE_AFTER[tf]:
                s = STALE
            else:
                s = OK
            st = {"status": s, "bars": len(closed), "last_close": last_close, "age_sec": age}
        out[tf], status[tf] = closed, st
    news_list = []
    for ev in news or []:
        try:
            news_list.append({"title": str(ev.get("title", ""))[:120], "time": int(ev["time"]),
                              "impact": str(ev.get("impact", "")), "country": str(ev.get("country", ""))})
        except (KeyError, TypeError, ValueError):
            problems.append("news: malformed event dropped")
    news_list = [e for e in news_list if -6 * 3600 <= e["time"] - taken_at <= 24 * 3600]
    win = C.PTJ["event_window_min"] * 60
    news_window = sorted((e["title"], e["time"]) for e in news_list if abs(e["time"] - taken_at) <= win)
    macro_in = {k: (macro or {}).get(k) for k in C.MACRO_INPUTS}
    jr = None if journal_r is None else tuple(float(x) for x in journal_r)
    of = None if orderflow is None else thaw(orderflow)
    key = _content_key(C.SYMBOL, out, {tf: st["status"] for tf, st in status.items()}, mopen, news_window,
                       news_status, macro_in, jr, of)
    return Snapshot(symbol=C.SYMBOL, taken_at=taken_at, candles=_freeze(out), data_status=_freeze(status),
                    market_open=mopen, price=price, price_as_of=price_as_of, news=_freeze(news_list),
                    news_status=news_status, macro=_freeze(macro_in), journal_r=jr,
                    orderflow=None if of is None else _freeze(of),
                    problems=tuple(problems), content_key=key)


def from_market(market_signals, get_price=None, get_news=None, news_status=None, now=None, market_closed=None):
    """Build a Snapshot from main.py's own read functions (the same cached candles the site uses).
    market_closed: main.market_closed(symbol, now), the site's own market-hours function.
    Returns (snapshot, existing_signals): existing_signals is the engine's signal list, kept for a
    side-by-side comparison only. It is NOT part of the snapshot and no agent can read it."""
    now = int(now or time.time())
    problems, data, sigs = [], None, []
    try:
        _, data, sigs = market_signals("xau")
    except Exception as exc:
        problems.append(f"candles: {type(exc).__name__}")
    price = price_as_of = None
    if get_price:
        try:
            pr = get_price("xau") or {}
            price, price_as_of = pr.get("price"), pr.get("price_as_of")
        except Exception as exc:
            problems.append(f"price: {type(exc).__name__}")
    news, nstat = [], "unavailable"
    if get_news:
        try:
            news = list(get_news() or [])
            nstat = (news_status() or {}).get("status", "unavailable") if news_status else "unavailable"
        except Exception as exc:
            problems.append(f"news: {type(exc).__name__}")
            nstat = "unavailable"
    mopen = None
    if market_closed:
        try:
            mopen = not bool(market_closed("xau", now))
        except Exception as exc:
            problems.append(f"market hours: {type(exc).__name__}")
    snap = build(data or {}, now, market_open=mopen, price=price, price_as_of=price_as_of, news=news, news_status=nstat,
                 macro=None, journal_r=None, problems=problems)
    return snap, list(sigs or [])
