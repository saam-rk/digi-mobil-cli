"""Expired sessions in read-only CLI commands, using an isolated terminal and a fake browser."""

from __future__ import annotations

import getpass
import json
import sys
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from conftest import UUID, FakeWindow, load, make_jwt, midigi_cookie, signed_in_cookies
from digi_cli import browser, session
from digi_cli.cli import app


class Terminal(CliRunner):
    redirected: str | None = None

    @contextmanager
    def isolation(self, *args, **kwargs):
        with super().isolation(*args, **kwargs) as streams:
            for name in ("stdin", "stdout", "stderr"):
                if name != self.redirected:
                    getattr(sys, name).isatty = lambda: True
            yield streams


@pytest.fixture
def expired(monkeypatch: pytest.MonkeyPatch) -> FakeWindow:
    session.save(session.Session(uuid=UUID, token=make_jwt(exp_in=-60)))
    window = FakeWindow([signed_in_cookies(make_jwt())])
    monkeypatch.setattr(browser, "find_browser", lambda: Path("chrome"))
    monkeypatch.setattr(browser, "open_window", window.factory)
    return window


def test_expired_session_signs_in_then_runs_the_original_query(fake, expired) -> None:
    result = Terminal().invoke(app, ["--plain", "usage", "Tarjeta viajes"], input="s\ns\n", env={"DIGI_LANG": "es"})
    assert result.exit_code == 0, result.stderr
    assert "¿Quieres iniciar sesión de nuevo? [S/n]" in result.stderr
    assert "¿Abrir la ventana de inicio de sesión? [s/N]" in result.stderr
    assert expired.closed.is_set()
    assert fake.paths() == ["/v2/getUserInfo", "/v2/getUserContracts", "/v2/prepaid-mobiles/9101"]
    assert "4,35 €" in result.stdout and "Sesión importada" not in result.stdout
    assert not session.load().is_expired


def test_rejection_mid_query_restarts_with_fresh_credentials_and_manual_consent(fake, expired, monkeypatch) -> None:
    session.save(session.Session(uuid=UUID, token="old"))
    token = make_jwt()
    monkeypatch.setattr(getpass, "getpass", lambda prompt: midigi_cookie(token))

    def details(request):
        if request.headers["authorization"] == "Bearer old":
            return httpx.Response(401)
        assert request.headers["authorization"] == f"Bearer {token}"
        return httpx.Response(200, json=load("prepaid_mobile.json"))

    fake.overrides["/v2/prepaid-mobiles/9101"] = details
    # Enter accepts the offer to sign in again but never consents to opening a browser.
    result = Terminal().invoke(app, ["--plain", "usage", "5"], input="\n\n")
    assert result.exit_code == 0, result.stderr
    assert not expired.opened.is_set() and session.load().token == token
    assert result.stdout.count("€4.35") == 1 and "Session imported" not in result.stdout
    assert token not in result.output
    query = ["/v2/getUserContracts", "/v2/prepaid-mobiles/9101"]
    assert fake.paths() == [*query, "/v2/getUserInfo", *query]


def test_retry_never_loops(fake, expired) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda _: httpx.Response(401)
    result = Terminal().invoke(app, ["--plain", "lines"], input="y\ny\n")
    assert result.exit_code == 3 and not result.stdout
    assert result.stderr.count("Sign in again?") == 1
    assert fake.paths() == ["/v2/getUserInfo", "/v2/getUserContracts"]


def test_decline_and_failed_verification_preserve_the_old_session(fake, expired) -> None:
    result = Terminal().invoke(app, ["--plain", "lines"], input="n\n")
    assert result.exit_code == 3 and not result.stdout
    assert not expired.opened.is_set() and not fake.calls
    fake.overrides["/v2/getUserInfo"] = lambda _: httpx.Response(429)
    result = Terminal().invoke(app, ["--plain", "lines"], input="yes\ny\n")
    assert result.exit_code == 8 and not result.stdout
    assert session.load(required=False).is_expired and fake.paths() == ["/v2/getUserInfo"]


@pytest.mark.parametrize(
    ("args", "redirected"),
    [
        (["--json", "lines"], None),
        (["lines"], "stdout"),
        (["--pretty", "lines"], "stdout"),
        (["lines"], "stdin"),
        (["lines"], "stderr"),
        (["invoices", "list", "--format", " CSV "], None),
        (["invoices", "download"], None),
        (["auth", "refresh"], None),
        (["raw", "getUserContracts"], None),
    ],
)
def test_no_recovery_for_pipes_machine_output_or_side_effects(fake, expired, args, redirected) -> None:
    runner = Terminal()
    runner.redirected = redirected
    result = runner.invoke(app, ["--plain", *args], input="y\ny\n")
    assert result.exit_code == 3 and not result.stdout
    assert "Sign in again?" not in result.stderr and not expired.opened.is_set() and not fake.calls
    if "--json" in args or (redirected == "stdout" and "--pretty" not in args):
        assert json.loads(result.stderr)["error"]["code"] == "auth_expired"


def test_environment_credentials_are_never_replaced_by_a_file_session(fake, expired) -> None:
    env = {"DIGI_TOKEN": make_jwt(exp_in=-60), "DIGI_UUID": UUID}
    result = Terminal().invoke(app, ["--plain", "lines"], input="y\ny\n", env=env)
    assert result.exit_code == 3 and "Sign in again?" not in result.stderr
    assert not expired.opened.is_set() and not fake.calls
