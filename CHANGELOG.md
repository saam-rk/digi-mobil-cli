# Changelog

## 0.1.0 · 2026-11-28

First release, read-only.

- Session imported from the browser (`auth login/import/status/logout`), with no password or captcha.
- `home`, `me`, `contracts`, `lines`, `usage`, `invoices list/last/next/download`, `recharges`,
  `services`, `puk`, `fiber`, `notifications`.
- Tools: `doctor`, `raw` (GET with a blocklist), `config`, `theme`, `version`.
- Dual output: Rich with DIGI's palette or stable JSON; errors with exit codes.
- Request pacing, safe retries and secret redaction.
- Documentation: risks, API, architecture, authentication, design, security, roadmap.
