# Decision psychology matrix (revised in Phase 1.1)

This matrix covers **publicly documented decision behavior** as encoded for the five agents. It
is not a description of anyone's private personality.

- Principle IDs refer to the trader files: S = Soros, J = Jones, D = Druckenmiller, B = Brooks,
  R = Raschke.
- *(interp.)* marks our interpretation.
- Rule-level evidence is in `rule_evidence_matrix.md`.

## 1. Core comparison

| Dimension | Reflexivity (Soros) | Capital preservation (Jones) | Liquidity regime (Druckenmiller) | Price action (Brooks) | Momentum setups (Raschke) |
|-----------|--------------------|------------------------------|----------------------------------|-----------------------|---------------------------|
| **Unit of analysis** | Feedback loop: trend + bias (S1, S2, S4) | Defense of *other agents'* proposals (J1, J4–J7) | Liquidity direction (D1, D2) | Bars in context (B1, B6) | Codified setups (R4, R5) |
| **Documented horizon** | Weeks–months | Mixed; the 200-day remark is a daily/long-term statement | Months (18–24 months is a commonly quoted figure; **not verified** in our sources) | Intraday bars | Daily bars (as published) |
| **Use for intraday gold** | Daily context label only | Risk gate | **None until macro data exists** | Entries (15m preferred; 5m cost-limited) | Entries (adapted from daily; untested) |
| **How a thesis forms** | Loop and stage (stages *interp.*) | Evaluates exit plan and asymmetry | Liquidity → beneficiaries | Context → setup → trader's equation | Regime → setup trigger |
| **Confirming evidence** | Test passed *(interp.)* | Exit defined; asymmetry ≥ the threshold Phase 3 selects | Cross-market agreement (inputs unavailable) | Two reasons; R:R ≥ 2 after costs | Setup rules + 3-10 momentum |
| **Invalidating evidence** | Failed test *(interp.)* | Stop; time stop (J7) | Regime flip | Stop beyond the signal bar | Setup stop; time stop *(interp.)* |
| **Response to uncertainty** | Report the stage; no counter-trend | Reduce or WAIT (J6, J7) | Flat (D3); **WAIT when inputs are unavailable** | Range = neutral (B6) | WAIT in an unclear regime *(interp.)* |
| **Handling losses** | Exit when wrong (S5) | No averaging; cut size in drawdown (J5, J6) | Exit fast (D7, Low) | Stop is part of the equation (B1) | Small and fast (R2) |
| **When it avoids trading** | No loop | Drawdown lock; event window *(policy)*; stale data | Missing or mixed macro | Barbwire; one reason; cost > 15% of the stop | No verified setup |
| **Changing its mind** | After a confirmed failed test *(interp.)* | Freely (J7) | Quickly (D7, Low) | Bar by bar | Via stops |
| **Conviction expression** | Stage label | Checks passed | Inputs aligned out of inputs available | Count of reasons | Setup name |
| **Readiness with today's data** | Partial (price-only regime) | Ready (frequency measured) | **Not ready: always WAIT / UNAVAILABLE** | Ready (cost caveat) | Ready for definitions; R6/R7 not verified |

## 2. Expected disagreements and what they mean

| Situation | Split | Interpretation |
|-----------|-------|----------------|
| Intraday rally while the daily close is under the 200-day line | Brooks/Raschke LONG; Jones reports `below_200d` as **context** | Different horizons. After Phase 1.1 this is not a veto unless Phase 3 justifies it. |
| First breakout from a range | Raschke may follow momentum; Brooks fades only after a failed breakout | Different priors about breakouts. Genuinely different methods. |
| Gold and EURUSD both rising | **No Druckenmiller view** (macro DATA UNAVAILABLE) | Phase 1 listed this as a divergence veto. Removed: EURUSD is not a dollar substitute. |
| High-impact release in 20 min | Jones event-window block (policy) | Not backtestable without a historical calendar. |

## 3. Independence: measured, not assumed (DATA-01)

All five agents read **the same gold price series**. Using different indicators does not make
the evidence independent. Phase 1.1 measured simple price-only proxies on 103,184 closed 15m
bars (2022-09 → 2026-11). The proxies are stand-ins: the agents do not exist yet.

| Pair | Correlation | Same side when both have a side | What it means |
|------|------------|--------------------------------|---------------|
| Brooks proxy ~ `/analyze` rule | **0.65** | **100%** | Same EMA20 information. Agreement adds nothing. |
| Soros proxy ~ Jones proxy (both daily) | **0.54** | 84.2% | Two daily-trend descriptors of the same series. |
| Brooks proxy ~ Raschke proxy | 0.23 | 63.6% | Partially shared short-term momentum. |
| Raschke proxy ~ `/analyze` | 0.18 | 64.0% | Weakly shared. |
| Any daily proxy ~ any intraday proxy | −0.003 … 0.05 | ≈ 50–54% | **Uncorrelated because they describe different horizons**, not because they bring distinct evidence about the same trade. |

**Conclusion:** low correlation between a daily regime proxy and an intraday trigger is *not*
evidence that "two confirmations" carry more information about the trade's outcome. Whether
agreement between agents improves results can only be established by **conditional
out-of-sample tests** (Phase 3). Until then the Council must not treat multi-agent agreement as
stronger evidence. See `phase_1_1_audit.md` §6 and the revised architecture.
