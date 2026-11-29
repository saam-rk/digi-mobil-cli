# Security

## Threat model

| Asset | Threat | Control |
|-------|--------|---------|
| Session token and cookies | Another process or user reads them from disk | `0600`, profile directory, `DIGI_TOKEN` to avoid touching disk, `auth logout` |
| Session token and cookies | They leak in logs, screenshots or issues | Redaction by field name in `--verbose` (`token`, `cookie`, `authorization`…); `auth status` masks it; it is never printed |
| Session token and cookies | They are sent to a host that is not DIGI's | Validated host: only `*.digimobil.es` over HTTPS |
| Personal data | It ends up in the repo or in an issue | Synthetic fixtures, `.gitignore`, DNI masked by default |
| Account | Unwanted actions (AI agents) | No write commands in 0.1 |
| Account | Lockout for suspicious activity | No automatic login; 350 ms pacing between requests; no parallelism |

## What is redacted

In any debug output the following are replaced with `«redacted»`:
`Authorization`, `Cookie`, `Set-Cookie`, `token`, `password`, `documentNumber`, `iban`, `email`, `puk`, `uuid`.

## Good practices for the user

- Use `digi auth import` in interactive mode, not `--cookie "…"`, so it does not stay in your history.
- If you share the `--json` output in an issue, review it first: it may contain your line numbers.
- Run `digi auth logout` and sign out on the website when you finish on a shared machine.
- Turn on your system's disk encryption.

## Reporting a vulnerability

Open a private *security advisory* on GitHub. Do **not** put tokens or personal data in public issues.
