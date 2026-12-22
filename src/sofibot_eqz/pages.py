"""Portal pages for people: landing, Explore Sofibot, reports, queries and "connect your AI".

- /            landing: sign in (Entra ID or local account); without per-user sign-in, straight to /explore
- /explore     the two functionalities, as the user's roles allow
- /informes    functionality 1: published reports the user may see (theirs marked) and their drafts
- /consultas   functionality 2: a query form. The portal does not query the database: it forwards
               the user's request, with the user's own token, to the query service (consultas/)
- /perfil      the signed-in person's own permissions: what they may do and which tables they see
- /conectar    how to connect Claude or Codex to the two MCP servers, with a download; for a
               local account, also its personal token (the connectors cannot sign in with Microsoft)
"""
from datetime import datetime
from html import escape
import io
import json
import logging
import os
import re
import secrets
import time
from urllib.parse import parse_qs, quote
import zipfile

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from . import access, auth, config, drafts, identity, projects, ui, visual
from .formatting import display_value
from .identity import ROLE_ADMIN, ROLE_AUTHOR, ROLE_QUERY, ROLE_REVIEWER

log = logging.getLogger("sofibot")
router = APIRouter()
MCP_FILES = ["LEEME.md", "requirements.txt", "sofibot_entra.py", "sofibot_informes_mcp.py", "sofibot_consultas_mcp.py",
             "codigo_del_programa.py", "sofibot_instalar.py", "sofibot_portal_mcp.py", "build-exe.ps1"]
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(T.*)?")
STATUS = {"draft": "En edición", "submitted": "Enviado a revisión", "published": "Publicado", "rejected": "Rechazado"}


def query_url() -> str:
    return os.environ.get("SOFIBOT_QUERY_URL", "").strip().rstrip("/")


# --- Landing and Explore ------------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
def landing(request: Request):
    if not auth.per_user() or request.session.get("user"):
        return RedirectResponse("/explore", 302)
    if auth.local_accounts_on():  # the next page offers Microsoft and/or a local account
        hint = "Con tu usuario de Sofibot." if auth.mode() == "local" else \
            "Con tu cuenta de Microsoft de la empresa o con una cuenta local de Sofibot."
        return HTMLResponse(LANDING.replace("Iniciar sesión con Microsoft", "Iniciar sesión")
                            .replace("Usa tu cuenta de la empresa.", hint))
    return HTMLResponse(LANDING)


@router.get("/explore", response_class=HTMLResponse)
def explore(request: Request):
    who = ui.user(request)
    if who is not None and ROLE_ADMIN in who.roles and ui.configuring():
        return RedirectResponse("/admin", 302)  # nothing to explore yet: the first steps
    entra = who is not None
    reports = visible_reports(request)
    roles = set(who.roles) if entra else set()
    author, querier = (not entra) or ROLE_AUTHOR in roles, entra and ROLE_QUERY in roles
    report_actions = [f'<a class="button primary" href="/informes">Ver informes ({len(reports)})</a>']
    if author and drafts.api_mode() != "off":
        report_actions.append('<a class="button" href="/informes#crear">Crear con tu IA</a>')
    if entra and ROLE_REVIEWER in roles:
        drafts.collect()
        pending = sum(1 for d in drafts.list_drafts(who.tables(access.load())) if d["status"] == "submitted")
        report_actions.append(f'<a class="button" href="/revision">Revisar ({pending})</a>')
    if querier and query_url():
        query_card = ('<p>Pregunta a los datos de tus tablas y obtén la respuesta al momento.</p><div class="actions">'
                      '<a class="button primary" href="/consultas">Consultar</a>'
                      '<a class="button" href="/conectar#consultas">Conectar tu IA</a></div>')
    elif not query_url():
        query_card = '<p class="meta">El servicio de consultas no está activado en esta instalación.</p>'
    elif not entra:
        query_card = '<p class="meta">Las consultas necesitan el inicio de sesión con Microsoft Entra ID.</p>'
    else:
        query_card = '<p class="meta">Te falta el permiso «Consultar datos con IA». Pídelo a un administrador de Sofibot.</p>'
    greeting = f"Hola, {escape(who.name.split(' ')[0])}" if entra and who.name else "Explorar Sofibot"
    body = f"""<div class="hello"><h1>{greeting}</h1><p>¿Qué quieres hacer hoy?{' <a href="/perfil">Ver mis permisos</a>' if entra else ""}</p></div>
<div class="features">
<article class="feature">{visual.CHARTS["bars"]}<h2>Informes</h2><p>Ábrelos en la web o en Excel, o crea uno nuevo con tu IA.</p>
<div class="actions">{''.join(report_actions)}</div></article>
<article class="feature{'' if querier and query_url() else ' off'}">{visual.CHARTS["line"]}<h2>Consultas</h2>{query_card}</article>
</div>"""
    return ui.page(request, "Explorar", body, active="explore")


# --- Profile ------------------------------------------------------------------------------

ABILITIES = ((ROLE_AUTHOR, "spark", "Le pides informes a tu IA y los envías a revisión."),
             (ROLE_REVIEWER, "check", "Compruebas los informes de otros y los publicas."),
             (ROLE_QUERY, "search", "Preguntas a los datos de las tablas que puedes leer."),
             (ROLE_ADMIN, "gear", "Gestionas usuarios, permisos y conexiones."))


@router.get("/perfil", response_class=HTMLResponse)
def profile_page(request: Request, mensaje: str = ""):
    """Only the person's own permissions; they are changed in Administración."""
    who = ui.user(request)
    if who is None:
        return RedirectResponse("/explore", 302)
    permissions = access.load()
    abilities = ""
    for role, icon, text in ABILITIES:
        has = role in who.roles
        if has and role == ROLE_QUERY and not query_url():
            text = "El servicio de consultas no está activado en esta instalación."
        abilities += (f'<li{"" if has else " class=off"}>{ui.icon(icon)}<p><b>{escape(identity.FUNCTION_NAMES[role])}</b>'
                      f'<span class="meta">{escape(text)}</span></p>'
                      f'<span class="tag{" good" if has else ""}">{"Sí" if has else "No"}</span></li>')

    def reading(name: str, tables: set[str]) -> str:
        chips = ("Todas las tablas",) if access.ALL in tables else sorted(t.split(".", 1)[-1] for t in tables)
        return (f'<li>{ui.icon("table")}<p><b>{escape(name)}</b><span class="tables">'
                + ("".join(f'<span class="tag">{escape(t)}</span>' for t in chips) or '<span class="meta">Sin tablas todavía.</span>')
                + "</span></p></li>")

    if access.ALL in who.roles:
        readings = reading("Acceso total", {access.ALL})
    else:
        readings = "".join(reading(role, permissions.get(role, set())) for role in sorted(who.roles)
                           if role not in identity.FUNCTION_ROLES)
    tables = access.granted(who.roles, permissions)
    lacking = "" if tables else ui.notice("No puedes leer ninguna tabla, así que no verás informes ni datos. Pide a un "
                                          "administrador de Sofibot un permiso de lectura.")
    empty = '<p class="meta">No tienes ninguno.</p>'
    how = "una cuenta local de Sofibot" if who.via == "local" else "tu cuenta de Microsoft"
    edit = ('<div class="actions"><a class="button" href="/admin/usuarios">Gestionar usuarios</a></div>' if ROLE_ADMIN in who.roles else
            '<p class="meta">¿Necesitas otro permiso? Pídeselo a un administrador de Sofibot.</p>')
    body = f"""{ui.head(who.name or who.email, f"Entras con {how}: <b>{escape(who.email)}</b>.", "user", "cuentas")}
{lacking}<div class="split even">
<section class="panel"><h2>Permisos de funcionalidad</h2><p class="meta">Qué puedes hacer en Sofibot.</p><ul class="perms">{abilities}</ul></section>
<section class="panel"><h2>Permisos de lectura de tablas</h2><p class="meta">Qué tablas de la base de datos puedes ver, en informes y consultas.</p>
{f'<ul class="perms">{readings}</ul>' if readings else empty}</section></div>
{edit}{my_notes(request, who, message=mensaje) if ROLE_AUTHOR in who.roles else ""}"""
    return ui.page(request, "Tu perfil", body, active="perfil")


