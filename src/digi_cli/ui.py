"""Visual components using the DIGI palette. They only render, they never fetch data."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from rich import box
from rich.columns import Columns
from rich.console import Console, Group, RenderableType
from rich.padding import Padding
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from digi_cli import __version__, i18n
from digi_cli.errors import DigiError
from digi_cli.i18n import mark, ntr, tr
from digi_cli.models import (
    Account,
    Allowance,
    Contract,
    EstimatedInvoice,
    Fiber,
    Invoice,
    Line,
    Notification,
    Recharge,
    Service,
    Usage,
)
from digi_cli.output import STATE
from digi_cli.theme import (
    BANNER,
    BUCKET_GRADIENTS,
    GRAD_BRAND,
    GRAD_HERO,
    GRAD_PRODUCT,
    GRAD_TIME,
    PALETTE,
    gradient_text,
    lerp_color,
)

MONTHS = [
    mark("Jan"),
    mark("Feb"),
    mark("Mar"),
    mark("Apr"),
    mark("May"),
    mark("Jun"),
    mark("Jul"),
    mark("Aug"),
    mark("Sep"),
    mark("Oct"),
    mark("Nov"),
    mark("Dec"),
]
BAR_WIDTH = 30

# -- formatting ---------------------------------------------------------------------------
# Numbers and dates for people follow the language: 1,234.5 and €38.50 in English, 1.234,5 and 38,50 € in
# Spanish. JSON and CSV never come through here.

_SPANISH_SEPARATORS = str.maketrans({",": ".", ".": ","})


def _separators(text: str) -> str:
    return text.translate(_SPANISH_SEPARATORS) if i18n.active() == "es" else text


def fmt_num(x: float | None, decimals: int = 2) -> str:
    if x is None:
        return "—"
    if abs(x - round(x)) < 1e-9:
        return _separators(f"{round(x):,}")
    rounded = f"{x:,.{decimals}f}"
    return _separators(rounded.rstrip("0").rstrip(".") if decimals else rounded)


def fmt_time_left(minutes: float) -> str:
    """Time until the session ends: minutes for DIGI's 15-minute sessions, hours or days for longer ones."""
    if minutes < 1:
        return tr("less than a minute")
    if round(minutes) < 60:
        return tr("{n} min", n=round(minutes))
    if minutes < 1440:
        value, one, many = minutes / 60, mark("{n} hour"), mark("{n} hours")
    else:
        value, one, many = minutes / 1440, mark("{n} day"), mark("{n} days")
    n = fmt_num(value, 1)
    return tr(one if n == "1" else many, n=n)


def fmt_gb(x: float | None) -> str:
    if x is None:
        return "—"
    if 0 < x < 1:
        return f"{fmt_num(x * 1024, 0)} MB"
    return f"{fmt_num(x, 2)} GB"


def fmt_eur(x: float | None) -> str:
    if x is None:
        return "—"
    sign = "-" if x < 0 else ""
    amount = _separators(f"{abs(x):,.2f}")
    return f"{sign}{amount} €" if i18n.active() == "es" else f"{sign}€{amount}"


def fmt_date(iso: str | None, year: bool = True) -> str:
    if not iso:
        return "—"
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    month = tr(MONTHS[d.month - 1])
    if year:
        return tr("{month} {day}, {year}", month=month, day=d.day, year=d.year)
    return tr("{month} {day}", month=month, day=d.day)


def fmt_phone(n: str | None) -> str:
    if not n:
        return "—"
    digits = "".join(ch for ch in n if ch.isdigit())
    if len(digits) == 11 and digits.startswith("34"):
        digits = digits[2:]
    if len(digits) == 9:
        return f"{digits[:3]} {digits[3:6]} {digits[6:]}"
    return n


def now_hm() -> str:
    return datetime.now().strftime("%H:%M")


# -- building blocks ---------------------------------------------------------------------------

KIND_BADGES = {
    "mobile": mark("MOBILE"),
    "fiber": mark("FIBER"),
    "landline": mark("LANDLINE"),
    "tv": mark("TV"),
    "storage": mark("STORAGE"),
    "other": mark("OTHER"),
}


def kind_label(line: Line) -> str:
    """The kind of product (Mobile, Fiber…) in the current language."""
    return tr(line.kind_label)


def contract_title(contract: Contract) -> str:
    """The contract's alias, or "Contract 123" in the current language."""
    if contract.alias:
        return contract.alias
    return tr("Contract {number}", number=contract.number or contract.id)


def badge(text: str, style: str) -> Text:
    out = Text()
    if STATE.plain:
        out.append(f"[{text.strip()}]")
    else:
        out.append(text, style=style)
    return out


