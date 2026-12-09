# Trading Council architecture (design only, nothing implemented)

## 0. Current architecture this must fit (from reading the repository)

| Component | What it does today | Relevance |
|-----------|-------------------|-----------|
| `engine.py` | Live signal engine (trend / pullback / lit / vlb strategies), ATR, ADX, cost model, `PART = 1/3`, backtested `HISTORY` | **Must not change** (signal rules frozen). The Council reads it, never writes it. |
| `main.py` `/analyze` | BUY/SELL/WAIT rule: EMA20/50 + MACD + RSI band on 5m/15m/1h, 2-of-3 agreement, freshness checks (`check_fresh`) | **Must not change.** The Council's output is separate and never replaces it. |
| `warroom/` | Seven-role "AI War Room": a verified snapshot, deterministic agents, a Chief decision in Python rules, an LLM that may only turn BUY/SELL into WAIT, number verification (`llm.unverified`), MongoDB collections `wr_*`, Premium push for scheduled meetings | The **closest existing pattern**. The Council reuses its snapshot, staleness and "LLM may only be more cautious" safeguards. |
| `research/backtest_costs.py`, `bt-data` | Cost-aware backtests on long history; in-/out-of-sample split | The backtest harness for Phase 3. |
| Auth / Premium / admin | `require_plan`, `require_admin`, `require_owner`, audit log, rate limits | **Unchanged.** The Council starts admin-only. |

## 1. Pipeline

```
           ┌─────────────────────────── immutable Snapshot ───────────────────────────┐
           │ symbol, taken_at, candles{5m,15m,1h,4h,1d} (closed only), data_status per │
           │ timeframe, price + price_as_of, news + news_status, journal R series,     │
           │ macro{...} or DATA UNAVAILABLE, source of every input                     │
           └──────────────────────────────────────────────────────────────────────────┘
                 │            │             │              │              │
          ┌──────▼──┐  ┌──────▼──┐   ┌──────▼──┐    ┌──────▼──┐    ┌──────▼──┐
          │Reflexiv.│  │Preserv. │   │Liquidity│    │ Price   │    │Momentum │   five pure functions,
          │ (Soros) │  │ (Jones) │   │ (Druck.)│    │ action  │    │ setups  │   run in parallel,
          └──────┬──┘  └──────┬──┘   └──────┬──┘    │(Brooks) │    │(Raschke)│   no shared state
                 │            │             │       └──────┬──┘    └──────┬──┘
                 └────────────┴──────┬──────┴──────────────┴──────────────┘
                                     ▼
                          Council (deterministic rules)
                                     ▼
                  optional LLM commentary: may only make it MORE cautious;
                  every number checked against the snapshot (as warroom/llm.py)
                                     ▼
                stored (shadow collection) → admin view; never auto-published
```

### Independence guarantees

1. Each agent is a **pure function** `analyze(snapshot) -> AgentReport`. It has no I/O, no
   clock (it uses `snapshot.taken_at`), and no access to other agents' reports.
2. The snapshot is **frozen**: built once and passed read-only, so all agents see the same data
   at the same instant.
3. Each agent declares `features_used` (e.g. `["ema20", "bars_5m"]`). The Council uses this for
   correlation flags.
4. Agents are versioned (`agent_version`, a hash of the rule parameters). Every stored decision
   records the versions, so it can be reproduced.

## 2. Agent report schema (all five agents)

```json
{
  "agent": "price_action",
  "agent_version": "pa-0.1.0+<param-hash>",
  "decision": "LONG | SHORT | WAIT",
  "market_regime": "e.g. 'trend up, always-in long' | 'tight trading range'",
  "thesis": "one or two sentences built from computed values only",
  "supporting_evidence": [{"fact": "...", "value": 0.0, "source": "candles.5m"}],
  "contradicting_evidence": [{"fact": "...", "value": 0.0, "source": "..."}],
  "entry_conditions": {"type": "stop|limit|zone|none", "level": null, "valid_until": null},
  "invalidation": {"level": null, "rule": "close beyond X on 1d", "timeframe": "1d"},
  "stop_loss": {"level": null, "reasoning": "one tick beyond the signal bar + spread"},
  "targets": [{"level": null, "basis": "prior swing high (4h)"}],
  "risk_considerations": ["spread is 18% of the stop", "news in 25 min"],
  "would_change_mind": ["daily close below 200-day SMA", "..."],
  "veto": {"active": false, "code": null},
  "data_quality": {"status": "OK | PARTIAL | STALE | UNAVAILABLE",
                   "as_of": {"5m": 0, "1d": 0}, "missing": ["macro.real_yield"]},
  "features_used": ["bars_5m", "ema20_5m", "swing_15m"],
  "rules_used": ["B1", "B2", "B3", "B7"],
  "sources": ["BRO-01", "BRO-04"]
}
```

Rules for the schema:

- **No confidence %.** No field exists for it. Probability calibration is not validated, and
  the user's requirement forbids inventing it.
- Every number in `thesis`, `evidence` or `risk_considerations` must exist in the snapshot or
  be computed from it. The existing `llm.numbers_in` / `unverified` check is reused for any
  generated text.
- A missing input produces `DATA UNAVAILABLE` in `data_quality.missing`. It is never imputed.
- `decision` must be WAIT if `data_quality.status` is STALE or UNAVAILABLE for any input the
  agent declares as required.

## 3. Agent roles in the Council