def my_notes(request: Request, who, text: str | None = None, message: str = "") -> str:
    """Each author's own notes for the AI, added to the company's report style (drafts.report_guide)."""
    from .admin import render_markdown

    style, template = drafts.style_guide()
    text = drafts.personal_notes(who.email) if text is None else text
    company = ui.fold("Ver la guía de estilo de la empresa" + (f" ({template})" if template else " (plantilla de Datasofi)"),
                      f'<div class="doc">{render_markdown(escape(style, quote=False))}</div>', name="book", id="guia-empresa")
    return f"""<section class="panel" id="notas"><h2>Mis notas para los informes</h2>
<p>Tu IA sigue la <b>guía de estilo de la empresa</b> en todos los informes. Aquí puedes añadir tus propias notas, que
se suman a esa guía y solo se aplican a tus informes. No la cambian: si una nota la contradice, manda la guía.</p>
<p class="meta">Por ejemplo: «Los nombres de producto son largos: en las gráficas usa barras horizontales para que se
lean enteros» o «En las tablas de tiendas, pon primero la columna Región».</p>
{company}
<form method="post" action="/perfil/notas" class="style-form"><input type="hidden" name="csrf" value="{escape(csrf_token(request))}">
<label for="mis-notas" class="sr">Mis notas en Markdown</label>
<textarea id="mis-notas" name="notas" rows="8" maxlength="{drafts.NOTES_MAX_CHARS}" placeholder="- Escribe aquí tus notas, una por línea.">{escape(text)}</textarea>
{ui.outcome(message)}
<div class="actions"><button class="primary">Guardar mis notas</button></div></form></section>"""


@router.post("/perfil/notas", response_class=HTMLResponse)
async def save_my_notes(request: Request):
    who = ui.user(request)
    fields = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
    expected = request.session.get("csrf", "")
    if who is None or ROLE_AUTHOR not in who.roles:
        return RedirectResponse("/perfil", 303)
    if not expected or not secrets.compare_digest((fields.get("csrf") or [""])[0], expected):
        return RedirectResponse("/perfil", 303)
    text = (fields.get("notas") or [""])[0]
    try:
        drafts.save_personal_notes(who.email, text)
    except drafts.DraftError as exc:
        body = ui.head("Mis notas para los informes", "No se han guardado.", "user") + my_notes(
            request, who, text, f"No se han guardado. {exc}")
        return ui.page(request, "Tu perfil", body, active="perfil", status=400)
    except OSError as exc:
        log.warning("Cannot save personal notes: %s", exc)
        return RedirectResponse(f"/perfil?mensaje={quote('No se han guardado: no se puede escribir en el servidor.')}#resultado", 303)
    log.info("Personal report notes saved by %s (%d characters)", who.email, len(text.strip()))
    message = "Guardadas. Tu IA las tendrá en cuenta en tus próximos informes." if text.strip() else "Notas borradas."
    return RedirectResponse(f"/perfil?mensaje={quote(message)}#resultado", 303)


# --- Reports (functionality 1) ------------------------------------------------------------

def visible_reports(request: Request, reports: list[dict] | None = None) -> list[dict]:
    user = auth.current_user(request)
    permissions = access.load() if user is not None else None
    reports = projects.built() if reports is None else reports
    return [report for report in reports if access.visible(user, report["tables"], permissions)]


REVIEW_TAGS = {"submitted": "Pendiente de revisión", "rejected": "Rechazado en revisión"}
REVIEW_NEW = {"submitted": "Aparecerá aquí cuando un revisor lo publique.",
              "rejected": "Volverá a revisión cuando se corrija su código."}
REVIEW_CHANGED = {"submitted": "Hay cambios pendientes de revisión: no se actualiza hasta que se publiquen.",
                  "rejected": "Sus últimos cambios se han rechazado: no se actualiza hasta que se corrijan."}


def build_button(request: Request, slug: str, label: str) -> str:
    """Anyone who can see a report can build it again: it runs with the portal's read-only login."""
    return (f'<form method="post" action="/informes/{escape(slug)}/generar" '
            f'data-wait="Generando el informe… puede tardar unos minutos.">'
            f'<input type="hidden" name="csrf" value="{escape(csrf_token(request))}"><button>{escape(label)}</button></form>')


@router.get("/informes", response_class=HTMLResponse)
@router.get("/dashboard", response_class=HTMLResponse)
def reports_page(request: Request):
    who = ui.user(request)
    drafts.collect()
    authors = {d["slug"]: {d.get("created_by"), d.get("submitted_by")} for d in drafts.list_drafts()}
    cards = []
    ok, message = BUILD_RESULTS.get(request.query_params.get("resultado", ""), (False, ""))
    for report in visible_reports(request, projects.pending()):
        if state := drafts.review_state(report["slug"]):
            cards.append(f'<article class="card"><h3>{escape(report["name"])}<span class="tag">{REVIEW_TAGS[state]}</span></h3>'
                         f'<p>{escape(report["description"])}</p><p class="meta">{REVIEW_NEW[state]}</p></article>')
            continue
        cards.append(f'<article class="card"><h3>{escape(report["name"])}<span class="tag">Pendiente de generar</span></h3>'
                     f'<p>{escape(report["description"])}</p><p class="meta">Todavía no se ha generado.</p>'
                     f'<div class="actions">{build_button(request, report["slug"], "Generar ahora")}</div></article>')
    for report in visible_reports(request):
        mine = who is not None and who.email in authors.get(report["slug"], set())
        state = None
        links = [f'<a class="button primary" href="{escape(report["html"])}">Ver informe</a>'] if report["html"] else []
        links += [f'<a class="button" href="{escape(url)}" download>Excel · {escape(url.rsplit("/", 1)[-1])}</a>'
                  for url in report["excel"]]
        if report["slug"] in projects.projects():
            state = drafts.review_state(report["slug"])
            if state is None:
                links.append(build_button(request, report["slug"], "Actualizar ahora"))
        built = datetime.fromtimestamp(report["built_at"]).strftime("%d/%m/%Y %H:%M")
        tag = '<span class="tag mine">Mío</span>' if mine else ""
        cards.append(f'<article class="card"><h3>{escape(report["name"])}{tag}</h3>'
                     f'<p>{escape(report["description"])}</p><p class="meta">Actualizado {built}{f". {REVIEW_CHANGED[state]}" if state else ""}</p>'
                     f'<div class="actions">{"".join(links)}</div></article>')
    if cards:
        listing = f'<div class="cards">{"".join(cards)}</div>'
    elif who is None:
        listing = ui.empty("report", "Todavía no hay informes generados", "Ver <code>docs/04-crear-informes.md</code>.")
    elif who.tables(access.load()) == set():
        listing = ui.empty("lock", "No tienes acceso a ningún informe",
                           "Si lo necesitas, pide acceso a un administrador de Sofibot.")
    else:
        listing = ui.empty("report", "Todavía no hay informes para ti",
                           "Cuando se publique uno sobre tus tablas, aparecerá aquí.")
    notice = (f'<p class="notice {"ok-notice" if ok else "bad-notice"}">{escape(message)}</p>' if message else "")
    body = (f"{ui.head('Informes', 'Se actualizan cada día. Con <b>Actualizar ahora</b>, al momento.', 'report', 'bars lines donut')}"
            f"{notice}{listing}{create_section(who)}")
    return ui.page(request, "Informes", body, active="informes")


# Fixed messages after "Generar/Actualizar ahora" (codes in the address, never free text).
BUILD_RESULTS = {
    "generado": (True, "Informe generado: ya puedes abrirlo."),
    "ocupado": (False, "Se está generando otro informe: vuelve a intentarlo en unos minutos."),
    "fallo": (False, "No se ha podido generar el informe. Un administrador puede ver el motivo en el log de Sofibot."),
    "revision": (False, "Ese informe está pendiente de revisión: se generará cuando un revisor lo publique."),
    "sin-acceso": (False, "No tienes acceso a ese informe."),
}


@router.post("/informes/{slug}/generar")
async def build_report(slug: str, request: Request):
    """Build one report now, for anyone whose permissions cover its tables (the same as seeing it)."""
    fields = parse_qs((await request.body()).decode("utf-8", "replace"))
    expected = request.session.get("csrf", "")
    if not expected or not secrets.compare_digest((fields.get("csrf") or [""])[0], expected):
        return RedirectResponse("/informes", 303)
    project = projects.projects().get(slug)
    try:
        tables = projects.manifest(project).get("tables") or [] if project else None
    except projects.ProjectError:
        tables = None
    if tables is None or not access.visible(auth.current_user(request), tables):
        return RedirectResponse("/informes?resultado=sin-acceso", 303)
    who = ui.user(request)

    def run() -> str:
        if not projects.BUILD_LOCK.acquire(blocking=False):
            return "ocupado"
        try:
            started = time.monotonic()
            projects.build(slug)
            log.info("Built %s (portal, by %s) in %.1f s", slug, who.email if who else "-", time.monotonic() - started)
            return "generado"
        except projects.NeedsReview:
            return "revision"
        except Exception:
            # Details stay in the server log: they can include values computed from real data.
            log.exception("Build failed: %s (portal, by %s)", slug, who.email if who else "-")
            return "fallo"
        finally:
            projects.BUILD_LOCK.release()

    return RedirectResponse(f"/informes?resultado={await run_in_threadpool(run)}", 303)


