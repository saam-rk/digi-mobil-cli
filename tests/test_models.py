from __future__ import annotations

from datetime import date

import pytest

from conftest import load
from digi_cli.api.client import dig, unwrap
from digi_cli.errors import ApiChanged
from digi_cli.models import (
    parse_account,
    parse_contracts,
    parse_date,
    parse_estimated,
    parse_invoices,
    parse_number,
    parse_recharges,
    parse_services,
    parse_usage,
    to_gb,
)


def body(name: str, key: str | None = None):
    data = unwrap(load(name))
    return dig(data, key) if key else data


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12,50", 12.5),
        ("1.234,56", 1234.56),
        ("12.5", 12.5),
        (7, 7.0),
        ("38,50 €", 38.5),
        (None, None),
        ("", None),
        ({"id": 3, "n": 7}, None),
        (["12,50"], None),
        (True, None),
        pytest.param(10**400, None, id="overflowing-int"),
        pytest.param("9" * 400, None, id="overflowing-text"),
        (float("inf"), None),
        (float("nan"), None),
    ],
)
def test_parse_number(raw, expected) -> None:
    assert parse_number(raw) == expected


def test_parse_date_variants() -> None:
    assert parse_date({"day": 1, "month": "11", "year": 2026}) == date(2026, 11, 1)
    assert parse_date("2026-11-30") == date(2026, 11, 30)
    assert parse_date("30/11/2026") == date(2026, 11, 30)
    assert parse_date("2026-11-02T09:00:00Z") == date(2026, 11, 2)
    assert parse_date({"month": "x"}) is None


@pytest.mark.parametrize(
    "raw", [10**20, -(10**15), float("nan"), float("inf"), pytest.param(10**400, id="overflowing-int"), {"year": 1e309}]
)
def test_parse_date_out_of_range_timestamp_is_none(raw) -> None:
    # Each OS raises something different (OSError, OverflowError, ValueError): all of them mean "no date".
    assert parse_date(raw) is None


@pytest.mark.parametrize("placeholder", [None, "", {}, []])
@pytest.mark.parametrize(("parser", "key"), [(parse_contracts, "contracts"), (parse_invoices, "invoices")])
def test_populated_items_alias_is_used_when_primary_is_empty(parser, key, placeholder) -> None:
    [item] = parser({key: placeholder, "items": [{"id": "example"}]})
    assert item.id == "example"


def test_to_gb_units() -> None:
    assert to_gb(512, "MB") == 0.5
    assert to_gb("1,5", "GB") == 1.5


def test_account_masks_document() -> None:
    acc = parse_account(body("user_info.json", "getUserInfo"))
    assert acc.full_name == "Ana García López"
    assert acc.document == "•••••000T"
    assert parse_account(body("user_info.json", "getUserInfo"), reveal=True).document == "00000000T"


def test_contracts_and_lines() -> None:
    contracts = parse_contracts(body("contracts.json", "getUserContracts"))
    assert len(contracts) == 2
    kinds = [ln.kind for ln in contracts[0].lines]
    assert kinds == ["mobile", "mobile", "fiber", "tv"]
    assert contracts[1].is_prepaid is True
    assert contracts[0].lines[1].unlimited is True


def test_contracts_bad_shape() -> None:
    with pytest.raises(ApiChanged):
        parse_contracts({"weird": True})


def test_usage_buckets_and_totals() -> None:
    line = parse_contracts(body("contracts.json", "getUserContracts"))[0].lines[0]
    u = parse_usage(body("postpaid_mobile.json"), line, today=date(2026, 11, 27))
    assert [b.kind for b in u.buckets] == ["product", "accumulated", "extra"]
    assert u.buckets[0].remaining_gb == 31.4 and u.buckets[0].total_gb == 50
    assert u.buckets[1].remaining_gb == 62.5
    assert u.buckets[2].remaining_gb == 0.5  # 512 MB
    assert u.remaining_gb == pytest.approx(94.4)
    assert u.days_left == 3
    assert u.extra_charges_eur["sms"] == 0.15
    d = u.to_dict()
    assert "raw" not in d and d["buckets"][0]["percent_left"] == 62.8


def test_usage_unlimited() -> None:
    line = parse_contracts(body("contracts.json", "getUserContracts"))[0].lines[1]
    u = parse_usage(body("unlimited_mobile.json"), line)
    assert u.unlimited is True and u.buckets == []


def test_usage_rejects_unknown_shape() -> None:
    line = parse_contracts(body("contracts.json", "getUserContracts"))[0].lines[0]
    with pytest.raises(ApiChanged):
        parse_usage({"foo": 1}, line)


