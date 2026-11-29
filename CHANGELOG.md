# Changelog

## Unreleased (experiment)

- Interactive app built with Textual: `digi` (in an interactive terminal) or `digi tui`. Sidebar with Home,
  Usage, Invoices (PDF download that never overwrites), Top-ups, Lines, Services & PUK (PUK requested and shown
  only on demand), Fiber, Notifications and Account; sign-in screen with hidden paste and verification.
- One client and one lock for the whole app: requests keep the CLI pacing, never run in parallel and are only
  made when a section is opened or refreshed.
- `skills/digi/SKILL.md`: a skill so Claude Code can answer questions about the account with `digi`.
- `docs/JSON.md`: field-by-field reference of the JSON output, with a test that fails if a field is left out.
- `--raw` and `digi raw` redact secrets and personal data (DNI, email, PUK, uuid, tokens) like the `--verbose` log.
- A `LINE` that points to another kind of product fails with exit 2 instead of being queried as the wrong kind;
  a `default_line` of another kind falls back to the first line of the kind. `digi lines --kind` keeps the `#`
  of the full list.
- Prepaid usage reads the end of the bundle from `estimatedTerminationDate`, since DIGI sends no billing period.

## 0.1.0 · 2026-11-28

First release, read-only.

- Session imported from the browser (`auth login/import/status/logout`), with no password or captcha.
- `home`, `me`, `contracts`, `lines`, `usage`, `invoices list/last/next/download`, `recharges`,
  `services`, `puk`, `fiber`, `notifications`.
- Tools: `doctor`, `raw` (GET with a blocklist), `config`, `theme`, `version`.
- Dual output: Rich with DIGI's palette or stable JSON; errors with exit codes.
- Request pacing, safe retries and secret redaction.
- Documentation: risks, API, architecture, authentication, design, security, roadmap.
