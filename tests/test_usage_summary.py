"""Short queries and usage advice, with known periods and no network."""

import json
from datetime import date

import httpx
import pytest
from typer.testing import CliRunner

from conftest import load
from digi_cli import config, output
from digi_cli.cli import app
from digi_cli.models import parse_contracts, parse_usage
from digi_cli.ui import fmt_gb, usage_body, usage_summary
from test_tui import plain


@pytest.mark.parametrize("command", [["quick"], ["usage", "--short"]])
def test_short_query_uses_the_default_line_and_stays_on_one_line(fake, logged_in, command):
    config.save_settings({"language": "es", "default_line": "Tarjeta viajes"})
    data = load("prepaid_mobile.json")["data"]
    data["endBillingPeriod"] = None
    fake.overrides["/v2/prepaid-mobiles/9101"] = lambda _: httpx.Response(200, json={"data": data})
    result = CliRunner().invoke(app, ["--pretty", *command], env={"DIGI_WIDTH": "12"})
    assert result.exit_code == 0
    assert result.stdout == "6,2 GB · 4,35 € de saldo\n"
    assert fake.paths() == ["/v2/getUserContracts", "/v2/prepaid-mobiles/9101"]

    unlimited = load("unlimited_mobile.json")
    unlimited["data"]["endBillingPeriod"] = None
    fake.overrides["/v2/postpaid-mobiles/9002"] = lambda _: httpx.Response(200, json=unlimited)
    redirected = CliRunner().invoke(app, [*command, "2"])
    assert redirected.exit_code == 0 and len(redirected.stdout.splitlines()) == 1
    assert json.loads(redirected.stdout) == {
        "unlimited": True,
        "remaining_gb": None,
        "days_left": None,
        "balance_eur": None,
    }


def test_short_query_rejects_all_lines_and_invalid_selectors(fake, logged_in):
    assert CliRunner().invoke(app, ["usage", "--short", "--all"]).exit_code == 2
    assert not fake.calls
    assert CliRunner().invoke(app, ["quick", "3"]).exit_code == 2
    assert fake.paths() == ["/v2/getUserContracts"]


def _usage(remaining, *, today=19, start=True, unlimited=False):
    line = parse_contracts(load("contracts.json")["data"]["getUserContracts"])[1].lines[0]
    data = load("prepaid_mobile.json")["data"]
    data["startBillingPeriod"] = "2026-10-01" if start else None
    data["endBillingPeriod"] = "2026-10-31"
    data["subscriber"]["gauge"]["product"]["current"]["amount"] = remaining
    if unlimited:
        data["productFrontendId"] = "33"
    return parse_usage(data, line, today=date(2026, 10, today))


@pytest.mark.parametrize("render", [usage_body, lambda usage: usage_summary(usage, 60)])
def test_daily_budget_and_alerts_are_based_on_known_amounts_and_dates(render):
    output.configure(pretty=True)
    text = plain(render(_usage(1.6)))
    assert "137 MB/day" in text and "84% of data used in 60% of the period" in text
    text = plain(render(_usage(0.9, today=30, start=False)))
    assert "Less than 1 GB" in text and "ends tomorrow" in text and "of the period" not in text
    assert "Less than" not in plain(render(_usage(1)))
    assert "of the period" not in plain(render(_usage(8.5)))
    assert "Daily budget" not in plain(render(_usage(1.6, today=31)))
    for usage in (_usage(0, unlimited=True), _usage(None), _usage(11)):
        text = plain(render(usage))
        assert "Daily budget" not in text and "of the period" not in text and "Less than" not in text
    assert fmt_gb(0.664) == "680 MB"
