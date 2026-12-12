"""digi usage: data usage of one mobile line or of all of them."""

from __future__ import annotations

import typer

from digi_cli import output
from digi_cli.commands.common import all_lines, client, fetch_contracts, query, select_line
from digi_cli.errors import UsageError
from digi_cli.i18n import tr
from digi_cli.models import parse_usage
from digi_cli.ui import card, quick_summary, render_usage, usage_body

LINE_ARG = typer.Argument(None, metavar="[LINE]", help="Number, alias, ID or # (see `digi lines`).")


def _render_many(console, usages) -> None:
    from rich.console import Group
    from rich.text import Text

    parts = []
    for i, u in enumerate(usages):
        if i:
            parts.append(Text(""))
        parts.append(usage_body(u))
    console.print(card(Group(*parts), tr("Usage · {n} lines", n=len(usages))))


@query
def quick(line: str = LINE_ARG) -> None:
    """Show remaining data, days and prepaid balance on one line."""
    _quick(line)


def _quick(line: str | None) -> None:
    with client() as c:
        target = select_line(all_lines(fetch_contracts(c)), line)
        u = parse_usage(c.mobile_details(target.id, target.is_prepaid), target)
    if output.STATE.json:
        output.print_json(
            {
                "remaining_gb": u.available_gb,
                "unlimited": u.unlimited,
                "days_left": u.days_left,
                "balance_eur": u.balance_eur if target.is_prepaid else None,
            },
            compact=True,
        )
    else:
        print(quick_summary(u))  # No Rich wrapping or escape codes, even for a status bar.


@query
def usage(
    line: str = LINE_ARG,
    all_: bool = typer.Option(False, "--all", "-a", help="All mobile lines."),
    short: bool = typer.Option(False, "--short", help="One-line summary, like digi quick."),
) -> None:
    """Data you have left: plan, rollover and extra, billing period and out-of-plan spending."""
    if short:
        if all_:
            raise UsageError(tr("Choose either --short or --all."))
        _quick(line)
        return
    with client() as c, output.working():
        lines = all_lines(fetch_contracts(c))
        targets = [ln for ln in lines if ln.kind == "mobile"] if all_ else [select_line(lines, line)]
        results = [parse_usage(c.mobile_details(t.id, t.is_prepaid), t) for t in targets]
    if all_:
        output.emit(results, _render_many)
    else:
        output.emit(results[0], render_usage)
