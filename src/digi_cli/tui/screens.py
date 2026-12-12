"""Full-screen and modal screens: sign in, help and confirmation."""

from __future__ import annotations

import contextlib
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Footer, Input, Static

from digi_cli import browser, config, i18n, login, session
from digi_cli.errors import DigiError
from digi_cli.i18n import tr
from digi_cli.theme import BANNER, GRAD_BRAND, GRAD_HERO, gradient_text
from digi_cli.tui.lang import localize_bindings

if TYPE_CHECKING:
    from digi_cli.tui.app import DigiApp

GUIDE = i18n.mark(
    "[bold]1.[/] Sign in to Mi DIGI in your browser.\n"
    "[bold]2.[/] Press [digi.accent]F12[/], open [bold]Network[/] and reload the page.\n"
    "[bold]3.[/] Select a [bold]GET[/] request to [digi.accent]midigi-backend-es[/]. "
    "Under Request Headers, copy the full [bold]cookie[/] value.\n"
    "[bold]4.[/] Paste it below and press [digi.accent]Enter[/]. "
    "It stays hidden and is only saved on this computer."
)

CONSENT = i18n.mark(
    "A separate {browser} window opens on Mi DIGI with a new, empty profile: your usual browser profile, its "
    "cookies and saved passwords are not used.\n\n"
    "You sign in yourself on DIGI's website (2FA and captcha included). The app never sees your password or "
    "codes and does not touch the page. Once DIGI accepts the session, the app keeps only the *.digimobil.es "
    "cookies, closes the window and {cleanup}\n\n"
    "While the window is open, its DevTools endpoint listens on 127.0.0.1: other programs running on this "
    "computer could reach it.\n\n"
    "It waits up to {minutes} min. Esc cancels and keeps your current session."
)


