"""Normalizers: turn raw DIGI responses into stable structures.

The real shape of the API is not documented (see docs/API.md). That is why every field is looked up
under several aliases (``pick``) and nothing raises ``KeyError``: if something important is missing,
``ApiChanged`` is raised.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from math import isfinite
from typing import Any

from digi_cli.errors import ApiChanged
from digi_cli.i18n import mark
from digi_cli.redact import mask_document, redact

# -- utilities ----------------------------------------------------------------

PACKAGE_KINDS = {"1": "fiber", "2": "mobile", "3": "landline", "6": "storage", "7": "tv"}
KIND_LABELS = {
    "mobile": mark("Mobile"),
    "fiber": mark("Fiber"),
    "landline": mark("Landline"),
    "tv": mark("TV"),
    "storage": mark("Storage"),
    "other": mark("Other"),
}
UNLIMITED_FRONTEND_IDS = {"29", "30", "31", "32", "33"}
INVOICE_STATUS = {
    "paid": mark("Paid"),
    "unpaid": mark("Pending"),
    "partiallypayed": mark("Partially paid"),
    "partiallypaid": mark("Partially paid"),
    "nextpayment": mark("Upcoming"),
}


def pick(data: Any, *keys: str, default: Any = None) -> Any:
    """First non-empty value among several keys; supports dotted paths (``a.b.c``)."""
    if not isinstance(data, dict):
        return default
    for key in keys:
        cur: Any = data
        for part in key.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                cur = None
                break
        if cur not in (None, "", [], {}):
            return cur
    return default


def list_under(data: Any, *keys: str) -> Any:
    """Accept a bare list or an aliased field. An empty list is valid if no alias has a non-empty value."""
    if isinstance(data, list):
        return data
    value = pick(data, *keys)
    if value is None and isinstance(data, dict) and any(data.get(key) == [] for key in keys):
        return []
    return value


def to_str(v: Any) -> str | None:
    return None if v is None else str(v).strip() or None


def parse_number(v: Any) -> float | None:
    """``"12,50"`` → 12.5 · ``"1.234,56"`` → 1234.56 · ``"12.5"`` → 12.5 · ``7`` → 7.0"""
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        return None  # a dict or list would otherwise become the digits of its text: {"id": 3, "n": 7} → 37
    if isinstance(v, str):
        v = re.sub(r"[^\d,.\-]", "", v)
        if "," in v and "." in v:
            v = v.replace(".", "").replace(",", ".") if v.rfind(",") > v.rfind(".") else v.replace(",", "")
        elif "," in v:
            v = v.replace(",", ".")
    try:
        number = float(v)
    except (OverflowError, ValueError):
        return None
    return number if isfinite(number) else None


def to_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        s = v.strip().lower()
        if s in {"1", "true", "si", "sí", "on", "active", "activo", "activated", "yes"}:
            return True
        if s in {"0", "false", "no", "off", "inactive", "inactivo", "deactivated"}:
            return False
    return None


def parse_date(v: Any) -> date | None:
    """Accepts ``{"day":1,"month":"11","year":2026}``, ISO, ``dd/mm/yyyy`` and timestamps."""
    if v is None:
        return None
    if isinstance(v, dict):
        year, month = v.get("year"), v.get("month")
        if year is None or month is None:
            return None
        try:
            y, m, d = int(year), int(month), int(v.get("day") or 1)
            return date(y, m, d)
        except (OverflowError, TypeError, ValueError):
            return None
    if isinstance(v, (int, float)):
        try:
            ts = v / 1000 if v > 10**11 else v
            return datetime.fromtimestamp(ts, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):  # out of range or NaN: which one depends on the OS
            return None
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def to_gb(amount: Any, unit: Any) -> float | None:
    n = parse_number(amount)
    if n is None:
        return None
    u = (str(unit or "GB")).strip().upper()
    if u in {"MB", "MIB"}:
        return round(n / 1024, 3)
    if u in {"KB", "KIB"}:
        return round(n / 1024 / 1024, 6)
    if u in {"TB", "TIB"}:
        return n * 1024
    return n


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


class Model:
    def to_dict(self, include_raw: bool = False) -> dict[str, Any]:
        out = asdict(self)  # type: ignore[call-overload]
        _strip_raw(out) if not include_raw else _redact_raw(out)
        return out


def _strip_raw(obj: Any) -> None:
    if isinstance(obj, dict):
        obj.pop("raw", None)
        for v in obj.values():
            _strip_raw(v)
    elif isinstance(obj, list):
        for v in obj:
            _strip_raw(v)


def _redact_raw(obj: Any) -> None:
    """``raw`` keeps DIGI's shape for debugging, with secrets and personal data redacted like the logs."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "raw":
                obj[k] = redact(v)
            else:
                _redact_raw(v)
    elif isinstance(obj, list):
        for v in obj:
            _redact_raw(v)


