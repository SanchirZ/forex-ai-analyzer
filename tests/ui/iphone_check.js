// iPhone UX regression checks (layout and states only, no trading logic) in Chromium with an iPhone
// user agent, touch and DPR 3, at 390 x 844 (iPhone 12-15) and 375 x 812 (iPhone X/11 Pro/12-13 mini),
// against a fake backend: no horizontal page overflow, every field at 16px (Safari zooms into smaller
// ones), touch targets at least 44 x 44, no text under 11px, readable lesson diagrams, dark native
// controls, safe areas (notch / home indicator), loading / error states with retry through the existing
// loaders, each tab's scroll position, and the desktop left as it was.
// Run: node tests/ui/iphone_check.js   (needs Playwright + Chromium; tests/test_iphone_ui.py runs it)
// Prints one JSON line per check; exits 1 if any fails.
// Chromium is not Safari: WebKit-only behaviour (focus zoom itself, real safe-area insets, rubber-band
// scrolling, the dynamic toolbar) is checked through the CSS that controls it, not reproduced.
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const HTML = fs.readFileSync(path.join(__dirname, '..', '..', 'index.html'), 'utf8');
const API = 'https://forex-ai-analyzer-3.onrender.com';
const now = Math.floor(Date.now() / 1000);
const SIZES = { '390x844': [390, 844], '375x812': [375, 812] };
const VIEWS = ['home', 'chart', 'analysis', 'planner', 'lab', 'history', 'news', 'learn', 'profile', 'settings', 'team'];
const pts = (tf, n) => { const s = { '1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400 }[tf] || 300;
  return Array.from({ length: n }, (_, i) => { const c = 4000 + 20 * Math.sin(i / 9) + i * 0.05; return { t: (Math.floor(now / s) - n + 1 + i) * s, o: c - 0.5, h: c + 1, l: c - 1, c, v: 1 }; }); };
const OWNER = { email: 'admin', admin: true, role: 'owner', email_verified: true, plan: { plan: 'premium', name: 'Premium', share: 1, expires: '2099-12-31', days_left: 9000 } };
const ind = (RSI, EMA20, EMA50, MACD, MACD_signal, ADX) => ({ RSI, EMA20, EMA50, MACD, MACD_signal, ADX });
const ANALYZE = { overall_signal: 'WAIT', data_status: 'ok', reason: '', confidence: null,
  timeframes: { '5m': { signal: 'WAIT', price: 4001, data: { status: 'ok', age_sec: 0, limit_sec: 1200, candles: 1000 }, indicators: ind(50.2, 4000.5, 4000.2, 0.1, 0.1, 15) },
    '15m': { signal: 'SELL', price: 4001, data: { status: 'ok', age_sec: 0, limit_sec: 1800, candles: 1000 }, indicators: ind(42.1, 3995.5, 3999.2, -1.2, -0.9, 27.4) },
    '1h': { signal: 'WAIT', price: 4001, data: { status: 'ok', age_sec: 0, limit_sec: 4500, candles: 1000 }, indicators: ind(55.3, 4002.1, 3998.8, 1.0, 1.3, 18.2) } } };
const tr = (sym, r, status, k, tf = '5m') => ({ id: `${sym}-${tf}-${k}`, sym, name: sym === 'xau' ? 'XAUUSD' : 'BTCUSD', tf, side: 'BUY', t: now - 86400 * 3 + k * 600, close_t: now - 86400 * 3 + k * 600 + 300,
  closed_t: now - 86400 * 3 + k * 600 + 900, entry: 4000, sl: 3990, tps: [4007.5, 4018.75, 4030], kind: k % 2 ? 'fast' : 'trend', v: 3, status, r });
const JOURNAL = { started: now - 86400 * 20, updated: now - 300, rules: 3, rules_since: now - 86400 * 5,
  signals: Array.from({ length: 40 }, (_, k) => tr(k % 3 ? 'xau' : 'btc', [2.21, -1, 0.25, -1][k % 4], ['TP2', 'SL', 'BE', 'SL'][k % 4], k)) };
const NEWS = { updated: now - 600, source: 'Forex Factory (High, USD)', events: [{ title: 'CPI m/m', country: 'USD', time: now + 7200, forecast: '0.3%', previous: '0.2%' }] };

// o: options read on every request, so a check can bring a failed source back before pressing retry
async function open(b, size, o = {}) {
  const [w, h] = Array.isArray(size) ? size : SIZES[size];
  const phone = w <= 760;
  const ctx = await b.newContext(phone ? { ...devices['iPhone 13'], viewport: { width: w, height: h }, screen: { width: w, height: h } } : { viewport: { width: w, height: h } });
  const page = await ctx.newPage();
  const errs = []; page.on('pageerror', e => errs.push(e.message));
  o.hits = { journal: 0, analyze: 0, price: 0 };
  await page.route('**/*', async route => {
    const u = new URL(route.request().url());
    const j = (s, x) => route.fulfill({ status: s, contentType: 'application/json', body: JSON.stringify(x), headers: { 'access-control-allow-origin': '*' } });
    if (u.hostname === 'app.test') return route.fulfill({ contentType: 'text/html', body: HTML });
    if (u.hostname === 'raw.githubusercontent.com') {
      if (u.pathname.endsWith('/journal.json')) { o.hits.journal++; if (o.journalDelay) await new Promise(r => setTimeout(r, o.journalDelay)); return o.journal === 'down' ? j(500, {}) : j(200, JOURNAL); }
      if (u.pathname.endsWith('/news.json')) return j(200, NEWS);
      return route.fulfill({ status: 404, body: '' });
    }
    if (u.origin !== API) return route.fulfill({ status: 404, body: '' });
    if (u.pathname === '/auth/me') return o.anon ? j(401, {}) : j(200, { user: OWNER });
    if (u.pathname === '/analyze') { o.hits.analyze++; return o.analyze === 'down' ? j(503, { detail: 'busy' }) : j(200, ANALYZE); }
    if (u.pathname === '/price') { o.hits.price++; return o.price === 'down' ? j(502, {}) : j(200, { symbol: 'XAUUSD', price: 4001, price_as_of: new Date((now - 5) * 1000).toISOString(), age_sec: 5, stale: false, market_open: true, source: 'COMEX→spot' }); }
    if (u.pathname === '/candles') return j(200, { symbol: 'XAUUSD', points: pts(u.searchParams.get('interval'), 300) });
    if (u.pathname === '/news') return j(200, { events: [], status: 'unavailable' });
    if (u.pathname === '/signals') return j(200, { symbol: 'XAUUSD', interval: '5m', events: [], marks: [], ranges: [], points: [], stats: {}, history: {} });
    if (u.pathname === '/history') return j(200, { from: now - 86400 * 7, signals: [] });
    return j(200, {});
  });
  if (!o.anon) await page.addInitScript(() => { localStorage.setItem('fxa_token', 'tok.sig'); localStorage.setItem('fxa_account_v1', JSON.stringify({ balance: 5000, riskPct: 1, contracts: { xau: 100, btc: 1, eur: 100000 } })); });
  await page.goto('https://app.test/' + (o.hash || ''));
  await page.waitForTimeout(o.wait ?? 2200);
  return { ctx, page, errs };
}
const go = (page, v) => page.evaluate(v => showView(v), v).then(() => page.waitForTimeout(300));
const text = (page, sel) => page.evaluate(s => (document.querySelector(s) || {}).textContent || '', sel);
const until = async (page, fn, arg, ms = 4000) => { for (let t = 0; t < ms; t += 100) { if (await page.evaluate(fn, arg)) return true; await page.waitForTimeout(100); } return false; };

// everything measured on the page as it is shown; each finding names the element and its size
const MEASURE = () => {
  const vis = e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !e.closest('[hidden]'); };
  const name = e => (e.id ? '#' + e.id : e.tagName.toLowerCase() + (typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\s+/).join('.') : '')) + ' "' + (e.innerText || e.value || e.getAttribute('aria-label') || '').trim().slice(0, 20) + '"';
  const out = { overflow: document.documentElement.scrollWidth - innerWidth, fields: [], targets: [], text: [], scheme: [] };
  for (const e of document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]),select,textarea')) {
    if (!vis(e)) continue;
    const fs = parseFloat(getComputedStyle(e).fontSize);
    if (fs < 16) out.fields.push(name(e) + ' ' + fs + 'px');
    if (getComputedStyle(e).colorScheme !== 'dark') out.scheme.push(name(e) + ' ' + getComputedStyle(e).colorScheme);
  }
  for (const e of document.querySelectorAll('button,a[href],input:not([type=hidden]),select,textarea,summary,[role=button],[role=switch],[role=tab]')) {
    if (!vis(e) || e.closest('p,li') && e.tagName === 'A') continue;        // inline text links are exempt (WCAG 2.5.8)
    if (e.getAttribute('role') === 'switch' || e.classList.contains('switch')) e.scrollIntoView({ block: 'center' });   // elementFromPoint sees only the viewport
    const r = e.getBoundingClientRect();
    if (e.getAttribute('role') === 'switch' || e.classList.contains('switch')) {   // a 51 x 31 iOS switch: its hit area is checked
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2, pts = [[cx, r.top - 6], [cx, r.bottom + 6], [r.left - 3, cy], [r.right + 3, cy]];
      if (pts.some(([x, y]) => { const h = document.elementFromPoint(x, y); return !h || !(h === e || e.contains(h)); })) out.targets.push(name(e) + ' switch hit area under 44');
      continue;
    }
    if (r.width < 44 - 0.01 || r.height < 44 - 0.01) out.targets.push(name(e) + ` ${r.width.toFixed(2)}x${r.height.toFixed(2)}`);
  }
  for (const e of document.querySelectorAll('body *')) {
    if (e.closest('svg') || !vis(e) || ![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const fs = parseFloat(getComputedStyle(e).fontSize);
    if (fs < 11) out.text.push(name(e).replace(/ ".*/, '') + ' ' + fs + 'px');
  }
  out.text = [...new Set(out.text)];
  return out;
};

async function layout(b, size) {
  const { ctx, page, errs } = await open(b, size), f = [];
  if (await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme) !== 'dark') f.push('root color-scheme is not dark');
  for (const v of VIEWS) {
    await go(page, v);
    const m = await page.evaluate(MEASURE);
    if (m.overflow > 1) f.push(`${v}: page ${m.overflow}px wider than the screen`);
    if (m.fields.length) f.push(`${v}: fields under 16px: ${m.fields.join(', ')}`);
    if (m.targets.length) f.push(`${v}: touch targets under 44: ${m.targets.join(', ')}`);
    if (m.text.length) f.push(`${v}: text under 11px: ${m.text.join(', ')}`);
    if (m.scheme.length) f.push(`${v}: native controls not dark: ${m.scheme.join(', ')}`);
  }
  await ctx.close(); return [f, errs];
}

const CHECKS = {
  layout_390x844: b => layout(b, '390x844'),
  layout_375x812: b => layout(b, '375x812'),
  async sheets_and_dialogs(b) {
    const f = [], all = [];
    let s = await open(b, '375x812');
    await s.page.click('#nav-more'); await s.page.waitForTimeout(350);
    let m = await s.page.evaluate(MEASURE);
    if (m.targets.length) f.push('More sheet targets: ' + m.targets.join(', '));
    all.push(...s.errs); await s.ctx.close();
    s = await open(b, '375x812', { anon: true });
    await s.page.evaluate(() => openModal('login')); await s.page.waitForTimeout(350);
    m = await s.page.evaluate(MEASURE);
    const box = await s.page.evaluate(() => { const r = document.querySelector('.modal-box').getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; });
    if (m.fields.length) f.push('login fields under 16px: ' + m.fields.join(', '));
    if (m.targets.filter(t => !/^a\b/.test(t)).length) f.push('login targets: ' + m.targets.join(', '));
    if (box[0] < 0 || box[1] > box[2] + 1) f.push('login sheet does not fit the screen ' + box);
    const dvh = await s.page.evaluate(() => [...document.styleSheets].flatMap(x => { try { return [...x.cssRules]; } catch (_) { return []; } }).some(r => r.media && /max-width: ?760px/.test(r.media.mediaText) && /\.modal-box[^{]*\{[^}]*92dvh/.test(r.cssText)));
    if (!dvh) f.push('dialog height not limited to the visible screen (dvh)');
    all.push(...s.errs); await s.ctx.close();
    return [f, all];
  },
  async safe_areas(b) {
    // landscape iPhone with the notch on the left and the home indicator below: content clear of both
    const f = [];
    const { ctx, page, errs } = await open(b, [844, 390]);
    const meta = await page.evaluate(() => [document.querySelector('meta[name=viewport]').content, (document.querySelector('meta[name=color-scheme]') || {}).content]);
    if (!/viewport-fit=cover/.test(meta[0])) f.push('viewport-fit=cover missing');
    if (meta[1] !== 'dark') f.push('color-scheme meta ' + meta[1]);
    let emulated = true;
    try { await (await ctx.newCDPSession(page)).send('Emulation.setSafeAreaInsetsOverride', { insets: { top: 0, left: 47, right: 47, bottom: 21 } }); }
    catch (_) { emulated = false; }
    await page.waitForTimeout(300);
    if (emulated) {
      const r = await page.evaluate(() => ({ body: [getComputedStyle(document.body).paddingLeft, getComputedStyle(document.body).paddingRight], tabs: Math.round(document.querySelector('#tabs button[data-view="chart"]').getBoundingClientRect().left),
        brand: document.querySelector('.topbar-in').getBoundingClientRect().left, overflow: document.documentElement.scrollWidth - innerWidth }));
      if (r.body[0] !== '47px' || r.body[1] !== '47px') f.push('content not inset from the notch: ' + r.body);
      if (r.tabs < 47) f.push('tab bar under the notch: ' + r.tabs);
      if (r.brand < 47) f.push('top bar under the notch: ' + r.brand);
      if (r.overflow > 1) f.push('landscape overflow ' + r.overflow);
    }
    await ctx.close();
    // portrait: the floating tab bar keeps the home indicator clear; the top bar keeps the status bar clear
    const p = await open(b, '390x844');
    let insetOk = true;
    try { await (await p.ctx.newCDPSession(p.page)).send('Emulation.setSafeAreaInsetsOverride', { insets: { top: 47, left: 0, right: 0, bottom: 34 } }); } catch (_) { insetOk = false; }
    await p.page.waitForTimeout(300);
    if (insetOk && emulated) {
      const r = await p.page.evaluate(() => ({ tabsPad: parseFloat(getComputedStyle($('tabs')).paddingBottom), barGap: innerHeight - document.querySelector('.tabs-in').getBoundingClientRect().bottom,
        top: parseFloat(getComputedStyle(document.querySelector('.topbar')).paddingTop) }));
      if (r.barGap < 34) f.push('tab bar over the home indicator: ' + r.barGap);
      if (r.top !== 47) f.push('top bar under the status bar: ' + r.top);
    } else {   // no inset emulation in this Chromium: the rules that use the insets must be there
      const css = await p.page.evaluate(() => [...document.styleSheets].flatMap(x => { try { return [...x.cssRules]; } catch (_) { return []; } }).map(r => r.cssText).join('\n'));
      for (const re of [/\.topbar \{[^}]*padding-top: env\(safe-area-inset-top\)/, /body \{[^}]*padding-left: env\(safe-area-inset-left\)/, /safe-area-inset-bottom/])
        if (!re.test(css)) f.push('missing safe-area rule ' + re);
    }
    await p.ctx.close();
    return [f, errs.concat(p.errs)];
  },
  async lesson_diagrams(b) {
    const f = [], all = [];
    for (const size of Object.keys(SIZES)) {
      const { ctx, page, errs } = await open(b, size);
      await go(page, 'learn');
      await page.evaluate(() => document.querySelectorAll('.view[data-view="learn"] details').forEach(d => { d.open = true; }));
      await page.waitForTimeout(300);
      const r = await page.evaluate(() => {
        const figs = [...document.querySelectorAll('.lfig')].filter(e => e.getBoundingClientRect().height > 0);
        let small = 0, min = 99;
        for (const fig of figs) { const svg = fig.querySelector('svg'), vb = svg.viewBox.baseVal, sc = svg.getBoundingClientRect().width / vb.width;
          for (const t of svg.querySelectorAll('text')) { const px = parseFloat(getComputedStyle(t).fontSize) * sc; min = Math.min(min, px); if (px < 9.5) small++; } }
        const outside = figs.filter(fig => fig.getBoundingClientRect().right > innerWidth + 1).length;
        return { figs: figs.length, small, min: +min.toFixed(2), outside, overflow: document.documentElement.scrollWidth - innerWidth, scrolls: figs.filter(x => x.scrollWidth > x.clientWidth).length };
      });
      if (!r.figs) f.push(size + ': no diagrams found');
      if (r.small) f.push(`${size}: ${r.small} diagram labels under 9.5px on screen (smallest ${r.min}px)`);
      if (r.outside || r.overflow > 1) f.push(`${size}: diagrams push the page sideways ${JSON.stringify(r)}`);
      all.push(...errs); await ctx.close();
    }
    return [f, all];
  },
  async chart_fits_and_resizes(b) {
    const { ctx, page, errs } = await open(b, '390x844'), f = [];
    await page.click('#tabs button[data-view="chart"]'); await page.waitForTimeout(500);
    const at = () => page.evaluate(() => { const c = $('chart').getBoundingClientRect(), k = document.querySelector('.chart-card').getBoundingClientRect(); return [Math.round(c.width), Math.round(k.width), Math.round(c.right), innerWidth]; });
    let r = await at();
    if (r[2] > r[3] || r[0] < r[1] - 2) f.push('chart at 390: ' + r);
    await page.setViewportSize({ width: 375, height: 812 }); await page.waitForTimeout(600);
    r = await at();
    if (r[2] > r[3] || r[0] < r[1] - 2) f.push('chart after resize to 375: ' + r);
    if (await page.evaluate(() => document.documentElement.scrollWidth - innerWidth) > 1) f.push('overflow after resize');
    const portrait = await page.evaluate(() => $('chart').getBoundingClientRect().height / innerHeight);
    if (portrait < .40 || portrait > .55) f.push('portrait chart is not near half-screen: ' + portrait);
    await page.setViewportSize({width:844,height:390}); await page.waitForTimeout(600);
    const landscape = await page.evaluate(() => {
      const c=$('chart').getBoundingClientRect(), ticker=document.querySelector('.ticker-card').getBoundingClientRect();
      return {ratio:c.width/innerWidth,height:c.height,above:c.top<ticker.top,view:document.body.dataset.view,overflow:document.documentElement.scrollWidth-innerWidth};
    });
    if (landscape.ratio<.90 || landscape.height<240 || !landscape.above || landscape.view!=='chart' || landscape.overflow>1) f.push('landscape chart ' + JSON.stringify(landscape));
    await page.setViewportSize({width:390,height:844}); await page.waitForTimeout(600);
    if (await page.evaluate(() => document.body.dataset.view) !== 'chart') f.push('rotation changed the chart view');
    await ctx.close(); return [f, errs];
  },
  async loading_state_then_content(b) {
    const { ctx, page, errs } = await open(b, '375x812', { journalDelay: 2500, wait: 600, hash: '#lab' }), f = [];
    if (!(await page.evaluate(() => !!document.querySelector('#lab-out .skel')))) f.push('no loading skeleton while the journal loads');
    if (!(await until(page, () => !document.querySelector('#lab-out .skel') && /Дүрэм v3/.test($('lab-out').textContent), null, 6000))) f.push('journal content never replaced the skeleton');
    await ctx.close(); return [f, errs];
  },
  async retry_journal(b) {
    const o = { journal: 'down' }, { ctx, page, errs } = await open(b, '375x812', o), f = [];
    await go(page, 'history');
    const btn = '#jx-out [data-act="journal-retry"]';
    if (!(await page.$(btn))) f.push('no retry on the journal error');
    else {
      const sz = await page.evaluate(s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.width, r.height]; }, btn);
      if (sz[1] < 44) f.push('retry button ' + sz);
      if (!(await text(page, '#jx-out')).includes('Журнал ачаалсангүй')) f.push('error text');
      o.journal = 'up'; const before = o.hits.journal;
      await page.click(btn);
      if (!(await until(page, () => document.querySelectorAll('.jx-table tbody tr').length > 0))) f.push('retry did not load the journal');
      if (o.hits.journal !== before + 1) f.push('retry fetched the journal ' + (o.hits.journal - before) + ' times');
      await go(page, 'lab');
      if ((await text(page, '#lab-out')).includes('ачаалсангүй')) f.push('Strategy Lab still shows the error');
    }
    await ctx.close(); return [f, errs];
  },
  async retry_analysis_on_home(b) {
    const o = { analyze: 'down' }, { ctx, page, errs } = await open(b, '390x844', o), f = [];
    await go(page, 'home');
    const btn = '#h-sig [data-act="reload-data"]';
    if (!(await page.$(btn))) f.push('no retry on Нүүр when the analysis fails: ' + (await text(page, '#h-sig')).slice(0, 80));
    else {
      o.analyze = 'up';
      await page.click(btn);
      if (!(await until(page, () => /WAIT/.test($('h-sig').textContent) && !document.querySelector('#h-sig [data-act="reload-data"]')))) f.push('retry did not bring the analysis back: ' + (await text(page, '#h-sig')).slice(0, 80));
    }
    await ctx.close(); return [f, errs];
  },
  async retry_chart(b) {
    const o = { price: 'down' }, { ctx, page, errs } = await open(b, '375x812', o), f = [];
    await page.click('#tabs button[data-view="chart"]'); await page.waitForTimeout(400);
    const shown = () => page.evaluate(() => { const r = $('chart-retry').getBoundingClientRect(); return r.height > 0 && r.width > 0 ? [r.width, r.height] : null; });
    const sz = await shown();
    if (!sz) f.push('no retry under the chart after the load failed: ' + await text(page, '#message'));
    else {
      if (sz[1] < 44) f.push('chart retry ' + sz);
      o.price = 'up';
      await page.click('#chart-retry');
      if (!(await until(page, () => $('chart-retry').getBoundingClientRect().height === 0 && !$('message').textContent))) f.push('retry did not clear the error: ' + await text(page, '#message'));
    }
    await ctx.close(); return [f, errs.filter(e => !/API response/.test(e))];
  },
  async tab_scroll_position(b) {
    const { ctx, page, errs } = await open(b, '390x844'), f = [];
    await page.click('#tabs button[data-view="history"]'); await page.waitForTimeout(400);
    await page.evaluate(() => window.scrollTo(0, 700)); await page.waitForTimeout(150);
    const y0 = await page.evaluate(() => window.scrollY);
    if (y0 < 300) f.push('journal too short to test scrolling: ' + y0);
    await page.click('#tabs button[data-view="analysis"]'); await page.waitForTimeout(400);
    if (await page.evaluate(() => window.scrollY) !== 0) f.push('a new section did not open at the top');
    await page.click('#tabs button[data-view="history"]'); await page.waitForTimeout(400);
    const y1 = await page.evaluate(() => window.scrollY);
    if (Math.abs(y1 - y0) > 2) f.push(`journal scroll not kept: ${y0} -> ${y1}`);
    await page.click('#tabs button[data-view="history"]'); await page.waitForTimeout(300);
    if (await page.evaluate(() => window.scrollY) !== 0) f.push('tapping the open tab did not scroll to the top');
    const cur = await page.evaluate(() => [document.body.dataset.view, document.querySelector('#tabs button[data-view="history"]').getAttribute('aria-current'), location.hash]);
    if (cur[0] !== 'history' || cur[1] !== 'page' || cur[2] !== '#history') f.push('tab state ' + cur);
    await ctx.close(); return [f, errs];
  },
  async desktop_unchanged(b) {
    // the phone rules stay on the phone: the desktop keeps its compact controls and its layout
    const { ctx, page, errs } = await open(b, [1440, 900]), f = [];
    await go(page, 'history');
    const r = await page.evaluate(() => ({ filter: getComputedStyle($('jx-sym')).fontSize, icon: Math.round($('refresh-btn').getBoundingClientRect().width),
      side: Math.round($('tabs').getBoundingClientRect().width), pad: getComputedStyle(document.body).paddingLeft, overflow: document.documentElement.scrollWidth - innerWidth }));
    // the sidebar layout pads the body by the sidebar's width (224px): content must start right of it
    const main = await page.evaluate(() => Math.round(document.querySelector('.view:not([hidden])').getBoundingClientRect().left));
    if (r.filter !== '12px' || r.icon !== 36 || r.side !== 224 || r.pad !== '224px' || r.overflow > 1 || main < 224) f.push('desktop changed ' + JSON.stringify(r) + ' content at ' + main);
    // Minimal Premium: neutral chrome, three compact data cards in one row above a full-width chart.
    await go(page, 'chart'); await page.waitForTimeout(420);
    const premium = await page.evaluate(() => {
      const box = s => document.querySelector(s).getBoundingClientRect();
      const metrics = ['.ticker-card','#signal-card','#trend-card'].map(box);
      const chart = box('.chart-card'), layout = box('.layout'), canvas = box('#chart');
      const css = getComputedStyle(document.querySelector('.chart-card'));
      const color = getComputedStyle(document.documentElement);
      return { row: metrics.every(x => Math.abs(x.top - metrics[0].top) < 2),
        above: metrics.every(x => x.bottom < chart.top), chartWide: Math.abs(chart.width-layout.width)<2,
        canvasFill: Math.abs(canvas.width-chart.width)<3,
        chartMotion: css.animationName, chartTransform: css.transform,
        neutral: color.getPropertyValue('--accent').trim() === '#eeeeef' && color.getPropertyValue('--wait').trim() === '#a3a7ae' };
    });
    if (!premium.row || !premium.above || !premium.chartWide || !premium.canvasFill || !premium.neutral ||
        premium.chartMotion !== 'none' || premium.chartTransform !== 'none') f.push('minimal desktop layout ' + JSON.stringify(premium));
    await ctx.close(); return [f, errs];
  },
};

(async () => {
  const b = await chromium.launch();
  let bad = 0;
  for (const [name, fn] of Object.entries(CHECKS)) {
    let fail, errs;
    try { [fail, errs] = await fn(b); } catch (e) { fail = ['threw: ' + e.message]; errs = []; }
    if (errs.length) fail.push('page errors: ' + errs.join(' | '));
    if (fail.length) bad++;
    console.log(JSON.stringify({ name, ok: !fail.length, fail }));
  }
  await b.close();
  process.exit(bad ? 1 : 0);
})();
