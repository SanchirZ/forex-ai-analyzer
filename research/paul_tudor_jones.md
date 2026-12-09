# Agent 2: Capital-preservation analyst (modelled on Paul Tudor Jones's documented philosophy)

**Status:** Phase 1, revised in Phase 1.1. No code. Access status of every source:
`source_registry.md`. No source was read in full; all content is **SEARCH SUMMARY ONLY** or
weaker. This agent models publicly documented principles. It does not speak for Paul Tudor
Jones.

> **Phase 1.1 correction.** Phase 1 turned two statements from a single interview (the 200-day
> line and 5:1) into a **universal directional veto** and a **mandatory 5:1 filter for every
> trade**. The evidence does not support that. Both are documented as things he *said he uses or
> looks for*, from one interview seen only as an excerpt. Neither is documented as a rule he
> applies mechanically to every trade, and one secondary source explicitly warns against that
> reading. Both are now **candidate filters to be tested** (part C below), not vetoes.

---

## A. Documented capital-preservation philosophy

Principles stated as general attitudes, documented across several sources.

| # | Principle (our paraphrase) | Source (ID) · status | Evidence |
|---|---------------------------|----------------------|----------|
| J1 | **Defense first:** focus on protecting what you have and on the exit plan before the profit. | PTJ-01 (Robbins interview excerpt: "play defense, and you get out") · SEARCH SUMMARY ONLY; PTJ-07 (Morningstar India, Benzinga) · SEARCH SUMMARY ONLY | **High**: one primary excerpt plus several independent secondary sources agree on the substance. |
| J4 | **Assume your position is wrong;** have a plan for getting out. | PTJ-02 (*Market Wizards*) NOT ACCESSED, via secondary quote lists · SEARCH SUMMARY ONLY | **Medium** |
| J5 | **Don't add to losing positions** ("losers average losers"). | PTJ-06 (a description of a note on his wall) · SEARCH SUMMARY ONLY; quote lists | **Medium** |
| J6 | **Trade smaller when trading badly, larger when trading well.** | PTJ-07; quote lists · SEARCH SUMMARY ONLY | **Medium** |
| J7 | **Get out when uncomfortable; you can always get back in.** He uses time stops as well as price stops. | PTJ-07 · SEARCH SUMMARY ONLY | **Medium** |
| J8 | **No ego / don't be a hero.** | PTJ-02 via quote lists · SEARCH SUMMARY ONLY | **Low–Medium** (wording varies) |

## B. Documented historical practices and statements (time- and context-specific)

