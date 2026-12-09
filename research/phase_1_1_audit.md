# Phase 1.1: independent research audit and rule verification

Scope: the nine Phase 1 documents (commit `8641369`), re-audited.

- Research only: no production code, no change to `engine.py`, `/analyze`, signal rules, auth,
  Premium, admin or MongoDB.
- The Trading Council is **not** implemented.
- One research measurement script was added: `research/council_phase11_measure.py`, output in
  `research/phase_1_1_measurements.json`. It computes frequencies, overlaps and correlations
  only, with **no profit/loss and no win rates**.

## 1. Findings

Severity:
- **High:** could change trading decisions or mislead users.
- **Medium:** overstated evidence or an internal contradiction.
- **Low:** wording or labelling.

| # | Finding | Where (Phase 1) | Type | Severity | Fix in Phase 1.1 |
|---|---------|----------------|------|----------|------------------|
| F1 | The 200-day line was made a **universal directional veto**. The source is one interview excerpt, and a secondary source warns it is not a mechanical rule. | `paul_tudor_jones.md` I-J1; architecture rules 2/5 | Overly rigid / unsupported | **High** | Reclassified as context plus a candidate filter; frequency measured (§2). |
| F2 | **Mandatory 5:1 for every trade**, from one interview statement. | `paul_tudor_jones.md` I-J2; architecture rule 7 ("strictest threshold") | Overly rigid / unsupported | **High** | Candidate asymmetry check at 2/3/5 R; frequency measured. |
| F3 | EURUSD used as a dollar proxy that could yield a "regime divergence" veto, and the matrix showed a Druckenmiller WAIT on "gold up while the dollar proxy rises". | `druckenmiller.md` I-D2; matrix §2; architecture role table | Unsupported proxy → false macro view | **High** | Macro inputs stay DATA UNAVAILABLE; proxy-only views have no decision weight; gold–EURUSD correlation measured as unstable (0.36 overall, −0.29…0.71 by quarter). |
| F4 | "Disjoint features = independent confirmation" (Council rule 6). | Architecture §4 rule 6, §5 | Unsupported assumption | **High** | Measured; the rule replaced: agreement is not counted as evidence until conditional out-of-sample tests show it adds information (§6). |
| F5 | Evidence levels contradicted the registry's own definition. "High" requires a primary source *and* two independent agreeing results, but several single-source rules were rated High: J2, J3, B2, B3, R1, R2, S2. | All trader files | Contradiction | Medium | Downgraded to Medium. |
| F6 | The Holy Grail was described as "close to" the existing engine logic. | `linda_raschke.md` overlap warning | Unsupported claim | Medium | Measured: 22.8% of HG-style triggers coincide with a same-direction engine signal within 4h; 7.4% of engine signals have an HG trigger nearby. Text corrected. |
| F7 | Soros's "changes its mind only after a confirmed failed test" was presented as a decision behavior. | `soros.md` §3 | Interpretation presented as documented | Medium | Relabelled as interpretation. |
| F8 | ATR thresholds and stage labels for Soros could be read as his rules. | `soros.md` I-S2 | Labelling | Medium | Explicit **PROPOSED PARAMETER** table (part C). |
| F9 | Druckenmiller "6–24 months" horizon wording; "18–24 months" is widely quoted but **not found** in any summary we saw. | `druckenmiller.md` §3 | Unsupported | Low | Removed; the matrix says "not verified". |
| F10 | The event window was attributed to Jones's rules. The source is a secondary paraphrase ("situations you don't control"). | `paul_tudor_jones.md` I-J4 | Overattribution | Low | Labelled as a policy choice; noted it cannot be backtested (no historical calendar). |
| F11 | Access codes SR/SR-t/BIB did not match the required status vocabulary. | `source_registry.md` | Labelling | Low | Every source now carries one of FULL TEXT READ / PARTIAL TEXT READ / SEARCH SUMMARY ONLY / TITLE ONLY / NOT ACCESSED. FULL and PARTIAL: **none**. |
| F12 | Several setups were published for **daily** bars but were planned for intraday gold without saying so up front. | Raschke, Brooks, Soros, Jones files | Transferability not addressed | Medium | `xauusd_transferability.md`; outputs labelled "(adapted)". |
| F13 | Brooks 5m signal-bar stops were planned without checking cost. | `al_brooks.md` §4 | Transferability | Medium | Measured: median 5m signal-bar stop $3.00; round-trip cost $0.62 = **20.7%** of it; cost ≥ 20% of the stop on 51.7% of 5m bars (15m: 12.3%, 28.6%). Cost filter I-B5 proposed. |
| F14 | Win-rate figures circulated in sources (80-20 "80–90%", Brooks "80%/60%/70%"). | Brooks/Raschke files | Unverified numbers | Medium | Explicitly excluded from every rule. |
| F15 | The Street Smarts year was given as 1995 or 1996. | Registry | Contradiction | Low | The TOC result says 1996; to be confirmed in a lawful copy. |

