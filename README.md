<div align="center">

# digimobil-cli

**Your Mi DIGI in the terminal.** Data left, invoices, lines and top-ups for **DIGI Mobil Spain**,
in an interactive app with DIGI's colors, or as JSON for scripts and agents.

![The digi app: home section](docs/assets/tui-home.svg)

[![CI](https://github.com/saam-rk/digi-mobil-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/saam-rk/digi-mobil-cli/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

`uv` · `read-only` · **unofficial**

<sub>Inspired by [vodafone-cli](https://github.com/luisgonzaleznf/vodafone-cli),
[alsa-cli](https://github.com/ahorrandocon20/alsa-cli) and [renfe-cli](https://github.com/luisgonzaleznf/renfe-cli).</sub>

</div>

---

> [!WARNING]
> **Unofficial** project, unrelated to DIGI Spain Telecom S.L. It uses an internal, undocumented customer-area API
> **for your own account**. DIGI's terms of use may restrict automated access: you are responsible for how you
> use it. Read [`docs/RISKS.md`](docs/RISKS.md).

> [!NOTE]
> **A Mi DIGI session lasts 15 minutes after its last renewal.** The app keeps it alive while you use it.
> If it expires, interactive queries such as `digi usage` offer to resume once you sign in again.
> The CLI never stores your password ([how it works](docs/AUTHENTICATION.md)). **Postpaid invoices haven't
> been checked with a real account yet.** See
> [what works and what does not](#what-works-and-what-does-not-yet).

## Contents

- [The app](#the-app)
- [Installation](#installation)
- [Signing in](#signing-in)
- [How it works](#how-it-works)
- [Commands for scripts and agents](#commands-for-scripts-and-agents)
- [What works and what does not (yet)](#what-works-and-what-does-not-yet)
- [Documentation](#documentation) · [Development](#development) · [License](#license)

## The app

**Try `digi demo` first.** Explore prepaid and postpaid lines, invoices and fiber offline, without signing in.
It uses sample data, leaves your session untouched and discards changes to demo settings when you quit.

Run `digi` in a terminal for your own account. Home and Usage load your default mobile first and show the
other cards as they arrive. From Home, press `2` for Usage, `4` for prepaid top-ups or `3` for postpaid invoices.

| Section | What you see |
|---------|--------------|
| **Home** | Data left, prepaid balance and bundle expiry, extra charges, pending invoices and the next estimate when available |
| **Usage** | Plan, rollover and extra GB, days left, daily budget and warnings when you're on track to run out |
| **Invoices** | Estimated next invoice, latest one, trend and history. Downloads the PDF |
| **Top-ups** | Prepaid top-ups: the latest one and the history |
| **Lines** | Every product of every contract. `enter` opens a line |
| **Services & PUK** | Voicemail, call waiting, roaming, commercial call blocking… and the PUK, masked until you ask |
| **Fiber** | Speed, status, router and Wi-Fi |
| **Notifications** | Mi DIGI notifications |
| **Account** | Your account details |
| **Settings** | Language (English or Spanish), default line and contract (shared with the commands), and how long the app keeps your session alive |

<table>
  <tr>
    <td width="50%"><img src="docs/assets/tui-usage.svg" alt="Usage section: plan, rollover and extra GB with bars and the billing period"></td>
    <td width="50%"><img src="docs/assets/tui-invoices.svg" alt="Invoices section: next invoice, latest one, trend and history table"></td>
  </tr>
  <tr>
    <td align="center"><b>Usage</b>: what is left and until when</td>
    <td align="center"><b>Invoices</b>: estimate, history and PDF</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/assets/tui-lines.svg" alt="Lines section: table with mobile, fiber and TV products"></td>
    <td width="50%"><img src="docs/assets/tui-login.svg" alt="Sign-in screen with the Sign in with browser button and the paste option"></td>
  </tr>
  <tr>
    <td align="center"><b>Lines</b>: every product, by contract</td>
    <td align="center"><b>Sign-in</b>: browser window or paste</td>
  </tr>
</table>

<sub>Screenshots made with synthetic data (`scripts/render_demo.py`), never with a real account.</sub>

### Keys

| Key | What it does |
|-----|--------------|
| `1` … `9`, `0` | Go to a section (`0` opens Settings) |
| `↑` `↓` `enter` | Move and open in the menu, the tables and the lists |
| `m` | Show or hide the sidebar. It starts hidden in narrow terminals |
| `tab` / `esc` | Move between controls / open and focus the menu |
| `r` | Refresh the current section. Reopening cached data keeps the original query time |
| `d` / `o` | Invoices: download the selected PDF / open the last one |
| `p` | Services & PUK: show or hide the PUK |
| `ctrl+p` | Command palette: every action, searchable |
| `?` / `q` | Help / quit |

## Installation

You need **Git** and **[uv](https://docs.astral.sh/uv/getting-started/installation/)**. uv downloads a suitable
Python (3.10 or later) if you do not have one. The package is not on PyPI: install it from the repository.

```bash
uv tool install git+https://github.com/saam-rk/digi-mobil-cli   # installs the `digi` command for your user
digi --version
```

If the shell says `digi` is not found, run `uv tool update-shell` and open a new terminal. If you use pipx instead
of uv, `pipx install git+https://github.com/saam-rk/digi-mobil-cli` does the same.

| To… | Run |
|-----|-----|
| Update | `uv tool upgrade digimobil-cli` |
| Uninstall | `digi auth logout` (deletes the saved session), then `uv tool uninstall digimobil-cli` |
| Try it without installing | `uvx --from git+https://github.com/saam-rk/digi-mobil-cli digi` |
| Run it from a clone | `git clone https://github.com/saam-rk/digi-mobil-cli.git`, then `uv sync` and `uv run digi` |

**Terminals.** Used on Windows Terminal and PowerShell; any modern terminal on macOS or Linux should work. The app
fits down to 80×24. In the legacy `cmd.exe`, use the commands with `--plain`.

## Signing in

```bash
digi auth login      # or press Enter on the app's sign-in screen
```

The app and CLI start in Spanish on a Spanish system and English otherwise. On the sign-in screen, use
`ctrl+l` or the language button to switch. You can also run `digi config set language es` for Spanish.

The CLI **never asks for your password** and does not try to get around DIGI's captcha. After asking for your
consent, it opens Mi DIGI in a **separate browser window with a new, empty profile** (Chrome, Chromium, Brave or
Edge).
You sign in there yourself (2FA and captcha included), the CLI checks the session with DIGI, saves it and deletes
the temporary profile.

No browser it can use? On a server, over SSH or with `digi auth login --paste`, you **paste the `Cookie` header**
copied from your browser's DevTools instead. Select **Manual sign-in** in the app for the steps and hidden input.

Step by step, with every limit: [`docs/AUTHENTICATION.md`](docs/AUTHENTICATION.md).

## How it works

- **You sign in on Mi DIGI.** The CLI reuses that session. After expiry, scripts get `auth_expired` (exit 3)
  without a prompt. Run `digi auth login` in a terminal to start a new session.
- **Read-only.** It only reads: it never changes plans, services or payments in your account.
- **Calm with DIGI's servers.** The app spaces out requests and loads data on demand. Only session renewal runs
  on a timer. If DIGI blocks or rate-limits (403, 429, captcha), it stops and does not retry.
- **Your data stays on your computer.** The session is saved in your user folder, where other users cannot read it
  (`0600` on Linux and macOS; on Windows it inherits the folder's permissions: you, administrators and the system),
  and it is only sent to `*.digimobil.es`. The token is never printed, `--verbose` redacts secrets, and the DNI and PUK are masked
  by default.
- **One data layer, two faces.** The app and the commands use the same client: everything you see in the app is
  also available as a command with stable JSON output.

## Commands for scripts and agents

Every section is also a command. In a terminal you get the same colors as the app; in a pipe, JSON.

```text
digi / digi tui           the interactive app
digi demo                 explore the app offline with sample data
digi home                 everything at a glance
digi quick [LINE]         one line with data left, days left and prepaid balance (also digi usage --short)
digi usage [LINE]         plan GB, rollover and extra, days left, out-of-plan spending
digi invoices list        history with trend · last · next (estimated) · download (PDF)
digi lines / contracts    your products: mobile, fiber, landline, TV
digi recharges            prepaid top-ups
digi services / puk       line services and PUK
digi fiber                speed, router and Wi-Fi
digi notifications        Mi DIGI notifications
digi doctor               diagnostics
```

![digi usage in the terminal](docs/assets/usage.svg)

```bash
digi quick --pretty       # keep the one-line text even when piping it to a status bar
digi usage --json | jq '.remaining_gb'
digi invoices list -j | jq '.invoices[] | select(.status=="unpaid")'
```

- If stdout is not a terminal, the output is JSON automatically. Every field is described in
  [`docs/JSON.md`](docs/JSON.md), and every option in [`docs/COMMANDS.md`](docs/COMMANDS.md).
- Errors go to **stderr** as JSON, with stable exit codes:

| Exit | Meaning |
|-----:|---------|
| 0 | OK |
| 2 | Incorrect usage |
| 3 | No session or expired session → `digi auth login` |
| 4 | Not found (line, contract, invoice) |
| 5 | DIGI error |
| 6 | Network |
| 7 | DIGI's API has changed |
| 8 | Blocked, rate-limited or captcha: the CLI does not push further |
| 130 | Cancelled (for example, the sign-in window was closed) |

### Ask Claude Code

[`skills/digi/SKILL.md`](skills/digi/SKILL.md) is a skill that teaches Claude Code (and other agents that read
skills) when and how to use `digi`. Install it once and ask in plain words, from any folder:
*"¿cuántos GB me quedan?"*, *"¿cuánto es mi última factura?"*.

```bash
# macOS / Linux
mkdir -p ~/.claude/skills && cp -r skills/digi ~/.claude/skills/
```

```powershell
# Windows (PowerShell)
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse -Force skills\digi "$HOME\.claude\skills\"
```

The skill tells the agent to use only read commands, to never handle your session (`digi auth login` is
always yours to run) and to skip `--reveal` and `--raw` unless you ask.

## What works and what does not (yet)

Version `0.1.0`, an early one. Most automated tests use synthetic responses; the prepaid ones also use real
responses, anonymized. What follows is what has been checked by hand with a real account.

**Checked with a real account**

- Signing in by pasting the `Cookie` header, and with the browser window on **Windows 11 + Chrome**, from the CLI and
  the app.
- On a **prepaid** account: `home`, `usage`, `recharges`, `me`, `contracts`, `lines`, `notifications`, `services`,
  `puk` and `doctor` (all exit 0).
- `fiber` was tried on an account **without fiber**. With no fiber line to select, the CLI reports `not_found`
  (exit 4).

**Not checked with a real account yet**

- **Postpaid** accounts: invoices (list, estimate, PDF download), and with them the Home billing card. The help of
  `digi invoices` and the app's Invoices section say so too.
- `fiber` on an account **with fiber** (speed, router and Wi-Fi). The parser is based on Mi DIGI's website code,
  which may not match every real response ([risk T8](docs/RISKS.md)).
- The browser sign-in on **macOS and Linux**, and the whole thing on a **server over SSH**, including whether DIGI
  accepts a session created on another network.

**Known limits**

- **No username and password sign-in**, by design: you always sign in on DIGI's website.
- **Firefox is not supported** for the sign-in window. **Edge** on Windows only by explicit request
  (`DIGI_BROWSER`): on one Windows 11 computer its temporary profile, which holds a live session, could not be
  deleted. **Snap and Flatpak** browsers on Linux may not work. In every case, `digi auth login --paste` works.
- **The session lasts 15 minutes after its last renewal.** A mobile line's details or services renew it
  (`digi usage`, `digi home`, `digi services`, `digi auth refresh`), and the app renews it by itself until
  `keep_alive_minutes` without a key press (60 by default, in Settings). Only checked on a prepaid line. A session
  imported without the `midigi_bearer` cookie has an unknown expiry and is never renewed.
- **Prepaid contracts have no invoices**: use Top-ups / `digi recharges`.
- **The data is not real-time**: DIGI updates usage with a delay, and the app does not refresh by itself.
- **No changes to your account** (plans, extras, services): possible future writes, and their safeguards, are in
  [`docs/ROADMAP.md`](docs/ROADMAP.md).
- **When DIGI's API changes (exit 7)**, `--raw --json` still prints the error, not the original response. To see
  what an endpoint returns, use [`digi raw PATH`](docs/COMMANDS.md) on a supported read-only endpoint.

## Documentation

| | |
|---|---|
| [`docs/RISKS.md`](docs/RISKS.md) | Legal, security and technical risk analysis, with mitigations |
| [`docs/AUTHENTICATION.md`](docs/AUTHENTICATION.md) | How to sign in, where the session is stored and its limits |
| [`docs/COMMANDS.md`](docs/COMMANDS.md) | Full command reference |
| [`docs/JSON.md`](docs/JSON.md) | JSON output of every command, field by field |
| [`docs/API.md`](docs/API.md) | Map of Mi DIGI's internal API (reverse engineered) |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Layers, flow and output contract |
| [`docs/DESIGN.md`](docs/DESIGN.md) | DIGI palette, components and accessibility |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Threat model |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | What is coming and with which safeguards |
| [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md) | Development, tests, manual sign-in tests and rules about personal data |
| [`CHANGELOG.md`](CHANGELOG.md) | Changes by version |

## Development

```bash
uv sync
git config core.hooksPath .githooks      # once per clone: blocks personal data in commits
uv run digi                              # the app, from the source
uv run pytest                            # tests with synthetic and anonymized responses, never against DIGI
uv run ruff check . && uv run ruff format --check .
uv run python scripts/render_demo.py     # regenerates the screenshots in docs/assets
```

`docs/assets/social-preview.png`, the image shown when the repository link is shared, is a 1280×640 capture of
`tui-home.svg` made by hand: redo it if that screenshot changes.

Before a PR, read [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md): no real personal data in fixtures, issues or
screenshots.

## License

MIT. "DIGI" and "Mi DIGI" are trademarks of their owners; this project only uses their palette as a visual theme.
