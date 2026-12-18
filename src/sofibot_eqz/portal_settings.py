"""Portal settings an administrator saves from the portal instead of editing .env.

Microsoft Entra ID sign-in (Administración → Microsoft Entra ID) and where Sofibot opens from (Administración →
Conectar la IA). They are kept in
ajustes/portal.json (the client secret encrypted: sealed.py, as in ajustes/sqlserver.json), win
over .env and apply at once: `apply()` puts them in the portal process's environment, where
auth.py and identity.py read them, and puts back the .env value of a setting no longer saved.

Only the portal uses them: the query service (SOFIBOT_SERVICE=consultas) keeps its own
.env.consultas. Never logged and never shown: the client secret only says "configured".
"""
import os

from . import config, sealed
from .db import SERVICE_VARIABLE

ENTRA_KEYS = ("ENTRA_TENANT_ID", "ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "SOFIBOT_PUBLIC_URL")
KEYS = ENTRA_KEYS + ("SOFIBOT_AUTH", "SOFIBOT_RED")  # SOFIBOT_RED: where Sofibot opens from (pages.py)
# The value of each key before anything saved here was applied (from .env or the shell).
_ORIGINAL = {key: os.environ.get(key) for key in KEYS}
_applied: set[str] = set()  # the keys apply() has set from portal.json


def settings_file():
    return config.SETTINGS_DIR / "portal.json"


def saved() -> dict[str, str]:
    """The settings saved from the portal; {} when there are none (or in the query service)."""
    if os.environ.get(SERVICE_VARIABLE) == "consultas":
        return {}
    return {key: value for key, value in sealed.load(settings_file()).items() if key in KEYS and isinstance(value, str) and value.strip()}


def from_env_file(key: str) -> str:
    """The value .env (or the shell) gives, whatever is saved here."""
    return (_ORIGINAL.get(key) or "").strip()


def apply() -> None:
    """Saved values win; a key no longer saved goes back to its .env value (or is removed).
    A key never saved here is left as it is."""
    values = saved()
    for key in KEYS:
        if key in values:
            os.environ[key] = values[key]
            _applied.add(key)
        elif key in _applied:
            _applied.discard(key)
            if _ORIGINAL.get(key) is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = _ORIGINAL[key]


def save(values: dict[str, str]) -> None:
    """Replace the saved settings with these (only KEYS, empty values dropped) and apply them."""
    sealed.save(settings_file(), {key: value for key, value in values.items() if key in KEYS and value.strip()})
    apply()


def forget(keys=KEYS) -> bool:
    """Go back to .env for these keys. True if any of them was saved."""
    current = saved()
    if not any(key in current for key in keys):
        return False
    save({key: value for key, value in current.items() if key not in keys})
    return True
