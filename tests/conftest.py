"""Test infrastructure: fake API with synthetic fixtures and an isolated session."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest

from digi_cli import browser, i18n, output
from digi_cli.commands import common

FIXTURES = Path(__file__).parent / "fixtures"
UUID = "11111111-2222-3333-4444-555555555555"

# Read before any test changes them: the live tests (tests/test_live.py) need the person's real session settings.
LIVE_ENV_VARS = ("DIGI_CONFIG_DIR", "DIGI_TOKEN", "DIGI_UUID", "DIGI_COOKIE", "DIGI_API_BASE")
REAL_ENV = {var: os.environ.get(var) for var in LIVE_ENV_VARS}
REAL_MIN_INTERVAL = common.MIN_INTERVAL


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """``live`` tests call the real Mi DIGI API: only with ``DIGI_LIVE=1`` and never in CI."""
    if os.environ.get("DIGI_LIVE") == "1" and not os.environ.get("CI"):
        return
    reason = "calls the real Mi DIGI API: set DIGI_LIVE=1 to run it (never in CI)"
    for item in items:
        if "live" in item.keywords:
            item.add_marker(pytest.mark.skip(reason=reason))


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_jwt(exp_in: float = 86400 * 20, **claims: Any) -> str:
    def b64(d: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    payload = {"sub": "test", "exp": int(time.time() + exp_in), **claims}
    return f"{b64({'alg': 'HS256', 'typ': 'JWT'})}.{b64(payload)}.c2lnbmF0dXJh"


def midigi_cookie(token: str, uuid: str = UUID) -> str:
    return quote(json.dumps({"uuid": uuid, "token": token, "userType": "client"}), safe="")


ROUTES: dict[str, str] = {
    "/v2/getUserInfo": "user_info.json",
    "/v2/getUserContracts": "contracts.json",
    "/v2/postpaid-mobiles/9001": "postpaid_mobile.json",
    "/v2/postpaid-mobiles/9002": "unlimited_mobile.json",
    "/v2/prepaid-mobiles/9101": "prepaid_mobile.json",
    "/v2/contract/500001/invoices": "invoices.json",
    "/v2/getLastInvoice": "last_invoice.json",
    "/v2/contracts/500001/estimated-invoice": "estimated_invoice.json",
    "/v2/getPackageServicesStatus": "services.json",
    "/v2/mobiles/600000001/commercial-calls-block": "commercial_block.json",
    "/v2/getCallsTo118NumberStatus": "calls118.json",
    "/v2/getPukNumberByMsisdn": "puk.json",
    "/v2/fibers/9003": "fiber.json",
    "/v2/fibers/9003/router": "router.json",
    "/v2/user-notifications": "notifications.json",
    "/v2/getLastRecharge": "last_recharge.json",
    "/v2/getTopupHistory": "topup_history.json",
}


class FakeDigi:
    """httpx.MockTransport router. ``overrides`` lets you force responses per route."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.overrides: dict[str, Callable[[httpx.Request], httpx.Response]] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path in self.overrides:
            return self.overrides[path](request)
        if not request.headers.get("authorization", "").startswith("Bearer "):
            return httpx.Response(401, json={"_error": {"message": 401}})
        if path.endswith("/pdf") or path.endswith("/detail"):
            return httpx.Response(200, content=b"%PDF-1.4 fake", headers={"content-type": "application/pdf"})
        name = ROUTES.get(path)
        if name is None:
            return httpx.Response(404, json={"_error": {"message": "1000"}})
        return httpx.Response(200, json=load(name))

    def paths(self) -> list[str]:
        return [r.url.path for r in self.calls]


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Window tests must never sweep real temporary browser profiles on this computer.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("DIGI_CONFIG_DIR", str(tmp_path / "cfg"))
    for var in ("DIGI_TOKEN", "DIGI_UUID", "DIGI_COOKIE", "DIGI_API_BASE", "DIGI_OUTPUT", "NO_COLOR", "DIGI_LANG"):
        monkeypatch.delenv(var, raising=False)
    # Keep the default independent of the computer's locale. Each test can override it.
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    monkeypatch.setattr(i18n, "_current", None)
    monkeypatch.setattr(common, "MIN_INTERVAL", 0.0)
    monkeypatch.delenv("DIGI_BROWSER", raising=False)
    # Same result on a desktop and on a headless CI runner: tests that need "no display" remove it themselves.
    monkeypatch.setenv("DISPLAY", ":0")
    for var in ("WAYLAND_DISPLAY", "BROWSER"):
        monkeypatch.delenv(var, raising=False)

    def no_real_browser(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("a test tried to start a real browser")

    # Offline guarantee: no test may open the person's browser or start a real one.
    monkeypatch.setattr(browser, "_spawn", no_real_browser)
    monkeypatch.setattr(webbrowser, "open", no_real_browser)
    output.configure()
    return tmp_path


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeDigi:
    api = FakeDigi()
    monkeypatch.setattr(common, "TRANSPORT_FACTORY", lambda: httpx.MockTransport(api))
    return api


@pytest.fixture
def logged_in(monkeypatch: pytest.MonkeyPatch) -> str:
    token = make_jwt()
    monkeypatch.setenv("DIGI_TOKEN", token)
    monkeypatch.setenv("DIGI_UUID", UUID)
    return token


# -- browser sign-in ------------------------------------------------------------------------------------------


def cdp_cookie(name: str, value: str, domain: str = ".digimobil.es", **extra: Any) -> dict[str, Any]:
    """A cookie as the DevTools protocol reports it (``Storage.getCookies``)."""
    return {"name": name, "value": value, "domain": domain, "path": "/", "httpOnly": False, **extra}


def signed_in_cookies(token: str, uuid: str = UUID) -> list[dict[str, Any]]:
    return [
        cdp_cookie("midigi", midigi_cookie(token, uuid)),
        cdp_cookie("sid", "s3ss10n", domain="midigi-backend-es.digimobil.es", httpOnly=True),
        cdp_cookie("tracker", "elsewhere", domain=".example.com"),
    ]


class FakeWindow:
    """Stands in for the throwaway browser window: one cookie list per poll (the last one repeats)."""

    def __init__(self, frames: list[list[dict[str, Any]]] | None = None, *, open_for: int | None = None) -> None:
        self.frames = frames or [[]]
        self.open_for = open_for
        self.polls = 0
        self.leftover: Path | None = None
        self.cookies_cleared = False
        self.opened = threading.Event()
        self.closed = threading.Event()
        self.url: str | None = None

    def factory(self, executable: Path, url: str) -> FakeWindow:
        self.url = url
        return self

    def __enter__(self) -> FakeWindow:
        self.opened.set()
        return self

    def __exit__(self, *exc: object) -> None:
        self.closed.set()

    def is_open(self) -> bool:
        return self.open_for is None or self.polls < self.open_for

    def cookies(self) -> list[dict[str, Any]]:
        frame = self.frames[min(self.polls, len(self.frames) - 1)]
        self.polls += 1
        return frame