class LoginScreen(Screen[None]):
    """Sign in with a browser window (or paste the session), verify it with DIGI and save it."""

    BINDINGS: ClassVar = [
        Binding("escape", "back", "Back"),
        Binding("ctrl+b", "browser_login", "Sign in with browser"),
        Binding("ctrl+o", "open_browser", "Open Mi DIGI"),
        # In both languages, so whoever cannot read the current one still finds it.
        Binding("ctrl+l", "switch_language", "Language · Idioma"),
        Binding("ctrl+q", "app.quit", "Quit"),
    ]

    def __init__(self, message: str | None = None, can_go_back: bool = False) -> None:
        super().__init__(id="login")
        localize_bindings(self)
        self.message = message
        self.can_go_back = can_go_back
        self.manual = False
        self.importing = False
        self.browser_cancel: threading.Event | None = None

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "open_browser":
            return self.manual and not self.importing
        if action == "back":
            return self.can_go_back or (self.manual and not self.importing) or self.browser_cancel is not None
        return True

    @property
    def digi_app(self) -> DigiApp:
        return self.app  # type: ignore[return-value]

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="login-scroll"), Vertical(id="login-card"):
            with Vertical(id="login-start"):
                logo = Text("\n").join(gradient_text(row, GRAD_BRAND) for row in BANNER)
                logo.append("\n").append_text(gradient_text("mobil", GRAD_HERO))
                yield Static(logo, id="login-banner")
                yield Static(Text(tr("Mi DIGI in the terminal"), style="bold"), id="login-title")
                with Horizontal(classes="login-row"):
                    yield Button(tr("Sign in with browser ↗"), id="browser-login", variant="primary")
                with Horizontal(classes="login-row"):
                    yield Button(tr("Manual sign-in"), id="manual-login")
                    # The other language, named in itself, is recognizable even if this screen isn't.
                    other = next(code for code in i18n.LANGUAGES if code != i18n.language())
                    yield Button(f"⇄ {i18n.LANGUAGES[other]}", id="language", classes="small")
                    if self.can_go_back:
                        yield Button(tr("Cancel"), id="cancel", classes="small")
                yield Static(Text(tr("This app never sees your password."), style="digi.light"), id="login-privacy")
                yield Static(Text(tr("unofficial client"), style="muted"), id="login-disclaimer")
            yield Static(id="login-status")
            with Vertical(id="manual-form"):
                with Horizontal(classes="login-row"):
                    yield Button(tr("Open Mi DIGI ↗"), id="open-browser")
                    yield Static(Text(config.WEB_LOGIN_URL, style="muted"), id="login-url")
                yield Static(Text.from_markup(tr(GUIDE)), id="login-guide")
                yield Input(password=True, placeholder=tr("Paste the Cookie header here (hidden)"), id="cookie-input")
                with Horizontal(classes="login-row"):
                    yield Button(tr("Import session"), id="import", variant="success")
                    yield Button(tr("Back"), id="back")
            if os.environ.get("DIGI_TOKEN"):
                yield Static(
                    Text(
                        tr("DIGI_TOKEN is set in your environment: it takes precedence over the session you import."),
                        style="warn",
                    ),
                    classes="login-note",
                )
        yield Footer()

    def on_mount(self) -> None:
        self._show_manual(False)
        if self.message:
            self._status(self.message, "warn", scroll=False)

    def _show_manual(self, manual: bool) -> None:
        self.manual = manual
        self.query_one("#manual-form").display = manual
        self.query_one("#login-start").display = not manual
        if not manual:
            self.query_one("#cookie-input", Input).value = ""
        focus = self.query_one("#cookie-input" if manual else "#browser-login")
        focus.focus()
        self.call_after_refresh(focus.scroll_visible, animate=False)
        self.refresh_bindings()

    async def relabel(self) -> None:
        """Draw the screen again in the new language (the app calls it after a change of language)."""
        localize_bindings(self)
        text = self.query_one("#cookie-input", Input).value
        status = self.query_one("#login-status", Static).content
        await self.recompose()
        self.query_one("#cookie-input", Input).value = text
        self.query_one("#login-status", Static).update(status)
        self._busy(self.importing)
        self._show_manual(self.manual)

    def action_switch_language(self) -> None:
        self._switch_language()

    def _switch_language(self) -> None:
        if self.importing:
            return
        other = next(code for code in i18n.LANGUAGES if code != i18n.language())
        self.app.call_later(self.digi_app.change_language, other)

    def on_unmount(self) -> None:
        # Leaving the screen or quitting the app closes the sign-in window.
        self._cancel_browser()

    def _status(self, message: str, style: str = "muted", scroll: bool = True) -> None:
        status = self.query_one("#login-status", Static)
        status.update(Text(message, style=style))
        if scroll:
            self.call_after_refresh(status.scroll_visible, animate=False)

    def _busy(self, busy: bool) -> None:
        self.importing = busy
        self.query_one("#import", Button).disabled = busy
        self.query_one("#manual-login", Button).disabled = busy
        self.query_one("#language", Button).disabled = busy
        self.query_one("#back", Button).disabled = busy and not self.can_go_back
        button = self.query_one("#browser-login", Button)
        running = self.browser_cancel is not None
        button.label = tr("Cancel browser sign-in") if running else tr("Sign in with browser ↗")
        button.variant = "error" if running else "primary"
        button.disabled = busy and not running

    def _cancel_browser(self) -> bool:
        if self.browser_cancel is None:
            return False
        self.browser_cancel.set()
        self.browser_cancel = None
        return True

    def action_back(self) -> None:
        if self._cancel_browser():
            self._busy(False)
            self._status(tr("Browser sign-in cancelled. The saved session was not changed."), "warn")
            return
        if self.manual and not self.importing:
            self._show_manual(False)
            self._status(self.message or "", "warn", scroll=False)
            return
        if self.can_go_back:
            self.workers.cancel_node(self)
            self.dismiss()

    def action_open_browser(self) -> None:
        if browser.open_usual_browser(config.WEB_LOGIN_URL):
            self.app.notify(tr("Mi DIGI opened in your browser."), timeout=3)
        else:
            self.app.notify(
                tr("Open it yourself, on this or another device: {url}", url=config.WEB_LOGIN_URL), severity="warning"
            )

    # -- browser window ---------------------------------------------------------------------------------------
    def action_browser_login(self) -> None:
        if self.browser_cancel is not None:
            self.action_back()
            return
        if self.importing:
            return
        if not browser.has_display():
            self._show_manual(True)
            self._status(
                tr(
                    "No graphical display here, so no browser window can open. Sign in to Mi DIGI on another device "
                    "and paste the Cookie header below."
                ),
                "warn",
            )
            return
        try:
            exe = browser.find_browser()
        except DigiError as exc:
            self._show_manual(True)
            self._status(f"✗ {exc.message}\n→ " + tr("Paste the Cookie header below instead."), "err")
            return
        if exe is None:
            self._show_manual(True)
            self._status(
                tr(
                    "No browser selected automatically (DIGI_BROWSER can point to one). "
                    "Paste the Cookie header below instead."
                ),
                "warn",
            )
            return
        text = tr(CONSENT).format(
            browser=browser.browser_name(exe),
            cleanup=browser.cleanup_disclosure(exe),
            minutes=max(1, round(login.DEFAULT_TIMEOUT / 60)),
        )

        def answered(ok: bool | None) -> None:
            if ok and not self.importing and self in self.app.screen_stack:
                self._start_browser_login(exe)

        self.app.push_screen(
            ConfirmScreen(tr("Sign in with a browser window"), text, tr("Open window"), variant="primary", wide=True),
            answered,
        )

    def _start_browser_login(self, exe: Path) -> None:
        self._show_manual(False)
        cancel = threading.Event()
        self.browser_cancel = cancel
        self._busy(True)
        self._status(tr("Opening the sign-in window…"), "digi.accent")
        self.run_worker(
            lambda: self._browser_login(exe, cancel), thread=True, group="browser-login", exit_on_error=False
        )

    def _browser_login(self, exe: Path, cancel: threading.Event) -> None:
        def on_status(message: str) -> None:
            if message.startswith("warning:"):
                # A notification outlives this screen and a cancelled attempt: the person must see it.
                self._from_thread(lambda: self.app.notify(message, severity="warning", timeout=60))
            elif not cancel.is_set():
                self._from_thread(self._status, message, "digi.accent")

        try:
            result = login.browser_login(
                self.digi_app.service.verify,
                cancel=cancel,
                timeout=login.DEFAULT_TIMEOUT,
                on_status=on_status,
                executable=exe,
            )
        except login.LoginCancelled as exc:
            if not cancel.is_set():  # the window was closed by hand
                self._from_thread(self._failed, exc, cancel)
            return
        except DigiError as exc:
            self._from_thread(self._failed, exc, cancel)
            return
        except Exception as exc:  # never crash the sign-in screen, never echo what the browser sent
            error = DigiError(tr("Unexpected error during the browser sign-in ({error}).", error=type(exc).__name__))
            self._from_thread(self._failed, error, cancel)
            return
        if not cancel.is_set():
            self._from_thread(self._done, result.session, result.name, cancel)

    def _from_thread(self, fn: Callable[..., None], *args: Any) -> None:
        with contextlib.suppress(RuntimeError):
            self.app.call_from_thread(fn, *args)

    # -- paste ------------------------------------------------------------------------------------------------
    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-browser":
            self.action_open_browser()
        elif event.button.id == "browser-login":
            self.action_browser_login()
        elif event.button.id == "manual-login":
            self._show_manual(True)
            self._status("", scroll=False)
        elif event.button.id == "back":
            self.action_back()
        elif event.button.id == "import":
            self._submit()
        elif event.button.id == "cancel":
            self._cancel_browser()
            self.action_back()
        elif event.button.id == "language":
            self._switch_language()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._submit()

    def _submit(self) -> None:
        if self.importing:  # a second Enter while DIGI checks the first one, or a browser sign-in is running
            return
        text = self.query_one("#cookie-input", Input).value
        if not text.strip():
            self._status(tr("Paste the Cookie header first."), "warn")
            return
        self._busy(True)
        self._status(tr("Checking the session with DIGI…"), "digi.accent")
        self.run_worker(lambda: self._import(text), thread=True, exclusive=True, group="login", exit_on_error=False)

    def _import(self, text: str) -> None:
        try:
            sess = session.parse_import(text)
            name = login.verify_pasted(sess, self.digi_app.service.verify)
        except DigiError as exc:
            self._from_thread(self._failed, exc)
            return
        except Exception as exc:  # never crash the sign-in screen
            self._from_thread(self._failed, DigiError(tr("Unexpected error: {error}", error=exc)))
            return
        self._from_thread(self._done, sess, name)

    # -- outcome ----------------------------------------------------------------------------------------------
    def _current(self, attempt: threading.Event | None) -> bool:
        """Still on screen, and (for a browser sign-in) the attempt was not cancelled or replaced."""
        if self not in self.app.screen_stack:
            return False
        return attempt is None or (attempt is self.browser_cancel and not attempt.is_set())

    def _failed(self, exc: DigiError, attempt: threading.Event | None = None) -> None:
        if not self._current(attempt):
            return
        self.browser_cancel = None
        self._busy(False)
        msg = f"✗ {exc.message}"
        if exc.hint:
            msg += f"\n→ {exc.hint}"
        self._status(msg, "err")

    def _done(self, sess: session.Session, name: str | None, attempt: threading.Event | None = None) -> None:
        # A thread can finish verification after the user cancelled the import.
        if not self._current(attempt):
            return
        self.browser_cancel = None
        try:
            session.save(sess)
        except DigiError as exc:
            self._failed(exc)
            return
        except OSError as exc:
            self._failed(DigiError(tr("Could not save the session: {error}", error=exc)))
            return
        self.query_one("#cookie-input", Input).value = ""
        self.digi_app.logged_in(name)