def line_badges(line: Line) -> Text:
    t = badge(f" {tr(KIND_BADGES.get(line.kind, KIND_BADGES['other']))} ", f"badge.{line.kind}")
    if line.is_prepaid:
        t.append(" ")
        t.append_text(badge(f" {tr('PREPAID')} ", "badge.prepaid"))
    return t


SESSION_MINUTES = 15  # lifetime of a Mi DIGI session (the `midigi_bearer` JWT), observed on a real account


def session_left_fraction(minutes: float, *, expires_with_bearer: bool) -> float:
    """Use a fixed scale for each expiry source so the bar never fills up as time passes."""
    scale = SESSION_MINUTES if expires_with_bearer else 24 * 1440
    return min(max(minutes / scale, 0.0), 1.0)


def bar(fraction: float, stops: list[str], width: int = BAR_WIDTH) -> Text:
    """Progress bar with a gradient. ``fraction`` is the filled part (0..1)."""
    fraction = max(0.0, min(1.0, fraction))
    filled = round(fraction * width)
    if fraction > 0 and filled == 0:
        filled = 1
    if STATE.plain:
        return Text("#" * filled + "-" * (width - filled))
    out = Text()
    for i in range(width):
        if i < filled:
            out.append("━", Style(color=lerp_color(stops, i / max(width - 1, 1)), bold=True))
        else:
            out.append("━", Style(color=PALETTE["track"]))
    return out


def sparkline(values: list[float], stops: list[str] = GRAD_BRAND) -> Text:
    ticks = "▁▂▃▄▅▆▇█"
    if not values:
        return Text("")
    hi = max(values)
    lo = min(values) * 0.75
    span = (hi - lo) or 1
    out = Text()
    for i, v in enumerate(values):
        idx = round((v - lo) / span * (len(ticks) - 1))
        ch = ticks[idx] if not STATE.plain else ".:-=+*#%@"[min(idx, 8)]
        out.append(ch, Style(color=lerp_color(stops, i / max(len(values) - 1, 1))) if not STATE.plain else None)
    return out


def card(body: RenderableType, title: str | Text | None = None, subtitle: str | None = None, **kw: Any) -> Panel:
    if isinstance(title, str):
        title = Text(f" {title} ", style="digi.title")
    return Panel(
        body,
        title=title,
        title_align="left",
        subtitle=Text(f" {subtitle} ", style="muted") if subtitle else None,
        subtitle_align="right",
        border_style="digi.border",
        box=box.ROUNDED if not STATE.plain else box.ASCII,
        padding=(1, 2),
        **kw,
    )


def kv_grid(rows: list[tuple[str, RenderableType | str | None]]) -> Table:
    grid = Table.grid(padding=(0, 3))
    grid.add_column(style="label", no_wrap=True)
    grid.add_column()
    for k, v in rows:
        if v is None or v == "":
            v = Text("—", style="muted")
        grid.add_row(k, v if not isinstance(v, str) else Text(v, style="value"))
    return grid


def table(*columns: tuple[str, dict[str, Any]], title: str | None = None) -> Table:
    t = Table(
        box=box.SIMPLE_HEAD if not STATE.plain else box.ASCII,
        header_style="digi.header" if not STATE.plain else "bold",
        show_edge=False,
        border_style="digi.border",
        title=title,
        title_style="digi.title",
        title_justify="left",
        pad_edge=True,
        expand=False,
    )
    for name, opts in columns:
        t.add_column(name, **opts)
    return t


def status_dot(active: bool | None) -> Text:
    if active is None:
        return Text("? " + tr("unknown"), style="muted")
    if STATE.plain:
        return Text("[x] " + tr("active") if active else "[ ] " + tr("inactive"))
    return Text("● " + tr("active"), style="ok") if active else Text("○ " + tr("inactive"), style="muted")


INVOICE_STATUS_STYLE = {
    "paid": "ok",
    "unpaid": "err",
    "partiallypayed": "warn",
    "partiallypaid": "warn",
    "nextpayment": "digi.cyan",
}


def invoice_status(inv: Invoice) -> Text:
    style = INVOICE_STATUS_STYLE.get((inv.status or "").lower(), "muted")
    return Text(("● " if not STATE.plain else "") + tr(inv.status_label), style=style)


# -- banner -----------------------------------------------------------------------------


def banner() -> RenderableType:
    logo = Text()
    for i, row in enumerate(BANNER):
        if STATE.plain:
            logo.append(row)
        else:
            logo.append_text(gradient_text(row, GRAD_BRAND))
        if i < len(BANNER) - 1:
            logo.append("\n")
    side = Text()
    side.append("\n")
    side.append_text(gradient_text("mobil · cli", GRAD_HERO) if not STATE.plain else Text("mobil · cli"))
    side.append(f"  v{__version__}\n", style="muted")
    side.append(tr("Mi DIGI in the terminal") + "\n", style="bold")
    side.append(tr("usage · invoices · lines · top-ups") + "\n", style="digi.light")
    side.append(tr("unofficial client"), style="muted italic")
    grid = Table.grid(padding=(0, 3))
    grid.add_row(logo, side)
    return Padding(grid, (1, 2))


