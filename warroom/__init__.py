"""
AI War Room: admin research with seven specialist roles on XAUUSD. Decisions are private
by default; scheduled publishing is a separate explicit opt-in.

  meeting = verified snapshot -> Chart, Liquidity, Strategy, Backtest (Python, in parallel)
            -> Risk Manager on the proposal -> Signal Auditor (its own checks) -> challenges
            -> Chief decision (Python rules) -> one AI call for commentary (may only turn a
            BUY/SELL into WAIT) -> stored; only opt-in scheduled BUY/SELL goes to Premium users by push.

Persistence (MongoDB): wr_meetings, wr_decisions, wr_experiments, wr_meta (usage, schedule, locks).
Execution: a queue in wr_meetings (status queued -> running -> done/error), taken atomically by one
worker thread; meetings never run twice at once. Scheduled publishing is off unless
WARROOM_AUTO_PUBLISH=1 (WARROOM_TIMES, Ulaanbaatar time, default 15:30 and 21:30,
gold market open only); admin commands any time
(WARROOM_MAX_COMMANDS a day, default 20).
"""
import os
import secrets
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import accounts
import engine
from . import analysis as A
from . import llm

UB = timezone(timedelta(hours=8))
AGENTS = [
    {"id": "chief", "name": "CHIEF AI", "role": "Багийн ахлагч: даалгавар өгч, маргааныг шийдэж, эцсийн шийдвэр гаргана"},
    {"id": "chart", "name": "CHART ANALYST", "role": "5M–4H чиг хандлага, бүтэц, дэмжлэг/эсэргүүцэл"},
    {"id": "liquidity", "name": "LIQUIDITY ANALYST", "role": "Liquidity sweep, BOS, CHoCH, order block, FVG"},
    {"id": "strategy", "name": "STRATEGY RESEARCHER", "role": "Батлагдсан стратегийн шинэ сигнал, стратегийн харьцуулалт"},
    {"id": "backtest", "name": "BACKTEST SPECIALIST", "role": "Бодит сигналуудын статистик (win rate, PF, expectancy, DD)"},
    {"id": "risk", "name": "RISK MANAGER", "role": "Entry, SL, TP, R:R, лот, мэдээ, хоцрол"},
    {"id": "auditor", "name": "SIGNAL AUDITOR", "role": "Бие даасан шалгалт; сул сигналыг татгалзана"},
]
_deps = {}
_pool = ThreadPoolExecutor(max_workers=4)
_worker_lock = threading.Lock()
_worker = {"thread": None}


def configure(**deps):
    """market_signals, get_price, get_news, push_send (payload, min_share) from main."""
    _deps.update(deps)


def db(name):
    return accounts.users().database[name]


def now_ub():
    return datetime.now(UB)


def today_key():
    return now_ub().strftime("%Y-%m-%d")


def usage_today():
    d = db("wr_meta").find_one({"_id": "usage_" + today_key()}) or {}
    return {"calls": d.get("calls", 0), "in_tokens": d.get("in_tokens", 0), "out_tokens": d.get("out_tokens", 0),
            "commands": d.get("commands", 0), "meetings": d.get("meetings", 0)}


def _save_usage(u):
    db("wr_meta").update_one({"_id": "usage_" + today_key()}, {"$set": u}, upsert=True)


def max_commands():
    try:
        return int(os.getenv("WARROOM_MAX_COMMANDS", "20"))
    except ValueError:
        return 20


def auto_publish_enabled():
    """Research-only by default. Enable legacy scheduled publishing explicitly."""
    return os.getenv("WARROOM_AUTO_PUBLISH", "").strip() == "1"


def schedule_times():
    if not auto_publish_enabled():
        return []
    out = []
    for s in os.getenv("WARROOM_TIMES", "15:30,21:30").split(","):
        try:
            h, m = s.strip().split(":")
            out.append((int(h), int(m)))
        except ValueError:
            pass
    return out or [(15, 30), (21, 30)]


# ------------------------------------------------------------------ queue
def submit(task, kind="command", by="admin"):
    if kind == "command":
        u = usage_today()
        if u["commands"] >= max_commands():
            raise accounts.AuthError(f"Өнөөдрийн командын хязгаар ({max_commands()}) хүрсэн. Маргааш дахин.", 429)
        u["commands"] += 1
        _save_usage(u)
    task = str(task or "").strip()[:500] or "XAUUSD-ийн зах зээлийн шинжилгээ ба арилжааны шийдвэр."
    doc = {"_id": now_ub().strftime("%y%m%d-%H%M%S-") + secrets.token_hex(2), "kind": kind, "task": task, "by": by,
           "status": "queued", "created": int(time.time()), "steps": [], "reports": {}, "timeline": [], "comments": {}}
    db("wr_meetings").insert_one(doc)
    _kick()
    return doc["_id"]


