# Command reference

Global options, valid in any position (`digi --json usage` or `digi usage --json`):

| Option | Effect |
|--------|--------|
| `--json`, `-j` | JSON output. It is the default when stdout is not a terminal (pipes, agents) |
| `--pretty` | Force pretty output even when redirected |
| `--plain` | No colors or box-drawing characters (also with `NO_COLOR=1`) |
| `--raw` | Add DIGI's original response (`raw`) to the JSON, with secrets and personal data redacted |
| `--verbose`, `-v` | Request log on stderr, with secrets redacted |
| `--version`, `-V` | Version |

`LINE` can be the number (`612345678`, `612 345 678`, `+34…`), the alias (`"My mobile"`), the package ID
or the `#` shown by `digi lines` (also with `--kind`, the `#` is the position in the full list). A selector that points
to another kind of product (a fiber line for `digi usage`) fails with exit 2. If you omit it, `default_line`
(`digi config`) is used when it is in the account and of the right kind, otherwise the first line of that kind.
A saved `default_line` or `default_contract` that no longer matches never fails a command: it falls back, and in a
terminal a note on stderr names the setting. Only a selector you type is strict.

---

## Interactive app

| Command | What it does |
|---------|--------------|
| `digi` | In an interactive terminal, opens the app. With `--json`, `--plain` or a redirect it keeps printing the banner/JSON |
| `digi tui` | Opens the app explicitly. Without a terminal it fails with exit 2 |

Inside the app: `1`…`9` jump to a section, `r` refreshes (the data does not refresh by itself), `?` shows the keys,
`ctrl+p` opens the command palette and `q` quits. Without a session it opens the sign-in screen. While you use it,
it renews the session shortly before it ends (`keep_alive_minutes`, below).

## Session

| Command | What it does |
|---------|--------------|
| `digi auth login [--timeout S]` | After asking for consent, opens Mi DIGI in a separate browser window with a temporary profile; you sign in there and the verified session is saved. Falls back to pasting when there is no supported browser or you say no |
| `digi auth login --paste \| --no-browser [--uuid U] [--no-verify]` | Manual import: shows the DevTools guide (opening your usual browser unless `--no-browser`) and asks for the session with hidden input. Also what happens when standard input is not a terminal, or on Linux without a graphical display (`DISPLAY` / `WAYLAND_DISPLAY`) |
| `digi auth import [--stdin \| --cookie TXT] [--uuid U] [--no-verify]` | Imports the full Cookie header (recommended), the `midigi` cookie or a token with `--uuid` |
| `digi auth status` | Source and masked token, offline; expiry from the `midigi_bearer` cookie (or a JWT token). `--check` also asks DIGI whether it accepts the session (one request). Exits with 3 if it is not valid |
| `digi auth refresh [--line L]` | Renews the session for 15 more minutes: asks DIGI for a mobile line's details (and its services if that did not renew it). Exits with 3 if it had already expired and 1 if DIGI did not renew it. `digi usage`, `digi home` and `digi services` renew it too, as a side effect |
| `digi auth logout` | Deletes the local session |

## Account and lines

| Command | What it does |
|---------|--------------|
| `digi home [--max-lines N]` | Summary: greeting, usage of your mobiles, other products and latest invoice |
| `digi me [--reveal]` | Account details. The DNI is masked unless you pass `--reveal` |
| `digi contracts` | Tree of contracts with their products |
| `digi lines [--kind mobile\|fiber\|landline\|tv\|storage]` | Table of numbered lines |

## Usage and invoices

| Command | What it does |
|---------|--------------|
| `digi usage [LINE] [--all]` | Plan GB, rollover and extra, period, days left, out-of-plan spending and balance, and the breakdown by national and roaming data, calls and SMS |
| `digi invoices list [-c CONTRACT] [-n N] [--status paid\|unpaid] [--format csv]` | History with trend (sparkline), or CSV |
| `digi invoices last [-c CONTRACT]` | Latest invoice |
| `digi invoices next [-c CONTRACT]` | Estimated invoice |
| `digi invoices download [INVOICE] [-c C] [-o DIR] [--details] [--overwrite]` | Downloads the PDF (the latest invoice by default) |
| `digi recharges [LINE] [--days N] [--last]` | Prepaid top-ups |

Prepaid contracts have no invoices: `digi invoices …` only works with postpaid contracts. On a prepaid-only
account it exits with code 4 and points to `digi recharges`.

The invoice commands have not been checked with a real postpaid account yet: they are built from Mi DIGI's website
code and tested with synthetic responses. Their help and the app's Invoices section say so too.