def create_section(who) -> str:
    if drafts.api_mode() == "off":
        return ""
    if who is not None and ROLE_AUTHOR not in who.roles:
        return ('<h2 id="crear">Crear informes</h2><p class="meta">Para crear informes con tu asistente de IA '
                'necesitas el permiso «Crear informes». Pídelo a un administrador de Sofibot.</p>')
    rows = []
    for draft in drafts.list_drafts():
        if who is not None and who.email not in (draft.get("created_by"), draft.get("submitted_by")):
            continue
        comment = f'<br><span class="meta">Comentario: {escape(draft["comment"])}</span>' if draft.get("comment") else ""
        rows.append(f'<tr><td>{escape(draft["name"] or draft["slug"])}{comment}</td>'
                    f'<td><span class="tag">{escape(STATUS.get(draft["status"], draft["status"]))}</span></td>'
                    f'<td>{escape(", ".join(draft.get("tables", [])))}</td></tr>')
    table = ("<h3>Mis borradores</h3><div class='scroll'><table><tr><th>Borrador</th><th>Estado</th><th>Tablas</th></tr>"
             + "".join(rows) + "</table></div>") if rows else ""
    return f"""<h2 id="crear">Crear informes con tu IA</h2>{how_it_works()}
{ASK}
<div class="actions"><a class="button primary" href="/conectar#informes">Conectar tu IA</a></div>{table}"""


ASK = (f'<p class="ask">{ui.svg("chat")}<em>«Crea en Sofibot un informe de ventas por tienda de los últimos 12 meses, '
       'con Excel»</em></p>')


def how_it_works() -> str:
    return ui.flow(("chat", "Pídelo", "A Claude o Codex, en lenguaje normal."),
                   ("code", "Tu IA lo escribe", "Solo ve la estructura de tus tablas, nunca los datos."),
                   ("eye", "Un revisor lo comprueba", "Con una vista previa hecha con los datos reales."),
                   ("report", "Se publica", "Aparece en Informes y se actualiza cada día."))


# --- Queries (functionality 2) ------------------------------------------------------------

def call_query_service(method: str, route: str, token: str, payload: dict | None = None):
    import requests

    response = requests.request(method, f"{query_url()}/api/query{route}", json=payload, timeout=60,
                                headers={"Authorization": f"Bearer {token}", "X-Sofibot-Channel": "portal"},
                                allow_redirects=False)
    try:
        body = response.json()
    except ValueError:
        body = {}
    return response.status_code, body


def cell(value, kind: str | None) -> str:
    if value is None:
        return '<span class="meta">Sin datos</span>'
    if isinstance(value, str) and ISO_DATE.fullmatch(value):
        moment = datetime.fromisoformat(value)
        return escape(display_value(moment, "month" if moment.day == 1 and not value[10:] else "date", "es"))
    return escape(display_value(value, kind, "es"))


@router.get("/consultas", response_class=HTMLResponse)
def queries_page(request: Request):
    who = ui.user(request)
    connect = '<p class="meta">También puedes preguntar desde Claude o Codex: <a href="/conectar#consultas">conecta tu IA</a>.</p>'

    def show(message: str, extra: str = ""):
        return ui.page(request, "Consultas", f"{ui.head('Consultas', 'Pregunta a los datos de tus tablas.', 'search', 'consultas')}{ui.notice(message)}{extra}", active="consultas")

    if not query_url():
        return show("El servicio de consultas no está activado en esta instalación (docs/11-consultas.md).")
    if who is None:
        return show("Las consultas necesitan que cada persona inicie sesión (Microsoft Entra ID o cuenta local).")
    if ROLE_QUERY not in who.roles:
        return show("Te falta el permiso «Consultar datos con IA». Pídelo a un administrador de Sofibot.")
    token = auth.api_token(request)
    if token is None and who.via == "local":
        return show("Las consultas con una cuenta local necesitan SOFIBOT_LOCAL_SECRET en el portal y en el servicio "
                    "de consultas. Avisa a sistemas (docs/09-inicio-sesion-entra.md).")
    if token is None:
        return show("Tu sesión para consultas ha caducado.",
                    '<div class="actions"><a class="button primary" href="/auth/login?next=/consultas">Volver a entrar</a></div>')
    try:
        status, catalog = call_query_service("GET", "/catalog", token)
    except Exception:
        return show("El servicio de consultas no responde. Avisa a sistemas.")
    if status != 200:
        return show(f"El servicio de consultas ha rechazado la petición: {catalog.get('detail', status)}")
    tables = catalog.get("tables", {})
    if not tables:
        return show("No tienes tablas consultables: tus permisos de lectura no incluyen ninguna tabla del catálogo.", connect)
    params = request.query_params
    table = params.get("tabla") if params.get("tabla") in tables else next(iter(tables))
    spec = tables[table]
    chosen_measures = [m for m in params.getlist("m") if m in spec["measures"]]
    chosen_dims = [d for d in params.getlist("d") if d in spec["dimensions"]]
    result_html = ""
    if params.get("run") and chosen_measures:
        payload = {"table": table, "measures": chosen_measures, "dimensions": chosen_dims}
        if spec.get("has_period") and params.get("desde") and params.get("hasta"):
            payload["period"] = {"from": params["desde"], "to": params["hasta"]}
        values = [v.strip() for v in params.get("fval", "").split(",") if v.strip()]
        if params.get("fdim") in spec["dimensions"] and values:
            payload["filters"] = [{"dimension": params["fdim"], "values": values}]
        if params.get("orden") in chosen_measures + chosen_dims:
            payload["order"] = {"by": params["orden"], "desc": params.get("asc") != "1"}
        if params.get("limite", "").isdigit():
            payload["limit"] = int(params["limite"])
        result_html = run_and_render(token, payload, spec)
    elif params.get("run"):
        result_html = ui.notice("Elige al menos una medida.")
    body = f"""{ui.head("Consultas", "Elige qué medir y cómo agruparlo.", "search", "consultas")}
{query_form(tables, table, spec, chosen_measures, chosen_dims, params)}{result_html}{connect}
<p class="meta">Queda registrado quién pregunta y qué pide, nunca los valores.</p>"""
    return ui.page(request, "Consultas", body, active="consultas")


def query_form(tables, table, spec, measures, dims, params) -> str:
    def options(items, selected):
        return "".join(f'<option value="{escape(k)}"{" selected" if k == selected else ""}>{escape(label)}</option>'
                       for k, label in items)

    def boxes(name, entries, chosen):
        return "".join(f'<label><input type="checkbox" name="{name}" value="{escape(k)}"{" checked" if k in chosen else ""}> '
                       f'{escape(k)} <span class="meta">{escape(v.get("description", ""))}</span></label>'
                       for k, v in entries.items())

    dims_items = [("", "—")] + [(k, k) for k in spec["dimensions"]]
    order_items = [("", "—")] + [(k, k) for k in [*spec["measures"], *spec["dimensions"]]]
    period = ""
    if spec.get("has_period"):
        period = (f'<fieldset><legend>Periodo (meses completos)</legend>'
                  f'<label>Desde <input type="month" name="desde" value="{escape(params.get("desde", ""))}"></label>'
                  f'<label>Hasta <input type="month" name="hasta" value="{escape(params.get("hasta", ""))}"></label></fieldset>')
    rules = "".join(f"<li>{escape(rule)}</li>" for rule in spec.get("rules", []))
    used = any(params.get(name) for name in ("fdim", "fval", "orden", "limite"))
    extra = f"""<div class="grid"><fieldset><legend>Filtro</legend><label>Dimensión <select name="fdim">{options(dims_items, params.get("fdim", ""))}</select></label>
<label>Valores, separados por comas <input type="text" name="fval" value="{escape(params.get("fval", ""))}"></label></fieldset>
<fieldset><legend>Orden y límite</legend><label>Ordenar por <select name="orden">{options(order_items, params.get("orden", ""))}</select></label>
<label><input type="checkbox" name="asc" value="1"{" checked" if params.get("asc") == "1" else ""}> Ascendente</label>
<label>Filas máximas <input type="number" min="1" name="limite" value="{escape(params.get("limite", ""))}"></label></fieldset></div>"""
    return f"""<form class="grid panel" method="get" action="/consultas">
<label>Tabla <select name="tabla">{options([(k, k) for k in tables], table)}</select></label>
<p class="meta" style="grid-column:span 2">{escape(spec.get("description", ""))}{f"<ul>{rules}</ul>" if rules else ""}</p>
<fieldset><legend>Medidas</legend>{boxes("m", spec["measures"], measures)}</fieldset>
<fieldset><legend>Agrupar por</legend>{boxes("d", spec["dimensions"], dims) or '<span class="meta">Sin dimensiones</span>'}</fieldset>
{period}
<div style="grid-column:1/-1">{ui.fold("Filtrar, ordenar y limitar", extra, name="gear", open=used)}</div>
<div class="actions"><button class="primary" name="run" value="1">Consultar</button>
<span class="meta">Si cambias de tabla, pulsa Consultar para ver sus medidas.</span></div></form>"""


