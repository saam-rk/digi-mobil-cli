"""Generate SVG screenshots of the CLI and the app using SYNTHETIC data (tests/fixtures) for the documentation.

Usage:  uv run python scripts/render_demo.py  →  docs/assets/*.svg (commands) and docs/assets/tui-*.svg (app)
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from rich.console import Console  # noqa: E402
from rich.terminal_theme import TerminalTheme  # noqa: E402

from conftest import FIXTURES, ROUTES  # noqa: E402

DIGI_TERMINAL = TerminalTheme(
    (0, 22, 40),  # background #001628
    (230, 240, 255),
    [
        (0, 22, 40),
        (252, 101, 103),
        (0, 204, 135),
        (242, 165, 10),
        (54, 155, 255),
        (149, 27, 129),
        (7, 228, 255),
        (220, 230, 240),
    ],
    [
        (60, 80, 100),
        (252, 101, 103),
        (0, 255, 166),
        (255, 240, 66),
        (54, 155, 255),
        (149, 27, 129),
        (7, 228, 255),
        (255, 255, 255),
    ],
)


def handler(request: httpx.Request) -> httpx.Response:
    name = ROUTES.get(request.url.path)
    if not name:
        return httpx.Response(404, json={"_error": {"message": 1000}})
    return httpx.Response(200, json=json.loads((FIXTURES / name).read_text(encoding="utf-8")))


# Fixed "today" and clock: the screenshots do not change with the day they are generated (12 days left of the
# synthetic November period) and never show the folder of whoever runs the script.
DEMO_TODAY = date(2026, 11, 18)
DEMO_TIME = "10:42"


class DemoDate(date):
    @classmethod
    def today(cls) -> date:
        return DEMO_TODAY


def freeze_demo_values() -> None:
    from digi_cli import models, ui
    from digi_cli.tui import sections, service

    for module in (models, ui, service):
        module.date = DemoDate  # type: ignore[attr-defined]
    ui.now_hm = lambda: DEMO_TIME  # type: ignore[assignment]
    service._now = lambda: datetime.fromisoformat(f"{DEMO_TODAY}T{DEMO_TIME}")  # type: ignore[assignment]
    sections.downloads_dir = lambda: PurePosixPath("~/Downloads")  # type: ignore[assignment]


def save_svg(out_dir: Path, name: str, svg: str) -> None:
    # Rich/Textual exports include whitespace-only lines; keep generated diffs clean.
    svg = "\n".join(line.rstrip(" \t") for line in svg.split("\n"))
    (out_dir / f"{name}.svg").write_text(svg, encoding="utf-8")
    print(f"✓ docs/assets/{name}.svg")


def main() -> None:
    os.environ["DIGI_CONFIG_DIR"] = tempfile.mkdtemp()
    # The screenshots in docs/ are in English, whatever language this computer is set to.
    os.environ["DIGI_LANG"] = "en"
    # Opaque, like a real Mi DIGI token (not a JWT), and no `midigi_bearer` cookie: the app shows no expiry.
    os.environ["DIGI_TOKEN"] = "0" * 40
    os.environ["DIGI_UUID"] = "demo-uuid-0000"

    import contextlib

    from typer.testing import CliRunner

    from digi_cli import output
    from digi_cli.cli import app
    from digi_cli.commands import common

    common.TRANSPORT_FACTORY = lambda: httpx.MockTransport(handler)
    output.working = lambda *a, **k: contextlib.nullcontext()  # no spinner in the screenshots
    common.MIN_INTERVAL = 0
    freeze_demo_values()

    out_dir = ROOT / "docs" / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = {
        "home": ["home"],
        "usage": ["usage"],
        "invoices": ["invoices", "list"],
        "lines": ["lines"],
        "theme": ["theme"],
        "error": ["usage", "does-not-exist"],
    }
    runner = CliRunner()
    for name, args in shots.items():
        # Set both dimensions so Rich also uses this width in a redirected (TERM=dumb) shell.
        rec = Console(
            record=True,
            width=120 if name == "home" else 100,
            height=36,
            legacy_windows=False,
            force_terminal=True,
            color_system="truecolor",
            theme=None,
        )

        def patched(stderr: bool = False, _rec: Console = rec) -> Console:
            from digi_cli.theme import THEME

            _rec.push_theme(THEME)
            return _rec

        output._make_console = patched  # type: ignore[assignment]
        output.configure(pretty=True)
        runner.invoke(app, ["--pretty", *args])
        svg = rec.export_svg(title=f"digi {' '.join(args)}", theme=DIGI_TERMINAL)
        save_svg(out_dir, name, svg)

    render_tui(out_dir)


# Section key in the app (1…9) → file name. Same synthetic account as the command screenshots.
TUI_SHOTS = {"1": "tui-home", "2": "tui-usage", "3": "tui-invoices", "5": "tui-lines"}
TUI_SIZE = (120, 36)
TUI_LOGIN_SIZE = (80, 24)


def render_tui(out_dir: Path) -> None:
    from textual.pilot import Pilot

    from digi_cli.tui.app import DigiApp

    async def settle(app: DigiApp, pilot: Pilot[None]) -> None:
        for _ in range(3):
            await pilot.pause()
            await app.workers.wait_for_complete()
        await pilot.pause()

    async def signed_in() -> None:
        app = DigiApp()
        async with app.run_test(size=TUI_SIZE) as pilot:
            await settle(app, pilot)
            for key, name in TUI_SHOTS.items():
                await pilot.press(key)
                await settle(app, pilot)
                save_svg(out_dir, name, app.export_screenshot(title="digi"))

    async def signed_out() -> None:
        app = DigiApp()
        async with app.run_test(size=TUI_LOGIN_SIZE) as pilot:
            await settle(app, pilot)
            save_svg(out_dir, "tui-login", app.export_screenshot(title="digi"))

    asyncio.run(signed_in())
    # Without a session the app opens on the sign-in screen.
    for var in ("DIGI_TOKEN", "DIGI_UUID"):
        os.environ.pop(var, None)
    asyncio.run(signed_out())


if __name__ == "__main__":
    # Piped or redirected on Windows, stdout falls back to cp1252 and cannot print "✓".
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    main()
