"""Redaction of secrets and personal data for logs and debug output."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

REDACTED = "«redacted»"

SENSITIVE_KEYS = {
    "authorization",
    "cookie",
    "set-cookie",
    "token",
    "password",
    "oldpassword",
    "newpassword",
    "documentnumber",
    "iban",
    "email",
    "puk",
    "getpuknumberbymsisdn",
    "uuid",
    "captcha",
    "x-c",
    "x-s",
    # Personal data and internal ids seen in real responses (getUserInfo, getUserContracts,
    # prepaid-mobiles, getTopupHistory). Only unambiguous keys: `name` and `number` also hold
    # product names and top-up codes, so they are left as they are.
    "lastname",
    "lastname1",
    "lastname2",
    "firstname",
    "titular",
    "phonecontact",
    "address",
    "billingaddress",
    "installationaddress",
    "fulladdress",
    "clientid",
    "idsubscriber",
    "subscriberid",
    "devicejoin",
    "localref",
}

_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
_DNI_RE = re.compile(r"\b[0-9XYZ][0-9]{7}[A-Z]\b")


def is_sensitive(key: str) -> bool:
    return key.lower().replace("_", "") in SENSITIVE_KEYS


def redact(obj: Any) -> Any:
    """Copy ``obj`` replacing sensitive values. Walks dicts and lists and scrubs stray JWTs/DNIs in strings."""
    if isinstance(obj, Mapping):
        return {k: (REDACTED if is_sensitive(str(k)) else redact(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


def redact_text(text: str) -> str:
    text = _JWT_RE.sub(REDACTED, text)
    return _DNI_RE.sub(REDACTED, text)


def mask(value: str | None, keep: int = 4) -> str:
    """``mask("eyJhbGciOi…XyZ9")`` → ``"••••XyZ9"``."""
    if not value:
        return ""
    value = str(value)
    if len(value) <= keep:
        return "•" * len(value)
    return "•" * 4 + value[-keep:]


def mask_document(doc: str | None) -> str:
    """DNI/NIE: ``12345678Z`` → ``•••••678Z``."""
    if not doc:
        return ""
    doc = str(doc)
    return "•" * max(len(doc) - 4, 0) + doc[-4:]
