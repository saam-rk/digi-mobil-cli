"""Language support for the Textual app: key bindings are declared in English and shown translated."""

from __future__ import annotations

from dataclasses import replace

from textual.binding import Binding
from textual.dom import DOMNode

from digi_cli.i18n import tr

_ENGLISH = "_digi_english_bindings"


def localize_bindings(node: DOMNode) -> None:
    """Show ``node``'s key bindings (footer, help) in the current language. Safe to call again after a change.

    Textual copies the class ``BINDINGS`` into each instance when it is created; the English originals are kept
    on the instance so the descriptions can be translated again when the language changes.
    """
    english: dict[str, list[Binding]] | None = getattr(node, _ENGLISH, None)
    if english is None:
        english = {key: list(bindings) for key, bindings in node._bindings.key_to_bindings.items()}
        setattr(node, _ENGLISH, english)
    node._bindings.key_to_bindings = {
        key: [
            replace(
                b,
                description=tr(b.description) if b.description else b.description,
                tooltip=tr(b.tooltip) if b.tooltip else b.tooltip,
            )
            for b in bindings
        ]
        for key, bindings in english.items()
    }
