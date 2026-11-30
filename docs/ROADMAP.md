# Roadmap

## 0.1: read-only (this version)

Imported session · account · contracts · lines · usage · invoices (list, latest, estimated, download) ·
top-ups · line services · PUK · fiber and router · notifications · `raw` · `doctor` · `config` · `theme`.

## 0.2: validation with real accounts

- Adjust the normalizers with anonymized real responses (risk T8).
- ~~Usage breakdown (`DATA`/`CALLS`/`SMS`, `NATIONAL`/`ROAMING`).~~ Done: `allowances` in `digi usage`.
- `digi watch usage`: alert when less than N GB are left (local polling every ≥ 15 min). **On hold: CLI sessions
  end within 15–30 minutes for a reason not yet known** (see below); the design is pending a decision.
- ~~`--format csv` output for invoices.~~ Done: `digi invoices list --format csv` (not yet checked with a real
  postpaid account).

### Can `watch` keep the session alive? (investigated 2026-11-30)

**Conclusion: unknown yet. There is no renewal mechanism to call, but the website's own session outlives 15
minutes, so the CLI's short sessions have another cause.**

What was checked:

- **Cookies.** A session holds three `*.digimobil.es` cookies: `midigi` (uuid and an opaque token), `midigi_bearer`
  (a JWT with `exp − iat` = 15 minutes) and `midigi_device` (a JWT valid for 60 days, which by its name and claims
  seems tied to the device used to sign in). DIGI rejects `midigi` alone. See `AUTHENTICATION.md`.
- **Website (Firefox, by the account holder).** After more than 15 minutes of use the website still loads data. Its
  requests to the API carry only `midigi`, `midigi_device` and `Authorization: Bearer`: `midigi_bearer` is no longer
  in the browser, and no answer seen carried a `Set-Cookie` that renews it. So `midigi_bearer`'s 15 minutes are
  **not** the session's lifetime.
- **CLI session 90 minutes after sign-in** (three GETs, with the holder's OK): `401` both with `midigi_bearer`
  (as the CLI sends it) and without it. Dropping the expired cookie is not enough to revive a dead session. Each 401
  came with a `Set-Cookie: midigi_bearer` (attributes not recorded; probably clearing it).
- **Mi DIGI's main JavaScript bundle** (`main.*.js`, read once; the 13 chunks it loads on demand were not read): no
  refresh token, renewal or keep-alive call, no inactivity timer and no mention of `midigi_bearer`. On any 401 the
  website signs out (`sessionExpired`).
- **The CLI** sends the saved `Cookie` header as is and never stores a `Set-Cookie` (checked with a mock transport).

Hypotheses still open: (a) the server ends a session after some minutes **without use** (the website was in use; the
CLI session sat idle), or (b) a **new sign-in elsewhere** (the website, the app) ends the older session.

**What would settle it**, by the account holder, without automated polling:

1. **Idle test.** Leave the website's tab untouched for 30 minutes, then open a section that loads data. If it signs
   you out, sessions end when idle (a); if not, idle time alone does not end them.
2. **Second sign-in test.** With the website open and working, run `digi auth login`. Then load a section on the
   website, and run `digi auth status --check`. If either one is now rejected, a new sign-in ends the previous
   session (b).

**Options for `watch`** (to be decided; nothing implemented):

1. **Only while the session lives.** Check every N ≥ 15 min and exit with code 3 and a clear "the Mi DIGI session
   has ended: sign in again with `digi auth login`" on the first 401. Its usefulness depends on how long sessions
   turn out to last.
2. **Keep the session alive** (only if test 1 shows that sessions end when idle): ask often enough to keep it in
   use, and store any cookie DIGI renews in `session.json` (atomic, with the lock). It may break the "≥ 15 min" rule
   above and keeps a session alive by machine, which DIGI's terms may not allow (`RISKS.md`, L1): the account
   holder's call. A suspended laptop, a network cut or a sign-in elsewhere (if test 2 says so) still ends it.
3. **No loop.** Drop `watch` and offer a one-shot check (`digi usage` with a threshold and an exit code) for
   scripts, run right after signing in or from the app while it is open.

## 0.3: writes with safeguards (to be decided)

Only if there is demand and after reviewing the terms of use again. Every action:

- requires `--yes` (it is not confirmed with a prompt when there is no TTY);
- has `--dry-run`, which shows the exact request without sending it;
- is **never retried**; if the result is uncertain, the CLI says so and asks you to check on the website;
- is recorded in a local audit log (`actions.log`, no secrets).

Candidates, from lowest to highest risk:

1. `alias set`: rename a line or a contract.
2. `services set voicemail|call-waiting|commercial-block on|off`.
3. `extras add`: add a GB bundle (it has a cost: it asks for price confirmation).
4. `tariff change`: change plan (it has a cost and billing effects).

**Never**: changes of IBAN, address, password or email, payments, card top-ups, eSIM or cancellations.
