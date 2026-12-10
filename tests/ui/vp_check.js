// Volume Profile on the chart, in a real browser (1440px desktop and iPhone 13: Нүүр, then the График tab)
// against a fake backend.
//  VP  histogram of the VISIBLE candles' volume (candle-volume estimate, never Level 2)
//  PD  the server's previous-day POC / VAH / VAL, shown only when that previous session is complete
//      and its volume usable; otherwise hidden and labelled "PD: UNAVAILABLE"
// Nothing is invented: missing / zero volume -> "VP: VOLUME DATA UNAVAILABLE". VP is off for new
// users, saved choices are kept, the toolbar button and the Settings switch stay in sync, and VP
// never changes candles, BUY/SELL signals or the plan.
// Run: node tests/ui/vp_check.js   (tests/test_vp_ui.py runs it). One JSON line per check; exit 1 on failure.
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const HTML = fs.readFileSync(path.join(__dirname, '..', '..', 'index.html'), 'utf8');
const API = 'https://forex-ai-analyzer-3.onrender.com';
const now = Math.floor(Date.now() / 1000);
const SEC = { '1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400 };
// fake candles: 'ok' = positive volume, 'zero' = all 0, 'missing' = no v field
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
    const NAME = { xau: 'XAUUSD', btc: 'BTCUSD', eur: 'EURUSD' }[u.searchParams.get('symbol')] || 'XAUUSD';
    if (u.pathname === '/auth/me') return o.anon ? j(401, {}) : j(200, { user: OWNER });
    if (u.pathname === '/price') return j(200, { symbol: NAME, price: 4001, price_as_of: new Date((now - 5) * 1000).toISOString(), age_sec: 5, stale: false, market_open: true, source: 'COMEX→spot' });
    if (u.pathname === '/candles') return j(200, { symbol: NAME, points: pts(tf, 300, o.vol || 'ok') });
    if (u.pathname === '/signals') {
      if (o.anon) return j(401, {});
      const p = pts(tf, 300, 'ok'), e = p[250];
      return j(200, { symbol: NAME, interval: tf, marks: [], ranges: [], stats: {}, history: {},
        events: [{ t: e.t, tf, kind: 'trend', side: 'BUY', dir: 1, entry: e.c, sl: e.c - 5, tps: [e.c + 5, e.c + 10, e.c + 15], result: 'TP2', r: 2, exit_t: p[270].t, strong: false, adx: 25 }],
        profile: [{ from: p[200].t, to: p[299].t, poc: 4001.0, vah: 4010.0, val: 3992.0 }] });
    }
    if (u.pathname === '/news') return j(200, { events: [], status: 'unavailable' });
    if (u.pathname === '/analyze') return j(401, {});
    return j(200, {});
  });
  await page.addInitScript(o => { if (!o.anon) localStorage.setItem('fxa_token', 'tok.sig'); if (o.prefs && !localStorage.getItem('fxa_prefs')) localStorage.setItem('fxa_prefs', JSON.stringify(o.prefs)); }, o);
  await page.goto('https://app.test/');
  await page.waitForTimeout(2200);
  if (dev === 'iphone') await toChart(page);
  return { ctx, page, errs };
}
// the phone opens on Нүүр (design 6); the chart and its toolbar (VP, BUY/SELL) are on the График tab:
// get there the way a person does, by tapping the tab, and fail if the page did not open on Нүүр
// After a reload the URL keeps #chart, so the page correctly reopens on the chart (reload = true).
async function toChart(page, reload = false) {
  const [v, hash] = await page.evaluate(() => [document.body.dataset.view, location.hash]);
  if (reload && v === 'chart' && hash === '#chart') return;
  if (v !== 'home') throw new Error('phone did not open on Нүүр: ' + v + ' ' + hash);
  await page.click('#tabs button[data-view="chart"]'); await page.waitForTimeout(400);
  const now = await page.evaluate(() => document.body.dataset.view);
  if (now !== 'chart') throw new Error('График tab did not open the chart: ' + now);
}
const ON = { prefs: { vp: true } };                         // a user who has turned VP on
const state = page => page.evaluate(() => ({ pressed: $('vp-toggle').getAttribute('aria-pressed'), show: S.smcShow.vp, pref: PREFS.vp,
  saved: JSON.parse(localStorage.getItem('fxa_prefs') || '{}').vp, status: $('chart').dataset.vp, pd: $('chart').dataset.pd }));
