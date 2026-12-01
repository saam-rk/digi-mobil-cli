"""Import, store and load the Mi DIGI session.

The CLI never logs in with a password (see docs/AUTHENTICATION.md): it reuses your browser session.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import stat
import sys
import time
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from digi_cli import config
from digi_cli.errors import AuthExpired, DigiError, NotAuthenticated, UsageError
from digi_cli.i18n import tr
from digi_cli.redact import mask

SESSION_COOKIE = "midigi"
# A 15-minute JWT set at sign-in. DIGI's token is opaque, so this cookie's `exp` is when the session ends.
# Some answers (the detail of a mobile line, its services) send a new one: keeping it extends the session.
BEARER_COOKIE = "midigi_bearer"
DEVICE_COOKIE = "midigi_device"
RENEWED_COOKIES = (BEARER_COOKIE, DEVICE_COOKIE)
_BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")


@dataclass
class Session:
    uuid: str
    token: str = ""
    cookies: dict[str, str] = field(default_factory=dict)
    imported_at: str = ""
    expires_at: str | None = None
    source: str = "file"

    # -- state -----------------------------------------------------------------
    @property
    def expires(self) -> datetime | None:
        if self.expires_at:
            with contextlib.suppress(ValueError):
                return datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
        return jwt_expiry(self.token) or self._bearer_expiry()

    def _bearer_expiry(self) -> datetime | None:
        return jwt_expiry(self.cookies.get(BEARER_COOKIE, ""))

    @property
    def expires_with_bearer(self) -> bool:
        """Whether the displayed expiry belongs to Mi DIGI's short-lived bearer cookie."""
        bearer_expiry = self._bearer_expiry()
        return bearer_expiry is not None and jwt_expiry(self.token) is None and self.expires == bearer_expiry

    @property
    def is_expired(self) -> bool:
        exp = self.expires
        return bool(exp and exp <= datetime.now(timezone.utc))

    def seconds_left(self) -> float | None:
        exp = self.expires
        return None if exp is None else (exp - datetime.now(timezone.utc)).total_seconds()

    def renew(self, cookies: Mapping[str, str]) -> bool:
        """Take the ``midigi_bearer`` / ``midigi_device`` cookies DIGI sent back. Returns True if any was taken.

        Only a JWT for this ``uuid`` that ends later than the one held is taken: an older value (another process
        renewed first) or the empty cookie of a 401 never replaces a good one.
        """
        changed = False
        for name in RENEWED_COOKIES:
            value = (cookies.get(name) or "").strip()
            new_exp = jwt_expiry(value)
            if new_exp is None or new_exp <= datetime.now(timezone.utc):
                continue
            owner = jwt_claims(value).get("uuid")
            if owner is None or str(owner) != self.uuid:
                continue
            old_exp = jwt_expiry(self.cookies.get(name, ""))
            if old_exp is not None and new_exp <= old_exp:
                continue
            self.cookies[name] = value
            changed = True
            if name == BEARER_COOKIE and jwt_expiry(self.token) is None:
                self.expires_at = new_exp.isoformat()
        return changed

    def cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items())

    def public_dict(self) -> dict[str, Any]:
        """Safe representation for display: no full secrets."""
        left = self.seconds_left()
        return {
            "logged_in": not self.is_expired,
            "source": self.source,
            "uuid": mask(self.uuid, 6),
            "token": mask(self.token) if self.token else None,
            "cookies": sorted(self.cookies),
            "imported_at": self.imported_at or None,
            "expires_at": self.expires.isoformat() if self.expires else None,
            "expires_in_days": round(left / 86400, 1) if left is not None else None,
            "expires_in_minutes": round(left / 60, 1) if left is not None else None,
        }


# -- JWT (read-only claims, signature not verified) ---------------------------


def jwt_claims(token: str) -> dict[str, Any]:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
        return data if isinstance(data, dict) else {}
    except (IndexError, ValueError, json.JSONDecodeError):
        return {}


def jwt_expiry(token: str) -> datetime | None:
    exp = jwt_claims(token).get("exp") if looks_like_jwt(token) else None
    if isinstance(exp, (int, float)):
        with contextlib.suppress(ValueError, OverflowError, OSError):
            return datetime.fromtimestamp(exp, tz=timezone.utc)
    return None


def looks_like_jwt(text: str) -> bool:
    parts = text.split(".")
    return len(parts) == 3 and parts[0].startswith("eyJ") and all(parts[:2])


# -- import -----------------------------------------------------------------


def parse_cookie_header(header: str) -> dict[str, str]:
    header = header.strip()
    if header.lower().startswith("cookie:"):
        header = header.split(":", 1)[1]
    cookies: dict[str, str] = {}
    for part in header.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                cookies[k.strip()] = v.strip()
    return cookies


def _parse_midigi_value(value: str) -> dict[str, Any] | None:
    candidates = [value, unquote(value), unquote(unquote(value))]
    for c in candidates:
        c = c.strip().strip('"')
        if c.startswith("{"):
            with contextlib.suppress(json.JSONDecodeError):
                data = json.loads(c)
                if isinstance(data, dict):
                    return data
    return None


