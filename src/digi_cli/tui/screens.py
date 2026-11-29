"""Full-screen and modal screens: sign in, help and confirmation."""

from __future__ import annotations

import contextlib
import os
import webbrowser
from typing import TYPE_CHECKING, ClassVar

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Footer, Input, Static

from digi_cli import config, session
from digi_cli.errors import AuthExpired, DigiError
from digi_cli.ui import banner

if TYPE_CHECKING:
    from digi_cli.tui.app import DigiApp

GUIDE = """[bold]1.[/] Press [digi.accent]Open Mi DIGI[/] and sign in with your browser as usual.
[bold]2.[/] Open DevTools with [digi.accent]F12[/] → [bold]Network[/] and reload the page.
[bold]3.[/] Click a [bold]GET[/] request to [digi.accent]midigi-backend-es[/] (not OPTIONS) →
   Request Headers → [bold]cookie[/] → copy the whole value.
[bold]4.[/] Paste it below and press [digi.accent]Enter[/].
   It stays hidden and is only saved on this computer.

[muted]The app never asks for your password or tries to get around the captcha.[/]"""


class LoginScreen(Screen[None]):
    """Import the browser session, verify it with DIGI and save it."""

    BINDINGS: ClassVar = [
        Binding("escape", "back", "Back"),
        Binding("ctrl+o", "open_browser", "Open Mi DIGI"),
        Binding("ctrl+q", "app.quit", "Quit"),
    ]

    def __init__(self, message: str | None = None, can_go_back: bool = False) -> None:
        super().__init__(id="login")
        self.message = message
        self.can_go_back = can_go_back
        self.importing = False

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        # Without a valid session there is nothing to go back to.
        return self.can_go_back or action != "back"

    @property
    def digi_app(self) -> DigiApp:
        return self.app  # type: ignore[return-value]

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="login-scroll"), Center(), Vertical(id="login-card"):
            yield Static(banner(), id="login-banner")
            yield Static(Text.from_markup(GUIDE), id="login-guide")
            if os.environ.get("DIGI_TOKEN"):
                yield Static(
                    Text(
                        "DIGI_TOKEN is set in your environment: it takes precedence over the session you import.",
                        style="warn",
                    ),
                    classes="login-note",
                )
            with Horizontal(classes="login-row"):
                yield Button("Open Mi DIGI ↗", id="open-browser", variant="primary")
                yield Static(Text(config.WEB_LOGIN_URL, style="muted"), id="login-url")
            yield Input(
                password=True,
                placeholder="Paste the Cookie header here (hidden)",
                id="cookie-input",
            )
            with Horizontal(classes="login-row"):
                yield Button("Import session", id="import", variant="success")
                if self.can_go_back:
                    yield Button("Cancel", id="cancel")
            yield Static(id="login-status")
        yield Footer()

    def on_mount(self) -> None:
        if self.message:
            self._status(self.message, "warn")
        self.query_one("#cookie-input", Input).focus()

    def _status(self, message: str, style: str = "muted") -> None:
        self.query_one("#login-status", Static).update(Text(message, style=style))

    def action_back(self) -> None:
        if self.can_go_back:
            self.workers.cancel_node(self)
            self.dismiss()

    def action_open_browser(self) -> None:
        try:
            webbrowser.open(config.WEB_LOGIN_URL)
            self.app.notify("Mi DIGI opened in your browser.", timeout=3)
        except webbrowser.Error:
            self.app.notify(f"Open it yourself: {config.WEB_LOGIN_URL}", severity="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-browser":
            self.action_open_browser()
        elif event.button.id == "import":
            self._submit()
        elif event.button.id == "cancel":
            self.action_back()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._submit()

    def _submit(self) -> None:
        if self.importing:  # a second Enter while DIGI is checking the first one
            return
        text = self.query_one("#cookie-input", Input).value
        if not text.strip():
            self._status("Paste the Cookie header first.", "warn")
            return
        self.importing = True
        self.query_one("#import", Button).disabled = True
        self._status("Checking the session with DIGI…", "digi.accent")
        self.run_worker(lambda: self._import(text), thread=True, exclusive=True, group="login", exit_on_error=False)

    def _import(self, text: str) -> None:
        try:
            sess = session.parse_import(text)
            try:
                name = self.digi_app.service.verify(sess)
            except AuthExpired as exc:
                if len(sess.cookies) > 1:
                    raise
                raise AuthExpired(
                    "DIGI did not accept the session (401).",
                    hint=(
                        "Only the `midigi` cookie was pasted. Copy the full Cookie header instead: "
                        "Network → a GET request to midigi-backend-es → Request Headers → cookie."
                    ),
                ) from exc
        except DigiError as exc:
            with contextlib.suppress(RuntimeError):
                self.app.call_from_thread(self._failed, exc)
            return
        except Exception as exc:  # never crash the sign-in screen
            with contextlib.suppress(RuntimeError):
                self.app.call_from_thread(self._failed, DigiError(f"Unexpected error: {exc}"))
            return
        with contextlib.suppress(RuntimeError):
            self.app.call_from_thread(self._done, sess, name)

    def _failed(self, exc: DigiError) -> None:
        if self not in self.app.screen_stack:
            return
        self.importing = False
        self.query_one("#import", Button).disabled = False
        msg = f"✗ {exc.message}"
        if exc.hint:
            msg += f"\n→ {exc.hint}"
        self._status(msg, "err")

    def _done(self, sess: session.Session, name: str | None) -> None:
        # A thread can finish verification after the user cancelled the import.
        if self not in self.app.screen_stack:
            return
        try:
            session.save(sess)
        except DigiError as exc:
            self._failed(exc)
            return
        except OSError as exc:
            self._failed(DigiError(f"Could not save the session: {exc}"))
            return
        self.query_one("#cookie-input", Input).value = ""
        self.digi_app.logged_in(name)


HELP_KEYS = [
    ("1 … 9", "Go to a section (the numbers are in the menu)"),
    ("↑ ↓  enter", "Move and open in the menu, the tables and the lists"),
    ("tab", "Move between the menu and the content"),
    ("esc", "Back to the menu"),
    ("r", "Refresh: ask DIGI again (nothing refreshes by itself)"),
    ("d / o", "Invoices: download the PDF / open the last one"),
    ("p", "Services & PUK: show or hide the PUK"),
    ("ctrl+p", "Command palette: every action, searchable"),
    ("q", "Quit"),
]


class HelpScreen(ModalScreen[None]):
    BINDINGS: ClassVar = [
        Binding("escape", "dismiss", "Close"),
        Binding("question_mark", "dismiss", "Close", show=False),
    ]

    def compose(self) -> ComposeResult:
        keys = Table.grid(padding=(0, 3))
        keys.add_column(style="digi.accent", no_wrap=True)
        keys.add_column()
        for k, v in HELP_KEYS:
            keys.add_row(k, v)
        body = Group(
            keys,
            Text(""),
            Text("Read-only: the app never changes anything in your DIGI account.", style="muted"),
            Text("Scripts and agents: every section is also a command, e.g. digi usage --json", style="muted"),
        )
        with Vertical(id="help-card"):
            yield Static(Text(" Keyboard ", style="digi.title"), classes="modal-title")
            yield Static(body)
            yield Button("Close", id="close", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss()


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS: ClassVar = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, message: str, confirm: str = "Confirm") -> None:
        super().__init__()
        self.title_text = title
        self.message = message
        self.confirm = confirm

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-card"):
            yield Static(Text(f" {self.title_text} ", style="digi.title"), classes="modal-title")
            yield Static(Text(self.message))
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="no")
                yield Button(self.confirm, id="yes", variant="error")

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")

    def action_cancel(self) -> None:
        self.dismiss(False)
