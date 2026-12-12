"""Language of the text meant for people: English or Spanish.

The source code is written in English and every human-facing string goes through :func:`tr` (or :func:`ntr` when
it depends on a count). The English text is the key: the Spanish catalog in ``digi_cli.locales.es`` maps it to its
translation, and a string without one falls back to English.

Machine output never changes with the language: while the CLI writes JSON (``--json``, ``DIGI_OUTPUT=json`` or a
redirected stdout) the active language is always English, so JSON, CSV and JSON errors stay byte for byte the same.

The language comes from, in order: ``DIGI_LANG``, the ``language`` setting (``digi config set language es``, or the
app's Settings section), the system locale and finally English.
"""

from __future__ import annotations

import locale
import os
import sys
from typing import Any

DEFAULT = "en"
ENV_VAR = "DIGI_LANG"
# Shown in their own language, so a person who cannot read the current one still finds theirs.
LANGUAGES: dict[str, str] = {"en": "English", "es": "Español"}

_current: str | None = None


def normalize(value: object) -> str | None:
    """``es``, ``ES``, ``es_ES.UTF-8`` or ``es-ES`` → ``es``; anything unknown → None."""
    if not isinstance(value, str):
        return None
    code = value.strip().lower().replace("-", "_").split(".")[0].split("_")[0]
    return code if code in LANGUAGES else None


def _system_language() -> str:
    """Read the message locale without changing the process-wide locale."""
    for key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(key)
        if value:
            # Windows shells often use C.UTF-8 for encoding even on a Spanish desktop.
            if sys.platform == "win32" and value.split(".")[0] in {"C", "POSIX"}:
                continue
            return normalize(value) or DEFAULT
    try:
        return normalize(locale.getlocale()[0]) or DEFAULT
    except (ValueError, locale.Error):
        return DEFAULT


def resolve() -> str:
    """The configured language, without caching it. Never raises."""
    env = normalize(os.environ.get(ENV_VAR))
    if env:
        return env
    try:
        import json

        from digi_cli import config

        # Read only: showing the help must not create the configuration folder.
        path = config.config_dir(create=False) / "settings.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        saved = normalize(data.get("language")) if isinstance(data, dict) else None
    except Exception:  # an unreadable settings file must not break the CLI
        saved = None
    return saved or _system_language()


def language() -> str:
    """The language chosen by the person (cached after the first call)."""
    global _current
    if _current is None:
        _current = resolve()
    return _current


def set_language(code: str | None) -> str:
    """Use ``code`` from now on (None: read the configuration again). Returns the language in use."""
    global _current
    _current = normalize(code) if code is not None else None
    return language()


def active() -> str:
    """The language of the output being written: always English while the CLI writes JSON."""
    from digi_cli.output import STATE

    return DEFAULT if STATE.json else language()


def _catalog(lang: str) -> dict[str, str]:
    if lang == "es":
        from digi_cli.locales.es import MESSAGES

        return MESSAGES
    return {}


def translate(text: str, lang: str) -> str:
    """``text`` in ``lang``, without placeholders filled in. Unknown text (DIGI's own names) comes back as is."""
    if lang == DEFAULT or not text:
        return text
    return _catalog(lang).get(text, text)


def tr(text: str, /, **values: Any) -> str:
    """Translate ``text`` to the active language and fill in its ``{placeholders}`` with ``values``.

    Without ``values`` the text is returned as is: never call ``format`` on text that came from DIGI.
    """
    out = translate(text, active())
    return out.format(**values) if values else out


def tr_in(context: str, text: str, /, **values: Any) -> str:
    """``tr`` for a word that another language translates differently depending on what it describes.

    The catalog key is ``"context|text"`` (``"session|active"`` → «activa», where a service is «activo»); without
    an entry for it, ``text`` is translated as usual.
    """
    lang = active()
    key = f"{context}|{text}"
    out = _catalog(lang).get(key) if lang != DEFAULT else None
    out = out or translate(text, lang)
    return out.format(**values) if values else out


def ntr(singular: str, plural: str, n: int, /, **values: Any) -> str:
    """``tr`` for a text that depends on a count. ``{n}`` is filled in with ``n``."""
    return tr(singular if n == 1 else plural, n=n, **values)


def mark(text: str) -> str:
    """Mark ``text`` for translation where it is defined; it is translated with ``tr`` where it is shown."""
    return text
