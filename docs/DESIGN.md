# Visual design

The CLI copies the palette used by the Mi DIGI web app itself (taken from its theme, the colors module of the bundle).

## Palette

| Token | Hex | Use in the CLI |
|-------|-----|----------------|
| `digi.primary` | `#002BFF` | Background of headers and labels, end of the gradients |
| `digi.secondary` | `#369BFF` | Highlighted text, panel borders, plan GB |
| `digi.cyan` | `#07E4FF` | Start of the banner gradient, links |
| `digi.sky` | `#00AFEA` | Intermediate gradient tones |
| `digi.light` | `#A6DFFF` | Secondary text on a dark background |
| `digi.navy` | `#00253A` | Reference terminal background of the screenshots |
| `digi.green` | `#00CC87` → `#00FFA6` | **Rollover** GB, OK states and "paid" |
| `digi.yellow` | `#FFF042` → `#F2A50A` | **Extra** GB, warnings, "upcoming" |
| `digi.red` | `#FC6567` | Errors, "pending payment" |
| `digi.muted` | `#8B8B8B` | Labels and notes |

The gauges follow the website's colors: **plan** from `#369BFF` to `#002BFF`, **rollover** in green and **extra** in yellow/orange.

## Accessibility

- `#002BFF` as **text** on a black background has low contrast (2.8:1). That is why it is only used as a
  **background** (white text on top, 7.5:1). For text, `#369BFF` (7.3:1) and `#07E4FF` (13.6:1) are used.
- `NO_COLOR` and `--plain` are respected (no colors or box-drawing characters).
- Gauges always carry the figure as text: color is never the only signal.
- With `--plain` the bars use `#` and `-` (useful in consoles without UTF-8).

## Components

- **Banner**: the word `DIGI` in blocks (*ANSI Regular* style, not the brand's logo) with a cyan → electric blue gradient,
  plus the version and the *unofficial* tag.
- **Labels**: ` MOBILE ` (white on `#002BFF`), ` FIBER ` (ink on `#07E4FF`), ` LANDLINE `, ` TV `, ` STORAGE ` and ` PREPAID ` (ink on `#FFF042`).
- **Usage gauge**: a 32-cell bar with a gradient; it shows what is left over the total and the percentage.
- **Panels**: rounded borders in `#369BFF`, title on the left and a subtitle with the query time.
- **Tables**: bold `#369BFF` underlined header, no side borders: they read well on a light or dark background.

To see the whole theme: `digi theme`.

## Screenshots

The screenshots in `docs/assets/` are generated with synthetic data:

```bash
uv run python scripts/render_demo.py
```