def render_banner(console: Console, _: Any = None) -> None:
    console.print(banner())


# -- errors ------------------------------------------------------------------------------


def render_error(console: Console, exc: DigiError) -> None:
    body = Text()
    body.append(exc.message, style="bold")
    if exc.hint:
        body.append("\n\n→ ", style="digi.accent")
        body.append(exc.hint)
    title = Text(
        f" ✗ {exc.code} · " + tr("exit {code}", code=exc.exit_code) + " ",
        style="badge.err" if not STATE.plain else "bold",
    )
    console.print(
        Panel(
            body,
            title=title,
            title_align="left",
            border_style="digi.red",
            box=box.ROUNDED if not STATE.plain else box.ASCII,
            padding=(1, 2),
        )
    )


# -- account, contracts and lines ----------------------------------------------------------


def render_account(console: Console, acc: Account) -> None:
    rows: list[tuple[str, Any]] = [
        (tr("Name"), acc.full_name or None),
        (tr("Username"), acc.username),
        (tr("Email"), acc.email),
        (tr("Contact phone"), fmt_phone(acc.phone_contact) if acc.phone_contact else None),
        (tr("Document"), acc.document),
        (tr("Customer ID"), acc.client_id),
        (tr("Account holder"), tr("yes") if acc.is_titular else (tr("no") if acc.is_titular is False else None)),
        (
            tr("Marketing communications"),
            tr("accepted")
            if acc.commercial_communications
            else (tr("declined") if acc.commercial_communications is False else None),
        ),
    ]
    hello = gradient_text(tr("Hello, {name}", name=acc.name or acc.username or tr("customer")), GRAD_BRAND)
    console.print(card(Group(hello, Text(""), kv_grid(rows)), tr("My account"), tr("queried {time}", time=now_hm())))


def render_lines(console: Console, lines: list[Line], numbers: list[int] | None = None) -> None:
    """``numbers`` keeps the ``#`` of each line in the full list when ``lines`` is filtered."""
    if not lines:
        console.print(card(Text(tr("There are no lines in this account."), style="muted"), tr("Lines")))
        return
    t = table(
        ("#", {"style": "muted", "justify": "right"}),
        (tr("Type"), {"no_wrap": True}),
        (tr("Number / ID"), {"style": "digi.accent", "no_wrap": True}),
        (tr("Name"), {"style": "bold"}),
        (tr("Product"), {}),
        (tr("Contract"), {"style": "muted"}),
    )
    for i, ln in zip(numbers or range(1, len(lines) + 1), lines, strict=True):
        ident = fmt_phone(ln.msisdn) if ln.msisdn else ln.id
        t.add_row(str(i), line_badges(ln), ident, ln.alias or "—", ln.product or "—", ln.contract_id or "—")
    console.print(card(t, tr("Your lines · {n}", n=len(lines)), tr("use the number, the alias or the # as LINE")))


def render_contracts(console: Console, contracts: list[Contract]) -> None:
    root = Tree(Text(tr("Your DIGI account"), style="digi.title"), guide_style="digi.border")
    for c in contracts:
        label = Text()
        label.append(contract_title(c), style="bold")
        label.append(f"  id {c.id}", style="muted")
        if c.is_prepaid:
            label.append("  ")
            label.append_text(badge(f" {tr('PREPAID')} ", "badge.prepaid"))
        if c.status:
            label.append(f"  {c.status}", style="muted")
        node = root.add(label)
        for ln in c.lines:
            row = Text()
            row.append_text(line_badges(ln))
            row.append("  ")
            row.append(fmt_phone(ln.msisdn) if ln.msisdn else f"id {ln.id}", style="digi.accent")
            if ln.alias:
                row.append(f"  {ln.alias}", style="bold")
            if ln.product:
                row.append(f"  · {ln.product}", style="muted")
            node.add(row)
        if not c.lines:
            node.add(Text(tr("no products"), style="muted"))
    console.print(card(root, tr("Contracts · {n}", n=len(contracts)), tr("queried {time}", time=now_hm())))


# -- usage ---------------------------------------------------------------------------------


def _line_header(line: Line) -> Text:
    t = line_badges(line)
    t.append("  ")
    t.append(fmt_phone(line.msisdn) if line.msisdn else f"id {line.id}", style="digi.accent")
    if line.alias or line.product:
        t.append(f"  {line.alias or line.product}", style="bold")
    return t


