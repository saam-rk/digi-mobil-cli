"""digi auth: import, inspect and delete the Mi DIGI session."""

from __future__ import annotations

import getpass
import sys
import webbrowser

import typer
from rich.text import Text

from digi_cli import config, output, session
from digi_cli.commands.common import guard
from digi_cli.errors import AuthExpired, NotAuthenticated, UsageError
from digi_cli.ui import card, render_auth_status

app = typer.Typer(help="Mi DIGI session: guided login, import, status and logout.", no_args_is_help=True)

GUIDE = """[bold]1.[/] Sign in to Mi DIGI in your browser (it opens now).
[bold]2.[/] Open DevTools with [digi.accent]F12[/].
[bold]3.[/] Copy the session (recommended: the full Cookie header):
   [digi.accent]B[/]  Network → reload → a GET request to midigi-backend-es → Request Headers → [bold]cookie[/]
      [muted](copy the whole value; not the OPTIONS request)[/]
   [digi.accent]A[/]  Storage/Application → Cookies → midigi.digimobil.es → [bold]midigi[/] → Value
      [muted](often not enough: DIGI may reject it with a 401)[/]
[bold]4.[/] Paste it below. The input is [bold]hidden[/] and is not saved in your history.

[muted]The CLI never asks for your password or tries to get around DIGI's captcha.[/]"""


def _verify(sess: session.Session) -> str | None:
    """Check the session against the API. Returns the account holder name if it responds."""
    from digi_cli.api.client import DigiClient
    from digi_cli.commands import common

    with DigiClient(sess, transport=common.TRANSPORT_FACTORY(), min_interval=common.MIN_INTERVAL) as c:
        info = c.user_info()
    return info.get("name") if isinstance(info, dict) else None


def _do_import(text: str, uuid: str | None, verify: bool) -> None:
    sess = session.parse_import(text, uuid=uuid)
    name = None
    if verify:
        with output.working("Checking the session with DIGI…"):
            try:
                name = _verify(sess)
            except AuthExpired as exc:
                if len(sess.cookies) > 1:
                    raise
                missing = "Only the `midigi` cookie was imported." if sess.cookies else "No cookies were imported."
                raise AuthExpired(
                    "DIGI did not accept the session (401).",
                    hint=(
                        f"{missing} Sign in again and paste the full Cookie header "
                        "(option B): Network → a GET request to midigi-backend-es → Request Headers → cookie."
                    ),
                    details=exc.details,
                ) from exc
    path = session.save(sess)
    data = sess.public_dict() | {"verified": verify, "saved_to": str(path)}
    if output.STATE.json:
        output.print_json(data)
        return
    msg = Text()
    msg.append("✓ Session imported", style="ok")
    if name:
        msg.append(f" · hello, {name}", style="bold")
    days = data.get("expires_in_days")
    if days is not None:
        msg.append(f"\nExpires in {days} days", style="muted")
    msg.append("\n\nTry:  ", style="muted")
    msg.append("digi home", style="digi.accent")
    output.console().print(card(msg, "Mi DIGI"))


def _read_secret(prompt: str) -> str:
    if not sys.stdin.isatty():
        return sys.stdin.read()
    return getpass.getpass(prompt)


@app.command("login")
@guard
def login(
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open the browser."),
    uuid: str = typer.Option(None, "--uuid", help="uuid, if you are going to paste a bare token."),
    verify: bool = typer.Option(True, "--verify/--no-verify", help="Check the session against DIGI."),
) -> None:
    """Guided login: opens Mi DIGI in the browser and asks you to paste the session."""
    if not output.STATE.json:
        output.err_console().print(card(Text.from_markup(GUIDE), "Sign in to Mi DIGI"))
    if not no_browser:
        try:
            webbrowser.open(config.WEB_LOGIN_URL)
        except webbrowser.Error:
            output.note(f"Open it yourself: {config.WEB_LOGIN_URL}")
    text = _read_secret("Paste the `midigi` cookie or the Cookie header (hidden): ")
    _do_import(text, uuid, verify)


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
        output.note("Warning: --cookie leaves the token in your shell history. Prefer `digi auth import`.", "warn")
        text = cookie
    elif stdin or not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        text = getpass.getpass("Paste the `midigi` cookie or the Cookie header (hidden): ")
    _do_import(text, uuid, verify)


@app.command("status")
@guard
def status() -> None:
    """Session status without connecting (expiry only known if the token is a JWT). Exits with 3 if not valid."""
    sess = session.load(required=False)
    if sess is None:
        data = {"logged_in": False}
        output.emit(data, render_auth_status)
        raise typer.Exit(NotAuthenticated.exit_code)
    data = sess.public_dict()
    output.emit(data, render_auth_status)
    if not data["logged_in"]:
        raise typer.Exit(3)


@app.command("logout")
@guard
def logout() -> None:
    """Delete the session saved on this machine."""
    current = session.load(required=False)
    if current is not None and current.source == "env":
        raise UsageError("The session comes from DIGI_TOKEN; delete the environment variable.")
    removed = session.delete()
    data = {"logged_out": True, "removed": removed}
    if output.STATE.json:
        output.print_json(data)
    else:
        msg = "✓ Local session deleted." if removed else "There was no saved session."
        output.console().print(Text(msg, style="ok" if removed else "muted"))
        output.note("To invalidate the token on the server, also sign out from the website.")
