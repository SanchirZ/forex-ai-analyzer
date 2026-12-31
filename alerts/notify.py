"""
Live signal journal + Telegram alerts.

Runs from GitHub Actions (.github/workflows/signals.yml). GitHub runs its
"every 5 minutes" schedule only every few hours, so cron-job.org starts the
workflow every 5 minutes through the API (workflow_dispatch); the schedule
stays as a backup.
Uses the backend's data functions (main.get_candles / main.get_news) and the
website's own trend signals (engine.trend_signals), so alerts and chart agree:

  markets : BTCUSD and XAUUSD on 5m, 15m, 1H and 4H; 5m/15m only in a trending
            market (ADX >= 25 on the chart, engine.OWN_TFS), as on the website; plus the
            volume-profile breakouts (BTC 15m) and LIT (gold 1H), every signal the site shows
            (no 4H since Dec 5 2026: day trading)
  signal  : EMA20/EMA50 trend + MACD(12,26,9) + RSI(14) agree, on the
            closed candle where all three first agree
  filter  : the daily trend (and the H4 trend for 1H) must agree, the close
            must be within 1.25 ATR of EMA20, and the stop at least
            engine.MIN_RISK_COST spreads wide
  levels  : SL just beyond the last swing (10 candles) +-0.25 ATR, 0.75-3.5 ATR
            TP1 = engine.TP1_R: close engine.PART, move SL to entry;
            TP2 = engine.TP2_R: close the rest

Every signal is written to a journal (forward test) and its result is
followed until TP2, breakeven after TP1, SL (-1R) or EXPIRE_BARS candles.
The R of each outcome comes from the levels saved with the signal, so older
entries (other rules) keep their own results. Spread is subtracted.

Signals are sold as paid plans, so live (open) signals must not be public:
  STATE    private file with every signal, encrypted (AES-256-GCM, key STATE_KEY), kept in
           the GitHub Actions cache. Caches of a public repository can be restored by pull
           request workflows, also from forks, so only ciphertext may go there; workflows of
           pull requests get no secrets, so they cannot decrypt it.
  JOURNAL  public journal on the `data` branch: closed signals only
STATE defaults to state/journal_state.enc (outside the data checkout): open trades are never
written to JOURNAL, whatever the settings (C1-B). Without STATE_KEY no private state is written
at all (each run starts from the public journal).

Environment:
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID   (optional; without them only the journal runs)
  JOURNAL        path of the public journal.json (default data/journal.json)
  STATE          path of the private state file (default state/journal_state.enc)
  STATE_KEY      secret for encrypting STATE (GitHub secret, 32+ characters); unset: no STATE
  ALERT_DRY_RUN  "1" to print messages instead of sending
"""
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import main  # noqa: E402
import engine  # noqa: E402

# day trading (Dec 5 2026): no new 4H signals; open 4H entries are still followed to the end
WATCH = [("btc", "5m"), ("btc", "15m"), ("xau", "5m"), ("xau", "15m"), ("xau", "1h")]   # engine.MARKET_SOURCES
RULES = 3                                    # journal entries carry the rule set they were made with
TF_SECONDS = engine.TF_SEC
COST = engine.COST                           # approx. spread per trade, in price units (as the chart)
LOOKBACK = 90 * 60                           # scan at least this far back
MAX_LOOKBACK = 3 * 86400                     # ... and at most this far (GitHub often runs the job hours late)
ALERT_MAX_AGE = 30 * 60                      # do not alert signals older than this (4H: a quarter candle)
EXPIRE_BARS = 120                            # give up on a trade after this many candles (at least 48h)
PUBLISH_EVERY = 30 * 60                      # rewrite an unchanged public journal at most this often


def expire_after(tf):
    return max(48 * 3600, EXPIRE_BARS * TF_SECONDS[tf])


