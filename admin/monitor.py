"""The site's AI staff report, for the admin tab (written to the `data` branch as admin/status.json).

Run by .github/workflows/monitor.yml every hour (GitHub may run it later than that).

  monitor  : the backend answers, every chart has fresh candles without holes, the gold
             price matches spot (Swissquote)
  analyst  : how many signals each Premium chart shows, their closed results, and the
             forward-test journal
  alerts   : when the Telegram alert job last ran (it needs a 5-minute timer to be useful)

The `data` branch is public: the report holds counts, closed results and times only. Open
trades (side, entry, SL, TP) and the pre-signal setup are for paying users and never go in;
public_guard.py checks the report before it is written (write_public) and the workflow checks
the file again before the push.
"""
import calendar
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine  # noqa: E402
import history  # noqa: E402
import main  # noqa: E402
import public_guard  # noqa: E402  (admin/public_guard.py: this folder is on sys.path when run as a script)

BACKEND = "https://forex-ai-analyzer-3.onrender.com"
REPO = "SanchirZ/forex-ai-analyzer"
OUT = os.environ.get("STATUS", "data/admin/status.json")
JOURNAL = os.environ.get("JOURNAL", "data/journal.json")
SEC = engine.TF_SEC
NOW = time.time()


def ago(t):
    """'12 мин', '3 цаг', '2 өдөр' since time t."""
    s = max(0, NOW - t)
    return f"{s / 60:.0f} мин" if s < 3600 else f"{s / 3600:.0f} цаг" if s < 86400 else f"{s / 86400:.0f} өдөр"


def item(ok, text, level=None):
    return {"ok": bool(ok), "level": level or ("ok" if ok else "error"), "text": text}


def market_open(symbol, sec):
    return symbol == "btc" or history.in_session(int(NOW) - sec, sec, 18)


def is_hole(symbol, sec, a, b):
    """Missing candles between times a and b; gold's daily one-hour break and weekends are not holes."""
    gap = b - a
    if gap <= sec:
        return False
    if symbol != "xau":
        return True
    if sec >= 86400:
        return gap > 3 * 86400 + 3600                    # Friday -> Monday is the weekend
    if gap <= 3600 + sec:
        return False                                     # the daily break (17:00-18:00 New York)
    return any(history.in_session(t, sec, 18) and not history._closed(t, 18)
               for t in range(a + sec, b, max(sec, 3600)))