# -- account ----------------------------------------------------------------------


@dataclass
class Account(Model):
    client_id: str | None
    name: str | None
    last_name: str | None
    username: str | None
    email: str | None
    phone_contact: str | None
    document: str | None
    is_titular: bool | None
    commercial_communications: bool | None
    raw: Any = None

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.name, self.last_name) if p) or (self.username or "")


def parse_account(data: Any, reveal: bool = False) -> Account:
    if not isinstance(data, dict):
        raise ApiChanged("getUserInfo does not return an object.")
    doc = to_str(pick(data, "documentNumber", "document", "nif"))
    last = " ".join(p for p in (to_str(data.get("lastName1")), to_str(data.get("lastName2"))) if p) or to_str(
        pick(data, "lastName", "surname")
    )
    return Account(
        client_id=to_str(pick(data, "clientId", "id")),
        name=to_str(pick(data, "name", "firstName")),
        last_name=last,
        username=to_str(pick(data, "userName", "username")),
        email=to_str(pick(data, "email")),
        phone_contact=to_str(pick(data, "phoneContact", "phoneNumber", "phone")),
        document=doc if reveal else mask_document(doc),
        is_titular=to_bool(data.get("isTitular")),
        commercial_communications=to_bool(data.get("allowCommercialCommunication")),
        raw=data,
    )


# -- contracts and lines ----------------------------------------------------------


@dataclass
class Line(Model):
    id: str
    contract_id: str | None
    kind: str
    kind_label: str
    type_code: str | None
    msisdn: str | None
    alias: str | None
    product: str | None
    frontend_id: str | None
    is_prepaid: bool
    status: str | None
    raw: Any = None

    @property
    def title(self) -> str:
        return self.alias or self.product or self.kind_label

    @property
    def unlimited(self) -> bool:
        return (self.frontend_id or "") in UNLIMITED_FRONTEND_IDS


@dataclass
class Contract(Model):
    id: str
    alias: str | None
    number: str | None
    status: str | None
    is_prepaid: bool | None
    lines: list[Line] = field(default_factory=list)
    raw: Any = None

    @property
    def title(self) -> str:
        return self.alias or (f"Contract {self.number}" if self.number else f"Contract {self.id}")


def _kind(type_code: Any) -> str:
    return PACKAGE_KINDS.get(str(type_code).strip() if type_code is not None else "", "other")


def _product_name(p: dict[str, Any]) -> str | None:
    name = pick(p, "productName", "name", "description")
    if name is None and isinstance(p.get("product"), str):
        name = p["product"]  # getUserContracts packages: a plain string
    if name is None:
        name = pick(p, "product.name", "templateName", "tariffName")
    return to_str(name)


def parse_line(p: dict[str, Any], contract_id: str | None = None) -> Line:
    type_code = to_str(pick(p, "type", "packageTypeId", "familyType"))
    kind = _kind(type_code)
    msisdn = to_str(
        pick(
            p,
            "msisdn",
            "phoneNumber",
            "phone",
            "number",
            "packageIdentifier",
            "identifier",
            "subscriber.msisdn",
        )
    )
    if msisdn and kind != "mobile" and kind != "landline" and not msisdn.isdigit():
        msisdn = None
    return Line(
        id=str(pick(p, "id", "packageId", "idPackage", default="")),
        contract_id=to_str(pick(p, "contractId", "idContract", default=contract_id)),
        kind=kind,
        kind_label=KIND_LABELS[kind],
        type_code=type_code,
        msisdn=msisdn,
        alias=to_str(pick(p, "alias", "packageAlias")),
        product=_product_name(p),
        frontend_id=to_str(pick(p, "frontendIds", "productFrontendId", "frontendId")),
        is_prepaid=bool(to_bool(pick(p, "isPrepaid", "prepaid")) or False),
        status=to_str(pick(p, "status", "state")),
        raw=p,
    )