def alert_max_age(tf):
    return max(ALERT_MAX_AGE, TF_SECONDS[tf] // 4)


def lookback(tf, last_run=None):
    """How far back to record signals: since the previous run (scheduled runs can be hours apart)."""
    lb = max(LOOKBACK, 2 * TF_SECONDS[tf])
    if last_run:
        lb = max(lb, time.time() - last_run + 2 * TF_SECONDS[tf])
    return min(lb, MAX_LOOKBACK)
SITE = "https://sanchirz.github.io/forex-ai-analyzer/"
JOURNAL = os.getenv("JOURNAL", "data/journal.json")
STATE = os.getenv("STATE") or "state/journal_state.enc"
MIN_STATE_KEY = 32
NEWS_FILE = os.path.join(os.path.dirname(JOURNAL) or ".", "news.json")


def load_news():
    """Return (events, status). Never renew a stale copy's source timestamp."""
    now = time.time()
    cached = {}
    try:
        with open(NEWS_FILE, encoding="utf-8") as f:
            candidate = json.load(f)
        if isinstance(candidate, dict) and isinstance(candidate.get("events"), list):
            cached = candidate
        updated = float(cached.get("updated") or 0)
        if not (0 < updated <= now):
            cached = {}
        else:
            cached["updated"] = int(updated)
        if cached and now - updated < 3600 and cached.get("stale") is not True and cached.get("status", "ok") == "ok":
            return cached["events"], "ok"
    except (OSError, ValueError, TypeError):
        cached = {}
    try:
        events = main.get_news()
        meta = main.news_status()
    except Exception as exc:
        print("news failed:", type(exc).__name__)
        events, meta = [], {"status": "unavailable", "updated": None}
    if meta["status"] == "ok" and meta.get("updated"):
        doc = {"events": events, "updated": meta["updated"], "status": "ok", "stale": False}
    else:
        if cached.get("updated") and (not meta.get("updated") or cached["updated"] > meta["updated"]):
            events, updated = cached["events"], cached["updated"]
        else:
            updated = meta.get("updated")
        doc = {"events": events, "updated": updated, "status": "stale" if updated else "unavailable", "stale": True}
    doc["source"] = "Forex Factory (High, USD)"
    os.makedirs(os.path.dirname(NEWS_FILE) or ".", exist_ok=True)
    with open(NEWS_FILE, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return doc["events"], doc["status"]

def news_near(events, ts, window_min=30):
    for ev in events:
        if abs(ev["time"] - ts) <= window_min * 60:
            return ev
    return None


# ---------------------------------------------------------------- signals
def fresh_signals(points, tf, since, h4=None, d1=None, cost=0.0, h1=None, symbol=None):
    """The website's trend signals (engine.trend_signals) on candles that closed after `since`;
    5m/15m (engine.OWN_TFS) also need the H1 candles and a trending market."""
    sec = TF_SECONDS[tf]
    if points and points[-1]["t"] + sec > time.time():
        points = points[:-1]                 # drop the forming candle
    if len(points) < 60:
        return []
    H4 = engine.build_htf(h4, 14400) if h4 else None
    D1 = engine.build_htf(d1, 86400) if d1 else None
    H = engine.build_htf(h1) if h1 and tf in engine.OWN_TFS else None
    ok = lambda kind: symbol and engine.source_ok(symbol, tf, kind)   # noqa: E731  same signals as the site
    ev = []
    if ok("trend"):
        ev += engine.trend_signals(points, tf, H, True, H4=H4, chase=engine.CHASE_ATR, cost=cost, D1=D1, closed=True,
                                   min_adx=engine.own_adx(symbol, tf))
    if ok("vlb"):                                                     # volume-level breakout: BTC 15m
        ev += [{**e, "kind": "vlb"} for e in engine.vlb_signals(points, tf, D1, cost=cost, closed=True)]
    if ok("pb") and h1:                                               # pullback: gold 5m, 15m
        ev += [{**e, "kind": "pb"} for e in engine.pb_signals(points, tf, engine.build_htf(h1), H4=H4, cost=cost, closed=True, D1=D1)]
    if ok("fast") and H:                                              # ⚡ fast signals (not validated)
        ev += [{**e, "kind": "fast"} for e in engine.fast_signals(symbol, points, tf, H, H4, D1, cost=cost, closed=True)]
    if ok("lit"):                                                     # LIT: gold 1H
        lit, _ = engine.lit_signals(points, tf, None, True, H4=H4, chase=engine.CHASE_ATR, cost=cost, D1=D1, closed=True)
        ev += [{**e, "kind": "lit"} for e in lit]
    r = engine.rsi([c["c"] for c in points])
    out = []
    for e in ev:
        i = e["i"]
        close_time = points[i]["t"] + sec
        if close_time <= since:
            continue
        out.append({
            "t": points[i]["t"],
            "close_t": close_time,
            "dir": e["dir"],
            "side": e["side"],
            "entry": round(e["entry"], 2),
            "sl": round(e["sl"], 2),
            "tps": [round(x, 2) for x in e["tps"]],
            "risk": abs(e["entry"] - e["sl"]),
            "rsi": r[i],
            "kind": e.get("kind", "trend"),
            "exit": e.get("exit_mode", "site"),
        })
    return out


def outcome(sig, status, open_r=None):
    """R of a finished entry from its own levels: its share at TP1, then the rest at entry, TP2 or open_r."""
    entry, risk = sig["entry"], abs(sig["entry"] - sig["sl"]) or 1e-9
    part = sig.get("part", 0.5)                  # entries before RULES 2 closed half at TP1
    r1 = abs(sig["tps"][0] - entry) / risk
    r2 = abs(sig["tps"][2] - entry) / risk
    if status == "SL":
        return -1.0
    rest = {"BE": 0.0, "TP2": r2}.get(status, open_r)
    return part * r1 + (1 - part) * rest


def follow(sig, points, sec, cost):
    """Update an open journal entry: its share closed at TP1 then stop at entry, the rest at TP2;
    entries with exit "fixed" (gold 15m pullback): all out at the target, the stop or the UTC day's end."""
    d = 1 if sig["side"] == "BUY" else -1
    entry, sl, tp1, tp2 = sig["entry"], sig["sl"], sig["tps"][0], sig["tps"][2]
    risk = abs(entry - sl) or 1e-9
    after = [c for c in points if c["t"] >= sig["t"] + sec and c["t"] + sec <= time.time()]
    if sig.get("exit") == "fixed":
        day = sig["t"] // 86400
        for k, c in enumerate(after):
            if (d > 0 and c["l"] <= sl) or (d < 0 and c["h"] >= sl):
                sig.update(status="SL", closed_t=c["t"] + sec, r=round(-1 - cost / risk, 2))
                return
            if (d > 0 and c["h"] >= tp2) or (d < 0 and c["l"] <= tp2):
                sig.update(status="TP2", closed_t=c["t"] + sec, r=round(abs(tp2 - entry) / risk - cost / risk, 2))
                return
            if k + 1 < len(after) and after[k + 1]["t"] // 86400 != day:
                sig.update(status="EXPIRED", closed_t=c["t"] + sec,
                           r=round((c["c"] - entry) * d / risk - cost / risk, 2))
                return
        return
    half = False                                  # replayed from the candles every run
    for c in after:
        stop = entry if half else sl
        if (d > 0 and c["l"] <= stop) or (d < 0 and c["h"] >= stop):   # stop first (conservative)
            if half:
                sig.update(status="BE", closed_t=c["t"] + sec, r=round(outcome(sig, "BE") - cost / risk, 2), tp1_hit=True)
            else:
                sig.update(status="SL", closed_t=c["t"] + sec, r=round(-1 - cost / risk, 2), tp1_hit=False)
            return
        if not half and ((d > 0 and c["h"] >= tp1) or (d < 0 and c["l"] <= tp1)):
            half = True
        if half and ((d > 0 and c["h"] >= tp2) or (d < 0 and c["l"] <= tp2)):
            sig.update(status="TP2", closed_t=c["t"] + sec, r=round(outcome(sig, "TP2") - cost / risk, 2), tp1_hit=True)
            return
    sig["tp1_hit"] = half
    if after and time.time() - sig["close_t"] > expire_after(sig["tf"]):
        last = after[-1]["c"]
        open_r = (last - entry) * d / risk
        r = outcome(sig, "EXPIRED", open_r) if half else open_r
        sig.update(status="EXPIRED", closed_t=after[-1]["t"] + sec, r=round(r - cost / risk, 2))


# ---------------------------------------------------------------- telegram
def fmt(v):
    return f"{v:,.2f}"


def part_text(part):
    return {0.5: "хагасыг", 0.3333: "1/3-ийг", 0.25: "1/4-ийг"}.get(round(part, 4), f"{part:.0%}-ийг")


def message(symbol, tf, s, news, news_status="ok"):
    name = main.SYMBOLS[symbol]["name"]
    icon = "🟢" if s["side"] == "BUY" else "🔴"
    lines = [
        f"{icon} <b>{name} {tf.upper()} {s['side']}</b>" + {"vp": " · Volume profile", "vlb": " · Volume breakout (VP)", "lit": " · LIT (liquidity sweep)", "pb": " · Pullback (богино арилжаа)", "fast": " · ⚡ Идэвхтэй (шалгалтад тэнцээгүй)"}.get(s.get("kind"), ""),
        f"Entry: {fmt(s['entry'])}",
        f"Stop loss: {fmt(s['sl'])}  ({fmt(s['risk'])}$)",
    ] + ([
        f"TP: {fmt(s['tps'][2])}  ({abs(s['tps'][2] - s['entry']) / (s['risk'] or 1):.1f}R) → бүгдийг хаа",
        "Хаагдаагүй бол УБ-ын 07:55-д (UTC өдрийн төгсгөл) хаа",
    ] if s.get("exit") == "fixed" else [
        f"TP1: {fmt(s['tps'][0])}  ({engine.TP1_R:g}R) → {part_text(engine.PART)} хааж, SL-ээ {fmt(s['entry'])} (entry) рүү зөө",
        f"TP2: {fmt(s['tps'][2])}  ({engine.TP2_R:g}R) → үлдсэнийг хаа",
    ]) + [
        f"Өдрийн чиглэл: {'өсөх ↑' if s['side'] == 'BUY' else 'буурах ↓'} · RSI {s['rsi']:.0f}",
    ]
    if news_status != "ok":
        lines.append("\n⚠️ Мэдээний календарь баталгаажаагүй: үйл явдал байхгүй гэж үзэхгүй.")
    if news:
        when = time.strftime("%H:%M UTC", time.gmtime(news["time"]))
        lines.append(f"\n⚠️ <b>Мэдээ ойрхон:</b> {news['title']} ({when}). Энэ сигналыг алгасахыг зөвлөж байна.")
    if time.time() - s["close_t"] > 10 * 60:
        lines.append(f"\n⏱ Хоцорсон мэдэгдэл ({int((time.time() - s['close_t']) / 60)} мин). Үнэ entry-ээс холдсон эсэхийг шалга.")
    lines.append(f"\nЛотоо сайтын тооцоолуураар (1% эрсдэл):\n{SITE}")
    lines.append("<i>Сигнал баталгаа биш. Stop loss-оо заавал тавина.</i>")
    return "\n".join(lines)


_SERVER_TG = None


def server_sends_telegram():
    """The website's server sends the Telegram alerts itself within a minute (push.telegram):
    then this job only keeps the journal, so no alert comes twice."""
    global _SERVER_TG
    if _SERVER_TG is None:
        try:
            _SERVER_TG = bool(requests.get("https://forex-ai-analyzer-3.onrender.com/health", timeout=60).json().get("telegram"))
        except Exception:
            _SERVER_TG = False
    return _SERVER_TG


def send(text):
    if os.getenv("ALERT_DRY_RUN") == "1":
        print("DRY RUN:\n" + text)
        return True
    if server_sends_telegram():
        print("Telegram: the website's server sends the alerts now; not sent from here")
        return True
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text, "parse_mode": "HTML",
                  "disable_web_page_preview": True},
            timeout=20,
        )
    except requests.RequestException as exc:
        print("Telegram error:", type(exc).__name__)   # the message can hold the URL with the bot token
        return False
    if not r.ok:
        print("Telegram error:", r.status_code, r.text[:300])
    return r.ok


