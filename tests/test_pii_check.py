"""The personal-data check in .githooks/pii_check.py.

The realistic values below are assembled at runtime from pieces, so this file never holds one in one piece and
the check can run over the whole repository, this file included.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / ".githooks" / "pii_check.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pii_check", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["pii_check"] = module
    spec.loader.exec_module(module)
    return module


pii = _load()

PHONE = "6" + "71" + "829" + "403"
DNI_NUMBER = "4827" + "3916"
DNI = DNI_NUMBER + pii.DNI_LETTERS[int(DNI_NUMBER) % 23]
NIE_NUMBER = "583" + "1946"
NIE = "Y" + NIE_NUMBER + pii.DNI_LETTERS[int("1" + NIE_NUMBER) % 23]
EMAIL = "maria.garcia" + "@" + "gmail.com"


def _iban() -> str:
    bban = "2100" + "0418" + "4502" + "0005" + "1332"
    check = 98 - int("".join(str(int(c, 36)) for c in bban + "ES00")) % 97
    return f"ES{check:02d}{bban}"


JWT = "eyJ" + "hbGciOiJIUzI1NiJ9" + ".eyJ" + "zdWIiOiJ4eHh4In0" + "." + "c2lnbmF0dXJlLXZhbHVl"


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        (f'"phoneNumber": "{PHONE}"', "phone number"),
        (f"call +34 {PHONE[:3]} {PHONE[3:6]} {PHONE[6:]}", "phone number"),
        (f'"documentNumber": "{DNI}"', "DNI/NIF"),
        (f'"documentNumber": "{NIE}"', "NIE"),
        (f'"iban": "{_iban()}"', "IBAN"),
        (f'"email": "{EMAIL}"', "email address"),
        (f"Cookie: midigi_bearer={JWT}", "token (JWT)"),
    ],
)
def test_real_looking_data_is_found(line: str, kind: str) -> None:
    assert kind in pii.scan_line(line)


@pytest.mark.parametrize(
    "line",
    [
        '"phoneNumber": "600000009"',
        '"phoneNumber": "612345678"',
        '"documentNumber": "00000000T"',
        '"documentNumber": "12345678Z"',
        '"iban": "ES0000000000000000000000"',
        '"email": "user@example.com"',
        "Co-Authored-By: Claude <noreply@anthropic.com>",
        "Author: 191466689+saam-rk@users.noreply.github.com",
        ".terminal-721556925-r1 { fill: #369bff }",
        '"amount": 38.50, "contractNumber": "1000000009"',
    ],
)
def test_synthetic_data_and_known_shapes_pass(line: str) -> None:
    assert pii.scan_line(line) == []


def test_the_allow_marker_skips_a_line() -> None:
    assert pii.scan_line(f'"phoneNumber": "{PHONE}"  # pii:allow') == []


@pytest.mark.parametrize(
    "path",
    ["captures/midigi.har", "session.json", "docs/factura.PDF", ".env", ".env.local", "x/cookies.cookies"],
)
def test_files_that_never_belong_in_git(path: str) -> None:
    assert pii.check_path(path, None)[1]


def test_ordinary_files_pass() -> None:
    for path in ("src/digi_cli/session.py", "tests/fixtures/real/prepaid_mobile.json", "docs/API.md"):
        assert pii.check_path(path, None) == (path, [])


def test_own_values_are_found_even_when_they_look_synthetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    values = tmp_path / "pii-values.json"
    values.write_text('{"values": ["600 000 009", "Apellido Inventado"]}', encoding="utf-8")
    monkeypatch.setenv(pii.VALUES_ENV, str(values))
    loaded = pii.load_values()
    found = pii.check_lines([("a:1", '"phone": "600000009"'), ("a:2", "APELLIDO INVENTADO"), ("a:3", "ok")], loaded)
    assert [f.where for f in found] == ["a:1", "a:2"]


def test_without_a_values_file_that_layer_is_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(pii.VALUES_ENV, str(tmp_path / "missing.json"))
    assert pii.load_values() is None


def test_the_report_never_prints_the_value(capsys: pytest.CaptureFixture[str]) -> None:
    assert pii.report(pii.check_lines([("f.json:3", f'"phone": "{PHONE}", "dni": "{DNI}"')], None)) == 1
    err = capsys.readouterr().err
    assert "f.json:3: phone number" in err and "DNI/NIF" in err
    assert PHONE not in err and DNI not in err


def test_commit_messages_are_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(pii.VALUES_ENV, str(tmp_path / "missing.json"))
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text(f"Fix the parser\n# {PHONE}\n", encoding="utf-8")
    assert pii.main(["message", str(msg)]) == 1
    msg.write_text("Fix the parser for prepaid lines\n", encoding="utf-8")
    assert pii.main(["message", str(msg)]) == 0


def test_staged_changes_are_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(pii.VALUES_ENV, str(tmp_path / "missing.json"))
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "ok.json").write_text('{"phone": "600000001"}\n', encoding="utf-8")
    subprocess.run(["git", "add", "ok.json"], check=True)
    assert pii.main(["staged"]) == 0
    (tmp_path / "leak.json").write_text(f'{{"phone": "{PHONE}"}}\n', encoding="utf-8")
    subprocess.run(["git", "add", "leak.json"], check=True)
    assert pii.main(["staged"]) == 1


def test_staged_patch_like_lines_are_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(pii.VALUES_ENV, str(tmp_path / "missing.json"))
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "notas.txt").write_text(f"++ {PHONE}\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", "notas.txt"], check=True)
    assert pii.main(["staged"]) == 1
    assert "notas.txt:1" in capsys.readouterr().err


@pytest.mark.parametrize("mode", ["staged", "tree"])
def test_paths_are_read_literally_and_redacted(
    mode: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    values_file = tmp_path / "values.json"
    own_value = "Apellido" + " de Prueba"
    values_file.write_text(f'{{"values": ["{own_value}"]}}', encoding="utf-8")
    monkeypatch.setenv(pii.VALUES_ENV, str(values_file))
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    path = f"capturá-{PHONE}.har"
    private_path = f"{own_value}.txt"
    clean_path = "facturación.txt"
    (tmp_path / path).write_text(f"{EMAIL}\n", encoding="utf-8")
    (tmp_path / private_path).write_text("hello\n", encoding="utf-8")
    (tmp_path / clean_path).write_text(f"{PHONE}\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", path, private_path, clean_path], check=True)

    assert pii.main([mode]) == 1
    err = capsys.readouterr().err
    assert "[redacted path]: file that must never be committed" in err
    assert "[redacted path]:1: email address" in err
    assert "[redacted path]: one of your own values in the file name" in err
    assert f"{clean_path}:1: phone number" in err
    assert PHONE not in err and EMAIL not in err and own_value not in err


def test_a_usage_error_exits_2() -> None:
    assert pii.main([]) == 2
    assert pii.main(["message"]) == 2
    assert pii.main(["tree", "extra", "arguments"]) == 2


def test_the_repository_itself_is_clean(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(pii.VALUES_ENV, str(tmp_path / "missing.json"))
    monkeypatch.chdir(ROOT)
    assert pii.main(["tree"]) == 0
