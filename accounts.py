"""
User accounts in MongoDB Atlas: sign up and log in with an email address or a phone number and a
password; the admin gives a plan to an account (by its email or phone) for a number of days.

Stored per user (collection `users`):
    _id      random hex id
    email    lowercase, optional        } at least one of the two, each unique
    phone    digits only, optional      }
    pw       "scrypt$<salt>$<hash>" (hashlib.scrypt, n=2^14 r=8 p=1)
    tv       token version: raised when the password changes, so old logins stop working
    plan, plan_expires (ISO date, last valid day), created

Login token (kept in the browser): base64url(JSON {u: id, v: tv, e: expiry unix}) + "." + HMAC,
signed with AUTH_SECRET (or LICENSE_SECRET). Valid 60 days; checked against the database.

Environment (set on Render):
  MONGODB_URI   mongodb+srv://... connection string from Atlas
  MONGODB_DB    optional database name (default "fxa")
  AUTH_SECRET   optional; long random text (falls back to LICENSE_SECRET)
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import quote_plus, unquote_plus
from datetime import date, timedelta

import licensing

TOKEN_DAYS = 60
ADMIN_TOKEN_HOURS = 12       # the owner's and admins' logins last 12 hours (users: TOKEN_DAYS)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_coll = None
_coll_lock = threading.Lock()


class AuthError(Exception):
    """A user-facing error (wrong password, taken email ...). status: HTTP code."""

    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def secret():
    return (os.getenv("AUTH_SECRET") or os.getenv("LICENSE_SECRET") or "").encode()


def configured():
    return bool(os.getenv("MONGODB_URI")) and len(secret()) >= 16


def clean_uri(uri):
    """Accept the Atlas string however the password was pasted: raw ($, @, : ...) or already
    percent-encoded; also drop spaces, quotes and the <db_password> brackets around it."""
    uri = str(uri or "").strip().strip('"').strip("'").strip()
    m = re.match(r"^(mongodb(?:\+srv)?://)(.*)@([^@]*)$", uri)
    if not m or ":" not in m.group(2):
        return uri
    user, pw = m.group(2).split(":", 1)
    pw = pw.strip()
    if pw.startswith("<") and pw.endswith(">"):
        pw = pw[1:-1]
    q = lambda v: quote_plus(unquote_plus(v))
    return f"{m.group(1)}{q(user.strip())}:{q(pw)}@{m.group(3).strip()}"


def users():
    """The users collection (connects on first use, creates the unique indexes once)."""
    global _coll
    if _coll is None:
        with _coll_lock:
            if _coll is None:
                if not configured():
                    raise AuthError("Бүртгэлийн систем хараахан тохируулагдаагүй байна (MONGODB_URI).", 503)
                from pymongo import MongoClient, ASCENDING
                client = MongoClient(clean_uri(os.getenv("MONGODB_URI")), serverSelectionTimeoutMS=8000, connectTimeoutMS=8000)
                c = client[os.getenv("MONGODB_DB", "fxa")]["users"]
                for f in ("email", "phone"):
                    c.create_index([(f, ASCENDING)], unique=True, name=f"{f}_unique",
                                   partialFilterExpression={f: {"$type": "string"}})
                _coll = c
    return _coll


# ---------- login names ----------
def parse_login(text):
    """'a@b.mn' -> ('email', 'a@b.mn'); '+976 9911-2233' -> ('phone', '99112233')."""
    s = str(text or "").strip()
    if "@" in s:
        s = s.lower()
        if len(s) > 120 or not EMAIL_RE.match(s):
            raise AuthError("Имэйл хаяг буруу байна.")
        return "email", s
    digits = re.sub(r"[\s\-()+.]", "", s)
    if not digits.isdigit():
        raise AuthError("Имэйл эсвэл утасны дугаараа оруулна уу.")
    if len(digits) == 11 and digits.startswith("976"):
        digits = digits[3:]                              # Mongolia: keep the 8-digit number
    if not 8 <= len(digits) <= 15:
        raise AuthError("Утасны дугаар 8 оронтой байна.")
    return "phone", digits


# ---------- passwords ----------
def hash_pw(pw):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_pw(pw, stored):
    try:
        _, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except (ValueError, AttributeError):
        return False


def check_new_pw(pw):
    pw = str(pw or "")
    if len(pw) < 6:
        raise AuthError("Нууц үг дор хаяж 6 тэмдэгттэй байна.")
    if len(pw) > 200:
        raise AuthError("Нууц үг хэт урт байна.")
    return pw


# ---------- tokens ----------
def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---------- admin sessions ----------
# Every owner/admin token carries the admin epoch (collection `meta`, _id "admin_epoch"). The owner
# can end every admin session at once (revoke_admin_sessions): the epoch goes up and older admin
# tokens stop working on every server at once: the epoch is read from MongoDB for every admin
# request (no copy in memory), and if it cannot be read the request is refused (503).
def admin_epoch(fresh=True):
    d = users().database["meta"].find_one({"_id": "admin_epoch"})
    return int((d or {}).get("n", 0))


def revoke_admin_sessions():
    """End every owner/admin login (they log in again). Returns the new epoch."""
    users().database["meta"].update_one({"_id": "admin_epoch"}, {"$inc": {"n": 1}}, upsert=True)
    return admin_epoch()


def role(doc):
    if not doc:
        return None
    return "owner" if doc.get("_id") == ADMIN_ID else "admin" if doc.get("admin") else "user"


def make_token(doc):
    data = {"u": doc["_id"], "v": doc.get("tv", 0), "e": int(time.time()) + TOKEN_DAYS * 86400}
    if doc.get("admin"):
        data.update(e=int(time.time()) + ADMIN_TOKEN_HOURS * 3600, ae=admin_epoch())
    body = _b64(json.dumps(data, separators=(",", ":")).encode())
    return body + "." + _b64(hmac.new(secret(), body.encode(), hashlib.sha256).digest()[:18])


def _read_token(token):
    try:
        body, sig = str(token).split(".")
        if not hmac.compare_digest(_unb64(sig), hmac.new(secret(), body.encode(), hashlib.sha256).digest()[:18]):
            return None
        data = json.loads(_unb64(body))
        if data["e"] < time.time():
            return None
        return data
    except (ValueError, KeyError, TypeError):
        return None


# ---------- the site owner ----------
ADMIN_ID = "admin"


def admin_ver():
    """The owner token's version: changes when ADMIN_KEY changes, so old owner logins stop working.
    Keyed with the token secret: a token's body is readable (base64), and a plain hash of the key
    there would let anyone holding an owner token guess a weak ADMIN_KEY offline."""
    return "h" + hmac.new(secret(), b"admin-ver|" + licensing.admin_key().encode(), hashlib.sha256).hexdigest()[:24]


def admin_doc():
    return {"_id": ADMIN_ID, "email": "admin", "phone": None, "tv": admin_ver(), "admin": True, "email_verified": True,
            "plan": "premium", "plan_expires": "2099-12-31"}


def is_admin_login(name):
    return str(name or "").strip().lower() == ADMIN_ID


def admin_login(password):
    key = licensing.admin_key()
    if not licensing.admin_key_ok():
        print(f"auth: owner login refused: ADMIN_KEY is shorter than {licensing.MIN_ADMIN_KEY} characters")
        raise AuthError(f"Render дээр ADMIN_KEY ({licensing.MIN_ADMIN_KEY}+ тэмдэгт) тохируулна уу.", 503)
    if not hmac.compare_digest(str(password or "").encode(), key.encode()):
        raise AuthError("Имэйл/утас эсвэл нууц үг буруу байна.", 401)
    return admin_doc()


# ---------- users ----------
def _get(uid, fresh=True):
    """The account as MongoDB has it now. No copy is kept in memory: a deleted account, a new
    password or removed rights take effect on every server at once (several Render instances
    share nothing but the database). If MongoDB cannot be read this raises, and the request is
    refused (503), never answered from an old copy."""
    return users().find_one({"_id": uid})


def user_from_token(token):
    if not token or not configured():
        return None
    data = _read_token(token)
    if not data:
        return None
    if data["u"] == ADMIN_ID:
        doc = admin_doc() if licensing.admin_key_ok() and hmac.compare_digest(str(data["v"]), admin_ver()) else None
    else:
        doc = _get(data["u"])
        if not doc or doc.get("tv", 0) != data["v"]:
            return None
    if doc and doc.get("admin") and not _admin_token_ok(data):
        return None                                   # log in again: a fresh 12-hour admin login
    return doc


def _admin_token_ok(data):
    """An owner/admin token: at most ADMIN_TOKEN_HOURS long (older 60-day ones are refused) and
    of the current admin epoch."""
    if data["e"] - time.time() > ADMIN_TOKEN_HOURS * 3600 + 300:
        return False
    return "ae" in data and data["ae"] == admin_epoch()


def plan_info(doc):
    """Same shape as licensing.verify(): the active plan of a user, or None."""
    if not doc:
        return None
    plan, exp = doc.get("plan"), doc.get("plan_expires")
    if doc.get("admin"):                              # admins see everything, whatever plan they bought
        plan, exp = "premium", "2099-12-31"
    if plan not in licensing.PLANS or not exp:
        return None
    try:
        expires = date.fromisoformat(exp)
    except ValueError:
        return None
    if expires < licensing.today():
        return None
    info = licensing.PLANS[plan]
    return {"plan": plan, "name": info["name"], "share": info["share"], "share_pct": round(info["share"] * 100),
            "expires": expires.isoformat(), "days_left": (expires - licensing.today()).days}


def live_plan(doc):
    """The plan that unlocks signals right now. While public log-in or billing is paused
    (lockdown.py) only admins have one; the stored plan is not touched and counts again when
    both are back on."""
    import lockdown
    if doc and not doc.get("admin") and not lockdown.users_open():
        return None
    return plan_info(doc)


def public(doc):
    """What the browser may see about a user."""
    return {"email": doc.get("email"), "phone": doc.get("phone"), "plan": plan_info(doc), "admin": bool(doc.get("admin")),
            "email_verified": bool(doc.get("email_verified")), "role": role(doc)}


def find(login):
    kind, value = parse_login(login)
    return users().find_one({kind: value})


def register(login, password):
    kind, value = parse_login(login)
    pw = check_new_pw(password)
    if users().find_one({kind: value}):
        raise AuthError("Энэ " + ("имэйлээр" if kind == "email" else "дугаараар") + " бүртгэл аль хэдийн байна. Нэвтэрнэ үү.", 409)
    doc = {"_id": secrets.token_hex(12), kind: value, "pw": hash_pw(pw), "tv": 0,
           "plan": None, "plan_expires": None, "created": licensing.today().isoformat()}
    try:
        users().insert_one(doc)
    except Exception as exc:                              # two sign-ups at once: unique index
        if "duplicate key" in str(exc).lower() or exc.__class__.__name__ == "DuplicateKeyError":
            raise AuthError("Энэ бүртгэл аль хэдийн байна. Нэвтэрнэ үү.", 409)
        raise
    return doc


def login(login_name, password):
    if is_admin_login(login_name):
        return admin_login(password)
    doc = find(login_name)
    if not doc or not check_pw(str(password or ""), doc.get("pw", "")):
        raise AuthError("Имэйл/утас эсвэл нууц үг буруу байна.", 401)
    return doc


def change_password(doc, old, new):
    if doc.get("_id") == ADMIN_ID:
        raise AuthError("Админы нууц үг нь Render дээрх ADMIN_KEY. Тэндээс солино.", 400)
    if not check_pw(str(old or ""), doc.get("pw", "")):
        raise AuthError("Одоогийн нууц үг буруу байна.", 401)
    return set_password(doc, new)


def set_password(doc, new):
    pw = check_new_pw(new)
    tv = doc.get("tv", 0) + 1
    # the browsers subscribed before the change (maybe someone else's) stop getting signals; the
    # user turns notifications on again after logging in (push.py). First, so a failure here
    # leaves the old password in place rather than the old subscriptions running.
    users().database["push"].update_many({"uid": doc["_id"]}, {"$set": {"revoked": True}})
    users().update_one({"_id": doc["_id"]}, {"$set": {"pw": hash_pw(pw), "tv": tv}})
    return {**doc, "tv": tv}


# ---------- one-time codes (password reset, e-mail verification) ----------
# Stored as HMAC-SHA256 keyed with the token secret ("h1:" + hex), bound to the purpose, the
# account and its address: a copy of the database alone does not give the 6-digit code away.
# Older plain SHA-256 codes (before "h1:") are refused; the person asks for a new one.
# Per account (both purposes together, whatever the IP): at most CODE_SENDS codes and
# CODE_FAILS wrong codes per CODE_WINDOW seconds. A new code does not reset the wrong count;
# the window ends by itself, so someone else asking for codes locks the owner out for at most
# CODE_WINDOW seconds.
CODE_WINDOW = 3600
CODE_SENDS = 5
CODE_FAILS = 5
CODE_LOCKED = "Энэ бүртгэлд хэт олон оролдлого хийгдлээ. 1 цагийн дараа дахин оролдоно уу."


def _code_key():
    s = secret()
    if len(s) < 16:                                   # never a guessable fallback key
        print("auth: one-time codes refused: AUTH_SECRET / LICENSE_SECRET (16+ chars) is not set")
        raise AuthError("Сервер тохиргоо дутуу байна. Админтай холбогдоно уу.", 503)
    return hmac.new(s, b"one-time-code-v1", hashlib.sha256).digest()


def _code_hash(purpose, doc, code):
    msg = f"{purpose}|{doc['_id']}|{doc.get('email')}|{code}".encode()
    return "h1:" + hmac.new(_code_key(), msg, hashlib.sha256).hexdigest()


def _code_take(uid, field, cap):
    """Count one code sent / one code tried for this account (before it is checked, so parallel
    tries cannot pass the cap). False when the cap of the current window is reached."""
    now = int(time.time())
    users().update_one({"_id": uid, "$or": [{"code_win": {"$exists": False}}, {"code_win": {"$lt": now - CODE_WINDOW}}]},
                       {"$set": {"code_win": now, "code_sends": 0, "code_fails": 0}})
    return users().find_one_and_update({"_id": uid, field: {"$lt": cap}}, {"$inc": {field: 1}},
                                       return_document=True) is not None


def _code_check(purpose, doc, code, stored):
    """Check a code typed for `doc` against the stored hash (None: no code waiting)."""
    if not str(stored or "").startswith("h1:"):
        raise AuthError("Код хүчингүй болсон байна. Шинэ код авна уу.", 410)
    _code_key()                                       # no key: refuse before counting a try
    if not _code_take(doc["_id"], "code_fails", CODE_FAILS):
        raise AuthError(CODE_LOCKED, 429)
    if not hmac.compare_digest(_code_hash(purpose, doc, str(code or "").strip()), stored):
        raise AuthError("Код буруу эсвэл хугацаа нь дууссан байна.", 400)
    users().update_one({"_id": doc["_id"]}, {"$set": {"code_fails": 0}})   # the owner proved it


def _code_new(purpose, doc):
    """A new 6-digit code for doc, or AuthError (cap reached / no key). Returns (code, hash)."""
    _code_key()
    if not _code_take(doc["_id"], "code_sends", CODE_SENDS):
        raise AuthError(CODE_LOCKED, 429)
    code = f"{secrets.randbelow(10 ** 6):06d}"
    return code, _code_hash(purpose, doc, code)


# ---------- forgotten password ----------
RESET_MINUTES = 15


def reset_request(login_name):
    """E-mail a 6-digit code to the account (only e-mail accounts; phone accounts ask the admin).
    Returns "email" when a code went out or the address is unknown (do not tell which), "phone"
    for a phone login."""
    import mail
    kind, value = parse_login(login_name)
    if kind == "phone":
        return "phone"
    if not mail.configured():
        raise AuthError("Имэйлээр сэргээх хараахан тохируулагдаагүй байна. Админтай холбогдоно уу.", 503)
    doc = users().find_one({"email": value})
    if not doc:
        return "email"
    now = int(time.time())
    if now - int(doc.get("reset_sent", 0)) < 60:
        raise AuthError("Код саяхан илгээгдсэн. 1 минутын дараа дахин оролдоно уу.", 429)
    code, hashed = _code_new("reset", doc)
    users().update_one({"_id": doc["_id"]}, {"$set": {
        "reset_hash": hashed, "reset_until": now + RESET_MINUTES * 60, "reset_sent": now}})
    mail.send(value, f"Нууц үг сэргээх код: {code}",
              f"Сайн байна уу,\n\nForex AI Analyzer дээрх нууц үгээ сэргээх код: {code}\n\n"
              f"Код {RESET_MINUTES} минут хүчинтэй. Та хүсэлт гаргаагүй бол энэ имэйлийг үл тоомсорлоно уу.\n")
    return "email"


def reset_confirm(login_name, code, new_password):
    kind, value = parse_login(login_name)
    doc = users().find_one({kind: value}) if kind == "email" else None
    bad = AuthError("Код буруу эсвэл хугацаа нь дууссан байна.", 400)
    if not doc or not doc.get("reset_hash") or int(doc.get("reset_until", 0)) < time.time():
        raise bad
    check_new_pw(new_password)                        # a too-short new password does not use up a try
    _code_check("reset", doc, code, doc["reset_hash"])
    doc = set_password(doc, new_password)
    # the code reached this mailbox: its owner now holds the account (also takes back an account
    # someone else registered with this address), so the address counts as verified
    users().update_one({"_id": doc["_id"]}, {"$set": {"reset_hash": None, "reset_until": 0, "email_verified": True}})
    return {**doc, "email_verified": True}


# ---------- e-mail verification ----------
# Sign-up does not prove that an address belongs to the person (and stays that way, so nobody is
# held up). Verification proves it with a code sent to the address; it is required before an
# account can be made an admin (admin_set_admin), and shown to the owner next to every account.
VERIFY_MINUTES = 15


def verify_request(doc):
    """E-mail a 6-digit code to the logged-in account's address. "sent", or "verified" if it already is."""
    import mail
    if not doc or doc.get("_id") == ADMIN_ID:
        raise AuthError("Энэ бүртгэлд имэйл баталгаажуулалт хэрэггүй.")
    doc = users().find_one({"_id": doc["_id"]}) or doc
    if not doc.get("email"):
        raise AuthError("Утсаар бүртгүүлсэн бүртгэлийг имэйлээр баталгаажуулах боломжгүй.")
    if doc.get("email_verified"):
        return "verified"
    if not mail.configured():
        raise AuthError("Имэйл илгээх тохиргоо хараахан хийгдээгүй байна. Админтай холбогдоно уу.", 503)
    now = int(time.time())
    if now - int(doc.get("verify_sent", 0)) < 60:
        raise AuthError("Код саяхан илгээгдсэн. 1 минутын дараа дахин оролдоно уу.", 429)
    code, hashed = _code_new("verify", doc)
    users().update_one({"_id": doc["_id"]}, {"$set": {
        "verify_hash": hashed, "verify_until": now + VERIFY_MINUTES * 60, "verify_sent": now}})
    mail.send(doc["email"], f"Имэйл баталгаажуулах код: {code}",
              f"Сайн байна уу,\n\nForex AI Analyzer дээрх имэйлээ баталгаажуулах код: {code}\n\n"
              f"Код {VERIFY_MINUTES} минут хүчинтэй. Та хүсэлт гаргаагүй бол энэ имэйлийг үл тоомсорлоно уу.\n")
    return "sent"


