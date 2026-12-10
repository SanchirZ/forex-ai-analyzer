"""Every parameter the Council uses, with the research rule it comes from.

Status words follow research/rule_evidence_matrix.md:
  candidate - implemented, must still be tested out of sample (Phase 3)
  context   - reported, never decides
  disabled  - not implemented on purpose (data or verification missing)
  policy    - product safety rule, not attributed to any trader
  experimental - implemented, verification of the original rule text still pending

No parameter here is a validated optimum. None was fitted to profit.
"""
import hashlib
import json

SYMBOL = "XAUUSD"

# ---------------------------------------------------------------- costs (research/backtest_costs.py)
SPREAD = 0.35            # USD/oz, engine.COST["xau"]
SLIPPAGE = 0.10          # per side
COMMISSION = 0.07        # round trip, $7 per 100 oz lot
ROUND_TRIP_COST = round(SPREAD + 2 * SLIPPAGE + COMMISSION, 2)   # 0.62 USD/oz
TICK = 0.01

# ---------------------------------------------------------------- snapshot / freshness (policy)
TIMEFRAMES = ("5m", "15m", "1h", "4h", "1d")
# a closed candle older than this (seconds after it closed) is stale while the market is open;
# the intraday values are the War Room's (warroom/analysis.py STALE), 1d allows a weekend
STALE_AFTER = {"5m": 1800, "15m": 3600, "1h": 3 * 3600, "4h": 9 * 3600, "1d": 4 * 86400}
MIN_BARS = {"5m": 60, "15m": 60, "1h": 60, "4h": 60, "1d": 60}
MAX_BARS = {"5m": 400, "15m": 400, "1h": 400, "4h": 300, "1d": 300}
DECISION_TFS = ("5m", "15m", "1h")      # Council data gate (rule 1): these must be fresh
SNAPSHOT_MAX_AGE = 120                  # seconds between taking a snapshot and deciding on it

# ---------------------------------------------------------------- reflexivity (Soros-inspired)
SOROS = {
    "sma": 50, "slope_days": 20,                 # C-S1 persistence (proxy from Phase 1.1)
    "roc": (10, 20, 40),                         # C-S2 acceleration (context)
    "atr": 14, "test_atr": 1.5, "test_lookback": 20,   # C-S3: PROPOSED parameter, NOT a Soros rule
    "pivot": 3,                                  # C-S4 daily swing confirmation width
}
# ---------------------------------------------------------------- preservation (PTJ-inspired)
PTJ = {
    "sma": 200, "slope_days": 20,                # C-J1 context only, never a veto
    "pivot_4h": 3, "pivot_4h_lookback": 120,     # C-J2 structural levels (4H confirmed swings)
    "rr_tiers": (2.0, 3.0, 5.0),                 # C-J2 reported side by side, none imposed
    "dd_half": -3.0, "dd_lock": -6.0,            # C-J3 drawdown governor (journal R series)
    "event_window_min": 30,                      # C-J4 policy
}
# ---------------------------------------------------------------- liquidity (Druckenmiller-inspired)
MACRO_INPUTS = ("policy_rate", "real_yield_10y", "broad_dollar", "fed_balance_sheet", "cftc_gold_positioning")
# ---------------------------------------------------------------- price action (Brooks-inspired)
BROOKS = {
    "tfs": ("15m", "5m"),                        # I-B6: 15m preferred, 5m only with the cost filter
    "ema": 20, "always_in_bars": 3,              # B5 (ours)
    "trend_body": 0.5, "doji_body": 0.25,        # I-B1
    "barbwire_bars": 10, "barbwire_overlap": 0.70, "barbwire_dojis": 3,   # I-B2
    "pullback_bars": 3, "context_bars": 8,
    "range_bars": 20, "range_crosses": 3,        # B6 trading range (our definition)
    "pivot": 3, "pivot_lookback": 100,
    "min_rr": 2.0,                               # B1/B2: reward about 2x risk at an assumed 50%
    "max_cost_share": 0.15,                      # I-B5 policy
}
# ---------------------------------------------------------------- momentum setups (Raschke-inspired)
RASCHKE = {
    "tf": "15m",                                 # I-R3: daily setups adapted to 15m bars
    "adx": 14, "adx_trend": 30.0, "adx_range": 20.0,   # R4 / I-R1
    "ema": 20,                                   # R4
    "osc_fast": 3, "osc_slow": 10, "osc_signal": 16,   # R1 3-10 oscillator
    "soup_bars": 20, "soup_gap": 4,              # R5
    "extreme_bars": 20,                          # R4 target: the recent extreme (ours)
    "pivot": 3, "pivot_lookback": 100,
    "time_stop_bars": 6,                         # I-R2 (ours)
    "min_rr": 1.0,                               # POLICY: no documented Raschke threshold
}

# ---------------------------------------------------------------- evidence analysts (shadow only)
# Order flow, volume profile and data quality. They never open a trade; a candidate signal
# (council/candidate.py) uses them to KEEP or BLOCK an existing engine signal, recorded beside it.
DATA_QUALITY = {
    "window": 96,                  # recent closed bars checked per timeframe
    "max_gap_share": 0.10,         # in-session bars missing from the window
    "max_zero_vol": 0.20,          # bars with no volume (prior day / window)
    "max_flat": 0.20,              # flat filler bars (o=h=l=c, no volume) in the window
    "break_ratio": 20.0,           # day median volume vs the previous days' median: a venue change
    "ref_days": 10,
    "price_dev_atr": 3.0,          # live price vs last close, in 15m ATRs
}
VOLUME_PROFILE = {"tf": "15m", "min_day_bars": 0.8}           # engine.day_profiles: VP_STEP_BP rows, 70% value area
ORDER_FLOW = {"min_levels": 5, "max_age_sec": 5, "trade_window_sec": 300,
              "instruments": ("XAU", "GOLD", "GC")}            # a real gold book only (no PAXG, no candles)
CANDIDATE = {"room_r": 0.5}                                    # VP-2: a profile level closer than 0.5R ahead

AGENT_VERSIONS = {
    "soros_inspired": "reflexivity-1.0.0",
    "ptj_inspired": "preservation-1.0.0",
    "druckenmiller_inspired": "liquidity-1.0.0",
    "brooks_inspired": "price-action-1.0.0",
    "raschke_inspired": "momentum-setups-1.0.0",
    "data_quality_analyst": "data-quality-1.0.0",
    "volume_profile_analyst": "volume-profile-1.0.0",
    "order_flow_analyst": "order-flow-1.0.0",
}
CANDIDATE_VERSION = "candidate-1.0.0"
COUNCIL_VERSION = "council-1.0.0"
SNAPSHOT_VERSION = "snapshot-1.0.0"

_PARAMS = {"costs": [SPREAD, SLIPPAGE, COMMISSION], "stale": STALE_AFTER, "soros": SOROS, "ptj": PTJ,
           "macro": MACRO_INPUTS, "brooks": BROOKS, "raschke": RASCHKE, "dq": DATA_QUALITY,
           "vp": VOLUME_PROFILE, "of": ORDER_FLOW, "cand": CANDIDATE}


def params_hash():
    """Short hash of every parameter: part of each rule_version, so a stored run can be reproduced."""
    raw = json.dumps(_PARAMS, sort_keys=True, default=list).encode()
    return hashlib.sha256(raw).hexdigest()[:10]


def rule_version(agent_id):
    return f"{AGENT_VERSIONS[agent_id]}+{params_hash()}"


def council_version():
    return f"{COUNCIL_VERSION}+{params_hash()}"


def candidate_version():
    return f"{CANDIDATE_VERSION}+{params_hash()}"