def run_and_render(token: str, payload: dict, spec: dict) -> str:
    try:
        status, result = call_query_service("POST", "", token, payload)
    except Exception:
        return ui.notice("El servicio de consultas no responde. Avisa a sistemas.")
    if status != 200:
        detail = result.get("detail", status)
        return ui.notice(f"No se ha podido consultar: {detail.get('message') if isinstance(detail, dict) else detail}")
    kinds = {name: spec["measures"].get(name, {}).get("format") for name in result["columns"]}
    head = "".join(f"<th>{escape(c)}</th>" for c in result["columns"])
    rows = "".join("<tr>" + "".join(f'<td class="{"num" if kinds.get(c) else ""}">{cell(v, kinds.get(c))}</td>'
                                    for c, v in zip(result["columns"], row)) + "</tr>" for row in result["rows"])
    period = result.get("period")
    summary = (f'{escape(", ".join(payload["measures"]))}'
               f'{" por " + escape(", ".join(payload["dimensions"])) if payload["dimensions"] else ""}'
               f' · {escape(result["table"])}'
               f'{" · " + escape(period["from"]) + " a " + escape(period["to"]) if period else " · todo el periodo"}')
    more = ui.notice("Hay más filas que el límite: afina la consulta o súbelo.") if result.get("truncated") else ""
    return (f'<h2>Resultado</h2><p class="meta">{summary} · {len(result["rows"])} filas</p>{more}'
            f'<div class="scroll"><table><tr>{head}</tr>{rows}</table></div>')


# --- Connect your AI ----------------------------------------------------------------------

def mcp_settings() -> dict:
    return {"SOFIBOT_URL": os.environ.get("SOFIBOT_PUBLIC_URL", "https://informes.empresa.local").rstrip("/"),
            "SOFIBOT_ENTRA_TENANT_ID": os.environ.get("ENTRA_TENANT_ID", "<id. de inquilino>"),
            "SOFIBOT_ENTRA_CLIENT_ID": os.environ.get("ENTRA_CLIENT_ID", "<id. de cliente>")}


FOLDER = r"C:\sofibot-mcp"


# Where Sofibot opens from decides how an AI reaches it: from the internet, Claude's and ChatGPT's own servers
# connect to /mcp; inside the company's network only programs on the person's computer can (the extension, Codex).
NETWORK = "SOFIBOT_RED"  # internet | interna | empty: guessed from the address
NETWORK_CHOICES = ("internet", "interna")


def network_choice() -> str:
    """What an administrator chose (Administración, or SOFIBOT_RED in .env); empty: guess from the address."""
    value = os.environ.get(NETWORK, "").strip().lower()
    return value if value in NETWORK_CHOICES else ""


def guessed_internet(url: str) -> bool:
    """An https address that is not this computer: probably on the internet (the portal cannot know)."""
    return url.startswith("https://") and not any(host in url for host in ("//localhost", "//127.0.0.1", "//[::1]"))


def on_internet(url: str) -> bool:
    choice = network_choice()
    return choice == "internet" if choice else guessed_internet(url)


def exe_file():
    """The Windows program with both connectors (mcp-server/build-exe.ps1), if this installation has it."""
    path = config.MCP_DIR / "dist" / "sofibot-mcp.exe"
    return path if path.is_file() else None


def snippets(name: str, mode: str, ai: str, url: str | None = None, exe: bool = True,
             token: str | None = None) -> dict[str, str]:
    """Configuration for Claude Code, Claude Desktop and Codex. mode: informes | consultas.

    With a local account's token, the connector sends it instead of signing in with Microsoft."""
    if exe:
        command, args = rf"{FOLDER}\sofibot-mcp.exe", [mode]
    else:
        command, args = rf"{FOLDER}\.venv\Scripts\python.exe", [rf"{FOLDER}\sofibot_{mode}_mcp.py"]
    env = {**mcp_settings(), "SOFIBOT_AI": ai}
    if token:
        env = {"SOFIBOT_URL": env["SOFIBOT_URL"], "SOFIBOT_API_TOKEN": token, "SOFIBOT_AI": ai}
    if url:
        env["SOFIBOT_URL"] = url
    claude = {"mcpServers": {name: {"command": command, "args": args, "env": env}}}
    toml_env = ", ".join(f'{k} = "{v}"' for k, v in env.items())
    toml_args = ", ".join(f"'{a}'" for a in args)
    codex = (f"[mcp_servers.{name.replace('-', '_')}]\ncommand = '{command}'\nargs = [{toml_args}]\n"
             f"env = {{ {toml_env} }}\nstartup_timeout_sec = 30\ntool_timeout_sec = 120")
    cli = (f"claude mcp add {name} --scope user " + " ".join(f"-e {k}={v}" for k, v in env.items())
           + f" -- {command} {' '.join(args)}")
    return {"Claude Code (terminal)": cli, "Claude Desktop (claude_desktop_config.json)": json.dumps(claude, indent=2),
            "Codex (~/.codex/config.toml)": codex}


def connection_settings() -> dict:
    """What the connector installer needs: public addresses and ids only, never a secret."""
    url = os.environ.get("SOFIBOT_PUBLIC_URL", "").strip().rstrip("/")
    return {"url": url, "tenant_id": os.environ.get("ENTRA_TENANT_ID", "").strip(),
            "client_id": os.environ.get("ENTRA_CLIENT_ID", "").strip(),
            "informes": drafts.api_mode() in drafts.PER_USER_MODES, "consultas": bool(query_url()),
            "query_url": os.environ.get("SOFIBOT_QUERY_PUBLIC_URL", "").strip().rstrip("/") or url}


@router.get("/conexion.json")
def connection_file():
    """Public on purpose (the sign-in page already shows these ids): lets the installer find Sofibot."""
    return connection_settings()


AI_ICONS = {"Claude Desktop": "desktop", "Claude Code": "terminal", "Codex": "code"}
AIS = [("Claude Desktop", "https://claude.ai/download",
        "La aplicación de escritorio. La más sencilla."),
       ("Claude Code", "https://docs.anthropic.com/en/docs/claude-code/setup",
        "En la terminal o en VS Code. Para perfiles técnicos."),
       ("Codex", "https://github.com/openai/codex", "El asistente de OpenAI, en la terminal o en VS Code.")]


