"""docs/JSON.md is what agents read: every field a command emits must be documented there."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from conftest import make_jwt, midigi_cookie
from digi_cli.cli import app

DOC = Path(__file__).parent.parent / "docs" / "JSON.md"

# Objects whose keys come from DIGI as is: the doc describes them as open-ended.
OPEN_ENDED = {"extra_charges_eur", "extras"}

COMMANDS = [
    ["home"],
    ["me"],
    ["contracts"],
    ["lines"],
    ["usage"],
    ["quick"],
    ["usage", "--short"],
    ["usage", "--all"],
    ["invoices", "list"],
    ["invoices", "last"],
    ["invoices", "next"],
    ["recharges"],
    ["recharges", "--last"],
    ["services"],
    ["puk"],
    ["fiber"],
    ["notifications"],
    ["doctor"],
    ["auth", "status"],
    ["auth", "status", "--check"],
    ["config", "show"],
    ["version"],
    [],
]


def documented_names() -> set[str]:
    spans = re.findall(r"`([^`\n]+)`", DOC.read_text(encoding="utf-8"))
    return {word for span in spans for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", span)}


def keys(obj: object) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            if k not in OPEN_ENDED:
                found |= keys(v)
    elif isinstance(obj, list):
        for v in obj:
            found |= keys(v)
    return found


@pytest.mark.parametrize("args", COMMANDS, ids=lambda a: " ".join(a) or "digi")
def test_every_emitted_field_is_documented(fake, logged_in, args: list[str]) -> None:
    result = CliRunner().invoke(app, ["--json", *args])
    assert result.exit_code == 0, result.stderr
    missing = keys(json.loads(result.stdout)) - documented_names()
    assert not missing, f"`digi {' '.join(args)}` emits fields missing from docs/JSON.md: {sorted(missing)}"


def test_usage_breakdown_fields_are_documented(fake, logged_in) -> None:
    # The synthetic fixtures carry no breakdown: the real prepaid response does.
    real = json.loads((Path(__file__).parent / "fixtures" / "real" / "prepaid_mobile.json").read_text(encoding="utf-8"))
    for product in real["data"]["subscriber"]["products"]:
        product["endDate"]["year"] = "2099"  # still running, so the per-bundle fields are emitted
    fake.overrides["/v2/prepaid-mobiles/9101"] = lambda req: httpx.Response(200, json=real)
    result = CliRunner().invoke(app, ["--json", "usage", "5"])
    assert result.exit_code == 0, result.stderr
    out = json.loads(result.stdout)
    assert any(a["bundle"] for a in out["allowances"])
    assert not keys(out) - documented_names()


@pytest.mark.parametrize("args", [["auth", "login", "--no-browser"], ["auth", "import", "--stdin"], ["auth", "logout"]])
def test_session_command_fields_are_documented(fake, args: list[str]) -> None:
    result = CliRunner().invoke(app, ["--json", *args], input=midigi_cookie(make_jwt()))
    assert result.exit_code == 0, result.stderr
    assert not keys(json.loads(result.stdout)) - documented_names()


def test_download_fields_are_documented(fake, logged_in, tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["--json", "invoices", "download", "-o", str(tmp_path)])
    assert result.exit_code == 0, result.stderr
    assert not keys(json.loads(result.stdout)) - documented_names()


def test_error_fields_are_documented(fake) -> None:
    result = CliRunner().invoke(app, ["--json", "usage"])
    assert result.exit_code == 3
    assert not keys(json.loads(result.stderr)) - documented_names()
