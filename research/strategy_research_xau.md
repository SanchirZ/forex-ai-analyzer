# XAUUSD strategy research: 2026-12-16 (first assessment, five strategies)

**Status:** research only. Production signals are unchanged. Nothing here is a forecast or a profit claim.

**Approved research rules (owner, 2026-12-16), applied throughout:**
1. XM data is unavailable, so proxy data is used and every result is labelled **PROXY**.
2. VWAP resets at **00:00 UTC** each day.
3. Breakout + Retest waits a **maximum of 10 candles** for the retest.

**XM data used: NO.** There is no XM price history anywhere in the repository or on the `bt-data` branch. **Every result below is a PROXY result** (mixed COMEX and PAXG history, see Data). None of it describes how a strategy would have traded at XM.

Code: `research/strategy_research_xau.py` (new). Results: `research/strategy_research_xau_results.json` (new). Skill: `.claude/skills/forex-strategy-research/SKILL.md` at commit 680d0e9. Production files are read-only imports: `engine.py` and `history.py`.

---

## 1. Repository status of the five strategies (verified in code, 2026-12-16)

| # | Strategy | In code? | Where | Live on gold? | Earlier claim in repo |
|---|---|---|---|---|---|
| 1 | EMA20/EMA50 + RSI + MACD | Yes | `engine.trend_signals`. The same idea, as a direction rule with no stop or target, is in `/analyze` (`main.py`) and `ea/ForexAIAnalyzerEA.mq5` | **No**. `MARKET_SOURCES["xau"]` has no `trend` entry (it lists 5m/15m `pb`, 1h `lit`, 5m/15m `fast`). `EDGE["trend"]` still lists xau. | Live for BTC 15m only. |
| 2 | EMA9/EMA21 + EMA200 | **No** | — (`ema(...,9)` exists only as the MACD signal line) | No | — |
| 3 | VWAP Pullback | **No** | — (Kraken rows carry a `vwap` field that is never used) | No | — |
| 4 | London Breakout | Yes | `engine.london_signals` | **No (disabled)**: `EDGE["london"] = ()` | NOTES: no lasting edge 2020–2026 |
| 5 | Breakout + Retest | **No** | — (lesson text in `index.html` only) | No | — |

Stale reference in the skill: it points to `council/metrics.py` and `council/config.py`. Those files exist only on the unmerged PR #9/#10 branches, and `council/` on main has no source files. The research script therefore computes its own metrics.

---

## 2. Data

| Label | Instrument / venue | TF | From–To (UTC) | Bars used | Volume meaning | Obtained how |
|---|---|---|---|---|---|---|
| PROXY-PAXG (Binance PAXG/USDT) → PROXY-PAXG (Coinbase PAXG-USD) → PROXY-COMEX (XAUS) | Gold spot proxy, scaled onto the XAUS price (`history.py`) | 5m | 2024-09-18 13:40 – 2026-11-30 13:25 | 150,085 | Token volume (PAXG), then futures volume (COMEX). Not comparable across venues. | `origin/bt-data` 0b79f0a ("Research data 2026-12-10"), `xau_5m.json.gz`, written by `research/fetch_long.py` |
| same | same | 15m | 2022-09-19 13:45 – 2026-11-30 13:30 | 103,284 | same | `xau_15m.json.gz` |
| same | same | 1h | 2020-08-28 12:00 – 2026-11-30 13:00 | 38,664 | same | `xau_1h.json.gz` |
| same | same | 4h (filter only) | 2020-08-28 12:00 – 2026-11-30 12:00 | 10,094 | same | `xau_4h.json.gz` |
| derived | UTC daily candles built from the 1h file (last day dropped) | 1d (filter and levels) | 2020-08-28 – 2026-11-29 | 1,956 | sum of 1h volume | in the script (`daily()`, as `research/backtest_costs.py`) |

**Venue segments** come from `history.py` and the measured volume breaks. The boundaries are inferred from the data, not from labels stored in the file. The file does not record a source per candle.
- Binance PAXG/USDT: from Aug 2020 to about 2025-05-04/08. The volume scale drops ×0.03 there. Coinbase PAXG-USD history starts 2025-05-08.
- Coinbase PAXG-USD: from 2025-05-08 to the XAUS start. On 1h/4h the XAUS start shows as a ×179 volume jump detected at 2026-08-25. An earlier measurement put the 1h break at 2026-08-28 17:00.
- XAUS (COMEX futures shifted to spot): the newest part. On 15m it starts only around 2026-11-24 06:30 (×839, measured earlier). The detector here misses it because it needs 10 days after the break and the data ends 2026-11-30.

**Data checks** (measured by the script):

| TF | Rows in file | Bars used | From (UTC) | To (UTC) | Sorted/unique | Future bars | Gaps while open (missing bars, share) | Longest gap | Bars inside closed market | Zero-volume share | Volume scale breaks (≥20x, 10-day medians) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 15m | 103285 | 103284 | 2022-09-19 13:45 | 2026-11-30 13:30 | True/True | 0 | 557 (931, 0.89%) | 130 bars at 2026-11-26 05:00 | 3479 | 0.08% | 2025-05-04 ×0.031 |
| 1h | 38669 | 38664 | 2020-08-28 12:00 | 2026-11-30 13:00 | True/True | 0 | 18 (108, 0.28%) | 36 bars at 2026-11-26 05:00 | 1258 | 0.17% | 2025-05-04 ×0.031; 2026-08-25 ×179.292 |
| 4h | 10094 | 10094 | 2020-08-28 12:00 | 2026-11-30 12:00 | True/True | 0 | 4 (19, 0.19%) | 7 bars at 2026-09-05 00:00 | 0 | 0.05% | 2025-05-04 ×0.036; 2026-08-25 ×179.292 |
| 5m | 150086 | 150085 | 2024-09-18 13:40 | 2026-11-30 13:25 | True/True | 0 | 8416 (13112, 8.03%) | 390 bars at 2026-11-26 05:00 | 5063 | 1.44% | 2025-05-04 ×0.031 |

Notes on the checks:
- **Gaps** count only missing candles at times when `main.market_closed("xau", t)` is false. The script uses the same rule via `history._closed` / `history._ny_offset` (weekend plus the 17:00–18:00 New York daily break). **5m is missing 8.0% of open-market candles (8,416 gaps)**. These are real PAXG 5m holes.
- **"Bars inside closed market"** are candles whose whole span falls inside the market_closed rule, still present in the file (mostly the daily NY break). They are kept, because the engine sees them live too. No entry is ever taken at a closed-market candle (next-open mode).
- No future candles; all files sorted and unique; no OHLC inconsistencies.

---

## 3. Assumptions

