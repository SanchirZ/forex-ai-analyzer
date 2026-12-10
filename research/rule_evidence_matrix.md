# Rule evidence matrix (Phase 1.1)

Every **proposed operational rule** is listed with its evidence, interpretation, parameter and
test.

- **Status** codes:
  - **Candidate:** may be implemented in Phase 2 and tested in Phase 3.
  - **Context:** reported, never decides.
  - **Disabled:** data or verification missing.
  - **Policy:** product safety rule, not attributed to a trader.
- **Strength** is the attribution evidence (High / Medium / Low), defined in `source_registry.md`.
- **Access:** SSO = SEARCH SUMMARY ONLY, TO = TITLE ONLY, NA = NOT ACCESSED. No source is FULL
  or PARTIAL TEXT READ.

## Reflexivity (Soros)

| Rule | Original documented principle | Evidence source (access) | Strength | Our interpretation | Proposed parameter | What must be tested | Status |
|------|------------------------------|--------------------------|----------|-------------------|-------------------|--------------------|--------|
| C-S1 persistence | Boom-bust: trend + misconception reinforce (S4) | SOR-04 (NA) via SOR-06 (SSO) | Medium | Daily closes persist on one side of a slow average | SMA50 + sign of its 20-day slope | Stability; incremental value over C-J1 (they correlate at 0.54) | Candidate (context first) |
| C-S2 acceleration | S4 | as above | Medium | Rising ROC | ROC 10/20/40 days | Incremental value over C-S1 | Candidate |
| C-S3 test | S4 | as above | Medium | A counter-move = "test" | **1.5–2.0 × daily ATR(14), PROPOSED** | Sensitivity 1.0–3.0 ATR | Candidate |
| C-S4 test passed/failed | S4, S5 (fallibility) | SOR-01 (SSO), SOR-02 (TO) | Medium | New extreme vs break of the last daily swing | Daily pivot width 3 | Look-ahead safety; transition frequency | Candidate |
| C-S5 bias vs fundamentals | S2 participant's bias | SOR-01 (SSO) | Medium | Real yields, dollar, COT vs price | — | — | **Disabled** (DATA UNAVAILABLE) |
| C-S6 counter-trend only after failed test | S3 instability | SOR-01, SOR-05 (SSO) | High (S3) | Never fade on "valuation" | — | Frequency | Candidate |

## Capital preservation (Jones)

| Rule | Original documented principle | Evidence source (access) | Strength | Our interpretation | Proposed parameter | What must be tested | Status |
|------|------------------------------|--------------------------|----------|-------------------|-------------------|--------------------|--------|
| C-J1 200-day context | J2: "200-day MA is my metric for everything; below it, get out" (one interview) | PTJ-01 (SSO) | Medium | Daily side of SMA200 as **context**; optional filter | SMA200 (UTC daily from 1H); ±20-day slope | Out-of-sample effect on the kept trades (frequency known: 88.4% / 73.1% kept) | **Context** (filter only if Phase 3 supports) |
| C-J2 asymmetry | J3: "5:1, so a 20% hit rate works" (one interview) | PTJ-01 (SSO) | Medium | Reward to the nearest confirmed 4H swing vs the stop | 2R / 3R / 5R reported side by side | Out-of-sample effect (frequency known: 34.5% / 25.9% / 14.9% kept) | **Context** (filter only if validated) |
| C-J3 drawdown governor | J6: trade smaller when trading badly | PTJ-07 (SSO) | Medium | Uses the public journal R series | −3R → half risk; −6R → stop until a new high | Replay on the journal history | Candidate |
| C-J4 event window | J7 "situations you don't control" (secondary wording) | PTJ-07 (SSO) | Low (attribution) | No new entries around high-impact USD releases | ±30 min | **Not backtestable** (no historical calendar) | **Policy** |
| C-J5 time stop | J7: time stops as well as price stops | PTJ-07 (SSO) | Medium | Exit if no progress | N closed bars per timeframe | Sensitivity | Candidate |
| C-J6 no averaging | J5 | PTJ-06 (SSO) | Medium | One entry per signal | — | — | Candidate (structural) |

## Liquidity regime (Druckenmiller)

| Rule | Original documented principle | Evidence source (access) | Strength | Our interpretation | Proposed parameter | What must be tested | Status |
|------|------------------------------|--------------------------|----------|-------------------|-------------------|--------------------|--------|
| I-D1 regime | D1 liquidity / Fed > earnings; D2 never invest in the present | DRU-01, DRU-03 (SSO) | High (idea) | Direction of policy rate, real yield, broad dollar, Fed assets | 13-week change signs | Point-in-time data; relation to the gold trend | **Disabled** (DATA UNAVAILABLE) |
| I-D2 cross-market | D6 | DRU-06 (SSO, second-hand) | Medium | Gold vs dollar and real yields | — | — | **Disabled** |
| EURUSD | none | — | — | **Not a dollar substitute** (corr 0.36; −0.29…0.71 by quarter) | — | — | **Context only, no weight** |

