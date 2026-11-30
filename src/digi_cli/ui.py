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

from digi_cli import __version__
from digi_cli.errors import DigiError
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

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
BAR_WIDTH = 30

# -- formatting ---------------------------------------------------------------------------


def fmt_num(x: float | None, decimals: int = 2) -> str:
    if x is None:
        return "—"
    if abs(x - round(x)) < 1e-9:
        return f"{round(x):,}"
    return f"{x:,.{decimals}f}".rstrip("0").rstrip(".")


def fmt_time_left(minutes: float) -> str:
    """Time until the session ends: minutes for DIGI's 15-minute sessions, hours or days for longer ones."""
    if minutes < 1:
        return "less than a minute"
    if round(minutes) < 60:
        return f"{round(minutes)} min"
    value, unit = (minutes / 60, "hour") if minutes < 1440 else (minutes / 1440, "day")
    n = fmt_num(value, 1)
    return f"{n} {unit}" if n == "1" else f"{n} {unit}s"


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
    return f"{sign}€{abs(x):,.2f}"


def fmt_date(iso: str | None, year: bool = True) -> str:
    if not iso:
        return "—"
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{MONTHS[d.month - 1]} {d.day}" + (f", {d.year}" if year else "")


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
    "mobile": " MOBILE ",
    "fiber": " FIBER ",
    "landline": " LANDLINE ",
    "tv": " TV ",
    "storage": " STORAGE ",
    "other": " OTHER ",
}


def badge(text: str, style: str) -> Text:
    out = Text()
    if STATE.plain:
        out.append(f"[{text.strip()}]")
    else:
        out.append(text, style=style)
    return out


def line_badges(line: Line) -> Text:
    t = badge(KIND_BADGES.get(line.kind, " OTHER "), f"badge.{line.kind}")
    if line.is_prepaid:
        t.append(" ")
        t.append_text(badge(" PREPAID ", "badge.prepaid"))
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
        return Text("? unknown", style="muted")
    if STATE.plain:
        return Text("[x] active" if active else "[ ] inactive")
    return Text("● active", style="ok") if active else Text("○ inactive", style="muted")


INVOICE_STATUS_STYLE = {
    "paid": "ok",
    "unpaid": "err",
    "partiallypayed": "warn",
    "partiallypaid": "warn",
    "nextpayment": "digi.cyan",
}


def invoice_status(inv: Invoice) -> Text:
    style = INVOICE_STATUS_STYLE.get((inv.status or "").lower(), "muted")
    return Text(("● " if not STATE.plain else "") + inv.status_label, style=style)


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
    side.append("Your Mi DIGI in the terminal\n", style="bold")
    side.append("usage · invoices · lines · top-ups\n", style="digi.light")
    side.append("unofficial client", style="muted italic")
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
    title = Text(f" ✗ {exc.code} · exit {exc.exit_code} ", style="badge.err" if not STATE.plain else "bold")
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
        ("Name", acc.full_name or None),
        ("Username", acc.username),
        ("Email", acc.email),
        ("Contact phone", fmt_phone(acc.phone_contact) if acc.phone_contact else None),
        ("Document", acc.document),
        ("Customer ID", acc.client_id),
        ("Account holder", "yes" if acc.is_titular else ("no" if acc.is_titular is False else None)),
        (
            "Marketing communications",
            "accepted"
            if acc.commercial_communications
            else ("declined" if acc.commercial_communications is False else None),
        ),
    ]
    hello = gradient_text(f"Hello, {acc.name or acc.username or 'customer'}", GRAD_BRAND)
    console.print(card(Group(hello, Text(""), kv_grid(rows)), "My account", f"queried {now_hm()}"))


