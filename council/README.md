# Elite Trading Council: admin-only shadow mode

Five independent, deterministic analysis agents for XAUUSD and a Council that compares them.
This is **Phase 2** of research/implementation_plan.md.

**What it is not:**
- It is not a signal service. Nothing is published, pushed to users, shown to Premium or traded.
- It is not a performance claim. No backtest result, win rate or profitability is stated anywhere,
  because none has been measured yet (that is Phase 3).
- It is not advice from the people named. The agents are algorithmic models of *publicly
  documented* methods ("inspired by"). They are not affiliated with or endorsed by those people.
  A legal review of the names is recommended before any public use.

## 1. Data flow

```
main.market_signals("xau")  ─┐   (the same cached candles the site uses; read-only)
main.get_price / get_news /  ├─> council.snapshot.from_market()  ──> frozen Snapshot
main.news_status /           │        closed candles only, data status per timeframe,
main.market_closed          ─┘        market-open status from the site's own XAUUSD hours,
                                      missing inputs left missing, content_key
                                               │
              ┌──────────────┬──────────────┬──┴───────────┬──────────────┐
              ▼              ▼              ▼              ▼              ▼
          soros.py        ptj.py    druckenmiller.py   brooks.py     raschke.py
          (regime)      (risk gate)   (macro regime)    (setup)        (setup)
              └──────────────┴──────────────┴──────┬───────┴──────────────┘
                                                   ▼
                                council.council.decide()  (rules 1-7, default WAIT)
                                                   ▼
                  council.store: council_runs / council_snapshots   ──> admin endpoints
```

- **Independence.** Each agent is `analyze(snap)` and receives nothing but the frozen snapshot.
  It has no I/O, no clock (it uses `snap.taken_at`) and no access to other reports. Tests check
  that the signature takes only the snapshot, and that running the agents in any order gives
  identical reports.
- **Frozen snapshot.** The snapshot is a `@dataclass(frozen=True)`. Its candles are tuples of
  read-only mappings.
- **Closed candles only.** An intraday candle is kept only when `t + timeframe <= taken_at`.
- **Data status per timeframe.** Each timeframe is `OK`, `STALE`, `MISSING` or `INSUFFICIENT`, with
  its last close time, age and bar count.
- **Missing inputs stay missing.** Macro inputs and the journal R series have no feed, so they are
  `None` and reported as `DATA UNAVAILABLE`.
- **The engine's signals are kept out of the snapshot.** `existing_signal` in a stored run (the
  engine's newest signal) is recorded next to the Council's result for comparison only. No agent
  can read it.

## 2. Agent output contract (council/report.py)

Every agent returns these fields:

| Field | Meaning |
|-------|---------|
| `agent_id` | e.g. `brooks_inspired` |
| `decision` | `LONG` / `SHORT` / `WAIT` |
| `status` | `VALID` / `DATA_UNAVAILABLE` / `STALE`. Anything but `VALID` forces `WAIT`. |
| `market_regime` | Label built from computed values |
| `thesis` | One or two sentences, numbers from the snapshot only |
| `supporting_evidence`, `contradicting_evidence` | `[{fact, value, source, rule}]` |
| `entry_conditions` | `{type: stop/none, level, timeframe, valid_until, rule}` |
| `invalidation_conditions` | List of conditions |
| `stop_loss_reasoning` | Text |
| `risk_notes` | List |
| `missing_data` | Every missing input, never filled |
| `evidence_level` | Attribution strength and source access, from research/source_registry.md |
| `rule_version` | Agent version plus a hash of every parameter (council/config.py) |
| `snapshot_timestamp` | `snap.taken_at` |

Optional fields: `role`, `veto`, `setup`, `context`, `features_used`, `rules_implemented`,
`rules_disabled`, `sources`, `data_quality` and `disclosure`.

**No confidence or probability field exists.** `validate()` rejects any key containing
"confidence", "probab", "win_rate" or "certainty", anywhere in a report.

## 3. Agents: implemented and disabled rules

Rule IDs refer to research/rule_evidence_matrix.md. Parameters live in council/config.py.

### Soros-inspired: reflexivity (`agents/soros.py`, role: regime)

Status: **VALID**. The macro branch is DATA UNAVAILABLE.

