<div align="center">

# digimobil-cli

**Your Mi DIGI in the terminal.** Usage, invoices, lines and top-ups for **DIGI Mobil Spain**,
with DIGI's colors for humans and JSON for scripts and agents.

![digi home](docs/assets/home.svg)

`python ≥ 3.10` · `uv` · `read-only` · `MIT` · **unofficial**

</div>

---

> [!WARNING]
> **Unofficial** project, unrelated to DIGI Spain Telecom S.L. It uses an internal, undocumented customer-area API
> **for your own account**. DIGI's terms of use may restrict automated access: you are responsible for how you
> use it. Read [`docs/RISKS.md`](docs/RISKS.md).

## What it does

Run `digi` on its own for the **interactive app**: a menu with every section, navigable with the keyboard
(`1`…`9`, arrows, `enter`) or the mouse, and a sign-in screen if you have no session yet. Every section is
also a command for scripts and agents:

```text
digi / digi tui           interactive app (menu, sections, sign-in)
digi home                 everything at a glance
digi usage [LINE]         plan GB, rollover and extra, days left, out-of-plan spending
digi invoices list        history with trend · last · next (estimated) · download (PDF)
digi lines / contracts    your products: mobile, fiber, landline, TV
digi recharges            prepaid top-ups
digi services / puk       line services and PUK
digi fiber                speed, router and Wi-Fi
digi doctor               diagnostics
```

![digi usage](docs/assets/usage.svg)

## Installation

```bash
# from the project folder
uv tool install .          # makes the `digi` command available system-wide

# or for development
uv sync && uv run digi --help
```

On Windows it works in **Windows Terminal** and PowerShell. In the legacy `cmd.exe` use `--plain`.

## Getting started

```bash
digi auth login      # asks first, then opens Mi DIGI in a separate, temporary browser window: sign in there
digi home
```

The CLI **never asks for your password** and does not try to get around DIGI's captcha: you sign in yourself on
DIGI's website (2FA and captcha included) in a window with an empty profile, and the CLI keeps the verified session.
No browser on that machine? `digi auth login --paste` imports the Cookie header copied from DevTools. On a server
or over SSH without a desktop, `digi auth login` goes straight to pasting. Why, and step by step:
[`docs/AUTHENTICATION.md`](docs/AUTHENTICATION.md).

## For scripts and agents

```bash
digi usage --json | jq '.remaining_gb'
digi invoices list -j | jq '.invoices[] | select(.status=="unpaid")'
```

- If stdout is not a terminal, the output is JSON automatically.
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

Every field of the JSON output is described in [`docs/JSON.md`](docs/JSON.md).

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

## Security in one line

Read-only · never stores your password · the token is saved with `0600` permissions and never printed ·
only talks to `*.digimobil.es` · `--verbose` redacts secrets · the DNI and PUK are masked by default.

## Documentation

| | |
|---|---|
| [`docs/RISKS.md`](docs/RISKS.md) | Legal, security and technical risk analysis, with mitigations |
| [`docs/AUTHENTICATION.md`](docs/AUTHENTICATION.md) | How to import the session and where it is stored |
| [`docs/COMMANDS.md`](docs/COMMANDS.md) | Full command reference |
| [`docs/JSON.md`](docs/JSON.md) | JSON output of every command, field by field |
| [`docs/API.md`](docs/API.md) | Map of Mi DIGI's internal API (reverse engineered) |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Layers, flow and output contract |
| [`docs/DESIGN.md`](docs/DESIGN.md) | DIGI palette, components and accessibility |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Threat model |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | What is coming and with which safeguards |
| [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md) | Development, tests and rules about personal data |

## Status

This version was built from Mi DIGI's public JavaScript and tested against **synthetic responses**. Before
relying on it, validate it with your own account: `digi doctor` and `digi --raw --json usage`
(risk T8 in `docs/RISKS.md`).

## Development

```bash
uv sync
uv run pytest          # tests with synthetic responses
uv run ruff check .
uv run python scripts/render_demo.py   # regenerates the screenshots
```

## License

MIT. "DIGI" and "Mi DIGI" are trademarks of their owners; this project only uses their palette as a visual theme.