## 2. Paul Tudor Jones: critical review

**A. Documented capital-preservation philosophy:** defense first; assume positions are wrong;
never average losers; trade smaller when doing badly; exit when uncomfortable; time stops.
The evidence is Medium–High, and the wording is consistent across independent secondary
sources plus one primary excerpt.

**B. Documented historical statements:**
- The 200-day line as his "metric for everything", and being flat at the 1987 top.
- The 5:1 ratio, with the note that a 20% hit rate still works.
- Both come from **one** interview (Robbins, 2014), seen only as a reproduced excerpt. The
  context (horizon, instrument, how strictly) is **not** known to us.
- One secondary source explicitly cautions that the 200-day line was not a mechanical rule
  applied to every Tudor trade.
- **Neither statement is documented as a universal mechanical rule.**

**C. Our XAUUSD adaptations: measured frequency effect** on the site's live XAU intraday
signals (`engine.all_signals`: pb 5m, pb 15m, lit 1h; 3,635 signals with a 200-day value; mixed
coverage May 2021 → Nov 2026):

| Candidate filter | Kept | Per week (avg) |
|------------------|------|----------------|
| None (base) | 100% | 12.6 |
| Daily close on the trade's side of SMA200 | 88.4% (longs 95.7%, shorts 72.9%) | 11.2 |
| … plus SMA200 20-day slope agreeing | 73.1% | 9.2 |
| Structural target (confirmed 4H swing) ≥ 2R | 34.5% | 4.4 |
| … ≥ 3R | 25.9% | 3.3 |
| … ≥ 5R | 14.9% | 1.9 |
| SMA200 side **and** ≥ 5R | 13.8% | 1.7 |

Further facts from the same measurement:
- The median structural reward/risk is 1.45R.
- 17.4% of signals had no structural level ahead (price at a new extreme).
- Gold was above its 200-day SMA on 68.6% of days, so the 200-day filter's effect depends on
  the regime: it mostly removed shorts in a bull period.

**No profitability claim is made.** Whether removing these trades helps or hurts requires the
Phase 3 out-of-sample backtest.

## 3. Soros: verification

- **Documented theory:** reflexivity (cognitive vs participating function), participant's
  bias, inherent instability, boom-bust, fallibility.
