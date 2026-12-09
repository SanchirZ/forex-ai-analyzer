"""Council agents: each one alone, on the same frozen snapshot of REAL XAUUSD history, plus
SYNTHETIC patterns for single rules (labelled). No network, no database.

Run: python -m pytest tests/test_council_agents.py
"""
import copy
import dataclasses
import inspect
import json

import pytest

from council import config as C
from council import snapshot as S
from council.agents import AGENTS, brooks, druckenmiller, ptj, raschke, soros
from council.report import ContractError, FIELDS, validate
from council.runner import run_agents
from council_helpers import (open_at, ALL, BROOKS_LONG, FADE_VETOED, HG_LONG, SOUP_VETOED, load, snap, synth,
                             synth_flat)


def floor(t, sec):
    return t // sec * sec


# ---------------------------------------------------------------- snapshot contract
def test_snapshot_is_frozen_and_read_only():
    s = snap(HG_LONG)
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.taken_at = 0
    with pytest.raises(TypeError):
        s.candles["15m"] = ()
    with pytest.raises(TypeError):
        s.candles["15m"][0]["c"] = 1.0
    assert isinstance(s.candles["15m"], tuple)


def test_snapshot_keeps_closed_candles_only():
    candles, now = load(HG_LONG)
    last = candles["5m"][-1]
    forming = {"t": now, "o": last["c"], "h": last["c"] + 1, "l": last["c"] - 1, "c": last["c"]}
    candles["5m"] = candles["5m"] + [forming]             # a candle that opened at `now` is still forming
    s = S.build(candles, now, market_open=open_at(now), news=[], news_status="ok")
    for tf, sec in S.TF_SEC.items():
        assert all(c["t"] + sec <= now for c in s.bars(tf)), tf
    assert s.bars("5m")[-1]["t"] != forming["t"]


def test_snapshot_records_time_and_quality():
    s = snap(HG_LONG)
    _, now = load(HG_LONG)
    assert s.taken_at == now
    for tf in C.TIMEFRAMES:
        st = s.data_status[tf]
        assert st["status"] == "OK" and st["bars"] > 0 and st["last_close"] <= now and st["age_sec"] >= 0


def test_snapshot_missing_insufficient_and_stale():
    candles, now = load(HG_LONG)
    candles.pop("4h")
    candles["1h"] = candles["1h"][-10:]
    candles["15m"] = candles["15m"][:-20]                 # newest 15m candle ~5 h old: stale (market open)
    s = S.build(candles, now, market_open=open_at(now), news=[], news_status="ok")
    assert s.status("4h") == "MISSING" and s.status("1h") == "INSUFFICIENT" and s.status("15m") == "STALE"


def test_snapshot_not_stale_while_market_closed():
    candles, now = load(HG_LONG)
    saturday = 1767398400 + 12 * 3600                     # Sat 2026-01-03 12:00 UTC: gold closed
    s = S.build(candles, saturday, market_open=open_at(saturday), news=[], news_status="ok")
    assert not s.market_open and s.status("15m") == "OK"


def test_snapshot_drops_malformed_candles_and_says_so():
    candles, now = load(HG_LONG)
    candles["15m"] = candles["15m"] + [{"t": now - 900, "o": 1, "h": 0.5, "l": 2, "c": 1}]   # high < low
    s = S.build(candles, now, market_open=open_at(now), news=[], news_status="ok")
    assert any("malformed" in p for p in s.problems)


def test_content_key_ignores_clock_and_price_but_not_candles():
    candles, now = load(HG_LONG)
    a = S.build(candles, now, market_open=open_at(now), price=1.0, news=[], news_status="ok")
    b = S.build(candles, now + 30, market_open=open_at(now + 30), price=2.0, news=[], news_status="ok")
    assert a.content_key == b.content_key
    changed = copy.deepcopy(candles)
    changed["15m"][-5]["c"] += 0.01
    changed["15m"][-5]["h"] += 0.01
    assert S.build(changed, now, market_open=open_at(now), news=[], news_status="ok").content_key != a.content_key


def test_missing_inputs_are_never_filled():
    s = snap(HG_LONG)
    assert all(v is None for v in s.macro.values()) and set(s.macro) == set(C.MACRO_INPUTS)
    assert s.journal_r is None


def test_snapshot_from_market_with_a_broken_feed():
    def broken(symbol):
        raise TimeoutError("feed down")
    s, sigs = S.from_market(broken, now=1767246300)
    assert sigs == [] and all(s.status(tf) == "MISSING" for tf in C.TIMEFRAMES)
    assert any("candles: TimeoutError" in p for p in s.problems)


