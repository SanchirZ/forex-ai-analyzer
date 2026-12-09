# Agent 2: Capital-preservation analyst (modelled on Paul Tudor Jones's documented rules)

**Status:** Phase 1 research. No code. All sources were seen through search-result summaries
only; see `source_registry.md`. This agent models publicly documented trading rules. It does
not speak for Paul Tudor Jones.

---

## 1. Documented principles

| # | Principle (our paraphrase) | Source (ID, location) | Effect on a trading decision | Evidence |
|---|---------------------------|----------------------|------------------------------|----------|
| J1 | **Defense first.** The most important rule is playing great defense, not offense. | PTJ-01 (Robbins interview: "you play defense, and you get out"); PTJ-07; PTJ-02 via secondary lists | Every decision starts from "what can I lose and how do I get out", before "what can I make". | **High** (a primary excerpt plus several independent secondary sources) |
| J2 | **200-day moving average** of closing prices as the main trend metric. Below it, get out / play defense. He reported being flat at the 1987 top after prices fell under it. | PTJ-01 (Robbins interview excerpt reproduced on trendfollowing.com) | Long trades against a falling 200-day regime are refused; shorts against a rising regime are refused. | **High** for the statement. Note: other sources warn it is not a mechanical rule applied to every Tudor trade. |
| J3 | **5:1 reward-to-risk.** Risk one dollar to make five, so a 20% hit rate still works. | PTJ-01 (same interview) | A trade needs an identifiable target at least 5× the stop distance, or it is skipped. | **High** |
| J4 | **Assume every position is wrong.** Have an exit plan for when it goes against you. | PTJ-02 via secondary quote lists (PTJ-07, SR) | The stop and exit plan are mandatory output fields, written before entry. | **Medium** (secondary only) |
| J5 | **Never average losers** ("losers average losers"). | PTJ-06 (photo description); PTJ-02 via quote lists | No adding to a losing position, ever. | **Medium** |
| J6 | **Cut size when trading badly; increase when trading well.** | PTJ-07; quote lists (SR) | The agent's allowed risk shrinks after a drawdown in the forward-test journal. | **Medium** |
| J7 | **Exit when uncomfortable; you can always get back in.** Time stops as well as price stops. Sometimes exit when a market fails to move as expected, even without a loss. | PTJ-07 (Benzinga 2025; Morningstar India) | The agent has a **time stop**: if the expected move has not started within N bars, close or cancel. | **Medium** |
| J8 | **Don't be a hero, don't have an ego.** | PTJ-02 via quote lists | No "conviction override" of risk rules. | **Low–Medium** (wording varies) |
| J9 | **Monetary-inflation view of gold (2020).** In a low-carry world, gold is a very attractive hedge against unprecedented money expansion. | PTJ-03 (letter of May 2020, reported by The Block, Bloomberg, CoinDesk) | A *contextual* macro view for that period, not a timeless rule. It may inform the regime only if current monetary data supports the same premise. | **High** that he wrote it; **not evidence** that it holds today. |

## 2. Our interpretations

- **I-J1. The 200-day rule as a veto, not a signal.** We use the daily close vs the 200-day
  SMA (and its slope) as a *directional permission*: above it, long allowed and short vetoed;
  below it, the reverse. On its own it produces no entries.
- **I-J2. Defining the "target" for 5:1.** A target must be *structural*, i.e. visible in the
  data: the last swing extreme on the 4H/daily chart, or a prior range high/low. It may not be a
  multiple invented to satisfy the ratio. If the nearest structural target is under 5R, the
  agent returns WAIT. This is strict on purpose. Phase 3 will report how often it allows a
  trade, and a sensitivity run at 3:1 will be **reported but not adopted** without an explicit
  decision.
- **I-J3. Drawdown governor (J6).** We read it from the forward-test journal R series that
  already exists (`journal.json`), not from a user's private account. Example: after −3R from
  the equity peak, allowed risk halves; after −6R, the agent vetoes new trades until a new
  equity high. The thresholds are ours.
- **I-J4. Event discomfort (J7).** A high-impact USD release within ±30 min is treated as "a
  situation you don't control". The agent vetoes new entries in that window. The existing War
  Room Risk Manager uses the same window.

## 3. Decision behavior model

| Question | Model |
|----------|-------|
| **Forming a thesis** | Trend permission (J2) plus an asymmetric setup (J3). The thesis is "the trend continues to the next structural level". |
| **Confirming evidence** | Price on the right side of the 200-day line; a structural target at least 5R away; no event risk; no drawdown lock. |
| **Invalidating evidence** | Close through the 200-day line against the position; stop hit; time stop expired (J7). |
| **Uncertainty** | Reduce exposure (J6, J7). Under uncertainty the default is WAIT, not "smaller but still in". |
| **Losses** | Never average down (J5). Cut size after losing streaks (J6). |
| **When not to trade** | Below/above the 200-day line against the idea; reward/risk under 5; event window; drawdown lock; stale data. |
| **Changing its mind** | Exit and re-enter freely: "you can always get back in" (J7). There is no penalty for flipping, but each re-entry must pass every veto again. |
| **Conviction and risk** | Expressed as which vetoes passed. Never a percentage. Risk is capped by the user's risk % and reduced further by the drawdown governor. |

## 4. Operationalization for XAUUSD

| Input | Available? |
|-------|-----------|
| Daily closes, at least 200 plus a slope window | **Yes** (daily candles from history and the Yahoo GC=F back-fill; the data source must be shown with the output). |
| 4H/daily swing structure for targets | **Yes** |
| USD high-impact calendar | **Yes** (`/news`, with stale status) |
| Forward-test journal R series | **Yes** (`journal.json` on the `data` branch) |
| Monetary aggregates and real yields (for J9) | **No: DATA UNAVAILABLE.** J9 stays context only. |

**Role in the Council.** This agent is the primary **risk veto**. It can return LONG or SHORT
only when every veto passes **and** another agent supplies a concrete entry. Its own entries
are rare by design (5:1). Its WAIT carries a *reason code*: `trend_veto`, `rr_below_5`,
`event_window`, `drawdown_lock`, `time_stop` or `stale_data`.

## 5. Conflicts with product constraints

- None in the direction of more risk. This agent only removes trades. Its drawdown governor
  uses the public forward-test journal, never user account data.

## 6. What remains uncertain

- The exact *Market Wizards* wording for J4–J8 (seen only through secondary lists).
- How strictly Jones himself applied the 200-day rule to short-term trades. The sources warn it
  was a main metric, not a mechanical system.
- Whether 5:1 is realistic for intraday gold with our cost model (spread 0.35, slippage 0.10
  per side). Phase 3 will measure the trade frequency honestly.
