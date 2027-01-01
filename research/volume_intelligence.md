# Volume Intelligence — research prototype v0.1

**Research only.** No production signal, data path, agent weight, or deployment changes.
No API keys, account, trades, subscription or continuous collector.

## Evidence and inputs

A one-shot Coinbase Exchange BTC-USD public REST read succeeded on 2027-01-01.
The documented trades field is maker-side, so this implementation reverses it
to obtain the initiating/taker side. Executed trade quantities and resting
order book quantities are deliberately reported separately, with independent timestamps.

- [Coinbase product trades](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-trades)
- [Coinbase product book](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-book)
- [BIS 2025 FX execution landscape](https://www.bis.org/publications/qr-202512/fx-trade-execution-landscape-through-prism-2025-bis-triennial-survey)
- [CME real-time and historical data](https://www.cmegroup.com/market-data/real-time-and-historical-data.html)
- [MetaQuotes tick data](https://www.mql5.com/en/docs/constants/structures/mqltick)

BTC is one exchange, not XM execution or the whole crypto market. The bounded
100-trade response is not a complete time window. Sample delta is not session
CVD. Symmetric 5/10-bps book bands identify visible resting levels and displayed
quantity, not stop locations, executed trades or reliable future support.
No gold or EUR venue-specific order-flow feed has been authenticated, so both
remain UNAVAILABLE. The existing mixed volume series cannot be used as genuine
flow; see research/orderflow_volume_profile.md.

## Run

    python research/volume_intelligence.py --live

Prints a single research snapshot, without account authentication, orders, file
persistence or background polling. Invalid, stale, crossed, auction or
unavailable responses return no metrics. Trade rows require unique IDs,
timezone-aware timestamps, positive finite prices/sizes and known maker side.
Book requires an exchange timestamp, sequence and strictly ordered valid levels.

## Validation

Seven offline unit tests passed: polarity/volume, invalid inputs, stale trades,
bounded sample gaps, distinct resting depth, bad book states, symmetric bands
and largest displayed levels. Live smoke test confirmed both endpoints and
validated a 100-trade sample and level-2 order book; no raw exchange records or
derived live prices are committed.

## Proposed next phase

1. Confirm data license/terms for the intended private research collection and
   any future display; exchange data access is not redistribution permission.
2. Build a gap-aware venue-specific forward collector with sequence/heartbeat
   checks, immutable timestamps, actual aggressor volume, and CVD reset/coverage.
3. In a separate review, surface context-only status and evidence in the admin
   War Room, explicitly separate from the gold Council's existing analyst.
4. Pre-register a validation protocol, do forward shadow evaluation after costs
   and evaluate confidence intervals, drawdown and coverage before considering
   any promotion. Keep production BUY/SELL/WAIT unchanged.
