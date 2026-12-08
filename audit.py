"""
Audit log of admin actions (MongoDB collection `audit`), append-only from this program.

Two kinds of entries:

  action(...)  high-privilege changes (plans, admin rights, deleting accounts, setting passwords,
               access codes, the cron link, War Room commands and lab runs). Write-ahead: a
               "pending" entry is stored first (majority write concern); if it cannot be stored
               the action is NOT done (AuditUnavailable -> HTTP 503). After the action the entry
               becomes "ok" or "error"; if that update fails the action stands and the entry
               stays "pending" (shown as such, and logged with its id).
  note(...)    best effort (admin user search, logins, wrong admin keys): never blocks the
               request; skipped while MongoDB is known to be down (ratelimit.degraded()).

Personal data is kept to what an investigation needs:
  target_uid     the account's _id ("owner" for the site owner)
  target_masked  "b***@g***.com" / "******33", for people reading the log
  target_hash    HMAC of the normalised login: finds every entry about an e-mail or phone, also
                 after the account was deleted, without storing it (kv = key version)
  actor          "owner" or the admin account's _id (never its e-mail)
  ip_net/ip_hash the IP cut to /24 (IPv4) or /48 (IPv6), and its HMAC
  params         only the allowlisted keys below; never passwords, tokens, keys, codes or links
Entries are never deleted by this program.
"""
import contextlib
import hashlib
import hmac
import ipaddress
import os
import secrets
import time

import accounts
import ratelimit

COLLECTION = "audit"
KV = "1"
PARAM_KEYS = {"plan", "days", "admin", "kind", "name", "sources", "source", "id", "task_len", "meeting", "found"}


class AuditUnavailable(Exception):
    """The audit entry could not be stored, so the action was not done."""


def _key():
    return hmac.new(accounts.secret(), b"audit-v" + KV.encode(), hashlib.sha256).digest()


def _coll(majority=False):
    c = accounts.users().database[COLLECTION]
    if majority and hasattr(c, "with_options"):
        try:
            from pymongo import WriteConcern
            c = c.with_options(write_concern=WriteConcern(w="majority", wtimeout=5000))
        except ImportError:
            pass
    return c


def _mask(kind, value):
    if kind == "email":
        local, _, dom = value.partition("@")
        host, _, tld = dom.rpartition(".")
        return f"{local[:1]}***@{host[:1]}***.{tld}"
    return "*" * max(0, len(value) - 2) + value[-2:]


def login_hash(login):
    """HMAC of a login as accounts.parse_login normalises it; None if it is not a valid login."""
    try:
        kind, value = accounts.parse_login(login)
    except accounts.AuthError:
        return None
    return hmac.new(_key(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:32]


def target_fields(login=None, uid=None):
    out = {"target_uid": uid}
    if login is not None:
        try:
            kind, value = accounts.parse_login(login)
            out.update(target_kind=kind, target_masked=_mask(kind, value), target_hash=login_hash(login))
        except accounts.AuthError:
            out.update(target_kind="invalid")
    return out


def ip_fields(ip):
    try:
        a = ipaddress.ip_address(str(ip))
        net = str(ipaddress.ip_network(f"{a}/{24 if a.version == 4 else 48}", strict=False))
    except ValueError:
        net = None
    return {"ip_net": net, "ip_hash": hmac.new(_key(), str(ip).encode(), hashlib.sha256).hexdigest()[:16]}


def _params(params):
    return {k: v for k, v in (params or {}).items() if k in PARAM_KEYS}


def _entry(actor, action, ip, status, login=None, uid=None, params=None):
    return {"_id": f"{int(time.time())}-{secrets.token_hex(6)}", "at": int(time.time()), "kv": KV,
            "actor": (actor or {}).get("actor"), "via": (actor or {}).get("via"), "action": action,
            "status": status, **target_fields(login, uid), **ip_fields(ip), "params": _params(params)}


class _Record:
    def __init__(self, entry):
        self.entry = entry
        self.uid = entry.get("target_uid")
        self.extra = {}

    def target(self, uid):
        self.uid = uid

    def add(self, **params):
        self.extra.update(_params(params))


@contextlib.contextmanager
def action(actor, name, ip, login=None, uid=None, params=None):
    """Write-ahead audit around a high-privilege action (see the module notes)."""
    entry = _entry(actor, name, ip, "pending", login, uid, params)
    try:
        _coll(majority=True).insert_one(entry)
    except Exception as exc:
        print(f"audit: entry not stored, action '{name}' refused ({type(exc).__name__})", flush=True)
        raise AuditUnavailable(name) from None
    rec = _Record(entry)
    status, err = "ok", None
    try:
        yield rec
    except BaseException as exc:
        status, err = "error", str(getattr(exc, "status_code", "") or type(exc).__name__)
        raise
    finally:
        upd = {"status": status, "done_at": int(time.time())}
        if err:
            upd["error"] = err
        if rec.uid != entry.get("target_uid"):
            upd["target_uid"] = rec.uid
        if rec.extra:
            upd["params"] = {**entry["params"], **rec.extra}
        try:
            _coll().update_one({"_id": entry["_id"]}, {"$set": upd})
        except Exception as exc:
            print(f"audit: entry {entry['_id']} left pending ({type(exc).__name__})", flush=True)


def note(actor, name, ip, status="ok", login=None, uid=None, params=None):
    """Best effort: never raises, never waits for a MongoDB that is known to be down."""
    if ratelimit.degraded() or not accounts.configured():
        print(f"audit: '{name}' skipped (database unavailable)", flush=True)
        return
    try:
        _coll().insert_one(_entry(actor, name, ip, status, login, uid, params))
    except Exception as exc:
        print(f"audit: '{name}' skipped ({type(exc).__name__})", flush=True)


def recent(limit=200, login=None):
    """Newest entries first; with `login`, only the entries about that e-mail/phone."""
    q = {}
    if login:
        h = login_hash(login)
        if not h:
            raise accounts.AuthError("Имэйл эсвэл утас буруу байна.")
        q = {"target_hash": h}
    rows = []
    for d in _coll().find(q).sort("at", -1).limit(max(1, min(int(limit), 500))):
        d["id"] = d.pop("_id")
        rows.append(d)
    return rows


def ensure_indexes():
    try:
        c = _coll()
        c.create_index([("at", -1)], name="audit_at")
        c.create_index([("target_hash", 1), ("at", -1)], name="audit_target")
    except Exception as exc:
        print(f"audit: indexes not ensured ({type(exc).__name__})", flush=True)
