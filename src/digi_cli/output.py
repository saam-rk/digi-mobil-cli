"""Output mode: JSON for machines or Rich for people (CSV where a command offers it). Errors always go to stderr."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, is_dataclass
from datetime import date, datetime
from typing import Any

from rich.console import Console

from digi_cli.errors import DigiError
from digi_cli.theme import THEME


@dataclass
class OutputState:
    json: bool = False
    plain: bool = False
    verbose: bool = False
    raw: bool = False
    forced_pretty: bool = False


STATE = OutputState()
_console: Console | None = None
_err_console: Console | None = None


def configure(
    *,
    json_flag: bool = False,
    pretty: bool = False,
    plain: bool = False,
    verbose: bool = False,
    raw: bool = False,
) -> None:
    global _console, _err_console
    env_json = os.environ.get("DIGI_OUTPUT", "").lower() == "json"
    plain = plain or bool(os.environ.get("NO_COLOR"))
    STATE.plain = plain
    STATE.verbose = verbose
    STATE.raw = raw
    STATE.forced_pretty = pretty
    STATE.json = json_flag or env_json or (not pretty and not _stdout_is_tty())
    _console = None
    _err_console = None


def _stdout_is_tty() -> bool:
    try:
        return sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def _make_console(stderr: bool = False) -> Console:
    kwargs: dict[str, Any] = {"theme": THEME, "highlight": False, "stderr": stderr}
    if STATE.plain:
        kwargs.update(no_color=True, color_system=None, emoji=False)
    elif STATE.forced_pretty and not stderr:
        kwargs.update(force_terminal=True, color_system="truecolor")
    width = os.environ.get("DIGI_WIDTH", "").strip()
    # Bound the override so a mistyped width cannot break Rich or generate enormous padding.
    if width.isdecimal() and 1 <= len(width) <= 4:
        columns = int(width)
        if columns > 0:
            kwargs["width"] = columns
    return Console(**kwargs)


def console() -> Console:
    global _console
    if _console is None:
        _console = _make_console()
    return _console


def err_console() -> Console:
    global _err_console
    if _err_console is None:
        _err_console = _make_console(stderr=True)
    return _err_console


def to_jsonable(obj: Any, include_raw: bool = False) -> Any:
    to_dict = getattr(obj, "to_dict", None)
    if callable(to_dict) and is_dataclass(obj):
        return to_dict(include_raw)
    if is_dataclass(obj) and not isinstance(obj, type):
        from dataclasses import asdict

        return asdict(obj)
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v, include_raw) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v, include_raw) for v in obj]
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    return obj


def print_json(data: Any, *, compact: bool = False) -> None:
    sys.stdout.write(
        json.dumps(to_jsonable(data, STATE.raw), ensure_ascii=False, indent=None if compact else 2, default=str)
    )
    sys.stdout.write("\n")
    sys.stdout.flush()


class _CsvBuffer(io.StringIO):
    def write(self, record: str) -> int:
        # csv.writer writes one record at a time. CRLF makes Python 3.10 quote both CR and LF in fields;
        # change only the trailing record separator, leaving field contents untouched.
        return super().write(record.removesuffix("\r\n") + "\n")


def print_csv(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> None:
    """CSV on stdout: comma-separated, a header row, UTF-8 and ``\\n`` line endings on every system."""
    buf = _CsvBuffer(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    sys.stdout.flush()
    binary = getattr(sys.stdout, "buffer", None)
    if binary is None:  # a text-only stream: nothing to translate the line endings
        sys.stdout.write(buf.getvalue())
        sys.stdout.flush()
        return
    # Bytes, so Windows' text mode does not turn "\n" into "\r\n".
    binary.write(buf.getvalue().encode("utf-8"))
    binary.flush()


def emit(data: Any, render: Callable[[Console, Any], None] | None = None) -> None:
    """Main output of a command."""
    if STATE.json or render is None:
        print_json(data)
    else:
        render(console(), data)


def fail(exc: DigiError) -> None:
    if STATE.json:
        sys.stderr.write(json.dumps({"error": exc.to_dict()}, ensure_ascii=False) + "\n")
        sys.stderr.flush()
        return
    from digi_cli.ui import render_error

    render_error(err_console(), exc)


def note(message: str, style: str = "muted") -> None:
    """Informational message for humans (stderr, never pollutes stdout)."""
    if not STATE.json:
        err_console().print(message, style=style)


@contextlib.contextmanager
def working(message: str | None = None) -> Iterator[None]:
    if STATE.json or STATE.plain or not err_console().is_terminal:
        yield
        return
    from digi_cli.i18n import tr

    message = message or tr("Querying DIGI…")
    with err_console().status(f"[digi.accent]{message}[/]", spinner="dots12", spinner_style="digi.cyan"):
        yield
