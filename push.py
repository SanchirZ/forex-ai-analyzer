"""
Web push notifications for new signals (the browser's own notifications: phone lock
screen, desktop), for logged-in users with an active plan.

- Keys: the VAPID key pair is made on first use and kept in MongoDB (collection `meta`),
  so nothing has to be set up by hand.
- Subscriptions: collection `push`, one document per browser:
    _id   sha256 of the push endpoint
    uid   user id (accounts)
    sub   the browser's PushSubscription JSON
    syms  ["xau", "btc", "eur"]  markets wanted
    tfs   ["5m", "15m", "1h", "4h"]  timeframes wanted
    tv    the account's token version when it subscribed (older subscriptions have none)
    revoked  true once the account's password changed after it subscribed
  A subscription gets nothing when it is revoked or its tv is not the account's current one, so
  the browsers of whoever held the account before a password change or reset stop getting
  signals. Nothing is deleted: the user turns notifications on again (subscribe) after logging in.
- Checker: every CHECK_EVERY seconds (a background thread while the server is awake, and
  /cron/push for an outside timer that also keeps a free Render server awake) the signals
  of every watched chart are computed as the website does; a signal newer than the last
  one sent for that chart goes to each subscriber whose plan shows it (engine.visible).
  A lock document in MongoDB stops two servers from sending the same signal twice.
"""
import base64
import hashlib
import json
import os
import secrets
import threading
import time

import requests

import accounts
import engine

MARKETS = [(s, tf) for s in ("xau", "btc", "eur") for tf in ("5m", "15m", "1h")]   # no 4H signals (day trading)
CHECK_EVERY = 60
SITE = "https://sanchirz.github.io/forex-ai-analyzer/"
NAMES = {"xau": "XAUUSD", "btc": "BTCUSD", "eur": "EURUSD"}


# ---------------------------------------------------------------- Telegram from the server
# Dec 5 2026: GitHub runs the alerts job only every few hours, too late for 20-60 minute trades.
# When TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set on the server, this checker sends every
# new signal (as Premium sees it) to that chat within a minute of the candle close, and the
# GitHub job stops sending (it sees "telegram": true on /health) and only keeps the journal.
def telegram_on():
    return bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


