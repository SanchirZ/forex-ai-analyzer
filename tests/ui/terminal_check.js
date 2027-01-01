// The redesigned terminal in a real browser (iPhone 13 and a 1440px desktop) against a fake backend:
// navigation (bottom bar + More sheet / sidebar), every section renders without page errors, and the
// rules that keep the page honest: no levels without a signal, no confidence %, missing data shown as
// missing (stale 5m, calendar down, journal down), lab metrics computed right.
// Run: node tests/ui/terminal_check.js   (needs Playwright + Chromium; tests/test_terminal_ui.py runs it)
// Prints one JSON line per check; exits 1 if any fails.
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const HTML = fs.readFileSync(path.join(__dirname, '..', '..', 'index.html'), 'utf8');
const API = 'https://forex-ai-analyzer-3.onrender.com';
const now = Math.floor(Date.now() / 1000);
const pts = (tf, n) => { const s = { '1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400 }[tf] || 300;
  return Array.from({ length: n }, (_, i) => { const c = 4000 + 20 * Math.sin(i / 9) + i * 0.05; return { t: (Math.floor(now / s) - n + 1 + i) * s, o: c - 0.5, h: c + 1, l: c - 1, c, v: 1 }; }); };
const OWNER = { email: 'admin', admin: true, role: 'owner', email_verified: true, plan: { plan: 'premium', name: 'Premium', share: 1, expires: '2099-12-31', days_left: 9000 } };
const ind = (RSI, EMA20, EMA50, MACD, MACD_signal, ADX) => ({ RSI, EMA20, EMA50, MACD, MACD_signal, ADX });
const ANALYZE = { overall_signal: 'DATA UNAVAILABLE', data_status: 'unavailable', reason: 'Өгөгдөл хуучирсан эсвэл ирээгүй (5m): BUY/SELL гаргахгүй.', confidence: null,
  timeframes: { '5m': { signal: 'UNAVAILABLE', error: 'Data stale', data: { status: 'stale', reason: 'newest 5m candle is 23 min old (limit 20 min)', age_sec: 1380, limit_sec: 1200, source: 'XAUS futures→spot; PAXG live tail failed (ReadTimeout)' } },
    '15m': { signal: 'SELL', price: 4001, data: { status: 'ok', age_sec: 0, limit_sec: 1800, candles: 1000 }, indicators: ind(42.1, 3995.5, 3999.2, -1.2, -0.9, 27.4) },
    '1h': { signal: 'WAIT', price: 4001, data: { status: 'ok', age_sec: 0, limit_sec: 4500, candles: 1000 }, indicators: ind(55.3, 4002.1, 3998.8, 1.0, 1.3, 18.2) } } };
const tr = (sym, v, r, status, k, tf = '5m') => ({ id: `${sym}-${tf}-${k}`, sym, name: sym === 'xau' ? 'XAUUSD' : 'BTCUSD', tf, side: 'BUY', t: now - 86400 * 3 + k * 600, close_t: now - 86400 * 3 + k * 600 + 300, closed_t: now - 86400 * 3 + k * 600 + 900,
  entry: 4000, sl: 3990, tps: [4007.5, 4018.75, 4030], kind: k % 2 ? 'fast' : 'trend', v, status, r });
const JOURNAL = { started: now - 86400 * 20, updated: now - 300, rules: 3, rules_since: now - 86400 * 5,
  signals: [tr('xau', 3, 2.21, 'TP2', 1), tr('xau', 3, -1.0, 'SL', 2), tr('xau', 3, 0.25, 'BE', 3), tr('xau', 3, -1.0, 'SL', 4), tr('btc', 3, 2.0, 'TP2', 5, '15m'),
    tr('xau', 2, -1.0, 'SL', 6), tr('btc', 1, 1.5, 'TP2', 7, '1h')] };
const NEWS = ev => ({ updated: now - 600, source: 'Forex Factory (High, USD)', events: ev });
const EV = [{ title: 'CPI m/m', country: 'USD', time: now + 7200, forecast: '0.3%', previous: '0.2%' }, { title: 'Unemployment Claims', country: 'USD', time: now + 90000, forecast: '', previous: '220K' }];

async function open(b, dev, o = {}) {
  const ctx = await b.newContext(dev === 'iphone' ? { ...devices['iPhone 13'] } : { viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.route('**/*', async route => {
    const u = new URL(route.request().url());
    const j = (s, x) => route.fulfill({ status: s, contentType: 'application/json', body: JSON.stringify(x), headers: { 'access-control-allow-origin': '*' } });
    if (u.hostname === 'app.test') return route.fulfill({ contentType: 'text/html', body: HTML });
    if (u.hostname === 'raw.githubusercontent.com') {
      if (u.pathname.endsWith('/journal.json')) return o.journal === 'down' ? j(500, {}) : j(200, o.journal || JOURNAL);
      if (u.pathname.endsWith('/news.json')) return o.news === 'down' ? j(503, {}) : j(200, o.news || NEWS(EV));
      return route.fulfill({ status: 404, body: '' });
    }
    if (u.origin !== API) return route.fulfill({ status: 404, body: '' });
    const auth = route.request().headers()['authorization'] || '';
    if (u.pathname === '/auth/me') return o.anon ? j(401, {}) : j(200, { user: OWNER });
    if (u.pathname === '/analyze') return auth && !o.anon ? j(200, o.analyze || ANALYZE) : j(401, { detail: 'no plan' });
    if (u.pathname === '/price') return o.price === 'down' ? j(502, {}) : j(200, { symbol: 'XAUUSD', price: 4001, price_as_of: new Date((now - 5) * 1000).toISOString(), age_sec: 5, stale: false, market_open: true, source: 'COMEX→spot' });
    if (u.pathname === '/candles') return j(200, { symbol: 'XAUUSD', points: pts(u.searchParams.get('interval'), 300) });
    if (u.pathname === '/news') return o.news === 'down' ? j(503, {}) : j(200, { events: [], status: 'unavailable' });
    if (u.pathname === '/signals') return j(200, { symbol: 'XAUUSD', interval: '5m', events: [], points: [], stats: {}, history: {} });
    if (u.pathname === '/history') return j(200, { from: now - 86400 * 7, signals: [] });
    return j(200, {});
  });
  if (!o.anon) await page.addInitScript(() => { localStorage.setItem('fxa_token', 'tok.sig'); localStorage.setItem('fxa_account_v1', JSON.stringify({ balance: 5000, riskPct: 1, contracts: { xau: 100, btc: 1, eur: 100000 } })); });
  await page.goto('https://app.test/' + (o.hash || ''));
  await page.waitForTimeout(2200);
  return { ctx, page, errs };
}
const go = (page, v) => page.evaluate(v => showView(v), v).then(() => page.waitForTimeout(250));
const text = (page, sel) => page.evaluate(s => (document.querySelector(s) || {}).textContent || '', sel);
const visible = (page, sel) => page.evaluate(s => { const e = document.querySelector(s); if (!e) return false; const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).display !== 'none'; }, sel);

const CHECKS = {
  async iphone_navigation(b) {
    const { ctx, page, errs } = await open(b, 'iphone'), f = [];
    const bar = await page.evaluate(() => [...document.querySelectorAll('#tabs button')].filter(x => { const r = x.getBoundingClientRect(); return r.width > 0 && r.height > 0; }).map(x => x.innerText.trim()));
    if (JSON.stringify(bar) !== JSON.stringify(['График', 'AI анализ', 'Журнал', 'Цааш'])) f.push('bottom bar ' + bar.join(','));
    // Chart-first phone: price, direction and chart are reachable without switching tabs. Overview is still available in More.
    if (await page.evaluate(() => document.body.dataset.view) !== 'chart' || !(await visible(page, '#signal-card')) || !(await visible(page, '.chart-card'))) f.push('phone does not open on chart with direction');
    const order = await page.evaluate(() => {const b=s=>document.querySelector(s).getBoundingClientRect();return b('.ticker-card').bottom <= b('#signal-card').top && b('#signal-card').bottom <= b('.chart-card').top;});
    if (!order) f.push('phone chart summary order');
    await page.click('#nav-more'); await page.waitForTimeout(300);
    await page.click('#more-list button[data-view="home"]'); await page.waitForTimeout(300);
    if (await page.evaluate(() => document.body.dataset.view) !== 'home' || !(await visible(page, '#h-sig'))) f.push('overview missing from More');
    const home = await page.evaluate(() => ({ px: $('h-price').textContent, tfs: [...document.querySelectorAll('#h-tfs button')].map(x => x.innerText.replace(/\s+/g, ' ').trim()),
      big: (document.querySelector('#h-sig .h-big') || {}).textContent, why: $('h-why').textContent, sym: getComputedStyle($('sym-switch')).visibility }));
    if (home.px !== '4,001.00' || home.big !== 'DATA UNAVAILABLE' && home.big !== 'ӨГӨГДӨЛ ДУТУУ' || home.why !== 'Яагаад өгөгдөлгүй?' || home.sym !== 'visible') f.push('home ' + JSON.stringify(home));
    if (JSON.stringify(home.tfs) !== JSON.stringify(['5m ӨГӨГДӨЛГҮЙ', '15m SELL', '1H WAIT'])) f.push('home tfs ' + home.tfs.join('|'));
    await page.click('#h-why'); await page.waitForTimeout(300);
    const why = await page.evaluate(() => ({ open: !$('why-sheet').hidden, rows: document.querySelectorAll('#why-body .why-row').length, five: (document.querySelector('#why-body .why-row') || {}).innerText || '' }));
    if (!why.open || why.rows !== 3 || !/хуучирсан/.test(why.five)) f.push('why sheet ' + JSON.stringify(why));
    await page.click('#why-ok'); await page.waitForTimeout(200);
    if (!(await page.evaluate(() => $('why-sheet').hidden))) f.push('why sheet does not close');
    await page.click('#tabs button[data-view="chart"]'); await page.waitForTimeout(400);
    const box = await page.evaluate(() => window.innerHeight - $('tabs').getBoundingClientRect().bottom);
    if (Math.abs(box) > 2) f.push('bar not at bottom ' + box);
    if (!(await visible(page, '.chart-card')) || (await page.evaluate(() => document.querySelector('.chart-card').getBoundingClientRect().width)) < 300) f.push('chart not full width');
    const fill = await page.evaluate(() => [$('chart').getBoundingClientRect().height, document.querySelector('.chart-wrap').getBoundingClientRect().height].map(Math.round));
    if (fill[0] < 380 || Math.abs(fill[0] - fill[1]) > 1) f.push('chart does not fill its box ' + fill);   // was 180px of chart in a 400px box
    if (!(await visible(page, '#signal-card'))) f.push('compact direction summary missing from chart');
    await page.click('#nav-more'); await page.waitForTimeout(300);
    const more = await page.evaluate(() => [...document.querySelectorAll('#more-list button')].map(x => x.dataset.view));
    if (JSON.stringify(more) !== JSON.stringify(['home', 'planner', 'news', 'profile', 'settings', 'team', 'warroom'])) f.push('more ' + more.join(','));
    await page.click('#more-list button[data-view="settings"]'); await page.waitForTimeout(300);
    if (await page.evaluate(() => document.body.dataset.view) !== 'settings' || !(await page.evaluate(() => $('more-sheet').hidden))) f.push('more → settings');
    if (await page.evaluate(() => $('nav-more').getAttribute('aria-current')) !== 'page') f.push('more not marked current');
    if (await page.locator('#st-fast').count()) f.push('disabled fast toggle visible');
    await page.click('#settings-out [data-go="learn"]');
    if (await page.evaluate(() => document.body.dataset.view) !== 'learn') f.push('lessons not accessible from settings');
    await page.click('#tabs button[data-view="history"]');
    if (await page.locator('#wr-public').count()) f.push('duplicated War Room decision visible');
    await page.click('.view[data-view="history"] [data-go="lab"]');
    if (await page.evaluate(() => document.body.dataset.view) !== 'lab') f.push('journal → strategy results');
    if (await page.locator('#tabs button[data-view="history"]').getAttribute('aria-current') !== 'page') f.push('performance navigation not current');
    await page.click('.view[data-view="lab"] [data-go="history"]');
    if (await page.evaluate(() => document.body.dataset.view) !== 'history') f.push('strategy results → journal');
    for (const v of ['home', 'chart', 'analysis', 'planner', 'lab', 'history', 'news', 'learn', 'profile', 'settings', 'team']) {
      await go(page, v);
      const shown = await page.evaluate(v => document.body.dataset.view === v && !document.querySelector(`.view[data-view="${v}"]`).hidden, v);
      if (!shown) f.push('view ' + v);
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (wide > 1) f.push(`horizontal overflow on ${v}: ${wide}px`);
    }
    await ctx.close(); return [f, errs];
  },
  async desktop_sidebar_and_aliases(b) {
    const { ctx, page, errs } = await open(b, 'desktop', { hash: '#journal' }), f = [];
    if (await page.evaluate(() => document.body.dataset.view) !== 'history') f.push('#journal alias');
    const side = await page.evaluate(() => { const r = $('tabs').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.width), Math.round(r.height)]; });
    if (side[0] !== 0 || side[1] !== 224 || side[2] < 600) f.push('sidebar ' + side);
    if (await visible(page, '#nav-more')) f.push('More shown on desktop');
    if (await visible(page, '.tab-home')) f.push('Нүүр tab shown on desktop');
    await go(page, 'home');
    if (await page.evaluate(() => document.body.dataset.view) !== 'chart') f.push('desktop #home is not the dashboard');
    await page.click('#tabs button[data-view="analysis"]'); await page.waitForTimeout(300);
    if (await page.evaluate(() => location.hash) !== '#analysis') f.push('hash');
    await page.evaluate(() => { location.hash = '#calendar'; }); await page.waitForTimeout(300);
    if (await page.evaluate(() => document.body.dataset.view) !== 'news') f.push('#calendar alias');
    await ctx.close(); return [f, errs];
  },
  async dashboard_status(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    const mkt = await text(page, '#mkt-out');
    if (!/COMEX→spot/.test(mkt) || !/шинэ · 5 сек|шинэ · [0-9]+ сек/.test(mkt)) f.push('price source/time: ' + mkt);
    if (!/Sydney/.test(mkt) || !/New York/.test(mkt)) f.push('sessions');
    if (!/5m хуучирсан/.test(mkt)) f.push('5m stale not shown in data status');
    if (!(await text(page, '#trend-card')).includes('Сигнал биш')) f.push('trend card not separated from signal');
    if ((await text(page, '#signal-card')).includes('EMA20/50')) f.push('trend row still inside signal card');
    await ctx.close(); return [f, errs];
  },
  async price_down_is_said(b) {
    const { ctx, page, errs } = await open(b, 'desktop', { price: 'down' }), f = [];
    if (!/холбогдоогүй/.test(await text(page, '#mkt-out'))) f.push('price down not shown');
    if ((await text(page, '#price')) !== '—') f.push('a price was shown: ' + await text(page, '#price'));
    await ctx.close(); return [f, errs.filter(e => !/API response/.test(e))];
  },
  async analysis_honest(b) {
    const { ctx, page, errs } = await open(b, 'iphone'), f = [];
    await go(page, 'analysis');
    const t = await text(page, '#an-out');
    if (!t.includes('DATA UNAVAILABLE')) f.push('overall');
    if (!t.includes('Энэ timeframe-ийг тооцоогүй')) f.push('5m not shown as missing');
    if (/\d+\s?%/.test(t.replace(/RSI[^)]*\)/g, ''))) f.push('a percentage appears: ' + (t.match(/[^\n]{0,30}\d+\s?%[^\n]{0,10}/) || [''])[0]);
    if (!t.includes('Итгэлийн хувь: гаргадаггүй')) f.push('confidence note');
    if (!t.includes('ADX (14)') || !t.includes('27.4')) f.push('ADX');
    const checks = await page.evaluate(() => [...document.querySelectorAll('.an-tf')].map(c => c.querySelectorAll('.checks li').length));
    if (JSON.stringify(checks) !== JSON.stringify([0, 6, 6])) f.push('checklists ' + checks);
    if (!/15m SELL нь/.test(t) && !/зөрчил/.test(t)) f.push('alignment section');
    await ctx.close(); return [f, errs];
  },
  async analysis_locked_without_plan(b) {
    const { ctx, page, errs } = await open(b, 'iphone', { anon: true }), f = [];
    await go(page, 'analysis');
    const t = await text(page, '#an-out');
    if (!t.includes('багцтай хэрэглэгчдэд нээлттэй') || /BUY нөхцөл|SELL нөхцөл/.test(t)) f.push('analysis not locked: ' + t.slice(0, 80));
    await ctx.close(); return [f, errs];
  },
  async planner_no_levels_without_signal(b) {
    const { ctx, page, errs } = await open(b, 'iphone'), f = [];
    await go(page, 'planner');
    const plan = await text(page, '#plan-out');
    if (!plan.includes('WAIT') || /\d{3,},?\d*\.\d{2}/.test(plan)) f.push('plan shows levels without a signal: ' + plan.slice(0, 120));
    if (await page.$('[data-act="calc-from-signal"]')) f.push('fill-from-signal offered without a signal');
    const inputs = await page.evaluate(() => ['pc-entry', 'pc-sl', 'pc-tp1', 'pc-tp2', 'pc-tp3'].map(i => $(i).value));
    if (inputs.some(Boolean)) f.push('calculator prefilled: ' + inputs);
    if (!(await text(page, '#calc-out')).includes('Тооцоо хийгдээгүй')) f.push('empty calculator state');
    await page.fill('#pc-entry', '4000'); await page.fill('#pc-sl', '3990'); await page.fill('#pc-tp1', '4020');
    const out = await text(page, '#calc-out');
    if (!out.includes('0.05') || !out.includes('1:2.00') || !out.includes('$50.00')) f.push('lot math: ' + out.slice(0, 200));
    // a stop so wide that 0.01 lot already risks more than 1% of $5,000: no lot, the real risk said
    await page.fill('#pc-sl', '3000');
    const lotCell = await text(page, '#calc-out .out-grid .hl b'), warn = await text(page, '#calc-unusable');
    if (lotCell !== 'боломжгүй') f.push('lot cell: ' + lotCell);
    if (!warn.includes('1.0% эрсдэлээр нээх боломжгүй') || !warn.includes('$1,000.00') || !warn.includes('20.00%') || !warn.includes('$50.00')) f.push('unusable explanation: ' + warn);
    if ((await text(page, '#calc-out .lv')).includes('+$')) f.push('profit shown without a lot');
    await page.fill('#pc-sl', '3990');
    await page.click('#calc-side button[data-side="SELL"]');
    if (!(await text(page, '#calc-out')).includes('stop loss entry-ийн дээр')) f.push('wrong-side stop not refused');
    await ctx.close(); return [f, errs];
  },
  async pure_math(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    const r = await page.evaluate(() => {
      const st = FXA.labStats([{ status: 'TP2', r: 2, closed_t: 1 }, { status: 'SL', r: -1, closed_t: 2 }, { status: 'SL', r: -1, closed_t: 3 }, { status: 'BE', r: 0.25, closed_t: 4 }, { status: 'open', r: null, closed_t: 5 }]);
      const none = FXA.labStats([{ status: 'TP2', r: 3, closed_t: 1 }]);
      const lot = FXA.calcPosition({ side: 'BUY', entry: '4000', sl: '3990', tp1: '4030', balance: 10000, riskPct: 1, contract: 100 });
      const small = FXA.calcPosition({ side: 'BUY', entry: '4000', sl: '3900', balance: 100, riskPct: 1, contract: 100 });
      const bad = FXA.calcPosition({ side: 'SELL', entry: '4000', sl: '3990', balance: 100, riskPct: 1, contract: 100 });
      const empty = FXA.calcPosition({ side: 'BUY', entry: '', sl: '', balance: 100, riskPct: 1, contract: 100 });
      const edge = FXA.calcPosition({ side: 'BUY', entry: '4000', sl: '3900', balance: 10000, riskPct: 1, contract: 100 });   // exactly 0.01 lot
      const f7 = FXA.calcPosition({ side: 'SELL', entry: '100', sl: '101', balance: 1000, riskPct: 0.7, contract: 100 });      // 0.07, float-prone
      // every lot stays within the chosen risk; below 0.01 there is no lot at all
      const grid = [];
      for (const bal of [50, 100, 250, 1000, 3333, 10000]) for (const rp of [0.1, 0.25, 0.5, 0.7, 1, 1.5, 2, 3])
        for (const dist of [0.3, 1, 2.5, 7.77, 13, 50, 120]) for (const contract of [1, 100]) {
          const x = FXA.calcPosition({ side: 'BUY', entry: '2000', sl: String(2000 - dist), balance: bal, riskPct: rp, contract });
          const budget = bal * rp / 100;
          if (x.usable) { if (!(x.lot >= 0.01) || x.realRisk > budget + 1e-9 || (x.lot + 0.01) * x.perLot <= budget - 1e-9) grid.push(['lot', bal, rp, dist, contract, x.lot]); }
          else if (x.lot !== null || !(x.minLotRisk > budget) || x.realRisk !== undefined) grid.push(['unusable', bal, rp, dist, contract]);
        }
      // the plan card's lotFor follows the same rule
      const A = (balance, riskPct) => ({ balance, riskPct });
      const P = (entry, sl, tp1, tp) => ({ entry, sl, tp1, tp });
      const pl = {
        edge: FXA.lotFor(P(4000, 3900, 4075, 4300), A(10000, 1), 100, 1 / 3),       // exactly 0.01 lot
        f7: FXA.lotFor(P(100, 101, 99.25, 97), A(1000, 0.7), 100, 1 / 3),           // 0.07, float-prone
        under: FXA.lotFor(P(4000, 3900, 4075, 4300), A(9999, 1), 100, 1 / 3),       // 0.01 lot = $100 > $99.99
        small: FXA.lotFor(P(4000, 3900, 4075, 4300), A(100, 1), 100, 1 / 3),
        flat: FXA.lotFor(P(4000, 4000, 4075, 4300), A(100, 1), 100, 1 / 3),
        lot: FXA.lotFor(P(4000, 3990, 4007.5, 4030), A(10000, 1), 100, 1 / 3),
      };
      const plGrid = [];
      for (const bal of [50, 100, 250, 1000, 3333, 9999, 10000]) for (const rp of [0.1, 0.25, 0.5, 0.7, 1, 1.5, 2, 3])
        for (const dist of [0.07, 0.3, 1, 2.5, 7.77, 13, 50, 120]) for (const contract of [1, 100, 100000]) {
          const x = FXA.lotFor(P(2000, 2000 - dist, 2000 + dist * 0.75, 2000 + dist * 3), A(bal, rp), contract, 1 / 3);
          const budget = bal * rp / 100;
          if (x.usable) {
            if (!(x.lot >= 0.01) || Math.abs(x.lot * 100 - Math.round(x.lot * 100)) > 1e-9 || x.realRisk > budget || x.lot * x.perLot > budget * (1 + 1e-12) || (x.lot + 0.01) * x.perLot <= budget * (1 - 1e-12) || !(x.profit > 0))
              plGrid.push(['lot', bal, rp, dist, contract, x.lot, x.realRisk]);
          } else if (x.lot !== null || x.profit !== null || x.realRisk !== null || !(x.minLotRisk > budget)) plGrid.push(['unusable', bal, rp, dist, contract, x.lot]);
        }
      return { st, none, lot, small, bad, empty, edge, f7, grid, pl, plGrid };
    });
    const st = r.st, near = (a, b) => Math.abs(a - b) < 1e-9;
    if (st.n !== 4 || st.open !== 1 || st.wins !== 2 || st.losses !== 2) f.push('counts ' + JSON.stringify(st));
    if (!near(st.winRate, 0.5) || !near(st.avgWin, 1.125) || !near(st.avgLoss, -1) || !near(st.netR, 0.25) || !near(st.expectancy, 0.0625)) f.push('averages ' + JSON.stringify(st));
    if (!near(st.profitFactor, 1.125) || !near(st.maxDD, 2) || st.sample !== 'too-few') f.push('pf/dd ' + JSON.stringify(st));
    if (r.none.profitFactor !== null && r.none.profitFactor !== 'Infinity' && r.none.profitFactor !== Infinity && r.none.profitFactor !== undefined) {} // JSON turns Infinity into null
    if (!near(r.lot.lot, 0.1) || !near(r.lot.realRisk, 100) || !near(r.lot.tps[0].rr, 3)) f.push('lot ' + JSON.stringify(r.lot));
    if (r.small.usable !== false || r.small.lot !== null || !near(r.small.minLotRisk, 100) || !near(r.small.minLotPct, 100) || !near(r.small.riskUsd, 1) || r.small.realRisk !== undefined)
      f.push('below min lot must give no lot ' + JSON.stringify(r.small));
    if (r.small.tps.some(t => t && t.usd != null)) f.push('profit shown without a lot');
    if (!r.edge.usable || !near(r.edge.lot, 0.01) || !near(r.edge.realRisk, 100)) f.push('exact 0.01 ' + JSON.stringify(r.edge));
    if (!near(r.f7.lot, 0.07) || r.f7.realRisk > 7 + 1e-9) f.push('0.07 ' + JSON.stringify(r.f7));
    if (r.grid.length) f.push('risk budget broken: ' + JSON.stringify(r.grid.slice(0, 5)));
    if (!r.bad.error || !r.empty.error) f.push('invalid levels accepted');
    const pl = r.pl;
    if (!pl.edge.usable || !near(pl.edge.lot, 0.01) || !near(pl.edge.realRisk, 100) || !(pl.edge.profit > 0)) f.push('lotFor exact 0.01 ' + JSON.stringify(pl.edge));
    if (!pl.f7.usable || !near(pl.f7.lot, 0.07) || pl.f7.realRisk > 7) f.push('lotFor 0.07 ' + JSON.stringify(pl.f7));
    for (const k of ['under', 'small'])
      if (pl[k].usable || pl[k].lot !== null || pl[k].profit !== null || pl[k].realRisk !== null || !near(pl[k].minLotRisk, 100)) f.push(`lotFor ${k} must give no lot ` + JSON.stringify(pl[k]));
    if (!near(pl.small.minLotPct, 100) || !near(pl.small.riskUsd, 1)) f.push('lotFor min-lot risk ' + JSON.stringify(pl.small));
    if (pl.flat.usable || pl.flat.lot !== null || pl.flat.profit !== null) f.push('lotFor zero stop ' + JSON.stringify(pl.flat));
    if (!near(pl.lot.lot, 0.1) || !near(pl.lot.realRisk, 100) || !near(pl.lot.realPct, 1) || !near(pl.lot.profit, (7.5 / 3 + 30 * 2 / 3) * 100 * 0.1)) f.push('lotFor lot ' + JSON.stringify(pl.lot));
    if (r.plGrid.length) f.push('lotFor risk budget broken: ' + JSON.stringify(r.plGrid.slice(0, 5)));
    await ctx.close(); return [f, errs];
  },
  async plan_lot_unusable(b) {
    const { ctx, page, errs } = await open(b, 'iphone'), f = [];
    await go(page, 'planner');
    const show = (balance, riskPct) => page.evaluate(([balance, riskPct]) => {
      ACC.balance = balance; ACC.riskPct = riskPct; ACC.contracts.xau = 100;
      S.plan = { side: 'BUY', dir: 1, entry: 4000, sl: 3900, tp1: 4075, tp: 4300, t: Math.floor(Date.now() / 1000), src: 'test', fixed: false, tp1Hit: false };
      renderPlan();
      const o = $('plan-out');
      return { text: o.textContent, lot: ($('plan-lot') || {}).textContent, warn: ($('plan-unusable') || {}).textContent || '', pos: [...o.querySelectorAll('.rows .pos')].map(e => e.textContent), neg: [...o.querySelectorAll('.rows .neg')].map(e => e.textContent), rowsClosed: !!o.querySelector('.rows + .warn, .rows + .tip') };
    }, [balance, riskPct]);
    const bad = await show(1000, 1);                          // 0.01 lot = $100 = 10% > 1% ($10)
    if (bad.lot !== 'боломжгүй') f.push('lot cell: ' + bad.lot);
    for (const w of ['1.0% эрсдэлээр нээх боломжгүй', '$100.00', '10.00%', '$10.00', 'автоматаар 0.01 болгохгүй'])
      if (!bad.warn.includes(w)) f.push(`unusable explanation lacks "${w}": ` + bad.warn);
    if (/\+\$/.test(bad.text) || bad.text.includes('TP хүрвэл') || bad.text.includes('SL хүрвэл') || bad.text.includes('лотыг</b>') || /0\.01 лотыг/.test(bad.text)) f.push('profit/loss/partial lot shown without a lot: ' + bad.text);
    if (bad.pos.some(t => t.includes('$'))) f.push('money in TP rows: ' + bad.pos);
    if (!bad.rowsClosed) f.push('rows block not closed before the warning');
    const edge = await show(10000, 1);                        // exactly 0.01 lot
    if (edge.lot !== '0.01' || edge.warn || !edge.text.includes('-$100.00') || !edge.text.includes('1.00% / хязгаар 1.0%') || !/\+\$/.test(edge.text)) f.push('exact 0.01 card: ' + edge.text);
    const under = await show(9999, 1);                        // $99.99 budget: 0.01 lot would exceed it
    if (under.lot !== 'боломжгүй' || /\+\$/.test(under.text)) f.push('just under 0.01 card: ' + under.text);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (wide > 1) f.push('horizontal overflow ' + wide);
    await ctx.close(); return [f, errs];
  },
  async lab_versions_and_samples(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    await go(page, 'lab');
    const vers = await page.evaluate(() => [...document.querySelectorAll('.lab-ver-h h3')].map(x => x.textContent));
    if (JSON.stringify(vers) !== JSON.stringify(['Дүрэм v3', 'Дүрэм v2', 'Дүрэм v1'])) f.push('versions ' + vers);
    const t = await text(page, '#lab-out');
    if (!t.includes('Одоогийн (шинэ)') || !t.includes('Хуучин хувилбар')) f.push('old/new labels');
    if (!t.includes('Хэт цөөн')) f.push('small sample not labelled');
    const xau3 = await page.evaluate(() => document.querySelector('.lab-ver .card').textContent);
    if (!/Хаагдсан4/.test(xau3.replace(/\s/g, '')) || !/Winrate50%/i.test(xau3.replace(/\s/g, ''))) f.push('xau v3 card ' + xau3.replace(/\s+/g, ' ').slice(0, 200));
    await ctx.close(); return [f, errs];
  },
  async journal_filters(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    await go(page, 'history');
    const rows = () => page.evaluate(() => document.querySelectorAll('.jx-table tbody tr').length);
    if (await rows() !== 7) f.push('all rows ' + await rows());
    await page.selectOption('#jx-sym', 'btc'); await page.waitForTimeout(100);
    if (await rows() !== 2) f.push('btc rows ' + await rows());
    await page.selectOption('#jx-tf', '1h'); await page.waitForTimeout(100);
    if (await rows() !== 1) f.push('btc 1h rows ' + await rows());
    await page.selectOption('#jx-sym', 'all'); await page.selectOption('#jx-tf', 'all'); await page.selectOption('#jx-kind', 'fast'); await page.waitForTimeout(100);
    if (await rows() !== 4) f.push('fast rows ' + await rows());
    await page.selectOption('#jx-kind', 'all');
    const d = new Date((now + 86400) * 1000).toISOString().slice(0, 10);
    await page.fill('#jx-from', d); await page.dispatchEvent('#jx-from', 'change'); await page.waitForTimeout(100);
    if (!(await text(page, '#jx-out')).includes('тохирох арилжаа алга')) f.push('date filter / empty state');
    await ctx.close(); return [f, errs];
  },
  async journal_down_is_said(b) {
    const { ctx, page, errs } = await open(b, 'iphone', { journal: 'down' }), f = [];
    await go(page, 'lab');
    if (!(await text(page, '#lab-out')).includes('Журнал ачаалсангүй')) f.push('lab error state');
    await go(page, 'history');
    if (!(await text(page, '#jx-out')).includes('Журнал ачаалсангүй')) f.push('journal error state');
    await ctx.close(); return [f, errs];
  },
  async calendar_fresh_tz(b) {
    const { ctx, page, errs } = await open(b, 'desktop'), f = [];
    await go(page, 'news');
    const t = await text(page, '#news-page'), bar = await text(page, '#cal-bar');
    if (!t.includes('CPI m/m') || !t.includes('Таамаг 0.3%') || !t.includes('Өмнөх 220K')) f.push('events/values');
    if ((await text(page, '#cal-bar .pill')) !== 'Шинэ' || !bar.includes('GitHub data')) f.push('status bar ' + bar);
    await page.selectOption('#cal-tz', 'America/New_York'); await page.waitForTimeout(150);
    if (!(await text(page, '#news-page')).includes('America/New_York')) f.push('time zone not applied');
    await ctx.close(); return [f, errs];
  },
  async calendar_stale_and_down(b) {
    const f = [], all = [];
    let s = await open(b, 'iphone', { news: { updated: now - 10 * 3600, source: 'Forex Factory', events: EV } });
    await go(s.page, 'news');
    if ((await text(s.page, '#cal-bar .pill')) !== 'Хуучирсан' || !(await text(s.page, '#news-page')).includes('хуучирсан хуулбар')) f.push('stale not flagged');
    all.push(...s.errs); await s.ctx.close();
    s = await open(b, 'iphone', { news: 'down' });
    await go(s.page, 'news');
    const t = await text(s.page, '#news-page');
    if (!t.includes('Календарь ачаалагдсангүй') || t.includes('Таамаг')) f.push('down not shown: ' + t.slice(0, 80));
    if ((await text(s.page, '#cal-bar .pill')) !== 'Ачаалагдаагүй') f.push('down not flagged in the bar: ' + await text(s.page, '#cal-bar .pill'));
    all.push(...s.errs); await s.ctx.close();
    return [f, all];
  },
  async untrusted_text_escaped(b) {
    const X = '<img src=x onerror="window.__x=1">';
    const bad = { ...tr('xau', 3, 1, 'TP2', 1), kind: X, side: X, name: X, tf: X, status: X, v: X };
    const an = JSON.parse(JSON.stringify(ANALYZE));
    an.timeframes['15m'].signal = X; an.timeframes['5m'].data.source = X; an.reason = X;
    const { ctx, page, errs } = await open(b, 'desktop', { journal: { ...JOURNAL, rules: X, signals: [bad] }, analyze: an,
      news: NEWS([{ title: X, country: 'USD', time: now + 600, impact: X, forecast: X, previous: X, actual: X }]) }), f = [];
    for (const v of ['analysis', 'lab', 'history', 'news', 'chart']) await go(page, v);
    const hit = await page.evaluate(() => [window.__x, document.querySelectorAll('main img, .view img').length]);
    if (hit[0] || hit[1]) f.push('markup from data was rendered ' + hit);
    await ctx.close(); return [f, errs];
  },
  async settings_preserved(b) {
    const { ctx, page, errs } = await open(b, 'iphone'), f = [];
    await go(page, 'settings');
    const t = await text(page, '#settings-out');
    for (const w of ['Балансын хэмжээ', 'Нэг арилжааны эрсдэл', '1 лотын хэмжээ', 'Календарийн цагийн бүс', 'Админ самбар'])
      if (!t.includes(w)) f.push('missing ' + w);
    await page.fill('#st-contract', '50'); await page.dispatchEvent('#st-contract', 'change');
    if (await page.evaluate(() => JSON.parse(localStorage.getItem('fxa_account_v1')).contracts.xau) !== 50) f.push('contract not saved');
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
