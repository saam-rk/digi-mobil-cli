"""Session renewal: DIGI sends a new 15-minute ``midigi_bearer`` with some answers, and keeping it extends the session.

Observed on a real prepaid account (docs/AUTHENTICATION.md): the detail of a mobile line and its services answer
with ``Set-Cookie: midigi_bearer=…`` (and ``midigi_device``). Never touches the network.
"""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timezone
from threading import Event

import httpx
import pytest
from textual.pilot import Pilot
from textual.widgets import Static
from typer.testing import CliRunner

from conftest import UUID, FakeDigi, make_jwt, midigi_cookie
from digi_cli import config, session
from digi_cli.api.client import DigiClient
from digi_cli.cli import app as cli_app
from digi_cli.commands import common
from digi_cli.errors import AuthExpired
from digi_cli.tui import app as app_module
from digi_cli.tui.app import DigiApp
from test_json_docs import documented_names, keys
from test_tui import plain, settle

OPAQUE = "0db9" + "a" * 36
MOBILE_DETAILS = ("/v2/postpaid-mobiles/9001", "/v2/postpaid-mobiles/9002", "/v2/prepaid-mobiles/9101")
SERVICES = ("/v2/getPackageServicesStatus",)


def bearer(exp_in: float = 900, uuid: str = UUID) -> str:
    return make_jwt(exp_in=exp_in, uuid=uuid)


def device(uuid: str = UUID) -> str:
    return make_jwt(exp_in=86400 * 60, uuid=uuid)


def saved_session(exp_in: float = 600) -> session.Session:
    """A session as `digi auth login` saves it: opaque token, the expiry taken from `midigi_bearer`."""
    sess = session.parse_import(
        f"midigi={midigi_cookie(OPAQUE)}; sid=abc; midigi_bearer={bearer(exp_in)}; midigi_device={device()}"
    )
    session.save(sess)
    return sess


def stored() -> dict:
    return json.loads(config.session_path().read_text(encoding="utf-8"))


class Renewing:
    """Wraps the fake API: answers to ``paths`` come with a new ``midigi_bearer`` and ``midigi_device``."""

    def __init__(self, fake: FakeDigi, paths: tuple[str, ...]) -> None:
        self.fake = fake
        self.paths = paths
        self.issued: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        resp = self.fake(request)
        if request.url.path not in self.paths or resp.status_code != 200:
            return resp
        new = bearer(900)
        self.issued.append(new)
        headers = [
            *resp.headers.multi_items(),
            ("set-cookie", f"midigi_bearer={new}; Max-Age=86400; path=/; secure; httponly; samesite=lax"),
            ("set-cookie", f"midigi_device={device()}; Max-Age=5184000; path=/; secure; httponly; samesite=lax"),
            ("set-cookie", "tracker=1; path=/"),
        ]
        return httpx.Response(200, content=resp.content, headers=headers)


@pytest.fixture
def renewing(fake: FakeDigi, monkeypatch: pytest.MonkeyPatch) -> Renewing:
    api = Renewing(fake, MOBILE_DETAILS + SERVICES)
    monkeypatch.setattr(common, "TRANSPORT_FACTORY", lambda: httpx.MockTransport(api))
    return api


def run(*args: str):
    return CliRunner().invoke(cli_app, list(args))


# -- Session.renew -----------------------------------------------------------------------------------------------


def test_a_later_bearer_moves_the_expiry_forward() -> None:
    sess = saved_session(exp_in=120)
    before = sess.expires
    new = bearer(900)
    assert sess.renew({"midigi_bearer": new, "tracker": "x"})
    assert sess.cookies["midigi_bearer"] == new and "tracker" not in sess.cookies
    assert sess.expires is not None and before is not None and sess.expires > before
    assert sess.expires_at == sess.expires.isoformat()


@pytest.mark.parametrize(
    "value",
    [
        "",  # the empty cookie DIGI sends with a 401 (Max-Age=0)
        "not-a-jwt",
        "already-expired",
        "older",
        "someone-else",
        "no-owner",
    ],
)
def test_a_bearer_that_is_not_later_and_ours_is_ignored(value: str) -> None:
    sess = saved_session(exp_in=600)
    old = dict(sess.cookies), sess.expires_at
    value = {
        "already-expired": bearer(-60),
        "older": bearer(300),
        "someone-else": bearer(900, uuid="99999999-0000-0000-0000-000000000000"),
        "no-owner": make_jwt(exp_in=900),
    }.get(value, value)
    assert not sess.renew({"midigi_bearer": value})
    assert (dict(sess.cookies), sess.expires_at) == old


