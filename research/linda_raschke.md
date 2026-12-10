# Agent 5: Momentum-setup analyst (modelled on Linda Bradford Raschke's published setups)

**Status:** Phase 1, revised in Phase 1.1. No code. Her site was blocked; *Street Smarts* and
*Trading Sardines* were **not accessed**. Access status per source is in `source_registry.md`.
It does not speak for Linda Raschke.

> **Phase 1.1 corrections.**
> - Each setup is now split into primary vs secondary parts, with page numbers from the
>   *Street Smarts* table of contents (TITLE ONLY, to be confirmed in a lawful copy).
> - R1 and R2 are downgraded to Medium (one interview, seen through a third-party copy).
> - The Anti's parameters are flagged as conflicting.
> - The Phase 1 claim that the Holy Grail is "close to" the existing engine is corrected by
>   measurement: only 22.8% of Holy-Grail-style 15m triggers had a same-direction engine signal
>   within 4 hours, and only 7.4% of engine signals had a Holy-Grail trigger nearby.
> - Every setup was published for **daily bars**. Their use on intraday gold is untested
>   adaptation.

---

## 1. Verification table

| # | Setup / principle | Primary-source evidence (status, location) | Secondary-only parts | Evidence | Verified enough to operate? |
|---|------------------|-------------------------------------------|---------------------|----------|-----------------------------|
| R1 | **3-10 oscillator:** SMA(3) − SMA(10), signal line SMA(16) of it; she has used it since 1981 | RAS-02, *Active Trader*, March 2004 (M. Etzkorn) · SEARCH SUMMARY ONLY (third-party copy; no page number) | Community implementations (RAS-11) agree on 3/10/16 | **Medium** | Yes for the definition (consistent across sources). Usage rules (divergences, which signals) are **not verified**. |
| R2 | Consistency: smaller trades with high probabilities | RAS-02 · SEARCH SUMMARY ONLY | — | **Medium** | As a style principle. |
| R3 | ADX alongside momentum (soybean example: ADX jump plus a new 3-10 signal) | RAS-02 · SEARCH SUMMARY ONLY | — | **Medium** (one example) | Context only. |
| R4 | **Holy Grail:** ADX(14) > 30 and rising; pullback to EMA(20); buy stop above the prior bar's high (mirror for shorts) | RAS-01 *Street Smarts*, "The Holy Grail", **p. 58 per TOC** (RAS-12) · TITLE ONLY | All rule details come from secondary sources (RAS-08, therighttrader) · SEARCH SUMMARY ONLY | **Medium** | Rules are consistent across secondary sources. Exits and exact conditions must be read on p. 58. |
| R5 | **Turtle Soup:** new 20-period low, prior 20-period low at least 4 bars old; buy when price trades back above the prior low; stop beyond the signal bar's extreme ("Plus One" variant: the next session) | RAS-01, "Turtle Soup", **p. 12 per TOC** · TITLE ONLY | Rules from RAS-09 · SEARCH SUMMARY ONLY | **Medium** | Same caveat. |
| R6 | **80-20:** a setup bar opening in one 20% of its range and closing in the opposite 20%; the next session fades a poke past its extreme; Taylor's technique cited as a basis | RAS-01, "80-20's", **p. 31 per TOC** · TITLE ONLY | Entry wording differs between sources (RAS-13); 80–90% claims **conflict** with "no reliable published rate" | **Medium** (setup bar) / **Low** (entry rule) | **No.** The entry rule is not verified. |
| R7 | **The Anti:** a with-trend pullback; stochastic %K 7 / %D 10 (book) or %D 12 (later manual); a hook of the fast line as the timer; exit within 2–4 bars | RAS-01, The "Anti", **p. 48 per TOC** · TITLE ONLY | Parameters from forums (RAS-10, RAS-14) **conflict** | **Low** | **No.** |
| R8 | Adapting to changing environments; models of price behavior | RAS-04 (*Chat With Traders* ep. 048, 26 Nov 2015) · TITLE ONLY (show notes) | — | **Medium** (description) | Principle only. No timestamp available. |

**Win rates:** no win-rate claim from any source is used (several conflict or are unsourced).

## 2. Our interpretations (proposed parameters)

| ID | Interpretation | Proposed parameter | To test |
|----|---------------|-------------------|---------|
| I-R1 | Regime switch | momentum: ADX ≥ 30 and rising (R4); reversion: ADX < 20 and falling (**ours**) | Time share per regime on 15m/1H gold |
| I-R2 | Time stop | 6 closed 15m bars (**ours**; R7's 2–4 bars is forum-sourced) | Sensitivity 3–12 bars |
| I-R3 | Daily setups on intraday bars | label as "adapted", e.g. `TurtleSoup@1h (adapted)`; "20-day" → 20 bars | Whether the setups behave at all similarly intraday |
| I-R4 | Scratch rule | exit about breakeven if the entry bar closes against the trade (**ours**) | Effect on frequency and R distribution |
| I-R5 | Session definition for 80-20 on 24h gold | New York 17:00 roll (**ours**) | Alternative: UTC day |

## 3. Decision behavior model

| Question | Model | Basis |
|----------|-------|-------|
| **Forming a thesis** | Regime → has a codified setup triggered? | R8, R4–R5 |
| **Confirming evidence** | Setup rules; 3-10 momentum agrees | R1, R3 |
| **Invalidating evidence** | Setup stop; time stop; scratch | R4–R5 (secondary), I-R2, I-R4 |
| **Uncertainty** | ADX between the regime thresholds → WAIT | I-R1 |
| **When not to trade** | No verified setup; unclear regime | — |
| **Conviction and risk** | Setup name + confirmations. Fixed risk ≤ the user's risk %. | R2 |

## 4. Independence notes (measured, DATA-01)

- The 3-10 proxy vs the Brooks always-in proxy: correlation 0.23; same side 63.6% when both
  have a side.
- The 3-10 proxy vs `/analyze`: correlation 0.18.
- The 3-10 proxy vs the daily regime proxies: correlation ≈ 0.
- Holy-Grail-style triggers vs engine signals: a minority overlap (above). The engine uses ADX
  and EMA pullbacks too, so a co-occurring trigger is **shared-feature** evidence, not
  independent evidence.

## 5. Uncertain / missing

- *Street Smarts* pp. 12, 31, 48, 58 (lawful copy needed).
- Time-stamped interview passages for R2/R8.
- Whether any daily setup transfers to intraday gold.
