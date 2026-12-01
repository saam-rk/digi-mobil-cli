"""Typed errors, each with a stable exit code."""

from __future__ import annotations

from typing import Any

from digi_cli.i18n import tr


class DigiError(Exception):
    """Base error. Each subclass sets ``code`` and ``exit_code``."""

    code = "error"
    exit_code = 1

    def __init__(self, message: str, *, hint: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message, "exit_code": self.exit_code}
        if self.hint:
            out["hint"] = self.hint
        if self.details:
            out["details"] = self.details
        return out


class UsageError(DigiError):
    code = "usage"
    exit_code = 2


class NotAuthenticated(DigiError):
    code = "auth_missing"
    exit_code = 3

    def __init__(self, message: str | None = None, **kw: Any):
        message = message or tr("No Mi DIGI session has been imported.")
        kw.setdefault("hint", tr("Run: digi auth login"))
        super().__init__(message, **kw)


class AuthExpired(DigiError):
    code = "auth_expired"
    exit_code = 3

    def __init__(self, message: str | None = None, **kw: Any):
        message = message or tr("The Mi DIGI session has expired.")
        kw.setdefault("hint", tr("Sign in again on the website and run: digi auth login"))
        super().__init__(message, **kw)


class NotFound(DigiError):
    code = "not_found"
    exit_code = 4


class UpstreamError(DigiError):
    code = "upstream"
    exit_code = 5


class NetworkError(DigiError):
    code = "network"
    exit_code = 6


class ApiChanged(DigiError):
    code = "api_changed"
    exit_code = 7

    def __init__(self, message: str, **kw: Any):
        kw.setdefault(
            "hint",
            tr(
                "DIGI may have changed its API. Inspect the response with `digi raw` "
                "and open an issue (without personal data)."
            ),
        )
        super().__init__(message, **kw)


class Blocked(DigiError):
    code = "blocked"
    exit_code = 8

    def __init__(self, message: str, **kw: Any):
        self.card_hint = kw.get(
            "hint",
            tr("digi does not retry or try to get around the block; if you need it now, use the website."),
        )
        kw.setdefault(
            "hint",
            tr(
                "digi does not retry or try to get around the block. "
                "Wait before trying again, or use the website if you need it now."
            ),
        )
        super().__init__(message, **kw)
