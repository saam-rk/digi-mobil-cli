# JSON output reference

What each command prints with `--json` (or whenever stdout is not a terminal). It is written for scripts and AI
agents: it tells you which field answers which question and where the traps are.

The examples come from the synthetic fixtures in `tests/fixtures/`, not from a real account.

## General rules

- `digi demo` and `digi tui` open the interactive app and require a terminal. Without one they exit with code 2.
- **stdout** carries only the result; **stderr** carries errors (as JSON). With `--verbose`, stderr also gets
  the request log, which is not JSON.
- Fields are always present. A value DIGI did not send is `null` (masked fields such as `document` are `""`);
  it is never dropped from the object.
- Dates are ISO strings: `YYYY-MM-DD` for days, `YYYY-MM-DDTHH:MM:SS+00:00` for timestamps (UTC).
- Money is a number in euros (`*_eur`). Data is a number in GB (`*_gb`; MB and KB are converted).
- Masked values (DNI/NIE, PUK, uuid, token) start with `•` characters and keep only the last digits.
- `--raw` includes the source data in models that have a `raw` field. Recognized sensitive fields (such as
  `documentNumber`, `email`, `puk`, `uuid` and `token`) are replaced with `«redacted»`, even when the field holds
  a whole object. The rest is not anonymized: names, addresses and phone numbers may remain.
- The normalizers were built against synthetic responses and will be adjusted with real accounts (see
  `ROADMAP.md`, 0.2). Expect new fields; this file and its test change with them.

## Errors

For errors raised by a command, stdout is empty, the exit code is non-zero and stderr carries one JSON line.
Argument-parser errors (such as unknown options or out-of-range values) instead print usage text on stderr (exit 2). Two exceptions report
through stdout and the exit code instead: `digi auth status` (exit 3, `logged_in: false`) and `digi doctor`
(exit 1, its list of checks).

```json
{"error": {"code": "auth_expired", "message": "The Mi DIGI session has expired.", "exit_code": 3, "hint": "Sign in again on the website and run: digi auth login"}}
```

| Field | Type | Meaning |
|-------|------|---------|
| `error.code` | string | Stable identifier: `error`, `usage`, `auth_missing`, `auth_expired`, `not_found`, `upstream`, `network`, `api_changed`, `blocked`; `digi auth login` can also give `auth_timeout`, `cancelled` and `browser_unavailable` |
| `error.message` | string | Human-readable description |
| `error.exit_code` | int | Same as the process exit code |
| `error.hint` | string | Optional. What to do next |
| `error.details` | object | Optional. Extra context (for example the HTTP status) |

| Exit | `code` | What to do |
|-----:|--------|------------|
| 1 | `error` | Unclassified. Report the message |
| 1 | `browser_unavailable` | `auth login` could not start or follow the sign-in window. Paste the session instead |
| 2 | `usage` | Wrong arguments, a line selector that matches several lines, or a line of the wrong kind |
| 3 | `auth_missing` / `auth_expired` | The person must run `digi auth login` in their own terminal |
| 3 | `auth_timeout` | `auth login`: nobody finished signing in in the window in time. The saved session is unchanged. A `warning:` line on stderr before the JSON means the temporary profile could not be deleted |
| 4 | `not_found` | No such line, contract or invoice (also: invoices of a prepaid contract) |
| 5 | `upstream` | DIGI returned an error. Try later |
| 6 | `network` | No connection, DNS or timeout |
| 7 | `api_changed` | DIGI's response has an unexpected shape |
| 8 | `blocked` | 403, 429 or captcha. Stop: do not retry. `details.retry_after_s`, when present, is how long DIGI asked to wait (seconds) |
| 130 | `cancelled` | `auth login`: the person closed the window or pressed Ctrl+C. The saved session is unchanged |

## Shared objects

### Line

Every product in the account: a mobile, a fiber connection, a landline, TV or storage.

| Field | Type | Meaning |
|-------|------|---------|
| `id` | string | Package ID. Valid as `LINE` in other commands |
| `contract_id` | string \| null | Contract it belongs to |
| `kind` | string | `mobile`, `fiber`, `landline`, `tv`, `storage` or `other` |
| `kind_label` | string | `Mobile`, `Fiber`, `Landline`, `TV`, `Storage` or `Other` |
| `type_code` | string \| null | DIGI's numeric product type (`2` = mobile, `1` = fiber…) |
| `msisdn` | string \| null | Phone number, without `+34`. `null` for fiber and TV |
| `alias` | string \| null | Name the person gave the line in Mi DIGI |
| `product` | string \| null | Plan name, e.g. `Combo 50 GB`. On prepaid lines, `lines` and `contracts` give the SIM card's name (`Tarjetas de 10 Euro…`); `usage` and `home` give the active bundle's (`50 GB + Ilimitadas`) |
| `frontend_id` | string \| null | DIGI's internal product ID. `29`…`33` are unlimited-data plans |
| `is_prepaid` | bool | Prepaid line |
| `status` | string \| null | Status as DIGI reports it |