def test_engine_signals_are_not_part_of_the_snapshot():
    candles, now = load(HG_LONG)
    s, sigs = S.from_market(lambda sym: (now, candles, [{"t": now - 900, "dir": 1}]), now=now)
    assert sigs and "signals" not in json.dumps(s.meta()) and not hasattr(s, "signals")


# ---------------------------------------------------------------- independence and the contract
@pytest.mark.parametrize("agent", AGENTS, ids=lambda a: a.AGENT_ID)
def test_agent_signature_takes_only_the_snapshot(agent):
    assert list(inspect.signature(agent.analyze).parameters) == ["snap"]


@pytest.mark.parametrize("name", ALL)
def test_every_agent_obeys_the_contract_on_real_history(name):
    s = snap(name)
    for agent in AGENTS:
        rep = agent.analyze(s)
        validate(rep)
        assert list(rep)[:len(FIELDS)] == list(FIELDS)
        assert rep["snapshot_timestamp"] == s.taken_at
        assert rep["rule_version"] == C.rule_version(agent.AGENT_ID)
        assert rep["evidence_level"] and rep["disclosure"]
        text = json.dumps(rep).lower()
        assert "confidence" not in text and "probability" not in text and "win rate" not in text


@pytest.mark.parametrize("name", ALL)
def test_agents_are_deterministic_and_order_independent(name):
    s = snap(name)
    forward = {a.AGENT_ID: a.analyze(s) for a in AGENTS}
    backward = {a.AGENT_ID: a.analyze(s) for a in reversed(AGENTS)}
    assert forward == backward == run_agents(s)


def test_an_agent_cannot_see_another_agents_report():
    s = snap(HG_LONG)
    alone = raschke.analyze(s)
    for a in AGENTS:                                     # running the others first changes nothing
        a.analyze(s)
    assert raschke.analyze(s) == alone


def test_contract_rejects_confidence_and_bad_values():
    rep = soros.analyze(snap(HG_LONG))
    for bad in ({"decision": "BUY"}, {"status": "OK"}, {"status": "STALE", "decision": "LONG"}):
        with pytest.raises(ContractError):
            validate(dict(rep, **bad))
    with pytest.raises(ContractError):
        validate(dict(rep, context={"confidence_pct": 80}))
    with pytest.raises(ContractError):
        validate(dict(rep, supporting_evidence=[{"fact": "x", "win_probability": 0.6}]))
    r = dict(rep)
    del r["thesis"]
    with pytest.raises(ContractError):
        validate(r)


def test_crashing_agent_gives_data_unavailable_not_a_crash(monkeypatch):
    def boom(snap):
        raise ZeroDivisionError
    monkeypatch.setattr(brooks, "analyze", boom)
    reps = run_agents(snap(HG_LONG))
    assert reps["brooks_inspired"]["status"] == "DATA_UNAVAILABLE" and reps["brooks_inspired"]["decision"] == "WAIT"
    assert reps["raschke_inspired"]["decision"] == "LONG"


# ---------------------------------------------------------------- Soros-inspired (reflexivity)
def _daily(now, closes):
    return synth(closes, floor(now, 86400) - len(closes) * 86400, 86400)


def test_soros_reinforcing_uptrend_is_long_and_vetoes_counter_trend():
    candles, now = load(HG_LONG)
    candles["1d"] = _daily(now, [1000 + 5 * i for i in range(120)])          # SYNTHETIC steady rise
    rep = soros.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["decision"] == "LONG" and rep["context"]["stage"] == "reinforcing"
    assert rep["veto"] == {"active": True, "directions": ["SHORT"], "code": "counter_trend_without_failed_test", "rule": "C-S6"}
    assert rep["entry_conditions"]["type"] == "none"                         # regime only, no entry


def test_soros_failed_test_invalidates_the_trend_side():
    candles, now = load(HG_LONG)
    closes = [1000 + 5 * i for i in range(95)]
    closes += [closes[-1] - 8 * k for k in (1, 2, 3)]                       # pullback: a daily swing low
    closes += [closes[-1] + 6 * k for k in range(1, 13)]                    # recovery
    closes += [closes[-1] - 30 * k for k in (1, 2, 3)]                      # break below that swing low
    candles["1d"] = _daily(now, closes)                                     # SYNTHETIC pattern
    candles["1d"][97]["l"] -= 2                                             # a strict daily swing low
    rep = soros.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["context"]["stage"] == "failed test" and rep["decision"] == "WAIT"
    assert rep["veto"]["directions"] == ["LONG"] and rep["veto"]["code"] == "failed_test"
    assert any("failed test" in c.lower() for c in rep["invalidation_conditions"])


