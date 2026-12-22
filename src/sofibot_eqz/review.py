"""Functionality 1, review page: reviewers preview, publish or reject report drafts in the portal.

Only with Entra ID sign-in (SOFIBOT_AUTH=entra) and the Sofibot.Revisor role; a reviewer sees
only drafts whose Gold tables their roles allow. The preview runs the draft against the
database like `sofibot build`, into a folder only reviewers can open, and becomes the
published report when the reviewer publishes. Everything is recorded with the reviewer's
e-mail (drafts.py). Without Entra ID, `sofibot drafts|publish|reject` do the same on the server.
"""
from datetime import datetime
from html import escape
import logging
import os
import secrets
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import access, auth, barra_revision, drafts, projects, ui
from .identity import ROLE_REVIEWER, Identity, from_session

log = logging.getLogger("sofibot")
router = APIRouter(prefix="/revision")
STATUS = {"draft": "En edición", "submitted": "Enviado a revisión", "published": "Publicado", "rejected": "Rechazado"}


def tag(status: str) -> str:
    css = {"submitted": " mine", "published": " good"}.get(status, "")
    return f'<span class="tag{css}">{escape(STATUS.get(status, status))}</span>'


def reviewer(request: Request) -> tuple[Identity, set[str] | None]:
    if not auth.per_user():
        raise HTTPException(404, "Not found")
    user = from_session(auth.current_user(request) or {})
    if ROLE_REVIEWER not in user.roles:
        raise HTTPException(403, "Sofibot.Revisor role required")
    return user, user.tables(access.load())


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = request.session["csrf"] = secrets.token_urlsafe(32)
    return token


async def form(request: Request) -> dict[str, str]:
    """The posted form, after checking that it came from one of our pages (CSRF token)."""
    body = (await request.body()).decode("utf-8", "replace")
    fields = {key: values[0] for key, values in parse_qs(body, keep_blank_values=True).items()}
    expected = request.session.get("csrf", "")
    if not expected or not secrets.compare_digest(fields.get("csrf", ""), expected):
        raise HTTPException(403, "The form expired: reload the page")
    return fields


def refused(exc: HTTPException) -> HTMLResponse:
    messages = {403: ("Sin permiso", "Te falta el permiso «Revisar informes». Pídelo a un administrador de Sofibot."),
                404: ("No encontrado", "La revisión de informes necesita el inicio de sesión con Entra ID.")}
    title, message = messages.get(exc.status_code, ("No se ha podido hacer", str(exc.detail)))
    if exc.status_code == 404 and "Draft" in str(exc.detail):
        title, message = "No encontrado", "Ese borrador no existe o no es de tus tablas."
    return auth.page(title, message, ("/revision", "Volver a la revisión"), status=exc.status_code)


@router.get("", response_class=HTMLResponse)
def index(request: Request):
    try:
        user, tables = reviewer(request)
    except HTTPException as exc:
        return refused(exc)
    waiting = drafts.collect()
    rows = []
    found = sorted(drafts.list_drafts(tables), key=lambda d: (d["status"] != "submitted", d.get("updated_at", "")))
    for draft in found:
        rows.append(f'<tr><td><a href="/revision/{quote(draft["slug"], safe="")}">{escape(draft["name"] or draft["slug"])}</a></td>'
                    f'<td>{tag(draft["status"])}</td>'
                    f'<td>{escape(draft.get("submitted_by") or draft.get("created_by") or "")}</td>'
                    f'<td>{escape(when(draft.get("updated_at")))}</td></tr>')
    table = ("<div class='scroll'><table><tr><th>Informe</th><th>Estado</th><th>Autor</th><th>Último cambio</th></tr>"
             + "".join(rows) + "</table></div>") if rows else ui.empty(
                 "check", "No hay borradores que revisar", "Cuando un autor envíe un informe sobre tus tablas, aparecerá aquí.")
    allowed = {draft["slug"] for draft in found}
    notices = "".join(ui.notice(f"El código de «{slug}» ha cambiado en la carpeta del proyecto, pero ya hay un borrador sin "
                                "terminar con ese nombre. Entrará en revisión cuando ese borrador se publique o se borre.")
                      for slug in waiting if slug in allowed)
    return ui.page(request, "Revisión de informes", ui.head(
        "Revisión de informes", "Comprueba cada borrador con su vista previa y publícalo.", "eye", "revision") + notices + table, active="revision")