def parse_import(text: str, uuid: str | None = None) -> Session:
    """Accept the value of the ``midigi`` cookie, the full ``Cookie`` header or a bare token."""
    text = (text or "").strip()
    if not text:
        raise UsageError(tr("Nothing was pasted."), hint=tr("Copy the `midigi` cookie from DevTools."))

    cookies: dict[str, str] = {}
    payload: dict[str, Any] | None = None

    if _BEARER_TOKEN.fullmatch(text) and not text.startswith("midigi="):
        if not uuid:
            raise UsageError(
                tr("You pasted a bare token: the uuid is missing."),
                hint=tr("Also pass --uuid, or paste the full `midigi` cookie (it includes both)."),
            )
        payload = {"token": text, "uuid": uuid}
    elif "midigi=" in text or text.lower().startswith("cookie:") or (";" in text and "=" in text):
        cookies = parse_cookie_header(text)
        raw = cookies.get(SESSION_COOKIE)
        payload = _parse_midigi_value(raw) if raw else None
        if payload is None and not uuid:
            raise UsageError(
                tr("The Cookie header does not contain a valid `midigi` cookie."),
                hint=tr("Make sure to copy it while signed in at midigi.digimobil.es."),
            )
        payload = payload or {"uuid": uuid, "token": ""}
    else:
        payload = _parse_midigi_value(text)
        if payload is None:
            raise UsageError(
                tr("Unrecognized pasted format."),
                hint=tr(
                    "Paste the full Cookie header (recommended), the value of the `midigi` cookie "
                    "or a token with --uuid."
                ),
            )
        cookies[SESSION_COOKIE] = text if text.startswith("%") else _encode_cookie(payload)

    uid = str(payload.get("uuid") or uuid or "").strip()
    token = payload.get("token") or ""
    if not isinstance(token, str) or (token.strip() and not _BEARER_TOKEN.fullmatch(token.strip())):
        raise UsageError(tr("The session token is not a valid Bearer value."))
    token = token.strip()
    if not uid:
        raise UsageError(
            tr("The session does not include a `uuid`."), hint=tr("Copy the cookie again while signed in.")
        )
    if not token and len(cookies) <= 1:
        raise UsageError(
            tr("The session does not include a token."),
            hint=tr(
                "If you sign in with a fingerprint/biometrics, copy the full Cookie header (option B in the guide)."
            ),
        )
    session = Session(
        uuid=uid,
        token=token,
        cookies=cookies,
        imported_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )
    exp = session.expires
    session.expires_at = exp.isoformat() if exp else None
    if session.is_expired:
        raise AuthExpired(tr("The session you pasted has already expired."))
    return session


def _encode_cookie(payload: dict[str, Any]) -> str:
    from urllib.parse import quote

    return quote(json.dumps(payload, separators=(",", ":")), safe="")


# -- persistence ----------------------------------------------------------------


@contextlib.contextmanager
def _lock(path: Path, timeout: float = 5.0) -> Iterator[None]:
    lock = path.with_suffix(".lock")
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            break
        except FileExistsError:
            # A lock older than 30 s belongs to a dead process.
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 30:
                    lock.unlink()
                    continue
            if time.monotonic() > deadline:
                raise DigiError(tr("The session is locked by another digi process.")) from None
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def save(session: Session) -> Path:
    path = config.session_path()
    with _lock(path):
        _write(path, session)
    return path


def save_renewal(session: Session) -> bool:
    """Write the cookies DIGI renewed into ``session.json``. Returns True if the file changed.

    Only if the file still holds this same session (same ``uuid`` and token): a newer sign-in made meanwhile is
    kept, a deleted file (``digi auth logout``) is not created again, and a session from ``DIGI_TOKEN`` is never
    written to disk.
    """
    if session.source != "file":
        return False
    path = config.session_path()
    with _lock(path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(data, dict) or data.get("uuid") != session.uuid or (data.get("token") or "") != session.token:
            return False
        try:
            stored = Session(**{k: v for k, v in data.items() if k in Session.__dataclass_fields__})
        except TypeError:
            return False
        if not stored.renew(session.cookies):
            return False
        _write(path, stored)
    return True


def _write(path: Path, session: Session) -> None:
    """Call with the lock held."""
    data = asdict(session)
    data.pop("source", None)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    if sys.platform != "win32":
        os.chmod(path, 0o600)


def load(required: bool = True) -> Session | None:
    """Load the session: first from ``DIGI_TOKEN``/``DIGI_UUID``, then from the file."""
    env_token = os.environ.get("DIGI_TOKEN")
    if env_token:
        env_uuid = os.environ.get("DIGI_UUID")
        if not env_uuid:
            raise UsageError(tr("DIGI_TOKEN is set but DIGI_UUID is missing."))
        cookies = parse_cookie_header(os.environ.get("DIGI_COOKIE", ""))
        s = Session(uuid=env_uuid, token=env_token, cookies=cookies, source="env")
        s.expires_at = s.expires.isoformat() if s.expires else None
        return _check(s, required)

    path = config.session_path()
    if not path.exists():
        if required:
            raise NotAuthenticated()
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        s = Session(**{k: v for k, v in data.items() if k in Session.__dataclass_fields__})
    except (OSError, json.JSONDecodeError, TypeError) as exc:
        raise DigiError(
            tr("Could not read the saved session ({file}).", file=path.name), hint=tr("Run: digi auth login")
        ) from exc
    return _check(s, required)


def _check(s: Session, required: bool) -> Session:
    if required and s.is_expired:
        raise AuthExpired()
    return s


def delete() -> bool:
    path = config.session_path()
    # Serialize logout with save_renewal so a response in flight cannot recreate the file.
    with _lock(path):
        try:
            path.unlink()
        except FileNotFoundError:
            return False
    return True


def file_is_private(path: Path) -> bool | None:
    """True if only the owner can read it. None on Windows (not applicable)."""
    if sys.platform == "win32" or not path.exists():
        return None
    mode = path.stat().st_mode
    return not (mode & (stat.S_IRWXG | stat.S_IRWXO))
