// Volume Profile on the chart, in a real browser (1440px desktop and iPhone 13) against a fake backend.
// The VP is a CANDLE-volume estimate: drawn only from real candle volume, never invented; missing or
// zero volume shows "VP: VOLUME DATA UNAVAILABLE"; the VP toggle hides the VP only (candles and
// BUY/SELL signals are untouched) and works without a paid plan.
// Run: node tests/ui/vp_check.js   (tests/test_vp_ui.py runs it). One JSON line per check; exit 1 on failure.
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const HTML = fs.readFileSync(path.join(__dirname, '..', '..', 'index.html'), 'utf8');
const API = 'https://forex-ai-analyzer-3.onrender.com';
const now = Math.floor(Date.now() / 1000);
const SEC = { '1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400 };
// candle volume: 'ok' = real-looking positive volume, 'zero' = all 0, 'missing' = no v field
const pts = (tf, n, vol) => { const s = SEC[tf] || 300;
  return Array.from({ length: n }, (_, i) => { const c = 4000 + 20 * Math.sin(i / 9) + i * 0.05;
    const p = { t: (Math.floor(now / s) - n + 1 + i) * s, o: c - 0.5, h: c + 1, l: c - 1, c };
    if (vol === 'ok') p.v = 1 + (i % 7); else if (vol === 'zero') p.v = 0;
    return p; }); };
const OWNER = { email: 'admin', admin: true, role: 'owner', email_verified: true, plan: { plan: 'premium', name: 'Premium', share: 1, expires: '2099-12-31', days_left: 9000 } };

async function open(b, dev, o = {}) {
  const ctx = await b.newContext(dev === 'iphone' ? { ...devices['iPhone 13'] } : { viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.route('**/*', async route => {
    const u = new URL(route.request().url());
    const j = (s, x) => route.fulfill({ status: s, contentType: 'application/json', body: JSON.stringify(x), headers: { 'access-control-allow-origin': '*' } });
    if (u.hostname === 'app.test') return route.fulfill({ contentType: 'text/html', body: HTML });
    if (u.origin !== API) return route.fulfill({ status: 404, body: '' });
    const tf = u.searchParams.get('interval') || '5m';
    if (u.pathname === '/auth/me') return o.anon ? j(401, {}) : j(200, { user: OWNER });
    if (u.pathname === '/price') return j(200, { symbol: 'XAUUSD', price: 4001, price_as_of: new Date((now - 5) * 1000).toISOString(), age_sec: 5, stale: false, market_open: true, source: 'COMEX→spot' });
    if (u.pathname === '/candles') return j(200, { symbol: 'XAUUSD', points: pts(tf, 300, o.vol || 'ok') });
    if (u.pathname === '/signals') {
      if (o.anon) return j(401, {});
      const p = pts(tf, 300, 'ok'), e = p[250];
      return j(200, { symbol: 'XAUUSD', interval: tf, marks: [], ranges: [], stats: {}, history: {},
        events: [{ t: e.t, tf, kind: 'trend', side: 'BUY', dir: 1, entry: e.c, sl: e.c - 5, tps: [e.c + 5, e.c + 10, e.c + 15], result: 'TP2', r: 2, exit_t: p[270].t, strong: false, adx: 25 }],
        profile: [{ from: p[200].t, to: p[299].t, poc: 4001.0, vah: 4010.0, val: 3992.0 }] });
    }
    if (u.pathname === '/news') return j(200, { events: [], status: 'unavailable' });
    if (u.pathname === '/analyze') return j(401, {});
    return j(200, {});
  });
  await page.addInitScript(o => { if (!o.anon) localStorage.setItem('fxa_token', 'tok.sig'); if (o.prefs) localStorage.setItem('fxa_prefs', JSON.stringify(o.prefs)); }, o);
  await page.goto('https://app.test/');
  await page.waitForTimeout(2200);
  return { ctx, page, errs };
}
const state = page => page.evaluate(() => ({ pressed: $('vp-toggle').getAttribute('aria-pressed'), show: S.smcShow.vp, pref: PREFS.vp,
  saved: JSON.parse(localStorage.getItem('fxa_prefs') || '{}').vp, status: $('chart').dataset.vp, rows: S.vp ? S.vp.rows.length : 0 }));
const toggleVisible = page => page.evaluate(() => { const e = $('vp-toggle'), r = e.getBoundingClientRect();
  return !e.hidden && r.width >= 30 && r.height >= 30 && r.left >= 0 && r.right <= window.innerWidth && getComputedStyle(e).display !== 'none'; });
// pixels of the histogram strip (right edge of the plot) as a short fingerprint
const strip = page => page.evaluate(() => { const cv = $('chart'), d = window.devicePixelRatio || 1, L = layout;
  const x0 = Math.floor((L.left + L.plotW - 36) * d), w = Math.floor(30 * d), h = cv.height;
  const px = cv.getContext('2d').getImageData(x0, 0, w, h).data; let s = 0; for (let i = 0; i < px.length; i += 4) s += px[i] + px[i + 1] * 3 + px[i + 2] * 7; return s; });

async function toggleCheck(b, dev) {
  const { ctx, page, errs } = await open(b, dev), f = [];
  if (!(await toggleVisible(page))) f.push('VP toggle not visible / too small / off screen');
  if (await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth) > 1) f.push('horizontal overflow');
  let s = await state(page);
  if (s.pressed !== 'true' || !s.show || s.status !== 'ok' || !s.rows) f.push('initial ' + JSON.stringify(s));
  await page.click('#vp-toggle'); await page.waitForTimeout(150);
  s = await state(page);
  if (s.pressed !== 'false' || s.show || s.pref || s.saved !== false || s.status !== 'off' || s.rows) f.push('after off ' + JSON.stringify(s));
  await page.click('#vp-toggle'); await page.waitForTimeout(150);
  s = await state(page);
  if (s.pressed !== 'true' || !s.show || s.saved !== true || s.status !== 'ok' || !s.rows) f.push('after on ' + JSON.stringify(s));
  await ctx.close(); return [f, errs];
}

const CHECKS = {
  desktop_toggle: b => toggleCheck(b, 'desktop'),
  iphone_toggle_and_histogram: b => toggleCheck(b, 'iphone'),
  async histogram_renders_with_volume(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    const s = await state(page);
    if (s.status !== 'ok' || s.rows !== 40) f.push('profile ' + JSON.stringify(s));
    const on = await strip(page);
    await page.click('#vp-toggle'); await page.waitForTimeout(150);
    if (on === await strip(page)) f.push('histogram pixels unchanged when VP turned off: nothing was drawn');
    const vp = await page.evaluate(() => { S.smcShow.vp = true; draw(); return S.vp && { poc: S.vp.pocPrice, val: S.vp.val, vah: S.vp.vah }; });
    if (!vp || !(vp.val <= vp.poc && vp.poc <= vp.vah)) f.push('POC/VAL/VAH ' + JSON.stringify(vp));
    if (await page.evaluate(() => S.dayVP.length) !== 1) f.push('server previous-day profile not kept');
    // a toggle survives a reload (PREFS persisted)
    await page.click('#vp-toggle'); await page.reload(); await page.waitForTimeout(2200);
    if ((await state(page)).pressed !== 'false') f.push('off not persisted across reload');
    await ctx.close(); return [f, errs];
  },
  async zero_volume_unavailable(b) {
    const { ctx, page, errs } = await open(b, 'iphone', { vol: 'zero' }), f = [];
    const s = await state(page);
    if (s.status !== 'unavailable' || s.rows) f.push('zero volume ' + JSON.stringify(s));
    await ctx.close(); return [f, errs];
  },
  async missing_volume_unavailable(b) {
    const { ctx, page, errs } = await open(b, 'desktop', { vol: 'missing' }), f = [];
    const s = await state(page);
    if (s.status !== 'unavailable' || s.rows) f.push('missing volume ' + JSON.stringify(s));
    // the message is drawn on the canvas: check the draw call text
    const said = await page.evaluate(() => { const c = $('chart').getContext('2d'), t = []; const o = c.fillText;
      c.fillText = function (s, ...a) { t.push(String(s)); return o.call(this, s, ...a); }; draw(); c.fillText = o; return t; });
    if (!said.includes('VP: VOLUME DATA UNAVAILABLE')) f.push('message not drawn');
    await ctx.close(); return [f, errs];
  },
  async vp_off_changes_nothing_else(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    const snap = () => page.evaluate(() => JSON.stringify({ c: S.candles, e: S.sigEvents, sig: S.showSig, sp: $('sig-toggle').getAttribute('aria-pressed'), plan: S.plan, o: S.overall }));
    const before = await snap();
    if (!(await page.evaluate(() => S.sigEvents.length))) f.push('fake signal not loaded');
    await page.click('#vp-toggle'); await page.waitForTimeout(150);
    if (await snap() !== before) f.push('candles / signals changed when VP was turned off');
    const said = await page.evaluate(() => { const c = $('chart').getContext('2d'), t = []; const o = c.fillText;
      c.fillText = function (s, ...a) { t.push(String(s)); return o.call(this, s, ...a); }; draw(); c.fillText = o; return t; });
    if (said.some(s => /^(POC|VAH|VAL)\b|^VP/.test(s))) f.push('VP text still drawn when off: ' + said.filter(s => /POC|VAH|VAL|VP/.test(s)).join('|'));
    await ctx.close(); return [f, errs];
  },
  async works_without_a_plan(b) {
    const { ctx, page, errs } = await open(b, 'iphone', { anon: true }), f = [];
    await page.click('#vp-toggle'); await page.waitForTimeout(200);
    const s = await state(page);
    if (s.pressed !== 'false' || s.status !== 'off') f.push('anon toggle ' + JSON.stringify(s));
    const modal = await page.evaluate(() => [...document.querySelectorAll('.modal,[role="dialog"]')].some(e => !e.hidden && e.getBoundingClientRect().height > 0));
    if (modal) f.push('a modal opened: VP should not require a plan');
    await ctx.close(); return [f, errs];
  },
};

(async () => {
  const b = await chromium.launch();
  let fail = 0;
  for (const [name, fn] of Object.entries(CHECKS)) {
    let f, errs;
    try { [f, errs] = await fn(b); } catch (e) { f = ['exception ' + e.message]; errs = []; }
    const ok = !f.length && !errs.length; if (!ok) fail++;
    console.log(JSON.stringify({ check: name, ok, fail: f, errors: errs }));
  }
  await b.close(); process.exit(fail ? 1 : 0);
})();
