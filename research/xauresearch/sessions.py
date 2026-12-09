"""Session of a UTC second, on local clocks (London, New York) so daylight-saving changes are right.

Asia     18:00 New York (daily open) .. 08:00 London
London   08:00 London .. 08:30 New York
New York 08:30 New York .. 17:00 New York (daily close)
`overlap` (08:30 New York .. 16:30 London) is a sub-bucket of New York, reported separately.
"""
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np

LON, NY = ZoneInfo("Europe/London"), ZoneInfo("America/New_York")


@lru_cache(maxsize=None)
def _offsets(hour):
    """UTC offsets (seconds) of London and New York during the UTC hour `hour` (DST never changes
    inside a UTC hour: both switch at 01:00 UTC / 06:00-07:00 UTC on the hour)."""
    t = datetime.fromtimestamp(hour * 3600, timezone.utc)
    return int(t.astimezone(LON).utcoffset().total_seconds()), int(t.astimezone(NY).utcoffset().total_seconds())


def label(t):
    """'asia' | 'london' | 'newyork' for one UTC second; plus overlap flag."""
    lo, ny = _offsets(int(t) // 3600)
    lmin = ((int(t) + lo) // 60) % 1440          # London minute of day
    nmin = ((int(t) + ny) // 60) % 1440          # New York minute of day
    if 17 * 60 <= nmin < 18 * 60:
        return "break", False                     # daily maintenance hour, no trading
    if 8 * 60 + 30 <= nmin < 17 * 60:
        return "newyork", lmin < 16 * 60 + 30
    if nmin >= 18 * 60 or lmin < 8 * 60:
        return "asia", False
    return "london", False


def labels(ts):
    out = [label(t) for t in np.asarray(ts).tolist()]
    return [a for a, _ in out], [b for _, b in out]