- **Closed candles only.** Each signal is decided at a candle's close. Indicators are computed with the engine's own `ema`, `rsi`, `atr`, `adx` and `build_htf`/`htf_dir_at` (higher-timeframe candles count only after they have closed).
- **Two execution modes**, both reported:
  - `native_close` (strategies 1 and 4 only): the engine's own function, unchanged. Entry at the **signal candle's close**, its own exits, and for trend `active=True`, so trades may overlap, exactly as the site shows them. This is the repo's convention, and it is listed for traceability.
  - `next_open` (all five, the skill's standard): entry at the **next candle's open**. It requires the next candle to be contiguous and the market open; otherwise the signal is skipped and counted. One position per strategy × TF at a time. A trade still open at the data's end is excluded and counted.
- **Exits (next_open, strategies 1, 2, 3, 5):** the repository rule.
  - TP1 = 0.75R closes 1/3 and moves the stop to entry. TP2 = 3R closes the rest.
  - The stop is checked first in each candle (if one candle touches both, the stop counts first).
  - A candle that opens beyond the stop fills at its open.
  - Targets fill at their level.
- **Exits (London):** the code's rule.
  - Stop = Asian-range midpoint.
  - Out at 2R (the TP2 level).
  - Otherwise a time exit at the open of the first candle at or after 16:00 UTC, or of the next day.
- **Minimum stop:** risk ≥ `MIN_RISK_COST` (10) × `engine.cost_at("xau", entry)` (0.01% of the price). This is the engine's own filter for trend. The proposed strategies use it too, and skipped signals are counted. London has none, as in the code.
- **Costs (USD per oz, round trip):** spread 0.35 (`engine.COST["xau"]`) + slippage 0.10 per side + commission 0.07 = **0.62**, as in `research/backtest_costs.py`.
  - These are **repo assumptions, not XM's measured spread or commission.**
  - Net R = gross R − 0.62 / |entry − stop|.
  - The cost is fixed in USD, so it shrinks in R as gold's price and the stop sizes grew (median stop about $5–8 in 2022–24 vs $17–45 in 2025–26; see the per-year table). That alone makes later years look better after costs.
  - Cost stress at 1.5× (0.93) and 2× (1.24).
- **IS/OOS split:** per strategy × TF × mode, the first 60% of that run's signal period is in-sample (IS) and the last 40% out-of-sample (OOS).
  - All rules and parameters were fixed before the first run. **No tuning was done**, so IS was not used to fit anything.
  - The split exists to see whether results hold across time.
- **Bootstrap:** 2,000 resamples of the net expectancy at 1× cost, only when n ≥ 30. Each run has its own seed, the string `20261216|<strategy>|<tf>|<mode>`, so one run's interval never depends on the other runs.
- **Reproducibility:** run twice; the results JSON was byte-identical (sha256 78e6ccd7…546141da).

---

## 4. Rules tested

**1. EMA20/EMA50 + RSI + MACD: existing code, `engine.trend_signals`.** Called exactly as `engine.all_signals` would call it:
- `trend_signals(p, tf, H1, True, H4=H4, chase=CHASE_ATR (1.25), cost=cost_at("xau", last close), D1=D1, min_adx=own_adx("xau", tf))`, with `min_adx` = 25 on 5m/15m and none on 1h.
- BUY when EMA20 > EMA50, MACD(12,26) > signal(9), and 50 < RSI(14) < 75. SELL is the mirror (25 < RSI < 50).
- Only the candle where the condition starts counts.
- Filters:
  - H1 direction, 5m/15m only;
  - H4 direction, 5m/15m/1h;
  - daily direction;
  - |close − EMA20| ≤ 1.25 ATR;
  - ADX;
  - minimum stop.
- `engine.structure_stop`: the extreme of the last 10 candles ∓ 0.25 ATR, clamped to 0.75–3.5 ATR.
- In `next_open` mode the same signal candles are used, with the stop recomputed from the next open by the same function.
- 1h is **not** a configuration the engine runs. It is included because 5m/15m give too few signals.

**2. EMA9/EMA21 + EMA200: PROPOSED, NOT VALIDATED.**
- Long when EMA9 crosses above EMA21 on a closed candle (EMA9[i] > EMA21[i] and EMA9[i−1] ≤ EMA21[i−1]) and the close is above EMA200. Short is the mirror.
- No higher-timeframe filter.
- Stop: `engine.structure_stop` from the entry price.
- Repository exits.

**3. VWAP Pullback: PROPOSED, NOT VALIDATED.**
- VWAP **resets at 00:00 UTC each day** (approved rule 2): Σ(typical price × candle volume) / Σ volume, from the first candle at or after 00:00 UTC. Code: `daily_vwap()`, `VWAP_ANCHOR_UTC_SEC = 0`; candle times are UTC epoch seconds.
- Verified on the data:
  - 5m, 15m and 1h: every VWAP reset falls on a UTC day change, and every UTC day change resets it (0 exceptions).
  - On every day's first candle with volume, VWAP equals that candle's typical price (5m 684/684, 15m 1315/1315, 1h 1956/1956).
  - Synthetic check: a 23:55 candle and a 00:00 candle give two separate VWAPs.
  - On days whose first available candle is later than 00:00 (data holes, start of data), VWAP starts from that candle.
- **The volume is PAXG token volume or COMEX futures volume (proxy), not XM tick volume.**
- Uptrend: VWAP above its value 12 candles earlier (same UTC day), and the previous 3 closes above VWAP.
- Signal: a candle whose low touches VWAP and closes above it. Short is the mirror.
- At least 12 candles into the UTC day, so the earliest 1h entry is 13:00 UTC and the earliest 15m entry is about 03:15.
- Volume gate: a day is used only if zero-volume candles are ≤ 20% and the day's volume is within 1/20–20× the median of the previous 20 days.
  - Days failing: 66/689 (5m), 95/1315 (15m), 153/1957 (1h).
  - Signals dropped: 137, 36 and 18.
- Stop: beyond the signal candle's extreme by 0.25 ATR, clamped to 0.75–3.5 ATR.
- Repository exits.

**4. London Breakout: existing code, `engine.london_signals` (disabled in production).**
- Asian range from candles that finish before 07:00 UTC.
- The first close beyond the range between 07:00 and 12:00 UTC is the signal.
- Stop = range midpoint.
- Out at 2R, or a time exit at 16:00 UTC or the day change.
- One per day.
- No DST adjustment and no other variant was tested.

**5. Breakout + Retest: PROPOSED, NOT VALIDATED.**
- Levels = the previous trading day's UTC high and low (daily candles built from 1h).
- Break = the first close beyond a level that UTC day.
- Retest = within a **maximum of 10 candles** after the break candle (approved rule 3; `RETEST_N = 10`), in the same UTC day, a candle that touches the level and closes back on the break side. That candle is the signal.
- Verified with synthetic candles: a retest 1, 9 or 10 candles after the break gives a signal; 11 candles after gives none.
- A close back through the level before the retest cancels it.
- One signal per level per day.
- Stop: beyond the retest candle's extreme by 0.25 ATR, clamped to 0.75–3.5 ATR.
- Repository exits.

---

## 5. Results (PROXY data, after 0.62 cost; gross expectancy in brackets)

⚠ = fewer than 100 trades: **INSUFFICIENT SAMPLE, no performance conclusion** for that row.

| Strategy | TF | Mode | Part | n | Win rate | PF | Total R | Expectancy (gross) | Max DD R | False signal | 95% CI exp |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_trend_ema20_50_rsi_macd | 15m | native_close | ALL | 329 | 60.2% | 1.01 | +2.0 | +0.006 (+0.074) | -38.8 | 39.8% | [-0.114, +0.130] |
| 1_trend_ema20_50_rsi_macd | 15m | native_close | IS | 236 | 55.5% | 0.69 | -35.2 | -0.149 (-0.069) | -38.8 | 44.5% | [-0.274, -0.015] |
| 1_trend_ema20_50_rsi_macd | 15m | native_close | OOS | 93 ⚠ | 72.0% | 2.37 | +37.2 | +0.400 (+0.438) | -6.2 | 28.0% | [+0.162, +0.638] |
| 1_trend_ema20_50_rsi_macd | 15m | next_open | ALL | 216 | 62.5% | 1.33 | +26.7 | +0.124 (+0.191) | -18.4 | 34.3% | [-0.025, +0.271] |
| 1_trend_ema20_50_rsi_macd | 15m | next_open | IS | 155 | 58.1% | 0.88 | -7.8 | -0.051 (+0.030) | -18.4 | 38.7% | [-0.213, +0.111] |
| 1_trend_ema20_50_rsi_macd | 15m | next_open | OOS | 61 ⚠ | 73.8% | 3.30 | +34.5 | +0.566 (+0.601) | -5.1 | 22.9% | [+0.245, +0.880] |
| 1_trend_ema20_50_rsi_macd | 1h | native_close | ALL | 606 | 63.2% | 1.31 | +71.1 | +0.117 (+0.160) | -27.4 | 36.8% | [+0.032, +0.207] |
| 1_trend_ema20_50_rsi_macd | 1h | native_close | IS | 384 | 63.3% | 1.06 | +8.6 | +0.022 (+0.072) | -27.4 | 36.7% | [-0.083, +0.126] |
| 1_trend_ema20_50_rsi_macd | 1h | native_close | OOS | 222 | 63.1% | 1.74 | +62.5 | +0.282 (+0.311) | -14.9 | 36.9% | [+0.124, +0.463] |
| 1_trend_ema20_50_rsi_macd | 1h | next_open | ALL | 262 | 60.7% | 1.33 | +34.5 | +0.132 (+0.168) | -9.0 | 37.8% | [-0.008, +0.272] |
| 1_trend_ema20_50_rsi_macd | 1h | next_open | IS | 143 | 60.1% | 1.05 | +3.0 | +0.021 (+0.065) | -9.0 | 37.8% | [-0.153, +0.204] |
| 1_trend_ema20_50_rsi_macd | 1h | next_open | OOS | 119 | 61.3% | 1.68 | +31.5 | +0.265 (+0.292) | -7.4 | 37.8% | [+0.038, +0.505] |
| 1_trend_ema20_50_rsi_macd | 5m | native_close | ALL | 301 | 61.1% | 1.02 | +3.0 | +0.010 (+0.083) | -45.8 | 38.9% | [-0.117, +0.141] |
| 1_trend_ema20_50_rsi_macd | 5m | native_close | IS | 270 | 60.0% | 0.96 | -4.1 | -0.015 (+0.061) | -45.8 | 40.0% | [-0.141, +0.118] |
| 1_trend_ema20_50_rsi_macd | 5m | native_close | OOS | 31 ⚠ | 71.0% | 1.75 | +7.1 | +0.228 (+0.274) | -6.0 | 29.0% | [-0.153, +0.612] |
| 1_trend_ema20_50_rsi_macd | 5m | next_open | ALL | 184 | 60.9% | 1.03 | +2.4 | +0.013 (+0.086) | -14.6 | 36.4% | [-0.132, +0.169] |
| 1_trend_ema20_50_rsi_macd | 5m | next_open | IS | 158 | 59.5% | 0.99 | -0.9 | -0.005 (+0.073) | -14.6 | 37.3% | [-0.170, +0.165] |
| 1_trend_ema20_50_rsi_macd | 5m | next_open | OOS | 26 ⚠ | 69.2% | 1.38 | +3.3 | +0.125 (+0.165) | -5.3 | 30.8% | N/A (n<30) |
| 2_ema9_21_ema200 (proposed) | 15m | next_open | ALL | 1281 | 53.1% | 0.72 | -173.3 | -0.135 (-0.069) | -184.0 | 44.5% | [-0.190, -0.077] |
| 2_ema9_21_ema200 (proposed) | 15m | next_open | IS | 768 | 51.8% | 0.57 | -163.8 | -0.213 (-0.126) | -168.9 | 45.1% | [-0.282, -0.143] |
| 2_ema9_21_ema200 (proposed) | 15m | next_open | OOS | 513 | 55.0% | 0.96 | -9.5 | -0.018 (+0.015) | -28.4 | 43.7% | [-0.118, +0.084] |
| 2_ema9_21_ema200 (proposed) | 1h | next_open | ALL | 424 | 57.6% | 1.02 | +3.8 | +0.009 (+0.043) | -25.7 | 41.3% | [-0.094, +0.119] |
| 2_ema9_21_ema200 (proposed) | 1h | next_open | IS | 231 | 59.7% | 0.88 | -11.0 | -0.048 (-0.002) | -25.7 | 39.4% | [-0.178, +0.087] |
| 2_ema9_21_ema200 (proposed) | 1h | next_open | OOS | 193 | 54.9% | 1.17 | +14.8 | +0.077 (+0.098) | -15.9 | 43.5% | [-0.093, +0.241] |
| 2_ema9_21_ema200 (proposed) | 5m | next_open | ALL | 1918 | 55.1% | 0.84 | -144.9 | -0.075 (-0.007) | -165.5 | 43.5% | [-0.125, -0.025] |
| 2_ema9_21_ema200 (proposed) | 5m | next_open | IS | 1038 | 54.5% | 0.72 | -140.9 | -0.136 (-0.058) | -158.8 | 44.2% | [-0.199, -0.073] |
| 2_ema9_21_ema200 (proposed) | 5m | next_open | OOS | 880 | 55.7% | 0.99 | -4.0 | -0.004 (+0.053) | -47.2 | 42.7% | [-0.084, +0.075] |
| 3_vwap_pullback (proposed) | 15m | next_open | ALL | 2169 | 54.1% | 0.67 | -342.8 | -0.158 (-0.028) | -373.2 | 40.8% | [-0.202, -0.115] |
| 3_vwap_pullback (proposed) | 15m | next_open | IS | 1545 | 52.4% | 0.53 | -356.6 | -0.231 (-0.080) | -367.4 | 41.5% | [-0.277, -0.181] |
| 3_vwap_pullback (proposed) | 15m | next_open | OOS | 624 | 58.3% | 1.05 | +13.8 | +0.022 (+0.101) | -37.3 | 38.9% | [-0.062, +0.111] |
| 3_vwap_pullback (proposed) | 1h | next_open | ALL | 978 | 56.4% | 0.75 | -109.0 | -0.112 (-0.029) | -131.9 | 41.3% | [-0.177, -0.048] |
| 3_vwap_pullback (proposed) | 1h | next_open | IS | 629 | 54.4% | 0.63 | -112.2 | -0.178 (-0.082) | -113.3 | 43.2% | [-0.252, -0.099] |
| 3_vwap_pullback (proposed) | 1h | next_open | OOS | 349 | 60.2% | 1.02 | +3.1 | +0.009 (+0.065) | -18.6 | 37.8% | [-0.105, +0.126] |
| 3_vwap_pullback (proposed) | 5m | next_open | ALL | 1021 | 55.9% | 0.82 | -85.5 | -0.084 (+0.027) | -105.9 | 40.1% | [-0.151, -0.017] |
| 3_vwap_pullback (proposed) | 5m | next_open | IS | 721 | 55.5% | 0.71 | -96.5 | -0.134 (-0.011) | -105.9 | 39.8% | [-0.208, -0.056] |
| 3_vwap_pullback (proposed) | 5m | next_open | OOS | 300 | 57.0% | 1.08 | +10.9 | +0.036 (+0.118) | -15.3 | 40.7% | [-0.092, +0.173] |
| 4_london_breakout | 15m | native_close | ALL | 625 | 40.5% | 0.89 | -39.4 | -0.063 (+0.006) | -98.8 | 47.8% | [-0.155, +0.036] |
| 4_london_breakout | 15m | native_close | IS | 375 | 33.9% | 0.67 | -80.8 | -0.215 (-0.122) | -98.8 | 55.2% | [-0.326, -0.092] |
| 4_london_breakout | 15m | native_close | OOS | 250 | 50.4% | 1.39 | +41.4 | +0.166 (+0.197) | -9.6 | 36.8% | [+0.028, +0.311] |
| 4_london_breakout | 15m | next_open | ALL | 615 | 41.8% | 0.93 | -23.0 | -0.037 (+0.035) | -91.1 | 47.3% | [-0.126, +0.059] |
| 4_london_breakout | 15m | next_open | IS | 375 | 35.2% | 0.70 | -73.3 | -0.196 (-0.097) | -91.1 | 54.9% | [-0.308, -0.072] |
| 4_london_breakout | 15m | next_open | OOS | 240 | 52.1% | 1.51 | +50.3 | +0.210 (+0.242) | -7.9 | 35.4% | [+0.058, +0.361] |
| 4_london_breakout | 1h | native_close | ALL | 808 | 40.4% | 0.83 | -75.8 | -0.094 (-0.025) | -109.7 | 45.9% | [-0.169, -0.017] |
| 4_london_breakout | 1h | native_close | IS | 501 | 34.7% | 0.68 | -101.1 | -0.202 (-0.116) | -103.7 | 52.5% | [-0.299, -0.101] |
| 4_london_breakout | 1h | native_close | OOS | 307 | 49.5% | 1.19 | +25.4 | +0.083 (+0.122) | -16.9 | 35.2% | [-0.034, +0.208] |
| 4_london_breakout | 1h | next_open | ALL | 805 | 41.5% | 0.88 | -51.0 | -0.063 (+0.009) | -95.3 | 45.0% | [-0.140, +0.017] |
| 4_london_breakout | 1h | next_open | IS | 499 | 36.3% | 0.73 | -80.7 | -0.162 (-0.070) | -89.7 | 51.1% | [-0.264, -0.060] |
| 4_london_breakout | 1h | next_open | OOS | 306 | 50.0% | 1.23 | +29.7 | +0.097 (+0.139) | -16.7 | 35.0% | [-0.024, +0.219] |
| 4_london_breakout | 5m | native_close | ALL | 346 | 45.4% | 1.13 | +21.5 | +0.062 (+0.103) | -22.9 | 42.5% | [-0.068, +0.190] |
| 4_london_breakout | 5m | native_close | IS | 206 | 41.8% | 0.93 | -7.2 | -0.035 (+0.015) | -22.9 | 45.6% | [-0.187, +0.121] |
| 4_london_breakout | 5m | native_close | OOS | 140 | 50.7% | 1.48 | +28.7 | +0.205 (+0.232) | -7.9 | 37.9% | [-0.000, +0.404] |
| 4_london_breakout | 5m | next_open | ALL | 310 | 48.7% | 1.21 | +32.0 | +0.103 (+0.146) | -19.1 | 41.6% | [-0.023, +0.239] |
| 4_london_breakout | 5m | next_open | IS | 174 | 45.4% | 1.04 | +4.0 | +0.023 (+0.078) | -19.1 | 44.8% | [-0.155, +0.211] |
| 4_london_breakout | 5m | next_open | OOS | 136 | 52.9% | 1.49 | +27.9 | +0.205 (+0.233) | -5.8 | 37.5% | [+0.009, +0.396] |
| 5_breakout_retest (proposed) | 15m | next_open | ALL | 392 | 48.5% | 0.52 | -97.4 | -0.248 (-0.111) | -100.6 | 44.4% | [-0.346, -0.148] |
| 5_breakout_retest (proposed) | 15m | next_open | IS | 266 | 47.4% | 0.44 | -77.3 | -0.291 (-0.124) | -77.5 | 43.2% | [-0.401, -0.176] |
| 5_breakout_retest (proposed) | 15m | next_open | OOS | 126 | 50.8% | 0.69 | -20.0 | -0.159 (-0.085) | -24.8 | 46.8% | [-0.344, +0.029] |
| 5_breakout_retest (proposed) | 1h | next_open | ALL | 658 | 51.8% | 0.66 | -108.5 | -0.165 (-0.064) | -118.6 | 43.2% | [-0.243, -0.086] |
| 5_breakout_retest (proposed) | 1h | next_open | IS | 439 | 49.4% | 0.56 | -98.9 | -0.225 (-0.104) | -103.8 | 44.9% | [-0.316, -0.124] |
| 5_breakout_retest (proposed) | 1h | next_open | OOS | 219 | 56.6% | 0.90 | -9.6 | -0.044 (+0.018) | -19.7 | 39.7% | [-0.181, +0.098] |
| 5_breakout_retest (proposed) | 5m | next_open | ALL | 102 | 57.8% | 0.80 | -8.8 | -0.086 (+0.015) | -13.7 | 37.2% | [-0.281, +0.126] |
| 5_breakout_retest (proposed) | 5m | next_open | IS | 64 ⚠ | 56.2% | 0.74 | -7.4 | -0.115 (+0.003) | -12.8 | 37.5% | [-0.367, +0.131] |
| 5_breakout_retest (proposed) | 5m | next_open | OOS | 38 ⚠ | 60.5% | 0.91 | -1.4 | -0.037 (+0.036) | -7.9 | 36.8% | [-0.361, +0.297] |

### Skipped signals and run details

- **1_trend_ema20_50_rsi_macd | 15m | native_close** (period 2022-09-20 22:00 → 2026-11-20 20:15, OOS from 2025-03-22 01:45): info {"excluded_open_or_tp1_open": 0, "signals": 329}
- **1_trend_ema20_50_rsi_macd | 15m | next_open** (period 2022-09-20 22:00 → 2026-11-20 20:15, OOS from 2025-03-22 01:45): info {"bad_stop": 0, "market_closed": 11, "min_risk": 1, "no_next_bar": 1, "position_open": 100, "still_open": 0}
- **1_trend_ema20_50_rsi_macd | 1h | native_close** (period 2020-10-27 00:00 → 2026-11-24 14:00, OOS from 2024-06-19 18:00): info {"excluded_open_or_tp1_open": 0, "signals": 606}
- **1_trend_ema20_50_rsi_macd | 1h | next_open** (period 2020-10-27 00:00 → 2026-11-24 09:00, OOS from 2024-06-19 15:00): info {"bad_stop": 0, "market_closed": 11, "min_risk": 0, "no_next_bar": 3, "position_open": 330, "still_open": 0}
- **1_trend_ema20_50_rsi_macd | 5m | native_close** (period 2024-09-20 04:15 → 2026-11-20 02:40, OOS from 2026-01-07 17:42): info {"excluded_open_or_tp1_open": 0, "signals": 301}
- **1_trend_ema20_50_rsi_macd | 5m | next_open** (period 2024-09-20 04:15 → 2026-11-20 02:40, OOS from 2026-01-07 17:42): info {"bad_stop": 0, "market_closed": 21, "min_risk": 4, "no_next_bar": 21, "position_open": 71, "still_open": 0}
- **2_ema9_21_ema200 (proposed) | 15m | next_open** (period 2022-09-21 19:00 → 2026-11-30 11:30, OOS from 2025-03-28 04:54): info {"bad_stop": 0, "market_closed": 78, "min_risk": 9, "no_next_bar": 32, "position_open": 1599, "still_open": 0}
- **2_ema9_21_ema200 (proposed) | 1h | next_open** (period 2020-09-11 02:00 → 2026-11-24 09:00, OOS from 2024-06-01 06:12): info {"bad_stop": 0, "market_closed": 17, "min_risk": 0, "no_next_bar": 9, "position_open": 497, "still_open": 0}
- **2_ema9_21_ema200 (proposed) | 5m | next_open** (period 2024-09-19 12:05 → 2026-11-30 10:40, OOS from 2026-01-13 16:02): info {"bad_stop": 0, "market_closed": 157, "min_risk": 76, "no_next_bar": 330, "position_open": 1951, "still_open": 0}
- **3_vwap_pullback (proposed) | 15m | next_open** (period 2022-09-20 07:45 → 2026-11-23 23:30, OOS from 2025-03-23 17:12): info {"bad_stop": 0, "days": 1315, "days_failing_volume_gate": 95, "market_closed": 165, "min_risk": 543, "no_next_bar": 23, "position_open": 1956, "signals_dropped_by_volume_gate": 36, "still_open": 0}
- **3_vwap_pullback (proposed) | 1h | next_open** (period 2020-09-01 00:00 → 2026-11-23 14:00, OOS from 2024-05-27 18:00): info {"bad_stop": 0, "days": 1957, "days_failing_volume_gate": 153, "market_closed": 121, "min_risk": 2, "no_next_bar": 27, "position_open": 750, "signals_dropped_by_volume_gate": 18, "still_open": 0}
- **3_vwap_pullback (proposed) | 5m | next_open** (period 2024-09-19 02:10 → 2026-11-23 21:00, OOS from 2026-01-09 13:28): info {"bad_stop": 0, "days": 689, "days_failing_volume_gate": 66, "market_closed": 72, "min_risk": 952, "no_next_bar": 142, "position_open": 709, "signals_dropped_by_volume_gate": 137, "still_open": 0}
- **4_london_breakout | 15m | native_close** (period 2022-09-20 08:30 → 2026-11-24 08:30, OOS from 2025-03-23 22:54): info {"excluded_open": 0, "signals": 625}
- **4_london_breakout | 15m | next_open** (period 2022-09-20 08:30 → 2026-11-24 08:30, OOS from 2025-03-23 22:54): info {"bad_stop": 1, "market_closed": 0, "min_risk": 0, "no_next_bar": 9, "position_open": 0, "still_open": 0}
- **4_london_breakout | 1h | native_close** (period 2020-08-31 09:00 → 2026-11-18 08:00, OOS from 2024-05-24 08:24): info {"excluded_open": 0, "signals": 808}
- **4_london_breakout | 1h | next_open** (period 2020-08-31 09:00 → 2026-11-18 08:00, OOS from 2024-05-24 08:24): info {"bad_stop": 2, "market_closed": 0, "min_risk": 0, "no_next_bar": 1, "position_open": 0, "still_open": 0}
- **4_london_breakout | 5m | native_close** (period 2024-09-19 07:20 → 2026-11-24 08:30, OOS from 2026-01-09 22:26): info {"excluded_open": 0, "signals": 346}
- **4_london_breakout | 5m | next_open** (period 2024-09-19 07:20 → 2026-11-24 08:30, OOS from 2026-01-09 22:26): info {"bad_stop": 0, "market_closed": 0, "min_risk": 0, "no_next_bar": 36, "position_open": 0, "still_open": 0}
- **5_breakout_retest (proposed) | 15m | next_open** (period 2022-09-19 14:45 → 2026-11-25 00:45, OOS from 2025-03-24 01:33): info {"bad_stop": 0, "market_closed": 6, "min_risk": 109, "no_next_bar": 1, "position_open": 8, "still_open": 0}
- **5_breakout_retest (proposed) | 1h | next_open** (period 2020-08-31 10:00 → 2026-11-24 18:00, OOS from 2024-05-28 05:12): info {"bad_stop": 0, "market_closed": 7, "min_risk": 2, "no_next_bar": 4, "position_open": 20, "still_open": 0}
- **5_breakout_retest (proposed) | 5m | next_open** (period 2024-09-20 04:05 → 2026-11-11 14:45, OOS from 2026-01-02 15:17): info {"bad_stop": 0, "market_closed": 2, "min_risk": 84, "no_next_bar": 9, "position_open": 0, "still_open": 0}

---

## 6. Per-year net R (1× cost): trades / net R (median stop in USD)

| Strategy | TF | Mode | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| 1_trend_ema20_50_rsi_macd | 15m | native_close | — | — | 21 / -2.5 ($6) | 76 / -17.3 ($6) | 113 / -14.9 ($9) | 91 / +27.7 ($16) | 28 / +9.0 ($28) |
| 1_trend_ema20_50_rsi_macd | 15m | next_open | — | — | 14 / +0.2 ($6) | 54 / -9.3 ($7) | 70 / -2.7 ($9) | 55 / +31.4 ($18) | 23 / +7.0 ($29) |
| 1_trend_ema20_50_rsi_macd | 1h | native_close | 32 / +4.4 ($18) | 109 / -19.6 ($14) | 97 / +14.0 ($12) | 108 / -5.5 ($12) | 96 / +11.7 ($17) | 105 / +44.4 ($22) | 59 / +21.8 ($42) |
| 1_trend_ema20_50_rsi_macd | 1h | next_open | 9 / +2.2 ($20) | 46 / -7.0 ($16) | 15 / +2.9 ($17) | 50 / +3.1 ($12) | 57 / +0.8 ($17) | 54 / +22.5 ($26) | 31 / +9.9 ($46) |
| 1_trend_ema20_50_rsi_macd | 5m | native_close | — | — | — | — | 42 / +6.3 ($6) | 228 / -10.4 ($10) | 31 / +7.1 ($16) |
| 1_trend_ema20_50_rsi_macd | 5m | next_open | — | — | — | — | 34 / -2.6 ($6) | 124 / +1.8 ($10) | 26 / +3.3 ($17) |
| 2_ema9_21_ema200 (proposed) | 15m | next_open | — | — | 97 / -11.7 ($6) | 310 / -77.0 ($7) | 288 / -58.2 ($11) | 270 / -30.1 ($17) | 316 / +3.7 ($21) |
| 2_ema9_21_ema200 (proposed) | 1h | next_open | 26 / -5.5 ($19) | 75 / -13.6 ($17) | 30 / -5.3 ($14) | 66 / +10.8 ($12) | 70 / +1.2 ($18) | 77 / +13.2 ($31) | 80 / +3.0 ($47) |
| 2_ema9_21_ema200 (proposed) | 5m | next_open | — | — | — | — | 278 / -71.7 ($7) | 728 / -75.0 ($10) | 912 / +1.8 ($12) |
| 3_vwap_pullback (proposed) | 15m | next_open | — | — | 101 / -8.0 ($3) | 569 / -167.9 ($4) | 731 / -170.4 ($5) | 479 / +0.4 ($7) | 289 / +3.1 ($8) |
| 3_vwap_pullback (proposed) | 1h | next_open | 52 / -5.2 ($10) | 178 / -40.5 ($8) | 147 / -19.8 ($6) | 166 / -25.1 ($6) | 197 / -30.8 ($9) | 136 / +1.4 ($12) | 102 / +10.8 ($24) |
| 3_vwap_pullback (proposed) | 5m | next_open | — | — | — | — | 222 / -44.1 ($4) | 495 / -50.1 ($6) | 304 / +8.7 ($8) |
| 4_london_breakout | 15m | native_close | — | — | 47 / +12.2 ($7) | 145 / -41.8 ($6) | 145 / -48.9 ($9) | 154 / +14.8 ($17) | 134 / +24.3 ($26) |
| 4_london_breakout | 15m | next_open | — | — | 47 / +11.5 ($7) | 145 / -35.1 ($6) | 145 / -47.8 ($9) | 144 / +24.3 ($17) | 134 / +24.1 ($26) |
| 4_london_breakout | 1h | native_close | 48 / -16.0 ($10) | 124 / -39.2 ($8) | 158 / -2.6 ($8) | 119 / -24.2 ($6) | 113 / -25.5 ($11) | 139 / +11.4 ($18) | 107 / +20.3 ($30) |
| 4_london_breakout | 1h | next_open | 46 / -0.8 ($10) | 124 / -34.8 ($8) | 158 / -2.2 ($8) | 119 / -24.3 ($6) | 113 / -24.6 ($10) | 138 / +15.5 ($18) | 107 / +20.2 ($31) |
| 4_london_breakout | 5m | native_close | — | — | — | — | 43 / -15.0 ($10) | 160 / +9.2 ($16) | 143 / +27.3 ($24) |
| 4_london_breakout | 5m | next_open | — | — | — | — | 43 / -11.7 ($10) | 129 / +16.1 ($15) | 138 / +27.6 ($24) |
| 5_breakout_retest (proposed) | 15m | next_open | — | — | 20 / -3.9 ($3) | 100 / -22.1 ($3) | 128 / -46.2 ($4) | 78 / -26.0 ($7) | 66 / +0.9 ($11) |
| 5_breakout_retest (proposed) | 1h | next_open | 34 / -7.4 ($10) | 105 / -38.5 ($6) | 127 / -21.8 ($5) | 130 / -27.6 ($5) | 111 / -19.8 ($7) | 81 / +9.0 ($11) | 70 / -2.3 ($17) |
| 5_breakout_retest (proposed) | 5m | next_open | — | — | — | — | 11 / -1.3 ($4) | 53 / -6.1 ($5) | 38 / -1.4 ($10) |

---

## 7. Cost stress (expectancy per trade, R)

| Strategy | TF | Mode | OOS exp 1x | 1.5x | 2x | All exp 1x | 1.5x | 2x |
|---|---|---|---|---|---|---|---|---|
| 1_trend_ema20_50_rsi_macd | 15m | native_close | +0.400 | +0.381 | +0.361 | +0.006 | -0.028 | -0.062 |
| 1_trend_ema20_50_rsi_macd | 15m | next_open | +0.566 | +0.548 | +0.531 | +0.124 | +0.090 | +0.056 |
| 1_trend_ema20_50_rsi_macd | 1h | native_close | +0.282 | +0.267 | +0.253 | +0.117 | +0.096 | +0.075 |
| 1_trend_ema20_50_rsi_macd | 1h | next_open | +0.265 | +0.251 | +0.237 | +0.132 | +0.113 | +0.095 |
| 1_trend_ema20_50_rsi_macd | 5m | native_close | +0.228 | +0.205 | +0.181 | +0.010 | -0.027 | -0.063 |
| 1_trend_ema20_50_rsi_macd | 5m | next_open | +0.125 | +0.106 | +0.086 | +0.013 | -0.023 | -0.060 |
| 2_ema9_21_ema200 (proposed) | 15m | next_open | -0.018 | -0.035 | -0.052 | -0.135 | -0.168 | -0.201 |
| 2_ema9_21_ema200 (proposed) | 1h | next_open | +0.077 | +0.066 | +0.056 | +0.009 | -0.008 | -0.025 |
| 2_ema9_21_ema200 (proposed) | 5m | next_open | -0.004 | -0.033 | -0.062 | -0.075 | -0.110 | -0.144 |
| 3_vwap_pullback (proposed) | 15m | next_open | +0.022 | -0.018 | -0.057 | -0.158 | -0.223 | -0.288 |
| 3_vwap_pullback (proposed) | 1h | next_open | +0.009 | -0.019 | -0.047 | -0.112 | -0.153 | -0.194 |
| 3_vwap_pullback (proposed) | 5m | next_open | +0.036 | -0.004 | -0.045 | -0.084 | -0.139 | -0.195 |
| 4_london_breakout | 15m | native_close | +0.166 | +0.150 | +0.134 | -0.063 | -0.097 | -0.132 |
| 4_london_breakout | 15m | next_open | +0.210 | +0.194 | +0.177 | -0.037 | -0.074 | -0.110 |
| 4_london_breakout | 1h | native_close | +0.083 | +0.063 | +0.043 | -0.094 | -0.128 | -0.162 |
| 4_london_breakout | 1h | next_open | +0.097 | +0.076 | +0.055 | -0.063 | -0.100 | -0.136 |
| 4_london_breakout | 5m | native_close | +0.205 | +0.192 | +0.178 | +0.062 | +0.042 | +0.022 |
| 4_london_breakout | 5m | next_open | +0.205 | +0.192 | +0.178 | +0.103 | +0.082 | +0.060 |
| 5_breakout_retest (proposed) | 15m | next_open | -0.159 | -0.196 | -0.234 | -0.248 | -0.317 | -0.386 |
| 5_breakout_retest (proposed) | 1h | next_open | -0.044 | -0.075 | -0.106 | -0.165 | -0.215 | -0.266 |
| 5_breakout_retest (proposed) | 5m | next_open | -0.037 | -0.073 | -0.110 | -0.086 | -0.137 | -0.188 |

---

## 8. Best trading hours (entry hour, UTC; n / net expectancy at 1× cost; * = n < 30, low sample)

Full per-hour tables are in `hours_utc` of each run in the results JSON. Summary:
- **No hour bucket is called "best".** The buckets were looked at after the fact, across 21 runs. Picking the top one would be selection on the same data.
- **London 5m, entry 07 UTC:** n 150 / +0.17 (native) and n 129 / +0.22 (next open). These are the only London buckets with n ≥ 30 and a positive value. Later London entries (08–11 UTC) are near zero or negative on 15m and 1h.
- **Trend 5m/15m:** every bucket has n < 30 (low sample).
- **Trend 1h:** a few buckets have n ≥ 30. Native: 02 UTC 40 / +0.36, 05 UTC 30 / +0.17, 09 UTC 33 / −0.02, 15 UTC 34 / +0.08, 17 UTC 30 / +0.29. All the others are low sample.
- **EMA9/21 (5m, 15m), VWAP and Breakout+Retest:** nearly all buckets with n ≥ 30 are negative.
- **XM server time:** N/A, because no XM data was used.

---

## 9. Verdicts against the skill's gates

| Strategy | TF | Mode | Verdict | Failed gates | OOS halves net R | Top OOS month (share) |
|---|---|---|---|---|---|---|
| 1_trend_ema20_50_rsi_macd | 15m | native_close | Inconclusive (INSUFFICIENT SAMPLE: no performance conclusion) | n all 329, OOS 93 (< 100) | [33.15, 4.03] | 2026-01 7.42 (0.2) |
| 1_trend_ema20_50_rsi_macd | 15m | next_open | Inconclusive (INSUFFICIENT SAMPLE: no performance conclusion) | n all 216, OOS 61 (< 100) | [31.95, 2.57] | 2026-01 6.94 (0.201) |
| 1_trend_ema20_50_rsi_macd | 1h | native_close | Meets gates: forward shadow test candidate (XM confirmation still required) | none | [25.82, 36.73] | 2025-04 12.23 (0.195) |
| 1_trend_ema20_50_rsi_macd | 1h | next_open | Meets gates: forward shadow test candidate (XM confirmation still required) | none | [10.59, 20.9] | 2026-10 4.93 (0.157) |
| 1_trend_ema20_50_rsi_macd | 5m | native_close | Inconclusive (INSUFFICIENT SAMPLE: no performance conclusion) | n all 301, OOS 31 (< 100) | [6.84, 0.22] | 2026-01 7.63 (1.08) |
| 1_trend_ema20_50_rsi_macd | 5m | next_open | Inconclusive (INSUFFICIENT SAMPLE: no performance conclusion) | n all 184, OOS 26 (< 100) | [4.45, -1.19] | 2026-01 3.07 (0.941) |
| 2_ema9_21_ema200 (proposed) | 15m | next_open | Negative after costs | oos_exp>0, oos_ci_lo>0, oos_pf>1, survives_1.5x, both_oos_halves>0, no_month_majority | [-1.59, -7.92] | 2026-06 12.09 (None) |
| 2_ema9_21_ema200 (proposed) | 1h | next_open | Not supported by evidence | oos_ci_lo>0, both_oos_halves>0 | [-0.8, 15.61] | 2025-12 6.66 (0.45) |
| 2_ema9_21_ema200 (proposed) | 5m | next_open | Negative after costs | oos_exp>0, oos_ci_lo>0, oos_pf>1, survives_1.5x, both_oos_halves>0, no_month_majority | [9.48, -13.48] | 2026-01 12.42 (None) |
| 3_vwap_pullback (proposed) | 15m | next_open | Not supported by evidence | oos_ci_lo>0, survives_1.5x, both_oos_halves>0, no_month_majority | [14.4, -0.66] | 2025-10 13.39 (0.974) |
| 3_vwap_pullback (proposed) | 1h | next_open | Not supported by evidence | oos_ci_lo>0, survives_1.5x, both_oos_halves>0, no_month_majority | [-16.72, 19.85] | 2026-02 7.81 (2.498) |
| 3_vwap_pullback (proposed) | 5m | next_open | Not supported by evidence | oos_ci_lo>0, survives_1.5x, no_month_majority | [4.31, 6.6] | 2026-08 9.35 (0.856) |
| 4_london_breakout | 15m | native_close | Meets gates: forward shadow test candidate (XM confirmation still required) | none | [15.97, 25.4] | 2025-05 10.53 (0.255) |
| 4_london_breakout | 15m | next_open | Meets gates: forward shadow test candidate (XM confirmation still required) | none | [25.13, 25.19] | 2025-05 11.14 (0.221) |
| 4_london_breakout | 1h | native_close | Not supported by evidence | oos_ci_lo>0 | [3.46, 21.91] | 2025-05 9.0 (0.355) |
| 4_london_breakout | 1h | next_open | Not supported by evidence | oos_ci_lo>0 | [8.96, 20.73] | 2025-05 9.46 (0.319) |
| 4_london_breakout | 5m | native_close | Not supported by evidence | oos_ci_lo>0 | [5.53, 23.15] | 2026-09 8.78 (0.306) |
| 4_london_breakout | 5m | next_open | Meets gates: forward shadow test candidate (XM confirmation still required) | none | [5.49, 22.44] | 2026-07 7.33 (0.262) |
| 5_breakout_retest (proposed) | 15m | next_open | Negative after costs | oos_exp>0, oos_ci_lo>0, oos_pf>1, survives_1.5x, both_oos_halves>0, no_month_majority | [-21.68, 1.64] | 2026-07 5.35 (None) |
| 5_breakout_retest (proposed) | 1h | next_open | Negative after costs | oos_exp>0, oos_ci_lo>0, oos_pf>1, survives_1.5x, both_oos_halves>0, no_month_majority | [-13.35, 3.76] | 2026-06 9.35 (None) |
| 5_breakout_retest (proposed) | 5m | next_open | Inconclusive (INSUFFICIENT SAMPLE: no performance conclusion) | n all 102, OOS 38 (< 100) | [-3.56, 2.17] | 2026-05 2.28 (None) |


Share `None` = the OOS net total is not positive, so a share is meaningless and the gate fails.

### What the gate results mean (how to read the table above)

The script applies the skill's section-6 gates mechanically to the OOS part. **Five runs pass them formally:**
- Trend 1h (native and next_open);
- London 15m (native and next_open);
- London 5m (next_open only).

London 5m native fails the bootstrap gate by a hair (lower bound −0.0003). It passed under the earlier shared-seed bootstrap (+0.013), so that pass sits at the edge of random noise.

Three facts weaken every one of those passes:

1. **The in-sample part does not agree.**
   - London 15m IS: −0.215 R/trade net, with a 95% CI entirely below zero.
   - London 1h IS: −0.202 R/trade.
   - Trend 1h IS: +0.022, with a CI that spans zero, and negative at 1.5× cost.
   - The per-year table shows the same picture. London 15m lost −41.8 R in 2023 and −48.9 R in 2024, then made +14.8 R in 2025 and +24.3 R in 2026.
   - Over the **full** history, London is negative after costs on 15m (−0.063 native / −0.037 next open) and on 1h (−0.094 / −0.063). This matches the engine's own note: "no lasting edge".
2. **The OOS window is a different regime, on a different data venue.**
   - The 2025–26 period has much larger stops in USD: median about $17–45, vs $5–10 before. The fixed $0.62 cost therefore weighs far less in R.
   - Gold's volatility was higher.
   - The history switches source in the same period: Binance PAXG → Coinbase PAXG (May 2025) → XAUS COMEX (Aug 2026 on 1h).
   - Gross results improved too, so it is not only the cost, but the regime and the venue are confounded with "OOS".
3. **Multiple testing.**
   - 21 runs were evaluated: 5 strategies × 3 timeframes, plus 2 execution modes for strategies 1 and 4.
   - Three of the five passes are the same London rule on overlapping timeframes, and the two modes of one rule are not independent.
   - A 95% interval that excludes zero in 5 of 21 correlated runs is weaker evidence than it looks.

**Final verdicts (PROXY data only):**

| # | Strategy | Verdict | Deciding evidence |
|---|---|---|---|
| 1 | EMA20/50 + RSI + MACD on 5m / 15m (the engine's own timeframes) | **Inconclusive (INSUFFICIENT SAMPLE: no performance conclusion)** | OOS n = 31 / 26 (5m) and 93 / 61 (15m), all under 100. Full period about 0 after costs (5m +0.010/+0.013; 15m +0.006/+0.124, CIs span 0). |
| 1 | EMA20/50 + RSI + MACD on 1h (not a live engine timeframe) | **Meets the OOS gates formally. Regime-dependent. At most a candidate for a forward shadow test; XM confirmation required.** | OOS: n 222 / 119, net +0.282 / +0.265, CI lo +0.125 / +0.038, PF 1.74 / 1.68, positive at 2×, both OOS halves positive, top month 20% / 16%. But IS is about 0, and 2021 and 2023 were negative. |
| 2 | EMA9/EMA21 + EMA200 (proposed, unvalidated) | **Negative after costs** (5m, 15m); **Not supported by evidence** (1h) | Full period: 5m −0.076 (CI −0.125…−0.025), 15m −0.135 (CI −0.190…−0.077). 1h: OOS CI spans 0 and the first OOS half is negative. |
| 3 | VWAP Pullback (proposed, unvalidated; VWAP reset 00:00 UTC; proxy volume) | **Not supported by evidence** (all TFs). Full period negative after costs. | Full period: 5m −0.084, 15m −0.158, 1h −0.112, CIs entirely below 0. OOS fails the bootstrap gate and the 1.5× cost gate, and one month makes most of the OOS total. |
| 4 | London Breakout on 15m (both modes) and 5m (next_open) | **Meets the OOS gates formally, but negative over the full history on 15m and 1h.** Not supported as a lasting edge. A forward shadow test is allowed by the gates only with that caveat; XM confirmation required. | 15m OOS +0.166 / +0.210 (CI lo +0.028 / +0.058). 5m next_open OOS +0.205 (CI lo +0.009). But 15m IS −0.215 / −0.196, 2023–24 about −90 R. |
| 4 | London Breakout on 5m native_close | **Not supported by evidence** | OOS +0.205, but CI lo −0.0003. A borderline fail, sensitive to the bootstrap draw. |
| 4 | London Breakout on 1h | **Not supported by evidence** | OOS CI spans 0. Full period −0.094 / −0.063. |
| 5 | Breakout + Retest (proposed, unvalidated; retest within max 10 candles) | **Negative after costs** (15m, 1h); **Inconclusive (INSUFFICIENT SAMPLE)** (5m, n 102, OOS n 38) | 15m full −0.248 (CI −0.346…−0.148), n 392; 1h full −0.165 (CI −0.243…−0.086), n 658. |

No strategy is recommended for production. Nothing was added to `MARKET_SOURCES`, `EDGE` or `LIVE_FAST`.

---

## 10. Missing data and what could not be computed

- **XM data: missing.** No XM history, spread, commission, symbol name, server or time zone is available. Every XM-specific metric is **N/A**: XM spread per trade, XM server-time hours, and "how it would have traded at XM".
- **Venue per candle: not recorded** in the `bt-data` files. Segment boundaries are inferred from volume breaks, so results cannot be split cleanly by source.
- **5m holes:** 8.0% of open-market 5m candles are missing (PAXG). Signals next to a hole are skipped in next_open mode (`no_next_bar` counts above). In native mode the engine treats the series as contiguous.
- **15m XAUS volume break at about 2026-11-24:** measured earlier at ×839 but not detected by this run's 10-day-window detector, because the data ends 2026-11-30. VWAP uses volume only within a day, so a constant venue scale cancels out except on the switch day. The day gate drops days at about 20× breaks.
- **`/analyze` rule:** direction only, with no stop or target, so the trade metrics are N/A for it. The existing direction test is `research/backtest_costs.py` part 2. It was **not re-run** for this report.
- **EA (`ea/ForexAIAnalyzerEA.mq5`):** not run. It needs an MT5 Strategy Tester, ideally on XM real ticks.
- **Profit factor N/A cases:** none occurred (every run had losses).
- **Bootstrap CI:** N/A where n < 30 (trend 5m next_open OOS, n 26). Computed only at 1× cost.
- **Max drawdown in USD:** N/A. No fixed risk per trade was given, so drawdown is reported in R only.

## 11. Limitations

- Every result is from proxy data that mixes three venues. PAXG trades 24/7 (closed-market candles are removed, see `history.py`), and its token price and volume are not the XM XAUUSD quote.
- The costs are repository assumptions, not XM's measured costs. The fixed-USD cost falls in R as price and volatility rise, which favours the later years.
- `native_close` enters at the signal candle's close, which a real order cannot get. `next_open` is the realistic mode, and its results are close to native.
- Native trend uses `active=True`, so trades may overlap. Its n is therefore larger than next_open's, which holds one position at a time (`position_open` skips in the info list).
- Same-candle stop/target ambiguity is resolved stop-first. That is conservative for the stop, but after TP1 a revisit of entry inside the same candle is not modelled, as in `engine.manage_trade`.
- The proposed rules (2, 3, 5) are one specification each, written before the run and never tuned. Other reasonable specifications were not tested and could give different results:
  - other retest windows (only the approved maximum of 10 candles was run);
  - swing levels instead of prior-day levels;
  - a session-anchored VWAP;
  - higher-timeframe filters for EMA9/21.
- The trend 1h configuration is not what the engine runs. It was added only because 5m and 15m have too few signals.
- No London DST variant was tested.
- The 60/40 split is a single split. No walk-forward was run.

## 12. Recommendations

1. **No production change.** None of the five strategies has evidence that holds across the whole history after costs, and all of the evidence is proxy data.
2. **Get XM data before any decision.**
   - Export XAUUSD M5, M15 and H1 history from the XM MT5 terminal (the export includes the spread column).
   - Record the exact symbol name, account type, server and server time zone.
   - Give the commission for the account type.
   - Then re-run this script with the XM files under an `XM` label. It needs a small loader change, which is research-only.
3. **If the owner wants a forward shadow test,** the only candidates the gates allow are trend 1h and London 15m (and London 5m next_open, a borderline case), with the regime caveats above.
   - Pre-register the rules exactly as written here.
   - Record the test separately for 8–12 weeks on live data.
   - Judge it on its own results, not on this backtest.
   - Production use still needs the owner's explicit written approval.
4. **Before trusting any "OOS pass", add robustness checks** (new research runs, no tuning on OOS):
   - a walk-forward by year;
   - a cost model as a percentage of price (e.g. `engine.COST_PCT`) besides the fixed USD;
   - the results split by data venue segment.
5. **Housekeeping, not done here:**
   - the skill's `council/metrics.py` / `council/config.py` references are stale on main;
   - `EDGE["trend"]` lists xau while `MARKET_SOURCES["xau"]` has no trend source. That is an inconsistency to note, not something this research changes.

## 13. Reproduce

```
git fetch origin bt-data                       # 0b79f0a1f7f9942b8547d2c160a8bd6a0325f279
mkdir -p /tmp/btdata && for f in xau_5m xau_15m xau_1h xau_4h; do
  git show origin/bt-data:$f.json.gz > /tmp/btdata/$f.json.gz; done
python research/strategy_research_xau.py /tmp/btdata            # writes research/strategy_research_xau_results.json
```

- Code: commit 680d0e9 (`feature/forex-strategy-research-skill`), plus the new, uncommitted `research/strategy_research_xau.py`.
- Input sha256:
  - `xau_5m` 3951684791e14a0d…
  - `xau_15m` 991fdd278086c475…
  - `xau_1h` f426ba92a61dce0e…
  - `xau_4h` 798da130cfc4461c…
- Results JSON sha256: 78e6ccd7ac5069d7…9546141da. Two runs were byte-identical.
- Runtime: about 17 s. Python 3.12, no third-party packages.
- Tests after the run: `FXA_NO_SKIPS=1 python -m pytest -q` gives 409 passed. `git status` shows only the new `research/` files.

## 14. Revision log

**Revision 2 (2026-12-16), aligning the files with the approved research rules:**
- **Breakout + Retest:** `RETEST_N` 12 → **10** (maximum candles after the break candle).
  - Strategy 5 changes: 5m n 103 → 102; 15m n 397 → 392, expectancy −0.243 → −0.248; 1h n 660 → 658, expectancy −0.168 → −0.165.
  - The verdicts are unchanged.
- **VWAP:** the 00:00 UTC reset was already in place, so its results are unchanged. It was moved into its own function `daily_vwap()` with an explicit `VWAP_ANCHOR_UTC_SEC = 0` and verified on the data (section 4).
- **Bootstrap seeding:** one shared random generator → one seed per run.
  - The fix: with a shared generator, changing strategy 5 shifted the confidence intervals of every run computed after it.
  - Every confidence interval moved slightly. No n, expectancy, PF, R, drawdown or hour figure changed.
  - Effect on gates: London 5m native_close went from a formal pass (CI lo +0.013) to a fail (−0.0003). All other verdicts are unchanged.
- **Results JSON** now records `data_label: "PROXY (no XM data)"` and the rule parameters (`rules`).
