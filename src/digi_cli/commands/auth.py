"""digi auth: import, inspect and delete the Mi DIGI session."""

from __future__ import annotations

import getpass
import os
import sys
import threading
from functools import partial
from pathlib import Path

import typer
from rich.text import Text

from digi_cli import browser, config, login, output, session
from digi_cli.api.client import DigiClient
from digi_cli.commands import common
from digi_cli.commands.common import guard
from digi_cli.errors import ApiChanged, AuthExpired, DigiError, NotAuthenticated, UsageError
from digi_cli.i18n import mark, tr
from digi_cli.ui import card, fmt_time_left, render_auth_status

app = typer.Typer(help="Mi DIGI session: browser sign-in, import, status and logout.", no_args_is_help=True)

GUIDE = mark(
    """[bold]1.[/] Sign in to Mi DIGI in your browser: https://midigi.digimobil.es/login.
[bold]2.[/] Open DevTools with [digi.accent]F12[/].
[bold]3.[/] Copy the session (recommended: the full Cookie header):
   [digi.accent]B[/]  Network → reload → a GET request to midigi-backend-es → Request Headers → [bold]cookie[/]
      [muted](copy the whole value; not the OPTIONS request)[/]
   [digi.accent]A[/]  Storage/Application → Cookies → midigi.digimobil.es → [bold]midigi[/] → Value
      [muted](often not enough: DIGI may reject it with a 401)[/]
[bold]4.[/] Paste it below. The input is [bold]hidden[/] and is not saved in your history.

[muted]The CLI never asks for your password or tries to get around DIGI's captcha.[/]"""
)


CONSENT = mark(
    """digi will open Mi DIGI in a [bold]separate {browser} window[/] with a new, empty profile:

• It does [bold]not[/] use your usual browser profile, its cookies or saved passwords.
• You sign in yourself on DIGI's website (2FA and captcha included). digi never sees your password or codes
  and does not touch the page.
• Once DIGI accepts the session, digi keeps only the [bold]*.digimobil.es[/] cookies of that window, saves them
  like `digi auth import` does, closes the window and {cleanup}
• While the window is open, its DevTools endpoint listens on 127.0.0.1: other programs running on this computer
  could reach it.

It waits up to {minutes} min. [bold]Ctrl+C[/] cancels; your current session stays until the new one is verified.
[muted]No browser? Answer no to paste the Cookie header instead (or use --paste).[/]"""
)

NO_DISPLAY = mark(
    "No graphical display here (DISPLAY and WAYLAND_DISPLAY are not set), so no browser window can open. "
    "Sign in to Mi DIGI on another device and paste the session."
)


def _verify(sess: session.Session) -> str | None:
    """Check the session against the API. Returns the account holder name if it responds."""
    with DigiClient(sess, transport=common.TRANSPORT_FACTORY(), min_interval=common.MIN_INTERVAL) as c:
        info = c.user_info()
    return info.get("name") if isinstance(info, dict) else None


def _pasted_session(text: str, uuid: str | None, verify: bool) -> login.LoginResult:
    sess = session.parse_import(text, uuid=uuid)
    name = None
    if verify:
        with output.working(tr("Checking the session with DIGI…")):
            name = login.verify_pasted(sess, _verify)
    return login.LoginResult(sess, name, "paste")


def _save_and_report(result: login.LoginResult, *, verified: bool) -> None:
    path = session.save(result.session)
    data = result.session.public_dict() | {"verified": verified, "method": result.method, "saved_to": str(path)}
    if output.STATE.json:
        output.print_json(data)
        return
    msg = Text()
    msg.append("✓ " + tr("Session imported"), style="ok")
    if result.name:
        msg.append(" · " + tr("hello, {name}", name=result.name), style="bold")
    minutes = data.get("expires_in_minutes")
    if minutes is not None:
        msg.append("\n" + tr("Expires in {time}", time=fmt_time_left(minutes)), style="muted")
    msg.append("\n\n" + tr("Try:") + "  ", style="muted")
    msg.append("digi home", style="digi.accent")
    output.console().print(card(msg, "Mi DIGI"))


def _read_secret(prompt: str) -> str:
    if not sys.stdin.isatty():
        return sys.stdin.read()
    return getpass.getpass(prompt)


def _interactive() -> bool:
    """Someone at a terminal who can give consent and use a window (a pipe keeps the old paste behaviour)."""
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def _pick_browser() -> Path | None:
    if not browser.has_display():
        output.note(tr(NO_DISPLAY))
        return None
    try:
        exe = browser.find_browser()
    except browser.BrowserUnavailable as exc:
        output.note(f"{exc.message} " + tr("Paste the session instead."), "warn")
        return None
    if exe is None:
        output.note(
            tr("No browser selected automatically. Paste the session, or set DIGI_BROWSER to choose a browser.")
        )
    return exe


