---
name: digi
description: Answer questions about the user's own DIGI Mobil Spain account (Mi DIGI) with the read-only `digi` CLI. Use it for mobile data left, rollover GB, billing period, out-of-plan spending, invoices (latest, pending, next estimate, PDF), prepaid top-ups, lines and plans, fiber and router, line services and notifications. Triggers include "cuántos GB me quedan", "datos móviles", "gigas", "cuándo se renuevan los datos", "factura de DIGI", "cuánto voy a pagar", "facturas pendientes", "recargas", "mis líneas", "mi fibra", "how much data do I have left", "my DIGI bill".
---

# DIGI Mobil (`digi` CLI)

`digi` reads the user's Mi DIGI customer area. It is unofficial and **read-only**: no command changes anything
in the account. When it runs without a terminal (as it does here) the account commands print JSON results on stdout and API errors
as JSON on stderr, so `--json` is optional, but pass `-j` anyway so the output never depends on the environment.

## Pick the narrowest command

Account queries make real requests to DIGI. Run the one that answers the question, once. Do not poll and do not
run `digi home` just to answer one thing.

| Question | Command | Read |
|----------|---------|------|
| GB left, rollover, when data renews | `digi usage -j` | `unlimited`, `remaining_gb`, `buckets[]`, `billing_end`, `days_left` |
| Same, for every mobile line | `digi usage --all -j` | array of the same objects |
| Out-of-plan spending this month | `digi usage -j` | `extra_charges_eur` |
| Roaming data, minutes or SMS left | `digi usage -j` | `allowances[]` (`measure`, `category`, `remaining`, `unit`, `unlimited`) |
| Latest invoice | `digi invoices last -j` | `invoice.amount_eur`, `invoice.date`, `invoice.status_label` |
| Pending invoices | `digi invoices list --status unpaid -j` | `invoices[]` |
| Invoice history or trend | `digi invoices list -n 12 -j` | `invoices[]`, newest first |
| Next invoice (estimate) | `digi invoices next -j` | `estimate.amount_eur`, `estimate.issue_date` |
| Prepaid top-ups | `digi recharges LINE -j` · `digi recharges --last -j` | `recharges[]` |
| Lines and plans | `digi lines -j` | `[].msisdn`, `alias`, `product`, `kind` |
| Contracts | `digi contracts -j` | `[].id`, `lines[]` |
| Voicemail, roaming, call blocking… | `digi services LINE -j` | `services[].key`, `active` |
| Fiber speed, router, Wi-Fi name | `digi fiber -j` | `speed`, `router_model`, `wifi_ssid` |
| Notifications | `digi notifications -n 10 -j` | `[].title`, `date`, `read` |
| Overview of everything | `digi home -j` | `usage[]`, `last_invoices[]`, `warnings[]` |
| Is a session configured? (offline; cannot verify server validity) | `digi auth status -j` | `logged_in`, `expires_in_minutes` |
| Does DIGI still accept the session? (one real request: ask once, do not poll) | `digi auth status --check -j` | `logged_in`, `verified` |
| Something is wrong | `digi doctor -j` | `[].status` = `fail` |

## Reading the usage answer

```json
{"line": {"msisdn": "600000001", "alias": "Mi móvil", "product": "Combo 50 GB"},
 "unlimited": false, "remaining_gb": 94.4, "total_gb": 121.0,
 "buckets": [{"kind": "product", "remaining_gb": 31.4, "total_gb": 50.0},
             {"kind": "accumulated", "remaining_gb": 62.5, "total_gb": 70.0},
             {"kind": "extra", "remaining_gb": 0.5, "total_gb": 1.0}],
 "billing_end": "2026-11-30", "days_left": 1, "extra_charges_eur": {"sms": 0.15}}
```

- **Check `unlimited` first.** Unlimited plans return `remaining_gb: 0` and `buckets: []`: that means no limit,
  never "you have 0 GB left".
- `remaining_gb` adds up every bucket. Say how it splits: `product` is the monthly plan, `accumulated` is
  rollover from previous months, `extra` is bought bundles.
