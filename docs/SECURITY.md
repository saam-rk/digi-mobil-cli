# Security

## Threat model

| Asset | Threat | Control |
|-------|--------|---------|
| Session token and cookies | Another process or user reads them from disk | `0600` on Linux/macOS; on Windows no change: the file inherits the profile folder's permissions (your user, `SYSTEM`, `Administrators`; see `AUTHENTICATION.md`). `DIGI_TOKEN` to avoid touching disk, `auth logout` |
| Session token and cookies | They leak in logs, screenshots or issues | Redaction by field name in `--verbose` (`token`, `cookie`, `authorization`…); `auth status` masks it; it is never printed |
| Session token and cookies | They are sent to a host that is not DIGI's | Validated host: only `*.digimobil.es` over HTTPS |
| Session token and cookies | The sign-in window exposes them | Consent first; new temporary profile (never your usual one); only `*.digimobil.es` cookies are kept; DevTools on `127.0.0.1` only while the window is open; window closed and profile deleted afterwards; nothing it sends is logged |
| Your browser data | The sign-in window reads your usual profile | It never does: the window always gets a fresh `--user-data-dir` in a temporary folder |
| Personal data | It ends up in the repo or in an issue | Synthetic fixtures, `.gitignore`, DNI masked by default |
| Account | Unwanted actions (AI agents) | No write commands in 0.1 |
| Account | Lockout for suspicious activity | No automatic login; 350 ms pacing between requests; no parallelism |

## What is redacted

In any debug output the following are replaced with `«redacted»`:
`Authorization`, `Cookie`, `Set-Cookie`, `token`, `password`, `documentNumber`, `iban`, `email`, `puk`, `uuid`,
surnames and the account holder (`lastName1`, `lastName2`, `titular`), contact phone, addresses (`billingAddress`…),
and internal ids (`clientId`, `idSubscriber`, `subscriberId`, `deviceJoin`, the top-up `localref`).

Your line numbers (`phoneNumber`, `msisdn`), the first name (`name`) and the top-up code (`number`) are **not**
redacted: they are also part of the normal output. Review `--raw` and `--json` output before sharing it.

## Good practices for the user

- Prefer `digi auth login` (sign-in window): nothing is copied by hand. On a machine where you do not trust the
  other running programs, use `digi auth login --paste` instead (see `AUTHENTICATION.md`, "Limits").
- Use `digi auth import` in interactive mode, not `--cookie "…"`, so it does not stay in your history.
- If you share the `--json` output in an issue, review it first: it may contain your line numbers.
- Run `digi auth logout` and sign out on the website when you finish on a shared machine.
- Turn on your system's disk encryption.

## Reporting a vulnerability

Open a private *security advisory* on GitHub. Do **not** put tokens or personal data in public issues.
