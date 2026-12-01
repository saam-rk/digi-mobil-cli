"""A dedicated, temporary Chromium window for signing in to Mi DIGI (see docs/AUTHENTICATION.md).

What this module does, and nothing else:

- Starts a locally installed Chromium-based browser (Chrome, Edge, Chromium, Brave) with a **new, empty profile** in
  a temporary directory, so it never sees the person's usual profile, cookies or saved passwords.
- Opens the Mi DIGI login page there. The person signs in by hand: the module never touches the page, never runs
  scripts in it, never fills or submits the form and never hides that the browser is being debugged.
- Reads the cookies of that profile through the DevTools protocol at the *browser* level (``Storage.getCookies``)
  and keeps only the ones of ``*.digimobil.es``.
- Tries to clear the profile's cookies before closing the browser and deleting the temporary profile. The cookies
  go first because the deletion can fail (an antivirus that guards browser data may refuse it).

The DevTools endpoint listens on ``127.0.0.1`` on a random port while the window is open. Messages may carry cookie
values, so nothing received from the browser is ever logged or put in an exception message.
"""

from __future__ import annotations

import atexit
import base64
import contextlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import webbrowser
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

from digi_cli import config
from digi_cli.errors import DigiError
from digi_cli.i18n import tr

PROFILE_PREFIX = "digimobil-cli-login-"
STALE_PROFILE_AGE = 2 * 3600  # seconds; a profile this old belongs to a run that crashed

# Only switches about the profile, the first-run UI, the DevTools endpoint and OS credential stores. Nothing that
# changes the user agent or hides automation: DIGI's anti-bot protections see an ordinary browser.
BASE_FLAGS = (
    "--remote-debugging-port=0",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
)
PLATFORM_FLAGS = {
    # Do not unlock the GNOME keyring / KWallet or the macOS Keychain for a throwaway profile.
    "linux": ("--password-store=basic",),
    "darwin": ("--use-mock-keychain",),
}


class BrowserUnavailable(DigiError):
    code = "browser_unavailable"
    exit_code = 1

    def __init__(self, message: str | None = None, *, leftover: Path | None = None, **kw: Any):
        self.leftover = leftover
        kw.setdefault(
            "hint",
            tr(
                "Install Chrome, Chromium or Brave, set DIGI_BROWSER to a supported executable, "
                "or import the session by hand: digi auth login --paste"
            ),
        )
        super().__init__(message or tr("No supported browser was found."), **kw)


class WindowClosed(Exception):
    """The browser (or its DevTools connection) went away."""


# -- finding a browser -----------------------------------------------------------------------------------------


def _windows_candidates() -> list[Path]:
    roots = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    rel = [
        r"Google\Chrome\Application\chrome.exe",
        r"Chromium\Application\chrome.exe",
        r"BraveSoftware\Brave-Browser\Application\brave.exe",
        # Edge on Windows is opt-in via DIGI_BROWSER: its temporary profile may survive cleanup.
    ]
    return [Path(root) / r for r in rel for root in roots if root]


def _mac_candidates() -> list[Path]:
    apps = [
        "Google Chrome.app/Contents/MacOS/Google Chrome",
        "Chromium.app/Contents/MacOS/Chromium",
        "Brave Browser.app/Contents/MacOS/Brave Browser",
        "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    return [base / a for a in apps for base in (Path("/Applications"), Path.home() / "Applications")]


LINUX_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "brave-browser",
    "microsoft-edge",
    "microsoft-edge-stable",
)


def find_browser() -> Path | None:
    """The browser to use: ``DIGI_BROWSER`` if set, otherwise the first Chromium-based one installed."""
    override = os.environ.get("DIGI_BROWSER", "").strip()
    if override:
        found = shutil.which(override) or (override if Path(override).is_file() else None)
        if not found:
            raise BrowserUnavailable(tr("DIGI_BROWSER does not point to an executable: {path}", path=override))
        return Path(found)
    if sys.platform == "win32":
        candidates = _windows_candidates()
    elif sys.platform == "darwin":
        candidates = _mac_candidates()
    else:
        candidates = [Path(p) for p in (shutil.which(n) for n in LINUX_NAMES) if p]
    return next((c for c in candidates if c.is_file()), None)


