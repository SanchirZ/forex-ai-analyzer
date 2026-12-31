---
name: signal-accuracy
description: Audit XAUUSD BUY/SELL/WAIT, Premium signals, indicator calculations, closed-candle finality, repainting, and signal regressions.
---

# Signal accuracy
Read CLAUDE.md first. Audit before editing.
1. Trace /analyze in main.py separately from Premium engine.py, alert journal, push and War Room. Identify the exact rule, timeframe, data provenance, and commit. Do not conflate a directional reading with a trade entry.
2. Check EMA, RSI, MACD, ADX, higher-timeframe closure, session/DST, gap and freshness rules. Compare independent indicator fixtures. Never use future candles or label a forming candle confirmed.
3. Use truncation tests and deterministic fixtures to compare identical inputs before/after. Test stale/missing/invalid data, conflicting timeframes, and timestamp boundaries. Report any changed signal eligibility, entry/SL/TP or alert behavior explicitly.
4. For performance claims use forex-strategy-research. Synthetic data validates mechanics only; proxy data is not XM; no invented win rate/confidence.
5. Propose a minimal patch with regression tests on a separate branch only when requested. Live rule changes, thresholds, research flags and production feed switches require separate owner approval.
Report: finding, file/function, reproduction, expected vs actual, test result, live impact, remaining uncertainty.
