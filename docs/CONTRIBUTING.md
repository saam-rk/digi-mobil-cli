# Contributing

## Environment

```bash
uv sync                 # creates .venv with the development dependencies
git config core.hooksPath .githooks   # once per clone: the personal-data check runs on every commit
uv run digi --help
uv run pytest           # tests
uv run ruff check .     # lint
uv run ruff format .    # formatting
```

## Structure

```
src/digi_cli/
  cli.py            # Typer app and global options
  commands/         # one module per command group
  api/client.py     # HTTP, response envelope, errors
  api/endpoints.py  # allowed and blocked routes
  models.py         # normalizers → dataclasses
  output.py         # JSON vs Rich, errors
  ui.py / theme.py  # visual components and DIGI palette
  session.py        # import, save and load the session
tests/
  fixtures/         # SYNTHETIC responses
```

## Rules about personal data (mandatory)

1. **Never** commit real responses. If you capture one to debug, anonymize it first:
   numbers → `600000001`, names → `First Last`, DNI → `00000000T`, emails → `user@example.com`,
   tokens → `eyJhbGciOiJIUzI1NiJ9.e30.sig`, amounts → round values.
2. Do not commit `*.har`, `session.json` or the `captures/` folder: they are in `.gitignore`.
3. Enable the hooks (`git config core.hooksPath .githooks`). `.githooks/pii_check.py` checks the staged changes
   and the commit message: phone numbers, DNI/NIE (checksum validated), IBANs, personal emails, tokens and files
   such as `*.har` or `session.json`. It never prints what it found, only where. Synthetic shapes (`600000001`,
   `00000000T`, `user@example.com`) pass; a line that really is synthetic but trips it can carry `pii:allow`.
   CI runs the same check over every tracked file (`python .githooks/pii_check.py tree`).
4. To catch your own data even when it looks synthetic, list it in a file **outside the repository**,
   `~/.config/digimobil-cli/pii-values.json` (or `$DIGI_PII_VALUES`): `{"values": ["Your Name", "Your street"]}`.
   The check searches for each value, ignoring case, spaces and dashes.

## Adding a command

1. Route in `api/endpoints.py` (if it is read-only) and a method in `DigiClient`.
2. Normalizer in `models.py`, tolerant: use `pick()` for the field aliases and do not raise `KeyError`.
3. Command in `commands/`, with output through `output.emit(data, render=...)`.
4. Synthetic fixture and a test in `tests/`.
5. Document it in `docs/COMMANDS.md`.

## Text for people and translations

The code is written in English. Every text a person reads goes through `digi_cli.i18n`:

- `tr("No line «{query}» found.", query=query)`: never an f-string, so the whole sentence can be translated with
  its placeholders. Text from DIGI is passed as a value, never as the template.
- `ntr("{n} product", "{n} products", n)` for counts, `mark("…")` for a text defined in one place (a dict, a
  constant) and translated with `tr` where it is shown, and `tr_in("session", "active")` when Spanish needs a
  different word depending on what it describes.
- Command docstrings and option `help` are translated when the CLI runs: just write them in English.
- Add the Spanish text to `src/digi_cli/locales/es.py`. `tests/test_i18n.py` fails if a marked text has no
  translation, if a translation is no longer used, or if placeholders or Rich tags differ.
- JSON and CSV must not change with the language: the active language is English while the CLI writes JSON.

Write commands must follow the safeguards in `ROADMAP.md`.

## Live tests (optional, against DIGI)

`tests/test_live.py` checks that the normalizers still understand DIGI's real responses: the parsers must not fail
and key fields (ids, dates, amounts, buckets, allowances) must not come back empty. They are marked `live` and are
skipped unless you set `DIGI_LIVE=1`; CI never runs them (they are also skipped when `CI` is set).

```bash
uv run digi auth login                       # sessions last 15 minutes unless renewed: sign in right before
DIGI_LIVE=1 uv run pytest -m live -rs        # macOS/Linux
```

```powershell
$env:DIGI_LIVE = "1"; uv run pytest -m live -rs; Remove-Item Env:DIGI_LIVE   # Windows (PowerShell)
```

- They use your saved session (or `DIGI_TOKEN`/`DIGI_UUID`/`DIGI_COOKIE`, or `DIGI_CONFIG_DIR`, as the CLI does)
  and never change or save it. No session, or an expired one, skips them with a message saying so. Unset
  `DIGI_ALLOW_ANY_HOST`: live tests refuse to run with the host validation override enabled.
- Only read-only endpoints (contracts, account, usage, services, invoices or top-ups, notifications); never the
  PUK or a PDF. About ten requests through one client with the CLI's normal pacing. If DIGI blocks or
  rate-limits (`blocked`), the run stops at once.
- They never print, log or save a real value: a failure names only the field and the type it got
  (`usage[0].billing_end is empty (NoneType)`) and an unexpected exception only by its class name. Do not run
  them with `-l`/`--showlocals` (it prints the responses), and if one fails, report the failure line, not data.
- A test about a product you do not have (postpaid invoices on a prepaid account, for example) is skipped.

## Manual tests of the browser sign-in

The offline suite never starts a real browser or contacts DIGI. Changes to `browser.py`, `login.py`, `commands/auth.py`
or the sign-in screen need these checks by hand, **with your own account**, on each system and browser they could
affect. Do not paste cookies, tokens, uuids or screenshots with personal data into issues or PRs: note only the
result.

