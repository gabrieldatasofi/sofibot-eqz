"""First start without .env: the administrator is created from the browser with the code in the log."""
import logging

import pytest
from fastapi.testclient import TestClient

from sofibot_eqz import access, identity, primer_arranque

PASSWORD = "una-contraseña-larga"


def csrf(html: str) -> str:
    return html.split('name="csrf" value="', 1)[1].split('"', 1)[0]


@pytest.fixture
def fresh(folders, monkeypatch):
    """A new installation: nothing in .env about sign-in, no account, no Entra ID."""
    for name in ("SOFIBOT_AUTH", "SOFIBOT_VIEWER_PASSWORD", "SOFIBOT_LOCAL_ACCOUNTS", "ENTRA_TENANT_ID", "ENTRA_CLIENT_ID",
                 "ENTRA_CLIENT_SECRET", "SOFIBOT_PUBLIC_URL", "SOFIBOT_QUERY_URL", "SQLSERVER_HOST"):
        monkeypatch.delenv(name, raising=False)
    from sofibot_eqz import auth

    auth._failures.clear()
    from sofibot_eqz.server import app

    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def create(client, code=None, **changes):
    form = client.get("/auth/inicio?via=contrasena")
    data = {"csrf": csrf(form.text), "codigo": code or primer_arranque.code(), "usuario": "admin",
            "nombre": "Ana Admin", "contrasena": PASSWORD, "repetir": PASSWORD, **changes}
    return client.post("/auth/inicio", data=data)


def test_a_new_installation_is_never_open(fresh):
    assert fresh.get("/explore").headers["location"].startswith("/auth/login")
    assert fresh.get("/auth/login").headers["location"] == "/auth/inicio"
    page = fresh.get("/auth/inicio").text
    assert "Bienvenido a Sofibot" in page
    for via in primer_arranque.WAYS:  # each way explains where the code is
        form = fresh.get(f"/auth/inicio?via={via}").text
        assert "<code>docker compose logs sofibot</code>" in form
        assert 'type="button" class="copy" data-copy="docker compose logs sofibot"' in form  # never submits the form
    for way in ("contrasena", "totp", "entra"):  # three ways in to choose from
        assert f'href="/auth/inicio?via={way}"' in page
    assert primer_arranque.code() not in page  # only the server's log shows it


def test_the_code_is_written_to_the_log_at_start_up(fresh, caplog):
    with caplog.at_level(logging.WARNING, logger="sofibot"), fresh:
        pass
    assert primer_arranque.code() in caplog.text and "/auth/inicio" in caplog.text


def test_the_first_administrator_is_created_with_the_code_and_signed_in(fresh):
    response = create(fresh, code=primer_arranque.code().lower())  # typed in lower case
    assert response.status_code == 303 and response.headers["location"] == "/admin"
    account = access.read_local_accounts()["admin"]
    assert identity.full_access(account["roles"]) and account["nombre"] == "Ana Admin"
    assert PASSWORD not in (primer_arranque.code_file().parent / "cuentas-locales.json").read_text(encoding="utf-8")
    assert not primer_arranque.code_file().exists()  # one use
    page = fresh.get("/admin").text
    assert "Primeros pasos" in page and "Conectar con SQL Server" in page and "siguiente" in page
    assert fresh.get("/admin/primeros-pasos").headers["location"] == "/admin"  # old address
    # From now on: the normal sign-in page, and no second administrator from here.
    assert not primer_arranque.needs_setup()
    assert fresh.get("/auth/inicio").headers["location"] == "/auth/login"
    response = fresh.post("/auth/inicio", data={"codigo": "AAAA-BBBB-CCCC", "usuario": "otro", "contrasena": PASSWORD,
                                                "repetir": PASSWORD})
    assert response.headers["location"] == "/auth/login"
    assert "otro" not in access.read_local_accounts()


