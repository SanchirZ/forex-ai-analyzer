# Agent 1: Reflexivity analyst (modelled on George Soros's published theory)

**Status:** Phase 1 research. No code. No source was read in full: the network policy blocked
page downloads, so everything below comes from search-result summaries. Access codes and
evidence levels are explained in `source_registry.md`.

**What this agent is:** a rules engine built from Soros's *published* theory of reflexivity
and from documented accounts of how he and his fund acted. It is **not** a simulation of
Soros the person. It does not claim to know his private reasoning, and its output must never
be presented as his opinion.

---

## 1. Documented principles

Each principle is our paraphrase. Source wording varies and was seen only in excerpts.

| # | Principle | Source (ID, location) | Effect on a trading decision | Evidence |
|---|-----------|----------------------|------------------------------|----------|
| S1 | **Reflexivity.** Participants' views both reflect reality (the cognitive function) and change it (the participating function). The two functions interact in a two-way feedback loop. | SOR-01, 1994 MIT speech, the section defining the two functions; SOR-02 (title and abstract framing) | Prices are not treated as passive reflections of fundamentals. A price move can change the fundamentals it is supposed to measure (financing conditions, flows, policy reaction). | **High** |
| S2 | **Participant's bias.** The gap between participants' views and the actual state of affairs is the key to the course of events. | SOR-01, same speech | The agent looks for the *prevailing bias* (positioning, narrative, trend persistence), not only for "fair value". | **High** |
| S3 | **Markets are inherently unstable**, not self-correcting toward equilibrium. | SOR-05, April 1994 House Banking hearing, quoting his WSJ article; SOR-01 | Mean-reversion to "fair value" is not assumed. Trends can overshoot far, so fading a strong trend needs evidence of a failed test, not just "overvaluation". | **High** |
| S4 | **Boom-bust sequence.** A self-reinforcing process has two parts: an underlying trend and a misconception about it. When the two reinforce each other, conditions move from near- to far-from-equilibrium, then reverse. | SOR-04 (*The Alchemy of Finance*, not accessed); described in SOR-06 (Kwong 2009, introduction) and SOR-01 | Gives a sequence: start, acceleration, testing, then either survives or reverses. The agent's job is to say which stage the market is in and what would show a stage change. | **Medium**: the stage names in our model are **not** Soros's exact terms (SOR-07 uses its own labels). |
| S5 | **Fallibility.** Every view, including one's own, is likely to be flawed or incomplete. | SOR-02 (title); SOR-01 | Every thesis is written together with the observation that would falsify it. The agent must state its invalidation before it states its entry. | **High** for the concept; **Medium** for its trading use |
| S6 | **Knowing when you are wrong** is the source of his returns. | SOR-09 (secondary quote compilation, no primary citation found) | When the invalidation is hit, exit immediately. Do not argue with the market. | **Low** for the exact quote. The behavior is consistent with S5 (**Medium**). |
| S7 | **Asymmetric sizing when the story is strong.** In 1992 Druckenmiller proposed the sterling short and Soros pushed for a far larger position because the downside looked limited. | SOR-08 (NPR 2024, Bessent's account); DRU-08 | Size follows asymmetry (small known downside, large possible upside). **Not implemented as leverage in this product** (see §5). | **Medium** (several secondary accounts; sizes differ) |
| S8 | Critiques: the theory is hard to falsify and underplays shared narratives. | SOR-10, SOR-11 | Our model must give *measurable* stage definitions, or it becomes unfalsifiable storytelling. | **Medium** |

## 2. Our interpretations (not documented by Soros)

These are labelled **I-S** so they are never confused with the sources.

- **I-S1. Price-only proxies for the self-reinforcing phase.** On a liquid futures/spot market a
  reinforcing trend shows up as:
  - trend persistence (the daily close stays on one side of a slow average);
  - accelerating slope (rate of change rising over successive windows);
  - pullbacks that are bought (or sold) quickly, i.e. *tests* that hold;
  - widening extension from the long-term mean, measured in ATR.
- **I-S2. "Testing" stage.** A sharp counter-move of at least about 1.5–2 daily ATR. It
  *passes* if price resumes the trend and makes a new extreme. It *fails* if the counter-move
  breaks the last higher low (uptrend) or lower high (downtrend) on the daily chart. All
  thresholds are ours and must be calibrated in-sample only.
- **I-S3. Bias vs fundamentals for gold.** The "underlying trend" for gold is proxied by real
  interest rates, the US dollar and central-bank liquidity. The "bias" is proxied by
  positioning (CFTC COT managed money) and price momentum. **None of these macro inputs exist
  in the repository today** (see §4).
- **I-S4. Decision asymmetry.** The agent can join a reinforcing trend (LONG/SHORT with the
  trend). It may **fade** a trend only after a *failed test* has been observed. It never fades
  on valuation alone (S3).

## 3. Decision behavior model (publicly documented behavior only)

| Question | Model |
|----------|-------|
| **Forming a thesis** | Find a feedback loop (S1): a trend plus a bias that reinforces it. State which stage it is in (S4). |
| **Confirming evidence** | The trend survives a test (I-S2); momentum and extension still rising; macro direction does not contradict it (I-S3, when available). |
| **Invalidating evidence** | A failed test; macro trend reversing while price still extends (bias diverging from fundamentals); loss of persistence. |
| **Uncertainty** | Reflexive markets are indeterminate (S1, SOR-01: causal indeterminacy). The agent reports a *stage*, never a probability. With missing macro data it must say so and lower its decision to WAIT for counter-trend ideas. |
| **Losses** | Exit when invalidated (S5, S6). No adding to a losing idea. |
| **When not to trade** | No identifiable loop (no persistence, no acceleration): the market is "near equilibrium" and there is nothing for this method to do. |
| **Changing its mind** | Allowed to switch direction, but **only** after a failed test is confirmed on closed daily candles. Never on one intraday bar. |
| **Conviction and risk** | Conviction is expressed as a stage label (e.g. "reinforcing, test passed"), not a percentage. Position risk stays at the user's risk % (see §5). |

## 4. Operationalization for XAUUSD

### Data needs vs what the repository has

| Input | Needed for | Available now? |
|-------|-----------|----------------|
| Daily and 4H OHLC candles | Persistence, acceleration, tests, extension | **Yes.** `main.get_candles` / `history.py` (XAUS futures→spot, PAXG fallback, Yahoo GC=F daily from 2000). |
| ATR(14) daily | Test size, extension | **Yes** (`engine.atr`). |
| Real yields (e.g. US 10Y TIPS) | Fundamental trend (I-S3) | **No: DATA UNAVAILABLE** |
| US dollar index or broad dollar | Fundamental trend | **No.** Partial proxy: EURUSD candles exist (Kraken), but EURUSD is not the dollar index, so it must be labelled "proxy". |
| Fed policy / balance sheet | Liquidity regime | **No: DATA UNAVAILABLE** |
| CFTC COT gold positioning | Prevailing bias | **No: DATA UNAVAILABLE** |
| High-impact USD calendar | Event risk | **Yes** (`/news`, Forex Factory; with stale status since PR #5). |

### Draft rules (our interpretation; parameters to be fitted in-sample only)

1. **Data gate.** If the daily candles are stale or under 250 bars, return WAIT with
   `data_quality: STALE/UNAVAILABLE`.
2. **Stage classification** on daily closed candles:
   - *Near-equilibrium*: no persistence. Output: WAIT.
   - *Reinforcing*: persistence plus a rising slope.
   - *Testing*: a counter-move of at least the test threshold in progress.
   - *Test passed*: resumption to a new extreme.
   - *Failed test*: structure broken.
3. **LONG/SHORT** only in *Reinforcing* or *Test passed*, in the trend direction. The entry
   timing is delegated to the intraday structure: the agent proposes a *zone* (for example,
   the retest of the broken level). Its stop sits beyond the level whose break would mean a
   failed test.
4. **Counter-trend** only after *Failed test*, and only if a macro input confirms the
   divergence. Until macro data exists this branch is **disabled**, and the agent reports
   "fundamental divergence: DATA UNAVAILABLE".
5. **Invalidation:** the failed-test level on a daily close.

## 5. Conflicts with our product constraints

- **Leverage and "go for the jugular" (S7)** are not adopted. Every agent's risk is capped by
  the user's risk % and the existing `calcPosition` rule (no rounding up to 0.01 lot). The
  agent may express *asymmetry* in words; it may not increase size.
- **Horizon.** Soros's methods are macro, weeks to months. Our site's signals are intraday. The
  agent therefore acts mainly as a **regime and invalidation filter** for the Council, not as an
  intraday entry generator.

## 6. What remains uncertain

- Exact stage definitions in *The Alchemy of Finance* (not accessed). Our stages are an
  interpretation.
- Whether price-only proxies capture "bias" without positioning data. Probably only partly.
- Whether the "I know when I'm wrong" quote is authentic (no primary citation found).
- Out-of-sample value on gold: unknown until Phase 3. No performance claim is made here.
