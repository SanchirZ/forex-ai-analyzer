"""ratelimit.py: reserve-first counting under parallel requests, the shared MongoDB layer and
what happens when MongoDB is duplicate-racing, slow or down. No real MongoDB (tests/fakedb.py)."""
import datetime as dt
import threading

import pytest

import fakedb
import ratelimit

IP = "198.51.100.23"


@pytest.fixture
def store():
    coll = fakedb.Database()["ratelimit"]
    ratelimit.set_collection(coll)
    yield coll
    ratelimit.reset()


def _parallel(fn, n):
    out, gate = [], threading.Barrier(n)

    def run():
        gate.wait()
        out.append(fn())
    ts = [threading.Thread(target=run) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return out


def test_parallel_attempts_cannot_pass_the_limit(store):
    lim = ratelimit.Limiter("t", 10, 600)
    got = _parallel(lambda: lim.reserve(IP), 40)
    assert sum(t is not None for t in got) == 10


def test_memory_only_limiter_parallel(store):
    lim = ratelimit.Limiter("t", 10, 600, shared=False)
    assert sum(t is not None for t in _parallel(lambda: lim.reserve(IP), 40)) == 10
    assert store.calls == 0                                  # not shared: MongoDB never used


def test_refund_gives_the_attempt_back_once(store):
    lim = ratelimit.Limiter("t", 2, 600)
    t = lim.reserve(IP)
    t.refund()
    t.refund()                                               # twice: still one refund
    assert lim.reserve(IP) and lim.reserve(IP)
    assert lim.reserve(IP) is None
    assert sum(d["n"] for d in store.docs.values()) == 2


def test_two_servers_share_one_limit(store):
    a, b = ratelimit.Limiter("t", 5, 600), ratelimit.Limiter("t", 5, 600)   # two processes, one MongoDB
    got = [a.reserve(IP) for _ in range(3)] + [b.reserve(IP) for _ in range(3)]
    assert sum(t is not None for t in got) == 5


def test_limit_survives_a_restart(store):
    for _ in range(5):
        ratelimit.Limiter("t", 5, 600).reserve(IP)
    assert ratelimit.Limiter("t", 5, 600).reserve(IP) is None   # fresh memory, same MongoDB


def test_duplicate_key_from_another_server_is_retried(store):
    lim = ratelimit.Limiter("t", 5, 600)
    store.dup_next = 1
    assert lim.reserve(IP) is not None
    (doc,) = store.docs.values()
    assert doc["n"] == 2                                     # the other server's 1 + ours
    assert not ratelimit.degraded()


def test_counters_expire_by_date_and_hold_no_raw_ip(store):
    lim = ratelimit.Limiter("t", 5, 600)
    lim.reserve(IP)
    (doc,) = store.docs.values()
    assert isinstance(doc["expires"], dt.datetime) and doc["expires"].tzinfo is not None
    assert doc["expires"] > dt.datetime.now(dt.timezone.utc)
    assert IP not in repr(doc)
    assert store.indexes["ratelimit_ttl"][2] == {"expireAfterSeconds": 0}


def test_store_down_memory_still_limits(store, capsys):
    store.fail = fakedb.ServerSelectionTimeoutError("no servers")
    lim = ratelimit.Limiter("t", 3, 600)
    got = [lim.reserve(IP) for _ in range(5)]
    assert sum(t is not None for t in got) == 3              # never fail-open
    assert ratelimit.degraded()
    assert lim.reserve("198.51.100.99") is not None          # never fail-closed for everyone
    assert capsys.readouterr().out.count("degraded to memory") == 1


def test_breaker_skips_mongodb_then_comes_back(store, monkeypatch):
    now = [1_000_000.0]
    monkeypatch.setattr(ratelimit, "_now", lambda: now[0])
    store.fail = fakedb.ServerSelectionTimeoutError("down")
    lim = ratelimit.Limiter("t", 100, 600)
    lim.reserve(IP)
    calls = store.calls
    lim.reserve(IP)
    assert store.calls == calls                              # breaker open: MongoDB left alone
    store.fail = None
    now[0] += ratelimit.COOLDOWN + 1
    assert not ratelimit.degraded()
    lim.reserve(IP)
    assert store.calls > calls and store.docs                # back to sharing


def test_slow_store_opens_the_breaker(store, monkeypatch):
    monkeypatch.setattr(ratelimit, "BUDGET", 0.05)
    store.delay = 0.1
    lim = ratelimit.Limiter("t", 5, 600)
    assert lim.reserve(IP) is not None
    assert ratelimit.degraded()


def test_ttl_index_conflict_does_not_break_limits(store, capsys):
    store.indexes["ratelimit_ttl"] = ([("expires", 1)], False, {"expireAfterSeconds": 3600})
    lim = ratelimit.Limiter("t", 2, 600)
    assert lim.reserve(IP) and lim.reserve(IP)
    assert lim.reserve(IP) is None
    assert "TTL index not ensured" in capsys.readouterr().out


def test_no_mongodb_configured(monkeypatch):
    ratelimit.reset()
    monkeypatch.delenv("MONGODB_URI", raising=False)
    lim = ratelimit.Limiter("t", 2, 600)
    assert lim.reserve(IP) and lim.reserve(IP)
    assert lim.reserve(IP) is None


def test_http_parallel_wrong_passwords_are_capped(api):
    """40 wrong passwords at once from one IP: at most 10 are checked, the rest get 429."""
    api.register("victim@example.com")
    codes = _parallel(lambda: api.login("victim@example.com", "wrong-password", ip="203.0.113.5").status_code, 40)
    assert codes.count(401) == 10 and codes.count(429) == 30


def test_http_successful_logins_do_not_count(api):
    api.register("me@example.com")
    for _ in range(15):
        assert api.login("me@example.com", "correct-horse-1").status_code == 200
