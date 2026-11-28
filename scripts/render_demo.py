"""Generate SVG screenshots of the CLI using SYNTHETIC data (tests/fixtures) for the documentation.

Usage:  uv run python scripts/render_demo.py  →  docs/assets/*.svg
"""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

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


def fake_jwt() -> str:
    def b64(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    return f"{b64({'alg': 'HS256'})}.{b64({'exp': int(time.time()) + 86400 * 21})}.sig"


def main() -> None:
    os.environ["DIGI_CONFIG_DIR"] = tempfile.mkdtemp()
    os.environ["DIGI_TOKEN"] = fake_jwt()
    os.environ["DIGI_UUID"] = "demo-uuid-0000"

    import contextlib

    from typer.testing import CliRunner

    from digi_cli import output
    from digi_cli.cli import app
    from digi_cli.commands import common

    common.TRANSPORT_FACTORY = lambda: httpx.MockTransport(handler)
    output.working = lambda *a, **k: contextlib.nullcontext()  # no spinner in the screenshots
    common.MIN_INTERVAL = 0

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
        rec = Console(
            record=True, width=120 if name == "home" else 100, force_terminal=True, color_system="truecolor", theme=None
        )

        def patched(stderr: bool = False, _rec: Console = rec) -> Console:
            from digi_cli.theme import THEME

            _rec.push_theme(THEME)
            return _rec

        output._make_console = patched  # type: ignore[assignment]
        output.configure(pretty=True)
        runner.invoke(app, ["--pretty", *args])
        svg = rec.export_svg(title=f"digi {' '.join(args)}", theme=DIGI_TERMINAL)
        (out_dir / f"{name}.svg").write_text(svg, encoding="utf-8")
        print(f"✓ docs/assets/{name}.svg")


if __name__ == "__main__":
    main()