def test_soros_marks_atr_as_proposed_and_macro_as_unavailable():
    rep = soros.analyze(snap(HG_LONG))
    assert "PROPOSED" in rep["evidence_level"] or "proposed" in rep["evidence_level"]
    assert any(d["rule"] == "C-S5" for d in rep["rules_disabled"])
    assert sum("DATA UNAVAILABLE" in m for m in rep["missing_data"]) == len(C.MACRO_INPUTS)


def test_soros_missing_and_stale_daily_data():
    candles, now = load(HG_LONG)
    candles["1d"] = candles["1d"][-30:]
    rep = soros.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["status"] == "DATA_UNAVAILABLE" and rep["decision"] == "WAIT"
    candles, now = load(HG_LONG)
    candles["1d"] = candles["1d"][:-10]                                    # newest daily ~10 days old
    rep = soros.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["status"] == "STALE" and rep["decision"] == "WAIT"


# ---------------------------------------------------------------- PTJ-inspired (preservation)
def test_ptj_never_proposes_and_200d_is_context_only():
    for name in ALL:
        rep = ptj.analyze(snap(name))
        assert rep["decision"] == "WAIT" and rep["role"] == "risk_gate"
        assert rep["veto"]["active"] is False                              # 200d side never vetoes
        assert rep["context"]["sma200_side"] in ("above", "below")
        assert rep["context"]["rr_tiers"] == [2.0, 3.0, 5.0]


def test_ptj_200d_below_is_not_a_veto():
    candles, now = load(HG_LONG)
    candles["1d"] = _daily(now, [3000 - 2 * i for i in range(260)])        # SYNTHETIC: below a falling 200d
    rep = ptj.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["context"]["sma200_side"] == "below" and rep["veto"]["active"] is False


def test_ptj_does_not_impose_five_to_one():
    rep = ptj.analyze(snap(HG_LONG))
    assert any("5:1" in d["why"] for d in rep["rules_disabled"])


def test_ptj_event_window_and_unknown_calendar_veto_both_sides():
    _, now = load(HG_LONG)
    news = [{"title": "Non-Farm Employment Change", "time": now + 20 * 60, "impact": "High", "country": "USD"}]
    rep = ptj.analyze(snap(HG_LONG, news=news))
    assert rep["veto"]["active"] and rep["veto"]["code"] == "event_window"
    assert sorted(rep["veto"]["directions"]) == ["LONG", "SHORT"]
    far = [dict(news[0], time=now + 3 * 3600)]
    assert ptj.analyze(snap(HG_LONG, news=far))["veto"]["active"] is False
    rep = ptj.analyze(snap(HG_LONG, news_status="stale"))
    assert rep["veto"]["code"] == "event_calendar_unavailable"


def test_ptj_drawdown_governor():
    assert ptj.analyze(snap(HG_LONG, journal_r=[1, 2, -1, -1, -1.5]))["context"]["risk_multiplier"] == 0.5
    rep = ptj.analyze(snap(HG_LONG, journal_r=[2, -2, -2, -2.5]))
    assert rep["veto"]["code"] == "drawdown_lock"
    rep = ptj.analyze(snap(HG_LONG))
    assert any("journal R series: DATA UNAVAILABLE" in m for m in rep["missing_data"])


def test_ptj_vetoes_stale_decision_data():
    candles, now = load(HG_LONG)
    candles["5m"] = candles["5m"][:-30]
    rep = ptj.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["veto"]["active"] and any(v["code"] == "stale_data" for v in rep["veto"]["all"])


# ---------------------------------------------------------------- Druckenmiller-inspired (liquidity)
def test_druckenmiller_without_macro_data_is_unavailable():
    for name in ALL:
        rep = druckenmiller.analyze(snap(name))
        assert rep["status"] == "DATA_UNAVAILABLE" and rep["decision"] == "WAIT"
        assert len(rep["missing_data"]) == len(C.MACRO_INPUTS) and not rep["veto"]["active"]


def test_druckenmiller_never_uses_eurusd():
    rep = druckenmiller.analyze(snap(HG_LONG))
    assert any("EURUSD" in d["rule"] for d in rep["rules_disabled"])
    assert not any("eur" in f.lower() for f in rep["features_used"])


def test_druckenmiller_with_macro_inputs_still_has_no_weight():
    macro = {k: {"value": 1.0, "as_of": "2026-01-01", "source": "test input"} for k in C.MACRO_INPUTS}
    rep = druckenmiller.analyze(snap(HG_LONG, macro=macro))
    assert rep["status"] == "VALID" and rep["decision"] == "WAIT" and not rep["veto"]["active"]
    partial = dict(macro, broad_dollar=None)
    assert druckenmiller.analyze(snap(HG_LONG, macro=partial))["status"] == "DATA_UNAVAILABLE"


