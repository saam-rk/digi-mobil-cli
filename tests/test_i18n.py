"""Language: the Spanish catalog, the language setting, the CLI and the app in Spanish, and JSON that never changes."""

from __future__ import annotations

import asyncio
import io
import json
import re
import string
from typing import Any

import httpx
import pytest
from rich.console import Console
from textual.pilot import Pilot
from textual.widgets import Button, OptionList, Select, Static
from typer.testing import CliRunner

from digi_cli import config, i18n, output
from digi_cli.cli import app
from digi_cli.locales.es import MESSAGES
from digi_cli.theme import THEME
from digi_cli.tui.app import DigiApp
from digi_cli.tui.screens import LoginScreen
from i18n_keys import all_keys, source_keys

runner = CliRunner()

# Rich markup the texts use; a translation must keep exactly the same tags.
RICH_TAG = re.compile(r"\[/?(?:bold(?: #[0-9A-Fa-f]{6})?|dim|muted|blue|digi\.\w+)?\]")


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


# -- the catalog -------------------------------------------------------------------------------------------------


def test_every_text_the_code_marks_has_a_spanish_translation() -> None:
    where = source_keys()
    missing = sorted(all_keys() - set(MESSAGES))
    assert not missing, "\n".join(f"{where.get(m, 'CLI help')}: {m!r}" for m in missing)


def test_the_catalog_has_no_texts_the_code_no_longer_uses() -> None:
    assert not sorted(set(MESSAGES) - all_keys())


@pytest.mark.parametrize("key", sorted(MESSAGES))
def test_translations_keep_placeholders_and_markup(key: str) -> None:
    value = MESSAGES[key]
    assert value.strip(), key
    assert fields(value) == fields(key), key
    assert sorted(RICH_TAG.findall(value)) == sorted(RICH_TAG.findall(key)), key


# -- choosing the language ---------------------------------------------------------------------------------------


def test_english_locale_and_unknown_text_passes_through() -> None:
    assert i18n.language() == "en"
    output.STATE.json = False
    assert i18n.tr("Usage") == "Usage"
    i18n.set_language("es")
    assert i18n.tr("Usage") == "Consumo"
    # Text from DIGI (plan names, notifications) is not in the catalog and is never formatted.
    assert i18n.tr("50 GB {extra}") == "50 GB {extra}"


def test_the_language_comes_from_the_env_then_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    config.save_settings({"language": "es"})
    assert i18n.resolve() == "es"
    monkeypatch.setenv("DIGI_LANG", "en_US.UTF-8")
    assert i18n.resolve() == "en"
    monkeypatch.setenv("DIGI_LANG", "klingon")  # not a language we have: the setting decides
    assert i18n.resolve() == "es"


def test_a_broken_settings_file_falls_back_to_the_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LC_ALL", "es_ES.UTF-8")
    config.settings_path().write_text("{not json", encoding="utf-8")
    assert i18n.resolve() == "es"
    config.settings_path().write_text(json.dumps({"language": 42}), encoding="utf-8")
    assert i18n.resolve() == "es"


def test_spanish_system_locale_is_a_fallback_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LC_ALL")
    monkeypatch.setenv("LANG", "fr_FR.UTF-8")
    monkeypatch.setenv("LC_MESSAGES", "es-MX")
    assert i18n.resolve() == "es"
    monkeypatch.delenv("LC_MESSAGES")
    assert i18n.resolve() == "en"
    monkeypatch.delenv("LANG")
    monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("es_ES", "cp1252"))
    assert i18n.resolve() == "es"
    config.save_settings({"language": "en"})
    assert i18n.resolve() == "en"
    monkeypatch.setenv("DIGI_LANG", "es")
    assert i18n.resolve() == "es"


def test_config_set_language_validates_and_normalizes() -> None:
    r = runner.invoke(app, ["--json", "config", "set", "language", "ES-es"])
    assert r.exit_code == 0, r.stderr
    assert json.loads(r.stdout)["settings"]["language"] == "es"
    assert config.get_setting("language") == "es"

    r = runner.invoke(app, ["--json", "config", "set", "language", "fr"])
    assert r.exit_code == 2
    err = json.loads(r.stderr)["error"]
    assert err["code"] == "usage" and "es (Español)" in err["hint"]
    assert config.get_setting("language") == "es"

    r = runner.invoke(app, ["--json", "config", "unset", "language"])
    assert r.exit_code == 0 and config.get_setting("language") is None


