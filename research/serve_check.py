"""Start this commit's backend with uvicorn on the runner and call it; also show what the deployed
backend answers (status, headers, body) to tell an app error from a Render-side one."""
import os
import subprocess
import sys
import time

import requests

out = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(out, exist_ok=True)
lines = []
log = lambda *a: (print(*a, flush=True), lines.append(" ".join(str(x) for x in a)))  # noqa: E731
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
want = [l for l in open(os.path.join(os.path.dirname(__file__), "..", "main.py")) if l.startswith("APP_VERSION")][0].split('"')[1]
for i in range(30):                                  # until Render runs this commit (or ~15 min)
    try:
        r = requests.get("https://forex-ai-analyzer-3.onrender.com/health", timeout=90)
        log("DEPLOYED /health", time.strftime("%H:%M:%S"), r.status_code, r.text[:120])
        if r.status_code == 200 and want in r.text:
            break
    except Exception as exc:
        log("DEPLOYED /health", type(exc).__name__, exc)
    time.sleep(30)
for path in ("/candles?symbol=btc&interval=5m", "/candles?symbol=xau&interval=1h", "/price?symbol=xau", "/signals?symbol=btc&interval=5m"):
    try:
        t0 = time.time()
        r = requests.get("https://forex-ai-analyzer-3.onrender.com" + path, timeout=90)
        log("DEPLOYED", path, r.status_code, f"{time.time() - t0:.1f}s", r.text[:150])
    except Exception as exc:
        log("DEPLOYED", path, type(exc).__name__, exc)
env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_TOKEN")}
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--port", "8000"], cwd=os.path.join(os.path.dirname(__file__), ".."),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
time.sleep(8)
for path in ("/health", "/candles?symbol=btc&interval=5m", "/candles?symbol=xau&interval=1h", "/signals?symbol=btc&interval=5m"):
    try:
        r = requests.get("http://127.0.0.1:8000" + path, timeout=90)
        log("LOCAL", path, r.status_code, r.text[:200])
    except Exception as exc:
        log("LOCAL", path, type(exc).__name__, exc)
srv.terminate()
try:
    log("SERVER LOG:\n" + srv.communicate(timeout=10)[0][-4000:])
except Exception as exc:
    log("log", exc)
open(os.path.join(out, "serve_check.txt"), "w").write("\n".join(lines))
