from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from conftest import load, midigi_cookie
from digi_cli import config
from digi_cli.cli import app, hoist_global_flags

runner = CliRunner()


def run(*args: str, input: str | None = None):
    return runner.invoke(app, list(args), input=input)


def js(result) -> Any:
    return json.loads(result.stdout)


def test_hoist_global_flags() -> None:
    assert hoist_global_flags(["invoices", "list", "--json", "-n", "3"]) == [
        "--json",
        "invoices",
        "list",
        "-n",
        "3",
    ]
    assert hoist_global_flags(["raw", "--", "--json"]) == ["raw", "--", "--json"]


def test_no_session_gives_exit_3_and_json_error(fake) -> None:
    r = run("--json", "usage")
    assert r.exit_code == 3
    err = json.loads(r.stderr)["error"]
    assert err["code"] == "auth_missing" and "digi auth login" in err["hint"]


def test_auth_import_status_logout(fake) -> None:
    from conftest import make_jwt

    tok = make_jwt()
    r = run("--json", "auth", "import", "--stdin", input=midigi_cookie(tok))
    assert r.exit_code == 0, r.stderr
    data = js(r)
    assert data["logged_in"] is True and data["verified"] is True
    assert tok not in r.stdout
    assert config.session_path().exists()

    r = run("--json", "auth", "status")
    assert r.exit_code == 0 and js(r)["logged_in"] is True

    r = run("--json", "auth", "logout")
    assert r.exit_code == 0 and js(r)["removed"] is True
    assert run("--json", "auth", "status").exit_code == 3


def test_auth_import_401_with_only_midigi_cookie_suggests_full_header(fake) -> None:
    fake.overrides["/v2/getUserInfo"] = lambda req: httpx.Response(401, json={"_error": {"message": 401}})
    r = run("--json", "auth", "import", "--stdin", input=midigi_cookie("0db9" + "a" * 36))
    assert r.exit_code == 3
    err = json.loads(r.stderr)["error"]
    assert err["code"] == "auth_expired" and "full Cookie header" in err["hint"]
    assert not config.session_path().exists()

    # With the full Cookie header the normal message is kept.
    header = f"cookie: _ga=GA1.2.3; midigi={midigi_cookie('0db9' + 'a' * 36)}"
    r = run("--json", "auth", "import", "--stdin", input=header)
    assert r.exit_code == 3
    assert "full Cookie header" not in json.loads(r.stderr)["error"]["hint"]


def test_lines(fake, logged_in) -> None:
    r = run("--json", "lines")
    assert r.exit_code == 0, r.stderr
    lines = js(r)
    assert [ln["kind"] for ln in lines] == ["mobile", "mobile", "fiber", "tv", "mobile"]
    assert "raw" not in lines[0]
    r = run("--json", "--raw", "lines", "--kind", "fiber")
    assert len(js(r)) == 1 and "raw" in js(r)[0]


def test_usage_default_and_selectors(fake, logged_in) -> None:
    r = run("--json", "usage")
    assert r.exit_code == 0, r.stderr
    u = js(r)
    assert u["line"]["msisdn"] == "600000001" and len(u["buckets"]) == 3

    assert js(run("--json", "usage", "600 000 002"))["unlimited"] is True
    assert js(run("--json", "usage", "Tarjeta viajes"))["balance_eur"] == 4.35
    assert "/v2/prepaid-mobiles/9101" in fake.paths()
    assert run("--json", "usage", "does-not-exist").exit_code == 4


def test_usage_all(fake, logged_in) -> None:
    r = run("--json", "usage", "--all")
    assert r.exit_code == 0 and len(js(r)) == 3


def test_default_line_from_config(fake, logged_in) -> None:
    assert run("--json", "config", "set", "default_line", "600000002").exit_code == 0
    assert js(run("--json", "usage"))["line"]["msisdn"] == "600000002"


def test_invoices_prepaid_only_account_explains_there_are_none(fake, logged_in) -> None:
    body = load("contracts.json")
    body["data"]["getUserContracts"] = [c for c in body["data"]["getUserContracts"] if c["id"] == "500002"]
    fake.overrides["/v2/getUserContracts"] = lambda req: httpx.Response(200, json=body)

    for sub in ("list", "last", "next", "download"):
        r = run("--json", "invoices", sub)
        assert r.exit_code == 4, (sub, r.stderr)
        err = json.loads(r.stderr)["error"]
        assert "Prepaid contracts have no invoices" in err["message"] and "digi recharges" in err["hint"]
    assert not any("invoices" in p or "invoice" in p.lower() for p in fake.paths())


def test_invoices_explicit_prepaid_contract_is_rejected(fake, logged_in) -> None:
    r = run("--json", "invoices", "list", "--contract", "500002")
    assert r.exit_code == 4
    assert "Prepaid contracts have no invoices" in json.loads(r.stderr)["error"]["message"]
    assert "/v2/contract/500002/invoices" not in fake.paths()


CSV_HEADER = "contract_id,id,date,amount_eur,status,status_label,has_pdf"


def csv_rows(result) -> list[dict[str, str]]:
    import csv
    import io

    return list(csv.DictReader(io.StringIO(result.stdout_bytes.decode("utf-8"), newline="")))