def _allowance_amount(x: float | None, unit: str) -> str:
    return fmt_gb(x) if unit == "GB" else f"{fmt_num(x)} {tr(unit)}"


def allowances_grid(allowances: list[Allowance]) -> Table:
    """Breakdown by data, calls and SMS: what is left of each, or ``Unlimited``, grouped by bundle."""
    g = Table.grid(padding=(0, 2))
    g.add_column(style="label")
    g.add_column()
    previous_bundle = (None, None)
    for a in allowances:
        bundle = (a.bundle, a.bundle_end)
        if bundle != previous_bundle and (a.bundle or a.bundle_end):
            until = tr("until {date}", date=fmt_date(a.bundle_end)) if a.bundle_end else ""
            g.add_row(Text(a.bundle or tr("Bundle"), style="bold"), Text(until, style="muted"))
        previous_bundle = bundle
        value = Text()
        if a.unlimited:
            value.append(tr("Unlimited"), style="ok")
            if a.used:
                value.append(" · " + tr("{amount} used", amount=_allowance_amount(a.used, a.unit)), style="muted")
        elif a.unit == "GB":
            value.append(fmt_gb(a.remaining), style="bold")
            value.append(f" / {fmt_gb(a.total)}", style="muted")
        else:
            value.append(fmt_num(a.remaining), style="bold")
            value.append(f" / {fmt_num(a.total)} {tr(a.unit)}", style="muted")
        label = tr(a.label)
        g.add_row(Text(f"  {label}" if a.bundle or a.bundle_end else label), value)
    return g


def quick_summary(u: Usage) -> str:
    parts = [tr("Unlimited data") if u.unlimited else fmt_gb(u.available_gb)]
    if u.days_left is not None:
        parts.append(ntr("{n} day left", "{n} days left", u.days_left))
    if u.line.is_prepaid and u.balance_eur is not None:
        parts.append(tr("{amount} balance", amount=fmt_eur(u.balance_eur)))
    return " · ".join(parts)


def _usage_headline(u: Usage) -> Text:
    hero = Text()
    if u.unlimited:
        hero.append_text(gradient_text("∞  " + tr("Unlimited data"), GRAD_HERO))
    else:
        hero.append_text(gradient_text(fmt_gb(u.available_gb), GRAD_HERO))
        hero.append("  " + tr("available"), style="muted")
        if u.total_gb:
            hero.append("  " + tr("of {total}", total=fmt_gb(u.total_gb)), style="muted")
    return hero


def _usage_advice(u: Usage) -> list[Text]:
    notes: list[Text] = []
    if u.daily_gb is not None:
        notes.append(
            Text.assemble(
                (tr("Daily budget") + "   ", "label"), (tr("{amount}/day", amount=fmt_gb(u.daily_gb)), "bold")
            )
        )
    remaining = u.available_gb
    if remaining is not None:
        if remaining < 1:
            notes.append(Text("! " + tr("Less than 1 GB left."), style="warn"))
        elapsed = u.period_elapsed
        if elapsed is not None and 0 < elapsed < 1 and u.total_gb:
            used = round(100 * (1 - remaining / u.total_gb))
            if used > round(100 * elapsed):
                notes.append(
                    Text(
                        "! "
                        + tr(
                            "{used}% of data used in {elapsed}% of the period.", used=used, elapsed=round(100 * elapsed)
                        ),
                        style="warn",
                    )
                )
    if u.line.is_prepaid and u.days_left == 1:
        notes.append(Text("! " + tr("Your bundle ends tomorrow."), style="warn"))
    return notes


def usage_summary(u: Usage, width: int) -> Group:
    """The same at-a-glance figures in both Home views."""
    hero = _usage_headline(u)
    parts: list[RenderableType] = [hero]
    if u.available_gb is not None and u.total_gb:
        fraction = u.available_gb / u.total_gb
        parts.append(Text.assemble(bar(fraction, GRAD_PRODUCT, min(30, max(6, width - 14))), f"  {fraction:.0%}"))
    dates = []
    if u.billing_end:
        label = tr("Bundle ends") if u.line.is_prepaid else tr("Period ends")
        dates.append(f"{label}  {fmt_date(u.billing_end, False)}")
    if u.days_left is not None:
        dates.append(ntr("{n} day left", "{n} days left", u.days_left))
    if dates:
        parts.append(Text(" · ".join(dates), style="muted"))
    if u.line.is_prepaid:
        parts.append(Text.assemble((tr("Balance") + "   ", "label"), (fmt_eur(u.balance_eur), "digi.accent")))
    spent = sum(u.extra_charges_eur.values())
    if spent > 0:
        parts.append(Text(f"! {tr('Outside plan')}   {fmt_eur(spent)}", style="warn"))
    parts.extend(_usage_advice(u))
    if u.is_blocked:
        parts.append(Text(tr("Line blocked"), style="err"))
    return Group(*parts)