# ---------------------------------------------------------------- journal
def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("signals"), list):
                return data
    except (OSError, ValueError):
        pass
    return None


def _state_key():
    """AES-256 key from STATE_KEY, or None (then no private state is read or written)."""
    raw = os.getenv("STATE_KEY", "")
    if len(raw) < MIN_STATE_KEY:
        return None
    import hashlib
    return hashlib.sha256(b"fxa-journal-state|" + raw.encode()).digest()


def _read_state():
    key = _state_key()
    if not key:
        return None
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        with open(STATE, "rb") as f:
            blob = f.read()
        data = json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], b"journal-state"))
        if isinstance(data, dict) and isinstance(data.get("signals"), list):
            return data
    except FileNotFoundError:
        pass
    except Exception as exc:                     # wrong key, old plain file, damaged cache
        print("private state unreadable:", type(exc).__name__)
    return None


def _write_state(data):
    key = _state_key()
    if not key:
        try:
            os.remove(STATE)                     # never leave a plain or stale file to be cached
        except OSError:
            pass
        print("STATE_KEY not set: private state not saved (open signals are not cached)")
        return
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    blob = nonce + AESGCM(key).encrypt(nonce, json.dumps(data, ensure_ascii=False).encode(), b"journal-state")
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True)
    with open(STATE, "wb") as f:
        f.write(blob)