def has_display() -> bool:
    """Whether a browser window can be shown here.

    False on Linux and the BSDs without a graphical session (a server, a plain SSH login, a text console): neither
    ``DISPLAY`` nor ``WAYLAND_DISPLAY`` is set, so a browser cannot open a window. Windows and macOS always count as
    having one.
    """
    if sys.platform in ("win32", "darwin"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def open_usual_browser(url: str) -> bool:
    """Open ``url`` in the person's usual browser. False when nothing was opened: show the URL instead.

    Without a graphical display Python's ``webbrowser`` falls back to text browsers (lynx, w3m, links) that take over
    the terminal until they quit and cannot run Mi DIGI anyway, so nothing is opened. ``BROWSER`` is still honoured:
    remote editors set it to a helper that opens the URL on the person's own computer.
    """
    if not has_display():
        # webbrowser.open also tries auto-detected text browsers after a BROWSER helper fails.
        for choice in os.environ.get("BROWSER", "").split(os.pathsep):
            if choice.strip():
                with contextlib.suppress(webbrowser.Error, OSError, ValueError):
                    if webbrowser.get(choice).open(url):
                        return True
        return False
    try:
        return bool(webbrowser.open(url))
    except (webbrowser.Error, OSError, ValueError):
        return False


def browser_name(path: Path) -> str:
    stem = path.stem.lower()
    for key, name in (("msedge", "Edge"), ("edge", "Edge"), ("brave", "Brave"), ("chromium", "Chromium")):
        if key in stem:
            return name
    return "Chrome" if "chrome" in stem else path.name


def cleanup_disclosure(executable: Path) -> str:
    if sys.platform == "win32" and browser_name(executable) == "Edge":
        return tr(
            "tries to delete the temporary profile. On Windows, Edge may leave a profile containing your live "
            "session that you cannot delete. Cancel and paste instead to avoid this risk."
        )
    return tr("clears its cookies and tries to delete the temporary profile.")


# -- DevTools protocol over a minimal WebSocket ----------------------------------------------------------------


class Connection(Protocol):
    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]: ...

    def close(self) -> None: ...