def usage_body(u: Usage, bar_width: int = BAR_WIDTH, *, stacked: bool = False) -> Group:
    width = bar_width
    parts: list[RenderableType] = [_line_header(u.line), Text(""), _usage_headline(u), *_usage_advice(u), Text("")]

    # Gauges per bucket
    if u.buckets:
        g = Table.grid(padding=(0, 2))
        g.add_column(style="label", no_wrap=True, min_width=10)
        g.add_column(no_wrap=True)
        g.add_column(justify="right", no_wrap=True)
        g.add_column(justify="right", style="muted", no_wrap=True)
        for b in u.buckets:
            stops = BUCKET_GRADIENTS.get(b.kind, GRAD_PRODUCT)
            value = Text()
            value.append(fmt_gb(b.remaining_gb if b.measured else None), style="bold")
            value.append(f" / {fmt_gb(b.total_gb)}", style="muted")
            gauge = bar(b.percent_left / 100, stops, width) if b.measured else Text("—")
            percent = f"{b.percent_left:.0f} %" if b.measured else ""
            if stacked:
                parts.append(Text.assemble((tr(b.label) + "  ", "label"), value))
                parts.append(Text.assemble(gauge, "  " + percent))
            else:
                g.add_row(tr(b.label), gauge, value, percent)
        if not stacked:
            parts.append(g)
    elif not u.unlimited:
        parts.append(Text(tr("DIGI returned no data buckets for this line."), style="muted"))

    # Billing period
    if u.billing_start and u.billing_end:
        parts.append(Text(""))
        per = Text(tr("Period") + "  ", style="label")
        if u.period_elapsed is not None:
            per.append_text(bar(u.period_elapsed, GRAD_TIME, width))
        per.append("\n" if stacked else "  ")
        per.append(f"{fmt_date(u.billing_start, False)} → {fmt_date(u.billing_end, False)}", style="muted")
        if u.days_left is not None:
            per.append(" · " + ntr("{n} day left", "{n} days left", u.days_left), style="muted")
        parts.append(per)

    # National data alone only repeats the headline figure (postpaid and unlimited lines).
    if any(a.measure != "data" or a.category != "NATIONAL" for a in u.allowances):
        parts.append(Text(""))
        parts.append(allowances_grid(u.allowances))

    extras: list[tuple[str, Any]] = []
    if u.billing_end and not u.billing_start:
        left = " · " + ntr("{n} day left", "{n} days left", u.days_left) if u.days_left is not None else ""
        extras.append(
            (tr("Bundle ends") if u.line.is_prepaid else tr("Period ends"), Text(f"{fmt_date(u.billing_end)}{left}"))
        )
    if u.line.is_prepaid or u.balance_eur:
        extras.append((tr("Balance"), Text(fmt_eur(u.balance_eur), style="digi.accent")))
    spent = sum(v for v in u.extra_charges_eur.values() if v)
    if u.extra_charges_eur:
        style = "warn" if spent > 0 else "ok"
        detail = ", ".join(f"{k} {fmt_eur(v)}" for k, v in u.extra_charges_eur.items() if v) or tr("none")
        extras.append(
            (tr("Outside plan"), Text(("! " if spent > 0 else "") + f"{fmt_eur(spent)}  ({detail})", style=style))
        )
    if u.is_blocked:
        extras.append((tr("Status"), Text(tr("Line blocked"), style="err")))
    if extras:
        parts.append(Text(""))
        parts.append(kv_grid(extras))
    return Group(*parts)


def render_usage(console: Console, u: Usage) -> None:
    console.print(card(usage_body(u), tr("Usage"), tr("DIGI data · queried {time}", time=now_hm())))


# -- invoices --------------------------------------------------------------------------------


