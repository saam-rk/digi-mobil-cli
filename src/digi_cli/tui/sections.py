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

from digi_cli import config, i18n, session
from digi_cli.commands import common
from digi_cli.errors import Blocked, DigiError
from digi_cli.i18n import ntr, tr, tr_in
from digi_cli.models import Contract, Invoice, Line, Usage
from digi_cli.redact import mask
from digi_cli.theme import BUCKET_GRADIENTS, GRAD_BRAND, GRAD_HERO, GRAD_PRODUCT, PALETTE, gradient_text
from digi_cli.tui.lang import localize_bindings
from digi_cli.tui.service import DigiService, is_fatal
from digi_cli.ui import _line_header as header_text
from digi_cli.ui import (
    bar,
    card,
    contract_title,
    fmt_date,
    fmt_eur,
    fmt_gb,
    fmt_phone,
    fmt_time_left,
    invoice_status,
    kind_label,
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


def nav_key(index: int) -> str:
    """The key of the ``index``-th section (from 1): 1 … 9, then 0 for the tenth."""
    return str(index % 10)


def products_and_contracts(n_products: int, n_contracts: int) -> str:
    products = ntr("{n} product", "{n} products", n_products)
    contracts = ntr("{n} contract", "{n} contracts", n_contracts)
    return f"{products} · {contracts}"


def line_label(ln: Line) -> str:
    ident = fmt_phone(ln.msisdn) if ln.msisdn else f"id {ln.id}"
    name = ln.alias or ln.product
    return f"{ident} · {name}" if name else ident


def error_card(exc: DigiError, retry_at: datetime | None = None) -> Panel:
    """``retry_at``: when DIGI said it can be asked again, for a block (exit 8) with a ``Retry-After``."""
    body = Text()
    body.append(exc.message, style="bold")
    # The card gives the retry instruction separately; other surfaces use the full hint.
    hint = exc.card_hint if isinstance(exc, Blocked) else exc.hint
    if hint and exc.exit_code != 3:
        body.append("\n\n→ ", style="digi.accent")
        body.append(hint)
    if exc.exit_code == 8:
        # The app never retries on its own; the person may, once DIGI's wait is over.
        if retry_at is not None:
            text = tr(
                "DIGI can be asked again at {time}; [digi.accent]r[/] does nothing until then.",
                time=f"{retry_at:%H:%M}",
            )
        else:
            text = tr("When you have waited, press [digi.accent]r[/] to try again.")
    else:
        text = tr("Press [digi.accent]r[/] to try again.")
    body.append("\n\n")
    body.append_text(Text.from_markup(text, style="muted"))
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
        hero.append_text(gradient_text("∞  " + tr("Unlimited data"), GRAD_HERO))
    else:
        hero.append_text(gradient_text(fmt_gb(u.remaining_gb), GRAD_HERO))
        hero.append(" " + tr("available"), style="muted")
        if u.total_gb:
            hero.append(" " + tr("of {total}", total=fmt_gb(u.total_gb)), style="muted")
    if u.days_left is not None:
        hero.append("  ·  " + ntr("{n} day left", "{n} days left", u.days_left), style="muted")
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
            g.add_row(
                tr(b.label), bar(b.percent_left / 100, BUCKET_GRADIENTS.get(b.kind, GRAD_PRODUCT), bar_width), value
            )
        parts.append(g)
    if u.is_blocked:
        parts.append(Text(tr("Line blocked"), style="err"))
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
        localize_bindings(self)
        self.data: Any = None
        self.stale = True
        self.updated_at: str | None = None
        self._title = tr(self.TITLE)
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
        if self.service.demo:
            t.append("  ")
            t.append(f" {tr('DEMO')} ", style="badge.mobile")
        updated = tr("updated {time}", time=self.updated_at) if self.updated_at else ""
        extra = " · ".join(x for x in (self._subtitle, updated) if x)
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
        self.set_title(tr(self.TITLE))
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
            error = DigiError(tr("Unexpected error: {error}", error=exc))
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
                self._deliver(self._action_failed, DigiError(tr("File operation failed: {error}", error=exc)))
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
    TITLE = i18n.mark("Home")
    ICON = "⌂"

    def fetch(self) -> dict[str, Any]:
        return self.service.home()

    def show(self, d: dict[str, Any]) -> None:
        width = self.content_width()
        acc = d.get("account")
        name = acc.name if acc and acc.name else None
        self.set_title(
            tr("Hello, {name}", name=name) if name else tr("Hello"),
            products_and_contracts(len(d["lines"]), len(d["contracts"])),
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
            parts.append(card(row_t, tr("Other products")))

        bills: list[tuple[Contract, Invoice]] = d["invoices"]
        if bills:
            t = table(
                (tr("Contract"), {"style": "bold"}),
                (tr("Latest invoice"), {"no_wrap": True}),
                (tr("Amount"), {"justify": "right", "style": "bold"}),
                (tr("Status"), {}),
            )
            for ct, inv in bills:
                t.add_row(contract_title(ct), fmt_date(inv.date), fmt_eur(inv.amount_eur), invoice_status(inv))
            parts.append(card(t, tr("Billing")))

        for warning in d.get("warnings", []):
            parts.append(Text(f"  ! {warning}", style="warn"))

        tip = Text("\n  ")
        for key, label in (
            ("2", tr("usage")),
            ("3", tr("invoices")),
            ("r", tr("refresh")),
            ("ctrl+p", tr("all actions")),
        ):
            tip.append(f" {key} ", style="badge.mobile")
            tip.append(f" {label}   ", style="muted")
        parts.append(tip)
        self.body.update(Group(*parts))


# -- usage -----------------------------------------------------------------------------------


class UsageSection(Section):
    KEY = "usage"
    TITLE = i18n.mark("Usage")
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
        self.set_title(tr("Usage"), ntr("{n} mobile line", "{n} mobile lines", n))
        if not items:
            self.body.update(empty_card(tr("There are no mobile lines in this account."), tr("Usage")))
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
    TITLE = i18n.mark("Invoices")
    ICON = "€"

    BINDINGS: ClassVar = [
        Binding("d", "download", "Download PDF"),
        Binding("o", "open_last", "Open last PDF"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.selected_contract: str | None = None
        self.last_download: Path | None = None

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if self.service.demo and action in {"download", "open_last"}:
            return False
        return super().check_action(action, parameters)

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt=tr("Contract"), id="invoice-contract", classes="picker")

    def compose_content(self) -> Iterable[Widget]:
        yield Static(classes="section-body summary")
        yield DataTable(id="invoice-table", cursor_type="row", zebra_stripes=True)
        yield Static(classes="hint")

    def on_mount(self) -> None:
        super().on_mount()
        dt = self.query_one(DataTable)
        dt.add_columns(tr("Date"), tr("Invoice"), tr("Amount"), tr("Status"), "PDF")
        dt.display = False
        self.query_one(".controls").display = False

    def fetch(self) -> dict[str, Any]:
        contracts = self.service.postpaid_contracts()
        if not contracts:
            return {"contracts": []}
        ct = next((c for c in contracts if c.id == self.selected_contract), None)
        if ct is None:
            if self.service.demo:
                default = self.service.settings.get_setting("default_contract")
                ct = next((c for c in contracts if c.id == default), contracts[0])
            else:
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
            self.set_title(tr("Invoices"), tr("prepaid only"))
            dt.display = False
            hint.update("")
            self.body.update(
                empty_card(
                    tr("Prepaid contracts have no invoices."),
                    tr("Invoices"),
                    hint=tr("Your top-ups are in the Top-ups section (press 4)."),
                )
            )
            return
        ct: Contract = d["contract"]
        self.selected_contract = ct.id
        self.sync_select("invoice-contract", [(contract_title(c), c.id) for c in d["contracts"]], ct.id)
        invoices: list[Invoice] = d["invoices"]
        self.set_title(tr("Invoices"), f"{contract_title(ct)} · " + ntr("{n} invoice", "{n} invoices", len(invoices)))

        tiles: list[Stat] = []
        est = d.get("estimate")
        if est is not None and est.amount_eur is not None:
            period = (
                f"{fmt_date(est.period_start, False)} → {fmt_date(est.period_end, False)}" if est.period_start else ""
            )
            tiles.append((tr("Next invoice (estimate)"), gradient_text(fmt_eur(est.amount_eur), GRAD_HERO), period))
        if invoices:
            last = invoices[0]
            value = Text(fmt_eur(last.amount_eur), style="bold")
            tiles.append((tr("Latest · {date}", date=fmt_date(last.date)), value, invoice_status(last)))
            amounts = [i.amount_eur for i in reversed(invoices) if i.amount_eur is not None][-12:]
            if amounts:
                trend = Text()
                trend.append_text(sparkline(amounts))
                avg = Text(
                    tr("avg {avg} · max {max}", avg=fmt_eur(sum(amounts) / len(amounts)), max=fmt_eur(max(amounts))),
                    style="muted",
                )
                tiles.append((tr("Trend · last {n}", n=len(amounts)), trend, avg))
        pending = [i for i in invoices if (i.status or "").lower() in {"unpaid", "partiallypayed", "partiallypaid"}]
        summary: list[RenderableType] = []
        if tiles:
            summary.append(stats_view(tiles, self.content_width()))
        if pending:
            pending_text = ntr("{n} invoice pending payment", "{n} invoices pending payment", len(pending))
            summary.append(Text(f" ● {pending_text}", style="err"))
        if not invoices:
            summary.append(empty_card(tr("There are no invoices for this contract yet."), None))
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
        if self.service.demo:
            self.query_one(".hint", Static).update(Text(tr("PDFs are unavailable in the demo."), style="muted"))
            return
        t = Text(" ")
        for key, label in (("↑↓", tr("choose")), ("d", tr("download PDF")), ("o", tr("open it"))):
            t.append(f" {key} ", style="badge.mobile")
            t.append(f" {label}  ", style="muted")
        t.append("\n  " + tr("PDFs are saved to {folder}", folder=downloads_dir()), style="muted")
        t.append("\n  " + tr("Not checked with a real postpaid account yet: if something looks wrong, open an issue."))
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
            self.app.notify(tr("Choose an invoice first."), severity="warning")
            return
        if not inv.url:
            self.app.notify(tr("DIGI offers no PDF for that invoice."), severity="warning")
            return
        folder = downloads_dir()
        self.app.notify(tr("Downloading invoice {id}…", id=inv.id or ""), timeout=2)
        self.run_in_thread(lambda: self.service.download_invoice(inv, folder), self._downloaded, "download")

    def _downloaded(self, result: tuple[Path, bool]) -> None:
        path, existed = result
        self.last_download = path
        if existed:
            self.app.notify(
                tr("Already downloaded (not overwritten):\n{path}\nPress o to open it.", path=path), timeout=8
            )
        else:
            self.app.notify(tr("Saved:\n{path}\nPress o to open it.", path=path), title=tr("PDF downloaded"), timeout=8)

    def action_open_last(self) -> None:
        if self.last_download is None or not self.last_download.exists():
            self.app.notify(tr("Download an invoice first (d)."), severity="warning")
            return
        try:
            open_path(self.last_download)
        except OSError as exc:
            self.app.notify(tr("Could not open it: {error}", error=exc), severity="error")


# -- top-ups ---------------------------------------------------------------------------------

PERIODS = [
    (i18n.mark("Last 30 days"), "30"),
    (i18n.mark("Last 90 days"), "90"),
    (i18n.mark("Last 6 months"), "180"),
    (i18n.mark("Last year"), "366"),
]


class TopUpsSection(Section):
    KEY = "topups"
    TITLE = i18n.mark("Top-ups")
    ICON = "↻"

    def __init__(self) -> None:
        super().__init__()
        self.selected_line: str | None = None
        self.days = 90

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt=tr("Line"), id="topup-line", classes="picker")
            yield Select[str](
                [(tr(label), value) for label, value in PERIODS],
                value=str(self.days),
                allow_blank=False,
                id="topup-days",
                classes="picker short",
            )

    def compose_content(self) -> Iterable[Widget]:
        yield Static(classes="section-body summary")
        yield DataTable(id="topup-table", cursor_type="row", zebra_stripes=True)

    def on_mount(self) -> None:
        super().on_mount()
        dt = self.query_one(DataTable)
        dt.add_columns(tr("Date"), tr("Line"), tr("Amount"), tr("Method"))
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
            self.body.update(empty_card(tr("There are no mobile lines in this account."), tr("Top-ups")))
            return
        line: Line = d["line"]
        self.selected_line = line.id
        self.sync_select("topup-line", [(line_label(ln), ln.id) for ln in d["lines"]], line.id)
        items = d["recharges"]
        self.set_title(tr("Top-ups"), line_label(line))
        dt.clear()
        for r in items:
            dt.add_row(
                fmt_date(r.date),
                Text(fmt_phone(r.msisdn) if r.msisdn else "—", style="digi.accent"),
                Text(fmt_eur(r.amount_eur), style="bold", justify="right"),
                Text(tr(r.method) if r.method else "—", style="muted"),
            )
        dt.display = bool(items)
        if not items:
            note = tr("Postpaid lines are billed in Invoices (press 3).") if not line.is_prepaid else None
            self.body.update(empty_card(tr("No top-ups in the last {days} days.", days=d["days"]), None, hint=note))
            return
        total = sum(r.amount_eur or 0 for r in items)
        tiles: list[Stat] = [
            (
                tr("Total topped up"),
                gradient_text(fmt_eur(total), GRAD_HERO),
                ntr("{n} top-up", "{n} top-ups", len(items)),
            ),
            (
                tr("Latest · {date}", date=fmt_date(items[0].date)),
                Text(fmt_eur(items[0].amount_eur), style="bold"),
                None,
            ),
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
    TITLE = i18n.mark("Lines")
    ICON = "≡"

    def compose_content(self) -> Iterable[Widget]:
        yield Static(classes="section-body summary")
        yield DataTable(id="lines-table", cursor_type="row", zebra_stripes=True)
        yield Static(classes="hint")

    def on_mount(self) -> None:
        super().on_mount()
        dt = self.query_one(DataTable)
        dt.add_columns("#", tr("Type"), tr("Number / ID"), tr("Name"), tr("Product"), tr("Contract"))
        dt.display = False

    def fetch(self) -> list[Contract]:
        return self.service.contracts()

    def show(self, contracts: list[Contract]) -> None:
        lines = common.all_lines(contracts)
        titles = {c.id: contract_title(c) for c in contracts}
        self.set_title(tr("Lines"), products_and_contracts(len(lines), len(contracts)))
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
        default = self.service.settings.get_setting("default_line")
        summary = Text()
        for c in contracts:
            summary.append(" ● ", style="digi.cyan")
            summary.append(contract_title(c), style="bold")
            summary.append("  " + ntr("{n} product", "{n} products", len(c.lines)), style="muted")
            if c.is_prepaid:
                summary.append("  " + tr("prepaid"), style="digi.yellow")
            summary.append("\n")
        if default:
            summary.append(" " + tr("Default line: {line}", line=default), style="muted")
            problem = None if self.service.demo else common.saved_line_problem(lines)
            if problem is not None:
                summary.append(
                    " · " + tr("it {problem}, so the first line of each kind is used", problem=tr(problem)),
                    style="warn",
                )
                summary.append("\n " + tr("Change it in Settings (press 0)."), style="muted")
        self.body.update(summary if lines else empty_card(tr("There are no lines in this account."), tr("Lines")))
        hint = Text(" ")
        hint.append(" enter ", style="badge.mobile")
        hint.append(" " + tr("open the line (services, PUK or fiber)"), style="muted")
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
            self.app.notify(tr("There is nothing else to show for {kind} products yet.", kind=kind_label(ln)))


# -- line: services and PUK -----------------------------------------------------------------


class LineSection(Section):
    KEY = "line"
    TITLE = i18n.mark("Services & PUK")
    ICON = "◈"

    BINDINGS: ClassVar = [Binding("p", "toggle_puk", "Show/hide PUK")]

    def __init__(self) -> None:
        super().__init__()
        self.selected_line: str | None = None
        self.puk: dict[str, str] = {}
        self.reveal = False

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt=tr("Line"), id="line-select", classes="picker")
            yield Button(tr("Show PUK"), id="puk-button", variant="primary", classes="small")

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
            self.body.update(empty_card(tr("There are no mobile lines in this account."), tr("Services & PUK")))
            return
        line: Line = d["line"]
        self.selected_line = line.id
        self.query_one("#puk-button").display = True
        self.sync_select("line-select", [(line_label(ln), ln.id) for ln in d["lines"]], line.id)
        self.set_title(tr("Services & PUK"), line_label(line))

        t = table((tr("Service"), {"style": "bold"}), (tr("Status"), {"no_wrap": True}))
        for s in d["services"]:
            t.add_row(tr(s.label), status_dot(s.active))
        services: RenderableType = t if d["services"] else Text(tr("DIGI returned no services for this line."), "muted")

        value = self.puk.get(line.id)
        puk_text = Text()
        if value and self.reveal:
            puk_text.append(value, style="digi.accent")
            puk_text.append("   " + tr("p to hide"), style="muted")
        else:
            puk_text.append(mask(value, 2) if value else "••••••••", style="bold")
            puk_text.append("   " + tr("p to show it"), style="muted")
        puk_card = card(
            Group(
                kv_grid([("PUK", puk_text)]),
                Text(""),
                Text(tr("Only for unlocking your SIM. Never share it."), "muted"),
            ),
            tr("PUK code"),
        )
        self.body.update(Group(card(Group(header_text(line), Text(""), services), tr("Line services")), puk_card))
        button = self.query_one("#puk-button", Button)
        button.label = tr("Hide PUK") if value and self.reveal else tr("Show PUK")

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
    TITLE = i18n.mark("Fiber")
    ICON = "◎"

    def __init__(self) -> None:
        super().__init__()
        self.selected_line: str | None = None

    def compose_controls(self) -> Iterable[Widget]:
        with Horizontal(classes="controls"):
            yield Select[str]([], prompt=tr("Fiber"), id="fiber-select", classes="picker")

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
            self.body.update(empty_card(tr("There is no fiber in this account."), tr("Fiber")))
            return
        line: Line = d["line"]
        self.selected_line = line.id
        self.sync_select("fiber-select", [(line_label(ln), ln.id) for ln in d["lines"]], line.id)
        f = d["fiber"]
        self.set_title(tr("Fiber"), line.alias or line.product or line.id)
        speed = Text()
        if f.speed:
            speed.append_text(gradient_text(f.speed, GRAD_HERO))
            speed.append("  " + tr("contracted speed"), style="muted")
        rows = [
            (tr("Status"), f.status),
            (tr("Address"), f.address),
            ("Router", f.router_model),
            (tr("Serial number"), f.router_serial),
            ("Wi-Fi", Text(f.wifi_ssid, style="digi.accent") if f.wifi_ssid else None),
        ]
        parts: list[RenderableType] = [header_text(line), Text("")]
        if f.speed:
            parts += [speed, Text("")]
        parts.append(kv_grid(rows))
        self.body.update(card(Group(*parts), tr("Fiber and router")))

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "fiber-select" or event.value is Select.NULL:
            return
        if event.value != self.selected_line:
            self.selected_line = str(event.value)
            self.reload()


# -- notifications ----------------------------------------------------------------------------


class NotificationsSection(Section):
    KEY = "notifications"
    TITLE = i18n.mark("Notifications")
    ICON = "◆"

    def fetch(self) -> list[Any]:
        return self.service.notifications()

    def show(self, items: list[Any]) -> None:
        unread = sum(1 for n in items if n.read is False)
        self.set_title(tr("Notifications"), tr("{n} unread", n=unread) if items else "")
        if not items:
            self.body.update(empty_card(tr("You have no notifications."), tr("Notifications")))
            return
        rows: list[RenderableType] = []
        for n in items:
            head = Text()
            head.append("● " if n.read is False else "○ ", style="digi.cyan" if n.read is False else "muted")
            head.append(n.title or tr("(untitled)"), style="bold")
            if n.date:
                head.append(f"  {fmt_date(n.date)}", style="muted")
            rows.append(head)
            rows.append(Padding(Text(n.body or "", style="muted"), (0, 0, 1, 2)))
        self.body.update(card(Group(*rows), None))


# -- account and session ----------------------------------------------------------------------


class AccountSection(Section):
    KEY = "account"
    TITLE = i18n.mark("Account")
    ICON = "◐"

    def compose_content(self) -> Iterable[Widget]:
        with VerticalScroll(classes="section-scroll"):
            yield Static(classes="section-body")
            if not self.service.demo:
                with Horizontal(classes="buttons"):
                    yield Button(tr("Sign in again"), id="relogin", variant="primary")
                    yield Button(tr("Sign out"), id="logout", variant="error")

    def fetch(self) -> dict[str, Any]:
        sess = None if self.service.demo else session.load(required=False)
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
        }

    def show(self, d: dict[str, Any]) -> None:
        acc = d["account"]
        parts: list[RenderableType] = []
        if acc is not None:
            rows: list[tuple[str, Any]] = [
                (tr("Name"), acc.full_name or None),
                (tr("Username"), acc.username),
                (tr("Email"), acc.email),
                (tr("Contact phone"), fmt_phone(acc.phone_contact) if acc.phone_contact else None),
                (tr("Document"), acc.document),
                (tr("Customer ID"), acc.client_id),
            ]
            parts.append(card(kv_grid(rows), tr("My account"), tr("the document is masked")))
        elif d["account_error"]:
            parts.append(empty_card(d["account_error"], tr("My account")))

        s = d["session"]
        if s:
            minutes = s.get("expires_in_minutes")
            if not s.get("logged_in"):
                expires: Any = Text(tr("already expired"), style="err")
            elif minutes is None:
                expires = Text(tr("unknown (DIGI's token does not say)"), style="muted")
            else:
                stops = [PALETTE["red"], PALETTE["orange"], PALETTE["green"]]
                fraction = session_left_fraction(minutes, expires_with_bearer=d["expires_with_bearer"])
                expires = Text.assemble(bar(fraction, stops, 20), f"  {fmt_time_left(minutes)}")
            if not s.get("logged_in"):
                state = Text("● " + tr("expired"), style="err")
            elif acc is not None:  # DIGI answered with this session
                state = Text("● " + tr_in("session", "active"), style="ok")
            else:  # DIGI could not be asked: say no more than what is saved
                state = Text.assemble(("● " + tr("saved"), "ok"), (" · " + tr("not confirmed by DIGI"), "muted"))
            source = tr("DIGI_TOKEN environment variable") if d["source"] == "env" else tr("saved on this computer")
            srows: list[tuple[str, Any]] = [
                (tr("Status"), state),
                (tr("Expires"), expires),
                (tr("Source"), source),
                ("Token", s.get("token")),
                ("Cookies", ", ".join(s.get("cookies") or []) or None),
                (tr("Imported"), fmt_date(s.get("imported_at")) if s.get("imported_at") else None),
            ]
            parts.append(card(kv_grid(srows), tr("Mi DIGI session"), tr("the token is never shown in full")))

        parts.append(Text(" " + tr("Language, default line and contract: Settings (press 0)."), style="muted"))
        self.body.update(Group(*parts))
        if not self.service.demo:
            self.query_one("#logout", Button).disabled = d["source"] == "env"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "relogin":
            self.digi_app.action_login()
        elif event.button.id == "logout":
            self.digi_app.action_logout()


# -- settings ----------------------------------------------------------------------------------

AUTO = "__auto__"  # the "no default" choice of the default line and contract
KEEP_ALIVE_CHOICES = (0, 15, 30, 60, 120, 240, 480)


def _keep_alive_label(minutes: int) -> str:
    # The number is an inactivity limit, not the session lifetime.
    if minutes == 0:
        return tr("Off: it can expire even while you use the app")
    span = f"{minutes} min" if minutes < 60 or minutes % 60 else f"{minutes // 60} h"
    text = tr("Up to {time} without activity", time=span)
    if minutes == config.KEEP_ALIVE_DEFAULT:
        text += " · " + tr("default")
    return text


def keep_alive_options(current: int) -> list[tuple[str, str]]:
    choices = sorted({*KEEP_ALIVE_CHOICES, current})
    return [(_keep_alive_label(m), str(m)) for m in choices]


class SettingsSection(Section):
    """Language, default line and contract, and the keep-alive: saved in settings.json (the CLI shares the first three).

    The language works without DIGI. The lists of lines and contracts come from the service's cache (or one
    request when nothing is loaded yet); when DIGI cannot be asked, the saved values are still shown.
    """

    KEY = "settings"
    TITLE = i18n.mark("Settings")
    ICON = "✱"

    def __init__(self) -> None:
        super().__init__()
        # What each select shows because this section put it there: a Changed event with that value (Textual
        # sends one when a select is mounted or filled) is not the person choosing anything.
        self._shown: dict[str, str] = {}
        self._settings_error: str | None = None

    def compose_content(self) -> Iterable[Widget]:
        with VerticalScroll(classes="section-scroll"):
            yield Static(Text(tr("Language"), style="label"), classes="setting-label")
            yield Select[str](
                [(name, code) for code, name in i18n.LANGUAGES.items()],
                value=i18n.language(),
                allow_blank=False,
                id="setting-language",
                classes="picker",
            )
            yield Static(classes="setting-note", id="language-note")
            yield Static(Text(tr("Default line"), style="label"), classes="setting-label")
            yield Select[str](
                [(tr("Automatic"), AUTO)], value=AUTO, allow_blank=False, id="setting-line", classes="picker"
            )
            yield Static(Text(tr("Default contract"), style="label"), classes="setting-label")
            yield Select[str](
                [(tr_in("contract", "Automatic"), AUTO)],
                value=AUTO,
                allow_blank=False,
                id="setting-contract",
                classes="picker",
            )
            if self.service.demo:
                yield Static(classes="section-body")
                return
            minutes = config.keep_alive_minutes()
            yield Static(
                Text(tr("Keep the session alive while you use the app"), style="label"), classes="setting-label"
            )
            yield Select[str](
                keep_alive_options(minutes),
                value=str(minutes),
                allow_blank=False,
                id="setting-keep-alive",
                classes="picker",
            )
            yield Static(
                Text(
                    tr(
                        "The open app renews your session about every 10 minutes, until this long passes with no key "
                        "press, click or scroll. Then the session ends within 15 minutes."
                    ),
                    style="muted",
                ),
                classes="setting-note",
            )
            yield Static(classes="section-body")

    def focus_primary(self) -> None:
        self.query_one("#setting-language", Select).focus()

    def activate(self) -> None:
        if self.data is None and not self.loading:
            self._show_settings(None)  # the saved values at once, before (or without) DIGI
        if not self.stale:
            return
        blocked = self.service.blocked
        if blocked is not None:
            # DIGI asked to wait: the language still works, the lists of lines can wait.
            self._failed(blocked)
            return
        self.reload()

    def fetch(self) -> list[Contract]:
        return self.service.contracts()

    def show(self, contracts: list[Contract]) -> None:
        self.updated_at = None  # settings are not DIGI data: no "updated at" in the title
        self._settings_error = None
        self._show_settings(contracts)

    def _failed(self, exc: DigiError) -> None:
        # Settings must keep working without DIGI: no error card and no sign-in screen from here.
        self.loading = False
        self.stale = True
        self.data = None
        self._settings_error = exc.message
        self._show_settings(None)

    def redraw_from(self, previous: SettingsSection) -> None:
        """Restore the previous result without retrying a request just to translate the UI."""
        self.data = previous.data
        self.stale = previous.stale or previous.loading
        self._settings_error = previous._settings_error
        self._show_settings(self.data, show_loading=False)

    def reset_language_picker(self) -> None:
        self._set_select("setting-language", [(n, c) for c, n in i18n.LANGUAGES.items()], i18n.language())

    def _show_settings(self, contracts: list[Contract] | None, *, show_loading: bool = True) -> None:
        settings = self.service.settings.load_settings()
        lines = common.all_lines(contracts) if contracts else []

        line_opts = [(tr("Automatic: the first line of each kind"), AUTO)]
        line_opts += [(f"{line_label(ln)} · {kind_label(ln)}", ln.msisdn or ln.id) for ln in lines]
        line_value = self._current_value(settings.get("default_line"), line_opts, self._line_key(lines))
        contract_opts = [(tr("Automatic: the first contract"), AUTO)]
        contract_opts += [(contract_title(c), c.id) for c in contracts or []]
        contract_value = self._current_value(
            settings.get("default_contract"), contract_opts, self._contract_key(contracts or [])
        )
        self._set_select("setting-line", line_opts, line_value)
        self._set_select("setting-contract", contract_opts, contract_value)
        self.reset_language_picker()
        if self.service.demo:
            self.query_one("#language-note", Static).update(Text(tr("Changes last only for this demo."), style="muted"))
            return
        minutes = config.keep_alive_minutes()
        self._set_select("setting-keep-alive", keep_alive_options(minutes), str(minutes))

        note = Text(
            tr("The app and the digi commands speak this language. JSON output is always in English."), style="muted"
        )
        env = os.environ.get(i18n.ENV_VAR)
        if i18n.normalize(env):
            note.append(
                "\n"
                + tr(
                    "{var}={value} is set in your environment: it wins over this setting.", var=i18n.ENV_VAR, value=env
                ),
                style="warn",
            )
        note.append("\n" + tr("Also from the terminal: digi config set language es"), style="muted")
        self.query_one("#language-note", Static).update(note)

        body = Text()
        if self._settings_error:
            body.append(
                tr("Your lines could not be loaded: {error}", error=tr(self._settings_error)) + "\n\n", style="warn"
            )
        elif contracts is None and show_loading:
            body.append(tr("Loading your lines and contracts…") + "\n\n", style="muted")
        body.append(tr("Saved on this computer, in {folder}", folder=config.config_dir()), style="muted")
        self.body.update(body)

    @staticmethod
    def _line_key(lines: list[Line]) -> Any:
        def key(saved: str) -> str | None:
            try:
                found = common._find_line(lines, saved)
            except DigiError:
                return None
            return found.msisdn or found.id

        return key

    @staticmethod
    def _contract_key(contracts: list[Contract]) -> Any:
        def key(saved: str) -> str | None:
            try:
                return common._find_contract(contracts, saved, postpaid=False).id
            except DigiError:
                return None

        return key

    @staticmethod
    def _current_value(saved: Any, options: list[tuple[str, str]], resolve: Any) -> str:
        """The option of the saved value; a value that matches no option is kept visible as it is."""
        saved = str(saved or "").strip()
        if not saved:
            return AUTO
        values = {value for _, value in options}
        if saved in values:
            return saved
        found = resolve(saved) if len(options) > 1 else None
        if found in values:
            return found
        options.append((saved, saved))
        return saved

    def _set_select(self, select_id: str, options: list[tuple[str, str]], value: str) -> None:
        select: Select[str] = self.query_one(f"#{select_id}", Select)
        with select.prevent(Select.Changed):
            if self._select_options.get(select_id) != options:
                select.set_options(options)
                self._select_options[select_id] = options
            if select.value != value:
                select.value = value
        self._shown[select_id] = value

    def forget(self) -> None:
        self.workers.cancel_node(self)
        self.data = None
        self.stale = True
        self.loading = False
        self._select_options.clear()
        self._shown.clear()
        self._settings_error = None

    def on_select_changed(self, event: Select.Changed) -> None:
        select_id = event.select.id or ""
        if event.value is Select.NULL or select_id not in self._shown:
            return
        value = str(event.value)
        if value == self._shown[select_id]:
            return
        if select_id == "setting-language":
            if value != i18n.language():
                # Not from this handler: the change rebuilds every section, this one included.
                self.app.call_later(self.digi_app.change_language, value)
            return
        key = {
            "setting-line": "default_line",
            "setting-contract": "default_contract",
            "setting-keep-alive": "keep_alive_minutes",
        }.get(select_id)
        if key is None:
            return
        try:
            settings = self.service.settings.load_settings()
            if value == AUTO:
                settings.pop(key, None)
            else:
                settings[key] = value
            self.service.settings.save_settings(settings)
        except OSError as exc:
            self._set_select(select_id, self._select_options[select_id], self._shown[select_id])
            self.app.notify(tr("File operation failed: {error}", error=exc), severity="error")
            return
        self._shown[select_id] = value
        if key == "keep_alive_minutes":
            self.app.notify(tr("Saved."), timeout=3)
            return
        for section in self.digi_app.sections.values():
            if section is not self:
                section.stale = True  # drawn again from the cache when opened, with the new default
        message = (
            tr("Changes last only for this demo.") if self.service.demo else tr("Saved. The digi commands use it too.")
        )
        self.app.notify(message, timeout=3)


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
    SettingsSection,
]