### Contract

| Field | Type | Meaning |
|-------|------|---------|
| `id` | string | Contract ID. Valid as `--contract` |
| `alias` | string \| null | Name given in Mi DIGI |
| `number` | string \| null | Contract number shown on invoices |
| `status` | string \| null | Status as DIGI reports it |
| `is_prepaid` | bool \| null | Prepaid contract (it has top-ups, not invoices) |
| `lines` | [Line] | Products of the contract |

### Invoice

| Field | Type | Meaning |
|-------|------|---------|
| `id` | string \| null | Invoice ID. Valid as `INVOICE` in `invoices download` |
| `date` | string \| null | Issue date |
| `amount_eur` | number \| null | Total amount |
| `status` | string \| null | Raw DIGI status: `paid`, `unpaid`, `partiallyPayed`, `nextPayment`… |
| `status_label` | string | `Paid`, `Pending`, `Partially paid`, `Upcoming` (or the raw status) |
| `has_pdf` | bool | DIGI offers a PDF |
| `url` | string \| null | PDF URL. It needs the session: use `invoices download`, not a plain HTTP client |
| `detail_urls` | [string] | URLs of the usage breakdown PDFs |

## Commands

### `digi quick [LINE]` · `digi usage [LINE] --short` → object

Both forms return one line of JSON for a single mobile, using the same selectors and default as `usage`.

```json
{"remaining_gb": 6.2, "unlimited": false, "days_left": 12, "balance_eur": 4.35}
```

| Field | Type | Meaning |
|-------|------|---------|
| `remaining_gb` | number \| null | Total GB left. `null` if data is unlimited or the measurements are missing or inconsistent |
| `unlimited` | bool | Whether the plan has unlimited data |
| `days_left` | int \| null | Days until the period or bundle ends, zero on the last day, `null` if unknown |
| `balance_eur` | number \| null | Prepaid balance, `null` on postpaid lines or if unknown |

These four fields are the entire result, even with `--raw`. Use the full `usage` command for line details or
all mobiles. JSON queries never prompt for a new session.

### `digi usage [LINE]` → object · `digi usage --all` → array

The answer to "how many GB do I have left?". Without `LINE` it uses `default_line` or the **first** mobile line
(also when `default_line` is no longer in the account: `line` says which one was used).
With `--all` it returns one object per mobile line, in the same order as `digi lines`.

```json
{
  "line": { "id": "9001", "msisdn": "600000001", "alias": "Mi móvil", "product": "Combo 50 GB", "...": "..." },
  "unlimited": false,
  "buckets": [
    { "kind": "product", "label": "Plan", "remaining_gb": 31.4, "total_gb": 50.0, "unit": "GB", "percent_left": 62.8, "used_gb": 18.6 },
    { "kind": "accumulated", "label": "Rollover", "remaining_gb": 62.5, "total_gb": 70.0, "unit": "GB", "percent_left": 89.3, "used_gb": 7.5 },
    { "kind": "extra", "label": "Extra", "remaining_gb": 0.5, "total_gb": 1.0, "unit": "GB", "percent_left": 50.0, "used_gb": 0.5 }
  ],
  "remaining_gb": 94.4,
  "total_gb": 121.0,
  "billing_start": "2026-11-01",
  "billing_end": "2026-11-30",
  "days_left": 1,
  "balance_eur": 0.0,
  "is_blocked": false,
  "extra_charges_eur": { "call": 0.0, "sms": 0.15, "data": 0.0 },
  "allowances": [
    { "measure": "data", "category": "NATIONAL", "label": "National data", "unlimited": false, "remaining": 94.4, "total": 121.0, "used": 26.6, "unit": "GB", "bundle": null, "bundle_end": null },
    { "measure": "data", "category": "ROAMING", "label": "Roaming data", "unlimited": false, "remaining": 19.0, "total": 19.26, "used": 0.26, "unit": "GB", "bundle": null, "bundle_end": null },
    { "measure": "calls", "category": "ONNET", "label": "Calls to DIGI", "unlimited": true, "remaining": null, "total": null, "used": 8.0, "unit": "min", "bundle": "25 GB +100 Minutos", "bundle_end": "2026-12-10" },
    { "measure": "sms", "category": "OFFNET", "label": "SMS to DIGI", "unlimited": false, "remaining": 1000.0, "total": 1000.0, "used": 0.0, "unit": "SMS", "bundle": "25 GB +100 Minutos", "bundle_end": "2026-12-10" }
  ],
  "fetched_at": "2026-11-29T01:07:10+00:00"
}
```

