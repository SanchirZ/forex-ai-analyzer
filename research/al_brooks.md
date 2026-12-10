# Agent 4: Price-action analyst (modelled on Al Brooks's published method)

**Status:** Phase 1, revised in Phase 1.1. No code. Brooks's site and publisher pages were blocked
by the sandbox network policy; **no Brooks book or course text was read**. Access status per
source is in `source_registry.md`. It does not speak for Al Brooks.

> **Phase 1.1 corrections.**
> - Each rule is now split into *primary-source rule* vs *secondary interpretation*.
> - The second-entry "trap" rule is downgraded to Low (study notes only).
> - B2 and B3 are downgraded to Medium (one transcript).
> - Measured: on 5m gold, a one-bar signal-bar stop has a median of $3.00, so the round-trip
>   cost of $0.62 is **20.7% of the median stop**, and on 51.7% of 5m bars the cost is at least
>   20% of the stop. 5m bar-level scalping does not transfer to gold with our cost model
>   without stricter bar selection (see `xauusd_transferability.md`).

---

## 1. Verification table

Location codes: "TOC" = a chapter title seen in a search summary; the chapter text was not read.
No page or timestamp could be verified.

| # | Rule | Primary-source evidence (status, exact location if known) | Secondary-only parts | Evidence | Verified enough to operate? |
|---|------|----------------------------------------------------------|---------------------|----------|-----------------------------|
| B1 | **Trader's equation:** probability × reward > (1 − probability) × risk | BRO-01, MoneyShow interview transcript, SEARCH SUMMARY ONLY (no timestamp); BRO-04, a book part "The Trader's Equation / Directional Probability" incl. "Need Two Reasons to Take a Trade", TITLE ONLY | — | **High** (concept) | Yes as a concept. It needs probabilities, which we **do not** have (see B2). |
| B2 | **50% default:** if unsure, assume 50%, then the reward should be about 2× the risk; strong setups can accept about 1× | BRO-01 (same transcript) · SEARCH SUMMARY ONLY | "Strong" criteria are not in what we saw | **Medium** | As an R:R threshold only (2.0 default). Calling a setup "strong" (1.0×) is **not verified** and is **disabled** until the book criteria are read. |
| B3 | **Stop beyond the signal bar** (example: one tick beyond) | BRO-01 · SEARCH SUMMARY ONLY | The swing-stop variant comes from summaries | **Medium** | Yes, but see the cost finding. |
| B4 | **Need two reasons to take a trade** | BRO-04 chapter title · TITLE ONLY; BRO-08 (Wikipedia) | The content of the chapter | **Medium** (title) / **Low** (content) | As a principle only. |
| B5 | **Always-in direction** | BRO-07 (quote site) · SEARCH SUMMARY ONLY; widespread course-forum usage (BRO-05) | The definition and criteria | **Low–Medium** | No. Our proxy (3 closes on one side of EMA20) is **ours**. |
| B6 | **Trading ranges: most breakout attempts fail; ranges are "breakout mode"** | BRO-05 forum threads quoting course slides · SEARCH SUMMARY ONLY | The 80% / 50% / 60% figures (they conflict) | **Medium** (concept) / **Low** (numbers) | Concept only. **Numbers not used.** |
| B7 | **Second entries (H2/L2) are more reliable than first entries** | BRO-09: a chapter "Second Entries", Ch. 10, p. 177 of *Trading Price Action: Trends*, TITLE ONLY (third-party upload, not opened) | The H2/L2 counting rules; "better price than the first = possible trap" (study notes, BRO-06) | **Medium** (that the concept is his) / **Low** (exact rules) | No, until Ch. 10 is read in a lawful copy. The counting rule is **ours** (I-B3). |
| B8 | **Measured moves** | BRO-05, BRO-06 · SEARCH SUMMARY ONLY | 60–70% probabilities (conflicting) | **Medium** / **Low** | Concept only as a structural target. No probabilities. |
| B9 | **There are no fixed rules; many styles** | BRO-05 · SEARCH SUMMARY ONLY | — | **Medium** | It is a caution: our encoding is one interpretation. |

## 2. Our interpretations (proposed parameters)

| ID | Interpretation | Proposed parameter | To test |
|----|---------------|-------------------|---------|
| I-B1 | Bar classification | trend bar body ≥ 50% of range; doji ≤ 25% | Robustness across 40–60% / 20–30% |
| I-B2 | Tight range / barbwire = no trade | median bar overlap ≥ 70% over 10 bars, and ≥ 3 dojis near a flat EMA20 | Fraction of time flagged; effect on frequency |
| I-B3 | H2/L2 counting | a bar exceeding the prior bar's high = one attempt; the 2nd attempt after a pullback = H2 | Agreement with chart-reading examples once the book is accessed |
| I-B4 | Probability is never printed | output setup class + R:R only | — |
| I-B5 | Cost-aware stop filter (new in Phase 1.1) | skip if round-trip cost > 15% of the stop (as the War Room Risk Manager flags) | Frequency at 5m vs 15m |
| I-B6 | Timeframe | prefer 15m signal bars; 5m only with I-B5 | Cost share and frequency |

## 3. Decision behavior model

| Question | Model | Basis |
|----------|-------|-------|
| **Forming a thesis** | Context → always-in → setup → trader's equation | B1, B6 (documented); B5/B7 (interp.) |
| **Confirming evidence** | Two reasons; signal bar; R:R ≥ 2 after costs | B4, B2, I-B5 |
| **Invalidating evidence** | Stop beyond the signal bar; always-in flip | B3; I-B3 |
| **Uncertainty** | Range = neutral; fade only failed breakouts | B6 |
| **When not to trade** | Barbwire; one reason only; R:R < 2; cost > 15% of stop | I-B2, B4, B2, I-B5 |
| **Conviction and risk** | Count of reasons. No probability. User's risk % cap. | B1/B2, I-B4 |

## 4. Independence notes (measured, DATA-01)

The 15m "always-in" proxy agrees with the site's `/analyze` timeframe rule **100%** of the time
when both have a side (correlation 0.65). Both are built on the close's position relative to
EMA20. A Brooks proxy agreeing with `/analyze` is therefore **not** independent confirmation.

## 5. Uncertain / missing

- Chapter texts of *Reading Price Charts Bar by Bar* (2009) and the 2012 trilogy. Needed:
  Ch. 10 "Second Entries" (Trends), the trader's-equation part (Trading Ranges), the signal-bar
  criteria.
- Any probability figure (not used).
