# forex-ai-analyzer
Accounts (login)
----------------
Users sign up on the site with an email address or a phone number and a password
(accounts.py, stored in MongoDB Atlas). The admin page (site URL + `#admin`) finds a user by
email or phone, gives a plan for N days (0 = remove it) and can set a new password.
Old access codes still work until they expire.

E-mail verification: sign-up does not prove that an e-mail belongs to the person, so an account
can only be made an admin after its owner verified the address (Миний бүртгэл → «Баталгаажуулах»:
a 6-digit code by e-mail, 15 minutes). Resetting the password by e-mail also verifies it
(and gives a squatted address back to its real owner). Phone accounts cannot be made admins.
Existing admins keep their rights; the admin page asks unverified ones to verify. The user list
shows ✓ / ⚠ next to every e-mail: check it before giving a paid plan. Needs `SMTP_USER` and
`SMTP_PASS` on Render (as for password reset).
Reset and verification codes are stored as HMACs keyed with `AUTH_SECRET`/`LICENSE_SECRET`
(without one no code is sent or accepted). Per account, both kinds together: 5 codes and 5 wrong
codes an hour, whatever the IP; a new code does not reset the wrong count, and the hour ends by
itself. After a password change or reset, browsers subscribed to notifications before it get
nothing until the user turns notifications on again (nothing is deleted).

Setup, once:
1. cloud.mongodb.com: create a free M0 cluster; Database Access: add a user with a password;
   Network Access: allow 0.0.0.0/0 (Render has no fixed IP); Connect → Drivers: copy the
   `mongodb+srv://...` string and put the password in it.
2. Render → Environment: `MONGODB_URI` = that string (optional `MONGODB_DB`, default `fxa`).
   `LICENSE_SECRET` (16+ chars) also signs the login tokens (or set `AUTH_SECRET`); `ADMIN_KEY`
   is the admin password: at least 24 characters (shorter keys are refused everywhere), a random
   value from a password manager.

Changing `ADMIN_KEY` (rotation): set the new value on Render; every owner login and old key stops
working at once (regular users are not affected). Never go back to an old value: that would make
old owner logins valid again. Before using the new key, reload the admin page so a key the browser
still remembers is cleared (it is no longer saved), otherwise its wrong tries can lock your IP
out for 15 minutes.

Owner and admins: the owner (login `admin` + `ADMIN_KEY`, or the `X-Admin-Key` header) alone gives
and removes admin rights, deletes accounts, sees the cron link and the audit log, and can end every
owner/admin login at once (Admin → «Бүх админ session-ийг хаах»). Admins (accounts made admin)
give plans, set users' passwords (not an admin's) and use the War Room. Owner and admin logins last
12 hours (users: 60 days); logins made before this change, or before an account became admin, must
log in again.

Security notes:
- Logins are checked against MongoDB on every request (no copy in memory, on any server): a
  deleted account, a new password or reset, removed plan or admin rights, and «end all admin
  sessions» take effect on every Render instance at once. If MongoDB cannot be read, logged-in
  requests get 503, never access from an old copy. Giving or taking admin rights logs that
  account out everywhere. (Old X-Access-Code codes are signed, not stored: they end at expiry.)
