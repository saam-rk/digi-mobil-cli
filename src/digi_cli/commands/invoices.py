"""digi invoices: list, latest, estimated and download PDFs."""

from __future__ import annotations

import re
from pathlib import Path

import typer
from rich.text import Text

from digi_cli import output
from digi_cli.commands.common import client, fetch_contracts, guard, query, select_contract
from digi_cli.errors import NotFound, UsageError
from digi_cli.i18n import tr
from digi_cli.models import Invoice, parse_estimated, parse_invoice, parse_invoices
from digi_cli.ui import render_estimated, render_invoice, render_invoices

app = typer.Typer(
    help="Invoices: list, latest, next (estimated) and download the PDF. Not checked with a real postpaid account yet.",
    no_args_is_help=True,
)

CONTRACT_OPT = typer.Option(None, "--contract", "-c", help="Contract ID, number, alias or #.")


@app.command("list")
@query
def list_(
    contract: str = CONTRACT_OPT,
    limit: int = typer.Option(24, "--limit", "-n", min=1, help="How many invoices to show."),
    status: str = typer.Option(None, "--status", help="Filter: paid, unpaid, partiallyPayed."),
    fmt: str = typer.Option(
        "auto", "--format", help="auto (pretty in a terminal, JSON otherwise) or csv (beats --json/--pretty)."
    ),
) -> None:
    """Invoice history of the contract."""
    fmt = fmt.strip().lower()
    if fmt not in FORMATS:
        raise UsageError(
            tr("Unknown format «{format}».", format=fmt), hint=tr("Use --format csv, or leave it out (JSON is --json).")
        )
    with client() as c, output.working():
        ct = select_contract(fetch_contracts(c), contract, postpaid=True)
        items = parse_invoices(c.invoices(ct.id))
    if status:
        items = [i for i in items if (i.status or "").lower() == status.lower()]
    if fmt == "csv":
        output.print_csv(CSV_COLUMNS, (_csv_row(ct.id, inv) for inv in items[:limit]))
        return
    output.emit({"contract": ct, "invoices": items[:limit]}, render_invoices)


FORMATS = ("auto", "csv")
# Stable order: new columns are only ever appended. The names are those of the JSON Invoice (docs/JSON.md).
CSV_COLUMNS = ("contract_id", "id", "date", "amount_eur", "status", "status_label", "has_pdf")


def _csv_row(contract_id: str | None, inv: Invoice) -> list[str]:
    amount = "" if inv.amount_eur is None else f"{inv.amount_eur:.2f}"
    return [
        contract_id or "",
        inv.id or "",
        inv.date or "",
        amount,
        inv.status or "",
        inv.status_label if inv.status else "",
        "true" if inv.has_pdf else "false",
    ]


@app.command("last")
@query
def last(contract: str = CONTRACT_OPT) -> None:
    """The latest issued invoice."""
    with client() as c, output.working():
        ct = select_contract(fetch_contracts(c), contract, postpaid=True)
        raw = c.last_invoice(ct.id)
    if not raw:
        raise NotFound(tr("This contract has no invoices yet."))
    inv = parse_invoice(raw if isinstance(raw, dict) else {})
    output.emit({"contract": ct, "invoice": inv}, render_invoice)


@app.command("next")
@query
def next_(contract: str = CONTRACT_OPT) -> None:
    """Estimate of the next invoice."""
    with client() as c, output.working():
        ct = select_contract(fetch_contracts(c), contract, postpaid=True)
        est = parse_estimated(c.estimated_invoice(ct.id))
    output.emit({"contract": ct, "estimate": est}, render_estimated)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "invoice"


@app.command("download")
@guard
def download(
    invoice_id: str = typer.Argument(None, metavar="[INVOICE]", help="Invoice ID (defaults to the latest)."),
    contract: str = CONTRACT_OPT,
    out: Path = typer.Option(Path("."), "--out", "-o", help="Destination folder."),
    details: bool = typer.Option(False, "--details", "-d", help="Also download the usage breakdown."),
    overwrite: bool = typer.Option(False, "--overwrite", help="Overwrite if it already exists."),
) -> None:
    """Download the PDF of an invoice (the latest one if you give no ID)."""
    if out.exists() and not out.is_dir():
        raise UsageError(
            tr("«{path}» is a file, not a folder.", path=out), hint=tr("Pass a folder with --out (created if missing).")
        )
    out.mkdir(parents=True, exist_ok=True)
    saved: list[dict[str, object]] = []
    with client() as c, output.working(tr("Downloading from DIGI…")):
        ct = select_contract(fetch_contracts(c), contract, postpaid=True)
        items = parse_invoices(c.invoices(ct.id))
        if not items:
            raise NotFound(tr("This contract has no invoices."))
        inv = next((i for i in items if i.id == invoice_id), None) if invoice_id else items[0]
        if inv is None:
            raise NotFound(
                tr("Invoice «{id}» not found.", id=invoice_id), hint=tr("List the invoices: digi invoices list")
            )
        if not inv.url:
            raise UsageError(tr("DIGI offers no PDF for that invoice."))
        jobs = [(inv.url, f"digi_invoice_{_safe(inv.date or '')}_{_safe(inv.id or '')}.pdf")]
        if details:
            jobs += [
                (u, f"digi_details_{_safe(inv.date or '')}_{_safe(inv.id or '')}_{n}.pdf")
                for n, u in enumerate(inv.detail_urls, 1)
            ]
        for url, name in jobs:
            target = out / name
            if target.exists() and not overwrite:
                saved.append({"file": str(target), "bytes": target.stat().st_size, "skipped": True})
                continue
            content = c.download(url)
            target.write_bytes(content)
            saved.append({"file": str(target), "bytes": len(content), "skipped": False})
    result = {"invoice": inv, "files": saved}
    if output.STATE.json:
        output.print_json(result)
        return
    con = output.console()
    for f in saved:
        t = Text()
        t.append("✓ " if not f["skipped"] else "· ", style="ok" if not f["skipped"] else "muted")
        t.append(str(f["file"]), style="digi.accent")
        existed = "  " + tr("(already existed)") if f["skipped"] else ""
        t.append(f"  {int(f['bytes']) // 1024} KB{existed}", style="muted")
        con.print(t)
