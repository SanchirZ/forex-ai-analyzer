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