def parse_contracts(data: Any) -> list[Contract]:
    items = list_under(data, "contracts", "items")
    if not isinstance(items, list):
        raise ApiChanged("getUserContracts does not return a list of contracts.")
    contracts: list[Contract] = []
    for c in items:
        if not isinstance(c, dict):
            continue
        cid = str(pick(c, "id", "contractId", "idContract", default=""))
        pkgs = pick(c, "packages", "packagesList", default=[])
        lines = [parse_line(p, cid) for p in pkgs if isinstance(p, dict)] if isinstance(pkgs, list) else []
        prepaid = to_bool(pick(c, "isPrepaid", "prepaid"))
        if prepaid is None and lines:
            prepaid = all(line.is_prepaid for line in lines)
        contracts.append(
            Contract(
                id=cid,
                alias=to_str(pick(c, "alias", "contractAlias")),
                number=to_str(pick(c, "contractNumber", "number", "code", "contractCode")),
                status=to_str(pick(c, "status", "state")),
                is_prepaid=prepaid,
                lines=lines,
                raw=c,
            )
        )
    return contracts


def parse_packages(data: Any, contract_id: str) -> list[Line]:
    items = data if isinstance(data, list) else pick(data, "packages", "items", default=[])
    if not isinstance(items, list):
        raise ApiChanged("getUserPackagesByContract does not return a list.")
    return [parse_line(p, contract_id) for p in items if isinstance(p, dict)]


# -- usage -----------------------------------------------------------------------


@dataclass
class Bucket(Model):
    kind: str  # product | accumulated | extra
    label: str
    remaining_gb: float
    total_gb: float
    unit: str = "GB"
    measured: bool = True

    @property
    def percent_left(self) -> float:
        return 0.0 if self.total_gb <= 0 else max(0.0, min(100.0, self.remaining_gb / self.total_gb * 100))

    def to_dict(self, include_raw: bool = False) -> dict[str, Any]:
        d = super().to_dict(include_raw)
        d.pop("measured")  # Keep the existing usage JSON shape, including its zero fallback.
        d["percent_left"] = round(self.percent_left, 1)
        d["used_gb"] = round(max(self.total_gb - self.remaining_gb, 0), 3)
        return d


@dataclass
class Allowance(Model):
    """One allowance of the line: national or roaming data, a kind of call, SMS."""

    measure: str  # data | calls | sms
    category: str  # as DIGI sends it: NATIONAL, ROAMING, FUV, ONNET, OFFNET, OFFNET_INT…
    label: str
    unlimited: bool
    remaining: float | None  # None when unlimited or DIGI did not send a usable amount
    total: float | None
    used: float | None
    unit: str  # GB | min | SMS
    bundle: str | None = None  # the bundle it belongs to; None for data shared by every bundle
    bundle_end: str | None = None


@dataclass
class Usage(Model):
    line: Line
    unlimited: bool
    buckets: list[Bucket]
    remaining_gb: float
    total_gb: float
    billing_start: str | None
    billing_end: str | None
    days_left: int | None
    balance_eur: float | None
    is_blocked: bool | None
    extra_charges_eur: dict[str, float]
    allowances: list[Allowance]
    fetched_at: str
    raw: Any = None

    @property
    def available_gb(self) -> float | None:
        """Only report a finite allowance when DIGI supplied the current amounts."""
        if self.unlimited or not self.buckets or not all(b.measured for b in self.buckets):
            return None
        return self.remaining_gb

    @property
    def period_elapsed(self) -> float | None:
        """Fraction of the period elapsed at fetch time, using the same dates as days_left."""
        if not self.billing_start or not self.billing_end or self.days_left is None:
            return None
        duration = (date.fromisoformat(self.billing_end) - date.fromisoformat(self.billing_start)).days
        if duration <= 0 or self.days_left > duration:
            return None
        return 1 - self.days_left / duration

    @property
    def daily_gb(self) -> float | None:
        remaining = self.available_gb
        if remaining is None or remaining <= 0 or not self.days_left:
            return None
        if self.billing_start and self.period_elapsed is None:
            return None
        return remaining / self.days_left

    def to_dict(self, include_raw: bool = False) -> dict[str, Any]:
        d = super().to_dict(include_raw)
        d["buckets"] = [b.to_dict(include_raw) for b in self.buckets]
        d["line"] = self.line.to_dict(include_raw)
        return d


