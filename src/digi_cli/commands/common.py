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
from rich.markup import escape
from typer.exceptions import TyperException

from digi_cli import config, output, session
from digi_cli.api.client import DigiClient, debug_logger
from digi_cli.errors import AuthExpired, DigiError, NotFound, UsageError
from digi_cli.i18n import mark, tr
from digi_cli.models import KIND_LABELS, Contract, Line, parse_contracts, parse_packages
from digi_cli.ui import contract_title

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
            _fail(_unexpected(exc))

    return wrapper  # type: ignore[return-value]


def query(fn: F) -> F:
    """Guard a read-only command that emits its result only after all requests have succeeded."""

    @guard
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except AuthExpired:
            from digi_cli.commands import auth

            if output.STATE.json or kwargs.get("fmt", "").strip().lower() == "csv" or not auth.sign_in_again():
                raise
        # Re-open the client and resolve selectors against the new session. A second expiry goes to guard.
        return fn(*args, **kwargs)

    return wrapper  # type: ignore[return-value]


def _fail(exc: DigiError) -> NoReturn:
    output.fail(exc)
    raise typer.Exit(exc.exit_code) from None


def _os_error(exc: OSError) -> DigiError:
    reason = exc.strerror or type(exc).__name__  # the OS's own words, never DIGI's
    if not exc.filename:  # e.g. a closed pipe (`digi … | head`): no path to check
        return DigiError(tr("System error: {reason}.", reason=reason))
    hint = tr("Check that the path exists and that you can write to it.")
    return DigiError(tr("Could not use «{file}»: {reason}.", file=exc.filename, reason=reason), hint=hint)


def _unexpected(exc: Exception) -> DigiError:
    if output.STATE.verbose:
        print("Traceback (most recent call last; message and source omitted):", file=sys.stderr)
        for frame, line in traceback.walk_tb(exc.__traceback__):
            code = frame.f_code
            print(f'  File "{code.co_filename}", line {line}, in {code.co_name}', file=sys.stderr)
    # The exception text is not shown: it could carry pieces of a DIGI response.
    return DigiError(
        tr("Unexpected error ({error}).", error=type(exc).__name__),
        hint=tr("Run it again with --verbose to see the traceback, and report it without personal data."),
    )


@contextmanager
def client() -> Iterator[DigiClient]:
    sess = session.load(required=True)
    assert sess is not None
    logger = debug_logger() if output.STATE.verbose else None
    c = DigiClient(
        sess, transport=TRANSPORT_FACTORY(), logger=logger, min_interval=MIN_INTERVAL, on_renew=session.save_renewal
    )
    try:
        yield c
    finally:
        c.close()


def renew_session(c: DigiClient, line: Line) -> bool:
    """Ask DIGI for the answers that come with a new 15-minute ``midigi_bearer``. True if the session got longer.

    The detail of a mobile line renews it (checked on a prepaid line); if that one did not, the line's services
    (seen renewing it on the website) get one try. Nothing is cached: the point is the request itself.
    """
    before = c.session.expires
    try:
        c.mobile_details(line.id, line.is_prepaid)
    except DigiError as exc:
        if exc.exit_code in (3, 8) or not line.msisdn:  # no session, or DIGI blocked us: stop here
            raise
    if c.session.expires == before and line.msisdn:
        c.services_status(line.msisdn)
    return c.session.expires != before


def fetch_contracts(c: DigiClient) -> list[Contract]:
    contracts = parse_contracts(c.contracts())
    for ct in contracts:
        if not ct.lines and ct.id:
            try:
                ct.lines = parse_packages(c.packages_by_contract(ct.id), ct.id)
            except NotFound:
                ct.lines = []
            if ct.is_prepaid is None and ct.lines:
                # Match parse_contracts when DIGI sends the packages in a separate response.
                ct.is_prepaid = all(line.is_prepaid for line in ct.lines)
    return contracts


def all_lines(contracts: list[Contract]) -> list[Line]:
    return [ln for ct in contracts for ln in ct.lines]


def _digits(s: str) -> str:
    d = "".join(ch for ch in s if ch.isdigit())
    if len(d) == 11 and d.startswith("34"):
        d = d[2:]
    return d


def _stale_default(key: str, value: str, problem: str, used: str) -> None:
    """Tell a person (never a script: ``note`` is silent with JSON) that a saved default was not used."""
    # ``note`` prints Rich markup: the saved value and DIGI's names must not be read as tags.
    output.note(
        tr(
            "! The saved {key} «{value}» {problem}; using {used}.\n"
            "  Change it with `digi config set {key} …` or remove it with `digi config unset {key}`.",
            key=key,
            value=escape(value),
            problem=tr(problem),
            used=escape(used),
        ),
        "warn",
    )


def saved_line_problem(lines: list[Line]) -> str | None:
    """Why the configured ``default_line`` matches no single line of ``lines``, or None if it does (or is unset)."""
    default = (config.get_setting("default_line") or "").strip()
    if not default:
        return None
    try:
        _find_line(lines, default)
    except NotFound:
        return mark("is not in this account")
    except UsageError:
        return mark("matches several lines")
    return None