class DevToolsSocket:
    """Just enough of RFC 6455 to talk to the browser's DevTools endpoint on loopback.

    Only text frames are sent; replies may be fragmented. Events are ignored (no domain is enabled).
    """

    def __init__(self, port: int, path: str, *, timeout: float = 10.0) -> None:
        if not path.startswith("/devtools/browser/"):
            raise WindowClosed("unexpected DevTools endpoint")
        self._next_id = 0
        self._sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        try:
            self._handshake(port, path)
        except BaseException:
            self._sock.close()
            raise

    def _handshake(self, port: int, path: str) -> None:
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(request.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self._sock.recv(4096)
            if not chunk or len(head) > 65536:
                raise WindowClosed("DevTools handshake failed")
            head += chunk
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            raise WindowClosed("DevTools handshake rejected")
        self._buffer = head.split(b"\r\n\r\n", 1)[1]

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buffer) < n:
            try:
                chunk = self._sock.recv(max(65536, n - len(self._buffer)))
            except OSError as exc:
                raise WindowClosed("DevTools connection lost") from exc
            if not chunk:
                raise WindowClosed("DevTools connection closed")
            self._buffer += chunk
        data, self._buffer = self._buffer[:n], self._buffer[n:]
        return data

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        header = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        try:
            self._sock.sendall(header + mask + masked)
        except OSError as exc:
            raise WindowClosed("DevTools connection lost") from exc

    def _read_message(self) -> bytes:
        parts: list[bytes] = []
        while True:
            b0, b1 = self._recv_exact(2)
            fin, opcode, n = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if b1 & 0x80 else b""
            payload = self._recv_exact(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:
                raise WindowClosed("DevTools connection closed")
            if opcode == 0x9:  # ping
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # pong
                continue
            parts.append(payload)
            if fin:
                return b"".join(parts)

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._next_id += 1
        msg_id = self._next_id
        self._send_frame(0x1, json.dumps({"id": msg_id, "method": method, "params": params or {}}).encode())
        while True:
            try:
                reply = json.loads(self._read_message())
            except ValueError as exc:
                raise WindowClosed("unreadable DevTools message") from exc
            if isinstance(reply, dict) and reply.get("id") == msg_id:
                if "error" in reply:
                    # Never echo the payload: replies to Storage.getCookies carry cookie values.
                    raise WindowClosed(f"DevTools refused {method}")
                result = reply.get("result")
                return result if isinstance(result, dict) else {}

    def close(self) -> None:
        with contextlib.suppress(OSError, WindowClosed):
            self._send_frame(0x8, b"")
        with contextlib.suppress(OSError):
            self._sock.close()


# -- the window ------------------------------------------------------------------------------------------------


def sweep_stale_profiles(now: float | None = None) -> None:
    """Delete temporary profiles left by a run that crashed. They may hold a Mi DIGI session."""
    now = time.time() if now is None else now
    for entry in Path(tempfile.gettempdir()).glob(PROFILE_PREFIX + "*"):
        with contextlib.suppress(OSError):
            if entry.is_dir() and now - entry.stat().st_mtime > STALE_PROFILE_AGE:
                shutil.rmtree(entry, ignore_errors=True)


def _spawn(args: list[str]) -> subprocess.Popen[bytes]:
    # The browser's own output never reaches the terminal or a log.
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _remove_profile(path: Path, attempts: int = 20) -> bool:
    for _ in range(attempts):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return True
        time.sleep(0.25)  # Windows keeps files locked for a moment after the process exits
    return False


class BrowserWindow:
    """A running browser with a throwaway profile, open on ``url``. Use as a context manager."""

    def __init__(self, executable: Path, url: str, *, startup_timeout: float = 20.0) -> None:
        if not config.is_allowed_host(url):
            raise DigiError(tr("Only Mi DIGI (https://*.digimobil.es) can be opened in the sign-in window."))
        sweep_stale_profiles()
        self.profile = Path(tempfile.mkdtemp(prefix=PROFILE_PREFIX))
        self.leftover: Path | None = None
        self.cookies_cleared = False  # reported only after a confirmed wipe and a clean exit
        self._conn: Connection | None = None
        self._seen_page = False
        self._closed = False
        args = [
            str(executable),
            f"--user-data-dir={self.profile}",
            *BASE_FLAGS,
            *PLATFORM_FLAGS.get(sys.platform, ()),
            url,
        ]
        try:
            self.proc = _spawn(args)
        except OSError as exc:
            leftover = None if _remove_profile(self.profile) else self.profile
            raise BrowserUnavailable(
                tr("Could not start {browser}.", browser=browser_name(executable)), leftover=leftover
            ) from exc
        atexit.register(self.close)
        try:
            port, path = self._wait_for_endpoint(startup_timeout)
            self._conn = DevToolsSocket(port, path)
        except BaseException as exc:
            self.close()
            if not isinstance(exc, (WindowClosed, OSError)):
                if self.leftover is not None:
                    print(f"warning: could not delete the temporary browser profile: {self.leftover}", file=sys.stderr)
                raise
            raise BrowserUnavailable(
                tr("{browser} started but its sign-in window could not be followed.", browser=browser_name(executable)),
                leftover=self.leftover,
                hint=tr(
                    "Close any window it left open and try again, or import the session by hand: "
                    "digi auth login --paste"
                ),
            ) from exc

    def _wait_for_endpoint(self, timeout: float) -> tuple[int, str]:
        marker = self.profile / "DevToolsActivePort"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise WindowClosed("the browser exited during start-up")
            with contextlib.suppress(OSError, ValueError):
                lines = marker.read_text(encoding="utf-8").splitlines()
                if len(lines) >= 2:
                    return int(lines[0]), lines[1].strip()
            time.sleep(0.1)
        raise WindowClosed("no DevTools endpoint")

    def __enter__(self) -> BrowserWindow:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._conn is None or self.proc.poll() is not None:
            raise WindowClosed("the browser is gone")
        return self._conn.call(method, params)

    def is_open(self) -> bool:
        """False once the process exits or every tab has been closed (macOS keeps the app running)."""
        try:
            targets = self._call("Target.getTargets").get("targetInfos") or []
        except WindowClosed:
            return False
        has_page = any(isinstance(t, dict) and t.get("type") == "page" for t in targets)
        self._seen_page = self._seen_page or has_page
        return has_page or not self._seen_page

    def cookies(self) -> list[dict[str, Any]]:
        """Every cookie of the throwaway profile. Callers must keep only those of DIGI."""
        cookies = self._call("Storage.getCookies").get("cookies") or []
        return [c for c in cookies if isinstance(c, dict)]

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with contextlib.suppress(Exception):
            atexit.unregister(self.close)
        if self._conn is not None:
            # Clear cookies before closing in case the profile cannot be deleted afterwards.
            # Only possible while the browser runs; a refused call raises WindowClosed and leaves the flag unset.
            with contextlib.suppress(WindowClosed, OSError):
                self._conn.call("Storage.clearCookies")
                self.cookies_cleared = True
            with contextlib.suppress(WindowClosed, OSError):
                self._conn.call("Browser.close")
            self._conn.close()
        for stop in (None, self.proc.terminate, self.proc.kill):
            if stop is not None:
                # A browser stopped by force may not have written the cleared cookies to disk: do not claim it.
                self.cookies_cleared = False
                with contextlib.suppress(OSError):
                    stop()
            try:
                if self.proc.wait(timeout=5) != 0:
                    # Even without terminate/kill, a crash may prevent the wipe from reaching disk.
                    self.cookies_cleared = False
                break
            except subprocess.TimeoutExpired:
                continue
        if not _remove_profile(self.profile):
            self.leftover = self.profile


@contextlib.contextmanager
def open_window(executable: Path, url: str) -> Iterator[BrowserWindow]:
    window = BrowserWindow(executable, url)
    try:
        yield window
    finally:
        window.close()