def test_recharges_last_recharge_keyed_by_msisdn() -> None:
    real_shape = {
        "result": 1,
        "data": {"600000003": {"amount": 10, "date": {"year": "2026", "month": "11", "day": "12", "hour": "18"}}},
    }
    [r] = parse_recharges(real_shape)
    assert (r.msisdn, r.amount_eur, r.date) == ("600000003", 10.0, "2026-11-12")


def test_recharges_list_shape_and_empty_results() -> None:
    [r] = parse_recharges([{"date": "2026-11-12", "amount": "10,00", "msisdn": "600000003"}])
    assert r.amount_eur == 10.0 and r.date == "2026-11-12"
    for key in ("items", "recharges", "topups", "history"):
        assert parse_recharges({key: []}) == []
    assert parse_recharges([]) == []
    assert parse_recharges({}) == []
    assert parse_recharges({"result": 1, "data": {}}) == []


@pytest.mark.parametrize(
    "data",
    [
        {"result": 1, "something": "else"},
        {"data": {"600000003": {"unknown": 1}}},
        {"data": {"metadata": {"value": 5}}},
        {"data": False},
        {"items": 3},
        {"history": ["unknown"]},
    ],
)
def test_recharges_unknown_shape_is_an_error_not_an_empty_row(data) -> None:
    with pytest.raises(ApiChanged):
        parse_recharges(data)


def test_invoices_sorted_and_status() -> None:
    inv = parse_invoices(body("invoices.json"))
    assert inv[0].id == "F26-0011" and inv[0].status_label == "Pending"
    assert inv[0].amount_eur == 38.5
    assert inv[0].detail_urls
    assert [i.date for i in inv] == sorted([i.date for i in inv], reverse=True)
    assert inv[3].has_pdf is False


def test_estimated() -> None:
    est = parse_estimated(body("estimated_invoice.json"))
    assert est.amount_eur == 36.75 and est.period_end == "2026-11-30"


def test_services_merge() -> None:
    svcs = parse_services(
        ("services", body("services.json", "packageServicesStatus")),
        ("commercialcallsblock", body("commercial_block.json")),
        ("callsto118", body("calls118.json", "callsTo118NumberStatus")),
    )
    by_key = {s.key: s.active for s in svcs}
    assert by_key["voicemail"] is True
    assert by_key["callwaiting"] is False
    assert by_key["callnotification"] is True
    assert by_key["roaming"] is True
    assert by_key["commercialcallsblock"] is True
    assert by_key["callsto118"] is False


def test_unwrap_result_items() -> None:
    assert unwrap({"data": {"_result": {"items": [1, 2]}}}) == [1, 2]
    assert unwrap({"data": {"_result": {"a": 1}}}) == {"a": 1}
    assert unwrap({"data": [3]}) == [3]


def test_prepaid_usage_ends_at_the_estimated_termination_date() -> None:
    # Real prepaid shape: no billing period, only the date the current bundle ends.
    data = body("prepaid_mobile.json")
    data.update(
        startBillingPeriod=None,
        endBillingPeriod=None,
        estimatedTerminationDate={"year": "2026", "month": "12", "day": "05", "hour": "23", "minute": "59"},
    )
    line = parse_contracts(body("contracts.json", "getUserContracts"))[1].lines[0]
    u = parse_usage(data, line, today=date(2026, 11, 29))
    assert (u.billing_start, u.billing_end, u.days_left) == (None, "2026-12-05", 6)

    postpaid = parse_contracts(body("contracts.json", "getUserContracts"))[0].lines[0]
    u = parse_usage(data, postpaid, today=date(2026, 11, 29))
    assert (u.billing_end, u.days_left) == (None, None)


# -- real responses ---------------------------------------------------------------
# tests/fixtures/real/ holds responses captured from a real prepaid account, anonymized: ids, names and
# the top-up channel are replaced, and every date is moved back 10 days.


def real_line():
    return parse_contracts(body("real/prepaid_contracts.json", "getUserContracts"))[0].lines[0]


def test_real_prepaid_account_and_line() -> None:
    acc = parse_account(body("real/prepaid_user_info.json", "getUserInfo"))
    assert (acc.name, acc.last_name, acc.full_name) == (None, "APELLIDO EJEMPLO", "APELLIDO EJEMPLO")
    [contract] = parse_contracts(body("real/prepaid_contracts.json", "getUserContracts"))
    [line] = contract.lines
    assert contract.is_prepaid is True and contract.number == "1000000009"
    assert (line.id, line.kind, line.msisdn) == ("9201", "mobile", "600000009")
    # Packages send the product name as a plain string under `product`.
    assert line.product == "Tarjetas de 10 Euro con saldo de 10 Euro Plan Renove"