def select_line(
    lines: list[Line], query: str | None, kinds: tuple[str, ...] = ("mobile",), *, warn: bool = True
) -> Line:
    """Find a line by ID, number, index (#) or alias. With no query: the configured one or the first of the kind.

    The ``#`` counts every product, as ``digi lines`` shows them. A line of another kind is never returned: an
    explicit selector fails, and a configured ``default_line`` of another kind falls back to the first of the kind.
    A ``default_line`` that is no longer in the account also falls back (the CLI says so in a terminal, unless
    ``warn`` is False): only what the person typed is strict.
    """
    pool = [ln for ln in lines if ln.kind in kinds] if kinds else list(lines)
    kind_txt = "/".join(_kind_word(k) for k in kinds) if kinds else tr("any")
    query = (query or "").strip()
    if not query:
        if not pool:
            raise NotFound(
                tr("There are no {kind} lines in your account.", kind=kind_txt),
                hint=tr("See your products with: digi lines"),
            )
        default = (config.get_setting("default_line") or "").strip()
        if not default:
            return pool[0]
        problem = saved_line_problem(lines)
        if problem is not None:
            if warn:
                _stale_default("default_line", default, problem, f"{pool[0].msisdn or pool[0].id} ({pool[0].title})")
            return pool[0]
        found = _find_line(lines, default)
        return found if _of_kind(found, kinds) else pool[0]
    found = _find_line(lines, query)
    if not _of_kind(found, kinds):
        raise UsageError(
            tr(
                "«{query}» is the {kind} line «{title}»; this command needs a {needed} line.",
                query=query,
                kind=_kind_word(found.kind),
                title=found.title,
                needed=kind_txt,
            ),
            hint=tr("See your products with: digi lines"),
        )
    return found


def _kind_word(kind: str) -> str:
    """``mobile`` → "mobile" in English, "móvil" in Spanish: the kind as a word inside a sentence."""
    return tr(KIND_LABELS.get(kind, kind)).lower()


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
            tr("«{query}» matches several lines: {names}.", query=query, names=names),
            hint=tr("Use the number or the # from `digi lines`."),
        )
    raise NotFound(tr("No line «{query}» found.", query=query), hint=tr("List your lines with: digi lines"))


def _no_invoices_for_prepaid() -> NotFound:
    return NotFound(
        tr("Prepaid contracts have no invoices."),
        hint=tr("See your top-ups with: digi recharges"),
    )


def select_contract(
    contracts: list[Contract], query: str | None, postpaid: bool = False, *, warn: bool = True
) -> Contract:
    """Pick a contract. With ``postpaid=True`` prepaid contracts are never returned (they have no invoices).

    An explicit ``query`` is strict. A configured ``default_contract`` that is not in the account, or that is
    prepaid when invoices are wanted, falls back to the first eligible contract (the CLI says so in a terminal,
    unless ``warn`` is False).
    """
    if not contracts:
        raise NotFound(tr("There are no contracts in your account."))
    pool = [c for c in contracts if not postpaid or not c.is_prepaid]
    if not pool:
        raise _no_invoices_for_prepaid()
    query = (query or "").strip()
    if query:
        return _find_contract(contracts, query, postpaid)
    default = (config.get_setting("default_contract") or "").strip()
    if not default:
        return pool[0]
    try:
        found = _find_contract(contracts, default, postpaid=False)
    except NotFound:
        problem = mark("is not in this account")
    else:
        if not (postpaid and found.is_prepaid):
            return found
        problem = mark("is a prepaid contract (no invoices)")
    if warn:
        _stale_default("default_contract", default, problem, contract_title(pool[0]))
    return pool[0]


def _find_contract(contracts: list[Contract], query: str, postpaid: bool) -> Contract:
    q = query.casefold()
    found: Contract | None = None
    for c in contracts:
        if query in {c.id, c.number} or q == (c.alias or "").casefold():
            found = c
            break
    if found is None and query.isdigit() and 1 <= int(query) <= len(contracts) and len(query) <= 2:
        found = contracts[int(query) - 1]
    if found is None:
        raise NotFound(
            tr("No contract «{query}» found.", query=query), hint=tr("List your contracts with: digi contracts")
        )
    if postpaid and found.is_prepaid:
        raise _no_invoices_for_prepaid()
    return found


def is_prepaid_reply(exc: DigiError) -> bool:
    """DIGI's answer for a contract that has no invoices because it is prepaid.

    A contract whose type DIGI does not send is asked for its latest invoice anyway; for a prepaid one that is
    expected, not a failure to warn about.
    """
    return exc.details.get("name") == "CONTRACTNOTPOSTPAID"


def contract_of(contracts: list[Contract], line: Line) -> Contract | None:
    return next((c for c in contracts if c.id == line.contract_id), None)
