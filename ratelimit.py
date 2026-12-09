"""
Per-IP rate limits that hold under parallel requests, across restarts and across servers.

Two layers, and a request is refused when either layer says so:
  memory   in this process; always on (also when MongoDB is down)
  MongoDB  collection `ratelimit`, shared by every server and kept across restarts

Reserve first: an attempt is counted in the same step that checks the limit, *before* the
password or key is checked. (Checking first and counting after a failure let 40 parallel
wrong passwords through a limit of 10.) A request that turns out fine gives its attempt back
(Ticket.refund), so only the attempts the caller chooses to keep count.

MongoDB layer:
  - fixed windows: _id = "<bucket>|<hmac(ip)>|<window number>", {$inc: {n: 1}} with upsert;
    the raw IP is never stored
  - `expires` is a date with a TTL index (expireAfterSeconds 0): old counters are removed by
    MongoDB (about a minute late); they are never read again anyway, as the window is in _id
  - a duplicate-key error from two servers inserting the same counter at once: one retry
    without upsert
  - its own client with short timeouts (BUDGET seconds); any error, or a call slower than
    BUDGET, opens a breaker: MongoDB is left alone for COOLDOWN seconds, memory only, and a
    line "ratelimit: degraded to memory" is logged (at most once a minute)
Never fail-open (memory always limits) and never fail-closed for everyone (a store outage does
not block requests by itself).

Environment: MONGODB_URI, MONGODB_DB (as accounts.py); AUTH_SECRET or LICENSE_SECRET keys the IP
hash. Without MONGODB_URI the MongoDB layer is off.
"""
import datetime as _dt
import hashlib
import hmac
import os
import threading
import time

BUDGET = 1.5            # seconds a MongoDB call may take
COOLDOWN = 60           # seconds MongoDB is skipped after a failure
COLLECTION = "ratelimit"

_state = {"coll": None, "client": None, "open_until": 0.0, "logged": 0.0, "index": False, "override": None}
_state_lock = threading.Lock()


def _now():
    return time.time()


def _log(msg):
    print(msg, flush=True)


# ---------------------------------------------------------------- the shared MongoDB store
def set_collection(coll):
    """Tests: use `coll` (or None to switch the MongoDB layer off) instead of connecting."""
    with _state_lock:
        _state.update(override=coll if coll is not None else False, coll=None, open_until=0.0, logged=0.0, index=False)


def reset():
    """Tests: back to connecting from the environment, breaker closed."""
    with _state_lock:
        _state.update(override=None, coll=None, client=None, open_until=0.0, logged=0.0, index=False)


def degraded():
    """True while the breaker is open (MongoDB recently failed): other best-effort writers
    (audit notes) can skip MongoDB too instead of waiting for it."""
    return _now() < _state["open_until"]


def _trip(exc):
    now = _now()
    with _state_lock:
        _state["open_until"] = now + COOLDOWN
        if now - _state["logged"] >= 60:
            _state["logged"] = now
            _log(f"ratelimit: degraded to memory for {COOLDOWN}s ({type(exc).__name__})")


def _collection():
    """The `ratelimit` collection, or None when the MongoDB layer is off or the breaker is open."""
    if _state["override"] is False:
        return None
    if degraded():
        return None
    ov = _state["override"]
    coll = ov if ov is not None else _state["coll"]       # (pymongo collections refuse truth tests)
    if coll is None:
        uri = os.getenv("MONGODB_URI")
        if not uri:
            return None
        try:
            from pymongo import MongoClient
            import accounts                                # clean_uri: the password as Atlas shows it
            ms = int(BUDGET * 1000)
            client = MongoClient(accounts.clean_uri(uri), serverSelectionTimeoutMS=ms, connectTimeoutMS=ms,
                                 socketTimeoutMS=ms, maxPoolSize=10, appname="fxa-ratelimit")
            coll = client[os.getenv("MONGODB_DB", "fxa")][COLLECTION]
            with _state_lock:
                _state.update(client=client, coll=coll)
        except Exception as exc:                           # bad URI, no DNS ...
            _trip(exc)
            return None
    if not _state["index"]:
        try:
            coll.create_index([("expires", 1)], expireAfterSeconds=0, name="ratelimit_ttl")
        except Exception as exc:                           # e.g. an index with other options exists
            _log(f"ratelimit: TTL index not ensured ({type(exc).__name__})")
        _state["index"] = True                             # try once per process either way
    return coll


