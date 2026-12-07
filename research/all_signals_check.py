"""Every signal on every chart: run the page from this commit in a headless phone browser with live
candles, a test Premium session (the /auth/me and /signals answers are made here, on the runner, by
main.signals_all: the same code the backend runs), and save a screenshot and the signal list of
every timeframe for gold and BTC. Also reports what the deployed backend answers (version)."""
import json
import os
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import engine  # noqa: E402
import main  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"], check=True,
               stdout=subprocess.DEVNULL)
from playwright.sync_api import sync_playwright  # noqa: E402

os.environ.setdefault("SYMS", "xau")
report = {"checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "charts": [], "errors": []}
API = "https://forex-ai-analyzer-3.onrender.com"
report["health_log"] = []
for _ in range(20):                                  # the deployed backend (Render builds for a few minutes)
    try:
        r = requests.get(f"{API}/health", params={"v": int(time.time())}, timeout=60)
        report["health_log"].append(f"{time.strftime('%H:%M:%S')} {r.status_code} {r.text[:160]}")
        report["health"] = r.json()
        if report["health"].get("version") == main.APP_VERSION:
            break
    except Exception as exc:
        report["health"] = f"{type(exc).__name__}: {exc}"
    time.sleep(30)
print(report["health_log"], flush=True)

PLAN = {"plan": "premium", "name": "Premium", "share": 1.0, "share_pct": 100, "expires": "2099-01-01", "days_left": 9999}
USER = {"email": "test@example.com", "phone": None, "plan": PLAN, "admin": False}

server = ThreadingHTTPServer(("127.0.0.1", 8765), partial(SimpleHTTPRequestHandler, directory=ROOT))
threading.Thread(target=server.serve_forever, daemon=True).start()


def on_signals(route):
    q = {k: v[0] for k, v in parse_qs(urlparse(route.request.url).query).items()}
    try:
        res = main.signals_all({"plan": "premium", "share": 1.0}, q.get("symbol", "xau"), q.get("interval", "5m"),
                               max(60, min(int(q.get("limit", 1000)), 1500)))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(res),
                      headers={"access-control-allow-origin": "*"})
    except Exception as exc:
        report["errors"].append(f"signals {q}: {type(exc).__name__}: {exc}")
        route.fulfill(status=502, body="error", headers={"access-control-allow-origin": "*"})


with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script("localStorage.setItem('fxa_token','test-session')")
    ctx.route("**/auth/me*", lambda r: r.fulfill(status=200, content_type="application/json",
                                                  body=json.dumps({"user": USER}),
                                                  headers={"access-control-allow-origin": "*"}))
    ctx.route("**/signals?*", on_signals)

    def via_runner(route):                           # the backend allows only the site's own origin (CORS)
        try:
            resp = route.fetch(timeout=90000)
            route.fulfill(response=resp, headers={**resp.headers, "access-control-allow-origin": "*"})
        except Exception as exc:
            report["errors"].append(f"proxy {route.request.url[:100]}: {type(exc).__name__}")
            route.abort()
    ctx.route(lambda url: url.startswith(API) and "/signals?" not in url and "/auth/me" not in url, via_runner)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: report["errors"].append(f"page: {e}"))
    pg.on("console", lambda m: report["errors"].append(f"console: {m.text[:200]}") if m.type == "error" else None)
    pg.goto("http://127.0.0.1:8765/index.html", wait_until="domcontentloaded")
    pg.wait_for_timeout(8000)
    report["picker_gone"] = pg.locator("#strat-pills").count() == 0
    pg.locator(".toolbar").screenshot(path=os.path.join(out, "toolbar.png"))
    for sym in [x for x in os.getenv("SYMS", "eur,xau,btc").split(",") if x]:
        pg.click(f'button[data-sym="{sym}"]')
        pg.wait_for_timeout(4000)
        for tf in ("5m", "15m", "1h"):
            pg.click(f'button[data-tf="{tf}"]')
            for _ in range(60):
                pg.wait_for_timeout(500)
                if pg.evaluate(f"() => S.tf === '{tf}' && S.candles.length > 0 && S.sigRaw && S.sigRaw.interval === '{tf}' && !S.sigLoading"):
                    break
            pg.wait_for_timeout(1500)
            info = pg.evaluate("""() => ({symbol: S.symbol, tf: S.tf, candles: S.candles.length,
              events: (S.sigEvents || []).length,
              byTf: (S.sigEvents || []).reduce((a, e) => (a[sigLabel(e)] = (a[sigLabel(e)] || 0) + 1, a), {}),
              last: (S.sigEvents || []).slice(-4).map(e => `${new Date(e.t * 1000).toISOString().slice(5, 16)} ${e.side} ${sigLabel(e)} ${e.result}`),
              open: (() => { const e = openSignal(); return e ? `${e.side} ${sigLabel(e)} @ ${e.entry}` : null; })(),
              stats: document.getElementById('sig-stats').innerText,
              plan: document.getElementById('plan-out').innerText.slice(0, 120),
              setup: (document.getElementById('setup-out') || {}).innerText?.slice(0, 160)})""")
            shot = f"all_{sym}_{tf}.png"
            pg.locator("#chart").screenshot(path=os.path.join(out, shot))
            info["shot"] = shot
            if tf == "5m":                                   # zoomed far out too
                pg.evaluate("() => { view.count = 600; view.offset = 0; requestDraw(); }")
                pg.wait_for_timeout(800)
                pg.locator("#chart").screenshot(path=os.path.join(out, f"all_{sym}_{tf}_wide.png"))
                pg.evaluate("() => { view.yAuto = false; view.yZoom = 3; requestDraw(); }")
                pg.wait_for_timeout(500)
                pg.locator(".chart-wrap").screenshot(path=os.path.join(out, f"all_{sym}_{tf}_stretched.png"))
                pg.evaluate("() => document.getElementById('chart-reset').click()")
                pg.wait_for_timeout(500)
            info["chart_msg"] = pg.evaluate("() => (document.querySelector('#chart-msg, .chart-msg, #chart-status') || {}).innerText || ''")
            report["charts"].append(info)
            print(json.dumps(info, ensure_ascii=False), flush=True)
    b.close()

report["health_after"] = []
for _ in range(3):                                    # is the deployed backend still well after the run?
    try:
        r = requests.get(f"{API}/health", timeout=60)
        report["health_after"].append(f"{time.strftime('%H:%M:%S')} {r.status_code} {r.text[:80]}")
    except Exception as exc:
        report["health_after"].append(f"{type(exc).__name__}")
    time.sleep(20)
with open(os.path.join(out, "all_signals_check.json"), "w") as f:
    json.dump(report, f, ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in report.items() if k != "charts"}, ensure_ascii=False, indent=1))
