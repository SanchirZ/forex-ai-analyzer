// The "Чиглэлийн тойм" card in a real browser against a fake backend (no network).
// Run: node tests/ui/overview_check.js        (needs Playwright + Chromium; tests/test_overview_ui.py runs it)
//      node tests/ui/overview_check.js gold   the gold feed states and live-feed switch (tests/test_gold_feed_ui.py)
// Prints one JSON line per scenario; exits 1 if any check fails.
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const HTML = fs.readFileSync(path.join(__dirname, '..', '..', 'index.html'), 'utf8');
const API = 'https://forex-ai-analyzer-3.onrender.com';
const now = Math.floor(Date.now() / 1000);
const pts = n => Array.from({ length: n }, (_, i) => ({ t: (Math.floor(now / 300) - n + i) * 300, o: 4000 + i * 0.1, h: 4001 + i * 0.1, l: 3999 + i * 0.1, c: 4000.5 + i * 0.1, v: 1 }));
const PREMIUM = { plan: 'premium', name: 'Premium', share: 1, share_pct: 100, expires: '2099-12-31', days_left: 9000 };
const OWNER = { email: 'admin', phone: null, admin: true, role: 'owner', email_verified: true, plan: PREMIUM };
const tfs = (a, b, c) => ({ '5m': { signal: a }, '15m': { signal: b }, '1h': { signal: c } });
const A = {
  sell: { overall_signal: 'SELL', data_status: 'ok', reason: 'Олон timeframe буурах чиглэлийг дэмжиж байна.', timeframes: tfs('SELL', 'SELL', 'WAIT') },
  buy: { overall_signal: 'BUY', data_status: 'ok', reason: 'Олон timeframe өсөх чиглэлийг дэмжиж байна.', timeframes: tfs('BUY', 'WAIT', 'BUY') },
  wait: { overall_signal: 'WAIT', data_status: 'ok', reason: 'Timeframe-үүдийн дохио зөрүүтэй байна.', timeframes: tfs('WAIT', 'WAIT', 'WAIT') },
  unavail: { overall_signal: 'DATA UNAVAILABLE', data_status: 'unavailable', reason: 'Өгөгдөл хуучирсан эсвэл ирээгүй (1h): BUY/SELL гаргахгүй.', timeframes: { ...tfs('SELL', 'SELL', 'UNAVAILABLE') } },
  // production 2026-12: 5m stale (futures late, PAXG live tail failing), 15m SELL and 1H WAIT real
  five_stale: { overall_signal: 'DATA UNAVAILABLE', data_status: 'unavailable', reason: 'Өгөгдөл хуучирсан эсвэл ирээгүй (5m): BUY/SELL гаргахгүй.',
    timeframes: { '5m': { signal: 'UNAVAILABLE', error: 'Data stale', data: { status: 'stale', reason: 'newest 5m candle is 23 min old (limit 20 min)', age_sec: 1380, limit_sec: 1200, candles: 1000, source: 'XAUS futures→spot; PAXG live tail failed (ReadTimeout)' } },
      '15m': { signal: 'SELL', price: 4010, data: { status: 'ok', age_sec: 480, limit_sec: 1800, candles: 1000, source: 'XAUS futures→spot; PAXG live tail failed (ReadTimeout)' } },
      '1h': { signal: 'WAIT', price: 4010, data: { status: 'ok', age_sec: 0, limit_sec: 4500, candles: 1000, source: 'XAUS futures→spot; PAXG live tail failed (ReadTimeout)' } } } },
  five_missing: { overall_signal: 'DATA UNAVAILABLE', data_status: 'unavailable', reason: 'Өгөгдөл хуучирсан эсвэл ирээгүй (5m): BUY/SELL гаргахгүй.',
    timeframes: { '5m': { signal: 'UNAVAILABLE', error: 'Data unavailable', data: { status: 'unavailable', reason: 'source timeout (ReadTimeout)', source: 'COMEX→spot' } },
      '15m': { signal: 'SELL', data: { status: 'ok', age_sec: 0, limit_sec: 1800 } }, '1h': { signal: 'WAIT', data: { status: 'ok', age_sec: 0, limit_sec: 4500 } } } },
  // XAU_SPOT_MODE=on right after a start: 5m joined, 1H still waits for the spot recording
  warming: { overall_signal: 'WAIT', overall_confirmed: null, overall_state: 'warming_up', data_status: 'ok', reason: 'WAIT: 5m WAIT · 15m WAIT · 1H WAIT',
    timeframes: { '5m': { signal: 'WAIT', signal_state: 'confirmed', confirmed_signal: 'WAIT', data: { status: 'ok', age_sec: 0 } },
      '15m': { signal: 'WAIT', signal_state: 'unconfirmed', confirmed_signal: null, data: { status: 'ok', age_sec: 0, source: 'XAUS futures→spot' } },
      '1h': { signal: 'WAIT', signal_state: 'warming_up', confirmed_signal: null, data: { status: 'ok', age_sec: 0 } } } },
};
// name: [user from /auth/me (status, body), /analyze replies in order, expected card]
const S = {
  owner_sell: { me: [200, { user: OWNER }], an: [[200, A.sell]], want: { overall: 'SELL', tf: ['SELL', 'SELL', 'WAIT'], locked: false, agree: '2 / 3' } },
  owner_buy: { me: [200, { user: OWNER }], an: [[200, A.buy]], want: { overall: 'BUY', tf: ['BUY', 'WAIT', 'BUY'], locked: false, agree: '2 / 3' } },
  all_wait: { me: [200, { user: OWNER }], an: [[200, A.wait]], want: { overall: 'WAIT', tf: ['WAIT', 'WAIT', 'WAIT'], locked: false } },
  data_unavailable: { me: [200, { user: OWNER }], an: [[200, A.unavail]], want: { overall: 'DATA UNAVAILABLE', tf: ['SELL', 'SELL', 'UNAVAILABLE'], locked: false, detail: /^1H: өгөгдөл ирээгүй/ } },
  admin_plan_missing: { me: [200, { user: { ...OWNER, role: 'admin', email: 'boss@example.com', plan: null } }], an: [[200, A.sell]], want: { overall: 'SELL', tf: ['SELL', 'SELL', 'WAIT'], locked: false } },
  token_refused: { me: [401, { detail: 'Дахин нэвтэрнэ үү.' }], an: [[401, {}]], want: { overall: '--', tf: ['--', '--', '--'], locked: true } },
  analyze_503: { me: [200, { user: OWNER }], an: [[503, { detail: 'Бүртгэлийн сервер түр ажиллахгүй байна.' }]], want: { overall: 'DATA UNAVAILABLE', tf: ['--', '--', '--'], locked: false, reason: /503/ } },
  // a SELL answer first, then the login is refused: no old 5m/15m values next to a new overall
  lost_after_sell: { me: [200, { user: OWNER }], an: [[200, A.sell], [401, {}]], me2: [401, {}], refresh: true, want: { overall: '--', tf: ['--', '--', '--'], locked: true } },
  // a SELL answer first, then the server fails: the old SELL is not left on screen as if current
  error_after_sell: { me: [200, { user: OWNER }], an: [[200, A.sell], [502, {}]], refresh: true, want: { overall: 'DATA UNAVAILABLE', tf: ['--', '--', '--'], locked: false } },
  five_stale: { me: [200, { user: OWNER }], an: [[200, A.five_stale]], want: { overall: 'DATA UNAVAILABLE', tf: ['UNAVAILABLE', 'SELL', 'WAIT'], locked: false,
    st: ['хуучирсан · 23 мин', 'шинэ · 8 мин', 'шинэ'], detail: /5m: өгөгдөл хуучирсан \(сүүлийн лаа 23 мин өмнө дууссан, хязгаар 20 мин\).*PAXG live tail failed/ } },
  five_missing: { me: [200, { user: OWNER }], an: [[200, A.five_missing]], want: { overall: 'DATA UNAVAILABLE', tf: ['UNAVAILABLE', 'SELL', 'WAIT'], locked: false,
    st: ['өгөгдөл ирээгүй', 'шинэ', 'шинэ'], detail: /5m: өгөгдөл ирээгүй \(source timeout \(ReadTimeout\)\)/ } },
  no_login: { me: null, an: [], want: { overall: '--', tf: ['--', '--', '--'], locked: true } },
};
// XAU_SPOT_MODE (PR #14): the warming-up / unconfirmed states and the gold live feed per mode
const G = {
  warming_up: { me: [200, { user: OWNER }], an: [[200, A.warming]], want: { overall: 'WAIT', tf: ['WAIT', 'WAIT', 'WAIT'], locked: false,
    st: ['шинэ', 'шинэ', 'шинэ · бэлтгэж байна'], reason: /Баталгаажуулалт хүлээгдэж байна/, title15: /баталгаажаагүй/ } },
  // the gold live price: PAXG token ticks only on the legacy path (default); none when /price says feed_mode "on"
  gold_feed_on: { me: [200, { user: OWNER }], an: [[200, A.wait]], price: { feed_mode: 'on', source: 'Swissquote spot (bid/ask middle)' }, ws: true,
    want: { overall: 'WAIT', tf: ['WAIT', 'WAIT', 'WAIT'], locked: false, goldWs: false } },
  gold_feed_default: { me: [200, { user: OWNER }], an: [[200, A.wait]], ws: true,
    want: { overall: 'WAIT', tf: ['WAIT', 'WAIT', 'WAIT'], locked: false, goldWs: 'market' } },
};
(async () => {
  const b = await chromium.launch();
  let bad = 0;
  for (const [name, sc] of Object.entries(process.argv.slice(2).includes('gold') ? G : S)) {
    const ctx = await b.newContext({ ...devices['iPhone 13'] });
    const page = await ctx.newPage();
    const errs = []; page.on('pageerror', e => errs.push(e.message));
    let an = 0, meN = 0;
    await page.route('**/*', async route => {
      const u = new URL(route.request().url());
      if (u.hostname === 'app.test') return route.fulfill({ contentType: 'text/html', body: HTML });
      if (u.origin !== API) return route.fulfill({ status: 404, body: '' });
      const j = (s, o) => route.fulfill({ status: s, contentType: 'application/json', body: JSON.stringify(o), headers: { 'access-control-allow-origin': '*' } });
      const auth = route.request().headers()['authorization'] || '';
      if (u.pathname === '/auth/me') { meN++; const m = meN > 1 && sc.me2 ? sc.me2 : sc.me; return j(m[0], m[1]); }
      if (u.pathname === '/analyze') {
        if (!auth) return j(401, { detail: 'no plan' });
        const r = sc.an[Math.min(an++, sc.an.length - 1)]; return j(r[0], r[1]);
      }
      if (u.pathname === '/price') return j(200, { symbol: 'XAUUSD', price: 4010, age_sec: 3, stale: false, market_open: true, ...(sc.price || {}) });
      if (u.pathname === '/candles') return j(200, { points: pts(300) });
      if (u.pathname === '/signals') return j(200, { events: [], points: [], stats: {}, history: {} });
      return j(200, {});
    });
    if (sc.me) await page.addInitScript(() => localStorage.setItem('fxa_token', 'tok.sig'));
    if (sc.ws) await page.addInitScript(() => {             // no real sockets: record which ones the page opens
      window.__ws = [];
      window.WebSocket = class { constructor(u) { window.__ws.push(u); this.url = u; } send() {} close() { this.closed = true; } };
    });
    await page.goto('https://app.test/');
    await page.waitForTimeout(2500);
    if (sc.refresh) { await page.click('#refresh-btn'); await page.waitForTimeout(2500); }
    const got = await page.evaluate(() => ({
      overall: document.getElementById('overall-text').textContent,
      tf: ['tf1', 'tf5', 'tf15'].map(i => document.getElementById(i).textContent),
      locked: document.getElementById('signal-card').hasAttribute('data-locked'),
      agree: document.getElementById('agree-n').textContent,
      reason: document.getElementById('reason').textContent,
      st: ['tf1-st', 'tf5-st', 'tf15-st'].map(i => document.getElementById(i).textContent),
      detail: document.getElementById('tf-detail').textContent,
      mtfLabel: (document.querySelector('#mtf .lbl') || {}).textContent || '',
      title15: document.getElementById('tf5-st').title,
      goldWs: typeof WS === 'object' && !!WS.sock && !WS.sock.closed && /paxg/i.test(WS.sock.url || ''),
      marketOpen: typeof goldMarketOpen === 'function' && goldMarketOpen(),
    }));
    const w = sc.want, fail = [];
    if (got.overall !== w.overall) fail.push('overall');
    if (JSON.stringify(got.tf) !== JSON.stringify(w.tf)) fail.push('tf');
    if (got.locked !== w.locked) fail.push('locked');
    if (w.agree && got.agree !== w.agree) fail.push('agree');
    if (w.reason && !w.reason.test(got.reason)) fail.push('reason');
    if (w.st && JSON.stringify(got.st) !== JSON.stringify(w.st)) fail.push('status');
    if (w.detail && !w.detail.test(got.detail)) fail.push('detail');
    if (!w.detail && got.detail) fail.push('detail shown');
    if (w.locked && got.st.some(Boolean)) fail.push('old status left');
    if (got.mtfLabel && !/EMA20\/50/.test(got.mtfLabel)) fail.push('mtf label');
    if (w.title15 && !w.title15.test(got.title15)) fail.push('15m title');
    if (w.goldWs === false && got.goldWs) fail.push('gold token feed running');
    if (w.goldWs === 'market' && got.goldWs !== got.marketOpen) fail.push('gold token feed vs market hours');
    if (errs.length) fail.push('page errors: ' + errs.join(' | '));
    if (fail.length) bad++;
    console.log(JSON.stringify({ name, ok: !fail.length, fail, got }));
    await ctx.close();
  }
  await b.close();
  process.exit(bad ? 1 : 0);
})();