const toggleVisible = page => page.evaluate(() => { const e = $('vp-toggle'); e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect();
  const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return !e.hidden && r.width >= 30 && r.height >= 30 && r.left >= 0 && r.right <= window.innerWidth && (hit === e || e.contains(hit)); });
// one draw() with fillRect / fillText recorded: the VP histogram's rectangles are the ones that end
// exactly at the plot's right edge in one of the three VP colours; their centres are sampled as pixels
const probe = page => page.evaluate(() => {
  const cv = $('chart'), c = cv.getContext('2d'), rects = [], texts = [];
  const fr = c.fillRect, ft = c.fillText;
  const VPCOL = /^rgba\((224, 168, 74, 0\.42|91, 141, 239, 0\.17|178, 181, 190, 0\.09)\)$/;
  c.fillRect = function (x, y, w, h) { const L = layout; if (Math.abs(x + w - (L.left + L.plotW)) < 0.01 && VPCOL.test(String(this.fillStyle))) rects.push([x, y, w, h]); return fr.call(this, x, y, w, h); };
  c.fillText = function (s, ...a) { texts.push(String(s)); return ft.call(this, s, ...a); };
  try { draw(); } finally { c.fillRect = fr; c.fillText = ft; }
  const L = layout, d = window.devicePixelRatio || 1;
  const px = rects.map(([x, y, w, h]) => Array.from(c.getImageData(Math.floor((x + w / 2) * d), Math.floor((y + h / 2) * d), 1, 1).data).join(','));
  const lastX = L.left + (S.candles.length - 1 - L.startSlot + 0.5) * L.barW + L.barW / 2;
  return { rects, texts, px, status: cv.dataset.vp, pd: cv.dataset.pd, pdWhy: S.pdWhy, maxW: rects.length ? Math.max(...rects.map(r => r[2])) : 0,
    left: rects.length ? Math.min(...rects.map(r => r[0])) : null, lastX, plotRight: L.left + L.plotW };
});
const pixelsAt = (page, rects) => page.evaluate(rects => { const c = $('chart').getContext('2d'), d = window.devicePixelRatio || 1;
  return rects.map(([x, y, w, h]) => Array.from(c.getImageData(Math.floor((x + w / 2) * d), Math.floor((y + h / 2) * d), 1, 1).data).join(',')); }, rects);
const vpText = t => t.filter(s => /^(VP|PD)\b/.test(s));
// SYNTHETIC fixed-date candles loaded straight into the chart (5m, Thu 2026-01-01 .. Mon 2026-01-05
// 12:00 UTC) with the server's profile row for Monday: deterministic whatever the time of day.
const inject = (page, spec) => page.evaluate(spec => {
  const D = 20458 * 86400, sec = 300, out = [];                    // D = Monday 2026-01-05 00:00 UTC
  for (let t = D - 4 * 86400; t < D + 12 * 3600; t += sec) {
    const day = Math.floor((t - D) / 86400);                       // -4 Thu, -3 Fri, -2 Sat, -1 Sun, 0 Mon
    if (day === -2) continue;                                      // Saturday: closed (the scale check must look past it, to Friday)
    if (day === -1 && spec.sunday !== 'full' && t < D - 3600) continue;   // Sunday: only the 23:00 hour
    const i = out.length, c = 4000 + 20 * Math.sin(i / 9);
    let v = 1 + (i % 7);
    if (day === -1 && spec.prior === 'mixed' && t >= D - 43200) v *= 1000;   // venue change mid-day
    if (day === -1 && spec.prior === 'scale') v *= 1000;                      // whole day on another venue
    if (day === -1 && spec.prior === 'zero') v = 0;
    if (day === 0 && spec.today === 'zero') v = 0;
    out.push({ t, o: c - 0.5, h: c + 1, l: c - 1, c, v });
  }
  S.tf = '5m'; S.candles = out; view.count = 90; view.offset = 0; view.yAuto = true;
  const from = out.findIndex(c => c.t >= D);
  S.dayVP = [{ day: D, from, to: out.length - 1, poc: 4001, vah: 4010, val: 3992 }];
}, spec);

