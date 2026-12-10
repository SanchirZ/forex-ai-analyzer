"""Runs tests/ui/overview_check.js: the «Чиглэлийн тойм» card in Chromium against a fake backend
(owner/admin SELL·SELL·WAIT -> SELL 2/3, BUY, all WAIT, DATA UNAVAILABLE, 401, 503, a refused
login or a failed refresh after a SELL). Skipped where Node or Playwright is not installed."""
import json
import os
import shutil
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), "ui", "overview_check.js")


def _playwright():
    node = shutil.which("node")
    if not node:
        return None
    ok = subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=60)
    return node if ok.returncode == 0 else None


def browser_node():
    """Node with Playwright, or skip; on CI (FXA_REQUIRE_BROWSER) a missing browser is a failure."""
    node = _playwright()
    if not node:
        if os.environ.get("FXA_REQUIRE_BROWSER"):
            pytest.fail("FXA_REQUIRE_BROWSER is set but node + playwright are not installed")
        pytest.skip("node + playwright not installed")
    return node


def test_overview_card_in_browser():
    r = subprocess.run([browser_node(), SCRIPT], capture_output=True, text=True, timeout=600)
    rows = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    assert rows, r.stderr[-2000:]
    bad = [x for x in rows if not x["ok"]]
    assert not bad and r.returncode == 0, json.dumps(bad, ensure_ascii=False, indent=1)
    assert len(rows) == 15