def render_invoices(console: Console, data: dict[str, Any]) -> None:
    invoices: list[Invoice] = data["invoices"]
    contract: Contract = data["contract"]
    if not invoices:
        console.print(card(Text(tr("There are no invoices for this contract yet."), style="muted"), tr("Invoices")))
        return
    t = table(
        (tr("Date"), {"no_wrap": True}),
        (tr("Invoice"), {"style": "muted", "no_wrap": True}),
        (tr("Amount"), {"justify": "right", "style": "bold", "no_wrap": True}),
        (tr("Status"), {"no_wrap": True}),
        ("PDF", {"justify": "center"}),
    )
    for inv in invoices:
        t.add_row(
            fmt_date(inv.date),
            inv.id or "—",
            fmt_eur(inv.amount_eur),
            invoice_status(inv),
            Text("✓", style="ok") if inv.has_pdf else Text("—", style="muted"),
        )
    amounts = [i.amount_eur for i in reversed(invoices) if i.amount_eur is not None][-12:]
    footer = Text()
    if amounts:
        footer.append(tr("Trend") + " ", style="label")
        footer.append_text(sparkline(amounts))
        avg = tr("avg {avg} · max {max}", avg=fmt_eur(sum(amounts) / len(amounts)), max=fmt_eur(max(amounts)))
        footer.append(f"   {avg}", style="muted")
    pending = [i for i in invoices if i.pending]
    if pending:
        footer.append("\n" + tr("{n} pending payment(s)", n=len(pending)), style="err")
    console.print(
        card(
            Group(t, footer),
            tr("Invoices · {contract}", contract=contract_title(contract)),
            ntr("{n} invoice", "{n} invoices", len(invoices)),
        )
    )


def render_invoice(console: Console, data: dict[str, Any]) -> None:
    inv: Invoice = data["invoice"]
    rows = [
        (tr("Date"), fmt_date(inv.date)),
        (tr("Invoice"), inv.id),
        (tr("Amount"), Text(fmt_eur(inv.amount_eur), style="digi.accent")),
        (tr("Status"), invoice_status(inv)),
        # Without an ID, `invoices download` takes the latest invoice of the contract: this one.
        (
            "PDF",
            tr("available · digi invoices download -c {contract}", contract=data["contract"].id)
            if inv.has_pdf
            else None,
        ),
    ]
    if inv.detail_urls:
        rows.append((tr("Usage breakdown"), f"{len(inv.detail_urls)} PDF · --details"))
    console.print(card(kv_grid(rows), tr("Latest invoice · {contract}", contract=contract_title(data["contract"]))))


def render_estimated(console: Console, data: dict[str, Any]) -> None:
    est: EstimatedInvoice = data["estimate"]
    amount = Text()
    amount.append_text(gradient_text(fmt_eur(est.amount_eur), GRAD_BRAND))
    amount.append("  " + tr("estimated"), style="muted")
    rows = [
        (
            tr("Period"),
            f"{fmt_date(est.period_start)} → {fmt_date(est.period_end)}" if est.period_start else None,
        ),
        (tr("Expected issue date"), fmt_date(est.issue_date) if est.issue_date else None),
    ]
    body = Group(
        amount,
        Text(""),
        kv_grid(rows),
        Text(""),
        Text(tr("This is a DIGI estimate and may change."), style="muted"),
    )
    console.print(card(body, tr("Next invoice · {contract}", contract=contract_title(data["contract"]))))


# -- top-ups ---------------------------------------------------------------------------------


def render_recharges(console: Console, data: dict[str, Any]) -> None:
    items: list[Recharge] = data["recharges"]
    if not items:
        console.print(card(Text(tr("There are no top-ups in the period."), style="muted"), tr("Top-ups")))
        return
    t = table(
        (tr("Date"), {"no_wrap": True}),
        (tr("Line"), {"style": "digi.accent"}),
        (tr("Amount"), {"justify": "right", "style": "bold"}),
        (tr("Method"), {"style": "muted"}),
    )
    for r in items:
        method = tr(r.method) if r.method else "—"
        t.add_row(fmt_date(r.date), fmt_phone(r.msisdn) if r.msisdn else "—", fmt_eur(r.amount_eur), method)
    total = sum(r.amount_eur or 0 for r in items)
    title = data.get("title") or tr("Top-ups")
    console.print(card(Group(t, Text(tr("Total {amount}", amount=fmt_eur(total)), style="muted")), title))


# -- services, PUK, fiber ------------------------------------------------------------------


def render_services(console: Console, data: dict[str, Any]) -> None:
    services: list[Service] = data["services"]
    t = table((tr("Service"), {"style": "bold"}), (tr("Status"), {"no_wrap": True}))
    for s in services:
        t.add_row(tr(s.label), status_dot(s.active))
    body: RenderableType = t if services else Text(tr("DIGI returned no services for this line."), style="muted")
    console.print(card(Group(_line_header(data["line"]), Text(""), body), tr("Line services")))


def render_puk(console: Console, data: dict[str, Any]) -> None:
    puk = data["puk"]
    value = (
        Text(puk, style="digi.accent")
        if data["revealed"]
        else Text(puk + "   " + tr("(--reveal to show it)"), style="muted")
    )
    body = Group(_line_header(data["line"]), Text(""), kv_grid([("PUK", value)]))
    console.print(card(body, tr("PUK code")))


