# Roadmap

## 0.1: read-only (this version)

Imported session · account · contracts · lines · usage · invoices (list, latest, estimated, download) ·
top-ups · line services · PUK · fiber and router · notifications · `raw` · `doctor` · `config` · `theme`.

## 0.2: validation with real accounts

- Adjust the normalizers with anonymized real responses (risk T8).
- ~~Usage breakdown (`DATA`/`CALLS`/`SMS`, `NATIONAL`/`ROAMING`).~~ Done: `allowances` in `digi usage`.
- `digi watch usage`: alert when less than N GB are left (local polling every ≥ 15 min). **On hold: a Mi DIGI session
  ends after about 15 minutes without use** (see below); the design is pending a decision.
- ~~`--format csv` output for invoices.~~ Done: `digi invoices list --format csv` (not yet checked with a real
  postpaid account).

### Can `watch` keep the session alive? (investigated 2026-11-30)

**Conclusion: the session ends after about 15 minutes without use, and use extends it on DIGI's side. There is
nothing to call to renew it; the only way to keep it is to keep using it.**

What was checked:

- **Cookies.** A session holds three `*.digimobil.es` cookies: `midigi` (uuid and an opaque token), `midigi_bearer`
  (a JWT with `exp − iat` = 15 minutes) and `midigi_device` (a JWT valid for 60 days, which by its name and claims
  seems tied to the device used to sign in). DIGI rejects `midigi` alone. See `AUTHENTICATION.md`.
- **Idle website (by the account holder).** Signed in, left untouched, reloaded 16 minutes later: signed out.
- **Website in use.** After more than 15 minutes of use it still loads data. Its requests carry only `midigi`,
  `midigi_device` and `Authorization: Bearer`, all unchanged: `midigi_bearer` is no longer in the browser and no
  answer seen carried a `Set-Cookie` that renews anything. So the renewal happens on DIGI's server, on use.
- **Two sessions.** Signing in with `digi auth login` while the website was open left both working: a new sign-in
  does not end the older one.
- **CLI session 90 minutes after sign-in, idle** (three GETs, with the holder's OK): `401` both with and without
  `midigi_bearer`. Consistent with the idle timeout.
- **Mi DIGI's main JavaScript bundle** (`main.*.js`, read once; the 13 chunks it loads on demand were not read): no
  refresh token, renewal or keep-alive call. On any 401 the website signs out (`sessionExpired`).
- **The CLI** sends the saved `Cookie` header as is and never stores a `Set-Cookie` (checked with a mock transport).
  Since the website's renewal needs no new cookie, this probably does not matter.

Not confirmed yet: that requests from the CLI extend the session the way the website's do (they carry the same
cookies and token, so they probably do), and the exact idle limit (between a few and 16 minutes; 15 would match
`midigi_bearer`).

**Options for `watch`** (to be decided; nothing implemented):

1. **Only while the session lives.** Check every N ≥ 15 min and exit with code 3 and a clear "the Mi DIGI session
   has ended: sign in again with `digi auth login`" on the first 401. With a 15-minute idle limit the session dies
   between two checks, so in practice it is one check: not worth building.
2. **Keep the session alive.** Ask every 10 minutes or so, below the idle limit, so the session never sits idle;
   exit with code 3 on the first 401. It breaks the "≥ 15 min" rule above and keeps a session alive by machine,
   which DIGI's terms may not allow (`RISKS.md`, L1): the account holder's call. A suspended laptop or a network cut
   still ends it. Before building it, confirm with the holder's OK that CLI requests extend the session (sign in,
   then one request every 10 minutes for 30 minutes).
3. **No loop.** Drop `watch` and offer a one-shot check (`digi usage` with a threshold and an exit code) for
   scripts, run soon after signing in or from the app while it is open.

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
