"""Generated screenshots must remain whitespace-clean without changing their content."""

from __future__ import annotations

import runpy
from pathlib import Path


def test_save_svg_strips_trailing_whitespace(tmp_path: Path) -> None:
    script = Path(__file__).parent.parent / "scripts" / "render_demo.py"
    save_svg = runpy.run_path(str(script))["save_svg"]
    svg = "<svg>  \n    \t\n  <text>Mi móvil  </text>\t \n</svg>\n"
    expected = "<svg>\n\n  <text>Mi móvil  </text>\n</svg>\n"

    save_svg(tmp_path, "demo", svg)
    path = tmp_path / "demo.svg"
    assert path.read_text(encoding="utf-8") == expected

    save_svg(tmp_path, "demo", expected)
    assert path.read_text(encoding="utf-8") == expected