BUCKET_LABELS = {"product": mark("Plan"), "accumulated": mark("Rollover"), "extra": mark("Extra")}


def _bucket(gauge: dict[str, Any], key: str, kind: str) -> Bucket | None:
    node = gauge.get(key)
    if not isinstance(node, dict):
        return None
    cur, ini = (part if isinstance(part, dict) else {} for part in (node.get("current"), node.get("initial")))
    total = to_gb(ini.get("amount"), ini.get("unit"))
    if not total or total <= 0:
        return None
    remaining = to_gb(cur.get("amount"), cur.get("unit") or ini.get("unit"))
    return Bucket(
        kind=kind,
        label=BUCKET_LABELS[kind],
        remaining_gb=round(remaining or 0.0, 3),
        total_gb=round(total, 3),
        measured=remaining is not None and 0 <= remaining <= total,
    )


def _active_bundle(subscriber: dict[str, Any]) -> tuple[date, dict[str, Any]] | None:
    """The active prepaid bundle in ``subscriber.products`` (the one ending first) and its end date."""
    products = subscriber.get("products")
    if not isinstance(products, list):
        return None
    active = [
        (d, p)
        for p in products
        if isinstance(p, dict) and to_bool(p.get("active")) is True
        for d in [parse_date(p.get("endDate"))]
        if d
    ]
    return min(active, key=lambda a: a[0]) if active else None


ALLOWANCE_MEASURES = (("data", ("DATA",)), ("calls", ("CALLS", "CALL")), ("sms", ("SMS",)))
ALLOWANCE_LABELS = {
    ("data", "NATIONAL"): mark("National data"),
    ("data", "ROAMING"): mark("Roaming data"),
    ("data", "FUV"): mark("Low-speed data"),
    ("calls", "ONNET"): mark("Calls to DIGI"),
    ("calls", "OFFNET"): mark("Calls to other networks"),
    ("calls", "OFFNET_INT"): mark("International calls"),
    ("calls", "OFFNET_NAT_INT"): mark("National and international calls"),
    # Tagged OFFNET, but Mi DIGI shows them as "SMS a DIGI".
    ("sms", "OFFNET"): mark("SMS to DIGI"),
}
ALLOWANCE_UNITS = {"MIN": "min", "MINS": "min", "MINUTES": "min", "SMS": "SMS"}


def _allowance(
    node: Any, measure: str, category: str, bundle: str | None = None, bundle_end: date | None = None
) -> Allowance | None:
    """``{"initial": …, "current": …, "used": …, "unlimited": …}``; each amount carries its own unit."""
    if not isinstance(node, dict):
        return None
    parts = (node.get(key) for key in ("initial", "current", "used"))
    ini, cur, use = (part if isinstance(part, dict) else {} for part in parts)
    unlimited = to_bool(node.get("unlimited")) is True

    def amount(part: dict[str, Any]) -> float | None:
        if measure == "data":
            return to_gb(part.get("amount"), part.get("unit") or ini.get("unit"))
        return parse_number(part.get("amount"))

    total, remaining, used = amount(ini), amount(cur), amount(use)
    if used is None and total is not None and remaining is not None:
        used = max(total - remaining, 0.0)
    if not unlimited and total is None:
        return None
    unit = "GB" if measure == "data" else str(ini.get("unit") or cur.get("unit") or "").strip().upper()
    label = ALLOWANCE_LABELS.get((measure, category.upper())) or f"{measure.capitalize()} · {category}"
    return Allowance(
        measure=measure,
        category=category,
        label=label,
        unlimited=unlimited,
        # An unlimited allowance comes with a placeholder amount (10000 minutes): it is not a real limit.
        remaining=None if unlimited or remaining is None else round(remaining, 3),
        total=None if unlimited else round(total or 0.0, 3),
        used=None if used is None else round(used, 3),
        unit=ALLOWANCE_UNITS.get(unit) or unit or {"calls": "min", "sms": "SMS"}.get(measure, ""),
        bundle=bundle,
        bundle_end=_iso(bundle_end),
    )