@router.get("/conectar", response_class=HTMLResponse)
def connect_page(request: Request):
    who = ui.user(request)
    exe = exe_file() is not None
    settings = connection_settings()
    mine = []
    if settings["informes"] and (who is None or ROLE_AUTHOR in who.roles):
        mine.append("crear informes")
    if settings["consultas"] and (who is None or ROLE_QUERY in who.roles):
        mine.append("consultar datos")
    if not mine:
        body = (ui.head("Conectar tu IA", "Usa Sofibot desde la IA con la que ya trabajas.", "spark", "ia") + ui.notice(
            "Tu usuario no tiene ningún conector disponible: pide a un administrador de Sofibot el permiso "
            "«Crear informes» o «Consultar datos con IA»."))
        return ui.page(request, "Conectar tu IA", body, active="conectar")
    local = who is not None and who.via == "local"
    direct = direct_available(who)
    if local:
        installed = f"""<p>Con una cuenta local, el conector se identifica con un <b>token personal</b>.
Genera uno y copia la configuración que se muestra.</p>
<form method="post" action="/conectar/token"><input type="hidden" name="csrf" value="{escape(csrf_token(request))}">
<button class="primary">Generar token personal</button></form>
<p class="meta">El token dura {identity.token_days()} días y da a tu IA tus mismos permisos: guárdalo como una contraseña.
Sofibot no lo guarda y no puede volver a mostrarlo. Al cambiar la contraseña de la cuenta, todos sus tokens dejan de valer.</p>"""
    elif exe:
        installed = """<ol class="guide"><li><a class="button primary" href="/descargas/sofibot-conectar.zip">Descargar el conector de Sofibot</a></li>
<li>Abre el fichero descargado (<code>sofibot-conectar.zip</code>) y pulsa <b>Extraer todo</b>.</li>
<li>En la carpeta extraída, haz <b>doble clic en <code>sofibot-mcp.exe</code></b>. Si Windows avisa de que el programa
no es conocido: <em>Más información → Ejecutar de todas formas</em>.</li>
<li>Lee lo que va a hacer y pulsa <b>Enter</b>. Se abrirá el navegador para iniciar sesión con tu cuenta de Microsoft.</li>
<li>Cuando diga <b>Listo</b>, cierra y vuelve a abrir tu IA.</li></ol>
<details><summary>Qué hace exactamente el conector</summary>
<ul><li>Se copia a <code>%LOCALAPPDATA%\\Sofibot\\sofibot-mcp.exe</code>. No necesita permisos de administrador ni instala nada más.</li>
<li>Te pide iniciar sesión con Microsoft y pregunta a Sofibot qué puedes usar con tus permisos.</li>
<li>Busca tus IAs y añade los conectores de Sofibot a su configuración, guardando antes una copia de cada fichero
(<code>….antes-de-sofibot-&lt;fecha&gt;</code>):
<ul><li>Claude Desktop: <code>%APPDATA%\\Claude\\claude_desktop_config.json</code></li>
<li>Claude Code: <code>%USERPROFILE%\\.claude.json</code></li>
<li>Codex: <code>%USERPROFILE%\\.codex\\config.toml</code></li></ul></li>
<li>Lo que escribe son la dirección de Sofibot y los identificadores públicos de la empresa en Microsoft: ninguna
contraseña. Tu sesión de Microsoft queda en <code>%USERPROFILE%\\.sofibot\\</code>, solo en este equipo.</li>
<li>Antes de cambiar nada te muestra la lista; con <b>D</b> ves el texto exacto que añade, y con <b>C</b> cancelas.</li>
<li>Si instalas otra IA más adelante, vuelve a abrir <code>%LOCALAPPDATA%\\Sofibot\\sofibot-mcp.exe</code>.</li></ul></details>"""
    else:
        installed = """<p class="meta">Esta instalación todavía no incluye el conector automático (<code>sofibot-mcp.exe</code>):
usa la configuración manual del final de la página, con Python 3.12.</p>"""

    def manual(name, mode, role, available, url=None):
        if not available or (who is not None and role not in who.roles):
            return ""
        parts = "".join(f"<h4>{escape(label)}</h4><pre><code>{escape(text)}</code></pre>"
                        for label, text in snippets(name, mode, "claude", url, exe).items())
        return f"<h3>Conector de {mode}</h3>{parts}"

    where = (f"""<p>{'Guarda <a href="/descargas/sofibot-mcp.exe">sofibot-mcp.exe</a> en <code>C:\\sofibot-mcp\\</code>.'
              if exe else 'Descarga <a href="/descargas/sofibot-mcp.zip">los conectores en Python</a>, descomprímelos en '
              '<code>C:\\sofibot-mcp</code> y, con Python 3.12, ejecuta allí <code>python -m venv .venv</code> y '
              '<code>.venv\\Scripts\\pip install -r requirements.txt</code>.'} Después, según tu IA:</p>
<ul><li><b>Claude Desktop</b>: menú <em>Configuración → Desarrollador → Editar configuración</em>. Se abre la carpeta
con <code>claude_desktop_config.json</code>: ábrelo con el Bloc de notas, pega el bloque de Claude Desktop (si ya tiene
<code>"mcpServers"</code>, añade solo las entradas de Sofibot dentro), guarda y reinicia Claude.</li>
<li><b>Claude Code</b>: copia el comando de Claude Code en PowerShell y pulsa Enter.</li>
<li><b>Codex</b>: abre <code>%USERPROFILE%\\.codex\\config.toml</code> con el Bloc de notas (créalo si no existe),
pega el bloque de Codex al final, cambia <code>SOFIBOT_AI</code> a <code>codex</code> y guarda.</li></ul>""")
    blocks = (manual("sofibot-informes", "informes", ROLE_AUTHOR, settings["informes"])
              + manual("sofibot-consultas", "consultas", ROLE_QUERY, settings["consultas"],
                       os.environ.get("SOFIBOT_QUERY_PUBLIC_URL", "").strip().rstrip("/") or None))
    queries = settings["consultas"] and (who is None or ROLE_QUERY in who.roles)
    if direct:
        from . import mcp_informes

        url = mcp_informes.base_url(request) + mcp_informes.PATH
        public = on_internet(url)
        older = ui.fold("Conector anterior de Sofibot" + (", para consultar datos" if queries else ""), f"""
<p>{"Es el que permite <b>consultar datos</b> con tu IA. " if queries else ""}Quien ya lo tiene no tiene que cambiar nada.</p>
{installed}""", name="database" if queries else "gear", id="conector-anterior")
        # Without the .exe a portal inside the company's network has no extension: Claude Desktop uses the older one.
        only_older = not public and not exe
        intro = questionnaire(url, public, exe, mcp_informes.auto_authorize()) + network_hint(who, public)
        steps = (who_for(public) + f"""<section id="usuario"><h2>Quiero crear informes con mi IA</h2>
<p class="meta">Abre solo tu caso. Se hace una vez y no hace falta saber programar.</p>
{user_cases(url, public, exe, mcp_informes.auto_authorize(), installed)}{older if queries and not only_older else ""}</section>
"""
                 + (claude_admin(url) if public else "")
                 + developer(url, ("" if queries or only_older else older)
                             + ("" if local else ui.fold("Configuración manual (avanzado)", where + blocks, name="gear"))))
        steps = ui.fold("Ver todas las formas de conectar, sin contestar las preguntas", steps, name="book", id="todas")
    else:
        cards = "".join(f'<article class="card">{ui.icon(AI_ICONS[name])}<h3>{escape(name)}</h3><p>{escape(text)}</p>'
                        f'<div class="actions"><a class="button" href="{escape(link)}" target="_blank" rel="noopener">'
                        f'Instalarla</a></div></article>' for name, link, text in AIS)
        intro = f"""<h2>1 · Ten instalada tu IA</h2><p class="meta">Si ya tienes una, pasa al paso 2.</p>
<div class="cards">{cards}</div>"""
        steps = f"<h2>2 · Conectar</h2>{installed}"
    manual_html = "" if local or direct else ui.fold("Configuración manual (avanzado)", where + blocks, name="gear", open=not exe)
    author = settings["informes"] and (who is None or ROLE_AUTHOR in who.roles)
    ask_data = f'<p class="ask">{ui.svg("chat")}<em>«¿Qué puedo consultar en Sofibot?»</em></p>' if queries else ""
    body = f"""{ui.head("Conectar tu IA", f"Usa Sofibot desde la IA con la que ya trabajas para {escape(' y '.join(mine))}.", "spark", "ia")}
{intro}
{steps}
{manual_html}
<h2 id="informes">Ya conectada: pide tu primer {"informe" if author else "dato"}</h2>
{ASK if author else ""}{ask_data}{how_it_works() if author else ""}
<p class="meta">{"Al consultar datos, los resultados llegan al proveedor de tu IA: ú" if queries else "Ú"}sala solo con la cuenta
de IA que autorice la empresa.</p>"""
    return ui.page(request, "Conectar tu IA", body, active="conectar")


def network_hint(who, public: bool) -> str:
    """For administrators: what this page assumed about where Sofibot opens from, and where to change it."""
    if who is None or ROLE_ADMIN not in who.roles:
        return ""
    where = "se abre desde internet" if public else "solo se abre desde la red de la empresa"
    how = "como elegiste en Administración" if network_choice() else "lo deduce de la dirección"
    return (f'<p class="notice">Para administradores: esta página da por hecho que Sofibot <b>{where}</b> ({how}). '
            '<a href="/admin#red">Cambiarlo</a></p>')


def who_for(public: bool) -> str:
    """The first choice of the page: who is reading. Each card leads to its own section."""
    people = [("usuario", "user", "Quiero crear informes con mi IA", "Usas Claude, ChatGPT o Codex. No hace falta saber programar.")]
    if public:
        people.append(("administrador", "gear", "Administro Claude en mi empresa",
                       "Añades Sofibot una vez y los demás solo pulsan Conectar."))
    people.append(("desarrollador", "code", "Soy desarrollador", "Trabajas en la terminal o tienes el código del proyecto."))
    return '<h2>¿Cuál es tu caso?</h2><div class="cards">' + "".join(
        f'<article class="card">{ui.icon(icon)}<h3>{title}</h3><p>{text}</p><div class="actions">'
        f'<a class="button{" primary" if anchor == "usuario" else ""}" href="#{anchor}">Ver los pasos</a></div></article>'
        for anchor, icon, title, text in people) + "</div>"