def _kick():
    with _worker_lock:
        t = _worker["thread"]
        if t and t.is_alive():
            return
        t = threading.Thread(target=_work, name="warroom", daemon=True)
        _worker["thread"] = t
        t.start()


def _work():
    while True:
        doc = db("wr_meetings").find_one_and_update({"status": "queued"}, {"$set": {"status": "running", "started": int(time.time())}},
                                                    sort=[("created", 1)])
        if not doc:
            return
        try:
            run_meeting(doc)
        except Exception as exc:
            traceback.print_exc()
            db("wr_meetings").update_one({"_id": doc["_id"]}, {"$set": {"status": "error", "error": f"{type(exc).__name__}: {exc}",
                                                                        "finished": int(time.time())}})


# ------------------------------------------------------------------ one meeting
def _step(mid, agent, status, **kw):
    s = {"agent": agent, "status": status, "at": int(time.time()), **kw}
    db("wr_meetings").update_one({"_id": mid}, {"$push": {"steps": s}})


def _timed(mid, agent, fn, *args):
    _step(mid, agent, "running")
    t0 = time.time()
    try:
        rep = fn(*args)
        ms = int((time.time() - t0) * 1000)
        _step(mid, agent, "done", ms=ms)
        rep["ms"] = ms
        return rep
    except Exception as exc:
        ms = int((time.time() - t0) * 1000)
        _step(mid, agent, "error", ms=ms, error=f"{type(exc).__name__}: {exc}")
        return {"agent": agent, "ok": False, "stance": "error", "error": f"{type(exc).__name__}: {exc}", "findings": [], "data": {}, "ms": ms}


def _kinds_for(task):
    t = task.lower()
    for k in ("pb", "lit", "fast", "trend"):
        if k in t:
            return [k]
    if "sweep" in t or "liquidity" in t:
        return ["lit"]
    return None


