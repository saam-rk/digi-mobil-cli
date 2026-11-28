"""Palette and visual theme: the colors of the Mi DIGI web app.

``#002BFF`` has little contrast as text on a dark background (2.8:1), so it is used as the
**background** of labels and headers and as the end of gradients. For text: ``#369BFF`` and ``#07E4FF``.
"""

from __future__ import annotations

from rich.style import Style
from rich.text import Text
from rich.theme import Theme

PALETTE: dict[str, str] = {
    "primary": "#002BFF",  # DIGI electric blue
    "secondary": "#369BFF",
    "cyan": "#07E4FF",
    "sky": "#00AFEA",
    "alt": "#0B77F9",
    "light": "#A6DFFF",
    "navy": "#00253A",
    "ink": "#001628",
    "green": "#00CC87",
    "mint": "#00FFA6",
    "yellow": "#FFF042",
    "orange": "#F2A50A",
    "red": "#FC6567",
    "purple": "#951B81",
    "muted": "#8B8B8B",
    "track": "#2B3A47",
}

# Gradients (the same ones the website uses in its gauges)
GRAD_BRAND = [PALETTE["cyan"], PALETTE["secondary"], PALETTE["alt"], PALETTE["primary"]]
GRAD_HERO = [PALETTE["cyan"], PALETTE["secondary"]]
GRAD_PRODUCT = [PALETTE["secondary"], PALETTE["primary"]]
GRAD_ACCUMULATED = [PALETTE["mint"], PALETTE["green"]]
GRAD_EXTRA = [PALETTE["yellow"], PALETTE["orange"]]
GRAD_TIME = [PALETTE["light"], PALETTE["secondary"]]

BUCKET_GRADIENTS = {"product": GRAD_PRODUCT, "accumulated": GRAD_ACCUMULATED, "extra": GRAD_EXTRA}

THEME = Theme(
    {
        "digi.primary": PALETTE["primary"],
        "digi.secondary": PALETTE["secondary"],
        "digi.cyan": PALETTE["cyan"],
        "digi.light": PALETTE["light"],
        "digi.green": PALETTE["green"],
        "digi.yellow": PALETTE["yellow"],
        "digi.orange": PALETTE["orange"],
        "digi.red": PALETTE["red"],
        "digi.border": PALETTE["secondary"],
        "digi.title": f"bold {PALETTE['secondary']}",
        "digi.accent": f"bold {PALETTE['cyan']}",
        "digi.header": f"bold {PALETTE['secondary']}",
        "label": PALETTE["muted"],
        "muted": PALETTE["muted"],
        "value": "bold",
        "ok": PALETTE["green"],
        "warn": PALETTE["orange"],
        "err": PALETTE["red"],
        "badge.mobile": f"bold #FFFFFF on {PALETTE['primary']}",
        "badge.fiber": f"bold {PALETTE['ink']} on {PALETTE['cyan']}",
        "badge.landline": "bold #FFFFFF on #0C6494",
        "badge.tv": f"bold {PALETTE['ink']} on {PALETTE['light']}",
        "badge.storage": f"bold #FFFFFF on {PALETTE['purple']}",
        "badge.other": f"bold #FFFFFF on {PALETTE['muted']}",
        "badge.prepaid": f"bold {PALETTE['ink']} on {PALETTE['yellow']}",
        "badge.ok": f"bold {PALETTE['ink']} on {PALETTE['green']}",
        "badge.warn": f"bold {PALETTE['ink']} on {PALETTE['orange']}",
        "badge.err": f"bold #FFFFFF on {PALETTE['red']}",
        "repr.number": "bold",
    }
)


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def lerp_color(stops: list[str], t: float) -> str:
    """Color at position ``t`` (0..1) of a multi-stop gradient."""
    if len(stops) == 1:
        return stops[0]
    t = max(0.0, min(1.0, t))
    seg = t * (len(stops) - 1)
    i = min(int(seg), len(stops) - 2)
    local = seg - i
    a, b = _hex_to_rgb(stops[i]), _hex_to_rgb(stops[i + 1])
    r, g, bl = (round(a[k] + (b[k] - a[k]) * local) for k in range(3))
    return f"#{r:02X}{g:02X}{bl:02X}"


def gradient_text(text: str, stops: list[str], bold: bool = True) -> Text:
    out = Text()
    n = max(len(text) - 1, 1)
    for i, ch in enumerate(text):
        if ch.isspace():
            out.append(ch)
            continue
        out.append(ch, Style(color=lerp_color(stops, i / n), bold=bold))
    return out


BANNER = [
    "██████  ██  ██████  ██",
    "██   ██ ██ ██       ██",
    "██   ██ ██ ██   ███ ██",
    "██   ██ ██ ██    ██ ██",
    "██████  ██  ██████  ██",
]