def pieces(url: str, exe: bool, automatic: bool, ids: bool = True) -> dict[str, str]:
    """The steps of each way of connecting, as HTML: shown in the questionnaire and in the full list (ids only there,
    so that each id is once in the page)."""
    url = escape(url)
    enter = "Se abre Sofibot: entra con tu cuenta y pulsa <b>Autorizar</b>."
    return {
        "enter": enter,
        "extension": f"""<p>Solo para Claude Desktop en Windows. Este pequeño programa llega a Sofibot desde tu equipo.</p>
<ol class="guide"><li><a class="button primary" href="/descargas/sofibot-informes.mcpb">Descargar la extensión</a></li>
<li>Abre el fichero descargado y pulsa <b>Instalar</b> en Claude Desktop.</li>
<li>{"Se abre Sofibot y queda conectado. Si te lo pide, entra con tu cuenta." if automatic else enter}</li></ol>{not_opening("no-se-abre" if ids else "")}
<p class="meta">¿No ves las herramientas de Sofibot? Cierra Claude Desktop y vuelve a abrirlo. Tu acceso se guarda en
<code>%USERPROFILE%\\.sofibot\\</code>, solo en este equipo: nunca contraseñas ni datos.</p>""" if exe else """
<p>Esta instalación de Sofibot todavía no incluye la extensión para Claude Desktop. Pídesela a quien administra Sofibot
(tiene que añadir <code>sofibot-mcp.exe</code> al servidor), o usa Codex, que funciona sin ella.</p>""",
        "claude_company": f"""<p><b>Lo normal. No se descarga nada ni se escribe ninguna dirección.</b> Vale para Claude Desktop y para claude.ai.</p>
<ol class="guide"><li><a class="button primary" href="https://claude.ai/customize/connectors/yours" target="_blank"
rel="noopener">Abrir mis conectores de Claude</a></li>
<li>Busca el de Sofibot y pulsa <b>Conectar</b>. Tu empresa puede haberle puesto otro nombre.</li>
<li>{enter}</li></ol>""",
        "claude_personal": f"""<p>No se descarga nada. Lo añades tú, una sola vez.</p>
<ol class="guide"><li>Abre <a href="https://claude.ai/customize/connectors" target="_blank" rel="noopener">los conectores
de Claude</a> y pulsa <b>Añadir → Añadir conector personalizado</b>.</li>
<li>Nombre: <code>Sofibot informes</code><br>URL: <code>{url}</code></li>
<li>Deja las demás opciones como están, pulsa <b>Añadir</b> y después <b>Conectar</b>.</li>
<li>{enter}</li></ol>""",
        "chatgpt": f"""<p>Desde los complementos de ChatGPT. No se descarga nada. Tu cuenta tiene que poder crear
complementos.</p>
<ol class="guide"><li>Abre <a href="https://chatgpt.com/plugins" target="_blank" rel="noopener">los complementos de ChatGPT</a>,
pulsa <b>+</b> y elige añadir un servidor MCP personalizado (<i>Add custom MCP server</i>).</li>
<li>Nombre: <code>Sofibot informes</code><br>URL del servidor: <code>{url}</code></li>
<li>En <b>Autenticación</b>, deja <b>OAuth</b>. Marca <b>Lo entiendo y quiero continuar</b> y pulsa <b>Crear como
complemento</b>.</li>
<li>{enter}</li>
<li>En una conversación nueva, escribe <code>@</code> y elige Sofibot.</li></ol>""",
        "codex": f"""<p>En la aplicación de Codex, sin terminal. No se descarga nada más.</p>
<ol class="guide"><li>Abre <b>Configuración → Servidores MCP</b> (<i>Settings → MCP servers</i>) y añade un servidor.</li>
<li>Elige <b>Streamable HTTP</b>. Nombre: <code>sofibot-informes</code>. URL: <code>{url}</code>. Guarda y reinicia Codex.</li>
<li>En la lista de servidores, pulsa <b>Authenticate</b> junto a Sofibot.</li>
<li>{enter}</li></ol>""",
        "claude_code": f"""<ol class="guide"><li>Añade Sofibot, una sola vez, en PowerShell:
<pre><code>claude mcp add --transport http --scope user sofibot-informes {url}</code></pre></li>
<li>Inicia sesión: <pre><code>claude mcp login sofibot-informes</code></pre></li>
<li>Se abre Sofibot: entra con tu cuenta y pulsa <b>Autorizar</b>. Después abre una conversación nueva.</li></ol>
<p class="meta">También puedes escribir <code>/mcp</code> dentro de Claude Code. En la aplicación de escritorio, ese botón solo
funciona si la dirección de Sofibot empieza por https://: si no, dice «must be https» y hay que usar el comando.</p>""",
        "codex_terminal": f"""<ol class="guide"><li>Añade Sofibot, una sola vez, en PowerShell:
<pre><code>codex mcp add sofibot-informes --url {url}</code></pre></li>
<li>Inicia sesión: <pre><code>codex mcp login sofibot-informes</code></pre></li>
<li>Se abre Sofibot: entra con tu cuenta y pulsa <b>Autorizar</b>.</li></ol>""",
    }


def user_cases(url: str, public: bool, exe: bool, automatic: bool, installed: str) -> str:
    """One fold per situation of a person who only uses the browser and an AI application. With an https address
    Claude reaches the portal by itself (Connectors); otherwise, or if its organization does not allow adding
    connectors, the extension runs on the person's computer. The portal cannot tell which case it is."""
    part = pieces(url, exe, automatic)
    if public:
        claude = ui.fold("Claude de mi empresa (plan Team o Enterprise)", part["claude_company"] + """
<p class="meta">¿No aparece? Pide a quien administra Claude en tu empresa que lo añada:
<a href="#administrador">estos son sus pasos</a>.</p>""", name="spark", id="claude-desktop", open=True)
        claude += ui.fold("Claude personal (plan Free, Pro o Max)", part["claude_personal"], name="user", id="claude-personal")
        claude += ui.fold("Claude, si Sofibot solo se abre en la red de la empresa o con VPN", """
<p><b>Solo en este caso hace falta una descarga</b>, o si tu empresa no puede añadir el conector a Claude.</p>
<p class="meta">¿No lo sabes? Abre esta página en el móvil <b>sin el wifi de la empresa ni VPN</b>: si se abre, está en
internet y no necesitas la descarga.</p>""" + part["extension"], name="desktop", id="claude-descarga")
    else:
        claude = ui.fold("Claude Desktop", f"""<p>Este Sofibot no está publicado en internet: Claude necesita una
descarga para llegar a él.</p>{part["extension"]}""" if exe else installed, name="desktop", id="claude-desktop", open=True)
    chatgpt = ui.fold("ChatGPT", part["chatgpt"], name="chat", id="chatgpt") if public else ""
    return claude + chatgpt + ui.fold("Codex", part["codex"], name="code", id="codex")


