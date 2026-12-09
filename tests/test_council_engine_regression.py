"""Existing signal engine regression: the Council must not change engine.py's output or state.

engine_golden.json holds engine.all_signals('xau', window) for each REAL fixture window, made
with engine.py of origin/main 522d131 before any Council code existed. The test runs the engine
again (before and after a full Council run) and compares exactly.

Run: python -m pytest tests/test_council_engine_regression.py
"""
import json
import os

import pytest

import engine
from council.council import decide
from council.runner import run_agents
from council_helpers import open_at, ALL, FIX, load, snap

GOLDEN = json.load(open(os.path.join(FIX, "engine_golden.json")))["signals"]


def _engine(name):
    candles, _ = load(name)
    return json.loads(json.dumps(engine.all_signals("xau", candles)))


def _module_state():
    keep = {}
    for k, v in vars(engine).items():
        if k.startswith("__"):
            continue
        if callable(v):
            keep[k] = id(v)
        else:
            try:
                keep[k] = json.dumps(v, sort_keys=True, default=repr)
            except (TypeError, ValueError):
                keep[k] = repr(v)
    return keep


@pytest.mark.parametrize("name", ALL)
def test_engine_output_matches_golden(name):
    assert _engine(name) == GOLDEN[name + ".json.gz"]


def test_council_run_does_not_change_engine_output_or_state():
    state = _module_state()
    for name in ALL:
        s = snap(name)
        decide(s, run_agents(s), now=s.taken_at)
    assert _module_state() == state
    for name in ALL:
        assert _engine(name) == GOLDEN[name + ".json.gz"]


def test_council_does_not_mutate_the_candles_it_was_given():
    candles, now = load(ALL[0])
    copy = json.loads(json.dumps(candles))
    from council import snapshot as S
    s = S.build(candles, now, market_open=open_at(now), news=[], news_status="ok")
    decide(s, run_agents(s), now=s.taken_at)
    assert candles == copy