// a real click that must find the element visible; when it is not, fail WITH the evidence:
// the element's box and every ancestor's display / visibility / size / hidden, the view and viewport
async function tap(page, sel) {
  try { await page.locator(sel).waitFor({ state: 'visible', timeout: 10000 }); }
  catch (e) {
    const why = await page.evaluate(sel => { const el = document.querySelector(sel); if (!el) return 'missing';
      const box = n => { const r = n.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; };
      const chain = []; for (let n = el; n && n !== document.documentElement; n = n.parentElement) { const cs = getComputedStyle(n);
        chain.push(`${n.tagName.toLowerCase()}${n.id ? '#' + n.id : ''}${n.className && typeof n.className === 'string' ? '.' + n.className.trim().replace(/\s+/g, '.') : ''} d=${cs.display} v=${cs.visibility} o=${cs.opacity} box=${box(n)} hidden=${n.hidden}`); }
      return { chain, view: document.body.dataset.view, vw: [innerWidth, innerHeight], scrollY, ready: document.readyState, text: el.textContent }; }, sel);
    throw new Error(`${sel} not visible: ` + JSON.stringify(why));
  }
  await page.click(sel);
}

async function toggleCheck(b, dev) {
  const { ctx, page, errs } = await open(b, dev), f = [];
  if (!(await toggleVisible(page))) f.push('VP toggle not visible / too small / covered');
  if (await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth) > 1) f.push('horizontal overflow');
  let s = await state(page), p = await probe(page);
  if (s.pressed !== 'false' || s.show || s.status !== 'off' || p.rects.length || vpText(p.texts).length) f.push('new user: VP should be off ' + JSON.stringify(s));
  await tap(page, '#vp-toggle'); await page.waitForTimeout(150);
  s = await state(page); p = await probe(page);
  if (s.pressed !== 'true' || !s.show || s.saved !== true || s.status !== 'ok' || p.rects.length < 10) f.push('after on ' + JSON.stringify(s) + ' rects ' + p.rects.length);
  if (p.maxW > (dev === 'iphone' ? 44 : 70) + 0.01) f.push('histogram too wide ' + p.maxW);
  await tap(page, '#vp-toggle'); await page.waitForTimeout(150);
  s = await state(page); p = await probe(page);
  if (s.pressed !== 'false' || s.show || s.saved !== false || s.status !== 'off' || p.rects.length) f.push('after off ' + JSON.stringify(s));
  await ctx.close(); return [f, errs];
}