def questionnaire(url: str, public: bool, exe: bool, automatic: bool) -> str:
    """«Conectar tu IA» as a few test-like questions, one after the other, that end in the person's case.
    The answers only show the next step in this page (WIZARD_SCRIPT); without JavaScript the full list below is enough."""
    part = pieces(url, exe, automatic, ids=False)
    claude_place = "q_claude_account" if public else ("r_extension" if exe else "r_no_extension")
    not_here = "q_claude_account" if public else "r_claude_web"
    questions = {
        "q_ai": ("¿Con qué IA quieres crear informes?", "Elige la que usas en el trabajo.", [
            ("Claude", "La aplicación de escritorio o claude.ai", "q_claude_where"),
            ("ChatGPT", "chatgpt.com o su aplicación", "r_chatgpt" if public else "r_no_chatgpt"),
            ("Codex", "El asistente de OpenAI para programar", "q_codex_where"),
            ("Claude Code", "En la terminal o en VS Code", "r_claude_code"),
            ("Todavía no uso ninguna", "Te decimos cuál instalar", "r_none")]),
        "q_claude_where": ("¿Dónde usas Claude?", "", [
            ("En la aplicación de escritorio, en Windows", "El programa Claude instalado en tu ordenador", claude_place),
            ("En el navegador", "Entras en claude.ai", not_here),
            ("En la aplicación de escritorio, en Mac", "", not_here)]),
        "q_claude_account": ("¿Tu cuenta de Claude es de la empresa o es personal?",
                             "Si te la dio la empresa, es de empresa. Si la pagas tú o es gratis, es personal.", [
            ("De la empresa", "Plan Team o Enterprise", "q_claude_listed"),
            ("Personal", "Gratis, Pro o Max", "r_claude_personal"),
            ("Soy quien administra el Claude de la empresa", "Quiero añadir Sofibot para todos", "r_claude_admin")]),
        "q_claude_listed": ("¿Aparece Sofibot en tus conectores de Claude?",
                            '<a href="https://claude.ai/customize/connectors/yours" target="_blank" rel="noopener">Abre tus '
                            "conectores de Claude</a> y busca Sofibot. Tu empresa puede haberle puesto otro nombre.", [
            ("Sí, aparece", "", "r_claude_company"),
            ("No aparece", "", "r_claude_ask")]),
        "q_codex_where": ("¿Dónde usas Codex?", "", [
            ("En la aplicación de Codex", "Con ventanas, sin escribir comandos", "r_codex"),
            ("En la terminal o en VS Code", "", "r_codex_terminal")]),
    }
    other = ' Si no, <button type="button" class="link" data-restart>elige otra IA</button>.'
    results = {
        "r_claude_company": ("Claude de tu empresa", part["claude_company"]),
        "r_claude_ask": ("Falta que tu empresa añada Sofibot a Claude", """<p>Solo puede hacerlo quien administra Claude en tu
empresa, y es una vez para todos. Pásale esta página: en <b>Soy quien administra el Claude de la empresa</b> tiene sus pasos.
Cuando lo haya añadido, vuelve aquí y contesta <b>Sí, aparece</b>.</p>""" + (
            "<p><b>¿Tienes prisa y usas Claude Desktop en Windows?</b> Puedes usar la extensión mientras tanto:</p>"
            + part["extension"] if exe else "")),
        "r_claude_personal": ("Claude personal", part["claude_personal"]),
        "r_claude_admin": ("Añadir Sofibot al Claude de la empresa", claude_admin(url, section=False)),
        "r_extension": ("Claude Desktop con la extensión de Sofibot", part["extension"]),
        "r_no_extension": ("Claude Desktop", part["extension"]),
        "r_claude_web": ("Así no se puede: usa Claude Desktop en Windows", """<p>Sofibot solo se abre desde la red de la
empresa, y Claude en el navegador o en Mac se conecta desde internet: no puede llegar a él.</p>
<p>Usa la <b>aplicación de escritorio de Claude en Windows</b>, o Codex.""" + other + "</p>"),
        "r_chatgpt": ("ChatGPT", part["chatgpt"]),
        "r_no_chatgpt": ("Así no se puede: ChatGPT no llega a este Sofibot", """<p>Sofibot solo se abre desde la red de la
empresa, y ChatGPT se conecta desde los servidores de OpenAI, en internet: no puede llegar a él.</p>
<p>Usa la <b>aplicación de escritorio de Claude en Windows</b>, o la aplicación de Codex, que también es de OpenAI.""" + other + "</p>"),
        "r_codex": ("La aplicación de Codex", part["codex"]),
        "r_codex_terminal": ("Codex en la terminal", part["codex_terminal"]),
        "r_claude_code": ("Claude Code", part["claude_code"] + """<p class="meta">¿Tienes el código del proyecto de Sofibot?
Entonces no necesitas esto: mira <a href="#proyecto">Tengo el código del proyecto</a>.</p>"""),
        "r_none": ("Instala primero una IA", f"""<p>Te recomendamos <b>Claude</b>. {"Puedes usarlo en el navegador o con su aplicación." if public else
"Instala su <b>aplicación de escritorio en Windows</b>: es la que puede llegar a este Sofibot."}</p>
<div class="actions"><a class="button primary" href="https://claude.ai/download" target="_blank" rel="noopener">Descargar Claude</a>
<button type="button" data-restart>Ya la tengo: empezar</button></div>"""),
    }
    reachable, waiting = set(), ["q_ai"]  # only the steps this installation can lead to
    while waiting:
        key = waiting.pop()
        if key not in reachable:
            reachable.add(key)
            waiting += [target for _, _, target in questions.get(key, ("", "", []))[2]]
    questions = {key: value for key, value in questions.items() if key in reachable}
    results = {key: value for key, value in results.items() if key in reachable}
    letters = "ABCDE"
    nodes = []
    for key, (question, hint, answers) in questions.items():
        options = "".join(
            f'<button type="button" class="answer" data-next="{target}" aria-pressed="false"><span class="letter" aria-hidden="true">'
            f'{letters[number]}</span><span><b>{escape(label)}</b>{f"<small>{escape(detail)}</small>" if detail else ""}</span></button>'
            for number, (label, detail, target) in enumerate(answers))
        nodes.append(f'<fieldset class="question" data-node="{key}" hidden><legend tabindex="-1">{escape(question)}</legend>'
                     f'{f"<p>{hint}</p>" if hint else ""}<div class="answers">{options}</div></fieldset>')
    for key, (title, body) in results.items():
        nodes.append(f'<div class="question result" data-node="{key}" hidden><h3 tabindex="-1">{ui.svg("check", 22)}Tu caso: '
                     f'{escape(title)}</h3>{body}<p class="restart"><button type="button" class="link" data-restart>Empezar de '
                     f'nuevo</button></p></div>')
    return f"""<section class="wizard" id="cuestionario" data-start="q_ai" hidden><h2>Contesta y te decimos qué hacer</h2>
<p class="meta">Unas preguntas sencillas. Al final verás solo los pasos de tu caso.</p>
<div class="path" aria-live="polite"></div><div class="store">{"".join(nodes)}</div></section>{WIZARD_SCRIPT}"""


# Each answer shows the next question (or the result) under the ones already answered; another answer
# to an earlier question takes away everything after it. Without JavaScript the questionnaire stays hidden.
WIZARD_SCRIPT = """<script>
(function () {
  var wizard = document.getElementById("cuestionario");
  if (!wizard) return;
  var path = wizard.querySelector(".path"), store = wizard.querySelector(".store");
  function clear(step) {
    step.querySelectorAll("[aria-pressed]").forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
  }
  function cut(after) {  // the steps after this one go back to the store
    while (after && after.nextElementSibling) {
      var step = after.nextElementSibling;
      step.hidden = true; clear(step); store.appendChild(step);
    }
  }
  function show(key, focus) {
    var step = store.querySelector('[data-node="' + key + '"]');
    if (!step) return;
    path.appendChild(step); step.hidden = false;
    if (focus) {
      var title = step.querySelector("legend, h3");
      title.focus({preventScroll: true});
      step.scrollIntoView({block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
    }
  }
  wizard.addEventListener("click", function (event) {
    var answer = event.target.closest("button[data-next]");
    if (answer) {
      var step = answer.closest(".question");
      cut(step); clear(step); answer.setAttribute("aria-pressed", "true");
      show(answer.dataset.next, true);
      return;
    }
    if (event.target.closest("[data-restart]")) {
      var first = path.firstElementChild;
      cut(first); clear(first);
      first.querySelector("legend").focus({preventScroll: true});
      wizard.scrollIntoView({block: "start", behavior: "smooth"});
    }
  });
  wizard.hidden = false;
  show(wizard.dataset.start, false);
})();
</script>"""


def claude_admin(url: str, section: bool = True) -> str:
    """Adding the connector to Claude once for everyone: in Team and Enterprise only the organization's owner can."""
    steps = f"""<p>Solo el propietario de la organización en Claude puede hacerlo. Es <b>una vez para todos</b>.</p>
<ol class="guide"><li>Abre <a href="https://claude.ai/admin-settings/connectors" target="_blank" rel="noopener">Configuración
de la organización → Conectores</a> y pulsa <b>Añadir → Personalizado → Web</b>.</li>
<li>Nombre: <code>Sofibot informes</code><br>URL: <code>{escape(url)}</code></li>
<li>Deja las demás opciones como están y pulsa <b>Añadir</b>.</li>
<li>Avisa a tu equipo: cada persona lo busca en sus conectores y pulsa <b>Conectar</b>.</li></ol>
<p class="meta">No actives <b>Auto-connect</b>: cada persona entra en Sofibot con su cuenta y tiene sus propios permisos. Sofibot
tiene que poder abrirse desde internet.</p>"""
    if not section:
        return steps
    return f"""<section id="administrador"><h2>Administro Claude en mi empresa</h2>
<div class="panel">{steps}</div></section>
"""


def developer(url: str, more: str) -> str:
    """The repository already has the connection: .mcp.json and .claude/settings.json (Claude Code), .codex/config.toml."""
    project = """<p><b>No necesitas conectar nada.</b> Abre Claude Code o Codex en la carpeta del proyecto y pídele el informe.
Pasará por <b>Revisión</b> antes de publicarse, igual que los demás.</p>
<p><b>¿Quieres que quede a tu nombre?</b> Usa la conexión con Sofibot. Ya viene configurada para
<code>http://localhost:8080</code>; solo falta iniciar sesión en esa carpeta:</p>
<ul><li><b>Claude Code:</b> si al abrir la carpeta lo pregunta, pulsa <b>Trust workspace</b>. Después ejecuta
<code>claude mcp login sofibot-informes</code>.</li>
<li><b>Codex:</b> ejecuta <code>codex mcp login sofibot-informes</code>.</li></ul>"""
    part = pieces(url, True, False)
    code, codex = part["claude_code"], part["codex_terminal"]
    return f"""<section id="desarrollador"><h2>Soy desarrollador</h2>
<p class="meta">Si usas Sofibot desde el navegador, no necesitas nada de este apartado.</p>
{ui.fold("Tengo el código del proyecto", project, name="code", id="proyecto")}
{ui.fold("Claude Code en la terminal, sin el código del proyecto", code, name="terminal", id="claude-code")}
{ui.fold("Codex en la terminal, sin el código del proyecto", codex, name="terminal", id="codex-terminal")}
{more}</section>
"""


# Windows may have no program for .mcpb files even with Claude Desktop installed: then it offers Notepad.
# The other two ways are Claude's own (claude.com/docs/connectors/building/mcpb).
def not_opening(id: str = "") -> str:
    return ui.fold("¿No se abre Claude Desktop, o Windows pregunta con qué abrir el fichero?", NOT_OPENING, name="info", id=id)


