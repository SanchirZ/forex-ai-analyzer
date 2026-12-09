"""Evidence analysts (Data Quality, Volume Profile, Order Flow), the candidate signal, the metrics
and the Shadow Mode recording. REAL fixtures (tests/fixtures/council) unless a test says SYNTHETIC."""
import copy

import pytest

from council import candidate, metrics, runner, store
from council import config as C
from council import snapshot as S
from council.evidence import data_quality as DQ
from council.evidence import order_flow as OF
from council.evidence import volume as V
from council.evidence import volume_profile as VP
from council_helpers import ALL, BROOKS_LONG, HG_LONG, SOUP_VETOED, load, open_at, snap


def evidence(s):
    return {a.AGENT_ID: a.analyze(s) for a in (DQ, VP, OF)}


# ---------- reports on real data ----------
@pytest.mark.parametrize("name", ALL)
def test_analysts_never_trade_and_orderflow_is_unavailable(name):
    ev = evidence(snap(name))
    for r in ev.values():
        assert r["decision"] == "WAIT"
        for bad in ("confidence", "probab", "win_rate", "certainty"):
            assert bad not in str(r).lower()
    of = ev["order_flow_analyst"]
    assert of["status"] == "DATA_UNAVAILABLE" and of["missing_data"]
    assert ev["data_quality_analyst"]["context"]["orderflow"] == "UNAVAILABLE"


def test_volume_profile_levels_on_real_fixture():
    r = VP.analyze(snap(HG_LONG))
    c = r["context"]
    assert r["status"] == "VALID"
    assert (c["poc"], c["vah"], c["val"]) == (4344.29, 4367.24, 4334.45)
    assert c["val"] <= c["poc"] <= c["vah"] and c["location"] == "in_value_above_poc"


def test_data_quality_flags_real_5m_holes():
    # xau_20260101_0545: PAXG 5m has 11 missing 5m slots in the window -> price graded BAD, veto
    r = DQ.analyze(snap(HG_LONG))
    assert r["context"]["price"] == "BAD" and r["veto"]["active"]
    r = DQ.analyze(snap(SOUP_VETOED))
    assert r["context"]["price"] == "OK" and not (r["veto"] or {}).get("active")


