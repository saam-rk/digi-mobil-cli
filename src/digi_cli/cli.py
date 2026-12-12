"""Entry point: ``digi``."""

from __future__ import annotations

import contextlib
import sys
from typing import Any

import typer
from typer.core import TyperGroup

from digi_cli import __version__, i18n, output
from digi_cli.commands import account, auth, home, invoices, lines_extra, misc, usage
from digi_cli.i18n import tr
from digi_cli.theme import PALETTE

# Typer's own texts, in English; LocalizedGroup puts them in the chosen language before each run.
TYPER_TEXTS = {
    "OPTIONS_PANEL_TITLE": "Options",
    "COMMANDS_PANEL_TITLE": "Commands",
    "ARGUMENTS_PANEL_TITLE": "Arguments",
    "ERRORS_PANEL_TITLE": "Error",
    "ABORTED_TEXT": "Aborted.",
    "DEFAULT_STRING": "[default: {}]",
    "REQUIRED_LONG_STRING": "[required]",
    "ENVVAR_STRING": "[env var: {}]",
    "DEPRECATED_STRING": "(deprecated) ",
    "RICH_HELP": "Try [blue]'{command_path} {help_option}'[/] for help.",
}
HELP_OPTION_TEXT = "Show this message and exit."

# DIGI colors in the Typer/Click help as well.
try:
    from typer import rich_utils as _ru

    _ru.STYLE_OPTION = f"bold {PALETTE['secondary']}"
    _ru.STYLE_SWITCH = f"bold {PALETTE['cyan']}"
    _ru.STYLE_NEGATIVE_OPTION = f"bold {PALETTE['orange']}"
    _ru.STYLE_NEGATIVE_SWITCH = f"bold {PALETTE['orange']}"
    _ru.STYLE_METAVAR = f"bold {PALETTE['light']}"
    _ru.STYLE_USAGE = f"bold {PALETTE['secondary']}"
    _ru.STYLE_USAGE_COMMAND = "bold"
    _ru.STYLE_COMMANDS_TABLE_FIRST_COLUMN = f"bold {PALETTE['cyan']}"
    _ru.STYLE_OPTIONS_PANEL_BORDER = PALETTE["secondary"]
    _ru.STYLE_COMMANDS_PANEL_BORDER = PALETTE["secondary"]
    _ru.STYLE_ERRORS_PANEL_BORDER = PALETTE["red"]
    _ru.STYLE_REQUIRED_SHORT = PALETTE["red"]
    _ru.STYLE_REQUIRED_LONG = PALETTE["red"]
except Exception:  # pragma: no cover - depends on the Typer version
    pass

# Recent Typer renders "<bool>" next to every flag; in a nice help it is just noise.
try:
    from typer.core import TyperOption as _TyperOption

    _orig_display_type_rich = _TyperOption.display_type_rich

    def _display_type_rich(self, ctx):  # type: ignore[no-untyped-def]
        if getattr(self, "is_bool_flag", False):
            return None
        return _orig_display_type_rich(self, ctx)

    _TyperOption.display_type_rich = _display_type_rich  # type: ignore[method-assign]
except Exception:  # pragma: no cover
    pass

# Click builds the -h/--help option on demand, with its help text in English: translate it as it is built.
try:
    from typer._click.core import Command as _ClickCommand

    _orig_get_help_option = _ClickCommand.get_help_option

    def _get_help_option(self, ctx):  # type: ignore[no-untyped-def]
        opt = _orig_get_help_option(self, ctx)
        if opt is not None:
            opt.help = i18n.translate(HELP_OPTION_TEXT, i18n.language())
        return opt

    _ClickCommand.get_help_option = _get_help_option  # type: ignore[method-assign]

    _orig_get_usage = _ClickCommand.get_usage

    def _get_usage(self, ctx):  # type: ignore[no-untyped-def]
        text = _orig_get_usage(self, ctx)
        prefix = i18n.translate("Usage: ", i18n.language())
        return prefix + text.removeprefix("Usage: ") if text.startswith("Usage: ") else text

    _ClickCommand.get_usage = _get_usage  # type: ignore[method-assign]

    from typer.rich_utils import OptionHighlighter as _OptionHighlighter

    # Typer colors the word "Usage:"; color the translated word too.
    _OptionHighlighter.highlights = [*_OptionHighlighter.highlights, r"(?P<usage>Uso: )"]
except Exception:  # pragma: no cover
    pass


def _localize_typer(lang: str) -> None:
    try:
        from typer import rich_utils as ru
    except Exception:  # pragma: no cover - depends on the Typer version
        return
    for name, text in TYPER_TEXTS.items():
        if hasattr(ru, name):
            setattr(ru, name, i18n.translate(text, lang))


def _localize_command(cmd: Any, lang: str) -> None:
    """Translate, in place, the help of a command, its options and its subcommands (built anew for every run)."""

    def t(text: Any) -> Any:
        return i18n.translate(text, lang) if isinstance(text, str) else text

    cmd.help = t(cmd.help)
    cmd.short_help = t(cmd.short_help)
    if getattr(cmd, "rich_help_panel", None):
        cmd.rich_help_panel = t(cmd.rich_help_panel)
    for param in cmd.params:
        if getattr(param, "help", None):
            param.help = t(param.help)
        if getattr(param, "rich_help_panel", None):
            param.rich_help_panel = t(param.rich_help_panel)
    for sub in getattr(cmd, "commands", {}).values():
        _localize_command(sub, lang)


class LocalizedGroup(TyperGroup):
    """The root ``digi`` group: reads the language and translates the whole help before every run."""

    def main(self, *args: Any, **kwargs: Any) -> Any:
        lang = i18n.set_language(None)  # read again: `digi config set language` may have changed it
        _localize_typer(lang)
        _localize_command(self, lang)
        return super().main(*args, **kwargs)