| # | Statement / practice | Source (ID) · status | What it does **not** establish | Evidence |
|---|---------------------|----------------------|--------------------------------|----------|
| J2 | He called the **200-day moving average of closing prices** his main metric "for everything", said to get out / play defense below it, and said he was flat at the 1987 top after prices fell under it. | PTJ-01 (one excerpt of the Robbins 2014 interview, reproduced on one site) · SEARCH SUMMARY ONLY | That he applies it as a mechanical veto to every trade at every horizon. A secondary source says it is *not* a rule applied mechanically to every Tudor trade. It is a daily, longer-horizon statement, not an intraday rule. | **Medium**: one primary source, seen once (downgraded from High). |
| J3 | He said he looks for **5:1** (risk $1 to make $5), so a 20% hit rate still works. | PTJ-01, same excerpt · SEARCH SUMMARY ONLY | That *every* trade had a 5:1 target set in advance, or that the ratio refers to a single trade's stop/target rather than his expected payoff profile. The interview context (holding periods, instruments) was not seen. | **Medium** (downgraded from High) |
| J9 | May 2020 letter: gold an attractive hedge in a low-carry world of unprecedented monetary expansion. | PTJ-03 (reported by The Block, Bloomberg, CoinDesk) · SEARCH SUMMARY ONLY | That this view holds in any other period. | **High** that he wrote it; it is **context**, not a rule. |
| J10 | 1987: flat at the top (part of J2's anecdote). | PTJ-01 · SEARCH SUMMARY ONLY | Generalization beyond the anecdote. | **Medium** |

## C. Our proposed XAUUSD adaptations (interpretations: every one must be tested)

| ID | Proposal | Derived from | Proposed parameter | Status after Phase 1.1 measurement |
|----|---------|--------------|-------------------|-------------------------------------|
| C-J1 | **Daily trend context:** daily close vs the 200-day SMA, reported as *context* and tested as an *optional* filter. | J2 | SMA 200 on daily closes from 1H→UTC days; variants with a 20-day slope condition | It would keep **88.4%** of the live XAU intraday signals (longs 95.7%, shorts 72.9%). In 2021–2026 gold was above its 200-day line on 68.6% of days, so the filter mostly removes shorts in a bull period: its effect is **regime-dependent**. With the slope condition: 73.1% kept. **Not a veto.** |
| C-J2 | **Asymmetry check:** reward to the nearest *structural* level (confirmed 4H swing) vs the stop. | J3 (and J1) | thresholds 2R / 3R / 5R tested side by side; no single threshold adopted | Kept at ≥ 2R: **34.5%**; ≥ 3R: **25.9%**; ≥ 5R: **14.9%** (1.88/week vs 12.6/week). The median structural R is **1.45**. 17.4% of signals have no structural level ahead (price at a new extreme), which is ambiguous. A mandatory 5:1 would remove about 85% of the site's current intraday trades. Whether that helps or hurts is **unknown without a backtest**. |
| C-J3 | **Drawdown governor** on the public forward-test journal. | J6 | halve risk after −3R from the equity peak; stop new trades after −6R until a new high | Not measured yet (needs the journal series replayed). |
| C-J4 | **Event window:** no new entries ±30 min around high-impact USD releases. | J7 ("situations you don't control", secondary wording) | ±30 min | **Cannot be measured historically**: the repository has only the current week's calendar (DATA UNAVAILABLE for history). |
| C-J5 | **Time stop.** | J7 | N closed bars without progress, by timeframe | To be tested. |
| C-J6 | **No averaging down.** | J5 | none (structural rule) | Already true of every agent design (one entry per signal). |
| C-J1+2 | 200d side **and** ≥ 5R | J2+J3 | as above | Keeps **13.8%** (1.73/week). |

Measurements: `phase_1_1_measurements.json` (DATA-01). The base set is the site's live XAU
signals (`engine.all_signals`: pb 5m, pb 15m, lit 1h), 3,635 signals over the history with a
200-day value available. Coverage differs by timeframe (5m from 2024-09), so "per week" figures
are averages over mixed coverage. **These are frequencies only: nothing here says whether the
filters improve or worsen results.**

## Decision behavior model (revised)

| Question | Model | Basis |
|----------|-------|-------|
| **Forming a thesis** | No separate thesis engine. This agent evaluates *other agents'* proposals for defense and asymmetry. | J1 (A) |
| **Confirming evidence** | The exit plan is defined; the asymmetry check passes the threshold selected in Phase 3; no drawdown lock. | J1, J4; C-J2, C-J3 |
| **Invalidating evidence** | Stop hit; time stop expired; discomfort conditions (event window). | J7; C-J4, C-J5 |
| **Uncertainty** | Reduce exposure, or WAIT. | J6, J7 |
| **Losses** | No averaging; reduce size after a drawdown. | J5, J6 |
| **When not to trade** | Drawdown lock; event window; stale data. 200d/5:1 only if Phase 3 supports them. | C-J3, C-J4 |
| **Changing its mind** | Exit and re-enter freely. | J7 |
| **Conviction and risk** | Reported as which checks passed. No percentage. Never above the user's risk %. | J1, J8 |

## Role in the Council (revised)

- **Hard vetoes** (documented-philosophy based, low measurement risk): `stale_data`,
  `drawdown_lock` (once validated), `event_window` (ships as a policy choice, labelled as
  such, since its effect cannot be backtested without historical calendar data).
- **Context only, not veto:** `below_200d` / `above_200d`, `asymmetry_rr` with a measured value.
  These become filters only if Phase 3 shows a benefit out-of-sample, and only with the
  threshold Phase 3 selects.

## What remains uncertain

- The full Robbins interview context for J2/J3 (horizon, instruments, how strictly).
- The exact *Market Wizards* wording for J4–J8.
- Whether any of C-J1…C-J5 improves gold intraday results: needs Phase 3.