def monitor():
    items = []
    t0 = time.time()
    health = None
    for _ in range(6):                               # a sleeping Render service takes a while to wake up
        try:
            health = requests.get(f"{BACKEND}/health", params={"v": int(NOW)}, timeout=60).json()
            break
        except Exception:
            time.sleep(15)
    waited = time.time() - t0
    if health is None:
        items.append(item(False, "Backend хариу өгөхгүй байна"))
    elif waited > 10:
        items.append(item(False, f"Backend унтсан байсан: сэрэхэд {waited:.0f} с зарцуулсан ({health.get('version')}). "
                                 "Хэрэглэгч сайтаа нээхэд график удаан ачаална. /health-ийг 10 минут тутам дууддаг таймер хэрэгтэй.", "warn"))
    else:
        items.append(item(True, f"Backend ажиллаж байна ({health.get('version')}, {waited:.1f} с)"))
    for sym in ("xau", "btc"):
        name = main.SYMBOLS[sym]["name"]
        for tf in ("1m", "5m", "15m", "1h", "4h", "1d"):
            sec = SEC[tf]
            t1 = time.time()
            try:
                for attempt in range(2):                # one failed answer can be a passing hiccup
                    r = requests.get(f"{BACKEND}/candles", params={"symbol": sym, "interval": tf, "limit": 1000}, timeout=60)
                    pts = r.json().get("points", []) if r.ok else []
                    if pts:
                        break
                    time.sleep(5)
                took = time.time() - t1
                retried = attempt > 0
                if not pts:
                    items.append(item(False, f"{name} {tf}: лаа ирсэнгүй (HTTP {r.status_code})"))
                    continue
                last = pts[-1]["t"]
                stale = market_open(sym, sec) and NOW - last > 2 * sec + 900
                broken = sum(1 for p in pts if not (p["l"] <= min(p["o"], p["c"]) and p["h"] >= max(p["o"], p["c"])))
                holes = sum(1 for a, b in zip(pts, pts[1:]) if is_hole(sym, sec, a["t"], b["t"]))
                problems = []
                if stale:
                    problems.append(f"сүүлийн лаа {ago(last)}-ийн өмнөх")
                if broken:
                    problems.append(f"{broken} эвдэрхий лаа")
                if holes > 3:
                    problems.append(f"{holes} цоорхой")
                if took > 8:
                    problems.append(f"{took:.0f} с ачааллаа")
                if retried:
                    problems.append("эхний оролдлого амжилтгүй")
                level = "ok" if not problems else ("error" if stale or broken else "warn")
                items.append(item(not problems, f"{name} {tf}: {len(pts)} лаа, {took:.1f} с" +
                                  (": " + ", ".join(problems) if problems else ""), level))
            except Exception as exc:
                items.append(item(False, f"{name} {tf}: {type(exc).__name__}"))
    try:
        ours = float(requests.get(f"{BACKEND}/price", params={"symbol": "xau"}, timeout=30).json()["price"])
        sq = requests.get(main.SWISSQUOTE_URL, timeout=10).json()[0]["spreadProfilePrices"][0]
        spot = (float(sq["bid"]) + float(sq["ask"])) / 2
        diff = (ours - spot) / spot * 100
        items.append(item(abs(diff) < 0.3, f"Алтны үнэ {ours:,.2f}, spot (Swissquote) {spot:,.2f}: зөрүү {diff:+.2f}%",
                          "ok" if abs(diff) < 0.3 else "warn"))
    except Exception as exc:
        items.append(item(False, f"Алтны spot үнэтэй харьцуулж чадсангүй ({type(exc).__name__})", "warn"))
    return items


def analyst():
    items, markets = [], []
    for sym in ("xau", "btc"):
        name = main.SYMBOLS[sym]["name"]
        try:
            h1 = main._clean_points(main.get_candles("1h", sym, main.pages_needed("1h", 600))[-600:])[:-1]
            h4 = main._clean_points(main.get_candles("4h", sym, main.pages_needed("4h", 300))[-300:])[:-1]
            d1 = main._clean_points(main.get_candles("1d", sym, main.pages_needed("1d", 300))[-300:])[:-1]
        except Exception as exc:
            items.append(item(False, f"{name}: өгөгдөл татаж чадсангүй ({type(exc).__name__})"))
            continue
        for tf in ("5m", "15m", "1h", "4h"):
            try:
                pts = main._clean_points(main.get_candles(tf, sym, main.pages_needed(tf, 1000))[-1000:])
                res = engine.compute(pts, tf, sym, "trend", h1=h1, share=1.0, h4=h4, d1=d1)
            except Exception as exc:
                # the type only: an exception message could quote signal data into the public file
                items.append(item(False, f"{name} {tf}: сигнал бодож чадсангүй ({type(exc).__name__})"))
                continue
            ev = res["events"]
            st = res["stats"]
            days = (pts[-1]["t"] - pts[0]["t"]) / 86400
            # Public file (the repository is public): closed-trade statistics only. Open trades
            # (side, entry, SL, TP) and the pre-signal setup are for paying users and stay out.
            markets.append({
                "market": f"{name} {tf}", "days": round(days, 1), "signals": len(ev), "closed": st.get("n", 0),
                "wins": st.get("wins", 0), "total_r": round(st.get("total", 0), 2),
            })
            # a losing streak on a chart is worth a look
            closed = [e for e in ev if e["r"] is not None]
            streak = 0
            for e in reversed(closed):
                if e["r"] >= 0:
                    break
                streak += 1
            if streak >= 4:
                items.append(item(False, f"{name} {tf}: сүүлийн {streak} сигнал дараалан алдагдалтай", "warn"))
    total = sum(m["signals"] for m in markets)
    items.insert(0, item(total > 0, f"Premium графикууд дээр одоо {total} сигнал харагдаж байна" if total
                         else "Ямар ч график дээр сигнал алга: шалгах хэрэгтэй", "ok" if total else "warn"))
    try:
        j = json.load(open(JOURNAL))
        cur = j.get("rules", 1)
        done = [s for s in j["signals"] if (s.get("v") or 1) == cur and s.get("r") is not None]
        if done:
            wins = sum(1 for s in done if s["r"] > 0)
            items.append(item(sum(s["r"] for s in done) >= 0, f"Журнал (шинэ дүрэм): {len(done)} хаагдсан, {wins} ашигтай, "
                                                              f"нийт {sum(s['r'] for s in done):+.2f}R", "info"))
    except Exception:
        pass
    return items, markets