| Rule | Implementation | Status |
|------|----------------|--------|
| C-S1 persistence | Daily close vs SMA50, and the sign of SMA50's 20-day change | candidate |
| C-S2 acceleration | ROC 10/20/40 days, per-day rate increasing | context |
| C-S3 test | Counter-move from the 20-day extreme ≥ **1.5 × daily ATR(14)**. This is a PROPOSED parameter, **not a Soros rule**. | candidate |
| C-S4 passed / failed | New 20-day closing extreme after a test = passed. Daily close beyond the last confirmed swing (pivot width 3) = failed. | candidate (veto) |
| C-S6 no counter-trend | While the trend is intact, veto the counter-trend side | candidate (veto) |
| C-S7 stage labels | near-equilibrium / reinforcing / testing / test passed / failed test (labels are ours) | context |
| C-S5 bias vs fundamentals | — | **disabled**: macro DATA UNAVAILABLE |

It never gives an entry. Vetoes: `failed_test` blocks the trend side, and
`counter_trend_without_failed_test` blocks the other side.

### PTJ-inspired: capital preservation (`agents/ptj.py`, role: risk gate, always WAIT)

| Rule | Implementation | Status |
|------|----------------|--------|
| C-J1 200-day | Daily close vs SMA200 and its 20-day change | **context only, never a veto** |
| C-J2 asymmetry | Nearest confirmed 4H swing above and below. The Council reports 2R / 3R / 5R side by side. | context; **no mandatory 5:1** |
| C-J3 drawdown governor | −3R from the peak halves risk; −6R stops new trades until a new high | candidate; journal R series not wired, so DATA UNAVAILABLE |
| C-J4 event window | High-impact USD event within ±30 min → veto both sides. Calendar stale or unavailable → veto. | **policy** |
| stale data | Decision timeframes not OK → veto | policy |
| C-J5 time stop, C-J6 no averaging | Stated in the risk notes | candidate |

### Druckenmiller-inspired: liquidity (`agents/druckenmiller.py`, role: macro regime)

It requires the policy rate, the 10y real yield, the broad dollar, the Fed balance sheet and CFTC
gold positioning. **None has a feed today**, so the agent always returns `DATA_UNAVAILABLE`,
`WAIT`, lists all five inputs as missing, and has no veto.

- EURUSD is **never** used as a dollar proxy, and never confirms or vetoes anything.
- If real inputs are supplied later, they are reported as context only. I-D1..I-D3 stay disabled
  until they are validated.

### Brooks-inspired: price action (`agents/brooks.py`, role: setup)

It uses closed 15m candles first and 5m second (I-B6).

| Rule | Implementation | Status |
|------|----------------|--------|
| B5 always-in | 3 consecutive closes on one side of EMA20 (our definition) | context |
| I-B1 bar classes | Trend bar body ≥ 50% of range; doji ≤ 25% | interpretation |
| I-B2 barbwire | Median overlap ≥ 70% over 10 bars and ≥ 3 dojis → veto intraday entries | candidate (veto) |
| Trend pullback | Always-in context, pullback to EMA20 within 3 bars, then a with-trend trend bar closing beyond EMA20. This is a first entry, **not H2/L2.** | candidate |
| B6 failed breakout | 20-bar range with ≥ 3 EMA20 crossings. A breakout closes back inside, so fade to the opposite edge. | candidate |
| B3 stop | Signal-bar extreme ± (0.01 + spread 0.35) | candidate |
| B1/B2 trader's equation | Reward/risk after costs ≥ 2.0. No probability is printed. | candidate |
| B4 two reasons | Context plus bar pattern | candidate |
| I-B5 cost filter | Round-trip cost ≤ 15% of the stop | policy |
| Target | Nearest confirmed swing (or the opposite range edge). No structure ahead means no trade. | ours |

**Disabled:**
- B7 second entries (H2/L2): the counting rules are unverified.
- B2-strong (≈1× risk): the book's "strong" criteria are unverified.
- Breakout entries: reported as context only.

### Raschke-inspired: momentum setups (`agents/raschke.py`, role: setup)

It uses closed 15m candles. Every setup is labelled "adapted" (I-R3).

| Rule | Implementation | Status |
|------|----------------|--------|
| R1 3-10 oscillator | SMA(3) − SMA(10), signal line SMA(16). The definition is documented (RAS-02, consistent across sources); the usage rules are not. | evidence only |
| I-R1 regime | ADX(14) ≥ 30 and rising = momentum; < 20 and falling = reversion; in between → WAIT | ours |
| R4 Holy Grail | ADX > 30 and rising; the signal bar touches EMA20 and closes on the trend side; stop entry one tick beyond it; stop beyond the bar; target = the 20-bar extreme (ours) | **EXPERIMENTAL** |
| R5 Turtle Soup | Reversion regime only. New 20-bar extreme with the prior one ≥ 4 bars old; stop entry one tick back inside; stop beyond the new extreme; target = nearest confirmed swing (ours). | **EXPERIMENTAL** |
| I-R2 time stop | 6 closed 15m bars | ours |
| I-R4 scratch | Exit near breakeven if the entry bar closes against the trade | ours |
| Minimum R:R | 1.0 after costs | **policy**: no Raschke threshold is documented |