# ---------------------------------------------------------------- Brooks-inspired (price action)
def test_brooks_trend_pullback_on_real_15m():
    s = snap(BROOKS_LONG)
    rep = brooks.analyze(s)
    st = rep["setup"]
    assert rep["decision"] == "LONG" and st["name"] == "trend_pullback" and st["tf"] == "15m"
    sig = s.bars("15m")[-1]
    assert st["entry"] == round(sig["h"] + 0.01, 2)                        # stop one tick above the signal bar
    assert st["stop"] == round(sig["l"] - 0.36, 2)                         # B3: beyond the bar + tick + spread
    assert st["target"] > st["entry"] and st["rr_after_costs"] >= 2.0 and st["cost_share"] <= 0.15
    assert len(st["reasons"]) >= 2                                         # B4


def test_brooks_failed_breakout_fade_on_real_5m():
    rep = brooks.analyze(snap(FADE_VETOED))
    assert rep["decision"] == "SHORT" and rep["setup"]["name"] == "failed_breakout_fade"
    assert rep["setup"]["stop"] > rep["setup"]["entry"] > rep["setup"]["target"]


def test_brooks_second_entries_and_breakout_entries_disabled():
    rep = brooks.analyze(snap(HG_LONG))
    rules = " ".join(d["rule"] for d in rep["rules_disabled"])
    assert "H2/L2" in rules and "B2-strong" in rules and "breakout entries" in rules


def test_brooks_barbwire_vetoes_intraday_entries():
    candles, now = load(HG_LONG)
    candles["15m"] = synth_flat(120, floor(now, 900) - 120 * 900, 900)       # SYNTHETIC tight range
    rep = brooks.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["decision"] == "WAIT" and rep["veto"]["code"] == "tight_range"
    assert sorted(rep["veto"]["directions"]) == ["LONG", "SHORT"]


def test_brooks_rejects_setups_below_two_r_or_with_large_cost():
    rep = brooks.analyze(snap(HG_LONG))                                    # 5m pullback seen, R:R too small
    assert rep["decision"] == "WAIT"
    assert any("rejected" in e["fact"] for e in rep["contradicting_evidence"])


def test_brooks_stale_or_missing_data():
    candles, now = load(HG_LONG)
    candles["15m"] = candles["15m"][:-40]
    candles["5m"] = candles["5m"][:-60]
    assert brooks.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))["status"] == "STALE"
    candles.pop("15m")
    candles.pop("5m")
    assert brooks.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))["status"] == "DATA_UNAVAILABLE"


# ---------------------------------------------------------------- Raschke-inspired (momentum setups)
def test_raschke_holy_grail_is_experimental_and_adapted():
    s = snap(HG_LONG)
    rep = raschke.analyze(s)
    st = rep["setup"]
    assert rep["decision"] == "LONG" and st["name"] == "holy_grail"
    assert st["experimental"] is True and st["adapted"] is True and st["time_stop_bars"] == 6
    sig = s.bars("15m")[-1]
    assert st["entry"] == round(sig["h"] + 0.01, 2) and st["stop"] == round(sig["l"] - 0.36, 2)
    assert "EXPERIMENTAL" in " ".join(rep["risk_notes"])


def test_raschke_turtle_soup_is_experimental():
    rep = raschke.analyze(snap(SOUP_VETOED))
    assert rep["decision"] == "SHORT" and rep["setup"]["name"] == "turtle_soup" and rep["setup"]["experimental"]
    assert rep["setup"]["prior_extreme_bars_ago"] >= 4


def test_raschke_transition_regime_waits():
    rep = raschke.analyze(snap(BROOKS_LONG))
    assert rep["decision"] == "WAIT" and "transition" in rep["market_regime"]


def test_raschke_disabled_setups():
    rules = " ".join(d["rule"] for d in raschke.analyze(snap(HG_LONG))["rules_disabled"])
    assert "80-20" in rules and "Anti" in rules


def test_raschke_3_10_definition():
    from council.indicators import osc_3_10, sma
    xs = [float(x * x % 17) for x in range(60)]
    line, sig = osc_3_10(xs)
    a, b = sma(xs, 3), sma(xs, 10)
    assert line[30] == pytest.approx(a[30] - b[30])
    assert sig[40] == pytest.approx(sum(line[25:41]) / 16)


def test_raschke_stale_data():
    candles, now = load(HG_LONG)
    candles["15m"] = candles["15m"][:-40]
    rep = raschke.analyze(S.build(candles, now, market_open=open_at(now), news=[], news_status="ok"))
    assert rep["status"] == "STALE" and rep["decision"] == "WAIT"
