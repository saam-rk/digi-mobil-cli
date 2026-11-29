"""Interactive terminal app (TUI) for Mi DIGI, built with Textual.

Imported lazily by ``digi tui`` (and bare ``digi`` in an interactive terminal), so the scriptable commands
never pay for loading Textual.
"""

from __future__ import annotations


def run() -> None:
    from digi_cli.tui.app import DigiApp

    DigiApp().run()
