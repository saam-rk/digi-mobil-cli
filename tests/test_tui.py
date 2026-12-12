"""Interactive app (Textual) driven headless against the simulated API. Never touches the network."""

from __future__ import annotations

import asyncio
import io
import json
import threading
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from rich.console import Console
from textual.pilot import Pilot
from textual.widgets import Button, DataTable, Input, Static
from typer.testing import CliRunner

from conftest import load, make_jwt, midigi_cookie
from digi_cli import config, session
from digi_cli.cli import app as cli_app
from digi_cli.theme import THEME
from digi_cli.tui import sections
from digi_cli.tui.app import DigiApp
from digi_cli.tui.screens import ConfirmScreen, LoginScreen
from digi_cli.tui.service import DigiService

Scenario = Callable[[DigiApp, Pilot[None]], Awaitable[None]]


def plain(renderable: Any) -> str:
    """Rich renderable → plain text, to assert on what the user sees."""
    con = Console(width=140, theme=THEME, file=io.StringIO(), color_system=None, record=True)
    con.print(renderable)
    return con.export_text()


def body(app: DigiApp, key: str) -> str:
    return plain(app.sections[key].body.content)


def title(app: DigiApp, key: str) -> str:
    return plain(app.sections[key].query_one(".section-title", Static).content)


async def settle(app: DigiApp, pilot: Pilot[None]) -> None:
    for _ in range(3):
        await pilot.pause()
        await app.workers.wait_for_complete()
    await pilot.pause()


async def press(app: DigiApp, pilot: Pilot[None], *keys: str) -> None:
    for k in keys:
        await pilot.press(k)
        await settle(app, pilot)


def run_app(scenario: Scenario, size: tuple[int, int] = (120, 36), settle_first: bool = True) -> DigiApp:
    app = DigiApp()

    async def main() -> None:
        async with app.run_test(size=size) as pilot:
            if settle_first:
                await settle(app, pilot)
            await scenario(app, pilot)
            await settle(app, pilot)

    asyncio.run(main())
    return app


def test_without_session_the_login_screen_opens_and_nothing_is_requested(fake) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert isinstance(app.screen, LoginScreen)
        # The section keys do nothing under the login screen.
        await press(app, pilot, "escape", "3")
        assert isinstance(app.screen, LoginScreen)

    run_app(scenario)
    assert fake.calls == []


