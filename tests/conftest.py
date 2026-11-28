"""Test infrastructure: fake API with synthetic fixtures and an isolated session."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest

from digi_cli import output
from digi_cli.commands import common

FIXTURES = Path(__file__).parent / "fixtures"
UUID = "11111111-2222-3333-4444-555555555555"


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
    monkeypatch.setenv("DIGI_CONFIG_DIR", str(tmp_path / "cfg"))
    for var in ("DIGI_TOKEN", "DIGI_UUID", "DIGI_COOKIE", "DIGI_API_BASE", "DIGI_OUTPUT", "NO_COLOR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(common, "MIN_INTERVAL", 0.0)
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
