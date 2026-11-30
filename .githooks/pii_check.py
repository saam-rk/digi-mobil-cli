#!/usr/bin/env python3
"""Stop personal data from Mi DIGI before it reaches git or GitHub.

digimobil-cli reads a real customer account, and its fixtures are built from real responses, so a phone number,
a DNI or an IBAN can slip into a fixture, a test, a screenshot or a commit message. Anything pushed to a public
repository should be treated as public for good. Two layers check the same text:

1. Patterns, standard library only, always on: Spanish mobile and landline numbers (with or without +34/0034),
   DNI/NIF and NIE (checksum letter validated), IBANs (mod-97 validated), personal email addresses (anything but
   example.* domains, GitHub no-reply and no-reply addresses), JSON Web Tokens (the Mi DIGI session is one) and
   files that never belong in git (*.har, session.json, *.cookies, *.pdf, .env, captures/...). File names are
   checked as well as their contents. Obviously synthetic shapes are allowed: numbers made of very few different
   digits (600000009, 00000000T) or with a long ascending or descending run (612345678, 12345678Z), and the
   all-zero IBAN.
2. Your own values, optional: a JSON file you write by hand, outside every repository
   ($DIGI_PII_VALUES, default ~/.config/digimobil-cli/pii-values.json): {"values": ["Your Name", "671...", ...]}.
   Each value is searched for case-insensitively, also with spaces and dashes removed, so it catches real data
   that happens to look synthetic. Without the file the layer is skipped.

No layer prints a matched value: only where it is and what kind it looks like. A line containing ``pii:allow`` is
skipped by the pattern layer (never by the values layer, since what that finds is your real data).

Usage
  pii_check.py staged         added lines and paths of the staged changes   (.githooks/pre-commit)
  pii_check.py message FILE   a commit message                               (.githooks/commit-msg)
  pii_check.py tree           every tracked file                             (CI)

Exit code 0 when nothing is found, 1 when something is, 2 on a usage error.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

ALLOW_MARKER = "pii:allow"

FORBIDDEN_FILES = re.compile(
    r"(^|/)("
    r"[^/]*\.har|[^/]*\.cookies|[^/]*\.pdf|session\.json|\.env|\.env\.[^/]*|[^/]*\.pkpass"
    r"|captures/.*|\.local-secrets/.*|pii-values\.json"
    r")$",
    re.IGNORECASE,
)

PHONE = re.compile(r"(?<![\w+])(?:(?:\+|00)34[ -]?)?([6-9](?:[ -]?\d){8})(?![\w])")
DNI = re.compile(r"(?<![\w])(\d{8})[ -]?([A-Z])(?![\w])")
NIE = re.compile(r"(?<![\w])([XYZ])[ -]?(\d{7})[ -]?([A-Z])(?![\w])")
IBAN = re.compile(r"(?<![\w])(ES\d{2}(?:[ ]?\d{4}){5})(?![\w])")
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
JWT = re.compile(r"eyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,}")
# Rich's SVG screenshots name their CSS classes after a hash: terminal-721556925-r1. Not a phone number.
SVG_CLASS = re.compile(r"terminal-\d+")

DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"
ALLOWED_EMAIL_DOMAINS = re.compile(r"(^|\.)(example\.(com|org|net|es)|users\.noreply\.github\.com)$", re.IGNORECASE)
ALLOWED_EMAIL_USERS = re.compile(r"^(no-?reply|noreply\+.*)$", re.IGNORECASE)
RUNS = ("0123456", "1234567", "2345678", "3456789", "9876543", "8765432", "7654321", "6543210")

VALUES_ENV = "DIGI_PII_VALUES"


@dataclass(frozen=True)
class Finding:
    where: str
    kind: str


def is_synthetic(digits: str) -> bool:
    """Numbers nobody owns: very few different digits, or a long ascending or descending run."""
    return len(set(digits)) <= 3 or any(run in digits for run in RUNS)


def _dni_valid(number: str, letter: str) -> bool:
    return DNI_LETTERS[int(number) % 23] == letter


def _iban_valid(iban: str) -> bool:
    compact = iban.replace(" ", "")
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(numeric) % 97 == 1


def scan_line(line: str) -> list[str]:
    """The kinds of personal data that look present in one line (empty when none)."""
    if ALLOW_MARKER in line:
        return []
    line = SVG_CLASS.sub("terminal-N", line)
    kinds: list[str] = []
    for m in PHONE.finditer(line):
        digits = re.sub(r"\D", "", m.group(1))
        if not is_synthetic(digits):
            kinds.append("phone number")
            break
    for m in DNI.finditer(line):
        if _dni_valid(m.group(1), m.group(2)) and not is_synthetic(m.group(1)):
            kinds.append("DNI/NIF")
            break
    for m in NIE.finditer(line):
        number = str("XYZ".index(m.group(1))) + m.group(2)
        if _dni_valid(number, m.group(3)) and not is_synthetic(m.group(2)):
            kinds.append("NIE")
            break
    for m in IBAN.finditer(line):
        digits = re.sub(r"\D", "", m.group(1)[4:])
        if _iban_valid(m.group(1)) and not is_synthetic(digits):
            kinds.append("IBAN")
            break
    for m in EMAIL.finditer(line):
        user = m.group(0).split("@", 1)[0]
        if not ALLOWED_EMAIL_DOMAINS.search(m.group(1)) and not ALLOWED_EMAIL_USERS.match(user):
            kinds.append("email address")
            break
    if JWT.search(line):
        kinds.append("token (JWT)")
    return kinds


def _normalize(text: str) -> str:
    return re.sub(r"[\s-]", "", text).casefold()


def load_values() -> list[str] | None:
    """Your own values to look for, or None when there is no values file."""
    path = Path(os.environ.get(VALUES_ENV) or Path.home() / ".config" / "digimobil-cli" / "pii-values.json")
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    values = data.get("values", []) if isinstance(data, dict) else []
    return [_normalize(v) for v in values if isinstance(v, str) and len(_normalize(v)) >= 4]


def check_lines(lines: Iterable[tuple[str, str]], values: list[str] | None) -> list[Finding]:
    """``lines`` holds (where, text) pairs."""
    findings: list[Finding] = []
    for where, text in lines:
        findings.extend(Finding(where, kind) for kind in scan_line(text))
        if values:
            flat = _normalize(text)
            if any(v in flat for v in values):
                findings.append(Finding(where, "one of your own values (pii-values.json)"))
    return findings


def check_paths(paths: Iterable[str]) -> list[Finding]:
    findings = [Finding(p, "file that must never be committed") for p in paths if FORBIDDEN_FILES.search(p)]
    findings.extend(Finding(p, f"{kind} in the file name") for p in paths for kind in scan_line(p))
    return findings


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True, encoding="utf-8", errors="replace"
    ).stdout


def staged_lines() -> Iterator[tuple[str, str]]:
    """Added lines of the staged diff, as (path:line, text)."""
    path, number = "", 0
    for raw in _git("diff", "--cached", "--no-color", "--no-ext-diff", "-U0", "--diff-filter=ACMR").splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else raw[4:]
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            number = int(m.group(1)) if m else 0
        elif raw.startswith("+"):
            yield f"{path}:{number}", raw[1:]
            number += 1


def tree_lines(paths: Iterable[str]) -> Iterator[tuple[str, str]]:
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue  # binary or unreadable: only its name is checked
        for number, line in enumerate(text.splitlines(), start=1):
            yield f"{path}:{number}", line


def report(findings: list[Finding]) -> int:
    if not findings:
        return 0
    print("pii_check: this looks like personal data (values are never printed):", file=sys.stderr)
    for f in findings:
        print(f"  {f.where}: {f.kind}", file=sys.stderr)
    print(
        "Replace it with synthetic data (600000001, 00000000T, user@example.com). If it really is synthetic, "
        f"add {ALLOW_MARKER} to the line.",
        file=sys.stderr,
    )
    return 1


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in {"staged", "message", "tree"} or (argv[0] == "message") != (len(argv) == 2):
        print(__doc__.split("Usage", 1)[1].rstrip(), file=sys.stderr)
        return 2
    try:
        values = load_values()
    except (OSError, ValueError) as exc:
        print(f"pii_check: cannot read your values file ({type(exc).__name__}); fix it or remove it.", file=sys.stderr)
        return 1
    mode = argv[0]
    if mode == "message":
        text = Path(argv[1]).read_text(encoding="utf-8", errors="replace")
        lines = [
            (f"commit message:{i}", line) for i, line in enumerate(text.splitlines(), 1) if not line.startswith("#")
        ]
        return report(check_lines(lines, values))
    if mode == "staged":
        paths = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines()
        return report(check_paths(paths) + check_lines(staged_lines(), values))
    paths = _git("ls-files").splitlines()
    return report(check_paths(paths) + check_lines(tree_lines(paths), values))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
