"""Administración → Estilo de los informes: the style templates (plantillas.py).

The list (one in use), the editor (guide, logo, colours, font; save, save as new, history), a sample
report with invented data for each template, and merging two templates into a new one.
"""
from __future__ import annotations

import base64
from datetime import datetime
from html import escape
import logging
import re
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import marca, plantillas, ui
from . import auth, drafts, identity
from .admin import csrf_token, posted, record, render_markdown

log = logging.getLogger("sofibot")
router = APIRouter(prefix="/informes/estilo")
legacy = APIRouter()
COLOUR_NAMES = ("Principal (barra, cabecera y tablas)", "Segundo", "Tercero", "Cuarto")
FONT_KINDS = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf"}


SECTIONS = (("mio", "/informes/estilo", "Mi estilo"), ("plantillas", "/informes/estilo/plantillas", "Plantillas"),
            ("peticiones", "/informes/estilo/peticiones", "Peticiones"), ("libertad", "/informes/estilo/libertad", "Quién puede qué"))


def signed_in(request: Request) -> identity.Identity:
    if not auth.per_user():
        raise HTTPException(404, "El estilo de los informes necesita inicio de sesión por persona (SOFIBOT_AUTH=entra o local).")
    who = ui.user(request)
    if who is None:
        raise HTTPException(403, "Entra con tu cuenta para ver el estilo de tus informes.")
    return who


def manager(request: Request) -> identity.Identity:
    """Who creates and changes templates: the permission «Gestionar plantillas», or administrators."""
    who = signed_in(request)
    if not plantillas.is_manager(who.roles):
        raise HTTPException(403, f"Para crear y cambiar plantillas hace falta el permiso «{identity.FUNCTION_NAMES[identity.ROLE_STYLE]}» "
                                 f"({identity.ROLE_STYLE}). Pídeselo a un administrador de Sofibot.")
    return who


def admin_only(request: Request) -> identity.Identity:
    who = signed_in(request)
    if identity.ROLE_ADMIN not in who.roles:
        raise HTTPException(403, "Solo un administrador de Sofibot decide cuánta libertad tiene cada persona.")
    return who


def style_page(request: Request, title: str, body: str, section: str, status: int = 200) -> HTMLResponse:
    """A page of Informes → Estilo: the sections this person can open, then its content."""
    who = ui.user(request)
    roles = who.roles if who else ()
    shown = [s for s in SECTIONS if s[0] == "mio" or (s[0] == "libertad" and identity.ROLE_ADMIN in roles)
             or (s[0] in ("plantillas", "peticiones") and plantillas.is_manager(roles))]
    if len(shown) > 1:
        waiting = plantillas.open_requests() if any(s[0] == "peticiones" for s in shown) else 0
        links = "".join(f'<a href="{url}"{" aria-current=page" if key == section else ""}>{escape(label)}'
                        f'{f" <span class=count>{waiting}</span>" if key == "peticiones" and waiting else ""}</a>'
                        for key, url, label in shown)
        body = f'<nav class="tabs" aria-label="Estilo de los informes"><div class="tabgroup"><div>{links}</div></div></nav>' + body
    return ui.page(request, title, body, active="informes", status=status)


def refused(request: Request, exc: HTTPException) -> HTMLResponse:
    return ui.page(request, "Estilo de los informes", f"<h1>Estilo de los informes</h1>{ui.notice(str(exc.detail))}",
                   active="informes", status=exc.status_code)


@legacy.get("/admin/estilo{rest:path}")
def moved(rest: str = ""):
    """The style pages were in Administración; old links keep working."""
    return RedirectResponse("/informes/estilo/plantillas" if rest in ("", "/") else f"/informes/estilo{rest}", 308)


def when(stamp: str) -> str:
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return ""


def go(url: str, message: str, anchor: str = "resultado") -> RedirectResponse:
    return RedirectResponse(f"{url}{'&' if '?' in url else '?'}mensaje={quote(message)}#{anchor}", 303)


def brand_of(template_id: str) -> dict:
    with marca.using(plantillas.folder(template_id)):
        return marca.load()


def font_face(template_id: str, brand: dict) -> str:
    """@font-face for a template's own font, served by font_file(), so samples show it."""
    if brand["fichero_letra"] is None:
        return ""
    return (f"@font-face{{font-family:'Empresa-{template_id}';src:url('/informes/estilo/{template_id}/letra')}}")


def stack(template_id: str, brand: dict) -> str:
    if brand["letra"] == "propia":
        return f"'Empresa-{template_id}',Arial,sans-serif"
    return marca.FONTS[brand["letra"]][1]


def sample(template_id: str, brand: dict, title: str = "Ventas por tienda", id: str = "") -> str:
    """A small picture of a report in the template's brand: bar, header and the four colours."""
    style = (";".join(f"--c{i + 1}:{c}" for i, c in enumerate(brand["colores"])) + f";font-family:{stack(template_id, brand)}"
             + f";background:{brand['pagina']['pagina']};--card:{brand['pagina']['tarjeta']};--ink:{brand['pagina']['texto']}"
             + (f";--bar:{marca.mix(brand['pagina']['pagina'], '#000000', 0.3)};--head:{brand['pagina']['tarjeta']}"
                if marca.dark(brand) else ""))
    logo = (f'<img class="logo" src="/informes/estilo/{template_id}/logo?v={brand["logo"].stat().st_mtime_ns}" alt="">'
            if brand["logo"] is not None else '<img class="logo" alt="" hidden>')
    return f"""<div class="brand-sample"{f' id="{id}"' if id else ""} style="{escape(style, quote=True)}" aria-hidden="true">
<div class="sample-bar"><span class="sample-logo">{logo}</span><span>Sofibot <b>Reports</b></span></div>
<div class="sample-head"><b>{escape(title)}</b><span>01/2026 – 12/2026</span></div>
<div class="sample-bars"><i style="height:80%;background:var(--c1)"></i><i style="height:55%;background:var(--c2)"></i>
<i style="height:65%;background:var(--c3)"></i><i style="height:40%;background:var(--c4)"></i></div></div>"""


# --- The list -------------------------------------------------------------------------------------