- Data renews after `billing_end`; `days_left` is how many days remain. On prepaid lines (`line.is_prepaid`)
  `billing_end` is the day the current bundle ends: it only renews if there is enough balance or a top-up, so
  mention `balance_eur` and say "ends", not "renews".
- Name the line you answered about (`alias` or `msisdn`). Without `LINE`, `digi usage` uses the configured
  default line or the first mobile line. If the account has several mobile lines and the user did not say which,
  run `digi usage --all -j` and answer for each one, or ask.

## Choosing a line or contract

- `LINE` accepts the phone number (`612345678`, `+34 612 345 678`), the line ID or the alias. Prefer the number
  or the ID: they never match the wrong line. The `#` from `digi lines` counts every product,
  including fiber and TV; a selector that points to another kind of product fails with exit 2.
- A selector that matches several lines fails with exit 2 and lists them in the message.
- Invoices belong to contracts: `-c CONTRACT` with the contract ID or number. Without it, `default_contract` is used if set
  and postpaid, otherwise the first postpaid contract (check `contract` in the answer). Prepaid contracts have no invoices (exit 4); use `digi recharges` instead.

## Errors

Command errors print nothing on stdout, exit non-zero and put `error.code`, `error.message`, `error.exit_code`
and sometimes `error.hint` on stderr as JSON. Relay the message and any hint. Invalid flags, missing arguments
and invalid option values can instead produce plain usage text on stderr (exit 2).
Two exceptions answer on stdout: `digi auth status` exits 3 with `logged_in: false` when there is no valid
session (with `--check`, also when DIGI rejects it), and `digi doctor` exits 1 with its checks when one fails
(look for `status: "fail"`).

| Exit | Meaning | What to do |
|-----:|---------|------------|
| 2 | Wrong usage, ambiguous line or wrong kind of line | Fix the arguments, or ask which line |
| 3 | No session or session expired | Tell the user to run `digi auth login` **in their own terminal**. Do not run it yourself |
| 4 | Line, contract or invoice not found | Run `digi lines -j` or `digi contracts -j` and pick a valid one |
| 5 | DIGI returned an error | Say so; suggest trying later |
| 6 | Network | Say so; check the connection |
| 7 | DIGI's API changed | Say so; suggest `digi doctor` and opening an issue without personal data |
| 8 | Blocked, rate-limited or captcha | **Stop.** Do not retry or run other commands. Tell the user to wait (the message says how long when DIGI said) or use the website |

If `digi` is not found, the CLI is not installed. Tell the user to run `uv tool install .` from the
digimobil-cli folder; do not try to install it yourself.

## Privacy and safety

- **Never handle the session.** Do not run `digi auth login`, `digi auth import` or `digi auth logout`, and never
  ask the user to paste a cookie or token into the chat. Signing in is something the user does in a terminal:
  `digi auth login` asks *them* for consent and opens a sign-in window. Only the person at that terminal can give
  that consent; an agent never answers the question or works around it.
- A session lasts 15 minutes and commands that read a mobile line (`usage`, `home`, `services`) renew it as they
  go. Do not run `digi auth refresh` in a loop, on a schedule or just to keep the session open unless the user
  asks for it: it keeps their session usable for longer, which is their call.
- Do not use `--reveal`, `--raw` or `digi raw` unless the user explicitly asks. `--reveal` shows the full DNI or
  PUK. `--raw` and `digi raw` return DIGI's original responses for debugging: secrets are `«redacted»`, but
  names, phone numbers, addresses and other identifying data can remain. Do not share a raw dump as anonymized.
- Show the PUK only if the user asks for it, and then with `digi puk LINE --reveal -j`.
- `digi invoices download` writes PDFs to disk. Run it only when the user asks for the file, with an explicit
  folder: `digi invoices download -o DIR -j`. It never overwrites an existing file unless you pass `--overwrite`.
- The CLI cannot top up, pay, buy bundles or change plans or services. If the user asks for that, say it is not
  possible with `digi` and point them to Mi DIGI.
- The data comes from an undocumented API. If a value looks implausible, say so instead of presenting it as fact.
