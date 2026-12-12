"""The Textual application: sidebar menu, sections and the DIGI theme."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterable
from typing import Any, ClassVar

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.theme import Theme
from textual.widgets import ContentSwitcher, Footer, OptionList, Static
from textual.widgets.option_list import Option

from digi_cli import __version__, config, i18n, output, session
from digi_cli.errors import DigiError
from digi_cli.i18n import tr
from digi_cli.models import Line
from digi_cli.theme import BANNER, GRAD_BRAND, GRAD_HERO, PALETTE, THEME, gradient_text
from digi_cli.tui.lang import localize_bindings
from digi_cli.tui.screens import ConfirmScreen, HelpScreen, LoginScreen
from digi_cli.tui.sections import SECTIONS, FiberSection, LineSection, Section, SettingsSection, nav_key
from digi_cli.tui.service import Cancelled, DigiService

DIGI_THEME = Theme(
    name="digi",
    primary=PALETTE["secondary"],
    secondary=PALETTE["cyan"],
    accent=PALETTE["cyan"],
    warning=PALETTE["orange"],
    error=PALETTE["red"],
    success=PALETTE["green"],
    foreground="#E6F0FF",
    background=PALETTE["ink"],
    surface="#002036",
    panel=PALETTE["navy"],
    dark=True,
    variables={
        "block-cursor-background": PALETTE["primary"],
        "block-cursor-foreground": "#FFFFFF",
        "block-cursor-text-style": "bold",
        "footer-key-foreground": PALETTE["cyan"],
        "input-selection-background": f"{PALETTE['primary']} 50%",
        "border": PALETTE["secondary"],
        "scrollbar": PALETTE["track"],
    },
)

MAIN_ONLY_ACTIONS = {"goto", "refresh", "help", "logout", "focus_nav", "toggle_menu"}

# Keep-alive: every minute, if the session ends within RENEW_BEFORE seconds and someone pressed a key or used the
# mouse within ``keep_alive_minutes``, one renewal (``DigiService.keep_alive``). About one request every 10 minutes.
KEEP_ALIVE_TICK = 60.0
RENEW_BEFORE = 5 * 60.0


def _monotonic() -> float:
    """The clock of the keep-alive (the tests move it forward)."""
    return time.monotonic()


def _logo() -> Text:
    t = Text()
    for row in BANNER:
        t.append_text(gradient_text(row, GRAD_BRAND))
        t.append("\n")
    t.append_text(gradient_text("mobil", GRAD_HERO))
    t.append(f"  v{__version__}", style="muted")
    return t


def _nav_prompt(index: int, section: type[Section]) -> Text:
    t = Text()
    t.append(f" {section.ICON}  ", style=f"bold {PALETTE['cyan']}")
    t.append(f"{tr(section.TITLE):<16}")
    t.append(nav_key(index), style="muted")
    return t


class Shell(Horizontal):
    """Sidebar and sections. Rebuilt when the language changes; the data stays in the service's cache."""

    @property
    def digi_app(self) -> DigiApp:
        return self.app  # type: ignore[return-value]

    def compose(self) -> ComposeResult:
        app = self.digi_app
        app.sections = {}
        with Vertical(id="sidebar"):
            yield Static(_logo(), id="logo")
            yield OptionList(
                *(Option(_nav_prompt(i, s), id=s.KEY) for i, s in enumerate(SECTIONS, 1)),
                id="nav",
            )
            yield Static(id="who")
        with ContentSwitcher(initial=f"section-{app.current}", id="content"):
            for cls in SECTIONS:
                section = cls()
                app.sections[cls.KEY] = section
                yield section