def test_a_jwt_token_keeps_its_own_expiry() -> None:
    token = make_jwt(exp_in=3600)
    sess = session.Session(uuid=UUID, token=token, cookies={"midigi_bearer": bearer(60)})
    sess.expires_at = sess.expires.isoformat() if sess.expires else None
    assert sess.renew({"midigi_bearer": bearer(900)})
    assert sess.expires == session.jwt_expiry(token)


# -- save_renewal --------------------------------------------------------------------------------------------------


def test_the_renewal_is_written_into_the_same_saved_session() -> None:
    sess = saved_session(exp_in=120)
    sess.renew({"midigi_bearer": bearer(900)})
    assert session.save_renewal(sess)
    data = stored()
    assert data["cookies"]["midigi_bearer"] == sess.cookies["midigi_bearer"]
    assert data["cookies"]["sid"] == "abc" and data["expires_at"] == sess.expires_at


def test_a_newer_sign_in_is_never_overwritten() -> None:
    old = saved_session(exp_in=120)
    newer = session.parse_import(f"midigi={midigi_cookie('0db9' + 'b' * 36)}; midigi_bearer={bearer(840)}")
    session.save(newer)
    old.renew({"midigi_bearer": bearer(900)})
    assert not session.save_renewal(old)
    assert stored()["token"] == newer.token


def test_a_renewal_after_logout_does_not_bring_the_file_back() -> None:
    sess = saved_session(exp_in=120)
    session.delete()
    sess.renew({"midigi_bearer": bearer(900)})
    assert not session.save_renewal(sess)
    assert not config.session_path().exists()


def test_logout_waits_for_a_renewal_already_writing(monkeypatch: pytest.MonkeyPatch) -> None:
    sess = saved_session(exp_in=120)
    assert sess.renew({"midigi_bearer": bearer(900)})
    writing, resume, logging_out = Event(), Event(), Event()
    write = session._write

    def paused_write(path, renewed):
        writing.set()
        assert resume.wait(5)
        write(path, renewed)

    def logout() -> bool:
        logging_out.set()
        return session.delete()

    monkeypatch.setattr(session, "_write", paused_write)
    with ThreadPoolExecutor(max_workers=2) as pool:
        renewal = pool.submit(session.save_renewal, sess)
        try:
            assert writing.wait(5)
            deletion = pool.submit(logout)
            assert logging_out.wait(5)
            with pytest.raises(FutureTimeout):
                deletion.result(timeout=0.1)
        finally:
            resume.set()
        assert renewal.result() and deletion.result()
    assert not config.session_path().exists()


def test_a_later_renewal_by_another_process_wins() -> None:
    mine = saved_session(exp_in=120)
    theirs = session.load()
    assert theirs is not None
    theirs.renew({"midigi_bearer": bearer(900)})
    session.save_renewal(theirs)
    mine.renew({"midigi_bearer": bearer(600)})
    assert not session.save_renewal(mine)
    assert stored()["cookies"]["midigi_bearer"] == theirs.cookies["midigi_bearer"]


