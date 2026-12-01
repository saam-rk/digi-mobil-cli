"""Sign-in logic shared by ``digi auth login`` and the app's sign-in screen.

Two ways to get a session, both verified against DIGI before anything is saved:

- **Browser window** (`browser_login`): a dedicated, temporary browser window on Mi DIGI. The person signs in there
  (password, 2FA, captcha: all on DIGI's own website) and the session cookies are handed over to the CLI.
- **Paste** (`verify_pasted`): the Cookie header copied from DevTools, for machines without a usable browser.

Neither function saves the session: the caller does it only once verification succeeded and the person did not
cancel, so a failed attempt never replaces the session that was already saved.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

from digi_cli import browser, config, session
from digi_cli.errors import AuthExpired, DigiError, NetworkError, UsageError
from digi_cli.i18n import mark, tr

DEFAULT_TIMEOUT = 300.0  # seconds the window waits for the person to sign in
POLL_INTERVAL = 1.0  # how often the throwaway profile's cookies are read (local, never reaches DIGI)
VERIFY_INTERVAL = 3.0  # minimum time between two checks against DIGI
RECHECK_INTERVAL = 30.0  # a session DIGI rejected is checked again after this long, even if nothing changed
MAX_VERIFICATIONS = 10  # checks against DIGI per attempt, then it gives up

Verify = Callable[[session.Session], "str | None"]
Status = Callable[[str], None]

PASTE_HINT = mark(
    "Paste the full Cookie header instead: Network → a GET request to midigi-backend-es → Request Headers → cookie."
)


class LoginCancelled(DigiError):
    code = "cancelled"
    exit_code = 130

    def __init__(self, message: str | None = None, **kw: Any):
        super().__init__(message or tr("Sign-in cancelled. The saved session was not changed."), **kw)


class LoginTimeout(DigiError):
    code = "auth_timeout"
    exit_code = 3


class Window(Protocol):
    leftover: Path | None
    cookies_cleared: bool

    def is_open(self) -> bool: ...

    def cookies(self) -> list[dict[str, Any]]: ...


WindowFactory = Callable[[Path, str], AbstractContextManager[Window]]


@dataclass
class LoginResult:
    session: session.Session
    name: str | None
    method: str


# -- paste ----------------------------------------------------------------------------------------------------


def verify_pasted(sess: session.Session, verify: Verify) -> str | None:
    """Verify a pasted session; a 401 with only the ``midigi`` cookie explains how to copy the full header."""
    try:
        return verify(sess)
    except AuthExpired as exc:
        if len(sess.cookies) > 1:
            raise
        missing = tr("Only the `midigi` cookie was imported.") if sess.cookies else tr("No cookies were imported.")
        raise AuthExpired(
            tr("DIGI did not accept the session (401)."),
            hint=f"{missing} {tr(PASTE_HINT)}",
            details=exc.details,
        ) from exc


# -- browser window -------------------------------------------------------------------------------------------


def _domain_matches(host: str, cookie_domain: str) -> bool:
    domain = cookie_domain.lstrip(".").lower()
    return bool(domain) and (host == domain or host.endswith("." + domain))


def digi_cookies(cookies: list[dict[str, Any]], api_host: str) -> dict[str, str]:
    """The cookies the browser would send to DIGI's API, plus ``midigi`` (it carries the uuid and the token).

    Anything outside ``*.digimobil.es`` is dropped before it is looked at.
    """
    ours = [
        c
        for c in cookies
        if isinstance(c.get("name"), str)
        and isinstance(c.get("value"), str)
        and _domain_matches(str(c.get("domain") or ""), config.ALLOWED_DOMAIN)
    ]
    # Less specific domains first, so a cookie set for the exact host wins over the same name on the parent.
    ours.sort(key=lambda c: len(str(c.get("domain") or "").lstrip(".")))
    picked: dict[str, str] = {}

    def reaches(host: str, cookie: dict[str, Any]) -> bool:
        domain = str(cookie["domain"]).lower()
        # Chromium prefixes domain cookies with a dot. Without it, the cookie is host-only.
        return host == domain or (domain.startswith(".") and _domain_matches(host, domain))

    for c in ours:
        if reaches(api_host, c):
            picked[c["name"]] = c["value"]
    if session.SESSION_COOKIE not in picked:
        web_host = urlparse(config.WEB_LOGIN_URL).hostname or ""
        for c in ours:
            if c["name"] == session.SESSION_COOKIE and reaches(web_host, c):
                picked[c["name"]] = c["value"]
    return picked


def _candidate(cookies: dict[str, str]) -> tuple[str, session.Session] | None:
    """A session to try, and a fingerprint that changes when the sign-in moves forward."""
    if session.SESSION_COOKIE not in cookies:
        return None
    try:
        sess = session.parse_import("; ".join(f"{k}={v}" for k, v in cookies.items()))
    except (UsageError, AuthExpired):
        return None  # not signed in yet (or an anonymous cookie)
    if not sess.token:
        return None
    # The midigi value (token) and the set of cookie names: other cookies' values change on their own.
    material = cookies[session.SESSION_COOKIE] + "\0" + "\0".join(sorted(cookies))
    return hashlib.sha256(material.encode()).hexdigest(), sess


def browser_login(
    verify: Verify,
    *,
    cancel: threading.Event,
    timeout: float = DEFAULT_TIMEOUT,
    on_status: Status = lambda message: None,
    executable: Path | None = None,
    open_window: WindowFactory | None = None,
    poll_interval: float = POLL_INTERVAL,
    verify_interval: float = VERIFY_INTERVAL,
    recheck_interval: float = RECHECK_INTERVAL,
    max_verifications: int = MAX_VERIFICATIONS,
    clock: Callable[[], float] = time.monotonic,
) -> LoginResult:
    """Open Mi DIGI in a throwaway browser window and wait until the person has signed in there.

    Raises ``LoginCancelled`` (cancel set or window closed), ``LoginTimeout``, ``AuthExpired`` (DIGI kept rejecting
    the session), ``Blocked`` (captcha / 403 / 429 from the API: stop at once) or ``BrowserUnavailable``.
    """
    exe = executable or browser.find_browser()
    if exe is None:
        raise browser.BrowserUnavailable()
    factory = open_window or browser.open_window
    api = urlparse(config.api_base())
    api_host = (api.hostname or "").lower()
    if api.scheme != "https" or not _domain_matches(api_host, config.ALLOWED_DOMAIN):
        # A developer override for manual imports must not redirect credentials from a live sign-in.
        raise UsageError(tr("Browser sign-in can only verify the session with an HTTPS DIGI API."))
    name = browser.browser_name(exe)

    if cancel.is_set():
        raise LoginCancelled()
    deadline = clock() + timeout
    on_status(tr("Opening Mi DIGI in a new {browser} window…", browser=name))
    window_cm = factory(exe, config.WEB_LOGIN_URL)
    window: Window | None = None
    leftover: Path | None = None
    cookies_cleared = False
    try:
        with window_cm as window:
            try:
                result = _wait_for_session(
                    window,
                    verify,
                    cancel=cancel,
                    deadline=deadline,
                    api_host=api_host,
                    on_status=on_status,
                    browser_label=name,
                    poll_interval=poll_interval,
                    verify_interval=verify_interval,
                    recheck_interval=recheck_interval,
                    max_verifications=max_verifications,
                    clock=clock,
                )
                on_status(tr("Session verified. Closing the sign-in window…"))
            except browser.WindowClosed as exc:
                raise LoginCancelled(tr("The browser window was closed before the sign-in finished.")) from exc
    except browser.BrowserUnavailable as exc:
        leftover = exc.leftover  # start-up can fail before the context manager yields a window
        raise
    finally:
        if window is not None:
            leftover = window.leftover
            cookies_cleared = window.cookies_cleared
        if leftover is not None:
            # The "warning:" prefix stays in English: the CLI and the app look for it.
            if cookies_cleared:
                message = tr(
                    "could not delete the temporary browser profile (an antivirus may be protecting it); its cookies "
                    "were cleared first, delete it yourself: {path}",
                    path=leftover,
                )
            else:
                message = tr(
                    "could not delete the temporary browser profile, delete it yourself: {path}", path=leftover
                )
            on_status("warning: " + message)
    return result


def _ticks(cancel: threading.Event, poll_interval: float) -> Iterator[None]:
    while not cancel.is_set():
        yield
        cancel.wait(poll_interval)
    raise LoginCancelled()


def _wait_for_session(
    window: Window,
    verify: Verify,
    *,
    cancel: threading.Event,
    deadline: float,
    api_host: str,
    on_status: Status,
    browser_label: str,
    poll_interval: float,
    verify_interval: float,
    recheck_interval: float,
    max_verifications: int,
    clock: Callable[[], float],
) -> LoginResult:
    on_status(
        tr(
            "Sign in to Mi DIGI in the {browser} window (2FA and captcha included). "
            "This screen continues by itself when DIGI accepts the session.",
            browser=browser_label,
        )
    )
    not_before: dict[str, float] = {}  # per candidate: a rejected one is checked again only after a while
    last_check = float("-inf")
    checks = 0
    last_error: DigiError | None = None
    for _ in _ticks(cancel, poll_interval):
        if not window.is_open():
            raise LoginCancelled(tr("The browser window was closed before the sign-in finished."))
        if clock() >= deadline:
            if isinstance(last_error, NetworkError):
                raise last_error
            if last_error is not None:
                raise LoginTimeout(
                    tr("Time is up: DIGI did not accept the session from the browser window."),
                    hint=tr("Run `digi auth login` again, or import the session by hand: digi auth login --paste"),
                )
            raise LoginTimeout(
                tr("Time is up: no signed-in Mi DIGI session appeared in the browser window."),
                hint=tr("Run `digi auth login` again (use --timeout for more time) and finish signing in."),
            )
        found = _candidate(digi_cookies(window.cookies(), api_host))
        now = clock()
        if found is None or now < not_before.get(found[0], now) or now - last_check < verify_interval:
            continue
        fingerprint, sess = found
        checks += 1
        last_check = now
        on_status(tr("Checking the session with DIGI…"))
        try:
            name = verify(sess)
        except AuthExpired as exc:
            last_error = exc
            not_before[fingerprint] = clock() + recheck_interval
            on_status(tr("DIGI has not accepted the session yet. Finish signing in in the browser window…"))
        except NetworkError as exc:
            last_error = exc
            on_status(tr("Could not reach DIGI to check the session; trying again…"))
        else:
            if cancel.is_set() or not window.is_open():
                raise LoginCancelled()
            if clock() >= deadline:
                raise LoginTimeout(tr("Time is up: the session check did not finish before the sign-in timeout."))
            return LoginResult(sess, name, "browser")
        if checks >= max_verifications:
            if isinstance(last_error, NetworkError):
                raise last_error
            raise AuthExpired(
                tr("DIGI did not accept the session from the browser window."),
                hint=tr(
                    "Sign out on the website, run `digi auth login` again, or import by hand: digi auth login --paste"
                ),
            )
    raise LoginCancelled()  # pragma: no cover - _ticks raises first
