"""Council decision rules: freshness first, no majority vote, a single veto blocks, agreement is
never counted, default WAIT. Real XAUUSD fixtures; reports are copied and edited to build the
conflict cases. No network, no database.

Run: python -m pytest tests/test_council_decision.py
"""
import copy

import pytest

from council import config as C
from council import snapshot as S
from council.council import decide
from council.runner import run_agents
from council_helpers import open_at, ALL, BROOKS_LONG, FADE_VETOED, HG_LONG, SOUP_VETOED, load, snap


def run(name, **kw):
    s = snap(name, **kw)
    return s, run_agents(s)


def test_real_windows_give_the_documented_decisions():
    want = {HG_LONG: ("LONG", "all_checks_passed", "raschke_inspired"),
            BROOKS_LONG: ("LONG", "all_checks_passed", "brooks_inspired"),
            FADE_VETOED: ("WAIT", "veto", "brooks_inspired"),
            SOUP_VETOED: ("WAIT", "veto", "raschke_inspired")}
    for name, (dec, reason, proposer) in want.items():
        s, reps = run(name)
        d = decide(s, reps, now=s.taken_at)
        assert (d["decision"], d["reason_code"], d.get("proposer")) == (dec, reason, proposer), name


def test_output_has_no_confidence_and_says_it_is_shadow_only():
    s, reps = run(HG_LONG)
    d = decide(s, reps, now=s.taken_at)
    text = str(d).lower()
    assert "confidence" not in text and "probability" not in text
    assert d["shadow_only"] is True and d["majority_vote"] is False
    assert d["counted_agreement_as_confirmation"] is False and d["agreement"]["counted_as_confirmation"] is False
    assert d["experimental"] is True                                   # Holy Grail is experimental


def test_brooks_long_is_not_experimental_and_risk_is_recomputed():
    s, reps = run(BROOKS_LONG)
    d = decide(s, reps, now=s.taken_at)
    r = d["risk"]
    assert d["experimental"] is False
    assert r["rr_after_costs"] >= 2.0 and r["round_trip_cost"] == 0.62 and r["cost_share_of_stop"] <= 0.15
    assert set(r["asymmetry_tiers_4h"]) == {"2R", "3R", "5R"} and r["lot"] is None
    assert "no mandatory 5:1" in r["asymmetry_note"]


# ---------------------------------------------------------------- rule 1: freshness first
def test_old_snapshot_is_wait():
    s, reps = run(HG_LONG)
    d = decide(s, reps, now=s.taken_at + C.SNAPSHOT_MAX_AGE + 1)
    assert (d["decision"], d["decided_by_rule"], d["reason_code"]) == ("WAIT", 1, "snapshot_stale")


def test_stale_decision_timeframe_is_wait_even_with_a_setup():
    candles, now = load(HG_LONG)
    candles["1h"] = candles["1h"][:-5]                                  # newest 1h candle 5+ hours old
    s = S.build(candles, now, market_open=open_at(now), news=[], news_status="ok")
    reps = run_agents(s)
    assert reps["raschke_inspired"]["decision"] == "LONG"                # the setup itself still fires
    d = decide(s, reps, now=s.taken_at)
    assert d["decision"] == "WAIT" and d["reason_code"] == "data" and "1h STALE" in d["summary"]


def test_market_closed_is_wait():
    candles, _ = load(HG_LONG)
    sat = 1767398400 + 12 * 3600
    s = S.build(candles, sat, market_open=open_at(sat), news=[], news_status="ok")
    assert decide(s, run_agents(s), now=s.taken_at)["reason_code"] == "market_closed"


def test_missing_feed_is_wait():
    import main
    s, _ = S.from_market(lambda sym: (_ for _ in ()).throw(TimeoutError()), now=1767246300,
                         market_closed=main.market_closed)
    d = decide(s, run_agents(s), now=s.taken_at)
    assert d["decision"] == "WAIT" and d["reason_code"] == "data"


# ---------------------------------------------------------------- unreliable inputs
def test_report_breaking_the_contract_is_ignored_and_listed():
    s, reps = run(HG_LONG)
    bad = copy.deepcopy(reps)
    bad["raschke_inspired"]["context"] = {"confidence": 90}
    d = decide(s, bad, now=s.taken_at)
    assert d["decision"] == "WAIT" and d["reason_code"] == "no_setup"
    assert any(u["agent"] == "raschke_inspired" and "contract" in u["why"] for u in d["unreliable_inputs"])


def test_report_for_another_snapshot_is_ignored():
    s, reps = run(HG_LONG)
    bad = copy.deepcopy(reps)
    bad["raschke_inspired"]["snapshot_timestamp"] = s.taken_at - 900
    d = decide(s, bad, now=s.taken_at)
    assert d["decision"] == "WAIT"
    assert any("different snapshot" in u["why"] for u in d["unreliable_inputs"])


def test_missing_inputs_are_listed_not_filled():
    s, reps = run(HG_LONG)
    d = decide(s, reps, now=s.taken_at)
    assert any("druckenmiller_inspired: macro.real_yield_10y: DATA UNAVAILABLE" == m for m in d["missing_inputs"])
    assert {"agent": "druckenmiller_inspired", "why": "DATA_UNAVAILABLE"} in d["unreliable_inputs"]


