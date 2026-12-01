"""digi raw · digi doctor · digi config · digi theme · digi version"""

from __future__ import annotations

import platform
import sys
from typing import Any
from urllib.parse import unquote, urlsplit

import typer

from digi_cli import __version__, config, i18n, output, session
from digi_cli.api import endpoints as ep
from digi_cli.commands.common import client, fetch_contracts, guard
from digi_cli.errors import DigiError, UsageError
from digi_cli.i18n import mark, tr
from digi_cli.redact import REDACTED, redact
from digi_cli.ui import fmt_time_left, render_banner, render_config, render_doctor, render_theme

config_app = typer.Typer(help="Local settings: default line and contract, and the language.", no_args_is_help=True)

# `doctor` warns when the saved session ends within this many minutes (a real session lasts 15).
SESSION_WARN_MINUTES = 5


@guard
def raw(
    path: str = typer.Argument(..., help="Path under /v2, e.g. getUserContracts or postpaid-mobiles/123."),
    param: list[str] = typer.Option([], "--param", "-p", help="Query parameter key=value (repeatable)."),
    with_uuid: bool = typer.Option(False, "--uuid", help="Add the session uuid as a parameter."),
) -> None:
    """Read-only GET to the API (for debugging), with secrets redacted. Blocks login, payments and side effects."""
    if "://" in path or ".." in path:
        raise UsageError(tr("Pass only the relative path, without a host or '..'."))
    if ep.is_blocked(path):
        raise UsageError(
            tr("«{path}» is blocked in digi raw (login, payments, impersonation or side effects).", path=path),
            hint=tr("See docs/API.md → «Endpoints the CLI deliberately does not use»."),
        )
    params: dict[str, Any] = {}
    for p in param:
        if "=" not in p:
            raise UsageError(tr("Parameter without '=': {param}", param=p))
        k, v = p.split("=", 1)
        params[k] = v
    with client() as c, output.working():
        if with_uuid:
            params["uuid"] = c.uuid
        data = c.get(path, params)
        route = unquote(urlsplit(c.url(path)).path).rstrip("/").casefold()
        if route.endswith(ep.PUK.casefold()) and not isinstance(data, dict):
            # The client also accepts a bare PUK: there is no field name for redact() to recognize.
            data = REDACTED
    output.print_json(redact(data))


@guard
def doctor() -> None:
    """Diagnostics: environment, session, permissions and API connection."""
    checks: list[dict[str, Any]] = []

    def add(name: str, status: str, detail: str = "") -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    add("Python", "ok" if sys.version_info >= (3, 10) else "fail", platform.python_version())
    add("digimobil-cli", "ok", __version__)
    try:
        base = config.api_base()
        add("API", "ok", base)
    except DigiError as exc:
        add("API", "fail", exc.message)
        base = None
    cdir = config.config_dir()
    add(mark("Configuration"), "ok", str(cdir))

    sess = None
    try:
        sess = session.load(required=False)
    except DigiError as exc:
        add(mark("Session"), "fail", exc.message)
    if sess is None and not any(c["name"] == "Session" for c in checks):
        add("Session", "fail", tr("no session · digi auth login"))
    elif sess is not None:
        seconds = sess.seconds_left()
        if seconds is None:
            # No JWT to read (opaque token, no `midigi_bearer`): only the Connection check below can tell.
            add("Session", "ok", tr("saved, expiry unknown ({source})", source=sess.source))
        elif seconds <= 0:
            add("Session", "fail", tr("expired · digi auth login"))
        else:
            # Compare before rounding for display so the warning starts at exactly five minutes.
            status = "warn" if seconds <= SESSION_WARN_MINUTES * 60 else "ok"
            add(
                "Session",
                status,
                tr("expires in {time} ({source})", time=fmt_time_left(seconds / 60), source=sess.source),
            )
        private = session.file_is_private(config.session_path())
        if private is False:
            add(mark("session.json permissions"), "warn", tr("readable by other users · chmod 600"))
        elif private is True:
            add("session.json permissions", "ok", "0600")
        else:
            add("session.json permissions", "skip", tr("not applicable on Windows"))

    if sess is not None and not sess.is_expired and base:
        try:
            with client() as c, output.working(tr("Talking to DIGI…")):
                contracts = fetch_contracts(c)
            n = sum(len(ct.lines) for ct in contracts)
            add(
                mark("Connection"),
                "ok",
                tr("{contracts} contract(s), {products} product(s)", contracts=len(contracts), products=n),
            )
            add(
                mark("API shape"),
                "ok" if contracts else "warn",
                tr("recognized") if contracts else tr("no contracts"),
            )
        except DigiError as exc:
            add("Connection", "fail", f"{exc.code}: {exc.message}")
    else:
        add("Connection", "skip", tr("no valid session"))

    output.emit(checks, render_doctor)
    if any(c["status"] == "fail" for c in checks):
        raise typer.Exit(1)


@guard
def theme() -> None:
    """Show the palette and the visual components."""
    if output.STATE.json:
        from digi_cli.theme import PALETTE

        output.print_json(PALETTE)
        return
    render_theme(output.console())


@guard
def version() -> None:
    """CLI version."""
    data = {
        "name": "digimobil-cli",
        "version": __version__,
        "official": False,
        "python": platform.python_version(),
    }
    output.emit(data, render_banner)


# -- config ---------------------------------------------------------------------------


@config_app.command("show")
@guard
def config_show() -> None:
    """Show the settings."""
    settings = {k: config.load_settings().get(k) for k in config.SETTINGS_KEYS}
    output.emit({"settings": settings, "path": str(config.settings_path())}, render_config)


@config_app.command("set")
@guard
def config_set(
    key: str = typer.Argument(..., help="default_line | default_contract | language | keep_alive_minutes"),
    value: str = typer.Argument(...),
) -> None:
    """Set a setting, e.g.: digi config set default_line 612345678 · digi config set language es"""
    key = key.replace("-", "_")
    if key not in config.SETTINGS_KEYS:
        raise UsageError(
            tr("Unknown setting: {key}", key=key), hint=tr("Available: {keys}", keys=", ".join(config.SETTINGS_KEYS))
        )
    if key == "language":
        code = i18n.normalize(value)
        if code is None:
            raise UsageError(
                tr("Unknown language: {value}", value=value),
                hint=tr("Available: {keys}", keys=", ".join(f"{k} ({v})" for k, v in i18n.LANGUAGES.items())),
            )
        value = code
    if key == "keep_alive_minutes":
        minutes = config.parse_keep_alive(value)
        if minutes is None:
            raise UsageError(
                tr("keep_alive_minutes must be a whole number of minutes from 0 to {max}.", max=config.KEEP_ALIVE_MAX),
                hint=tr("0 turns it off. Without it, the app uses {default}.", default=config.KEEP_ALIVE_DEFAULT),
            )
        value = str(minutes)
    settings = config.load_settings()
    settings[key] = value
    config.save_settings(settings)
    if key == "language":
        i18n.set_language(None)  # what follows (the confirmation) already speaks the new language
    output.emit(
        {"settings": {k: settings.get(k) for k in config.SETTINGS_KEYS}, "path": str(config.settings_path())},
        render_config,
    )


@config_app.command("unset")
@guard
def config_unset(key: str = typer.Argument(...)) -> None:
    """Remove a setting."""
    key = key.replace("-", "_")
    settings = config.load_settings()
    settings.pop(key, None)
    config.save_settings(settings)
    if key == "language":
        i18n.set_language(None)
    output.emit(
        {"settings": {k: settings.get(k) for k in config.SETTINGS_KEYS}, "path": str(config.settings_path())},
        render_config,
    )