@router.get("/plantillas", response_class=HTMLResponse)
def templates_page(request: Request, mensaje: str = ""):
    try:
        manager(request)
    except HTTPException as exc:
        return refused(request, exc)
    try:
        plantillas.ensure()
    except OSError as exc:
        log.warning("Cannot create the first style template: %s", exc)
        return refused(request, HTTPException(500, "No se puede escribir en la carpeta reports/ del servidor."))
    token = escape(csrf_token(request))
    templates = plantillas.all_templates()
    faces, cards, hidden_cards = "", "", ""
    for template in templates:
        template_id, brand = template["id"], brand_of(template["id"])
        faces += font_face(template_id, brand)
        hidden = f'<input type="hidden" name="csrf" value="{token}">'
        fixed = template["fija"]
        use = ("" if template["en_uso"] or template["oculta"] else
               f'<form method="post" action="/informes/estilo/{template_id}/usar">{hidden}<button class="primary">Usar en los informes</button></form>')
        hide = ("" if template["en_uso"] else
                f'<form method="post" action="/informes/estilo/{template_id}/ocultar">{hidden}'
                f'<input type="hidden" name="oculta" value="{"" if template["oculta"] else "1"}">'
                f'<button>{"Mostrar a la empresa" if template["oculta"] else "Ocultar a la empresa"}</button></form>')
        delete = ("" if template["en_uso"] or fixed else
                  f'<form method="post" action="/informes/estilo/{template_id}/borrar" onsubmit="return confirm(&quot;¿Borrar la '
                  f'plantilla «{escape(template["nombre"], quote=True)}» y su historial?&quot;)">{hidden}<button class="link danger">Borrar</button></form>')
        changed = ("Viene con Sofibot y no se puede cambiar: duplícala para tener una tuya." if fixed else
                   f"Cambiada el {when(template['cambiada'])}" + (f" por {escape(template['por'])}" if template["por"] else ""))
        card = f"""<article class="template-card{' in-use' if template['en_uso'] else ''}">
{sample(template_id, brand, template["nombre"])}
<div class="template-body"><h3>{escape(template["nombre"])}{' <span class="tag good">En uso</span>' if template["en_uso"] else ""}{' <span class="tag">Se puede elegir</span>' if not template["en_uso"] and not template["oculta"] and plantillas.choosable(template_id) else ""}{' <span class="tag">Fija</span>' if fixed else ""}{' <span class="tag total">Oculta</span>' if template["oculta"] else ""}</h3>
<p class="meta">{changed}</p>
<div class="actions">{f'<a class="button" href="/informes/estilo/{template_id}">Editar</a>' if not fixed else ""}
<a class="button" href="/informes/estilo/{template_id}/vista-previa/" target="_blank" rel="noopener">Vista previa</a>
<form method="post" action="/informes/estilo/nueva">{hidden}<input type="hidden" name="desde" value="{template_id}">
<input type="hidden" name="nombre" value="Copia de {escape(template['nombre'], quote=True)}"><button>Duplicar</button></form>
{use}{hide}{delete}</div>
{ui.fold("Ver su guía", f'<div class="doc">{render_markdown(escape(plantillas.guide(template_id), quote=False))}</div>', name="book") if fixed else ""}
</div></article>"""
        if template["oculta"]:
            hidden_cards += card
        else:
            cards += card
    options = '<option value="">La plantilla de Datasofi</option>' + "".join(
        f'<option value="{t["id"]}">Una copia de «{escape(t["nombre"])}»</option>' for t in templates)
    merge = ('<a class="button" href="/informes/estilo/mezclar">Mezclar dos plantillas</a>' if len(templates) > 1 else "")
    body = f"""{ui.head("Estilo de los informes", "Plantillas con el logo, los colores, la letra y la guía de estilo de los informes de la empresa.", "report")}
<style>{faces}</style>
<p>La plantilla <b>en uso</b> es la de la empresa: la que se aplica a los informes de quien no ha elegido otra. Sofibot pone su logo, sus colores y su letra, y la IA
sigue su guía de estilo. Las demás sirven para probar ideas, volver a ellas o, si un administrador las marca en «Quién puede
qué», para que cada persona elija la suya. Los informes ya publicados cambian la próxima vez que se generen.</p>
{ui.outcome(mensaje)}
{f'<div class="actions">{merge}</div>' if merge else ""}
<section class="template-grid">{cards}</section>
{ui.fold(f"Plantillas ocultas ({hidden_cards.count('<article')})", '<p class="meta">Solo las ven quienes gestionan las plantillas: el resto de la empresa no las ve ni las puede elegir. Con «Mostrar a la empresa» vuelven a la lista.</p>'
         f'<section class="template-grid">{hidden_cards}</section>', name="folder", id="ocultas") if hidden_cards else ""}
<section class="panel" id="nueva"><h2>Crear una plantilla nueva</h2>
<form method="post" action="/informes/estilo/nueva" class="inline-form"><input type="hidden" name="csrf" value="{token}">
<label>Nombre<input type="text" name="nombre" maxlength="{plantillas.NAME_MAX}" required placeholder="Por ejemplo, Informes 2027"></label>
<label>Empezar desde<select name="desde">{options}</select></label>
<div class="actions"><button class="primary">Crear y editar</button></div></form></section>
{ui.fold("Cómo funcionan las plantillas", """<ul><li><b>Editar</b> una plantilla y <b>Guardar</b> la sobrescribe; la versión
anterior queda en su <b>historial</b> y se puede recuperar. <b>Guardar como plantilla nueva</b> deja la original como estaba.</li>
<li><b>Vista previa</b>: un informe de ejemplo con datos inventados en el estilo de la plantilla (logo, colores y letra).
La guía de estilo no se ve en ella: la aplica la IA cuando escribe un informe. Para verla, pon la plantilla en uso y pide a
tu IA un informe de prueba; revísalo en Revisión sin publicarlo.</li>
<li><b>Mezclar dos plantillas</b>: eliges, apartado por apartado, qué coger de cada una. El resultado es una plantilla nueva.</li>
<li>Cada persona que escribe informes ve en <b>Informes → Estilo → Mi estilo</b> la plantilla de sus informes. Según su
nivel (lo decide un administrador en <b>Quién puede qué</b>), elige entre las plantillas marcadas como «se puede elegir» y
escribe su <b>puesta a punto</b>: notas para su IA bajo un apartado suyo, que no cambian la plantilla.</li>
<li>Las <b>peticiones</b> de cambio que envían llegan a <b>Peticiones</b>.</li></ul>""", name="info")}"""
    return style_page(request, "Plantillas de estilo", body, "plantillas")


