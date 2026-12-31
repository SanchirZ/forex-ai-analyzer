---
name: security-audit
description: Read-only security review of accounts, admin permissions, secrets handling, GitHub Actions, public journal, notification privacy, and API access.
---

# Security audit
Read CLAUDE.md. Default to read-only code and mocked tests; do not probe live users, dump logs, access credential values or modify accounts.
1. Map trust boundaries: public API, account/plan checks, owner/admin endpoints, MongoDB, push, public data branch and GitHub Actions.
2. Verify authentication/authorization, expired/revoked sessions, rate limiting, trusted proxy headers, audit logging, data minimization and failure-closed behavior. Check public output for private open-trade data or unescaped untrusted text.
3. Inspect workflow trigger/actor gates, pinned actions, permission scope, trusted checkout, secret references only, cache encryption and fork restrictions. Treat issue/PR content as untrusted input.
4. Reproduce suspected weaknesses using synthetic inputs and test doubles. Do not exploit production, print secret values, add dependencies, broaden permissions or rotate credentials.
5. Report severity, impact, file/line and minimal remediation/test. Distinguish confirmed finding from lead. Redact sensitive information. Escalate a suspected exposed credential to owner without copying it.
Patch only when separately authorized. Never merge or deploy.