### Invoices as CSV

`digi invoices list --format csv` prints the same invoices (after `-n` and `--status`) as CSV, for a spreadsheet
or a script. It is an option of this command only, not a global one: it wins over `--json`, `--pretty` and
`DIGI_OUTPUT`, and `--raw` does not apply to it. Errors keep the usual contract (stdout empty, JSON on stderr when
it is not a terminal, same exit codes).

- Comma-separated, with a header row, UTF-8 and `\n` record separators on every system (also on Windows).
- Fields are quoted only when needed (standard CSV, Python's `csv` module).
- Columns, in this fixed order (new ones would only be added at the end):

| Column | Value |
|--------|-------|
| `contract_id` | ID of the contract queried |
| `id` | Invoice ID (valid as `INVOICE` in `invoices download`) |
| `date` | Issue date, ISO `YYYY-MM-DD` |
| `amount_eur` | Total in euros as a plain number with a dot and two decimals (`38.50`), no `€` sign |
| `status` | Raw DIGI status: `paid`, `unpaid`, `partiallyPayed`… |
| `status_label` | `Paid`, `Pending`, `Partially paid`, `Upcoming` (or the raw status) |
| `has_pdf` | `true` or `false` |

A value DIGI did not send is an empty field. With no invoices, only the header is printed.

Not yet checked with a real postpaid account: it reuses the same normalized invoice as `--json`.

## Line

| Command | What it does |
|---------|--------------|
| `digi services [LINE]` | Voicemail, call waiting, call notification, roaming, commercial blocking, 118xx |
| `digi puk [LINE] [--reveal]` | PUK of the SIM, masked by default |
| `digi fiber [LINE]` | Speed, status, address, router and Wi-Fi |
| `digi notifications [-n N]` | Mi DIGI notifications |

## Tools

| Command | What it does |
|---------|--------------|
| `digi doctor` | Diagnostics of environment, session, permissions and connection. Exits with 1 if something fails |
| `digi raw PATH [-p k=v]… [--uuid]` | Read-only GET to `/v2/PATH` (always JSON, secrets redacted). Blocks login, payments and GETs with side effects |
| `digi config show \| set KEY VALUE \| unset KEY` | `default_line`, `default_contract`, `language` (`en` or `es`) |
| `digi theme` | Palette and components |
| `digi version` | Version and banner |

## Examples

```bash
# How many GB do I have left? (for scripts)
digi usage --json | jq '.remaining_gb'

# Warn when less than 5 GB are left
[ "$(digi usage -j | jq '.remaining_gb < 5')" = "true" ] && notify-send "DIGI" "Less than 5 GB left"

# Download the PDF of the latest invoice to ~/Invoices/DIGI
digi invoices download -o ~/Invoices/DIGI --details

# Pending invoices across all contracts
digi invoices list --status unpaid

# Invoice history for a spreadsheet
digi invoices list --format csv > digi-invoices.csv

# Default line
digi config set default_line 612345678

# Everything for people in Spanish (help, panels, errors, the app); JSON stays in English
digi config set language es

# The app keeps the session alive until 2 hours without a key press (0: never; 60 by default)
digi config set keep_alive_minutes 120
```

## Language

The CLI and the app speak **English** (the default) or **Spanish**. Choose it with `digi config set language es`
(back with `digi config set language en` or `digi config unset language`), from the app's **Settings** section
(key `0`, or `ctrl+l` on the sign-in screen), or for one run with the `DIGI_LANG` environment variable, which wins
over the setting (`DIGI_LANG=es digi usage`).

It changes everything meant for people: the help (`digi -h`), panels and tables, notes and errors, dates
(`30 nov 2026`) and amounts (`38,50 €`). **Machine output never changes**: JSON (keys, values, `status_label`,
`warnings` and the `message`/`hint` of JSON errors), CSV and exit codes are the same in every language, so scripts
and agents do not depend on it. Names that come from DIGI (plans, notifications, payment methods) are shown as DIGI
sends them.

## Using it from agents (Claude Code, Codex…)

- When there is no TTY, the output is JSON by default.
- Errors go as JSON to **stderr** with a stable `code` and an `exit_code` (see `ARCHITECTURE.md`).
- There are no write commands: an agent cannot change anything in your account.
- To avoid touching disk: `DIGI_TOKEN` and `DIGI_UUID`.
- Every field of the output: [`JSON.md`](JSON.md).
- Skill for Claude Code: [`skills/digi/SKILL.md`](../skills/digi/SKILL.md) (installation in the README).