def run_meeting(doc):
    mid, task = doc["_id"], doc["task"]
    t_start = time.time()
    col = db("wr_meetings")
    _step(mid, "chief", "running", note="Даалгавар: " + task)
    snap = A.snapshot(_deps["market_signals"], _deps["get_price"], _deps["get_news"])
    col.update_one({"_id": mid}, {"$set": {"snapshot": {"taken": snap["taken"], "price": snap["price"],
                                                       "price_as_of": snap["price_as_of"], "missing": snap["missing"],
                                                       "candles": {tf: {"n": len(p), "last": p[-1]["t"]} for tf, p in snap["candles"].items()},
                                                       "signals": len(snap["signals"])}}})
    if not snap["candles"]:
        col.update_one({"_id": mid}, {"$set": {"status": "done", "finished": int(time.time()),
                                              "decision": {"decision": "WAIT", "reason": f"Зах зээлийн өгөгдөл: {A.NA}."},
                                              "timeline": [{"from": "chief", "to": "all", "type": "decision",
                                                            "text": f"Chief AI: WAIT. Өгөгдөл {A.NA}: шинжилгээ хийх боломжгүй."}]}})
        return
    kinds = _kinds_for(task)
    futs = {"chart": _pool.submit(_timed, mid, "chart", A.chart_analyst, snap),
            "liquidity": _pool.submit(_timed, mid, "liquidity", A.liquidity_analyst, snap),
            "strategy": _pool.submit(_timed, mid, "strategy", A.strategy_researcher, snap),
            "backtest": _pool.submit(_timed, mid, "backtest", A.backtest_specialist, snap, kinds)}
    reports = {k: f.result(timeout=120) for k, f in futs.items()}
    proposal = (reports["strategy"].get("data") or {}).get("proposal")
    reports["risk"] = _timed(mid, "risk", A.risk_manager, snap, proposal)
    reports["auditor"] = _timed(mid, "auditor", A.signal_auditor, snap, proposal)
    col.update_one({"_id": mid}, {"$set": {"reports": reports}})
    verdict = A.chief(reports, proposal)
    timeline = [{"from": "chief", "to": "all", "type": "task", "text": "Chief AI: даалгавар — " + task}]
    for a in ("chart", "liquidity", "strategy", "backtest", "risk", "auditor"):
        r = reports[a]
        if r.get("findings"):
            timeline.append({"from": a, "to": "chief", "type": "report", "text": r["findings"][0] if len(r["findings"]) == 1
                             else f"{len(r['findings'])} дүгнэлт · " + r["findings"][-1]})
    timeline += verdict["timeline"][:-1]
    # AI commentary (free tier), never more permissive than the rules
    u = usage_today()
    ctx = None
    if doc.get("kind") == "command":
        ctx = [{"at": d.get("created"), "decision": d.get("decision"), "reason": d.get("reason")}
               for d in db("wr_decisions").find({}).sort("created", -1).limit(5)]
    _step(mid, "chief", "running", note="AI хэлэлцүүлэг")
    slim = {k: {"stance": v.get("stance"), "findings": v.get("findings"), "data": v.get("data")} for k, v in reports.items()}
    ai, info = llm.discuss(task, slim, {"decision": verdict["decision"], "reason": verdict["reason"], "recent_decisions": ctx}, u)
    _save_usage(u)
    decision, reason = verdict["decision"], verdict["reason"]
    comments, answer = {}, ""
    if ai:
        comments = ai.get("agents") or {}
        c = ai.get("chief") or {}
        for a, cm in comments.items():
            if cm.get("challenge"):
                timeline.append({"from": a, "to": "all", "type": "challenge", "text": f"{a.upper()} (AI): {cm['challenge']}"})
        if decision in ("BUY", "SELL") and c.get("wait_instead"):
            decision, reason = "WAIT", "Chief AI болгоомжилсон: " + (c.get("wait_reason") or "эрсдэл өндөр.")
        answer = c.get("answer") or ""
        if c.get("summary"):
            timeline.append({"from": "chief", "to": "all", "type": "summary", "text": "Chief AI: " + c["summary"]})
    timeline.append({"from": "chief", "to": "all", "type": "decision", "text": f"Chief AI: {decision}. {reason}"})
    final = {"decision": decision, "reason": reason}
    if proposal:
        final.update(tf=proposal["tf"], kind=proposal["kind"], entry=proposal["entry"], sl=proposal["sl"],
                     tp1=proposal["tps"][0], tp2=proposal["tps"][-1], signal_t=proposal["t"], dir=proposal["dir"])
    published = None
    can_publish = doc.get("kind") == "scheduled" and auto_publish_enabled()
    if decision in ("BUY", "SELL") and not can_publish:
        timeline.append({"from": "chief", "to": "all", "type": "note",
                         "text": "Админы судалгаа: шийдвэр хадгалагдсан, хэрэглэгчдэд илгээгээгүй."})
    elif decision in ("BUY", "SELL"):
        published = _publish(mid, final)
        if published is False:
            timeline.append({"from": "chief", "to": "all", "type": "note",
                             "text": "Энэ сигнал өмнөх хурлаар аль хэдийн нийтлэгдсэн: давхар илгээсэнгүй."})
    u["meetings"] = u.get("meetings", 0) + 1
    _save_usage(u)
    _step(mid, "chief", "done", ms=int((time.time() - t_start) * 1000))
    col.update_one({"_id": mid}, {"$set": {"status": "done", "finished": int(time.time()), "timeline": timeline,
                                          "comments": comments, "answer": answer, "ai": info, "decision": final,
                                          "published": bool(published)}})
    if decision == "WAIT" or (decision in ("BUY", "SELL") and not can_publish):
        db("wr_decisions").insert_one({"_id": mid, "created": int(time.time()), **final, "status": "closed",
                                       "meeting": mid, "published": False, "kind_meeting": doc.get("kind")})


def _publish(mid, final):
    """Store the BUY/SELL decision once per engine signal and send it to Premium users."""
    key = f"{final['tf']}_{final['kind']}_{final['signal_t']}"
    if db("wr_decisions").find_one({"signal_key": key, "decision": {"$in": ["BUY", "SELL"]}}):
        return False
    d = {"_id": mid, "meeting": mid, "created": int(time.time()), "signal_key": key, **final, "status": "open",
         "result": "open", "r": None, "published": True, "kind_meeting": "scheduled"}
    db("wr_decisions").insert_one(d)
    send = _deps.get("push_send")
    if send:
        try:
            send({"title": f"{'🟢' if final['dir'] > 0 else '🔴'} AI War Room: {final['decision']} XAUUSD",
                  "body": f"Entry {final['entry']:,.2f} · SL {final['sl']:,.2f} · TP1 {final['tp1']:,.2f} · TP2 {final['tp2']:,.2f}",
                  "tag": "warroom-" + key, "url": "https://sanchirz.github.io/forex-ai-analyzer/?sym=xau&tf=5m"})
        except Exception as exc:
            print("warroom: push failed:", type(exc).__name__, exc)
    return True


