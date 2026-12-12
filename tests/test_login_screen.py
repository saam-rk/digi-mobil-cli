"""First sign-in, driven through the keyboard and mouse without a real browser."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from pathlib import Path

from textual.pilot import Pilot
from textual.widgets import Button, Input, Static

from digi_cli import browser, config
from digi_cli.tui.app import DigiApp
from digi_cli.tui.screens import ConfirmScreen, LoginScreen


async def until(pilot: Pilot[None], condition: Callable[[], bool], timeout: float = 5.0) -> bool:
    """A pressed button and a deferred focus() each need more message-loop turns on a busy machine."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            return False
        await pilot.pause(0.01)
    return True


def test_enter_requests_consent_and_another_enter_declines(fake, monkeypatch) -> None:
    monkeypatch.setenv("LC_ALL", "es_ES.UTF-8")
    monkeypatch.setattr(browser, "find_browser", lambda: Path("chrome"))

    async def scenario() -> None:
        app = DigiApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, LoginScreen)
            primary = screen.query_one("#browser-login", Button)
            assert await until(pilot, lambda: app.focused is primary)
            assert "Iniciar sesión" in str(primary.label)
            assert not screen.query_one("#manual-form").display
            assert not screen.query_one("#open-browser").is_on_screen
            assert screen.query_one("#login-privacy").is_on_screen
            await pilot.press("enter")
            assert await until(
                pilot, lambda: isinstance(app.screen, ConfirmScreen) and app.focused is app.screen.query_one("#no")
            )
            await pilot.press("enter")
            assert await until(pilot, lambda: app.screen is screen and app.focused is primary)
            assert not screen.query_one("#manual-form").display

    asyncio.run(scenario())
    assert fake.calls == [] and not config.session_path().exists()


def test_manual_form_hides_the_paste_and_clears_it_on_back(fake) -> None:
    async def scenario() -> None:
        app = DigiApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            screen = app.screen
            await pilot.click("#manual-login")
            field = screen.query_one("#cookie-input", Input)
            assert await until(pilot, lambda: app.focused is field)
            assert field.password
            assert screen.query_one("#login-guide").is_on_screen
            assert "GET" in str(screen.query_one("#login-guide", Static).content)
            assert not screen.query_one("#browser-login").is_on_screen
            field.value = "private"
            await pilot.press("ctrl+l")
            await pilot.pause()
            field = screen.query_one("#cookie-input", Input)
            assert app.focused is field and field.password and field.value == "private"
            await pilot.press("escape")
            assert await until(pilot, lambda: app.focused is screen.query_one("#browser-login"))
            assert not screen.query_one("#manual-form").display and field.value == ""

    asyncio.run(scenario())
    assert fake.calls == [] and not config.session_path().exists()


def test_unavailable_browser_opens_manual_form_and_explains_why(fake, monkeypatch) -> None:
    monkeypatch.setattr(browser, "find_browser", lambda: None)

    async def scenario() -> None:
        app = DigiApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await pilot.press("enter")
            assert isinstance(app.screen, LoginScreen)
            assert await until(pilot, lambda: app.focused is app.screen.query_one("#cookie-input"))
            status = app.screen.query_one("#login-status", Static)
            assert "No browser selected" in str(status.content)
            assert app.screen.region.contains_region(status.region)

    asyncio.run(scenario())
    assert fake.calls == []