| Agent | Primary role | Can propose an entry? | Can veto? |
|-------|-------------|----------------------|-----------|
| Reflexivity (Soros) | Regime stage and daily invalidation | Zone only (needs a setup agent for timing) | Yes: `failed_test` against the direction |
| Preservation (Jones) | **Risk gate** | Rarely (≥ 5:1) | Yes: `trend_veto`, `rr_below_5`, `event_window`, `drawdown_lock`, `time_stop`, `stale_data` |
| Liquidity (Druckenmiller) | Macro regime | No, until macro data exists | Yes: `regime_divergence`, only when inputs are available (a proxy-only view cannot veto, but is reported) |
| Price action (Brooks) | Entry and stop | **Yes** | Yes: `tight_range` against any intraday entry |
| Momentum (Raschke) | Entry and stop | **Yes** | No (it only proposes or abstains) |

## 4. Council decision procedure (no majority voting)

Applied in order; the first rule that decides, wins.

1. **Data gate.** If the snapshot's candles for the decision timeframes are STALE/UNAVAILABLE,
   or the market is closed → **WAIT** (`reason: data`).
2. **Hard vetoes.** If any agent reports an active veto against a direction, that direction
   is removed. Vetoes are *not* outvoted. A single veto blocks the trade.
3. **Need a concrete trade.** At least one **setup agent** (Brooks or Raschke) must propose
   LONG/SHORT with an entry, a structural stop and a target. No setup → **WAIT**.
4. **Direction conflict.** If the setup agents propose opposite directions → **WAIT**
   (`reason: setup_conflict`).
5. **Regime agreement.** For the proposed direction:
   - any regime agent (Soros, Jones, Druckenmiller with available data) *opposing* it →
     **WAIT** (`reason: regime_conflict`);
   - regime agents neutral or unavailable → allowed, but the output lists them under
     `missing_evidence`.
6. **Correlated agreement.** Agents sharing `features_used` count as one confirmation. A trade
   needs **at least two independent confirmations**: the setup plus at least one agent with a
   disjoint feature set. Otherwise → **WAIT** (`reason: insufficient_independent_evidence`).
7. **Risk check.** The stop and target come from the proposing setup agent. The Council
   recomputes R:R after costs (spread plus slippage from the cost model) and requires the
   *strictest* threshold among the agreeing agents (e.g. Jones 5:1 if Jones is counted as a
   confirmation, otherwise Brooks 2:1). The lot comes from the existing `calcPosition` rule:
   0.01 steps, never above the user's risk %, and "unavailable" instead of rounding up.
8. Otherwise → **LONG / SHORT**, with entry, stop, targets, invalidation, and the full list of
   agreements, disagreements and missing evidence.

### Council output

```json
{
  "council_version": "council-0.1.0+<hash>",
  "decision": "LONG | SHORT | WAIT",
  "decided_by_rule": 5,
  "reason_code": "regime_conflict",
  "summary": "built from codes and values only",
  "agreement": ["price_action", "momentum"],
  "disagreement": [{"agent": "preservation", "veto": "trend_veto", "why": "daily close <close_1d> below SMA200 <sma200_1d>"}],
  "correlated_agreement": [["price_action", "momentum", "shared: ema20_15m"]],
  "missing_evidence": ["macro.real_yield", "macro.dollar_index", "cot.managed_money"],
  "risk": {"entry": null, "stop": null, "targets": [], "rr_after_costs": null, "lot": null},
  "data_quality": {"status": "...", "as_of": {}},
  "agents": {"<agent>": "<AgentReport>"},
  "existing_signal": {"analyze": "WAIT", "engine_open_signal": null}
}
```

`existing_signal` shows the site's current BUY/SELL/WAIT next to the Council's decision **for
comparison only**. The Council never changes it.

*(The numbers in this example are placeholders that show formatting. They are not market
data.)*

## 5. Why majority voting is excluded

With five agents, three agreeing could easily all be price-trend readers built on correlated
features, while the one agent with a real risk objection is outvoted. The procedure above makes
a **single** valid risk objection or invalidated thesis sufficient to block a trade (rules 2
and 5). It also makes **independence** (rule 6), not headcount, the requirement for acting.

## 6. LLM layer (optional)

- Use the War Room pattern: the LLM receives the reports and the Council decision. It may
  write commentary and may only change LONG/SHORT → WAIT, never the reverse, and never a level.
- Numbers it writes are checked against the snapshot. Unverifiable text is dropped.
- The LLM is **not** used to role-play the traders or to put words in their mouths.

## 7. Persistence and exposure (future phase)

- New collections, e.g. `council_runs` (snapshot meta, reports, decision, versions). No
  changes to existing schemas.
- An admin-only endpoint first (`require_admin`), rate-limited like `/ai-analyze`.
- No push notifications and no Premium signal publication until promotion criteria
  (implementation plan, Phase 5) are met **and** the owner approves explicitly.

## 8. Failure modes and safeguards

| Failure | Safeguard |
|---------|-----------|
| Stale or missing data | Data gate (rule 1); `data_quality` on every report |
| Look-ahead in backtests | Closed candles only; macro data with publication-date (vintage) alignment |
| Overfitting thresholds | Parameters fitted in-sample only; out-of-sample run once per frozen version |
| Correlated agents giving false consensus | `features_used` with rule 6 |
| LLM inventing numbers | Number verification; the LLM can only be more cautious |
| Users mistaking it for advice from the named traders | Naming and disclosure (§9) |

## 9. Naming and disclosure

Agents should be presented by **method**, e.g. "Reflexivity analyst (inspired by George Soros's
published theory)", never "George Soros says". The UI must state that the agents are
algorithmic models of publicly documented methods. They are not affiliated with or endorsed by
these people, and they are not investment advice. A legal review of using real names in a paid
product is recommended before any public release.
