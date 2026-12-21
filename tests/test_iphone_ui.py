"""Runs tests/ui/iphone_check.js: iPhone layout and states at 390x844 and 375x812 in Chromium against a
fake backend (no page overflow, 16px fields, 44x44 touch targets, readable labels and diagrams, dark
native controls, safe areas, retry through the existing loaders, each tab's scroll position, the
desktop unchanged). Skipped where Node or Playwright is not installed."""
import json
import os
import subprocess

from test_overview_ui import browser_node

SCRIPT = os.path.join(os.path.dirname(__file__), "ui", "iphone_check.js")


def test_iphone_ux_in_browser():
    r = subprocess.run([browser_node(), SCRIPT], capture_output=True, text=True, timeout=900)
    rows = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    assert rows, r.stderr[-2000:]
    bad = [x for x in rows if not x["ok"]]
    assert not bad and r.returncode == 0, json.dumps(bad, ensure_ascii=False, indent=1)
    assert len(rows) == 12
