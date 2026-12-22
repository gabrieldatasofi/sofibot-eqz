"""Administración → Estilo de los informes: the style templates (plantillas.py).

The list (one in use), the editor (guide, logo, colours, font; save, save as new, history), a sample
report with invented data for each template, and merging two templates into a new one.
"""
from __future__ import annotations

import base64
from datetime import datetime
from html import escape
import logging
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import marca, plantillas, ui
from .admin import admin_page, administrator, csrf_token, posted, record, refused, render_markdown

log = logging.getLogger("sofibot")
router = APIRouter(prefix="/admin/estilo")
COLOUR_NAMES = ("Principal (barra, cabecera y tablas)", "Segundo", "Tercero", "Cuarto")
FONT_KINDS = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf"}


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
    return (f"@font-face{{font-family:'Empresa-{template_id}';src:url('/admin/estilo/{template_id}/letra')}}")


def stack(template_id: str, brand: dict) -> str:
    if brand["letra"] == "propia":
        return f"'Empresa-{template_id}',Arial,sans-serif"
    return marca.FONTS[brand["letra"]][1]


def sample(template_id: str, brand: dict, title: str = "Ventas por tienda", id: str = "") -> str:
    """A small picture of a report in the template's brand: bar, header and the four colours."""
    style = ";".join(f"--c{i + 1}:{c}" for i, c in enumerate(brand["colores"])) + f";font-family:{stack(template_id, brand)}"
    logo = (f'<img class="logo" src="/admin/estilo/{template_id}/logo?v={brand["logo"].stat().st_mtime_ns}" alt="">'
            if brand["logo"] is not None else '<img class="logo" alt="" hidden>')
    return f"""<div class="brand-sample"{f' id="{id}"' if id else ""} style="{escape(style, quote=True)}" aria-hidden="true">
<div class="sample-bar"><span class="sample-logo">{logo}</span><span>Sofibot <b>Reports</b></span></div>
<div class="sample-head"><b>{escape(title)}</b><span>01/2026 – 12/2026</span></div>
<div class="sample-bars"><i style="height:80%;background:var(--c1)"></i><i style="height:55%;background:var(--c2)"></i>
<i style="height:65%;background:var(--c3)"></i><i style="height:40%;background:var(--c4)"></i></div></div>"""


# --- The list -------------------------------------------------------------------------------------

@router.get("", response_class=HTMLResponse)
def templates_page(request: Request, mensaje: str = ""):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    try:
        plantillas.ensure()
    except OSError as exc:
        log.warning("Cannot create the first style template: %s", exc)
        return refused(request, HTTPException(500, "No se puede escribir en la carpeta reports/ del servidor."))
    token = escape(csrf_token(request))
    templates = plantillas.all_templates()
    faces, cards = "", ""
    for template in templates:
        template_id, brand = template["id"], brand_of(template["id"])
        faces += font_face(template_id, brand)
        hidden = f'<input type="hidden" name="csrf" value="{token}">'
        use = ("" if template["en_uso"] else
               f'<form method="post" action="/admin/estilo/{template_id}/usar">{hidden}<button class="primary">Usar en los informes</button></form>')
        delete = ("" if template["en_uso"] else
                  f'<form method="post" action="/admin/estilo/{template_id}/borrar" onsubmit="return confirm(&quot;¿Borrar la '
                  f'plantilla «{escape(template["nombre"], quote=True)}» y su historial?&quot;)">{hidden}<button class="link danger">Borrar</button></form>')
        changed = f"Cambiada el {when(template['cambiada'])}" + (f" por {escape(template['por'])}" if template["por"] else "")
        cards += f"""<article class="template-card{' in-use' if template['en_uso'] else ''}">
{sample(template_id, brand, template["nombre"])}
<div class="template-body"><h3>{escape(template["nombre"])}{' <span class="tag good">En uso</span>' if template["en_uso"] else ""}</h3>
<p class="meta">{changed}</p>
<div class="actions"><a class="button" href="/admin/estilo/{template_id}">Editar</a>
<a class="button" href="/admin/estilo/{template_id}/vista-previa/" target="_blank" rel="noopener">Vista previa</a>
<form method="post" action="/admin/estilo/nueva">{hidden}<input type="hidden" name="desde" value="{template_id}">
<input type="hidden" name="nombre" value="Copia de {escape(template['nombre'], quote=True)}"><button>Duplicar</button></form>
{use}{delete}</div></div></article>"""
    options = '<option value="">La plantilla de Datasofi</option>' + "".join(
        f'<option value="{t["id"]}">Una copia de «{escape(t["nombre"])}»</option>' for t in templates)
    merge = ('<a class="button" href="/admin/estilo/mezclar">Mezclar dos plantillas</a>' if len(templates) > 1 else "")
    body = f"""{ui.head("Estilo de los informes", "Plantillas con el logo, los colores, la letra y la guía de estilo de los informes de la empresa.", "report")}
<style>{faces}</style>
<p>La plantilla <b>en uso</b> es la que se aplica a todos los informes: Sofibot pone su logo, sus colores y su letra, y la IA
sigue su guía de estilo. Las demás quedan guardadas para probar ideas o volver a ellas. Los informes ya publicados cambian
la próxima vez que se generen.</p>
{ui.outcome(mensaje)}
{f'<div class="actions">{merge}</div>' if merge else ""}
<section class="template-grid">{cards}</section>
<section class="panel" id="nueva"><h2>Crear una plantilla nueva</h2>
<form method="post" action="/admin/estilo/nueva" class="inline-form"><input type="hidden" name="csrf" value="{token}">
<label>Nombre<input type="text" name="nombre" maxlength="{plantillas.NAME_MAX}" required placeholder="Por ejemplo, Informes 2027"></label>
<label>Empezar desde<select name="desde">{options}</select></label>
<div class="actions"><button class="primary">Crear y editar</button></div></form></section>
{ui.fold("Cómo funcionan las plantillas", """<ul><li><b>Editar</b> una plantilla y <b>Guardar</b> la sobrescribe; la versión
anterior queda en su <b>historial</b> y se puede recuperar. <b>Guardar como plantilla nueva</b> deja la original como estaba.</li>
<li><b>Vista previa</b>: un informe de ejemplo con datos inventados en el estilo de la plantilla (logo, colores y letra).
La guía de estilo no se ve en ella: la aplica la IA cuando escribe un informe. Para verla, pon la plantilla en uso y pide a
tu IA un informe de prueba; revísalo en Revisión sin publicarlo.</li>
<li><b>Mezclar dos plantillas</b>: eliges, apartado por apartado, qué coger de cada una. El resultado es una plantilla nueva.</li>
<li>Cada autor puede añadir sus propias notas en <b>Tu perfil → Mis notas para los informes</b>. Se suman a la plantilla en
uso y no la cambian.</li></ul>""", name="info")}"""
    return admin_page(request, "Estilo de los informes", body, "estilo")


