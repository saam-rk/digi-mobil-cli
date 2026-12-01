# Roadmap

## 0.1: read-only (this version)

Imported session · account · contracts · lines · usage · invoices (list, latest, estimated, download) ·
top-ups · line services · PUK · fiber and router · notifications · `raw` · `doctor` · `config` · `theme`.

## 0.2: validation with real accounts

- Adjust the normalizers with anonymized real responses (risk T8).
- ~~Usage breakdown (`DATA`/`CALLS`/`SMS`, `NATIONAL`/`ROAMING`).~~ Done: `allowances` in `digi usage`.
- `digi watch usage`: alert when less than N GB are left (local polling every ≥ 15 min). Dropped on 2026-11-30
  because a session could not outlive 15 minutes; possible again since sessions can be renewed (see below), not
  built yet. For a one-off check in a script: `digi usage -j | jq '.remaining_gb < 5'` (`COMMANDS.md`, *Examples*).
- ~~`--format csv` output for invoices.~~ Done: `digi invoices list --format csv` (not yet checked with a real
  postpaid account).

### Can a session outlive 15 minutes? (investigated 2026-11-30, solved 2026-12-01)

**Yes: some answers renew it, and the CLI now keeps the renewal** (`AUTHENTICATION.md`, *How long the session
lasts*). A session ends when its `midigi_bearer` cookie expires, 15 minutes after it was issued. The detail of a
mobile line and its services answer with a `Set-Cookie` carrying a new one; `getUserInfo` does not.

How it was found:

- **2026-11-30.** Requests to `getUserInfo` at minutes 10 and 20 got `200` and then `401`, so `watch` was dropped as
  impossible. The website stayed signed in while in use, by a mechanism not found then (the Mi DIGI JavaScript has
  no refresh call).
- **2026-12-01.** `getUserInfo` every 2 minutes, with the CLI's headers and then with a browser's, still got `401`
  at minute 16. A traffic capture of the website by the account holder showed the renewal: `/prepaid-mobiles/{id}`,
  `/getPackageServicesStatus` and `/getContractPackagesDescription` answer every call with a new `midigi_bearer`
  and `midigi_device`. Sending them back, a CLI session asked `/prepaid-mobiles/{id}` every 5 minutes and was still
  accepted 35 minutes after sign-in.
- None of those calls needs the anti-bot headers (`X-C`/`X-S` are only signed on sign-in and registration), so the
  CLI does what the website does without circumventing anything (`RISKS.md`, T2).

Done: the client keeps a renewed `midigi_bearer` / `midigi_device` and saves it; `digi auth refresh`; the app
renews the session while it is used (`keep_alive_minutes`, 60 by default). Still open: check the renewal on a
postpaid line (`/postpaid-mobiles/{id}`), and whether DIGI caps how long a renewed session can last.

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