@router.get("/{slug}", response_class=HTMLResponse)
def detail(slug: str, request: Request, mensaje: str = ""):
    try:
        user, tables = reviewer(request)
        draft = drafts.draft_status(slug, tables)
    except HTTPException as exc:
        return refused(exc)
    except drafts.DraftError as exc:
        return refused(HTTPException(exc.status, str(exc)))
    token = csrf_token(request)
    status = draft["status"]
    parts = [ui.head(draft["name"] or slug, f'{escape(draft.get("description", ""))} {tag(status)}', "report"),
             f'<p class="meta">Tablas: {escape(", ".join(draft.get("tables", [])))}</p>']
    if mensaje:
        parts.append(f'<p class="notice">{escape(mensaje)}</p>')
    if status == "submitted" and draft.get("source") == "folder":
        parts.append(ui.notice("Escrito directamente en la carpeta del proyecto: no se genera hasta que lo publiques."))
        if draft.get("other_files"):
            parts.append(ui.notice("La carpeta tiene otros ficheros que aquí no se muestran ni entran en la vista previa. "
                                   "Compruébalos antes de publicar: " + ", ".join(draft["other_files"])))
        problems = drafts.check_draft(slug, tables)["problems"]
        if problems:
            parts.append(ui.notice("No se puede publicar todavía: " + "; ".join(problems)))
    if draft.get("comment"):
        parts.append(f'<p class="notice">Comentario del rechazo: {escape(draft["comment"])}</p>')
    if status == "submitted":
        hidden = f'<input type="hidden" name="csrf" value="{escape(token)}">'
        actions = [f'<form method="post" action="/revision/{quote(slug, safe="")}/vista-previa">{hidden}'
                   f'<button>{"Regenerar" if draft["has_preview"] else "Generar"} vista previa</button></form>']
        if draft["has_preview"]:
            actions.append(f'<a class="button" href="/revision/{quote(slug, safe="")}/vista-previa/" target="_blank">Abrir vista previa</a>')
        actions.append(f'<form method="post" action="/revision/{quote(slug, safe="")}/publicar">{hidden}'
                       f'<button class="primary">Publicar</button></form>')
        actions.append(f'<form method="post" action="/revision/{quote(slug, safe="")}/rechazar" class="reject">{hidden}'
                       '<input name="comment" maxlength="2000" placeholder="Qué hay que cambiar" required>'
                       '<button>Rechazar</button></form>')
        parts.append(f'<div class="actions">{"".join(actions)}</div>')
        parts.append(ui.fold("Qué hacen la vista previa y Publicar", "<ul><li>La vista previa genera el informe con los datos "
                             "reales. Solo la ven los revisores.</li><li>Al publicar, esa vista previa pasa a ser el informe "
                             "del portal. Sin vista previa, el informe se genera al publicar.</li></ul>"))
    failure = drafts.preview_error(slug) if status == "submitted" else None
    if failure:
        parts.append('<h2>Error de la vista previa</h2><p class="meta">Solo lo ven los revisores: puede contener '
                     'valores reales. Para que el autor lo corrija, recházalo con un comentario que describa el error '
                     '(tipo y mensaje, por ejemplo la última línea) <b>sin copiar valores de datos</b>.</p>'
                     f"<pre>{escape(failure)}</pre>")
    files = []
    for name in draft.get("files", []):
        try:
            code = drafts.read_file(slug, name, tables)["content"]
        except drafts.DraftError:
            continue
        files.append(ui.fold(name, f"<pre>{escape(code)}</pre>", name="code"))
    parts.append(f"<h2>Código del informe</h2>{''.join(files)}" if files else "")
    events = "".join(f'<li>{escape(when(e["at"]))} · {escape(e["who"])} · {escape(e["operation"])}'
                     f'{" · " + escape(e["detail"]) if e["detail"] else ""}</li>' for e in draft.get("history", []))
    parts.append(ui.fold("Historial", f"<ul>{events or '<li>Sin eventos</li>'}</ul>"))
    return ui.page(request, f"{draft['name'] or slug} · Revisión", "".join(parts), active="revision")


async def act(slug: str, request: Request, action):
    try:
        user, tables = reviewer(request)
        fields = await form(request)
        message = await run_in_threadpool(action, user, tables, fields)
    except HTTPException as exc:
        return refused(exc)
    except drafts.DraftError as exc:
        message = str(exc)
    return RedirectResponse(f"/revision/{quote(slug, safe="")}?mensaje={quote(message)}", 303)


