"""The sections of the TUI. Each one loads its data lazily in a thread worker and renders it.

Rendering reuses the Rich building blocks of ``digi_cli.ui`` (cards, gauges, badges, sparklines), so the TUI
and the CLI look the same.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from platformdirs import user_downloads_dir
from rich import box
from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widget import Widget
from textual.widgets import Button, DataTable, Select, Static
from textual.worker import get_current_worker

from digi_cli import config, session
from digi_cli.commands import common
from digi_cli.errors import DigiError
from digi_cli.models import Contract, Invoice, Line, Usage
from digi_cli.redact import mask
from digi_cli.theme import BUCKET_GRADIENTS, GRAD_BRAND, GRAD_HERO, GRAD_PRODUCT, PALETTE, gradient_text
from digi_cli.tui.service import DigiService, is_fatal
from digi_cli.ui import _line_header as header_text
from digi_cli.ui import (
    bar,
    card,
    fmt_date,
    fmt_eur,
    fmt_gb,
    fmt_phone,
    fmt_time_left,
    invoice_status,
    kv_grid,
    line_badges,
    now_hm,
    session_left_fraction,
    sparkline,
    status_dot,
    table,
    usage_body,
)

if TYPE_CHECKING:
    from digi_cli.tui.app import DigiApp

# -- helpers ----------------------------------------------------------------------------


def downloads_dir() -> Path:
    """Where invoice PDFs are saved. Shown in the Invoices section before anything is downloaded."""
    return Path(user_downloads_dir())


def open_path(path: Path) -> None:
    """Open a file with the system's default app."""
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def line_label(ln: Line) -> str:
    ident = fmt_phone(ln.msisdn) if ln.msisdn else f"id {ln.id}"
    name = ln.alias or ln.product
    return f"{ident} · {name}" if name else ident


def error_card(exc: DigiError, retry_at: datetime | None = None) -> Panel:
    """``retry_at``: when DIGI said it can be asked again, for a block (exit 8) with a ``Retry-After``."""
    body = Text()
    body.append(exc.message, style="bold")
    if exc.hint and exc.exit_code != 3:
        body.append("\n\n→ ", style="digi.accent")
        body.append(exc.hint)
    if exc.exit_code == 8:
        # The app never retries on its own; the person may, once DIGI's wait is over.
        if retry_at is not None:
            body.append(f"\n\nDIGI can be asked again at {retry_at:%H:%M}; ", style="muted")
            body.append("r", style="digi.accent")
            body.append(" does nothing until then.", style="muted")
        else:
            body.append("\n\nWhen you have waited, press ", style="muted")
            body.append("r", style="digi.accent")
            body.append(" to try again.", style="muted")
    else:
        body.append("\n\nPress ", style="muted")
        body.append("r", style="digi.accent")
        body.append(" to try again.", style="muted")
    return Panel(
        body,
        title=Text(f" ✗ {exc.code} ", style="badge.err"),
        title_align="left",
        border_style="digi.red",
        box=box.ROUNDED,
        padding=(1, 2),
    )


def empty_card(message: str, title: str | None = None, hint: str | None = None) -> Panel:
    body = Text(message, style="muted")
    if hint:
        body.append("\n\n→ ", style="digi.accent")
        body.append(hint)
    return card(body, title)


def stat_tile(label: str, value: RenderableType, note: RenderableType | str | None = None) -> Panel:
    parts: list[RenderableType] = [Text(label, style="label"), value]
    if note:
        parts.append(Text(note, style="muted") if isinstance(note, str) else note)
    return Panel(Group(*parts), border_style="digi.border", box=box.ROUNDED, padding=(0, 2))


def mini_usage_card(u: Usage, bar_width: int) -> Panel:
    """Dense usage card for Home: the line goes in the border, then the headline figure and the gauges."""
    hero = Text()
    if u.unlimited:
        hero.append_text(gradient_text("∞  Unlimited data", GRAD_HERO))
    else:
        hero.append_text(gradient_text(fmt_gb(u.remaining_gb), GRAD_HERO))
        hero.append(" available", style="muted")
        if u.total_gb:
            hero.append(f" of {fmt_gb(u.total_gb)}", style="muted")
    if u.days_left is not None:
        hero.append(f"  ·  {u.days_left} day{'s' if u.days_left != 1 else ''} left", style="muted")
    parts: list[RenderableType] = [hero]
    if u.buckets:
        g = Table.grid(padding=(0, 2))
        g.add_column(style="label", no_wrap=True, min_width=8)
        g.add_column(no_wrap=True)
        g.add_column(justify="right", no_wrap=True)
        for b in u.buckets:
            value = Text()
            value.append(fmt_gb(b.remaining_gb), style="bold")
            value.append(f" / {fmt_gb(b.total_gb)}", style="muted")
            g.add_row(b.label, bar(b.percent_left / 100, BUCKET_GRADIENTS.get(b.kind, GRAD_PRODUCT), bar_width), value)
        parts.append(g)
    if u.is_blocked:
        parts.append(Text("Line blocked", style="err"))
    title = Text(" ")
    title.append_text(header_text(u.line))
    title.append(" ")
    return Panel(
        Group(*parts), title=title, title_align="left", border_style="digi.border", box=box.ROUNDED, padding=(0, 2)
    )


