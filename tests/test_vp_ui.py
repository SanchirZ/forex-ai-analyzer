"""Runs tests/ui/vp_check.js: the chart's Volume Profile toggle and drawing on a 1440px desktop and an
iPhone 13 in Chromium against a fake backend (histogram from real candle volume only, DATA
UNAVAILABLE when volume is missing or zero, VP off hides VP only, no plan needed). Skipped where Node
or Playwright is not installed (a failure on CI: FXA_REQUIRE_BROWSER)."""
import json
import os
import subprocess

from test_overview_ui import browser_node

SCRIPT = os.path.join(os.path.dirname(__file__), "ui", "vp_check.js")


def test_volume_profile_in_browser():
    r = subprocess.run([browser_node(), SCRIPT], capture_output=True, text=True, timeout=600)
    rows = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    assert rows, r.stderr[-2000:]
    bad = [x for x in rows if not x["ok"]]
    assert not bad and r.returncode == 0, json.dumps(bad, ensure_ascii=False, indent=1)
    assert len(rows) == 16
