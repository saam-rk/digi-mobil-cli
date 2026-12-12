"""The offline tour uses the regular UI and a completely separate, synthetic account."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from textual.widgets import Select, Static
from typer.testing import CliRunner

from digi_cli import cli, config, i18n, session
from digi_cli.commands import common
from digi_cli.errors import UsageError
from digi_cli.tui import sections
from digi_cli.tui.app import DigiApp
from digi_cli.tui.demo import POSTPAID, PREPAID, DemoService


def test_demo_requires_a_terminal_and_launches_the_demo_service(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    result = runner.invoke(cli.app, ["demo"])
    assert result.exit_code == 2
    assert json.loads(result.stderr)["error"]["code"] == "usage"

    opened = []

    def run(app: DigiApp) -> None:
        opened.append(app.service)
        i18n.set_language("es")

    monkeypatch.setattr(cli, "_is_interactive", lambda: True)
    monkeypatch.setattr(DigiApp, "run", run)
    result = runner.invoke(cli.app, ["demo"])
    assert result.exit_code == 0, result.exception
    assert len(opened) == 1 and isinstance(opened[0], DemoService)
    assert i18n.language() == "en"


def test_demo_keeps_valid_dates_and_filters_topups(tmp_path: Path) -> None:
    service = DemoService()
    prepaid, postpaid = service.mobile_lines()
    assert service.usage(prepaid).days_left == 12
    assert service.usage(prepaid).balance_eur == 8.35
    assert service.usage(postpaid).extra_charges_eur["sms"] == 0.15
    assert len(service.recharges(prepaid, 30)) == 1
    assert len(service.recharges(prepaid, 90)) == 3
    assert not service.recharges(postpaid, 90)
    invoice = service.invoices(service.postpaid_contracts()[0])[0]
    with pytest.raises(UsageError):
        service.download_invoice(invoice, tmp_path / "pdfs")
    assert not (tmp_path / "pdfs").exists()
    with pytest.raises(UsageError):
        service.verify(session.Session(uuid="demo"))


def test_demo_all_sections_are_isolated_even_with_a_saved_session(
    monkeypatch: pytest.MonkeyPatch, logged_in: str
) -> None:
    monkeypatch.setenv("DIGI_API_BASE", "https://example.com")
    accessed: list[str] = []

    def deny(obj: Any, name: str) -> None:
        def unexpected(*args: Any, **kwargs: Any) -> None:
            accessed.append(name)
            raise AssertionError(name)

        monkeypatch.setattr(obj, name, unexpected)

    for name in ("load", "save", "delete", "save_renewal"):
        deny(session, name)
    for name in ("get_setting", "load_settings", "save_settings", "keep_alive_minutes", "api_base"):
        deny(config, name)
    deny(common, "TRANSPORT_FACTORY")
    deny(httpx.HTTPTransport, "handle_request")
    deny(sections, "downloads_dir")
    deny(sections, "open_path")

    async def tour() -> None:
        app = DigiApp(service=DemoService())
        async with app.run_test(size=(80, 24)) as pilot:
            app.keep_alive_tick()
            app.action_login()
            app.action_logout()
            assert app.screen is app.default_screen
            commands = {cmd.title for cmd in app.get_system_commands(app.screen)}
            assert "Sign in again" not in commands and "Sign out" not in commands
            for index, cls in enumerate(sections.SECTIONS, 1):
                await pilot.press(sections.nav_key(index))
                await pilot.pause()
                await app.workers.wait_for_complete()
                section = app.sections[app.current]
                assert app.current == cls.KEY and section.data is not None, cls.KEY
                assert "DEMO" in str(section.query_one(".section-title", Static).content)
                if cls.KEY == "invoices":
                    assert not section.check_action("download", ())
                    await pilot.press("d", "o")
                if cls.KEY == "line":
                    await pilot.press("p")
                    await app.workers.wait_for_complete()
                    assert section.reveal
                if cls.KEY == "account":
                    assert section.data["session"] is None
                    assert not section.query("#logout, #relogin")

            app.query_one("#setting-line", Select).value = POSTPAID
            await pilot.pause()
            assert app.service.default_line().msisdn == POSTPAID
            await app.change_language("es")
            await pilot.press("2", "r")
            await app.workers.wait_for_complete()
            assert "Consumo" in str(app.sections["usage"].query_one(".section-title", Static).content)

    asyncio.run(tour())
    assert DemoService().default_line().msisdn == PREPAID
    assert not accessed
    assert not config.config_dir(create=False).exists()
