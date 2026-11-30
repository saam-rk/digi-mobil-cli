"""digi usage: data usage of one mobile line or of all of them."""

from __future__ import annotations

import typer

from digi_cli import output
from digi_cli.commands.common import all_lines, client, fetch_contracts, guard, select_line
from digi_cli.i18n import tr
from digi_cli.models import parse_usage
from digi_cli.ui import card, render_usage, usage_body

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


@guard
def usage(
    line: str = LINE_ARG,
    all_: bool = typer.Option(False, "--all", "-a", help="All mobile lines."),
) -> None:
    """Data you have left: plan, rollover and extra, billing period and out-of-plan spending."""
    with client() as c, output.working():
        lines = all_lines(fetch_contracts(c))
        targets = [ln for ln in lines if ln.kind == "mobile"] if all_ else [select_line(lines, line)]
        results = [parse_usage(c.mobile_details(t.id, t.is_prepaid), t) for t in targets]
    if all_:
        output.emit(results, _render_many)
    else:
        output.emit(results[0], render_usage)
