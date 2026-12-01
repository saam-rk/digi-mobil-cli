"""HTTP client for the Mi DIGI backend.

- Human pacing: at least ``min_interval`` seconds between requests and no parallelism.
- Retries only on GET with 502/503/504 or a connection failure, at most 2.
- 401 → AuthExpired · 403/429/captcha → Blocked (no pushing further) · unexpected shape → ApiChanged.
- Of DIGI's ``Set-Cookie`` it keeps only a renewed ``midigi_bearer`` / ``midigi_device``: that is what extends the
  session past its 15 minutes (``docs/AUTHENTICATION.md``). Every other cookie is ignored.
"""

from __future__ import annotations

import contextlib
import math
import sys
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin

import httpx

from digi_cli import __version__, config
from digi_cli.api import endpoints as ep
from digi_cli.errors import (
    ApiChanged,
    AuthExpired,
    Blocked,
    DigiError,
    NetworkError,
    NotFound,
    UpstreamError,
    UsageError,
)
from digi_cli.i18n import mark, tr
from digi_cli.redact import redact
from digi_cli.session import RENEWED_COOKIES, Session

USER_AGENT = f"digimobil-cli/{__version__} (unofficial client; personal use)"

# Business error codes returned by the backend in ``_error.message``.
ERROR_CODES: dict[int, tuple[str, type[DigiError]]] = {
    401: ("JWTEXPIRED", AuthExpired),
    2007: ("INVALIDCLIENTCODE", NotFound),
    2027: ("INVALIDCONTRACT", NotFound),
    2028: ("USERNOTFOUND", NotFound),
    2029: ("CONTRACTNOTBELONGTOUSER", NotFound),
    2037: ("CONTRACTNOTPOSTPAID", UpstreamError),
    2039: ("CONTRACTNOTACTIVE", UpstreamError),
    2043: ("ISCOMPANYUSER", UpstreamError),
    3030: ("PREPAIDSIMSUSPENDED", UpstreamError),
    9000: ("CAPTCHAEXCEPTION", Blocked),
}

MESSAGES = {
    "INVALIDCONTRACT": mark("The contract does not exist or is not valid."),
    "USERNOTFOUND": mark("DIGI cannot find the user of this session."),
    "CONTRACTNOTBELONGTOUSER": mark("That contract does not belong to your account."),
    "CONTRACTNOTPOSTPAID": mark("That contract is not postpaid."),
    "CONTRACTNOTACTIVE": mark("That contract is not active."),
    "ISCOMPANYUSER": mark("Company accounts are not supported by the customer area."),
    "PREPAIDSIMSUSPENDED": mark("The prepaid SIM is suspended."),
    "CAPTCHAEXCEPTION": mark("DIGI asked for a captcha for this request."),
}

RETRY_STATUSES = {502, 503, 504}


def unwrap(body: Any) -> Any:
    """Mirror the frontend unwrapping: ``data`` → ``_result.items`` / ``_result``."""
    data = body.get("data", body) if isinstance(body, dict) else body
    if isinstance(data, dict) and data.get("_result") is not None:
        result = data["_result"]
        if isinstance(result, dict) and result.get("items") is not None:
            return result["items"]
        return result
    return data


def dig(data: Any, key: str) -> Any:
    """Older endpoints wrap the result under the method name (``data.getLastInvoice``)."""
    if isinstance(data, dict) and key in data:
        return data[key]
    return data


