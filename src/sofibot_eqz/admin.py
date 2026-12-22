"""Administration page (role Sofibot.Admin, Entra ID sign-in only): how Sofibot is doing and how it works.

- /admin           first steps (until the first report is published), Datos / Acceso / Documentación
                   cards and the technical status folded at the end; tabs on every admin page
- /admin/usuarios  edit acceso/usuarios.json (user -> roles): who may do what
- /admin/permisos  edit acceso/permisos.json (data role -> Gold tables)
- /admin/cuentas   local accounts; unless SOFIBOT_LOCAL_ACCOUNTS_WEB=0, create TOTP accounts with a
                   temporary password (their owner sets a password and scans the QR code at the
                   first sign-in), reset or delete them. Password-only accounts: only on the
                   server, with  sofibot local-account
- /admin/sqlserver the portal's SQL Server connection, saved in ajustes/sqlserver.json (wins over .env)
- /admin/entra     Microsoft Entra ID sign-in, checked with Microsoft and saved in ajustes/portal.json
                   (portal_settings.py, wins over .env)
- /admin/docs      the technical documentation shipped with this version (docs/*.md)

Entra ID only signs users in; roles are given here (access.py). Shows configuration and
structure, never data and never secret values. Every change is logged with the
administrator's e-mail and the previous file is kept in acceso/.copias/.
"""
from contextlib import closing
from datetime import datetime, timezone
from html import escape
import base64
import json
import logging
import os
import platform
import re
import secrets
import sqlite3
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import __version__, access, auth, config, drafts, identity, marca, pages, portal_settings, projects, settings_check, ui
from .identity import ROLE_ADMIN, ROLE_AUTHOR, ROLE_QUERY, ROLE_REVIEWER

log = logging.getLogger("sofibot")
router = APIRouter(prefix="/admin")
ROLE_NAME = access.ROLE_NAME
FUNCTION_ROLES = {ROLE_AUTHOR: "Los escribe con su IA",
                  ROLE_REVIEWER: "Los comprueba y los publica",
                  ROLE_QUERY: "Pregunta a la base de datos",
                  ROLE_ADMIN: "Usuarios, permisos y conexiones"}


def role_names(roles) -> tuple[str, str]:
    """A person's roles as the pages show them: (what they may do, which tables they see)."""
    functions = [identity.FUNCTION_NAMES[r] for r in FUNCTION_ROLES if r in roles]
    tables = ["todas las tablas"] if access.ALL in roles else sorted(r for r in roles if r not in FUNCTION_ROLES)
    return ", ".join(functions) or "—", ", ".join(tables) or "ninguna"


def administrator(request: Request) -> identity.Identity:
    if not auth.per_user():
        raise HTTPException(404, "La administración necesita inicio de sesión por persona (SOFIBOT_AUTH=entra o local).")
    who = ui.user(request)
    if who is None or ROLE_ADMIN not in who.roles:
        raise HTTPException(403, f"Tu usuario no tiene el rol de administración ({ROLE_ADMIN}).")
    return who


def refused(request: Request, exc: HTTPException) -> HTMLResponse:
    return ui.page(request, "Administración", f"<h1>Administración</h1>{ui.notice(str(exc.detail))}",
                   active="admin", status=exc.status_code)


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = request.session["csrf"] = secrets.token_urlsafe(32)
    return token


async def posted(request: Request) -> dict[str, list[str]]:
    fields = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
    expected = request.session.get("csrf", "")
    if not expected or not secrets.compare_digest((fields.get("csrf") or [""])[0], expected):
        raise HTTPException(403, "El formulario ha caducado: recarga la página.")
    return fields


def _registry() -> sqlite3.Connection:
    folder = config.REPORTS_DIR / ".admin"
    folder.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(folder / "registro.sqlite", timeout=10)
    connection.execute("CREATE TABLE IF NOT EXISTS eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, "
                       "persona TEXT NOT NULL, operacion TEXT NOT NULL, detalle TEXT NOT NULL)")
    return connection


def record(who: str, operation: str, detail: str = "") -> None:
    with closing(_registry()) as connection, connection:
        connection.execute("INSERT INTO eventos (fecha, persona, operacion, detalle) VALUES (?, ?, ?, ?)",
                           (datetime.now(timezone.utc).isoformat(timespec="seconds"), who, operation, detail[:1000]))
    log.info("Admin: %s by %s (%s)", operation, who, detail[:200])


def recent_admin_events(limit: int = 10) -> list[tuple]:
    with closing(_registry()) as connection:
        return connection.execute("SELECT fecha, persona, operacion, detalle FROM eventos ORDER BY id DESC LIMIT ?",
                                  (limit,)).fetchall()


def state(ok: bool | None, text: str) -> str:
    css = {True: "ok", False: "bad", None: "warn"}[ok]
    return f'<span class="{css}">{escape(text)}</span>'


def masked(value: str) -> str:
    value = value.strip()
    return "—" if not value else (value[:8] + "…" if len(value) > 12 else value)


