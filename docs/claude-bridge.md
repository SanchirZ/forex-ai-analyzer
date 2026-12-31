# Claude Code bridge — setup and verification

This proposal does not activate Claude, add a paid API key, or change production application code. The workflow handles only newly opened owner-authored issues starting with `@claude `. It is disabled until the repository variable `CLAUDE_BRIDGE_ENABLED` is explicitly set to `true`. It requires the subscription OAuth token, not an API key.

1. Verify the official Claude GitHub App is installed for this repository at https://github.com/settings/installations. If absent, install from https://github.com/apps/claude using only this repository. Follow the official setup guide: https://github.com/anthropics/claude-code-action/blob/main/docs/setup.md.
2. In GitHub Settings → Secrets and variables → Actions, check the **name** `CLAUDE_CODE_OAUTH_TOKEN` exists. If not, and the Claude plan supports it, run `claude setup-token` locally and enter the token directly into GitHub as an Actions secret. Never put tokens in code, chat, comments, or logs. OAuth is not a guarantee against usage limits or extra charges; verify account usage/billing settings before enabling.
3. Review and approve this workflow PR. Protect main against direct pushes (including app pushes), require review and CI, and allow no app bypass. The workflow's prompt is not an enforceable security boundary.
4. Only after owner approval, merge the workflow PR (main may auto-deploy); explicitly enable `CLAUDE_BRIDGE_ENABLED=true` in repository Actions variables. Do not enable paid API or extra usage automatically.
5. Create one issue as SanchirZ with title `Claude bridge smoke test` and body `@claude Reply with CLAUDE_BRIDGE_OK. Read-only test: do not change files, commit, merge, deploy, or use external services.` Check the Actions run and Claude's comment independently. A skipped run, branch creation alone, or a green preflight is not proof of a Claude response. If ChatGPT's issue is attributed to a bot or another actor, it must remain blocked; do not allow all bots.
6. Disable by clearing the variable or setting it to false; revoke the OAuth token in Claude/GitHub when no longer needed.

The version pins were resolved from official GitHub v1 and v6 tag references. No full output or reports are published by default. GitHub App permissions and authentication must be verified after access is granted; no live invocation has been performed.
