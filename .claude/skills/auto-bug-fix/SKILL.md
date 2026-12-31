---
name: auto-bug-fix
description: Implement an explicitly requested small, reproducible bug fix on an isolated branch, with regression tests and a reviewable PR.
disable-model-invocation: true
---

# Bounded bug fix
Read CLAUDE.md. This is an explicitly invoked workflow, not an autonomous background repair bot.
1. Confirm task scope and current main; inspect related open PRs so you do not duplicate or overwrite work.
2. Reproduce with a failing test or precise evidence. If not reproducible, report that rather than inventing a fix.
3. Change the smallest necessary files. Preserve API contracts, auth, risk rules and unrelated behavior. No destructive actions, dependency upgrades, workflow edits or refactors outside scope.
4. Run targeted tests, then relevant full tests where feasible. Never remove assertions, mark failures skipped, or change expected behavior just to pass CI.
5. If an implementation/PR is authorized, commit on a separate task branch, describe rollback and open a reviewable PR. Otherwise return a patch proposal only.
6. Stop at unresolved failures or ambiguous high-impact choices. Do not merge, deploy, write production data, or alter trading rules.
Output: root cause, changed files, test evidence, commit/PR if created, risks and blockers.