**Disabled:**
- R6 80-20: the entry rule is unverified.
- R7 The Anti: the parameters conflict between sources.

Holy Grail and Turtle Soup stay experimental until the book text (Street Smarts p. 58 / p. 12
per TOC) is read and Phase 3 tests are done. A Council decision built on them carries
`experimental: true`.

## 4. Council (council/council.py)

There is no majority vote and no count of agreeing agents. The default is WAIT. Rules apply in
order:

1. **Freshness first.** The snapshot's age is measured against the real decision time: the
   wall clock, or an explicit `now` / injected clock in tests and historical replays. It is never
   measured against the snapshot's own time.
   - Older than 120 s → WAIT (`snapshot_stale`); exactly 120 s still counts as fresh.
   - Dated in the future → WAIT (`snapshot_future`).
   - A time that is not a number → WAIT (`snapshot_time_invalid`).
   - The market is closed → WAIT (`market_closed`). Market hours come from `main.market_closed`,
     the site's own rule: the weekend plus gold's daily 17:00–18:00 New York break, with New York
     daylight-saving time via `history._ny_offset`. The Council has no market-hours definition of
     its own, and unknown hours count as closed.
   - 5m, 15m or 1h is not OK → WAIT.
   - A report that breaks the contract, or belongs to another snapshot, is listed under
     `unreliable_inputs` and ignored.
2. **A setup agent must propose.** Brooks or Raschke must give LONG/SHORT with an entry, a stop
   and a target. Regime agents cannot open a trade.
3. **Conflicting setups → WAIT.**
4. **Vetoes.** One veto from a VALID agent blocks the direction, and it cannot be outvoted.
   Vetoes from DATA_UNAVAILABLE agents carry no weight.
5. **Regime invalidation** (Soros failed test against the proposal) → WAIT.
6. **Agreement is reported and never counted.**
   - `agreement.counted_as_confirmation` is always false.
   - `correlated_signals` lists the features shared between agents and the correlations measured
     in Phase 1.1 (Brooks~/analyze 0.65, Soros~PTJ 0.54, Brooks~Raschke 0.23).
7. **Risk, recomputed by the Council.**
   - The stop and target must be on the correct sides of the entry.
   - Reward/risk after the $0.62/oz round-trip cost must be at least the proposer's own threshold
     (Brooks 2.0, Raschke 1.0 policy).
   - The cost must be ≤ 15% of the stop.
   - 2R / 3R / 5R against PTJ's 4H structure are reported and not imposed.
   - `lot` is left to the site's calcPosition rule.

The output also contains `missing_inputs`, `stances`, `vetoes`, `disagreement`, `abstained`,
`data_quality`, `council_version` and `shadow_only: true`.

## 5. Shadow mode, security and storage

- **Endpoints** (main.py). All use `require_admin`, the same check as the War Room: an admin
  account's Bearer token, or `X-Admin-Key` with the existing wrong-key limit.

  | Endpoint | Auth | Audited |
  |----------|------|---------|
  | `GET /council/state` | admin | no |
  | `GET /council/runs?limit=` | admin | no |
  | `GET /council/run?id=` | admin | no |
  | `GET /council/snapshot?key=` | admin | no |
  | `POST /council/run` | admin | yes, `council_run`, write-ahead |
  | `POST /council/switch {"enabled": bool}` | off: any admin. **On: the owner only.** | yes, `council_switch` |

  No public, Premium or user route exists. Anonymous users, normal users, Premium users and wrong
  keys get 401.
- **Kill switch.** The Council runs only when both of these are on:
  - `COUNCIL_SHADOW_ENABLED=1` on the server. The default is off.
  - The database switch `council_meta/switch`. The default is on. Any admin can turn it off at
    once; `run_once` re-checks it after fetching candles.
- **Storage.** Only new collections are used:
  - `council_runs`: `_id` = run key. Holds reports, decision, rule versions, timestamps, snapshot
    meta and the engine signal for comparison.
  - `council_snapshots`: `_id` = snapshot content key; the full frozen snapshot, for reproduction.
  - `council_meta`: the switch.

  No existing collection or schema changes.
