"""Optional checks against the real Mi DIGI API, with your saved session (``DIGI_LIVE=1``, never in CI).

They only check the **shape** of the normalized data: that the parsers do not fail and that key fields are not empty.
They never print, log or save a real value: a failure names only the field and the type it got, the client has no
logger, and an unexpected exception is reported by its class name alone. Do not run them with ``-l``/
``--showlocals``. See "Live tests" in docs/CONTRIBUTING.md.

Read-only endpoints only (no PUK, no PDF download), through one ``DigiClient`` with the normal pacing between
requests. A missing or expired session skips them; if DIGI blocks or rate-limits, the whole run stops.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterator
from dataclasses import fields, is_dataclass
from typing import Any, TypeVar

import pytest

from conftest import REAL_ENV, REAL_MIN_INTERVAL
from digi_cli import session
from digi_cli.api.client import DigiClient
from digi_cli.errors import AuthExpired, Blocked, DigiError, NotAuthenticated, NotFound
from digi_cli.models import (
    Contract,
    Line,
    parse_account,
    parse_contracts,
    parse_estimated,
    parse_invoices,
    parse_notifications,
    parse_packages,
    parse_recharges,
    parse_services,
    parse_usage,
)

pytestmark = pytest.mark.live
T = TypeVar("T")


# -- fixtures ----------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def live() -> Iterator[DigiClient]:
    """One client for the whole module, so the pacing between requests holds across tests."""
    if os.environ.get("DIGI_ALLOW_ANY_HOST") == "1":
        pytest.fail("unset DIGI_ALLOW_ANY_HOST before running live tests", pytrace=False)
    with pytest.MonkeyPatch.context() as mp:
        # The autouse `isolated` fixture points everything at a temporary folder: use the person's real settings.
        for var, value in REAL_ENV.items():
            if value is None:
                mp.delenv(var, raising=False)
            else:
                mp.setenv(var, value)
        try:
            sess = session.load(required=True)
            assert sess is not None
            client = DigiClient(sess, min_interval=REAL_MIN_INTERVAL)
        except NotAuthenticated:
            pytest.skip("no saved session: sign in with `digi auth login` and run the live tests again")
        except AuthExpired:
            pytest.skip("the saved session has expired: sign in again with `digi auth login`")
        except Exception as exc:
            pytest.fail(f"live client setup failed ({type(exc).__name__})", pytrace=False)
    # httpx logs each URL (uuid, line numbers) at INFO and httpcore the headers at DEBUG: keep them out of
    # `--log-level`/`--log-cli-level` output.
    quiet = {name: logging.getLogger(name) for name in ("httpx", "httpcore")}
    levels = {name: logger.level for name, logger in quiet.items()}
    for logger in quiet.values():
        logger.setLevel(logging.WARNING)
    try:
        yield client
    finally:
        client.close()
        for name, logger in quiet.items():
            logger.setLevel(levels[name])


def call(fn: Callable[[], T], what: str, *, optional: bool = False) -> T:
    """One request to DIGI. Errors become a skip, a stop or a failure that names only the error code."""
    try:
        return fn()
    except Blocked:
        pytest.exit("DIGI blocked or rate-limited the requests: the live tests stop here", returncode=1)
    except (AuthExpired, NotAuthenticated):
        pytest.skip("DIGI did not accept the session (it lasts 15 minutes): sign in again")
    except DigiError as exc:
        if optional and isinstance(exc, NotFound):
            pytest.skip(f"{what}: not available for this account (not_found)")
        failure = f"{what}: DIGI request failed ({exc.code})"
    except Exception as exc:
        failure = f"{what}: the request raised {type(exc).__name__}"
    pytest.fail(failure, pytrace=False)


def parse(fn: Callable[[], T], what: str) -> T:
    """Run a normalizer. A crash is reported by its class name only: its message could carry a value."""
    try:
        return fn()
    except Exception as exc:
        failure = f"{what}: the normalizer raised {type(exc).__name__}"
    pytest.fail(failure, pytrace=False)


def missing(obj: Any, required: tuple[str, ...], where: str) -> list[str]:
    """Names (never values) of the required fields that are None or empty."""
    assert is_dataclass(obj), f"{where}: got {type(obj).__name__}"
    names = {f.name for f in fields(obj)}
    out = []
    for name in required:
        value = getattr(obj, name) if name in names else None
        if value is None or value == "" or value == []:
            out.append(f"{where}.{name} is empty ({type(value).__name__})")
    return out


@pytest.fixture(scope="module")
def contracts(live: DigiClient) -> list[Contract]:
    raw = call(live.contracts, "getUserContracts")
    found = parse(lambda: parse_contracts(raw), "parse_contracts")
    for ct in found:
        if not ct.lines and ct.id:
            # Same fallback as `digi contracts`: some contracts list their products separately.
            packages = call(lambda ct=ct: live.packages_by_contract(ct.id), "getUserPackagesByContract")
            ct.lines = parse(lambda ct=ct, packages=packages: parse_packages(packages, ct.id), "parse_packages")
    return found


def lines_of(contracts: list[Contract], kind: str) -> list[Line]:
    return [ln for ct in contracts for ln in ct.lines if ln.kind == kind]


# -- tests -------------------------------------------------------------------------------------------------


def test_contracts_and_lines(contracts: list[Contract]) -> None:
    assert contracts, "getUserContracts: no contracts"
    problems: list[str] = []
    for i, ct in enumerate(contracts):
        problems += missing(ct, ("id",), f"contract[{i}]")
        if ct.is_prepaid is None:
            problems.append(f"contract[{i}].is_prepaid is None")
        for j, ln in enumerate(ct.lines):
            required = ("id", "kind", "kind_label") + (("msisdn",) if ln.kind == "mobile" else ())
            problems += missing(ln, required, f"contract[{i}].line[{j}]")
    assert not problems
    assert any(ct.lines for ct in contracts), "no contract has products"


def test_account(live: DigiClient) -> None:
    raw = call(live.user_info, "getUserInfo")
    account = parse(lambda: parse_account(raw), "parse_account")
    assert not missing(account, ("client_id", "name"), "account")


def test_usage_of_every_mobile_line(live: DigiClient, contracts: list[Contract]) -> None:
    mobiles = lines_of(contracts, "mobile")
    if not mobiles:
        pytest.skip("the account has no mobile line")
    problems: list[str] = []
    for i, ln in enumerate(mobiles):
        raw = call(lambda ln=ln: live.mobile_details(ln.id, ln.is_prepaid), "mobile line detail")
        usage = parse(lambda ln=ln, raw=raw: parse_usage(raw, ln), "parse_usage")
        where = f"usage[{i}]"
        problems += missing(usage, ("billing_end", "fetched_at"), where)
        if usage.days_left is None:
            problems.append(f"{where}.days_left is None")
        if not usage.unlimited and not usage.buckets:
            problems.append(f"{where}: no data buckets and not unlimited")
        if not usage.allowances:
            problems.append(f"{where}.allowances is empty")
        for j, bucket in enumerate(usage.buckets):
            if not 0 <= bucket.remaining_gb <= bucket.total_gb or bucket.total_gb <= 0:
                problems.append(f"{where}.buckets[{j}]: remaining_gb outside 0..total_gb")
        for j, allowance in enumerate(usage.allowances):
            problems += missing(allowance, ("measure", "category", "label", "unit"), f"{where}.allowances[{j}]")
    assert not problems


def test_services_of_the_first_mobile_line(live: DigiClient, contracts: list[Contract]) -> None:
    mobiles = [ln for ln in lines_of(contracts, "mobile") if ln.msisdn]
    if not mobiles:
        pytest.skip("the account has no mobile line")
    msisdn = mobiles[0].msisdn
    assert msisdn is not None
    status = call(lambda: live.services_status(msisdn), "getPackageServicesStatus")
    services = parse(lambda: parse_services(("services", status)), "parse_services")
    assert services, "getPackageServicesStatus: no services recognized"
    assert all(isinstance(s.active, bool) and s.key for s in services)


def test_postpaid_invoices(live: DigiClient, contracts: list[Contract]) -> None:
    postpaid = [ct for ct in contracts if ct.is_prepaid is False and ct.id]
    if not postpaid:
        pytest.skip("the account has no postpaid contract (prepaid has no invoices)")
    problems: list[str] = []
    for i, ct in enumerate(postpaid):
        raw = call(lambda ct=ct: live.invoices(ct.id), "contract invoices")
        invoices = parse(lambda raw=raw: parse_invoices(raw), "parse_invoices")
        for j, inv in enumerate(invoices[:6]):
            problems += missing(inv, ("id", "date", "amount_eur", "status"), f"contract[{i}].invoices[{j}]")
    assert not problems


def test_estimated_invoice(live: DigiClient, contracts: list[Contract]) -> None:
    postpaid = [ct for ct in contracts if ct.is_prepaid is False and ct.id]
    if not postpaid:
        pytest.skip("the account has no postpaid contract (prepaid has no invoices)")
    problems: list[str] = []
    for i, ct in enumerate(postpaid):
        estimated = call(lambda ct=ct: live.estimated_invoice(ct.id), "estimated invoice", optional=True)
        est = parse(lambda estimated=estimated: parse_estimated(estimated), "parse_estimated")
        problems += missing(est, ("amount_eur",), f"contract[{i}].estimated")
    assert not problems


def test_prepaid_last_recharge(live: DigiClient, contracts: list[Contract]) -> None:
    prepaid = [ct.id for ct in contracts if ct.is_prepaid and ct.id]
    if not prepaid:
        pytest.skip("the account has no prepaid contract")
    raw = call(lambda: live.last_recharge(prepaid), "getLastRecharge", optional=True)
    recharges = parse(lambda: parse_recharges(raw), "parse_recharges")
    problems: list[str] = []
    for i, r in enumerate(recharges):
        problems += missing(r, ("date", "amount_eur"), f"recharge[{i}]")
    assert not problems


def test_notifications(live: DigiClient) -> None:
    raw = call(lambda: live.notifications(limit=5), "user-notifications")
    notifications = parse(lambda: parse_notifications(raw), "parse_notifications")
    problems: list[str] = []
    for i, n in enumerate(notifications):
        problems += missing(n, ("id", "date"), f"notification[{i}]")
    assert not problems
