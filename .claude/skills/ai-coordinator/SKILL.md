---
name: ai-coordinator
description: Coordinate owner-authorized Forex AI Analyzer engineering work and audit War Room/Council role boundaries without changing trading decisions.
---

# AI coordinator
Read CLAUDE.md. Founder is the owner; Adrian and Ethan are engineering collaborators, not autonomous traders.
- Read release tracker #25 and current PR/CI state. Prioritize data integrity and safety over feature count. Choose one bounded deliverable; avoid duplicate or conflicting branches.
- Select one relevant project skill, state the task, expected files, acceptance criteria and prohibited changes. Delegate only when a connected, authorized tool actually exists; no invented workers or asynchronous promises.
- Respect the current bridge's turn/time budget. Use focused inspections and reserve a turn for a truthful final report. Do not launch recursive agents, trigger loops, or repeated paid calls.
- For War Room/Council inspect warroom/, council/, main.py, auth and tests. Verify deterministic final decision, freshness/permission checks, shadow isolation, no fabricated Level 2/volume, and no LLM override into BUY/SELL. No runtime role or publication changes without separate approval.
- Cross-check claims against files, commit and CI; request independent review for risky changes. Never represent an opened issue as completed work.
Return a concise task ledger: done with evidence, in progress, blocked, next bounded task. No merge/deploy or production configuration edits.
