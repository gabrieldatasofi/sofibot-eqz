"""Local accounts (acceso/cuentas-locales.json and, with TOTP, cuentas-totp.json): sign-in without
Entra ID, roles, Sofibot's own tokens."""
import json
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from sofibot_eqz import access, auth, cli, identity
from test_consultas import FakeGold, entries, service  # noqa: F401 (fixtures)
from test_drafts import api, contract  # noqa: F401 (fixtures)
from test_pages import CONTRACT, csrf
from test_access import CLIENT, ENTRA, TENANT, FakeEntra, built_report, grant

SECRET = "s" * 40
PASSWORD = "una-contraseña-larga"
EVERYTHING = [*identity.FUNCTION_ROLES, "*"]


def add_account(name="sofibot.admin", roles=EVERYTHING, password=PASSWORD, version=1):
    accounts = {n: dict(a) for n, a in access.read_local_accounts().items()}
    accounts[name] = {"nombre": "Administrador", "hash": identity.hash_password(password), "version": version,
                      "roles": roles}
    access.save_local_accounts(accounts)


@pytest.fixture(autouse=True)
def fresh_failures(monkeypatch):
    auth._failures.clear()
    auth._used_steps.clear()
    monkeypatch.delenv("SOFIBOT_LOCAL_ACCOUNTS", raising=False)