def alerts():
    items = []
    try:
        r = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/signals.yml/runs",
                         params={"per_page": 20}, timeout=20,
                         headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"} if os.environ.get("GITHUB_TOKEN") else {})
        runs = r.json().get("workflow_runs", [])
        if not runs:
            return [item(False, "Telegram мэдэгдлийн job хэзээ ч ажиллаагүй")]
        last = runs[0]
        when = lambda x: calendar.timegm(time.strptime(x["created_at"], "%Y-%m-%dT%H:%M:%SZ"))   # noqa: E731
        t = when(last)
        day = [x for x in runs if when(x) > NOW - 86400]
        fresh = NOW - t < 20 * 60
        items.append(item(fresh, f"Сүүлд {ago(t)}-ийн өмнө ажилласан ({last['conclusion'] or last['status']}); "
                                 f"сүүлийн 24 цагт {len(day)} удаа", "ok" if fresh else "warn"))
        if not fresh:
            items.append(item(False, "5 минут тутмын таймер (cron-job.org) тохируулаагүй тул Telegram мэдэгдэл хоцорно", "warn"))
        bad = [x for x in runs[:10] if x["conclusion"] == "failure"]
        if bad:
            items.append(item(False, f"Сүүлийн 10 ажиллалтаас {len(bad)} нь алдаатай дууссан", "error"))
    except Exception as exc:
        items.append(item(False, f"GitHub-аас шалгаж чадсангүй ({type(exc).__name__})", "warn"))
    return items


def status(items):
    levels = {i["level"] for i in items}
    return "error" if "error" in levels else "warn" if "warn" in levels else "ok"


class UnsafeReport(SystemExit):
    """The report would publish paid-user trade data: nothing is written (exit code 1)."""


def write_public(report, path):
    """Write the report to the public `data` branch file only if public_guard finds it safe.
    Unsafe: the file is left as it was and UnsafeReport stops the job (the workflow then skips
    the push). Written to a temporary file first, so a failed write never leaves half a file."""
    bad = public_guard.violations(report)
    if bad:
        print(f"public guard: report NOT written ({len(bad)} problem(s)):")
        for b in bad[:50]:
            print("  -", b)                              # places and rules only, never the values
        raise UnsafeReport(1)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def run():
    mon = monitor()
    ana, markets = analyst()
    ale = alerts()
    stamp = int(NOW)
    report = {"updated": stamp, "employees": [
        {"id": "monitor", "name": "Хяналтын ажилтан", "role": "Сайт, график, үнэ зөв ажиллаж байгааг шалгана",
         "every": "цаг тутам", "status": status(mon), "items": mon},
        {"id": "analyst", "name": "Сигналын шинжээч", "role": "Сигналын тоо, хаагдсан үр дүн, журналыг хянана",
         "every": "цаг тутам", "status": status(ana), "items": ana, "markets": markets},
        {"id": "alerts", "name": "Telegram мэдэгдэгч", "role": "Шинэ сигнал гармагц Telegram-д мэдэгдэнэ",
         "every": "5 минут тутам (таймертай бол)", "status": status(ale), "items": ale},
    ]}
    write_public(report, OUT)
    for e in report["employees"]:
        print(e["name"], e["status"], *[("  " + i["level"] + " " + i["text"]) for i in e["items"]], sep="\n")


if __name__ == "__main__":
    run()
