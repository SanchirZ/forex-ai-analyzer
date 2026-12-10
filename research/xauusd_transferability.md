# XAUUSD transferability (Phase 1.1)

Question: which documented methods can sensibly be applied to **intraday / scalping XAUUSD** as
this site trades it (5m, 15m, 1H signals), with our data and cost model? Measured numbers come
from `phase_1_1_measurements.json` (DATA-01). Nothing here is a profitability claim.

## 1. The target environment

| Property | Value / fact | Source |
|----------|-------------|--------|
| Instrument feed | XAUS futures shifted to spot; PAXG fallback; Yahoo GC=F daily back-fill. Not a broker spot feed. | REPO-05 |
| Session | Almost 24h on weekdays; weekend gap. "Daily" and "session open" must be defined; we use UTC days for measurement. | — |
| Round-trip cost model | Spread 0.35 + slippage 2×0.10 + commission 0.07 = **$0.62/oz** | REPO-04 |
| Live intraday signal stops (median) | 5m **$7.23**, 15m **$9.61**, 1h **$18.86**; cost = 8.6% / 6.5% / 3.3% of the median stop | DATA-01 E |
| One-bar signal-bar stop (median range + 0.02) | 5m **$3.00** (cost **20.7%**; cost ≥ 20% on 51.7% of bars); 15m **$5.04** (12.3%; 28.6% of bars) | DATA-01 E |
| Macro / positioning data | **DATA UNAVAILABLE** (dollar index, real yields, Fed, COT) | — |
| Historical economic calendar | **DATA UNAVAILABLE** (only the current week) | — |

## 2. Per method

| Method | Published horizon / instrument | What transfers to intraday gold | What does not | Measured facts | Verdict |
|--------|-------------------------------|--------------------------------|---------------|----------------|---------|
| Reflexivity (Soros) | Macro, weeks–months; currencies, equities, bonds | A **daily context label** (trend persistence, failed test) and a daily invalidation level | Entry timing; any fundamentals view (no data); position sizing by asymmetry | Daily proxy ≈ uncorrelated with intraday proxies (|corr| ≤ 0.05) | **Context only** |
| Preservation (Jones) | Macro futures trading; the 200-day remark is daily | Defense principles: exit plans, no averaging, drawdown-based size cuts, time stops | 200-day as a universal intraday veto; 5:1 as a universal per-trade requirement | 200d filter keeps 88.4%; ≥5R structural target keeps 14.9%; the median structural R is 1.45 | **Transfers as a risk gate; 200d/5:1 only as tested candidates** |
| Liquidity (Druckenmiller) | Macro, months; cross-asset | In principle a daily/weekly regime filter | Everything at present (inputs unavailable); EURUSD is not a substitute | Gold–EURUSD daily correlation 0.36, quarterly −0.29…0.71 | **Not transferable now** |
| Price action (Brooks) | Intraday futures (E-mini) bars | Context reading, trader's equation thresholds, structural stops | 5m one-bar stops under our costs (cost ≈ 21% of the median stop); verified H2/L2 rules (not read) | Always-in proxy duplicates `/analyze` information (corr 0.65, 100% same side) | **Partial: 15m preferred; 5m only with a cost filter** |
| Momentum setups (Raschke) | Published mainly on **daily** bars (futures) | 3-10 oscillator; Holy Grail and Turtle Soup as *adapted* intraday setups | 80-20 (needs a session open, and the entry is unverified); the Anti (parameters conflict); any claimed win rate | HG-style 15m triggers: 661 over 2022-09…2026-11; 22.8% overlap with engine signals within 4h | **Partial: adapted and untested; two setups disabled** |

## 3. Specific transfer problems

1. **Horizon mismatch.** Three of the five methods are macro or daily. Applied to 5m/15m
   decisions they act as slowly changing permissions. Their low correlation with intraday
   states is a horizon effect, not independent evidence.
2. **Cost vs stop size.** Bar-level stops on 5m gold are small relative to the $0.62 round trip.
   Any 5m setup needs a cost filter or wider structural stops.
3. **Session definitions.** Setups defined on daily open/close (80-20, Turtle Soup "20-day",
   200-day) need an explicit day boundary for a 24h market. The choice changes the results and
   must be fixed before testing.
4. **Regime dependence of measurements.** 2021–2026 was mostly a gold bull market (above SMA200
   on 68.6% of days). Filters tied to the daily trend will look different in other regimes;
   Phase 3 must report results by regime.
5. **Feed basis.** Futures-shifted-to-spot candles can differ from a broker's spot quotes.
   Signals near exact levels (one tick beyond a bar) are sensitive to this.
6. **Missing data.** Macro, positioning and historical calendar data are unavailable. Rules
   depending on them are disabled, and the event-window rule cannot be backtested.

## 4. What must be tested before any rule is trusted

- Each "Candidate" in `rule_evidence_matrix.md`:
  - out-of-sample, after costs, by regime;
  - against the existing engine as the baseline.
- Agreement value, conditionally on the setup agent's signals.
- "Adapted" daily setups vs their intraday behavior.
- The 5m vs 15m cost share for the Brooks agent, with the cost filter on and off.