HELP = (
    "[bold]digi[/] · your [bold #369BFF]Mi DIGI[/] in the terminal: usage, invoices, lines and top-ups.\n\n"
    "Run [bold]digi[/] alone for the interactive app. Every section is also one of the commands below.\n"
    "Pretty output in the terminal and [bold]JSON[/] when you redirect it or use --json.\n"
    "[dim]Unofficial client, not affiliated with DIGI Spain Telecom. For your own account only.[/]"
)

app = typer.Typer(
    name="digi",
    cls=LocalizedGroup,
    help=HELP,
    rich_markup_mode="rich",
    add_completion=True,
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)

P_APP = "Interactive app"
P_ACCOUNT = "Account and lines"
P_USE = "Usage and invoices"
P_LINE = "Line"
P_TOOLS = "Tools"


def _is_interactive() -> bool:
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def tui() -> None:
    """Interactive app: usage, invoices, lines and more, with the keyboard or the mouse."""
    _open_app(demo=False)


def demo() -> None:
    """Explore the interactive app offline with sample data. No sign-in needed."""
    _open_app(demo=True)


def _open_app(*, demo: bool) -> None:
    from digi_cli.errors import UsageError

    if not _is_interactive():
        output.fail(
            UsageError(tr("The interactive app needs a terminal."), hint=tr("For scripts use the commands: digi -h"))
        )
        raise typer.Exit(UsageError.exit_code)
    from digi_cli import tui as _tui

    if demo:
        _tui.run_demo()
    else:
        _tui.run()


def _version_cb(value: bool) -> None:
    if value:
        print(f"digimobil-cli {__version__} (unofficial)")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    json_: bool = typer.Option(False, "--json", "-j", help="JSON output (the default when stdout is not a terminal)."),
    pretty: bool = typer.Option(False, "--pretty", help="Force pretty output even when redirected."),
    plain: bool = typer.Option(False, "--plain", help="No colors or special characters (also NO_COLOR=1)."),
    raw_: bool = typer.Option(False, "--raw", help="Include the original DIGI response in the JSON."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Log requests to stderr (without secrets)."),
    _version: bool = typer.Option(False, "--version", "-V", callback=_version_cb, is_eager=True, help="Version."),
) -> None:
    output.configure(json_flag=json_, pretty=pretty, plain=plain, verbose=verbose, raw=raw_)
    if ctx.invoked_subcommand is None:
        # A person at a terminal gets the interactive app; scripts, --json and --plain keep the old output.
        if not output.STATE.json and not output.STATE.plain and _is_interactive():
            from digi_cli import tui as _tui

            _tui.run()
            return
        from digi_cli.ui import render_banner

        if output.STATE.json:
            output.print_json({"name": "digimobil-cli", "version": __version__, "help": "digi --help"})
            return
        render_banner(output.console())
        output.console().print(
            tr(
                "  [muted]App:[/] [digi.accent]digi tui[/]"
                "   [muted]Commands:[/] [digi.accent]digi auth login[/] [muted]→[/] [digi.accent]digi home[/]"
                "   [muted]Help:[/] [digi.accent]digi -h[/]"
            )
            + "\n"
        )


# Interactive app
app.command("tui", rich_help_panel=P_APP)(tui)
app.command("demo", rich_help_panel=P_APP)(demo)

# Account and lines
app.command("home", rich_help_panel=P_ACCOUNT)(home.home)
app.command("me", rich_help_panel=P_ACCOUNT)(account.me)
app.command("contracts", rich_help_panel=P_ACCOUNT)(account.contracts)
app.command("lines", rich_help_panel=P_ACCOUNT)(account.lines)
app.add_typer(auth.app, name="auth", rich_help_panel=P_ACCOUNT)

# Usage and invoices
app.command("usage", rich_help_panel=P_USE)(usage.usage)
app.command("quick", rich_help_panel=P_USE)(usage.quick)
app.add_typer(invoices.app, name="invoices", rich_help_panel=P_USE)
app.command("recharges", rich_help_panel=P_USE)(lines_extra.recharges)

# Line
app.command("services", rich_help_panel=P_LINE)(lines_extra.services)
app.command("puk", rich_help_panel=P_LINE)(lines_extra.puk)
app.command("fiber", rich_help_panel=P_LINE)(lines_extra.fiber)
app.command("notifications", rich_help_panel=P_LINE)(lines_extra.notifications)

# Tools
app.command("doctor", rich_help_panel=P_TOOLS)(misc.doctor)
app.command("raw", rich_help_panel=P_TOOLS)(misc.raw)
app.add_typer(misc.config_app, name="config", rich_help_panel=P_TOOLS)
app.command("theme", rich_help_panel=P_TOOLS)(misc.theme)
app.command("version", rich_help_panel=P_TOOLS)(misc.version)


GLOBAL_FLAGS = {"--json", "-j", "--pretty", "--plain", "--raw", "--verbose", "-v"}


def hoist_global_flags(argv: list[str]) -> list[str]:
    """Allow `digi invoices list --json`: move the global options in front of the subcommand."""
    if "--" in argv:
        cut = argv.index("--")
        head, tail = argv[:cut], argv[cut:]
    else:
        head, tail = argv, []
    flags = [a for a in head if a in GLOBAL_FLAGS]
    rest = [a for a in head if a not in GLOBAL_FLAGS]
    return flags + rest + tail


def main() -> None:
    if sys.platform == "win32":
        # Windows console: UTF-8 for the bars and special characters.
        for stream in (sys.stdout, sys.stderr):
            with contextlib.suppress(AttributeError, ValueError):
                stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    app(args=hoist_global_flags(sys.argv[1:]), prog_name="digi")


if __name__ == "__main__":
    main()