- **Historical:** the 1992 sterling trade (Druckenmiller's idea; Soros pushed size), per
  secondary accounts. The "rich because I know when I'm wrong" quote has no primary citation.
- **Ours:** the stage names, the 1.5–2 ATR test threshold, persistence and acceleration
  measures, and "counter-trend only after a failed test". Every one is labelled **PROPOSED
  PARAMETER / interpretation** in `soros.md` part C.

## 4. Druckenmiller: verification

- Documented: liquidity and the central bank over earnings (1988, 2015); never invest in the
  present; preservation plus home runs; concentration (secondary); cross-market reading
  (second-hand).
- No gold-specific rules were found. The regime model is ours.
- **Binding rule:** DXY/broad dollar, real yields, Fed policy and balance sheet, and CFTC COT
  are **DATA UNAVAILABLE**. EURUSD is not a substitute. The agent returns WAIT/UNAVAILABLE, and
  a proxy view has no confirmation or veto power.

## 5. Brooks and Raschke: verification summary

| Item | Primary evidence (status, location) | Verified enough to operate? |
|------|------------------------------------|-----------------------------|
| Brooks trader's equation | MoneyShow transcript (SEARCH SUMMARY ONLY, no timestamp); a book part title (TITLE ONLY) | Concept yes. "Strong setup" (1× R:R) **disabled**. |
| Brooks second entries | Chapter title "Second Entries", Ch. 10, p. 177, *Trading Price Action: Trends* (TITLE ONLY, via a third-party upload) | **No**: rules are not read; H2/L2 counting is ours. |
| Raschke 3-10 oscillator | *Active Trader*, Mar 2004 (SEARCH SUMMARY ONLY; third-party copy) | Definition yes (3/10/16); usage rules not verified. |
| Holy Grail | *Street Smarts* p. 58 per TOC (TITLE ONLY); rules secondary | Medium: rules consistent across secondary sources; exits unverified. |
| Turtle Soup | *Street Smarts* p. 12 per TOC (TITLE ONLY); rules secondary | Medium. |
| 80-20 | *Street Smarts* p. 31 per TOC (TITLE ONLY); entry wording conflicts | **No.** |
| The Anti | *Street Smarts* p. 48 per TOC (TITLE ONLY); %D 10 vs 12 conflict | **No.** |

No page number has been confirmed against the text. No interview timestamp is available.

## 6. Independence and Council audit

Measured on 103,184 closed 15m bars with simple price-only proxies (stand-ins, not the agents):

- **Shared raw data:** all five agents use the same gold OHLC series. The Druckenmiller agent
  would be the only one with different raw data, and that data is unavailable.
- **Shared features:**
  - EMA20 (Brooks context, Raschke Holy Grail, the engine, `/analyze`);
  - ADX (Raschke, the engine);
  - daily trend (Soros, Jones).
- **Pairwise decision correlation** (from `phase_1_1_measurements.json`):

  | Pair | Correlation | Same side when both have one |
  |------|-------------|------------------------------|
  | Brooks proxy ~ `/analyze` | 0.65 | 100% |
  | Soros ~ Jones | 0.54 | 84% |
  | Brooks ~ Raschke | 0.23 | 64% |
  | Daily ~ intraday proxies | ≈ 0 | — |

- **Overlapping setups:** Holy Grail vs engine pullbacks overlap partially (22.8% / 7.4%
  within 4h).
- **Do two confirmations carry distinct information?** Not established.
  - High-correlation pairs carry the same information.
  - Near-zero correlation between daily and intraday proxies reflects *different horizons*,
    not independent evidence about the same trade.
  - The only valid test is conditional: does the outcome distribution of setup-agent trades
    differ when another agent agrees, out-of-sample? This requires Phase 3.
- **Council change:** rule 6 no longer counts agreement as confirmation (see
  `trading_council_architecture.md`).

## 7. Missing primary sources: request for lawful copies or permitted access

To verify the operational rules, we need any of: purchased or library copies, publisher
previews, or network access for the hosts listed in `source_registry.md`.

1. Connors & Raschke, *Street Smarts* (1996): pp. 12 (Turtle Soup), 31 (80-20's), 48 (The
   "Anti"), 58 (The Holy Grail), plus the trade-management chapter.
2. Brooks, *Trading Price Action: Trends* (2012), Ch. 10 "Second Entries" (p. 177 per TOC) and
   the signal-bar chapter; *Trading Price Action: Trading Ranges* (2012), the trader's-equation
   part.
3. Robbins, *Money: Master the Game* (2014), the Paul Tudor Jones interview pages.
4. The full transcripts:
   - Druckenmiller, Lost Tree Club (18 Jan 2015): the original PDF;
   - Soros, 1994 MIT speech;
   - Brooks, MoneyShow interview (with timestamps).
5. The *Active Trader* March 2004 article (Raschke), from the publisher's archive.
6. Optional: Schwager, *Market Wizards* (1989) and *The New Market Wizards* (1992) chapters on
   Jones, Druckenmiller and Raschke.

We will not use the unauthorized copies that surfaced in search results.

## 8. Measurement method and limitations

- **Data:** `bt-data` XAU candles (XAUS futures shifted to spot; PAXG where needed). This is
  not a broker spot feed. Daily candles are UTC days built from 1H. Only closed candles are
  used at each decision time.
- **Base trade set:** the site's live XAU signals (`engine.all_signals`), so the frequencies
  describe what the filters would do to *this site's* intraday trades. They say nothing about
  other strategies.
- **Proxies:** deliberately simple. Agent implementations could correlate differently. Phase 3
  repeats this on the real agents.
- **Structural targets:** pivots confirmed with 3 bars on each side, within the last 120 4H
  bars.
- **Event window:** not measurable (no historical calendar).
- **Reproduce:** `python research/council_phase11_measure.py <bt-data dir>
  research/phase_1_1_measurements.json` (about 15 s).

## 9. Not done (by instruction)

No Council implementation. No change to production code, signal rules, auth, Premium, admin
or database. No backtest of profitability. No merge, no deploy. **Phase 2 waits for explicit
owner approval.**