Stat = tuple[str, Text, "Text | str | None"]


def stats_view(stats: list[Stat], width: int, min_tile: int = 26) -> RenderableType:
    """Tiles side by side when they fit in one row; otherwise one dense line per figure (small terminals)."""
    if width >= len(stats) * min_tile:
        grid = Table.grid(expand=True, padding=(0, 1))
        for _ in stats:
            grid.add_column(ratio=1)
        grid.add_row(*(stat_tile(*s) for s in stats))
        return grid
    rows = Table.grid(padding=(0, 2))
    rows.add_column(style="label", no_wrap=True)
    rows.add_column(no_wrap=True)
    rows.add_column()
    for label, value, note in stats:
        rows.add_row(label, value, Text(note, style="muted") if isinstance(note, str) else (note or ""))
    return rows


# -- base section ---------------------------------------------------------------------------


class Section(Vertical):
    """A page of the app: title line, optional controls and content loaded in the background."""

    KEY: ClassVar[str] = ""
    TITLE: ClassVar[str] = ""
    ICON: ClassVar[str] = ""

    BINDINGS: ClassVar = [Binding("escape", "app.focus_nav", "Menu", show=False)]

    def __init__(self) -> None:
        super().__init__(id=f"section-{self.KEY}", classes="section")
        self.data: Any = None
        self.stale = True
        self.updated_at: str | None = None
        self._title = self.TITLE
        self._subtitle = ""
        self._select_options: dict[str, list[tuple[str, str]]] = {}

    @property
    def digi_app(self) -> DigiApp:
        return self.app  # type: ignore[return-value]

    @property
    def service(self) -> DigiService:
        return self.digi_app.service

    # -- layout -------------------------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Static(classes="section-title")
        yield from self.compose_controls()
        yield from self.compose_content()

    def compose_controls(self) -> Iterable[Widget]:
        return ()

    def compose_content(self) -> Iterable[Widget]:
        with VerticalScroll(classes="section-scroll"):
            yield Static(classes="section-body")

    def on_mount(self) -> None:
        self._render_title()

    @property
    def body(self) -> Static:
        return self.query_one(".section-body", Static)

    def content_width(self) -> int:
        return max(self.content_size.width - 2, 30)

    def focus_primary(self) -> None:
        for selector in ("DataTable", ".section-scroll"):
            found = self.query(selector)
            if found:
                found.first().focus()
                return
        self.focus()

    def set_title(self, title: str, subtitle: str = "") -> None:
        self._title, self._subtitle = title, subtitle
        self._render_title()

    def _render_title(self) -> None:
        t = Text()
        t.append_text(gradient_text(self._title, GRAD_BRAND))
        extra = " · ".join(x for x in (self._subtitle, f"updated {self.updated_at}" if self.updated_at else "") if x)
        if extra:
            t.append(f"   {extra}", style="muted")
        self.query_one(".section-title", Static).update(t)

    # -- data -----------------------------------------------------------------------
    def activate(self) -> None:
        if not self.stale:
            return
        blocked = self.service.blocked
        if blocked is not None:
            # DIGI blocked or rate-limited us: do not keep asking just because the user changes section.
            self.show_error(blocked)
            return
        self.reload()

    def deactivate(self) -> None:
        """Called when the user leaves the section."""

    def forget(self) -> None:
        """Drop everything loaded (sign in, sign out, expired session)."""
        self.workers.cancel_node(self)
        self.data = None
        self.stale = True
        self.loading = False
        self.updated_at = None
        self.set_title(self.TITLE)
        self.body.update("")
        for dt in self.query_children(DataTable):
            dt.clear()
            dt.display = False
        for hint in self.query(".hint"):
            hint.display = False
        for select_id in list(self._select_options):
            self.sync_select(select_id, [], None)

    def reload(self) -> None:
        self.stale = False
        self.loading = True
        self.run_worker(self._work, thread=True, exclusive=True, group=f"load-{self.KEY}", exit_on_error=False)

    def fetch(self) -> Any:
        """Runs in a thread: talk to DIGI through ``self.service`` and return what ``show`` needs."""
        raise NotImplementedError

    def show(self, data: Any, /) -> None:
        """Runs in the UI thread with the result of ``fetch``."""
        raise NotImplementedError

    def _work(self) -> None:
        error: DigiError | None = None
        data: Any = None
        try:
            data = self.fetch()
        except DigiError as exc:
            error = exc
        except Exception as exc:  # a bug must not kill the app: show it like any other error
            error = DigiError(f"Unexpected error: {exc}")
        self._deliver(self._failed if error else self._loaded, error or data)

    def _deliver(self, callback: Any, result: Any) -> None:
        worker = get_current_worker()

        def deliver() -> None:
            if not worker.is_cancelled:
                callback(result)

        if not worker.is_cancelled:
            with contextlib.suppress(RuntimeError):  # the app may be closing
                self.app.call_from_thread(deliver)

    def _loaded(self, data: Any) -> None:
        self.loading = False
        self.data = data
        self.updated_at = now_hm()
        for hint in self.query(".hint"):
            hint.display = True
        self.show(data)
        self._render_title()

    def _failed(self, exc: DigiError) -> None:
        self.loading = False
        self.stale = True
        self.data = None  # so a resize does not paint the old data over the error
        self.show_error(exc)
        if exc.exit_code == 3:
            self.digi_app.require_login(exc)

    def show_error(self, exc: DigiError) -> None:
        # Old rows must not look current next to an error.
        for dt in self.query(DataTable):
            dt.display = False
        for hint in self.query(".hint"):
            hint.display = False
        retry_at = self.service.retry_at() if exc.exit_code == 8 else None
        with contextlib.suppress(Exception):
            self.body.update(error_card(exc, retry_at))

    def on_resize(self) -> None:
        if self.data is not None and not self.loading:
            self.show(self.data)

    # -- selects ------------------------------------------------------------------------
    def sync_select(self, select_id: str, options: list[tuple[str, str]], value: str | None) -> None:
        select: Select[str] = self.query_one(f"#{select_id}", Select)
        with select.prevent(Select.Changed):
            if self._select_options.get(select_id) != options:
                select.set_options(options)
                self._select_options[select_id] = options
            if value is not None and select.value != value:
                select.value = value
        select.display = len(options) > 1
        # Hide the whole controls row when nothing in it is visible (one contract, one line…).
        row = select.parent
        if isinstance(row, Horizontal):
            row.display = any(child.display for child in row.children)

    def run_in_thread(self, fn: Any, done: Any, name: str) -> None:
        """Run ``fn()`` in a thread; call ``done(result)`` or show the error as a notification."""

        if any(w.node is self and w.group == name and not w.is_cancelled for w in self.workers):
            return

        def work() -> None:
            try:
                result = fn()
            except DigiError as exc:
                self._deliver(self._action_failed, exc)
            except OSError as exc:
                self._deliver(self._action_failed, DigiError(f"File operation failed: {exc}"))
            else:
                self._deliver(done, result)

        self.run_worker(work, thread=True, group=name, exit_on_error=False)

    def _action_failed(self, exc: DigiError) -> None:
        self.app.notify(exc.message + (f"\n{exc.hint}" if exc.hint and exc.exit_code != 3 else ""), severity="error")
        if exc.exit_code == 3:
            self.digi_app.require_login(exc)


