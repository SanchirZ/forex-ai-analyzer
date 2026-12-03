"""Open the live site in a real (headless) phone browser, go through gold/BTC and every timeframe,
and record what a visitor sees: screenshots, page errors, failed requests and the chart data
(candle count, gaps, broken candles, distance from the live price)."""
import json
import os
import subprocess
import sys
import time

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"], check=True,
               stdout=subprocess.DEVNULL)
from playwright.sync_api import sync_playwright  # noqa: E402

SITE = "https://sanchirz.github.io/forex-ai-analyzer/"
CHECK = """() => {
  const p = S.candles || [], sec = ({"1m":60,"5m":300,"15m":900,"30m":1800,"1h":3600,"4h":14400,"1d":86400})[S.tf];
  let gaps = 0, back = 0, bad = 0, big = 0, maxGap = 0;
  const rng = p.map(c => c.h - c.l).filter(Number.isFinite).sort((a, b) => a - b);
  const med = rng.length ? rng[rng.length >> 1] : 0;
  for (let i = 0; i < p.length; i++) {
    const c = p[i];
    if (![c.o, c.h, c.l, c.c].every(Number.isFinite) || c.h < Math.max(c.o, c.c) - 1e-9 || c.l > Math.min(c.o, c.c) + 1e-9) bad++;
    if (med && c.h - c.l > 12 * med) big++;
    if (i) { const d = c.t - p[i - 1].t; if (d <= 0) back++; else if (d > sec) { gaps++; maxGap = Math.max(maxGap, d / sec); } }
  }
  const last = p[p.length - 1];
  return {symbol: S.symbol, tf: S.tf, candles: p.length, gaps, maxGapCandles: maxGap, outOfOrder: back, broken: bad,
          hugeCandles: big, first: p[0] && new Date(p[0].t * 1000).toISOString().slice(0, 16),
          last: last && new Date(last.t * 1000).toISOString().slice(0, 16), lastClose: last && last.c,
          price: S.price, status: (document.getElementById("status") || {}).innerText,
          message: (document.getElementById("message") || {}).innerText};
}"""

report = {"checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "runs": []}
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
                                   "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
    pg = ctx.new_page()
    errors, failed = [], []
    pg.on("pageerror", lambda e: errors.append(f"{pg.url[-30:]} {e}"))
    pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text[:200]}") if m.type == "error" else None)
    pg.on("response", lambda r: failed.append(f"{r.status} {r.url[:140]}") if r.status >= 400 else None)
    pg.on("requestfailed", lambda r: failed.append(f"failed {r.url[:140]} {r.failure}"))
    pg.goto(SITE, wait_until="domcontentloaded")
    pg.wait_for_timeout(6000)
    for sym in ("xau", "btc"):
        pg.click(f'button[data-sym="{sym}"]')
        pg.wait_for_timeout(4000)
        for tf in ("1m", "5m", "15m", "30m", "1h", "4h", "1d"):
            t0 = time.time()
            pg.click(f'button[data-tf="{tf}"]')
            for _ in range(40):                     # how long until the candles show
                pg.wait_for_timeout(500)
                if pg.evaluate(f"() => S.tf === '{tf}' && S.candles.length > 0 && S.candles.at(-1).t > Date.now()/1000 - 3*86400"):
                    break
            load_s = round(time.time() - t0, 1)
            pg.wait_for_timeout(2500)
            info = pg.evaluate(CHECK)
            info["load_s"] = load_s
            shot = f"site_{sym}_{tf}.png"
            pg.locator("#chart").screenshot(path=os.path.join(out, shot))
            info["shot"] = shot
            report["runs"].append(info)
            print(json.dumps(info, ensure_ascii=False), flush=True)
        # scroll back in history on 15m: does loading older candles break the chart?
        pg.click('button[data-tf="15m"]')
        pg.wait_for_timeout(4000)
        box = pg.locator("#chart").bounding_box()
        for _ in range(6):
            pg.mouse.move(box["x"] + 80, box["y"] + box["height"] / 2)
            pg.evaluate("() => { view.offset += 400; draw(); }")
            pg.wait_for_timeout(2500)
        info = pg.evaluate(CHECK)
        info["after"] = "scrolled back 2400 candles"
        pg.locator("#chart").screenshot(path=os.path.join(out, f"site_{sym}_15m_back.png"))
        report["runs"].append(info)
        print(json.dumps(info, ensure_ascii=False), flush=True)
    # live updates for 60 s on gold 5m: does the last candle jump?
    pg.click('button[data-sym="xau"]'); pg.wait_for_timeout(3000)
    pg.click('button[data-tf="5m"]'); pg.wait_for_timeout(5000)
    samples = []
    for _ in range(12):
        samples.append(pg.evaluate("() => [S.price, (S.candles.at(-1)||{}).c, (S.candles.at(-1)||{}).t]"))
        pg.wait_for_timeout(5000)
    report["live_gold_5m"] = samples
    pg.screenshot(path=os.path.join(out, "site_full_xau_5m.png"), full_page=False)
    report["errors"] = errors[:60]
    report["failed_requests"] = failed[:60]
    b.close()
print(json.dumps({k: report[k] for k in ("errors", "failed_requests", "live_gold_5m")}, indent=1), flush=True)
with open(os.path.join(out, "site_check.json"), "w") as f:
    json.dump(report, f, indent=1, ensure_ascii=False)