def test_real_prepaid_usage_ends_with_the_active_bundle() -> None:
    line = real_line()
    u = parse_usage(body("real/prepaid_mobile.json"), line, today=date(2026, 11, 20))
    assert [(b.kind, b.remaining_gb, b.total_gb) for b in u.buckets] == [
        ("product", 50.0, 50.0),
        ("accumulated", 13.2, 64.26),
    ]
    assert u.unlimited is False and u.balance_eur == 0.07
    # estimatedTerminationDate was the capture day (2026-11-20 here), which gave 0 days left. The active
    # bundle, bought with the 2026-11-14 top-up, ends on 2026-12-14.
    assert (u.billing_start, u.billing_end, u.days_left) == (None, "2026-12-14", 24)
    # The package is named after the SIM card; the plan is the active bundle's, as Mi DIGI shows it.
    assert u.line is line and line.product == "50 GB + Ilimitadas"


def test_real_prepaid_usage_breakdown() -> None:
    u = parse_usage(body("real/prepaid_mobile.json"), real_line(), today=date(2026, 11, 20))
    got = [(a.bundle, a.category, a.label, a.unlimited, a.remaining, a.total, a.used, a.unit) for a in u.allowances]
    plan, older = "50 GB + Ilimitadas", "25 GB +100 Minutos"
    assert got == [
        # National data is the gauge, the same figure as the buckets; the bundle's NATIONAL (50 of 89.26) is not.
        (None, "NATIONAL", "National data", False, u.remaining_gb, u.total_gb, 51.06, "GB"),
        # Roaming adds up both bundles (11 + 8 GB, as Mi DIGI shows them), as DIGI's gauge does; `used` came in MB.
        (None, "ROAMING", "Roaming data", False, 19.0, 19.26, 0.26, "GB"),
        (plan, "FUV", "Low-speed data", False, 2.5, 2.5, 0.0, "GB"),
        # Unlimited calls come as 10000 minutes: that placeholder is not a limit.
        (plan, "ONNET", "Calls to DIGI", True, None, None, 0.0, "min"),
        (plan, "OFFNET", "Calls to other networks", True, None, None, 0.0, "min"),
        (plan, "OFFNET_INT", "International calls", False, 100.0, 100.0, 0.0, "min"),
        (plan, "OFFNET", "SMS to DIGI", False, 1000.0, 1000.0, 0.0, "SMS"),
        # Topped up twice in a month: the older bundle is not `active` but has not ended, and Mi DIGI still
        # shows its minutes ("1 min de 100") and SMS.
        (older, "FUV", "Low-speed data", False, 1.5, 1.5, 0.0, "GB"),
        (older, "ONNET", "Calls to DIGI", True, None, None, 8.0, "min"),
        (older, "OFFNET_NAT_INT", "National and international calls", False, 99.0, 100.0, 1.0, "min"),
        (older, "OFFNET", "SMS to DIGI", False, 1000.0, 1000.0, 0.0, "SMS"),
    ]
    assert [a.measure for a in u.allowances[:3]] == ["data"] * 3 and u.allowances[3].measure == "calls"
    assert {(a.bundle, a.bundle_end) for a in u.allowances if a.bundle} == {(plan, "2026-12-14"), (older, "2026-11-28")}
    assert (u.remaining_gb, u.total_gb) == (63.2, 114.26)

    # Once the older bundle ends, only the active one is left.
    u = parse_usage(body("real/prepaid_mobile.json"), real_line(), today=date(2026, 11, 29))
    assert {a.bundle for a in u.allowances} == {None, plan}


def test_usage_breakdown_edge_cases() -> None:
    line = real_line()
    data = body("real/prepaid_mobile.json")
    bundle = data["subscriber"]["products"][0]
    # Without the gauge's roaming, each bundle's; `CALL` is read like `CALLS`; unknown categories are kept.
    del data["subscriber"]["gauge"]["roaming"]
    bundle["CALL"] = {"Roaming_X": dict(bundle.pop("CALLS")["OFFNET_INT"], category="Roaming_X")}
    u = parse_usage(data, line, today=date(2026, 11, 20))
    roaming = [(a.bundle, a.remaining, a.total) for a in u.allowances if a.category == "ROAMING"]
    assert roaming == [("50 GB + Ilimitadas", 11.0, 11.26), ("25 GB +100 Minutos", 8.0, 8.0)]
    assert next(a for a in u.allowances if a.category == "Roaming_X").label == "Calls · Roaming_X"

    # A postpaid line without bundles only gets national data; an unlimited plan gets no "0 of 0".
    postpaid = parse_contracts(body("contracts.json", "getUserContracts"))[0].lines[0]
    u = parse_usage(body("postpaid_mobile.json"), postpaid, today=date(2026, 11, 20))
    assert [(a.category, a.remaining, a.total) for a in u.allowances] == [("NATIONAL", 94.4, 121.0)]
    u = parse_usage(body("unlimited_mobile.json"), postpaid, today=date(2026, 11, 20))
    assert [(a.category, a.unlimited, a.total) for a in u.allowances] == [("NATIONAL", True, None)]