# ------------------------------------------------------------------ outcomes and schedule
def resolve_open():
    """Follow open BUY/SELL decisions on 5m candles with the site's own trade rules."""
    open_ = list(db("wr_decisions").find({"status": "open"}))
    if not open_:
        return
    try:
        _, data, _ = _deps["market_signals"]("xau")
    except Exception:
        return
    p = (data or {}).get("5m") or []
    if len(p) < 3:
        return
    for d in open_:
        i = max((k for k, c in enumerate(p) if c["t"] <= d["created"] - 300), default=None)
        if i is None:
            continue
        risk = abs(d["entry"] - d["sl"]) or 1
        if abs(d["tp1"] - d["tp2"]) < 1e-9:              # one target (pullback): all out there, or at the day's end
            m = engine.manage_fixed(p, i, d["dir"], d["entry"], d["sl"], d["tp2"])
        else:
            m = engine.manage_trade(p, i, d["dir"], d["entry"], d["sl"], [d["tp1"], (d["tp1"] + d["tp2"]) / 2, d["tp2"]])
        upd = None
        if m["result"] in ("SL", "BE", "TP2", "TIME"):
            upd = {"status": "closed", "result": m["result"], "r": round(m["r"] - engine.cost_at("xau", d["entry"]) / risk, 3),
                   "exit_t": p[m["exit"]]["t"] if m["exit"] < len(p) else None}
        elif time.time() - d["created"] > 2 * 86400:
            upd = {"status": "closed", "result": "EXPIRED", "r": None}
        elif m["result"] == "TP1" and d.get("result") != "TP1":
            upd = {"result": "TP1"}
        if upd:
            db("wr_decisions").update_one({"_id": d["_id"]}, {"$set": upd})


def next_slot(t=None):
    n = datetime.fromtimestamp(t or time.time(), UB)
    for add in range(0, 8):
        day = n.date() + timedelta(days=add)
        for h, m in sorted(schedule_times()):
            s = datetime(day.year, day.month, day.day, h, m, tzinfo=UB)
            if s > n and A.market_open(s.timestamp()):
                return s
    return None


def tick():
    resolve_open()
    n = now_ub()
    for h, m in schedule_times():
        slot = n.replace(hour=h, minute=m, second=0, microsecond=0)
        if 0 <= (n - slot).total_seconds() < 15 * 60 and A.market_open(slot.timestamp()):
            key = "slot_" + slot.strftime("%Y-%m-%d_%H%M")
            try:
                db("wr_meta").insert_one({"_id": key, "at": int(time.time())})   # once per slot, every server
            except Exception:
                continue
            submit(f"Хуваарьт хурал ({slot.strftime('%H:%M')}): XAUUSD 5M шинжилгээ, 10M/15M баталгаа, 1H/4H контекст. "
                   "BUY, SELL эсвэл WAIT шийдвэр гарга.", kind="scheduled", by="schedule")


def start():
    if not accounts.configured():
        return

    def loop():
        time.sleep(45)
        try:                                            # meetings interrupted by a restart start again
            db("wr_meetings").update_many({"status": "running", "started": {"$lt": int(time.time()) - 600}},
                                          {"$set": {"status": "queued"}})
            if db("wr_meetings").find_one({"status": "queued"}):
                _kick()
        except Exception as exc:
            print("warroom: start:", exc)
        while True:
            try:
                tick()
            except Exception as exc:
                print("warroom: tick failed:", type(exc).__name__, exc)
            time.sleep(60)

    threading.Thread(target=loop, name="warroom-scheduler", daemon=True).start()


# ------------------------------------------------------------------ views for the API
def _clean(d):
    if d and "_id" in d:
        d["id"] = d.pop("_id")
    return d


def state():
    cur = db("wr_meetings").find_one({"status": {"$in": ["running", "queued"]}}, sort=[("created", 1)])
    last = db("wr_meetings").find_one({"status": {"$in": ["done", "error"]}}, sort=[("finished", -1)])
    queued = db("wr_meetings").count_documents({"status": "queued"})
    agents = []
    for a in AGENTS:
        st = {"status": "ready", "current": None, "last_done": None, "ms": None, "error": None}
        for m, live in ((last, False), (cur, True)):
            if not m:
                continue
            steps = [s for s in m.get("steps", []) if s["agent"] == a["id"]]
            if not steps:
                continue
            s = steps[-1]
            if live and s["status"] == "running":
                st.update(status="working", current=m["task"], since=s["at"])
            elif s["status"] == "done":
                st.update(last_done={"task": m["task"], "at": s["at"], "meeting": m["_id"]}, ms=s.get("ms"))
            elif s["status"] == "error":
                st.update(status="error", error=s.get("error"), last_done={"task": m["task"], "at": s["at"], "meeting": m["_id"]})
        agents.append({**a, **st})
    u = usage_today()
    ns = next_slot()
    return {"agents": agents, "running": _clean(cur), "queued": queued, "usage": u,
            "ai": {"provider": "Google Gemini (free tier)" if llm.configured() else None, "configured": llm.configured(),
                   "max_calls": llm.max_calls(), "cost_usd": 0.0},
            "max_commands": max_commands(), "auto_publish": auto_publish_enabled(), "next_meeting": ns.isoformat() if ns else None,
            "schedule": [f"{h:02d}:{m:02d}" for h, m in schedule_times()], "last": _clean(last)}


