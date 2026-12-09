# Order Flow, Volume Profile and Data Quality as decision evidence (research + Shadow Mode)

Status: **research and Shadow Mode only.** The production BUY / SELL / WAIT (engine.py, /analyze,
Premium signals) is unchanged. Nothing here is merged or deployed. A rule moves into production
only after the promotion criteria in section 6 are met **and** the owner approves it explicitly.

## 1. Data audit (measured on the bt-data branch, December 2026)

| Input | What exists | Usable for a decision? |
|---|---|---|
| Level 2 order book (gold) | **none**: no history and no live feed on the site | **DATA_UNAVAILABLE** |
| Aggressor-side trades (gold) | **none** | **DATA_UNAVAILABLE** |
| Browser `paxgusdt@bookTicker` | PAXG token top of book (Binance), not gold L2 | no: BBO of a different instrument |
| Candle volume, history | PAXG (Coinbase) token volume, scaled spot prices | only as a *relative* profile inside one day |
| Candle volume, live | COMEX futures volume (xaus.com) for candles older than ~10 min, PAXG for the tail, v=0 for flat filler candles | mixed venues: graded by Data Quality |

Measured facts:
- PAXG token volume medians: 5m 0.807, 15m 4.43, 1h 37.7, 4h 180.
- **Venue scale breaks** (venue change from PAXG to COMEX in the stored history):
  - 1h: 2026-08-28 17:00, about 518x;
  - 4h: 2026-08-28 16:00, about 211x;
  - 15m: 2026-11-24 06:30, about 839x;
  - another break of about 58–90x around 2025-05-07/08.
- **Zero-volume 5m bars** by year: 2024 6/21,244; 2025 1,722/64,245; 2026 430/64,597.
- **5m price holes** (no PAXG trade in a 5-minute slot) are real and frequent. The test fixtures miss 11/107, 17/113 and 22/118 bars.
- The site's current heatmap and volume profile are drawn from candle volume. **No order-flow heatmap exists.**

Consequences:
1. A real order-flow conclusion is impossible today. The Order Flow Analyst always reports DATA_UNAVAILABLE and never infers order flow from candles or the PAXG BBO.
2. A volume profile can be used only within one day of one venue, and only when Data Quality grades that day's volume OK. The absolute volume level is meaningless across venue breaks.

## 2. Architecture

```
engine.all_signals (unchanged) ──► OLD signal ─────────────────────────────┐
                                                                           ▼
frozen Snapshot (closed candles + volume, market hours, price, ┐   council/candidate.py
                optional validated L2 "orderflow")             │   (pre-registered rules)
   ├─ Data Quality Analyst   council/evidence/data_quality.py  ├──►  per variant: keep / WAIT
   ├─ Volume Profile Analyst council/evidence/volume_profile.py│          │
   └─ Order Flow Analyst     council/evidence/order_flow.py    ┘          ▼
                                                  council_candidates (shadow, new collection)
                                                  old + candidate + rules + evidence + outcome
```
- Each analyst is a pure function of the frozen snapshot. It uses the council report contract, never proposes a trade (decision always WAIT) and never sees other reports.
- council.decide and the five Council agents are unchanged. The evidence is stored next to the run and is not passed to `decide()`.
- The candidate is the **existing** engine signal, either kept or set to WAIT by a rule. It never creates a new trade and never changes the old one. Both are stored, so the comparison is always on identical trades.
- Shadow recording runs inside the existing Council runner. It is disabled unless `COUNCIL_SHADOW_ENABLED=1` and the DB switch is on. Each engine signal is recorded once (`_id = kind|tf|t`). Its outcome is filled in when the engine closes it.
- Admin-only, read-only view: `GET /council/candidates?limit=` returns the candidates and forward metrics after costs.

### Data Quality Analyst (`data-quality-1.0.0`)
- **Price.** OK only if all of the following hold, otherwise BAD and a veto:
  - 5m, 15m and 1h are fresh;
  - holes shorter than 1 hour are at most 10% of the last 96 bars;
  - the live price is within 3×ATR(15m) of the last close.
