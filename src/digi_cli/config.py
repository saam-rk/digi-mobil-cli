"""Paths, user settings and API host validation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from platformdirs import user_config_dir

from digi_cli import APP_NAME
from digi_cli.errors import UsageError
from digi_cli.i18n import tr

DEFAULT_API_BASE = "https://midigi-backend-es.digimobil.es"
WEB_LOGIN_URL = "https://midigi.digimobil.es/login"
ALLOWED_DOMAIN = "digimobil.es"

SETTINGS_KEYS = {
    "default_line": "Default line (number, alias or ID) for usage/services/puk…",
    "default_contract": "Default contract (ID, number or alias) for invoices…",
    "language": "Language of the output for people: en (English, the default) or es (Spanish). JSON stays English.",
}


def config_dir(create: bool = True) -> Path:
    override = os.environ.get("DIGI_CONFIG_DIR")
    path = Path(override) if override else Path(user_config_dir(APP_NAME, appauthor=False, roaming=True))
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def session_path() -> Path:
    return config_dir() / "session.json"


def settings_path() -> Path:
    return config_dir() / "settings.json"


def is_allowed_host(url: str) -> bool:
    if os.environ.get("DIGI_ALLOW_ANY_HOST") == "1":
        return True
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == ALLOWED_DOMAIN or host.endswith("." + ALLOWED_DOMAIN))


def api_base() -> str:
    base = os.environ.get("DIGI_API_BASE", DEFAULT_API_BASE).rstrip("/")
    if not is_allowed_host(base):
        raise UsageError(
            tr("DIGI_API_BASE is not an HTTPS host of {domain}: {base}", domain=ALLOWED_DOMAIN, base=base),
            hint=tr("For security, your session is only sent to *.digimobil.es."),
        )
    return base


def load_settings() -> dict[str, Any]:
    path = settings_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_settings(settings: dict[str, Any]) -> None:
    path = settings_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def get_setting(key: str) -> Any:
    return load_settings().get(key)
