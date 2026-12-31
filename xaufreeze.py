"""Frozen gold candles: the first value of every closed, final candle, kept across restarts.

Why (live audits 2026-12-09 / -10): the gold chart is COMEX futures moved to spot by a spot-minus-future
shift that is measured again every few minutes, plus recorded Swissquote spot candles. Kept only in
process memory, a restart (every deploy) re-measured the shift of every closed futures candle and lost
the recorded spot candles, so closed history could move again: a repaint.

Each (timeframe, candle open time) is frozen once, the first time it is served as FINAL (closed and no
longer revised by its source):
    kind "shift"  a futures candle: the shift it was given (the futures' own OHLC is fixed once final)
    kind "spot"   a recorded Swissquote spot candle: its OHLC (the recording is gone after a restart)
The record goes to MongoDB (collection `xau_frozen`; a TTL index on `expire_at` deletes it
RETENTION_DAYS of its timeframe after the candle, a span that covers every candle the feed serves for
that timeframe: XAUS serves 5 days of 1m-15m, a month of 30m, 3 months of 1h/4h) and is loaded back
after a restart. The first record written for a key wins, also between two processes (insert on a fixed
_id; a duplicate means another process was first, and its record is adopted).

A record that is not in MongoDB (none configured, MongoDB down, the write failed) is kept in memory with
persisted=False and written again later (at most every RETRY_SEC). History built on such a record is NOT
guaranteed to survive a restart, and the caller must say so (main.analyze_timeframe: "unconfirmed").
"""
import threading
import time
from datetime import datetime, timezone

RETENTION_DAYS = {"1m": 6, "5m": 6, "15m": 6, "30m": 35, "1h": 95, "4h": 95}
RETRY_SEC = 60          # MongoDB failed: no new attempt (load or write) for this long
MAX_MEM = 60000         # records kept in memory; older ones are dropped past their retention


class Store:
    def __init__(self, coll_fn, clock=time.time):
        self.coll_fn = coll_fn               # () -> MongoDB collection, or None when not configured
        self.clock = clock
        self.mem = {}                        # (interval, t) -> {"kind", "shift" | "o","h","l","c", "persisted"}
        self.loaded = set()
        self.lock = threading.Lock()
        self.errors = 0
        self.down_until = 0.0
        self._index_done = False

    # ------------------------------------------------------------ MongoDB access
    def _coll(self):
        if self.clock() < self.down_until:
            return None
        try:
            return self.coll_fn()
        except Exception as exc:                        # noqa: BLE001 - no database: memory only
            self._failed("open", exc)
            return None

    def _failed(self, what, exc):
        self.errors += 1
        self.down_until = self.clock() + RETRY_SEC
        if self.errors in (1, 10, 100) or self.errors % 1000 == 0:
            print(f"xau frozen candles: {what} failed ({type(exc).__name__}), {self.errors} so far")

    def _ensure_index(self, coll):
        if self._index_done:
            return
        try:
            coll.create_index("expire_at", expireAfterSeconds=0)
            self._index_done = True
        except Exception as exc:                        # noqa: BLE001 - records still work without it
            self._failed("ttl index", exc)

    # ------------------------------------------------------------ reading
    def load(self, interval):
        """This timeframe's records from MongoDB, once per process (again after a failed read)."""
        with self.lock:
            if interval in self.loaded:
                return
        coll = self._coll()
        if coll is None:
            return
        cut = int(self.clock()) - RETENTION_DAYS.get(interval, 6) * 86400
        try:
            docs = list(coll.find({"i": interval, "t": {"$gte": cut}}))
        except Exception as exc:                        # noqa: BLE001
            self._failed("load", exc)
            return
        with self.lock:
            self.loaded.add(interval)
            for d in docs:
                self.mem[(interval, int(d["t"]))] = _rec(d, persisted=True)

    def get(self, interval, t):
        self.load(interval)
        with self.lock:
            r = self.mem.get((interval, int(t)))
            return dict(r) if r else None

    # ------------------------------------------------------------ writing
    def freeze_many(self, interval, items):
        """items: [(t, record)] offered for candles served as final. A key that has a record keeps it
        (the record offered now is ignored); new keys are stored. Returns {t: record as stored}, each
        with `persisted` (True: in MongoDB, survives a restart)."""
        self.load(interval)
        out, write = {}, []
        now = self.clock()
        retry = now >= self.down_until
        with self.lock:
            for t, rec in items:
                k = (interval, int(t))
                r = self.mem.get(k)
                if r is None:
                    r = dict(rec, persisted=False)
                    self.mem[k] = r
                    write.append((int(t), r))
                elif not r["persisted"] and retry:
                    write.append((int(t), r))           # not in MongoDB yet: try again
                out[int(t)] = r
            if len(self.mem) > MAX_MEM:
                self._trim(now)
        if write:
            self._write(interval, write)
        with self.lock:
            return {t: dict(self.mem.get((interval, t), r)) for t, r in out.items()}

    def _write(self, interval, write):
        coll = self._coll()
        if coll is None:
            return
        self._ensure_index(coll)
        days = RETENTION_DAYS.get(interval, 6)
        docs = [dict({k: v for k, v in r.items() if k != "persisted"}, _id=f"{interval}:{t}", i=interval, t=t,
                     expire_at=datetime.fromtimestamp(t + days * 86400, timezone.utc)) for t, r in write]
        written, dups = set(), set()
        try:
            if hasattr(coll, "insert_many"):
                try:
                    coll.insert_many(docs, ordered=False)
                    written = {d["t"] for d in docs}
                except Exception as exc:                # noqa: BLE001 - some keys may exist already
                    errs = (getattr(exc, "details", None) or {}).get("writeErrors")
                    if not errs:
                        raise
                    bad = {docs[e["index"]]["t"]: e.get("code") for e in errs}
                    written = {d["t"] for d in docs if d["t"] not in bad}
                    dups = {t for t, code in bad.items() if code == 11000}
            else:
                for d in docs:
                    try:
                        coll.insert_one(d)
                        written.add(d["t"])
                    except Exception as exc:            # noqa: BLE001
                        if getattr(exc, "code", None) != 11000:
                            raise
                        dups.add(d["t"])
        except Exception as exc:                        # noqa: BLE001 - these stay memory only for now
            self._failed("write", exc)
        with self.lock:
            for t in written:
                r = self.mem.get((interval, t))
                if r is not None:
                    r["persisted"] = True
        for t in dups:                                  # another process was first: its record wins
            try:
                d = coll.find_one({"_id": f"{interval}:{t}"})
            except Exception as exc:                    # noqa: BLE001
                self._failed("read", exc)
                continue
            if d:
                with self.lock:
                    self.mem[(interval, t)] = _rec(d, persisted=True)

    def _trim(self, now):
        for k in [k for k in self.mem if k[1] < now - RETENTION_DAYS.get(k[0], 6) * 86400]:
            del self.mem[k]


def _rec(d, persisted):
    if d.get("kind") == "shift":
        r = {"kind": "shift", "shift": float(d["shift"])}
    else:
        r = {"kind": "spot", "o": float(d["o"]), "h": float(d["h"]), "l": float(d["l"]), "c": float(d["c"])}
    r["persisted"] = persisted
    return r