def test_a_session_from_the_environment_is_never_written(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGI_TOKEN", OPAQUE)
    monkeypatch.setenv("DIGI_UUID", UUID)
    monkeypatch.setenv("DIGI_COOKIE", f"midigi_bearer={bearer(120)}")
    sess = session.load()
    assert sess is not None and sess.renew({"midigi_bearer": bearer(900)})
    assert not session.save_renewal(sess)
    assert not config.session_path().exists()


# -- the HTTP client -----------------------------------------------------------------------------------------------


def test_the_client_sends_only_the_renewed_bearer_from_then_on(fake: FakeDigi) -> None:
    api = Renewing(fake, MOBILE_DETAILS)
    saved: list[session.Session] = []
    sess = saved_session(exp_in=120)
    with DigiClient(sess, transport=httpx.MockTransport(api), min_interval=0, on_renew=saved.append) as c:
        c.mobile_details("9101", prepaid=True)
        c.user_info()
    cookie = fake.calls[-1].headers["cookie"]
    sent = [part.strip() for part in cookie.split(";")]
    assert [p for p in sent if p.startswith("midigi_bearer=")] == [f"midigi_bearer={api.issued[-1]}"]
    assert "sid=abc" in sent and not any(p.startswith("tracker=") for p in sent)
    assert saved == [sess]


def test_unrelated_response_cookies_are_not_replayed_when_no_cookies_were_imported(fake: FakeDigi) -> None:
    fake.overrides["/v2/getUserInfo"] = lambda r: httpx.Response(
        200, json={}, headers={"set-cookie": "tracker=1; path=/"}
    )
    sess = session.Session(uuid=UUID, token=OPAQUE)
    with DigiClient(sess, transport=httpx.MockTransport(fake), min_interval=0) as c:
        c.user_info()
        c.contracts()
    assert "cookie" not in fake.calls[-1].headers


def test_a_rejected_request_never_touches_the_session(fake: FakeDigi) -> None:
    sess = saved_session(exp_in=120)
    before = dict(sess.cookies)
    fake.overrides["/v2/getUserInfo"] = lambda r: httpx.Response(
        401,
        json={"_error": {"message": 401}},
        headers=[("set-cookie", "midigi_bearer=; Max-Age=0; path=/"), ("set-cookie", f"midigi_bearer={bearer(900)}")],
    )
    with DigiClient(sess, transport=httpx.MockTransport(fake), min_interval=0) as c, pytest.raises(AuthExpired):
        c.user_info()
    assert sess.cookies == before


def test_a_renewal_that_cannot_be_saved_does_not_fail_the_request(fake: FakeDigi) -> None:
    def broken(_: session.Session) -> None:
        raise OSError("read-only")

    sess = saved_session(exp_in=120)
    with DigiClient(sess, transport=httpx.MockTransport(Renewing(fake, MOBILE_DETAILS)), on_renew=broken) as c:
        assert c.mobile_details("9101", prepaid=True)


# -- commands --------------------------------------------------------------------------------------------------


def test_usage_extends_the_saved_session(renewing: Renewing) -> None:
    before = saved_session(exp_in=120).expires
    r = run("--json", "usage")
    assert r.exit_code == 0, r.stderr
    after = session.load()
    assert after is not None and after.expires is not None and before is not None
    assert after.expires > before and after.cookies["midigi_bearer"] == renewing.issued[-1]


def test_auth_refresh_renews_and_reports_the_new_expiry(renewing: Renewing) -> None:
    before = saved_session(exp_in=120).expires
    r = run("--json", "auth", "refresh")
    assert r.exit_code == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["renewed"] is True and data["verified"] is True and data["logged_in"] is True
    assert before is not None and datetime.fromisoformat(data["expires_at"]) > before
    assert not keys(data) - documented_names()


def test_auth_refresh_counts_a_renewal_from_the_contracts_request(fake, monkeypatch) -> None:
    saved_session(exp_in=120)
    api = Renewing(fake, ("/v2/getUserContracts",))
    monkeypatch.setattr(common, "TRANSPORT_FACTORY", lambda: httpx.MockTransport(api))
    r = run("--json", "auth", "refresh")
    assert r.exit_code == 0, r.stderr
    assert json.loads(r.stdout)["renewed"] is True
    assert not set(fake.paths()).intersection(MOBILE_DETAILS + SERVICES)


def test_auth_refresh_reports_when_the_renewal_cannot_be_saved(renewing, monkeypatch) -> None:
    before = saved_session(exp_in=120).expires_at

    def broken(*_):
        raise OSError("read-only")

    monkeypatch.setattr(session, "_write", broken)
    r = run("--json", "auth", "refresh")
    assert r.exit_code == 1
    assert json.loads(r.stderr)["error"]["message"] == "DIGI renewed the session, but the renewal could not be saved."
    assert stored()["expires_at"] == before


def test_auth_refresh_says_so_when_digi_does_not_renew(fake: FakeDigi) -> None:
    saved_session(exp_in=600)
    r = run("--json", "auth", "refresh")
    assert r.exit_code == 1
    assert json.loads(r.stderr)["error"]["message"] == "DIGI did not renew the session."


def test_auth_refresh_does_not_ask_with_an_expired_session(fake: FakeDigi) -> None:
    sess = session.Session(uuid=UUID, token=OPAQUE, cookies={"midigi_bearer": bearer(-60)})
    session.save(sess)
    r = run("--json", "auth", "refresh")
    assert r.exit_code == 3 and fake.calls == []


@pytest.mark.parametrize(("value", "ok"), [("90", True), ("0", True), ("1441", False), ("soon", False)])
def test_keep_alive_minutes_takes_whole_minutes(value: str, ok: bool) -> None:
    r = run("--json", "config", "set", "keep_alive_minutes", value)
    assert (r.exit_code == 0) is ok
    assert config.keep_alive_minutes() == (int(value) if ok else config.KEEP_ALIVE_DEFAULT)


# -- the app keeps the session alive while it is being used --------------------------------------------------------


@pytest.fixture
def services_renew(fake: FakeDigi, monkeypatch: pytest.MonkeyPatch) -> Renewing:
    """Only the line's services renew: opening the app (home, usage) does not, so only the keep-alive can."""
    api = Renewing(fake, SERVICES)
    monkeypatch.setattr(common, "TRANSPORT_FACTORY", lambda: httpx.MockTransport(api))
    return api


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(app_module, "_monotonic", c)
    return c


def run_app(scenario) -> DigiApp:
    app = DigiApp()

    async def main() -> None:
        async with app.run_test(size=(120, 36)) as pilot:
            await settle(app, pilot)
            await scenario(app, pilot)
            await settle(app, pilot)

    asyncio.run(main())
    return app


def services_calls(fake: FakeDigi) -> int:
    return fake.paths().count(SERVICES[0])


def test_the_app_renews_a_session_about_to_end_and_redraws_its_expiry(fake, services_renew, clock) -> None:
    saved_session(exp_in=120)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        assert services_calls(fake) == 0
        app.keep_alive_tick()
        await settle(app, pilot)
        assert services_calls(fake) == 1
        renewed = session.load()
        assert renewed is not None and renewed.expires is not None
        assert renewed.cookies["midigi_bearer"] == services_renew.issued[-1]
        who = plain(app.query_one("#who", Static).content)
        assert f"expires at {renewed.expires.astimezone():%H:%M}" in who
        app.keep_alive_tick()  # 15 minutes left again: nothing to do
        await settle(app, pilot)
        assert services_calls(fake) == 1

    run_app(scenario)


def test_the_app_stops_renewing_after_the_idle_limit_and_a_key_starts_it_again(fake, services_renew, clock) -> None:
    saved_session(exp_in=120)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        clock.now += config.KEEP_ALIVE_DEFAULT * 60 + 1
        app.keep_alive_tick()
        await settle(app, pilot)
        assert services_calls(fake) == 0
        await pilot.press("down")  # any key, wherever the focus is
        app.keep_alive_tick()
        await settle(app, pilot)
        assert services_calls(fake) == 1

    run_app(scenario)


def test_keep_alive_set_to_zero_never_renews(fake, services_renew, clock) -> None:
    saved_session(exp_in=120)
    config.save_settings({"keep_alive_minutes": "0"})

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        app.keep_alive_tick()
        await settle(app, pilot)
        assert services_calls(fake) == 0

    run_app(scenario)


def test_the_app_says_once_that_digi_did_not_renew(fake, clock) -> None:
    saved_session(exp_in=120)

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        app.keep_alive_tick()
        await settle(app, pilot)
        asked = len(fake.calls)
        assert any("did not renew" in n.message for n in app._notifications)
        app.keep_alive_tick()
        await settle(app, pilot)
        assert len(fake.calls) == asked

    run_app(scenario)


def test_the_app_never_renews_a_session_from_the_environment(fake, services_renew, clock, monkeypatch) -> None:
    monkeypatch.setenv("DIGI_TOKEN", OPAQUE)
    monkeypatch.setenv("DIGI_UUID", UUID)
    monkeypatch.setenv("DIGI_COOKIE", f"midigi={midigi_cookie(OPAQUE)}; midigi_bearer={bearer(120)}")

    async def scenario(app: DigiApp, pilot: Pilot[None]) -> None:
        app.keep_alive_tick()
        await settle(app, pilot)
        assert services_calls(fake) == 0

    run_app(scenario)


def test_the_expiry_shown_is_in_the_future_after_renewal(renewing: Renewing) -> None:
    saved_session(exp_in=120)
    run("--json", "usage")
    sess = session.load()
    assert sess is not None and sess.expires is not None
    assert (sess.expires - datetime.now(timezone.utc)).total_seconds() > 800


def test_the_app_sends_a_renewal_saved_by_another_digi_command(fake: FakeDigi) -> None:
    from digi_cli.tui.service import DigiService

    saved_session(exp_in=300)
    service = DigiService()
    service.account()  # the app's client now holds the bearer of 5 minutes
    elsewhere = session.load()
    assert elsewhere is not None
    newer = bearer(900)
    elsewhere.renew({"midigi_bearer": newer})
    session.save_renewal(elsewhere)  # what `digi usage` in another terminal does
    service.notifications()
    assert f"midigi_bearer={newer}" in fake.calls[-1].headers["cookie"]


def test_auth_refresh_refuses_a_session_from_the_environment(fake: FakeDigi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGI_TOKEN", OPAQUE)
    monkeypatch.setenv("DIGI_UUID", UUID)
    monkeypatch.setenv("DIGI_COOKIE", f"midigi={midigi_cookie(OPAQUE)}; midigi_bearer={bearer(300)}")
    r = run("--json", "auth", "refresh")
    assert r.exit_code == 2 and fake.calls == []
    assert "DIGI_TOKEN" in json.loads(r.stderr)["error"]["message"]


def test_auth_refresh_tries_the_services_when_the_line_details_fail(renewing: Renewing, fake: FakeDigi) -> None:
    saved_session(exp_in=120)
    for path in MOBILE_DETAILS:
        fake.overrides[path] = lambda r: httpx.Response(500, json={"_error": {"message": "1000"}})
    r = run("--json", "auth", "refresh")
    assert r.exit_code == 0, r.stderr
    assert SERVICES[0] in fake.paths()