def test_invoices_csv(fake, logged_in) -> None:
    r = run("invoices", "list", "--format", "csv")
    assert r.exit_code == 0, r.stderr
    raw = r.stdout_bytes
    # Bytes, not r.stdout: one "\n" per row on every system, never "\r\n" (or "\r\r\n" on Windows).
    assert b"\r" not in raw and raw.startswith((CSV_HEADER + "\n").encode())
    rows = csv_rows(r)
    assert len(rows) == 6
    assert rows[0] == {
        "contract_id": "500001",
        "id": "F26-0011",
        "date": "2026-11-01",
        "amount_eur": "38.50",
        "status": "unpaid",
        "status_label": "Pending",
        "has_pdf": "true",
    }
    assert next(row for row in rows if row["id"] == "F26-0008")["has_pdf"] == "false"  # url: null
    assert [row["amount_eur"] for row in rows] == ["38.50", "37.00", "41.20", "35.00", "35.00", "44.90"]


def test_invoices_csv_preserves_embedded_newlines_and_empty_fields(fake, logged_in) -> None:
    statuses = [
        'En revisión, "pendiente"',
        "En revisión\rpendiente",
        "En revisión\npendiente",
        "En revisión\r\npendiente",
    ]
    body = {"data": {"invoices": [{"status": status} for status in statuses] + [{}]}}
    fake.overrides["/v2/contract/500001/invoices"] = lambda req: httpx.Response(200, json=body)

    r = run("invoices", "list", "--format", "csv")
    assert r.exit_code == 0, r.stderr
    rows = csv_rows(r)
    assert [row["status"] for row in rows] == [*statuses, ""]
    assert [row["status_label"] for row in rows] == [*statuses, ""]
    assert rows[-1] == dict.fromkeys(CSV_HEADER.split(","), "") | {"contract_id": "500001", "has_pdf": "false"}
    assert r.stdout_bytes.endswith(b"500001,,,,,,false\n")


def test_invoices_csv_respects_filters_and_beats_json_and_pretty(fake, logged_in) -> None:
    assert [row["id"] for row in csv_rows(run("invoices", "list", "--format", "csv", "-n", "2"))] == [
        "F26-0011",
        "F26-0010",
    ]
    assert [row["id"] for row in csv_rows(run("invoices", "list", "--format", "CSV", "--status", "unpaid"))] == [
        "F26-0011"
    ]
    for flag in ("--json", "--pretty", "--raw"):
        r = run(flag, "invoices", "list", "--format", "csv")
        assert r.exit_code == 0, (flag, r.stderr)
        assert r.stdout_bytes.startswith((CSV_HEADER + "\n").encode()) and len(csv_rows(r)) == 6


def test_invoices_csv_with_no_invoices_is_only_the_header(fake, logged_in) -> None:
    r = run("invoices", "list", "--format", "csv", "--status", "nextPayment")
    assert r.exit_code == 0, r.stderr
    assert r.stdout_bytes == (CSV_HEADER + "\n").encode()


def test_invoices_csv_errors_keep_the_contract(fake, logged_in) -> None:
    for fmt in ("xlsx", "", " "):
        r = run("invoices", "list", "--format", fmt)
        assert r.exit_code == 2 and not r.stdout_bytes
        assert "Unknown format" in json.loads(r.stderr)["error"]["message"]
    assert not fake.paths()  # a typo never reaches DIGI

    # A prepaid-only account (the only real account tried so far): exit 4, nothing on stdout.
    body = load("contracts.json")
    body["data"]["getUserContracts"] = [c for c in body["data"]["getUserContracts"] if c["id"] == "500002"]
    fake.overrides["/v2/getUserContracts"] = lambda req: httpx.Response(200, json=body)
    r = run("invoices", "list", "--format", "csv")
    assert r.exit_code == 4 and not r.stdout_bytes
    assert "Prepaid contracts have no invoices" in json.loads(r.stderr)["error"]["message"]


def test_invoices(fake, logged_in, tmp_path: Path) -> None:
    r = run("--json", "invoices", "list", "-n", "3")
    assert r.exit_code == 0, r.stderr
    data = js(r)
    assert data["contract"]["id"] == "500001" and len(data["invoices"]) == 3

    assert js(run("--json", "invoices", "list", "--status", "unpaid"))["invoices"][0]["id"] == "F26-0011"
    assert js(run("--json", "invoices", "last"))["invoice"]["amount_eur"] == 38.5
    assert js(run("--json", "invoices", "next"))["estimate"]["amount_eur"] == 36.75

    r = run("--json", "invoices", "download", "--details", "-o", str(tmp_path))
    assert r.exit_code == 0, r.stderr
    files = js(r)["files"]
    assert len(files) == 2 and all(Path(f["file"]).read_bytes().startswith(b"%PDF") for f in files)


def test_services_puk_fiber_notifications_recharges(fake, logged_in) -> None:
    svc = js(run("--json", "services"))
    assert {s["key"] for s in svc["services"]} >= {"voicemail", "commercialcallsblock", "callsto118"}

    puk = js(run("--json", "puk"))
    assert puk["puk"] == "••••78" and puk["revealed"] is False
    assert js(run("--json", "puk", "--reveal"))["puk"] == "12345678"

    fib = js(run("--json", "fiber"))
    assert fib["speed"] == "1000 Mb" and fib["router_model"] == "ZTE F6640"

    notes = js(run("--json", "notifications"))
    assert notes[0]["read"] is False

    rec = js(run("--json", "recharges", "Tarjeta viajes"))
    assert len(rec["recharges"]) == 3
    last = js(run("--json", "recharges", "--last"))["recharges"]
    assert len(last) == 1
    assert last[0]["amount_eur"] == 10.0 and last[0]["date"] == "2026-11-12" and last[0]["msisdn"] == "600000003"