def load_journal():
    # private state first; the public journal is the fallback (first run / lost cache / no key)
    return _read_state() or _read(JOURNAL) or {"started": int(time.time()), "signals": []}


def _write(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def save_journal(data):
    now = int(time.time())
    data["checked"] = now                        # this run: the next one looks back to here
    data["signals"] = data["signals"][-500:]
    if os.path.abspath(STATE) == os.path.abspath(JOURNAL):
        raise SystemExit("STATE must not be the public JOURNAL file")
    public = {k: v for k, v in data.items() if k not in ("signals", "checked")}
    public["signals"] = [{k: v for k, v in s.items() if k != "alerted"}
                         for s in data["signals"] if s.get("status") not in (None, "open")]
    old = _read(JOURNAL)
    same = old is not None and ({k: v for k, v in old.items() if k != "updated"} ==
                                {k: v for k, v in public.items() if k != "updated"})
    if same and now - old.get("updated", 0) < PUBLISH_EVERY:
        data["updated"] = old["updated"]         # nothing new: leave the public file (no commit)
    else:
        data["updated"] = public["updated"] = now
        _write(JOURNAL, public)
    _write_state(data)


def run():
    journal = load_journal()
    last_run = journal.get("checked") or journal.get("updated")
    if journal.get("rules", 1) < RULES:
        journal["rules"] = RULES
        journal["rules_since"] = int(time.time())
    known = {s["id"]: s for s in journal["signals"]}
    try:
        events, calendar_status = load_news()
    except Exception as exc:
        print("news failed:", type(exc).__name__)
        events, calendar_status = [], "unavailable"
    print(f"news: {calendar_status}, {len(events)} cached high-impact USD events")
    htf = {}
    added = alerted = 0
    now = time.time()

    def higher(symbol, tf, n):
        """Closed candles of a filter timeframe, None if they can't be fetched."""
        if (symbol, tf) not in htf:
            try:
                htf[symbol, tf] = main.get_candles(tf, symbol, main.pages_needed(tf, n))[:-1]
            except Exception as exc:
                print(f"{symbol} {tf}: data error {type(exc).__name__}")
                htf[symbol, tf] = None
        return htf[symbol, tf]

    # watched markets, plus any market that still has an open entry from earlier rules
    markets = list(WATCH) + sorted({(s["sym"], s["tf"]) for s in journal["signals"]
                                    if s["status"] == "open" and (s["sym"], s["tf"]) not in WATCH})
    for symbol, tf in markets:
        sec = TF_SECONDS[tf]
        try:
            points = main.get_candles(tf, symbol, main.pages_needed(tf, main.SOURCE_LIMITS.get((symbol, tf), 300)))
        except Exception as exc:
            print(f"{symbol} {tf}: data error {type(exc).__name__}: {exc}")
            continue

        # 1) follow open signals of this market
        for s in journal["signals"]:
            if s["sym"] == symbol and s["tf"] == tf and s["status"] == "open":
                follow(s, points, sec, engine.cost_at(symbol, s["entry"]))

        if (symbol, tf) not in WATCH:
            continue
        # 2) record new signals (only with every filter available, as on the chart)
        d1 = higher(symbol, "1d", 300)
        h4 = higher(symbol, "4h", 300) if tf in engine.H4_TFS else None
        h1 = higher(symbol, "1h", 600) if tf in engine.OWN_TFS else None
        if not d1 or (tf in engine.H4_TFS and not h4) or (tf in engine.OWN_TFS and not h1):
            print(f"{symbol} {tf}: filters unavailable, no new signals this run")
            continue
        # forward test: only signals that closed after these rules went live
        since = max(now - lookback(tf, last_run), journal.get("rules_since", 0))
        cost = engine.cost_at(symbol, points[-1]["c"] if points else 0)
        for s in fresh_signals(points, tf, since, h4, d1, cost, h1, symbol):
            sid = f"{symbol}-{tf}-{s['t']}" + ("" if s["kind"] == "trend" else f"-{s['kind']}")
            if sid in known:
                continue
            news = news_near(events, s["close_t"])
            entry = {
                "id": sid, "sym": symbol, "name": main.SYMBOLS[symbol]["name"], "tf": tf,
                "side": s["side"], "t": s["t"], "close_t": s["close_t"],
                "entry": s["entry"], "sl": s["sl"], "tps": s["tps"], "part": round(engine.PART, 4), "kind": s["kind"], "exit": s["exit"],
                "v": RULES, "status": "open", "r": None, "news": news["title"] if news else None,
                "alerted": False,
            }
            follow(entry, points, sec, cost)
            if now - s["close_t"] <= alert_max_age(tf) and entry["status"] == "open":
                entry["alerted"] = send(message(symbol, tf, s, news, calendar_status))
                alerted += entry["alerted"]
            journal["signals"].append(entry)
            known[sid] = entry
            added += 1

    journal["signals"].sort(key=lambda s: s["close_t"])
    save_journal(journal)
    done = [s for s in journal["signals"] if s["status"] != "open"]
    total = sum(s["r"] or 0 for s in done)
    # the Actions log is public: counts only, never a live signal
    print(f"done: {len(done)} closed, total {total:+.1f}R")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        ok = send("✅ Forex AI Analyzer: Telegram мэдэгдэл ажиллаж байна.\n"
                  "Шинэ BUY/SELL сигнал гарахад энд мессеж ирнэ (BTCUSD, XAUUSD · M5, M15, H1, H4).")
        sys.exit(0 if ok else 1)
    run()