def verify_confirm(doc, code):
    """Check the code; the account's address becomes verified. Returns the updated account."""
    if not doc or doc.get("_id") == ADMIN_ID:
        raise AuthError("Энэ бүртгэлд имэйл баталгаажуулалт хэрэггүй.")
    doc = users().find_one({"_id": doc["_id"]})
    if not doc:
        raise AuthError("Дахин нэвтэрнэ үү.", 401)
    if doc.get("email_verified"):
        return doc
    bad = AuthError("Код буруу эсвэл хугацаа нь дууссан байна.", 400)
    if not doc.get("email") or not doc.get("verify_hash") or int(doc.get("verify_until", 0)) < time.time():
        raise bad
    _code_check("verify", doc, code, doc["verify_hash"])
    upd = {"email_verified": True, "email_verified_at": licensing.today().isoformat(), "verify_hash": None, "verify_until": 0}
    users().update_one({"_id": doc["_id"]}, {"$set": upd})
    return {**doc, **upd}


# ---------- admin ----------
def admin_list(q="", limit=30):
    q = str(q or "").strip().lower()
    if q:
        rx = {"$regex": re.escape(re.sub(r"[\s\-+]", "", q) if "@" not in q else q)}
        cur = users().find({"$or": [{"email": rx}, {"phone": rx}]})
    else:
        cur = users().find({})
    out = []
    for d in cur.sort("created", -1).limit(limit):
        out.append({"email": d.get("email"), "phone": d.get("phone"), "created": d.get("created"),
                    "plan": plan_info(d), "admin": bool(d.get("admin")), "email_verified": bool(d.get("email_verified"))})
    return out


