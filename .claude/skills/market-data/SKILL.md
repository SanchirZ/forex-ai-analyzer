---
name: market-data
description: Inspect price/candle sources, XAUUSD feed provenance, cache freshness, calendar quality, source timestamps, frozen history, and fallback behavior.
---

# Market data integrity
Read CLAUDE.md. Inspect actual main.py, history.py, spotrec.py and xaufreeze.py when present; read current feed switch defaults rather than assuming an unmerged PR is live.
- Inventory each endpoint's instrument, provider, timestamp, age, timeframe, cache, finality and fallback. Distinguish Swissquote spot, shifted COMEX, PAXG proxy and XM execution quotes.
- Check finite positive OHLC, sorted unique timestamps, market gaps and source coverage. Never invent missing candles, volume, order book or quotes; explicitly tag any existing synthetic fills.
- Verify UTC/source timestamps, stale vs unavailable vs fresh empty calendar, delayed responses, future quotes, retries, session and DST boundaries. Test fallback and recovery; an HTTP 200 does not prove fresh data.
- Verify recorded/frozen candles across restart, database failure and multiple processes if implemented. Do not claim stable history without persisted evidence.
- Audit mode isolation: default off, shadow not served, on only by separate approval. Never enable a provider, background worker or paid feed yourself.
Use mocked sources for tests. Report exact source, age basis, failure mode, reproduction and proposed fix. Live checks are read-only and must be bounded.