# -- home -----------------------------------------------------------------------------------


class HomeSection(Section):
    KEY = "home"
    TITLE = "Home"
    ICON = "⌂"

    def fetch(self) -> dict[str, Any]:
        return self.service.home()

    def show(self, d: dict[str, Any]) -> None:
        width = self.content_width()
        acc = d.get("account")
        name = acc.name if acc and acc.name else None
        self.set_title(
            f"Hello, {name}" if name else "Hello",
            f"{plural(len(d['lines']), 'product')} · {plural(len(d['contracts']), 'contract')}",
        )
        parts: list[RenderableType] = []

        usages: list[Usage] = d["usages"]
        if usages:
            per_row = 2 if width >= 100 and len(usages) > 1 else 1
            bar_width = max(min((width // per_row) - 40, 24), 8)
            cards = [mini_usage_card(u, bar_width) for u in usages]
            grid = Table.grid(expand=True, padding=(0, 1))
            for _ in range(per_row):
                grid.add_column(ratio=1)
            for i in range(0, len(cards), per_row):
                row: list[RenderableType] = list(cards[i : i + per_row])
                row += [Text("")] * (per_row - len(row))
                grid.add_row(*row)
            parts.append(grid)

        others = [ln for ln in d["lines"] if ln.kind != "mobile"]
        if others:
            row_t = Text()
            for i, ln in enumerate(others):
                if i:
                    row_t.append("   ")
                row_t.append_text(line_badges(ln))
                row_t.append(f" {ln.alias or ln.product or ln.id}", style="bold")
            parts.append(card(row_t, "Other products"))

        bills: list[tuple[Contract, Invoice]] = d["invoices"]
        if bills:
            t = table(
                ("Contract", {"style": "bold"}),
                ("Latest invoice", {"no_wrap": True}),
                ("Amount", {"justify": "right", "style": "bold"}),
                ("Status", {}),
            )
            for ct, inv in bills:
                t.add_row(ct.title, fmt_date(inv.date), fmt_eur(inv.amount_eur), invoice_status(inv))
            parts.append(card(t, "Billing"))

        for warning in d.get("warnings", []):
            parts.append(Text(f"  ! {warning}", style="warn"))

        tip = Text("\n  ")
        for key, label in (("2", "usage"), ("3", "invoices"), ("r", "refresh"), ("ctrl+p", "all actions")):
            tip.append(f" {key} ", style="badge.mobile")
            tip.append(f" {label}   ", style="muted")
        parts.append(tip)
        self.body.update(Group(*parts))


# -- usage -----------------------------------------------------------------------------------


class UsageSection(Section):
    KEY = "usage"
    TITLE = "Usage"
    ICON = "◔"

    def fetch(self) -> list[tuple[Line, Usage | DigiError]]:
        out: list[tuple[Line, Usage | DigiError]] = []
        for ln in self.service.mobile_lines():
            try:
                out.append((ln, self.service.usage(ln)))
            except DigiError as exc:
                if is_fatal(exc):
                    raise
                out.append((ln, exc))
        return out

    def show(self, items: list[tuple[Line, Usage | DigiError]]) -> None:
        n = len(items)
        self.set_title("Usage", f"{n} mobile line{'s' if n != 1 else ''}")
        if not items:
            self.body.update(empty_card("There are no mobile lines in this account.", "Usage"))
            return
        width = self.content_width()
        full_bar = width - 52
        parts: list[RenderableType] = []
        for ln, u in items:
            if isinstance(u, DigiError):
                parts.append(card(Group(header_text(ln), Text(""), Text(u.message, style="warn")), None))
            elif full_bar >= 12:
                parts.append(card(usage_body(u, bar_width=min(full_bar, 30)), None))
            else:  # small terminal: the dense card of Home
                parts.append(mini_usage_card(u, max(min(width - 40, 16), 6)))
        self.body.update(Group(*parts))


# -- invoices ----------------------------------------------------------------------------


class InvoicesSection(Section):
    KEY = "invoices"
    TITLE = "Invoices"
    ICON = "€"

    BINDINGS: ClassVar = [
        Binding("d", "download", "Download PDF"),
        Binding("o", "open_last", "Open last PDF"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.selected_contract: str | None = None
        self.last_download: Path | None = None

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt="Contract", id="invoice-contract", classes="picker")

    def compose_content(self) -> Iterable[Widget]:
        yield Static(classes="section-body summary")
        yield DataTable(id="invoice-table", cursor_type="row", zebra_stripes=True)
        yield Static(classes="hint")

    def on_mount(self) -> None:
        super().on_mount()
        dt = self.query_one(DataTable)
        dt.add_columns("Date", "Invoice", "Amount", "Status", "PDF")
        dt.display = False
        self.query_one(".controls").display = False

    def fetch(self) -> dict[str, Any]:
        contracts = self.service.postpaid_contracts()
        if not contracts:
            return {"contracts": []}
        ct = next((c for c in contracts if c.id == self.selected_contract), None)
        if ct is None:
            try:
                ct = common.select_contract(self.service.contracts(), None, postpaid=True, warn=False)
            except DigiError:
                ct = contracts[0]
        invoices = self.service.invoices(ct)
        try:
            estimate = self.service.estimated(ct)
        except DigiError as exc:
            if is_fatal(exc):
                raise
            estimate = None
        return {"contracts": contracts, "contract": ct, "invoices": invoices, "estimate": estimate}

    def show(self, d: dict[str, Any]) -> None:
        dt = self.query_one(DataTable)
        hint = self.query_one(".hint", Static)
        if not d["contracts"]:
            self.set_title("Invoices", "prepaid only")
            dt.display = False
            hint.update("")
            self.body.update(
                empty_card(
                    "Prepaid contracts have no invoices.",
                    "Invoices",
                    hint="Your top-ups are in the Top-ups section (press 4).",
                )
            )
            return
        ct: Contract = d["contract"]
        self.selected_contract = ct.id
        self.sync_select("invoice-contract", [(c.title, c.id) for c in d["contracts"]], ct.id)
        invoices: list[Invoice] = d["invoices"]
        self.set_title("Invoices", f"{ct.title} · {len(invoices)} invoices")

        tiles: list[Stat] = []
        est = d.get("estimate")
        if est is not None and est.amount_eur is not None:
            period = (
                f"{fmt_date(est.period_start, False)} → {fmt_date(est.period_end, False)}" if est.period_start else ""
            )
            tiles.append(("Next invoice (estimate)", gradient_text(fmt_eur(est.amount_eur), GRAD_HERO), period))
        if invoices:
            last = invoices[0]
            value = Text(fmt_eur(last.amount_eur), style="bold")
            tiles.append((f"Latest · {fmt_date(last.date)}", value, invoice_status(last)))
            amounts = [i.amount_eur for i in reversed(invoices) if i.amount_eur is not None][-12:]
            if amounts:
                trend = Text()
                trend.append_text(sparkline(amounts))
                avg = Text(f"avg {fmt_eur(sum(amounts) / len(amounts))} · max {fmt_eur(max(amounts))}", style="muted")
                tiles.append((f"Trend · last {len(amounts)}", trend, avg))
        pending = [i for i in invoices if (i.status or "").lower() in {"unpaid", "partiallypayed", "partiallypaid"}]
        summary: list[RenderableType] = []
        if tiles:
            summary.append(stats_view(tiles, self.content_width()))
        if pending:
            summary.append(Text(f" ● {plural(len(pending), 'invoice')} pending payment", style="err"))
        if not invoices:
            summary.append(empty_card("There are no invoices for this contract yet.", None))
        self.body.update(Group(*summary))

        cursor = dt.cursor_row if dt.row_count else 0
        dt.clear()
        for inv in invoices:
            dt.add_row(
                fmt_date(inv.date),
                Text(inv.id or "—", style="muted"),
                Text(fmt_eur(inv.amount_eur), style="bold", justify="right"),
                invoice_status(inv),
                Text("✓ PDF", style="ok") if inv.has_pdf else Text("—", style="muted"),
            )
        dt.display = bool(invoices)
        if invoices:
            dt.move_cursor(row=min(cursor, len(invoices) - 1))
        self._render_hint()

    def forget(self) -> None:
        super().forget()
        self.selected_contract = None
        self.last_download = None

    def _render_hint(self) -> None:
        t = Text(" ")
        for key, label in (("↑↓", "choose"), ("d", "download PDF"), ("o", "open it")):
            t.append(f" {key} ", style="badge.mobile")
            t.append(f" {label}  ", style="muted")
        t.append(f"\n  PDFs are saved to {downloads_dir()}", style="muted")
        self.query_one(".hint", Static).update(t)

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "invoice-contract" or event.value is Select.NULL:
            return
        if event.value != self.selected_contract:
            self.selected_contract = str(event.value)
            self.reload()

    def _selected_invoice(self) -> Invoice | None:
        if self.loading or not self.data or not self.data.get("invoices"):
            return None
        dt = self.query_one(DataTable)
        invoices: list[Invoice] = self.data["invoices"]
        return invoices[dt.cursor_row] if 0 <= dt.cursor_row < len(invoices) else None

    def action_download(self) -> None:
        inv = self._selected_invoice()
        if inv is None:
            self.app.notify("Choose an invoice first.", severity="warning")
            return
        if not inv.url:
            self.app.notify("DIGI offers no PDF for that invoice.", severity="warning")
            return
        folder = downloads_dir()
        self.app.notify(f"Downloading invoice {inv.id or ''}…", timeout=2)
        self.run_in_thread(lambda: self.service.download_invoice(inv, folder), self._downloaded, "download")

    def _downloaded(self, result: tuple[Path, bool]) -> None:
        path, existed = result
        self.last_download = path
        if existed:
            self.app.notify(f"Already downloaded (not overwritten):\n{path}\nPress o to open it.", timeout=8)
        else:
            self.app.notify(f"Saved:\n{path}\nPress o to open it.", title="PDF downloaded", timeout=8)

    def action_open_last(self) -> None:
        if self.last_download is None or not self.last_download.exists():
            self.app.notify("Download an invoice first (d).", severity="warning")
            return
        try:
            open_path(self.last_download)
        except OSError as exc:
            self.app.notify(f"Could not open it: {exc}", severity="error")


# -- top-ups ---------------------------------------------------------------------------------

PERIODS = [("Last 30 days", "30"), ("Last 90 days", "90"), ("Last 6 months", "180"), ("Last year", "366")]


class TopUpsSection(Section):
    KEY = "topups"
    TITLE = "Top-ups"
    ICON = "↻"

    def __init__(self) -> None:
        super().__init__()
        self.selected_line: str | None = None
        self.days = 90

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt="Line", id="topup-line", classes="picker")
            yield Select[str](PERIODS, value="90", allow_blank=False, id="topup-days", classes="picker short")

    def compose_content(self) -> Iterable[Widget]:
        yield Static(classes="section-body summary")
        yield DataTable(id="topup-table", cursor_type="row", zebra_stripes=True)

    def on_mount(self) -> None:
        super().on_mount()
        dt = self.query_one(DataTable)
        dt.add_columns("Date", "Line", "Amount", "Method")
        dt.display = False
        self.query_one("#topup-line").display = False

    def forget(self) -> None:
        super().forget()
        self.selected_line = None

    def fetch(self) -> dict[str, Any]:
        lines = self.service.mobile_lines()
        if not lines:
            return {"lines": []}
        line = next((ln for ln in lines if ln.id == self.selected_line), None)
        if line is None:
            # Top-ups belong to prepaid lines: start there unless the default line already is one.
            default = self.service.default_line()
            prepaid = [ln for ln in lines if ln.is_prepaid]
            line = default if default is not None and (default.is_prepaid or not prepaid) else prepaid[0]
        return {"lines": lines, "line": line, "days": self.days, "recharges": self.service.recharges(line, self.days)}

    def show(self, d: dict[str, Any]) -> None:
        dt = self.query_one(DataTable)
        if not d["lines"]:
            dt.display = False
            self.body.update(empty_card("There are no mobile lines in this account.", "Top-ups"))
            return
        line: Line = d["line"]
        self.selected_line = line.id
        self.sync_select("topup-line", [(line_label(ln), ln.id) for ln in d["lines"]], line.id)
        items = d["recharges"]
        self.set_title("Top-ups", line_label(line))
        dt.clear()
        for r in items:
            dt.add_row(
                fmt_date(r.date),
                Text(fmt_phone(r.msisdn) if r.msisdn else "—", style="digi.accent"),
                Text(fmt_eur(r.amount_eur), style="bold", justify="right"),
                Text(r.method or "—", style="muted"),
            )
        dt.display = bool(items)
        if not items:
            note = "Postpaid lines are billed in Invoices (press 3)." if not line.is_prepaid else None
            self.body.update(empty_card(f"No top-ups in the last {d['days']} days.", None, hint=note))
            return
        total = sum(r.amount_eur or 0 for r in items)
        tiles: list[Stat] = [
            ("Total topped up", gradient_text(fmt_eur(total), GRAD_HERO), plural(len(items), "top-up")),
            (f"Latest · {fmt_date(items[0].date)}", Text(fmt_eur(items[0].amount_eur), style="bold"), None),
        ]
        self.body.update(stats_view(tiles, self.content_width()))

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.value is Select.NULL:
            return
        if event.select.id == "topup-line" and event.value != self.selected_line:
            self.selected_line = str(event.value)
            self.reload()
        elif event.select.id == "topup-days" and int(str(event.value)) != self.days:
            self.days = int(str(event.value))
            self.reload()


# -- lines ------------------------------------------------------------------------------------


class LinesSection(Section):
    KEY = "lines"
    TITLE = "Lines"
    ICON = "≡"

    def compose_content(self) -> Iterable[Widget]:
        yield Static(classes="section-body summary")
        yield DataTable(id="lines-table", cursor_type="row", zebra_stripes=True)
        yield Static(classes="hint")

    def on_mount(self) -> None:
        super().on_mount()
        dt = self.query_one(DataTable)
        dt.add_columns("#", "Type", "Number / ID", "Name", "Product", "Contract")
        dt.display = False

    def fetch(self) -> list[Contract]:
        return self.service.contracts()

    def show(self, contracts: list[Contract]) -> None:
        lines = common.all_lines(contracts)
        titles = {c.id: c.title for c in contracts}
        self.set_title("Lines", f"{plural(len(lines), 'product')} · {plural(len(contracts), 'contract')}")
        dt = self.query_one(DataTable)
        dt.clear()
        for i, ln in enumerate(lines, 1):
            dt.add_row(
                Text(str(i), style="muted"),
                line_badges(ln),
                Text(fmt_phone(ln.msisdn) if ln.msisdn else ln.id, style="digi.accent"),
                Text(ln.alias or "—", style="bold"),
                ln.product or "—",
                Text(titles.get(ln.contract_id or "", ln.contract_id or "—"), style="muted"),
            )
        dt.display = bool(lines)
        default = config.get_setting("default_line")
        summary = Text()
        for c in contracts:
            summary.append(" ● ", style="digi.cyan")
            summary.append(c.title, style="bold")
            summary.append(f"  {plural(len(c.lines), 'product')}", style="muted")
            if c.is_prepaid:
                summary.append("  prepaid", style="digi.yellow")
            summary.append("\n")
        if default:
            summary.append(f" Default line: {default}", style="muted")
            problem = common.saved_line_problem(lines)
            if problem is not None:
                summary.append(f" · it {problem}, so the first line of each kind is used", style="warn")
                summary.append("\n Remove it with: digi config unset default_line", style="muted")
        self.body.update(summary if lines else empty_card("There are no lines in this account.", "Lines"))
        hint = Text(" ")
        hint.append(" enter ", style="badge.mobile")
        hint.append(" open the line (services, PUK or fiber)", style="muted")
        self.query_one(".hint", Static).update(hint if lines else "")

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        lines = common.all_lines(self.data or [])
        if not 0 <= event.cursor_row < len(lines):
            return
        ln = lines[event.cursor_row]
        if ln.kind == "mobile":
            self.digi_app.open_line(ln)
        elif ln.kind == "fiber":
            self.digi_app.open_fiber(ln)
        else:
            self.app.notify(f"There is nothing else to show for {ln.kind_label} products yet.")


# -- line: services and PUK -----------------------------------------------------------------


class LineSection(Section):
    KEY = "line"
    TITLE = "Services & PUK"
    ICON = "◈"

    BINDINGS: ClassVar = [Binding("p", "toggle_puk", "Show/hide PUK")]

    def __init__(self) -> None:
        super().__init__()
        self.selected_line: str | None = None
        self.puk: dict[str, str] = {}
        self.reveal = False

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt="Line", id="line-select", classes="picker")
            yield Button("Show PUK", id="puk-button", variant="primary", classes="small")

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one("#line-select").display = False

    def select_line(self, line: Line) -> None:
        if line.id != self.selected_line:
            self.selected_line = line.id
            self.reveal = False
            self.stale = True

    def fetch(self) -> dict[str, Any]:
        lines = self.service.mobile_lines()
        if not lines:
            return {"lines": []}
        line = next((ln for ln in lines if ln.id == self.selected_line), None) or self.service.default_line()
        assert line is not None
        return {"lines": lines, "line": line, "services": self.service.services(line)}

    def show(self, d: dict[str, Any]) -> None:
        if not d["lines"]:
            self.query_one("#puk-button").display = False
            self.body.update(empty_card("There are no mobile lines in this account.", "Services & PUK"))
            return
        line: Line = d["line"]
        self.selected_line = line.id
        self.query_one("#puk-button").display = True
        self.sync_select("line-select", [(line_label(ln), ln.id) for ln in d["lines"]], line.id)
        self.set_title("Services & PUK", line_label(line))

        t = table(("Service", {"style": "bold"}), ("Status", {"no_wrap": True}))
        for s in d["services"]:
            t.add_row(s.label, status_dot(s.active))
        services: RenderableType = t if d["services"] else Text("DIGI returned no services for this line.", "muted")

        value = self.puk.get(line.id)
        puk_text = Text()
        if value and self.reveal:
            puk_text.append(value, style="digi.accent")
            puk_text.append("   p to hide", style="muted")
        else:
            puk_text.append(mask(value, 2) if value else "••••••••", style="bold")
            puk_text.append("   p to show it", style="muted")
        puk_card = card(
            Group(
                kv_grid([("PUK", puk_text)]), Text(""), Text("Only for unlocking your SIM. Never share it.", "muted")
            ),
            "PUK code",
        )
        self.body.update(Group(card(Group(header_text(line), Text(""), services), "Line services"), puk_card))
        button = self.query_one("#puk-button", Button)
        button.label = "Hide PUK" if value and self.reveal else "Show PUK"

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "line-select" or event.value is Select.NULL:
            return
        if event.value != self.selected_line:
            self.workers.cancel_group(self, "puk")
            self.selected_line = str(event.value)
            self.reveal = False
            self.reload()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "puk-button":
            self.action_toggle_puk()

    def action_toggle_puk(self) -> None:
        if self.loading or not self.data or not self.data.get("lines"):
            return
        line: Line = self.data["line"]
        if self.reveal:
            self.reveal = False
            self.show(self.data)
        elif line.id in self.puk:
            self.reveal = True
            self.show(self.data)
        else:
            self.run_in_thread(lambda: (line.id, self.service.puk(line)), self._puk_loaded, "puk")

    def _puk_loaded(self, result: tuple[str, str]) -> None:
        line_id, value = result
        self.puk[line_id] = value
        if self.data and self.data.get("line") and self.data["line"].id == line_id:
            self.reveal = True
            self.show(self.data)

    def deactivate(self) -> None:
        self.workers.cancel_group(self, "puk")
        if self.reveal and self.data:
            self.reveal = False
            self.show(self.data)

    def forget(self) -> None:
        super().forget()
        self.selected_line = None
        self.puk.clear()
        self.reveal = False


# -- fiber -------------------------------------------------------------------------------------


class FiberSection(Section):
    KEY = "fiber"
    TITLE = "Fiber"
    ICON = "◎"

    def __init__(self) -> None:
        super().__init__()
        self.selected_line: str | None = None

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt="Fiber", id="fiber-select", classes="picker")

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one(".controls").display = False

    def select_line(self, line: Line) -> None:
        if line.id != self.selected_line:
            self.selected_line = line.id
            self.stale = True

    def forget(self) -> None:
        super().forget()
        self.selected_line = None

    def fetch(self) -> dict[str, Any]:
        lines = [ln for ln in self.service.lines() if ln.kind == "fiber"]
        if not lines:
            return {"lines": []}
        line = next((ln for ln in lines if ln.id == self.selected_line), None) or self.service.default_line(("fiber",))
        assert line is not None
        return {"lines": lines, "line": line, "fiber": self.service.fiber(line)}

    def show(self, d: dict[str, Any]) -> None:
        if not d["lines"]:
            self.body.update(empty_card("There is no fiber in this account.", "Fiber"))
            return
        line: Line = d["line"]
        self.selected_line = line.id
        self.sync_select("fiber-select", [(line_label(ln), ln.id) for ln in d["lines"]], line.id)
        f = d["fiber"]
        self.set_title("Fiber", line.alias or line.product or line.id)
        speed = Text()
        if f.speed:
            speed.append_text(gradient_text(f.speed, GRAD_HERO))
            speed.append("  contracted speed", style="muted")
        rows = [
            ("Status", f.status),
            ("Address", f.address),
            ("Router", f.router_model),
            ("Serial number", f.router_serial),
            ("Wi-Fi", Text(f.wifi_ssid, style="digi.accent") if f.wifi_ssid else None),
        ]
        parts: list[RenderableType] = [header_text(line), Text("")]
        if f.speed:
            parts += [speed, Text("")]
        parts.append(kv_grid(rows))
        self.body.update(card(Group(*parts), "Fiber and router"))

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "fiber-select" or event.value is Select.NULL:
            return
        if event.value != self.selected_line:
            self.selected_line = str(event.value)
            self.reload()


# -- notifications ----------------------------------------------------------------------------


class NotificationsSection(Section):
    KEY = "notifications"
    TITLE = "Notifications"
    ICON = "◆"

    def fetch(self) -> list[Any]:
        return self.service.notifications()

    def show(self, items: list[Any]) -> None:
        unread = sum(1 for n in items if n.read is False)
        self.set_title("Notifications", f"{unread} unread" if items else "")
        if not items:
            self.body.update(empty_card("You have no notifications.", "Notifications"))
            return
        rows: list[RenderableType] = []
        for n in items:
            head = Text()
            head.append("● " if n.read is False else "○ ", style="digi.cyan" if n.read is False else "muted")
            head.append(n.title or "(untitled)", style="bold")
            if n.date:
                head.append(f"  {fmt_date(n.date)}", style="muted")
            rows.append(head)
            rows.append(Padding(Text(n.body or "", style="muted"), (0, 0, 1, 2)))
        self.body.update(card(Group(*rows), None))


# -- account and session ----------------------------------------------------------------------


class AccountSection(Section):
    KEY = "account"
    TITLE = "Account"
    ICON = "◐"

    def compose_content(self) -> Iterable[Widget]:
        with VerticalScroll(classes="section-scroll"):
            yield Static(classes="section-body")
            with Horizontal(classes="buttons"):
                yield Button("Sign in again", id="relogin", variant="primary")
                yield Button("Sign out", id="logout", variant="error")

    def fetch(self) -> dict[str, Any]:
        sess = session.load(required=False)
        account = None
        error = None
        try:
            account = self.service.account()
        except DigiError as exc:
            if is_fatal(exc):
                raise
            error = exc.message
        return {
            "account": account,
            "account_error": error,
            "session": sess.public_dict() if sess else None,
            "expires_with_bearer": sess.expires_with_bearer if sess else False,
            "source": sess.source if sess else None,
            "settings": {k: config.load_settings().get(k) for k in config.SETTINGS_KEYS},
        }

    def show(self, d: dict[str, Any]) -> None:
        acc = d["account"]
        parts: list[RenderableType] = []
        if acc is not None:
            rows: list[tuple[str, Any]] = [
                ("Name", acc.full_name or None),
                ("Username", acc.username),
                ("Email", acc.email),
                ("Contact phone", fmt_phone(acc.phone_contact) if acc.phone_contact else None),
                ("Document", acc.document),
                ("Customer ID", acc.client_id),
            ]
            parts.append(card(kv_grid(rows), "My account", "the document is masked"))
        elif d["account_error"]:
            parts.append(empty_card(d["account_error"], "My account"))

        s = d["session"]
        if s:
            minutes = s.get("expires_in_minutes")
            if not s.get("logged_in"):
                expires: Any = Text("already expired", style="err")
            elif minutes is None:
                expires = Text("unknown (DIGI's token does not say)", style="muted")
            else:
                stops = [PALETTE["red"], PALETTE["orange"], PALETTE["green"]]
                fraction = session_left_fraction(minutes, expires_with_bearer=d["expires_with_bearer"])
                expires = Text.assemble(bar(fraction, stops, 20), f"  {fmt_time_left(minutes)}")
            if not s.get("logged_in"):
                state = Text("● expired", style="err")
            elif acc is not None:  # DIGI answered with this session
                state = Text("● active", style="ok")
            else:  # DIGI could not be asked: say no more than what is saved
                state = Text.assemble(("● saved", "ok"), (" · not confirmed by DIGI", "muted"))
            srows: list[tuple[str, Any]] = [
                ("Status", state),
                ("Expires", expires),
                ("Source", "DIGI_TOKEN environment variable" if d["source"] == "env" else "saved on this computer"),
                ("Token", s.get("token")),
                ("Cookies", ", ".join(s.get("cookies") or []) or None),
                ("Imported", fmt_date(s.get("imported_at")) if s.get("imported_at") else None),
            ]
            parts.append(card(kv_grid(srows), "Mi DIGI session", "the token is never shown in full"))

        settings: list[tuple[str, RenderableType | None]] = [
            (k.replace("_", " ").capitalize(), str(v) if v else None) for k, v in d["settings"].items()
        ]
        settings.append(("Folder", str(config.config_dir())))
        parts.append(card(kv_grid(settings), "Settings", "change them with: digi config set"))
        self.body.update(Group(*parts))
        self.query_one("#logout", Button).disabled = d["source"] == "env"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "relogin":
            self.digi_app.action_login()
        elif event.button.id == "logout":
            self.digi_app.action_logout()


SECTIONS: list[type[Section]] = [
    HomeSection,
    UsageSection,
    InvoicesSection,
    TopUpsSection,
    LinesSection,
    LineSection,
    FiberSection,
    NotificationsSection,
    AccountSection,
]