class DigiClient:
    def __init__(
        self,
        session: Session,
        *,
        base_url: str | None = None,
        timeout: float = 20.0,
        min_interval: float = 0.35,
        max_retries: int = 2,
        transport: httpx.BaseTransport | None = None,
        logger: Callable[[str], None] | None = None,
        on_renew: Callable[[Session], object] | None = None,
    ):
        self.session = session
        self._on_renew = on_renew
        self.base_url = (base_url or config.api_base()).rstrip("/")
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._last = 0.0
        self._log = logger
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-App": "false",
            "User-Agent": USER_AGENT,
        }
        if session.token:
            headers["Authorization"] = f"Bearer {session.token}"
        if session.cookies:
            headers["Cookie"] = session.cookie_header()
        self._http = httpx.Client(
            headers=headers,
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            event_hooks={"response": [self._discard_cookie_jar]},
        )

    def _discard_cookie_jar(self, _: httpx.Response) -> None:
        # HTTPX extracts cookies before response hooks run. Only the explicit Cookie header may carry them.
        self._http.cookies.clear()

    # -- context ----------------------------------------------------------------
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> DigiClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- core ------------------------------------------------------------------
    def _pace(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def _debug(self, msg: str) -> None:
        if self._log:
            self._log(msg)

    def url(self, path: str) -> str:
        if path.startswith("http"):
            return path
        if not path.startswith("/"):
            path = "/" + path
        if not path.startswith(ep.PREFIX + "/"):
            path = ep.PREFIX + path
        return self.base_url + path

    def request(self, method: str, path: str, params: dict[str, Any] | None = None) -> Any:
        method = method.upper()
        if method != "GET":
            # Structural guarantee of 0.1: the CLI is read-only.
            raise UsageError(tr("digimobil-cli 0.1 is read-only."))
        url = self.url(path)
        if not config.is_allowed_host(url):
            raise UsageError(tr("Host not allowed: {url}", url=url))
        clean = {k: v for k, v in (params or {}).items() if v is not None}

        attempt = 0
        while True:
            self._pace()
            t0 = time.monotonic()
            try:
                resp = self._http.request(method, url, params=clean or None)
            except httpx.TimeoutException as exc:
                if attempt < self.max_retries:
                    attempt += 1
                    time.sleep(attempt)
                    continue
                raise NetworkError(tr("DIGI did not respond in time."), hint=tr("Try again in a moment.")) from exc
            except httpx.TransportError as exc:
                if attempt < self.max_retries and isinstance(exc, httpx.ConnectError):
                    attempt += 1
                    time.sleep(attempt)
                    continue
                raise NetworkError(
                    tr("Could not connect to DIGI."),
                    hint=tr("Do you have an internet connection?"),
                    details={"error": str(exc)},
                ) from exc

            self._debug(
                f"{method} {path} {redact(clean)} → {resp.status_code} ({(time.monotonic() - t0) * 1000:.0f} ms)"
            )
            if resp.status_code in RETRY_STATUSES and attempt < self.max_retries:
                attempt += 1
                time.sleep(min(_retry_after(resp) or attempt, 10))
                continue
            self._keep_renewal(resp)
            return self._handle(resp)

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self.request("GET", path, params)

    def adopt(self, cookies: dict[str, str]) -> bool:
        """Send a later ``midigi_bearer`` / ``midigi_device`` from now on (``Session.renew``). True if taken."""
        if not self.session.renew(cookies):
            return False
        self._http.headers["Cookie"] = self.session.cookie_header()
        return True

    def _keep_renewal(self, resp: httpx.Response) -> None:
        """Take a new ``midigi_bearer`` / ``midigi_device`` from a successful answer and send it from now on."""
        if resp.status_code >= 300:
            return
        sent: dict[str, str] = {}
        for raw in resp.headers.get_list("set-cookie"):
            name, _, rest = raw.partition("=")
            if name.strip() in RENEWED_COOKIES:
                sent[name.strip()] = rest.split(";", 1)[0].strip()
        if not sent or not self.adopt(sent):
            return
        exp = self.session.expires
        self._debug(f"DIGI renewed the session (until {exp.astimezone():%H:%M:%S})" if exp else "DIGI renewed cookies")
        if self._on_renew is not None:
            # The answer already arrived: a session file that cannot be written must not fail the command.
            with contextlib.suppress(OSError, DigiError):
                self._on_renew(self.session)

    def _handle(self, resp: httpx.Response) -> Any:
        status = resp.status_code
        body: Any = None
        ctype = resp.headers.get("content-type", "")
        if "json" in ctype or resp.text[:1] in "{[":
            try:
                body = resp.json()
            except ValueError:
                body = None

        if status < 300:
            if body is None:
                raise ApiChanged(tr("DIGI returned a response that is not JSON."), details={"status": status})
            return unwrap(body)

        code = _error_code(body)
        if code is not None and code in ERROR_CODES:
            name, exc_cls = ERROR_CODES[code]
            message = tr(MESSAGES[name]) if name in MESSAGES else tr("DIGI returned error {name}.", name=name)
            details: dict[str, Any] = {"code": code, "name": name}
            if exc_cls is Blocked:
                raise _blocked(resp, message, details)
            raise exc_cls(message, details=details)
        if status == 401:
            raise AuthExpired()
        if status in (403, 429):
            if status == 429:
                raise _blocked(resp, tr("DIGI rate-limited the requests."), {"status": status})
            raise _blocked(resp, tr("DIGI rejected the request (403)."), {"status": status})
        if status == 404:
            raise NotFound(tr("DIGI cannot find that resource (404)."), details={"status": status})
        detail = {"status": status}
        if code is not None:
            detail["code"] = code
        raise UpstreamError(tr("DIGI returned an error ({status}).", status=status), details=detail)

    # -- binary download (PDF) ------------------------------------------------
    def download(self, url: str) -> bytes:
        full = url if url.startswith("http") else urljoin(self.base_url + "/", url.lstrip("/"))
        if not config.is_allowed_host(full):
            raise UsageError(tr("The PDF URL is not on digimobil.es; it is not downloaded for security."))
        self._pace()
        try:
            resp = self._http.get(full, headers={"Accept": "application/pdf"})
        except httpx.HTTPError as exc:
            raise NetworkError(tr("Could not download the PDF."), details={"error": str(exc)}) from exc
        if resp.status_code == 401:
            raise AuthExpired(
                tr("DIGI did not accept the session when downloading the PDF."),
                hint=tr("Import the full Cookie header (option B of `digi auth login`)."),
            )
        if resp.status_code >= 300:
            self._handle(resp)
        self._keep_renewal(resp)
        if not resp.content.startswith(b"%PDF"):
            raise ApiChanged(
                tr("The download is not a PDF."), details={"content_type": resp.headers.get("content-type")}
            )
        return resp.content

    # -- endpoints -------------------------------------------------------------
    @property
    def uuid(self) -> str:
        return self.session.uuid

    def user_info(self) -> Any:
        return dig(self.get(ep.USER_INFO, {"uuid": self.uuid}), "getUserInfo")

    def contracts(self) -> Any:
        return dig(self.get(ep.USER_CONTRACTS, {"uuid": self.uuid}), "getUserContracts")

    def packages_by_contract(self, contract_id: str) -> Any:
        data = self.get(ep.PACKAGES_BY_CONTRACT, {"uuid": self.uuid, "idContract": contract_id})
        return dig(data, "getUserPackagesByContract")

    def mobile_details(self, package_id: str, prepaid: bool) -> Any:
        tpl = ep.PREPAID_MOBILE if prepaid else ep.POSTPAID_MOBILE
        try:
            return self.get(tpl.format(package_id=package_id))
        except (NotFound, UpstreamError):
            # If the package is mislabeled, try the other type once.
            other = ep.POSTPAID_MOBILE if prepaid else ep.PREPAID_MOBILE
            return self.get(other.format(package_id=package_id))

    def invoices(self, contract_id: str) -> Any:
        return self.get(ep.CONTRACT_INVOICES.format(contract_id=contract_id))

    def last_invoice(self, contract_id: str) -> Any:
        return dig(self.get(ep.LAST_INVOICE, {"contractId": contract_id}), "getLastInvoice")

    def estimated_invoice(self, contract_id: str) -> Any:
        return self.get(ep.ESTIMATED_INVOICE.format(contract_id=contract_id))

    def last_recharge(self, contract_ids: list[str]) -> Any:
        return dig(self.get(ep.LAST_RECHARGE, {"contracts": ",".join(contract_ids)}), "getLastRecharge")

    def topup_history(self, msisdn: str, start: str, end: str) -> Any:
        data = self.get(ep.TOPUP_HISTORY, {"phoneNumber": msisdn, "startDate": start, "endDate": end})
        return dig(data, "getTopupHistory")

    def services_status(self, msisdn: str) -> Any:
        return dig(self.get(ep.SERVICES_STATUS, {"msisdn": msisdn}), "packageServicesStatus")

    def commercial_calls_block(self, msisdn: str) -> Any:
        return self.get(ep.COMMERCIAL_CALLS_BLOCK.format(msisdn=msisdn))

    def calls_118(self, msisdn: str) -> Any:
        return dig(self.get(ep.CALLS_118, {"msisdn": msisdn}), "callsTo118NumberStatus")

    def puk(self, msisdn: str) -> Any:
        return dig(self.get(ep.PUK, {"phoneNumber": msisdn}), "getPukNumberByMsisdn")

    def fiber(self, package_id: str) -> Any:
        return self.get(ep.FIBER.format(package_id=package_id))

    def fiber_router(self, package_id: str) -> Any:
        return self.get(ep.FIBER_ROUTER.format(package_id=package_id))

    def notifications(self, limit: int = 20, offset: int = 0) -> Any:
        return self.get(ep.NOTIFICATIONS, {"limit": limit, "offset": offset})


def _error_code(body: Any) -> int | None:
    if isinstance(body, dict):
        err = body.get("_error") or body.get("error")
        msg = err.get("message") if isinstance(err, dict) else None
        try:
            return int(msg) if msg is not None else None
        except (TypeError, ValueError):
            return None
    return None


def _blocked(resp: httpx.Response, message: str, details: dict[str, Any]) -> Blocked:
    retry = _retry_after(resp)
    if retry is not None:
        details["retry_after_s"] = retry
        message = tr("{message} and asked to wait {wait}.", message=message.removesuffix("."), wait=fmt_wait(retry))
    return Blocked(message, details=details)


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        seconds = float(resp.headers.get("retry-after", ""))
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds > 0 else None


def fmt_wait(seconds: float) -> str:
    """A ``Retry-After`` for people: ``45 s``, ``10 min``, ``2 h``."""
    if seconds < 90:
        return f"{max(round(seconds), 1)} s"
    if seconds < 90 * 60:
        return f"{round(seconds / 60)} min"
    return f"{seconds / 3600:.1f}".removesuffix(".0") + " h"


def debug_logger(stream: Any = None) -> Callable[[str], None]:
    out = stream or sys.stderr

    def _log(msg: str) -> None:
        print(f"[digi] {msg}", file=out)

    return _log