def test_usage_breakdown_distinguishes_missing_remaining_from_zero() -> None:
    data = body("real/prepaid_mobile.json")
    sms = data["subscriber"]["products"][0]["SMS"]["OFFNET"]
    del sms["current"]
    u = parse_usage(data, real_line(), today=date(2026, 11, 20))
    allowance = next(a for a in u.allowances if a.measure == "sms")
    assert allowance.remaining is None and allowance.total == 1000

    sms["current"] = {"amount": 0, "unit": "SMS"}
    u = parse_usage(data, real_line(), today=date(2026, 11, 20))
    assert next(a for a in u.allowances if a.measure == "sms").remaining == 0


def test_real_prepaid_services_and_118_envelope() -> None:
    svcs = parse_services(
        ("services", body("real/prepaid_services.json", "packageServicesStatus")),
        ("callsto118", body("real/prepaid_calls118.json", "callsTo118NumberStatus")),
    )
    got = {s.key: (s.label, s.active) for s in svcs}
    assert got == {
        "callonhold": ("Call on hold", True),
        "callforwarduncondition": ("Unconditional call forwarding", False),
        "misscallnotification": ("Missed-call notification", True),
        "voicemail": ("Voicemail", False),
        "callsto118low": ("Calls to 118xx: low cost (under €0.50/min)", True),
        "callsto118medium": ("Calls to 118xx: medium cost (€0.50–1.25/min)", False),
        "callsto118high": ("Calls to 118xx: high cost (over €1.25/min)", False),
    }


def test_service_status_envelope_keeps_its_cost_labels() -> None:
    svcs = parse_services(("services", {"success": True, "status": {"LOW": True}}))
    assert [(s.key, s.label, s.active) for s in svcs] == [("serviceslow", "services: low cost (under €0.50/min)", True)]


def test_unknown_118_level_keeps_its_name() -> None:
    svcs = parse_services(("callsto118", {"success": True, "status": {"PREMIUM": False}}))
    assert [(s.key, s.label, s.active) for s in svcs] == [("callsto118premium", "Calls to 118xx: premium", False)]


def test_real_prepaid_topups_keep_the_channel() -> None:
    rs = parse_recharges(body("real/prepaid_topup_history.json", "getTopupHistory"))
    assert [(r.date, r.amount_eur, r.method) for r in rs][:2] == [
        ("2026-11-14", 7.0, "BancoWEB"),
        ("2026-10-29", 5.0, "BancoWEB"),
    ]


@pytest.mark.parametrize("packages", [5, True, "x", {"id": "9001"}])
def test_contract_with_packages_that_are_not_a_list_has_no_lines(packages) -> None:
    [contract] = parse_contracts([{"id": "500001", "packages": packages}])
    assert contract.lines == []


@pytest.mark.parametrize("items", [5, True, "abc", {"id": "F26-0001"}])
def test_invoices_that_are_not_a_list_are_an_api_change(items) -> None:
    with pytest.raises(ApiChanged):
        parse_invoices({"invoices": items})


def test_an_empty_list_inside_the_envelope_is_no_rows_not_an_api_change() -> None:
    # A new postpaid contract has no invoices yet: DIGI's envelope is still there, with an empty list.
    assert parse_invoices({"invoices": []}) == []
    assert parse_invoices({"items": []}) == []
    assert parse_contracts({"contracts": []}) == []


@pytest.mark.parametrize("details", [5, "x", {"url": "https://midigi-backend-es.digimobil.es/v2/x"}])
def test_invoice_details_that_are_not_a_list_are_ignored(details) -> None:
    [inv] = parse_invoices([{"id": "F26-0001", "price": "10,00", "details": details}])
    assert inv.detail_urls == []
    assert inv.amount_eur == 10.0


@pytest.mark.parametrize("bad", ["5", [1], 7])
def test_gauge_amounts_that_are_not_objects_are_ignored(bad) -> None:
    line = parse_contracts(body("contracts.json", "getUserContracts"))[0].lines[0]
    gauge = {
        "product": {"initial": {"amount": 10, "unit": "GB"}, "current": bad},
        "rollovered": {"initial": bad, "current": {"amount": 1, "unit": "GB"}},
    }
    usage = parse_usage({"subscriber": {"gauge": gauge}}, line, today=date(2026, 11, 15))
    assert [(b.kind, b.remaining_gb, b.total_gb) for b in usage.buckets] == [("product", 0.0, 10.0)]