def test_home_json(fake, logged_in) -> None:
    r = run("--json", "home")
    assert r.exit_code == 0, r.stderr
    d = js(r)
    assert d["account"]["name"] == "Ana" and len(d["usage"]) == 3 and d["last_invoices"]


def test_raw_blocklist_and_ok(fake, logged_in) -> None:
    r = run("--json", "raw", "login/as/xyz")
    assert r.exit_code == 2
    r = run("--json", "raw", "getUserContracts", "--uuid")
    assert r.exit_code == 0 and "getUserContracts" in js(r)


def test_blocked_by_captcha_exit_8(fake, logged_in, monkeypatch) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(400, json={"_error": {"message": 9000}})
    r = run("--json", "lines")
    assert r.exit_code == 8
    error = json.loads(r.stderr)["error"]
    assert error["code"] == "blocked"
    assert "Wait before trying again" in error["hint"]
    monkeypatch.setenv("DIGI_WIDTH", "120")
    pretty = run("--pretty", "--plain", "lines")
    assert pretty.exit_code == 8
    assert "Wait before trying again" in pretty.stderr


def test_expired_server_side_exit_3(fake, logged_in) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(401, json={"_error": {"message": 401}})
    assert run("--json", "lines").exit_code == 3


def test_pretty_rendering_does_not_crash(fake, logged_in) -> None:
    for args in (
        ["home"],
        ["usage"],
        ["usage", "--all"],
        ["lines"],
        ["contracts"],
        ["me"],
        ["invoices", "list"],
        ["invoices", "last"],
        ["invoices", "next"],
        ["services"],
        ["puk"],
        ["fiber"],
        ["notifications"],
        ["recharges", "5"],
        ["theme"],
        ["version"],
        ["doctor"],
        ["auth", "status"],
    ):
        r = run("--pretty", *args)
        assert r.exit_code == 0, (args, r.stdout, r.stderr)
        assert r.stdout.strip()
    r = run("--pretty", "--plain", "usage")
    assert r.exit_code == 0 and "\x1b[" not in r.stdout


def test_selector_of_another_kind_is_rejected_not_used(fake, logged_in) -> None:
    # `#3` in `digi lines` is the fiber line: usage needs a mobile, so it must not query it.
    for selector in ("3", "9003"):
        r = run("--json", "usage", selector)
        assert r.exit_code == 2, r.stdout
        err = json.loads(r.stderr)["error"]
        assert "fiber" in err["message"].lower() and "mobile" in err["message"].lower()
    assert not any("9003" in p for p in fake.paths())
    assert js(run("--json", "usage", "5"))["line"]["msisdn"] == "600000003"


def test_wrong_kind_with_no_eligible_lines(fake, logged_in) -> None:
    contracts = load("contracts.json")["data"]["getUserContracts"]
    fake.overrides["/v2/getUserContracts"] = lambda req: httpx.Response(200, json={"data": contracts[1:]})
    assert run("--json", "fiber", "1").exit_code == 2  # existing mobile, not a fiber
    assert run("--json", "fiber").exit_code == 4  # no fiber to choose by default
    assert set(fake.paths()) == {"/v2/getUserContracts"}


def test_default_line_of_another_kind_falls_back_to_the_first_of_the_kind(fake, logged_in) -> None:
    assert run("--json", "config", "set", "default_line", "600000001").exit_code == 0
    r = run("--json", "fiber")
    assert r.exit_code == 0, r.stderr
    assert js(r)["line"]["kind"] == "fiber"


def test_raw_output_is_redacted(fake, logged_in) -> None:
    info = load("user_info.json")["data"]["getUserInfo"]
    for args in (("--raw", "me"), ("--raw", "me", "--reveal"), ("raw", "getUserInfo")):
        r = run("--json", *args)
        assert r.exit_code == 0, r.stderr
        raw = json.dumps(js(r)["raw"] if args[0] == "--raw" else js(r), ensure_ascii=False)
        assert '"documentNumber"' in raw, "redaction must keep the shape of the response"
        assert info["documentNumber"] not in raw and info["email"] not in raw
    assert js(run("--json", "me", "--reveal"))["document"] == info["documentNumber"]


def test_raw_scalar_puk_is_redacted(fake, logged_in) -> None:
    fake.overrides["/v2/getPukNumberByMsisdn"] = lambda req: httpx.Response(200, json={"data": "12345678"})
    r = run("--json", "raw", "getPukNumberByMsisdn")
    assert r.exit_code == 0 and js(r) == "«redacted»"


def test_pretty_prepaid_usage_shows_bundle_end_without_billing_start(fake, logged_in) -> None:
    data = load("prepaid_mobile.json")["data"]
    data.update(startBillingPeriod=None, endBillingPeriod=None, estimatedTerminationDate="2026-12-05")
    fake.overrides["/v2/prepaid-mobiles/9101"] = lambda req: httpx.Response(200, json={"data": data})
    r = run("--pretty", "--plain", "usage", "5")
    assert r.exit_code == 0 and "Bundle ends" in r.stdout and "2026" in r.stdout