@router.post("/nueva")
async def new_template(request: Request):
    try:
        who = manager(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    name, source = (fields.get("nombre") or [""])[0], (fields.get("desde") or [""])[0] or None
    try:
        template_id = await run_in_threadpool(plantillas.create, name, who.email, source)
    except plantillas.TemplateError as exc:
        return go("/informes/estilo/plantillas", f"No se ha creado. {exc}")
    record(who.email, "Plantilla de estilo creada", name)
    return go(f"/informes/estilo/{template_id}", "Plantilla creada. Cámbiala y guárdala.")


@router.post("/{template_id}/ocultar")
async def hide_template(template_id: str, request: Request):
    try:
        who = manager(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    value = bool((fields.get("oculta") or [""])[0])
    try:
        await run_in_threadpool(plantillas.set_hidden, template_id, value)
    except plantillas.TemplateError as exc:
        return go("/informes/estilo/plantillas", f"No se ha cambiado. {exc}")
    name = plantillas.info(template_id)["nombre"]
    record(who.email, "Plantilla de estilo " + ("oculta" if value else "visible"), name)
    return go("/informes/estilo/plantillas", f"«{name}» ya no la ve el resto de la empresa: está en «Plantillas ocultas»." if value
              else f"«{name}» vuelve a estar visible para la empresa.")


@router.post("/{template_id}/usar")
async def use_template(template_id: str, request: Request):
    try:
        who = manager(request)
        await posted(request)
        name = plantillas.info(template_id)["nombre"]
        await run_in_threadpool(plantillas.use, template_id)
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError as exc:
        return go("/informes/estilo/plantillas", f"No se ha cambiado. {exc}")
    record(who.email, "Plantilla de estilo en uso", name)
    return go("/informes/estilo/plantillas", f"Ahora los informes usan «{name}». Los publicados cambian la próxima vez que se generen.")


@router.post("/{template_id}/borrar")
async def delete_template(template_id: str, request: Request):
    try:
        who = manager(request)
        await posted(request)
        name = plantillas.info(template_id)["nombre"]
        await run_in_threadpool(plantillas.delete, template_id)
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError as exc:
        return go("/informes/estilo/plantillas", f"No se ha borrado. {exc}")
    record(who.email, "Plantilla de estilo borrada", name)
    return go("/informes/estilo/plantillas", f"Plantilla «{name}» borrada.")


# --- Merge ----------------------------------------------------------------------------------------

# --- Mi estilo: each person's template, their tune-up and their requests ---------------------------

LEVEL_TEXT = {
    1: "Tus informes usan la plantilla de la empresa.",
    2: "Puedes elegir qué plantilla siguen tus informes, entre las que permiten los gestores.",
    3: "Puedes elegir la plantilla de tus informes y escribir tu puesta a punto para la IA.",
    plantillas.MANAGER: "Gestionas las plantillas: las creas, las cambias y eliges cuáles puede usar cada persona.",
}


def demoted(text: str) -> str:
    """A tune-up lives under one heading of its own: its own # and ## headings become ###."""
    return "\n".join(re.sub(r"^#{1,2}(?=\s)", "###", line) for line in text.replace("\r\n", "\n").split("\n"))


@router.get("", response_class=HTMLResponse)
def my_style(request: Request, mensaje: str = "", typed: str | None = None, status: int = 200):
    try:
        who = signed_in(request)
    except HTTPException as exc:
        return refused(request, exc)
    try:
        plantillas.ensure()
    except OSError as exc:
        log.warning("Cannot create the first style template: %s", exc)
    token = escape(csrf_token(request))
    hidden = f'<input type="hidden" name="csrf" value="{token}">'
    level = plantillas.level(who.email, who.roles)
    mine = plantillas.template_for(who.email, who.roles)
    in_use = plantillas.active_id()
    current = mine or in_use
    faces, chooser = "", ""
    if level >= 2:
        options = plantillas.choices_for(who.email, who.roles)
        cards = ""
        for template in options:
            template_id, brand = template["id"], brand_of(template["id"])
            faces += font_face(template_id, brand)
            picked = template_id == current
            tag = (' <span class="tag good">La tuya</span>' if picked else "") + (' <span class="tag">De la empresa</span>' if template["en_uso"] else "")
            value = "" if template["en_uso"] else template_id
            button = ("" if picked else f'<form method="post" action="/informes/estilo/elegir">{hidden}'
                      f'<input type="hidden" name="plantilla" value="{value}"><button class="primary">Usar en mis informes</button></form>')
            cards += f"""<article class="template-card{' in-use' if picked else ''}">{sample(template_id, brand, template["nombre"])}
<div class="template-body"><h3>{escape(template["nombre"])}{tag}</h3>
<div class="actions"><a class="button" href="/informes/estilo/{template_id}/vista-previa/" target="_blank" rel="noopener">Vista previa</a>
{button}</div></div></article>"""
        chooser = f"""<section class="panel" id="elegir"><h2>La plantilla de tus informes</h2>
<p>Se aplica a los informes que escribas a partir de ahora: Sofibot pone su logo, sus colores y su letra, y tu IA sigue su
guía. Los que ya están escritos siguen con la que tenían.</p>
{'<p class="meta">Los gestores todavía no han permitido elegir otra: de momento, la de la empresa.</p>' if len(options) < 2 else ""}
<section class="template-grid">{cards}</section></section>"""
    elif current:
        brand = brand_of(current)
        faces += font_face(current, brand)
        chooser = f"""<section class="panel" id="elegir"><h2>La plantilla de tus informes</h2>
<div class="template-grid"><article class="template-card in-use">{sample(current, brand, plantillas.info(current)["nombre"])}
<div class="template-body"><h3>{escape(plantillas.info(current)["nombre"])}</h3>
<div class="actions"><a class="button" href="/informes/estilo/{current}/vista-previa/" target="_blank" rel="noopener">Vista previa</a></div>
</div></article></div></section>"""
    style, name = plantillas.template_guide(who.email, who.roles)
    guide_fold = ui.fold("Ver la guía de estilo que sigue tu IA" + (f" ({name})" if name else ""),
                         f'<div class="doc">{render_markdown(escape(style, quote=False))}</div>', name="book", id="guia")
    tune = ""
    if level >= 3:
        text = drafts.personal_notes(who.email) if typed is None else typed
        tune = f"""<section class="panel" id="puesta-a-punto"><h2>Tu puesta a punto</h2>
<p>Para cosas pequeñas que te pasan a menudo en tus informes: tu IA las lee después de la guía de la plantilla, bajo un
apartado propio, y solo en tus informes. No cambian la plantilla: si algo la contradice, manda la plantilla. Para cambios
mayores, pídeselo abajo a quien gestiona las plantillas.</p>
<p class="meta">Por ejemplo: «Los nombres de producto son largos: en las gráficas usa barras horizontales» o «En las
tablas de tiendas, pon primero la columna Región».</p>
{guide_fold}
<form method="post" action="/informes/estilo/puesta-a-punto" class="style-form">{hidden}
<p class="tuneup-head" aria-hidden="true">## Puesta a punto de {escape(who.name or who.email)}</p>
<label for="mis-notas" class="sr">Tu puesta a punto, en Markdown</label>
<textarea id="mis-notas" name="notas" rows="8" maxlength="{drafts.NOTES_MAX_CHARS}" placeholder="- Una nota por línea.">{escape(text)}</textarea>
<div class="actions"><button class="primary">Guardar mi puesta a punto</button></div></form></section>"""
    ask = ""
    if level < plantillas.MANAGER:
        mine_requests = plantillas.requests(who.email)[:10]
        rows = "".join(
            f'<li><p>{escape(r["texto"])}</p><p class="meta">{when(r["fecha"])} · '
            + ('<span class="tag">Pendiente</span>' if r["estado"] == "abierta" else
               '<span class="tag good">Resuelta</span>' + (f' {escape(r.get("resuelta_por", ""))}: {escape(r["respuesta"])}' if r.get("respuesta") else ""))
            + "</p></li>" for r in mine_requests)
        ask = f"""<section class="panel" id="pedir"><h2>Pedir un cambio en la plantilla</h2>
<p>Si algo falla en todos tus informes o quieres un cambio en la plantilla, cuéntaselo a quien gestiona las plantillas
(los administradores y las personas con el permiso «{identity.FUNCTION_NAMES[identity.ROLE_STYLE]}»). Lo verán en
Informes → Estilo → Peticiones.</p>
<form method="post" action="/informes/estilo/pedir" class="style-form">{hidden}
<label for="peticion">Qué te pasa o qué quieres cambiar</label>
<textarea id="peticion" name="texto" rows="4" maxlength="{plantillas.REQUEST_MAX}" required
placeholder="Por ejemplo: en las tablas largas no se ve la cabecera al bajar."></textarea>
<div class="actions"><button>Enviar la petición</button></div></form>
{f'<h3>Tus peticiones</h3><ul class="requests">{rows}</ul>' if rows else ""}</section>"""
    else:
        waiting = plantillas.open_requests()
        ask = (f'<p class="notice">Hay {waiting} petición{"" if waiting == 1 else "es"} de cambio sin resolver. '
               f'<a href="/informes/estilo/peticiones">Verlas</a>.</p>' if waiting else "")
    body = f"""{ui.head("Estilo de mis informes", escape(LEVEL_TEXT[level]), "report")}
<style>{faces}</style>{ui.outcome(mensaje)}{ask if level == plantillas.MANAGER else ""}
{chooser}{tune or ("" if level >= 3 else guide_fold)}{ask if level < plantillas.MANAGER else ""}"""
    return style_page(request, "Estilo de mis informes", body, "mio", status)


@router.post("/elegir")
async def choose_template(request: Request):
    try:
        who = signed_in(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    template_id = (fields.get("plantilla") or [""])[0] or None
    try:
        await run_in_threadpool(plantillas.choose, who.email, who.roles, template_id)
    except plantillas.TemplateError as exc:
        return go("/informes/estilo", f"No se ha cambiado. {exc}")
    name = plantillas.info(template_id)["nombre"] if template_id else "la de la empresa"
    log.info("Style template chosen by %s: %s", who.email, template_id or "the company's")
    return go("/informes/estilo", f"Tus próximos informes usarán «{name}».")


@router.post("/puesta-a-punto")
async def save_tuneup(request: Request):
    try:
        who = signed_in(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    if plantillas.level(who.email, who.roles) < 3:
        return refused(request, HTTPException(403, "Un administrador no te ha dado permiso para escribir tu puesta a punto."))
    text = demoted((fields.get("notas") or [""])[0])
    try:
        await run_in_threadpool(drafts.save_personal_notes, who.email, text)
    except drafts.DraftError as exc:
        return my_style(request, f"No se ha guardado. {exc}", text, 400)
    except OSError as exc:
        log.warning("Cannot save a tune-up: %s", exc)
        return go("/informes/estilo", "No se ha guardado: no se puede escribir en el servidor.")
    log.info("Tune-up saved by %s (%d characters)", who.email, len(text.strip()))
    return go("/informes/estilo", "Guardada. Tu IA la tendrá en cuenta en tus próximos informes." if text.strip()
              else "Puesta a punto borrada.")


@router.post("/pedir")
async def ask_managers(request: Request):
    try:
        who = signed_in(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    try:
        await run_in_threadpool(plantillas.ask, who.email, who.name, (fields.get("texto") or [""])[0])
    except plantillas.TemplateError as exc:
        return go("/informes/estilo", f"No se ha enviado. {exc}")
    log.info("Style change requested by %s", who.email)
    return go("/informes/estilo", "Enviada. Quien gestiona las plantillas la verá en Informes → Estilo → Peticiones.")


@router.get("/peticiones", response_class=HTMLResponse)
def requests_page(request: Request, mensaje: str = ""):
    try:
        manager(request)
    except HTTPException as exc:
        return refused(request, exc)
    token = escape(csrf_token(request))
    items = plantillas.requests()
    names = {t["id"]: t["nombre"] for t in plantillas.all_templates()}

    def item(r: dict) -> str:
        who = escape(r.get("nombre") or r.get("de", ""))
        template = names.get(r.get("plantilla", ""), "")
        head = f'<p class="meta"><b>{who}</b> · {when(r["fecha"])}{f" · plantilla «{escape(template)}»" if template else ""}</p>'
        if r["estado"] != "abierta":
            reply = f": {escape(r['respuesta'])}" if r.get("respuesta") else ""
            done = f'<p class="meta"><span class="tag good">Resuelta</span> {escape(r.get("resuelta_por", ""))}{reply}</p>'
            return f'<li>{head}<p>{escape(r["texto"])}</p>{done}</li>'
        return f"""<li>{head}<p>{escape(r["texto"])}</p>
<form method="post" action="/informes/estilo/peticiones/{escape(r['id'])}" class="inline-form"><input type="hidden" name="csrf" value="{token}">
<label>Respuesta (la verá {who})<input type="text" name="respuesta" maxlength="{plantillas.REQUEST_MAX}"
placeholder="Por ejemplo: arreglado en la plantilla «Informes 2027»"></label>
<div class="actions"><button class="primary">Marcar como resuelta</button></div></form></li>"""

    open_items = [r for r in items if r["estado"] == "abierta"]
    closed = [r for r in items if r["estado"] != "abierta"][:30]
    body = f"""{ui.head("Peticiones de cambio", "Lo que piden las personas que escriben informes para la plantilla.", "report")}
{ui.outcome(mensaje)}
<section class="panel"><h2>Sin resolver</h2>{f'<ul class="requests">{"".join(map(item, open_items))}</ul>' if open_items else '<p class="meta">No hay ninguna.</p>'}</section>
{f'<section class="panel"><h2>Resueltas</h2><ul class="requests">{"".join(map(item, closed))}</ul></section>' if closed else ""}"""
    return style_page(request, "Peticiones de cambio", body, "peticiones")


@router.post("/peticiones/{request_id}")
async def answer_request(request_id: str, request: Request):
    try:
        who = manager(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    try:
        await run_in_threadpool(plantillas.answer, request_id, who.email, (fields.get("respuesta") or [""])[0])
    except plantillas.TemplateError as exc:
        return go("/informes/estilo/peticiones", str(exc))
    record(who.email, "Petición de estilo resuelta", request_id)
    return go("/informes/estilo/peticiones", "Marcada como resuelta.")


@router.get("/libertad", response_class=HTMLResponse)
def levels_page(request: Request, mensaje: str = ""):
    try:
        admin_only(request)
    except HTTPException as exc:
        return refused(request, exc)
    from . import access

    token = escape(csrf_token(request))
    data = plantillas.levels()
    try:
        users = dict(access.read_users())
    except access.PermissionsError:
        users = {}
    for name, account in access.load_local_accounts().items():
        users.setdefault(name, tuple(account.get("roles", ())))

    def select(name: str, value: int, label: str) -> str:
        return (f'<select name="{name}" aria-label="{escape(label, quote=True)}">'
                + "".join(f'<option value="{k}"{" selected" if k == value else ""}>{k}. {escape(v)}</option>' for k, v in plantillas.LEVELS.items())
                + "</select>")

    rows = ""
    for email, roles in sorted(users.items()):
        if plantillas.is_manager(roles):
            cell = f'<span class="tag good">4. Gestiona las plantillas</span>'
        elif identity.ROLE_AUTHOR not in roles:
            continue
        else:
            cell = select(f"p:{email}", data["personas"].get(email, data["por_defecto"]), email)
        rows += f"<tr><td>{escape(email)}</td><td>{cell}</td></tr>"
    templates = plantillas.all_templates()
    allowed = "".join(
        f'<label class="check"><input type="checkbox" name="elegible" value="{t["id"]}"'
        f'{" checked disabled" if t["en_uso"] else (" checked" if plantillas.choosable(t["id"]) else "")}> {escape(t["nombre"])}'
        f'{" (la de la empresa: siempre)" if t["en_uso"] else ""}</label>' for t in templates)
    options = plantillas.bar_options()
    bar = "".join(f'<label class="check"><input type="checkbox" name="barra" value="{key}"{" checked" if options[key] else ""}> '
                  f'{escape(text)}</label>' for key, text in plantillas.BAR_OPTIONS.items())
    body = f"""{ui.head("Quién puede qué con el estilo", "Cuánta libertad tiene cada persona que escribe informes.", "report")}
{ui.outcome(mensaje)}
<form method="post" action="/informes/estilo/libertad" class="style-form"><input type="hidden" name="csrf" value="{token}">
<section class="panel"><h2>Los niveles</h2>
<ol class="levels"><li><b>Usa la plantilla de la empresa</b>: la que está en uso, sin cambios.</li>
<li><b>Elige entre las plantillas permitidas</b>: las que marques abajo.</li>
<li><b>Elige plantilla y escribe su puesta a punto</b>: notas para su IA bajo un único apartado suyo, y puede pedir cambios
a los gestores.</li>
<li><b>Gestiona las plantillas</b>: las crea y las cambia. No se elige aquí: es el permiso de funcionalidad
«{identity.FUNCTION_NAMES[identity.ROLE_STYLE]}» de <a href="/admin/usuarios">Usuarios</a> (los administradores también lo pueden todo).</li></ol>
<label>Nivel de quien no tenga uno propio {select("por_defecto", data["por_defecto"], "Nivel por defecto")}</label></section>
<section class="panel"><h2>Cada persona</h2><p class="meta">Las que tienen el permiso «Crear informes» o gestionan las plantillas.</p>
{f'<div class="scroll"><table><tr><th>Persona</th><th>Nivel</th></tr>{rows}</table></div>' if rows else '<p class="meta">Todavía no hay nadie con ese permiso.</p>'}</section>
<section class="panel"><h2>Plantillas que se pueden elegir</h2><p class="meta">Para los niveles 2 y 3.</p><div class="checks">{allowed}</div></section>
<section class="panel" id="barra"><h2>Barra de configuración de Revisión</h2>
<p class="meta">Qué pueden cambiar los revisores en la barra «Configurar el informe» de la vista previa. Lo que no
marques no les sale y, si estaba guardado, se queda como estaba. Los informes publicados no tienen barra.</p>
<div class="checks">{bar}</div></section>
<div class="actions"><button class="primary">Guardar</button></div></form>"""
    return style_page(request, "Quién puede qué con el estilo", body, "libertad")


@router.post("/libertad")
async def save_levels(request: Request):
    try:
        who = admin_only(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    try:
        default = int((fields.get("por_defecto") or ["0"])[0])
        people = {key[2:]: int(values[0]) for key, values in fields.items() if key.startswith("p:") and values}
    except ValueError:
        return go("/informes/estilo/libertad", "No se ha guardado: elige un nivel de la lista.")
    chosen = set(fields.get("elegible") or [])
    try:
        await run_in_threadpool(plantillas.set_levels, default, people)
        await run_in_threadpool(plantillas.set_bar_options, set(fields.get("barra") or []))
        for template in plantillas.all_templates():
            if not template["en_uso"]:
                await run_in_threadpool(plantillas.set_choosable, template["id"], template["id"] in chosen)
    except plantillas.TemplateError as exc:
        return go("/informes/estilo/libertad", f"No se ha guardado. {exc}")
    record(who.email, "Libertad con las plantillas de estilo", f"por defecto {default}, {len(people)} personas")
    return go("/informes/estilo/libertad", "Guardado.")


@router.get("/mezclar", response_class=HTMLResponse)
def merge_page(request: Request, a: str = "", b: str = "", mensaje: str = ""):
    try:
        manager(request)
    except HTTPException as exc:
        return refused(request, exc)
    templates = plantillas.all_templates()
    names = {t["id"]: t["nombre"] for t in templates}

    def choose(field: str, chosen: str) -> str:
        return "".join(f'<option value="{t["id"]}"{" selected" if t["id"] == chosen else ""}>{escape(t["nombre"])}</option>'
                       for t in templates)

    pick = f"""<form method="get" action="/informes/estilo/mezclar" class="inline-form">
<label>Plantilla A<select name="a">{choose("a", a)}</select></label>
<label>Plantilla B<select name="b">{choose("b", b or (templates[1]["id"] if len(templates) > 1 else ""))}</select></label>
<div class="actions"><button class="primary">Comparar</button></div></form>"""
    steps = ""
    if a in names and b in names and a != b:
        token = escape(csrf_token(request))
        rows = ""
        for index, section in enumerate(plantillas.merge_plan(a, b)):
            title = section["titulo"] or "Introducción"
            options = [("a", "A", section["a"] is not None), ("b", "B", section["b"] is not None),
                       ("ambas", "Las dos", section["a"] is not None and section["b"] is not None), ("ninguna", "Ninguna", True)]
            default = "a" if section["a"] is not None else "b"
            radios = "".join(f'<label><input type="radio" name="s{index}" value="{value}"{" checked" if value == default else ""}'
                             f'{"" if enabled else " disabled"}> {label}</label>' for value, label, enabled in options)
            texts = "".join(f'<div><b>{side.upper()}</b>{render_markdown(escape(section[side], quote=False)) if section[side] else "<p class=meta>No tiene este apartado.</p>"}</div>'
                            for side in ("a", "b"))
            same = ' <span class="tag">Igual en las dos</span>' if section["a"] == section["b"] else ""
            rows += (f'<fieldset class="merge-row"><legend>{escape(title)}{same}</legend><div class="answers-inline">{radios}</div>'
                     f'{ui.fold("Ver los dos textos", f"<div class=merge-texts>{texts}</div>", name="book")}</fieldset>')
        brand_a, brand_b = brand_of(a), brand_of(b)
        parts = ""
        for part, label in (("colores", "Colores"), ("letra", "Tipo de letra"), ("logo", "Logo")):
            def show(brand: dict, template_id: str) -> str:
                if part == "colores":
                    return "".join(f'<i class="swatch" style="background:{c}"></i>' for c in brand["colores"])
                if part == "letra":
                    return escape(marca.FONTS[brand["letra"]][0])
                return (f'<img class="logo-mini" src="/informes/estilo/{template_id}/logo" alt="">' if brand["logo"] is not None
                        else "Sin logo")
            parts += (f'<fieldset class="merge-row"><legend>{label}</legend><div class="answers-inline">'
                      f'<label><input type="radio" name="{part}" value="a" checked> A: {show(brand_a, a)}</label>'
                      f'<label><input type="radio" name="{part}" value="b"> B: {show(brand_b, b)}</label></div></fieldset>')
        steps = f"""<form method="post" action="/informes/estilo/mezclar" class="merge-form">
<input type="hidden" name="csrf" value="{token}"><input type="hidden" name="a" value="{a}"><input type="hidden" name="b" value="{b}">
<h2>Guía de estilo, apartado por apartado</h2>
<p class="meta">A: «{escape(names[a])}» · B: «{escape(names[b])}». «Las dos» pone el texto de A y después el de B.</p>
{rows}<h2>Logo, colores y letra</h2>{parts}
<label>Nombre de la plantilla nueva<input type="text" name="nombre" required maxlength="{plantillas.NAME_MAX}"
value="{escape(f'{names[a]} + {names[b]}'[:plantillas.NAME_MAX], quote=True)}"></label>
{ui.outcome(mensaje)}
<div class="actions"><button class="primary">Crear la plantilla mezclada</button></div></form>"""
    elif a and a == b:
        steps = ui.notice("Elige dos plantillas distintas.")
    body = f"""<p class="meta"><a href="/informes/estilo/plantillas">Estilo de los informes</a></p>
{ui.head("Mezclar dos plantillas", "Elige qué coger de cada una. Se crea una plantilla nueva; las dos originales no cambian.", "report")}
{pick if len(templates) > 1 else ui.notice("Hacen falta al menos dos plantillas.")}{steps}"""
    return style_page(request, "Mezclar plantillas", body, "plantillas")


@router.post("/mezclar")
async def merge_templates(request: Request):
    try:
        who = manager(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    value = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    choices = {key: values[0] for key, values in fields.items() if key[:1] == "s" and key[1:].isdigit()}
    choices.update({part: value(part) for part in ("colores", "letra", "logo")})
    try:
        template_id = await run_in_threadpool(plantillas.merge, value("a"), value("b"), choices, value("nombre"), who.email)
    except (plantillas.TemplateError, marca.BrandError) as exc:
        return go(f"/informes/estilo/mezclar?a={quote(value('a'))}&b={quote(value('b'))}", f"No se ha creado. {exc}")
    record(who.email, "Plantillas de estilo mezcladas", value("nombre"))
    return go(f"/informes/estilo/{template_id}", "Plantilla mezclada creada. Revísala y guárdala; ponla en uso cuando te guste.")


# --- The editor -----------------------------------------------------------------------------------

EDITOR_SCRIPT = """<script>(()=>{
const form=document.getElementById('marca');if(!form)return;
const file=form.querySelector('#fichero-logo'),hidden=form.querySelector('input[name=logo]'),sample=document.getElementById('muestra');
const fontFile=form.querySelector('#fichero-letra'),fontHidden=form.querySelector('input[name=fichero_letra]'),font=form.querySelector('select[name=letra]');
const paint=()=>{form.querySelectorAll('input[type=color]').forEach((input,i)=>sample.style.setProperty('--c'+(i+1),input.value));};
const type=()=>{sample.style.fontFamily=font.selectedOptions[0].dataset.stack;form.querySelector('.own-font').hidden=font.value!=='propia';};
form.querySelectorAll('input[type=color]').forEach(input=>input.addEventListener('input',paint));
font.addEventListener('change',type);type();
const importer=document.getElementById('importar-guia'),guide=document.getElementById('guia'),said=document.getElementById('importada');
importer.addEventListener('change',()=>{const chosen=importer.files[0];if(!chosen)return;
  if(chosen.size>200000){said.textContent='El fichero es demasiado grande para una guía de estilo.';return;}
  chosen.text().then(text=>{if(text.length>guide.maxLength){said.textContent='La guía puede tener como mucho '+guide.maxLength+' caracteres; este fichero tiene '+text.length+'.';return;}
    guide.value=text.replace(/\\r\\n/g,'\\n');said.textContent='Importado «'+chosen.name+'». Revísalo y pulsa «Guardar» (o «Guardar como plantilla nueva»).';
    guide.focus();}).catch(()=>{said.textContent='No se ha podido leer el fichero.';});
  importer.value='';});
document.getElementById('cargar-ejemplo').addEventListener('click',()=>{
  if(guide.value.trim()&&!confirm('¿Sustituir el texto del cuadro por la guía de ejemplo de Datasofi? No se guarda hasta que pulses «Guardar».'))return;
  guide.value=document.getElementById('guia-ejemplo').value;said.textContent='Cargada la guía de ejemplo de Datasofi. Cámbiala a tu gusto y pulsa «Guardar».';guide.focus();});
file.addEventListener('change',()=>{const chosen=file.files[0];if(!chosen)return;const reader=new FileReader();
  reader.onload=()=>{hidden.value=reader.result;sample.querySelectorAll('img.logo').forEach(img=>{img.src=reader.result;img.hidden=false;});};
  reader.readAsDataURL(chosen);});
fontFile.addEventListener('change',()=>{const chosen=fontFile.files[0];if(!chosen)return;const reader=new FileReader();
  reader.onload=()=>{fontHidden.value=reader.result;new FontFace(font.querySelector('option[value=propia]').dataset.face,'url('+reader.result+')').load()
    .then(face=>{document.fonts.add(face);type();}).catch(()=>{});};
  reader.readAsDataURL(chosen);});
})();</script>"""


def editor(request: Request, template_id: str, message: str = "", typed: dict | None = None, status: int = 200) -> HTMLResponse:
    template, brand = plantillas.info(template_id), brand_of(template_id)
    typed = typed or {}
    get = lambda name, default: typed.get(name, default)  # noqa: E731
    token = escape(csrf_token(request))
    guide_text = get("guia", plantillas.guide(template_id))
    colours = "".join(f'<label class="colour"><input type="color" name="color{i + 1}" value="{escape(get(f"color{i + 1}", c).lower())}"> {escape(n)}</label>'
                      for i, (c, n) in enumerate(zip(brand["colores"], COLOUR_NAMES)))
    page_names = {"pagina": "Fondo de la página", "tarjeta": "Fondo de las tarjetas", "texto": "Texto"}
    page_colours = "".join(f'<label class="colour"><input type="color" name="{key}" value="{escape(get(key, brand["pagina"][key]).lower())}"> '
                           f'{escape(name)}</label>' for key, name in page_names.items())
    place = get("lugar", brand["lugar"])
    places = "".join(f'<label><input type="radio" name="lugar" value="{key}"{" checked" if key == place else ""}> {escape(text)}</label>'
                     for key, text in marca.PLACES.items())
    chosen_font = get("letra", brand["letra"])
    own_stack = f"'Empresa-{template_id}',Arial,sans-serif"
    fonts = "".join(f'<option value="{key}" data-stack="{escape(own_stack if key == "propia" else font_stack, quote=True)}"'
                    f'{f" data-face={chr(34)}Empresa-{template_id}{chr(34)}" if key == "propia" else ""}'
                    f'{" selected" if key == chosen_font else ""}>{escape(label)}</option>'
                    for key, (label, font_stack, _) in marca.FONTS.items())
    remove_logo = ('<label><input type="checkbox" name="quitar_logo" value="1"> Quitar el logo</label>'
                   if brand["logo"] is not None else "")
    use = ("" if template["en_uso"] else
           f'<form method="post" action="/informes/estilo/{template_id}/usar"><input type="hidden" name="csrf" value="{token}">'
           '<button>Usar en los informes</button></form>')
    versions = ""
    for version in plantillas.history(template_id):
        versions += (f'<li><div><b>{escape(version["nombre"])}</b> <span class="meta">guardada el {when(version["fecha"])}'
                     f'{" por " + escape(version["por"]) if version["por"] else ""}; cambiada el {when(version["hasta"])}</span>'
                     f'{ui.fold("Ver su guía", render_markdown(escape(version["guia"], quote=False)), name="book")}</div>'
                     f'<form method="post" action="/informes/estilo/{template_id}/recuperar"><input type="hidden" name="csrf" value="{token}">'
                     f'<input type="hidden" name="version" value="{version["version"]}"><button>Recuperar</button></form></li>')
    history = (f'<ul class="history">{versions}</ul>' if versions else
               '<p class="meta">Todavía no hay versiones anteriores: aparecen aquí cada vez que guardas.</p>')
    body = f"""<p class="meta"><a href="/informes/estilo/plantillas">Estilo de los informes</a></p>
{ui.head(template["nombre"], ("<b>En uso</b> en todos los informes." if template["en_uso"] else "Guardada, sin usar.")
         + f" Cambiada el {when(template['cambiada'])}" + (f" por {escape(template['por'])}." if template["por"] else "."), "report")}
<style>{font_face(template_id, brand)}</style>
<div class="actions"><button form="marca" name="accion" value="vista" formtarget="_blank">Guardar y ver la vista previa</button>{use}</div>
<div class="preview-note"><p><b>Qué muestra la vista previa.</b> Un informe de ejemplo, siempre el mismo y con datos inventados,
con el <b>logo, los colores y la letra</b> de esta plantilla. «Guardar y ver la vista previa» guarda primero lo que hayas
cambiado y la abre en otra pestaña.</p>
<p><b>Lo que dice la guía</b> (qué gráficas lleva, en qué orden, los textos, los números) no se ve aquí: solo lo aplica la IA
cuando escribe un informe. Para verlo, pon esta plantilla en uso con «Usar en los informes» y pide a tu IA, desde Sofibot,
un informe de prueba, por ejemplo: «Crea un borrador de informe de ventas siguiendo la guía de estilo». Revísalo en
<a href="/revision">Revisión</a> con «Generar vista previa»: se genera con los datos de verdad pero no se publica hasta que pulses «Publicar».</p></div>
<form method="post" action="/informes/estilo/{template_id}" id="marca" class="brand-form style-form">
<input type="hidden" name="csrf" value="{token}"><input type="hidden" name="logo" value=""><input type="hidden" name="fichero_letra" value="">
<label>Nombre de la plantilla<input type="text" name="plantilla" required maxlength="{plantillas.NAME_MAX}" value="{escape(get('plantilla', template['nombre']), quote=True)}"></label>
<section class="panel" id="marca-empresa"><h2>Logo, colores y letra</h2>
<p>Sofibot los pone solo en los informes, en la página y en el Excel: no hace falta pedírselo a la IA.</p>
<div class="split"><div>
<label>Nombre de la empresa<input type="text" name="empresa" maxlength="80" value="{escape(get('empresa', brand['nombre']), quote=True)}" placeholder="El nombre que se lee si el logo no carga"></label>
<label>Logo (PNG o JPG, hasta {marca.LOGO_MAX_BYTES // 1000} KB; mejor con fondo transparente)<input type="file" id="fichero-logo" accept="image/png,image/jpeg"></label>
{remove_logo}
<fieldset><legend>Dónde va el logo</legend>{places}</fieldset>
<label>Tipo de letra<select name="letra">{fonts}</select></label>
<div class="own-font"><label>Fichero de la letra de la empresa (.woff2, .woff, .ttf u .otf, hasta {marca.FONT_MAX_BYTES // 1000} KB)
<input type="file" id="fichero-letra" accept=".woff2,.woff,.ttf,.otf"></label>
<p class="meta">{"Ya hay una guardada. " if brand["fichero_letra"] else ""}Va dentro de cada informe para que se vea igual en
cualquier ordenador: usad una letra cuya licencia lo permita. En el Excel se usa Arial.</p></div>
<fieldset><legend>Colores, en el orden en que se usan en las gráficas</legend>{colours}</fieldset>
<fieldset><legend>La página</legend>{page_colours}<p class="meta">Con tarjetas oscuras el informe es oscuro: elige un texto
claro. Si el texto no se lee sobre las tarjetas, no se guarda.</p></fieldset>
</div><div>{sample(template_id, brand, id="muestra")}</div></div></section>
<section class="panel" id="guia-estilo"><h2>Guía de estilo</h2>
<div class="split"><div>
<p>Son las <b>instrucciones para la IA</b>: todo lo que escribas en el cuadro lo lee, tal cual, cada vez que escribe un
informe con esta plantilla. Escríbelas como se las darías a una persona: «Pon primero los indicadores», «Importes sin
decimales». Lo que sea para vosotros (dudas, notas internas) no lo pongas aquí.</p>
<ul class="meta"><li>En <b>Markdown</b>: <code>##</code> para cada apartado, <code>-</code> para las listas y <code>**negrita**</code>.
Los apartados <code>##</code> son los que se pueden escoger al mezclar plantillas.</li>
<li>El logo, los colores y la letra no se piden aquí: se eligen arriba y Sofibot los pone solo.</li>
<li>Las reglas de Sofibot sobre los datos (meses completos, ratios con totales, sin datos inventados) se aplican
siempre, diga lo que diga la guía. No pongas datos de la empresa: la lee la IA.</li>
<li>La plantilla de Datasofi es un ejemplo completo: cambia, quita o añade apartados a vuestro gusto.</li></ul>
<div class="import-guide"><label class="button" for="importar-guia">Importar un fichero Markdown…</label>
<input type="file" id="importar-guia" accept=".md,.markdown,.txt,text/markdown,text/plain" hidden>
<button type="button" id="cargar-ejemplo">Cargar la guía de ejemplo de Datasofi</button>
<textarea id="guia-ejemplo" hidden aria-hidden="true">{escape(plantillas.datasofi_guide())}</textarea>
<span class="meta" id="importada" role="status">Sustituye el texto de abajo; no se guarda hasta que pulses «Guardar».</span></div>
<label for="guia" class="sr">Guía de estilo en Markdown</label>
<textarea id="guia" name="guia" rows="26" spellcheck="true" maxlength="{plantillas.GUIDE_MAX_CHARS}">{escape(guide_text)}</textarea>
</div><div><h3>Así la lee la IA</h3><div class="doc style-preview">{render_markdown(escape(plantillas.guide(template_id), quote=False))}</div>
{ui.fold("Qué se puede pedir y qué no", """<ul><li><b>Sí:</b> textos y nombres, qué indicadores, gráficas y tablas lleva la
página y en qué orden, formato de los números, hojas del Excel.</li>
<li><b>Logo, colores y letra:</b> se eligen arriba y Sofibot los pone solo.</li>
<li><b>No:</b> el diseño de la cabecera: lo pone Sofibot. Si la guía lo pide, la IA avisa.</li>
<li>Las reglas sobre los datos (meses completos, ratios con totales, sin datos inventados) se aplican siempre.</li></ul>""", name="info")}
</div></div></section>
{ui.outcome(message)}
<div class="actions"><button class="primary" name="accion" value="guardar">Guardar</button>
<button name="accion" value="nueva">Guardar como plantilla nueva</button>
<button name="accion" value="vista" formtarget="_blank">Guardar y ver la vista previa</button></div></form>
<section class="panel" id="historial"><h2>Historial</h2>
<p class="meta">Cada vez que guardas, la versión anterior queda aquí. Recuperar una no borra nada: la actual pasa al historial.</p>
{history}</section>{EDITOR_SCRIPT}"""
    return style_page(request, template["nombre"], body, "plantillas", status)


@router.get("/{template_id}", response_class=HTMLResponse)
def editor_page(template_id: str, request: Request, mensaje: str = ""):
    try:
        manager(request)
    except HTTPException as exc:
        return refused(request, exc)
    if not plantillas.exists(template_id):
        return refused(request, HTTPException(404, "Esa plantilla no existe."))
    if plantillas.fixed(template_id):
        return go("/informes/estilo/plantillas", "Esta plantilla viene con Sofibot y no se puede cambiar: pulsa «Duplicar» y cambia la copia.")
    return editor(request, template_id, mensaje)


def decoded(data_url: str, wrong: str) -> bytes:
    """The bytes of a file the page read as a data: URL (no multipart forms in the portal)."""
    header, _, encoded = data_url.partition(",")
    if not header.startswith("data:") or ";base64" not in header:
        raise marca.BrandError(wrong)
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise marca.BrandError(wrong) from exc


@router.post("/{template_id}")
async def save_template(template_id: str, request: Request):
    try:
        who = manager(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    if not plantillas.exists(template_id):
        return refused(request, HTTPException(404, "Esa plantilla no existe."))
    if plantillas.fixed(template_id):
        return go("/informes/estilo/plantillas", "Esta plantilla viene con Sofibot y no se puede cambiar: pulsa «Duplicar» y cambia la copia.")
    value = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    logo_wrong, font_wrong = "El logo tiene que ser una imagen PNG o JPG", "La letra tiene que ser un fichero .woff2, .woff, .ttf u .otf"

    def brand_change() -> None:
        if value("fichero_letra"):
            marca.save_font(decoded(value("fichero_letra"), font_wrong))
        elif value("letra") == "propia" and marca.font_file() is None:
            raise marca.BrandError("Para usar la letra de la empresa, sube su fichero")
        page = {key: value(key) for key in marca.PAGE} if all(value(key) for key in marca.PAGE) else None
        marca.save(value("empresa"), value("lugar"), [value(f"color{i}") for i in range(1, 5)], value("letra") or "roboto", page)
        if value("logo"):
            if not value("logo").startswith("data:image/"):
                raise marca.BrandError(logo_wrong)
            marca.save_logo(decoded(value("logo"), logo_wrong))
        elif value("quitar_logo"):
            marca.remove_logo()

    name = value("plantilla")
    try:
        if value("accion") == "nueva":
            if name.strip() == plantillas.info(template_id)["nombre"]:
                name = f"{name.strip()} (nueva)"
            saved = await run_in_threadpool(plantillas.save_as_new, template_id, who.email, name, value("guia"), brand_change)
            message = f"Guardada como plantilla nueva, «{name}». La original no ha cambiado."
        else:
            await run_in_threadpool(plantillas.save, template_id, who.email, name, value("guia"), brand_change)
            saved = template_id
            message = ("Guardada. Los informes la tendrán la próxima vez que se generen." if plantillas.info(saved)["en_uso"]
                       else "Guardada. No está en uso: pulsa «Usar en los informes» cuando quieras aplicarla.")
    except (plantillas.TemplateError, marca.BrandError) as exc:
        typed = {key: values[0] for key, values in fields.items() if key not in ("logo", "fichero_letra", "csrf")}
        return editor(request, template_id, f"No se ha guardado. {exc}", typed, 400)
    except OSError as exc:
        log.warning("Cannot save the style template: %s", exc)
        return editor(request, template_id, "No se ha guardado: no se puede escribir en la carpeta reports/ del servidor.", status=500)
    record(who.email, "Plantilla de estilo guardada", name)
    if value("accion") == "vista":  # opened in another tab: show the preview of what was just saved
        return RedirectResponse(f"/informes/estilo/{saved}/vista-previa/", 303)
    return go(f"/informes/estilo/{saved}", message)


@router.post("/{template_id}/recuperar")
async def restore_version(template_id: str, request: Request):
    try:
        who = manager(request)
        fields = await posted(request)
        await run_in_threadpool(plantillas.restore, template_id, (fields.get("version") or [""])[0], who.email)
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError as exc:
        return go(f"/informes/estilo/{template_id}", f"No se ha recuperado. {exc}")
    record(who.email, "Versión de plantilla de estilo recuperada", plantillas.info(template_id)["nombre"])
    return go(f"/informes/estilo/{template_id}", "Versión recuperada. La que había antes está en el historial.")


# --- Files: logo, font and preview ----------------------------------------------------------------

@router.get("/{template_id}/logo")
def logo_file(template_id: str, request: Request):
    try:
        manager(request)
        path = brand_of(template_id)["logo"]
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError:
        path = None
    if path is None:
        return refused(request, HTTPException(404, "Esta plantilla no tiene logo."))
    return FileResponse(path, media_type="image/png" if path.suffix == ".png" else "image/jpeg")


@router.get("/{template_id}/letra")
def font_file(template_id: str, request: Request):
    try:
        manager(request)
        path = brand_of(template_id)["fichero_letra"]
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError:
        path = None
    if path is None:
        return refused(request, HTTPException(404, "Esta plantilla no tiene letra propia."))
    return FileResponse(path, media_type=FONT_KINDS.get(path.suffix, "application/octet-stream"))


@router.get("/{template_id}/vista-previa")
def preview_root(template_id: str):
    return RedirectResponse(f"/informes/estilo/{template_id}/vista-previa/", 307)


@router.get("/{template_id}/vista-previa/{name:path}")
async def preview_file(template_id: str, name: str, request: Request):
    """The sample report of a template, built the first time it is asked for after each change."""
    try:
        manager(request)
    except HTTPException as exc:
        return refused(request, exc)
    if not plantillas.exists(template_id):
        return refused(request, HTTPException(404, "Esa plantilla no existe."))
    try:
        index = await run_in_threadpool(plantillas.preview, template_id)
    except OSError as exc:
        log.warning("Cannot build the style preview: %s", exc)
        return refused(request, HTTPException(500, "No se ha podido preparar la vista previa."))
    output = index.parent.resolve()
    path = (output / (name or "index.html")).resolve()
    if not path.is_relative_to(output) or not path.is_file():
        return refused(request, HTTPException(404, "No existe."))
    return FileResponse(path, headers={"Cache-Control": "no-store"})