# -- the CLI ---------------------------------------------------------------------------------------------------------


def test_help_follows_the_language(monkeypatch: pytest.MonkeyPatch) -> None:
    r = runner.invoke(app, ["-h"])
    assert "Usage and invoices" in r.stdout and "Options" in r.stdout

    monkeypatch.setenv("DIGI_LANG", "es")
    r = runner.invoke(app, ["-h"])
    assert r.exit_code == 0
    assert "Consumo y facturas" in r.stdout and "Opciones" in r.stdout and "Muestra esta ayuda y sale." in r.stdout
    assert "Uso:" in r.stdout and "Usage:" not in r.stdout

    r = runner.invoke(app, ["usage", "-h"])
    assert "Los datos que te quedan" in r.stdout and "Todas las líneas móviles." in r.stdout

    # The language saved with `digi config set` applies to the next run, without the env.
    monkeypatch.delenv("DIGI_LANG")
    config.save_settings({"language": "es"})
    assert "Opciones" in runner.invoke(app, ["invoices", "-h"]).stdout


def pretty(*args: str) -> str:
    r = runner.invoke(app, ["--pretty", *args], env={"DIGI_WIDTH": "140"})
    assert r.exit_code == 0, r.stderr or r.stdout
    return r.stdout


def test_pretty_output_in_spanish(fake, logged_in) -> None:
    config.save_settings({"language": "es"})
    text = pretty("usage", "1")
    assert "Consumo" in text and "disponibles" in text and "Tarifa" in text
    assert re.search(r"\d+,\d+ GB", text), text  # decimal comma

    text = pretty("invoices", "list")
    assert "Facturas" in text and "38,50 €" in text and "€38.50" not in text
    assert re.search(r"\b\d{1,2} (ene|feb|mar|abr|may|jun|jul|ago|sept|oct|nov|dic) 20\d\d\b", text), text

    text = pretty("lines")
    assert "MÓVIL" in text and "FIBRA" in text and "Tus líneas" in text


def test_errors_for_people_are_translated_but_json_errors_are_not(fake) -> None:
    config.save_settings({"language": "es"})
    r = runner.invoke(app, ["--pretty", "usage"])
    assert r.exit_code == 3
    assert "No se ha importado ninguna sesión de Mi DIGI." in r.stderr

    r = runner.invoke(app, ["--json", "usage"])
    err = json.loads(r.stderr)["error"]
    assert err["message"] == "No Mi DIGI session has been imported." and err["hint"] == "Run: digi auth login"


MACHINE_COMMANDS = [
    ["home"],
    ["usage", "--all"],
    ["lines"],
    ["contracts"],
    ["invoices", "list"],
    ["invoices", "last"],
    ["recharges"],
    ["recharges", "--last"],
    ["services"],
    ["doctor"],
    ["auth", "status"],
    ["notifications"],
]


@pytest.mark.parametrize("args", MACHINE_COMMANDS, ids=" ".join)
def test_json_is_identical_in_every_language(fake, logged_in, args: list[str]) -> None:
    def run(lang: str) -> tuple[str, str]:
        config.save_settings({"language": lang})
        r = runner.invoke(app, ["--json", *args])
        return r.stdout, r.stderr

    english, spanish = run("en"), run("es")
    # Fields that tell the time or the minutes left may tick between the two runs.
    tick = re.compile(r'"(fetched_at|expires_in_minutes|expires_in_days)": [^,\n]+')
    assert tick.sub("", spanish[0]) == tick.sub("", english[0])
    assert spanish[1] == english[1]


def test_csv_is_identical_in_every_language(fake, logged_in) -> None:
    out = {}
    for lang in ("en", "es"):
        config.save_settings({"language": lang})
        out[lang] = runner.invoke(app, ["--pretty", "invoices", "list", "--format", "csv"]).stdout
    assert out["es"] == out["en"] and "Paid" in out["en"]