- **Volume.** Graded on the reference day: the most recent UTC day before today with at least 80% of its 15m bars (Monday → Friday; Sunday's short session is skipped). The grade is UNRELIABLE if any of these holds:
  - more than 20% of the bars have zero volume;
  - the median is more than 20x away from the previous 10 days (venue break);
  - fewer than half of the bars exist;
  - the median is 0.
- **Order flow.** UNAVAILABLE, DECLARED_L2 or NOT_L2.

### Volume Profile Analyst (`volume-profile-1.0.0`)
- Uses the reference day's 15m bars and `engine.day_profiles` (5 bp bins, 70% value area) to compute POC, VAH and VAL.
- Reports where the close sits: above value, below value, or in value above or below the POC.
- Returns DATA_UNAVAILABLE when 15m data or volume is missing, and STALE when 15m is stale.

### Order Flow Analyst (`order-flow-1.0.0`)
- Accepts only `{"kind": "L2", instrument: gold (not PAXG), venue, as_of ≤ 5 s old, ≥5 ordered, uncrossed levels per side, trades with aggressor side}`.
- With valid input it reports top-5 book imbalance and aggressor delta as **context only**. No order-flow decision rule is validated.
- Otherwise it returns DATA_UNAVAILABLE and lists what is missing.

## 3. Pre-registered candidate rules (candidate-1.0.0)

These rules were fixed before the backtest was run. Nothing was tuned on the results below.

| Rule | Blocks the old signal when | Input missing / unreliable |
|---|---|---|
| DQ-1 | Data Quality vetoes the price data | unavailable (no block) |
| VP-1 | BUY with entry below the prior-day POC, or SELL above it | unavailable (no block) |
| VP-2 | a prior-day POC/VAH/VAL lies between entry and TP1, closer than 0.5R | unavailable (no block) |
| OF-1 | never: no validated rule; recorded as unavailable / disabled | – |

Variants: DQ, VP1, VP2, VP1+VP2, ALL (= DQ-1 + VP-1 + VP-2, the primary candidate).

## 4. Metrics (council/metrics.py)

All metrics are computed after costs. The cost is 0.62 USD/oz per round trip: spread 0.35, slippage 2×0.10 and commission 0.07. Net R = engine R − 0.62 / |entry − stop|.

- **Win rate:** share of trades with net R > 0.
- **Profit factor:** net wins divided by net losses.
- **Expectancy:** mean net R per trade.
- **Max drawdown:** the largest fall of cumulative net R from a peak, with trades in time order.
- **False signal rate:** share of trades that hit the full stop.
- **Significance:** a bootstrap 95% interval of the expectancy difference between the kept trades and all old trades (2,000 resamples, seed 7).

Every number is a count over past trades. None of them is a forecast.

## 5. Historical replay and out-of-sample results

To reproduce: `python research/backtest_orderflow_vp.py <bt-data dir>` writes `research/orderflow_vp_results.json`. Two runs gave identical results.

Method:
- `engine.all_signals("xau")` runs on the full history (5m from 2024-09, 15m from 2022-09, 1h from 2020-08, up to 2026-12). This gives 3,648 closed signals in the live sets lit 1h, pb 15m and pb 5m.
- Each signal gets a snapshot at the close of its bar. In-sample is the first 60% of each set's time; out-of-sample (OOS) is the last 40%.

Rule outcomes over the 3,648 signals:

| Rule | block | pass | unavailable |
|---|---|---|---|
| DQ-1 | 1,496 | 2,152 | – |
| VP-1 | 1,497 | 2,085 | 66 |
| VP-2 | 710 | 2,872 | 66 |
| OF-1 | – | – | **3,648 (DATA_UNAVAILABLE, 0 trades with L2)** |

Data Quality volume grades were OK 3,588, UNAVAILABLE 39 and UNRELIABLE 21.

**Out-of-sample, all sets (after costs):**

| | n | Win rate | PF | Expectancy R | Max DD R | False signal | ΔE vs old [95% CI] |
|---|---|---|---|---|---|---|---|
| OLD (production) | 1,680 | 54.2% | 1.215 | 0.099 | −54.2 | 42.2% | – |
| DQ | 1,264 | 54.8% | 1.204 | 0.095 | −44.0 | 42.7% | −0.004 [−0.092, 0.082] |
| VP1 | 957 | 55.5% | 1.353 | 0.156 | −24.4 | 40.2% | 0.057 [−0.040, 0.152] |
| VP2 | 1,425 | 54.0% | 1.212 | 0.098 | −40.6 | 42.3% | −0.001 [−0.083, 0.085] |
| VP1+VP2 | 880 | 55.9% | 1.355 | 0.155 | −14.3 | 39.7% | 0.056 [−0.040, 0.157] |
| ALL | 704 | 57.0% | 1.358 | 0.156 | −13.8 | 40.1% | 0.057 [−0.043, 0.156] |

**Out-of-sample by set (after costs, expectancy R):**

| Set | OLD | DQ | VP1 | VP2 | VP1+VP2 | ALL |
|---|---|---|---|---|---|---|
| pb 5m (n 747) | 0.105 | 0.125 | 0.139 | 0.109 | 0.145 | 0.162 (n 363) |
| pb 15m (n 874) | 0.090 | 0.071 | 0.179 | 0.082 | 0.166 | 0.159 (n 329) |
| lit 1h (n 59) | 0.159 | **−0.055** | **0.026** | 0.295 | 0.085 | **−0.109 (n 12)** |

Reading the results honestly:
- **VP-1 (value side vs the prior-day POC)** is the only candidate with a consistent direction:
  - expectancy, PF, drawdown and false-signal rate all improve in-sample and out-of-sample for pb 5m and pb 15m;
  - OOS drawdown falls from −54 R to −24 R, with about 43% fewer trades.
- **The improvement is not proven.** No variant's OOS 95% interval excludes zero. The in-sample interval did exclude zero for VP1+VP2 and ALL, but that did not hold out of sample.
- **lit 1h gets worse** under DQ, VP1 and ALL out of sample, though n is small (59 and 12).
- **DQ-1 does not help OOS.** It mainly blocks signals during PAXG 5m holes. In-sample it removed every lit 1h trade (64 of 64) because 5m history starts in 2024-09, so DQ-1 is too strict for the higher-timeframe sets.
- **Order flow: DATA_UNAVAILABLE, 0 trades.** Nothing can be said about order flow.

Conclusion: **no production rule change is justified.** VP-1 and VP1+VP2 for pb 5m and pb 15m are worth a forward shadow test, which is already running through council_candidates when the Council is enabled.

## 6. Promotion criteria (all required, before any production BUY/SELL change)

1. **Out-of-sample:** expectancy improves after costs with the bootstrap lower 95% bound > 0. PF is higher, max DD is not worse, and n is at least 300 per affected set.
2. **Stability:** the effect has the same sign in every affected set and in each half of the OOS period. Sets where the rule hurts (currently lit 1h) are excluded from it.
3. **Forward shadow test:** 8–12 weeks of live council_candidates on live data. Candidate expectancy after costs must be at least as good as the old signal, with no data-quality incidents unexplained.
4. **Owner approval:** an explicit, written approval, then a separate reviewed PR behind a flag. Rollback means turning the flag off.

Current status: criterion 1 is **not met** (lower bound < 0). Production stays unchanged.

## 7. Plan for real order flow (not implemented: needs a paid data source)

1. **Source.** A real gold L2 feed with aggressor flags. Either:
   - CME MDP 3.0 GC/MGC market-by-price depth plus trades with aggressor side, from a licensed vendor; or
   - a broker's XAUUSD depth with trade side, if the broker documents it.

   Record venue, instrument and licence. The PAXG BBO is not acceptable.
2. **Collector.** A separate process writes snapshots of the top 10 levels plus trades into a new collection. It records only and does not affect production.
3. **Validation.** At least 3 months of forward data, time-aligned with the engine signals. Order-flow rules are pre-registered before that data is looked at.
4. **Testing.** The same replay and OOS test, then the same promotion criteria. Until all of that is done, the Order Flow Analyst stays context-only and reports DATA_UNAVAILABLE.

## 8. Volume data fixes that would help (not done here)
- Store the venue on each candle, or store volume per venue, so profiles never mix venues.
- Rebuild the volume history from a single venue (COMEX), so a profile stays comparable before and after a venue break.
