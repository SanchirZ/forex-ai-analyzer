---
name: forex-strategy-research
description: Research and evaluate XAUUSD (gold) trading strategies for the Forex AI Analyzer on real historical data only, with explicit costs, at least 100 signals per strategy, metrics marked N/A when unavailable, and a written evidence report. Use when asked to research, backtest, compare or recommend gold strategies (EMA20/EMA50 + RSI + MACD, EMA9/EMA21 + EMA200, VWAP Pullback, London Breakout, Breakout + Retest), or before any proposal to change production signals.
---

# Forex strategy research: XAUUSD

The output of this skill is **research and a report**. Production signals are never changed by it.

## 0. Non-negotiable rules

1. **Real data only.** Never fabricate, interpolate, "estimate" or recall from memory any price, candle, trade, fill, spread or metric. If something cannot be computed from data you actually loaded, write **N/A** and say why.
2. **Name the data source on every number.** XM data and every other source or proxy are labelled separately (section 2). A result from proxy data is never described as an "XM result".
3. **No production changes.** Do not edit `engine.py`, `main.py`, `history.py`, `index.html`, `ea/`, `council/`, the database, secrets, environment variables, workflows or Render settings. New research code goes only in new files under `research/`. Never add a strategy to `MARKET_SOURCES`, `EDGE` or `LIVE_FAST`.
4. **No untested strategy in production.** A strategy can only be *recommended for a forward shadow test*, and only when it meets the gates in section 6. Adding it to production is a separate, owner-approved change outside this skill.
5. **No profit claims without evidence.** Never say a strategy "works", "is profitable" or has a win probability unless the metric was computed here, after costs, on enough out-of-sample signals. Past results are counts over past trades, not forecasts.
6. **No merge, deploy or commit** unless the user explicitly asks for it in this session.
7. **Report outcomes faithfully.** Negative, flat or inconclusive results are reported as such, and so are failed or skipped steps.

## 1. Inspect the repository first (always, before any recommendation)

Read the current code rather than relying on this file. Things change. At minimum:

| What | Where (verify it still exists) |
|---|---|
| Live signal engines, costs, exits | `engine.py`: module docstring, `MARKET_SOURCES`, `EDGE`, `LIVE_FAST`, `COST`, `TP1_R`, `TP2_R`, `PART`, `manage_trade`, `outcome_r`, `trend_signals`, `pb_signals`, `lit_signals`, `london_signals`, `all_signals` |
| `/analyze` direction rule (EMA20/50, MACD, RSI) | `main.py` (search `macd_line`, `ema(`) |
| MT5 Expert Advisor (EMA20/50 + MACD + RSI) | `ea/ForexAIAnalyzerEA.mq5` |
| Market hours (weekend, gold's daily 17:00–18:00 New York break) | `main.market_closed`, `history.py` |
| History sources and their limits | `history.py` and `research/fetch_long.py` docstrings |
| Existing backtests, cost model, IS/OOS split | `research/backtest_costs.py`, `research/backtest_filters.py`, `research/backtest_lit.py`, `research/all_signals_check.py` |
| Metric helpers (after costs, bootstrap) | `council/metrics.py` (`summary`, `bootstrap_diff`), `council/config.py` (`ROUND_TRIP_COST`) |
| Earlier research and data audits | `research/*.md`, especially `research/orderflow_volume_profile.md` and `research/xauusd_transferability.md` |
| Long history files | branch `bt-data`: `xau_5m/15m/1h/4h.json.gz`, rows `[t, o, h, l, c, v]` (UTC seconds) |

Record in the report:
- which of the five strategies already exist in code;
- whether each is live, disabled or absent;
- the exact function or file;
- any earlier verdict the code or docs state, for example "London: no lasting edge". Earlier verdicts are claims to re-check, not evidence.

As of the skill's writing:
- EMA20/50 + RSI + MACD is `trend` in `engine.py`, the `/analyze` rule and the EA.
- London Breakout is `london_signals` and is disabled.
- EMA9/21 + EMA200, VWAP Pullback and Breakout + Retest are **not implemented**. Re-verify all of this.

## 2. Data: sources and labels

Every dataset used gets a row in the report's data table, with these columns:
- source label;
- instrument;
- venue;
- timeframe;
- from / to (UTC);
- bars;
- gaps found;
- volume meaning;
- how it was obtained.

Use exactly one of these labels:

| Label | What it is | Allowed use |
|---|---|---|
| `XM` | XM's own XAUUSD quotes, from the user's XM MT5 terminal: exported history, or a Strategy Tester run on "real ticks". Record the exact XM symbol name, account type, server and time zone shown in the terminal. | Primary evidence for "how it would have traded at XM". |
| `PROXY-COMEX` | COMEX gold futures (xaus.com) shifted to spot, as in `history.py` | Proxy. Price path is close to spot. Not XM's quotes, spreads or fills. |
| `PROXY-PAXG` | PAXG token (Coinbase / Binance) scaled to spot. The `bt-data` XAU history is mostly this. | Proxy. 24/7 venue with weekend and break candles removed. Real 5m holes exist. Volume is token volume. |
| `PROXY-YAHOO-GC` | Yahoo GC=F daily | Daily context only. |
| `OTHER:<name>` | Any other source the user provides | Proxy unless it is XM. |

Rules:
- **No XM data in the repository.** The repository contains no XM price history. `main.py` itself states the site price "is not the exact XM execution quote". If the user wants XM-based results, ask them to export XAUUSD history or a Strategy Tester report from XM MT5 and give you the file. Never substitute proxy data silently.
- **Check every dataset before testing:**
  - timestamps sorted and unique;
  - no future bars (`t + bar seconds <= now`);
  - gaps counted, with weekend and the gold daily break excluded via `main.market_closed`;
  - zero-volume share;
  - volume scale breaks between venues (see `research/orderflow_volume_profile.md`: PAXG→COMEX breaks of 100x+ exist in `bt-data`).
- **Mixed sources in one series** (for example COMEX then PAXG) are reported as such, and each result says which part of the series it used.
- **Volume:**
  - proxy volume is venue-specific (PAXG token or COMEX futures);
  - XM MT5 volume is **tick volume**, not traded volume.
  - Any volume-based indicator (VWAP) must say which one it used.

## 3. Backtest assumptions (state them all in the report)

- **Bars:** only closed bars. A signal is decided at a bar's close and never repaints.
- **Entry:** the **next bar's open** after the signal bar. Never the signal bar's close, unless the rule explicitly allows it and that choice is reported.
- **Exits:** stop loss and take profit are checked bar by bar on highs and lows.
  - If one bar touches both SL and TP, assume **SL first**.
  - Gaps across a closed market fill at the next open (a stop can fill worse than its level).
- **Trade management:**
  - by default, the repository's own rule: `TP1_R`, with `PART` closed and the stop moved to entry, then `TP2_R`;
  - any other exit is a separate, labelled variant;
  - one position per strategy at a time, unless the rule says otherwise.
- **Market hours:** no entries while `main.market_closed("xau", t)` is true. That covers the weekend and the 17:00–18:00 New York daily break, DST-correct.
- **Costs, in USD per ounce per round trip, applied to every trade:**
  - the repository's baseline is spread 0.35 + slippage 0.10 per side + commission 0.07 = **0.62** (`research/backtest_costs.py`, `council/config.py`);
  - with XM data, use XM's actual spread from the data (MT5 history carries the spread), plus the commission of the user's XM account type if any. Ask the user; never guess. Keep slippage as an explicit assumption;
  - report every result **before costs and after costs**; net R = R − cost / |entry − stop|;
  - also run a **cost stress** at 1.5× and 2× cost.
- **Sample split:** for each strategy, in-sample = the first 60% of its signal period and out-of-sample (OOS) = the last 40%, as in `research/backtest_costs.py`.
  - Rules and parameters are fixed **before** the OOS part is looked at;
  - any tuning uses in-sample only, and each tuning run is reported.
- **Reproducibility:** fixed inputs, no randomness except a seeded bootstrap. Re-run once and confirm identical numbers.

## 4. The five strategies: write the rules down before testing

For a strategy that already exists in code, test **that code's rule** (import it; never copy and alter it silently). For a strategy that does not exist yet:
- write its rule in the report first, as **"proposed rule, not validated"**;
- implement it in a new `research/` script;
- do not tune it on OOS data.

Starting points, all to be confirmed with the owner:

| Strategy | Repo status | Rule to test |
|---|---|---|
| **EMA20/EMA50 + RSI + MACD** | `engine.trend_signals` (live for BTC; on gold check `MARKET_SOURCES`). Also the `/analyze` rule (direction only, no stop or target: evaluate it as a direction test only) and the EA. | Use `engine.trend_signals` as is, with its H1/H4/daily filters and exits. |
| **EMA9/EMA21 + EMA200** | Not implemented | Long: EMA9 crosses above EMA21 on a closed bar while the close is above EMA200 (short: mirror). Stop beyond the last swing (same swing rule as `trend`). Exits as section 3. |
| **VWAP Pullback** | Not implemented | Session VWAP anchored at 00:00 UTC (state the anchor). Trend from VWAP slope or price side. Entry on a pullback that touches VWAP and closes back in the trend direction. **Needs volume:** say whether it is PAXG/COMEX or XM tick volume, and mark the strategy N/A on data whose volume fails the zero-volume or scale-break checks. |
| **London Breakout** | `engine.london_signals` (disabled: "no lasting edge") | As in code: Asian range 00–07 UTC, breakout between 07 and 12 UTC. Test the code's rule. A variant (for example DST-adjusted London hours) is a separate, labelled test. |
| **Breakout + Retest** | Not implemented (lesson text only) | Level = prior day high/low, or a confirmed swing high/low. Closed-bar break beyond the level, then a retest of the level within a maximum of **10 candles after the break candle** (owner-approved research rule) and a rejection close back in the break direction. Entry next open, stop beyond the retest extreme. A retest at candle 11 or later is invalid. |

## 5. Metrics (compute only from trades; otherwise N/A)

For each strategy × timeframe × data source × part (IS / OOS / all):

| Metric | Definition | N/A when |
|---|---|---|
| Signals / trades | Count of closed trades | — |
| Win rate | Share of trades with net R > 0 | 0 trades |
| Profit factor | Sum of net wins / \|sum of net losses\| | No losing trade (write "N/A (no losses)"), or 0 trades |
| Total R | Sum of net R | 0 trades |
| Expectancy | Mean net R per trade | 0 trades |
| Max drawdown | Largest fall of cumulative net R from a peak, trades in time order (also in USD if a fixed risk per trade is stated) | 0 trades |
| False signal rate | Share of trades stopped out at the full stop before any target | 0 trades |
| Best trading hours | Net expectancy and n per entry hour (UTC, and XM server time when XM data is used) | Report every hour bucket with its n. A bucket with n < 30 is marked "low sample" and never called "best". |
| OOS vs IS | The same metrics on each part | Either part has 0 trades |
| Significance | Bootstrap 95% interval of expectancy (and of the difference vs a baseline), seeded | Fewer than 30 trades |

Reuse `council/metrics.py` where it fits; it already computes these after costs.

**The 100-signal rule.** A strategy with **fewer than 100 closed signals** on a dataset is reported with its counts and with **"INSUFFICIENT SAMPLE: no performance conclusion"**. This applies per strategy and per data source, and to the OOS part on its own when OOS is used for a decision. No ranking, recommendation or "best hours" claim is made for it.

## 6. Decision gates (what a recommendation may say)

A strategy may be recommended **for a forward shadow test only** if all of these hold on the same data source:
1. At least 100 OOS closed signals.
2. OOS expectancy after the baseline cost is above 0, and the bootstrap 95% lower bound is above 0.
3. OOS profit factor after costs is above 1.
4. It survives the 1.5× cost stress (expectancy still above 0).
5. Results are stable: the same sign in each half of the OOS period, and no single month makes most of the total R.
6. Max drawdown is stated and acceptable to the owner. You do not decide this; report the number.
7. If only proxy data was used: say that XM confirmation is still required.

Otherwise the verdict is one of:
- **"Not supported by evidence"**;
- **"Inconclusive (insufficient sample / data N/A)"**;
- **"Negative after costs"**.

Even a strategy that passes every gate goes into production only after a forward shadow or demo test (8–12 weeks, live data, recorded separately) **and** the owner's explicit written approval. That step is outside this skill.

## 7. Workflow

1. **Inspect** the repository (section 1). Write down the current status of all five strategies.
2. **Data:** locate or ask for data. Default proxy: the `bt-data` branch (fetch it by name: `git fetch origin bt-data`, then read the files with `git show origin/bt-data:<file>` or copy them to the scratchpad). Run the data checks and fill in the data table (section 2). If XM data is not available, say so at the top of the report.
3. **Rules:** write each strategy's exact rule and parameters, existing or proposed, before running anything.
4. **Implement:** research-only scripts in `research/` (for example `research/strategy_research_xau.py`). They import existing engine functions without changing them, take the data directory as an argument, write results JSON next to the report, and never touch the network or the database unless the user asked.
5. **Run:**
   - full history, then the IS/OOS split, before and after costs, plus the cost stress;
   - re-run once and confirm the results are identical;
   - run the repository's tests (`python -m pytest -q`) to confirm nothing outside `research/` changed.
6. **Report:** write `research/strategy_research_xau.md` (or the name the user gives) using the template below. Show the user the key table and the verdicts. Do not commit unless asked.

## 8. Report template

```
# XAUUSD strategy research: <date>
Status: research only. Production signals unchanged.

## Data
| Label | Instrument / venue | TF | From–To (UTC) | Bars | Gaps | Volume meaning | Obtained how |
XM data used: yes/no. If no: all results below are PROXY results.

## Assumptions
Entry, exits, same-bar rule, market hours, costs (spread / commission / slippage, each with its
source), cost stress, IS/OOS split, one position at a time.

## Strategies and rules
For each: repo status (live / disabled / absent, file:function), exact rule, parameters,
"existing code" or "proposed, not validated".

## Results (after costs; before costs in brackets)
| Strategy | TF | Source | Part | n | Win rate | PF | Total R | Expectancy | Max DD (R) | False signal | 95% CI |
N/A where not computable, with the reason. INSUFFICIENT SAMPLE where n < 100.

## Best trading hours
Per strategy: table of entry hour -> n, expectancy. Low-sample buckets marked.

## Cost stress
Expectancy at 1x / 1.5x / 2x cost.

## Verdicts
Per strategy: Recommend forward shadow test | Not supported by evidence | Inconclusive | Negative
after costs, with the gate(s) that decided it.

## Limitations
Proxy vs XM, data holes, volume meaning, venue changes, untested variants, anything skipped.

## Reproduce
Exact commands, data files, commit of the code used.
```

## 9. Before you finish

- [ ] Every number traces to a file and a command in "Reproduce".
- [ ] Every dataset has a source label; no proxy result is called XM.
- [ ] Every missing metric says N/A, with the reason.
- [ ] No strategy below 100 signals has a performance verdict.
- [ ] `git status`: only new files under `research/` (and the report). No production file changed.
- [ ] Nothing committed, merged or deployed unless the user asked.
