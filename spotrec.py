"""Real-time spot XAUUSD from Swissquote's public bid/ask quotes, recorded into 1-minute candles.

Why (live audit 2026-12-09, research/live_feed_audit.py): the gold chart's newest ~11 minutes came from
Coinbase PAXG (a gold token: 43% of minutes without a trade) scaled by a spot/PAXG ratio taken from the
xaus.com spot price, which itself lagged the market by 1-3 minutes. In a $22 drop the 5m candle sat
$17-23 above spot for 4-6 minutes. Swissquote quotes were never older than a second.

The recorder polls the quote every POLL seconds while gold trades and keeps RECORD_HOURS of minutes:
open/high/low/close of the bid/ask middle, the last bid and ask, and how many quotes fell in the minute.
A minute with at least one quote is "covered"; nothing is invented for minutes without quotes.

Quote time. Every quote carries Swissquote's own timestamp (`ts`, ms). A quote is recorded under that
source time, never under the time this server happened to receive it, and only if the timestamp is
plausible (check_quote_time): present, at most QUOTE_MAX_AGE seconds old (an older one is a cached or
frozen quote, not the market now) and at most QUOTE_MAX_AHEAD seconds in the future (clock tolerance).
Both times are kept; the age of a quote is always measured from its source time.
"""
import threading
import time

import requests

URL = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD"
POLL = 5
RECORD_HOURS = 8
HEADERS = {"User-Agent": "forex-ai-analyzer/1.0", "Accept": "application/json"}
QUOTE_MAX_AGE = 30.0         # s: a source timestamp older than this is a stale (cached / frozen) quote
QUOTE_MAX_AHEAD = 5.0        # s: clock tolerance; a source timestamp further in the future is invalid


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


def check_quote_time(quote_time, received):
    """None if the quote's source time is usable, else why not: "missing", "stale" or "future"."""
    if not isinstance(quote_time, (int, float)) or quote_time != quote_time or quote_time <= 0:
        return "missing"
    if received - quote_time > QUOTE_MAX_AGE:
        return "stale"
    if quote_time - received > QUOTE_MAX_AHEAD:
        return "future"
    return None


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
        self.minutes = {}                    # minute start (source time) -> {o,h,l,c,bid,ask,n}
        self.last = None                     # {"quote_time", "received", "bid", "ask"} of the newest quote
        self.errors = 0
        self.rejected = {"missing": 0, "stale": 0, "future": 0}
        self.lock = threading.Lock()
        self._thread = None

    # ------------------------------------------------------------ recording
    def add(self, quote_time, bid, ask, received=None):
        """Record one quote under its SOURCE time (the minute it belongs to). `received` is when this
        server got it (kept for diagnostics). The same quote polled twice is recorded once."""
        received = quote_time if received is None else received
        mid = (bid + ask) / 2
        m = int(quote_time) // 60 * 60
        with self.lock:
            last = self.last
            if last is not None and quote_time <= last["quote_time"]:
                if quote_time == last["quote_time"]:
                    last["received"] = received        # unchanged quote: nothing new to record
                return False
            c = self.minutes.get(m)
            if c is None:
                self.minutes[m] = {"o": mid, "h": mid, "l": mid, "c": mid, "bid": bid, "ask": ask, "n": 1,
                                   "t0": quote_time}           # source time of the minute's first quote
            else:
                c.update(h=max(c["h"], mid), l=min(c["l"], mid), c=mid, bid=bid, ask=ask, n=c["n"] + 1)
            self.last = {"quote_time": quote_time, "received": received, "bid": bid, "ask": ask}
            cut = m - RECORD_HOURS * 3600
            for k in [k for k in self.minutes if k < cut]:
                del self.minutes[k]
        return True

    def poll_once(self):
        """Fetch one quote; record it if its source timestamp passes check_quote_time. False on a
        failed fetch, a rejected timestamp (a gap: no price is made up) or an unchanged quote."""
        try:
            bid, ask, qt = self.fetch()
        except Exception as exc:                        # noqa: BLE001 - a gap, never a made-up price
            self.errors += 1
            if self.errors in (1, 10, 100) or self.errors % 1000 == 0:
                print(f"spot recorder: Swissquote failed ({type(exc).__name__}), {self.errors} so far")
            return False
        now = self.clock()
        bad = check_quote_time(qt, now)
        if bad:
            self.rejected[bad] += 1
            n = self.rejected[bad]
            if n in (1, 10, 100) or n % 1000 == 0:
                print(f"spot recorder: quote time {bad} (source {qt}, received {now:.0f}), {n} so far")
            return False
        return self.add(qt, bid, ask, received=now)   # False: the same quote as last time (nothing new)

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
        """The newest quote if its SOURCE time is at most max_age seconds old: {bid, ask, mid, spread,
        age_sec (now - source time), quote_time, received}."""
        with self.lock:
            last = dict(self.last) if self.last else None
        if not last:
            return None
        age = self.clock() - last["quote_time"]
        if age > max_age or age < -QUOTE_MAX_AHEAD:
            return None
        bid, ask = last["bid"], last["ask"]
        return {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "spread": ask - bid, "age_sec": max(0.0, age),
                "quote_time": last["quote_time"], "received": last["received"]}

    def covered_since(self, now=None):
        """Start of the newest unbroken run of covered minutes that reaches the current minute
        (None if the current or previous minute has no quote). The run's first minute counts only if
        its first quote came within POLL seconds of the minute's start (the sampling of every other
        minute): when the recorder starts or resumes mid-minute, that minute has no open, and the run
        starts at the next minute. Otherwise a candle starting on that minute would get a wrong open."""
        now = self.clock() if now is None else now
        cur = int(now) // 60 * 60
        with self.lock:
            keys = set(self.minutes)
            if cur not in keys and cur - 60 not in keys:
                return None
            m = cur if cur in keys else cur - 60
            while m - 60 in keys:
                m -= 60
            t0 = self.minutes[m].get("t0", m)
        return m if t0 - m <= POLL else m + 60

    def settled_until(self, now=None):
        """Every minute before this time is complete: quotes are recorded in source-time order (a quote
        not newer than the last one is dropped) and a quote more than QUOTE_MAX_AGE seconds old is
        rejected, so no quote with an earlier source time can still be added."""
        now = self.clock() if now is None else now
        with self.lock:
            last = self.last["quote_time"] if self.last else None
        return max(now - QUOTE_MAX_AGE, last if last is not None else float("-inf"))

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
