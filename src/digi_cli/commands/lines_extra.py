"""digi recharges · digi services · digi puk · digi fiber · digi notifications"""

from __future__ import annotations

from datetime import date, timedelta

import typer

from digi_cli import output
from digi_cli.commands.common import all_lines, client, fetch_contracts, guard, select_line
from digi_cli.errors import DigiError, NotFound
from digi_cli.i18n import tr
from digi_cli.models import parse_fiber, parse_notifications, parse_recharges, parse_services
from digi_cli.redact import mask
from digi_cli.ui import render_fiber, render_notifications, render_puk, render_recharges, render_services

LINE_ARG = typer.Argument(None, metavar="[LINE]", help="Number, alias, ID or # (see `digi lines`).")


@guard
def recharges(
    line: str = LINE_ARG,
    days: int = typer.Option(90, "--days", min=1, max=366, help="Days of history."),
    last_only: bool = typer.Option(False, "--last", help="Only the latest top-up."),
) -> None:
    """Prepaid top-ups: the latest one or the history."""
    with client() as c, output.working():
        contracts = fetch_contracts(c)
        lines = all_lines(contracts)
        if last_only:
            ids = [ct.id for ct in contracts if ct.is_prepaid] or [ct.id for ct in contracts]
            items = parse_recharges(c.last_recharge(ids))
            title = tr("Latest top-up")
        else:
            ln = select_line(lines, line)
            end = date.today()
            start = end - timedelta(days=days)
            items = parse_recharges(c.topup_history(ln.msisdn or "", start.isoformat(), end.isoformat()))
            title = tr("Top-ups · last {days} days", days=days)
    output.emit({"title": title, "recharges": items}, render_recharges)


@guard
def services(line: str = LINE_ARG) -> None:
    """Line services: voicemail, call waiting, commercial call blocking, 118xx…"""
    with client() as c, output.working():
        ln = select_line(all_lines(fetch_contracts(c)), line)
        if not ln.msisdn:
            raise NotFound(tr("That line has no associated number."))
        sources = [("services", c.services_status(ln.msisdn))]
        for key, fn in (("commercialcallsblock", c.commercial_calls_block), ("callsto118", c.calls_118)):
            try:
                sources.append((key, fn(ln.msisdn)))
            except DigiError as exc:
                if exc.exit_code in (3, 8):
                    raise
    output.emit({"line": ln, "services": parse_services(*sources)}, render_services)


@guard
def puk(
    line: str = LINE_ARG,
    reveal: bool = typer.Option(False, "--reveal", help="Show the full PUK."),
) -> None:
    """PUK code of the SIM (masked unless you pass --reveal)."""
    with client() as c, output.working():
        ln = select_line(all_lines(fetch_contracts(c)), line)
        raw = c.puk(ln.msisdn or "")
    value = raw.get("puk") if isinstance(raw, dict) else raw
    value = str(value or "")
    if not value:
        raise NotFound(tr("DIGI returned no PUK for this line."))
    output.emit(
        {"line": ln, "puk": value if reveal else mask(value, 2), "revealed": reveal},
        render_puk,
    )


@guard
def fiber(line: str = typer.Argument(None, metavar="[LINE]", help="Fiber ID, alias or #.")) -> None:
    """Fiber and router details."""
    with client() as c, output.working():
        ln = select_line(all_lines(fetch_contracts(c)), line, kinds=("fiber",))
        details = c.fiber(ln.id)
        try:
            router = c.fiber_router(ln.id)
        except NotFound:
            router = None
    output.emit(parse_fiber(details, router, ln), render_fiber)


@guard
def notifications(limit: int = typer.Option(20, "--limit", "-n", min=1, max=100)) -> None:
    """Mi DIGI notifications."""
    with client() as c, output.working():
        items = parse_notifications(c.notifications(limit=limit))
    output.emit(items, render_notifications)