const CHECKS = {
  desktop_toggle: b => toggleCheck(b, 'desktop'),
  iphone_toggle_and_histogram: b => toggleCheck(b, 'iphone'),
  async histogram_rects_and_pixels(b) {
    const { ctx, page, errs } = await open(b, 'desktop', ON), f = [];
    const on = await probe(page);
    if (on.status !== 'ok' || on.rects.length < 10) f.push('histogram rectangles ' + on.rects.length);
    const h = await page.evaluate(() => layout.h);
    const keep = on.rects.map((r, k) => k).filter(k => on.rects[k][1] + on.rects[k][3] / 2 < h - 60);   // clear of the legend
    const rects = keep.map(k => on.rects[k]);
    await tap(page, '#vp-toggle'); await page.waitForTimeout(150);
    const off = await pixelsAt(page, rects);
    const changed = keep.filter((k, j) => on.px[k] !== off[j]).length;
    if (!rects.length || changed < rects.length * 0.5) f.push(`histogram pixels: ${changed}/${rects.length} changed when VP turned off`);
    await ctx.close(); return [f, errs];
  },
  async iphone_histogram_off_the_candles(b) {
    const { ctx, page, errs } = await open(b, 'iphone', ON), f = [];
    const p = await probe(page);
    if (p.status !== 'ok' || !p.rects.length) f.push('no histogram on iPhone');
    if (p.plotRight - p.lastX >= 36 && p.left < p.lastX - 0.5) f.push(`histogram over the candles: left ${p.left} < newest candle ${p.lastX}`);
    await ctx.close(); return [f, errs];
  },
  async volume_threshold_45_55(b) {
    const { ctx, page, errs } = await open(b, 'desktop', ON), f = [];
    for (const [share, want] of [[0.45, 'unavailable'], [0.55, 'ok']]) {
      await page.evaluate(sh => { const n = S.candles.length; S.candles.forEach((c, i) => { c.v = ((n - 1 - i) % 20) < sh * 20 ? 5 : 0; }); }, share);
      const p = await probe(page);
      if (p.status !== want) f.push(`${share * 100}% candles with volume -> ${p.status}, want ${want}`);
      if (want === 'unavailable' && (p.rects.length || !p.texts.some(t => t.startsWith('VP: VOLUME DATA UNAVAILABLE')))) f.push('below threshold: histogram drawn or no message');
    }
    await ctx.close(); return [f, errs];
  },
  async zero_volume_unavailable(b) {
    const { ctx, page, errs } = await open(b, 'iphone', { ...ON, vol: 'zero' }), f = [];
    const p = await probe(page);
    if (p.status !== 'unavailable' || p.rects.length || !p.texts.some(t => t.startsWith('VP: VOLUME DATA UNAVAILABLE'))) f.push('zero volume ' + JSON.stringify([p.status, p.rects.length]));
    await ctx.close(); return [f, errs];
  },
  async missing_volume_unavailable(b) {
    const { ctx, page, errs } = await open(b, 'desktop', { ...ON, vol: 'missing' }), f = [];
    const p = await probe(page);
    if (p.status !== 'unavailable' || p.rects.length || !p.texts.some(t => t.startsWith('VP: VOLUME DATA UNAVAILABLE'))) f.push('missing volume ' + JSON.stringify([p.status, p.rects.length]));
    await ctx.close(); return [f, errs];
  },
  async previous_day_profile_shown_when_complete(b) {
    const { ctx, page, errs } = await open(b, 'desktop', ON), f = [];
    await inject(page, { sunday: 'full' });
    const p = await probe(page);
    if (p.pd !== 'ok' || !p.texts.includes('PD POC') || !p.texts.some(t => t.startsWith('PD: өмнөх өдрийн профайл'))) f.push('complete previous day ' + JSON.stringify([p.pd, p.pdWhy, vpText(p.texts)]));
    if (p.texts.includes('POC')) f.push('an unscoped "POC" label is drawn');
    await ctx.close(); return [f, errs];
  },
  async monday_after_sunday_stub_hides_profile(b) {
    const { ctx, page, errs } = await open(b, 'iphone', ON), f = [];
    await inject(page, { sunday: 'stub' });
    const p = await probe(page);
    if (p.pd !== 'unavailable' || !/бүрэн биш \(12\/288/.test(p.pdWhy)) f.push('Sunday stub ' + JSON.stringify([p.pd, p.pdWhy]));
    if (p.texts.some(t => /^PD (POC|VAH|VAL)$/.test(t))) f.push('PD levels drawn from a stub session');
    if (!p.texts.includes('PD: UNAVAILABLE')) f.push('PD unavailable not said');
    await ctx.close(); return [f, errs];
  },
  async mixed_volume_source_hides_profile(b) {
    const { ctx, page, errs } = await open(b, 'desktop', ON), f = [];
    for (const [prior, why] of [['mixed', /эх сурвалж солигдсон/], ['scale', /огцом өөрчлөгдсөн/], ['zero', /volume дутуу/]]) {
      await inject(page, { sunday: 'full', prior });
      const p = await probe(page);
      if (p.pd !== 'unavailable' || !why.test(p.pdWhy) || p.texts.some(t => /^PD (POC|VAH|VAL)$/.test(t))) f.push(`${prior}: ` + JSON.stringify([p.pd, p.pdWhy]));
    }
    await ctx.close(); return [f, errs];
  },
  async zero_volume_with_server_profile_is_not_contradictory(b) {
    const { ctx, page, errs } = await open(b, 'desktop', ON), f = [];
    await inject(page, { sunday: 'full', today: 'zero' });      // visible candles (Monday) no volume, Sunday fine
    const p = await probe(page), t = vpText(p.texts);
    if (p.status !== 'unavailable' || p.rects.length) f.push('histogram should be unavailable ' + p.status);
    if (p.pd !== 'ok') f.push('previous-day profile should stay (its own data is complete) ' + p.pdWhy);
    // every VP / PD text names which of the two it is about
    if (!t.some(s => s.startsWith('VP: VOLUME DATA UNAVAILABLE (харагдах лаа)')) || !t.some(s => s.startsWith('PD: '))) f.push('scoped labels ' + JSON.stringify(t));
    if (p.texts.some(s => /^(POC|VAH|VAL)$/.test(s) || /^POC \d/.test(s))) f.push('unscoped level label ' + JSON.stringify(p.texts.filter(s => /POC|VAH|VAL/.test(s))));
    await ctx.close(); return [f, errs];
  },
  async settings_switch_in_sync(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    await page.evaluate(() => showView('settings')); await page.waitForTimeout(300);
    const sw = () => page.evaluate(() => [$('st-vp') && $('st-vp').getAttribute('aria-checked'), $('vp-toggle').getAttribute('aria-pressed'), PREFS.vp]);
    if (JSON.stringify(await sw()) !== '["false","false",false]') f.push('initial ' + JSON.stringify(await sw()));
    await page.click('#st-vp'); await page.waitForTimeout(150);
    if (JSON.stringify(await sw()) !== '["true","true",true]') f.push('settings on -> toolbar ' + JSON.stringify(await sw()));
    await page.evaluate(() => $('vp-toggle').click()); await page.waitForTimeout(150);
    if (JSON.stringify(await sw()) !== '["false","false",false]') f.push('toolbar off -> settings ' + JSON.stringify(await sw()));
    await ctx.close(); return [f, errs];
  },
  async symbol_and_timeframe_switch(b) {
    const { ctx, page, errs } = await open(b, 'desktop', ON), f = [];
    for (const [sel, name] of [['#tf-pills button[data-tf="15m"]', '15m'], ['#tf-pills button[data-tf="1h"]', '1h'],
      ['#sym-switch button[data-sym="btc"]', 'btc'], ['#sym-switch button[data-sym="eur"]', 'eur'], ['#sym-switch button[data-sym="xau"]', 'xau']]) {
      await page.click(sel); await page.waitForTimeout(1200);
      const s = await state(page), p = await probe(page);
      if (s.pressed !== 'true' || s.status !== 'ok' || p.rects.length < 10) f.push(`${name}: ` + JSON.stringify([s.pressed, s.status, p.rects.length]));
    }
    await ctx.close(); return [f, errs];
  },
  async persistence_and_defaults(b) {
    const f = [], errs = [];
    // off survives a reload: no histogram, no VP / PD text
    { const { ctx, page, errs: e } = await open(b, 'iphone', ON); errs.push(...e);
      await tap(page, '#vp-toggle'); await page.reload(); await page.waitForTimeout(2200); await toChart(page, true);
      const s = await state(page), p = await probe(page);
      if (s.pressed !== 'false' || s.status !== 'off' || p.rects.length || vpText(p.texts).length) f.push('off after reload ' + JSON.stringify([s, p.rects.length, vpText(p.texts)]));
      await tap(page, '#vp-toggle'); await page.reload(); await page.waitForTimeout(2200); await toChart(page, true);
      const s2 = await state(page), p2 = await probe(page);
      if (s2.pressed !== 'true' || s2.status !== 'ok' || !p2.rects.length) f.push('on after reload ' + JSON.stringify(s2));
      await ctx.close(); }
    // saved preferences are kept; prefs saved without a vp choice get the new default (off)
    for (const [prefs, want] of [[{ tf: '5m', vp: true }, 'true'], [{ tf: '5m', vp: false }, 'false'], [{ tf: '5m' }, 'false']]) {
      const { ctx, page, errs: e } = await open(b, 'desktop', { prefs }); errs.push(...e);
      const s = await state(page);
      if (s.pressed !== want || s.status !== (want === 'true' ? 'ok' : 'off')) f.push(`prefs ${JSON.stringify(prefs)} -> ` + JSON.stringify(s));
      await ctx.close();
    }
    return [f, errs];
  },
  async vp_off_changes_nothing_else(b) {
    const { ctx, page, errs } = await open(b, 'desktop', ON), f = [];
    const snap = () => page.evaluate(() => JSON.stringify({ c: S.candles, e: S.sigEvents, sig: S.showSig, sp: $('sig-toggle').getAttribute('aria-pressed'), plan: S.plan, o: S.overall, acc: ACCESS.info && ACCESS.info.plan }));
    const before = await snap();
    if (!(await page.evaluate(() => S.sigEvents.length))) f.push('fake signal not loaded');
    await tap(page, '#vp-toggle'); await page.waitForTimeout(150);
    if (await snap() !== before) f.push('candles / signals / plan changed when VP was turned off');
    const p = await probe(page);
    if (vpText(p.texts).length || p.texts.some(s => /POC|VAH|VAL/.test(s)) || p.rects.length) f.push('VP still drawn when off: ' + vpText(p.texts).join('|'));
    if (!p.texts.some(s => /BUY/.test(s))) f.push('BUY label no longer drawn');
    await ctx.close(); return [f, errs];
  },
  async works_without_a_plan(b) {
    const { ctx, page, errs } = await open(b, 'iphone', { anon: true }), f = [];
    await tap(page, '#vp-toggle'); await page.waitForTimeout(200);
    const s = await state(page), p = await probe(page);
    if (s.pressed !== 'true' || s.status !== 'ok' || !p.rects.length) f.push('anon: histogram not drawn ' + JSON.stringify(s));
    if (s.pd !== 'none') f.push('anon: no server profile expected, pd ' + s.pd);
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