def render_fiber(console: Console, f: Fiber) -> None:
    rows = [
        (tr("Speed"), Text(f.speed, style="digi.accent") if f.speed else None),
        (tr("Status"), f.status),
        (tr("Address"), f.address),
        ("Router", f.router_model),
        (tr("Serial number"), f.router_serial),
        ("Wi-Fi", f.wifi_ssid),
    ]
    console.print(
        card(Group(_line_header(f.line), Text(""), kv_grid(rows)), tr("Fiber"), tr("queried {time}", time=now_hm()))
    )


def render_notifications(console: Console, items: list[Notification]) -> None:
    if not items:
        console.print(card(Text(tr("You have no notifications."), style="muted"), tr("Notifications")))
        return
    rows: list[RenderableType] = []
    for n in items:
        head = Text()
        head.append("● " if n.read is False else "○ ", style="digi.cyan" if n.read is False else "muted")
        head.append(n.title or tr("(untitled)"), style="bold")
        if n.date:
            head.append(f"  {fmt_date(n.date)}", style="muted")
        rows.append(head)
        if n.body:
            rows.append(Padding(Text(n.body[:240], style="muted"), (0, 0, 1, 2)))
    unread = sum(1 for n in items if n.read is False)
    console.print(card(Group(*rows), tr("Notifications · {n} unread", n=unread)))


# -- home dashboard -----------------------------------------------------------------------


def render_home(console: Console, data: dict[str, Any]) -> None:
    console.print(banner())
    acc: Account | None = data.get("account")
    name = acc.name if acc and acc.name else None
    hello = gradient_text(tr("Hello, {name}", name=name) if name else tr("Hello"), GRAD_BRAND)
    counts = tr(
        "{products} products · {contracts} contract(s)", products=len(data["lines"]), contracts=len(data["contracts"])
    )
    sub = Text(f"  {counts} · {now_hm()}", style="muted")
    console.print(Padding(Group(Text.assemble(hello, sub)), (0, 2, 1, 2)))

    console.print(home_cards(data, console.width))
    console.print(Text("  " + tr("digi --help to see all commands"), style="muted"))


