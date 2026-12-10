"""Missed-opportunity detector for the /analyze signal (gold).

Two parts, both read-only for users and signals (nothing here changes a BUY/SELL/WAIT):

1. Decision log. Every minute while gold trades, the overall /analyze answer and, per timeframe, the
   signal on the forming candle (provisional, what the site shows) and on the last closed candle
   (confirmed), RSI, EMA20>EMA50, MACD>signal, data status, age and source are appended to
   `analyze_log` (MongoDB, kept LOG_DAYS days; also the last 24 h in memory).

2. Moves. Every DETECT_EVERY seconds the newest 5m candles are scanned for finished moves of at
   least MOVE_ATR x ATR(14, 1H) within MAX_MOVE_MIN minutes (zigzag on closes; a move is known only
   after it ended, so this is an after-the-fact review, never a signal). For each new move the log
   tells whether the overall signal pointed the move's way early (first half of the move), late, or
   not at all; a late or missed move gets one reason, checked in this order:
     a_data          5m/15m/1h data stale or unavailable for >= 20% of the first half of the move
     e_news_or_vol   a high-impact USD event within +-30 min of the start, or a first 30 min with a
                     5m range >= 3 x ATR(5m)
     d_too_late      the signal came, but after half of the move
     b_trend_conflict a timeframe said the opposite, or the 1H EMA trend was against the move
     c_too_strict    trend with the move but RSI band / MACD kept the timeframes at WAIT
   The case is stored in `missed_moves` with the log entry at 25% of the move (indicator values) and
   the 5m candles from one hour before the move to its end.
"""
import threading
import time
from datetime import datetime, timezone

LOG_DAYS = 30
MOVE_ATR = 2.0
MAX_MOVE_MIN = 8 * 60
DETECT_EVERY = 300
EARLY_SHARE = 0.5
_mem = []                      # last 24 h of log entries (newest last)
_lock = threading.Lock()


# ---------------------------------------------------------------- 1. the decision log
def log_entry(now, result):
    """Compact form of one /analyze answer (main.analyze_core) for the log."""
    tfs = {}
    for tf, r in (result.get("timeframes") or {}).items():
        d = r.get("data") or {}
        ind = r.get("indicators") or {}
        tfs[tf] = {"signal": r.get("signal"), "confirmed": r.get("confirmed_signal"),
                   "closed": r.get("closed_signal"), "state": r.get("signal_state"),
                   "rsi": ind.get("RSI"), "ema_up": None if "EMA20" not in ind else ind["EMA20"] > ind["EMA50"],
                   "macd_up": None if "MACD" not in ind else ind["MACD"] > ind["MACD_signal"],
                   "status": d.get("status"), "age": d.get("age_sec"), "source": d.get("source"),
                   "why": r.get("wait_reason")}
    return {"t": int(now), "overall": result.get("overall_signal"), "data_status": result.get("data_status"),
            "overall_state": result.get("overall_state"), "tf": tfs}


_ttl_done = set()


def _ensure_ttl(coll):
    """MongoDB deletes a log entry LOG_DAYS days after it was written (TTL index on the date field
    `expire_at`; a TTL index only works on dates, not on the unix-seconds `expires`). Once per
    collection and process; a database without TTL support just keeps the entries."""
    key = getattr(coll, "name", id(coll))
    if key in _ttl_done:
        return
    _ttl_done.add(key)
    try:
        coll.create_index("expire_at", expireAfterSeconds=0)
    except Exception as exc:                        # noqa: BLE001 - the log works without the index
        print("analyze_log ttl index:", type(exc).__name__)


def remember(entry, coll=None):
    with _lock:
        _mem.append(entry)
        cut = entry["t"] - 86400
        while _mem and _mem[0]["t"] < cut:
            _mem.pop(0)
    if coll is not None:
        _ensure_ttl(coll)
        try:
            exp = entry["t"] + LOG_DAYS * 86400
            coll.insert_one(dict(entry, expires=exp, expire_at=datetime.fromtimestamp(exp, timezone.utc)))
        except Exception as exc:                    # noqa: BLE001 - the log must never break /analyze
            print("analyze_log write failed:", type(exc).__name__)


def entries(t0, t1, coll=None):
    """Log entries with t0 <= t < t1, from MongoDB when given, else from memory."""
    if coll is not None:
        try:
            return list(coll.find({"t": {"$gte": t0, "$lt": t1}}).sort("t", 1))
        except Exception as exc:                    # noqa: BLE001
            print("analyze_log read failed:", type(exc).__name__)
    with _lock:
        return [e for e in _mem if t0 <= e["t"] < t1]


