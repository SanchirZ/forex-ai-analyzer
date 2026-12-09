"""Fixed research settings: periods, sealed holdouts, costs, sessions.

Every number here is either a decision by Founder/Adrian (dated) or an assumption marked ASSUMPTION.
Change them only with a new dated note; tests read them, reports print them.
"""
from datetime import datetime, timezone


def ts(y, m=1, d=1, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


# ---------------------------------------------------------------- periods (UTC, [start, end))
# The research data may never contain a row inside a sealed range. data.load_research() refuses them,
# tests/test_guard.py proves it. Sealed ranges are written to separate files that only the final,
# approved evaluation may open (see README, "Sealed data").
#
# 2026-12-08: the plan's holdout (2026-07-01 .. 2026-11-30) was found contaminated by earlier PAXG
# research (evidence/holdout_audit.md). Until Founder/Adrian choose, every candidate holdout is sealed:
#   H1  2019-01-01 .. 2020-08-28  gold history no project study has used (studies began 2020-08-28)
#   H2  2026-07-01 .. open end    the plan's original holdout (contaminated) and the true forward period
SEALED = (
    ("H1_untouched_history", ts(2019, 1, 1), ts(2020, 8, 28)),
    ("H2_recent_and_forward", ts(2026, 7, 1), ts(2100, 1, 1)),
)
RESEARCH_START = ts(2008, 1, 1)

# Phase-2 test windows (cost sensitivity, truncation tests). Not used for any strategy choice.
PHASE2_WINDOWS = (
    ("2008-2018", ts(2008, 1, 1), ts(2019, 1, 1)),
    ("2020-09..2026-06", ts(2020, 9, 1), ts(2026, 7, 1)),
)


def sealed_name(t):
    """Name of the sealed range a UTC second falls in, else None."""
    for name, a, b in SEALED:
        if a <= t < b:
            return name
    return None


# ---------------------------------------------------------------- execution and costs
CONTRACT_OZ = 100                  # 1 standard lot of XAUUSD = 100 troy ounces (usual CFD contract)
SLIPPAGE_GRID = (0.05, 0.10, 0.20, 0.30)       # USD per ounce, per market fill (decision: Ethan/Adrian)
SLIPPAGE_BASE = 0.10
# ASSUMPTION, NOT APPROVED (Adrian, decision 4, 2026-12-08): commission in USD per lot round turn.
# Always reported as a separate line and as scenarios; the real broker/account terms are pending.
COMMISSION_SCENARIOS = {"none": 0.0, "raw_7": 7.0, "raw_10": 10.0}
COMMISSION_BASE = "raw_7"
TP_PENETRATION = 0.01              # a limit take-profit fills only if price trades this far through it
MAX_ENTRY_DELAY = 30 * 60          # a signal whose next tradable minute is later than this is skipped
BE_BAND = 0.10                     # |net R| below this counts as break-even in the outcome classes

# ---------------------------------------------------------------- sessions (local clocks, so DST is right)
# Asia: 18:00 New York (daily open) .. 08:00 London; London: 08:00 London .. 08:30 New York;
# New York: 08:30 .. 17:00 New York. London/NY overlap (08:30 NY .. 16:30 London) reported as a sub-bucket.
SESSIONS = {"london_open": (8, 0), "ny_open": (8, 30), "ny_close": (17, 0), "london_close": (16, 30)}