def test_reference_day_skips_partial_sunday():
    candles, now = load(SOUP_VETOED)                    # Monday 2026-01-05: Sunday has only a few bars
    p = [c for c in candles["15m"] if c["t"] + 900 <= now]
    day = V.reference_day(p, now // V.DAY, 900, C.VOLUME_PROFILE["min_day_bars"])     # day index
    assert S.time.strftime("%a", S.time.gmtime(day * V.DAY)) == "Fri"


def test_missing_volume_is_data_unavailable():
    candles, now = load(BROOKS_LONG)
    for tf in candles:
        for c in candles[tf]:
            c["v"] = None
    s = S.build(candles, now, market_open=open_at(now), news=[], news_status="ok")
    assert VP.analyze(s)["status"] == "DATA_UNAVAILABLE"
    assert DQ.analyze(s)["context"]["volume"] != "OK"


def test_volume_scale_break_is_unreliable():
    # SYNTHETIC change of venue: the latest day's volume is 500x the earlier days'
    candles, now = load(BROOKS_LONG)
    p = [c for c in candles["15m"] if c["t"] + 900 <= now]
    ref = V.reference_day(p, now // V.DAY, 900, 0.8)
    assert V.day_quality(p, ref, 900, C.DATA_QUALITY)[0] == "OK"
    q = [dict(c, v=(c["v"] or 0) * 500 if c["t"] // V.DAY == ref else c["v"]) for c in p]
    grade, why, _ = V.day_quality(q, ref, 900, C.DATA_QUALITY)
    assert grade == "UNRELIABLE" and any("scale" in w or "x" in w for w in why)


# ---------- order flow validation (SYNTHETIC input) ----------
def book(now, **kw):
    b = {"kind": "L2", "instrument": "GC", "venue": "SYNTHETIC-TEST", "as_of": now,
         "bids": [[2000 - i * 0.1, 5] for i in range(5)], "asks": [[2000.1 + i * 0.1, 3] for i in range(5)],
         "trades": [[now - 10, 2000.1, 4, "buy"], [now - 20, 2000.0, 1, "sell"]]}
    b.update(kw)
    return b


@pytest.mark.parametrize("bad", [{"kind": "BBO"}, {"instrument": "PAXG-USD"}, {"venue": ""},
                                 {"bids": [[2000, 1]]}, {"asks": [[1999, 1]] * 5}])
def test_orderflow_rejects_invalid_input(bad):
    candles, now = load(BROOKS_LONG)
    s = S.build(candles, now, market_open=True, news=[], orderflow=book(now, **bad))
    r = OF.analyze(s)
    assert r["status"] == "DATA_UNAVAILABLE" and r["data_quality"]["orderflow"] == "REJECTED"


def test_orderflow_rejects_stale_book():
    candles, now = load(BROOKS_LONG)
    s = S.build(candles, now, market_open=True, news=[], orderflow=book(now - 60))
    assert OF.analyze(s)["status"] == "DATA_UNAVAILABLE"


def test_valid_synthetic_l2_is_context_only():
    candles, now = load(BROOKS_LONG)
    s = S.build(candles, now, market_open=True, news=[], orderflow=book(now))
    r = OF.analyze(s)
    assert r["status"] == "VALID" and r["decision"] == "WAIT"
    assert r["context"]["book_imbalance_top"] == 0.25 and r["context"]["aggressor_delta"] == 3.0
    assert candidate.rules({"dir": 1, "entry": 1, "sl": 0, "tps": [2]}, {"order_flow_analyst": r})["OF-1"]["result"] \
        == "disabled"


# ---------- candidate rules ----------
def fake_ev(poc=100.0, vah=104.0, val=96.0, vol="OK", veto=False, vp_status="VALID"):
    return {"data_quality_analyst": {"status": "VALID", "veto": {"active": veto},
                                     "context": {"volume": vol, "issues": ["5m: holes"] if veto else []}},
            "volume_profile_analyst": {"status": vp_status, "context": {"poc": poc, "vah": vah, "val": val}},
            "order_flow_analyst": {"status": "DATA_UNAVAILABLE"}}


SIG = {"kind": "pb", "tf": "15m", "t": 1000, "dir": 1, "entry": 102.0, "sl": 100.0, "tps": [106.0, 110.0]}


def test_candidate_keeps_or_blocks_without_changing_old():
    old = copy.deepcopy(SIG)
    res = candidate.evaluate(SIG, fake_ev())
    assert SIG == old and res["old"]["decision"] == "BUY" and res["shadow_only"]
    assert res["rules"]["VP-1"]["result"] == "pass"
    assert res["rules"]["VP-2"]["result"] == "pass"            # VAH 104 is 1R away (> 0.5R)
    assert res["candidate"]["decision"] == "BUY"
    near = candidate.evaluate(SIG, fake_ev(vah=102.5))         # level 0.25R ahead of entry
    assert near["rules"]["VP-2"]["result"] == "block" and near["variants"]["VP2"]["decision"] == "WAIT"
    below = candidate.evaluate(SIG, fake_ev(poc=103.0))        # BUY below POC
    assert below["rules"]["VP-1"]["result"] == "block" and below["candidate"]["decision"] == "WAIT"
    sell = candidate.evaluate(dict(SIG, dir=-1, entry=98.0, sl=100.0, tps=[94.0]), fake_ev())
    assert sell["rules"]["VP-1"]["result"] == "pass"


def test_candidate_unavailable_inputs_do_not_block():
    for ev in (fake_ev(vol="UNRELIABLE"), fake_ev(vp_status="DATA_UNAVAILABLE"), {}):
        res = candidate.evaluate(SIG, ev)
        assert res["rules"]["VP-1"]["result"] == "unavailable" and res["variants"]["VP1+VP2"]["decision"] == "BUY"
    assert candidate.evaluate(SIG, fake_ev(veto=True))["variants"]["DQ"]["decision"] == "WAIT"
    assert candidate.evaluate(SIG, fake_ev())["rules"]["OF-1"]["result"] == "unavailable"


# ---------- metrics ----------
def test_metrics_on_known_trades():
    tr = [{"r": 2.0, "risk": 0.62, "result": "TP2"}, {"r": -1.0, "risk": 0.62, "result": "SL"},
          {"r": -1.0, "risk": 0.62, "result": "SL"}, {"r": 3.0, "risk": 0.62, "result": "TP2"}]
    s = metrics.summary(tr)                                    # cost 0.62 / risk 0.62 = 1R each
    # net R: +1, -2, -2, +2
    assert s["n"] == 4 and s["expectancy_r"] == -0.25 and s["total_r"] == -1.0
    assert s["win_rate"] == 0.5 and s["profit_factor"] == 0.75
    assert s["max_drawdown_r"] == -4.0 and s["false_signal_rate"] == 0.5
    b = metrics.summary(tr, cost=0.0)
    assert b["expectancy_r"] == 0.75 and b["profit_factor"] == 2.5
    assert metrics.summary([])["n"] == 0


def test_bootstrap_is_deterministic():
    a = [{"r": x, "risk": 10, "result": "TP2" if x > 0 else "SL"} for x in (1, -1, 2, -1, 1.5)]
    assert metrics.bootstrap_diff(a[:3], a) == metrics.bootstrap_diff(a[:3], a)
    assert metrics.bootstrap_diff(a[:1], a) is None


# ---------- shadow recording ----------
def test_fresh_signals_only_recent_closed_bars():
    sigs = [{"t": 1000 * 900, "tf": "15m"}, {"t": 1000 * 900 - 900 * 5, "tf": "15m"},
            {"t": 1000 * 900 + 900, "tf": "15m"}]
    fresh = runner.fresh_signals(sigs, 1000 * 900 + 900)
    assert fresh == [sigs[0]]


def test_shadow_records_once_and_fills_outcome(api):
    s = snap(BROOKS_LONG)
    t = (s.taken_at // 900 - 1) * 900
    sig = {"kind": "pb", "tf": "15m", "t": t, "dir": 1, "entry": 100.0, "sl": 98.0, "tps": [102.0, 104.0],
           "result": None, "r": None}
    ev = runner.run_evidence(s)
    assert runner.record_candidates([sig], s, ev, s.taken_at) == {"recorded": 1, "outcomes": 0}
    assert runner.record_candidates([sig], s, ev, s.taken_at) == {"recorded": 0, "outcomes": 0}
    doc = api.db[store.CANDS].docs[candidate.signal_id(sig)]
    assert doc["old"]["decision"] == "BUY" and doc["outcome"] is None and doc["shadow_only"]
    done = dict(sig, result="TP2", r=2.0, exit_t=t + 9000)
    assert runner.record_candidates([done], s, ev, s.taken_at + 9000)["outcomes"] == 1
    assert api.db[store.CANDS].docs[candidate.signal_id(sig)]["outcome"]["r"] == 2.0
    rep = runner.candidate_report()
    assert rep["closed"] == 1 and rep["forward_metrics"]["old"]["n"] == 1
    assert rep["orderflow"].startswith("DATA_UNAVAILABLE")


def test_candidates_endpoint_is_admin_only(api):
    assert api.client.get("/council/candidates").status_code == 401
    h = {"Authorization": "Bearer " + api.owner_token()}
    r = api.client.get("/council/candidates", headers=h)
    assert r.status_code == 200 and r.json()["closed"] == 0
