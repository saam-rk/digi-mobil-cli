# Architecture

```mermaid
flowchart LR
    U[User / agent] -->|digi …| CLI[cli.py<br/>Typer]
    CLI --> CMD[commands/*<br/>one module per group]
    CMD --> SVC[api/client.py<br/>DigiClient]
    CMD --> M[models.py<br/>normalizers]
    CMD --> OUT[output.py<br/>JSON or Rich]
    OUT --> UI[ui.py + theme.py<br/>DIGI components]
    SVC --> SES[session.py<br/>token + cookies]
    SES --> CFG[config.py<br/>paths, settings]
    SVC -->|HTTPS| API[(midigi-backend-es<br/>.digimobil.es/v2)]
```

## Layers

| Layer | Module | What it does | What it does not do |
|-------|--------|--------------|---------------------|
| Entry | `cli.py` | Defines the Typer app, the global options (`--json`, `--plain`, `--verbose`) and registers the groups | Business logic |
| Commands | `commands/*.py` | Orchestrate calls, pick the line, call the normalizers and hand the result to `output` | Direct HTTP |
| Client | `api/client.py` | HTTP with `httpx`: headers, pacing between requests, safe retries, unwrapping of the `data/_result` envelope, error map → exceptions | Interpret data |
| Endpoints | `api/endpoints.py` | List of allowed and blocked routes | — |
| Model | `models.py` | Turns raw responses into stable `dataclasses` (`Line`, `Usage`, `Invoice`…), tolerant to missing fields | Render |
| Output | `output.py` | Decides the mode (JSON with `--json` or when stdout is not a TTY) and writes errors as JSON on stderr | — |
| UI | `ui.py`, `theme.py` | DIGI palette, banner, panels, tables, gradient usage gauges | Data |
| Session | `session.py` | Imports, validates, saves and loads the session; reads the expiry offline from a JWT token or the `midigi_bearer` cookie | Network |
| Sign-in | `login.py` | Shared by `digi auth login` and the app: waits for the sign-in window's session, verifies it with an injected `verify` function, explains a rejected paste; cancellation, timeout and verification limits | Save the session (the caller does, only after success) |
| Sign-in window | `browser.py` | Finds a Chromium-based browser, starts it with a temporary profile on the Mi DIGI login page, reads cookies through browser-level DevTools calls (`Target.getTargets`, `Storage.getCookies`, `Browser.close`) over a minimal loopback WebSocket, deletes the profile | Touch the page: no navigation, scripts, input or form filling |
| Errors | `errors.py` | Exception hierarchy with an exit code and a hint | — |
| App (TUI) | `tui/*.py` | Textual app: sidebar, sections and sign-in. `service.py` keeps **one** `DigiClient` behind a lock (CLI pacing, no parallel requests) and caches answers until the user refreshes; rendering reuses `ui.py` | Fetch on a timer; import Textual unless the app is opened |

## Flow of `digi usage`

1. `session.load()` takes the session from `DIGI_TOKEN` or from `session.json`. If there is none, `NotAuthenticated` → exit 3.
2. `client.get_contracts(uuid)` → `models.parse_contracts()` → list of `Line`.
3. `select_line(lines, "6xx…")` looks up by number, alias, ID or index.
4. `client.get_mobile_details(pkg_id, prepaid=...)` → `models.parse_usage()`.
5. `output.emit(usage, render=ui.render_usage)`, as JSON or as panels with gauges.

## Output contract

- **stdout**: only the result. In JSON it is a stable object (usage includes `fetched_at`) and, with `--raw`, the `raw` block with the original response (secrets and personal data redacted).
- **stderr**: errors and warnings. With `--json`, the error is JSON too:

```json
{"error": {"code": "auth_expired", "message": "The Mi DIGI session has expired.", "hint": "Sign in again on the website and run: digi auth login", "exit_code": 3}}
```

| Exit | Code | Meaning |
|-----:|------|---------|
| 0 | — | All good |
| 1 | `error` | Unclassified error |
| 2 | `usage` | Incorrect use of the CLI |
| 3 | `auth_missing` / `auth_expired` | No session or expired session |
| 4 | `not_found` | Nonexistent line, contract or invoice |
| 5 | `upstream` | DIGI returned an error (5xx or `_error`) |
| 6 | `network` | No connection, DNS or timeout |
| 7 | `api_changed` | The response does not have the expected shape |
| 8 | `blocked` | 403, 429 or captcha: the CLI stops and does not push further |

## Decisions

- **Python 3.10+, `uv`**: the same stack as the CLIs of the ecosystem (vodafone-cli, renfe-cli).
- **Synchronous `httpx`**: requests go one after another on purpose (human pacing), so async is not needed.
- **Rich**: true-color gradients with an automatic fallback to 256 colors, 16 colors or no color.
- **Read-only in version 0.1**: see `ROADMAP.md`.
