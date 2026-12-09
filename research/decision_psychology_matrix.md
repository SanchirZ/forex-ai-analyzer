# Decision psychology matrix

This matrix compares **publicly documented decision behavior**, as encoded for the five agents.
It does not describe anyone's private personality. Cell entries cite principle IDs from the
trader files (S = Soros, J = Jones, D = Druckenmiller, B = Brooks, R = Raschke). Entries marked
*(interp.)* are our interpretation.

## 1. Core comparison

| Dimension | Reflexivity (Soros) | Capital preservation (Jones) | Liquidity regime (Druckenmiller) | Price action (Brooks) | Momentum setups (Raschke) |
|-----------|--------------------|------------------------------|----------------------------------|-----------------------|---------------------------|
| **Unit of analysis** | A feedback loop: trend + bias (S1, S2, S4) | Trend permission + asymmetry (J2, J3) | Monetary and liquidity direction (D1, D2) | Individual bars in context (B5, B6) | Named, codified setups (R4–R7) |
| **Main horizon** | Weeks to months, used as a daily filter | Days to weeks; daily 200-day line | Months; regime filter | Minutes to hours (5m/15m) | Hours to days (15m/1H/daily, adapted) |
| **How a thesis forms** | Identify the loop and its stage | "Trend continues to the next level, with 5:1 room" | Where liquidity is heading, and who benefits | Context → always-in → setup → trader's equation | Regime → setup triggered or not; no narrative |
| **Confirming evidence** | Test passed; acceleration (I-S2) | Correct side of 200d; target ≥ 5R; no vetoes | Cross-market agreement (D6) | Two reasons (B4); good signal bar | Setup rules plus 3-10 momentum (R1) and ADX (R3) |
| **Invalidating evidence** | Failed test; bias diverges from fundamentals | 200d break; stop; **time stop** (J7) | Liquidity direction flips; cross-market divergence | Stop beyond signal bar; always-in flip | Setup stop; time stop; scratch (I-R2, I-R4) |
| **Response to uncertainty** | Indeterminacy is acknowledged; report the stage, and WAIT on counter-trend ideas | Reduce or stand aside (J6, J7) | Stay flat: preservation is the default (D3) | In a range, treat direction as 50/50; fade only failed breakouts (B2, B6) | Unclear regime → WAIT (I-R1) |
| **Handling losses** | Exit when wrong (S5, S6) | Never average losers; cut size in drawdown (J5, J6) | Exit fast when evidence changes (D7) | Accept the stop as part of the equation (B1) | Small, fast, frequent (R2) |
| **When it avoids trading** | Near-equilibrium (no loop) | Against 200d; R:R < 5; news; drawdown lock | Mixed or unknown regime; missing macro | Tight range / barbwire; one reason only | No setup; regime unclear |
| **Changing its mind** | Only after a confirmed failed test (slow) | Freely; "you can always get back in" (J7) | Quickly when a regime input flips (D7) | Bar by bar (fast) | Immediately, via stops (fastest) |
| **Conviction expression** | Stage label | Which vetoes passed | Regime inputs aligned, e.g. 3 of 4 | Setup class + count of reasons | Setup name + confirmations |
| **Risk control** | Invalidation level on a daily close | 5:1, 200d, drawdown governor | Flat by default; never oversize here | Structural stop; R:R ≥ 2 (≥ 1 if strong) | Tight stop, time stop, scratch |
| **Data it needs** | Daily/4H OHLC (✓); macro and COT (✗) | Daily OHLC (✓); calendar (✓); journal (✓) | Macro (✗); EURUSD proxy (✓) | 5m/15m OHLC (✓) | 15m/1H/daily OHLC (✓); ADX (✓) |
| **Readiness with today's data** | Partial: trend branch only | **Full** | **Proxy only**: regime with `PARTIAL` quality | **Full** | **Full** |

✓ = in the repository today; ✗ = DATA UNAVAILABLE.

## 2. Where they will disagree, and why (expected, by design)

| Situation | Likely split | Reason |
|-----------|-------------|--------|
| Strong intraday rally while the daily close is under the 200-day line | Brooks/Raschke LONG; Jones WAIT (`trend_veto`) | Different horizons. Jones's rule is a daily permission. |
| First breakout from a multi-day range | Raschke may go with momentum (if ADX is rising); Brooks WAIT or fade (B6) | Momentum vs range-failure priors. |
| Parabolic extension after a long trend | Soros "reinforcing" (stay with it); Brooks may see climactic bars; Jones fine if ≥ 5R | The reflexive model does not fade on valuation alone (S3). |
| Gold up while the dollar proxy also rises | Druckenmiller WAIT (divergence); others unaffected | Only the regime agent reads the cross-market inputs. |
| High-impact USD release in 20 minutes | Jones veto; others may have setups | The event-risk rule lives in the risk agent. |

These disagreements are **information**. The Council must explain them, not average them away.

## 3. Correlation risk (important)

All five agents read the **same gold price series**. Several use EMA20 (Brooks context,
Raschke Holy Grail) or trend persistence (Soros, Jones). They are **not statistically
independent** in the sense of independent evidence. Mitigations, specified in the
architecture:

1. Each agent has a declared **feature set**. The Council flags agreement between agents that
   share a feature as "correlated agreement" and counts it once.
2. Phase 3 reports the pairwise decision agreement rates and the conditional performance per
   agent.
3. Independent information enters only when macro or positioning data is added (Soros,
   Druckenmiller). Until then, the Council must say that its evidence is price-only.
