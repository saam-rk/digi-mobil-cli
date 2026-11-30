"""The Textual application: sidebar menu, sections and the DIGI theme."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, ClassVar

from rich.text import Text
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.theme import Theme
from textual.widgets import ContentSwitcher, Footer, OptionList, Static
from textual.widgets.option_list import Option

from digi_cli import __version__, session
from digi_cli.errors import DigiError
from digi_cli.models import Line
from digi_cli.theme import BANNER, GRAD_BRAND, GRAD_HERO, PALETTE, THEME, gradient_text
from digi_cli.tui.screens import ConfirmScreen, HelpScreen, LoginScreen
from digi_cli.tui.sections import SECTIONS, FiberSection, LineSection, Section
from digi_cli.tui.service import DigiService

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

MAIN_ONLY_ACTIONS = {"goto", "refresh", "help", "logout", "focus_nav"}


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
    t.append(f"{section.TITLE:<16}")
    t.append(str(index), style="muted")
    return t


class DigiApp(App[None]):
    TITLE = "Mi DIGI"
    SUB_TITLE = "unofficial"
    CSS_PATH = "digi.tcss"

    BINDINGS: ClassVar = [
        *(Binding(str(i), f"goto('{s.KEY}')", s.TITLE, show=False) for i, s in enumerate(SECTIONS, 1)),
        Binding("r", "refresh", "Refresh"),
        Binding("question_mark", "help", "Help"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, service: DigiService | None = None) -> None:
        super().__init__()
        self.HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (100, "-wide")]
        # The Rich building blocks of digi_cli.ui use named styles (digi.accent, muted…).
        self.console.push_theme(THEME)
        self.service = service or DigiService()
        self.sections: dict[str, Section] = {}
        self.current = SECTIONS[0].KEY

    # -- layout ---------------------------------------------------------------------
    def compose(self) -> ComposeResult:
        with Horizontal(id="shell"):
            with Vertical(id="sidebar"):
                yield Static(_logo(), id="logo")
                yield OptionList(
                    *(Option(_nav_prompt(i, s), id=s.KEY) for i, s in enumerate(SECTIONS, 1)),
                    id="nav",
                )
                yield Static(id="who")
            with ContentSwitcher(initial=f"section-{SECTIONS[0].KEY}", id="content"):
                for cls in SECTIONS:
                    section = cls()
                    self.sections[cls.KEY] = section
                    yield section
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(DIGI_THEME)
        self.theme = "digi"
        self.query_one("#nav", OptionList).focus()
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
            self.push_screen(LoginScreen("Your Mi DIGI session has expired. Sign in again."))
        else:
            self.sections[self.current].activate()

    def _update_who(self) -> None:
        t = Text()
        try:
            sess = session.load(required=False)
        except DigiError:
            sess = None
        if sess is None or sess.is_expired:
            t.append("○ ", style="err")
            t.append("not signed in", style="muted")
        else:
            info = sess.public_dict()
            t.append("● ", style="ok")
            t.append("session saved", style="muted")  # not "active": nothing here asks DIGI
            days = info.get("expires_in_days")
            if days is not None and sess.expires and days < 1:
                # Drawn once, not ticking: a clock time stays true where "in 14 min" would not.
                t.append(f"\n  expires at {sess.expires.astimezone():%H:%M}", style="muted")
            elif days is not None:
                t.append(f"\n  expires in {days:g} days", style="muted")
        t.append("\nunofficial, read-only", style="muted")
        self.query_one("#who", Static).update(t)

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
        self.query_one("#nav", OptionList).focus()

    def action_refresh(self) -> None:
        current = self.sections[self.current]
        if current.loading:
            # Holding r must not queue a pile of requests against the account.
            self.notify("Still loading…", timeout=1.5)
            return
        if not self.service.clear_cache():
            # DIGI said how long to wait (Retry-After): asking earlier would only prolong the block.
            at = self.service.retry_at()
            message = f"DIGI asked to wait: try again at {at:%H:%M}." if at else "DIGI asked to wait before retrying."
            self.notify(message, severity="warning", timeout=4)
            return
        for section in self.sections.values():
            section.stale = True
        current.reload()

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_login(self) -> None:
        if isinstance(self.screen, LoginScreen):
            return
        self.push_screen(LoginScreen(can_go_back=True))

    def action_logout(self) -> None:
        try:
            current = session.load(required=False)
        except DigiError:
            current = None
        if current is not None and current.source == "env":
            self.notify("The session comes from DIGI_TOKEN: remove that environment variable.", severity="warning")
            return

        def done(confirmed: bool | None) -> None:
            if not confirmed:
                return
            session.delete()
            self._forget_everything()
            self._update_who()
            self.notify("Local session deleted. To end it on DIGI's side, also sign out on the website.")
            self.push_screen(LoginScreen())

        self.push_screen(
            ConfirmScreen("Sign out", "Delete the Mi DIGI session saved on this computer?", "Sign out"),
            done,
        )

    def get_system_commands(self, screen: Screen[Any]) -> Iterable[SystemCommand]:
        if screen is self.default_screen:
            for i, s in enumerate(SECTIONS, 1):
                yield SystemCommand(f"Go to {s.TITLE}", f"Open the {s.TITLE} section (key {i})", self._goto_cb(s.KEY))
            yield SystemCommand("Refresh", "Ask DIGI again for the data on screen (key r)", self.action_refresh)
            yield SystemCommand(
                "Sign in again", "Sign in with a browser window or paste a Cookie header", self.action_login
            )
            yield SystemCommand("Sign out", "Delete the session saved on this computer", self.action_logout)
            yield SystemCommand("Help", "Keyboard shortcuts (key ?)", self.action_help)
        yield from super().get_system_commands(screen)

    def _goto_cb(self, key: str) -> Any:
        return lambda: self.show_section(key, focus=True)

    # -- session events ------------------------------------------------------------------
    def _forget_everything(self) -> None:
        for section in self.sections.values():
            section.forget()
        self.service.reset()

    def require_login(self, exc: DigiError | None = None) -> None:
        """The session is missing or DIGI rejected it: ask for a new one."""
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
        self.notify(f"Hello{', ' + name if name else ''}! Session imported.", title="Mi DIGI", timeout=4)
        self.show_section(self.current)  # every section is stale now, so this reloads it
