# Roadmap

## 0.1: read-only (this version)

Imported session · account · contracts · lines · usage · invoices (list, latest, estimated, download) ·
top-ups · line services · PUK · fiber and router · notifications · `raw` · `doctor` · `config` · `theme`.

## 0.2: validation with real accounts

- Adjust the normalizers with anonymized real responses (risk T8).
- ~~Usage breakdown (`DATA`/`CALLS`/`SMS`, `NATIONAL`/`ROAMING`).~~ Done: `allowances` in `digi usage`.
- `digi watch usage`: alert when less than N GB are left (local polling every ≥ 15 min). **On hold: the session
  lasts 15 minutes** (see below); the design is pending a decision.
- ~~`--format csv` output for invoices.~~ Done: `digi invoices list --format csv` (not yet checked with a real
  postpaid account).

### Can `watch` keep the session alive? (investigated 2026-11-30)

**Conclusion: not without the browser, as far as we know; it is still unknown whether ordinary requests extend it.**

- What expires is the `midigi_bearer` cookie: an `httpOnly` JWT that lasts **exactly 15 minutes** from sign-in
  (`exp − iat` = 900 s in a real session), which matches the sessions seen dying 15–30 minutes after sign-in. DIGI
  rejects the `midigi` cookie alone. The `midigi_device` cookie is another JWT, valid for **60 days**, but by its
  name and claims it seems to identify the device for the sign-in (`/login`, 2FA), which the CLI never calls
  (`RISKS.md`, T2). See `AUTHENTICATION.md`, *How long the session lasts*.
- There is no refresh token or renewal endpoint in Mi DIGI's public JavaScript (`main.*.js`, read once on
  2026-11-30): on any 401 the website signs out and sends you back to the login page (`sessionExpired`). The website
  may still renew `midigi_bearer` from the server with `Set-Cookie` on ordinary answers (invisible to JavaScript),
  but that is **not confirmed**.
- The CLI would lose that renewal anyway: `DigiClient` sends the saved `Cookie` header as is and never stores a
  `Set-Cookie` from DIGI, not even within the same command (checked with a mock transport).
- So a `watch` that asks every ≥ 15 minutes always meets an expired token from its second query on, whatever DIGI
  does.

**What would settle it:** one capture by the account holder, right after `digi auth login`: three ordinary GETs
(minutes 0, 12 and 21), each sending the cookies the previous answer set, noting only the names, attributes and
expiry of the `Set-Cookie` headers (never the values). If minute 21 is accepted, DIGI renews the session on use.

**Options for `watch`** (to be decided; nothing implemented):

1. **Only while the session lives.** Check once at start (and every N ≥ 15 min), read the expiry of
   `midigi_bearer` offline, and exit with code 3 and a clear "the Mi DIGI session has ended (it lasts about 15
   minutes): sign in again with `digi auth login`" on the first 401. Honest, but in practice it is one check.
2. **Keep the session alive** (only if the capture shows that DIGI renews it): store the renewed cookies in
   `session.json` (atomic, with the lock) and ask every 10–12 minutes, below the token's 15 minutes. This breaks
   the "≥ 15 min" rule above and keeps a session alive by machine, which DIGI's terms may not allow (`RISKS.md`,
   L1): the account holder's call. A suspended laptop or a network cut still ends it.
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
