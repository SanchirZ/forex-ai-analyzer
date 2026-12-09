"""Runs tests/ui/terminal_check.js: the redesigned terminal (iPhone 13 and desktop) in Chromium
against a fake backend: bottom bar + More sheet / sidebar, every section, hash aliases, no levels
without a signal, no confidence %, stale 5m / calendar / journal / price failures shown as such,
Strategy Lab and lot-size math. Skipped where Node or Playwright is not installed."""
import json
import os
import subprocess

import pytest

from test_overview_ui import _playwright

SCRIPT = os.path.join(os.path.dirname(__file__), "ui", "terminal_check.js")


@pytest.mark.skipif(not _playwright(), reason="node + playwright not installed")
def test_terminal_in_browser():
    r = subprocess.run([_playwright(), SCRIPT], capture_output=True, text=True, timeout=900)
    rows = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    assert rows, r.stderr[-2000:]
    bad = [x for x in rows if not x["ok"]]
    assert not bad and r.returncode == 0, json.dumps(bad, ensure_ascii=False, indent=1)
    assert len(rows) == 15