@pytest.mark.parametrize("changes, error", [
    ({"code": "AAAA-BBBB-CCCC"}, "1"),
    ({"usuario": "Ana@empresa"}, "4"),
    ({"contrasena": "corta", "repetir": "corta"}, "5"),
    ({"repetir": PASSWORD + "x"}, "6"),
    ({"csrf": "otro"}, "3"),
])
def test_the_first_start_form_is_checked(fresh, changes, error):
    form = fresh.get("/auth/inicio?via=contrasena")
    data = {"csrf": csrf(form.text), "codigo": primer_arranque.code(), "usuario": "admin", "nombre": "",
            "contrasena": PASSWORD, "repetir": PASSWORD}
    if "code" in changes:
        data["codigo"] = changes.pop("code")
    data.update(changes)
    response = fresh.post("/auth/inicio", data=data)
    assert response.status_code == 303 and f"error={error}" in response.headers["location"]
    assert access.read_local_accounts() == {} and primer_arranque.needs_setup()


def test_guessing_the_code_is_blocked(fresh):
    for _ in range(5):
        create(fresh, code="AAAA-BBBB-CCCC")
    assert "error=2" in create(fresh).headers["location"]  # even the right code, for a while
    assert access.read_local_accounts() == {}


def test_an_existing_administrator_means_no_first_start(fresh):
    access.save_local_accounts({"jefe": {"nombre": "Jefe", "hash": identity.hash_password(PASSWORD), "version": 1,
                                         "roles": ["Sofibot.Admin"]}})
    assert not primer_arranque.needs_setup()
    assert fresh.get("/auth/login").status_code == 200


def test_first_steps_follow_the_installation(fresh, monkeypatch):
    create(fresh)
    page = fresh.get("/admin").text
    assert "1 de 8 pasos hechos" in page and "Siguiente: Conectar con SQL Server" in page
    assert "Antes: «Conectar con SQL Server»" in page  # the contract needs the connection
    for name, value in {"SQLSERVER_HOST": "h", "SQLSERVER_DATABASE": "d", "SQLSERVER_USER": "u",
                        "SQLSERVER_PASSWORD": "p"}.items():
        monkeypatch.setenv(name, value)
    page = fresh.get("/admin").text
    assert "2 de 8 pasos hechos" in page and "Siguiente: Leer las tablas Gold" in page
    assert 'action="/admin/esquema"' in page and '<details id="tecnico">' in page  # technical detail folded
    # Every administration page shows the same tabs, grouped in Datos and Acceso.
    for url in ("/admin/sqlserver", "/admin/permisos", "/admin/usuarios", "/admin/cuentas", "/admin/entra", "/admin/docs"):
        tabs = fresh.get(url).text
        assert '<nav class="tabs"' in tabs and f'href="{url}" aria-current=page' in tabs and "<span>Acceso</span>" in tabs


