# Agent 1: Reflexivity analyst (modelled on George Soros's published theory)

**Status:** Phase 1, revised in Phase 1.1. No code. No source was read in full; access status per
source is in `source_registry.md`. The agent is a rules engine built from *published theory* and
documented episodes. It is **not** a simulation of Soros, and its output must never be presented
as his opinion.

> **Phase 1.1 corrections.**
> - The material is now split into three parts: (A) theory Soros documented, (B) historical
>   episodes, (C) our own measurable price-based interpretations.
> - Every number in part C (1.5–2 ATR, stage definitions, lookbacks) is a **proposed parameter**.
>   None is Soros's rule.
> - "Participant's bias" was downgraded to Medium (one transcript, two copies of the same text).
> - "Changes its mind only after a failed test" was relabelled as our interpretation; it is not
>   documented.

---

## A. Theory documented by Soros

| # | Principle (our paraphrase) | Source (ID) · status | Effect on a decision | Evidence |
|---|---------------------------|----------------------|---------------------|----------|
| S1 | **Reflexivity:** participants' views reflect reality (cognitive function) and change it (participating function), in a two-way feedback loop. | SOR-01 (1994 MIT speech) · SEARCH SUMMARY ONLY; SOR-02 (2013 JEM article) · TITLE ONLY; the 2013 JEM special issue responses (SOR-10) · TITLE ONLY | Prices are not treated as passive measures of fundamentals. | **High** (the theory itself is documented on several independent occasions) |
| S2 | **Participant's bias:** the divergence between views and reality is the clue to the course of events. | SOR-01 · SEARCH SUMMARY ONLY | Look for the prevailing bias, not only "fair value". | **Medium** (downgraded: one speech; the two URLs are copies of the same transcript) |
| S3 | **Markets are inherently unstable,** not tending to equilibrium. | SOR-05 (1994 House hearing, quoting his WSJ piece) · SEARCH SUMMARY ONLY; SOR-01 | No assumption of mean-reversion to fair value. | **High** (two separate primary occasions) |
| S4 | **Boom-bust:** a trend plus a misconception about it can reinforce each other, moving from near- to far-from-equilibrium, then reverse. | SOR-04 (*Alchemy of Finance*) NOT ACCESSED; described by SOR-06 (Kwong) · SEARCH SUMMARY ONLY | A sequence to locate; **the stage names below are not Soros's terms.** | **Medium** |
| S5 | **Fallibility:** views are likely flawed or incomplete. | SOR-02 (title) · TITLE ONLY; SOR-01 | Every thesis states its falsifier. | **High** (concept); **Medium** (trading use) |
| S8 | Critiques: hard to falsify; underplays shared narratives. | SOR-10 · TITLE ONLY, SOR-11 · SEARCH SUMMARY ONLY | Our proxies must be measurable. | **Medium** |

## B. Historical episodes (not rules)

| # | Episode | Source · status | What it shows / does not show | Evidence |
|---|---------|----------------|-------------------------------|----------|
| H1 | 1992 sterling short: the idea was Druckenmiller's; Soros pushed for a much larger position because the downside looked limited. | SOR-08 (NPR 2024, Bessent's account) · SEARCH SUMMARY ONLY; DRU-08 | Sizing by asymmetry at fund level. Says nothing about intraday gold. Reported sizes differ between accounts. | **Medium** |
| H2 | "I'm only rich because I know when I'm wrong." | SOR-09 · SEARCH SUMMARY ONLY | No primary citation found. Not used as evidence. | **Low** |

## C. Our measurable price-based interpretations (PROPOSED; not Soros's rules)

| ID | Interpretation | Derived from | **Proposed parameter** (to be fitted in-sample only) | What must be tested |
|----|---------------|--------------|-----------------------------------------------------|--------------------|
| C-S1 | *Persistence:* daily closes stay on one side of a slow average | S1, S4 | 50-day SMA and the sign of its 20-day slope (the Phase 1.1 proxy) | How often it holds; its link to subsequent intraday outcomes |
| C-S2 | *Acceleration:* rising rate of change across successive windows | S4 | ROC over 10/20/40 days, increasing | Whether it adds anything beyond C-S1 |
| C-S3 | *Test:* a counter-move against the trend | S4 | **1.5–2.0 × daily ATR(14): PROPOSED, NOT SOROS** | Sensitivity across 1.0–3.0 ATR |
| C-S4 | *Test passed / failed:* a new extreme vs a break of the last daily higher low / lower high | S4, S5 | daily closes; pivot width 3 | Stage transition frequencies; look-ahead safety |
| C-S5 | *Bias vs fundamentals* (real yields, dollar, Fed liquidity, COT) | S2, S4 | none until data exists | **DATA UNAVAILABLE**: this branch is disabled |
| C-S6 | *Counter-trend only after a failed test.* | S3 plus our design choice | n/a | Phase 3 |
| C-S7 | *Stage labels:* near-equilibrium / reinforcing / testing / test passed / failed test | Our naming, loosely after S4 | as C-S1…C-S4 | **Labels are ours.** SOR-07 uses different labels again. |

**Phase 1.1 measurement (DATA-01):** the C-S1 proxy has a side on 79.8% of 15m bars. It agrees
with the daily 200-day proxy 84.2% of the time when both have a side (correlation 0.54), but
it is almost uncorrelated with the intraday proxies (|corr| ≤ 0.05). It is a **slow regime
descriptor**, not intraday timing information.

## Decision behavior model (each row marked documented or interpretation)

| Question | Model | Basis |
|----------|-------|-------|
| **Forming a thesis** | Find a reinforcing loop and its stage | S1, S4 (stage measurement: C) |
| **Confirming evidence** | Test passed; persistence | **interpretation** C-S3/C-S4 |
| **Invalidating evidence** | Failed test; fundamental divergence (when data exists) | C-S4 (interp.), S2 |
| **Uncertainty** | Report the stage, never a probability; counter-trend → WAIT | S1 (indeterminacy), C-S6 |
| **Losses** | Exit at invalidation | S5 (documented concept); exit rule = interpretation |
| **When not to trade** | No loop (near-equilibrium) | interpretation |
| **Changing its mind** | After a confirmed failed test on daily closes | **interpretation**, not documented |
| **Conviction and risk** | Stage label; risk capped at the user's risk % | product rule; H1 sizing **not** adopted |

## XAUUSD transferability (summary; details in `xauusd_transferability.md`)

The method works at a weekly-to-monthly horizon. For intraday gold it can at most be a daily
**context** label and an invalidation level. It cannot generate scalping entries. Its
fundamentals branch is **DATA UNAVAILABLE**.

## What remains uncertain

- The book's own stage descriptions (NOT ACCESSED).
- Whether price-only proxies capture "bias" without positioning data. Probably not fully.
- Out-of-sample value on gold: unknown; no performance claims.