| Field | Type | Meaning |
|-------|------|---------|
| `line` | Line | The line queried |
| `unlimited` | bool | Unlimited-data plan. **Check it first**: see the trap below |
| `buckets` | [Bucket] | Data allowances. Empty on unlimited plans |
| `remaining_gb` | number | GB left, adding up **all** buckets (plan + rollover + extra) |
| `total_gb` | number | Total GB of all buckets |
| `billing_start` | string \| null | First day of the current billing period. May be `null` on prepaid lines |
| `billing_end` | string \| null | Last day of the current billing period. On prepaid lines, the day the active bundle ends (its `endDate` in `subscriber.products`; `estimatedTerminationDate` only if there is none) |
| `days_left` | int \| null | Days until `billing_end` (0 on the last day) |
| `balance_eur` | number \| null | Balance (prepaid) |
| `is_blocked` | bool \| null | The line is blocked |
| `extra_charges_eur` | object | Out-of-plan spending this period, by type. **Open-ended keys** (`call`, `sms`, `data`… as DIGI sends them) |
| `allowances` | [Allowance] | Breakdown by data, calls and SMS, national and roaming. May hold only national data (see below); the example mixes in entries seen in a prepaid response |
| `fetched_at` | string | When the CLI asked DIGI (UTC) |

Bucket:

| Field | Type | Meaning |
|-------|------|---------|
| `kind` | string | `product` (the plan), `accumulated` (GB rolled over from previous months) or `extra` (bought bundles) |
| `label` | string | `Plan`, `Rollover` or `Extra` |
| `remaining_gb` | number | GB left in this bucket |
| `total_gb` | number | Size of the bucket |
| `unit` | string | Always `GB` |
| `percent_left` | number | `remaining_gb / total_gb` as a percentage, one decimal |
| `used_gb` | number | `total_gb - remaining_gb` |

Allowance:

| Field | Type | Meaning |
|-------|------|---------|
| `measure` | string | `data`, `calls` or `sms` |
| `category` | string | DIGI's category, as it sends it. Seen so far: `NATIONAL`, `ROAMING` and `FUV` (low-speed data once the GB run out) for data; `ONNET` (to DIGI numbers), `OFFNET` (to other networks), `OFFNET_INT` (international) and `OFFNET_NAT_INT` (national and international together) for calls; `OFFNET` for SMS (Mi DIGI calls them "SMS a DIGI"). Other categories are passed through |
| `label` | string | Readable name, e.g. `Roaming data`. Unknown categories get `Calls · CATEGORY` |
| `unlimited` | bool | No limit. Then `remaining` and `total` are `null`: DIGI sends a placeholder amount (10000 minutes) that is not a real limit |
| `remaining` | number \| null | What is left, in `unit`; `null` if unlimited or DIGI did not send a usable amount |
| `total` | number \| null | Size of the allowance, in `unit` |
| `used` | number \| null | What has been used, in `unit` (also on unlimited allowances) |
| `unit` | string | `GB` for data (converted from MB when needed), `min` for calls, `SMS` for SMS |
| `bundle` | string \| null | Bundle name (e.g. `50 GB + Ilimitadas`); `null` if unknown or for data aggregated across bundles |
| `bundle_end` | string \| null | Last day of that bundle (`endDate`); `null` if unknown or for data aggregated across bundles |

Where each figure comes from:

- **National data** (`NATIONAL`) is the same figure as `remaining_gb` / `total_gb`: all buckets added up. On unlimited
  plans it is one `unlimited: true` entry.
- **Roaming data** (`ROAMING`) is DIGI's roaming gauge, which adds up every running bundle (e.g. 11 GB + 8 GB; Mi DIGI
  shows them bundle by bundle). Without that gauge, one entry per bundle.
- **Calls, SMS and low-speed data** come **bundle by bundle**, since they cannot be added up (unlimited national calls
  in one, 100 national and international minutes in another). Every bundle that has not ended is listed, the active
  one first: topping up twice in a month leaves two running, and Mi DIGI shows both until each `bundle_end`.
- Only checked against a real **prepaid** response. On postpaid lines DIGI has not been seen sending the breakdown:
  expect only national data.

> [!IMPORTANT]
> **Unlimited plans** return `unlimited: true`, `buckets: []`, `remaining_gb: 0` and `total_gb: 0`. That means
> "no limit", not "nothing left".