HELP_KEYS = [
    ("1 … 9, 0", i18n.mark("Go to a section (the numbers are in the menu)")),
    ("↑ ↓  enter", i18n.mark("Move and open in the menu, the tables and the lists")),
    ("tab", i18n.mark("Move between the menu and the content")),
    ("esc", i18n.mark("Back to the menu")),
    ("m", i18n.mark("Show or hide the menu")),
    ("r", i18n.mark("Refresh (the data never updates by itself)")),
    ("d / o", i18n.mark("Invoices: download the PDF / open the last one")),
    ("p", i18n.mark("Services & PUK: show or hide the PUK")),
    ("0", i18n.mark("Settings: language, default line and contract")),
    ("ctrl+p", i18n.mark("Command palette: every action, searchable")),
    ("q", i18n.mark("Quit")),
]


class HelpScreen(ModalScreen[None]):
    BINDINGS: ClassVar = [
        Binding("escape", "dismiss", "Close"),
        Binding("question_mark", "dismiss", "Close", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        localize_bindings(self)

    def compose(self) -> ComposeResult:
        keys = Table.grid(padding=(0, 3))
        keys.add_column(style="digi.accent", no_wrap=True)
        keys.add_column()
        for k, v in HELP_KEYS:
            keys.add_row(k, tr(v))
        body = Group(
            keys,
            Text(""),
            Text(tr("Read-only: the app never changes anything in your DIGI account."), style="muted"),
            Text(tr("Every section is also a command: digi usage --json"), style="muted"),
        )
        with Vertical(id="help-card"):
            yield Static(Text(f" {tr('Keyboard')} ", style="digi.title"), classes="modal-title")
            yield Static(body)
            yield Button(tr("Close"), id="close", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss()


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS: ClassVar = [Binding("escape", "cancel", "Cancel")]

    def __init__(
        self, title: str, message: str, confirm: str | None = None, variant: str = "error", wide: bool = False
    ) -> None:
        super().__init__(classes="-wide" if wide else None)
        localize_bindings(self)
        self.title_text = title
        self.message = message
        self.confirm = confirm or tr("Confirm")
        self.variant = variant

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-card"):
            yield Static(Text(f" {self.title_text} ", style="digi.title"), classes="modal-title")
            with VerticalScroll(id="confirm-body"):
                yield Static(Text(self.message))
            with Horizontal(classes="buttons"):
                yield Button(tr("Cancel"), id="no")
                yield Button(self.confirm, id="yes", variant=self.variant)  # type: ignore[arg-type]

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")

    def action_cancel(self) -> None:
        self.dismiss(False)