@router.post("/{slug}/vista-previa")
async def preview(slug: str, request: Request):
    def run(user, tables, _fields):
        if not projects.BUILD_LOCK.acquire(blocking=False):
            return "Hay otro build en marcha: vuelve a intentarlo en unos minutos."
        try:
            drafts.build_preview(slug, actor=user.email, tables=tables)
        finally:
            projects.BUILD_LOCK.release()
        log.info("Review: preview of %s by %s", slug, user.email)
        return "Vista previa generada."
    return await act(slug, request, run)


@router.post("/{slug}/publicar")
async def publish(slug: str, request: Request):
    def run(user, tables, _fields):
        result = drafts.publish(slug, actor=user.email, tables=tables,
                                own_review=os.environ.get("SOFIBOT_REVIEW_OWN") == "1")
        log.info("Review: %s published by %s", slug, user.email)
        if result["built"]:
            return "Publicado: ya está en el portal."
        if not projects.BUILD_LOCK.acquire(blocking=False):
            return "Publicado. Se está generando otro informe: genéralo desde Informes en unos minutos."
        try:
            projects.build(slug)
            log.info("Built %s (published by %s)", slug, user.email)
            return "Publicado y generado: ya está en el portal."
        except Exception:
            log.exception("Build failed: %s (published by %s)", slug, user.email)  # details only in the log
            return "Publicado, pero no se ha podido generar: un administrador puede ver el motivo en el log."
        finally:
            projects.BUILD_LOCK.release()
    return await act(slug, request, run)


@router.post("/{slug}/rechazar")
async def reject(slug: str, request: Request):
    def run(user, tables, fields):
        drafts.reject(slug, fields.get("comment", ""), actor=user.email, tables=tables)
        log.info("Review: %s rejected by %s", slug, user.email)
        return "Rechazado. El autor verá tu comentario."
    return await act(slug, request, run)


@router.api_route("/{slug}/vista-previa/{file_path:path}", methods=["GET", "HEAD"])
def preview_file(slug: str, file_path: str, request: Request):
    try:
        _user, tables = reviewer(request)
        drafts.draft_status(slug, tables)
    except HTTPException as exc:
        return refused(exc)
    except drafts.DraftError as exc:
        return refused(HTTPException(exc.status, str(exc)))
    folder = drafts.preview_dir(slug)
    if folder is None:
        raise HTTPException(404, "Not found")
    folder = folder.resolve()
    target = (folder / file_path).resolve()
    if target.is_dir():
        target = target / "index.html"
    if not target.is_relative_to(folder) or not target.is_file():
        raise HTTPException(404, "Not found")
    if target == folder / "index.html" and drafts.draft_status(slug, tables)["status"] == "submitted":
        # The reviewer's configuration bar (barra_revision.py): only in this copy of the page
        from . import plantillas

        page = barra_revision.inject(target.read_text(encoding="utf-8"), drafts.read_view(slug, tables),
                                     f"/revision/{quote(slug, safe='')}/vista", csrf_token(request),
                                     plantillas.bar_options())
        return HTMLResponse(page, headers={"Cache-Control": "private, no-store"})
    return FileResponse(target, headers={"Cache-Control": "private, no-store"})


@router.post("/{slug}/vista")
async def save_view(slug: str, request: Request):
    """What the reviewer chose in the bar (vista.py). JSON, with the page's CSRF token in a header."""
    try:
        user, tables = reviewer(request)
    except HTTPException as exc:
        return JSONResponse({"error": "Sin permiso para revisar informes."}, exc.status_code)
    expected = request.session.get("csrf", "")
    if not expected or not secrets.compare_digest(request.headers.get("x-csrf-token", ""), expected):
        return JSONResponse({"error": "La página ha caducado: recárgala."}, 403)
    try:
        data = await request.json()
    except ValueError:
        return JSONResponse({"error": "No es una configuración válida."}, 400)
    try:
        saved = await run_in_threadpool(drafts.save_view, slug, data, user.email, tables)
    except drafts.DraftError as exc:
        return JSONResponse({"error": str(exc)}, exc.status)
    log.info("Review: view of %s saved by %s", slug, user.email)
    return {"vista": saved}


def when(value: str | None) -> str:
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%d/%m/%Y %H:%M") if value else ""
    except ValueError:
        return value or ""
