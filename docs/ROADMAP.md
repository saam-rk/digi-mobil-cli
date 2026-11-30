# Roadmap

## 0.1: read-only (this version)

Imported session · account · contracts · lines · usage · invoices (list, latest, estimated, download) ·
top-ups · line services · PUK · fiber and router · notifications · `raw` · `doctor` · `config` · `theme`.

## 0.2: validation with real accounts

- Adjust the normalizers with anonymized real responses (risk T8).
- ~~Usage breakdown (`DATA`/`CALLS`/`SMS`, `NATIONAL`/`ROAMING`).~~ Done: `allowances` in `digi usage`.
- ~~`digi watch usage`: alert when less than N GB are left (local polling every ≥ 15 min).~~ Dropped: a session
  lasts 15 minutes from sign-in and using it does not extend it, so a watch cannot outlive it (see below). For a
  one-off check in a script: `digi usage -j | jq '.remaining_gb < 5'` (`COMMANDS.md`, *Examples*).
- ~~`--format csv` output for invoices.~~ Done: `digi invoices list --format csv` (not yet checked with a real
  postpaid account).

### Can `watch` keep the session alive? (investigated 2026-11-30)

**Conclusion: the CLI tests are consistent with a 15-minute session, the lifetime of the `midigi_bearer` cookie.
A successful request did not extend the tested session; no renewal mechanism was identified. The website seems to
outlive those 15 minutes while in use, but how it does so is not known.**

What was checked:

- **Cookies.** A session holds three `*.digimobil.es` cookies: `midigi` (uuid and an opaque token), `midigi_bearer`
  (a JWT with `exp − iat` = 15 minutes) and `midigi_device` (a JWT valid for 60 days, which by its name and claims
  seems tied to the device used to sign in). DIGI rejects `midigi` alone. See `AUTHENTICATION.md`.
- **CLI sessions, with the holder's OK.** Requests to `getUserInfo` 10 and 20 minutes after sign-in, twice:
  - minute 10 (`midigi_bearer` still valid): `200`, with no `Set-Cookie`;
  - minute 20, sending the expired `midigi_bearer` as the CLI does: `401`;
  - minute 20, dropping it as the browser does: `401`, and the answer deletes `midigi_bearer` (`Max-Age=0`).

  The gap between requests was 10 minutes both times, so an idle limit of 15 minutes does not explain the 401: the
  request at minute 10 did not extend anything. A session left idle for 90 minutes was also rejected.
- **Idle website (by the account holder).** Signed in, left untouched, reloaded 16 minutes later: signed out.
- **Website in use (by the account holder).** After more than 15 minutes of use it still loaded data, with requests
  carrying `midigi`, `midigi_device` and `Authorization: Bearer` and no `midigi_bearer`. How it stays signed in was not
  found: no `Set-Cookie` was seen renewing anything, and only the first and last characters of `midigi` were compared.
- **Two sessions.** Signing in with `digi auth login` while the website was open left both working.
- **Mi DIGI's main JavaScript bundle** (`main.*.js`, read once; the 13 chunks it loads on demand were not read): no
  refresh token, renewal or keep-alive call. On any 401 the website signs out (`sessionExpired`).
- **The CLI** sends the saved `Cookie` header as is and never stores a `Set-Cookie` (checked with a mock transport).

Finding out what the website does would take a full capture of its traffic around minute 15 (every request and
`Set-Cookie`, and whether the token inside `midigi` changes). If it turns out to use a call protected by the anti-bot
headers, the CLI could not use it anyway (`RISKS.md`, T2).

**Decision (2026-11-30): `watch` is dropped.** The options weighed were:

1. **A bounded watch within the session's 15 minutes.** Two or three checks at most: not worth building.
2. **Keep the session alive** (opt-in, capped at one hour). Not possible: requests from the CLI do not extend it.
3. **A one-shot threshold check** (`digi usage` with a threshold and an exit code). It adds little over the `jq`
   example and still needs a session less than 15 minutes old.

It can come back if DIGI offers a way to renew a session (a refresh token, as other operators do) or if what keeps
the website signed in turns out to be usable without circumventing its protections.

`digi auth status` now reads the expiry of `midigi_bearer` offline and says when the session ends.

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