def _ip_hash(ip):
    key = hmac.new((os.getenv("AUTH_SECRET") or os.getenv("LICENSE_SECRET") or "fxa").encode(),
                   b"ratelimit-v1", hashlib.sha256).digest()
    return hmac.new(key, str(ip).encode(), hashlib.sha256).hexdigest()[:24]


def _store_inc(_id, inc, expires=None):
    """New count of counter _id after adding `inc`; None if MongoDB is not usable."""
    coll = _collection()
    if coll is None:
        return None
    upd = {"$inc": {"n": inc}}
    if expires is not None:
        upd["$setOnInsert"] = {"expires": expires}
    t0 = time.monotonic()
    try:
        try:
            doc = coll.find_one_and_update({"_id": _id}, upd, upsert=expires is not None, return_document=True,
                                           maxTimeMS=int(BUDGET * 1000))
        except Exception as exc:
            if getattr(exc, "code", None) != 11000:        # another server created it a moment ago
                raise
            doc = coll.find_one_and_update({"_id": _id}, {"$inc": {"n": inc}}, return_document=True,
                                           maxTimeMS=int(BUDGET * 1000))
        if time.monotonic() - t0 > BUDGET:
            _trip(TimeoutError("ratelimit store slower than budget"))
        return int((doc or {}).get("n", 0))
    except Exception as exc:
        _trip(exc)
        return None


# ---------------------------------------------------------------- limiter
class Ticket:
    """One counted attempt; refund() gives it back (once)."""

    def __init__(self, limiter, ip, mem_t, store_id):
        self._lim, self._ip, self._mem_t, self._store_id, self._done = limiter, ip, mem_t, store_id, False

    def refund(self):
        if self._done:
            return
        self._done = True
        self._lim._refund(self._ip, self._mem_t, self._store_id)


class Limiter:
    """At most `limit` kept attempts per IP per `window` seconds.

    ticket = lim.reserve(ip)       # None: over the limit (answer 429), nothing counted
    ... check the password/key ...
    ticket.refund()                # only for attempts that should not count (e.g. a success)
    """

    def __init__(self, bucket, limit, window, shared=True):
        self.bucket, self.limit, self.window, self.shared = bucket, limit, window, shared
        self.hits = {}
        self.lock = threading.Lock()

    def reserve(self, ip):
        now = _now()
        with self.lock:                                    # check and count in one step
            hs = [t for t in self.hits.get(ip, []) if now - t < self.window]
            if len(hs) >= self.limit:
                self.hits[ip] = hs
                return None
            hs.append(now)
            self.hits[ip] = hs
            if len(self.hits) > 5000:                      # keep memory bounded
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < self.window}
        store_id = None
        if self.shared:
            win = int(now // self.window)
            sid = f"{self.bucket}|{_ip_hash(ip)}|{win}"
            expires = _dt.datetime.fromtimestamp((win + 2) * self.window, _dt.timezone.utc)
            n = _store_inc(sid, 1, expires)
            if n is not None:
                store_id = sid
                if n > self.limit:                         # over the shared limit: give the memory slot back
                    self._refund(ip, now, None)
                    return None
        return Ticket(self, ip, now, store_id)

    def _refund(self, ip, mem_t, store_id):
        with self.lock:
            hs = self.hits.get(ip, [])
            if mem_t in hs:
                hs.remove(mem_t)
        if store_id:
            _store_inc(store_id, -1)

    def blocked(self, ip):
        """Read-only: would the next attempt be refused by the memory layer?"""
        now = _now()
        with self.lock:
            return len([t for t in self.hits.get(ip, []) if now - t < self.window]) >= self.limit

    def clear(self):
        with self.lock:
            self.hits.clear()