def admin_set_admin(login_name, on):
    """Make an account an admin of the site (or not): with its own e-mail and password it then sees
    the Admin tab, manages users and gets every signal, from any device."""
    doc = find(login_name)
    if not doc:
        raise AuthError("Хэрэглэгч олдсонгүй.", 404)
    if on and not doc.get("email"):
        raise AuthError("Утсаар бүртгүүлсэн бүртгэлийг админ болгох боломжгүй. Имэйлтэй бүртгэл ашиглана уу.", 409)
    if on and not doc.get("email_verified"):
        # whoever signed up first with an address holds that account: only its proven owner may be admin
        raise AuthError("Энэ бүртгэлийн имэйл баталгаажаагүй байна. Хэрэглэгч эхлээд нэвтэрч имэйлээ "
                        "баталгаажуулсны дараа админ болгоно уу.", 409)
    # a new token version: every login of this account ends on every device (admin rights given:
    # log in again for a 12-hour admin login; taken away: the old admin login stops at once)
    tv = doc.get("tv", 0) + 1
    users().update_one({"_id": doc["_id"]}, {"$set": {"admin": bool(on), "tv": tv}})
    doc.update(admin=bool(on), tv=tv)
    return doc


def admin_delete(login_name):
    doc = find(login_name)
    if not doc:
        raise AuthError("Хэрэглэгч олдсонгүй.", 404)
    users().delete_one({"_id": doc["_id"]})
    users().database["push"].delete_many({"uid": doc["_id"]})
    return doc


def admin_set_plan(login_name, plan, days):
    """days > 0: give `plan` for that many days (added to the current period if it is the same
    plan and still running); days == 0: remove the plan."""
    doc = find(login_name)
    if not doc:
        raise AuthError("Ийм имэйл/утастай хэрэглэгч олдсонгүй. Эхлээд сайт дээр бүртгүүлэх хэрэгтэй.", 404)
    days = int(days)
    if days == 0:
        users().update_one({"_id": doc["_id"]}, {"$set": {"plan": None, "plan_expires": None}})
        return {**doc, "plan": None, "plan_expires": None}
    if plan not in licensing.PLANS:
        raise AuthError("Багц буруу.")
    if not 1 <= days <= 3660:
        raise AuthError("Хоног 1–3660 байна.")
    cur = plan_info(doc)
    start = date.fromisoformat(cur["expires"]) if cur and cur["plan"] == plan else licensing.today()
    expires = (start + timedelta(days=days)).isoformat()
    users().update_one({"_id": doc["_id"]}, {"$set": {"plan": plan, "plan_expires": expires}})
    return {**doc, "plan": plan, "plan_expires": expires}
