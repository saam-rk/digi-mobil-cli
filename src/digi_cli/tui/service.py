"""Data access for the TUI: one DIGI client for the whole app, serialized and cached.

The CLI promises human pacing and no parallel requests. Textual runs fetches in thread workers, so every
call goes through a single lock and a single ``DigiClient`` (its pacing is per instance). Data is loaded when a
section is opened and refreshed only when the user asks. The one request on a timer is ``keep_alive``: the app
renews the session with it shortly before it ends, while someone is using the app (``DigiApp``).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

from textual.worker import NoActiveWorker, get_current_worker

from digi_cli import config, session
from digi_cli.api.client import DigiClient
from digi_cli.commands import common
from digi_cli.commands.home import load_billing
from digi_cli.errors import Blocked, DigiError, NotFound, UsageError
from digi_cli.i18n import tr
from digi_cli.models import (
    Account,
    Contract,
    EstimatedInvoice,
    Fiber,
    Invoice,
    Line,
    Notification,
    Recharge,
    Service,
    Usage,
    parse_account,
    parse_estimated,
    parse_fiber,
    parse_invoice,
    parse_invoices,
    parse_notifications,
    parse_recharges,
    parse_services,
    parse_usage,
)

T = TypeVar("T")

HOME_MAX_LINES = 4
ReadTimes = dict[str, datetime | None]
_reads: ContextVar[ReadTimes | None] = ContextVar("section_reads", default=None)


def _now() -> datetime:
    return datetime.now()


@contextmanager
def track_reads() -> Iterator[ReadTimes]:
    """Keep the dependencies and original query times of one section load, including cache hits."""
    times: ReadTimes = {}
    token = _reads.set(times)
    try:
        yield times
    finally:
        _reads.reset(token)


def is_fatal(exc: DigiError) -> bool:
    """Errors that must stop the whole screen: no/expired session (3) or DIGI blocking us (8)."""
    return exc.exit_code in (3, 8)


def _monotonic() -> float:
    """The clock for DIGI's ``Retry-After`` (the tests move it forward)."""
    return time.monotonic()


class Cancelled(Exception):
    """The worker that asked for this was cancelled while it waited for its turn: skip the request."""


def _raise_if_cancelled() -> None:
    try:
        worker = get_current_worker()
    except NoActiveWorker:
        return
    if worker.is_cancelled:
        raise Cancelled()


