"""Runs `tests/ui/overview_check.js gold` in Chromium against a fake backend: the gold feed states
(warming_up shown on the timeframe, unconfirmed in its tooltip) and the live gold feed per
XAU_SPOT_MODE (PAXG token ticks on the default path while gold trades; none when /price says
feed_mode "on"). Skipped where Node or Playwright is not installed (a failure on CI)."""
import json
import subprocess

from test_overview_ui import SCRIPT, browser_node


def test_gold_feed_states_and_live_feed_in_browser():
    r = subprocess.run([browser_node(), SCRIPT, "gold"], capture_output=True, text=True, timeout=600)
    rows = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    assert rows, r.stderr[-2000:]
    bad = [x for x in rows if not x["ok"]]
    assert not bad and r.returncode == 0, json.dumps(bad, ensure_ascii=False, indent=1)
    assert [x["name"] for x in rows] == ["warming_up", "gold_feed_on", "gold_feed_default"]