def test_home_shows_usage_other_products_and_billing(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert "Hello, Ana" in title(app, "home")
        text = body(app, "home")
        assert "94.4 GB" in text and "Unlimited data" in text and "Tarjeta viajes" in text
        assert "Fibra 1 Gb" in text and "Billing" in text and "€38.50" in text
        assert "€36.75" in text and "€0.15" in text and "1 invoice pending payment" in text
        assert "€4.35" in text and "top-ups" in text and "invoices" in text

    run_app(scenario)


def test_sections_load_lazily_and_are_cached_until_refresh(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        # Home checks the full history for older unpaid invoices, then Invoices reuses it.
        assert fake.paths().count("/v2/contract/500001/invoices") == 1
        assert "/v2/getLastInvoice" not in fake.paths()
        assert "/v2/getTopupHistory" not in fake.paths()
        await press(app, pilot, "3")
        assert fake.paths().count("/v2/contract/500001/invoices") == 1
        assert app.sections["invoices"].query_one(DataTable).row_count == 6
        assert "Next invoice" in body(app, "invoices") and "€36.75" in body(app, "invoices")

        # Coming back does not ask DIGI again…
        await press(app, pilot, "1", "3")
        assert fake.paths().count("/v2/contract/500001/invoices") == 1
        assert fake.paths().count("/v2/getUserContracts") == 1
        # …until the user refreshes.
        await press(app, pilot, "r")
        assert fake.paths().count("/v2/contract/500001/invoices") == 2

    run_app(scenario)


def test_default_line_comes_first_even_beyond_the_home_limit(fake, logged_in, monkeypatch) -> None:
    monkeypatch.setattr("digi_cli.tui.service.HOME_MAX_LINES", 1)
    config.save_settings({"default_line": "Tarjeta viajes"})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert fake.paths()[:2] == ["/v2/getUserContracts", "/v2/prepaid-mobiles/9101"]
        assert "€4.35" in body(app, "home") and "94.4 GB" not in body(app, "home")
        await press(app, pilot, "2")
        text = body(app, "usage")
        assert text.index("€4.35") < text.index("94.4 GB")
        assert fake.paths().count("/v2/prepaid-mobiles/9101") == 1

    run_app(scenario)


def test_refresh_reuses_unrelated_data_and_displays_fetch_times(fake, logged_in, monkeypatch) -> None:
    clock = datetime(2026, 12, 12, 9, 15)
    monkeypatch.setattr("digi_cli.tui.service._now", lambda: clock)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        nonlocal clock
        assert "updated 09:15" in title(app, "home")
        await press(app, pilot, "4", "8")
        clock = clock.replace(hour=10, minute=30)
        calls = len(fake.calls)
        await press(app, pilot, "2", "3", "9", "2")
        assert len(fake.calls) == calls
        for key in ("usage", "invoices", "account"):
            assert "updated 09:15" in title(app, key)
        changed = load("prepaid_mobile.json")
        changed["data"]["subscriber"]["balance"] = 7
        fake.overrides["/v2/prepaid-mobiles/9101"] = lambda _: httpx.Response(200, json=changed)
        await press(app, pilot, "r")
        assert fake.paths()[calls:] == [
            "/v2/postpaid-mobiles/9001",
            "/v2/postpaid-mobiles/9002",
            "/v2/prepaid-mobiles/9101",
        ]
        assert "updated 10:30" in title(app, "usage") and "€7.00" in body(app, "usage")
        await press(app, pilot, "1", "3", "4", "8")
        assert "€7.00" in body(app, "home") and "09:15–10:30" in title(app, "home")
        assert "updated 09:15" in title(app, "notifications")
        assert len(fake.calls) == calls + 3
        await press(app, pilot, "r", "1")
        assert fake.paths()[calls + 3 :] == ["/v2/user-notifications"]

    run_app(scenario)


def test_partial_home_recovers_when_another_section_gets_the_missing_data(fake, logged_in) -> None:
    fake.overrides["/v2/getUserInfo"] = lambda _: httpx.Response(404)
    fake.overrides["/v2/prepaid-mobiles/9101"] = lambda _: httpx.Response(404)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert "Account:" in body(app, "home") and "€4.35" not in body(app, "home")
        fake.overrides.clear()
        await press(app, pilot, "9", "2")
        count = len(fake.calls)
        await press(app, pilot, "1")
        assert len(fake.calls) == count
        assert "Hello, Ana" in title(app, "home") and "€4.35" in body(app, "home")
        assert "Account:" not in body(app, "home")

    run_app(scenario)


def test_home_checks_older_unpaid_bills_and_tolerates_missing_estimates(fake, logged_in) -> None:
    history = load("invoices.json")
    items = history["data"]["invoices"]
    items[0]["status"] = "paid"
    items[1]["status"] = "partiallyPayed"
    items[2]["status"] = "unpaid"
    fake.overrides["/v2/contract/500001/invoices"] = lambda _: httpx.Response(200, json=history)
    fake.overrides["/v2/contracts/500001/estimated-invoice"] = lambda _: httpx.Response(404)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        text = body(app, "home")
        assert "2 invoices pending payment" in text and "Next invoice" not in text
        assert "€38.50" in text and "Paid" in text

    run_app(scenario)

    result = CliRunner().invoke(cli_app, ["--pretty", "--plain", "home"])
    assert result.exit_code == 0 and "2 invoices pending payment" in result.stdout
    assert "€4.35" in result.stdout and "Outside plan" in result.stdout


def test_every_section_renders(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        expected = {
            "2": ("usage", "62.5 GB"),
            "4": ("topups", "€35.00"),
            "6": ("line", "Voicemail"),
            "7": ("fiber", "ZTE F6640"),
            "8": ("notifications", "Tu factura de noviembre"),
            "9": ("account", "Ana García López"),
        }
        for key, (section, needle) in expected.items():
            await press(app, pilot, key)
            assert app.current == section
            assert needle in body(app, section), section
        await press(app, pilot, "5")
        assert app.sections["lines"].query_one(DataTable).row_count == 5

    run_app(scenario)


def test_command_palette_can_navigate_to_a_section(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("ctrl+p")
        await pilot.pause()
        app.screen.query_one(Input).value = "Go to Notifications"
        await settle(app, pilot)
        await pilot.press("down", "enter")
        await settle(app, pilot)
        assert app.current == "notifications"

    run_app(scenario)


def test_small_terminal_renders_without_errors(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "2")
        assert "31.4 GB" in body(app, "usage")
        await press(app, pilot, "3")
        assert "€38.50" in body(app, "invoices")

    run_app(scenario, size=(80, 24))


def test_narrow_usage_keeps_all_details_with_the_menu_open_or_closed(fake, logged_in) -> None:
    config.save_settings({"language": "es"})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        sidebar = app.query_one("#sidebar")
        assert not sidebar.display
        scroll = app.sections["home"].query_one(".section-scroll")
        assert app.focused is scroll
        await press(app, pilot, "down")
        assert scroll.scroll_y > 0
        await press(app, pilot, "escape")
        assert sidebar.display and app.focused is app.query_one("#nav")
        await press(app, pilot, "2")
        assert not sidebar.display
        for expected in (True, False):
            await press(app, pilot, "m")
            assert sidebar.display is expected
            section = app.sections["usage"]
            # Render with the actual available width, not the test helper's wide console.
            console = Console(width=section.body.size.width, file=io.StringIO(), theme=THEME, record=True)
            console.print(section.body.content)
            text = console.export_text()
            for value in ("31,4 GB", "Periodo", "Saldo", "4,35 €", "Fuera de tarifa", "0,15 €"):
                assert value in text
        await pilot.resize_terminal(125, 36)
        await settle(app, pilot)
        assert "4,35 €" in body(app, "usage")
        assert fake.paths().count("/v2/getUserContracts") == 1

    run_app(scenario, size=(80, 24))


def test_resize_hides_a_focused_menu_without_losing_keyboard_navigation(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert app.focused is app.query_one("#nav")
        await pilot.resize_terminal(80, 24)
        await settle(app, pilot)
        assert app.focused is app.sections["home"].query_one(".section-scroll")
        await press(app, pilot, "escape")
        assert app.focused is app.query_one("#nav")

    run_app(scenario)


def test_topups_start_on_the_prepaid_line(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "4")
        assert "600 000 003" in title(app, "topups")

    run_app(scenario)
    req = next(r for r in fake.calls if r.url.path == "/v2/getTopupHistory")
    assert req.url.params["phoneNumber"] == "600000003"


@pytest.mark.parametrize("separate_packages", [False, True])
def test_prepaid_only_account_never_asks_for_invoices(fake, logged_in, separate_packages) -> None:
    contracts = load("contracts.json")
    contracts["data"]["getUserContracts"] = [c for c in contracts["data"]["getUserContracts"] if c["id"] == "500002"]
    if separate_packages:
        packages = contracts["data"]["getUserContracts"][0].pop("packages")
        fake.overrides["/v2/getUserPackagesByContract"] = lambda _: httpx.Response(200, json={"data": packages})
    fake.overrides["/v2/getUserContracts"] = lambda req: httpx.Response(200, json=contracts)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        home = body(app, "home")
        assert "Balance" in home and "€4.35" in home and "Bundle ends" in home
        assert "top-ups" in home and "invoices" not in home.lower()
        await press(app, pilot, "3")
        assert "Prepaid contracts have no invoices" in body(app, "invoices")

    run_app(scenario)
    assert not any("invoice" in p.lower() for p in fake.paths())


def test_puk_is_masked_and_only_requested_on_demand(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "6")
        assert "12345678" not in body(app, "line")
        assert "/v2/getPukNumberByMsisdn" not in fake.paths()
        await press(app, pilot, "p")
        assert "12345678" in body(app, "line")
        await press(app, pilot, "p")
        assert "12345678" not in body(app, "line")
        # Leaving the section hides it again.
        await press(app, pilot, "p", "1", "6")
        assert "12345678" not in body(app, "line")

    run_app(scenario)
    assert fake.paths().count("/v2/getPukNumberByMsisdn") == 1


def test_holding_refresh_while_loading_does_not_pile_up_requests(fake, logged_in) -> None:
    gate = threading.Event()
    started = threading.Event()

    def slow(request: httpx.Request) -> httpx.Response:
        started.set()
        gate.wait(5)  # DIGI "answers" only once every key below has been pressed
        return httpx.Response(200, json=load("user_info.json"))

    fake.overrides["/v2/getUserInfo"] = slow

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.pause()
        assert await asyncio.to_thread(started.wait, 5)
        assert app.sections["home"].fetching
        assert not app.sections["home"].loading
        assert "94.4 GB" in body(app, "home") and "Unlimited data" not in body(app, "home")
        for _ in range(6):
            await pilot.press("r")  # these land while Home is still loading
        assert app.sections["home"].fetching
        gate.set()
        await settle(app, pilot)
        assert "Hello, Ana" in title(app, "home")

    run_app(scenario, settle_first=False)
    assert fake.paths().count("/v2/getUserInfo") == 1


def test_prepaid_home_keeps_the_sim_name_in_the_cached_catalog(fake, logged_in) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(200, json=load("real/prepaid_contracts.json"))
    fake.overrides["/v2/prepaid-mobiles/9201"] = lambda r: httpx.Response(200, json=load("real/prepaid_mobile.json"))
    service = DigiService()

    home = service.home()
    [usage] = home["usages"]
    [line] = service.lines()
    assert usage.line.product == "50 GB + Ilimitadas"
    assert line.product == "Tarjetas de 10 Euro con saldo de 10 Euro Plan Renove"
    assert service.contracts()[0].lines[0].product == line.product


def test_refresh_and_sign_out_never_wait_for_a_request_in_flight() -> None:
    service = DigiService()
    holding, release = threading.Event(), threading.Event()

    def worker() -> None:  # stands in for a thread worker in the middle of a slow request
        with service._requests:
            holding.set()
            release.wait(5)

    busy = threading.Thread(target=worker)
    busy.start()
    assert holding.wait(5)
    done = threading.Event()

    def ui() -> None:
        service.clear_cache()
        service.reset()
        done.set()

    threading.Thread(target=ui).start()
    try:
        assert done.wait(1), "the UI thread waited for the request lock"
    finally:
        release.set()
        busy.join()


def test_expired_session_on_the_server_sends_you_to_login(fake, logged_in) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(401, json={"_error": {"message": 401}})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert isinstance(app.screen, LoginScreen)

    run_app(scenario)


def test_blocked_by_digi_shows_the_error_and_does_not_retry(fake, logged_in) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(400, json={"_error": {"message": 9000}})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert not isinstance(app.screen, LoginScreen)
        text = body(app, "home")
        assert "captcha" in text
        assert "Wait before trying again" not in text
        assert "When you have waited, press r to try again." in text
        # Changing section does not keep knocking on DIGI's door…
        before = len(fake.calls)
        await press(app, pilot, "2", "3", "5")
        assert len(fake.calls) == before
        assert "captcha" in body(app, "lines")
        # …only an explicit refresh does.
        await press(app, pilot, "r")
        assert len(fake.calls) > before

    run_app(scenario)
    assert fake.paths().count("/v2/getUserContracts") == 2


def test_block_stops_requests_from_already_queued_sections(fake, logged_in) -> None:
    entered, release = threading.Event(), threading.Event()

    def blocked(request: httpx.Request) -> httpx.Response:
        entered.set()
        release.wait(5)
        return httpx.Response(429)

    fake.overrides["/v2/getUserInfo"] = blocked

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert await asyncio.to_thread(entered.wait, 5)
        app.show_section("notifications")
        await pilot.pause()
        release.set()
        await settle(app, pilot)
        assert fake.paths() == ["/v2/getUserContracts", "/v2/postpaid-mobiles/9001", "/v2/getUserInfo"]
        await press(app, pilot, "r")
        assert fake.paths()[-1] == "/v2/user-notifications"

    run_app(scenario, settle_first=False)


def test_r_waits_for_the_retry_after_digi_asked_for(fake, logged_in, monkeypatch) -> None:
    from digi_cli.tui import service as service_module

    now = [1000.0]
    monkeypatch.setattr(service_module, "_monotonic", lambda: now[0])
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(429, headers={"retry-after": "600"})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        text = body(app, "home")
        assert "asked to wait 10 min" in text and "can be asked again at" in text
        assert "Press r" not in text and "press r" not in text
        before = len(fake.calls)
        await press(app, pilot, "r")
        assert len(fake.calls) == before  # DIGI said 10 minutes: r does not ask earlier
        now[0] += 601
        fake.overrides.pop("/v2/getUserContracts")
        await press(app, pilot, "r")
        assert len(fake.calls) > before
        assert "asked to wait" not in body(app, "home")

    run_app(scenario)


def test_r_honors_a_wait_too_large_to_display_as_a_date(fake, logged_in) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(429, headers={"retry-after": "999999999999"})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert "blocked" in body(app, "home")
        before = len(fake.calls)
        await press(app, pilot, "r")
        assert app.service.retry_wait() > 0 and len(fake.calls) == before

    run_app(scenario)


def test_default_line_must_match_section_kind(fake, logged_in) -> None:
    config.save_settings({"default_line": "9001"})
    service = DigiService()
    fiber = service.default_line(("fiber",))
    assert fiber and fiber.id == "9003"
    config.save_settings({"default_line": "9003"})
    mobile = service.default_line()
    assert mobile and mobile.kind == "mobile"


def test_a_saved_default_line_that_is_gone_is_flagged_in_lines(fake, logged_in) -> None:
    config.save_settings({"default_line": "699999999"})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "5")
        text = body(app, "lines")
        assert "Default line: 699999999" in text and "it is not in this account" in text
        await press(app, pilot, "6")
        assert "600 000 001" in title(app, "line") or "Mi móvil" in title(app, "line")

    run_app(scenario)


def test_the_sidebar_says_the_session_is_saved_not_active(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        who = plain(app.query_one("#who", Static).content)
        assert "session saved" in who and "active" not in who

    run_app(scenario)


def test_the_sidebar_shows_the_clock_time_a_short_session_ends(fake, monkeypatch) -> None:
    # The sidebar is not redrawn every minute: a clock time stays true, "in 14 min" would not.
    opaque = "0db9" + "a" * 36
    monkeypatch.setenv("DIGI_TOKEN", opaque)
    monkeypatch.setenv("DIGI_UUID", "11111111-2222-3333-4444-555555555555")
    monkeypatch.setenv("DIGI_COOKIE", f"midigi={midigi_cookie(opaque)}; midigi_bearer={make_jwt(exp_in=900)}")
    sess = session.load()
    assert sess is not None and sess.expires is not None
    expected = f"expires at {sess.expires.astimezone():%H:%M}"

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        who = plain(app.query_one("#who", Static).content)
        assert expected in who and "days" not in who

    run_app(scenario)


def test_account_calls_the_session_active_only_when_digi_answered(fake, logged_in) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "9")
        assert "● active" in body(app, "account")
        fake.overrides["/v2/getUserInfo"] = lambda req: httpx.Response(500, json={"_error": {"message": "x"}})
        await press(app, pilot, "r")
        text = body(app, "account")
        assert "● saved · not confirmed by DIGI" in text and "active" not in text

    run_app(scenario)


def test_home_warns_when_the_latest_invoice_fails(fake, logged_in) -> None:
    fake.overrides["/v2/contract/500001/invoices"] = lambda req: httpx.Response(404)
    fake.overrides["/v2/getLastInvoice"] = lambda req: httpx.Response(500, json={"_error": {"message": "x"}})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert "Latest invoice of Casa:" in body(app, "home")

    run_app(scenario)


def test_selecting_a_second_line_supersedes_a_slow_services_request(fake, logged_in) -> None:
    entered, release = threading.Event(), threading.Event()

    def delayed(request: httpx.Request) -> httpx.Response:
        entered.set()
        release.wait(5)
        return httpx.Response(200, json=load("services.json"))

    fake.overrides["/v2/getPackageServicesStatus"] = delayed

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("6")
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            # This is the same callback as choosing the next mobile in the Lines table.
            app.open_line(app.service.mobile_lines()[1])
            assert app.current == "line"
        finally:
            release.set()
        await settle(app, pilot)
        assert app.sections["line"].data["line"].id == "9002"
        assert "600 000 002" in title(app, "line")
        assert "/v2/getPukNumberByMsisdn" not in fake.paths()

    run_app(scenario)


def test_leaving_while_puk_is_loading_does_not_reveal_it(fake, logged_in) -> None:
    entered, release = threading.Event(), threading.Event()

    def delayed(request: httpx.Request) -> httpx.Response:
        entered.set()
        release.wait(5)
        return httpx.Response(200, json=load("puk.json"))

    fake.overrides["/v2/getPukNumberByMsisdn"] = delayed

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "6")
        await pilot.press("p")
        assert await asyncio.to_thread(entered.wait, 5)
        app.show_section("home")
        release.set()
        await press(app, pilot, "6")
        assert "12345678" not in body(app, "line")

    run_app(scenario)


def test_cancelled_import_does_not_replace_session(fake, monkeypatch) -> None:
    old = session.parse_import(midigi_cookie(make_jwt(sub="old")))
    session.save(old)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()

    def delayed(self, sess):
        entered.set()
        release.wait(5)
        return "New"

    original = LoginScreen._import

    def tracked(self, text):
        try:
            original(self, text)
        finally:
            finished.set()

    monkeypatch.setattr(DigiService, "verify", delayed)
    monkeypatch.setattr(LoginScreen, "_import", tracked)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        app.action_login()
        await pilot.pause()
        await pilot.click("#manual-login")
        app.screen.query_one(Input).value = midigi_cookie(make_jwt(sub="new"))
        await pilot.press("enter")
        assert await asyncio.to_thread(entered.wait, 5)
        await pilot.press("escape")
        release.set()
        assert await asyncio.to_thread(finished.wait, 5)
        assert not isinstance(app.screen, LoginScreen)
        saved = session.load(required=True)
        assert saved and saved.token == old.token

    run_app(scenario)


def test_login_imports_verifies_and_saves_the_session(fake) -> None:
    token = make_jwt()

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert isinstance(app.screen, LoginScreen)
        await pilot.click("#manual-login")
        app.screen.query_one("#cookie-input", Input).value = f"cookie: _ga=1; midigi={midigi_cookie(token)}"
        await press(app, pilot, "enter")
        assert not isinstance(app.screen, LoginScreen)
        assert "Hello, Ana" in title(app, "home")

    run_app(scenario)
    assert config.session_path().exists()
    assert json.loads(config.session_path().read_text(encoding="utf-8"))["token"] == token


def test_login_rejects_garbage_without_saving(fake) -> None:
    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.click("#manual-login")
        app.screen.query_one("#cookie-input", Input).value = "hello there"
        await press(app, pilot, "enter")
        assert isinstance(app.screen, LoginScreen)
        assert "Unrecognized pasted format" in plain(app.screen.query_one("#login-status", Static).content)

    run_app(scenario)
    assert not config.session_path().exists()
    assert fake.calls == []


def test_sign_out_asks_and_deletes_the_local_session(fake) -> None:
    session.save(session.parse_import(midigi_cookie(make_jwt())))

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "3", "6", "p", "9")
        assert "12345678" not in body(app, "line")
        app.sections["account"].query_one("#logout", Button).press()
        await settle(app, pilot)
        assert isinstance(app.screen, ConfirmScreen)
        app.screen.query_one("#yes", Button).press()
        await settle(app, pilot)
        assert isinstance(app.screen, LoginScreen)
        assert "Ana" not in title(app, "home")
        assert not body(app, "account").strip()
        assert app.sections["invoices"].query_one(DataTable).row_count == 0

    run_app(scenario)
    assert not config.session_path().exists()


def test_invoice_pdf_download_never_overwrites(fake, logged_in, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(sections, "downloads_dir", lambda: tmp_path / "downloads")

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await press(app, pilot, "3", "d")
        files = list((tmp_path / "downloads").glob("*.pdf"))
        assert len(files) == 1 and files[0].read_bytes().startswith(b"%PDF")
        files[0].write_bytes(b"%PDF mine")
        await press(app, pilot, "d")
        assert files[0].read_bytes() == b"%PDF mine"

    run_app(scenario)


def test_invoice_saved_during_download_is_not_overwritten(fake, logged_in, tmp_path: Path) -> None:
    service = DigiService()
    invoice = service.invoices(service.postpaid_contracts()[0])[0]
    path, _ = service.download_invoice(invoice, tmp_path)
    path.unlink()

    def interrupted(request: httpx.Request) -> httpx.Response:
        path.write_bytes(b"existing file")
        return httpx.Response(200, content=b"%PDF new")

    fake.overrides[fake.paths()[-1]] = interrupted
    assert service.download_invoice(invoice, tmp_path) == (path, True)
    assert path.read_bytes() == b"existing file"


@pytest.mark.parametrize("args", [[], ["--json"]])
def test_bare_digi_without_a_terminal_keeps_the_scriptable_output(args: list[str]) -> None:
    r = CliRunner().invoke(cli_app, args)
    assert r.exit_code == 0
    assert json.loads(r.stdout)["name"] == "digimobil-cli"


def test_digi_tui_without_a_terminal_is_a_usage_error() -> None:
    r = CliRunner().invoke(cli_app, ["--json", "tui"])
    assert r.exit_code == 2
    assert json.loads(r.stderr)["error"]["code"] == "usage"


# -- sign in with a browser window (fake window, never a real browser) -----------------------------------------


@pytest.fixture
def fake_browser(monkeypatch):
    """Install a FakeWindow as the sign-in window and return a setter for it."""
    from conftest import FakeWindow
    from digi_cli import browser

    holder: dict[str, FakeWindow] = {}
    monkeypatch.setattr(browser, "find_browser", lambda: Path("chrome"))
    monkeypatch.setattr(browser, "open_window", lambda exe, url: holder["window"].factory(exe, url))

    def install(window: FakeWindow) -> FakeWindow:
        holder["window"] = window
        return window

    return install


async def _consent(app: DigiApp, pilot: Pilot[None], accept: bool = True) -> None:
    await pilot.press("ctrl+b")
    await pilot.pause()
    assert isinstance(app.screen, ConfirmScreen)
    app.screen.query_one("#yes" if accept else "#no", Button).press()
    await pilot.pause()


def test_browser_sign_in_asks_first_then_saves_the_verified_session(fake, fake_browser) -> None:
    from conftest import FakeWindow, signed_in_cookies

    token = make_jwt()
    window = fake_browser(FakeWindow([[], signed_in_cookies(token)]))

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert isinstance(app.screen, LoginScreen)
        await _consent(app, pilot)
        assert await asyncio.to_thread(window.closed.wait, 10)
        await settle(app, pilot)
        assert not isinstance(app.screen, LoginScreen)
        assert "Hello, Ana" in title(app, "home")

    run_app(scenario)
    saved = json.loads(config.session_path().read_text(encoding="utf-8"))
    assert saved["token"] == token and set(saved["cookies"]) == {"midigi", "sid"}


def test_windows_edge_warning_precedes_app_consent(fake, monkeypatch) -> None:
    from types import SimpleNamespace

    from digi_cli import browser

    monkeypatch.setattr(browser, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(browser, "find_browser", lambda: Path("msedge.exe"))

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("ctrl+b")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        assert "live session that you cannot delete" in app.screen.message
        assert app.screen.focused is app.screen.query_one("#no", Button)
        await pilot.press("escape")

    run_app(scenario)
    assert not fake.calls


def test_browser_sign_in_without_a_display_asks_to_paste(fake, fake_browser, monkeypatch) -> None:
    from types import SimpleNamespace

    from conftest import FakeWindow
    from digi_cli import browser

    window = fake_browser(FakeWindow())
    monkeypatch.setattr(browser, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("DISPLAY")

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("ctrl+b")
        await pilot.pause()
        assert isinstance(app.screen, LoginScreen)  # no consent dialog: there is nothing to open
        assert "No graphical display" in plain(app.screen.query_one("#login-status", Static).content)
        notes: list[str] = []
        monkeypatch.setattr(app, "notify", lambda message, **kw: notes.append(str(message)))
        await pilot.press("ctrl+o")  # conftest fails the test if this reaches webbrowser.open
        await pilot.pause()
        assert notes and "Open it yourself" in notes[-1] and config.WEB_LOGIN_URL in notes[-1]

    run_app(scenario)
    assert not window.opened.is_set() and fake.calls == []


def test_browser_sign_in_declined_opens_nothing(fake, fake_browser) -> None:
    from conftest import FakeWindow

    window = fake_browser(FakeWindow())

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await _consent(app, pilot, accept=False)
        await settle(app, pilot)
        assert isinstance(app.screen, LoginScreen)

    run_app(scenario)
    assert not window.opened.is_set() and fake.calls == []


def test_browser_sign_in_cancel_keeps_the_old_session_and_the_ui_responsive(fake, fake_browser) -> None:
    from conftest import FakeWindow

    old = session.parse_import(midigi_cookie(make_jwt(sub="old")))
    session.save(old)
    window = fake_browser(FakeWindow([[]]))  # never signs in

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        app.action_login()
        await pilot.pause()
        await _consent(app, pilot)
        assert await asyncio.to_thread(window.opened.wait, 5)
        screen = app.screen
        assert isinstance(screen, LoginScreen)
        assert "Cancel" in str(screen.query_one("#browser-login", Button).label)
        await pilot.press("escape")  # first Esc cancels the window, the screen stays
        await pilot.pause()
        assert app.screen is screen
        assert "cancelled" in plain(screen.query_one("#login-status", Static).content)
        assert await asyncio.to_thread(window.closed.wait, 5)
        await pilot.press("escape")  # second Esc goes back
        await pilot.pause()
        assert not isinstance(app.screen, LoginScreen)

    run_app(scenario)
    saved = session.load(required=True)
    assert saved and saved.token == old.token


def test_browser_sign_in_window_closed_by_hand_shows_why(fake, fake_browser) -> None:
    from conftest import FakeWindow

    window = fake_browser(FakeWindow([[]], open_for=1))

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await _consent(app, pilot)
        assert await asyncio.to_thread(window.closed.wait, 5)
        await settle(app, pilot)
        assert isinstance(app.screen, LoginScreen)
        status = plain(app.screen.query_one("#login-status", Static).content)
        assert "window was closed" in status
        assert not app.screen.query_one("#import", Button).disabled

    run_app(scenario)
    assert not config.session_path().exists()


def test_quitting_during_browser_sign_in_closes_the_window(fake, fake_browser) -> None:
    import time

    from conftest import FakeWindow

    window = fake_browser(FakeWindow([[]]))
    app = DigiApp()

    async def main() -> None:
        async with app.run_test(size=(120, 36)) as pilot:
            await settle(app, pilot)
            await _consent(app, pilot)
            assert await asyncio.to_thread(window.opened.wait, 5)
            app.exit()  # quit while the window waits for the person

    started = time.monotonic()
    asyncio.run(main())
    assert window.closed.wait(5)
    assert time.monotonic() - started < 15
    assert not config.session_path().exists()


@pytest.mark.parametrize("size", [(80, 24), (120, 36)])
def test_the_browser_button_is_visible_without_scrolling(fake, fake_browser, size) -> None:
    from conftest import FakeWindow

    fake_browser(FakeWindow([[]]))

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert isinstance(app.screen, LoginScreen)
        button = app.screen.query_one("#browser-login", Button)
        assert app.screen.region.contains_region(button.region)
        await pilot.click("#browser-login")  # raises if the button is outside the screen
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.click("#no")
        await pilot.pause()
        assert isinstance(app.screen, LoginScreen)

    run_app(scenario, size=size)


@pytest.mark.parametrize("size", [(80, 24), (120, 36)])
def test_the_consent_dialog_fits_and_its_buttons_can_be_clicked(fake, fake_browser, size) -> None:
    from conftest import FakeWindow, signed_in_cookies

    window = fake_browser(FakeWindow([signed_in_cookies(make_jwt())]))

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("ctrl+b")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        assert "empty profile" in plain(app.screen.query_one("#confirm-body Static", Static).content)
        await pilot.click("#yes")  # raises if the button is outside the screen
        assert await asyncio.to_thread(window.closed.wait, 10)
        await settle(app, pilot)
        assert not isinstance(app.screen, LoginScreen)

    run_app(scenario, size=size)


def test_esc_cancels_the_window_on_the_first_sign_in_screen(fake, fake_browser) -> None:
    from conftest import FakeWindow

    window = fake_browser(FakeWindow([[]]))

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        screen = app.screen
        assert isinstance(screen, LoginScreen) and not screen.can_go_back
        await _consent(app, pilot)
        assert await asyncio.to_thread(window.opened.wait, 5)
        await pilot.press("escape")
        assert await asyncio.to_thread(window.closed.wait, 5)
        await settle(app, pilot)
        assert app.screen is screen  # nothing to go back to: the screen stays, ready to try again
        assert "cancelled" in plain(screen.query_one("#login-status", Static).content)
        assert not screen.query_one("#import", Button).disabled

    run_app(scenario)
    assert not config.session_path().exists()
