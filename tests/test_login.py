"""Browser-assisted sign-in, offline: a fake window, a fake DevTools endpoint and synthetic cookies only."""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import UUID, FakeWindow, cdp_cookie, make_jwt, midigi_cookie, signed_in_cookies
from digi_cli import browser, config, login
from digi_cli.errors import AuthExpired, Blocked, NetworkError, UsageError

API_HOST = "midigi-backend-es.digimobil.es"


class Clock:
    """A clock that advances one second per reading, so timeouts need no real waiting."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def run(
    window: FakeWindow,
    verify: Callable[[Any], str | None],
    *,
    cancel: threading.Event | None = None,
    timeout: float = 120,
    **kw: Any,
) -> login.LoginResult:
    return login.browser_login(
        verify,
        cancel=cancel or threading.Event(),
        timeout=timeout,
        executable=Path("chrome"),
        open_window=window.factory,
        poll_interval=0,
        verify_interval=0,
        clock=kw.pop("clock", Clock()),
        **kw,
    )


# -- which cookies are kept -----------------------------------------------------------------------------------


def test_only_digi_cookies_that_reach_the_api_are_kept() -> None:
    token = make_jwt()
    cookies = [
        cdp_cookie("midigi", midigi_cookie(token)),
        cdp_cookie("sid", "api", domain=API_HOST),
        cdp_cookie("web_only", "x", domain="midigi.digimobil.es"),
        cdp_cookie("other", "x", domain=".example.com"),
        cdp_cookie("lookalike", "x", domain="evil-digimobil.es"),
        cdp_cookie("suffix", "x", domain="digimobil.es.example.com"),
    ]
    assert login.digi_cookies(cookies, API_HOST) == {"midigi": midigi_cookie(token), "sid": "api"}


def test_host_only_parent_and_unrelated_sibling_cookies_are_not_imported() -> None:
    cookies = [
        cdp_cookie("host_only", "x", domain="digimobil.es"),
        cdp_cookie("midigi", "x", domain="other.digimobil.es"),
    ]
    assert login.digi_cookies(cookies, API_HOST) == {}


def test_the_exact_host_cookie_wins_and_midigi_is_kept_from_the_website() -> None:
    cookies = [
        cdp_cookie("sid", "host", domain=API_HOST),
        cdp_cookie("sid", "parent", domain=".digimobil.es"),
        cdp_cookie("midigi", "from-web", domain="midigi.digimobil.es"),
    ]
    assert login.digi_cookies(cookies, API_HOST) == {"sid": "host", "midigi": "from-web"}


# -- the flow -------------------------------------------------------------------------------------------------


def test_waits_for_the_sign_in_verifies_once_and_returns_the_session() -> None:
    token = make_jwt()
    window = FakeWindow([[], [cdp_cookie("_ga", "1")], signed_in_cookies(token)])
    seen: list[Any] = []
    statuses: list[str] = []

    def verify(sess: Any) -> str:
        seen.append(sess)
        return "Ana"

    result = run(window, verify, on_status=statuses.append)
    assert (result.name, result.method) == ("Ana", "browser")
    assert result.session.token == token and result.session.uuid == UUID
    assert set(result.session.cookies) == {"midigi", "sid"}  # nothing from other sites
    assert len(seen) == 1 and window.closed.is_set()
    assert window.url == config.WEB_LOGIN_URL
    assert not any(token in s or "s3ss10n" in s for s in statuses)


def test_a_rejected_session_is_retried_only_when_the_cookies_change() -> None:
    token = make_jwt()
    partial = [cdp_cookie("midigi", midigi_cookie(token))]
    window = FakeWindow([partial, partial, partial, signed_in_cookies(token)])
    calls: list[set[str]] = []

    def verify(sess: Any) -> str:
        calls.append(set(sess.cookies))
        if "sid" not in sess.cookies:
            raise AuthExpired()
        return "Ana"

    assert run(window, verify).name == "Ana"
    assert calls == [{"midigi"}, {"midigi", "sid"}]


def test_timeout_without_a_session_says_so_and_never_calls_digi() -> None:
    window = FakeWindow([[cdp_cookie("_ga", "1")]])
    verify_calls: list[Any] = []
    with pytest.raises(login.LoginTimeout, match="no signed-in Mi DIGI session"):
        run(window, verify_calls.append, timeout=5)
    assert verify_calls == [] and window.closed.is_set()


def test_timeout_after_a_rejection_says_digi_did_not_accept_it() -> None:
    window = FakeWindow([signed_in_cookies(make_jwt())])

    def verify(sess: Any) -> str:
        raise AuthExpired()

    with pytest.raises(login.LoginTimeout, match="did not accept"):
        run(window, verify, timeout=6)


def test_digi_rejecting_every_attempt_stops_after_the_limit() -> None:
    frames = [signed_in_cookies(make_jwt(sub=str(i))) for i in range(10)]
    window = FakeWindow(frames)
    calls: list[Any] = []

    def verify(sess: Any) -> str:
        calls.append(sess)
        raise AuthExpired()

    with pytest.raises(AuthExpired, match="browser window"):
        run(window, verify, max_verifications=3)
    assert len(calls) == 3


def test_blocked_stops_at_once() -> None:
    window = FakeWindow([signed_in_cookies(make_jwt())])
    calls: list[Any] = []

    def verify(sess: Any) -> str:
        calls.append(sess)
        raise Blocked("captcha")

    with pytest.raises(Blocked):
        run(window, verify)
    assert len(calls) == 1 and window.closed.is_set()


def test_a_network_blip_retries_the_same_session() -> None:
    window = FakeWindow([signed_in_cookies(make_jwt())])
    attempts: list[Any] = []

    def verify(sess: Any) -> str:
        attempts.append(sess)
        if len(attempts) == 1:
            raise NetworkError("offline")
        return "Ana"

    assert run(window, verify).name == "Ana"
    assert len(attempts) == 2


def test_closing_the_window_cancels() -> None:
    window = FakeWindow([[]], open_for=2)
    with pytest.raises(login.LoginCancelled, match="window was closed"):
        run(window, lambda s: "Ana")


def test_losing_the_browser_mid_read_cancels() -> None:
    class Gone(FakeWindow):
        def cookies(self) -> list[dict[str, Any]]:
            raise browser.WindowClosed("gone")

    window = Gone()
    with pytest.raises(login.LoginCancelled, match="window was closed"):
        run(window, lambda s: "Ana")
    assert window.closed.is_set()


def test_cancel_before_and_during_verification() -> None:
    cancel = threading.Event()
    cancel.set()
    window = FakeWindow([signed_in_cookies(make_jwt())])
    with pytest.raises(login.LoginCancelled):
        run(window, lambda s: "Ana", cancel=cancel)
    assert not window.opened.is_set() and window.polls == 0

    cancel = threading.Event()

    def verify(sess: Any) -> str:
        cancel.set()  # the person cancels while DIGI answers
        return "Ana"

    with pytest.raises(login.LoginCancelled):
        run(FakeWindow([signed_in_cookies(make_jwt())]), verify, cancel=cancel)


def test_verification_cannot_succeed_after_closure_or_timeout() -> None:
    clock = Clock()
    window = FakeWindow([signed_in_cookies(make_jwt())])

    def late(sess: Any) -> str:
        clock.now += 150
        return "Ana"

    with pytest.raises(login.LoginTimeout):
        run(window, late, clock=clock)
    with pytest.raises(login.LoginCancelled):
        run(FakeWindow(window.frames, open_for=1), lambda s: "Ana")


def test_browser_verification_requires_a_digi_https_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "api_base", lambda: "https://example.invalid")
    window = FakeWindow()
    with pytest.raises(UsageError, match="HTTPS DIGI API"):
        run(window, lambda s: None)
    assert not window.opened.is_set()


def test_no_browser_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(browser, "find_browser", lambda: None)
    with pytest.raises(browser.BrowserUnavailable):
        login.browser_login(lambda s: "Ana", cancel=threading.Event())


def test_digi_browser_must_exist(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DIGI_BROWSER", str(tmp_path / "missing-browser"))
    with pytest.raises(browser.BrowserUnavailable, match="DIGI_BROWSER"):
        browser.find_browser()
    exe = tmp_path / "my-chromium"
    exe.write_text("")
    monkeypatch.setenv("DIGI_BROWSER", str(exe))
    assert browser.find_browser() == exe


def test_no_display_means_no_window_and_no_usual_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import webbrowser
    from types import SimpleNamespace
    from unittest.mock import Mock

    monkeypatch.setattr(browser, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("DISPLAY")
    # conftest makes webbrowser.open fail the test: a server must not start lynx or w3m in the terminal.
    assert browser.has_display() is False
    assert browser.open_usual_browser(config.WEB_LOGIN_URL) is False

    # A failed remote-editor helper must not fall through to the default text browser. A second explicit
    # choice should still work. Leave conftest's guard on the default webbrowser.open in place.
    failed, remote = Mock(), Mock()
    failed.open.return_value = False
    remote.open.return_value = True
    monkeypatch.setattr(webbrowser, "get", {"failed": failed, "remote": remote}.__getitem__)
    monkeypatch.setenv("BROWSER", "failed")
    assert browser.open_usual_browser(config.WEB_LOGIN_URL) is False
    failed.open.assert_called_once_with(config.WEB_LOGIN_URL)
    monkeypatch.setenv("BROWSER", f"failed{os.pathsep}remote")
    assert browser.open_usual_browser(config.WEB_LOGIN_URL) is True
    remote.open.assert_called_once_with(config.WEB_LOGIN_URL)
    monkeypatch.delenv("BROWSER")

    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert browser.has_display() is True
    for platform in ("win32", "darwin"):
        monkeypatch.setattr(browser, "sys", SimpleNamespace(platform=platform))
        monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
        assert browser.has_display() is True


def test_usual_browser_that_does_not_open_reports_false(monkeypatch: pytest.MonkeyPatch) -> None:
    import webbrowser

    monkeypatch.setattr(webbrowser, "open", lambda url: False)
    assert browser.open_usual_browser(config.WEB_LOGIN_URL) is False

    def broken(url: str) -> bool:
        raise webbrowser.Error("no runnable browser")

    monkeypatch.setattr(webbrowser, "open", broken)
    assert browser.open_usual_browser(config.WEB_LOGIN_URL) is False


def test_browser_names() -> None:
    assert browser.browser_name(Path("msedge.exe")) == "Edge"
    assert browser.browser_name(Path("google-chrome-stable")) == "Chrome"
    assert browser.browser_name(Path("chromium-browser")) == "Chromium"


def test_verify_pasted_explains_a_lonely_midigi_cookie() -> None:
    from digi_cli import session

    sess = session.parse_import(midigi_cookie("0db9" + "a" * 36))

    def reject(s: Any) -> str:
        raise AuthExpired()

    with pytest.raises(AuthExpired) as info:
        login.verify_pasted(sess, reject)
    assert "full Cookie header" in (info.value.hint or "")


# -- DevTools endpoint: a local stdlib fake -------------------------------------------------------------------


class FakeDevTools:
    """A loopback WebSocket server that answers DevTools calls like a browser would."""

    def __init__(self, handler: Callable[[dict[str, Any]], dict[str, Any] | None]) -> None:
        self.handler = handler
        self.received: list[dict[str, Any]] = []
        self.pongs: list[bytes] = []
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.path = "/devtools/browser/fake-1234"
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _recv_exact(self, conn: socket.socket, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = conn.recv(n - len(data))
            if not chunk:
                raise EOFError
            data += chunk
        return data

    @staticmethod
    def frame(opcode: int, payload: bytes, fin: bool = True) -> bytes:
        n = len(payload)
        head = bytes([(0x80 if fin else 0) | opcode])
        if n < 126:
            head += bytes([n])
        elif n < 65536:
            head += bytes([126]) + struct.pack(">H", n)
        else:
            head += bytes([127]) + struct.pack(">Q", n)
        return head + payload

    def _serve(self) -> None:
        conn, _ = self.server.accept()
        with conn:
            head = b""
            while b"\r\n\r\n" not in head:
                head += conn.recv(4096)
            key = next(
                line.split(b":", 1)[1].strip()
                for line in head.split(b"\r\n")
                if line.lower().startswith(b"sec-websocket-key")
            )
            assert b"origin:" not in head.lower()  # a non-browser client sends no Origin
            accept = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            conn.sendall(
                b"HTTP/1.1 101 WebSocket Protocol Handshake\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n"
            )
            try:
                while True:
                    b0, b1 = self._recv_exact(conn, 2)
                    n = b1 & 0x7F
                    if n == 126:
                        n = struct.unpack(">H", self._recv_exact(conn, 2))[0]
                    elif n == 127:
                        n = struct.unpack(">Q", self._recv_exact(conn, 8))[0]
                    assert b1 & 0x80, "client frames must be masked"
                    mask = self._recv_exact(conn, 4)
                    payload = bytes(b ^ mask[i % 4] for i, b in enumerate(self._recv_exact(conn, n)))
                    if b0 & 0x0F == 0x8:
                        return
                    if b0 & 0x0F == 0xA:
                        self.pongs.append(payload)
                        continue
                    msg = json.loads(payload)
                    self.received.append(msg)
                    reply = self.handler(msg)
                    if reply is None:
                        conn.sendall(self.frame(0x8, b""))
                        return
                    data = json.dumps(reply).encode()
                    # An event, a ping and a reply split in two fragments, as a real browser may send.
                    conn.sendall(self.frame(0x1, json.dumps({"method": "Target.targetCreated"}).encode()))
                    conn.sendall(self.frame(0x9, b"hi"))
                    half = len(data) // 2
                    conn.sendall(self.frame(0x1, data[:half], fin=False) + self.frame(0x0, data[half:]))
            except (EOFError, OSError):
                return


def test_devtools_socket_reads_cookies_and_never_echoes_errors() -> None:
    big = "v" * 70_000  # needs the 64-bit length

    def handler(msg: dict[str, Any]) -> dict[str, Any]:
        if msg["method"] == "Storage.getCookies":
            return {"id": msg["id"], "result": {"cookies": [cdp_cookie("midigi", big)]}}
        return {"id": msg["id"], "error": {"message": "secret-value-in-error"}}

    server = FakeDevTools(handler)
    conn = browser.DevToolsSocket(server.port, server.path, timeout=5)
    try:
        cookies = conn.call("Storage.getCookies")["cookies"]
        assert cookies[0]["value"] == big
        with pytest.raises(browser.WindowClosed) as info:
            conn.call("Target.getTargets")
        assert "secret-value-in-error" not in str(info.value)
    finally:
        conn.close()
    assert [m["method"] for m in server.received] == ["Storage.getCookies", "Target.getTargets"]
    assert b"hi" in server.pongs  # pings are answered


def test_devtools_socket_close_frame_means_window_closed() -> None:
    server = FakeDevTools(lambda msg: None)
    conn = browser.DevToolsSocket(server.port, server.path, timeout=5)
    with pytest.raises(browser.WindowClosed):
        conn.call("Storage.getCookies")
    conn.close()


def test_devtools_socket_only_accepts_the_browser_endpoint() -> None:
    with pytest.raises(browser.WindowClosed):
        browser.DevToolsSocket(1, "/devtools/page/abc")


# -- the real window class, with a fake process -----------------------------------------------------------------


class FakeProcess:
    def __init__(self) -> None:
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.returncode = 0
        return 0

    def terminate(self) -> None:
        self.returncode = 0

    kill = terminate


FORBIDDEN_FLAGS = ("--headless", "--user-agent", "--enable-automation", "--disable-blink-features", "--remote-allow")


def test_window_uses_a_throwaway_profile_and_cleans_it_up(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = [{"type": "page", "url": config.WEB_LOGIN_URL}]

    def handler(msg: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if msg["method"] == "Target.getTargets":
            result = {"targetInfos": pages}
        elif msg["method"] == "Storage.getCookies":
            result = {"cookies": signed_in_cookies(make_jwt())}
        return {"id": msg["id"], "result": result}

    server = FakeDevTools(handler)
    launched: list[list[str]] = []

    def spawn(args: list[str]) -> FakeProcess:
        launched.append(args)
        profile = Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1])
        (profile / "Default").mkdir()
        (profile / "Default" / "Cookies").write_text("synthetic")
        (profile / "DevToolsActivePort").write_text(f"{server.port}\n{server.path}\n")
        return FakeProcess()

    monkeypatch.setattr(browser, "_spawn", spawn)
    with browser.open_window(Path("chrome"), config.WEB_LOGIN_URL) as window:
        profile = window.profile
        assert profile.is_dir() and profile.name.startswith(browser.PROFILE_PREFIX)
        assert window.is_open()
        assert {c["name"] for c in window.cookies()} == {"midigi", "sid", "tracker"}
        pages.clear()  # the person closed the last tab
        assert not window.is_open()
    assert not profile.exists() and window.leftover is None
    assert window.cookies_cleared

    (args,) = launched
    assert args[-1] == config.WEB_LOGIN_URL
    assert "--remote-debugging-port=0" in args
    assert not [a for a in args if a.startswith(FORBIDDEN_FLAGS)]
    # The browser is only asked about targets and cookies, to clear them and then to close: never a page, script
    # or input. The cookies are cleared before the close, while the browser can still do it.
    allowed = {"Target.getTargets", "Storage.getCookies", "Storage.clearCookies", "Browser.close"}
    methods = [m["method"] for m in server.received]
    assert set(methods) <= allowed
    assert methods[-2:] == ["Storage.clearCookies", "Browser.close"]


def test_a_refused_cookie_wipe_is_not_reported_as_done(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(msg: dict[str, Any]) -> dict[str, Any]:
        if msg["method"] == "Storage.clearCookies":
            return {"id": msg["id"], "error": {"code": -32601, "message": "not supported"}}
        return {"id": msg["id"], "result": {}}

    server = FakeDevTools(handler)

    def spawn(args: list[str]) -> FakeProcess:
        profile = Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1])
        (profile / "DevToolsActivePort").write_text(f"{server.port}\n{server.path}\n")
        return FakeProcess()

    monkeypatch.setattr(browser, "_spawn", spawn)
    with browser.open_window(Path("chrome"), config.WEB_LOGIN_URL) as window:
        pass
    assert not window.cookies_cleared
    assert [m["method"] for m in server.received][-1] == "Browser.close"  # the close still happens


def test_a_browser_stopped_by_force_is_not_reported_as_wiped(monkeypatch: pytest.MonkeyPatch) -> None:
    server = FakeDevTools(lambda msg: {"id": msg["id"], "result": {}})

    class Stubborn(FakeProcess):
        waits = 0

        def wait(self, timeout: float | None = None) -> int:
            self.waits += 1
            if self.waits == 1:  # ignores Browser.close, stops once terminated
                raise subprocess.TimeoutExpired("chrome", timeout or 0)
            return super().wait(timeout)

    def spawn(args: list[str]) -> FakeProcess:
        profile = Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1])
        (profile / "DevToolsActivePort").write_text(f"{server.port}\n{server.path}\n")
        return Stubborn()

    monkeypatch.setattr(browser, "_spawn", spawn)
    with browser.open_window(Path("chrome"), config.WEB_LOGIN_URL) as window:
        pass
    assert "Storage.clearCookies" in [m["method"] for m in server.received]
    assert not window.cookies_cleared


def test_a_browser_that_crashes_after_accepting_the_wipe_is_not_reported_as_wiped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(msg: dict[str, Any]) -> dict[str, Any] | None:
        if msg["method"] == "Browser.close":
            return None  # the connection drops before Browser.close can reply
        return {"id": msg["id"], "result": {}}

    server = FakeDevTools(handler)

    class Crashed(FakeProcess):
        def wait(self, timeout: float | None = None) -> int:
            self.returncode = 1
            return self.returncode

        def terminate(self) -> None:
            pytest.fail("the browser already exited")

        kill = terminate

    def spawn(args: list[str]) -> FakeProcess:
        profile = Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1])
        (profile / "DevToolsActivePort").write_text(f"{server.port}\n{server.path}\n")
        return Crashed()

    monkeypatch.setattr(browser, "_spawn", spawn)
    with browser.open_window(Path("chrome"), config.WEB_LOGIN_URL) as window:
        pass
    assert [m["method"] for m in server.received] == ["Storage.clearCookies", "Browser.close"]
    assert not window.cookies_cleared


def test_window_refuses_anything_but_mi_digi() -> None:
    with pytest.raises(Exception, match="Only Mi DIGI"):
        browser.BrowserWindow(Path("chrome"), "https://example.com/login")


def test_window_that_never_starts_cleans_up(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[Path] = []

    def spawn(args: list[str]) -> FakeProcess:
        created.append(Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1]))
        proc = FakeProcess()
        proc.returncode = 1  # exits right away
        return proc

    monkeypatch.setattr(browser, "_spawn", spawn)
    with pytest.raises(browser.BrowserUnavailable, match="could not be followed"):
        browser.BrowserWindow(Path("chrome"), config.WEB_LOGIN_URL)
    assert created and not created[0].exists()


def test_startup_failure_warns_if_the_profile_remains(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    proc = FakeProcess()
    proc.returncode = 1
    monkeypatch.setattr(browser, "_spawn", lambda args: proc)
    monkeypatch.setattr(browser, "_remove_profile", lambda path: False)
    statuses: list[str] = []
    with pytest.raises(browser.BrowserUnavailable):
        login.browser_login(
            lambda s: None, cancel=threading.Event(), executable=Path("chrome"), on_status=statuses.append
        )
    (profile,) = tmp_path.glob(browser.PROFILE_PREFIX + "*")
    assert any(s.startswith("warning:") and str(profile) in s for s in statuses)


def test_stale_profiles_are_swept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import os
    import tempfile

    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    old = tmp_path / (browser.PROFILE_PREFIX + "old")
    new = tmp_path / (browser.PROFILE_PREFIX + "new")
    mine = tmp_path / "unrelated"
    for d in (old, new, mine):
        d.mkdir()
    os.utime(old, (0, 0))
    os.utime(mine, (0, 0))
    browser.sweep_stale_profiles()
    assert not old.exists() and new.exists() and mine.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")
def test_windows_only_uses_edge_with_an_explicit_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        monkeypatch.setenv(var, str(tmp_path / var))
    edge = tmp_path / "PROGRAMFILES(X86)" / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    chrome = tmp_path / "PROGRAMFILES" / "Google" / "Chrome" / "Application" / "chrome.exe"
    edge.parent.mkdir(parents=True)
    edge.write_text("")
    assert browser.find_browser() is None
    chrome.parent.mkdir(parents=True)
    chrome.write_text("")
    assert browser.find_browser() == chrome
    assert "cannot delete" not in browser.cleanup_disclosure(chrome)
    monkeypatch.setenv("DIGI_BROWSER", str(edge))
    assert browser.find_browser() == edge
    assert "live session that you cannot delete" in browser.cleanup_disclosure(edge)


def test_a_rejected_session_is_checked_again_after_a_while_even_if_nothing_changed() -> None:
    window = FakeWindow([signed_in_cookies(make_jwt())])
    calls: list[Any] = []

    def verify(sess: Any) -> str:
        calls.append(sess)
        if len(calls) < 3:
            raise AuthExpired()  # e.g. DIGI still finishing the 2FA on its side
        return "Ana"

    assert run(window, verify, recheck_interval=5).name == "Ana"
    assert len(calls) == 3
    assert window.polls > 2 * len(calls)  # it waited between the checks instead of hammering DIGI


def test_flapping_cookies_do_not_multiply_the_checks() -> None:
    token = make_jwt()
    base = signed_in_cookies(token)
    flapping = [*base, cdp_cookie("_gat", "1")]
    window = FakeWindow([base, flapping] * 30)
    calls: list[Any] = []

    def verify(sess: Any) -> str:
        calls.append(sess)
        raise AuthExpired()

    with pytest.raises(login.LoginTimeout):
        run(window, verify, timeout=50, recheck_interval=1000)
    assert len(calls) == 2  # one per distinct candidate, not one per flip


def test_network_failures_are_reported_as_such() -> None:
    def offline(sess: Any) -> str:
        raise NetworkError("Could not connect to DIGI.")

    with pytest.raises(NetworkError):
        run(FakeWindow([signed_in_cookies(make_jwt())]), offline, max_verifications=3)
    with pytest.raises(NetworkError):
        run(FakeWindow([signed_in_cookies(make_jwt())]), offline, timeout=10)


def test_a_profile_that_could_not_be_deleted_is_reported_whatever_the_outcome() -> None:
    class Sticky(FakeWindow):
        def __exit__(self, *exc: object) -> None:
            self.leftover = Path("tmp") / "digimobil-cli-login-sticky"
            super().__exit__(*exc)

    statuses: list[str] = []
    with pytest.raises(login.LoginCancelled):
        run(Sticky([[]], open_for=1), lambda s: "Ana", on_status=statuses.append)
    assert any(s.startswith("warning:") and "digimobil-cli-login-sticky" in s for s in statuses)

    statuses.clear()
    run(Sticky([signed_in_cookies(make_jwt())]), lambda s: "Ana", on_status=statuses.append)
    assert any(s.startswith("warning:") for s in statuses)


def test_the_leftover_warning_says_when_the_cookies_were_cleared_first() -> None:
    class Sticky(FakeWindow):
        def __exit__(self, *exc: object) -> None:
            self.leftover = Path("tmp") / "digimobil-cli-login-sticky"
            self.cookies_cleared = True
            super().__exit__(*exc)

    statuses: list[str] = []
    run(Sticky([signed_in_cookies(make_jwt())]), lambda s: "Ana", on_status=statuses.append)
    (warning,) = [s for s in statuses if s.startswith("warning:")]
    assert "cookies were cleared" in warning and "digimobil-cli-login-sticky" in warning