def test_formatting_follows_the_language() -> None:
    from digi_cli.ui import fmt_date, fmt_eur, fmt_gb, fmt_time_left

    output.STATE.json = False
    assert (fmt_eur(1234.5), fmt_gb(2.5), fmt_date("2026-11-30")) == ("€1,234.50", "2.5 GB", "Nov 30, 2026")
    assert fmt_time_left(120) == "2 hours"
    i18n.set_language("es")
    assert (fmt_eur(1234.5), fmt_gb(2.5), fmt_date("2026-11-30")) == ("1.234,50 €", "2,5 GB", "30 nov 2026")
    assert fmt_date("2026-01-05", year=False) == "5 ene"
    assert fmt_time_left(60) == "1 hora" and fmt_time_left(14) == "14 min"
    # Machine output never goes through Spanish formatting.
    output.STATE.json = True
    assert fmt_eur(1234.5) == "€1,234.50"


# -- the app -----------------------------------------------------------------------------------------------------


def plain(renderable: Any) -> str:
    con = Console(width=140, theme=THEME, file=io.StringIO(), color_system=None, record=True)
    con.print(renderable)
    return con.export_text()


async def settle(app: DigiApp, pilot: Pilot[None]) -> None:
    for _ in range(3):
        await pilot.pause()
        await app.workers.wait_for_complete()
    await pilot.pause()


def run_app(scenario: Any, size: tuple[int, int] = (120, 36)) -> DigiApp:
    digi = DigiApp()

    async def main() -> None:
        async with digi.run_test(size=size) as pilot:
            await settle(digi, pilot)
            await scenario(digi, pilot)
            await settle(digi, pilot)

    asyncio.run(main())
    return digi


def nav_text(digi: DigiApp) -> str:
    nav = digi.query_one("#nav", OptionList)
    return "\n".join(plain(nav.get_option_at_index(i).prompt) for i in range(nav.option_count))


def footer_descriptions(digi: DigiApp) -> set[str]:
    return {active.binding.description for active in digi.active_bindings.values() if active.binding.show}


def test_the_app_opens_in_the_saved_language(fake, logged_in) -> None:
    config.save_settings({"language": "es"})

    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        assert "Inicio" in nav_text(digi) and "Ajustes" in nav_text(digi)
        assert "Hola, Ana" in plain(digi.sections["home"].query_one(".section-title", Static).content)
        assert "Actualizar" in footer_descriptions(digi)
        assert "38,50 €" in plain(digi.sections["home"].body.content)

    run_app(scenario)


def test_settings_changes_the_language_live_without_asking_digi(fake, logged_in) -> None:
    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("3")
        await settle(digi, pilot)
        assert "Invoices" in nav_text(digi) and "Refresh" in footer_descriptions(digi)
        await pilot.press("0")
        await settle(digi, pilot)
        assert digi.current == "settings"
        calls = len(fake.calls)

        digi.sections["settings"].query_one("#setting-language", Select).value = "es"
        await settle(digi, pilot)

        assert config.get_setting("language") == "es" and i18n.language() == "es"
        assert "Facturas" in nav_text(digi) and "Ajustes" in nav_text(digi)
        assert "Actualizar" in footer_descriptions(digi) and "Refresh" not in footer_descriptions(digi)
        assert digi.current == "settings"
        assert "Ajustes" in plain(digi.sections["settings"].query_one(".section-title", Static).content)
        # Back to a section loaded in English: drawn again in Spanish from the cache.
        await pilot.press("3")
        await settle(digi, pilot)
        assert "Próxima factura" in plain(digi.sections["invoices"].body.content)
        assert len(fake.calls) == calls

    run_app(scenario)


def test_settings_language_change_does_not_retry_a_failed_request(fake, logged_in) -> None:
    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        fake.overrides["/v2/getUserContracts"] = lambda _: httpx.Response(404)
        assert digi.service.clear_cache()
        await pilot.press("0")
        await settle(digi, pilot)
        settings = digi.sections["settings"]
        assert "Your lines could not be loaded" in plain(settings.body.content)
        calls = len(fake.calls)

        settings.query_one("#setting-language", Select).value = "es"
        await settle(digi, pilot)
        assert "No se han podido cargar tus líneas" in plain(digi.sections["settings"].body.content)
        assert len(fake.calls) == calls

    run_app(scenario)


