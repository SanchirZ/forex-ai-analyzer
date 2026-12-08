"""admin/public_guard.py: the public status report must never carry open-trade data.

Run:  python -m unittest discover -s tests      (or: python -m pytest tests)
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "admin"))
import public_guard  # noqa: E402


def clean_report():
    """The shape monitor.run() writes, with safe content only."""
    return {
        "updated": 1796700000,
        "employees": [
            {"id": "monitor", "name": "Хяналтын ажилтан", "role": "Сайт, график, үнэ зөв ажиллаж байгааг шалгана",
             "every": "цаг тутам", "status": "ok",
             "items": [{"ok": True, "level": "ok", "text": "Backend ажиллаж байна (2026.12.08-warroom, 0.4 с)"},
                       {"ok": True, "level": "ok", "text": "XAUUSD 5m: 1000 лаа, 1.2 с"},
                       {"ok": False, "level": "warn", "text": "Алтны spot үнэтэй харьцуулж чадсангүй (SSLError)"}]},
            {"id": "analyst", "name": "Сигналын шинжээч", "role": "Сигнал, нээлт хаалтын статистик",
             "every": "цаг тутам", "status": "ok",
             "items": [{"ok": True, "level": "ok", "text": "Premium графикууд дээр одоо 12 сигнал харагдаж байна"},
                       {"ok": True, "level": "info", "text": "Журнал (шинэ дүрэм): 4 хаагдсан, 2 ашигтай, нийт -1.64R"}],
             "markets": [{"market": "XAUUSD 5m", "days": 3.5, "signals": 6, "closed": 5, "wins": 3, "total_r": 1.25}]},
            {"id": "alerts", "name": "Telegram мэдэгдэгч", "role": "Шинэ сигнал гармагц Telegram-д мэдэгдэнэ",
             "every": "5 минут тутам (таймертай бол)", "status": "ok",
             "items": [{"ok": True, "level": "ok", "text": "Сүүлд 4 мин-ийн өмнө ажилласан (success); сүүлийн 24 цагт 280 удаа"}]},
        ],
    }


def analyst(report):
    return next(e for e in report["employees"] if e["id"] == "analyst")


class CleanReport(unittest.TestCase):
    def test_clean_report_passes(self):
        self.assertEqual(public_guard.violations(clean_report()), [])

    def test_report_without_markets_passes(self):
        r = clean_report()
        del analyst(r)["markets"]
        self.assertEqual(public_guard.violations(r), [])


class OpenTradeData(unittest.TestCase):
    """Each way the old report leaked an open trade, and close variants of it."""

    def assertUnsafe(self, report):
        bad = public_guard.violations(report)
        self.assertTrue(bad, "the guard let unsafe data through")
        return bad

    def test_old_open_list_in_market(self):
        r = clean_report()
        analyst(r)["markets"][0]["open"] = [{"side": "SELL", "tf": "15m", "kind": "vp", "entry": 46664.83,
                                             "at": "12-08 22:45"}]
        self.assertUnsafe(r)

    def test_old_setup_fields_in_market(self):
        for key, value in (("stage", "ready"), ("headline", "Удахгүй сигнал гарч магадгүй")):
            r = clean_report()
            analyst(r)["markets"][0][key] = value
            self.assertUnsafe(r)

    def test_old_open_trade_line_in_items(self):
        r = clean_report()
        analyst(r)["items"].append({"ok": True, "level": "info",
                                    "text": "Нээлттэй: BTCUSD 15m SELL VP 46,664.83 (12-08 22:45 УБ цаг)"})
        self.assertUnsafe(r)

    def test_trade_levels_in_text(self):
        for text in ("XAUUSD 5m BUY", "sell signal", "Entry 2650.10", "SL 2640", "TP1 2660", "tp2 hit",
                     "stop loss 2640", "Take-Profit 2660", "нээлттэй арилжаа 1"):
            r = clean_report()
            analyst(r)["items"].append({"ok": True, "level": "info", "text": text})
            with self.subTest(text=text):
                self.assertUnsafe(r)

    def test_level_keys_anywhere(self):
        for where in ("top", "employee", "item", "market"):
            for key in ("entry", "sl", "tps", "tp1", "side", "dir", "events"):
                r = clean_report()
                target = {"top": r, "employee": analyst(r), "item": analyst(r)["items"][0],
                          "market": analyst(r)["markets"][0]}[where]
                target[key] = 1
                with self.subTest(where=where, key=key):
                    self.assertUnsafe(r)

    def test_market_numbers_must_be_numbers(self):
        r = clean_report()
        analyst(r)["markets"][0]["signals"] = "SELL @ 46664"
        self.assertUnsafe(r)
        r = clean_report()
        analyst(r)["markets"][0]["wins"] = True
        self.assertUnsafe(r)

    def test_wrong_shapes(self):
        for bad in ([], "x", {"employees": "x"}, {"employees": [1]}, {"employees": [{"items": [1]}]},
                    {"employees": [{"markets": {"entry": 1}}]}):
            with self.subTest(bad=bad):
                self.assertUnsafe(bad)

    def test_messages_never_quote_the_value(self):
        r = clean_report()
        analyst(r)["items"].append({"ok": True, "level": "info", "text": "Нээлттэй: XAUUSD 5m BUY 2,651.37"})
        analyst(r)["markets"][0]["entry_2651_37"] = 2651.37
        text = "\n".join(self.assertUnsafe(r))
        self.assertNotIn("2,651.37", text)
        self.assertNotIn("2651.37", text)
        self.assertNotIn("BUY", text)


class CheckFile(unittest.TestCase):
    def _file(self, data):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        with f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
        self.addCleanup(os.unlink, f.name)
        return f.name

    def run_check(self, path):
        out = io.StringIO()
        with redirect_stdout(out):
            code = public_guard.check_file(path)
        return code, out.getvalue()

    def test_safe_file(self):
        code, _ = self.run_check(self._file(clean_report()))
        self.assertEqual(code, 0)

    def test_unsafe_file(self):
        r = clean_report()
        analyst(r)["items"].append({"ok": True, "level": "info", "text": "Нээлттэй: BTCUSD 15m SELL 46,664.83"})
        code, out = self.run_check(self._file(r))
        self.assertEqual(code, 1)
        self.assertNotIn("46,664.83", out)

    def test_missing_or_broken_file_is_unsafe(self):
        self.assertEqual(self.run_check(os.path.join(tempfile.gettempdir(), "no-such-status.json"))[0], 1)
        self.assertEqual(self.run_check(self._file("{not json"))[0], 1)


if __name__ == "__main__":
    unittest.main()