def _live_bundles(subscriber: dict[str, Any], today: date) -> list[tuple[date | None, dict[str, Any]]]:
    """Bundles in ``subscriber.products`` that have not ended yet, the active one first.

    Topping up twice in a month leaves two bundles running: only the newest is ``active``, but Mi DIGI still
    shows the older one, with its own minutes, SMS and roaming, until its ``endDate``."""
    products = subscriber.get("products")
    if not isinstance(products, list):
        return []
    live = [
        (end, p)
        for p in products
        if isinstance(p, dict)
        for end in [parse_date(p.get("endDate"))]
        if (end >= today if end else to_bool(p.get("active")) is True)
    ]
    return sorted(live, key=lambda b: (to_bool(b[1].get("active")) is not True, b[0] or date.max))


def _allowances(
    gauge: dict[str, Any], bundles: list[tuple[date | None, dict[str, Any]]], buckets: list[Bucket], unlimited: bool
) -> list[Allowance]:
    """National and roaming data from DIGI's gauge, which adds up every bundle (the same figures as ``buckets``);
    calls, SMS and low-speed data per bundle, the only place DIGI sends them (they cannot be added up)."""
    out: list[Allowance] = []
    if unlimited:
        out.append(Allowance("data", "NATIONAL", "National data", True, None, None, None, "GB"))
    elif buckets:
        remaining, total = sum(b.remaining_gb for b in buckets), sum(b.total_gb for b in buckets)
        used = round(max(total - remaining, 0), 3)
        remaining, total = round(remaining, 3), round(total, 3)
        out.append(Allowance("data", "NATIONAL", "National data", False, remaining, total, used, "GB"))
    roaming = _allowance(gauge.get("roaming"), "data", "ROAMING")
    if roaming:
        out.append(roaming)
    shared = {"NATIONAL", "ROAMING"} if roaming else {"NATIONAL"}  # else each bundle's roaming
    for end, bundle in bundles:
        name = to_str(pick(bundle, "commercialInfo.tradeName", "commercialInfo.name", "code"))
        for measure, keys in ALLOWANCE_MEASURES:
            group = pick(bundle, *keys)
            if not isinstance(group, dict):
                continue
            for key, node in group.items():
                category = str(key)
                if measure == "data" and category.upper() in shared:
                    continue  # already taken from the gauge
                a = _allowance(node, measure, category, name, end)
                if a:
                    out.append(a)
    return out


