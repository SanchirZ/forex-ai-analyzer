# Implementation plan (proposal; nothing here is implemented)

Phases 2–5 each need explicit approval. Every phase keeps these constraints:

- no change to the BUY/SELL/WAIT algorithm, signal rules, auth, admin, Premium, database
  schemas or production environment;
- no merge and no deploy without approval;
- no fake data or results.

## Phase 1: research (this PR scope)

Delivered: the nine files in `research/`. Open items: see "Open verification tasks" in
`source_registry.md`.

## Phase 2: source verification and rule freeze (no product code)

1. Obtain the primary texts the sandbox could not reach. This needs either an allowed network
   or a person supplying files. Record the page or timestamp for every rule marked
   "operational".
2. Write each agent's rules as a **spec table**: each condition, its parameter, and whether it
   is documented (with the citation) or our interpretation.
3. Decide the macro data source (e.g. FRED series for real yields, broad dollar, Fed assets,
   policy rate; CFTC COT for gold). Check terms of use, need for an API key (stored as a
   secret, never committed), and availability of point-in-time vintages.

## Phase 3: offline backtest (research code only, in `research/`)

**Data:** `bt-data` XAU history (5m/15m/1h/4h) and the daily back-fill. Every result states the
data source (XAUS futures→spot, PAXG fallback) and that it is **not** a broker spot feed.

**Method:**

- Closed candles only. No information from after the decision time (macro aligned to its
  publication time).
- Split by time: first 60% in-sample (parameter choice), last 40% out-of-sample, the same as
  `backtest_costs.py`. Then walk-forward with rolling windows.
- Out-of-sample is run **once per frozen version**. Any re-tuning creates a new version, and
  the earlier result is kept in the report.
- Costs from the existing model: spread 0.35, slippage 0.10 per side, commission 0.07 per oz
  round trip. Plus a stress run at 2× costs.
- Trade management exactly as each agent specifies (stop, targets, time stop). No
  "best-of" exits.

**Metrics per agent, for the Council, and for the existing engine as a baseline:**

- trades, win rate, average R, expectancy, profit factor, max drawdown (R), longest losing
  streak;
- share of time in market; trades per week;
- bootstrap confidence intervals (block bootstrap by day);
- pairwise agreement rates between agents, and conditional results (e.g. Council trades vs the
  setup agent alone);
- veto attribution: what each veto removed, and whether the removed trades were winners or
  losers.

**Honesty rules:**

- Fewer than 100 closed out-of-sample trades: report as **preliminary** (the same rule as the
  Strategy Lab).
- Agents that cannot be backtested (macro data missing) are reported as "not tested", not
  omitted.
- No performance number appears in any user-facing page until Phase 5.

## Phase 4: shadow forward test

- A Council run on a schedule (for example, alongside the War Room meetings) on live data,
  stored in a separate collection, **admin-only view, no push, no publication**.
- Each run records the snapshot meta, all reports, the versions, and the existing site signal
  at the same moment.
- Outcomes are resolved by the same rules as the journal (TP/SL/BE/time), so results are
  directly comparable.
- Minimum 8–12 weeks **and** at least 100 resolved Council trades before evaluation.

## Phase 5: promotion decision (owner approval required)

Candidate criteria, to be agreed before Phase 4 starts so they cannot be moved after seeing
results:

- positive out-of-sample expectancy after costs, with the bootstrap lower bound > 0;
- the forward test consistent with the backtest (not materially worse);
- max drawdown within a pre-agreed R limit;
- added value over the existing engine (not just a copy of it).

If the criteria are met, the Council could be shown to Premium users as **research
commentary** with the disclosure from the architecture doc. Any use as a signal source is a
separate decision.

## Files that would change in future phases

**New files:**

| Path | Purpose |
|------|---------|
| `council/__init__.py`, `council/snapshot.py` | Snapshot builder (reusing `warroom.analysis.snapshot` logic) |
| `council/agents/reflexivity.py`, `preservation.py`, `liquidity.py`, `price_action.py`, `momentum_setups.py` | The five pure agent functions |
| `council/features.py` | Shared indicator helpers (3-10 oscillator, bar classification, swing points) |
| `council/decide.py` | Council rules |
| `macro.py` (Phase 2 decision) | Macro and COT fetch with caching and `DATA UNAVAILABLE` handling |
| `research/backtest_council.py` | Phase 3 harness |
| `tests/test_council_agents.py`, `tests/test_council_decide.py` | Unit tests (veto precedence, correlated agreement, no-confidence field, stale data → WAIT, number verification) |

**Existing files with additive changes only:**

| Path | Change |
|------|--------|
| `main.py` | Register an admin-only `/council/*` endpoint and wire dependencies. No change to `/analyze`, the signals or auth. |
| `warroom/__init__.py` | Optional: schedule the Council next to the meetings (shadow only). |
| `index.html` | Admin-only Council panel in the AI Analysis / War Room view (Phase 4+). |
| `.github/workflows/tests.yml` | Run the new tests (and browser check counts if UI is added). |
| `README.md` | Documentation. |

**Not to be modified:**

- `engine.py` signal rules and `HISTORY`;
- `analyze_timeframe` / `/analyze` decision rule;
- `accounts.py`, `licensing.py`, auth and admin routes, Premium gating;
- existing MongoDB collections;
- the journal and news data on the `data` branch.