- **Duplicate processing.** The run key is a hash of the snapshot content key, the Council
  version and every agent's rule version. The run is claimed by an insert before any agent runs,
  so the same snapshot is processed once. A repeat gets the first run back as `duplicate`.
- **Optional forward-test loop.** With `COUNCIL_SHADOW_AUTO=1` as well (and
  `COUNCIL_SHADOW_EVERY`, default 300 s, minimum 60), a daemon thread runs the Council on each new
  closed-candle state. It never pushes, publishes or trades.
- **No LLM** is called by the Council.

### How to run shadow mode safely (owner)

1. Keep the default (unset), which keeps the Council off, until this branch is reviewed and
   merged by the owner.
2. To try it, set `COUNCIL_SHADOW_ENABLED=1` only. Then call
   `POST /council/run` with the owner token and read the result with `GET /council/runs` and
   `GET /council/run?id=...`.
3. For the 8–12 week forward test, also set `COUNCIL_SHADOW_AUTO=1`.
4. To stop at once: `POST /council/switch {"enabled": false}`, or unset `COUNCIL_SHADOW_ENABLED`.

## 6. Tests

| File | Covers |
|------|--------|
| tests/test_council_agents.py | Snapshot contract (frozen, closed candles only, statuses, content key, no filled inputs); every agent alone; missing and stale data; contradicting evidence; invalidated theses; risk checks; disabled rules |
| tests/test_council_decision.py | Council rules 1–7; a single veto beats agreement; agreement never counted; unreliable reports |
| tests/test_council_shadow.py | Admin-only authorization on every `/council` route; kill switch; separate storage; duplicate prevention; feed failure; no push, War Room, Premium or `/analyze` change |
| tests/test_council_engine_regression.py | `engine.all_signals` matches a golden file made with the unchanged engine. The engine's module state and the input candles are not changed by a Council run. |

**Fixtures** (tests/fixtures/council/) are real XAUUSD windows from the `bt-data` branch
(make_fixtures.py rebuilds them). Patterns built for a single rule (a flat range, a steady daily
rise) are marked SYNTHETIC in the tests. They are never presented as market history.

## 7. Known limitations

- Every source was read as a search summary or a title only (research/source_registry.md). Rule
  details may differ from the books.
- Holy Grail and Turtle Soup are experimental. All thresholds are proposed parameters, not
  validated optima.
- Macro data, a historical economic calendar and the journal R series are not wired in. The
  Druckenmiller agent is therefore always DATA_UNAVAILABLE, and C-J3 is not evaluated.
  `research/council_replay.py` cannot apply C-J4 to history.
- Daily candles in the live snapshot come from the site's own daily feed. The fixtures and the
  replay use UTC days built from 1h candles.
- No outcome, cost-adjusted or out-of-sample performance has been measured.
  `research/council_replay.py` records decisions only; Phase 3 adds outcomes, walk-forward and
  out-of-sample tests.

## 8. Evidence analysts and candidate signal (Shadow Mode)

Full design, data audit, results and promotion criteria: `research/orderflow_volume_profile.md`.

- `council/evidence/`:
  - `data_quality.py`: price usability (veto), volume grade, order-flow availability;
  - `volume_profile.py`: prior complete UTC day POC/VAH/VAL;
  - `order_flow.py`: validated Level 2 only, otherwise DATA_UNAVAILABLE. Order flow is never inferred from candles or the PAXG BBO.
- Every analyst is pure and always decides WAIT. They run inside the shadow runner and are stored as the run's `evidence`. `council.decide` never sees them.
- `council/candidate.py`: pre-registered rules DQ-1, VP-1, VP-2 and OF-1 (disabled). For each fresh engine signal it records the OLD decision and each variant's candidate decision in the new collection `council_candidates`, once per signal. The outcome is added when the engine closes the signal. The engine signal is never changed.
- `council/metrics.py`: computes after costs:
  - win rate;
  - profit factor;
  - expectancy;
  - max drawdown;
  - false signal rate;
  - a bootstrap 95% interval of the expectancy difference.
- `GET /council/candidates?limit=` is admin only and read only. It returns the candidates and forward metrics.
- `research/backtest_orderflow_vp.py`: historical replay and in-sample / out-of-sample test on bt-data. Results are in `research/orderflow_vp_results.json`. No variant met the promotion criteria, so production is unchanged.
