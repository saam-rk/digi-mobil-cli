"""An offline account for ``digi demo``. No credentials, files, browser or network are needed."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx

from digi_cli import config, session
from digi_cli.api import endpoints as ep
from digi_cli.api.client import DigiClient
from digi_cli.errors import UsageError
from digi_cli.i18n import tr
from digi_cli.models import Invoice, Line
from digi_cli.tui.service import DigiService

PREPAID = "600000001"
POSTPAID = "600000002"


def _account(today: date) -> dict[str, Any]:
    """Synthetic Mi DIGI responses. Keep the cycle and the history current even in an old installation."""

    def day(offset: int) -> str:
        return (today + timedelta(days=offset)).isoformat()

    def mobile(left: float, prepaid: bool) -> dict[str, Any]:
        return {
            "startBillingPeriod": day(-18),
            "endBillingPeriod": day(12),
            "subscriber": {
                "balance": 8.35 if prepaid else None,
                "additionalConsumption": {} if prepaid else {"SMS": 0.15},
                "gauge": {"product": {"initial": {"amount": 50, "unit": "GB"}, "current": {"amount": left}}},
            },
        }

    invoices = [
        {"id": f"DEMO-{6 - i}", "date": day(-2 - 30 * i), "price": amount, "status": "paid" if i else "unpaid"}
        for i, amount in enumerate((38.50, 37, 41.20, 35, 35, 44.90))
    ]
    return {
        ep.USER_INFO: {
            "name": "Ana",
            "lastName": "García López",
            "userName": "ana",
            "email": "ana@example.com",
            "phoneContact": PREPAID,
            "documentNumber": "00000000T",
            "clientId": "1000001",
        },
        ep.USER_CONTRACTS: [
            {
                "id": "1",
                "alias": "Viajes",
                "packages": [
                    {
                        "id": "10",
                        "type": "2",
                        "msisdn": PREPAID,
                        "alias": "Mi móvil",
                        "product": "50 GB",
                        "isPrepaid": True,
                    }
                ],
            },
            {
                "id": "2",
                "alias": "Casa",
                "packages": [
                    {"id": "20", "type": "2", "msisdn": POSTPAID, "alias": "Leo", "product": "Combo 50 GB"},
                    {"id": "21", "type": "1", "product": "Fibra 1 Gb"},
                ],
            },
        ],
        ep.PREPAID_MOBILE.format(package_id="10"): mobile(32.4, True),
        ep.POSTPAID_MOBILE.format(package_id="20"): mobile(8.2, False),
        ep.LAST_INVOICE: invoices[0],
        ep.CONTRACT_INVOICES.format(contract_id="2"): invoices,
        ep.ESTIMATED_INVOICE.format(contract_id="2"): {
            "amount": 35.15,
            "startDate": day(-18),
            "endDate": day(12),
            "date": day(13),
        },
        ep.TOPUP_HISTORY: [
            {"date": day(offset), "amount": amount, "msisdn": PREPAID, "method": method}
            for offset, amount, method in [(-18, 10, "Tarjeta"), (-48, 10, "Bizum"), (-78, 15, "Tarjeta")]
        ],
        ep.SERVICES_STATUS: {"voicemailStatus": True, "callWaitingStatus": False, "roaming": {"active": True}},
        ep.COMMERCIAL_CALLS_BLOCK.format(msisdn=PREPAID): True,
        ep.COMMERCIAL_CALLS_BLOCK.format(msisdn=POSTPAID): False,
        ep.CALLS_118: False,
        ep.PUK: {"puk": "12345678"},
        ep.FIBER.format(package_id="21"): {"speed": "1000", "status": "Activa", "address": "Calle Ejemplo 1, Madrid"},
        ep.FIBER_ROUTER.format(package_id="21"): {
            "model": "ZTE F6640",
            "serialNumber": "ZTEG00000000",
            "ssid": "DIGI_000000",
        },
        ep.NOTIFICATIONS: [
            {
                "title": "Tu factura ya está disponible",
                "body": "Puedes consultarla en Mi DIGI.",
                "date": day(-2),
                "isRead": False,
            },
            {"title": "Recarga de 10 €", "body": "Has activado tu bono de 50 GB.", "date": day(-18), "isRead": True},
        ],
    }


def _transport() -> httpx.MockTransport:
    data = _account(date.today())

    def respond(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix(ep.PREFIX)
        if path not in data:
            return httpx.Response(404, json={})
        value = data[path]
        if path == ep.TOPUP_HISTORY:
            params = request.url.params
            value = [
                row
                for row in value
                if row["msisdn"] == params["phoneNumber"] and params["startDate"] <= row["date"] <= params["endDate"]
            ]
        return httpx.Response(200, json={"data": value})

    return httpx.MockTransport(respond)


class DemoSettings:
    """Settings for this demo only. Never pass the person's saved line or contract to a demo screen."""

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}

    def load_settings(self) -> dict[str, Any]:
        return self._values.copy()

    def save_settings(self, settings: dict[str, Any]) -> None:
        self._values = settings.copy()

    def get_setting(self, key: str) -> Any:
        return self._values.get(key)


class DemoService(DigiService):
    """Use the same parsers, cache and sections, with a client which can only reach the example account."""

    demo = True

    def __init__(self) -> None:
        super().__init__()
        self.settings = DemoSettings()

    def _get_client(self) -> DigiClient:
        with self._state:
            if self._client is None:
                self._client = DigiClient(
                    session.Session(uuid="demo", source="demo"),
                    base_url=config.DEFAULT_API_BASE,
                    transport=_transport(),
                    min_interval=0,
                )
            return self._client

    def default_line(self, kinds: tuple[str, ...] = ("mobile",)) -> Line | None:
        lines = [line for line in self.lines() if line.kind in kinds]
        default = self.settings.get_setting("default_line")
        return next((line for line in lines if (line.msisdn or line.id) == default), lines[0] if lines else None)

    def verify(self, sess: session.Session) -> str | None:
        raise UsageError(tr("Sign-in is unavailable in the demo."))

    def download_invoice(self, invoice: Invoice, folder: Path) -> tuple[Path, bool]:
        raise UsageError(tr("PDFs are unavailable in the demo."))