class DigiApp(App[None]):
    TITLE = "Mi DIGI"
    SUB_TITLE = "unofficial"
    CSS_PATH = "digi.tcss"

    BINDINGS: ClassVar = [
        *(Binding(nav_key(i), f"goto('{s.KEY}')", s.TITLE, show=False) for i, s in enumerate(SECTIONS, 1)),
        Binding("r", "refresh", "Refresh"),
        Binding("m", "toggle_menu", "Menu"),
        Binding("question_mark", "help", "Help"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, service: DigiService | None = None) -> None:
        super().__init__()
        # The app is for people: its text follows the chosen language even if the CLI was started in JSON mode.
        output.STATE.json = False
        self.HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (100, "-wide")]
        # The Rich building blocks of digi_cli.ui use named styles (digi.accent, muted…).
        self.console.push_theme(THEME)
        self.service = service or DigiService()
        self.sections: dict[str, Section] = {}
        self.current = SECTIONS[0].KEY
        self._last_input = _monotonic()
        self._keeping_alive = False
        self._renewal_refused = False  # DIGI answered without renewing: no more tries for this session
        localize_bindings(self)

    # -- layout ---------------------------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Shell(id="shell")
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(DIGI_THEME)
        self.theme = "digi"
        if self.query_one("#sidebar").display:
            self.query_one("#nav", OptionList).focus()
        else:
            self.sections[self.current].focus_primary()
        if self.service.demo:
            self._update_who()
            self.sections[self.current].activate()
            return
        self.service.on_renewed = self._renewed_in_worker
        self.set_interval(KEEP_ALIVE_TICK, self.keep_alive_tick)
        try:
            sess = session.load(required=False)
        except DigiError as exc:
            self._update_who()
            self.push_screen(LoginScreen(exc.message))
            return
        self._update_who()
        if sess is None:
            self.push_screen(LoginScreen())
        elif sess.is_expired:
            self.push_screen(LoginScreen(tr("Your Mi DIGI session has expired. Sign in again.")))
        else:
            self.sections[self.current].activate()

    def _update_who(self) -> None:
        if self.service.demo:
            self.query_one("#who", Static).update(Text(tr("Offline demo\nSample data"), style="digi.cyan"))
            return
        t = Text()
        try:
            sess = session.load(required=False)
        except DigiError:
            sess = None
        if sess is None or sess.is_expired:
            t.append("○ ", style="err")
            t.append(tr("not signed in"), style="muted")
        else:
            info = sess.public_dict()
            t.append("● ", style="ok")
            t.append(tr("session saved"), style="muted")  # not "active": nothing here asks DIGI
            days = info.get("expires_in_days")
            if days is not None and sess.expires and days < 1:
                # Drawn once, not ticking: a clock time stays true where "in 14 min" would not.
                t.append("\n  " + tr("expires at {time}", time=f"{sess.expires.astimezone():%H:%M}"), style="muted")
            elif days is not None:
                t.append("\n  " + tr("expires in {days} days", days=f"{days:g}"), style="muted")
        t.append("\n" + tr("unofficial, read-only"), style="muted")
        self.query_one("#who", Static).update(t)

    # -- keep-alive ----------------------------------------------------------------------
    async def on_event(self, event: events.Event) -> None:
        # Every key and click reaches the app first, whatever has the focus (a select, a dialog, the sign-in).
        if isinstance(event, (events.Key, events.MouseDown, events.MouseScrollDown, events.MouseScrollUp)):
            self._last_input = _monotonic()
        await super().on_event(event)

    def keep_alive_tick(self) -> None:
        """Renew the session if it ends soon and someone is using the app. Never on a session from DIGI_TOKEN."""
        if self.service.demo or self._keeping_alive or self._renewal_refused:
            return
        limit = config.keep_alive_minutes()
        if limit <= 0 or _monotonic() - self._last_input > limit * 60:
            return
        if any(isinstance(screen, LoginScreen) for screen in self.screen_stack) or self.service.blocked is not None:
            return
        try:
            sess = session.load(required=False)
        except DigiError:
            return
        if sess is None or sess.source != "file" or sess.is_expired:
            return
        left = sess.seconds_left()
        if left is None or left > RENEW_BEFORE:
            return
        self._keeping_alive = True
        self.run_worker(self._keep_alive, thread=True, group="keep-alive", exit_on_error=False)

    def _keep_alive(self) -> None:
        try:
            renewed = self.service.keep_alive()
        except Cancelled:
            self.call_from_thread(self._keep_alive_done, None, None)
        except DigiError as exc:
            self.call_from_thread(self._keep_alive_done, None, exc)
        except Exception:  # a bug must not leave the keep-alive switched off for good
            self.call_from_thread(self._keep_alive_done, None, None)
        else:
            self.call_from_thread(self._keep_alive_done, renewed, None)

    def _keep_alive_done(self, renewed: bool | None, exc: DigiError | None) -> None:
        self._keeping_alive = False
        if exc is not None:
            if exc.exit_code == 3:  # DIGI no longer accepts the session
                self.require_login(exc)
            elif exc.exit_code not in (6, 8):  # DIGI's own error: asking every minute would not change it
                self._renewal_refused = True
            return  # a block is kept by the service; a network error is tried again on the next tick
        if renewed is False:
            self._renewal_refused = True
            try:
                sess = session.load(required=False)
            except DigiError:
                sess = None
            exp = sess.expires if sess else None
            message = tr("DIGI did not renew the session.")
            if exp is not None:
                message += " " + tr("It ends at {time}.", time=f"{exp.astimezone():%H:%M}")
            self.notify(message, severity="warning", timeout=6)

    def _renewed_in_worker(self) -> None:
        with contextlib.suppress(RuntimeError):  # the app is closing
            self.call_from_thread(self._update_who)

    # -- navigation ------------------------------------------------------------------
    def show_section(self, key: str, focus: bool = False) -> None:
        if key not in self.sections:
            return
        if key != self.current:
            self.sections[self.current].deactivate()
        self.current = key
        self.query_one("#content", ContentSwitcher).current = f"section-{key}"
        nav = self.query_one("#nav", OptionList)
        nav.highlighted = [s.KEY for s in SECTIONS].index(key)
        section = self.sections[key]
        section.activate()
        if focus:
            if self.size.width < 100:
                self.query_one(Shell).remove_class("-expanded")
            section.focus_primary()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "nav" and event.option.id:
            self.show_section(event.option.id, focus=True)

    def open_line(self, line: Line) -> None:
        section = self.sections[LineSection.KEY]
        assert isinstance(section, LineSection)
        section.select_line(line)
        self.show_section(LineSection.KEY, focus=True)

    def open_fiber(self, line: Line) -> None:
        section = self.sections[FiberSection.KEY]
        assert isinstance(section, FiberSection)
        section.select_line(line)
        self.show_section(FiberSection.KEY, focus=True)

    # -- actions --------------------------------------------------------------------------
    def _main_on_top(self) -> bool:
        return len(self.screen_stack) == 1

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        # Navigation only makes sense on the main screen (not under the sign-in screen or a dialog).
        return self._main_on_top() or action not in MAIN_ONLY_ACTIONS

    def action_goto(self, key: str) -> None:
        self.show_section(key, focus=True)

    def action_focus_nav(self) -> None:
        shell = self.query_one(Shell)
        shell.remove_class("-collapsed")
        shell.add_class("-expanded")
        self.query_one("#nav", OptionList).focus()

    def action_toggle_menu(self) -> None:
        if self.query_one("#sidebar").display:
            shell = self.query_one(Shell)
            shell.remove_class("-expanded")
            shell.add_class("-collapsed")
            self.sections[self.current].focus_primary()
        else:
            self.action_focus_nav()

    def action_refresh(self) -> None:
        current = self.sections[self.current]
        if current.fetching:
            # Holding r must not queue a pile of requests against the account.
            self.notify(tr("Still loading…"), timeout=1.5)
            return
        if not self.service.clear_cache(current.refresh_keys()):
            # DIGI said how long to wait (Retry-After): asking earlier would only prolong the block.
            at = self.service.retry_at()
            message = (
                tr("DIGI asked to wait: try again at {time}.", time=f"{at:%H:%M}")
                if at
                else tr("DIGI asked to wait before retrying.")
            )
            self.notify(message, severity="warning", timeout=4)
            return
        current.reload()

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_login(self) -> None:
        if self.service.demo or isinstance(self.screen, LoginScreen):
            return
        previous = self.sections[self.current]

        def cancelled(_: None) -> None:
            # A language switch rebuilt the shell underneath the sign-in screen.
            if self._main_on_top() and self.sections[self.current] is not previous:
                self.show_section(self.current, focus=True)

        self.push_screen(LoginScreen(can_go_back=True), cancelled)

    def action_logout(self) -> None:
        if self.service.demo:
            return
        try:
            current = session.load(required=False)
        except DigiError:
            current = None
        if current is not None and current.source == "env":
            self.notify(tr("The session comes from DIGI_TOKEN: remove that environment variable."), severity="warning")
            return

        def done(confirmed: bool | None) -> None:
            if not confirmed:
                return
            try:
                session.delete()
            except DigiError as exc:
                self.notify(exc.message, severity="error")
                return
            except OSError as exc:
                self.notify(tr("File operation failed: {error}", error=exc), severity="error")
                return
            self._forget_everything()
            self._update_who()
            self.notify(tr("Local session deleted. To end it on DIGI's side, also sign out on the website."))
            self.push_screen(LoginScreen())

        self.push_screen(
            ConfirmScreen(tr("Sign out"), tr("Delete the Mi DIGI session saved on this computer?"), tr("Sign out")),
            done,
        )

    def get_system_commands(self, screen: Screen[Any]) -> Iterable[SystemCommand]:
        if screen is self.default_screen:
            for i, s in enumerate(SECTIONS, 1):
                title = tr(s.TITLE)
                yield SystemCommand(
                    tr("Go to {section}", section=title),
                    tr("Open the {section} section (key {key})", section=title, key=nav_key(i)),
                    self._goto_cb(s.KEY),
                )
            refresh_hint = (
                tr("Reload the sample data (key r)")
                if self.service.demo
                else tr("Ask DIGI again for the data on screen (key r)")
            )
            yield SystemCommand(tr("Refresh"), refresh_hint, self.action_refresh)
            if not self.service.demo:
                yield SystemCommand(
                    tr("Sign in again"), tr("Sign in with a browser window or paste a Cookie header"), self.action_login
                )
                yield SystemCommand(tr("Sign out"), tr("Delete the session saved on this computer"), self.action_logout)
            yield SystemCommand(tr("Help"), tr("Keyboard shortcuts (key ?)"), self.action_help)
        # Textual's own commands (theme, keys, quit…): in the same language when the catalog knows them.
        for command in super().get_system_commands(screen):
            yield command._replace(title=tr(command.title), help=tr(command.help))

    def _goto_cb(self, key: str) -> Any:
        return lambda: self.show_section(key, focus=True)

    # -- language ----------------------------------------------------------------------
    async def change_language(self, code: str) -> None:
        """Save ``code`` as the language (of the app and of the CLI) and redraw everything in it.

        The sections are built again, but their data stays in the service's cache: a change of language never
        asks DIGI again.
        """
        code = i18n.normalize(code) or i18n.DEFAULT
        current = self.sections[self.current]
        previous_language = i18n.language()
        try:
            settings = self.service.settings.load_settings()
            settings["language"] = code
            self.service.settings.save_settings(settings)
        except OSError as exc:
            if isinstance(current, SettingsSection):
                current.reset_language_picker()
            self.notify(tr("File operation failed: {error}", error=exc), severity="error")
            return
        if i18n.set_language(code if self.service.demo else None) == previous_language:
            if isinstance(current, SettingsSection):
                current.reset_language_picker()
            if code != previous_language:
                self.notify(
                    tr(
                        "{var}={value} is set in your environment: it wins over this setting.",
                        var=i18n.ENV_VAR,
                        value=previous_language,
                    ),
                    severity="warning",
                )
            return
        localize_bindings(self)
        await self.query_one(Shell).recompose()
        self._update_who()
        new = self.sections[self.current]
        if isinstance(current, SettingsSection) and isinstance(new, SettingsSection):
            new.redraw_from(current)
        for screen in self.screen_stack[1:]:
            relabel = getattr(screen, "relabel", None)
            if relabel is not None:
                await relabel()
        self.refresh_bindings()
        if self._main_on_top():
            self.query_one("#nav", OptionList).highlighted = [s.KEY for s in SECTIONS].index(self.current)
            new.focus_primary()

    # -- session events ------------------------------------------------------------------
    def _forget_everything(self) -> None:
        for section in self.sections.values():
            section.forget()
        self.service.reset()
        self._renewal_refused = False

    def require_login(self, exc: DigiError | None = None) -> None:
        """The session is missing or DIGI rejected it: ask for a new one."""
        if self.service.demo:
            return
        self._forget_everything()
        if isinstance(self.screen, LoginScreen):
            self.screen.can_go_back = False
            return
        while not self._main_on_top():
            self.pop_screen()
        self._update_who()
        message = exc.message if exc else None
        self.push_screen(LoginScreen(message))

    def logged_in(self, name: str | None) -> None:
        self._forget_everything()
        self._update_who()
        while not self._main_on_top():
            self.pop_screen()
        message = tr("Hello, {name}! Session imported.", name=name) if name else tr("Hello! Session imported.")
        self.notify(message, title="Mi DIGI", timeout=4)
        self.show_section(self.current)  # every section is stale now, so this reloads it