### `digi home` → object

This summary makes several requests. For the next estimate or pending payments shown in the app, query
`digi invoices next` or `digi invoices list` separately.

| Field | Type | Meaning |
|-------|------|---------|
| `account` | Account \| null | As in `digi me`. `null` if it could not be read (see `warnings`) |
| `lines` | [Line] | All products |
| `usage` | [Usage] | Usage of the first mobile lines (`--max-lines`, 4 by default) |
| `last_invoices` | [{`contract_id`, `invoice`}] | Latest invoice of each postpaid contract |
| `warnings` | [string] | Parts that failed without stopping the summary |

### `digi me` → object

| Field | Type | Meaning |
|-------|------|---------|
| `client_id` | string \| null | Customer ID |
| `name` | string \| null | First name |
| `last_name` | string \| null | Surnames |
| `username` | string \| null | Mi DIGI user name |
| `email` | string \| null | Email |
| `phone_contact` | string \| null | Contact phone |
| `document` | string \| null | DNI/NIE, masked (`•••••000T`) unless `--reveal`. `""` if DIGI sent none |
| `is_titular` | bool \| null | The person is the account holder |
| `commercial_communications` | bool \| null | Accepts commercial communications |

### `digi contracts` → [Contract] · `digi lines [--kind K]` → [Line]

`lines` is the flat list of every product, in the order used by the `#` selector. A `#` (or any selector) that
points to a product of another kind fails with exit 2: `digi usage 3` on a fiber line does not query it.

### `digi invoices list` → object

| Field | Type | Meaning |
|-------|------|---------|
| `contract` | Contract | The contract queried: the configured `default_contract` if it is a postpaid contract of the account, otherwise the first postpaid one |
| `invoices` | [Invoice] | Newest first. `--status unpaid` keeps the pending ones |

With `--format csv` the command prints CSV instead of JSON, also when stdout is not a terminal. Its columns reuse
the Invoice field names (`contract_id`, then `id`, `date`, `amount_eur`, `status`, `status_label`, `has_pdf`); see
*Invoices as CSV* in `COMMANDS.md`.

### `digi invoices last` → object

| Field | Type | Meaning |
|-------|------|---------|
| `contract` | Contract | The contract queried |
| `invoice` | Invoice | The latest issued invoice |

### `digi invoices next` → object

| Field | Type | Meaning |
|-------|------|---------|
| `contract` | Contract | The contract queried |
| `estimate.amount_eur` | number \| null | Estimated amount of the next invoice |
| `estimate.period_start` | string \| null | Start of the period it covers |
| `estimate.period_end` | string \| null | End of the period it covers |
| `estimate.issue_date` | string \| null | Expected issue date |

### `digi invoices download` → object

It writes files to disk (`-o DIR`, the current folder by default) and never overwrites unless `--overwrite`.

| Field | Type | Meaning |
|-------|------|---------|
| `invoice` | Invoice | The invoice downloaded |
| `files` | [{`file`, `bytes`, `skipped`}] | Path written, size, and `skipped: true` if it already existed |

### `digi recharges` → object

| Field | Type | Meaning |
|-------|------|---------|
| `title` | string | `Latest top-up` or `Top-ups · last N days` |
| `recharges` | [Recharge] | Newest first |
| `recharges[].date` | string \| null | Date of the top-up |
| `recharges[].amount_eur` | number \| null | Amount |
| `recharges[].msisdn` | string \| null | Line topped up |
| `recharges[].method` | string \| null | Payment method or channel as DIGI reports it, e.g. a bank's web channel |

### `digi services [LINE]` → object

| Field | Type | Meaning |
|-------|------|---------|
| `line` | Line | The line queried |
| `services` | [Service] | One per service DIGI reports |
| `services[].key` | string | Identifier. **Open-ended**: `voicemail`, `callonhold`, `callforwarduncondition`, `misscallnotification`, `commercialcallsblock`, `callsto118`… When DIGI reports calls to 118xx by level, there is one entry per level (`callsto118low`, `callsto118medium`, `callsto118high`) with DIGI's value as is. They are the switches of "Servicios Premium" in Mi DIGI, by extra cost per minute before indirect taxes: `low` under €0.50, `medium` €0.50–1.25, `high` over €1.25. `active: true` means calls to that level are allowed |
| `services[].label` | string | Readable name |
| `services[].active` | bool \| null | The service is on |

### `digi puk [LINE]` → object

| Field | Type | Meaning |
|-------|------|---------|
| `line` | Line | The line queried |
| `puk` | string | PUK, masked (`••••78`) unless `--reveal` |
| `revealed` | bool | `--reveal` was used |

