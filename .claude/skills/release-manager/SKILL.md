---
name: release-manager
description: Prepare a release readiness report for exact PR heads, CI, integration risks, deployment prerequisites, and rollback; requires explicit invocation.
disable-model-invocation: true
---

# Release readiness
Read CLAUDE.md. This skill prepares a release report; it does not authorize a release.
1. Inventory current main, open/draft PRs, dependencies, exact head SHAs, review outcomes and CI. Verify the proposed diff against latest main; recheck after any new commit/base integration.
2. Require passing relevant Python/browser checks without hidden skips, verified review, no unresolved high-severity findings, no secrets or unrelated changes, and a rollback commit/plan. Document any missing real iPhone, XM, live feed or resource validation.
3. Confirm production defaults, no unapproved strategy promotion, no paid service, no shadow/on switch, no unexpected background work. Separate code merge, automatic deploy, and enabling features as distinct actions.
4. Present a release decision to the owner with exact PRs/SHAs, rollout/rollback steps and checks. Any main push, merge, deploy, settings change or order execution is outside this skill and requires separate explicit authorization; the Claude bridge may never do these.
5. After an authorized human release, verify reported public health/version and read-only smoke checks where accessible, not just CI. Report N/A where access is missing.
Output READY / BLOCKED / PARTIAL with evidence, blockers, rollback and remaining verification. Never claim production is deployed merely because a PR merged.