NOT_OPENING = """
<p>No elijas el Bloc de notas ni Word: cierra esa ventana e instálalo desde Claude Desktop.</p>
<ol class="guide"><li>Abre <b>Claude Desktop</b> desde el menú Inicio.</li>
<li><b>Arrastra</b> el fichero <code>sofibot-informes.mcpb</code> desde la carpeta Descargas hasta la ventana de Claude.</li>
<li>Pulsa <b>Instalar</b>. Se abre Sofibot para que entres con tu cuenta.</li></ol>
<p><b>¿Arrastrarlo no hace nada?</b> En Claude Desktop, abre <b>Configuración → Extensiones → Configuración avanzada →
Instalar extensión…</b> (en inglés, <i>Settings → Extensions → Advanced settings → Install Extension…</i>) y elige el fichero.</p>
<p class="meta">Si la ventana de instalación se cierra sola, actualiza Claude Desktop y repítelo. Si tu empresa administra
Claude, puede que un administrador tenga que permitir las extensiones.</p>"""


def direct_available(who) -> bool:
    from . import mcp_informes

    return mcp_informes.enabled() and (who is None or ROLE_AUTHOR in who.roles)


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = request.session["csrf"] = secrets.token_urlsafe(32)
    return token


@router.post("/conectar/token", response_class=HTMLResponse)
async def personal_token(request: Request):
    """A local account's token for its connectors, shown once (it is not stored anywhere)."""
    who = ui.user(request)
    fields = parse_qs((await request.body()).decode("utf-8", "replace"))
    expected = request.session.get("csrf", "")
    if who is None or who.via != "local":
        return ui.page(request, "Conectar tu IA", "<h1>Conectar tu IA</h1>" + ui.notice(
            "Los tokens personales son solo para cuentas locales: con Microsoft, el conector inicia sesión por ti."),
            active="conectar", status=403)
    if not expected or not secrets.compare_digest((fields.get("csrf") or [""])[0], expected):
        return RedirectResponse("/conectar", 303)
    account = auth.local_account(request.session.get("user") or {})
    if account is None or identity.token_secret() is None:
        return ui.page(request, "Conectar tu IA", "<h1>Conectar tu IA</h1>" + ui.notice(
            "Esta instalación no emite tokens: falta SOFIBOT_LOCAL_SECRET. Avisa a sistemas (docs/09-inicio-sesion-entra.md)."),
            active="conectar", status=503)
    days = identity.token_days()
    token = identity.issue_token(who.email, account, minutes=days * 24 * 60)
    log.info("Personal token issued for the local account %s (%d days)", who.email, days)
    settings, exe = connection_settings(), exe_file() is not None
    blocks = ""
    for name, mode, role, available, url in (
            ("sofibot-informes", "informes", ROLE_AUTHOR, settings["informes"], None),
            ("sofibot-consultas", "consultas", ROLE_QUERY, settings["consultas"],
             os.environ.get("SOFIBOT_QUERY_PUBLIC_URL", "").strip().rstrip("/") or None)):
        if available and role in who.roles:
            blocks += f"<h3>Conector de {mode}</h3>" + "".join(
                f"<h4>{escape(label)}</h4><pre><code>{escape(text)}</code></pre>"
                for label, text in snippets(name, mode, "claude", url, exe, token=token).items())
    where = (f'Guarda <a href="/descargas/sofibot-mcp.exe">sofibot-mcp.exe</a> en <code>{FOLDER}\\</code>.' if exe else
             f'Descarga <a href="/descargas/sofibot-mcp.zip">los conectores en Python</a>, descomprímelos en <code>{FOLDER}</code> '
             'y, con Python 3.12, ejecuta allí <code>python -m venv .venv</code> y <code>.venv\\Scripts\\pip install -r requirements.txt</code>.')
    body = f"""<h1>Tu token personal</h1>
{ui.notice(f"Cópialo ahora: no se volverá a mostrar. Caduca en {days} días; entonces genera otro en esta página.")}
<pre><code>{escape(token)}</code></pre>
<h2>Configura tu IA</h2><p>{where} Después pega el bloque de tu IA: Claude Desktop en <em>Configuración → Desarrollador →
Editar configuración</em>, Claude Code con el comando en PowerShell y Codex al final de
<code>%USERPROFILE%\\.codex\\config.toml</code> (cambia <code>SOFIBOT_AI</code> a <code>codex</code>). Reinicia la IA.</p>
{blocks or ui.notice("Te falta el permiso «Crear informes» o «Consultar datos con IA», o no están activados.")}
<p class="meta">Quien tenga este token actúa en Sofibot como tú: no lo compartas ni lo subas a ningún repositorio.</p>"""
    response = ui.page(request, "Tu token personal", body, active="conectar")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/descargas/sofibot-conectar.zip")
def download_connector():
    path = exe_file()
    if path is None:
        return Response("Esta instalación no incluye sofibot-mcp.exe: usa la configuración manual.", status_code=404)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(path, "sofibot-conectar/sofibot-mcp.exe")
        archive.writestr("sofibot-conectar/sofibot-conexion.json", json.dumps(connection_settings(), indent=2))
        archive.writestr("sofibot-conectar/LEEME.txt",
                         "Haz doble clic en sofibot-mcp.exe y sigue las instrucciones.\r\n"
                         "Conecta Claude o Codex con Sofibot. Más detalles en la página 'Conectar tu IA' de Sofibot.\r\n")
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="sofibot-conectar.zip"'})


@router.get("/descargas/sofibot-informes.mcpb")
def download_extension(request: Request):
    """Claude Desktop extension (MCP bundle: a zip with manifest.json): sofibot-mcp.exe in "portal" mode,
    pointed at this portal's /mcp. Built here so it always carries this installation's address."""
    from . import __version__, mcp_informes

    path = exe_file()
    if path is None or not direct_available(ui.user(request)):
        return Response("Esta instalación no incluye la extensión para Claude Desktop.", status_code=404)
    manifest = {
        "manifest_version": "0.3", "name": "sofibot-informes", "display_name": "Sofibot informes",
        "version": __version__, "author": {"name": "Datasofi"},
        "description": "Crea informes de Sofibot con Claude, con tus permisos y sin que Claude vea los datos.",
        "server": {"type": "binary", "entry_point": "server/sofibot-mcp.exe",
                   "mcp_config": {"command": "${__dirname}/server/sofibot-mcp.exe", "args": ["portal"],
                                  "env": {"SOFIBOT_URL": mcp_informes.base_url(request)}}},
        "compatibility": {"platforms": ["win32"]}}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        archive.write(path, "server/sofibot-mcp.exe")
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="sofibot-informes.mcpb"'})


@router.get("/descargas/sofibot-mcp.zip")
def download_mcp():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in MCP_FILES:
            path = config.MCP_DIR / name
            if path.is_file():
                archive.write(path, f"sofibot-mcp/{name}")
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="sofibot-mcp.zip"'})


@router.get("/descargas/sofibot-mcp.exe")
def download_exe():
    path = exe_file()
    if path is None:
        return Response("Esta instalación no incluye sofibot-mcp.exe: usa los conectores en Python.", status_code=404)
    return FileResponse(path, media_type="application/vnd.microsoft.portable-executable", filename="sofibot-mcp.exe")


LANDING = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Sofibot</title><style>""" + ui.STYLE + """
body{background:#fff}header{justify-content:space-between}header .button{margin:8px 0;background:#fff;border-color:#fff}
.hero{text-align:center;padding:52px 20px 0;background:radial-gradient(38% 60% at 36% 22%,rgba(39,156,219,.26),transparent 72%),radial-gradient(30% 48% at 68% 12%,rgba(209,107,27,.20),transparent 72%)}.hero h1{font-size:clamp(36px,5.4vw,72px);line-height:1.06;letter-spacing:-.03em;margin:0 auto 16px;text-wrap:balance}.hero h1 em{font-style:normal;color:var(--orange)}
.hero p{font-size:clamp(17px,1.6vw,21px);color:var(--soft);margin:0 auto}.hero .button{padding:13px 28px;font-size:16px;margin-top:24px}.hero .meta{font-size:14px;margin-top:10px}
.hero canvas{display:block;width:100%;height:clamp(280px,48vh,520px);margin-top:12px}
.features{padding:40px clamp(16px,3vw,48px) 56px}
</style></head><body><header><span class="brand">Sofibot</span><a class="button" href="/auth/login?next=/explore">Entrar</a></header>
<div class="hero"><h1>Tus datos, en informes <em>claros.</em></h1>
<p>Informes y consultas de la empresa, con los permisos de cada persona.</p>
<a class="button primary" href="/auth/login?next=/explore">Iniciar sesión con Microsoft</a>
<p class="meta">Usa tu cuenta de la empresa.</p>""" + visual.PARTICLES + """</div>
<div class="features"><article class="feature">""" + visual.CHARTS["bars"] + """<h2>Informes listos para ti</h2><p>En la web y en Excel, siempre al día.</p></article>
<article class="feature">""" + visual.CHARTS["line"] + """<h2>Créalos con tu IA</h2><p>Pídelos en lenguaje normal. Tu IA nunca ve los datos.</p></article>
<article class="feature">""" + visual.CHARTS["dots"] + """<h2>Pregunta a tus datos</h2><p>La respuesta, al momento.</p></article></div></body></html>"""
