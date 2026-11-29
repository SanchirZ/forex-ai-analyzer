"""
Access codes for the paid plans, without a database.

A code carries its plan and expiry date and is signed with LICENSE_SECRET
(HMAC-SHA256), so the server can check it without storing anything:

    payload (6 bytes) = version|plan (1) + expiry day (2) + random id (3)
    code   (12 bytes) = payload + first 6 bytes of HMAC(secret, payload)

shown as 20 characters in 4 groups, e.g. "K7QM2-XW9RT-4HZPA-N3D8F".
A wrong code is rejected; guessing a valid one would take ~10^14 tries, and
failed attempts are rate limited per IP.

Environment (set on Render):
  LICENSE_SECRET  long random text; changing it invalidates every code
  ADMIN_KEY       password for creating codes on the site's admin page
  REVOKED_CODES   optional, comma-separated codes to block before expiry
"""
import hashlib
import hmac
import os
import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone

PLANS = {
    # every plan gets signals in real time on every timeframe; cheaper plans get fewer
    # of them: `share` = part of all signals the plan sees (see engine.visible)
    "premium": {"id": 1, "name": "Premium", "share": 1.0, "price": 200000},
    "pro": {"id": 2, "name": "Pro", "share": 0.7, "price": 100000},
    "elite": {"id": 3, "name": "Elite", "share": 0.4, "price": 50000},
}
PLAN_BY_ID = {v["id"]: k for k, v in PLANS.items()}
VERSION = 1
EPOCH = date(2026, 1, 1)
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no I, O, 0, 1 (easy to read and type)


def secret():
    return os.getenv("LICENSE_SECRET", "").encode()


def admin_key():
    return os.getenv("ADMIN_KEY", "")


def configured():
    return len(secret()) >= 16


def _sig(payload):
    return hmac.new(secret(), payload, hashlib.sha256).digest()[:6]


def _encode(b):
    n = int.from_bytes(b, "big") | (secrets.randbits(4) << 96)   # 4 spare bits: random, ignored
    chars = []
    for _ in range(20):                              # 12 bytes = 96 bits -> 20 x 5 bits (4 spare)
        chars.append(ALPHABET[n & 31])
        n >>= 5
    s = "".join(reversed(chars))
    return "-".join(s[k:k + 5] for k in range(0, 20, 5))


def _decode(code):
    s = "".join(ch for ch in str(code).upper() if ch.isalnum())
    if len(s) != 20:
        return None
    n = 0
    for ch in s:
        k = ALPHABET.find(ch)
        if k < 0:
            return None
        n = (n << 5) | k
    return (n & ((1 << 96) - 1)).to_bytes(12, "big")


def today():
    return datetime.now(timezone.utc).date()


def create(plan, days):
    if plan not in PLANS:
        raise ValueError("unknown plan")
    if not configured():
        raise RuntimeError("LICENSE_SECRET is not set")
    days = int(days)
    if not 1 <= days <= 3660:
        raise ValueError("days must be 1-3660")
    expires = today() + timedelta(days=days)
    payload = bytes([(VERSION << 4) | PLANS[plan]["id"]]) + (expires - EPOCH).days.to_bytes(2, "big") + secrets.token_bytes(3)
    return {"code": _encode(payload + _sig(payload)), "plan": plan, "expires": expires.isoformat()}


def revoked():
    raw = os.getenv("REVOKED_CODES", "")
    out = set()
    for c in raw.split(","):
        b = _decode(c.strip()) if c.strip() else None
        if b:
            out.add(b[3:6])
    return out


def verify(code):
    """Returns the plan info for a valid, unexpired code, else None."""
    if not code or not configured():
        return None
    b = _decode(code)
    if not b:
        return None
    payload, sig = b[:6], b[6:]
    if not hmac.compare_digest(sig, _sig(payload)):
        return None
    if payload[0] >> 4 != VERSION:
        return None
    plan = PLAN_BY_ID.get(payload[0] & 15)
    if not plan:
        return None
    expires = EPOCH + timedelta(days=int.from_bytes(payload[1:3], "big"))
    if expires < today():
        return None
    if payload[3:6] in revoked():
        return None
    info = PLANS[plan]
    return {"plan": plan, "name": info["name"], "share": info["share"], "share_pct": round(info["share"] * 100),
            "expires": expires.isoformat(), "days_left": (expires - today()).days}


class Limiter:
    """Allows `limit` failures per IP per `window` seconds."""

    def __init__(self, limit, window):
        self.limit, self.window = limit, window
        self.hits = {}
        self.lock = threading.Lock()

    def blocked(self, ip):
        now = time.time()
        with self.lock:
            hs = [t for t in self.hits.get(ip, []) if now - t < self.window]
            self.hits[ip] = hs
            return len(hs) >= self.limit

    def fail(self, ip):
        with self.lock:
            self.hits.setdefault(ip, []).append(time.time())
            if len(self.hits) > 5000:                 # keep memory bounded
                cutoff = time.time() - self.window
                self.hits = {k: v for k, v in self.hits.items() if v and v[-1] > cutoff}
