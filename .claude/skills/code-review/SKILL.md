---
name: code-review
description: Independently review a pull request or diff for correctness, regression risks, test coverage, security, and unchanged production behavior.
---

# Repository code review
Read CLAUDE.md. Read current base and exact head SHA, changed filenames, diff and affected callers. Do not rely only on a PR description.
- Review behavior, edge cases, API compatibility, data freshness, financial correctness, auth/privacy, failure paths and resource impact. Compare against main including newer merged features.
- Check tests are meaningful, cover the claimed regression, and actually ran on the reviewed SHA. Inspect CI outcome and skipped tests; a green run on an older head is not evidence.
- Check for out-of-scope changes, hidden flags, credential leaks, fake performance claims, and unintended production writes. No broad approvals based on partial review.
- Prioritize blocking findings with file/function/line, reproduction, consequence and minimal fix. Mark uncertain leads separately.
Return PASS only for the scope actually reviewed, or BLOCKED with findings. State exact head SHA, reviewed files, checks and unverified scope. Read-only unless a separate fix is requested. Never approve/merge/deploy on the owner's behalf.