def render_lines(console: Console, lines: list[Line], numbers: list[int] | None = None) -> None:
    """``numbers`` keeps the ``#`` of each line in the full list when ``lines`` is filtered."""
    if not lines:
        console.print(card(Text("There are no lines in this account.", style="muted"), "Lines"))
        return
    t = table(
        ("#", {"style": "muted", "justify": "right"}),
        ("Type", {"no_wrap": True}),
        ("Number / ID", {"style": "digi.accent", "no_wrap": True}),
        ("Name", {"style": "bold"}),
        ("Product", {}),
        ("Contract", {"style": "muted"}),
    )
    for i, ln in zip(numbers or range(1, len(lines) + 1), lines, strict=True):
        ident = fmt_phone(ln.msisdn) if ln.msisdn else ln.id
        t.add_row(str(i), line_badges(ln), ident, ln.alias or "—", ln.product or "—", ln.contract_id or "—")
    console.print(card(t, f"Your lines · {len(lines)}", "use the number, the alias or the # as LINE"))


def render_contracts(console: Console, contracts: list[Contract]) -> None:
    root = Tree(Text("Your DIGI account", style="digi.title"), guide_style="digi.border")
    for c in contracts:
        label = Text()
        label.append(c.title, style="bold")
        label.append(f"  id {c.id}", style="muted")
        if c.is_prepaid:
            label.append("  ")
            label.append_text(badge(" PREPAID ", "badge.prepaid"))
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
            node.add(Text("no products", style="muted"))
    console.print(card(root, f"Contracts · {len(contracts)}", f"queried {now_hm()}"))


# -- usage ---------------------------------------------------------------------------------


def _line_header(line: Line) -> Text:
    t = line_badges(line)
    t.append("  ")
    t.append(fmt_phone(line.msisdn) if line.msisdn else f"id {line.id}", style="digi.accent")
    if line.alias or line.product:
        t.append(f"  {line.alias or line.product}", style="bold")
    return t


def _allowance_amount(x: float | None, unit: str) -> str:
    return fmt_gb(x) if unit == "GB" else f"{fmt_num(x)} {unit}"


def allowances_grid(allowances: list[Allowance]) -> Table:
    """Breakdown by data, calls and SMS: what is left of each, or ``Unlimited``, grouped by bundle."""
    g = Table.grid(padding=(0, 2))
    g.add_column(style="label", no_wrap=True, min_width=10)
    g.add_column(no_wrap=True)
    previous_bundle = (None, None)
    for a in allowances:
        bundle = (a.bundle, a.bundle_end)
        if bundle != previous_bundle and (a.bundle or a.bundle_end):
            until = f"until {fmt_date(a.bundle_end)}" if a.bundle_end else ""
            g.add_row(Text(a.bundle or "Bundle", style="bold"), Text(until, style="muted"))
        previous_bundle = bundle
        value = Text()
        if a.unlimited:
            value.append("Unlimited", style="ok")
            if a.used:
                value.append(f" · {_allowance_amount(a.used, a.unit)} used", style="muted")
        elif a.unit == "GB":
            value.append(fmt_gb(a.remaining), style="bold")
            value.append(f" / {fmt_gb(a.total)}", style="muted")
        else:
            value.append(fmt_num(a.remaining), style="bold")
            value.append(f" / {fmt_num(a.total)} {a.unit}", style="muted")
        g.add_row(Text(f"  {a.label}" if a.bundle or a.bundle_end else a.label), value)
    return g