def test_environment_overrides_a_language_change_on_sign_in(fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGI_LANG", "en")

    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("ctrl+l")
        await settle(digi, pilot)
        assert config.get_setting("language") == "es"
        assert i18n.language() == "en"
        assert str(digi.screen.query_one("#import", Button).label) == "Import session"
        monkeypatch.delenv("DIGI_LANG")
        assert i18n.resolve() == "es"

    run_app(scenario)
    assert fake.calls == []


def test_sign_in_language_change_handles_an_unwritable_settings_file(fake, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_settings: dict[str, Any]) -> None:
        raise PermissionError("read-only directory")

    monkeypatch.setattr(config, "save_settings", fail)

    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("ctrl+l")
        await settle(digi, pilot)
        assert config.get_setting("language") is None and i18n.language() == "en"
        assert str(digi.screen.query_one("#import", Button).label) == "Import session"

    run_app(scenario)
    assert fake.calls == []


def test_settings_saves_the_default_line_for_the_cli_too(fake, logged_in) -> None:
    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        await pilot.press("0")
        await settle(digi, pilot)
        assert config.get_setting("default_line") is None  # opening Settings changes nothing
        select = digi.sections["settings"].query_one("#setting-line", Select)
        values = [value for _, value in digi.sections["settings"]._select_options["setting-line"]]
        assert "600000002" in values
        select.value = "600000002"
        await settle(digi, pilot)
        assert config.get_setting("default_line") == "600000002"
        select.value = "__auto__"
        await settle(digi, pilot)
        assert config.get_setting("default_line") is None

    run_app(scenario)


def test_cancel_sign_in_after_language_change_restores_the_open_section(fake, logged_in) -> None:
    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        calls = len(fake.calls)
        digi.action_login()
        await settle(digi, pilot)
        assert isinstance(digi.screen, LoginScreen)
        await pilot.press("ctrl+l")
        await settle(digi, pilot)
        await pilot.press("escape")
        await settle(digi, pilot)
        assert digi.screen is digi.default_screen
        assert "Hola, Ana" in plain(digi.sections["home"].query_one(".section-title", Static).content)
        assert len(fake.calls) == calls

    run_app(scenario)


def test_the_sign_in_screen_can_switch_language(fake) -> None:
    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        screen = digi.screen
        assert isinstance(screen, LoginScreen)
        assert str(screen.query_one("#import", Button).label) == "Import session"
        await pilot.click("#language")
        await settle(digi, pilot)
        assert isinstance(digi.screen, LoginScreen)
        assert str(digi.screen.query_one("#import", Button).label) == "Importar sesión"
        assert config.get_setting("language") == "es"
        assert "Ajustes" in nav_text(digi)  # the main screen underneath too

    run_app(scenario)
    assert fake.calls == []


def test_ctrl_l_switches_language_while_typing_the_cookie(fake) -> None:
    async def scenario(digi: DigiApp, pilot: Pilot[None]) -> None:
        assert isinstance(digi.screen, LoginScreen)
        await pilot.click("#manual-login")
        assert digi.focused is not None and digi.focused.id == "cookie-input"
        await pilot.press("ctrl+l")
        await settle(digi, pilot)
        assert i18n.language() == "es"
        assert str(digi.screen.query_one("#import", Button).label) == "Importar sesión"
        assert digi.focused is not None and digi.focused.id == "cookie-input"
        await pilot.press("ctrl+l")
        await settle(digi, pilot)
        assert i18n.language() == "en" and config.get_setting("language") == "en"

    run_app(scenario, size=(80, 24))


def test_help_does_not_create_the_config_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    folder = tmp_path / "never-created"
    monkeypatch.setenv("DIGI_CONFIG_DIR", str(folder))
    assert runner.invoke(app, ["-h"]).exit_code == 0
    assert not folder.exists()