def test_the_first_administrator_can_use_an_authenticator_app(fresh):
    form = fresh.get("/auth/inicio?via=totp")
    assert "código del móvil" in form.text
    response = fresh.post("/auth/inicio", data={"csrf": csrf(form.text), "via": "totp", "codigo": primer_arranque.code(),
                                                "usuario": "ana", "nombre": "Ana", "contrasena": PASSWORD,
                                                "repetir": PASSWORD})
    assert response.headers["location"] == "/auth/inicio/movil"
    assert access.read_totp_accounts() == {} and primer_arranque.needs_setup()  # not before the app works
    page = fresh.get("/auth/inicio/movil")
    assert "<svg" in page.text or "clave secreta" in page.text
    secret = page.text.split("clave secreta\n<code>", 1)[1].split("</code>", 1)[0].replace(" ", "")
    wrong = fresh.post("/auth/inicio/movil", data={"csrf": csrf(page.text), "codigo": "000000"})
    if identity.totp_step(secret, "000000") is None:
        assert "error=9" in wrong.headers["location"] and access.read_totp_accounts() == {}
    import time
    right = identity.totp_code(secret, int(time.time() // identity.TOTP_PERIOD))
    response = fresh.post("/auth/inicio/movil", data={"csrf": csrf(page.text), "codigo": right})
    assert response.headers["location"] == "/admin"
    account = access.read_totp_accounts()["ana"]
    assert account["totp"] == secret and identity.full_access(account["roles"])
    assert not primer_arranque.needs_setup() and not primer_arranque.code_file().exists()
    assert fresh.get("/admin").status_code == 200


def test_the_first_administrator_can_sign_in_with_microsoft(fresh, monkeypatch):
    from sofibot_eqz import admin, portal_settings

    checked = []
    monkeypatch.setattr(admin, "entra_check", lambda values: (checked.append(values) or (True, "")))
    form = fresh.get("/auth/inicio?via=entra")
    assert "https://testserver/auth/callback" in form.text  # the redirect URI to register
    data = {"csrf": csrf(form.text), "via": "entra", "codigo": primer_arranque.code(),
            "ENTRA_TENANT_ID": "11111111-1111-1111-1111-111111111111",
            "ENTRA_CLIENT_ID": "22222222-2222-2222-2222-222222222222", "ENTRA_CLIENT_SECRET": "secreto",
            "SOFIBOT_PUBLIC_URL": "https://testserver", "correo": "Ana@Empresa.com"}
    bad = fresh.post("/auth/inicio", data={**data, "correo": "ana"})
    assert bad.status_code == 400 and not checked and "Correo" in bad.text
    response = fresh.post("/auth/inicio", data=data)
    assert response.headers["location"].startswith("/auth/microsoft") and checked
    assert portal_settings.saved()["SOFIBOT_AUTH"] == "entra"
    assert "Sofibot.Admin" in access.read_users()["ana@empresa.com"]
    # Until Ana actually signs in with Microsoft, setup stays open: a wrong redirect URI cannot lock it.
    assert primer_arranque.needs_setup() and primer_arranque.code_file().exists()
    assert "Iniciar sesión con Microsoft" in fresh.get("/auth/inicio").text
    primer_arranque.entra_signed_in("someone@empresa.com")
    assert primer_arranque.needs_setup()
    primer_arranque.entra_signed_in("ana@empresa.com")
    assert not primer_arranque.needs_setup() and not primer_arranque.code_file().exists()
    portal_settings.forget(portal_settings.KEYS)


def test_microsoft_refusing_the_settings_saves_nothing(fresh, monkeypatch):
    from sofibot_eqz import admin, portal_settings

    monkeypatch.setattr(admin, "entra_check", lambda values: (False, "El secreto de cliente no es correcto."))
    form = fresh.get("/auth/inicio?via=entra")
    response = fresh.post("/auth/inicio", data={
        "csrf": csrf(form.text), "via": "entra", "codigo": primer_arranque.code(),
        "ENTRA_TENANT_ID": "11111111-1111-1111-1111-111111111111", "ENTRA_CLIENT_ID": "22222222-2222-2222-2222-222222222222",
        "ENTRA_CLIENT_SECRET": "mal", "SOFIBOT_PUBLIC_URL": "https://testserver", "correo": "ana@empresa.com"})
    assert response.status_code == 400 and "secreto de cliente no es correcto" in response.text
    assert "11111111-1111-1111-1111-111111111111" in response.text and "mal" not in response.text.split("<form", 1)[1].split("ENTRA_CLIENT_SECRET", 1)[1][:80]
    assert portal_settings.saved() == {} and not primer_arranque.entra_pending()


def test_while_configuring_the_menu_shows_only_administration(fresh, configuring, monkeypatch):
    create(fresh)
    page = fresh.get("/admin").text
    assert 'href="/admin" aria-current=page' in page
    for link in ('href="/informes"', 'href="/conectar"', 'href="/explore"', 'href="/consultas"'):
        assert link not in page.split("<main>", 1)[0]  # not in the menu
    assert fresh.get("/explore").headers["location"] == "/admin"
    # Connected (SQL Server, contract, a data role with tables): the whole menu.
    for name, value in {"SQLSERVER_HOST": "h", "SQLSERVER_DATABASE": "d", "SQLSERVER_USER": "u",
                        "SQLSERVER_PASSWORD": "p"}.items():
        monkeypatch.setenv(name, value)
    from sofibot_eqz import config

    (config.REPORTS_DIR / config.SCHEMA_FILE.name).write_text('{"tables": {}}', encoding="utf-8")
    access.save_permissions({"Ventas": ["gold.ventas"]})
    page = fresh.get("/admin").text.split("<main>", 1)[0]
    assert 'href="/informes"' in page and 'href="/conectar"' in page
    assert fresh.get("/explore").status_code == 200
