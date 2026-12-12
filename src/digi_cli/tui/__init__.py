"""Interactive terminal app (TUI) for Mi DIGI, built with Textual.

Imported lazily by ``digi tui`` (and bare ``digi`` in an interactive terminal), so the scriptable commands
never pay for loading Textual.
"""

from __future__ import annotations


def run() -> None:
    from digi_cli.tui.app import DigiApp

    DigiApp().run()


def run_demo() -> None:
    from digi_cli import i18n
    from digi_cli.tui.app import DigiApp
    from digi_cli.tui.demo import DemoService

    previous = i18n.language()
    try:
        DigiApp(service=DemoService()).run()
    finally:
        i18n.set_language(previous)