def usage_body(u: Usage, compact: bool = False, bar_width: int | None = None) -> Group:
    width = bar_width or (16 if compact else BAR_WIDTH)
    parts: list[RenderableType] = [_line_header(u.line), Text("")]

    # Headline figure
    hero = Text()
    if u.unlimited:
        hero.append_text(gradient_text("∞  Unlimited data", GRAD_HERO))
    else:
        hero.append_text(gradient_text(fmt_gb(u.remaining_gb), GRAD_HERO))
        hero.append("  available", style="muted")
        if u.total_gb:
            hero.append(f"  of {fmt_gb(u.total_gb)}", style="muted")
    parts.append(hero)
    parts.append(Text(""))

    # Gauges per bucket
    if u.buckets:
        g = Table.grid(padding=(0, 2))
        g.add_column(style="label", no_wrap=True, min_width=10)
        g.add_column(no_wrap=True)
        g.add_column(justify="right", no_wrap=True)
        if not compact:
            g.add_column(justify="right", style="muted", no_wrap=True)
        for b in u.buckets:
            stops = BUCKET_GRADIENTS.get(b.kind, GRAD_PRODUCT)
            value = Text()
            value.append(fmt_gb(b.remaining_gb), style="bold")
            value.append(f" / {fmt_gb(b.total_gb)}", style="muted")
            cells: list[RenderableType] = [
                b.label,
                bar(b.percent_left / 100, stops, width),
                value,
            ]
            if not compact:
                cells.append(f"{b.percent_left:.0f} %")
            g.add_row(*cells)
        parts.append(g)
    elif not u.unlimited:
        parts.append(Text("DIGI returned no data buckets for this line.", style="muted"))

    if compact:
        return Group(*parts)

    # Billing period
    if u.billing_start and u.billing_end:
        try:
            start, end = date.fromisoformat(u.billing_start), date.fromisoformat(u.billing_end)
            total = max((end - start).days, 1)
            elapsed = min(max((date.today() - start).days, 0), total)
            frac = elapsed / total
        except ValueError:
            frac = 0.0
        parts.append(Text(""))
        per = Table.grid(padding=(0, 2))
        per.add_column(style="label", no_wrap=True, min_width=10)
        per.add_column(no_wrap=True)
        per.add_column(no_wrap=True)
        left = f"{u.days_left} days left" if u.days_left is not None else ""
        per.add_row(
            "Period",
            bar(frac, GRAD_TIME, width),
            Text(
                f"{fmt_date(u.billing_start, False)} → {fmt_date(u.billing_end, False)} · {left}",
                style="muted",
            ),
        )
        parts.append(per)

    # National data alone only repeats the headline figure (postpaid and unlimited lines).
    if any(a.measure != "data" or a.category != "NATIONAL" for a in u.allowances):
        parts.append(Text(""))
        parts.append(allowances_grid(u.allowances))

    extras: list[tuple[str, Any]] = []
    if u.line.is_prepaid and u.billing_end and not u.billing_start:
        left = f" · {u.days_left} days left" if u.days_left is not None else ""
        extras.append(("Bundle ends", Text(f"{fmt_date(u.billing_end)}{left}")))
    if u.line.is_prepaid or u.balance_eur:
        extras.append(("Balance", Text(fmt_eur(u.balance_eur), style="digi.accent")))
    spent = sum(v for v in u.extra_charges_eur.values() if v)
    if u.extra_charges_eur:
        style = "warn" if spent > 0 else "ok"
        detail = ", ".join(f"{k} {fmt_eur(v)}" for k, v in u.extra_charges_eur.items() if v) or "none"
        extras.append(("Outside plan", Text(f"{fmt_eur(spent)}  ({detail})", style=style)))
    if u.is_blocked:
        extras.append(("Status", Text("Line blocked", style="err")))
    if extras:
        parts.append(Text(""))
        parts.append(kv_grid(extras))
    return Group(*parts)


def render_usage(console: Console, u: Usage) -> None:
    console.print(card(usage_body(u), "Usage", f"DIGI data · queried {now_hm()}"))


# -- invoices --------------------------------------------------------------------------------