def contract() -> dict | None:
    try:
        return json.loads((config.REPORTS_DIR / config.SCHEMA_FILE.name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --- Status -------------------------------------------------------------------------------

def pending_section() -> str:
    """What is still to configure, so an installation can start with a minimal .env and be completed
    later. Setting names and their effect only, never values (settings_check.pending)."""
    items = settings_check.pending(schema_exists=contract() is not None)
    if not items:
        return f"""<h2 id="pendiente">Configuración</h2>
<p>{state(True, "Completa")}: SQL Server, inicio de sesión y tokens configurados.</p>"""
    rows = "".join(
        f"<tr><td><b>{escape(i['area'])}</b><br>{state(False, 'Imprescindible') if i['required'] else state(None, 'Opcional')}</td>"
        f"<td>{'<br>'.join(f'<code>{escape(n)}</code>' for n in i['settings'])}</td>"
        f"<td>{escape(i['effect'])}</td><td>{escape(i['how'])}</td></tr>" for i in items)
    return f"""<h2 id="pendiente">Pendiente de configurar</h2>
<p>Sofibot funciona con lo que ya está configurado. Esto es lo que falta y lo que no funciona hasta entonces.
Casi todo se completa desde estas páginas (columna «Cómo»); lo demás, en <code>.env</code> del servidor y
<code>docker compose up -d</code>. En el servidor, <code>sofibot config</code> da la misma comprobación.</p>
<div class="scroll"><table><tr><th>Qué</th><th>Falta</th><th>Hasta entonces</th><th>Cómo</th></tr>{rows}</table></div>"""


def connection_check(settings) -> tuple[bool, str]:
    """(connected, HTML) for a connection test: server, login and permissions, never rows."""
    from .db import Gold, connection_hint

    try:
        info = Gold(settings).server_info()
    except Exception as exc:
        hint = connection_hint(exc)
        log.warning("Admin database check failed: %s", exc)
        return False, ('<p class="notice bad-notice" role="alert"><b>No se puede conectar.</b> '
                       f'{escape(hint or "Detalle en el log del portal (docker compose logs sofibot).")}</p>')
    return True, ('<p class="notice ok-notice" role="status"><b>Conexión correcta</b> con SQL Server.</p><table>'
                  + "".join(f"<tr><th>{escape(k)}</th><td>{v}</td></tr>" for k, v in [
                      ("Versión", escape(f"{info['version']} · {info['edition']}")),
                      ("Login conectado", escape(info["login"])),
                      ("El esquema existe", state(info["schema_exists"], "Sí" if info["schema_exists"] else "No")),
                      ("Login de solo lectura", state(info["read_only_login"], "Sí" if info["read_only_login"]
                                                      else "No: tiene permisos de escritura o es propietario")),
                      ("Tablas y vistas que ve", str(len(info["tables"]))),
                  ]) + "</table>")


def database_section(check: bool) -> str:
    from .db import Settings

    settings, settings_error = None, ""
    try:
        settings = Settings.from_environment()
        rows = [("Servidor", settings.server), ("Base de datos", settings.database), ("Esquema Gold", settings.schema),
                ("Autenticación", settings.auth), ("Login", settings.user or "(Windows)"),
                ("Cifrado", f"{settings.encrypt}{' · certificado sin comprobar' if settings.trust_certificate else ''}"),
                ("Tiempo máximo por consulta", f"{settings.query_timeout} s")]
    except RuntimeError as exc:
        rows, settings_error = [], ui.notice(str(exc))
    result = connection_check(settings)[1] if check and settings is not None else ""
    schema = contract()
    if schema is None:
        schema_html = ui.notice("No existe reports/gold_schema.json: genéralo con el botón de abajo o con sofibot schema.")
    else:
        tables = schema.get("tables", {})
        documented = sum(1 for t in tables.values() if t.get("description"))
        schema_html = (f"<p>Contrato de esquema generado el {escape(str(schema.get('generated_at', '?')))}: "
                       f"{len(tables)} tablas y vistas ({documented} con descripción).</p>"
                       "<div class='scroll'><table><tr><th>Tabla</th><th>Tipo</th><th>Columnas</th><th>Descripción</th></tr>"
                       + "".join(f"<tr><td>{escape(n)}</td><td>{escape(t.get('type', ''))}</td>"
                                 f"<td class='num'>{len(t.get('columns', []))}</td><td>{escape(t.get('description', ''))}</td></tr>"
                                 for n, t in tables.items()) + "</table></div>")
    return f"""<h2 id="sql">SQL Server y tablas Gold</h2>
<p class="meta">Conexión del portal (builds de informes y vistas previas). El servicio de consultas tiene su propia
conexión y su propio login, en .env.consultas.</p>
{settings_error}<table>{"".join(f"<tr><th>{escape(k)}</th><td>{escape(str(v))}</td></tr>" for k, v in rows)}</table>
<div class="actions"><a class="button primary" href="/admin/sqlserver">Configurar la conexión</a>
<a class="button" href="/admin?comprobar=1#sql" data-wait="{WAIT}">Comprobar la conexión</a>
<form method="post" action="/admin/esquema" style="margin:0" data-wait="Leyendo las tablas Gold de SQL Server…"><input type="hidden" name="csrf" value="{{csrf}}">
<button>Actualizar el contrato de esquema</button></form></div>{result}
<h3>Contrato de esquema</h3>{schema_html}"""


def entra_section(who: identity.Identity) -> str:
    env = os.environ
    if auth.mode() == "local":
        roles = "".join(f"<tr><td>{escape(identity.FUNCTION_NAMES[r])}<br><code>{escape(r)}</code></td><td>{escape(d)}</td></tr>" for r, d in FUNCTION_ROLES.items())
        return f"""<h2 id="entra">Inicio de sesión</h2>
<p>{state(None, "Solo cuentas locales")}: todavía sin Microsoft Entra ID. Tus permisos: {escape("; ".join(role_names(who.roles)))}.</p>
<div class="actions"><a class="button primary" href="/admin/entra">Configurar Entra ID</a></div>
{local_section()}<h3>Permisos de funcionalidad</h3><table><tr><th>Permiso</th><th>Para</th></tr>{roles}</table>"""
    rows = [("Inicio de sesión del portal", state(auth.per_user(), auth.mode())),
            ("Inquilino (tenant)", escape(masked(env.get("ENTRA_TENANT_ID", "")))),
            ("Aplicación (cliente)", escape(masked(env.get("ENTRA_CLIENT_ID", "")))),
            ("Secreto de cliente", state(bool(env.get("ENTRA_CLIENT_SECRET")), "Configurado" if env.get("ENTRA_CLIENT_SECRET") else "Falta")),
            ("Dirección pública", escape(env.get("SOFIBOT_PUBLIC_URL", "—"))),
            ("URI de redirección", escape(env.get("SOFIBOT_PUBLIC_URL", "").rstrip("/") + "/auth/callback")),
            ("Ámbito de la API (para consultas desde el portal)", escape(auth.api_scope() or "no se pide (sin SOFIBOT_QUERY_URL)")),
            ("Horas de sesión", escape(env.get("SOFIBOT_SESSION_HOURS", "8")))]
    try:
        keys = identity._jwks(identity.EntraApi.from_environment().tenant_id).get_signing_keys()
        rows.append(("Claves públicas de Entra ID", state(True, f"Accesibles ({len(keys)})")))
    except Exception:
        rows.append(("Claves públicas de Entra ID", state(False, "No accesibles: las APIs no podrán comprobar tokens")))
    mine = "; ".join(role_names(who.roles))
    roles = "".join(f"<tr><td>{escape(identity.FUNCTION_NAMES[r])}<br><code>{escape(r)}</code></td><td>{escape(d)}</td></tr>" for r, d in FUNCTION_ROLES.items())
    return f"""<h2 id="entra">Microsoft Entra ID</h2>
<div class="actions"><a class="button primary" href="/admin/entra">Configurar Entra ID</a></div>
<table>{"".join(f"<tr><th>{escape(k)}</th><td>{v}</td></tr>" for k, v in rows)}</table>
{local_section()}
<p class="meta">Entra ID solo valida el inicio de sesión. Tus permisos en Sofibot: {escape(mine)}. Se
dan en <a href="/admin/usuarios">Usuarios</a>.</p>
<h3>Permisos de funcionalidad</h3><table><tr><th>Permiso</th><th>Para</th></tr>{roles}</table>"""


FULL_TAG = ' <span class="tag total">acceso total</span>'
OFF_TAG = ' <span class="tag">desactivada</span>'


def local_section() -> str:
    """Local accounts: who can sign in without Entra ID. Never shows a hash or a secret."""
    try:
        enabled, problem = access.enabled_kinds(), ""
    except access.PermissionsError as exc:
        enabled, problem = (), str(exc)
    rows = []
    for kind, label in ((access.PASSWORD, "Cuentas locales (usuario y contraseña)"),
                        (access.TOTP, "Cuentas locales con TOTP (contraseña y código de la app)")):
        try:
            names = ", ".join(f"{n} (acceso total)" if identity.full_access(a["roles"]) else n
                              for n, a in sorted(access.read_accounts(kind).items())) or "ninguna"
            value = (state(True if names == "ninguna" else None, names) if kind in enabled
                     else state(None, f"Desactivadas en SOFIBOT_LOCAL_ACCOUNTS ({names})"))
        except access.PermissionsError as exc:
            value = state(False, str(exc))
        rows.append((label, value))
    if problem:
        rows.append(("SOFIBOT_LOCAL_ACCOUNTS", state(False, problem)))
    rows.append(("Tokens para sus conectores (SOFIBOT_LOCAL_SECRET)",
                 state(True, f"{'Configurado' if identity.local_secret() else 'Generado automáticamente'} · duran "
                       f"{identity.token_days()} días") if identity.token_secret()
                 else state(None, "No configurado: las cuentas locales no pueden usar conectores ni Consultas")))
    return f"""<h3 id="locales">Cuentas locales (sin Entra ID)</h3>
<table>{"".join(f"<tr><th>{escape(k)}</th><td>{v}</td></tr>" for k, v in rows)}</table>
<p class="meta">Entran sin pasar por Microsoft: sirven de acceso de emergencia. Las cuentas con TOTP piden además el
código de una aplicación de autenticación. Se gestionan en el servidor con <code>sofibot local-account</code>
(docs/09-inicio-sesion-entra.md). Cada entrada queda en el registro del portal; tras 5 intentos erróneos en
15 minutos el acceso se bloquea un rato.</p>"""


def mcp_enabled() -> bool:
    from . import mcp_informes

    return mcp_informes.enabled()


def functionality_one() -> str:
    try:
        mode = drafts.api_mode()
    except drafts.DraftError as exc:
        mode = str(exc)
    found = drafts.list_drafts()
    counts = {status: sum(1 for d in found if d["status"] == status) for status in pages.STATUS}
    events = "".join(f"<tr><td>{escape(e['at'][:16].replace('T', ' '))}</td><td>{escape(e['who'])}</td>"
                     f"<td>{escape(e['operation'])}</td><td>{escape(e['slug'])}</td></tr>" for e in drafts.events(10))
    return f"""<h2 id="informes">Funcionalidad 1 · crear informes</h2>
<table><tr><th>API de informes (/api/code)</th><td>{state(mode in drafts.PER_USER_MODES, mode)}</td></tr>
<tr><th>Informes publicados</th><td>{len(projects.projects())} proyectos, {len(projects.built())} generados</td></tr>
<tr><th>Borradores</th><td>{" · ".join(f"{pages.STATUS[k]}: {v}" for k, v in counts.items())}</td></tr>
<tr><th>Builds programados</th><td>{escape(os.environ.get("SOFIBOT_BUILD_SCHEDULE", "") or "ninguno")}</td></tr>
<tr><th>MCP en el portal (/mcp)</th><td>{state(True, "Activo: cada persona autoriza a su IA desde el navegador") if mcp_enabled()
    else state(None, "Desactivado (necesita SOFIBOT_AUTH=entra o local y la API de informes)")}</td></tr>
<tr><th>MCP</th><td><code>sofibot_informes_mcp.py</code>: describe_schema, list_reports, list_drafts, create_draft,
read_file, write_file, check_draft, submit_draft, draft_status, delete_draft. Nunca devuelve datos.</td></tr></table>
<h3>Últimas operaciones</h3>{f"<table><tr><th>Fecha (UTC)</th><th>Persona</th><th>Operación</th><th>Informe</th></tr>{events}</table>" if events else "<p>Ninguna.</p>"}"""


def functionality_two() -> str:
    from .consultas import catalog as catalog_module

    url = pages.query_url()
    if url:
        try:
            import requests

            response = requests.get(f"{url}/health", timeout=5)
            service = state(response.ok, "Responde" if response.ok else f"HTTP {response.status_code}")
        except Exception:
            service = state(False, "No responde")
    else:
        service = state(None, "No configurado (SOFIBOT_QUERY_URL)")
    try:
        entries = catalog_module.load()
        schema = contract()
        problems = catalog_module.problems_against(entries, schema) if schema else ["sin contrato de esquema"]
        catalog_html = state(not problems, f"{len(entries)} tablas" + (f"; problemas: {'; '.join(problems)}" if problems else ""))
        tables = "".join(f"<tr><td>{escape(t)}</td><td>{escape(', '.join(s['measures']))}</td>"
                         f"<td>{escape(', '.join(s['dimensions']))}</td></tr>" for t, s in entries.items())
    except catalog_module.CatalogError as exc:
        catalog_html, tables = state(False, str(exc)), ""
    detail = (f"<div class='scroll'><table><tr><th>Tabla</th><th>Medidas</th><th>Dimensiones</th></tr>{tables}</table></div>"
              if tables else "")
    return f"""<h2 id="consultas">Funcionalidad 2 · consultas de datos</h2>
<table><tr><th>Servicio de consultas</th><td>{service} <span class="meta">{escape(url)}</span></td></tr>
<tr><th>Catálogo (reports/catalogo.json)</th><td>{catalog_html}</td></tr>
<tr><th>MCP</th><td><code>sofibot_consultas_mcp.py</code>: describe_catalog, run_query, record_outcome. Devuelve
datos a la IA del usuario, con sus permisos.</td></tr>
<tr><th>Registro</th><td>En el contenedor de consultas: <code>consultas/registro.sqlite</code>
(<code>sofibot consultas-registro</code>). Nunca guarda valores.</td></tr></table>{detail}"""


TABS = [  # (group, key, url, label): the administration in three groups, as tabs on every page
    ("", "inicio", "/admin", "Inicio"),
    ("Datos", "conexion", "/admin/sqlserver", "Conexión a SQL Server"),
    ("Datos", "permisos", "/admin/permisos", "Lectura de tablas"),
    ("Acceso", "usuarios", "/admin/usuarios", "Usuarios"),
    ("Acceso", "cuentas", "/admin/cuentas", "Cuentas locales"),
    ("Acceso", "entra", "/admin/entra", "Microsoft Entra ID"),
    ("Informes", "estilo", "/admin/estilo", "Estilo de los informes"),
    ("", "docs", "/admin/docs", "Documentación"),
]


def admin_page(request: Request, title: str, body: str, tab: str, status: int = 200) -> HTMLResponse:
    """An administration page: the tabs, then its content."""
    groups: list[tuple[str, list[str]]] = []
    for group, key, url, label in TABS:
        link = f'<a href="{url}"{" aria-current=page" if key == tab else ""}>{escape(label)}</a>'
        if groups and group and groups[-1][0] == group:
            groups[-1][1].append(link)
        else:
            groups.append((group, [link]))
    nav = "".join(f'<div class="tabgroup">{f"<span>{escape(g)}</span>" if g else ""}<div>{"".join(links)}</div></div>'
                  for g, links in groups)
    return ui.page(request, title, f'<nav class="tabs" aria-label="Administración">{nav}</nav>{body}',
                   active="admin", status=status)


@router.get("", response_class=HTMLResponse)
async def status_page(request: Request, comprobar: str = "", mensaje: str = ""):
    try:
        who = administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    steps = await run_in_threadpool(first_steps)
    done, total = steps_progress(steps)
    upcoming = next_step(steps)
    token = escape(csrf_token(request))
    progress = (f'<div class="progress" role="progressbar" aria-valuemin="0" aria-valuemax="{total}" '
                f'aria-valuenow="{done}" aria-label="Pasos hechos"><span style="width:{round(100 * done / total)}%"></span></div>')
    if upcoming:
        top = f"""<h2>Primeros pasos</h2>
{progress}
<p><b>{done} de {total} pasos hechos.</b> Siguiente: {escape(upcoming["title"])}.</p>{steps_html(steps, upcoming, token)}"""
    else:
        top = f"""<p class="notice ok-notice"><b>Configuración completa.</b> Sofibot está configurado y ya hay informes
publicados.</p><details><summary>Ver los primeros pasos</summary>{steps_html(steps, None, token)}</details>"""
    # The figure of the step that comes next; with everything done, the charts.
    figures = {"sql": "sql-off", "contrato": "tabla", "permisos": "permisos", "usuarios": "usuarios", "ia": "ia",
               "publicar": "revision"}.get(upcoming["key"] if upcoming else "", "bars lines donut")
    users, _ = current_users()
    accounts = access.load_local_accounts()
    try:
        roles_with_tables = sum(1 for tables in access.read().values() if tables)
    except access.PermissionsError:
        roles_with_tables = 0
    schema = contract()
    tables_state = state(True, f"{len(schema.get('tables', {}))} en el contrato") if schema else state(None, "sin leer")
    entra_state = state(True, "activo") if auth.entra_ready() else state(None, "sin configurar")
    cards = f"""<h2>Resumen</h2><div class="cards">
<article class="card">{ui.icon("database")}<h3>Datos</h3><ul class="facts"><li>SQL Server: {sql_state()}</li>
<li>Tablas Gold: {tables_state}</li><li>Permisos de lectura: <b>{roles_with_tables}</b></li></ul>
<div class="actions"><a class="button" href="/admin/sqlserver">Conexión</a><a class="button" href="/admin/permisos">Permisos</a></div></article>
<article class="card">{ui.icon("users")}<h3>Acceso</h3><ul class="facts"><li>Personas con permisos: <b>{len(users)}</b></li>
<li>Cuentas locales: <b>{len(accounts)}</b></li><li>Microsoft Entra ID: {entra_state}</li></ul>
<div class="actions"><a class="button" href="/admin/usuarios">Usuarios</a><a class="button" href="/admin/cuentas">Cuentas locales</a>
<a class="button" href="/admin/entra">Entra ID</a></div></article>
{network_card(request, token)}
<article class="card">{ui.icon("book")}<h3>Documentación</h3><p class="meta">Instalación, seguridad, Entra ID, APIs y arquitectura.</p>
<div class="actions"><a class="button" href="/admin/docs">Abrir</a></div></article></div>"""
    sections = await run_in_threadpool(lambda: [
        database_section(comprobar == "1"), entra_section(who), functionality_one(), functionality_two()])
    events = "".join(f"<tr><td>{escape(at[:16].replace('T', ' '))}</td><td>{escape(p)}</td><td>{escape(o)}</td>"
                     f"<td>{escape(d)}</td></tr>" for at, p, o, d in recent_admin_events())
    body = f"""{ui.head("Administración", "Conecta los datos, da acceso a las personas y publica informes.", "gear", figures)}{ui.notice(mensaje) if mensaje else ""}<div class="split"><section>{top}</section><section>{cards}</section></div>
<details id="tecnico"{" open" if comprobar == "1" else ""}><summary>Detalle técnico</summary>
<p class="meta">Sofibot {__version__} · Python {platform.python_version()} · inicio de sesión {auth.mode()}.
<a href="#pendiente">Configuración</a> · <a href="#sql">SQL Server</a> · <a href="#entra">Entra ID</a> · <a href="#informes">Informes</a> ·
<a href="#consultas">Consultas</a> · <a href="#cambios">Cambios</a></p>
{pending_section()}
{"".join(sections).replace("{csrf}", token)}
<h2 id="cambios">Cambios de administración</h2>{f"<table><tr><th>Fecha (UTC)</th><th>Persona</th><th>Operación</th><th>Detalle</th></tr>{events}</table>" if events else "<p>Ninguno.</p>"}
</details>"""
    return admin_page(request, "Administración", body, "inicio")


def network_card(request: Request, token: str) -> str:
    """Where Sofibot opens from: what «Conectar tu IA» offers (pages.on_internet). The portal can only guess it."""
    from . import mcp_informes

    guessed = pages.guessed_internet(mcp_informes.base_url(request))
    chosen = pages.network_choice()
    options = [("", f"Según la dirección (ahora parece {'que desde internet' if guessed else 'que solo desde la red de la empresa'})"),
               ("internet", "Desde internet: Claude y ChatGPT se conectan sin descargar nada"),
               ("interna", "Solo desde la red de la empresa o con VPN: extensión de Claude Desktop y Codex")]
    radios = "".join(f'<label><input type="radio" name="red" value="{value}"{" checked" if value == chosen else ""}> {escape(text)}</label>'
                     for value, text in options)
    return f"""<article class="card" id="red">{ui.icon("spark")}<h3>Conectar la IA</h3>
<p class="meta">¿Desde dónde se abre Sofibot? Decide qué ofrece «Conectar tu IA» a cada persona.</p>
<form method="post" action="/admin/red" class="network"><input type="hidden" name="csrf" value="{token}">{radios}
<div class="actions"><button class="primary">Guardar</button><a class="button" href="/conectar">Ver «Conectar tu IA»</a></div></form></article>"""


@router.post("/red")
async def save_network(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    value = (fields.get("red") or [""])[0].strip().lower()
    if value and value not in pages.NETWORK_CHOICES:
        return RedirectResponse(f"/admin?mensaje={quote('No se ha guardado: elige una de las opciones.')}#red", 303)
    saved = {key: item for key, item in portal_settings.saved().items() if key != pages.NETWORK}
    try:
        portal_settings.save({**saved, **({pages.NETWORK: value} if value else {})})
    except OSError as exc:
        log.warning("Cannot save where Sofibot opens from: %s", exc)
        return RedirectResponse(f"/admin?mensaje={quote('No se puede guardar en la carpeta ajustes/ del servidor.')}#red", 303)
    record(who.email, "Conectar tu IA", value or "según la dirección")
    shown = {"internet": "desde internet", "interna": "solo desde la red de la empresa"}.get(value, "según la dirección")
    return RedirectResponse(f"/admin?mensaje={quote(f'Guardado: Sofibot se abre {shown}. «Conectar tu IA» ya lo tiene en cuenta.')}#red", 303)


def sql_state() -> str:
    missing = settings_check.sql_missing()
    return state(None, "sin configurar") if missing else state(True, "configurada")


HOST = re.compile(r"[A-Za-z0-9._\-]+(\\[A-Za-z0-9._$\-]+)?")
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
FIELDS = [  # (setting, label, help)
    ("SQLSERVER_HOST", "Servidor", "Nombre o IP. Un SQL Server del mismo equipo, desde Docker: host.docker.internal. "
                                   "Instancia con nombre: servidor\\INSTANCIA (y el puerto vacío)."),
    ("SQLSERVER_PORT", "Puerto", "1433 normalmente. Vacío para una instancia con nombre."),
    ("SQLSERVER_DATABASE", "Base de datos", "La base que tiene el esquema Gold."),
    ("SQLSERVER_AUTH", "Autenticación", ""),
    ("SQLSERVER_USER", "Usuario (login)", "Login de solo lectura (sql/crear-login-lectura.sql). Con Entra ID: el Id. de aplicación."),
    ("SQLSERVER_PASSWORD", "Contraseña", ""),
    ("SQLSERVER_GOLD_SCHEMA", "Esquema Gold", "Esquema donde están las tablas o vistas Gold (gold, dbo...)."),
    ("SQLSERVER_ENCRYPT", "Cifrado", ""),
    ("SQLSERVER_TRUST_CERTIFICATE", "Aceptar un certificado autofirmado", ""),
    ("SQLSERVER_QUERY_TIMEOUT", "Tiempo máximo por consulta (segundos)", ""),
]
SHOWN_KEYS = [key for key, _, _ in FIELDS if key != "SQLSERVER_PASSWORD"]
DEFAULTS = {"SQLSERVER_PORT": "1433", "SQLSERVER_AUTH": "sql", "SQLSERVER_GOLD_SCHEMA": "gold",
            "SQLSERVER_ENCRYPT": "yes", "SQLSERVER_TRUST_CERTIFICATE": "0", "SQLSERVER_QUERY_TIMEOUT": "300"}
ADVANCED = ("SQLSERVER_ENCRYPT", "SQLSERVER_TRUST_CERTIFICATE", "SQLSERVER_QUERY_TIMEOUT")  # folded in the form
WAIT = "Comprobando la conexión con SQL Server… puede tardar unos segundos."


# Each problem starts with the name of its field: which one to mark in red.
PROBLEM_FIELDS = {"Servidor": "SQLSERVER_HOST", "Puerto": "SQLSERVER_PORT", "Base de datos": "SQLSERVER_DATABASE",
                  "Autenticación": "SQLSERVER_AUTH", "Usuario": "SQLSERVER_USER", "Contraseña": "SQLSERVER_PASSWORD",
                  "Esquema Gold": "SQLSERVER_GOLD_SCHEMA", "Cifrado": "SQLSERVER_ENCRYPT",
                  "Tiempo máximo por consulta": "SQLSERVER_QUERY_TIMEOUT",
                  "Id. de directorio (inquilino)": "ENTRA_TENANT_ID", "Id. de aplicación (cliente)": "ENTRA_CLIENT_ID",
                  "Secreto de cliente": "ENTRA_CLIENT_SECRET", "Dirección del portal": "SOFIBOT_PUBLIC_URL",
                  "Correo": "correo"}


def wrong_fields(problems: list[str]) -> list[str]:
    return [PROBLEM_FIELDS[name] for name in (p.split(":", 1)[0] for p in problems) if name in PROBLEM_FIELDS]


def sql_form_values(fields: dict[str, list[str]]) -> tuple[dict[str, str], list[str]]:
    """The settings posted by the form, checked. An empty password keeps the current one."""
    from .db import AUTH_MODES, ENCRYPT_MODES, sql_environment

    field = lambda name: (fields.get(name) or [""])[0].strip()  # noqa: E731
    values = {key: field(key) for key in SHOWN_KEYS}
    values["SQLSERVER_TRUST_CERTIFICATE"] = "1" if values["SQLSERVER_TRUST_CERTIFICATE"] == "1" else "0"
    password = (fields.get("SQLSERVER_PASSWORD") or [""])[0]
    problems = []
    if not HOST.fullmatch(values["SQLSERVER_HOST"]) or len(values["SQLSERVER_HOST"]) > 253:
        problems.append("Servidor: un nombre o una IP (letras, números, puntos y guiones; o servidor\\INSTANCIA).")
    port = values["SQLSERVER_PORT"]
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        problems.append("Puerto: un número entre 1 y 65535, o vacío.")
    if not values["SQLSERVER_DATABASE"] or len(values["SQLSERVER_DATABASE"]) > 128:
        problems.append("Base de datos: obligatoria.")
    if values["SQLSERVER_AUTH"] not in AUTH_MODES:
        problems.append("Autenticación: elige una de la lista.")
    elif values["SQLSERVER_AUTH"] != "windows" and not values["SQLSERVER_USER"]:
        problems.append("Usuario: obligatorio con esta autenticación.")
    if not IDENTIFIER.fullmatch(values["SQLSERVER_GOLD_SCHEMA"]) or len(values["SQLSERVER_GOLD_SCHEMA"]) > 128:
        problems.append("Esquema Gold: letras, números y guion bajo, sin espacios.")
    if values["SQLSERVER_ENCRYPT"] not in ENCRYPT_MODES:
        problems.append("Cifrado: elige una de la lista.")
    timeout = values["SQLSERVER_QUERY_TIMEOUT"]
    if not (timeout.isdigit() and 1 <= int(timeout) <= 3600):
        problems.append("Tiempo máximo por consulta: entre 1 y 3600 segundos.")
    if any(ord(c) < 32 for value in [*values.values(), password] for c in value):
        problems.append("Hay caracteres de control en algún campo.")
    if password:
        values["SQLSERVER_PASSWORD"] = password
    elif values["SQLSERVER_AUTH"] != "windows" and not sql_environment().get("SQLSERVER_PASSWORD"):
        problems.append("Contraseña: obligatoria (todavía no hay ninguna).")
    return values, problems


def sql_page(request: Request, values: dict[str, str] | None = None, message: str = "", result: str = "",
             wrong=(), status: int = 200) -> HTMLResponse:
    """The form. Never shows the password, only whether there is one and where each value comes from."""
    from .db import saved_settings

    saved, env = saved_settings(), os.environ
    current = {**{key: env.get(key, "") for key, _, _ in FIELDS}, **saved}
    shown = {key: (values or {}).get(key, current.get(key) or DEFAULTS.get(key, "")) for key, _, _ in FIELDS}
    token = escape(csrf_token(request))

    def origin(key: str) -> str:
        if key in saved:
            return '<span class="tag mine">guardado aquí</span>'
        return '<span class="tag">.env</span>' if env.get(key, "").strip() else ""

    def option(key: str, value: str, label: str) -> str:
        return f'<option value="{value}"{" selected" if shown[key] == value else ""}>{escape(label)}</option>'

    has_password = bool(current.get("SQLSERVER_PASSWORD"))
    inputs, advanced = [], []
    for key, label, help_text in FIELDS:
        if key == "SQLSERVER_TRUST_CERTIFICATE":
            advanced.append(f'<label><input type="checkbox" name="{key}" value="1"{" checked" if shown[key] == "1" else ""}> '
                          f'{escape(label)} {origin(key)}<br><span class="meta">Solo para pruebas con un SQL Server '
                          'local: desactiva la comprobación del certificado.</span></label>')
            continue
        if key == "SQLSERVER_AUTH":
            control = (f'<select name="{key}">{option(key, "sql", "Usuario y contraseña de SQL Server")}'
                       f'{option(key, "entra-sp", "Entra ID, principal de servicio (Azure SQL / Fabric)")}'
                       f'{option(key, "windows", "Windows (solo fuera de Docker)")}</select>')
        elif key == "SQLSERVER_ENCRYPT":
            control = (f'<select name="{key}">{option(key, "yes", "Sí (recomendado)")}'
                       f'{option(key, "strict", "Estricto (TDS 8)")}{option(key, "no", "No")}</select>')
        elif key == "SQLSERVER_PASSWORD":
            control = f'<input type="password" name="{key}" autocomplete="new-password">'
            help_text = ("Nunca se muestra. Hay una configurada: deja el campo vacío para mantenerla." if has_password
                         else "Todavía no hay ninguna.")
        else:
            numeric = ' inputmode="numeric"' if key in ("SQLSERVER_PORT", "SQLSERVER_QUERY_TIMEOUT") else ""
            control = f'<input type="text" name="{key}" value="{escape(shown[key])}"{numeric} autocomplete="off">'
        note = f'<span class="meta">{escape(help_text)}</span>' if help_text else ""
        (advanced if key in ADVANCED else inputs).append(f"<label>{escape(label)} {origin(key)}{control}{note}</label>")
    forget = ""
    if saved:
        forget = (f'<form method="post" action="/admin/sqlserver" class="inline"><input type="hidden" name="csrf" '
                  f'value="{token}"><button name="accion" value="olvidar">Volver a usar solo .env</button> '
                  '<span class="meta">Borra lo guardado aquí.</span></form>')
    changed = any(shown[key] != DEFAULTS[key] for key in ADVANCED)
    body = f"""{ui.head("Conexión a SQL Server", "De aquí lee Sofibot las tablas Gold para generar los informes.", "database",
             "sql-off" if settings_check.sql_missing() else "sql")}
<form method="post" action="/admin/sqlserver" class="stack panel" data-wait="{WAIT}">
<input type="hidden" name="csrf" value="{token}">
<div class="fields">{"".join(inputs)}</div>
{ui.fold("Opciones avanzadas: cifrado, certificado y tiempo máximo", f'<div class="fields">{"".join(advanced)}</div>',
         name="gear", open=changed)}
{ui.outcome(message, result, wrong)}<div class="actions"><button class="primary" name="accion" value="probar">Probar y guardar</button>
<button name="accion" value="guardar" data-wait="Guardando…">Guardar sin probar</button>
<a class="button" href="/admin#sql">Volver</a></div></form>
{ui.fold("Dónde se guarda y qué sustituye", """<ul><li>«Probar y guardar» solo guarda si la conexión funciona.</li>
<li>Lo que guardes aquí <b>sustituye</b> a lo que haya en <code>.env</code> y se aplica al momento, sin reiniciar.</li>
<li>La contraseña queda en el servidor, <b>cifrada</b>, en <code>ajustes/sqlserver.json</code>; la clave está en otra
carpeta, <code>acceso/</code>.</li>
<li>En producción Linux, si preferís tenerla fuera de la carpeta de Sofibot, dejadla en
<code>/etc/sofibot/secretos.env</code> y no la escribáis aquí.</li>
<li>El servicio de consultas tiene su propio login, en <code>.env.consultas</code>.</li></ul>""", name="lock")}
{forget}"""
    return admin_page(request, "Conexión a SQL Server", body, "conexion", status=status)


@router.get("/sqlserver", response_class=HTMLResponse)
def sql_settings_page(request: Request, mensaje: str = ""):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    return sql_page(request, message=mensaje)


@router.post("/sqlserver")
async def save_sql_settings(request: Request):
    from .db import Settings, forget_settings, save_settings, saved_settings

    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    action = (fields.get("accion") or [""])[0]
    if action == "olvidar":
        if forget_settings():
            record(who.email, "conexión SQL Server", "vuelve a usar .env")
        return RedirectResponse(f"/admin/sqlserver?mensaje={quote('Se usa de nuevo la conexión de .env.')}", 303)
    values, problems = sql_form_values(fields)
    if problems:
        return sql_page(request, values, message="No se ha guardado. " + " ".join(problems),
                        wrong=wrong_fields(problems), status=400)
    saved = saved_settings()
    new = {**saved, **values}  # an empty password keeps the saved one, or the one in .env
    result = ""
    if action == "probar":
        connected, result = await run_in_threadpool(connection_check, Settings.from_environment({**os.environ, **new}))
        if not connected:
            return sql_page(request, values, result=result + ui.notice(
                "No se ha guardado nada. Si escribiste una contraseña nueva, vuelve a escribirla."), status=400)
    try:
        save_settings(new)
    except OSError as exc:
        log.warning("Cannot save the SQL Server settings: %s", exc)
        return sql_page(request, values, result=ui.notice(
            "No se puede guardar en las carpetas ajustes/ y acceso/ del servidor: comprueba que existen y que el portal "
            "puede escribir en ellas (en Linux: sudo chown -R 10001:10001 ajustes acceso)."), status=500)
    changed = [key for key, _, _ in FIELDS if new.get(key) != saved.get(key)]
    record(who.email, "conexión SQL Server", "campos: " + (", ".join(changed) or "ninguno"))  # names, never values
    if action == "probar":
        return sql_page(request, message="Conexión correcta y guardada. Ya se pueden generar informes.", result=result)
    return RedirectResponse(f"/admin/sqlserver?mensaje={quote('Guardado sin probar.')}", 303)


# --- First steps --------------------------------------------------------------------------

def first_steps() -> list[dict]:
    """The setup of an installation in order, each with whether it is done: from the first administrator
    to the first published report. Structure only (files, settings, counts of reports), never data."""
    users, _ = current_users()
    accounts = access.load_local_accounts()
    try:
        roles_with_tables = [role for role, tables in access.read().items() if tables]
    except access.PermissionsError:
        roles_with_tables = []
    sql_ready = not settings_check.sql_missing()
    has_contract = contract() is not None
    published = projects.projects()
    built = projects.built()
    return [
        {"key": "admin", "icon": "user", "title": "Cuenta de administrador", "done": True,
         "text": "Ya la tienes: es la cuenta con la que has entrado."},
        {"key": "sql", "icon": "database", "title": "Conectar con SQL Server", "done": sql_ready,
         "text": "El servidor, la base de datos y un login de solo lectura del almacén con las tablas Gold.",
         "action": ("/admin/sqlserver", "Configurar la conexión")},
        {"key": "contrato", "icon": "table", "title": "Leer las tablas Gold (contrato de esquema)", "done": has_contract,
         "text": "Sofibot lee de SQL Server la estructura de las tablas Gold (nombres, columnas y descripciones, nunca "
                 "filas). Es lo único que ven los asistentes de IA.",
         "form": ("/admin/esquema", "Leer las tablas Gold" if not has_contract else "Volver a leerlas",
                  "Leyendo las tablas Gold de SQL Server…"), "needs": None if sql_ready else "sql"},
        {"key": "permisos", "icon": "lock", "title": "Crear los permisos de lectura de tablas", "done": bool(roles_with_tables),
         "text": "Crea permisos como Ventas o Dirección y elige qué tablas Gold puede leer cada uno. "
                 "Tu cuenta de administrador ya las ve todas; las demás personas, solo las que les des.",
         "action": ("/admin/permisos", "Editar permisos"), "needs": None if has_contract else "contrato"},
        {"key": "entra", "icon": "microsoft", "title": "Entrar con Microsoft (Entra ID)", "done": auth.entra_ready(), "optional": True,
         "text": "Para que cada persona entre con su cuenta de Microsoft de la empresa. Sin esto, solo entran "
                 "cuentas locales.",
         "action": ("/admin/entra", "Configurar Entra ID")},
        {"key": "usuarios", "icon": "users", "title": "Dar acceso a las personas",
         "done": bool(users) or len(accounts) > 1,
         "text": "Añade a cada persona y marca qué puede hacer en Sofibot (permisos de funcionalidad) y qué "
                 "tablas ve (permisos de lectura).",
         "action": ("/admin/usuarios", "Editar usuarios")},
        {"key": "ia", "icon": "spark", "title": "Conectar la IA y escribir un informe", "done": bool(drafts.list_drafts()) or bool(published),
         "text": "Cada autor conecta Claude o Codex con Sofibot desde «Conectar tu IA» y le pide un informe: "
                 "la IA escribe el código con el contrato de esquema, sin ver los datos, y lo envía a revisión.",
         "action": ("/conectar", "Conectar tu IA")},
        {"key": "publicar", "icon": "check", "title": "Revisar y publicar el informe", "done": bool(published),
         "text": "Un revisor genera la vista previa con los datos reales, la comprueba y la publica.",
         "action": ("/revision", "Ir a Revisión")},
        {"key": "ver", "icon": "report", "title": "Ver el informe publicado", "done": bool(built),
         "text": "Todos los que tengan permiso sobre sus tablas lo ven en Informes. Se regenera cada día a la hora "
                 "programada.",
         "action": ("/informes", "Ver informes")},
    ]


def steps_progress(steps: list[dict]) -> tuple[int, int]:
    required = [step for step in steps if not step.get("optional")]
    return sum(1 for step in required if step["done"]), len(required)


def next_step(steps: list[dict]) -> dict | None:
    return next((step for step in steps if not step["done"] and not step.get("optional")), None)


def steps_html(steps: list[dict], upcoming: dict | None, token: str) -> str:
    items = []
    for number, step in enumerate(steps, 1):
        current = upcoming is not None and step["key"] == upcoming["key"]
        css = "done" if step["done"] else "current" if current else "todo"
        mark = "✓" if step["done"] else str(number)
        badge = (' <span class="tag">opcional</span>' if step.get("optional") else "") + (
            ' <span class="tag mine">siguiente</span>' if current else "")
        blocked = None if step["done"] else step.get("needs")
        if blocked:
            action = f'<p class="meta">Antes: «{escape(next(s["title"] for s in steps if s["key"] == blocked))}».</p>'
        elif "form" in step:
            url, label, wait = step["form"]
            action = (f'<form method="post" action="{url}" class="inline" data-wait="{escape(wait)}">'
                      f'<input type="hidden" name="csrf" value="{token}">'
                      f'<button class="{"primary" if current else ""}">{escape(label)}</button></form>')
        elif "action" in step:
            url, label = step["action"]
            action = f'<a class="button{" primary" if current else ""}" href="{url}">{escape(label)}</a>'
        else:
            action = ""
        title = (f'<span class="dot" aria-hidden="true">{mark}</span>{ui.svg(step["icon"], 20)}'
                 f'<span class="title">{escape(step["title"])}{badge}<span class="sr">{" (hecho)" if step["done"] else ""}</span></span>')
        items.append(f'<li><details class="step {css}"{" open" if current else ""}><summary>{title}</summary>'
                     f'<div><p>{escape(step["text"])}</p><div class="actions">{action}</div></div></details></li>')
    return f'<ol class="steps">{"".join(items)}</ol>'


@router.get("/primeros-pasos")
def first_steps_page():
    """Old address: the first steps are the start of Administración."""
    return RedirectResponse("/admin", 302)


# --- Microsoft Entra ID -------------------------------------------------------------------

GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
TENANT = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PUBLIC_URL = re.compile(r"(https://[A-Za-z0-9.\-]+(:\d{1,5})?|http://localhost(:\d{1,5})?)")
ENTRA_WAIT = "Comprobando los datos con Microsoft… puede tardar unos segundos."
# Microsoft's error codes that mean a wrong value in the form, in words for an administrator.
ENTRA_ERRORS = {"AADSTS90002": "El Id. de directorio (inquilino) no existe.",
                "AADSTS900023": "El Id. de directorio (inquilino) no es válido.",
                "AADSTS700016": "El Id. de aplicación (cliente) no existe en ese directorio.",
                "AADSTS7000215": "El secreto de cliente no es correcto: copia el «Valor» del secreto, no su «Id. de secreto».",
                "AADSTS7000222": "El secreto de cliente ha caducado: crea uno nuevo en Certificados y secretos."}


def entra_check(values: dict[str, str]) -> tuple[bool, str]:
    """Ask Microsoft for an app token with these settings: proves directory, application and secret.
    The redirect URI is only checked at the first real sign-in."""
    try:
        import msal

        app = msal.ConfidentialClientApplication(
            values["ENTRA_CLIENT_ID"], client_credential=values["ENTRA_CLIENT_SECRET"],
            authority=f"https://login.microsoftonline.com/{values['ENTRA_TENANT_ID']}", timeout=15)
        result = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    except Exception as exc:  # unknown tenant (raised by msal), no network...
        text = str(exc)
        known = next((m for code, m in ENTRA_ERRORS.items() if code in text), "")
        if not known and ("tenant" in text.lower() or "authority" in text.lower()):
            known = ENTRA_ERRORS["AADSTS90002"]
        log.warning("Entra ID check failed: %s", exc)
        return False, known or "No se ha podido hablar con Microsoft (login.microsoftonline.com): comprueba que el servidor tiene salida a Internet."
    if "access_token" in result:
        return True, ""
    description = str(result.get("error_description", ""))
    log.warning("Entra ID check failed: %s", description.splitlines()[0] if description else result.get("error"))
    return False, next((m for code, m in ENTRA_ERRORS.items() if code in description),
                       "Microsoft no acepta estos datos. Revisa los tres valores del registro de la aplicación.")


def entra_current() -> dict[str, str]:
    return {key: os.environ.get(key, "").strip() for key in portal_settings.ENTRA_KEYS}


def entra_page(request: Request, values: dict[str, str] | None = None, message: str = "", result: str = "",
               wrong=(), status: int = 200) -> HTMLResponse:
    """The form and the steps in Microsoft's portal. Never shows the client secret."""
    saved = portal_settings.saved()
    current = entra_current()
    suggested = str(request.base_url).rstrip("/")
    shown = {**current, **(values or {})}
    if not shown.get("SOFIBOT_PUBLIC_URL"):
        shown["SOFIBOT_PUBLIC_URL"] = suggested
    redirect = shown["SOFIBOT_PUBLIC_URL"].rstrip("/") + "/auth/callback"
    token = escape(csrf_token(request))

    def origin(key: str) -> str:
        if key in saved:
            return '<span class="tag mine">guardado aquí</span>'
        return '<span class="tag">.env</span>' if portal_settings.from_env_file(key) else ""

    ready = auth.entra_ready()
    if ready:
        status_html = ('<p class="notice ok-notice" role="status"><b>Activo.</b> La página de inicio de sesión muestra '
                       '«Iniciar sesión con Microsoft». Quien entre así solo ve lo que le des en '
                       '<a href="/admin/usuarios">Usuarios</a>.</p>')
    else:
        status_html = ('<p class="notice" role="status"><b>Todavía no está activo.</b> Hasta completar este formulario, '
                       'nadie puede entrar con su cuenta de Microsoft: solo las cuentas locales.</p>')
    secret_help = ("Nunca se muestra. Hay uno configurado: deja el campo vacío para mantenerlo."
                   if current["ENTRA_CLIENT_SECRET"] else "El «Valor» del secreto (se ve una sola vez en Microsoft).")
    forget = ""
    if any(key in saved for key in portal_settings.ENTRA_KEYS):
        forget = (f'<form method="post" action="/admin/entra" class="inline"><input type="hidden" name="csrf" '
                  f'value="{token}"><button name="accion" value="olvidar">Borrar lo guardado aquí</button> '
                  '<span class="meta">Vuelve a usar lo que haya en .env, si hay algo.</span></form>')
    plain_http = ""
    if not shown["SOFIBOT_PUBLIC_URL"].startswith(("https://", "http://localhost")):
        plain_http = ui.notice("Microsoft solo acepta direcciones https:// (o http://localhost en este mismo equipo). "
                               "Para entrar desde otros equipos, el portal necesita HTTPS (docs/08-acceso-https.md).")
    body = f"""{ui.head("Microsoft Entra ID", "Cada persona entra en Sofibot con su cuenta de Microsoft de la empresa.", "microsoft", "entra")}
{status_html}
<h2><span class="num">1</span>Registrar Sofibot en Microsoft</h2>
<details{"" if ready else " open"}><summary>Cómo hacerlo, una sola vez (unos 5 minutos)</summary>
<ol>
<li>Abre <a href="https://entra.microsoft.com" target="_blank" rel="noopener">entra.microsoft.com</a> con una cuenta
que pueda registrar aplicaciones y ve a <b>Aplicaciones → Registros de aplicaciones → Nuevo registro</b>.</li>
<li>Nombre: <code>Sofibot</code>. Tipos de cuenta: <b>solo las cuentas de este directorio organizativo</b>.</li>
<li>URI de redirección: plataforma <b>Web</b> y esta dirección:<br><code class="once">{escape(redirect)}</code></li>
<li>Pulsa <b>Registrar</b>. En la página <b>Información general</b> copia el <b>Id. de aplicación (cliente)</b> y el
<b>Id. de directorio (inquilino)</b> en el formulario de abajo.</li>
<li>Ve a <b>Certificados y secretos → Nuevo secreto de cliente</b>, ponle una caducidad y copia su
<b>Valor</b> (no el «Id. de secreto»): Microsoft solo lo muestra una vez.</li>
</ol>
<p class="meta">Para que solo entren algunas personas: en <b>Aplicaciones empresariales → Sofibot → Propiedades</b>,
«¿Se requiere asignación?» = Sí, y asígnalas en «Usuarios y grupos». Detalle: docs/09-inicio-sesion-entra.md.</p>
</details>
<h2><span class="num">2</span>Datos del registro</h2>{plain_http}
<form method="post" action="/admin/entra" class="stack panel" data-wait="{ENTRA_WAIT}">
<input type="hidden" name="csrf" value="{token}">
<div class="fields"><label>Id. de directorio (inquilino) {origin("ENTRA_TENANT_ID")}
<input type="text" name="ENTRA_TENANT_ID" value="{escape(shown.get("ENTRA_TENANT_ID", ""))}" autocomplete="off"
 placeholder="00000000-0000-0000-0000-000000000000"></label>
<label>Id. de aplicación (cliente) {origin("ENTRA_CLIENT_ID")}
<input type="text" name="ENTRA_CLIENT_ID" value="{escape(shown.get("ENTRA_CLIENT_ID", ""))}" autocomplete="off"
 placeholder="00000000-0000-0000-0000-000000000000"></label>
<label>Secreto de cliente {origin("ENTRA_CLIENT_SECRET")}
<input type="password" name="ENTRA_CLIENT_SECRET" autocomplete="new-password"><span class="meta">{escape(secret_help)}</span></label>
<label>Dirección del portal {origin("SOFIBOT_PUBLIC_URL")}
<input type="text" name="SOFIBOT_PUBLIC_URL" value="{escape(shown["SOFIBOT_PUBLIC_URL"])}" autocomplete="off">
<span class="meta">La que se escribe en el navegador para abrir Sofibot. La URI de redirección es esta dirección +
/auth/callback.</span></label></div>
{ui.outcome(message, result, wrong)}<div class="actions"><button class="primary" name="accion" value="probar">Comprobar y guardar</button>
<button name="accion" value="guardar" data-wait="Guardando…">Guardar sin comprobar</button>
<a class="button" href="/admin">Volver</a></div></form>
{ui.fold("Qué se comprueba y dónde se guarda", """<p>«Comprobar y guardar» pregunta a Microsoft si el directorio, la aplicación y el
secreto son correctos, y solo guarda si lo son. Se guarda en el servidor, en <code>ajustes/portal.json</code>, con el
secreto <b>cifrado</b> (la clave está en otra carpeta, <code>acceso/</code>); sustituye a lo que haya en <code>.env</code> y se aplica al momento, sin reiniciar.</p>""", name="lock")}
<h2><span class="num">3</span>Dar acceso a las personas</h2>
<p>Microsoft dice <b>quién es</b> cada persona; <b>qué puede hacer</b> lo decides tú. Quien no está en la lista no ve nada.</p>
<div class="actions"><a class="button" href="/admin/usuarios">Ir a Usuarios</a></div>
{forget}"""
    return admin_page(request, "Microsoft Entra ID", body, "entra", status=status)


def entra_form_values(fields: dict[str, list[str]]) -> tuple[dict[str, str], list[str]]:
    """The posted settings, checked. An empty secret keeps the current one."""
    field = lambda name: (fields.get(name) or [""])[0].strip()  # noqa: E731
    values = {key: field(key) for key in portal_settings.ENTRA_KEYS}
    values["SOFIBOT_PUBLIC_URL"] = values["SOFIBOT_PUBLIC_URL"].rstrip("/")
    problems = []
    if not TENANT.fullmatch(values["ENTRA_TENANT_ID"]):
        problems.append("Id. de directorio (inquilino): un identificador como 00000000-0000-… o un dominio (empresa.onmicrosoft.com).")
    if not GUID.fullmatch(values["ENTRA_CLIENT_ID"]):
        problems.append("Id. de aplicación (cliente): un identificador como 00000000-0000-0000-0000-000000000000.")
    if not PUBLIC_URL.fullmatch(values["SOFIBOT_PUBLIC_URL"]):
        problems.append("Dirección del portal: debe empezar por https:// (o http://localhost en este mismo equipo), "
                        "sin ruta, por ejemplo https://informes.empresa.local.")
    if any(ord(c) < 32 for value in values.values() for c in value):
        problems.append("Hay caracteres de control en algún campo.")
    if not values["ENTRA_CLIENT_SECRET"]:
        values["ENTRA_CLIENT_SECRET"] = os.environ.get("ENTRA_CLIENT_SECRET", "").strip()
        if not values["ENTRA_CLIENT_SECRET"]:
            problems.append("Secreto de cliente: obligatorio (todavía no hay ninguno).")
    return values, problems


@router.get("/entra", response_class=HTMLResponse)
def entra_settings_page(request: Request, mensaje: str = ""):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    return entra_page(request, message=mensaje)


@router.post("/entra")
async def save_entra_settings(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    action = (fields.get("accion") or [""])[0]
    if action == "olvidar":
        if portal_settings.forget(portal_settings.ENTRA_KEYS):
            record(who.email, "Entra ID", "vuelve a usar .env")
        return RedirectResponse(f"/admin/entra?mensaje={quote('Borrado. Se usa de nuevo lo que haya en .env.')}", 303)
    values, problems = entra_form_values(fields)
    shown = {k: v for k, v in values.items() if k != "ENTRA_CLIENT_SECRET"}
    if problems:
        return entra_page(request, shown, message="No se ha guardado. " + " ".join(problems),
                        wrong=wrong_fields(problems), status=400)
    if action == "probar":
        ok, problem = await run_in_threadpool(entra_check, values)
        if not ok:
            return entra_page(request, shown, status=400, result=(
                f'<p class="notice bad-notice" role="alert"><b>Microsoft no acepta estos datos.</b> {escape(problem)} '
                'No se ha guardado nada; si escribiste un secreto, vuelve a escribirlo.</p>'))
    previous = portal_settings.saved()
    new = {**previous, **values}
    if auth.mode() != "entra":
        new["SOFIBOT_AUTH"] = "entra"  # local accounts keep signing in next to Microsoft
    try:
        portal_settings.save(new)
    except OSError as exc:
        log.warning("Cannot save the Entra ID settings: %s", exc)
        return entra_page(request, shown, status=500, result=ui.notice(
            "No se puede guardar en las carpetas ajustes/ y acceso/ del servidor: comprueba que existen y que el portal "
            "puede escribir en ellas (en Linux: sudo chown -R 10001:10001 ajustes acceso)."))
    changed = [key for key in new if new.get(key) != previous.get(key)]
    record(who.email, "Entra ID", "campos: " + (", ".join(changed) or "ninguno"))  # names, never values
    message = ("Datos correctos y guardados. " if action == "probar" else "Guardado sin comprobar. ") + (
        "La página de inicio de sesión ya muestra «Iniciar sesión con Microsoft». Siguiente paso: "
        "da permisos a cada persona en Usuarios." if auth.entra_ready() else "")
    return RedirectResponse(f"/admin/entra?mensaje={quote(message)}", 303)


@router.post("/esquema")
async def refresh_schema(request: Request):
    """Rewrite reports/gold_schema.json from SQL Server's catalog: structure only, no rows."""
    try:
        who = administrator(request)
        await posted(request)
    except HTTPException as exc:
        return refused(request, exc)

    def write():
        from .schema import describe

        text = json.dumps(describe(), indent=2, ensure_ascii=False) + "\n"
        (config.REPORTS_DIR / config.SCHEMA_FILE.name).write_text(text, encoding="utf-8")

    try:
        await run_in_threadpool(write)
        record(who.email, "actualizar esquema")
        message = "Contrato de esquema actualizado."
    except Exception as exc:
        log.warning("Admin schema refresh failed: %s", exc)
        message = "No se ha podido actualizar: comprueba la conexión. Detalle en el log del portal."
    return RedirectResponse(f"/admin?mensaje={quote(message)}", 303)


# --- Permissions --------------------------------------------------------------------------

def current_permissions() -> dict[str, list[str]]:
    try:
        data = json.loads(access.permissions_file().read_text(encoding="utf-8"))
        roles = data.get("roles", {}) if isinstance(data, dict) else {}
        return {r: list(t) for r, t in roles.items() if isinstance(t, list)}
    except (OSError, ValueError):
        return {}


@router.get("/permisos", response_class=HTMLResponse)
def permissions_page(request: Request, mensaje: str = ""):
    return permissions_form(request, mensaje)


def permissions_form(request: Request, mensaje: str = "", wrong=(), typed=None, status: int = 200):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    roles = current_permissions()
    schema = contract() or {}
    tables = sorted({t.casefold() for t in schema.get("tables", {})} | {t for ts in roles.values() for t in ts if t != access.ALL})
    reports = {}
    for slug, path in projects.projects().items():
        try:
            reports[slug] = set(projects.manifest(path).get("tables") or [])
        except projects.ProjectError:
            continue
    head = "".join(f'<th title="{escape(t)}">{escape(t.split(".", 1)[-1])}</th>' for t in tables)
    rows = []
    for index, role in enumerate(sorted(roles) + [""]):
        granted = {t.casefold() for t in roles.get(role, [])}
        name = (f'<input type="hidden" name="role{index}" value="{escape(role)}"><b>{escape(role)}</b>'
                f'<br><label class="meta"><input type="checkbox" name="delete{index}" value="1"> quitar</label>') if role else \
            f'<input type="text" name="role{index}" placeholder="Nuevo permiso, p. ej. Ventas" aria-label="Nombre del nuevo permiso">'
        cells = f'<td><input type="checkbox" name="tables{index}" value="*"{" checked" if access.ALL in granted else ""}></td>'
        cells += "".join(f'<td><input type="checkbox" name="tables{index}" value="{escape(t)}"'
                         f'{" checked" if t in granted else ""} aria-label="{escape(role)} {escape(t)}"></td>' for t in tables)
        seen = [slug for slug, ts in reports.items() if role and access.covers(granted, ts)]
        rows.append(f"<tr><td>{name}</td>{cells}<td class='meta'>{escape(', '.join(seen)) or '—'}</td></tr>")
    legacy = access.permissions_file() == access.legacy_permissions_file()
    body = f"""{ui.head("Permisos de lectura de tablas", "Crea permisos como Ventas o Dirección y marca qué tablas Gold puede leer cada uno.", "lock", "permisos")}
{"" if tables else ui.empty("table", "Todavía no hay tablas que repartir", "Primero conecta SQL Server y lee las tablas Gold.",
                            '<a class="button primary" href="/admin">Ir a Primeros pasos</a>')}
{ui.fold("Cómo funcionan", f"""<ul><li>Cada fila es un permiso y las tablas que deja leer. Se da a cada persona en
<a href="/admin/usuarios">Usuarios</a>; con varios permisos, suma sus tablas.</li>
<li>Se aplica a todo: ver informes, crear informes y consultar datos.</li>
<li>Los cambios se aplican al momento, sin reiniciar; el fichero anterior se guarda.</li>
<li>Lo que cada persona puede hacer en Sofibot ({", ".join(identity.FUNCTION_NAMES.values())}) no se decide aquí, sino en
Usuarios: esos permisos no dan acceso a ninguna tabla.</li></ul>""")}
{ui.notice("Estos permisos están todavía en reports/permisos.json (instalación anterior). Al guardar pasan a "
           "acceso/permisos.json, que es el que se usará desde entonces.") if legacy else ""}
<form method="post" action="/admin/permisos"><input type="hidden" name="csrf" value="{escape(csrf_token(request))}">
<div class="scroll"><table><tr><th>Permiso</th><th>Todas (*)</th>{head}<th>Informes que ve</th></tr>{"".join(rows)}</table></div>
<input type="hidden" name="count" value="{len(roles) + 1}">
{ui.outcome(mensaje, wrong=wrong, typed=typed)}<div class="actions"><button class="primary">Guardar permisos</button>
<a class="button" href="/admin">Volver</a></div></form>"""
    return admin_page(request, "Lectura de tablas", body, "permisos", status)


@router.post("/permisos")
async def save_permissions(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    schema = contract() or {}
    known = {t.casefold() for t in schema.get("tables", {})} | {access.ALL}
    roles, problems, wrong = {}, [], []
    for index in range(int((fields.get("count") or ["0"])[0] or 0)):
        role = (fields.get(f"role{index}") or [""])[0].strip()
        if not role or (fields.get(f"delete{index}") or [""])[0] == "1":
            continue
        if not ROLE_NAME.fullmatch(role):
            problems.append(f"Nombre no válido: {role} (letras sin acentos, números, '.', '_' o '-', sin espacios)")
            wrong.append(f"role{index}")
            continue
        if role in FUNCTION_ROLES:
            problems.append(f"{role} es un permiso de funcionalidad: no lleva tablas")
            wrong.append(f"role{index}")
            continue
        chosen = sorted(set(fields.get(f"tables{index}", [])))
        if unknown := [t for t in chosen if schema and t not in known]:
            problems.append(f"{role}: tablas desconocidas {', '.join(unknown)}")
            wrong += [f"tables{index}={t}" for t in unknown]
            continue
        roles[role] = [access.ALL] if access.ALL in chosen else chosen
    if problems:
        return permissions_form(request, "No se ha guardado. " + "; ".join(problems), wrong, fields, 400)
    try:
        access.save_permissions(roles)
    except (OSError, access.PermissionsError) as exc:
        return permissions_form(request, f"No se ha guardado: {exc}", typed=fields, status=500)
    record(who.email, "permisos", json.dumps(roles, ensure_ascii=False))
    return RedirectResponse(f"/admin/permisos?mensaje={quote('Permisos guardados.')}", 303)


# --- Users --------------------------------------------------------------------------------

def current_users() -> tuple[dict[str, tuple[str, ...]], str]:
    """Users and roles, plus a problem to show if the file is broken (then the page starts empty)."""
    if not access.users_file().is_file():
        return {}, ""
    try:
        return access.read_users(), ""
    except access.PermissionsError as exc:
        return {}, f"El fichero de usuarios no es válido y nadie tiene permisos hasta corregirlo: {exc}"


@router.get("/usuarios", response_class=HTMLResponse)
def users_page(request: Request, mensaje: str = ""):
    return users_form(request, mensaje)


def users_form(request: Request, mensaje: str = "", wrong=(), typed=None, status: int = 200):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    users, problem = current_users()
    permissions = access.load()
    data_roles = sorted(set(permissions) | {r for rs in users.values() for r in rs if r not in FUNCTION_ROLES})
    columns = list(FUNCTION_ROLES) + data_roles

    def readable(role: str) -> str:
        tables = permissions.get(role, set())
        if access.ALL in tables:
            return "todas las tablas"
        names = sorted(t.split(".", 1)[-1] for t in tables)
        return ", ".join(names[:3]) + (f" y {len(names) - 3} más" if len(names) > 3 else "") or "sin tablas"

    names = "".join(f'<th{" class=first" if i == 0 else ""}><b>{escape(identity.FUNCTION_NAMES[r])}</b><span class="meta">{escape(d)}</span></th>'
                    for i, (r, d) in enumerate(FUNCTION_ROLES.items()))
    names += "".join(f'<th{" class=first" if i == 0 else ""}><b>{escape(r)}</b><span class="meta">{escape(readable(r))}</span></th>'
                     for i, r in enumerate(data_roles)) or (
        '<th class="first"><a href="/admin/permisos">Crear el primero</a></th>')
    head = (f'<tr><th rowspan="2">Usuario</th><th colspan="{len(FUNCTION_ROLES)}" class="first group">Permisos de funcionalidad</th>'
            f'<th colspan="{len(data_roles) or 1}" class="first group">Permisos de lectura de tablas</th>'
            f'<th rowspan="2" class="first">Tablas que ve</th></tr><tr>{names}</tr>')
    starts = (columns[0], data_roles[0] if data_roles else "")
    rows = []
    for index, email in enumerate(sorted(users) + [""]):
        mine = set(users.get(email, ()))
        if email:
            name = (f'<input type="hidden" name="email{index}" value="{escape(email)}"><b>{escape(email)}</b>'
                    f'<br><label class="meta"><input type="checkbox" name="delete{index}" value="1"> quitar</label>')
        else:
            name = f'<input type="email" name="email{index}" placeholder="correo de Microsoft de la persona">'
        cells = "".join(f'<td{" class=first" if r in starts else ""}><input type="checkbox" name="roles{index}" value="{escape(r)}"'
                        f'{" checked" if r in mine else ""} aria-label="{escape(email)} {escape(identity.FUNCTION_NAMES.get(r, r))}"></td>'
                        for r in columns) + ("" if data_roles else '<td class="first meta">—</td>')
        tables = access.granted(mine, permissions)
        summary = "todas" if access.ALL in tables else ", ".join(sorted(t.split(".", 1)[-1] for t in tables))
        if unknown := sorted(r for r in mine if r not in FUNCTION_ROLES and r not in permissions):
            summary += f" (sin tablas en Lectura de tablas: {', '.join(unknown)})"
        if not tables and mine & {ROLE_AUTHOR, ROLE_REVIEWER, ROLE_QUERY}:
            summary = "Ninguna: le falta un permiso de lectura"
        rows.append(f"<tr><td>{name}</td>{cells}<td class='first meta{" lacks" if summary.startswith("Ninguna") else ""}'>{escape(summary) or '—'}</td></tr>")
    legend = f"""<div>{ui.icon("gear")}<p><b>Permisos de funcionalidad</b><span class="meta">Qué puede hacer en Sofibot. Son
siempre estos cuatro y no dan acceso a ninguna tabla.</span></p></div>
<div>{ui.icon("table")}<p><b>Permisos de lectura de tablas</b><span class="meta">Qué tablas de la base de datos ve. Los creas tú en
<a href="/admin/permisos">Lectura de tablas</a>.</span></p></div>"""
    accounts = access.load_local_accounts()
    local_rows = "".join(f"<tr><td><b>{escape(name)}</b> <span class='tag'>cuenta local{' · TOTP' if a['tipo'] == access.TOTP else ''}</span>"
                         f"{FULL_TAG if identity.full_access(a['roles']) else ''}</td>"
                         "".join(f"<td>{escape(text)}</td>" for text in role_names(a["roles"])) + "</tr>"
                         for name, a in sorted(accounts.items()))
    local_html = (f"""<h2>Cuentas locales</h2><p class="meta">Entran sin Microsoft. Se gestionan en
<a href="/admin/cuentas">Cuentas locales</a>.</p>
<table><tr><th>Usuario</th><th>Qué puede hacer</th><th>Qué tablas ve</th></tr>{local_rows}</table>
<p class="meta"><span class="tag total">acceso total</span> puede hacerlo todo y ve todas las tablas Gold, sean cuales sean,
sin depender de Lectura de tablas (docs/09-inicio-sesion-entra.md, cuentas de acceso total).</p>""" if accounts else "")
    entra_off = "" if auth.entra_ready() else (
        '<p class="notice bad-notice" role="alert"><b>Microsoft Entra ID todavía no está configurado:</b> las personas '
        'de esta lista aún no pueden entrar con su cuenta de Microsoft (la página de inicio de sesión no muestra el '
        'botón). <a href="/admin/entra">Configurar Entra ID</a></p>')
    body = f"""{ui.head("Usuarios", "Añade a cada persona por su <b>correo de Microsoft</b> y marca qué puede hacer y qué tablas ve.", "users", "usuarios")}
{ui.notice(problem) if problem else ""}{entra_off}
<div class="roles">{legend}</div>
{ui.fold("Cómo funciona el acceso", """<ul><li>Microsoft Entra ID solo dice quién es cada persona. Lo que puede hacer se decide aquí.</li>
<li>Para crear, revisar o consultar hacen falta los dos: el permiso de funcionalidad y al menos uno de lectura.</li>
<li>Para solo ver informes basta con uno de lectura.</li>
<li>Quien no está en la lista puede iniciar sesión, pero no ve nada.</li>
<li>Los cambios se aplican al momento, sin volver a iniciar sesión; el fichero anterior se guarda.</li></ul>""")}
<form method="post" action="/admin/usuarios"><input type="hidden" name="csrf" value="{escape(csrf_token(request))}">
<div class="scroll"><table class="grants">{head}{"".join(rows)}</table></div>
<input type="hidden" name="count" value="{len(users) + 1}">
{ui.outcome(mensaje, wrong=wrong, typed=typed)}<div class="actions"><button class="primary">Guardar usuarios</button>
<a class="button" href="/admin">Volver</a></div></form>{local_html}"""
    return admin_page(request, "Usuarios", body, "usuarios", status)


@router.post("/usuarios")
async def save_users(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    users, problems, wrong, rows = {}, [], [], {}
    for index in range(int((fields.get("count") or ["0"])[0] or 0)):
        email = (fields.get(f"email{index}") or [""])[0].strip().casefold()
        rows[email] = index
        if not email or (fields.get(f"delete{index}") or [""])[0] == "1":
            continue
        if not access.EMAIL.fullmatch(email):
            problems.append(f"Correo no válido: {email}")
            wrong.append(f"email{index}")
            continue
        roles = sorted(set(fields.get(f"roles{index}", [])))
        if bad := [r for r in roles if not ROLE_NAME.fullmatch(r)]:
            problems.append(f"{email}: permisos no válidos {', '.join(bad)}")
            wrong += [f"roles{index}={r}" for r in bad]
            continue
        users[email] = roles
    if who.via == "entra" and ROLE_ADMIN not in users.get(who.email.casefold(), []):
        problems.append(f"No puedes quitarte a ti mismo el rol {ROLE_ADMIN}: que lo haga otro administrador")
        mine = rows.get(who.email.casefold())
        wrong.append(f"delete{mine}" if (fields.get(f"delete{mine}") or [""])[0] == "1" else f"roles{mine}={ROLE_ADMIN}")
    if problems:
        return users_form(request, "No se ha guardado. " + "; ".join(problems), wrong, fields, 400)
    try:
        access.save_users(users)
    except (OSError, access.PermissionsError) as exc:
        return users_form(request, f"No se ha guardado: {exc}", typed=fields, status=500)
    record(who.email, "usuarios", json.dumps(users, ensure_ascii=False))
    return RedirectResponse(f"/admin/usuarios?mensaje={quote('Usuarios guardados.')}", 303)


# --- Local accounts with TOTP, from the portal (unless SOFIBOT_LOCAL_ACCOUNTS_WEB=0) -----
# The administrator gives a temporary password; at the first sign-in its owner chooses their own
# password and scans their QR code (auth.py, /auth/activar): the administrator never sees it.

def accounts_web(env=os.environ) -> bool:
    """Administrators may create TOTP accounts from the portal: on by default, SOFIBOT_LOCAL_ACCOUNTS_WEB=0
    turns it off (and so does any value that is not a yes)."""
    return env.get("SOFIBOT_LOCAL_ACCOUNTS_WEB", "").strip().lower() in ("", "1", "true", "yes", "si", "sí")


def all_local_accounts() -> tuple[dict[str, dict], list[str]]:
    """Every local account of both files, enabled or not, and the problems reading them."""
    accounts, problems = {}, []
    for kind in access.KINDS:
        try:
            accounts.update(access.read_accounts(kind))
        except access.PermissionsError as exc:
            problems.append(str(exc))
    return accounts, problems


def back_to_accounts(message: str) -> RedirectResponse:
    return RedirectResponse(f"/admin/cuentas?mensaje={quote(message)}", 303)


def local_date(value: datetime) -> str:
    return value.astimezone().strftime("%d/%m/%Y %H:%M")


def account_state(account: dict) -> str:
    if account["tipo"] != access.TOTP:
        return ""
    if not access.pending(account):
        return " <span class='tag'>activada</span>"
    if access.expired(account):
        return " <span class='tag'>contraseña temporal caducada: restablécela</span>"
    return f" <span class='tag'>pendiente de activar hasta {escape(local_date(account['activar_hasta']))}</span>"


@router.get("/cuentas", response_class=HTMLResponse)
def accounts_page(request: Request, mensaje: str = ""):
    return accounts_form(request, mensaje)


def accounts_form(request: Request, mensaje: str = "", wrong=(), typed=None, status: int = 200):
    try:
        who = administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    web = accounts_web()
    creating = web and mensaje.startswith("No se ha creado")  # next to the button that was pressed
    accounts, problems = all_local_accounts()
    try:
        enabled = access.enabled_kinds()
    except access.PermissionsError as exc:
        enabled, problems = (), [*problems, str(exc)]
    token = escape(csrf_token(request))
    rows = []
    for name, a in sorted(accounts.items()):
        functions, tables = role_names(a["roles"])
        tags = (f"<span class='tag'>{'TOTP' if a['tipo'] == access.TOTP else 'solo contraseña'}</span>"
                f"{FULL_TAG if identity.full_access(a['roles']) else ''}{account_state(a)}"
                f"{'' if a['tipo'] in enabled else OFF_TAG}")
        actions = "<span class='meta'>en el servidor</span>"
        if web and a["tipo"] == access.TOTP:
            if who.via == "local" and who.email == name:
                actions = "<span class='meta'>tu cuenta</span>"
            else:
                hidden = f'<input type="hidden" name="csrf" value="{token}"><input type="hidden" name="usuario" value="{escape(name)}">'
                actions = (f'<form method="post" action="/admin/cuentas/restablecer" class="inline">{hidden}'
                           f'<button title="Nueva contraseña temporal: la persona vuelve a elegir contraseña y a escanear el QR">'
                           f'Restablecer</button></form> <form method="post" action="/admin/cuentas/borrar" class="inline">{hidden}'
                           f'<label class="meta"><input type="checkbox" name="confirmo" value="1" required> confirmo</label> '
                           f'<button>Borrar</button></form>')
        rows.append(f"<tr><td><b>{escape(name)}</b> {tags}<br><span class='meta'>{escape(a['nombre'])}</span></td>"
                    f"<td>{escape(functions)}</td><td>{escape(tables)}</td><td>{actions}</td></tr>")
    table = (f"<table><tr><th>Usuario</th><th>Qué puede hacer</th><th>Qué tablas ve</th><th>Acciones</th></tr>{''.join(rows)}</table>"
             if rows else ui.empty("user", "No hay cuentas locales", "Las personas entran con Microsoft Entra ID."))
    if web:
        data_roles = sorted(access.load())
        functions, reading = ("".join(
            f'<label class="check"><input type="checkbox" name="roles" value="{escape(r)}"> {escape(identity.FUNCTION_NAMES.get(r, r))}</label>'
            for r in group) for group in (FUNCTION_ROLES, data_roles))
        reading = reading or '<span class="meta">Todavía no hay ninguno: <a href="/admin/permisos">crear el primero</a>.</span>'
        how = ui.flow(("key", "Contraseña temporal", "La verás una sola vez: dásela a la persona por un canal aparte."),
                      ("mobile", "La persona la activa", "Elige su contraseña y escanea su código QR con el móvil."),
                      ("check", "Listo", f"Entra con su contraseña y el código. Si no la activa en {access.activation_days()} días, caduca."))
        create = f"""<h2>Nueva cuenta con TOTP</h2>{how}
<form method="post" action="/admin/cuentas/nueva" class="stack panel"><input type="hidden" name="csrf" value="{token}">
<label>Usuario <span class="meta">(minúsculas, números, punto, guion; sin @)</span>
<input name="usuario" required pattern="[a-z0-9][a-z0-9._\\-]{{1,63}}" maxlength="64"></label>
<label>Nombre visible <input name="nombre" maxlength="80"></label>
<fieldset><legend>Acceso</legend>
<label><input type="radio" name="acceso" value="roles" checked> <b>Solo estos permisos</b> (marca al menos uno):</label>
<div class="grant"><b>Permisos de funcionalidad</b> <span class="meta">qué puede hacer en Sofibot</span><div class="checks">{functions}</div></div>
<div class="grant"><b>Permisos de lectura de tablas</b> <span class="meta">qué tablas ve; sin ninguno, no ve informes ni datos</span><div class="checks">{reading}</div></div>
<label><input type="radio" name="acceso" value="total"> <b>Acceso total</b>: puede hacerlo todo y ve todas las
tablas Gold, sean cuales sean</label>
</fieldset>
{ui.outcome(mensaje, wrong=wrong, typed=typed) if creating else ""}<div class="actions"><button class="primary">Crear cuenta</button></div></form>
<script>(function () {{  // say it here, before sending: the server refuses it too
  var form = document.querySelector('form[action="/admin/cuentas/nueva"]'), roles = [].slice.call(form.querySelectorAll('[name="roles"]'));
  function check() {{
    var missing = form.elements.acceso.value === "roles" && !roles.some(function (r) {{ return r.checked; }});
    roles[0].setCustomValidity(missing ? "Marca al menos un permiso, o elige acceso total." : "");
  }}
  form.addEventListener("change", check); check();
}})();</script>"""
        if access.TOTP not in enabled:
            create = ui.notice("Las cuentas con TOTP están desactivadas en SOFIBOT_LOCAL_ACCOUNTS: las que crees no "
                               "podrán entrar hasta que se activen.") + create
    else:
        create = """<p class="meta">Crear cuentas desde el portal está desactivado. Se gestionan en el servidor con
<code>sofibot local-account</code>; para crear cuentas con TOTP desde aquí, quita <code>SOFIBOT_LOCAL_ACCOUNTS_WEB</code>
de <code>.env</code> (docs/09-inicio-sesion-entra.md).</p>"""
    body = f"""{ui.head("Cuentas locales", "Entran con usuario y contraseña, sin Microsoft. Sirven de acceso de emergencia.", "user", "cuentas")}
{"".join(ui.notice(p) for p in problems)}
{table}{"" if creating else ui.outcome(mensaje)}
{ui.fold("Tipos de cuenta y acceso total", f"""<ul><li><b>TOTP</b>: piden además el código de una aplicación del móvil.</li>
<li><b>Solo contraseña</b>: se gestionan únicamente en el servidor (<code>sofibot local-account</code>).</li>
<li><span class="tag total">acceso total</span> puede hacerlo todo y ve todas las tablas Gold, sean cuales sean, sin depender de
Lectura de tablas.</li>
<li>Tipos que pueden entrar ahora (SOFIBOT_LOCAL_ACCOUNTS): {escape(", ".join(enabled) or "ninguno")}.</li></ul>""")}
{create}
<div class="actions"><a class="button" href="/admin">Volver</a></div>"""
    return admin_page(request, "Cuentas locales", body, "cuentas", status)


def web_administrator(request: Request) -> identity.Identity:
    who = administrator(request)
    if not accounts_web():
        raise HTTPException(404, "Crear cuentas desde el portal está desactivado (SOFIBOT_LOCAL_ACCOUNTS_WEB).")
    return who


def temporary_password_page(request: Request, title: str, name: str, password: str, until: datetime) -> HTMLResponse:
    """The temporary password, shown once: the response is not kept by the browser."""
    body = f"""<h1>{escape(title)}: {escape(name)}</h1>
<p>Contraseña temporal. Se muestra <b>solo ahora</b>: cópiala y dásela a la persona por un canal distinto del
nombre de usuario (por ejemplo, el usuario por correo y la contraseña por teléfono o en el gestor de contraseñas).</p>
<p><code class="once">{escape(password)}</code></p>
<p>Vale hasta el <b>{escape(local_date(until))}</b>. La primera vez que entre con ella, Sofibot le pedirá elegir su
propia contraseña y escanear su código QR con una aplicación de autenticación del móvil. Ni tú ni nadie más verá
ese QR.</p>
<div class="actions"><a class="button primary" href="/admin/cuentas">Hecho</a></div>"""
    response = admin_page(request, "Cuentas locales", body, "cuentas")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/cuentas/nueva")
async def new_account(request: Request):
    try:
        who = web_administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    field = lambda name: (fields.get(name) or [""])[0].strip()  # noqa: E731
    name = field("usuario").casefold()
    failed = lambda message, *wrong: accounts_form(request, f"No se ha creado: {message}", wrong, fields, 400)  # noqa: E731
    if not access.USERNAME.fullmatch(name):
        return failed("el usuario lleva minúsculas, números, '.', '_' o '-', sin '@'.", "usuario")
    accounts, problems = all_local_accounts()
    if problems:
        return failed("; ".join(problems))
    if name in accounts:
        return failed(f"ya existe la cuenta {name}.", "usuario")
    if field("acceso") == "total":
        roles = [*FUNCTION_ROLES, access.ALL]
    else:
        roles = sorted(set(fields.get("roles", [])))
        if not roles or any(not ROLE_NAME.fullmatch(r) for r in roles):
            return failed("elige acceso total o al menos un permiso válido.", "roles")
    password = secrets.token_urlsafe(18)
    until = access.activation_deadline()
    totp_accounts = {n: dict(a) for n, a in access.read_totp_accounts().items()}
    totp_accounts[name] = {"nombre": field("nombre")[:80] or name, "version": 1, "roles": roles, "totp": None,
                           "activar_hasta": until,
                           "hash": await run_in_threadpool(identity.hash_password, password)}
    try:
        access.save_totp_accounts(totp_accounts)
    except (OSError, access.PermissionsError) as exc:
        return failed(str(exc))
    record(who.email, "cuenta local TOTP nueva", f"{name}: {', '.join(roles)}; pendiente de activar")
    return temporary_password_page(request, "Cuenta creada", name, password, until)


@router.post("/cuentas/restablecer")
async def reset_account(request: Request):
    try:
        who = web_administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    name = (fields.get("usuario") or [""])[0].strip().casefold()
    if who.via == "local" and who.email == name:
        return back_to_accounts("No puedes restablecer la cuenta con la que has entrado.")
    try:
        accounts = {n: dict(a) for n, a in access.read_totp_accounts().items()}
    except access.PermissionsError as exc:
        return back_to_accounts(f"No se ha restablecido: {exc}")
    if name not in accounts:
        return back_to_accounts(f"{name} no es una cuenta con TOTP (las demás, en el servidor).")
    password, until = secrets.token_urlsafe(18), access.activation_deadline()
    accounts[name].update(hash=await run_in_threadpool(identity.hash_password, password), totp=None,
                          activar_hasta=until, version=accounts[name]["version"] + 1)
    try:
        access.save_totp_accounts(accounts)
    except (OSError, access.PermissionsError) as exc:
        return back_to_accounts(f"No se ha restablecido: {exc}")
    record(who.email, "cuenta local TOTP restablecida", name)
    return temporary_password_page(request, "Cuenta restablecida", name, password, until)


@router.post("/cuentas/borrar")
async def delete_account(request: Request):
    try:
        who = web_administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    name = (fields.get("usuario") or [""])[0].strip().casefold()
    if (fields.get("confirmo") or [""])[0] != "1":
        return back_to_accounts("No se ha borrado: marca «confirmo».")
    if who.via == "local" and who.email == name:
        return back_to_accounts("No puedes borrar la cuenta con la que has entrado.")
    try:
        accounts = {n: dict(a) for n, a in access.read_totp_accounts().items()}
        if name not in accounts:
            return back_to_accounts(f"{name} no es una cuenta con TOTP (las demás, en el servidor).")
        del accounts[name]
        access.save_totp_accounts(accounts)
    except (OSError, access.PermissionsError) as exc:
        return back_to_accounts(f"No se ha borrado: {exc}")
    record(who.email, "cuenta local TOTP borrada", name)
    return back_to_accounts(f"Cuenta {name} borrada: sus sesiones y tokens ya no valen.")


# --- Documentation ------------------------------------------------------------------------

DOC_NAME = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]*\.md")


def doc_files() -> list:
    if not config.DOCS_DIR.is_dir():
        return []
    return sorted(path for path in config.DOCS_DIR.iterdir() if path.is_file() and DOC_NAME.fullmatch(path.name))


def doc_title(path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def style_form(request: Request, text: str | None = None, message: str = "", status: int = 200,
               brand_message: str = "") -> HTMLResponse:
    """The company's report style: a Markdown guide that the AI follows in every report (drafts.report_guide)."""
    saved, custom = drafts.style_guide()
    text = saved if text is None else text
    token = escape(csrf_token(request))
    origin = ("Guía de tu empresa." if custom else
              "Todavía es la plantilla de Datasofi: cámbiala y guárdala para que sea la de tu empresa.")
    preview = render_markdown(escape(saved, quote=False))
    back = ('<button name="accion" value="plantilla" onclick="return confirm(&quot;¿Seguro? Se pierde la guía de tu '
            'empresa.&quot;)">Volver a la plantilla de Datasofi</button>')
    body = f"""{ui.head("Estilo de los informes", "El logo, los colores y una guía para que todos los informes de la empresa tengan el mismo aspecto.", "report")}
{brand_card(request, token, brand_message)}
<h2 id="guia-estilo">Guía de estilo</h2>
<div class="split"><section>
<p>La IA la lee cada vez que escribe un informe y la sigue: textos, colores, orden de la página, números y Excel.
Se escribe en <b>Markdown</b>: <code>#</code> para los títulos, <code>-</code> para las listas y <code>**negrita**</code>.</p>
<p class="meta">{escape(origin)} Los informes ya publicados no cambian: la guía se aplica a los que se escriban o
modifiquen a partir de ahora.</p>
<form method="post" action="/admin/estilo" class="style-form"><input type="hidden" name="csrf" value="{token}">
<label for="guia" class="sr">Guía de estilo en Markdown</label>
<textarea id="guia" name="guia" rows="28" spellcheck="true" maxlength="{drafts.STYLE_MAX_CHARS}">{escape(text)}</textarea>
{ui.outcome(message)}
<div class="actions"><button class="primary" name="accion" value="guardar">Guardar</button>
{back if custom else ""}</div></form>
</section><section>
<h2>Así la lee la IA</h2>
<div class="doc style-preview">{preview}</div>
{ui.fold("Qué se puede pedir y qué no", """<ul><li><b>Sí:</b> textos y nombres, colores de las gráficas, qué indicadores,
gráficas y tablas lleva la página y en qué orden, formato de los números, hojas del Excel.</li>
<li><b>Logo, colores y letra:</b> se eligen arriba y Sofibot los pone solo; no hace falta escribirlos en la guía.</li>
<li><b>No:</b> el diseño de la cabecera: lo pone Sofibot. Si la guía lo pide, la IA avisa.</li>
<li>Las reglas sobre los datos (meses completos, ratios con totales, sin datos inventados) se aplican siempre.</li>
<li>Cada persona puede añadir sus propias notas en <b>Tu perfil → Mis notas para los informes</b>, por ejemplo
«los nombres de producto son largos: no los cortes». Se suman a esta guía y no la cambian.</li></ul>""",
            name="info")}
</section></div>"""
    return admin_page(request, "Estilo de los informes", body, "estilo", status)


BRAND_SCRIPT = """<script>(()=>{
const form=document.getElementById('marca');if(!form)return;
const file=form.querySelector('#fichero-logo'),hidden=form.querySelector('input[name=logo]'),sample=document.getElementById('muestra');
const fontFile=form.querySelector('#fichero-letra'),fontHidden=form.querySelector('input[name=fichero_letra]'),font=form.querySelector('select[name=letra]');
const paint=()=>{form.querySelectorAll('input[type=color]').forEach((input,i)=>sample.style.setProperty('--c'+(i+1),input.value));};
const type=()=>{const option=font.selectedOptions[0];sample.style.fontFamily=option.dataset.stack;
  form.querySelector('.own-font').hidden=font.value!=='propia';};
form.querySelectorAll('input[type=color]').forEach(input=>input.addEventListener('input',paint));
font.addEventListener('change',type);type();
file.addEventListener('change',()=>{const chosen=file.files[0];if(!chosen)return;const reader=new FileReader();
  reader.onload=()=>{hidden.value=reader.result;sample.querySelectorAll('img.logo').forEach(img=>{img.src=reader.result;img.hidden=false;});};
  reader.readAsDataURL(chosen);});
fontFile.addEventListener('change',()=>{const chosen=fontFile.files[0];if(!chosen)return;const reader=new FileReader();
  reader.onload=()=>{fontHidden.value=reader.result;new FontFace('SofibotEmpresa','url('+reader.result+')').load()
    .then(face=>{document.fonts.add(face);type();}).catch(()=>{});};
  reader.readAsDataURL(chosen);});
})();</script>"""


def brand_card(request: Request, token: str, message: str = "") -> str:
    """Logo, name and colours of the company's reports (marca.py), with a small sample that follows the choices."""
    brand = marca.load()
    logo = ""
    if brand["logo"] is not None:
        kind = "png" if brand["logo"].suffix == ".png" else "jpeg"
        logo = f"data:image/{kind};base64,{base64.b64encode(brand['logo'].read_bytes()).decode()}"
    names = ("Principal (barra, cabecera y tablas)", "Segundo", "Tercero", "Cuarto")
    colours = "".join(f'<label class="colour"><input type="color" name="color{i + 1}" value="{escape(c.lower())}"> {escape(n)}</label>'
                      for i, (c, n) in enumerate(zip(brand["colores"], names)))
    places = "".join(f'<label><input type="radio" name="lugar" value="{key}"{" checked" if key == brand["lugar"] else ""}> {escape(text)}</label>'
                     for key, text in marca.PLACES.items())
    style = ";".join(f"--c{i + 1}:{c}" for i, c in enumerate(brand["colores"]))
    fonts = "".join(f'<option value="{key}" data-stack="{escape(stack, quote=True)}"{" selected" if key == brand["letra"] else ""}>'
                    f'{escape(label)}</option>' for key, (label, stack, _) in marca.FONTS.items())
    own = brand["fichero_letra"]
    own_face = ""
    if own is not None:  # the saved company font, so that the sample shows it
        kind = {".woff2": "font/woff2", ".woff": "font/woff", ".otf": "font/otf"}.get(own.suffix, "font/ttf")
        own_face = (f"<style>@font-face{{font-family:SofibotEmpresa;src:url(data:{kind};base64,"
                    f"{base64.b64encode(own.read_bytes()).decode()})}}</style>")
    image = f'<img class="logo" src="{logo}" alt=""{"" if logo else " hidden"}>'
    sample = f"""<div class="brand-sample" id="muestra" style="{style}" aria-label="Muestra">
<div class="sample-bar"><span class="sample-logo">{image}</span><span>Sofibot <b>Reports</b></span></div>
<div class="sample-head"><b>Ventas por tienda</b><span>01/2026 – 12/2026</span></div>
<div class="sample-bars"><i style="height:80%;background:var(--c1)"></i><i style="height:55%;background:var(--c2)"></i>
<i style="height:65%;background:var(--c3)"></i><i style="height:40%;background:var(--c4)"></i></div></div>"""
    reset = ('<button name="accion" value="restaurar" onclick="return confirm(&quot;¿Volver al logo y los colores de '
             'Datasofi?&quot;)">Volver a la marca de Datasofi</button>' if marca.custom() else "")
    return f"""<section class="panel" id="marca-empresa"><h2>Logo, colores y letra</h2>
<p>Sofibot los pone solo (también el tipo de letra) en todos los informes, en la página y en el Excel: no hace falta pedírselo a la IA.
Los informes ya publicados cambian la próxima vez que se generen.</p>
<form method="post" action="/admin/marca" id="marca" class="brand-form"><input type="hidden" name="csrf" value="{token}">
<input type="hidden" name="logo" value=""><input type="hidden" name="fichero_letra" value="">
<div class="split"><div>
<label>Nombre de la empresa<input type="text" name="nombre" maxlength="80" value="{escape(brand['nombre'])}" placeholder="Por ejemplo, Equivalenza"></label>
<label>Logo (PNG o JPG, hasta {marca.LOGO_MAX_BYTES // 1000} KB; mejor con fondo transparente)<input type="file" id="fichero-logo" accept="image/png,image/jpeg"></label>
{'<label><input type="checkbox" name="quitar_logo" value="1"> Quitar el logo</label>' if logo else ""}
<fieldset><legend>Dónde va el logo</legend>{places}</fieldset>
<label>Tipo de letra<select name="letra">{fonts}</select></label>
<div class="own-font"><label>Fichero de la letra de la empresa (.woff2, .woff, .ttf u .otf, hasta {marca.FONT_MAX_BYTES // 1000} KB)
<input type="file" id="fichero-letra" accept=".woff2,.woff,.ttf,.otf"></label>
<p class="meta">{"Ya hay una guardada. " if own else ""}Va dentro de cada informe para que se vea igual en cualquier ordenador:
usad una letra cuya licencia lo permita. En el Excel se usa Arial.</p></div>
<fieldset><legend>Colores, en el orden en que se usan en las gráficas</legend>{colours}</fieldset>
</div><div>{sample}</div></div>
{ui.outcome(message) if message else ""}
<div class="actions"><button class="primary" name="accion" value="guardar">Guardar logo, colores y letra</button>{reset}</div></form>
</section>{own_face}{BRAND_SCRIPT}"""


def decoded(data_url: str, wrong: str) -> bytes:
    """The bytes of a file the page read as a data: URL (no multipart forms in the portal)."""
    header, _, encoded = data_url.partition(",")
    if not header.startswith("data:") or ";base64" not in header:
        raise marca.BrandError(wrong)
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise marca.BrandError(wrong) from exc


@router.post("/marca")
async def save_brand(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    value = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    try:
        if value("accion") == "restaurar":
            await run_in_threadpool(marca.reset)
            message, detail = "Has vuelto al logo y los colores de Datasofi.", "marca de Datasofi"
        else:
            uploaded = value("fichero_letra")
            if uploaded:
                await run_in_threadpool(marca.save_font, decoded(uploaded, "La letra tiene que ser un fichero .woff2, .woff, .ttf u .otf"))
            elif value("letra") == "propia" and marca.font_file() is None:
                raise marca.BrandError("Para usar la letra de la empresa, sube su fichero")
            await run_in_threadpool(marca.save, value("nombre"), value("lugar"), [value(f"color{i}") for i in range(1, 5)],
                                    value("letra") or "roboto")
            picture = value("logo")
            if picture:
                if not picture.startswith("data:image/"):
                    raise marca.BrandError("El logo tiene que ser una imagen PNG o JPG")
                await run_in_threadpool(marca.save_logo, decoded(picture, "El logo tiene que ser una imagen PNG o JPG"))
            elif value("quitar_logo"):
                await run_in_threadpool(marca.remove_logo)
            message, detail = "Guardado. Los informes lo tendrán la próxima vez que se generen.", "logo, colores y letra"
    except marca.BrandError as exc:
        return RedirectResponse(f"/admin/estilo?marca={quote('No se ha guardado. ' + str(exc))}#marca-empresa", 303)
    except OSError as exc:
        log.warning("Cannot save the brand: %s", exc)
        return RedirectResponse(f"/admin/estilo?marca={quote('No se ha guardado: no se puede escribir en la carpeta reports/ del servidor.')}#marca-empresa", 303)
    record(who.email, "Logo, colores y letra de los informes", detail)
    return RedirectResponse(f"/admin/estilo?marca={quote(message)}#marca-empresa", 303)


@router.get("/estilo", response_class=HTMLResponse)
def style_page(request: Request, mensaje: str = "", marca: str = ""):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    return style_form(request, message=mensaje, brand_message=marca)


@router.post("/estilo")
async def save_style_page(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    action = (fields.get("accion") or ["guardar"])[0]
    text = "" if action == "plantilla" else (fields.get("guia") or [""])[0]
    try:
        await run_in_threadpool(drafts.save_style, text)
    except drafts.DraftError as exc:
        return style_form(request, text, f"No se ha guardado. {exc}", 400)
    except OSError as exc:
        log.warning("Cannot save the report style: %s", exc)
        return style_form(request, text, "No se ha guardado: no se puede escribir en la carpeta reports/ del servidor.", 500)
    record(who.email, "Estilo de los informes", "plantilla de Datasofi" if not text.strip() else f"{len(text)} caracteres")
    message = ("Has vuelto a la plantilla de Datasofi." if not text.strip() else
               "Guardado. La IA la seguirá en los próximos informes.")
    return RedirectResponse(f"/admin/estilo?mensaje={quote(message)}#resultado", 303)


def render_markdown(text: str) -> str:
    import markdown
    from markdown.extensions.toc import TocExtension, slugify_unicode

    html = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists",
                                               TocExtension(slugify=slugify_unicode)])
    # Links between documents stay inside the page; links to other repository files become plain text.
    html = re.sub(r'href="(?:\./)?([0-9A-Za-z][0-9A-Za-z._-]*)\.md(#[^"]*)?"', r'href="/admin/docs/\1.md\2"', html)
    return re.sub(r'<a href="(?!https?://|/admin/docs/|#)[^"]*">(.*?)</a>', r"\1", html)


@router.get("/docs", response_class=HTMLResponse)
def docs_index(request: Request):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    items = "".join(f'<li><a href="/admin/docs/{quote(p.name)}">{ui.svg("book", 18)}{escape(doc_title(p).replace("`", ""))}</a></li>' for p in doc_files())
    body = (f"{ui.head('Documentación técnica', f'Sofibot {__version__}. Empieza por la arquitectura.', 'book', 'docs')}<ul class='docs'>{items or '<li>No se encuentra la carpeta docs/.</li>'}</ul>")
    return admin_page(request, "Documentación", body, "docs")


@router.get("/docs/{name}", response_class=HTMLResponse)
def doc_page(name: str, request: Request):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    path = config.DOCS_DIR / name
    if not DOC_NAME.fullmatch(name) or not path.is_file():
        return refused(request, HTTPException(404, "Documento no encontrado."))
    body = (f'<p class="meta"><a href="/admin/docs">Documentación</a></p>'
            f'<div class="doc">{render_markdown(path.read_text(encoding="utf-8"))}</div>')
    return admin_page(request, doc_title(path), body, "docs")