def telegram(sym, e):
    if not telegram_on():
        return False
    f = lambda v: f"{v:,.2f}"                          # noqa: E731
    kind = e.get("kind", "trend")
    risk = abs(e["entry"] - e["sl"])
    part = "1/3" if abs(engine.PART - 1 / 3) < 1e-6 else f"{engine.PART:.0%}"
    lines = [f"{'🟢' if e['dir'] > 0 else '🔴'} <b>{NAMES[sym]} {engine.source_label(e['tf'], kind)} {e['side']}</b>"
             + {"vp": " · Volume profile", "vlb": " · Volume breakout", "lit": " · LIT (liquidity sweep)", "pb": " · Pullback (богино арилжаа)",
                "fast": " · ⚡ Идэвхтэй"}.get(kind, ""),
             f"Entry: <b>{f(e['entry'])}</b> (зах зээлийн үнээр шууд)",
             f"Stop loss: {f(e['sl'])}  ({f(risk)}$)"]
    if e.get("exit_mode") == "fixed":
        lines += [f"TP: {f(e['tps'][2])}  ({abs(e['tps'][2] - e['entry']) / (risk or 1):.1f}R) → бүгдийг хаа",
                  "Хаагдаагүй бол УБ-ын 07:55-д (UTC өдрийн төгсгөл) хаа"]
    else:
        lines += [f"TP1: {f(e['tps'][0])}  ({engine.TP1_R:g}R) → {part}-ийг хааж, SL-ээ {f(e['entry'])} (entry) рүү зөө",
                  f"TP2: {f(e['tps'][2])}  ({engine.TP2_R:g}R) → үлдсэнийг хаа"]
    h = engine.HISTORY.get((sym, e["tf"], kind))
    if h:
        dur = f"{round(h['hours'] * 60)} минут" if h["hours"] < 1 else f"{h['hours']:g} цаг"
        mid = f"{h['time']} нь өдрийн төгсгөлд" if h.get("exit") == "fixed" else f"{h['be']} нь TP1→entry"
        lines.append(f"Түүхэнд 100-аас {h['sl']} нь SL, {mid}, {h['tp2']} нь TP · дунджаар {h['avg']:+.2f}R · ихэвчлэн {dur}")
        if h.get("fast"):
            lines.append("⚠️ ⚡ сигнал шалгалтад тэнцээгүй: туршилтад " + ("алдагдалтай" if h["avg"] < 0 else "тэгтэй ойролцоо") + " гарсан. Эрсдэлээ бага байлга.")
    lines += [f"\nЛотоо сайтын тооцоолуураар:\n{SITE}", "<i>Сигнал баталгаа биш. Stop loss-оо заавал тавина.</i>"]
    try:
        r = requests.post(f"https://api.telegram.org/bot{os.getenv('TELEGRAM_BOT_TOKEN')}/sendMessage",
                          json={"chat_id": os.getenv("TELEGRAM_CHAT_ID"), "text": "\n".join(lines),
                                "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=20)
        if not r.ok:
            print("push: Telegram error", r.status_code, r.text[:200])
        return r.ok
    except requests.RequestException as exc:
        print("push: Telegram error", type(exc).__name__)
        return False
NAMES = {"xau": "XAUUSD", "btc": "BTCUSD", "eur": "EURUSD"}
DP = {"xau": 2, "btc": 2, "eur": 5}
SITE = "https://sanchirz.github.io/forex-ai-analyzer/"
HISTORY_FROM = 1796140800        # 2026-12-02 00:00 Ulaanbaatar: signals are recorded from this day on

_keys = None
_keys_lock = threading.Lock()


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def db(name):
    return accounts.users().database[name]


def keys():
    """(public key for the browser, private key for pywebpush), made once and stored."""
    global _keys
    if _keys:
        return _keys
    with _keys_lock:
        if _keys:
            return _keys
        meta = db("meta")
        doc = meta.find_one({"_id": "vapid"})
        if not doc:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            k = ec.generate_private_key(ec.SECP256R1())
            priv = _b64(k.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
            pub = _b64(k.public_key().public_bytes(serialization.Encoding.X962,
                                                   serialization.PublicFormat.UncompressedPoint))
            try:
                meta.insert_one({"_id": "vapid", "public": pub, "private": priv,
                                 "cron": secrets.token_urlsafe(18)})
            except Exception:                 # another server made them first
                pass
            doc = meta.find_one({"_id": "vapid"})
        _keys = (doc["public"], doc["private"])
        return _keys


def cron_key():
    keys()
    return db("meta").find_one({"_id": "vapid"}).get("cron", "")


def sub_id(sub):
    return hashlib.sha256(str(sub.get("endpoint", "")).encode()).hexdigest()[:32]


def clean_prefs(syms, tfs):
    syms = [s for s in (syms or []) if s in NAMES] or list(NAMES)
    tfs = [t for t in (tfs or []) if t in ("5m", "15m", "1h", "4h")] or ["5m", "15m", "1h", "4h"]
    return syms, tfs


def subscribe(user, sub, syms=None, tfs=None):
    if not isinstance(sub, dict) or not str(sub.get("endpoint", "")).startswith("https://") \
            or not isinstance(sub.get("keys"), dict):
        raise accounts.AuthError("Мэдэгдлийн бүртгэл буруу байна.")
    syms, tfs = clean_prefs(syms, tfs)
    db("push").update_one({"_id": sub_id(sub)},
                          {"$set": {"uid": user["_id"], "sub": sub, "syms": syms, "tfs": tfs, "tv": user.get("tv", 0),
                                    "revoked": False, "updated": int(time.time())}}, upsert=True)
    return {"syms": syms, "tfs": tfs}


def unsubscribe(sub):
    db("push").delete_one({"_id": sub_id(sub or {})})


def prefs(sub):
    d = db("push").find_one({"_id": sub_id(sub or {})})
    if not d or d.get("revoked"):                     # revoked: the page offers to turn it on again
        return {"on": False}
    return {"on": True, "syms": d["syms"], "tfs": d["tfs"]}


def _owner(uid):
    return accounts.admin_doc() if uid == accounts.ADMIN_ID else accounts._get(uid, fresh=True)


def _active(d, user):
    """May this subscription get messages for `user` (the account's current document)?"""
    if not user or d.get("revoked"):
        return False
    return "tv" not in d or d["tv"] == user.get("tv", 0)


def count():
    return db("push").count_documents({})


# ---------------------------------------------------------------- sending
def fmt(sym, v):
    return f"{v:,.{DP.get(sym, 2)}f}"


def message(sym, e):
    tps = e.get("tps") or []
    tf = e["tf"].upper() if e["tf"] in ("1h", "4h") else e["tf"]
    title = f"{'🟢 BUY' if e['dir'] > 0 else '🔴 SELL'} {NAMES[sym]} · {tf}"
    body = f"Entry {fmt(sym, e['entry'])} · SL {fmt(sym, e['sl'])}"
    if tps:
        body += f" · TP1 {fmt(sym, tps[0])}"
    if len(tps) > 1:
        body += f" · TP2 {fmt(sym, tps[-1])}"
    kind = e.get("kind", "trend")
    if kind == "vp":
        body += " · Volume profile"
    elif kind == "lit":
        body += " · LIT"
    elif kind == "pb":
        body += " · Pullback (богино арилжаа)"
    elif kind == "vlb":
        body += " · Volume breakout"
    elif kind == "fast":
        body += " · ⚡ Идэвхтэй (шалгалтад тэнцээгүй)"
    return {"title": title, "body": body, "tag": f"{sym}-{e['tf']}-{e['t']}" + ("" if kind == "trend" else f"-{kind}"),
            "url": f"{SITE}?sym={sym}&tf={e['tf']}"}


def send(sub, payload):
    """True if delivered; False if the browser dropped the subscription (remove it)."""
    from pywebpush import webpush, WebPushException
    _, priv = keys()
    try:
        webpush(subscription_info=sub, data=json.dumps(payload, ensure_ascii=False),
                vapid_private_key=priv, vapid_claims={"sub": "mailto:admin@forex-ai-analyzer.app"}, ttl=1800)
        return True
    except WebPushException as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code in (404, 410):
            return False
        print(f"push: send failed {code}: {exc}")
        return True


def broadcast(payload, min_share=1.0):
    """Send one message to every subscriber whose plan share is at least min_share (Premium = 1.0)."""
    users, n = {}, 0
    for d in list(db("push").find({})):
        if d["uid"] not in users:
            users[d["uid"]] = _owner(d["uid"])
        plan = accounts.live_plan(users[d["uid"]]) if _active(d, users[d["uid"]]) else None
        if not plan or plan["share"] < min_share:
            continue
        if not send(d["sub"], payload):
            db("push").delete_one({"_id": d["_id"]})
        else:
            n += 1
    return n


def test(user):
    subs = [d for d in db("push").find({"uid": user["_id"]}) if _active(d, user)]
    for d in subs:
        if not send(d["sub"], {"title": "🔔 Мэдэгдэл ажиллаж байна", "body": "Шинэ сигнал гарахад энд ирнэ.",
                               "tag": "test", "url": SITE}):
            db("push").delete_one({"_id": d["_id"]})
    return len(subs)


def _lock(now):
    """Only one checker per CHECK_EVERY across all servers."""
    meta = db("meta")
    meta.update_one({"_id": "push_lock"}, {"$setOnInsert": {"at": 0, "last": {}}}, upsert=True)
    doc = meta.find_one_and_update({"_id": "push_lock", "at": {"$lt": now - CHECK_EVERY + 5}},
                                   {"$set": {"at": now}})
    return doc


def check(signals_for, now=None):
    """signals_for(symbol, tf) -> engine.compute() result with share 1. Returns signals sent."""
    now = now or time.time()
    lock = _lock(now)
    if lock is None:
        return 0
    last = dict(lock.get("last") or {})
    first_run = not last
    subs = list(db("push").find({}))
    users = {}
    sent = 0
    for sym, tf in MARKETS:
        key = f"{sym}_{tf}"
        try:
            res = signals_for(sym, tf)
        except Exception as exc:
            print(f"push: {sym} {tf} skipped: {type(exc).__name__}: {exc}")
            continue
        own = [e for e in res.get("events", []) if e.get("tf") == tf and e.get("kind") in ("trend", "vp", "vlb", "lit", "pb", "fast")]
        record(sym, tf, own)
        newest = max([e["t"] for e in own], default=last.get(key, 0))
        fresh = [e for e in own if e["t"] > last.get(key, 0)
                 and e["t"] + engine.TF_SEC[tf] >= now - 2 * engine.TF_SEC[tf] - 600]
        last[key] = max(newest, last.get(key, 0))
        if first_run:
            continue                                   # start from now: no old signals
        for e in fresh:
            payload = message(sym, e)
            telegram(sym, e)
            for d in subs:
                if sym not in d.get("syms", []) or tf not in d.get("tfs", []):
                    continue
                if d["uid"] not in users:
                    users[d["uid"]] = _owner(d["uid"])
                plan = accounts.live_plan(users[d["uid"]]) if _active(d, users[d["uid"]]) else None
                if not plan or not engine.visible(sym, tf, e.get("kind", "trend"), e["t"], plan["share"]):
                    continue
                if not send(d["sub"], payload):
                    db("push").delete_one({"_id": d["_id"]})
                    d["syms"] = []
            sent += 1
            print(f"push: {payload['title']} -> subscribers")
    db("meta").update_one({"_id": "push_lock"}, {"$set": {"last": last}})
    return sent


# ---------------------------------------------------------------- history
def record(sym, tf, events):
    """Keep every signal from HISTORY_FROM on (collection `signals`), and follow its result
    while it is still on the chart window; a closed result is not changed again."""
    coll = db("signals")
    for e in events:
        if e["t"] < HISTORY_FROM:
            continue
        kind = e.get("kind", "trend")
        _id = f"{sym}_{tf}_{e['t']}"
        old = coll.find_one({"_id": _id})
        if kind != "trend" and not (old and old.get("kind") == kind):   # VP/LIT can share a candle with trend
            _id += f"_{kind}"
            old = coll.find_one({"_id": _id})
        if old and old.get("result") not in (None, "open"):
            continue
        doc = {"sym": sym, "tf": tf, "t": int(e["t"]), "kind": kind, "dir": e["dir"],
               "side": e.get("side") or ("BUY" if e["dir"] > 0 else "SELL"), "entry": e["entry"], "sl": e["sl"],
               "tps": e.get("tps") or [], "result": e.get("result") or "open", "r": e.get("r"),
               "exit_t": e.get("exit_t"), "seen": old.get("seen") if old else int(time.time())}
        coll.update_one({"_id": _id}, {"$set": doc}, upsert=True)


def history(share, since=None, limit=500):
    """Recorded signals a plan with `share` sees, newest first."""
    q = {"t": {"$gte": int(since or HISTORY_FROM)}}
    rows = []
    for d in db("signals").find(q).sort("t", -1).limit(limit * 2):
        if engine.visible(d["sym"], d["tf"], d.get("kind", "trend"), d["t"], share):
            d.pop("_id", None)
            rows.append(d)
    return rows[:limit]


def open_trades(limit=200):
    """Premium trades still open (result "open"), newest first: entry, stop and targets.
    For the owner's /admin/trades only. They live in MongoDB alone, never in a public file
    (the public journal on the `data` branch holds closed signals only)."""
    rows = []
    for d in db("signals").find({"result": "open"}).sort("t", -1).limit(max(1, min(int(limit), 500))):
        row = {k: d.get(k) for k in ("sym", "tf", "t", "kind", "side", "entry", "sl", "tps", "seen")}
        # a kind that is no longer live (e.g. fast after engine.LIVE_FAST=False) is not followed
        # any more, so its "open" is only the last state seen, not a live trade
        row["tracked"] = engine.source_ok(d.get("sym"), d.get("tf"), d.get("kind", "trend"))
        rows.append(row)
    return rows


def start(signals_for):
    """Background checker while the server is awake (needs MongoDB)."""
    if not accounts.configured():
        return

    def loop():
        time.sleep(20)
        while True:
            try:
                check(signals_for)
            except Exception as exc:
                print(f"push: check failed: {type(exc).__name__}: {exc}")
            time.sleep(CHECK_EVERY)

    threading.Thread(target=loop, name="push-checker", daemon=True).start()
