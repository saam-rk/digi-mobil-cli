"""digi me · digi contracts · digi lines"""

from __future__ import annotations

import typer

from digi_cli import output
from digi_cli.commands.common import all_lines, client, fetch_contracts, guard
from digi_cli.models import parse_account
from digi_cli.ui import render_account, render_contracts, render_lines


@guard
def me(
    reveal: bool = typer.Option(False, "--reveal", help="Show the document (DNI/NIE) unmasked."),
) -> None:
    """Your account details. The DNI is masked unless you pass --reveal."""
    with client() as c, output.working():
        acc = parse_account(c.user_info(), reveal=reveal)
    output.emit(acc, render_account)


@guard
def contracts() -> None:
    """Contracts and the products of each one."""
    with client() as c, output.working():
        data = fetch_contracts(c)
    output.emit(data, render_contracts)


@guard
def lines(
    kind: str = typer.Option(None, "--kind", "-k", help="Filter: mobile, fiber, landline, tv, storage."),
) -> None:
    """All your lines and products (mobile, fiber, landline, TV). The # works as LINE in other commands."""
    with client() as c, output.working():
        data = all_lines(fetch_contracts(c))
    if kind:
        data = [ln for ln in data if ln.kind == kind.lower()]
    output.emit(data, render_lines)