def parse_usage(data: Any, line: Line, today: date | None = None) -> Usage:
    if not isinstance(data, dict):
        raise ApiChanged("The mobile line detail is not an object.")
    raw_subscriber = data.get("subscriber")
    subscriber = raw_subscriber if isinstance(raw_subscriber, dict) else {}
    raw_gauge = subscriber.get("gauge")
    if not isinstance(raw_gauge, dict) and "subscriber" not in data and "gauge" not in data:
        raise ApiChanged("The line detail does not include `subscriber.gauge`.")
    if not isinstance(raw_gauge, dict) or not raw_gauge:
        raw_gauge = data.get("gauge")
    gauge = raw_gauge if isinstance(raw_gauge, dict) else {}

    buckets = [
        b
        for b in (
            _bucket(gauge, "product", "product"),
            _bucket(gauge, "rollovered", "accumulated"),
            _bucket(gauge, "extra", "extra"),
        )
        if b
    ]
    frontend = to_str(pick(data, "productFrontendId", "frontendId")) or line.frontend_id
    unlimited = (frontend or "") in UNLIMITED_FRONTEND_IDS

    start = parse_date(pick(data, "startBillingPeriod", "billingPeriod.start"))
    end = parse_date(pick(data, "endBillingPeriod", "billingPeriod.end"))
    bundle = _active_bundle(subscriber) if line.is_prepaid else None
    if bundle:
        # A prepaid package is named after the SIM card ("Tarjetas de 10 Euro…"); the plan the user
        # bought (e.g. "50 GB + Ilimitadas", as Mi DIGI shows it) is the active bundle's.
        plan = to_str(pick(bundle[1], "commercialInfo.tradeName", "commercialInfo.name"))
        if plan:
            line.product = plan
    if end is None and line.is_prepaid:
        # Prepaid lines send no billing period. Each top-up buys a bundle in `subscriber.products`
        # with its own `endDate`: Mi DIGI shows it as the renewal date. In a real response
        # `estimatedTerminationDate` was the day of the query, so it is only the fallback.
        end = bundle[0] if bundle else parse_date(data.get("estimatedTerminationDate"))
    today = today or date.today()
    days_left = (end - today).days if end else None
    if days_left is not None:
        days_left = max(days_left, 0)

    extra_charges: dict[str, float] = {}
    add = subscriber.get("additionalConsumption")
    if isinstance(add, dict):
        for k, v in add.items():
            n = parse_number(v)
            if n is not None:
                extra_charges[str(k).lower()] = n

    if line.frontend_id is None and frontend:
        line.frontend_id = frontend

    return Usage(
        line=line,
        unlimited=unlimited,
        buckets=buckets,
        remaining_gb=round(sum(b.remaining_gb for b in buckets), 3),
        total_gb=round(sum(b.total_gb for b in buckets), 3),
        billing_start=_iso(start),
        billing_end=_iso(end),
        days_left=days_left,
        balance_eur=parse_number(subscriber.get("balance")),
        is_blocked=to_bool(subscriber.get("isBlocked")),
        extra_charges_eur=extra_charges,
        allowances=_allowances(gauge, _live_bundles(subscriber, today), buckets, unlimited),
        fetched_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        raw=data,
    )


# -- invoices ------------------------------------------------------------------------


@dataclass
class Invoice(Model):
    id: str | None
    date: str | None
    amount_eur: float | None
    status: str | None
    status_label: str
    has_pdf: bool
    url: str | None = None
    detail_urls: list[str] = field(default_factory=list)
    raw: Any = None

    @property
    def pending(self) -> bool:
        return (self.status or "").lower() in {"unpaid", "partiallypayed", "partiallypaid"}


def parse_invoice(inv: dict[str, Any]) -> Invoice:
    status = to_str(pick(inv, "status", "state"))
    url = to_str(pick(inv, "url", "pdfUrl", "downloadUrl"))
    raw_details = inv.get("details")
    details = [
        detail_url
        for d in (raw_details if isinstance(raw_details, list) else [])
        if isinstance(d, dict) and isinstance(detail_url := d.get("url"), str)
    ]
    return Invoice(
        id=to_str(pick(inv, "id", "invoiceId", "number", "invoiceNumber")),
        date=_iso(parse_date(pick(inv, "date", "invoiceDate", "issueDate"))),
        amount_eur=parse_number(pick(inv, "price", "amount", "total", "totalAmount", "importe")),
        status=status,
        status_label=INVOICE_STATUS.get((status or "").lower(), status or "—"),
        has_pdf=bool(url),
        url=url,
        detail_urls=details,
        raw=inv,
    )


def parse_invoices(data: Any) -> list[Invoice]:
    items = list_under(data, "invoices", "items")
    if items is None and data == {}:
        return []
    if not isinstance(items, list):
        raise ApiChanged("The invoice list does not have the expected shape.")
    out = [parse_invoice(i) for i in items if isinstance(i, dict)]
    out.sort(key=lambda i: i.date or "", reverse=True)
    return out


@dataclass
class EstimatedInvoice(Model):
    amount_eur: float | None
    period_start: str | None
    period_end: str | None
    issue_date: str | None
    raw: Any = None