def test_pretty_usage_shows_the_breakdown(fake, logged_in) -> None:
    real = load("real/prepaid_mobile.json")
    for product in real["data"]["subscriber"]["products"]:
        product["endDate"]["year"] = "2099"  # both bundles still running whatever today is
    fake.overrides["/v2/prepaid-mobiles/9101"] = lambda req: httpx.Response(200, json=real)
    r = run("--pretty", "--plain", "usage", "5")
    assert r.exit_code == 0, r.stderr
    expected = ("Roaming data", "19 GB / 19.26 GB", "50 GB + Ilimitadas", "Calls to DIGI", "Unlimited")
    expected += ("100 / 100 min", "1,000 / 1,000 SMS", "25 GB +100 Minutos", "99 / 100 min")
    for text in expected:
        assert text in r.stdout, text
    # A postpaid line gets only national data: the card does not repeat the headline as a breakdown.
    r = run("--pretty", "--plain", "usage")
    assert r.exit_code == 0 and "available" in r.stdout and "National data" not in r.stdout


def test_pretty_usage_keeps_expirations_for_bundles_with_the_same_name(fake, logged_in) -> None:
    real = load("real/prepaid_mobile.json")
    for product in real["data"]["subscriber"]["products"]:
        product["commercialInfo"]["tradeName"] = "Recurring plan"
        product["endDate"]["year"] = "2099"
    fake.overrides["/v2/prepaid-mobiles/9101"] = lambda req: httpx.Response(200, json=real)
    r = run("--pretty", "--plain", "usage", "5")
    assert r.exit_code == 0, r.stderr
    headings = [line for line in r.stdout.splitlines() if "Recurring plan" in line and "until" in line]
    assert len(headings) == 2, r.stdout
    assert "Dec 14, 2099" in headings[0] and "Nov 28, 2099" in headings[1]


def test_filtered_lines_keep_the_number_used_as_line(fake, logged_in) -> None:
    r = run("--pretty", "--plain", "lines", "--kind", "mobile")
    assert r.exit_code == 0, r.stderr
    row = next(t for t in r.stdout.splitlines() if "Tarjeta" in t)  # the alias wraps at 80 columns
    assert row.split()[1] == "5", row
    assert js(run("--json", "usage", "5"))["line"]["alias"] == "Tarjeta viajes"


# -- auth login with a browser window (fake window, never a real browser) --------------------------------------


def _prompted_json(text: str) -> Any:
    """CliRunner echoes the answer to the consent prompt on stdout; a terminal does not."""
    return json.loads(text[text.index("{") :])


def _error_line(stderr: str) -> Any:
    """The consent prompt goes to stderr before the one JSON error line."""
    return json.loads(stderr[stderr.rindex('{"error"') :])["error"]


def _browser_login_setup(monkeypatch, window) -> None:
    from pathlib import Path as _Path

    from digi_cli import browser
    from digi_cli.commands import auth

    monkeypatch.setattr(auth, "_interactive", lambda: True)
    monkeypatch.setattr(browser, "find_browser", lambda: _Path("chrome"))
    monkeypatch.setattr(browser, "open_window", window.factory)


def test_auth_login_browser_window_saves_a_verified_session(fake, monkeypatch) -> None:
    from conftest import FakeWindow, make_jwt, signed_in_cookies

    token = make_jwt()
    window = FakeWindow([signed_in_cookies(token)])
    _browser_login_setup(monkeypatch, window)
    r = run("--json", "auth", "login", input="y\n")
    assert r.exit_code == 0, r.stderr
    data = _prompted_json(r.stdout)
    assert data["method"] == "browser" and data["verified"] is True and data["logged_in"] is True
    assert token not in r.stdout and token not in r.stderr
    assert window.closed.is_set()
    saved = json.loads(config.session_path().read_text(encoding="utf-8"))
    assert saved["token"] == token and set(saved["cookies"]) == {"midigi", "sid"}
    assert fake.paths() == ["/v2/getUserInfo"]


def test_auth_login_without_consent_opens_no_window_and_falls_back_to_paste(fake, monkeypatch) -> None:
    import webbrowser

    from conftest import FakeWindow, make_jwt

    window = FakeWindow()
    _browser_login_setup(monkeypatch, window)
    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    r = run("--json", "auth", "login", input="n\n" + midigi_cookie(make_jwt()))
    assert r.exit_code == 0, r.stderr
    assert _prompted_json(r.stdout)["method"] == "paste"
    assert not window.opened.is_set()
    assert opened == []  # declining must not launch the usual browser either


