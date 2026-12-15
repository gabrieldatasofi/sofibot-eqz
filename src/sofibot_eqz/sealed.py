"""The settings files of ajustes/ (sqlserver.json, portal.json), with their secrets encrypted.

SQLSERVER_PASSWORD and ENTRA_CLIENT_SECRET are written as "cifrado:v1:<Fernet token>" (AES-128-CBC
and HMAC-SHA256). The key is generated the first time one is saved and lives in another folder,
acceso/.clave-ajustes (never in git): a copy of ajustes/ alone, such as a backup, gives no
password. It does not protect from whoever can read both folders on the server: the portal has
to read the key to connect.

A secret that cannot be decrypted (key lost or changed) counts as not set: an administrator types
it again in Administración. Neither the key nor a secret is ever logged.
"""
import json
import logging
import os
import threading

from cryptography.fernet import Fernet, InvalidToken

from . import config

log = logging.getLogger("sofibot")
SECRETS = ("SQLSERVER_PASSWORD", "ENTRA_CLIENT_SECRET")
PREFIX = "cifrado:v1:"
KEY_FILE = ".clave-ajustes"
_lock = threading.Lock()
_warned: set[str] = set()


def key_file():
    return config.ACCESS_DIR / KEY_FILE


def _warn(message: str) -> None:
    """Once per process: the settings are read on every page."""
    if message not in _warned:
        _warned.add(message)
        log.warning(message)


def _cipher(create: bool = False) -> Fernet:
    """The cipher with this installation's key. OSError if there is no usable key: an existing key
    is never replaced, it would make the other saved secret unreadable."""
    path = key_file()
    with _lock:
        if create and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.unlink(missing_ok=True)
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(Fernet.generate_key())
            os.replace(temporary, path)
        key = path.read_bytes().strip()
    try:
        return Fernet(key)
    except ValueError:
        raise OSError(f"{path} is not a valid key") from None


def load(path) -> dict:
    """A settings file with its secrets decrypted; {} when there is none or it cannot be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        _warn(f"Ignoring {path}, it cannot be read: {exc}")
        return {}
    if not isinstance(data, dict):
        return {}
    for name in SECRETS:
        value = data.get(name)
        if isinstance(value, str) and value.startswith(PREFIX):
            try:
                data[name] = _cipher().decrypt(value[len(PREFIX):].encode()).decode("utf-8")
            except (OSError, InvalidToken):
                _warn(f"{name} in {path} cannot be decrypted with {key_file()}: type it again in Administración")
                data[name] = ""  # not the one in .env: it may belong to another login
    return data


def save(path, data: dict) -> None:
    """Write a settings file, its secrets encrypted, readable by the portal's user only."""
    data = dict(data)
    for name in SECRETS:
        if data.get(name):
            data[name] = PREFIX + _cipher(create=True).encrypt(str(data[name]).encode("utf-8")).decode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    os.replace(temporary, path)


def seal_saved() -> list[str]:
    """At the portal's start: encrypt the secrets an earlier version saved as plain text. The files it changed."""
    changed = []
    for name in ("sqlserver.json", "portal.json"):
        path = config.SETTINGS_DIR / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and any(
                    isinstance(data.get(s), str) and data[s] and not data[s].startswith(PREFIX) for s in SECRETS):
                save(path, data)
                changed.append(name)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            log.warning("Cannot encrypt the secrets saved in %s: %s", path, exc)
    return changed
