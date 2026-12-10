"""After-fix live audit: run a branch's backend inside this runner and audit it exactly like production.

Usage: python research/after_audit.py OUT [minutes=30] [ref=claude/signal-accuracy-data-first] [warmup_sec=420]

1. fetches the branch into /tmp/sa and starts its backend there (uvicorn main:app on 127.0.0.1:8000),
   with no secrets and no database (accounts, push and the Council stay off; only public GET routes are
   used);
2. waits `warmup_sec` so the branch's Swissquote spot recorder covers the newest candles;
3. runs research/live_feed_audit.py against it: the same metrics as the 2026-12-09 audit of production
   (closed-candle repaints, forming close vs Swissquote mid, newest candle age, sources, analyze flips).
Writes OUT/live_feed_audit_after.json (the audit plus the branch ref and commit). Read-only for the outside
world: the backend only calls the public price sources it calls in production.
"""
import json
import os
import subprocess
import sys
import time

import requests

OUT = sys.argv[1]
MINUTES = sys.argv[2] if len(sys.argv) > 2 else "30"
REF = sys.argv[3] if len(sys.argv) > 3 else "claude/signal-accuracy-data-first"
WARMUP = int(sys.argv[4]) if len(sys.argv) > 4 else 420
os.makedirs(OUT, exist_ok=True)
HERE = os.path.dirname(os.path.abspath(__file__))

subprocess.run(["git", "fetch", "--depth", "1", "origin", REF], check=True)
subprocess.run(["git", "worktree", "add", "--detach", "/tmp/sa", "FETCH_HEAD"], check=True)
sha = subprocess.run(["git", "-C", "/tmp/sa", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
print("branch", REF, sha, flush=True)

env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_TOKEN", "ACTIONS_"))}
env.update(PYTHONUNBUFFERED="1")
log = open("/tmp/backend.log", "w")
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000"],
                       cwd="/tmp/sa", env=env, stdout=log, stderr=subprocess.STDOUT)
try:
    up = False
    for _ in range(90):
        try:
            if requests.get("http://127.0.0.1:8000/price", params={"symbol": "xau"}, timeout=10).status_code == 200:
                up = True
                break
        except requests.RequestException:
            pass
        time.sleep(2)
    print("backend up:", up, flush=True)
    if not up:
        raise SystemExit("backend did not start")
    print(f"warm-up {WARMUP}s (spot recorder)", flush=True)
    time.sleep(WARMUP)
    rc = subprocess.run([sys.executable, os.path.join(HERE, "live_feed_audit.py"), "/tmp/audit_out", MINUTES,
                         "http://127.0.0.1:8000"]).returncode
    d = json.load(open("/tmp/audit_out/live_feed_audit.json"))
    d["branch"] = {"ref": REF, "commit": sha, "warmup_sec": WARMUP, "audit_exit": rc}
    with open(os.path.join(OUT, "live_feed_audit_after.json"), "w") as f:
        json.dump(d, f, indent=1)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=20)
    except subprocess.TimeoutExpired:
        srv.kill()
    log.close()
    tail = open("/tmp/backend.log").read().splitlines()[-60:]
    print("---- backend log (last 60 lines)\n" + "\n".join(tail))
