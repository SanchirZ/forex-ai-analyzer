# forex-ai-analyzer
Accounts (login)
----------------
Users sign up on the site with an email address or a phone number and a password
(accounts.py, stored in MongoDB Atlas). The admin page (site URL + `#admin`) finds a user by
email or phone, gives a plan for N days (0 = remove it) and can set a new password.
Old access codes still work until they expire.

Setup, once:
1. cloud.mongodb.com: create a free M0 cluster; Database Access: add a user with a password;
   Network Access: allow 0.0.0.0/0 (Render has no fixed IP); Connect → Drivers: copy the
   `mongodb+srv://...` string and put the password in it.
2. Render → Environment: `MONGODB_URI` = that string (optional `MONGODB_DB`, default `fxa`).
   `LICENSE_SECRET` (16+ chars) also signs the login tokens (or set `AUTH_SECRET`); `ADMIN_KEY`
   is the admin password.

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
