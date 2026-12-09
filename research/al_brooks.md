# Agent 4: Price-action analyst (modelled on Al Brooks's published method)

**Status:** Phase 1 research. No code. All sources were seen through search-result summaries
only (Brooks's own site and publisher pages were blocked); see `source_registry.md`. This agent
implements published price-action concepts. It does not speak for Al Brooks.

---

## 1. Documented principles

| # | Principle (our paraphrase) | Source (ID, location) | Effect on a trading decision | Evidence |
|---|---------------------------|----------------------|------------------------------|----------|
| B1 | **Trader's equation.** A trade is worth taking only if probability × reward exceeds (1 − probability) × risk. | BRO-01 (MoneyShow interview transcript); BRO-04 (a book part titled "The Trader's Equation / Directional Probability") | Every proposed trade must state its reward and risk, and pass a reward/risk threshold. | **High** (primary interview; the book structure is consistent) |
| B2 | **Default 50% heuristic.** When a setup "might work, might not", assume 50%; then the reward should be about twice the risk. Stronger setups can justify a reward around the size of the risk. | BRO-01, same transcript | Without calibrated probabilities, the agent uses Brooks's own heuristic thresholds: R:R ≥ 2 for ordinary setups; ≥ 1 only for "strong" setups that meet the strength criteria in B6. | **High** |
| B3 | **Stops beyond the signal bar** (or the most recent swing). Example: risk = one tick beyond the bar's far side. | BRO-01 (signal-bar example); summaries (SR) | The stop is structural; the agent never widens it after entry. | **High** for the signal-bar example; **Medium** for the swing variant |
| B4 | **Need two reasons to take a trade.** | BRO-04 (chapter title); BRO-08 (Wikipedia) | Entry needs at least two independent supporting features, e.g. trend direction + second entry, or a range extreme + failed breakout. | **Medium** (chapter title only; text not seen) |
| B5 | **Always-in direction.** At any moment, ask which side you would choose if you had to be in the market. | BRO-07 (quote site); interview summaries (SR) | The agent reports an always-in direction (long / short / unclear) as its regime. | **Low–Medium** (community sources; the concept is widely used in the course forum) |
| B6 | **Trend vs trading range vs breakout mode.** Most breakout attempts from trading ranges fail (often stated as about 80%); any trading range is in "breakout mode" with neutral directional probability. | BRO-05 (course forum threads quoting course material); BRO-06 (flashcards) | In a range, fade the extremes **after** a failed breakout; don't buy the first breakout. In a trend, trade with the trend. | **Medium** for the concept; **Low** for the exact percentages (forum users found conflicting 80% / 50% / 60% figures) |
| B7 | **Second entries** (H2 in bull pullbacks, L2 in bear pullbacks) are more reliable than first entries. Be suspicious if the second entry gives a *better* price than the first (possible trap). | Study notes (SR); TradingView indicator descriptions (C) | Prefer the second pullback entry in a trend; reject second entries that undercut the first. | **Medium** (consistent across community sources; primary text not seen) |
| B8 | **Measured moves** after a strong breakout. | BRO-05; BRO-06 | Gives a structural target (breakout height projected). The probabilities quoted (60–70%) are unverified and are **not used**. | **Medium** (concept); **Low** (numbers) |
| B9 | **No fixed rules; many styles.** | BRO-05 (forum) | Our encoding is *one* interpretation, and it is documented as such. | **Medium** |

## 2. Our interpretations

- **I-B1. Bar classification** on closed 5m candles (15m for context):
  - *trend bar* = body ≥ 50% of range;
  - *doji* = body ≤ 25%;
  - *signal-bar quality* = close near the extreme in the trade direction with little tail
    against it.
  The thresholds are ours.
- **I-B2. Market state:**
  - *Tight trading range / barbwire* = heavy bar overlap (e.g. median overlap ≥ 70%) and
    several dojis around a flat EMA20: **no trade**.
  - *Trend* = consecutive closes on one side of EMA20 with trend bars.
  - *Trading range* otherwise.
- **I-B3. H2/L2 counting:** count pullback legs in a trend (a bar whose high exceeds the prior
  bar's high is an H; the second such attempt after a pullback is H2).
- **I-B4. Probability is never printed.** B2's 50% is used only to pick the R:R threshold. The
  agent outputs "setup class: ordinary/strong", not a probability.

## 3. Decision behavior model

| Question | Model |
|----------|-------|
| **Forming a thesis** | Read context (B6: trend or range), then the always-in direction (B5), then the setup (B7), then check the trader's equation (B1, B2). |
| **Confirming evidence** | Two reasons (B4); a good signal bar; a target giving at least the required R:R from structure (a prior extreme or a measured move, B8). |
| **Invalidating evidence** | The stop beyond the signal bar is hit; the opposite always-in flip (strong trend bars against the position). |
| **Uncertainty** | In breakout mode (a range), directional probability is treated as neutral, so only extreme fades with a failed breakout qualify. |
| **Losses** | Stops are accepted as part of the equation. No widening. |
| **When not to trade** | Tight trading range / barbwire; no second reason; R:R below the threshold; stale candles. |
| **Changing its mind** | Bar by bar: an always-in flip can reverse the view within a session. Fastest-changing agent apart from Raschke. |
| **Conviction and risk** | A setup class (ordinary/strong) and the count of supporting reasons. Risk = the structural stop distance, sized by the user's risk %. |

## 4. Operationalization for XAUUSD

| Input | Available? |
|-------|-----------|
| 5m and 15m OHLC, closed candles | **Yes** (with freshness checks; 5m can be stale, and then the agent reports STALE and WAIT). |
| EMA20 | **Yes** (`engine.ema`). |
| Tick size and spread | Spread model exists (`engine.COST['xau']` = 0.35). "One tick" for XAU is interpreted as 0.01; the stop buffer must at least cover the spread. |

**Distinctness from the existing engine:** the current engine uses EMA/ADX trend pullbacks. This
agent uses no ADX, MACD or RSI, only bars, EMA20 context and structure. Its decisions therefore
come from different features. They will still be **correlated** with the engine in trending
markets; Phase 3 measures that correlation.

## 5. Conflicts with product constraints

- None in the direction of more risk. Brooks's scalping management (many small targets) is not
  reproduced. We keep one stop and a structural target, consistent with the planner UI.

## 6. What remains uncertain

- Exact definitions from the books (not accessed): signal-bar criteria, H2/L2 counting edge cases.
- The probability figures circulating in community sources (80/60/70%) are unverified and
  are **not** used.
- Whether a 5m bar-counting method survives our cost model on gold (spread vs a small stop).
  Phase 3 must report how much of the risk the spread consumes, as the War Room Risk Manager
  already does.
