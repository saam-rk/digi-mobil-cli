from __future__ import annotations

import io

import httpx
import pytest

from conftest import UUID, make_jwt
from digi_cli.api import endpoints as ep
from digi_cli.api.client import DigiClient, debug_logger
from digi_cli.errors import ApiChanged, AuthExpired, Blocked, NotFound, UpstreamError, UsageError
from digi_cli.redact import REDACTED, mask_document, redact
from digi_cli.session import Session


def client_with(handler, **kw) -> DigiClient:
    s = Session(uuid=UUID, token=make_jwt(), cookies={"midigi": "x", "sid": "y"})
    return DigiClient(s, transport=httpx.MockTransport(handler), min_interval=0, **kw)


def test_headers_and_query() -> None:
    seen = {}

    def h(req: httpx.Request) -> httpx.Response:
        seen["req"] = req
        return httpx.Response(200, json={"data": {"getUserInfo": {"name": "Ana"}}})

    with client_with(h) as c:
        assert c.user_info() == {"name": "Ana"}
    req = seen["req"]
    assert req.url.path == "/v2/getUserInfo"
    assert req.url.params["uuid"] == UUID
    assert req.headers["authorization"].startswith("Bearer ey")
    assert req.headers["x-app"] == "false"
    assert "midigi=x" in req.headers["cookie"]
    assert "digimobil-cli" in req.headers["user-agent"]


@pytest.mark.parametrize(
    ("status", "body", "exc"),
    [
        (401, {"_error": {"message": 401}}, AuthExpired),
        (400, {"_error": {"message": 9000}}, Blocked),
        (403, {}, Blocked),
        (429, {}, Blocked),
        (400, {"_error": {"message": 2029}}, NotFound),
        (404, {}, NotFound),
        (500, {"_error": {"message": 1000}}, UpstreamError),
    ],
)
def test_error_mapping(status, body, exc) -> None:
    with client_with(lambda r: httpx.Response(status, json=body), max_retries=0) as c, pytest.raises(exc):
        c.contracts()


@pytest.mark.parametrize("header", ["nan", "inf", "-1"])
def test_invalid_retry_after_does_not_corrupt_a_block(header: str) -> None:
    with (
        client_with(lambda r: httpx.Response(429, headers={"retry-after": header})) as c,
        pytest.raises(Blocked) as caught,
    ):
        c.contracts()
    assert "retry_after_s" not in caught.value.details
    assert "asked to wait" not in caught.value.message


def test_retry_after_is_preserved_for_captcha() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"retry-after": "600"}, json={"_error": {"message": 9000}})

    with client_with(handler) as c, pytest.raises(Blocked) as caught:
        c.contracts()
    assert caught.value.details["name"] == "CAPTCHAEXCEPTION"
    assert caught.value.details["retry_after_s"] == 600
    assert "asked to wait 10 min" in caught.value.message


def test_retries_only_transient_get() -> None:
    calls = []

    def h(req):
        calls.append(1)
        return httpx.Response(503) if len(calls) < 2 else httpx.Response(200, json={"data": {"getUserContracts": []}})

    with client_with(h) as c:
        assert c.contracts() == []
    assert len(calls) == 2


def test_non_json_success_means_api_changed() -> None:
    with client_with(lambda r: httpx.Response(200, text="<html>hola</html>")) as c, pytest.raises(ApiChanged):
        c.contracts()


def test_writes_are_impossible() -> None:
    with client_with(lambda r: httpx.Response(200, json={})) as c, pytest.raises(UsageError):
        c.request("POST", "/managePhonePackage")


def test_foreign_host_rejected(monkeypatch) -> None:
    monkeypatch.setenv("DIGI_API_BASE", "https://evil.example.com")
    s = Session(uuid=UUID, token=make_jwt())
    with pytest.raises(UsageError):
        DigiClient(s)


def test_download_requires_pdf_and_digi_host() -> None:
    def h(req):
        return httpx.Response(200, content=b"%PDF-1.7 ok")

    with client_with(h) as c:
        assert c.download("https://midigi-backend-es.digimobil.es/v2/x.pdf").startswith(b"%PDF")
        with pytest.raises(UsageError):
            c.download("https://evil.example.com/x.pdf")
    with client_with(lambda r: httpx.Response(200, content=b"<html>")) as c, pytest.raises(ApiChanged):
        c.download("https://midigi-backend-es.digimobil.es/v2/x.pdf")


def test_verbose_log_is_redacted() -> None:
    buf = io.StringIO()
    tok = make_jwt()
    s = Session(uuid=UUID, token=tok)

    def h(req):
        return httpx.Response(200, json={"data": {}})

    with DigiClient(s, transport=httpx.MockTransport(h), min_interval=0, logger=debug_logger(buf)) as c:
        c.get("/getPukNumberByMsisdn", {"phoneNumber": "600000001", "uuid": UUID})
    log = buf.getvalue()
    assert UUID not in log and tok not in log
    assert REDACTED in log


def test_redaction_helpers() -> None:
    tok = make_jwt()
    out = redact({"token": tok, "nested": [{"documentNumber": "12345678Z"}], "text": f"Bearer {tok} dni 12345678Z"})
    assert out["token"] == REDACTED
    assert out["nested"][0]["documentNumber"] == REDACTED
    assert tok not in out["text"] and "12345678Z" not in out["text"]
    assert mask_document("12345678Z") == "•••••678Z"


def test_redaction_covers_personal_fields_from_real_responses() -> None:
    contract = {
        "clientId": "700009",
        "titular": "Nombre Apellido",
        "billingAddress": "Calle Ejemplo, 1, Pueblo",
        "packages": [{"product": "Tarifa", "idSubscriber": "0000-0009"}],
    }
    out = redact({"lastName2": "Apellido", "phoneContact": "600000009", "contract": contract})
    assert out["lastName2"] == out["phoneContact"] == REDACTED
    c = out["contract"]
    assert c["clientId"] == c["titular"] == c["billingAddress"] == c["packages"][0]["idSubscriber"] == REDACTED
    assert c["packages"][0]["product"] == "Tarifa"


@pytest.mark.parametrize(
    ("path", "blocked"),
    [
        ("login/as/abc", True),
        ("/v2/logout", True),
        ("modifyLanguageEntry", True),
        ("generateTPVRechargeData", True),
        ("sendChangeClientEmail", True),
        ("deleteUser/1", True),
        ("getUserContracts", False),
        ("postpaid-mobiles/123", False),
        ("getContractPackagesDescription", False),
    ],
)
def test_blocklist(path, blocked) -> None:
    assert ep.is_blocked(path) is blocked


@pytest.mark.parametrize(
    ("seconds", "text"), [(0.2, "1 s"), (45, "45 s"), (600, "10 min"), (5400, "1.5 h"), (7200, "2 h")]
)
def test_fmt_wait(seconds: float, text: str) -> None:
    from digi_cli.api.client import fmt_wait

    assert fmt_wait(seconds) == text
