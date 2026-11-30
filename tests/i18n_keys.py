"""Every English text the code asks to translate: the keys the Spanish catalog must have.

Collected from the source with ``ast`` (``tr``, ``ntr``, ``mark`` and the descriptions of Textual key bindings) and
from the CLI's help as Click builds it (docstrings, option help and help panels).
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

SRC = Path(__file__).parent.parent / "src" / "digi_cli"

# Texts of Typer and Textual themselves that the app translates (see cli.TYPER_TEXTS and app.get_system_commands).
LIBRARY_TEXTS = {
    "Usage: ",
    "palette",
    "Open the command palette",
    # Textual's system commands (ctrl+p)
    "Keys",
    "Show help for the focused widget and a summary of available keys",
    "Hide the keys and widget help panel",
    "Maximize",
    "Maximize the focused widget",
    "Minimize",
    "Minimize the widget and restore to normal size",
    "Quit",
    "Quit the application as soon as possible",
    "Screenshot",
    "Save an SVG 'screenshot' of the current screen",
    "Theme",
    "Change the current theme",
}


def _literal(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def source_keys() -> dict[str, str]:
    """English text → ``file:line`` where it is first used."""
    found: dict[str, str] = {}
    for path in sorted(SRC.rglob("*.py")):
        if "locales" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            texts: list[str | None] = []
            if name in {"tr", "mark"} and node.args:
                texts.append(_literal(node.args[0]))
            elif name == "tr_in" and len(node.args) >= 2:
                context, text = _literal(node.args[0]), _literal(node.args[1])
                texts.append(f"{context}|{text}" if context and text else None)
            elif name == "ntr" and len(node.args) >= 2:
                texts += [_literal(node.args[0]), _literal(node.args[1])]
            elif name == "Binding" and len(node.args) >= 3:
                texts.append(_literal(node.args[2]))
            for text in texts:
                if text:
                    found.setdefault(text, f"{path.relative_to(SRC)}:{node.lineno}")
    return found


def help_keys() -> set[str]:
    """Help texts of every command, option and panel, as Typer hands them to Click."""
    import typer

    from digi_cli.cli import TYPER_TEXTS, app

    out: set[str] = set(TYPER_TEXTS.values()) | {"Show this message and exit."}

    def walk(cmd: Any) -> None:
        for text in (cmd.help, cmd.short_help, getattr(cmd, "rich_help_panel", None)):
            if text:
                out.add(text)
        for param in cmd.params:
            for text in (getattr(param, "help", None), getattr(param, "rich_help_panel", None)):
                if text:
                    out.add(text)
        for sub in getattr(cmd, "commands", {}).values():
            walk(sub)

    walk(typer.main.get_command(app))
    return out


def all_keys() -> set[str]:
    return set(source_keys()) | help_keys() | LIBRARY_TEXTS