# ---------------------------------------------------------------- 2. moves
def wilder_atr(p, n=14):
    out = [None] * len(p)
    tr = [p[0]["h"] - p[0]["l"]] + [max(c["h"] - c["l"], abs(c["h"] - p[i]["c"]), abs(c["l"] - p[i]["c"]))
                                    for i, c in enumerate(p[1:])]
    if len(p) < n:
        return out
    out[n - 1] = sum(tr[:n]) / n
    for i in range(n, len(p)):
        out[i] = (out[i - 1] * (n - 1) + tr[i]) / n
    return out


def atr_1h_at(h1, t):
    """ATR(14) of the newest 1H candle that closed by t (None if unknown)."""
    a = wilder_atr(h1)
    best = None
    for c, v in zip(h1, a):
        if c["t"] + 3600 <= t and v is not None:
            best = v
    return best


def moves(p5, h1, mult=MOVE_ATR, max_min=MAX_MOVE_MIN):
    """Finished zigzag legs of the 5m closes: a leg ends when price comes back mult x ATR(1H) from its
    extreme. Times are candle ends (t + 300). After the fact only."""
    out, direction, piv, ext = [], 0, 0, 0
    hi = lo = 0
    for i in range(1, len(p5)):
        a = atr_1h_at(h1, p5[piv]["t"] + 300)
        th = mult * a if a else float("inf")
        c = p5[i]["c"]
        if direction == 0:
            if c > p5[hi]["c"]:
                hi = i
            if c < p5[lo]["c"]:
                lo = i
            if c - p5[lo]["c"] >= th:
                direction, piv, ext = 1, lo, i
            elif p5[hi]["c"] - c >= th:
                direction, piv, ext = -1, hi, i
            continue
        if (c - p5[ext]["c"]) * direction > 0:
            ext = i
        elif (p5[ext]["c"] - c) * direction >= th:
            a0 = atr_1h_at(h1, p5[piv]["t"] + 300)
            if (p5[ext]["t"] - p5[piv]["t"]) <= max_min * 60 and a0:
                out.append({"t0": p5[piv]["t"] + 300, "t1": p5[ext]["t"] + 300, "p0": p5[piv]["c"],
                            "p1": p5[ext]["c"], "dir": direction, "atr1h": a0,
                            "size": abs(p5[ext]["c"] - p5[piv]["c"])})
            direction, piv, ext = -direction, ext, i
    return out


def classify(move, log, news=None, p5=None):
    """early / late / missed for the overall signal in `log` (entries covering the move), and the
    reason for a late or missed move (see the module docstring). Returns (status, reason, snapshot)."""
    d = move["dir"]
    want = "BUY" if d > 0 else "SELL"
    span = move["p1"] - move["p0"]
    in_move = [e for e in log if move["t0"] <= e["t"] <= move["t1"]]
    before = [e for e in log if e["t"] < move["t0"]]
    first = next((e for e in in_move if e.get("overall") == want), None)
    if before and before[-1].get("overall") == want:
        status = "early"
    elif first is None:
        status = "missed"
    else:
        px = first.get("price")
        frac = (first["t"] - move["t0"]) / max(60, move["t1"] - move["t0"])
        prog = (px - move["p0"]) / span if px is not None and span else frac
        status = "early" if prog <= EARLY_SHARE else "late"
    snap = None
    if in_move:
        q = move["t0"] + 0.25 * (move["t1"] - move["t0"])
        snap = min(in_move, key=lambda e: abs(e["t"] - q))
    if status == "early":
        return status, None, snap
    half = [e for e in in_move if e["t"] <= move["t0"] + EARLY_SHARE * (move["t1"] - move["t0"])]
    bad = [e for e in half if e.get("data_status") not in ("ok", None) or
           any((v or {}).get("status") not in ("ok", None) for v in (e.get("tf") or {}).values())]
    if half and len(bad) >= 0.2 * len(half):
        return status, "a_data", snap
    if news:
        return status, "e_news_or_vol", snap
    if p5:
        first30 = [c for c in p5 if move["t0"] <= c["t"] < move["t0"] + 1800]
        a5 = wilder_atr(p5)
        k = max((i for i, c in enumerate(p5) if c["t"] + 300 <= move["t0"]), default=None)
        if first30 and k is not None and a5[k] and max(c["h"] - c["l"] for c in first30) >= 3 * a5[k]:
            return status, "e_news_or_vol", snap
    if status == "late":
        return status, "d_too_late", snap
    if snap:
        tfs = snap.get("tf") or {}
        opposite = "SELL" if d > 0 else "BUY"
        if any((v or {}).get("signal") == opposite for v in tfs.values()):
            return status, "b_trend_conflict", snap
        h1 = tfs.get("1h") or {}
        if h1.get("ema_up") is not None and h1["ema_up"] != (d > 0):
            return status, "b_trend_conflict", snap
    return status, "c_too_strict", snap