def test_windows_edge_warning_precedes_cli_consent(fake, monkeypatch) -> None:
    from types import SimpleNamespace

    from conftest import make_jwt
    from digi_cli import browser
    from digi_cli.commands import auth

    monkeypatch.setattr(browser, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(browser, "find_browser", lambda: Path("msedge.exe"))
    monkeypatch.setattr(auth, "_interactive", lambda: True)
    result = run("--json", "auth", "login", input="n\n" + midigi_cookie(make_jwt()))
    assert result.exit_code == 0, result.stderr
    before_prompt, prompt, _ = result.stderr.partition("Open the sign-in window?")
    assert prompt and "cannot delete" in before_prompt
    assert _prompted_json(result.stdout)["method"] == "paste"


def test_auth_login_failure_keeps_the_previous_session(fake, monkeypatch) -> None:
    from conftest import FakeWindow, make_jwt, signed_in_cookies
    from digi_cli import session

    old = make_jwt(sub="old")
    session.save(session.parse_import(midigi_cookie(old)))

    # The person closes the window: exit 130, nothing saved.
    _browser_login_setup(monkeypatch, FakeWindow([[]], open_for=1))
    r = run("--json", "auth", "login", input="y\n")
    assert r.exit_code == 130
    assert _error_line(r.stderr)["code"] == "cancelled"

    # DIGI blocks the check: exit 8, nothing saved.
    fake.overrides["/v2/getUserInfo"] = lambda req: httpx.Response(429)
    _browser_login_setup(monkeypatch, FakeWindow([signed_in_cookies(make_jwt(sub="new"))]))
    r = run("--json", "auth", "login", input="y\n")
    assert r.exit_code == 8
    assert _error_line(r.stderr)["code"] == "blocked"

    assert json.loads(config.session_path().read_text(encoding="utf-8"))["token"] == old


def test_auth_login_paste_flags_and_pipes_never_open_a_window(fake, monkeypatch) -> None:
    from conftest import FakeWindow, make_jwt

    window = FakeWindow()
    _browser_login_setup(monkeypatch, window)
    for flags in (["--paste", "--no-browser"], ["--no-browser"], ["--no-verify", "--no-browser"]):
        r = run("--json", "auth", "login", *flags, input=midigi_cookie(make_jwt()))
        assert r.exit_code == 0, r.stderr
        assert js(r)["method"] == "paste"
    assert not window.opened.is_set()


def test_auth_login_without_a_display_goes_straight_to_paste(fake, monkeypatch) -> None:
    from types import SimpleNamespace

    from conftest import FakeWindow, make_jwt
    from digi_cli import browser

    window = FakeWindow()
    _browser_login_setup(monkeypatch, window)  # a browser is installed, but there is no screen to show it on
    monkeypatch.setattr(browser, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("DISPLAY")
    r = run("--json", "auth", "login", input=midigi_cookie(make_jwt()))
    assert r.exit_code == 0, r.stderr
    assert js(r)["method"] == "paste"
    assert "Open the sign-in window?" not in r.stderr
    assert not window.opened.is_set()  # and conftest fails the test if webbrowser.open is called

    r = run("--pretty", "--plain", "auth", "login", input=midigi_cookie(make_jwt()))
    assert r.exit_code == 0, r.stderr
    assert "No graphical display" in r.stderr and config.WEB_LOGIN_URL in r.stderr


def test_auth_login_without_a_browser_falls_back_to_paste(fake, monkeypatch) -> None:
    from conftest import make_jwt
    from digi_cli import browser
    from digi_cli.commands import auth

    monkeypatch.setattr(auth, "_interactive", lambda: True)
    monkeypatch.setattr(browser, "find_browser", lambda: None)
    r = run("--json", "auth", "login", "--no-browser", input=midigi_cookie(make_jwt()))
    assert r.exit_code == 0 and js(r)["method"] == "paste"
    import webbrowser

    monkeypatch.setattr(webbrowser, "open", lambda url: True)
    r = run("--json", "auth", "login", input=midigi_cookie(make_jwt()))
    assert r.exit_code == 0, r.stderr
    assert js(r)["method"] == "paste"


# -- errors outside DIGI keep the JSON contract ----------------------------------------------------------------


def test_download_into_an_existing_file_is_a_usage_error(fake, logged_in, tmp_path: Path) -> None:
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    r = run("--json", "invoices", "download", "-o", str(blocker))
    assert r.exit_code == 2 and not r.stdout
    err = json.loads(r.stderr)["error"]
    assert err["code"] == "usage" and "is a file" in err["message"]
    assert fake.calls == []


@pytest.mark.parametrize("width", ["abc", "²", "9" * 5000])
def test_an_invalid_digi_width_is_ignored(fake, logged_in, monkeypatch, width) -> None:
    monkeypatch.setenv("DIGI_WIDTH", width)
    assert run("--pretty", "usage").exit_code == 0
    r = run("--pretty", "--plain", "usage", "does-not-exist")
    assert r.exit_code == 4 and "No line" in r.stderr


def test_file_system_errors_give_a_json_error(fake, monkeypatch) -> None:
    from conftest import make_jwt
    from digi_cli import session

    def denied(sess: object) -> None:
        raise PermissionError(13, "Permission denied", "/somewhere/session.json")

    monkeypatch.setattr(session, "save", denied)
    r = run("--json", "auth", "import", "--stdin", "--no-verify", input=midigi_cookie(make_jwt()))
    assert r.exit_code == 1 and not r.stdout
    err = json.loads(r.stderr)["error"]
    assert err["code"] == "error" and "Permission denied" in err["message"] and "session.json" in err["message"]

    def full(sess: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(session, "save", full)
    r = run("--json", "auth", "import", "--stdin", "--no-verify", input=midigi_cookie(make_jwt()))
    assert r.exit_code == 1
    assert json.loads(r.stderr)["error"]["message"] == "System error: No space left on device."


def test_a_bug_gives_a_json_error_without_its_text(fake, logged_in, monkeypatch) -> None:
    from digi_cli.commands import account

    def bug(c: object) -> None:
        raise ValueError("part of a response: 612345678")

    monkeypatch.setattr(account, "fetch_contracts", bug)
    r = run("--json", "lines")
    assert r.exit_code == 1 and not r.stdout
    err = json.loads(r.stderr)["error"]
    assert err["code"] == "error" and "ValueError" in err["message"]
    assert "612345678" not in r.stderr and "Traceback" not in r.stderr
    verbose_err = run("--json", "--verbose", "lines").stderr
    assert "Traceback" in verbose_err and "612345678" not in verbose_err


def test_commands_that_exit_on_purpose_keep_their_exit_code(fake) -> None:
    r = run("--json", "auth", "status")
    assert r.exit_code == 3 and js(r) == {"logged_in": False}
    r = run("--json", "doctor")
    assert r.exit_code == 1 and any(c["status"] == "fail" for c in js(r))


# -- saved defaults: what the person types is strict, a stale setting falls back ------------------------------


def test_a_saved_default_line_that_is_gone_falls_back_with_a_note(fake, logged_in, monkeypatch) -> None:
    monkeypatch.setenv("DIGI_WIDTH", "200")
    config.save_settings({"default_line": "699999999"})
    for args in (["usage"], ["services"], ["puk"]):
        r = run("--json", *args)
        assert r.exit_code == 0 and not r.stderr, (args, r.stderr)
    assert js(run("--json", "usage"))["line"]["msisdn"] == "600000001"
    r = run("--pretty", "--plain", "usage")
    assert r.exit_code == 0
    assert "saved default_line «699999999» is not in this account; using 600000001" in r.stderr
    assert "digi config unset default_line" in r.stderr
    assert run("--json", "usage", "699999999").exit_code == 4


def test_the_stale_default_note_shows_brackets_as_typed(fake, logged_in, monkeypatch) -> None:
    monkeypatch.setenv("DIGI_WIDTH", "200")
    contracts = load("contracts.json")
    contracts["data"]["getUserContracts"][0]["packages"][0]["alias"] = "Móvil [casa]"
    fake.overrides["/v2/getUserContracts"] = lambda req: httpx.Response(200, json=contracts)
    config.save_settings({"default_line": "[/x]"})  # Rich markup would read it as a closing tag
    r = run("--pretty", "--plain", "usage")
    assert r.exit_code == 0, r.stderr
    assert "«[/x]»" in r.stderr and "(Móvil [casa])" in r.stderr


def test_a_saved_default_contract_that_cannot_bill_falls_back_with_a_note(fake, logged_in, monkeypatch) -> None:
    monkeypatch.setenv("DIGI_WIDTH", "200")
    config.save_settings({"default_contract": "500002"})  # the prepaid contract: it has no invoices
    r = run("--json", "invoices", "list")
    assert r.exit_code == 0 and not r.stderr
    assert js(r)["contract"]["id"] == "500001"
    r = run("--pretty", "--plain", "invoices", "list")
    assert r.exit_code == 0 and "saved default_contract «500002» is a prepaid contract" in r.stderr

    config.save_settings({"default_contract": "C-999999"})
    r = run("--pretty", "--plain", "invoices", "last")
    assert r.exit_code == 0 and "«C-999999» is not in this account" in r.stderr
    assert run("--json", "invoices", "list", "--contract", "C-999999").exit_code == 4

    config.save_settings({"default_contract": "C-500001"})
    r = run("--pretty", "--plain", "invoices", "list")
    assert r.exit_code == 0 and "default_contract" not in r.stderr


# -- the session is "saved", not "active": nothing offline asks DIGI ------------------------------------------


def test_an_opaque_token_is_reported_as_saved_and_unchecked(fake, monkeypatch) -> None:
    from digi_cli import session

    monkeypatch.setenv("DIGI_WIDTH", "200")
    session.save(session.parse_import(f"midigi={midigi_cookie('0db9' + 'a' * 36)}; sid=abc"))
    checks = js(run("--json", "doctor"))
    row = next(c for c in checks if c["name"] == "Session")
    assert row["status"] == "ok" and "expiry unknown" in row["detail"] and "None" not in row["detail"]
    data = js(run("--json", "auth", "status"))  # no `midigi_bearer`: the expiry stays unknown, as before
    assert data["logged_in"] is True and data["expires_at"] is None and data["expires_in_minutes"] is None
    r = run("--pretty", "--plain", "auth", "status")
    assert r.exit_code == 0
    assert "saved session · not checked with DIGI" in r.stdout and "active" not in r.stdout
    assert "unknown (DIGI's token does not say)" in r.stdout and "digi auth status --check" in r.stdout


def test_doctor_warns_only_when_the_session_is_about_to_end(fake, monkeypatch) -> None:
    from conftest import UUID, make_jwt

    monkeypatch.setenv("DIGI_UUID", UUID)
    monkeypatch.setenv("DIGI_TOKEN", make_jwt(exp_in=3600))
    row = next(c for c in js(run("--json", "doctor")) if c["name"] == "Session")
    assert row["status"] == "ok" and row["detail"] == "expires in 1 hour (env)"
    monkeypatch.setenv("DIGI_TOKEN", make_jwt(exp_in=180))
    row = next(c for c in js(run("--json", "doctor")) if c["name"] == "Session")
    assert row["status"] == "warn" and row["detail"] == "expires in 3 min (env)"


def test_doctor_compares_the_unrounded_time_to_its_warning_threshold(fake, monkeypatch) -> None:
    from conftest import UUID, make_jwt
    from digi_cli.session import Session

    monkeypatch.setenv("DIGI_UUID", UUID)
    monkeypatch.setenv("DIGI_TOKEN", make_jwt(exp_in=600))
    monkeypatch.setattr(Session, "seconds_left", lambda self: 302)
    row = next(c for c in js(run("--json", "doctor")) if c["name"] == "Session")
    assert row["status"] == "ok"
    monkeypatch.setattr(Session, "seconds_left", lambda self: 300)
    row = next(c for c in js(run("--json", "doctor")) if c["name"] == "Session")
    assert row["status"] == "warn"


def test_a_long_lived_jwt_uses_the_same_expiry_bar_scale_on_either_side_of_one_day(fake, monkeypatch) -> None:
    from conftest import UUID, make_jwt

    monkeypatch.setenv("DIGI_WIDTH", "200")
    monkeypatch.setenv("DIGI_UUID", UUID)
    for seconds in (86340, 86460):
        monkeypatch.setenv("DIGI_TOKEN", make_jwt(exp_in=seconds))
        r = run("--pretty", "--plain", "auth", "status")
        assert r.exit_code == 0 and " " + "#" + "-" * 19 in r.stdout


# -- the session ends with its 15-minute `midigi_bearer` cookie (DIGI's token is opaque) ----------------------

OPAQUE = "0db9" + "a" * 36


def bearer_cookies(exp_in: float) -> str:
    from conftest import make_jwt

    return f"midigi={midigi_cookie(OPAQUE)}; sid=abc; midigi_bearer={make_jwt(exp_in=exp_in)}"


def save_bearer_session(exp_in: float) -> None:
    """Save it as an older version did: opaque token and `expires_at: null`, so the expiry comes from the cookie."""
    from conftest import UUID
    from digi_cli import session

    sess = session.Session(uuid=UUID, token=OPAQUE, cookies=session.parse_cookie_header(bearer_cookies(exp_in)))
    session.save(sess)


def test_auth_status_shows_the_minutes_left_from_midigi_bearer(fake, monkeypatch) -> None:
    monkeypatch.setenv("DIGI_WIDTH", "200")
    save_bearer_session(exp_in=600)
    r = run("--json", "auth", "status")
    assert r.exit_code == 0
    data = js(r)
    assert data["logged_in"] is True and data["expires_at"] is not None
    assert 9.8 < data["expires_in_minutes"] <= 10 and data["expires_in_days"] == 0.0
    r = run("--pretty", "--plain", "auth", "status")
    assert r.exit_code == 0 and "10 min" in r.stdout and "days" not in r.stdout
    assert "#" * 13 + "-" * 7 in r.stdout  # the bar measures the 15 minutes of a session, not 24 days
    row = next(c for c in js(run("--json", "doctor")) if c["name"] == "Session")
    assert row["status"] == "ok" and row["detail"] == "expires in 10 min (file)"  # a fresh 15-minute session is normal


def test_an_expired_midigi_bearer_fails_offline_with_exit_3(fake) -> None:
    save_bearer_session(exp_in=-60)
    r = run("--json", "auth", "status")
    assert r.exit_code == 3
    data = js(r)
    assert data["logged_in"] is False and data["expires_in_minutes"] < 0 and "verified" not in data

    r = run("--json", "auth", "status", "--check")  # known to be expired: DIGI is not asked
    assert r.exit_code == 3 and js(r)["logged_in"] is False and "verified" not in js(r)

    r = run("--json", "usage")
    assert r.exit_code == 3 and json.loads(r.stderr)["error"]["code"] == "auth_expired"

    r = run("--json", "doctor")
    row = next(c for c in js(r) if c["name"] == "Session")
    assert r.exit_code == 1 and row["status"] == "fail"
    r = run("--json", "auth", "logout")
    assert r.exit_code == 0 and js(r)["removed"] is True
    assert fake.calls == []


def test_an_env_session_reads_its_expiry_from_digi_cookie(fake, monkeypatch) -> None:
    from conftest import UUID

    monkeypatch.setenv("DIGI_TOKEN", OPAQUE)
    monkeypatch.setenv("DIGI_UUID", UUID)
    monkeypatch.setenv("DIGI_COOKIE", bearer_cookies(900))
    data = js(run("--json", "auth", "status"))
    assert data["source"] == "env" and data["logged_in"] is True and 14.8 < data["expires_in_minutes"] <= 15

    monkeypatch.setenv("DIGI_COOKIE", bearer_cookies(-1))
    r = run("--json", "auth", "status")
    assert r.exit_code == 3 and js(r)["logged_in"] is False
    r = run("--json", "lines")
    assert r.exit_code == 3 and json.loads(r.stderr)["error"]["code"] == "auth_expired"
    assert fake.calls == []


# -- auth status --check: one request, and only a rejection is a verdict about the session --------------------


def test_auth_status_check_asks_digi_once(fake, logged_in, monkeypatch) -> None:
    monkeypatch.setenv("DIGI_WIDTH", "200")
    r = run("--json", "auth", "status")
    assert r.exit_code == 0 and "verified" not in js(r) and fake.calls == []

    r = run("--json", "auth", "status", "--check")
    assert r.exit_code == 0, r.stderr
    data = js(r)
    assert data["logged_in"] is True and data["verified"] is True
    assert fake.paths() == ["/v2/getUserInfo"]

    r = run("--pretty", "--plain", "auth", "status", "--check")
    assert r.exit_code == 0 and "DIGI accepts it" in r.stdout
    assert "not checked" not in r.stdout and "--check" not in r.stdout


def test_auth_status_check_reports_a_rejected_session_on_stdout(fake) -> None:
    from conftest import make_jwt
    from digi_cli import session

    session.save(session.parse_import(midigi_cookie(make_jwt())))
    fake.overrides["/v2/getUserInfo"] = lambda req: httpx.Response(401, json={"_error": {"message": 401}})
    r = run("--json", "auth", "status", "--check")
    assert r.exit_code == 3 and '"error"' not in r.stderr
    data = js(r)
    assert data["logged_in"] is False and data["verified"] is False and data["source"] == "file"
    assert config.session_path().exists()  # reporting is all it does

    r = run("--pretty", "--plain", "auth", "status", "--check")
    assert r.exit_code == 3
    assert "DIGI did not accept the session" in r.stdout and "digi auth login" in r.stdout


def test_auth_status_check_that_cannot_ask_digi_fails_with_that_error(fake, logged_in) -> None:
    # An outage or a block says nothing about the session: no verdict on stdout, the error's own exit code.
    for status, code, exit_code in ((503, "upstream", 5), (403, "blocked", 8)):
        before = len(fake.calls)
        fake.overrides["/v2/getUserInfo"] = lambda req, status=status: httpx.Response(status, json={})
        r = run("--json", "auth", "status", "--check")
        assert r.exit_code == exit_code and not r.stdout
        assert json.loads(r.stderr)["error"]["code"] == code
        assert fake.paths()[before:] == ["/v2/getUserInfo"]


@pytest.mark.parametrize("body", [[], {}, {"_error": {"message": "unexpected"}}])
def test_auth_status_check_does_not_verify_an_unexpected_reply(fake, logged_in, body) -> None:
    fake.overrides["/v2/getUserInfo"] = lambda req: httpx.Response(200, json=body)
    r = run("--json", "auth", "status", "--check")
    assert r.exit_code == 7 and not r.stdout
    assert json.loads(r.stderr)["error"]["code"] == "api_changed"


def test_auth_status_check_asks_nothing_without_a_live_session(fake, monkeypatch) -> None:
    from conftest import UUID, make_jwt

    r = run("--json", "auth", "status", "--check")
    assert r.exit_code == 3 and js(r) == {"logged_in": False}

    monkeypatch.setenv("DIGI_TOKEN", make_jwt(exp_in=-60))
    monkeypatch.setenv("DIGI_UUID", UUID)
    r = run("--json", "auth", "status", "--check")
    assert r.exit_code == 3 and js(r)["logged_in"] is False and "verified" not in js(r)
    assert fake.calls == []
    r = run("--pretty", "--plain", "auth", "status", "--check")
    assert "No valid session" in r.stdout and "set a new DIGI_TOKEN" in r.stdout


def test_the_latest_invoice_card_suggests_a_command_that_works(fake, logged_in, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DIGI_WIDTH", "200")
    r = run("--pretty", "--plain", "invoices", "last")
    assert "digi invoices download -c 500001" in r.stdout and "--last" not in r.stdout
    monkeypatch.chdir(tmp_path)
    r = run("--json", "invoices", "download", "-c", "500001")
    assert r.exit_code == 0, r.stderr
    assert js(r)["invoice"]["id"] == js(run("--json", "invoices", "last"))["invoice"]["id"]


def test_home_warns_when_the_latest_invoice_fails(fake, logged_in) -> None:
    fake.overrides["/v2/getLastInvoice"] = lambda req: httpx.Response(500, json={"_error": {"message": "x"}})
    d = js(run("--json", "home"))
    assert d["last_invoices"] == [] and any(w.startswith("latest invoice of Casa:") for w in d["warnings"])
    # A contract of unknown type that turns out to be prepaid is not a failure.
    fake.overrides["/v2/getLastInvoice"] = lambda req: httpx.Response(400, json={"_error": {"message": 2037}})
    assert js(run("--json", "home"))["warnings"] == []


def test_a_retry_after_is_part_of_the_blocked_message(fake, logged_in) -> None:
    fake.overrides["/v2/getUserContracts"] = lambda r: httpx.Response(429, headers={"retry-after": "600"})
    r = run("--json", "lines")
    assert r.exit_code == 8
    err = json.loads(r.stderr)["error"]
    assert err["message"] == "DIGI rate-limited the requests and asked to wait 10 min."
    assert err["details"]["retry_after_s"] == 600


@pytest.mark.parametrize("args", [("list", "-n", "3"), ("last",), ("next",)])
def test_invoices_raw_includes_digis_response(fake, logged_in, args) -> None:
    # The postpaid-invoices issue form asks for exactly these commands: each must carry DIGI's original response.
    r = run("--json", "--raw", "invoices", *args)
    assert r.exit_code == 0
    assert '"raw"' in r.stdout
