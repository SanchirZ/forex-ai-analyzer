import json
import time

from alerts import notify


def test_failed_refresh_does_not_renew_old_calendar(tmp_path, monkeypatch):
    path = tmp_path / "news.json"
    stamp = int(time.time()) - 4 * 3600
    events = [{"title": "NFP", "time": stamp}]
    path.write_text(json.dumps({"updated": stamp, "events": events}), encoding="utf-8")
    monkeypatch.setattr(notify, "NEWS_FILE", str(path))
    monkeypatch.setattr(notify.main, "get_news", lambda: events)
    monkeypatch.setattr(notify.main, "news_status", lambda: {"status": "stale", "updated": stamp})
    assert notify.load_news() == (events, "stale")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["updated"] == stamp and saved["stale"] is True


def test_successful_empty_calendar_clears_previous_events(tmp_path, monkeypatch):
    path = tmp_path / "news.json"
    stamp = int(time.time())
    path.write_text(json.dumps({"updated": stamp - 7200, "events": [{"title": "old", "time": stamp}]}), encoding="utf-8")
    monkeypatch.setattr(notify, "NEWS_FILE", str(path))
    monkeypatch.setattr(notify.main, "get_news", lambda: [])
    monkeypatch.setattr(notify.main, "news_status", lambda: {"status": "ok", "updated": stamp})
    assert notify.load_news() == ([], "ok")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["events"] == [] and saved["updated"] == stamp and saved["stale"] is False


def test_missing_calendar_is_unavailable(tmp_path, monkeypatch):
    path = tmp_path / "news.json"
    monkeypatch.setattr(notify, "NEWS_FILE", str(path))
    monkeypatch.setattr(notify.main, "get_news", lambda: [])
    monkeypatch.setattr(notify.main, "news_status", lambda: {"status": "unavailable", "updated": None})
    assert notify.load_news() == ([], "unavailable")
    assert json.loads(path.read_text(encoding="utf-8"))["updated"] is None