def home_cards(data: dict[str, Any], width: int) -> Group:
    """Stack summaries on smaller screens. Keep balances and warnings beside their own line."""
    parts: list[RenderableType] = []
    usages: list[Usage] = data["usages"]
    if usages:
        per_row = 2 if width >= 106 and len(usages) > 1 else 1
        grid = Table.grid(expand=True, padding=(0, 1))
        for _ in range(per_row):
            grid.add_column(ratio=1)
        for i in range(0, len(usages), per_row):
            row: list[RenderableType] = []
            for u in usages[i : i + per_row]:
                title = Text.assemble(" ", _line_header(u.line), " ")
                row.append(
                    Panel(
                        usage_summary(u, width // per_row),
                        title=title,
                        title_align="left",
                        border_style="digi.border",
                        box=box.ASCII if STATE.plain else box.ROUNDED,
                        padding=(0, 2),
                    )
                )
            grid.add_row(*row, *[Text("") for _ in range(per_row - len(row))])
        parts.append(grid)

    for ct in data["contracts"]:
        rows: list[RenderableType] = []
        estimate = data["estimates"].get(ct.id)
        if estimate is not None:
            rows.append(
                Text.assemble(
                    (tr("Next invoice (estimate)") + "  ", "label"),
                    (fmt_eur(estimate.amount_eur), "digi.accent"),
                    ("  " + fmt_date(estimate.issue_date) if estimate.issue_date else "", "muted"),
                )
            )
        invoices = data["invoices"].get(ct.id, [])
        if invoices:
            last = invoices[0]
            rows.append(
                Text.assemble(
                    (tr("Latest invoice") + "  ", "label"),
                    (fmt_date(last.date) + "  ", "muted"),
                    (fmt_eur(last.amount_eur) + "  ", "bold"),
                    invoice_status(last),
                )
            )
            pending = sum(inv.pending for inv in invoices)
            if pending:
                note = ntr("{n} invoice pending payment", "{n} invoices pending payment", pending)
                rows.append(Text("! " + note, style="err"))
        if rows:
            parts.append(card(Group(*rows), f"{tr('Billing')} · {contract_title(ct)}"))

    others = [ln for ln in data["lines"] if ln.kind != "mobile"]
    if others:
        products = Text()
        for i, ln in enumerate(others):
            if i:
                products.append("   ")
            products.append_text(line_badges(ln))
            products.append(f" {ln.alias or ln.product or ln.id}", style="bold")
        parts.append(card(products, tr("Other products")))

    for warning in data["warnings"]:
        parts.append(Text(f"  ! {warning}", style="warn"))
    return Group(*parts)


# -- auth, doctor, config, theme ---------------------------------------------------------


def render_auth_status(console: Console, d: dict[str, Any], *, expires_with_bearer: bool = False) -> None:
    env = d.get("source") == "env"
    if not d.get("logged_in"):
        rejected = d.get("verified") is False  # `--check` asked DIGI and it said no
        body = Group(
            Text(tr("DIGI did not accept the session") if rejected else tr("No valid session"), style="err"),
            Text(""),
            Text("→ " + tr("set a new DIGI_TOKEN") if env else "→ digi auth login", style="digi.accent"),
        )
        console.print(card(body, tr("Session")))
        return
    # Offline unless `--check`: without it this only reads the saved session, so it does not claim DIGI accepts it.
    minutes = d.get("expires_in_minutes")
    verified = d.get("verified") is True
    origin = tr("session from DIGI_TOKEN") if env else tr("saved session")
    checked = (" · " + tr("DIGI accepts it"), "ok") if verified else (" · " + tr("not checked with DIGI"), "muted")
    status = Text.assemble(("● ", "ok"), (origin, "ok"), checked)
    if minutes is None:
        expires = Text(tr("unknown (DIGI's token does not say)"), style="muted")
    else:
        stops = [PALETTE["red"], PALETTE["orange"], PALETTE["green"]]
        fraction = session_left_fraction(minutes, expires_with_bearer=expires_with_bearer)
        expires = Text.assemble(bar(fraction, stops, 20), f"  {fmt_time_left(minutes)}")
    rows = [
        (tr("Status"), status),
        (tr("Expires"), expires),
        (tr("Source"), d.get("source")),
        ("uuid", d.get("uuid")),
        ("Token", d.get("token")),
        ("Cookies", ", ".join(d.get("cookies") or []) or None),
        (tr("Imported"), d.get("imported_at")),
    ]
    if not verified:
        ask = Text.assemble(
            ("digi auth status --check", "digi.accent"), (" " + tr("asks DIGI if it still works"), "muted")
        )
        rows.append((tr("Check"), ask))
    console.print(card(kv_grid(rows), tr("Mi DIGI session"), tr("the token is never shown in full")))


def render_doctor(console: Console, checks: list[dict[str, Any]]) -> None:
    t = Table.grid(padding=(0, 2))
    t.add_column(no_wrap=True)
    t.add_column(style="bold", no_wrap=True)
    t.add_column(style="muted")
    icons = {"ok": ("✓", "ok"), "warn": ("!", "warn"), "fail": ("✗", "err"), "skip": ("·", "muted")}
    for c in checks:
        icon, style = icons.get(c["status"], ("?", "muted"))
        t.add_row(Text(icon, style=style), tr(c["name"]), c.get("detail", ""))
    ok = all(c["status"] in {"ok", "skip"} for c in checks)
    console.print(card(t, "digi doctor", tr("all good") if ok else tr("check the warnings")))


def render_config(console: Console, d: dict[str, Any]) -> None:
    rows: list[tuple[str, RenderableType | str | None]] = []
    for k, v in d["settings"].items():
        if k == "language" and v:
            v = f"{v} ({i18n.LANGUAGES.get(str(v), '?')})"
        rows.append((k, str(v) if v is not None else None))
    rows.append((tr("directory"), d["path"]))
    console.print(card(kv_grid(rows), tr("Configuration")))


def render_theme(console: Console, _: Any = None) -> None:
    console.print(banner())
    sw = Table.grid(padding=(0, 1))
    for name, hexv in PALETTE.items():
        sw.add_row(Text("      ", style=Style(bgcolor=hexv)), Text(name, style="bold"), Text(hexv, style="muted"))
    gauges = Table.grid(padding=(0, 2))
    gauges.add_column(style="label")
    for label, stops, f in (
        (tr("Plan"), BUCKET_GRADIENTS["product"], 0.72),
        (tr("Rollover"), BUCKET_GRADIENTS["accumulated"], 0.9),
        (tr("Extra"), BUCKET_GRADIENTS["extra"], 0.35),
        (tr("Period"), GRAD_TIME, 0.55),
    ):
        gauges.add_row(label, bar(f, stops))
    badges = Text()
    for k, txt in KIND_BADGES.items():
        badges.append_text(badge(f" {tr(txt)} ", f"badge.{k}"))
        badges.append(" ")
    badges.append_text(badge(f" {tr('PREPAID')} ", "badge.prepaid"))
    console.print(
        Columns(
            [
                card(sw, tr("Palette")),
                card(
                    Group(gauges, Text(""), badges, Text(""), sparkline([18, 22, 19, 25, 21, 30, 27, 24])),
                    tr("Components"),
                ),
            ]
        )
    )