@pytest.fixture
def local_portal(folders, monkeypatch):
    monkeypatch.setenv("SOFIBOT_AUTH", "local")
    monkeypatch.setenv("SOFIBOT_LOCAL_SECRET", SECRET)
    for name in ("SOFIBOT_QUERY_URL", "SOFIBOT_CODE_API", "SOFIBOT_API_TOKEN", "SQLSERVER_HOST",
                 "ENTRA_TENANT_ID", "ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    (folders / "reports" / "gold_schema.json").write_text(json.dumps(CONTRACT))
    (folders / "reports" / "permisos.json").write_text(json.dumps({"roles": {"Ventas": ["gold.ventas"]}}))
    built_report(folders, "ventas")
    add_account()
    from sofibot_eqz.server import app

    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def local_sign_in(client, name="sofibot.admin", password=PASSWORD, next_path="/explore"):
    form = client.get(f"/auth/login?next={next_path}")
    return client.post("/auth/local", data={"csrf": csrf(form.text), "next": next_path,
                                            "usuario": name, "contrasena": password})


# --- Passwords and the accounts file ------------------------------------------------------

def test_passwords_are_hashed_with_scrypt():
    stored = identity.hash_password(PASSWORD)
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    assert identity.password_matches(PASSWORD, stored)
    assert not identity.password_matches(PASSWORD + "x", stored)
    assert not identity.password_matches(PASSWORD, "otro$formato")
    with pytest.raises(ValueError):
        identity.hash_password("corta")


def test_accounts_file_is_checked(folders):
    assert access.read_local_accounts() == {}
    add_account()
    assert access.read_local_accounts()["sofibot.admin"]["roles"] == tuple(sorted(EVERYTHING))
    path = access.local_accounts_file()
    path.write_text(json.dumps({"cuentas": {"ana@empresa.test": {"hash": "x", "version": 1, "roles": []}}}))
    with pytest.raises(access.PermissionsError):
        access.read_local_accounts()  # an e-mail is an Entra user, never a local account
    assert access.load_local_accounts() == {}


def test_star_role_gives_every_table():
    assert access.granted(("Sofibot.Admin", "*"), {"Ventas": {"gold.ventas"}}) == {"*"}
    assert access.covers(access.granted(("*",), {}), ["gold.lo_que_sea"])


# --- Portal sign-in -----------------------------------------------------------------------

def test_local_mode_signs_in_with_user_and_password(local_portal):
    landing = local_portal.get("/")
    assert landing.status_code == 200 and "Iniciar sesión con Microsoft" not in landing.text
    assert local_portal.get("/explore").headers["location"].startswith("/auth/login")
    form = local_portal.get("/auth/login")
    assert 'name="contrasena"' in form.text and "/auth/microsoft" not in form.text
    assert local_sign_in(local_portal, password="mal").headers["location"].endswith("error=1")
    assert local_portal.get("/explore").status_code == 302
    response = local_sign_in(local_portal)
    assert response.status_code == 303 and response.headers["location"] == "/explore"
    page = local_portal.get("/explore").text
    assert "cuenta local" in page and "Administración" in page and "Revisión" in page
    assert local_portal.get("/output/ventas/").status_code == 200  # "*": every report
    admin = local_portal.get("/admin").text
    assert "Solo cuentas locales" in admin and "sofibot.admin" in admin and "Configurado" in admin
    assert "scrypt" not in admin and SECRET not in admin
    users = local_portal.get("/admin/usuarios").text
    assert "Cuentas locales" in users and "todas las tablas" in users


def test_login_form_needs_its_csrf_token(local_portal):
    local_portal.get("/auth/login")
    response = local_portal.post("/auth/local", data={"csrf": "otro", "usuario": "sofibot.admin", "contrasena": PASSWORD})
    assert response.headers["location"].endswith("error=3")
    assert local_portal.get("/explore").status_code == 302


def test_repeated_failures_block_the_account_for_a_while(local_portal):
    for _ in range(auth.FAILURES):
        assert local_sign_in(local_portal, password="mal").headers["location"].endswith("error=1")
    assert local_sign_in(local_portal).headers["location"].endswith("error=2")  # even the right password
    assert local_portal.get("/explore").status_code == 302


def test_changing_the_password_ends_the_session(local_portal):
    local_sign_in(local_portal)
    assert local_portal.get("/explore").status_code == 200
    add_account(version=2)
    assert local_portal.get("/explore").headers["location"].startswith("/auth/login")


def test_roles_come_from_the_account(local_portal):
    add_account("tienda", roles=["Ventas"])
    local_sign_in(local_portal, "tienda")
    page = local_portal.get("/explore").text
    assert "Administración" not in page and local_portal.get("/admin").status_code == 403


def test_entra_mode_offers_both_ways_in(folders, monkeypatch):
    for name, value in ENTRA.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("SOFIBOT_QUERY_URL", raising=False)
    (folders / "reports" / "permisos.json").write_text(json.dumps({"roles": {"Ventas": ["gold.ventas"]}}))
    built_report(folders, "ventas")
    from sofibot_eqz.server import app

    client = TestClient(app, base_url="https://testserver", follow_redirects=False)
    grant("ana@empresa.test", ["Ventas"])
    claims = {"tid": TENANT, "aud": CLIENT, "name": "Ana", "preferred_username": "ana@empresa.test"}
    monkeypatch.setattr(auth, "_client", lambda settings: FakeEntra(claims))
    assert client.get("/auth/login").headers["location"].startswith("https://login.test/")  # no local account
    assert "Iniciar sesión con Microsoft" in client.get("/").text
    add_account()
    landing = client.get("/").text
    assert "Iniciar sesión con Microsoft" not in landing and "cuenta local de Sofibot" in landing
    form = client.get("/auth/login?next=/informes").text
    assert "/auth/microsoft?next=/informes" in form and 'name="contrasena"' in form
    local_sign_in(client)
    assert "Administración" in client.get("/explore").text
    # An Entra user still signs in through Microsoft (the button), with roles from usuarios.json.
    client.cookies.clear()
    assert client.get("/auth/microsoft").headers["location"].startswith("https://login.test/")
    assert client.get("/auth/callback", params={"code": "c1", "state": "s1"}).status_code == 302
    page = client.get("/explore").text
    assert "Ana" in page and "Administración" not in page and "cuenta local" not in page


def test_entra_not_configured_yet_lets_local_accounts_in(folders, monkeypatch):
    """SOFIBOT_AUTH=entra with Entra ID still to fill in: the portal starts, local accounts sign in."""
    monkeypatch.setenv("SOFIBOT_AUTH", "entra")
    for name in ("ENTRA_TENANT_ID", "ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "SOFIBOT_PUBLIC_URL", "SOFIBOT_QUERY_URL",
                 "SQLSERVER_HOST"):
        monkeypatch.delenv(name, raising=False)
    from sofibot_eqz.server import app

    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:  # runs the start-up
        # Neither Entra ID nor a local account yet: the first start creates the administrator.
        assert client.get("/auth/login").headers["location"] == "/auth/inicio"
        add_account()
        form = client.get("/auth/login").text
        assert 'name="contrasena"' in form and "/auth/microsoft" not in form
        # The three ways are shown, and which ones are active here.
        assert form.count("<em>Activa</em>") == 1 and form.count("<em>Sin activar</em>") == 2
        assert "Cuenta de Microsoft" in form and "código del móvil" in form and "sofibot.admin" not in form
        assert client.get("/auth/microsoft").headers["location"] == "/auth/login"
        assert client.get("/auth/callback", params={"code": "c", "state": "s"}).headers["location"] == "/auth/login"
        local_sign_in(client)
        explore = client.get("/explore").text
        assert "Falta por configurar" in explore and "Conexión con SQL Server" in explore
        admin = client.get("/admin").text
        assert "Pendiente de configurar" in admin and "ENTRA_CLIENT_SECRET" in admin and "SQLSERVER_PASSWORD" in admin


@pytest.mark.parametrize("base_url, headers, warned", [
    ("http://192.168.1.20:8080", {}, True),
    ("http://servidor:8080", {}, True),
    ("http://localhost:8080", {}, False),
    ("http://127.0.0.1:8080", {}, False),
    ("https://informes.empresa.test", {}, False),
    ("http://informes.empresa.test", {"X-Forwarded-Proto": "https"}, False),  # behind the HTTPS proxy
])
def test_sign_in_page_explains_plain_http_from_another_computer(local_portal, base_url, headers, warned):
    local_portal.base_url = base_url
    page = local_portal.get("/auth/login", headers=headers).text
    assert ("Sin HTTPS el navegador no guarda la sesión" in page) is warned


def test_admin_without_anything_to_configure_sees_no_notice(local_portal, monkeypatch):
    for name, value in {"SQLSERVER_HOST": "h", "SQLSERVER_DATABASE": "d", "SQLSERVER_USER": "u",
                        "SQLSERVER_PASSWORD": "p", "SOFIBOT_ADMIN_TOKEN": "a" * 40}.items():
        monkeypatch.setenv(name, value)
    local_sign_in(local_portal)
    assert "Falta por configurar" not in local_portal.get("/explore").text
    assert "Pendiente de configurar" not in local_portal.get("/admin").text


SQL_FORM = {"SQLSERVER_HOST": "sql.empresa.test", "SQLSERVER_PORT": "1433", "SQLSERVER_DATABASE": "Almacen",
            "SQLSERVER_AUTH": "sql", "SQLSERVER_USER": "sofibot_lectura", "SQLSERVER_GOLD_SCHEMA": "gold",
            "SQLSERVER_ENCRYPT": "yes", "SQLSERVER_QUERY_TIMEOUT": "300"}
SQL_PASSWORD = "Contraseña-De-Prueba-1"


class FakeServer:
    """Stands in for db.Gold in a connection test: says who connected, reads no rows."""
    works = True

    def __init__(self, settings):
        self.settings = settings

    def server_info(self):
        if not FakeServer.works:
            raise RuntimeError("Login failed for user")
        assert self.settings.password == SQL_PASSWORD
        return {"version": "16.0", "edition": "Developer", "login": self.settings.user, "schema_exists": True,
                "read_only_login": True, "tables": []}


@pytest.fixture
def sql_admin(local_portal, monkeypatch):
    from sofibot_eqz import db

    for name in db.SQL_KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(db, "Gold", FakeServer)
    FakeServer.works = True
    local_sign_in(local_portal)
    return local_portal


def post_sql(client, action, **changes):
    form = client.get("/admin/sqlserver")
    return client.post("/admin/sqlserver", data={"csrf": csrf(form.text), "accion": action, **SQL_FORM, **changes})


def test_admin_sees_the_sql_server_card_and_a_waiting_wheel(sql_admin):
    page = sql_admin.get("/admin").text
    assert "Conexión a SQL Server" in page and 'href="/admin/sqlserver"' in page
    assert "SQL Server: <span class=\"warn\">sin configurar</span>" in page
    assert 'data-wait="Comprobando la conexión' in page and "spinner" in page


def test_sql_server_settings_are_tested_before_saving(sql_admin, folders):
    from sofibot_eqz import db, settings_check

    FakeServer.works = False
    response = post_sql(sql_admin, "probar", SQLSERVER_PASSWORD=SQL_PASSWORD)
    assert response.status_code == 400 and "No se puede conectar" in response.text and "No se ha guardado" in response.text
    assert db.saved_settings() == {} and SQL_PASSWORD not in response.text
    FakeServer.works = True
    response = post_sql(sql_admin, "probar", SQLSERVER_PASSWORD=SQL_PASSWORD)
    assert response.status_code == 200 and "Conexión correcta y guardada" in response.text
    saved = db.saved_settings()
    assert saved["SQLSERVER_HOST"] == "sql.empresa.test" and saved["SQLSERVER_PASSWORD"] == SQL_PASSWORD
    assert settings_check.sql_missing() == []  # the portal now has a connection
    assert db.Settings.from_environment().database == "Almacen"
    page = sql_admin.get("/admin/sqlserver").text
    assert SQL_PASSWORD not in page and "guardado aquí" in page and "Hay una configurada" in page
    # The administration record has the names of the settings, never their values.
    events = sql_admin.get("/admin").text
    assert "conexión SQL Server" in events and "SQLSERVER_PASSWORD" in events and SQL_PASSWORD not in events
    # "Pendiente de configurar" counts the connection saved here, not only .env: next comes the contract.
    assert "Conexión con SQL Server" not in events and "Tablas Gold" in events


def test_an_empty_password_keeps_the_saved_one(sql_admin):
    from sofibot_eqz import db

    assert post_sql(sql_admin, "guardar", SQLSERVER_PASSWORD=SQL_PASSWORD).status_code == 303
    assert post_sql(sql_admin, "probar", SQLSERVER_DATABASE="Otra").status_code == 200
    assert db.saved_settings()["SQLSERVER_PASSWORD"] == SQL_PASSWORD and db.saved_settings()["SQLSERVER_DATABASE"] == "Otra"
    assert post_sql(sql_admin, "olvidar").status_code == 303
    assert db.saved_settings() == {}


@pytest.mark.parametrize("changes, problem", [
    ({"SQLSERVER_HOST": "sql;Trusted_Connection=yes"}, "Servidor"),
    ({"SQLSERVER_PORT": "99999"}, "Puerto"),
    ({"SQLSERVER_DATABASE": ""}, "Base de datos"),
    ({"SQLSERVER_GOLD_SCHEMA": "gold; drop"}, "Esquema Gold"),
    ({"SQLSERVER_AUTH": "otra"}, "Autenticación"),
    ({"SQLSERVER_PASSWORD": ""}, "Contraseña"),
])
def test_sql_server_form_is_checked(sql_admin, changes, problem):
    from sofibot_eqz import db

    response = post_sql(sql_admin, "guardar", **{"SQLSERVER_PASSWORD": SQL_PASSWORD, **changes})
    assert response.status_code == 400 and problem in response.text
    assert db.saved_settings() == {}


def test_saved_settings_win_over_env_but_not_in_the_query_service(folders, monkeypatch):
    from sofibot_eqz import db

    monkeypatch.setenv("SQLSERVER_HOST", "desde-env")
    monkeypatch.delenv(db.SERVICE_VARIABLE, raising=False)
    db.save_settings({"SQLSERVER_HOST": "desde-portal", "OTRA": "no"})
    assert db.sql_environment()["SQLSERVER_HOST"] == "desde-portal" and "OTRA" not in db.saved_settings()
    monkeypatch.setenv(db.SERVICE_VARIABLE, "consultas")
    assert db.sql_environment()["SQLSERVER_HOST"] == "desde-env"


TENANT_ID, CLIENT_ID = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"
ENTRA_SECRET = "Secreto~De.Cliente-1"
ENTRA_FORM = {"ENTRA_TENANT_ID": TENANT_ID, "ENTRA_CLIENT_ID": CLIENT_ID, "SOFIBOT_PUBLIC_URL": "https://informes.empresa.test"}


@pytest.fixture
def entra_admin(local_portal, monkeypatch):
    """An administrator signed in with a local account, before Entra ID is configured."""
    import os

    from sofibot_eqz import admin, portal_settings

    monkeypatch.delenv("SOFIBOT_PUBLIC_URL", raising=False)
    # portal_settings.apply() changes os.environ: monkeypatch puts every key back after the test.
    for key in portal_settings.KEYS:
        monkeypatch.setenv(key, os.environ[key]) if key in os.environ else monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(portal_settings, "_ORIGINAL", {key: os.environ.get(key) for key in portal_settings.KEYS})
    checks = []
    monkeypatch.setattr(admin, "entra_check", lambda values: checks.append(values) or (
        (True, "") if values["ENTRA_CLIENT_SECRET"] == ENTRA_SECRET else (False, ENTRA_ERRORS_SECRET)))
    local_sign_in(local_portal)
    local_portal.checks = checks
    return local_portal


ENTRA_ERRORS_SECRET = "El secreto de cliente no es correcto."


def post_entra(client, action, **changes):
    form = client.get("/admin/entra")
    return client.post("/admin/entra", data={"csrf": csrf(form.text), "accion": action, **ENTRA_FORM, **changes})


def test_users_page_says_why_microsoft_people_cannot_sign_in_yet(entra_admin):
    page = entra_admin.get("/admin/usuarios").text
    assert "Microsoft Entra ID todavía no está configurado" in page and 'href="/admin/entra"' in page
    status = entra_admin.get("/admin").text
    assert "Configurar Entra ID" in status and "sin configurar</span>" in status
    login = entra_admin.get("/auth/login").text
    assert "Iniciar sesión con Microsoft" not in login


def test_entra_page_shows_the_steps_and_the_redirect_uri_of_this_portal(entra_admin):
    page = entra_admin.get("/admin/entra").text
    assert "Registrar Sofibot en Microsoft" in page and "https://testserver/auth/callback" in page
    assert "Todavía no está activo" in page


def test_entra_settings_are_checked_with_microsoft_before_saving(entra_admin):
    from sofibot_eqz import auth, portal_settings

    response = post_entra(entra_admin, "probar", ENTRA_CLIENT_SECRET="otro-secreto")
    assert response.status_code == 400 and "El secreto de cliente no es correcto" in response.text
    assert portal_settings.saved() == {} and not auth.entra_ready() and "otro-secreto" not in response.text
    response = post_entra(entra_admin, "probar", ENTRA_CLIENT_SECRET=ENTRA_SECRET)
    assert response.status_code == 303
    saved = portal_settings.saved()
    assert saved["ENTRA_CLIENT_SECRET"] == ENTRA_SECRET and saved["SOFIBOT_AUTH"] == "entra"
    assert auth.entra_ready() and auth.mode() == "entra"  # applied at once, no restart
    page = entra_admin.get(response.headers["location"]).text
    assert "Datos correctos y guardados" in page and "Activo." in page and ENTRA_SECRET not in page
    # The Microsoft button appears and the local account still signs in next to it.
    login = entra_admin.get("/auth/login").text
    assert "Iniciar sesión con Microsoft" in login and "cuenta local" in login
    assert login.count("<em>Activa</em>") == 2 and login.count("<em>Sin activar</em>") == 1
    assert "Microsoft Entra ID todavía no está configurado" not in entra_admin.get("/admin/usuarios").text
    events = entra_admin.get("/admin").text
    assert "ENTRA_CLIENT_SECRET" in events and ENTRA_SECRET not in events


def test_an_empty_entra_secret_keeps_the_saved_one_and_forget_goes_back_to_env(entra_admin):
    import os

    from sofibot_eqz import auth, portal_settings

    assert post_entra(entra_admin, "guardar", ENTRA_CLIENT_SECRET=ENTRA_SECRET).status_code == 303
    assert post_entra(entra_admin, "probar", SOFIBOT_PUBLIC_URL="https://otra.empresa.test/").status_code == 303
    assert entra_admin.checks[-1]["ENTRA_CLIENT_SECRET"] == ENTRA_SECRET
    assert portal_settings.saved()["SOFIBOT_PUBLIC_URL"] == "https://otra.empresa.test"
    assert post_entra(entra_admin, "olvidar").status_code == 303
    assert "ENTRA_CLIENT_SECRET" not in os.environ and not auth.entra_ready()
    assert auth.mode() == "entra"  # still per-person sign-in: the local account keeps working
    assert local_sign_in(entra_admin).status_code == 303


@pytest.mark.parametrize("changes, problem", [
    ({"ENTRA_TENANT_ID": "no es un id"}, "Id. de directorio"),
    ({"ENTRA_CLIENT_ID": "abc"}, "Id. de aplicación"),
    ({"SOFIBOT_PUBLIC_URL": "http://192.168.1.10:8080"}, "Dirección del portal"),
    ({"SOFIBOT_PUBLIC_URL": "https://informes.empresa.test/ruta"}, "Dirección del portal"),
    ({"ENTRA_CLIENT_SECRET": ""}, "Secreto de cliente"),
])
def test_entra_form_is_checked(entra_admin, changes, problem):
    from sofibot_eqz import portal_settings

    response = post_entra(entra_admin, "guardar", **{"ENTRA_CLIENT_SECRET": ENTRA_SECRET, **changes})
    assert response.status_code == 400 and problem in response.text
    assert portal_settings.saved() == {}


def test_a_domain_is_a_valid_tenant_and_localhost_a_valid_address(entra_admin):
    response = post_entra(entra_admin, "guardar", ENTRA_CLIENT_SECRET=ENTRA_SECRET,
                          ENTRA_TENANT_ID="empresa.onmicrosoft.com", SOFIBOT_PUBLIC_URL="http://localhost:8080")
    assert response.status_code == 303


def test_portal_settings_are_ignored_by_the_query_service(folders, monkeypatch):
    from sofibot_eqz import db, portal_settings

    monkeypatch.delenv(db.SERVICE_VARIABLE, raising=False)
    monkeypatch.setattr(portal_settings, "apply", lambda: None)
    portal_settings.save({"ENTRA_TENANT_ID": TENANT_ID, "OTRA": "no"})
    assert portal_settings.saved() == {"ENTRA_TENANT_ID": TENANT_ID}
    monkeypatch.setenv(db.SERVICE_VARIABLE, "consultas")
    assert portal_settings.saved() == {}


def test_local_account_tag_is_readable_on_the_dark_header():
    from sofibot_eqz import ui

    tag = ui.STYLE.split("header .tag{", 1)[1].split("}", 1)[0]
    assert "color:#fff" in tag  # the bar is dark, the pages are light


# --- Sofibot's own tokens -----------------------------------------------------------------

def test_tokens_identify_the_account_until_its_password_changes(folders, monkeypatch):
    monkeypatch.setenv("SOFIBOT_LOCAL_SECRET", SECRET)
    add_account()
    account = access.read_local_accounts()["sofibot.admin"]
    token = identity.issue_token("sofibot.admin", account, minutes=5)
    who = identity.from_bearer(f"Bearer {token}")
    assert (who.email, who.via, who.has("Sofibot.Autor"), who.tables({})) == ("sofibot.admin", "local", True, None)
    forged = jwt.encode({**jwt.decode(token, options={"verify_signature": False})}, "x" * 40, algorithm="HS256")
    with pytest.raises(identity.IdentityError):
        identity.from_bearer(f"Bearer {forged}")
    expired = identity.issue_token("sofibot.admin", account, minutes=-10)
    with pytest.raises(identity.IdentityError):
        identity.from_bearer(f"Bearer {expired}")
    add_account(version=2)
    with pytest.raises(identity.IdentityError, match="password has changed"):
        identity.from_bearer(f"Bearer {token}")
    monkeypatch.delenv("SOFIBOT_LOCAL_SECRET")
    with pytest.raises(identity.IdentityError, match="SOFIBOT_LOCAL_SECRET"):
        identity.from_bearer(f"Bearer {token}")


def test_secret_must_be_long_and_its_own(monkeypatch):
    monkeypatch.setenv("SOFIBOT_LOCAL_SECRET", "corto")
    assert identity.local_secret() is None
    monkeypatch.setenv("SOFIBOT_LOCAL_SECRET", SECRET)
    monkeypatch.setenv("SOFIBOT_ADMIN_TOKEN", SECRET)
    assert identity.local_secret() is None


def test_report_api_accepts_a_local_token(api, contract, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SOFIBOT_CODE_API", "local")
    monkeypatch.setenv("SOFIBOT_LOCAL_SECRET", SECRET)
    add_account()
    add_account("lector", roles=["Ventas"])
    accounts = access.read_local_accounts()
    author = {"Authorization": "Bearer " + identity.issue_token("sofibot.admin", accounts["sofibot.admin"], 5)}
    reader = {"Authorization": "Bearer " + identity.issue_token("lector", accounts["lector"], 5)}
    assert api.get("/api/code/schema", headers=author).status_code == 200
    assert api.get("/api/code/schema", headers=reader).status_code == 403


def test_query_service_accepts_a_local_token(service, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SOFIBOT_LOCAL_SECRET", SECRET)
    add_account()
    token = identity.issue_token("sofibot.admin", access.read_local_accounts()["sofibot.admin"], 5)
    response = service.get("/api/query/catalog", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200 and response.json()["tables"]


def test_connect_page_gives_a_local_account_its_token(local_portal, monkeypatch):
    monkeypatch.setenv("SOFIBOT_CODE_API", "local")
    local_sign_in(local_portal)
    page = local_portal.get("/conectar").text
    assert "Generar token personal" in page and "Descargar el conector" not in page
    # First who is reading, then one section for each: the terminal is only in the developer's.
    assert 'href="#usuario"' in page and 'href="#desarrollador"' in page
    # The questionnaire comes first; the full list, folded, has the same steps.
    assert page.index('id="cuestionario"') < page.index('id="todas"')
    user, developer = page[page.index('id="todas"'):].split('<section id="desarrollador">')
    assert 'id="claude-desktop"' in user and 'id="codex"' in user and "claude mcp" not in user and "codex mcp" not in user
    assert 'id="claude-code"' in developer and "Trust workspace" in developer and "Tengo el código del proyecto" in developer
    assert page.count("Generar token personal") == 1
    assert "claude mcp add --transport http --scope user sofibot-informes http" in page and "/mcp</code>" in page
    assert local_portal.post("/conectar/token", data={"csrf": "otro"}).status_code == 303
    response = local_portal.post("/conectar/token", data={"csrf": csrf(page)})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert "SOFIBOT_API_TOKEN" in response.text and "SOFIBOT_ENTRA_TENANT_ID" not in response.text
    token = response.text.split("<pre><code>", 1)[1].split("</code>", 1)[0]
    assert identity.from_bearer(f"Bearer {token}").email == "sofibot.admin"
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["exp"] - time.time() > 29 * 24 * 3600


def test_portal_queries_forward_a_short_local_token(local_portal, monkeypatch):
    from sofibot_eqz import pages

    monkeypatch.setenv("SOFIBOT_QUERY_URL", "http://consultas:8080")
    seen = []

    def fake(method, route, token, payload=None):
        seen.append(identity.from_bearer(f"Bearer {token}").email)
        return 200, {"tables": {}}

    monkeypatch.setattr(pages, "call_query_service", fake)
    local_sign_in(local_portal)
    assert "No tienes tablas consultables" in local_portal.get("/consultas").text
    assert seen == ["sofibot.admin"]


# --- Command line -------------------------------------------------------------------------

def test_cli_manages_local_accounts(folders, monkeypatch, capsys):
    assert cli.main(["local-account", "add", "sofibot.admin", "--generate"]) == 0
    out = capsys.readouterr().out
    password = out.split("\n\n    ", 1)[1].split("\n", 1)[0]
    account = access.read_local_accounts()["sofibot.admin"]
    assert identity.password_matches(password, account["hash"]) and "*" in account["roles"]
    assert password not in access.local_accounts_file().read_text()
    assert cli.main(["local-account", "add", "sofibot.admin", "--generate"]) == 1
    assert cli.main(["local-account", "add", "ana@empresa.test", "--generate"]) == 2
    answers = iter(["nueva-contraseña-larga", "nueva-contraseña-larga"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert cli.main(["local-account", "passwd", "sofibot.admin"]) == 0
    account = access.read_local_accounts()["sofibot.admin"]
    assert account["version"] == 2 and identity.password_matches("nueva-contraseña-larga", account["hash"])
    assert cli.main(["local-account", "roles", "sofibot.admin", "Sofibot.Admin", "Ventas"]) == 0
    assert access.read_local_accounts()["sofibot.admin"]["roles"] == ("Sofibot.Admin", "Ventas")
    assert cli.main(["local-account", "revoke", "sofibot.admin"]) == 0
    assert access.read_local_accounts()["sofibot.admin"]["version"] == 3
    assert cli.main(["local-account", "remove", "sofibot.admin"]) == 0
    assert access.read_local_accounts() == {}
    assert "scrypt" not in capsys.readouterr().out


def test_full_access_accounts_are_labelled(local_portal, capsys):
    assert identity.full_access(EVERYTHING) and not identity.full_access(["*"])
    assert not identity.full_access([*identity.FUNCTION_ROLES, "Ventas"])
    add_account("tienda", roles=["Ventas"])
    local_sign_in(local_portal)
    users = local_portal.get("/admin/usuarios").text
    assert users.count('class="tag total"') == 2  # sofibot.admin, and the legend; not tienda
    assert "sofibot.admin (acceso total)" in local_portal.get("/admin").text
    assert "tienda (acceso total)" not in local_portal.get("/admin").text
    assert cli.main(["local-account"]) == 0
    listing = capsys.readouterr().out
    assert "sofibot.admin:" in listing and listing.count("FULL ACCESS") == 1


def test_an_administrator_manages_style_templates(local_portal):
    """List, create, edit (guide and brand), save as new, history, use, preview, merge and delete."""
    import base64
    from urllib.parse import unquote

    from sofibot_eqz import drafts, marca, plantillas
    from test_marca import png

    local_sign_in(local_portal)
    assert local_portal.get("/admin/estilo").headers["location"] == "/informes/estilo/plantillas"  # old links
    page = local_portal.get("/informes/estilo/plantillas").text
    assert 'href="/informes/estilo/plantillas" aria-current=page' in page and "Plantilla de Datasofi" in page and "En uso" in page
    datasofi = plantillas.active_id()
    assert local_portal.post("/informes/estilo/nueva", data={"csrf": "otro", "nombre": "X"}).status_code == 403
    created = local_portal.post("/informes/estilo/nueva", data={"csrf": csrf(page), "nombre": "Ejemplo 2027", "desde": ""},
                                follow_redirects=False)
    new = created.headers["location"].split("/informes/estilo/")[1].split("?")[0]
    assert plantillas.info(new)["nombre"] == "Ejemplo 2027" and plantillas.active_id() == datasofi
    editor = local_portal.get(f"/informes/estilo/{new}").text
    assert "Guardar como nueva" in editor and "Todavía no hay versiones anteriores" in editor and 'id="importar-guia"' in editor and "Vista previa en vivo" in editor
    assert "\ncolores: #2C3968, #D16B1B, #279CDB, #5DAEAB\n" in editor and "  - entero, tabla: El detalle, con buscador" in editor  # the block
    fields = {"csrf": csrf(editor), "accion": "guardar", "plantilla": "Ejemplo 2027", "empresa": "Ejemplo S.A.",
              "lugar": "cabecera", "letra": "georgia", "guia": "## Textos\n\n<script>alert(1)</script> **azul**",
              "logo": "data:image/png;base64," + base64.b64encode(png()).decode(),
              **{f"color{i}": c for i, c in enumerate(["#112233", "#445566", "#778899", "#AABBCC"], 1)}}
    saved = local_portal.post(f"/informes/estilo/{new}", data=fields, follow_redirects=False)
    assert saved.status_code == 303 and "No está en uso" in unquote(saved.headers["location"])
    editor = local_portal.get(f"/informes/estilo/{new}").text
    assert "<script>alert(1)</script>" not in editor and "&lt;script&gt;alert(1)&lt;/script&gt; **azul**" in editor and "Recuperar" in editor
    assert "letra: georgia\n" in editor and "colores: #112233, #445566, #778899, #AABBCC" in editor
    assert local_portal.get(f"/informes/estilo/{new}/logo").content == png()
    with marca.using(plantillas.folder(new)):
        assert marca.load()["letra"] == "georgia" and marca.load()["colores"][0] == "#112233"
    assert marca.load()["colores"] == marca.DATASOFI  # the template in use did not change
    # A refused change leaves everything as it was and keeps what was typed
    wrong = local_portal.post(f"/informes/estilo/{new}", data={**fields, "guia": "Otra guía", "logo": "data:image/svg+xml;base64,PHN2Zz4="})
    assert wrong.status_code == 400 and "No se ha guardado" in wrong.text and "Otra guía" in wrong.text
    assert "azul" in plantillas.guide(new) and len(plantillas.history(new)) == 1
    # Save as new: the original stays
    copy = local_portal.post(f"/informes/estilo/{new}", data={**fields, "accion": "nueva", "guia": "## Tono y textos\n\nCopia", "logo": ""},
                             follow_redirects=False)
    copy_id = copy.headers["location"].split("/informes/estilo/")[1].split("?")[0]
    assert copy_id != new and "Copia" in plantillas.guide(copy_id) and "azul" in plantillas.guide(new)
    assert plantillas.info(copy_id)["nombre"] == "Ejemplo 2027 (nueva)" and brand_logo(copy_id)
    # Preview with invented data, in the template's brand
    shown = local_portal.post(f"/informes/estilo/{new}", data={**fields, "accion": "vista", "logo": "", "color1": "#123456"},
                              follow_redirects=False)
    assert shown.headers["location"] == f"/informes/estilo/{new}/vista-previa/"
    assert "#123456" in local_portal.get(shown.headers["location"]).text  # saved first, then the preview is rebuilt
    local_portal.post(f"/informes/estilo/{new}", data={**fields, "logo": ""})
    preview = local_portal.get(f"/informes/estilo/{new}/vista-previa/")
    assert preview.status_code == 200 and "Datos inventados" in preview.text and "#112233" in preview.text
    assert local_portal.get(f"/informes/estilo/{new}/vista-previa/assets/marca.png").content == png()
    assert local_portal.get(f"/informes/estilo/{new}/vista-previa/../plantilla.json").status_code == 404
    # History: bring back the first version
    before = len(plantillas.history(new))
    version = plantillas.history(new)[-1]["version"]  # the oldest: as it was created
    local_portal.post(f"/informes/estilo/{new}/recuperar", data={"csrf": csrf(editor), "version": version})
    assert plantillas.guide(new) == drafts.style_template() and len(plantillas.history(new)) == before + 1
    # Use it, merge, delete
    local_portal.post(f"/informes/estilo/{new}/usar", data={"csrf": csrf(editor)})
    assert plantillas.active_id() == new and marca.load()["colores"] == marca.DATASOFI  # the version brought back
    assert "No se ha borrado" in unquote(local_portal.post(f"/informes/estilo/{new}/borrar", data={"csrf": csrf(editor)},
                                                           follow_redirects=False).headers["location"])
    plan = local_portal.get(f"/informes/estilo/mezclar?a={datasofi}&b={copy_id}").text
    assert "Crear la plantilla mezclada" in plan and "Tono y textos" in plan
    sections = plantillas.merge_plan(datasofi, copy_id)
    textos = next(i for i, s in enumerate(sections) if s["titulo"] == "Tono y textos")
    merged = local_portal.post("/informes/estilo/mezclar", data={"csrf": csrf(plan), "a": datasofi, "b": copy_id, "nombre": "Mezcla",
                                                              f"s{textos}": "b", "colores": "b", "letra": "a", "logo": "b"},
                               follow_redirects=False)
    merged_id = merged.headers["location"].split("/informes/estilo/")[1].split("?")[0]
    merged_guide = plantillas.guide(merged_id)
    assert "Copia" in merged_guide and "## Colores" in merged_guide and "Todo en español" not in merged_guide
    with marca.using(plantillas.folder(merged_id)):
        assert marca.load()["colores"][0] == "#112233" and marca.load()["letra"] == "roboto" and marca.logo() is not None
    local_portal.post(f"/informes/estilo/{copy_id}/borrar", data={"csrf": csrf(plan)})
    assert not plantillas.exists(copy_id)



def test_the_template_editor_previews_unsaved_settings_and_saves_the_block(local_portal):
    """The live preview is built from what is on screen, not saved; the block at the top of the guide and the
    form are the same settings; a guide that contradicts them is not saved."""
    from urllib.parse import unquote

    from sofibot_eqz import ajustes, marca, plantillas

    local_sign_in(local_portal)
    page = local_portal.get("/informes/estilo/plantillas").text
    created = local_portal.post("/informes/estilo/nueva", data={"csrf": csrf(page), "nombre": "Diseño", "desde": ""},
                                follow_redirects=False)
    new = created.headers["location"].split("/informes/estilo/")[1].split("?")[0]
    editor = local_portal.get(f"/informes/estilo/{new}").text
    token = csrf(editor)
    with marca.using(plantillas.folder(new)):
        base = ajustes.current()
    sent = {**base, "colores": ["#101010", "#202020", "#303030", "#404040"],
            "tarjetas": [{"tipo": "donut", "ancho": "third", "filas": 1, "para": "Reparto por zona"}]}
    assert local_portal.post(f"/informes/estilo/{new}/borrador", json={"ajustes": sent, "guia": ""}).status_code == 403  # no token
    answer = local_portal.post(f"/informes/estilo/{new}/borrador", json={"ajustes": sent, "guia": "Texto", "origen": "form"},
                               headers={"X-CSRF-Token": token}).json()
    assert "colores: #101010, #202020, #303030, #404040" in answer["bloque"] and answer["errores"] == []
    shown = local_portal.get(answer["vista"]).text
    assert "#101010" in shown and "Reparto por zona" in shown and "sofibotDrag" in shown  # with the editing script
    with marca.using(plantillas.folder(new)):
        assert marca.load()["colores"] == marca.DATASOFI and ajustes.load() == ajustes.DATASOFI  # nothing saved
    # The block wins when the guide was the one edited, and the guide is checked against the settings
    guide = "---\nletra: verdana\nindicadores: 2\n---\n## Colores\n\nLos negativos en #E53935.\n"
    answer = local_portal.post(f"/informes/estilo/{new}/borrador", json={"ajustes": sent, "guia": guide, "origen": "guia"},
                               headers={"X-CSRF-Token": token}).json()
    assert answer["ajustes"]["letra"] == "verdana" and answer["ajustes"]["indicadores"] == 2 and "#E53935" in answer["errores"][0]
    wrong = local_portal.post(f"/informes/estilo/{new}/borrador", json={"ajustes": {**sent, "pagina": {**base["pagina"], "texto": "#FFFFFF"}},
                              "guia": "", "origen": "form"}, headers={"X-CSRF-Token": token}).json()
    assert "no se leería" in wrong["error"]
    # Saving: the contradiction stops it; the block is saved in the settings, the guide keeps only its text
    fields = {"csrf": token, "accion": "guardar", "plantilla": "Diseño", "empresa": "", "lugar": "barra", "letra": "roboto",
              **{f"color{i}": c for i, c in enumerate(marca.DATASOFI, 1)}, "esquema": json.dumps({"indicadores": 4, "tarjetas": []})}
    refused = local_portal.post(f"/informes/estilo/{new}", data={**fields, "guia": guide})
    assert refused.status_code == 400 and "#E53935" in refused.text
    saved = local_portal.post(f"/informes/estilo/{new}", data={**fields, "guia": guide.replace("#E53935", "el segundo color")},
                              follow_redirects=False)
    assert saved.status_code == 303 and "Guardada" in unquote(saved.headers["location"])
    with marca.using(plantillas.folder(new)):
        assert marca.load()["letra"] == "verdana" and ajustes.load() == {"indicadores": 2, "tarjetas": []}
    assert plantillas.guide(new).startswith("## Colores") and "---" not in plantillas.guide(new)
    download = local_portal.get(f"/informes/estilo/{new}/guia.md")
    assert download.text.startswith("---\n") and "letra: verdana" in download.text and "## Colores" in download.text


def brand_logo(template_id: str) -> bool:
    from sofibot_eqz import marca, plantillas

    with marca.using(plantillas.folder(template_id)):
        return marca.logo() is not None


def test_each_author_has_a_tune_up_on_top_of_the_template(local_portal):
    """The template stays as it is; the tune-up goes after it, under one heading, only in this author's guide."""
    from urllib.parse import unquote

    from sofibot_eqz import drafts

    local_sign_in(local_portal)
    assert 'href="/informes/estilo"' in local_portal.get("/perfil").text
    page = local_portal.get("/informes/estilo").text
    assert 'id="puesta-a-punto"' in page and 'action="/informes/estilo/puesta-a-punto"' in page
    saved = local_portal.post("/informes/estilo/puesta-a-punto", follow_redirects=False,
                              data={"csrf": csrf(page), "notas": "## Gráficas\n- Nombres largos: barras horizontales."})
    assert saved.status_code == 303 and "Guardada" in unquote(saved.headers["location"])
    assert "Nombres largos" in local_portal.get("/informes/estilo").text
    mine, theirs = drafts.report_guide("sofibot.admin"), drafts.report_guide("otra.persona")
    assert mine.index("## Company report style") < mine.index("## The author's adjustments") < mine.index("Nombres largos")
    tune_up = mine[mine.index("## The author's adjustments"):]
    assert "### Gráficas" in tune_up and "\n## Gráficas" not in tune_up  # one heading of their own
    assert "Nombres largos" not in theirs and "adjustments" not in theirs
    assert drafts.style_guide()[0] == drafts.style_template()  # the template did not change
    assert "sofibot.admin" not in str(drafts.notes_file("sofibot.admin"))
    too_long = local_portal.post("/informes/estilo/puesta-a-punto", data={"csrf": csrf(page), "notas": "x" * (drafts.NOTES_MAX_CHARS + 1)})
    assert too_long.status_code == 400 and "No se ha guardado" in too_long.text
    local_portal.post("/informes/estilo/puesta-a-punto", data={"csrf": csrf(page), "notas": ""})
    assert drafts.personal_notes("sofibot.admin") == ""


def test_levels_decide_what_each_author_may_do_with_the_style(local_portal):
    """1 the company's template, 2 choose among the allowed ones, 3 also the tune-up and requests, 4 managers."""
    from urllib.parse import unquote

    from sofibot_eqz import drafts, plantillas

    add_account("ana.autora", [identity.ROLE_AUTHOR, "Ventas"])
    add_account("gema.gestora", [identity.ROLE_STYLE])
    local_sign_in(local_portal)
    page = local_portal.get("/informes/estilo/plantillas").text
    company = plantillas.active_id()
    other = local_portal.post("/informes/estilo/nueva", data={"csrf": csrf(page), "nombre": "Para elegir", "desde": ""},
                              follow_redirects=False).headers["location"].split("/informes/estilo/")[1].split("?")[0]
    hidden = plantillas.create("Solo gestores", "test")
    levels = local_portal.get("/informes/estilo/libertad").text
    assert "ana.autora" in levels and "4. Gestiona las plantillas" in levels and "Barra de configuración de Revisión" in levels
    saved = local_portal.post("/informes/estilo/libertad", follow_redirects=False,
                              data={"csrf": csrf(levels), "por_defecto": "1", "p:ana.autora": "2", "elegible": [other],
                                    "barra": ["tipo", "filtros"]})
    assert plantillas.bar_options() == {"tipo": True, "ver": False, "tamano": False, "etiquetas": False, "filtros": True,
                                        "orden": False}
    assert saved.status_code == 303 and plantillas.choosable(other) and not plantillas.choosable(hidden)
    assert plantillas.level("ana.autora") == 2 and plantillas.level("otra.persona") == 1 and plantillas.level("gema.gestora") == 4
    local_portal.get("/auth/logout")

    # Level 2: chooses among the allowed ones, no tune-up; cannot manage or change the levels
    local_sign_in(local_portal, "ana.autora")
    mine = local_portal.get("/informes/estilo").text
    assert "Para elegir" in mine and "Solo gestores" not in mine and 'id="puesta-a-punto"' not in mine
    assert "/informes/estilo/plantillas" not in mine  # no tabs for the sections they cannot open
    assert local_portal.get("/informes/estilo/plantillas").status_code == 403
    assert local_portal.get("/informes/estilo/libertad").status_code == 403
    assert local_portal.post("/informes/estilo/elegir", data={"csrf": csrf(mine), "plantilla": hidden}).status_code == 303
    assert plantillas.chosen("ana.autora") is None  # refused: not allowed
    local_portal.post("/informes/estilo/elegir", data={"csrf": csrf(mine), "plantilla": other})
    assert plantillas.template_for("ana.autora") == other
    refused = local_portal.post("/informes/estilo/puesta-a-punto", data={"csrf": csrf(mine), "notas": "- algo"})
    assert refused.status_code == 403 and drafts.personal_notes("ana.autora") == ""
    # A draft written now records the template, so the build applies it
    drafts.create_draft("ventas-ana", "Ventas de Ana", "gold.ventas", actor="ana.autora")
    manifest = json.loads((drafts.config.DRAFTS_DIR / "ventas-ana" / "report.json").read_text(encoding="utf-8"))
    assert manifest["plantilla"] == other
    # When it is no longer allowed, it falls back to the company's
    plantillas.set_choosable(other, False)
    assert plantillas.template_for("ana.autora") is None
    plantillas.set_choosable(other, True)

    # Requests to the managers
    sent = local_portal.post("/informes/estilo/pedir", follow_redirects=False,
                             data={"csrf": csrf(mine), "texto": "La cabecera de las tablas largas no se ve."})
    assert "Enviada" in unquote(sent.headers["location"])
    assert "Pendiente" in local_portal.get("/informes/estilo").text
    local_portal.get("/auth/logout")

    local_sign_in(local_portal, "gema.gestora")
    assert local_portal.get("/informes/estilo/plantillas").status_code == 200
    assert local_portal.get("/informes/estilo/libertad").status_code == 403  # levels: administrators only
    inbox = local_portal.get("/informes/estilo/peticiones").text
    assert "La cabecera de las tablas largas" in inbox and "class=count>1<" in inbox
    request_id = plantillas.requests()[0]["id"]
    local_portal.post(f"/informes/estilo/peticiones/{request_id}", data={"csrf": csrf(inbox), "respuesta": "Arreglado."})
    assert plantillas.open_requests() == 0
    local_portal.get("/auth/logout")
    local_sign_in(local_portal, "ana.autora")
    assert "Arreglado." in local_portal.get("/informes/estilo").text
