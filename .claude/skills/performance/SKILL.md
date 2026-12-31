---
name: performance
description: Profile frontend, API/cache latency, background jobs, and Render resource usage without enabling billing or generating production load.
---

# Performance
Read CLAUDE.md. Establish a baseline before optimizing; report environment, sample size, p50/p95, errors, and cold vs warm measurements when available.
- Inspect main.py caching, locks/timeouts/backoff, history pagination, push/War Room jobs, and frontend polling/WebSocket/render loops. Identify duplicate requests, unbounded memory/DB writes and retry storms.
- Use local/fake-backend measurements first. Limit public health checks to normal read-only requests; do not load-test production or use external paid monitoring.
- Inspect free-tier constraints from current verified configuration; do not infer actual quota, uptime, cost or resource usage from source alone.
- Propose bounded changes with cache/freshness, auth and signal parity tests. Never trade correctness for speed. Keep optional background workers disabled unless separately approved.
Report baseline and after measurements or N/A, change, regression risk and resource impact. No paid plans, secret reads, deployment or production setting changes.
