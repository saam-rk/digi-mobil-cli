# Changelog

## Unreleased (experiment)

- `digi demo` opens the app offline with a sample account. Sign-in and PDF downloads are disabled, and demo
  settings last until you quit.
- `digi quick [LINE]` and `digi usage [LINE] --short` show data left, days left and prepaid balance on one line.
  Pipes receive a single line of JSON by default. Use `--pretty` for text.
- The sign-in screen focuses **Sign in with browser**. Press `Enter` to review the consent prompt or choose
  **Manual sign-in** for the paste guide. The app and CLI default to Spanish on Spanish systems.
- Interactive read commands offer to resume once after a verified sign-in when a saved session expires.
  Scripts, JSON and CSV keep their existing errors and exit codes.
- Home shows prepaid balance and expiry, postpaid estimates and pending invoices when available. Home and
  Usage show a daily data budget, flag extra charges and warn when usage outpaces the billing period.
- Home and Usage load the default mobile first and show cards as they arrive. Cards stack on small terminals.
  Press `m` to toggle the sidebar or `esc` to open the menu. Refreshing with `r` keeps unrelated data cached,
  and revisiting a section preserves the original query time.

- Sessions no longer end 15 minutes after sign-in. Some Mi DIGI answers (a mobile line's details and services) come
  with a new `midigi_bearer`, 15 more minutes; the website keeps it and the CLI used to throw it away. The client
  now keeps a renewed `midigi_bearer` / `midigi_device` and saves it with the new expiry, so `digi usage`, `home`
  and `services` extend the session. New `digi auth refresh` renews it on demand. The app renews it shortly before
  it ends while you use it, until `keep_alive_minutes` without a key press, click or mouse scroll (60 by default,
  `0` turns it off; Settings → *Keep the session alive while you use the app*). Checked on a prepaid line for
  35 minutes; not yet on a postpaid one.
  Sessions from `DIGI_TOKEN` are renewed in memory only.

- Before going public. Issue forms for bugs (version, system, terminal, account type and `digi doctor`, with the
  user name removed), features and anonymized postpaid invoice responses; blank issues are off and vulnerabilities
  point to `SECURITY.md`. CI pins `actions/checkout` and `astral-sh/setup-uv` by commit SHA, Dependabot updates
  them weekly and `uv.lock` monthly (one grouped pull request, no major versions), and the test log shows coverage
  (`pytest-cov`, failing only under 80%). Optional `live` tests (`DIGI_LIVE=1`, never in CI) check the shape of
  DIGI's real responses with your saved session without printing any value. A social preview image
  (`docs/assets/social-preview.png`). The README, `AUTHENTICATION.md` and `SECURITY.md` no longer promise `0600`
  on Windows: there the session file inherits the profile folder's permissions.

- The normalizers tolerate more of what DIGI could send. `{"invoices": []}` (a postpaid contract with no invoices
  yet) and `{"contracts": []}` are now empty lists instead of `api_changed`; a timestamp out of range is no date
  instead of a crash; `packages`, `invoices`, invoice `details` or gauge amounts of an unexpected type are skipped
  (a non-list `invoices` is `api_changed`) instead of `TypeError`/`AttributeError`; and an amount sent as an object
  or a list is no amount instead of the digits of its text.

- Ready to be public. CI on GitHub Actions (ruff, and the tests on Linux with Python 3.10 and 3.13, Windows and
  macOS). A personal-data check (`.githooks/pii_check.py`) as pre-commit and commit-msg hooks, and over the whole
  tree in CI. The README installs with `uv tool install git+https://github.com/saam-rk/digi-mobil-cli`, says up
  front that sessions last 15 minutes and that postpaid accounts are not checked yet, and has CI, license and
  Python badges. `pyproject.toml` gains the project URLs and `Development Status :: 3 - Alpha`. The help of
  `digi invoices` and the app's Invoices section say invoices are not checked with a real postpaid account.

- Spanish. The CLI and the app speak English (the default) or Spanish: `digi config set language es`, the new
  **Settings** section of the app (key `0`; also language, default line and default contract, saved for the
  commands too), `ctrl+l` on the app's sign-in screen, or `DIGI_LANG=es` for one run (it wins over the setting).
  The help, panels, tables, notes, errors, dates (`30 nov 2026`) and amounts (`38,50 €`) follow the language, and
  the app redraws itself at once without asking DIGI again. JSON (including `warnings` and JSON errors), CSV and
  exit codes never change with the language. `config show` gains the `language` key; `config set language` accepts
  `en` or `es` (exit 2 otherwise). The Account section's settings card moved to Settings. In English, a few counts
  now use the singular (`1 day left`, `1 invoice`).

- `digi services` and the app name each 118xx level by its cost, as Mi DIGI does in "Servicios Premium": low (under
  €0.50/min), medium (€0.50–1.25/min) and high (over €1.25/min), before indirect taxes. `active: true` means calls to
  that level are allowed. Keys are unchanged (`callsto118low`, `callsto118medium`, `callsto118high`). Checked against
  the real prepaid account: the low level is on in both Mi DIGI and the API.

- `auth status` tells when the session really expires. DIGI's token is opaque, so the expiry now comes from the
  `midigi_bearer` cookie (a JWT that ends the session 15 minutes after sign-in), for saved sessions and for
  `DIGI_COOKIE`. Once it has passed, `auth status` says `logged_in: false` (exit 3) and account commands fail with
  `auth_expired` (exit 3) without contacting DIGI; before, `auth status` said `logged_in: true` with
  `expires_at: null` long after the session had ended. New field `expires_in_minutes`; `auth status`, `auth login`,
  `doctor` and the app show minutes or hours instead of `0.0 days` (the app's sidebar shows the clock time).
  A session with an opaque token and no readable `midigi_bearer` keeps an unknown expiry. `doctor` warns only in
  the last 5 minutes, since every real session now ends within 15.

- `digi invoices list --format csv` prints the invoices as CSV (header row, comma, UTF-8, `\n` record separators,
  ISO dates, amounts as plain numbers such as `38.50`). Columns: `contract_id`, `id`, `date`, `amount_eur`, `status`,
  `status_label`, `has_pdf`. It wins over `--json`/`--pretty`; errors are unchanged. Checked only with the
  synthetic fixtures: the real account tried so far is prepaid and has no invoices.

- `digi usage` breaks usage down by national and roaming data, calls and SMS (`allowances`), with what is left of
  each or `Unlimited`. National and roaming data come from DIGI's gauge (the same figures as the buckets); calls, SMS
  and low-speed data bundle by bundle, for every bundle that has not ended (two top-ups in a month leave two running).
  Checked against a real prepaid account and Mi DIGI; postpaid lines may only show national data.

- Normalizers checked against real, anonymized prepaid responses (`tests/fixtures/real/`). Fixed: the plan name of
  each line (`product`; on prepaid lines, `usage` and `home` show the active bundle, e.g. `50 GB + Ilimitadas`), the end of a prepaid bundle (`billing_end` now comes from the active bundle's `endDate` instead
  of `estimatedTerminationDate`, which was the day of the query and gave 0 days left), the real names of line services, the 118xx status (no more
  fake `success` service; one entry per level) and the top-up channel (`method`).
- `--raw` and `--verbose` also redact surnames, the account holder, the contact phone, addresses and DIGI's internal
  client and subscriber ids. Line numbers and the first name are still shown.

- Checked by hand on a real prepaid account: `me`, `contracts`, `lines`, `notifications`, `services`, `puk` and
  `doctor` (exit 0). `fiber` was tried on an account without fiber; the CLI reports `not_found` (exit 4) when
  there is no fiber line. Still unchecked: postpaid invoices (also as CSV), `fiber` with fiber, sign-in on macOS and Linux,
  and the whole flow over SSH.

- Errors outside DIGI keep the JSON error contract: a file that cannot be written or an unexpected bug gives an
  `error` line (exit 1) instead of a traceback, without the exception text (`--verbose` prints the traceback).
  `invoices download -o FILE` is a usage error (exit 2), and an invalid `DIGI_WIDTH` is ignored.
- A saved `default_line` that is no longer in the account, or a `default_contract` that is missing or prepaid
  when invoices are wanted, falls back to the first eligible line or contract instead of failing (exit 4), as the
  app already did. In a terminal a note on stderr names the setting; JSON is unchanged. Selectors typed on the
  command line stay strict. The app's Lines section flags a stale `default_line`.
- `auth status` and the app's sidebar say the session is saved, not active, since nothing offline asks DIGI; the
  app's Account section says active only when DIGI answered.
  `auth status --check` asks DIGI with one request and gains `verified`; a rejected session exits 3 on stdout, and
  a check that cannot reach DIGI fails with that error.
  With DIGI's opaque token, the expiry shows as unknown and `doctor` no longer prints "expires in None days".
  `doctor` now warns when a JWT session ends within hours.
- The latest-invoice card suggests `digi invoices download -c CONTRACT` instead of an option that does not exist.
- `digi home` and the app's Home warn when the latest invoice cannot be read, instead of dropping it silently.
- A block with `Retry-After` says how long DIGI asked to wait. In the app, `r` does nothing until then, and the
  blocked card shows when DIGI can be asked again instead of inviting an immediate retry.

- Sign in with a browser window: `digi auth login` and **Sign in with browser** in the app ask for consent, open
  Mi DIGI in a separate Chrome/Edge/Chromium/Brave window with a new temporary profile, wait while you sign in
  there (2FA and captcha included), verify the session with DIGI, save it and delete the profile. No DevTools or
  copying. The window never touches the page and only `*.digimobil.es` cookies are kept. Cancel, timeout
  (`--timeout`), a closed window or a rejected session never replace the saved session.
- `digi auth login --paste` (or `--no-browser`, or a pipe on standard input) keeps the manual Cookie-header import.
  `auth login` / `auth import` JSON gains `method` (`browser` or `paste`); new error codes `auth_timeout`,
  `cancelled` (exit 130) and `browser_unavailable`.
- Without a graphical display (Linux with no `DISPLAY` or `WAYLAND_DISPLAY`: a server, a plain SSH login), sign-in
  goes straight to pasting the session: no window that cannot open, and no text browser (`lynx`, `w3m`) taking over
  the terminal. `BROWSER` is still honoured, and the sign-in URL is printed whenever no browser opened it.

- Interactive app built with Textual: `digi` (in an interactive terminal) or `digi tui`. Sidebar with Home,
  Usage, Invoices (PDF download that never overwrites), Top-ups, Lines, Services & PUK (PUK requested and shown
  only on demand), Fiber, Notifications and Account; sign-in screen with hidden paste and verification.
- One client and one lock for the whole app: requests keep the CLI pacing, never run in parallel and are only
  made when a section is opened or refreshed.
- `skills/digi/SKILL.md`: a skill so Claude Code can answer questions about the account with `digi`.
- `docs/JSON.md`: field-by-field reference of the JSON output, with a test that fails if a field is left out.
- `--raw` and `digi raw` redact secrets and personal data (DNI, email, PUK, uuid, tokens) like the `--verbose` log.
- A `LINE` that points to another kind of product fails with exit 2 instead of being queried as the wrong kind;
  a `default_line` of another kind falls back to the first line of the kind. `digi lines --kind` keeps the `#`
  of the full list.
- Prepaid usage reads the end of the bundle from `estimatedTerminationDate`, since DIGI sends no billing period.

## 0.1.0 · 2026-11-28

First release, read-only.

- Session imported from the browser (`auth login/import/status/logout`), with no password or captcha.
- `home`, `me`, `contracts`, `lines`, `usage`, `invoices list/last/next/download`, `recharges`,
  `services`, `puk`, `fiber`, `notifications`.
- Tools: `doctor`, `raw` (GET with a blocklist), `config`, `theme`, `version`.
- Dual output: Rich with DIGI's palette or stable JSON; errors with exit codes.
- Request pacing, safe retries and secret redaction.
- Documentation: risks, API, architecture, authentication, design, security, roadmap.
