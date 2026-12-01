"""The normalizers must survive whatever DIGI sends: missing fields, nulls, numbers as text, odd types, empty lists
and other envelopes. A wrong top-level shape is ``ApiChanged`` (the documented contract); anything below it is
tolerated: never ``KeyError``, ``TypeError`` or ``AttributeError``."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

import pytest

from digi_cli.errors import ApiChanged
from digi_cli.models import (
    Line,
    parse_account,
    parse_contracts,
    parse_estimated,
    parse_fiber,
    parse_invoice,
    parse_invoices,
    parse_line,
    parse_notifications,
    parse_packages,
    parse_recharges,
    parse_services,
    parse_usage,
)

TODAY = date(2026, 11, 15)
# Values of every type a JSON field can hold, plus the empty ones.
ODD_VALUES: list[Any] = [None, "", "  ", 0, -1, 1.5, True, False, [], {}, [1, "x"], {"a": {"b": None}}, "x" * 300]


def mobile(prepaid: bool = False) -> Line:
    return parse_line({"id": "9001", "type": "2", "msisdn": "600000001", "isPrepaid": prepaid}, "500001")


def tolerant(fn: Callable[[], Any]) -> Any:
    """Run a normalizer: ApiChanged is an allowed answer (returned as None), any other exception fails."""
    try:
        return fn()
    except ApiChanged:
        return None


# -- every field with every odd value -----------------------------------------------------------------------

CONTRACT_KEYS = ["id", "contractId", "alias", "contractNumber", "status", "isPrepaid", "packages", "packagesList"]
LINE_KEYS = ["id", "type", "packageTypeId", "msisdn", "alias", "productName", "product", "frontendIds", "isPrepaid"]
INVOICE_KEYS = ["id", "date", "price", "amount", "status", "url", "details"]
ACCOUNT_KEYS = ["clientId", "name", "lastName1", "lastName2", "userName", "email", "documentNumber", "isTitular"]
ESTIMATED_KEYS = ["amount", "startDate", "endDate", "date"]
RECHARGE_KEYS = ["date", "amount", "msisdn", "method"]
NOTIFICATION_KEYS = ["id", "date", "title", "body", "isRead"]


@pytest.mark.parametrize("key", CONTRACT_KEYS)
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_contract_fields(key: str, value: Any) -> None:
    contract = {"id": "500001", "packages": [{"id": "9001", "type": "2"}], key: value}
    result = tolerant(lambda: parse_contracts([contract]))
    assert result is None or len(result) == 1


@pytest.mark.parametrize("key", LINE_KEYS)
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_line_fields(key: str, value: Any) -> None:
    line = parse_line({"id": "9001", "type": "2", key: value})
    assert isinstance(line.id, str)
    assert line.kind in {"mobile", "fiber", "landline", "tv", "storage", "other"}
    assert isinstance(line.is_prepaid, bool)


@pytest.mark.parametrize("key", INVOICE_KEYS)
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_invoice_fields(key: str, value: Any) -> None:
    inv = parse_invoice({"id": "F26-0001", "price": "10,00", key: value})
    assert inv.amount_eur is None or isinstance(inv.amount_eur, float)
    assert inv.date is None or isinstance(inv.date, str)
    assert isinstance(inv.status_label, str)
    assert all(isinstance(u, str) for u in inv.detail_urls)


@pytest.mark.parametrize("key", ACCOUNT_KEYS)
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_account_fields(key: str, value: Any) -> None:
    acc = parse_account({"name": "First", "lastName1": "Last", "documentNumber": "00000000T", key: value})
    assert isinstance(acc.full_name, str)


@pytest.mark.parametrize("key", ESTIMATED_KEYS)
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_estimated_fields(key: str, value: Any) -> None:
    est = parse_estimated({"amount": "36,75", key: value})
    assert est.amount_eur is None or isinstance(est.amount_eur, float)


@pytest.mark.parametrize("key", RECHARGE_KEYS)
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_recharge_fields(key: str, value: Any) -> None:
    result = tolerant(lambda: parse_recharges([{"date": "2026-11-01", "amount": "10", key: value}]))
    assert result is None or all(r.amount_eur is None or isinstance(r.amount_eur, float) for r in result)


@pytest.mark.parametrize("key", NOTIFICATION_KEYS)
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_notification_fields(key: str, value: Any) -> None:
    [n] = parse_notifications([{"id": "1", "title": "Hello", key: value}])
    assert n.read is None or isinstance(n.read, bool)


@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
@pytest.mark.parametrize(
    "where",
    [
        "subscriber",
        "subscriber.gauge",
        "subscriber.gauge.product",
        "subscriber.gauge.product.current",
        "subscriber.gauge.product.current.amount",
        "subscriber.gauge.product.initial.unit",
        "subscriber.gauge.roaming",
        "subscriber.products",
        "subscriber.balance",
        "subscriber.additionalConsumption",
        "endBillingPeriod",
        "productFrontendId",
    ],
)
@pytest.mark.parametrize("prepaid", [False, True])
def test_usage_fields(where: str, value: Any, prepaid: bool) -> None:
    data: dict[str, Any] = {
        "endBillingPeriod": "2026-11-30",
        "subscriber": {
            "balance": "5,00",
            "gauge": {
                "product": {"initial": {"amount": 10, "unit": "GB"}, "current": {"amount": "4,5", "unit": "GB"}},
                "roaming": {"initial": {"amount": 5, "unit": "GB"}, "current": {"amount": 5, "unit": "GB"}},
            },
            "products": [{"active": True, "endDate": "2026-11-30", "CALLS": {"ONNET": {"unlimited": True}}}],
        },
    }
    *parents, last = where.split(".")
    node = data
    for part in parents:
        node = node[part]
    node[last] = value
    usage = tolerant(lambda: parse_usage(data, mobile(prepaid), today=TODAY))
    if usage is not None:
        assert isinstance(usage.remaining_gb, (int, float))  # `round(sum([]), 3)` is the int 0 with no buckets
        assert usage.days_left is None or usage.days_left >= 0
        assert all(b.total_gb > 0 for b in usage.buckets)


@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_services_any_value(value: Any) -> None:
    services = parse_services(("roaming", value), ("x", {"a": value, "status": value}), ("callsto118", value))
    assert all(isinstance(s.key, str) and s.active in (True, False) for s in services)


@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_fiber_any_value(value: Any) -> None:
    fiber_line = parse_line({"id": "9003", "type": "1"})
    fiber = parse_fiber({"speed": value, "address": value}, {"model": value}, fiber_line)
    assert fiber.speed is None or isinstance(fiber.speed, str)


# -- top level: odd shapes are an ApiChanged or an empty result, never a crash ------------------------------

TOP_LEVEL: list[Callable[[Any], Any]] = [
    parse_contracts,
    lambda d: parse_packages(d, "500001"),
    parse_invoices,
    parse_estimated,
    parse_recharges,
    parse_notifications,
    parse_account,
    lambda d: parse_usage(d, mobile(), today=TODAY),
    lambda d: parse_usage(d, mobile(prepaid=True), today=TODAY),
]


@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
@pytest.mark.parametrize("parser", TOP_LEVEL)
def test_top_level_odd_shapes(parser: Callable[[Any], Any], value: Any) -> None:
    tolerant(lambda: parser(value))


@pytest.mark.parametrize("parser", TOP_LEVEL)
def test_lists_of_odd_items_are_skipped(parser: Callable[[Any], Any]) -> None:
    tolerant(lambda: parser([None, 1, "x", [], True]))


# -- numbers as text, empty lists and envelopes --------------------------------------------------------------


def test_numbers_as_text_and_with_units() -> None:
    [inv] = parse_invoices([{"id": "F26-0001", "price": "1.234,56 €", "date": "01/11/2026"}])
    assert inv.amount_eur == 1234.56
    assert inv.date == "2026-11-01"
    usage = parse_usage(
        {
            "endBillingPeriod": "2026-11-30",
            "subscriber": {
                "balance": "3,20",
                "gauge": {"product": {"initial": {"amount": "1024", "unit": "MB"}, "current": {"amount": "512"}}},
            },
        },
        mobile(),
        today=TODAY,
    )
    assert (usage.total_gb, usage.remaining_gb, usage.balance_eur, usage.days_left) == (1.0, 0.5, 3.2, 15)


def test_ids_as_numbers_become_text() -> None:
    [contract] = parse_contracts([{"id": 500001, "packages": [{"id": 9001, "type": 2, "msisdn": 600000001}]}])
    assert contract.id == "500001"
    [line] = contract.lines
    assert (line.id, line.kind, line.msisdn, line.contract_id) == ("9001", "mobile", "600000001", "500001")


@pytest.mark.parametrize(
    ("parser", "empty"),
    [
        (parse_contracts, []),
        (parse_contracts, {"contracts": []}),
        (lambda d: parse_packages(d, "500001"), []),
        (lambda d: parse_packages(d, "500001"), {"packages": []}),
        (parse_invoices, []),
        (parse_invoices, {"invoices": []}),
        (parse_invoices, {}),
        (parse_recharges, []),
        (parse_recharges, {}),
        (parse_recharges, {"data": []}),
        (parse_notifications, []),
        (parse_notifications, {"list": []}),
    ],
)
def test_empty_lists_give_no_rows(parser: Callable[[Any], Any], empty: Any) -> None:
    assert parser(empty) == []


@pytest.mark.parametrize(
    "envelope",
    [
        lambda items: items,
        lambda items: {"contracts": items},
        lambda items: {"items": items},
    ],
)
def test_contract_envelopes(envelope: Callable[[Any], Any]) -> None:
    [contract] = parse_contracts(envelope([{"contractId": "500001", "packagesList": [{"packageId": "9001"}]}]))
    assert (contract.id, [ln.id for ln in contract.lines]) == ("500001", ["9001"])


@pytest.mark.parametrize("key", ["invoices", "items"])
def test_invoice_envelopes(key: str) -> None:
    [inv] = parse_invoices({key: [{"invoiceId": "F26-0001", "totalAmount": 12, "issueDate": "2026-11-01"}]})
    assert (inv.id, inv.amount_eur, inv.date) == ("F26-0001", 12.0, "2026-11-01")


@pytest.mark.parametrize("key", ["items", "recharges", "topups", "history"])
def test_recharge_envelopes(key: str) -> None:
    [r] = parse_recharges({key: [{"rechargeDate": "2026-11-01", "value": "10"}]})
    assert (r.date, r.amount_eur) == ("2026-11-01", 10.0)


@pytest.mark.parametrize("key", ["list", "items", "notifications"])
def test_notification_envelopes(key: str) -> None:
    [n] = parse_notifications({key: [{"notificationDetailId": 7, "subject": "Hi", "read": "1"}]})
    assert (n.id, n.title, n.read) == ("7", "Hi", True)


def test_usage_gauge_at_the_top_level() -> None:
    gauge = {"product": {"initial": {"amount": 10, "unit": "GB"}, "current": {"amount": 4, "unit": "GB"}}}
    usage = parse_usage({"gauge": gauge, "billingPeriod": {"end": "2026-11-30"}}, mobile(), today=TODAY)
    assert (usage.remaining_gb, usage.total_gb, usage.billing_end) == (4.0, 10.0, "2026-11-30")