def _confirm(question: str, *, default: bool) -> bool:
    """Keep prompts entirely on stderr and accept the Spanish answer shown in the prompt."""
    choices = tr("[Y/n]") if default else tr("[y/N]")
    while True:
        print(f"{question} {choices} ", end="", file=sys.stderr, flush=True)
        line = sys.stdin.readline()
        if not line:
            raise login.LoginCancelled()
        answer = line.strip().casefold()
        if not answer:
            return default
        if answer in ("y", "yes", "s", "si", "sí"):
            return True
        if answer in ("n", "no"):
            return False


def _consent(exe: Path, timeout: int) -> bool:
    text = tr(CONSENT).format(
        browser=browser.browser_name(exe), cleanup=browser.cleanup_disclosure(exe), minutes=max(1, round(timeout / 60))
    )
    output.err_console().print(card(Text.from_markup(text), tr("Sign in with a browser window")))
    return _confirm(tr("Open the sign-in window?"), default=False)


def _browser_flow(exe: Path, timeout: int) -> login.LoginResult:
    cancel = threading.Event()
    live = None if output.STATE.json or output.STATE.plain else output.err_console()
    starting = f"[digi.accent]{tr('Starting…')}[/]"
    status = live.status(starting, spinner="dots12", spinner_style="digi.cyan") if live else None

    def on_status(message: str) -> None:
        if message.startswith("warning:"):
            # Also with --json: a profile left on disk may hold a live session, the person must know.
            print(message, file=sys.stderr, flush=True)
        elif status is not None:
            status.update(Text(message, style="digi.accent"))
        else:
            output.note(message)

    try:
        if status is not None:
            status.start()
        return login.browser_login(_verify, cancel=cancel, timeout=timeout, on_status=on_status, executable=exe)
    except KeyboardInterrupt:
        cancel.set()
        raise login.LoginCancelled() from None
    finally:
        if status is not None:
            status.stop()