def parse_estimated(data: Any) -> EstimatedInvoice:
    if not isinstance(data, dict):
        raise ApiChanged("The estimated invoice is not an object.")
    return EstimatedInvoice(
        amount_eur=parse_number(pick(data, "amount", "price", "total", "estimatedAmount", "totalAmount")),
        period_start=_iso(parse_date(pick(data, "startDate", "periodStart", "startBillingPeriod"))),
        period_end=_iso(parse_date(pick(data, "endDate", "periodEnd", "endBillingPeriod"))),
        issue_date=_iso(parse_date(pick(data, "date", "issueDate", "invoiceDate"))),
        raw=data,
    )


# -- top-ups ------------------------------------------------------------------------


@dataclass
class Recharge(Model):
    date: str | None
    amount_eur: float | None
    msisdn: str | None
    method: str | None
    raw: Any = None


_RECHARGE_KEYS = ("date", "rechargeDate", "topupDate", "createdAt", "amount", "price", "value", "importe")


def _recharge_items(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if not data:
            return []
        for key in ("items", "recharges", "topups", "history"):
            if isinstance(data.get(key), list):
                return data[key]
        if any(k in data for k in _RECHARGE_KEYS):
            return [data]
        # getLastRecharge returns a mapping from phone number to latest top-up.
        inner = data.get("data")
        if isinstance(inner, dict) and all(
            re.fullmatch(r"\+?[0-9]+", k) and isinstance(v, dict) for k, v in inner.items()
        ):
            return [{**v, "msisdn": k} for k, v in inner.items()]
        if inner == []:
            return []
    raise ApiChanged("The top-ups do not have the expected shape.")


def parse_recharges(data: Any) -> list[Recharge]:
    out = []
    for r in _recharge_items(data):
        if not isinstance(r, dict) or not any(k in r for k in _RECHARGE_KEYS):
            raise ApiChanged("The top-ups do not have the expected shape.")
        out.append(
            Recharge(
                date=_iso(parse_date(pick(r, "date", "rechargeDate", "topupDate", "createdAt"))),
                amount_eur=parse_number(pick(r, "amount", "price", "value", "importe")),
                msisdn=to_str(pick(r, "msisdn", "phoneNumber")),
                method=to_str(pick(r, "method", "channel", "operator", "type", "paymentMethod")),
                raw=r,
            )
        )
    out.sort(key=lambda x: x.date or "", reverse=True)
    return out


# -- services ------------------------------------------------------------------------

SERVICE_LABELS = {
    "voicemail": mark("Voicemail"),
    "callwaiting": mark("Call waiting"),
    "callswaiting": mark("Call waiting"),
    "callnotification": mark("Missed-call notification"),
    "callsnotification": mark("Missed-call notification"),
    "roaming": mark("Roaming"),
    "premium": mark("Premium services"),
    "premiumsms": mark("Premium SMS"),
    "commercialcallsblock": mark("Commercial call blocking"),
    "callsto118": mark("Calls to 118xx"),
    "international": mark("International calls"),
    # getPackageServicesStatus keys seen in a real prepaid response
    "callonhold": mark("Call on hold"),
    "callforwarduncondition": mark("Unconditional call forwarding"),
    "misscallnotification": mark("Missed-call notification"),
}
# Levels of getCallsTo118NumberStatus as Mi DIGI names them in "Servicios Premium" (extra cost per minute, before
# indirect taxes). `true` is the switch on: calls to that level of 118xx numbers are allowed.
_118_LEVEL_LABELS = {
    "low": mark("Calls to 118xx: low cost (under €0.50/min)"),
    "medium": mark("Calls to 118xx: medium cost (€0.50–1.25/min)"),
    "high": mark("Calls to 118xx: high cost (over €1.25/min)"),
}
# Fields of a response envelope, not services (getCallsTo118NumberStatus sends them next to `status`).
_ENVELOPE_KEYS = {"success", "error", "message", "blockunpaidsuspension"}


@dataclass
class Service(Model):
    key: str
    label: str
    active: bool | None
    raw: Any = None


def parse_services(*sources: tuple[str, Any]) -> list[Service]:
    """Each source is (prefix, data). Booleans, or dicts with ``active``/``status``, become a Service."""
    out: list[Service] = []
    seen: set[str] = set()
    for prefix, data in sources:
        if data is None:
            continue
        if not isinstance(data, dict):
            b = to_bool(data)
            if b is not None and prefix not in seen:
                out.append(Service(prefix, SERVICE_LABELS.get(prefix, prefix), b, data))
                seen.add(prefix)
            continue
        levels = data.get("status")
        if isinstance(levels, dict) and _ENVELOPE_KEYS & {str(k).lower() for k in data}:
            # Real getCallsTo118NumberStatus: {"success": true, "status": {"LOW": true, "MEDIUM": false, …}}.
            # One entry per level with DIGI's boolean as is (true = allowed); unknown levels keep their bare name.
            base = SERVICE_LABELS.get(prefix, prefix)
            for level, v in levels.items():
                b = to_bool(v)
                name = str(level).lower()
                key = f"{prefix}{name}"
                if b is None or key in seen:
                    continue
                seen.add(key)
                label = _118_LEVEL_LABELS.get(name)
                if label is not None and prefix != "callsto118":
                    # Other envelopes retain their own prefix and the existing cost label.
                    label = f"{base}: {label.partition(': ')[2]}"
                out.append(Service(key, label or f"{base}: {name}", b, v))
            continue
        for k, v in data.items():
            if k.lower() in _ENVELOPE_KEYS:
                continue
            value = v
            if isinstance(v, dict):
                value = pick(v, "active", "status", "enabled", "value", "block")
            b = to_bool(value)
            if b is None:
                continue
            norm = re.sub(r"(status|active|enabled)$", "", k.lower()).replace("_", "")
            key = prefix if norm in {"", "block", "isblocked", "blocked"} else norm
            if key in seen:
                continue
            seen.add(key)
            out.append(Service(key, SERVICE_LABELS.get(key, k), b, v))
    return out


# -- fiber ----------------------------------------------------------------------------


@dataclass
class Fiber(Model):
    line: Line
    speed: str | None
    address: str | None
    status: str | None
    router_model: str | None
    router_serial: str | None
    wifi_ssid: str | None
    extras: dict[str, Any] = field(default_factory=dict)
    raw: Any = None

    def to_dict(self, include_raw: bool = False) -> dict[str, Any]:
        d = super().to_dict(include_raw)
        d["line"] = self.line.to_dict(include_raw)
        return d


def parse_fiber(details: Any, router: Any, line: Line) -> Fiber:
    details = details if isinstance(details, dict) else {}
    router = router if isinstance(router, dict) else {}
    speed = to_str(pick(details, "speed", "productSpeed", "bandwidth", "downloadSpeed", "product.speed"))
    if speed and speed.isdigit():
        speed = f"{speed} Mb"
    return Fiber(
        line=line,
        speed=speed,
        address=to_str(pick(details, "address", "installationAddress", "fullAddress")),
        status=to_str(pick(details, "status", "state", "serviceStatus")),
        router_model=to_str(pick(router, "model", "routerModel", "name", "device.model")),
        router_serial=to_str(pick(router, "serialNumber", "serial", "sn")),
        wifi_ssid=to_str(pick(router, "ssid", "wifi.ssid", "wifiName")),
        extras={k: v for k, v in details.items() if isinstance(v, (str, int, float, bool)) and k not in {"id"}},
        raw={"details": details, "router": router},
    )


# -- notifications ------------------------------------------------------------------


@dataclass
class Notification(Model):
    id: str | None
    date: str | None
    title: str | None
    body: str | None
    read: bool | None
    raw: Any = None


def parse_notifications(data: Any) -> list[Notification]:
    items = data if isinstance(data, list) else pick(data, "list", "items", "notifications", default=[])
    if not isinstance(items, list):
        raise ApiChanged("The notifications do not have the expected shape.")
    out = []
    for n in items:
        if not isinstance(n, dict):
            continue
        out.append(
            Notification(
                id=to_str(pick(n, "id", "notificationDetailId")),
                date=_iso(parse_date(pick(n, "date", "createdAt", "created_at", "sentAt"))),
                title=to_str(pick(n, "title", "subject", "name")),
                body=to_str(pick(n, "body", "message", "text", "description")),
                read=to_bool(pick(n, "isRead", "read")),
                raw=n,
            )
        )
    return out
