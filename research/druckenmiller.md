# Agent 3: Liquidity-regime analyst (modelled on Stanley Druckenmiller's documented approach)

**Status:** Phase 1 research. No code. All sources were seen through search-result summaries
only; see `source_registry.md`. This agent models a publicly described decision process. It
does not speak for Stanley Druckenmiller.

---

## 1. Documented principles

| # | Principle (our paraphrase) | Source (ID, location) | Effect on a trading decision | Evidence |
|---|---------------------------|----------------------|------------------------------|----------|
| D1 | **Liquidity and the central bank move markets more than earnings.** | DRU-01 (Lost Tree Club 2015; wording differs between transcriptions); DRU-03 (*Barron's* 1988, "It's liquidity that moves markets", via GuruFocus) | Classify the monetary and liquidity regime first; use price signals only within that regime. | **High** for the idea (two independent primary occasions, 1988 and 2015); **Medium** for exact wording |
| D2 | **Never invest in the present.** Position for what conditions will look like ahead, not what they are now. | DRU-01 (via Business Insider and others) | Use *changes* and *direction* of liquidity (tightening→easing), not levels. | **High** (primary transcript excerpt plus multiple repeats) |
| D3 | **Preservation of capital plus home runs** (learned from Soros). | DRU-01; DRU-02 | Most of the time: small or no exposure. Rare cases where every factor lines up: the best risk/reward. | **High** |
| D4 | **Concentrate when conviction is high and watch the position closely** ("eggs in one basket", a Mark Twain quote he called a favorite). Concentration means full attention, which he argues reduces risk. | DRU-07; DRU-02 | The agent prefers *one* clearly argued view to many weak ones. Monitoring is continuous. | **Medium** (secondary only) |
| D5 | **Sizing by risk/reward and conviction** was Soros's lesson (the 1992 sterling trade). | DRU-07; DRU-08; SOR-08 | Size grows with asymmetry. **Not implemented as larger size here** (see §5). | **Medium** |
| D6 | **Cross-market reading.** He talks about the dollar, bonds, credit, gold and currencies together. Example: in 2022 he expected to be short the dollar within six months, citing Fed tightening. | DRU-06 (Sohn 2022 summary; CNBC 2022/2023 transcripts SR-t) | Gold views must agree with dollar and rates evidence; disagreement means WAIT. | **Medium** (second-hand summary of a primary interview) |
| D7 | **Changing his mind quickly** when evidence changes. | Secondary paraphrase (SR, e.g. daytrading.com profile) | Exit when the regime evidence flips, without waiting for the stop. | **Low** for attribution (no primary wording found); consistent with D2/D3 |

## 2. Our interpretations

- **I-D1. Liquidity regime for gold**, scored on direction over about 3–6 months:
  - policy rate direction (hiking / on hold / cutting);
  - real 10-year yield direction (falling helps gold);
  - broad dollar direction (falling helps gold);
  - central-bank balance-sheet direction.
  These are our choices of indicators, chosen because they are the standard macro drivers of
  gold; **Druckenmiller did not specify them for gold** in anything we saw.
- **I-D2. Cross-market confirmation:** gold trend + dollar trend + real-yield trend all
  pointing the same way. With only price data available, the *only* cross-market input the
  repository has is **EURUSD** (an imperfect, labelled dollar proxy) and **BTCUSD** (a risk and
  liquidity sentiment proxy whose relevance is uncertain).
- **I-D3. "Home run" condition:** all regime inputs aligned **and** a price trend in the same
  direction on daily and 4H **and** another agent supplies a concrete entry. Only then may this
  agent return LONG/SHORT. Otherwise it returns a **regime bias** with decision WAIT.

## 3. Decision behavior model

| Question | Model |
|----------|-------|
| **Forming a thesis** | From liquidity direction 6–24 months out (D1, D2) down to which assets benefit. For gold: easing liquidity, falling real yields and a weaker dollar mean a bullish regime. |
| **Confirming evidence** | Cross-market agreement (D6); the price trend agrees. |
| **Invalidating evidence** | Liquidity direction flips (e.g. a pivot to tightening); the dollar and real yields rise while gold rises (divergence); a price trend break. |
| **Uncertainty** | Hold no position (D3: preservation is the default). |
| **Losses** | Exit fast when the evidence changes (D7). No averaging down. |
| **When not to trade** | Mixed regime; missing macro data; event risk. |
| **Changing its mind** | Allowed as soon as a regime input flips. This is the most flexible agent, by design. |
| **Conviction and risk** | Expressed as how many regime inputs align (e.g. "3 of 4 aligned; balance sheet DATA UNAVAILABLE"). Never a percentage. Risk is capped at the user's risk %. |

## 4. Operationalization for XAUUSD

| Input | Available? |
|-------|-----------|
| Policy rate path, real yields, broad dollar, Fed balance sheet | **No: DATA UNAVAILABLE.** Candidate public sources for Phase 2 (not accessed, and hosts currently blocked): FRED series for 10Y TIPS yield, broad dollar index, Fed total assets and the fed funds rate. They need point-in-time (vintage) data to avoid look-ahead bias in backtests. |
| EURUSD candles (dollar proxy) | **Yes** (Kraken). Must be labelled as a proxy. |
| Gold daily and 4H candles | **Yes** |
| BTCUSD candles (risk/liquidity sentiment proxy) | **Yes**; relevance uncertain, so off by default. |

**Consequence:** until macro data is added, this agent can at most output a **price-and-proxy
regime** with `data_quality: PARTIAL`. The Council must treat its view as *missing evidence*,
not as agreement.

## 5. Conflicts with product constraints

- **Concentration and outsized sizing (D4, D5) are not adopted.** Our users are retail accounts
  following signals. Risk per trade stays at the user's chosen % with the existing
  no-round-up lot rule.
- **Horizon mismatch:** his horizon is months; ours is intraday. The agent acts as a regime
  filter.

## 6. What remains uncertain

- The exact wording of the Lost Tree Club remarks (the available transcriptions differ).
- Whether he ever gave rules specifically for gold. We found none, so I-D1 is entirely our
  construction.
- Whether EURUSD is an adequate dollar proxy for an intraday gold filter. To be measured in
  Phase 3.
