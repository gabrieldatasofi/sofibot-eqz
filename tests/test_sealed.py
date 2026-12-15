"""Secrets saved from Administración are encrypted in ajustes/, with the key in acceso/. Invented values."""
import json

import pytest

from sofibot_eqz import config, db, portal_settings, sealed

PASSWORD = "contraseña;inventada-ñ}"


@pytest.fixture(autouse=True)
def saved(folders, monkeypatch):
    monkeypatch.setattr(sealed, "_warned", set())
    db.save_settings({"SQLSERVER_HOST": "sql.empresa.test", "SQLSERVER_USER": "lector", "SQLSERVER_PASSWORD": PASSWORD})
    return config.SETTINGS_DIR / "sqlserver.json"


def test_the_password_is_not_in_the_file_and_is_read_back(saved):
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["SQLSERVER_HOST"] == "sql.empresa.test" and data["SQLSERVER_PASSWORD"].startswith(sealed.PREFIX)
    assert "inventada" not in saved.read_text(encoding="utf-8")
    assert db.saved_settings()["SQLSERVER_PASSWORD"] == PASSWORD
    assert sealed.key_file().parent == config.ACCESS_DIR and not (config.SETTINGS_DIR / sealed.KEY_FILE).exists()


def test_the_entra_secret_uses_the_same_key(monkeypatch):
    monkeypatch.setattr(portal_settings, "apply", lambda: None)
    key = sealed.key_file().read_bytes()
    portal_settings.save({"ENTRA_CLIENT_ID": "id", "ENTRA_CLIENT_SECRET": "secreto-inventado"})
    assert "secreto-inventado" not in portal_settings.settings_file().read_text(encoding="utf-8")
    assert portal_settings.saved()["ENTRA_CLIENT_SECRET"] == "secreto-inventado"
    assert sealed.key_file().read_bytes() == key and db.saved_settings()["SQLSERVER_PASSWORD"] == PASSWORD


def test_what_an_earlier_version_saved_is_encrypted_at_the_start(saved):
    saved.write_text(json.dumps({"SQLSERVER_HOST": "h", "SQLSERVER_PASSWORD": PASSWORD}), encoding="utf-8")
    assert db.saved_settings()["SQLSERVER_PASSWORD"] == PASSWORD  # still works before
    from fastapi.testclient import TestClient
    from sofibot_eqz.server import app

    with TestClient(app):  # runs the start-up
        pass
    assert json.loads(saved.read_text(encoding="utf-8"))["SQLSERVER_PASSWORD"].startswith(sealed.PREFIX)
    assert db.saved_settings() == {"SQLSERVER_HOST": "h", "SQLSERVER_PASSWORD": PASSWORD}
    assert sealed.seal_saved() == []  # once


@pytest.mark.parametrize("lost", ["missing", "other"])
def test_without_the_key_the_password_counts_as_missing(saved, monkeypatch, caplog, lost):
    from cryptography.fernet import Fernet

    monkeypatch.setenv("SQLSERVER_PASSWORD", "la-de-env")
    sealed.key_file().unlink()
    if lost == "other":
        sealed.key_file().write_bytes(Fernet.generate_key())
    assert db.sql_environment()["SQLSERVER_PASSWORD"] == ""  # not the one of .env, for another login
    assert db.saved_settings()["SQLSERVER_HOST"] == "sql.empresa.test"
    assert "cannot be decrypted" in caplog.text and PASSWORD not in caplog.text
    db.save_settings({**db.saved_settings(), "SQLSERVER_PASSWORD": "nueva"})  # typed again
    assert db.saved_settings()["SQLSERVER_PASSWORD"] == "nueva"


def test_a_damaged_key_is_not_replaced(saved):
    sealed.key_file().write_text("rota", encoding="utf-8")
    with pytest.raises(OSError):
        db.save_settings({"SQLSERVER_PASSWORD": "otra"})
    assert sealed.key_file().read_text(encoding="utf-8") == "rota"