class DigiService:
    """Two locks with different jobs:

    - ``_requests`` is held by worker threads for the whole conversation with DIGI (one at a time).
    - ``_state`` guards the cache and the client reference for a moment only, so the UI thread can refresh,
      sign in or sign out without ever waiting for a request in flight.
    """

    demo = False
    settings = config

    def __init__(self) -> None:
        self._requests = threading.RLock()
        self._state = threading.Lock()
        self._client: DigiClient | None = None
        self._blocked: Blocked | None = None
        # When DIGI's Retry-After ends: monotonic, to gate refreshes, and the wall clock, to show it.
        self._retry_deadline: float | None = None
        self._retry_at: datetime | None = None
        self._cache: dict[str, tuple[Any, datetime]] = {}
        self._pending_key: str | None = None  # only one request can be in flight
        # Called (from a worker thread) after DIGI renewed the session and it was saved: the app redraws its expiry.
        self.on_renewed: Callable[[], object] | None = None

    # -- lifecycle ---------------------------------------------------------------
    def _get_client(self) -> DigiClient:
        """Call with ``_requests`` held."""
        with self._state:
            _raise_if_cancelled()
            if self._client is None:
                sess = session.load(required=True)
                assert sess is not None
                # Read the hooks at call time so the tests' monkeypatches apply.
                transport = common.TRANSPORT_FACTORY()
                self._client = DigiClient(
                    sess, transport=transport, min_interval=common.MIN_INTERVAL, on_renew=self._renewed
                )
            else:
                self._adopt_saved_renewal(self._client)
            return self._client

    @staticmethod
    def _adopt_saved_renewal(client: DigiClient) -> None:
        """A digi command run meanwhile may have renewed this same session: send its later cookie too."""
        try:
            saved = session.load(required=False)
        except DigiError:
            return
        current = client.session
        if saved is not None and saved.source == "file" and (saved.uuid, saved.token) == (current.uuid, current.token):
            client.adopt(saved.cookies)

    def _renewed(self, sess: session.Session) -> None:
        session.save_renewal(sess)
        if self.on_renewed is not None:
            self.on_renewed()

    @property
    def blocked(self) -> Blocked | None:
        with self._state:
            return self._blocked

    def retry_at(self) -> datetime | None:
        """The local time DIGI said it can be asked again (its ``Retry-After``), or None if it did not say."""
        with self._state:
            return self._retry_at if self._blocked is not None else None

    def retry_wait(self) -> float:
        """Seconds left of DIGI's ``Retry-After``; 0 when it has passed or DIGI gave none."""
        with self._state:
            if self._blocked is None or self._retry_deadline is None:
                return 0.0
            return max(self._retry_deadline - _monotonic(), 0.0)

    @contextmanager
    def _request(self) -> Iterator[None]:
        with self._requests:
            _raise_if_cancelled()
            with self._state:
                if self._blocked is not None:
                    raise self._blocked
            try:
                yield
            except Blocked as exc:
                with self._state:
                    # reset() can detach the client during I/O; the next client cannot
                    # be created until this worker releases _requests.
                    if self._client is not None:
                        self._blocked = exc
                        retry = exc.details.get("retry_after_s")
                        if isinstance(retry, (int, float)) and retry > 0:
                            self._retry_deadline = _monotonic() + retry
                            # The display date is optional; an overflow must not replace the block error.
                            with suppress(OverflowError):
                                self._retry_at = datetime.now() + timedelta(seconds=retry)
                raise

    def _unblock(self) -> None:
        """Call with ``_state`` held."""
        self._blocked = None
        self._retry_deadline = None
        self._retry_at = None

    def clear_cache(self, keys: set[str] | None = None) -> bool:
        """Invalidate the requested answers, including any in flight. Never bypass Retry-After."""
        with self._state:
            if self._retry_deadline is not None and self._retry_deadline > _monotonic():
                return False
            if keys is None:
                self._cache.clear()
            else:
                for key in keys:
                    self._cache.pop(key, None)
            if keys is None or self._pending_key in keys:
                self._pending_key = None
            self._unblock()
            return True

    def current(self, reads: ReadTimes) -> bool:
        """A different section may have refreshed an answer shared with this one."""
        with self._state:
            return all(self._cache.get(key, (None, None))[1] == when for key, when in reads.items())

    def reset(self) -> None:
        """Forget the client and every answer (login, logout, expired session). Never blocks."""
        with self._state:
            self._cache.clear()
            self._pending_key = None
            self._unblock()
            old, self._client = self._client, None
        if old is not None:
            # Close it once whatever request is using it has finished, off the UI thread.
            threading.Thread(target=self._close_when_idle, args=(old,), daemon=True).start()

    def _close_when_idle(self, client: DigiClient) -> None:
        with self._requests:
            client.close()

    def verify(self, sess: session.Session) -> str | None:
        """Check a freshly imported session against DIGI. Returns the account holder's name."""
        transport = common.TRANSPORT_FACTORY()
        with self._requests, DigiClient(sess, transport=transport, min_interval=common.MIN_INTERVAL) as c:
            _raise_if_cancelled()
            info = c.user_info()
        return info.get("name") if isinstance(info, dict) else None

    def keep_alive(self) -> bool:
        """Renew the session with DIGI (``common.renew_session``). False without a mobile line or if DIGI did not.

        Not cached, but it goes through the same lock and honours a block or ``Retry-After`` like any request.
        """
        line = self.default_line()
        if line is None:
            return False
        with self._request():
            return common.renew_session(self._get_client(), line)

    def _cached(self, key: str, fetch: Callable[[DigiClient], T]) -> T:
        reads = _reads.get()
        if reads is not None:
            # A partial page that missed this data becomes stale when another section obtains it.
            reads[key] = None
        with self._state:
            entry = self._cache.get(key)
        if entry is None:
            with self._request():
                with self._state:  # another worker may have fetched it while this one waited
                    entry = self._cache.get(key)
                    if entry is None:
                        self._pending_key = key
                if entry is None:
                    entry = (fetch(self._get_client()), _now())
                    with self._state:
                        if self._pending_key == key:
                            self._cache[key] = entry
                            self._pending_key = None
        if reads is not None:
            reads[key] = entry[1]
        return entry[0]

    # -- account and products ------------------------------------------------------
    def account(self) -> Account:
        return self._cached("account", lambda c: parse_account(c.user_info()))

    def contracts(self) -> list[Contract]:
        return self._cached("contracts", common.fetch_contracts)

    def lines(self) -> list[Line]:
        return common.all_lines(self.contracts())

    def mobile_lines(self) -> list[Line]:
        return [ln for ln in self.lines() if ln.kind == "mobile"]

    def preferred_mobiles(self) -> list[Line]:
        mobiles = self.mobile_lines()
        first = self.default_line()
        if first is not None:
            mobiles.sort(key=lambda line: line.id != first.id)
        return mobiles

    def default_line(self, kinds: tuple[str, ...] = ("mobile",)) -> Line | None:
        lines = self.lines()
        try:
            line = common.select_line(lines, None, kinds, warn=False)  # a note on stderr would land under the app
            if line.kind in kinds:
                return line
        except (NotFound, UsageError):
            pass
        return next((ln for ln in lines if ln.kind in kinds), None)

    # -- usage ----------------------------------------------------------------------
    def usage(self, line: Line) -> Usage:
        # Usage enriches its line with detail fields; keep the cached contract catalog unchanged.
        return self._cached(
            f"usage:{line.id}",
            lambda c: parse_usage(c.mobile_details(line.id, line.is_prepaid), replace(line)),
        )

    def home(self, update: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        """Show the preferred line first. Preserve partial results unless the session or DIGI blocks us."""
        contracts = self.contracts()
        data: dict[str, Any] = {
            "contracts": contracts,
            "lines": common.all_lines(contracts),
            "account": None,
            "usages": [],
            "warnings": [],
            "invoices": {},
            "estimates": {},
        }

        def publish() -> None:
            if update:
                # The worker may keep adding cards while the UI reflows an earlier snapshot.
                update({k: v.copy() if isinstance(v, (list, dict)) else v for k, v in data.items()})

        def add_usage(ln: Line) -> None:
            try:
                data["usages"].append(self.usage(ln))
            except DigiError as exc:
                if is_fatal(exc):
                    raise
                data["warnings"].append(tr("Usage of {line}: {error}", line=ln.msisdn or ln.id, error=exc.message))
            publish()

        mobiles = self.preferred_mobiles()[:HOME_MAX_LINES]
        if mobiles:
            add_usage(mobiles[0])
        else:
            publish()
        try:
            data["account"] = self.account()
        except DigiError as exc:
            if is_fatal(exc):
                raise
            data["warnings"].append(tr("Account: {error}", error=exc.message))
        publish()
        for line in mobiles[1:]:
            add_usage(line)
        load_billing(data, self.invoices, self.last_invoice, self.estimated, publish)
        return data

    # -- invoices -------------------------------------------------------------------
    def postpaid_contracts(self) -> list[Contract]:
        return [c for c in self.contracts() if not c.is_prepaid]

    def invoices(self, contract: Contract) -> list[Invoice]:
        return self._cached(f"invoices:{contract.id}", lambda c: parse_invoices(c.invoices(contract.id)))

    def last_invoice(self, contract: Contract) -> Invoice | None:
        def fetch(c: DigiClient) -> Invoice | None:
            raw = c.last_invoice(contract.id)
            return parse_invoice(raw) if isinstance(raw, dict) and raw else None

        return self._cached(f"last_invoice:{contract.id}", fetch)

    def estimated(self, contract: Contract) -> EstimatedInvoice:
        return self._cached(f"estimated:{contract.id}", lambda c: parse_estimated(c.estimated_invoice(contract.id)))

    def download_invoice(self, invoice: Invoice, folder: Path) -> tuple[Path, bool]:
        """Save the PDF in ``folder``. Never overwrites: returns ``(path, already_existed)``."""
        if not invoice.url:
            raise UsageError(tr("DIGI offers no PDF for that invoice."))
        from digi_cli.commands.invoices import _safe

        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"digi_invoice_{_safe(invoice.date or '')}_{_safe(invoice.id or '')}.pdf"
        with self._request():
            if target.is_file():
                return target, True
            content = self._get_client().download(invoice.url)
            try:
                with target.open("xb") as stream:
                    stream.write(content)
            except FileExistsError:
                if not target.is_file():
                    raise
                return target, True
        return target, False

    # -- top-ups --------------------------------------------------------------------
    def recharges(self, line: Line, days: int) -> list[Recharge]:
        def fetch(c: DigiClient) -> list[Recharge]:
            end = date.today()
            start = end - timedelta(days=days)
            return parse_recharges(c.topup_history(line.msisdn or "", start.isoformat(), end.isoformat()))

        return self._cached(f"recharges:{line.id}:{days}", fetch)

    # -- line: services and PUK ------------------------------------------------------
    def services(self, line: Line) -> list[Service]:
        def fetch(c: DigiClient) -> list[Service]:
            if not line.msisdn:
                raise NotFound(tr("That line has no associated number."))
            sources: list[tuple[str, Any]] = [("services", c.services_status(line.msisdn))]
            for key, fn in (("commercialcallsblock", c.commercial_calls_block), ("callsto118", c.calls_118)):
                try:
                    sources.append((key, fn(line.msisdn)))
                except DigiError as exc:
                    if is_fatal(exc):
                        raise
            return parse_services(*sources)

        return self._cached(f"services:{line.id}", fetch)

    def puk(self, line: Line) -> str:
        """The full PUK. Not cached: it is only requested when the user asks to see it."""
        with self._request():
            raw = self._get_client().puk(line.msisdn or "")
        value = raw.get("puk") if isinstance(raw, dict) else raw
        value = str(value or "")
        if not value:
            raise NotFound(tr("DIGI returned no PUK for this line."))
        return value

    # -- fiber and notifications ------------------------------------------------------
    def fiber(self, line: Line) -> Fiber:
        def fetch(c: DigiClient) -> Fiber:
            details = c.fiber(line.id)
            try:
                router = c.fiber_router(line.id)
            except NotFound:
                router = None
            return parse_fiber(details, router, line)

        return self._cached(f"fiber:{line.id}", fetch)

    def notifications(self, limit: int = 30) -> list[Notification]:
        return self._cached("notifications", lambda c: parse_notifications(c.notifications(limit=limit)))
