"""admin/monitor.py: the hourly report on the public `data` branch carries no open-trade data,
and an unsafe report is never written.

No network, backend or database: `main` (the backend) is replaced by a stub, the signal engine's
compute() by a fake that returns an open trade and a pre-signal setup, as a live chart can.

Run:  python -m unittest discover -s tests      (or: python -m pytest tests)
"""
import importlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ADMIN = os.path.join(ROOT, "admin")
for p in (ROOT, ADMIN):
    if p not in sys.path:
        sys.path.insert(0, p)

import public_guard  # noqa: E402

OPEN_ENTRY = 46664.83
OPEN_SL = 46910.5
OPEN_TPS = [46418.9, 46296.0, 46173.1]


def fake_main():
    m = types.ModuleType("main")
    m.SYMBOLS = {"xau": {"name": "XAUUSD"}, "btc": {"name": "BTCUSD"}, "eur": {"name": "EURUSD"}}
    m.SWISSQUOTE_URL = "https://invalid.example/"
    m.pages_needed = lambda tf, n: 1
    m._clean_points = lambda pts: [dict(p) for p in pts]

    def get_candles(tf, symbol, pages=1):
        sec = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}[tf]
        t0 = 1796000000 - 1000 * sec
        return [{"t": t0 + k * sec, "o": 100.0, "h": 101.0, "l": 99.0, "c": 100.5, "v": 1.0} for k in range(1000)]

    m.get_candles = get_candles
    return m


def fake_compute(points, tf, symbol, strategy, **kw):
    """What a live chart can return: one closed trade, one open trade, one forming setup."""
    t = points[-1]["t"]
    return {
        "events": [
            {"t": t - 7200, "tf": tf, "kind": "trend", "side": "BUY", "dir": 1, "entry": 2650.1, "sl": 2640.0,
             "tps": [2660.0, 2665.0, 2670.0], "result": "TP2", "r": 1.8},
            {"t": t - 600, "tf": tf, "kind": "vp", "side": "SELL", "dir": -1, "entry": OPEN_ENTRY, "sl": OPEN_SL,
             "tps": OPEN_TPS, "result": "open", "r": None},
        ],
        "stats": {"n": 1, "wins": 1, "total": 1.8},
        "setup": {"stage": "ready", "headline": "BUY setup: entry near 2,651.37 soon"},
    }


def load_monitor():
    """Import admin/monitor.py with the stub backend (fresh each time)."""
    with mock.patch.dict(sys.modules, {"main": fake_main()}):
        sys.modules.pop("monitor", None)
        return importlib.import_module("monitor")


def leaked(text):
    """Open-trade values that appear in `text`."""
    vals = [OPEN_ENTRY, OPEN_SL, *OPEN_TPS]
    forms = {f"{v:,.2f}" for v in vals} | {f"{v:.2f}" for v in vals} | {repr(v) for v in vals}
    return [f for f in forms if f in text] + [w for w in ("2,651.37", "Нээлттэй", "SELL") if w in text]


class Analyst(unittest.TestCase):
    def setUp(self):
        self.mon = load_monitor()
        p = mock.patch.object(self.mon.engine, "compute", side_effect=fake_compute)
        p.start()
        self.addCleanup(p.stop)
        self.mon.JOURNAL = os.path.join(tempfile.gettempdir(), "no-such-journal.json")

    def test_no_open_trade_in_items_or_markets(self):
        items, markets = self.mon.analyst()
        self.assertTrue(markets, "the fake engine should produce market rows")
        for m in markets:
            self.assertEqual(set(m), public_guard.MARKET_KEYS)
        dump = json.dumps({"items": items, "markets": markets}, ensure_ascii=False)
        self.assertEqual(leaked(dump), [])
        for word in ('"open"', '"stage"', '"headline"', '"entry"', '"side"'):
            self.assertNotIn(word, dump)

    def test_closed_statistics_are_kept(self):
        _, markets = self.mon.analyst()
        m = markets[0]
        self.assertEqual((m["signals"], m["closed"], m["wins"], m["total_r"]), (2, 1, 1, 1.8))

    def test_error_items_carry_the_type_only(self):
        def boom(*a, **k):
            raise ValueError(f"bad SELL entry {OPEN_ENTRY}")
        with mock.patch.object(self.mon.engine, "compute", side_effect=boom):
            items, _ = self.mon.analyst()
        dump = json.dumps(items, ensure_ascii=False)
        self.assertIn("ValueError", dump)
        self.assertEqual(leaked(dump), [])


class Run(unittest.TestCase):
    """run() end to end, with the network checks replaced."""

    def setUp(self):
        self.mon = load_monitor()
        p = mock.patch.object(self.mon.engine, "compute", side_effect=fake_compute)
        p.start()
        self.addCleanup(p.stop)
        self.mon.JOURNAL = os.path.join(tempfile.gettempdir(), "no-such-journal.json")
        self.mon.monitor = lambda: [self.mon.item(True, "Backend ажиллаж байна (test, 0.1 с)")]
        self.mon.alerts = lambda: [self.mon.item(True, "Сүүлд 3 мин-ийн өмнө ажилласан (success)")]
        self.dir = tempfile.mkdtemp()
        self.out = os.path.join(self.dir, "admin", "status.json")
        self.mon.OUT = self.out

    def tearDown(self):
        for root, dirs, files in os.walk(self.dir, topdown=False):
            for f in files:
                os.unlink(os.path.join(root, f))
            for d in dirs:
                os.rmdir(os.path.join(root, d))
        os.rmdir(self.dir)

    def quiet_run(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.mon.run()
        return out.getvalue()

    def test_writes_a_safe_report(self):
        self.quiet_run()
        with open(self.out, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(public_guard.violations(json.loads(text)), [])
        self.assertEqual(leaked(text), [])
        self.assertFalse(os.path.exists(self.out + ".tmp"))

    def test_written_file_passes_the_workflow_check(self):
        self.quiet_run()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(public_guard.check_file(self.out), 0)

    def test_unsafe_report_is_not_written_and_old_file_kept(self):
        os.makedirs(os.path.dirname(self.out))
        with open(self.out, "w", encoding="utf-8") as f:
            f.write('{"updated": 1, "employees": []}')
        real = self.mon.analyst

        def leaky():
            items, markets = real()
            items.append(self.mon.item(True, f"Нээлттэй: BTCUSD 15m SELL {OPEN_ENTRY:,.2f}", "info"))
            return items, markets

        self.mon.analyst = leaky
        with self.assertRaises(SystemExit) as ctx:
            printed = io.StringIO()
            with redirect_stdout(printed):
                self.mon.run()
        self.assertEqual(ctx.exception.code, 1)
        with open(self.out, encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"updated": 1, "employees": []}')
        self.assertFalse(os.path.exists(self.out + ".tmp"))
        self.assertEqual(leaked(printed.getvalue()), [])

    def test_unsafe_market_field_is_not_written(self):
        real = self.mon.analyst

        def leaky():
            items, markets = real()
            markets[0]["open"] = [{"side": "SELL", "entry": OPEN_ENTRY}]
            return items, markets

        self.mon.analyst = leaky
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.mon.run()
        self.assertFalse(os.path.exists(self.out))


if __name__ == "__main__":
    unittest.main()