## Price action (Brooks)

| Rule | Original documented principle | Evidence source (access) | Strength | Our interpretation | Proposed parameter | What must be tested | Status |
|------|------------------------------|--------------------------|----------|-------------------|-------------------|--------------------|--------|
| B1/B2 trader's equation | p·reward > (1−p)·risk; at an assumed 50%, reward ≈ 2× risk | BRO-01 (SSO), BRO-04 (TO) | High / Medium | R:R threshold, no printed probability | R:R ≥ 2.0 after costs | Frequency, cost effect | Candidate |
| B2-strong | Strong setups can accept ≈ 1× risk | BRO-01 (SSO) | Medium | — | — | Needs the book's "strong" criteria | **Disabled** |
| B3 stop | Beyond the signal bar | BRO-01 (SSO) | Medium | Signal-bar extreme ± (0.01 + spread) | — | Cost share (5m median 20.7%) | Candidate |
| B4 two reasons | Chapter "Need Two Reasons to Take a Trade" | BRO-04 (TO) | Medium | Two features from different families | — | Conditional value | Candidate |
| B5 always-in | Always-in direction | BRO-07 (SSO, community) | Low–Medium | 3 closes on one side of EMA20 (**ours**) | 3 bars | Same as `/analyze` information (corr 0.65) | Context |
| B6 range fade | Most range breakouts fail | BRO-05 (SSO, forum) | Medium (concept) / Low (numbers) | Fade only after a failed breakout | No percentages | Frequency | Candidate |
| B7 H2/L2 | Second entries (Ch. 10, p. 177 per TOC) | BRO-09 (TO) | Medium / Low | Our counting rule I-B3 | 2nd attempt after pullback | Needs Ch. 10 | **Disabled until verified** |
| I-B2 barbwire | — (interp. of B6/B9) | — | — | No trade in tight ranges | overlap ≥ 70%, ≥ 3 dojis / 10 bars | Time share flagged | Candidate |
| I-B5 cost filter | — | — | — | Skip when cost > 15% of the stop | 15% | Frequency at 5m vs 15m | **Policy** |

## Momentum setups (Raschke)

| Rule | Original documented principle | Evidence source (access) | Strength | Our interpretation | Proposed parameter | What must be tested | Status |
|------|------------------------------|--------------------------|----------|-------------------|-------------------|--------------------|--------|
| R1 3-10 | SMA3 − SMA10, signal SMA16 | RAS-02 (SSO) | Medium | Momentum confirmation | 3/10/16 | Incremental value | Candidate |
| R4 Holy Grail | ADX > 30 rising; EMA20 pullback; stop-entry beyond the prior bar | RAS-01 p. 58 per TOC (TO); RAS-08 (SSO) | Medium | Adapted to 15m/1H | ADX(14) 30; EMA 20 | Daily vs intraday behavior; overlap with the engine (22.8%) | Candidate ("adapted") |
| R5 Turtle Soup | Fade a new 20-period extreme when the prior extreme is ≥ 4 bars old | RAS-01 p. 12 per TOC (TO); RAS-09 (SSO) | Medium | "20-day" → 20 bars | 20 / 4 | As above | Candidate ("adapted") |
| R6 80-20 | Open in one 20% of range, close in the opposite 20% | RAS-01 p. 31 per TOC (TO); RAS-13 (SSO) | Medium (bar) / Low (entry) | — | — | Entry rule unknown | **Disabled** |
| R7 Anti | Stochastic pullback timer | RAS-01 p. 48 per TOC (TO); RAS-10/14 | Low | — | %D 10 vs 12 conflict | — | **Disabled** |
| I-R1 regime | R8 adapting to the environment | RAS-04 (TO) | Medium | ADX regimes | ≥ 30 rising / < 20 falling | Time share | Candidate |
| I-R2 time stop | (forum: 2–4 bars) | RAS-14 (SSO) | Low | — | 6 × 15m bars | Sensitivity 3–12 | Candidate |

## Council rules

| Rule | Basis | Status |
|------|-------|--------|
| 1 Data gate | Product rule (the existing freshness logic) | **Policy** |
| 2 Hard vetoes (stale data, drawdown lock, event window) | C-J3, C-J4, data | Policy / Candidate |
| 3 A setup agent must propose | Design | Candidate |
| 4 Setup conflict → WAIT | Design | Candidate |
| 5 Validated regime invalidation → WAIT; proxies have no weight | C-S4; Phase 1.1 Druckenmiller rule | Candidate |
| 6 Agreement not counted as evidence until conditionally validated | Phase 1.1 measurements | **Policy** |
| 7 R:R after costs at the setup agent's threshold; lot via `calcPosition` | B2; product risk rule | Candidate |
| — No confidence % anywhere | User requirement; no calibration | **Policy** |
