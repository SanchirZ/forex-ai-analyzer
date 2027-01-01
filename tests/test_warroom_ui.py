"""War Room command center browser tests using an isolated mock API."""
import json
import os
import subprocess
from test_overview_ui import browser_node

def test_warroom_ui():
    script=os.path.join(os.path.dirname(__file__),"ui","warroom_check.js")
    r=subprocess.run([browser_node(),script],capture_output=True,text=True,timeout=180)
    rows=[json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    assert rows,r.stderr[-2000:]
    assert len(rows)==3
    assert r.returncode==0 and all(x["ok"] for x in rows),json.dumps(rows,ensure_ascii=False)
