"""digi home: dashboard with the most important things at a glance."""

from __future__ import annotations

from typing import Any

import typer

from digi_cli import output
from digi_cli.commands.common import all_lines, client, fetch_contracts, is_prepaid_reply, query
from digi_cli.errors import DigiError
from digi_cli.i18n import tr
from digi_cli.models import parse_account, parse_invoice, parse_usage
from digi_cli.ui import contract_title, render_home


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

        usages = []
        for ln in [x for x in lines if x.kind == "mobile"][:max_lines]:
            try:
                usages.append(parse_usage(c.mobile_details(ln.id, ln.is_prepaid), ln))
            except DigiError as exc:
                if exc.exit_code in (3, 8):
                    raise
                data["warnings"].append(tr("usage of {line}: {error}", line=ln.msisdn or ln.id, error=exc.message))
        data["usages"] = usages

        bills = []
        for ct in [x for x in contracts if not x.is_prepaid]:
            try:
                raw = c.last_invoice(ct.id)
                if isinstance(raw, dict) and raw:
                    bills.append((ct, parse_invoice(raw)))
            except DigiError as exc:
                if exc.exit_code in (3, 8):
                    raise
                if not is_prepaid_reply(exc):
                    data["warnings"].append(
                        tr("latest invoice of {contract}: {error}", contract=contract_title(ct), error=exc.message)
                    )
        data["invoices"] = bills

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
