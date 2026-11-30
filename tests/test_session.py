from __future__ import annotations

import json
import os
import sys

import pytest

from conftest import UUID, make_jwt, midigi_cookie
from digi_cli import config, session
from digi_cli.errors import AuthExpired, NotAuthenticated, UsageError


def test_parse_midigi_cookie_value_urlencoded() -> None:
    tok = make_jwt()
    s = session.parse_import(midigi_cookie(tok))
    assert s.uuid == UUID
    assert s.token == tok
    assert s.expires_at is not None
    assert "midigi" in s.cookies


def test_parse_full_cookie_header_keeps_all_cookies() -> None:
    tok = make_jwt()
    header = f"cookie: _ga=GA1.2.3; midigi={midigi_cookie(tok)}; sid=abc123"
    s = session.parse_import(header)
    assert s.token == tok
    assert set(s.cookies) == {"_ga", "midigi", "sid"}


def test_parse_plain_json() -> None:
    tok = make_jwt()
    s = session.parse_import(json.dumps({"uuid": UUID, "token": tok}))
    assert s.uuid == UUID


def test_bare_jwt_requires_uuid() -> None:
    tok = make_jwt()
    with pytest.raises(UsageError):
        session.parse_import(tok)
    assert session.parse_import(tok, uuid=UUID).uuid == UUID


def test_opaque_non_jwt_token_is_accepted() -> None:
    s = session.parse_import(json.dumps({"uuid": UUID, "token": "a1b2c3d4e5f6a7b8c9d0"}))
    assert s.token == "a1b2c3d4e5f6a7b8c9d0"
    assert s.expires_at is None
    assert not s.is_expired


@pytest.mark.parametrize("token", ["ab" * 20, "opaque.eyJleHAiOjF9.v1", "opaque~with+/padding=="])
def test_bare_opaque_tokens_have_no_offline_expiry(token: str) -> None:
    with pytest.raises(UsageError, match="uuid is missing"):
        session.parse_import(token)
    s = session.parse_import(token, uuid=UUID)
    assert (s.token, s.uuid, s.cookies) == (token, UUID, {})
    assert s.public_dict()["expires_at"] is None


def test_invalid_bearer_in_cookie_is_rejected() -> None:
    with pytest.raises(UsageError):
        session.parse_import(midigi_cookie("not a bearer value"))


def test_expired_token_is_rejected() -> None:
    with pytest.raises(AuthExpired):
        session.parse_import(midigi_cookie(make_jwt(exp_in=-60)))


@pytest.mark.parametrize("junk", ["", "hola", "midigi=%7Bnope", "{}"])
def test_garbage_is_rejected(junk: str) -> None:
    with pytest.raises(UsageError):
        session.parse_import(junk)


def test_save_and_load_roundtrip_private_file() -> None:
    s = session.parse_import(midigi_cookie(make_jwt()))
    path = session.save(s)
    loaded = session.load()
    assert loaded is not None and loaded.token == s.token and loaded.source == "file"
    if sys.platform != "win32":
        assert (os.stat(path).st_mode & 0o077) == 0
        assert session.file_is_private(path) is True
    assert not path.with_suffix(".lock").exists()


def test_load_without_session_raises() -> None:
    with pytest.raises(NotAuthenticated):
        session.load()
    assert session.load(required=False) is None


def test_env_has_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    session.save(session.parse_import(midigi_cookie(make_jwt())))
    env_tok = make_jwt(exp_in=999)
    monkeypatch.setenv("DIGI_TOKEN", env_tok)
    monkeypatch.setenv("DIGI_UUID", "env-uuid")
    s = session.load()
    assert s is not None and s.token == env_tok and s.source == "env"


def test_public_dict_never_leaks_token() -> None:
    tok = make_jwt()
    s = session.parse_import(midigi_cookie(tok))
    dumped = json.dumps(s.public_dict())
    assert tok not in dumped
    assert UUID not in dumped


def test_delete() -> None:
    session.save(session.parse_import(midigi_cookie(make_jwt())))
    assert session.delete() is True
    assert session.delete() is False
    assert not config.session_path().exists()


# -- DIGI's token is opaque: the session ends when the 15-minute `midigi_bearer` JWT does --------------------

OPAQUE = "0db9" + "a" * 36


def cookie_header(bearer: str | None, device: str | None = None) -> str:
    parts = [f"midigi={midigi_cookie(OPAQUE)}", "sid=abc"]
    if bearer is not None:
        parts.append(f"midigi_bearer={bearer}")
    if device is not None:
        parts.append(f"midigi_device={device}")
    return "; ".join(parts)


def test_the_expiry_comes_from_midigi_bearer_not_midigi_device() -> None:
    s = session.parse_import(cookie_header(make_jwt(exp_in=900), device=make_jwt(exp_in=86400 * 60)))
    assert s.expires_at is not None and not s.is_expired
    left = s.seconds_left()
    assert left is not None and 890 < left <= 900
    info = s.public_dict()
    assert 14.8 < info["expires_in_minutes"] <= 15 and info["expires_in_days"] == 0.0


def test_a_jwt_token_still_wins_over_midigi_bearer() -> None:
    tok = make_jwt(exp_in=86400 * 20)
    s = session.parse_import(f"midigi={midigi_cookie(tok)}; midigi_bearer={make_jwt(exp_in=900)}")
    assert s.public_dict()["expires_in_days"] == 20.0


def test_pasting_a_session_whose_midigi_bearer_expired_is_rejected() -> None:
    with pytest.raises(AuthExpired):
        session.parse_import(cookie_header(make_jwt(exp_in=-60)))


@pytest.mark.parametrize("bearer", [None, "not-a-jwt", "opaque.value.here"])
def test_without_a_readable_midigi_bearer_the_expiry_stays_unknown(bearer: str | None) -> None:
    s = session.parse_import(cookie_header(bearer))
    assert s.expires_at is None and s.expires is None and not s.is_expired
    assert s.public_dict()["expires_in_minutes"] is None


def test_a_session_saved_before_this_reads_its_expiry_from_midigi_bearer() -> None:
    # Files saved by older versions have `expires_at: null` and an opaque token.
    session.save(session.Session(uuid=UUID, token=OPAQUE, cookies={"midigi_bearer": make_jwt(exp_in=-60)}))
    assert json.loads(config.session_path().read_text(encoding="utf-8"))["expires_at"] is None
    with pytest.raises(AuthExpired):
        session.load(required=True)
    loaded = session.load(required=False)
    assert loaded is not None and loaded.is_expired and loaded.public_dict()["logged_in"] is False


def test_an_env_session_reads_its_expiry_from_digi_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGI_TOKEN", OPAQUE)
    monkeypatch.setenv("DIGI_UUID", UUID)
    monkeypatch.setenv("DIGI_COOKIE", cookie_header(make_jwt(exp_in=900)))
    s = session.load()
    assert s is not None and s.source == "env" and s.expires_at is not None and not s.is_expired

    monkeypatch.setenv("DIGI_COOKIE", cookie_header(make_jwt(exp_in=-60)))
    with pytest.raises(AuthExpired):
        session.load()
