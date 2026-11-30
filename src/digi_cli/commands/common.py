"""Utilities shared by the commands: client, line/contract selection and error handling."""

from __future__ import annotations

import functools
import sys
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, NoReturn, TypeVar

import httpx
import typer
from typer.exceptions import TyperException

from digi_cli import config, output, session
from digi_cli.api.client import DigiClient, debug_logger
from digi_cli.errors import DigiError, NotFound, UsageError
from digi_cli.models import Contract, Line, parse_contracts, parse_packages

F = TypeVar("F", bound=Callable[..., Any])

# The tests replace this with an httpx.MockTransport.
TRANSPORT_FACTORY: Callable[[], httpx.BaseTransport | None] = lambda: None  # noqa: E731
MIN_INTERVAL: float = 0.35


def guard(fn: F) -> F:
    """Turn every error into stable output (JSON on stderr or a panel) and its exit code.

    ``DigiError`` keeps its code. A file-system error or a bug becomes ``error`` (exit 1) instead of a traceback,
    so scripts always get the JSON error line. ``typer.Exit`` and argument errors pass through untouched.
    """

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except DigiError as exc:
            _fail(exc)
        except KeyboardInterrupt:
            raise typer.Exit(130) from None
        except (typer.Exit, typer.Abort, TyperException):
            raise
        except OSError as exc:
            _fail(_os_error(exc))
        except Exception as exc:
            if output.STATE.verbose:
                traceback.print_exc(file=sys.stderr)
            # The exception text is not shown: it could carry pieces of a DIGI response.
            _fail(
                DigiError(
                    f"Unexpected error ({type(exc).__name__}).",
                    hint="Run it again with --verbose to see the traceback, and report it without personal data.",
                )
            )

    return wrapper  # type: ignore[return-value]


def _fail(exc: DigiError) -> NoReturn:
    output.fail(exc)
    raise typer.Exit(exc.exit_code) from None


def _os_error(exc: OSError) -> DigiError:
    where = f" «{exc.filename}»" if exc.filename else ""
    reason = exc.strerror or type(exc).__name__
    hint = "Check that the path exists and that you can write to it."
    return DigiError(f"Could not use{where}: {reason}.", hint=hint)


@contextmanager
def client() -> Iterator[DigiClient]:
    sess = session.load(required=True)
    assert sess is not None
    logger = debug_logger() if output.STATE.verbose else None
    c = DigiClient(sess, transport=TRANSPORT_FACTORY(), logger=logger, min_interval=MIN_INTERVAL)
    try:
        yield c
    finally:
        c.close()


def fetch_contracts(c: DigiClient) -> list[Contract]:
    contracts = parse_contracts(c.contracts())
    for ct in contracts:
        if not ct.lines and ct.id:
            try:
                ct.lines = parse_packages(c.packages_by_contract(ct.id), ct.id)
            except NotFound:
                ct.lines = []
    return contracts


def all_lines(contracts: list[Contract]) -> list[Line]:
    return [ln for ct in contracts for ln in ct.lines]


def _digits(s: str) -> str:
    d = "".join(ch for ch in s if ch.isdigit())
    if len(d) == 11 and d.startswith("34"):
        d = d[2:]
    return d


def select_line(lines: list[Line], query: str | None, kinds: tuple[str, ...] = ("mobile",)) -> Line:
    """Find a line by ID, number, index (#) or alias. With no query: the configured one or the first of the kind.

    The ``#`` counts every product, as ``digi lines`` shows them. A line of another kind is never returned: an
    explicit selector fails, and a configured ``default_line`` of another kind falls back to the first of the kind.
    """
    pool = [ln for ln in lines if ln.kind in kinds] if kinds else list(lines)
    kind_txt = "/".join(kinds) if kinds else "any"
    query = (query or "").strip()
    if not query:
        if not pool:
            raise NotFound(f"There are no {kind_txt} lines in your account.", hint="See your products with: digi lines")
        default = (config.get_setting("default_line") or "").strip()
        found = _find_line(lines, default) if default else None
        return found if found is not None and _of_kind(found, kinds) else pool[0]
    found = _find_line(lines, query)
    if not _of_kind(found, kinds):
        raise UsageError(
            f"«{query}» is the {found.kind} line «{found.title}»; this command needs a {kind_txt} line.",
            hint="See your products with: digi lines",
        )
    return found


def _of_kind(line: Line, kinds: tuple[str, ...]) -> bool:
    return not kinds or line.kind in kinds


def _find_line(lines: list[Line], query: str) -> Line:
    q = query.casefold()
    by_id = [ln for ln in lines if ln.id == query]
    if by_id:
        return by_id[0]
    digits = _digits(query)
    if len(digits) >= 6:
        exact = [ln for ln in lines if ln.msisdn and _digits(ln.msisdn) == digits]
        if exact:
            return exact[0]
        suffix = [ln for ln in lines if ln.msisdn and _digits(ln.msisdn).endswith(digits)]
        if len(suffix) == 1:
            return suffix[0]
    if query.isdigit() and 1 <= int(query) <= len(lines) and len(query) <= 2:
        return lines[int(query) - 1]
    named = [ln for ln in lines if q in {(ln.alias or "").casefold(), (ln.product or "").casefold()}]
    if len(named) == 1:
        return named[0]
    partial = [ln for ln in lines if q in (ln.alias or "").casefold() or q in (ln.product or "").casefold()]
    if len(partial) == 1:
        return partial[0]
    if len(partial) > 1:
        names = ", ".join(ln.alias or ln.product or ln.id for ln in partial[:5])
        raise UsageError(
            f"«{query}» matches several lines: {names}.", hint="Use the number or the # from `digi lines`."
        )
    raise NotFound(f"No line «{query}» found.", hint="List your lines with: digi lines")


def _no_invoices_for_prepaid() -> NotFound:
    return NotFound(
        "Prepaid contracts have no invoices.",
        hint="See your top-ups with: digi recharges",
    )


def select_contract(contracts: list[Contract], query: str | None, postpaid: bool = False) -> Contract:
    """Pick a contract. With ``postpaid=True`` prepaid contracts are never returned (they have no invoices)."""
    if not contracts:
        raise NotFound("There are no contracts in your account.")
    pool = [c for c in contracts if not postpaid or not c.is_prepaid]
    if not pool:
        raise _no_invoices_for_prepaid()
    query = (query or config.get_setting("default_contract") or "").strip()
    if not query:
        return pool[0]
    q = query.casefold()
    found: Contract | None = None
    for c in contracts:
        if query in {c.id, c.number} or q == (c.alias or "").casefold():
            found = c
            break
    if found is None and query.isdigit() and 1 <= int(query) <= len(contracts) and len(query) <= 2:
        found = contracts[int(query) - 1]
    if found is None:
        raise NotFound(f"No contract «{query}» found.", hint="List your contracts with: digi contracts")
    if postpaid and found.is_prepaid:
        raise _no_invoices_for_prepaid()
    return found


def contract_of(contracts: list[Contract], line: Line) -> Contract | None:
    return next((c for c in contracts if c.id == line.contract_id), None)
