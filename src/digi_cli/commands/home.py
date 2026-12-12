"""digi home: dashboard with the most important things at a glance."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import typer

from digi_cli import output
from digi_cli.commands.common import all_lines, client, fetch_contracts, is_prepaid_reply, query, select_line
from digi_cli.errors import DigiError
from digi_cli.i18n import tr
from digi_cli.models import (
    Contract,
    EstimatedInvoice,
    Invoice,
    parse_account,
    parse_estimated,
    parse_invoice,
    parse_invoices,
    parse_usage,
)
from digi_cli.ui import contract_title, render_home


def load_billing(
    data: dict[str, Any],
    history: Callable[[Contract], list[Invoice]],
    latest: Callable[[Contract], Invoice | None],
    estimate: Callable[[Contract], EstimatedInvoice],
    publish: Callable[[], None] | None = None,
) -> None:
    """Include older unpaid bills without asking for the latest invoice a second time."""
    data["invoices"] = {}
    data["estimates"] = {}
    for ct in data["contracts"]:
        if ct.is_prepaid:
            continue
        try:
            invoices = history(ct)
        except DigiError as exc:
            if exc.exit_code in (3, 8):
                raise
            if is_prepaid_reply(exc):
                continue
            try:
                last = latest(ct)
                invoices = [last] if last else []
            except DigiError as fallback:
                if fallback.exit_code in (3, 8):
                    raise
                if is_prepaid_reply(fallback):
                    continue
                data["warnings"].append(
                    tr("Latest invoice of {contract}: {error}", contract=contract_title(ct), error=fallback.message)
                )
                invoices = []
        if invoices:
            data["invoices"][ct.id] = invoices
            if publish:
                publish()
        try:
            next_bill = estimate(ct)
        except DigiError as exc:
            if exc.exit_code in (3, 8):
                raise
            continue  # DIGI does not always have an estimate.
        if next_bill.amount_eur is not None:
            data["estimates"][ct.id] = next_bill
            if publish:
                publish()


@query
def home(
    max_lines: int = typer.Option(4, "--max-lines", min=1, max=10, help="Maximum number of mobile lines with usage."),
) -> None:
    """Summary: greeting, usage of your mobiles, other products and the latest invoice."""
    data: dict[str, Any] = {"warnings": []}
    with client() as c, output.working(tr("Preparing your summary…")):
        try:
            data["account"] = parse_account(c.user_info())
        except DigiError as exc:
            if exc.exit_code in (3, 8):
                raise
            data["account"] = None
            data["warnings"].append(tr("account: {error}", error=exc.message))
        contracts = fetch_contracts(c)
        lines = all_lines(contracts)
        data["contracts"] = contracts
        data["lines"] = lines

        mobiles = [x for x in lines if x.kind == "mobile"]
        if mobiles and not output.STATE.json:
            default = select_line(lines, None)
            mobiles.sort(key=lambda line: line.id != default.id)
        usages = []
        for ln in mobiles[:max_lines]:
            try:
                usages.append(parse_usage(c.mobile_details(ln.id, ln.is_prepaid), ln))
            except DigiError as exc:
                if exc.exit_code in (3, 8):
                    raise
                data["warnings"].append(tr("usage of {line}: {error}", line=ln.msisdn or ln.id, error=exc.message))
        data["usages"] = usages

        def latest(ct: Contract) -> Invoice | None:
            raw = c.last_invoice(ct.id)
            return parse_invoice(raw) if isinstance(raw, dict) and raw else None

        if output.STATE.json:
            bills = []
            for ct in contracts:
                if ct.is_prepaid:
                    continue
                try:
                    inv = latest(ct)
                except DigiError as exc:
                    if exc.exit_code in (3, 8):
                        raise
                    if not is_prepaid_reply(exc):
                        data["warnings"].append(
                            tr("latest invoice of {contract}: {error}", contract=contract_title(ct), error=exc.message)
                        )
                else:
                    if inv is not None:
                        bills.append((ct, inv))
        else:
            load_billing(
                data,
                lambda ct: parse_invoices(c.invoices(ct.id)),
                latest,
                lambda ct: parse_estimated(c.estimated_invoice(ct.id)),
            )

    if output.STATE.json:
        output.print_json(
            {
                "account": data["account"],
                "lines": lines,
                "usage": usages,
                "last_invoices": [{"contract_id": ct.id, "invoice": inv} for ct, inv in bills],
                "warnings": data["warnings"],
            }
        )
    else:
        render_home(output.console(), data)