### Status

| System | Browser | Result | Date |
|--------|---------|--------|------|
| Windows 11 | Chrome | Passed (CLI and app) | 2026-11-29 |
| Windows 11 | Edge | **Clean-up fails.** Sign-in works and Edge did not sign in with the Microsoft account, but the profile's `Default` folder cannot be deleted (see below) | 2026-11-29 |
| macOS | Chrome / Edge / Brave | Pending | |
| Linux | Chrome / Chromium (native package) | Pending | |
| Linux | Snap or Flatpak browser | Pending (may not work, see `AUTHENTICATION.md`) | |
| Linux server / SSH, no display | None (paste only) | Pending: `digi auth login` and the app's sign-in screen go straight to pasting | |

Update this table in the PR that ran the checks.

### Picking the browser to test

Without `DIGI_BROWSER`, the CLI takes the first one installed (Chrome, Chromium, Brave, then Edge on non-Windows
systems only). On Windows with only Edge installed, check that the assisted window is not offered automatically.
To test Edge explicitly, set `DIGI_BROWSER` for that terminal only and check that both consent prompts warn about
an undeletable profile **before** opening a window:

```powershell
# Windows (PowerShell). Edge is usually here; check the path on your computer
$env:DIGI_BROWSER = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
uv run digi auth login
Remove-Item Env:DIGI_BROWSER   # back to the default order
```

```bash
# macOS
DIGI_BROWSER="/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" uv run digi auth login
DIGI_BROWSER="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" uv run digi auth login

# Linux: a command on the PATH or a full path
DIGI_BROWSER=microsoft-edge uv run digi auth login
DIGI_BROWSER=chromium uv run digi auth login
```

The consent text names the browser it will open (`separate Edge window`): check it is the one you picked. The
app (`uv run digi`) reads `DIGI_BROWSER` the same way.

### Checklist

Have a working session saved before you start (`uv run digi home`), so you can check it survives the failures.

1. **Consent.** It names the right browser. Answering `N` (or just `Enter`) opens no window and falls back to
   pasting; `Ctrl+C` there leaves the saved session as it was.
2. **Isolated window.** A separate window opens on the Mi DIGI sign-in page with an empty profile: no bookmarks,
   extensions, history or signed-in accounts. Your usual browser windows, if open, are not touched. Security
   software can register its own extension for every profile, even a new one: note any extension you see.
3. **Sign in.** Sign in yourself (2FA and captcha if DIGI asks). The CLI continues by itself, the window closes and
   `uv run digi auth status` and `uv run digi home` work. If DIGI's anti-bot protection rejects the window, note it:
   that is a limit, not something to work around.
4. **Clean-up.** No `digimobil-cli-login-*` folder is left in the temporary folder (`%TEMP%` on Windows, `$TMPDIR`
   on macOS, `/tmp` on Linux) and no stray browser process stays running. If an antivirus that protects browser
   profiles keeps the folder (see *Antivirus* in `AUTHENTICATION.md`), the warning must say that its cookies were
   cleared first; note the antivirus.
5. **Closing the window.** Start again and close the window by hand: `cancelled`, exit 130, and `digi home` still
   works with the old session. Repeat with `Ctrl+C` in the terminal.
6. **Timeout.** `uv run digi auth login --timeout 30` and do not sign in: `auth_timeout` (exit 3) after about 30 s,
   the window closes and the old session is kept.
7. **JSON.** `uv run digi --json auth login`: the consent question goes to stderr and stdout has one JSON object with
   `"method": "browser"` and no token or cookie in it.
8. **App.** `uv run digi` → `ctrl+p` → *Sign in again* (or `ctrl+b` on the sign-in screen): the same steps; `Esc`
   cancels and keeps the old session, and the app never freezes while the window is open.

Check exit codes with `echo $LASTEXITCODE` (PowerShell) or `echo $?` (macOS/Linux).

### Per browser and system

- **Edge, known problem (Windows 11, 2026-11-29).** After the window closes, everything is deleted except the
  profile's `Default` folder. Every program other than Edge gets *access denied* inside it, even with explicit full
  control, so `digi auth login` warns and leaves it. Ruled out: open files (Restart Manager), folder permissions
  (also with an inherited ACL or an explicit ACE) and extensions (`--disable-extensions`). It reproduces on
  `about:blank` without contacting DIGI. Chrome on the same computer cleans up fine. The machine runs ESET Security,
  which also registers its extensions for new Edge profiles; whether it causes the denial is not confirmed. Until
  this is solved, the leftover folder may hold a copy of the session.
- **Edge.** A new profile may show a welcome page or offer to sign in to Edge with your Microsoft/Windows account.
  Decline it and note whether it signed in on its own: the CLI ignores it (only `*.digimobil.es` cookies are kept),
  but it should be recorded. Check that your usual Edge windows stay open when the sign-in window closes.
- **macOS.** No Keychain prompt should appear (the window uses `--use-mock-keychain`). Gatekeeper may ask the first
  time a browser starts from the terminal; that is fine.
- **Linux.** Try a natively packaged browser first. With a Snap or Flatpak one, note whether it starts and whether it
  can use the temporary folder; if it cannot, `digi auth login` should end with `browser_unavailable` or fall back to
  pasting, never hang. No password-store prompt should appear (`--password-store=basic`). Test under both X11 and
  Wayland if you can.