def render_invoices(console: Console, data: dict[str, Any]) -> None:
    invoices: list[Invoice] = data["invoices"]
    contract: Contract = data["contract"]
    if not invoices:
        console.print(card(Text("There are no invoices for this contract yet.", style="muted"), "Invoices"))
        return
    t = table(
        ("Date", {"no_wrap": True}),
        ("Invoice", {"style": "muted", "no_wrap": True}),
        ("Amount", {"justify": "right", "style": "bold", "no_wrap": True}),
        ("Status", {"no_wrap": True}),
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
        footer.append("Trend ", style="label")
        footer.append_text(sparkline(amounts))
        footer.append(f"   avg {fmt_eur(sum(amounts) / len(amounts))}", style="muted")
        footer.append(f" · max {fmt_eur(max(amounts))}", style="muted")
    pending = [i for i in invoices if (i.status or "").lower() in {"unpaid", "partiallypayed", "partiallypaid"}]
    if pending:
        footer.append(f"\n{len(pending)} pending payment(s)", style="err")
    console.print(card(Group(t, footer), f"Invoices · {contract.title}", f"{len(invoices)} invoices"))


def render_invoice(console: Console, data: dict[str, Any]) -> None:
    inv: Invoice = data["invoice"]
    rows = [
        ("Date", fmt_date(inv.date)),
        ("Invoice", inv.id),
        ("Amount", Text(fmt_eur(inv.amount_eur), style="digi.accent")),
        ("Status", invoice_status(inv)),
        # Without an ID, `invoices download` takes the latest invoice of the contract: this one.
        ("PDF", f"available · digi invoices download -c {data['contract'].id}" if inv.has_pdf else None),
    ]
    if inv.detail_urls:
        rows.append(("Usage breakdown", f"{len(inv.detail_urls)} PDF · --details"))
    console.print(card(kv_grid(rows), f"Latest invoice · {data['contract'].title}"))


def render_estimated(console: Console, data: dict[str, Any]) -> None:
    est: EstimatedInvoice = data["estimate"]
    amount = Text()
    amount.append_text(gradient_text(fmt_eur(est.amount_eur), GRAD_BRAND))
    amount.append("  estimated", style="muted")
    rows = [
        (
            "Period",
            f"{fmt_date(est.period_start)} → {fmt_date(est.period_end)}" if est.period_start else None,
        ),
        ("Expected issue date", fmt_date(est.issue_date) if est.issue_date else None),
    ]
    body = Group(
        amount,
        Text(""),
        kv_grid(rows),
        Text(""),
        Text("This is a DIGI estimate and may change.", style="muted"),
    )
    console.print(card(body, f"Next invoice · {data['contract'].title}"))


# -- top-ups ---------------------------------------------------------------------------------


def render_recharges(console: Console, data: dict[str, Any]) -> None:
    items: list[Recharge] = data["recharges"]
    if not items:
        console.print(card(Text("There are no top-ups in the period.", style="muted"), "Top-ups"))
        return
    t = table(
        ("Date", {"no_wrap": True}),
        ("Line", {"style": "digi.accent"}),
        ("Amount", {"justify": "right", "style": "bold"}),
        ("Method", {"style": "muted"}),
    )
    for r in items:
        t.add_row(fmt_date(r.date), fmt_phone(r.msisdn) if r.msisdn else "—", fmt_eur(r.amount_eur), r.method or "—")
    total = sum(r.amount_eur or 0 for r in items)
    console.print(card(Group(t, Text(f"Total {fmt_eur(total)}", style="muted")), data.get("title", "Top-ups")))


# -- services, PUK, fiber ------------------------------------------------------------------


def render_services(console: Console, data: dict[str, Any]) -> None:
    services: list[Service] = data["services"]
    t = table(("Service", {"style": "bold"}), ("Status", {"no_wrap": True}))
    for s in services:
        t.add_row(s.label, status_dot(s.active))
    body: RenderableType = t if services else Text("DIGI returned no services for this line.", style="muted")
    console.print(card(Group(_line_header(data["line"]), Text(""), body), "Line services"))


def render_puk(console: Console, data: dict[str, Any]) -> None:
    puk = data["puk"]
    value = (
        Text(puk, style="digi.accent") if data["revealed"] else Text(puk + "   (--reveal to show it)", style="muted")
    )
    body = Group(_line_header(data["line"]), Text(""), kv_grid([("PUK", value)]))
    console.print(card(body, "PUK code"))


def render_fiber(console: Console, f: Fiber) -> None:
    rows = [
        ("Speed", Text(f.speed, style="digi.accent") if f.speed else None),
        ("Status", f.status),
        ("Address", f.address),
        ("Router", f.router_model),
        ("Serial number", f.router_serial),
        ("Wi-Fi", f.wifi_ssid),
    ]
    console.print(card(Group(_line_header(f.line), Text(""), kv_grid(rows)), "Fiber", f"queried {now_hm()}"))


def render_notifications(console: Console, items: list[Notification]) -> None:
    if not items:
        console.print(card(Text("You have no notifications.", style="muted"), "Notifications"))
        return
    rows: list[RenderableType] = []
    for n in items:
        head = Text()
        head.append("● " if n.read is False else "○ ", style="digi.cyan" if n.read is False else "muted")
        head.append(n.title or "(untitled)", style="bold")
        if n.date:
            head.append(f"  {fmt_date(n.date)}", style="muted")
        rows.append(head)
        if n.body:
            rows.append(Padding(Text(n.body[:240], style="muted"), (0, 0, 1, 2)))
    unread = sum(1 for n in items if n.read is False)
    console.print(card(Group(*rows), f"Notifications · {unread} unread"))


# -- home dashboard -----------------------------------------------------------------------


def render_home(console: Console, data: dict[str, Any]) -> None:
    console.print(banner())
    acc: Account | None = data.get("account")
    name = acc.name if acc and acc.name else None
    hello = gradient_text(f"Hello{', ' + name if name else ''}", GRAD_BRAND)
    sub = Text(f"  {len(data['lines'])} products · {len(data['contracts'])} contract(s) · {now_hm()}", style="muted")
    console.print(Padding(Group(Text.assemble(hello, sub)), (0, 2, 1, 2)))

    usages: list[Usage] = data.get("usages", [])
    if usages:
        cards = [card(usage_body(u, compact=True), None) for u in usages]
        per_row = 2 if console.width >= 110 and len(cards) > 1 else 1
        if per_row == 1:
            for c in cards:
                console.print(c)
        else:
            grid = Table.grid(expand=True, padding=(0, 1))
            for _ in range(per_row):
                grid.add_column(ratio=1)
            for i in range(0, len(cards), per_row):
                row: list[RenderableType] = list(cards[i : i + per_row])
                row += [Text("")] * (per_row - len(row))
                grid.add_row(*row)
            console.print(grid)

    others = [ln for ln in data["lines"] if ln.kind != "mobile"]
    if others:
        row = Text()
        for i, ln in enumerate(others):
            if i:
                row.append("   ")
            row.append_text(line_badges(ln))
            row.append(f" {ln.alias or ln.product or ln.id}", style="bold")
        console.print(card(row, "Other products"))

    bills = data.get("invoices", [])
    if bills:
        t = table(
            ("Contract", {"style": "bold"}),
            ("Latest invoice", {"no_wrap": True}),
            ("Amount", {"justify": "right", "style": "bold"}),
            ("Status", {}),
        )
        for c, inv in bills:
            t.add_row(c.title, fmt_date(inv.date), fmt_eur(inv.amount_eur), invoice_status(inv))
        console.print(card(t, "Billing"))

    for warning in data.get("warnings", []):
        console.print(Text(f"  ! {warning}", style="warn"))
    console.print(Text("  digi --help to see all commands", style="muted"))


# -- auth, doctor, config, theme ---------------------------------------------------------


def render_auth_status(console: Console, d: dict[str, Any], *, expires_with_bearer: bool = False) -> None:
    env = d.get("source") == "env"
    if not d.get("logged_in"):
        rejected = d.get("verified") is False  # `--check` asked DIGI and it said no
        body = Group(
            Text("DIGI did not accept the session" if rejected else "No valid session", style="err"),
            Text(""),
            Text("→ set a new DIGI_TOKEN" if env else "→ digi auth login", style="digi.accent"),
        )
        console.print(card(body, "Session"))
        return
    # Offline unless `--check`: without it this only reads the saved session, so it does not claim DIGI accepts it.
    minutes = d.get("expires_in_minutes")
    verified = d.get("verified") is True
    origin = "session from DIGI_TOKEN" if env else "saved session"
    checked = (" · DIGI accepts it", "ok") if verified else (" · not checked with DIGI", "muted")
    status = Text.assemble(("● ", "ok"), (origin, "ok"), checked)
    if minutes is None:
        expires = Text("unknown (DIGI's token does not say)", style="muted")
    else:
        stops = [PALETTE["red"], PALETTE["orange"], PALETTE["green"]]
        fraction = session_left_fraction(minutes, expires_with_bearer=expires_with_bearer)
        expires = Text.assemble(bar(fraction, stops, 20), f"  {fmt_time_left(minutes)}")
    rows = [
        ("Status", status),
        ("Expires", expires),
        ("Source", d.get("source")),
        ("uuid", d.get("uuid")),
        ("Token", d.get("token")),
        ("Cookies", ", ".join(d.get("cookies") or []) or None),
        ("Imported", d.get("imported_at")),
    ]
    if not verified:
        ask = Text.assemble(("digi auth status --check", "digi.accent"), (" asks DIGI if it still works", "muted"))
        rows.append(("Check", ask))
    console.print(card(kv_grid(rows), "Mi DIGI session", "the token is never shown in full"))


def render_doctor(console: Console, checks: list[dict[str, Any]]) -> None:
    t = Table.grid(padding=(0, 2))
    t.add_column(no_wrap=True)
    t.add_column(style="bold", no_wrap=True)
    t.add_column(style="muted")
    icons = {"ok": ("✓", "ok"), "warn": ("!", "warn"), "fail": ("✗", "err"), "skip": ("·", "muted")}
    for c in checks:
        icon, style = icons.get(c["status"], ("?", "muted"))
        t.add_row(Text(icon, style=style), c["name"], c.get("detail", ""))
    ok = all(c["status"] in {"ok", "skip"} for c in checks)
    console.print(card(t, "digi doctor", "all good" if ok else "check the warnings"))


def render_config(console: Console, d: dict[str, Any]) -> None:
    rows = [(k, str(v) if v is not None else None) for k, v in d["settings"].items()]
    rows.append(("directory", d["path"]))
    console.print(card(kv_grid(rows), "Configuration"))


def render_theme(console: Console, _: Any = None) -> None:
    console.print(banner())
    sw = Table.grid(padding=(0, 1))
    for name, hexv in PALETTE.items():
        sw.add_row(Text("      ", style=Style(bgcolor=hexv)), Text(name, style="bold"), Text(hexv, style="muted"))
    gauges = Table.grid(padding=(0, 2))
    gauges.add_column(style="label")
    for label, stops, f in (
        ("Plan", BUCKET_GRADIENTS["product"], 0.72),
        ("Rollover", BUCKET_GRADIENTS["accumulated"], 0.9),
        ("Extra", BUCKET_GRADIENTS["extra"], 0.35),
        ("Period", GRAD_TIME, 0.55),
    ):
        gauges.add_row(label, bar(f, stops))
    badges = Text()
    for k, txt in KIND_BADGES.items():
        badges.append_text(badge(txt, f"badge.{k}"))
        badges.append(" ")
    badges.append_text(badge(" PREPAID ", "badge.prepaid"))
    console.print(
        Columns(
            [
                card(sw, "Palette"),
                card(
                    Group(gauges, Text(""), badges, Text(""), sparkline([18, 22, 19, 25, 21, 30, 27, 24])),
                    "Components",
                ),
            ]
        )
    )
