# Agent 3: Liquidity-regime analyst (modelled on Stanley Druckenmiller's documented approach)

**Status:** Phase 1, revised in Phase 1.1. No code. No source was read in full; access status per
source is in `source_registry.md`. It does not speak for Stanley Druckenmiller.

> **Phase 1.1 corrections (binding).**
> 1. EURUSD is **not** a substitute for DXY or broad-dollar data, real yields, Fed policy and
>    balance-sheet data, or CFTC positioning. Each of these stays **DATA UNAVAILABLE** until a
>    real source exists.
> 2. A proxy-only analysis produces **no macro confirmation and no macro veto**. With macro inputs
>    unavailable, this agent's decision is always **WAIT** with `data_quality: UNAVAILABLE`.
>    Any proxy appears only under `context` and carries no decision weight in the Council.
> 3. Measured (DATA-01): the daily-return correlation between gold and EURUSD is **0.36** over
>    2020–2026, and it ranges from **−0.29 to 0.71** by quarter. An unstable relationship cannot
>    stand in for the dollar.

---

## 1. Documented principles

| # | Principle (our paraphrase) | Source (ID) · status | Effect on a decision | Evidence |
|---|---------------------------|----------------------|---------------------|----------|
| D1 | **Liquidity and the central bank move markets more than earnings.** | DRU-01 (Lost Tree Club 2015) · SEARCH SUMMARY ONLY, wording varies between transcriptions; DRU-03 (*Barron's* 1988 via GuruFocus) · SEARCH SUMMARY ONLY | The regime comes first. | **High** for the idea (two primary occasions decades apart); **Medium** for wording |
| D2 | **Never invest in the present:** position for future conditions. | DRU-01 · SEARCH SUMMARY ONLY | Use the *direction* of liquidity, not its level. | **High** |
| D3 | **Preservation of capital plus home runs** (learned from Soros). | DRU-01; DRU-02 · SEARCH SUMMARY ONLY | Flat by default; act rarely. | **High** |
| D4 | **Concentrate when conviction is high and watch it closely.** | DRU-07 · SEARCH SUMMARY ONLY | One argued view over many weak ones. | **Medium** |
| D5 | **Sizing by risk/reward and conviction** (the 1992 lesson). | DRU-07, DRU-08 · SEARCH SUMMARY ONLY | **Not adopted** (product risk cap). | **Medium** |
| D6 | **Cross-market reading** (dollar, rates, credit, gold, currencies), e.g. 2022: expected to be short the dollar on Fed tightening. | DRU-06 · SEARCH SUMMARY ONLY (second-hand) | Agreement across markets is required. | **Medium** |
| D7 | Changes his mind quickly when evidence changes. | Secondary paraphrase · SEARCH SUMMARY ONLY | Exit on a regime flip. | **Low** |

## 2. Required inputs and their status

| Input | Role | Status | Candidate source for Phase 2 (not accessed) |
|-------|------|--------|--------------------------------------------|
| Broad dollar index / DXY | Dollar regime | **DATA UNAVAILABLE** | FRED broad dollar index; vendor DXY |
| Real yields (e.g. 10Y TIPS) | Gold's opportunity cost | **DATA UNAVAILABLE** | FRED 10-year TIPS yield |
| Fed policy rate path | Liquidity direction | **DATA UNAVAILABLE** | FRED effective fed funds; FOMC statements |
| Fed balance sheet | Liquidity direction | **DATA UNAVAILABLE** | FRED Fed total assets |
| CFTC COT (gold) | Positioning | **DATA UNAVAILABLE** | CFTC Commitments of Traders |
| Gold daily/4H candles | Price trend | Available | `bt-data`, live feed |
| EURUSD candles | **Context only** (not a dollar substitute) | Available | Kraken |

Backtests will need **point-in-time** (publication-date) alignment of macro series, so that
later revisions do not leak information.

## 3. Our interpretations (apply only once the inputs exist)

| ID | Interpretation | Proposed parameter | To test |
|----|---------------|-------------------|---------|
| I-D1 | Gold liquidity regime = direction of the policy rate, real yield, broad dollar and Fed assets over about 3–6 months | 13-week change sign per input; regime = count aligned | Stability; publication lag; relation to gold daily trend |
| I-D2 | Cross-market confirmation = gold trend agrees with the dollar and real-yield direction | as I-D1 | Whether disagreement precedes gold reversals |
| I-D3 | LONG/SHORT only when the regime is aligned **and** the price trend agrees **and** a setup agent proposes an entry | — | Frequency and out-of-sample value |

Druckenmiller gave no gold-specific rules in anything we saw. **I-D1…I-D3 are entirely our
construction.**

## 4. Decision behavior model

| Question | Model | Basis |
|----------|-------|-------|
| **Forming a thesis** | Future liquidity direction → assets that benefit | D1, D2 |
| **Confirming evidence** | Cross-market agreement | D6 (inputs unavailable) |
| **Invalidating evidence** | Liquidity or cross-market flip | D7 (Low), I-D2 |
| **Uncertainty / missing data** | Flat. **WAIT with UNAVAILABLE**: the current state for all decisions. | D3; Phase 1.1 rule |
| **Conviction and risk** | Inputs aligned out of inputs *available*; never above the user's risk % | D4/D5 not adopted |

## 5. What remains uncertain

- The exact Lost Tree Club wording (the transcriptions differ).
- Whether any public macro feed is usable under its terms with point-in-time history.
- Horizon mismatch with intraday trading (see `xauusd_transferability.md`).
