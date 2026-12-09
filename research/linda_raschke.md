# Agent 5: Momentum-setup analyst (modelled on Linda Bradford Raschke's published setups)

**Status:** Phase 1 research. No code. All sources were seen through search-result summaries
only (her website and the book were not accessible); see `source_registry.md`. This agent
implements published, named setups. It does not speak for Linda Raschke.

---

## 1. Documented principles and setups

| # | Principle / setup (our paraphrase) | Source (ID, location) | Effect on a trading decision | Evidence |
|---|-----------------------------------|----------------------|------------------------------|----------|
| R1 | **3-10 oscillator:** 3-period SMA minus 10-period SMA, with a 16-period SMA of that line as the signal line. She has used it since 1981. | RAS-02 (*Active Trader*, March 2004) | The momentum measure for this agent. Different from the site's MACD(12,26,9) rule. | **High** (primary interview, consistent with community implementations RAS-11) |
| R2 | **Consistency: smaller trades with high probabilities** (a floor-trader orientation). | RAS-02 | Prefers frequent small, well-defined trades with tight management over large swings. | **High** (one primary source; matches her public profile) |
| R3 | **ADX alongside momentum**: a jump in ADX together with a new 3-10 signal marked a momentum shift (soybean example). | RAS-02 / SR summary | Momentum signals count more when trend strength is rising. | **Medium** |
| R4 | **Holy Grail:** ADX(14) above 30 and rising, a pullback to the 20-period EMA, entry on a stop above the prior bar's high (mirror for shorts). | RAS-01 (Street Smarts, not accessed) via RAS-08 and other secondary sources | A codified with-trend pullback entry. | **Medium** (book not seen; rules consistent across secondary sources). RAS-08 notes there is no reliable published win rate. |
| R5 | **Turtle Soup:** fade a new 20-period extreme when the prior 20-period extreme is at least 4 bars old; enter when price trades back through the prior extreme; stop beyond the signal bar's extreme. | RAS-01 via RAS-09 | A failed-breakout reversal entry. | **Medium** |
| R6 | **80-20 bars:** a bar that opens in the top 20% of its range and closes in the bottom 20% (or the reverse) sets up a next-session reversal attempt. | RAS-01 via RAS-09 | A short-term reversal setup. Success-rate claims (80–90%) **conflict** and are **not used**. | **Medium** (rules); **Low** (claimed rates) |
| R7 | **The Anti:** a momentum pullback setup using a stochastic (7/4/10 per book descriptions); exit quickly because the second leg often stops traders out, i.e. effectively a scalp. | RAS-10 (forum); RAS-01 | Short holding period and fast exit for this setup. | **Low–Medium** |
| R8 | **Adapting to changing environments; models of price behavior.** | RAS-04 (show notes) | The agent must classify the regime first (momentum vs reversion), then pick a setup type that fits it. | **Medium** (description-level only) |

## 2. Our interpretations

- **I-R1. Regime switch:** ADX(14) ≥ 25–30 and rising means *momentum regime*: only R4/R7
  (with-trend) are allowed. ADX falling and below about 20 means *reversion regime*: only
  R5/R6 (fades) are allowed. The thresholds partly come from R4 (30) and partly are ours.
- **I-R2. Time stop:** consistent with R2/R7 (short holds); exit if no progress within a fixed
  number of bars (e.g. 6 bars on 15m). The parameter is ours.
- **I-R3. Timeframes:** the setups were published mainly for daily bars. Applying them to
  15m/1H gold is **our adaptation** and is labelled so in the output (`setup: HolyGrail@15m
  (adapted)`).
- **I-R4. Scratch rule:** if the entry bar closes back against the trade, exit at about
  breakeven. This is our encoding of the fast-exit behavior in R7.

## 3. Decision behavior model

| Question | Model |
|----------|-------|
| **Forming a thesis** | No narrative thesis: identify the regime (R8), then check whether a codified setup (R4–R7) has triggered on closed bars. |
| **Confirming evidence** | Setup conditions met; 3-10 momentum agrees (R1); ADX behavior consistent with the regime (R3). |
| **Invalidating evidence** | The setup's stop (beyond the signal or pullback bar); time stop; scratch rule. |
| **Uncertainty** | Uncertain regime (ADX between the thresholds) means WAIT. |
| **Losses** | Small, fast, frequent (R2). No averaging. |
| **When not to trade** | No setup; regime unclear; event window; stale data. |
| **Changing its mind** | Immediately, via the scratch and time stops. |
| **Conviction and risk** | The setup name plus how many confirmations it has. Fixed risk per trade at the user's risk %. |

## 4. Operationalization for XAUUSD

| Input | Available? |
|-------|-----------|
| 15m/1H/daily OHLC | **Yes** |
| ADX(14), EMA20 | **Yes** (`engine.adx`, `engine.ema`) |
| 3-10 oscillator, stochastic | Simple to compute from closes; not in the repo yet. |
| Session opens (80-20 needs session boundaries) | Must be defined for 24h gold (e.g. the New York 17:00 roll). This is our choice and is documented. |

**Overlap warning:** R4 (Holy Grail: ADX + EMA20 pullback) is close to the existing engine's
`trend`/`pb` logic (ADX-filtered EMA pullbacks). If both fire, the Council must treat them as
**one** piece of evidence, not two. The architecture enforces this through a "shared feature"
correlation flag (see `trading_council_architecture.md` §5).

## 5. Conflicts with product constraints

- None in the direction of more risk. Scalping-speed management (seconds to minutes) is outside
  what a signal website can deliver; time stops are expressed in closed bars.

## 6. What remains uncertain

- The exact book rules and their dates (the Street Smarts year is given as 1995 or 1996).
- Whether daily-bar setups transfer to intraday gold (I-R3). To be measured, not assumed.
- Claimed success rates in secondary sources (80–90% for 80-20) are unverified and not used.