### `digi fiber [LINE]` → object

| Field | Type | Meaning |
|-------|------|---------|
| `line` | Line | The fiber line |
| `speed` | string \| null | Contracted speed, e.g. `1000 Mb` |
| `address` | string \| null | Installation address |
| `status` | string \| null | Service status as DIGI reports it |
| `router_model` | string \| null | Router model |
| `router_serial` | string \| null | Router serial number |
| `wifi_ssid` | string \| null | Wi-Fi network name |
| `extras` | object | Other simple values DIGI sends about the connection. **Open-ended keys** (e.g. `technology`) |

### `digi notifications` → [Notification]

| Field | Type | Meaning |
|-------|------|---------|
| `id` | string \| null | Notification ID |
| `date` | string \| null | Date sent |
| `title` | string \| null | Subject |
| `body` | string \| null | Text |
| `read` | bool \| null | Already read |

### `digi auth status` → object

Offline: it does not contact DIGI. Exit 3 if the local session is missing or known to be expired.
The expiry comes from the session's `midigi_bearer` cookie (a JWT that ends the session 15 minutes after sign-in
or after its last renewal), or from the token when it is a JWT. Commands that ask DIGI for a mobile line's details
or services (`quick`, `usage`, `services`, `home`, `auth refresh`) can renew it and save the new expiry.
A successful offline check does not prove DIGI will accept the token or cookies.

`--check` makes one request to DIGI when there is a session that has not expired. A session known to have expired
is not sent: DIGI rejects it. `--check` asks `getUserInfo`, which does not renew the session. If DIGI rejects the session, the
answer stays on stdout (`logged_in: false`, `verified: false`, exit 3). If DIGI cannot be asked (network, block,
outage), stdout is empty and stderr carries that error with its own exit code: it says nothing about the session.

| Field | Type | Meaning |
|-------|------|---------|
| `logged_in` | bool | There is a session and it is not known to have expired. Not checked with DIGI unless `--check` |
| `verified` | bool | Only with `--check`, when DIGI was asked: `true` if it accepted the session, `false` if it rejected it. Absent when nothing was asked (no session, or already expired). Not the same as `verified` in `auth login`, where `false` means not checked; branch on `logged_in` or the exit code |
| `source` | string | `file` (saved by `auth login`) or `env` (`DIGI_TOKEN`) |
| `uuid` | string | Masked user uuid |
| `token` | string \| null | Masked token |
| `cookies` | [string] | Names of the imported cookies (not their values) |
| `imported_at` | string \| null | When the session was imported |
| `expires_at` | string \| null | Expiry: the `exp` of the token if it is a JWT, otherwise of the `midigi_bearer` cookie. `null` when neither says |
| `expires_in_days` | number \| null | Days until `expires_at`, one decimal (`0.0` for a 15-minute session) |
| `expires_in_minutes` | number \| null | Minutes until `expires_at`, one decimal. Can round to zero just before or after expiry; use `logged_in` for status |

Without a session it prints only `{"logged_in": false}`, with or without `--check`.

### `digi doctor` → array

One object per check: `name`, `status` (`ok`, `warn`, `fail` or `skip`) and `detail`. Exit 1 if any check
fails.

### Other commands

| Command | Output |
|---------|--------|
| `digi auth login` / `auth import` | Session fields from `auth status`, plus `verified` (checked with DIGI), `method` (`browser`: signed in through the sign-in window; `paste`: pasted or piped) and `saved_to` (local session path). In a terminal, `auth login` writes its consent question to stderr before any result |
| `digi auth refresh` | Session fields from `auth status` with the new expiry, plus `verified` (true: DIGI answered) and `renewed` (true). If DIGI answers but does not renew the session, it fails with `error` (exit 1); an expired session fails with `auth_expired` (exit 3), and a session from `DIGI_TOKEN` with `usage` (exit 2, nothing asked) |
| `digi auth logout` | `logged_out` (true), `removed` (whether a saved session was deleted) |
| `digi config show` / `set` / `unset` | `{"settings": {"default_line", "default_contract", "language", "keep_alive_minutes"}, "path"}` (`language`: `en`, `es` or null; `keep_alive_minutes`: minutes as a string from `"0"` to `"1440"`, or null for the app's default of 60) |
| `digi version` | `{"name", "version", "official", "python"}` |
| `digi` (no command) | `{"name", "version", "help"}` |
| `digi theme` | The palette: `{"<color name>": "#rrggbb"}` |
| `digi raw PATH` | DIGI's response unnormalized, with secrets and personal data `«redacted»` |