@app.command("login")
@guard
def login_(
    paste: bool = typer.Option(False, "--paste", help="Paste the Cookie header from DevTools instead."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Paste the session without opening any browser."),
    uuid: str = typer.Option(None, "--uuid", help="uuid, if you are going to paste a bare token."),
    verify: bool = typer.Option(True, "--verify/--no-verify", help="Check the session against DIGI."),
    timeout: int = typer.Option(
        int(login.DEFAULT_TIMEOUT), "--timeout", min=30, max=1800, help="Seconds to wait in the browser window."
    ),
) -> None:
    """Sign in on Mi DIGI in a separate browser window and save the verified session.

    Asks for your consent first. With --paste, --no-browser, --uuid, --no-verify, when standard input is not a
    terminal or without a graphical display (a server, SSH), it asks you to paste the session instead (as
    `digi auth import`).
    """
    result = _sign_in(paste=paste, no_browser=no_browser, uuid=uuid, verify=verify, timeout=timeout)
    _save_and_report(result, verified=verify)


def _sign_in(
    *,
    paste: bool = False,
    no_browser: bool = False,
    uuid: str | None = None,
    verify: bool = True,
    timeout: int = int(login.DEFAULT_TIMEOUT),
) -> login.LoginResult:
    if _interactive() and not (paste or no_browser or uuid or not verify):
        exe = _pick_browser()
        if exe is not None:
            if _consent(exe, timeout):
                return _browser_flow(exe, timeout)
            no_browser = True
            output.note(tr("No window opened. Paste the session instead (Ctrl+C to quit)."))
    if not output.STATE.json:
        output.err_console().print(card(Text.from_markup(tr(GUIDE)), tr("Sign in to Mi DIGI")))
    if not no_browser and not browser.open_usual_browser(config.WEB_LOGIN_URL):
        output.note(tr("Open it yourself, on this or another device: {url}", url=config.WEB_LOGIN_URL))
    text = _read_secret(tr("Paste the `midigi` cookie or the Cookie header (hidden): "))
    return _pasted_session(text, uuid, verify)


def sign_in_again() -> bool:
    """Offer to recover an expired session before resuming a query, without emitting a login result."""
    # An environment token would override a fresh sign-in when the command reopens its client.
    if os.environ.get("DIGI_TOKEN") or not _interactive():
        return False
    try:
        if not sys.stdout.isatty() or not sys.stderr.isatty():
            return False
    except (AttributeError, ValueError):
        return False
    if not _confirm(tr("Your session has expired. Sign in again?"), default=True):
        return False
    session.save(_sign_in().session)
    return True


@app.command("import")
@guard
def import_(
    stdin: bool = typer.Option(False, "--stdin", help="Read the session from standard input."),
    cookie: str = typer.Option(None, "--cookie", help="Inline session (discouraged: it stays in your history)."),
    uuid: str = typer.Option(None, "--uuid", help="uuid, if you pass a bare token."),
    verify: bool = typer.Option(True, "--verify/--no-verify", help="Check the session against DIGI."),
) -> None:
    """Import the browser session (full Cookie header recommended; or the `midigi` cookie, or a token + --uuid)."""
    if cookie:
        output.note(tr("Warning: --cookie leaves the token in your shell history. Prefer `digi auth import`."), "warn")
        text = cookie
    elif stdin or not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        text = getpass.getpass(tr("Paste the `midigi` cookie or the Cookie header (hidden): "))
    _save_and_report(_pasted_session(text, uuid, verify), verified=verify)


@app.command("status")
@guard
def status(
    check: bool = typer.Option(False, "--check", help="Also ask DIGI whether it accepts the session (one request)."),
) -> None:
    """Session status, offline unless --check (expiry read from the saved session). Exits with 3 if not valid.

    With --check, a session DIGI rejects is reported like an expired one; if DIGI cannot be asked (network,
    block, outage) it fails with that error instead.
    """
    sess = session.load(required=False)
    if sess is None:
        data = {"logged_in": False}
        output.emit(data, render_auth_status)
        raise typer.Exit(NotAuthenticated.exit_code)
    data = sess.public_dict()
    if check and data["logged_in"]:  # DIGI rejects a session whose midigi_bearer has expired: no request
        try:
            with output.working(tr("Checking the session with DIGI…")):
                with DigiClient(sess, transport=common.TRANSPORT_FACTORY(), max_retries=0) as c:
                    info = c.user_info()
                if not isinstance(info, dict) or not info or info.get("_error") or info.get("error"):
                    raise ApiChanged(tr("getUserInfo did not return account information."))
        except AuthExpired:
            data |= {"logged_in": False, "verified": False}
        else:
            data["verified"] = True
    output.emit(data, partial(render_auth_status, expires_with_bearer=sess.expires_with_bearer))
    if not data["logged_in"]:
        raise typer.Exit(3)


@app.command("refresh")
@guard
def refresh(
    line: str = typer.Option(None, "--line", "-l", help="Mobile line to ask about (number, alias, ID or #)."),
) -> None:
    """Make the session last 15 more minutes: asks DIGI for a mobile line's details, which renews it.

    Two to four requests. A session that has already expired cannot be renewed (exit 3: sign in again). If DIGI
    answers but does not renew it, it fails with exit 1 and the session keeps its expiry.
    """
    with common.client() as c, output.working(tr("Renewing the session with DIGI…")):
        if c.session.source == "env":
            raise UsageError(
                tr("The session comes from DIGI_TOKEN: a renewal would not be saved anywhere."),
                hint=tr("Renew it where DIGI_TOKEN comes from, or sign in with digi auth login."),
            )
        before = c.session.expires
        target = common.select_line(common.all_lines(common.fetch_contracts(c)), line)
        renewed = c.session.expires != before or common.renew_session(c, target)
        sess = c.session
    if not renewed:
        exp = sess.expires
        raise DigiError(
            tr("DIGI did not renew the session."),
            hint=tr("It ends at {time}.", time=f"{exp.astimezone():%H:%M}") if exp else None,
        )
    saved = session.load(required=False)
    if (
        saved is None
        or saved.source != "file"
        or (saved.uuid, saved.token) != (sess.uuid, sess.token)
        or saved.expires is None
        or sess.expires is None
        or saved.expires < sess.expires
    ):
        raise DigiError(tr("DIGI renewed the session, but the renewal could not be saved."))
    data = saved.public_dict() | {"verified": True, "renewed": True}
    output.emit(data, partial(render_auth_status, expires_with_bearer=saved.expires_with_bearer))


@app.command("logout")
@guard
def logout() -> None:
    """Delete the session saved on this machine."""
    current = session.load(required=False)
    if current is not None and current.source == "env":
        raise UsageError(tr("The session comes from DIGI_TOKEN; delete the environment variable."))
    removed = session.delete()
    data = {"logged_out": True, "removed": removed}
    if output.STATE.json:
        output.print_json(data)
    else:
        msg = "✓ " + tr("Local session deleted.") if removed else tr("There was no saved session.")
        output.console().print(Text(msg, style="ok" if removed else "muted"))
        output.note(tr("To invalidate the token on the server, also sign out from the website."))
