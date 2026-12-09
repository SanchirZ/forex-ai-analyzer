"""Real-time spot XAUUSD from Swissquote's public bid/ask quotes, recorded into 1-minute candles.

Why (live audit 2026-12-09, research/live_feed_audit.py): the gold chart's newest ~11 minutes came from
Coinbase PAXG (a gold token: 43% of minutes without a trade) scaled by a spot/PAXG ratio taken from the
xaus.com spot price, which itself lagged the market by 1-3 minutes. In a $22 drop the 5m candle sat
$17-23 above spot for 4-6 minutes. Swissquote quotes were never older than a second.

The recorder polls the quote every POLL seconds while gold trades and keeps RECORD_HOURS of minutes:
open/high/low/close of the bid/ask middle, the last bid and ask, and how many quotes fell in the minute.
A minute with at least one quote is "covered"; nothing is invented for minutes without quotes.
"""
import threading
import time

import requests

URL = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD"
POLL = 5
RECORD_HOURS = 8
HEADERS = {"User-Agent": "forex-ai-analyzer/1.0", "Accept": "application/json"}


def parse_quote(js):
    """(bid, ask, quote_time) of the tightest spread profile Swissquote lists; None if unusable."""
    best = None
    for platform in js or []:
        ts = platform.get("ts")
        for prof in platform.get("spreadProfilePrices") or []:
            try:
                bid, ask = float(prof["bid"]), float(prof["ask"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (0 < bid <= ask) or ask - bid > 0.01 * bid:
                continue                                 # broken or absurd quote
            if best is None or ask - bid < best[1] - best[0]:
                best = (bid, ask, (ts / 1000.0) if isinstance(ts, (int, float)) else None)
    return best


def fetch_quote(timeout=6):
    r = requests.get(URL, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    q = parse_quote(r.json())
    if q is None:
        raise ValueError("Swissquote: no usable XAU/USD quote")
    return q


class Recorder:
    def __init__(self, fetch=fetch_quote, clock=time.time, closed=lambda now: False):
        self.fetch, self.clock, self.closed = fetch, clock, closed
        self.minutes = {}                    # minute start -> {o,h,l,c,bid,ask,n}
        self.last = None                     # (t_received, bid, ask, quote_time)
        self.errors = 0
        self.lock = threading.Lock()
        self._thread = None

    # ------------------------------------------------------------ recording
    def add(self, t, bid, ask, quote_time=None):
        mid = (bid + ask) / 2
        m = int(t) // 60 * 60
        with self.lock:
            c = self.minutes.get(m)
            if c is None:
                self.minutes[m] = {"o": mid, "h": mid, "l": mid, "c": mid, "bid": bid, "ask": ask, "n": 1}
            else:
                c.update(h=max(c["h"], mid), l=min(c["l"], mid), c=mid, bid=bid, ask=ask, n=c["n"] + 1)
            self.last = (t, bid, ask, quote_time)
            cut = m - RECORD_HOURS * 3600
            for k in [k for k in self.minutes if k < cut]:
                del self.minutes[k]

    def poll_once(self):
        now = self.clock()
        try:
            bid, ask, qt = self.fetch()
        except Exception as exc:                        # noqa: BLE001 - a gap, never a made-up price
            self.errors += 1
            if self.errors in (1, 10, 100) or self.errors % 1000 == 0:
                print(f"spot recorder: Swissquote failed ({type(exc).__name__}), {self.errors} so far")
            return False
        self.add(now, bid, ask, qt)
        return True

    def start(self):
        if self._thread is not None:
            return

        def loop():
            while True:
                try:
                    if self.closed(self.clock()):
                        time.sleep(30)
                        continue
                    self.poll_once()
                except Exception as exc:                # noqa: BLE001
                    print("spot recorder loop:", type(exc).__name__)
                time.sleep(POLL)

        self._thread = threading.Thread(target=loop, name="spot-recorder", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------ reading
    def quote(self, max_age=15):
        """The newest quote if it is at most max_age seconds old: {bid, ask, mid, spread, age_sec}."""
        with self.lock:
            last = self.last
        if not last:
            return None
        age = self.clock() - last[0]
        if age > max_age:
            return None
        bid, ask = last[1], last[2]
        return {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "spread": ask - bid, "age_sec": age}

    def covered_since(self, now=None):
        """Start of the newest unbroken run of covered minutes that reaches the current minute
        (None if the current or previous minute has no quote)."""
        now = self.clock() if now is None else now
        cur = int(now) // 60 * 60
        with self.lock:
            keys = set(self.minutes)
        if cur not in keys and cur - 60 not in keys:
            return None
        m = cur if cur in keys else cur - 60
        while m - 60 in keys:
            m -= 60
        return m

    def candles(self, sec, since):
        """Candles of `sec` seconds from the recorded minutes, for buckets starting at or after
        `since` (a multiple of sec). Each: t,o,h,l,c, v 0 (quotes carry no traded volume), quotes,
        bid, ask (last of the candle), src "spot", minutes (covered minutes)."""
        with self.lock:
            mins = sorted((k, dict(v)) for k, v in self.minutes.items() if k >= since)
        out = {}
        for k, v in mins:
            b = k // sec * sec
            c = out.get(b)
            if c is None:
                out[b] = {"t": b, "o": v["o"], "h": v["h"], "l": v["l"], "c": v["c"], "v": 0.0, "quotes": v["n"],
                          "bid": v["bid"], "ask": v["ask"], "src": "spot", "minutes": 1}
            else:
                c.update(h=max(c["h"], v["h"]), l=min(c["l"], v["l"]), c=v["c"], bid=v["bid"], ask=v["ask"],
                         quotes=c["quotes"] + v["n"], minutes=c["minutes"] + 1)
        return [out[k] for k in sorted(out)]


RECORDER = Recorder()