- Client IP (rate limits, audit): proxies append to `X-Forwarded-For`, so only the entries our own
  proxies added can be trusted. The IP is taken `TRUSTED_PROXY_HOPS` entries from the right
  (default 1, Render's own entry); forged entries a client puts on the left never change it.
  `CLIENT_IP_HEADER` (e.g. `CF-Connecting-IP`) only if the platform always overwrites that header.
  Check once after deploy: Admin key or owner login, `GET /admin/ip-check` normally and with a
  made-up `X-Forwarded-For`; `client_ip` must be your real address both times. If it shows a
  proxy's address instead (every user would share one limit), set `TRUSTED_PROXY_HOPS=2`.
- Rate limits per IP (ratelimit.py): owner password / `X-Admin-Key` 5 wrong tries per 15 min,
  user passwords and reset codes 10 per 10 min, sign-ups 8 per hour, reset e-mails 6 per hour,
  wrong access codes 20 per 10 min. Attempts are counted before they are checked (parallel
  requests cannot slip through) and kept in MongoDB collection `ratelimit` (all servers, removed
  automatically after their window); if MongoDB is down each server still limits from memory.
- Audit log (audit.py, MongoDB collection `audit`, Admin → «Аудитын лог»): plan changes, admin
  rights, deleted accounts, passwords set by an admin, access codes, viewing the cron link, War
  Room commands and lab runs are recorded *before* they are done; if the record cannot be
  stored the action is refused (503). Logins of the owner and admins, wrong admin keys and user
  searches are noted when possible. Entries hold the account id, a masked e-mail/phone, a keyed
  hash to look them up and the IP cut to /24; never passwords, codes, keys or full e-mails.
- Open Premium trades (entry, stop, targets) are kept in MongoDB only (collection `signals`) and
  shown to the owner at Admin → «Нээлттэй арилжаа» (`GET /admin/trades`; each look is in the audit
  log first). The public `data` branch gets closed signals only: `alerts/notify.py` keeps its full
  state in `state/journal_state.enc`, never in `data/journal.json`, whatever its settings.
  That file goes to the Actions cache, which pull request workflows (forks too) can restore, so it
  is encrypted (AES-256-GCM) with the GitHub secret `STATE_KEY` (32+ random characters); pull
  request workflows get no secrets. Without `STATE_KEY` no private state is cached at all.
- ⚡ fast signals are off live (`engine.LIVE_FAST = False`): after spread, slippage and commission
  they lost money in `research/backtest_costs.py`. Their code and research are kept.

Terminal (index.html, GitHub Pages, no build step): sidebar on desktop, bottom bar + «Цааш» sheet
on phones. Sections: Самбар (chart, price source and time, signal, EMA20/50 trend as a separate card,
sessions, data freshness), AI анализ (why BUY/SELL/WAIT from /analyze's own RSI, EMA, MACD and ADX;
ADX is shown only, the rule is unchanged; no confidence %), Төлөвлөгч (levels only from an open
signal; the lot calculator works on levels the trader enters), Strategy Lab (forward-test journal per
rules version and per market, preliminary under 100 closed trades), Журнал (all trades, filters,
equity curve), Календарь (time zone, source, fresh/stale/unavailable), Тохиргоо. Old links still work
(#history, #news) and so do #journal, #calendar, #dashboard. Browser checks: tests/ui/*.js.

Tests: `pip install -r requirements.txt -r requirements-dev.txt && python -m pytest` (no network,
no MongoDB; runs on GitHub for every push to a `claude/` branch and every pull request).

AI War Room (admin)
-------------------
Admin → AI ажилтнууд → **AI WAR ROOM** (or the site URL + `#warroom` while logged in as admin).
Seven roles meet on XAUUSD: Chart Analyst, Liquidity Analyst, Strategy Researcher, Backtest
Specialist, Risk Manager and Signal Auditor are Python (warroom/analysis.py) on the same candles
and signal engine as the website (5M primary, 10M/15M confirmation, 1H/4H context); the Chief's
BUY/SELL/WAIT is a rule (a fresh validated engine signal, every auditor check passed). One
language-model call a meeting (warroom/llm.py) writes the commentary and the answer to admin
commands; it may not add numbers (text with a number not in the reports is dropped) and can only
turn a BUY/SELL into WAIT. Scheduled meetings publish BUY/SELL to Premium users by push and in
Түүх; command meetings never publish. Everything is stored in MongoDB (wr_meetings,
wr_decisions, wr_experiments, wr_meta).

Render environment:
- `GEMINI_API_KEY` (optional, free): aistudio.google.com → Get API key. Without it the War Room
  runs without AI commentary.
- `WARROOM_TIMES` (default `15:30,21:30`, Ulaanbaatar time, weekdays the gold market is open),
  `WARROOM_AI_MAX_CALLS` (default 30 a day), `WARROOM_MAX_COMMANDS` (default 20 a day),
  `GEMINI_MODEL` (default `gemini-flash-latest`).

Premium cost-filter research: the per-entry spread correction is available only through the
explicit `research_per_entry_cost=True` keyword on `engine.compute` and `engine.all_signals`.
Default production callers retain the previous minimum-stop filter. The research variant intentionally
changes signal eligibility and must not be enabled live without a separate approval and validation.

Decision log and missed-move research worker: disabled by default. Only set
`XAU_DECISION_LOG_ENABLED=1` after a resource/retention review; this starts a periodic
background job and MongoDB writes, not a new signal rule.

Gold feed switch (`XAU_SPOT_MODE`)
----------------------------------
Which gold data path serves `/price`, `/candles` and `/analyze`. Not set = `off`.
- `off` (default): the production path as before PR #14: COMEX futures moved to spot by the measured
  basis, the PAXG live tail (and PAXG ticks in the browser), the xaus.com spot price. Closed history can
  move when the basis is measured again, so `/analyze` reports gold readings as `unconfirmed`.
- `shadow`: production stays exactly `off`. The Swissquote spot recorder runs and every minute the new
  path is computed beside it; old vs new price, closed-candle closes and signals go to MongoDB
  `xau_feed_shadow` (30 days). Owner: `GET /admin/xau-shadow`. Nothing it computes is served or used for
  a signal, alert or decision.
- `on`: the new path: recorded Swissquote spot candles (no PAXG), quotes checked and aged by
  Swissquote's own timestamp, closed candles frozen in MongoDB `xau_frozen` so they survive restarts
  (without MongoDB they are marked `unconfirmed`), warm-up per timeframe shown as `warming_up`.

Elite Trading Council (admin-only shadow mode)
----------------------------------------------
Five independent, deterministic agents (inspired by the published methods of George Soros, Paul
Tudor Jones, Stanley Druckenmiller, Al Brooks and Linda Raschke) analyse one frozen XAUUSD
snapshot, and a Council compares them (no majority vote, default WAIT). **Shadow mode only:**
admin endpoints `/council/*`, separate collections `council_runs`, `council_snapshots`,
`council_meta`; no Premium access, no push, no orders, no change to `/analyze` or the signal
engine. Off unless `COUNCIL_SHADOW_ENABLED=1`; any admin can switch it off at once
(`POST /council/switch {"enabled": false}`). Details, rules and evidence: council/README.md.