def meetings(kind=None, limit=30):
    q = {"kind": kind} if kind else {}
    rows = db("wr_meetings").find(q, {"reports": 0}).sort("created", -1).limit(limit)
    return [_clean(r) for r in rows]


def meeting(mid):
    return _clean(db("wr_meetings").find_one({"_id": mid}))


def decisions(limit=60):
    return [_clean(d) for d in db("wr_decisions").find({}).sort("created", -1).limit(limit)]


def latest_public():
    """Newest published BUY/SELL only; never expose private command decisions.

    Historical published rows have a signal_key but predate the published flag.
    Require publication evidence and explicitly exclude private/command rows.
    """
    d = db("wr_decisions").find_one({
        "decision": {"$in": ["BUY", "SELL"]},
        "signal_key": {"$type": "string", "$ne": ""},
        "published": {"$ne": False},
        "kind_meeting": {"$ne": "command"},
    }, sort=[("created", -1)])
    if not d:
        return None
    return {k: d.get(k) for k in ("decision", "reason", "entry", "sl", "tp1", "tp2", "tf", "kind", "created", "status", "result", "r")}


# ------------------------------------------------------------------ strategy lab
def lab_run(name, sources=None):
    """Compare the engine's XAU strategies on the candles on hand; validated only when both halves
    of the window (in order of time) are positive on their own."""
    snap = A.snapshot(_deps["market_signals"], _deps["get_price"], _deps["get_news"])
    sigs = snap.get("signals") or []
    cost = engine.cost_at("xau", A.last_price(snap) or 0)
    allowed = {f"{tf}:{k}" for tf, k in engine.MARKET_SOURCES.get("xau", ())}
    want = [s for s in (sources or sorted(allowed)) if s in allowed]
    rows = []
    for src in want:
        tf, kind = src.split(":")
        ev = sorted([s for s in sigs if s["tf"] == tf and s["kind"] == kind and s.get("r") is not None], key=lambda s: s["t"])
        half = len(ev) // 2
        a, b, all_ = A.metrics(ev[:half], cost), A.metrics(ev[half:], cost), A.metrics(ev, cost)
        ok = all(m.get("n", 0) >= 15 and (m.get("expectancy") or 0) > 0 and (m.get("profit_factor") or 0) > 1.1 for m in (a, b))
        h = engine.HISTORY.get(("xau", tf, kind))
        rows.append({"source": src, "label": engine.source_label(tf, kind), "window": all_, "first_half": a, "second_half": b,
                     "long_run": h, "validated": ok,
                     "verdict": "БАТЛАГДСАН (2 хагас хоёулаа эерэг)" if ok else
                     ("Статистик хангалтгүй (хагас бүрт n<15)" if min(a.get("n", 0), b.get("n", 0)) < 15 else "Батлагдаагүй")})
    p5 = snap["candles"].get("5m") or []
    exp = {"_id": now_ub().strftime("%y%m%d-%H%M%S-") + secrets.token_hex(2), "name": str(name or "Туршилт")[:80],
           "created": int(time.time()), "rows": rows, "promoted": [],
           "window": {"from": p5[0]["t"] if p5 else None, "to": p5[-1]["t"] if p5 else None}}
    db("wr_experiments").insert_one(exp)
    return _clean(exp)


def lab_list(limit=20):
    return [_clean(e) for e in db("wr_experiments").find({}).sort("created", -1).limit(limit)]


def lab_promote(eid, source):
    e = db("wr_experiments").find_one({"_id": eid})
    if not e:
        raise accounts.AuthError("Туршилт олдсонгүй.", 404)
    row = next((r for r in e["rows"] if r["source"] == source), None)
    if not row or not row["validated"]:
        raise accounts.AuthError("Зөвхөн бие даасан баталгаажуулалтад тэнцсэн стратегийг дэвшүүлнэ.", 400)
    db("wr_experiments").update_one({"_id": eid}, {"$addToSet": {"promoted": source}})
    return True