@router.post("/nueva")
async def new_template(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    name, source = (fields.get("nombre") or [""])[0], (fields.get("desde") or [""])[0] or None
    try:
        template_id = await run_in_threadpool(plantillas.create, name, who.email, source)
    except plantillas.TemplateError as exc:
        return go("/admin/estilo", f"No se ha creado. {exc}")
    record(who.email, "Plantilla de estilo creada", name)
    return go(f"/admin/estilo/{template_id}", "Plantilla creada. Cámbiala y guárdala.")


@router.post("/{template_id}/usar")
async def use_template(template_id: str, request: Request):
    try:
        who = administrator(request)
        await posted(request)
        name = plantillas.info(template_id)["nombre"]
        await run_in_threadpool(plantillas.use, template_id)
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError as exc:
        return go("/admin/estilo", f"No se ha cambiado. {exc}")
    record(who.email, "Plantilla de estilo en uso", name)
    return go("/admin/estilo", f"Ahora los informes usan «{name}». Los publicados cambian la próxima vez que se generen.")


@router.post("/{template_id}/borrar")
async def delete_template(template_id: str, request: Request):
    try:
        who = administrator(request)
        await posted(request)
        name = plantillas.info(template_id)["nombre"]
        await run_in_threadpool(plantillas.delete, template_id)
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError as exc:
        return go("/admin/estilo", f"No se ha borrado. {exc}")
    record(who.email, "Plantilla de estilo borrada", name)
    return go("/admin/estilo", f"Plantilla «{name}» borrada.")


# --- Merge ----------------------------------------------------------------------------------------

@router.get("/mezclar", response_class=HTMLResponse)
def merge_page(request: Request, a: str = "", b: str = "", mensaje: str = ""):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    templates = plantillas.all_templates()
    names = {t["id"]: t["nombre"] for t in templates}

    def choose(field: str, chosen: str) -> str:
        return "".join(f'<option value="{t["id"]}"{" selected" if t["id"] == chosen else ""}>{escape(t["nombre"])}</option>'
                       for t in templates)

    pick = f"""<form method="get" action="/admin/estilo/mezclar" class="inline-form">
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
                return (f'<img class="logo-mini" src="/admin/estilo/{template_id}/logo" alt="">' if brand["logo"] is not None
                        else "Sin logo")
            parts += (f'<fieldset class="merge-row"><legend>{label}</legend><div class="answers-inline">'
                      f'<label><input type="radio" name="{part}" value="a" checked> A: {show(brand_a, a)}</label>'
                      f'<label><input type="radio" name="{part}" value="b"> B: {show(brand_b, b)}</label></div></fieldset>')
        steps = f"""<form method="post" action="/admin/estilo/mezclar" class="merge-form">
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
    body = f"""<p class="meta"><a href="/admin/estilo">Estilo de los informes</a></p>
{ui.head("Mezclar dos plantillas", "Elige qué coger de cada una. Se crea una plantilla nueva; las dos originales no cambian.", "report")}
{pick if len(templates) > 1 else ui.notice("Hacen falta al menos dos plantillas.")}{steps}"""
    return admin_page(request, "Mezclar plantillas", body, "estilo")


@router.post("/mezclar")
async def merge_templates(request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    value = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    choices = {key: values[0] for key, values in fields.items() if key[:1] == "s" and key[1:].isdigit()}
    choices.update({part: value(part) for part in ("colores", "letra", "logo")})
    try:
        template_id = await run_in_threadpool(plantillas.merge, value("a"), value("b"), choices, value("nombre"), who.email)
    except (plantillas.TemplateError, marca.BrandError) as exc:
        return go(f"/admin/estilo/mezclar?a={quote(value('a'))}&b={quote(value('b'))}", f"No se ha creado. {exc}")
    record(who.email, "Plantillas de estilo mezcladas", value("nombre"))
    return go(f"/admin/estilo/{template_id}", "Plantilla mezclada creada. Revísala y guárdala; ponla en uso cuando te guste.")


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
           f'<form method="post" action="/admin/estilo/{template_id}/usar"><input type="hidden" name="csrf" value="{token}">'
           '<button>Usar en los informes</button></form>')
    versions = ""
    for version in plantillas.history(template_id):
        versions += (f'<li><div><b>{escape(version["nombre"])}</b> <span class="meta">guardada el {when(version["fecha"])}'
                     f'{" por " + escape(version["por"]) if version["por"] else ""}; cambiada el {when(version["hasta"])}</span>'
                     f'{ui.fold("Ver su guía", render_markdown(escape(version["guia"], quote=False)), name="book")}</div>'
                     f'<form method="post" action="/admin/estilo/{template_id}/recuperar"><input type="hidden" name="csrf" value="{token}">'
                     f'<input type="hidden" name="version" value="{version["version"]}"><button>Recuperar</button></form></li>')
    history = (f'<ul class="history">{versions}</ul>' if versions else
               '<p class="meta">Todavía no hay versiones anteriores: aparecen aquí cada vez que guardas.</p>')
    body = f"""<p class="meta"><a href="/admin/estilo">Estilo de los informes</a></p>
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
<form method="post" action="/admin/estilo/{template_id}" id="marca" class="brand-form style-form">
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
</div><div>{sample(template_id, brand, id="muestra")}</div></div></section>
<section class="panel" id="guia-estilo"><h2>Guía de estilo</h2>
<div class="split"><div>
<p>La IA la lee cada vez que escribe un informe y la sigue: textos, orden de la página, números y Excel. Se escribe en
<b>Markdown</b>: <code>##</code> para cada apartado, <code>-</code> para las listas y <code>**negrita**</code>.</p>
<div class="import-guide"><label class="button" for="importar-guia">Importar un fichero Markdown…</label>
<input type="file" id="importar-guia" accept=".md,.markdown,.txt,text/markdown,text/plain" hidden>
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
    return admin_page(request, template["nombre"], body, "estilo", status)


@router.get("/{template_id}", response_class=HTMLResponse)
def editor_page(template_id: str, request: Request, mensaje: str = ""):
    try:
        administrator(request)
    except HTTPException as exc:
        return refused(request, exc)
    if not plantillas.exists(template_id):
        return refused(request, HTTPException(404, "Esa plantilla no existe."))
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
        who = administrator(request)
        fields = await posted(request)
    except HTTPException as exc:
        return refused(request, exc)
    if not plantillas.exists(template_id):
        return refused(request, HTTPException(404, "Esa plantilla no existe."))
    value = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    logo_wrong, font_wrong = "El logo tiene que ser una imagen PNG o JPG", "La letra tiene que ser un fichero .woff2, .woff, .ttf u .otf"

    def brand_change() -> None:
        if value("fichero_letra"):
            marca.save_font(decoded(value("fichero_letra"), font_wrong))
        elif value("letra") == "propia" and marca.font_file() is None:
            raise marca.BrandError("Para usar la letra de la empresa, sube su fichero")
        marca.save(value("empresa"), value("lugar"), [value(f"color{i}") for i in range(1, 5)], value("letra") or "roboto")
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
        return RedirectResponse(f"/admin/estilo/{saved}/vista-previa/", 303)
    return go(f"/admin/estilo/{saved}", message)


@router.post("/{template_id}/recuperar")
async def restore_version(template_id: str, request: Request):
    try:
        who = administrator(request)
        fields = await posted(request)
        await run_in_threadpool(plantillas.restore, template_id, (fields.get("version") or [""])[0], who.email)
    except HTTPException as exc:
        return refused(request, exc)
    except plantillas.TemplateError as exc:
        return go(f"/admin/estilo/{template_id}", f"No se ha recuperado. {exc}")
    record(who.email, "Versión de plantilla de estilo recuperada", plantillas.info(template_id)["nombre"])
    return go(f"/admin/estilo/{template_id}", "Versión recuperada. La que había antes está en el historial.")


# --- Files: logo, font and preview ----------------------------------------------------------------

@router.get("/{template_id}/logo")
def logo_file(template_id: str, request: Request):
    try:
        administrator(request)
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
        administrator(request)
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
    return RedirectResponse(f"/admin/estilo/{template_id}/vista-previa/", 307)


@router.get("/{template_id}/vista-previa/{name:path}")
async def preview_file(template_id: str, name: str, request: Request):
    """The sample report of a template, built the first time it is asked for after each change."""
    try:
        administrator(request)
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