# ---------------------------------------------------------------- rules 2-5
def test_no_setup_agent_proposal_is_wait_whatever_the_regime_agents_say():
    s, reps = run(HG_LONG)
    r = copy.deepcopy(reps)
    r["raschke_inspired"]["decision"] = "WAIT"
    r["soros_inspired"]["decision"] = "LONG"                            # regime agents cannot open a trade
    d = decide(s, r, now=s.taken_at)
    assert (d["decision"], d["decided_by_rule"]) == ("WAIT", 2)


def test_setup_conflict_is_wait():
    s, reps = run(HG_LONG)
    _, other = run(FADE_VETOED)
    r = copy.deepcopy(reps)
    b = copy.deepcopy(other["brooks_inspired"])                         # a real SHORT setup
    b["snapshot_timestamp"] = s.taken_at
    r["brooks_inspired"] = b
    d = decide(s, r, now=s.taken_at)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "setup_conflict")


def test_a_single_veto_beats_every_other_agent():
    _, now = load(HG_LONG)
    news = [{"title": "FOMC Statement", "time": now + 10 * 60, "impact": "High", "country": "USD"}]
    s, reps = run(HG_LONG, news=news)
    r = copy.deepcopy(reps)
    for a in ("soros_inspired", "brooks_inspired"):
        r[a]["decision"] = "LONG"                                       # even "four agree" changes nothing
    d = decide(s, r, now=s.taken_at)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "veto")
    assert any(v["agent"] == "ptj_inspired" and v["code"] == "event_window" for v in d["vetoes"])


def test_soros_counter_trend_veto_blocks_real_short_setups():
    for name in (FADE_VETOED, SOUP_VETOED):
        s, reps = run(name)
        d = decide(s, reps, now=s.taken_at)
        assert d["reason_code"] == "veto"
        assert any(v["agent"] == "soros_inspired" and v["rule"] == "C-S6" for v in d["vetoes"])


def test_failed_test_veto_blocks_the_trend_side():
    s, reps = run(HG_LONG)
    r = copy.deepcopy(reps)
    r["soros_inspired"]["veto"] = {"active": True, "directions": ["LONG"], "code": "failed_test", "rule": "C-S4"}
    r["soros_inspired"]["context"]["stage"] = "failed test"
    d = decide(s, r, now=s.taken_at)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "veto")


def test_vetoes_from_unavailable_agents_are_ignored():
    s, reps = run(HG_LONG)
    r = copy.deepcopy(reps)
    r["druckenmiller_inspired"]["veto"] = {"active": True, "directions": ["LONG"], "code": "x", "rule": None}
    d = decide(s, r, now=s.taken_at)
    assert d["decision"] == "LONG"                                      # DATA_UNAVAILABLE carries no weight


def test_agreement_is_never_counted():
    s, reps = run(HG_LONG)
    base = decide(s, reps, now=s.taken_at)
    r = copy.deepcopy(reps)
    r["soros_inspired"]["decision"] = "LONG"
    more = decide(s, r, now=s.taken_at)
    assert base["decision"] == more["decision"] == "LONG"
    assert more["agreement"]["agents"] == ["soros_inspired", "raschke_inspired"]
    assert more["agreement"]["counted_as_confirmation"] is False
    r["soros_inspired"]["decision"] = "SHORT"                           # disagreement without a veto
    opp = decide(s, r, now=s.taken_at)
    assert opp["decision"] == "LONG" and opp["disagreement"][0]["agent"] == "soros_inspired"


def test_correlated_signals_are_reported():
    s, reps = run(HG_LONG)
    c = decide(s, reps, now=s.taken_at)["correlated_signals"]
    assert any(set(x["agents"]) == {"brooks_inspired", "raschke_inspired"} and "15m.ema20" in x["shared_features"]
               for x in c["shared_features"])
    assert any(m["corr"] == 0.65 for m in c["measured"])


# ---------------------------------------------------------------- rule 7: risk
def _with_setup(reps, **chg):
    r = copy.deepcopy(reps)
    r["raschke_inspired"]["setup"].update(chg)
    return r


def test_rr_below_threshold_is_wait():
    s, reps = run(HG_LONG)
    st = reps["raschke_inspired"]["setup"]
    d = decide(s, _with_setup(reps, target=round(st["entry"] + 0.5, 2)), now=s.taken_at)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "rr_below_threshold")


def test_cost_too_large_is_wait():
    s, reps = run(HG_LONG)
    st = reps["raschke_inspired"]["setup"]
    d = decide(s, _with_setup(reps, stop=round(st["entry"] - 2.0, 2), target=round(st["entry"] + 40, 2)), now=s.taken_at)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "cost_too_large")


@pytest.mark.parametrize("chg", [{"stop": 99999.0}, {"target": 1.0}])
def test_inconsistent_levels_are_wait(chg):
    s, reps = run(HG_LONG)
    d = decide(s, _with_setup(reps, **chg), now=s.taken_at)
    assert (d["decision"], d["reason_code"]) == ("WAIT", "inconsistent_levels")


def test_default_is_wait_on_every_real_window_without_a_setup():
    for name in ALL:
        s, reps = run(name)
        r = copy.deepcopy(reps)
        for a in ("brooks_inspired", "raschke_inspired"):
            r[a]["decision"] = "WAIT"
        assert decide(s, r, now=s.taken_at)["decision"] == "WAIT"
