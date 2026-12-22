"""Report style templates (Administración → Estilo de los informes).

A template is the style guide the AI follows (guia.md) plus the brand Sofibot applies by itself
(marca.json, logo, font: marca.py). There can be many; one is in use. Every save keeps the previous
version in its history. In reports/.plantillas/<id>/: no data and nothing secret.

    reports/.plantillas/activa.txt          the id of the template in use
    reports/.plantillas/<id>/plantilla.json name, who and when
    reports/.plantillas/<id>/guia.md, marca.json, esquema.json, logo.*, letra.*
The settings (marca.json and esquema.json) are shown and edited together as a block at the top of the guide
in the editor (ajustes.py); guia.md keeps only the free text.
    reports/.plantillas/<id>/historial/<when>/   earlier versions (the same files)
    reports/.plantillas/<id>/vista-previa/  a sample report with invented data
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import threading

from . import ajustes, config

ID = re.compile(r"[a-z0-9]{10}")
VERSION = re.compile(r"\d{8}T\d{12}")
FILES = ("plantilla.json", "guia.md", "marca.json", "esquema.json")
HISTORY_KEEP = 30
NAME_MAX = 80
GUIDE_MAX_CHARS = 20_000
TEMPLATE = Path(__file__).resolve().parent / "guia_de_estilo.md"
# Datasofi's template: always there, never changed (its guide and brand come with Sofibot, so they are
# the current ones after an update). It can be duplicated, put in use, and hidden from the company.
DATASOFI = "datasofi00"
DATASOFI_NAME = "Plantilla de Datasofi"
# Templates that come with Sofibot, like Datasofi's: fixed, their guide and brand are Sofibot's (current after
# an update). id -> name, guide file next to this module, brand (marca.json) or None for Datasofi's defaults
BUILT_IN = {
    DATASOFI: (DATASOFI_NAME, "guia_de_estilo.md", None),
    "panelclaro": ("Cuadro de mando claro", "guia_cuadro_claro.md",
                   {"nombre": "", "lugar": "barra", "colores": ["#5B4BC4", "#3CC1B4", "#3D8BFD", "#F2A33A"], "letra": "roboto",
                    "pagina": "#EEF1F7", "tarjeta": "#FFFFFF", "texto": "#1F2A44"}),
    "panelnoche": ("Cuadro de mando oscuro", "guia_cuadro_oscuro.md",
                   {"nombre": "", "lugar": "barra", "colores": ["#F5B83D", "#4EA8F2", "#43C6AC", "#EF6F6C"], "letra": "roboto",
                    "pagina": "#18213A", "tarjeta": "#222D4A", "texto": "#E8ECF5"}),
}
BUILT_IN_LAYOUTS = {DATASOFI: ajustes.DATASOFI, "panelclaro": ajustes.DASHBOARD, "panelnoche": ajustes.DASHBOARD}
_lock = threading.RLock()


class TemplateError(ValueError):
    pass


def root() -> Path:
    return config.REPORTS_DIR / ".plantillas"


def folder(template_id: str) -> Path:
    if not ID.fullmatch(template_id or ""):
        raise TemplateError("Esa plantilla no existe")
    return root() / template_id


def exists(template_id: str) -> bool:
    return bool(ID.fullmatch(template_id or "")) and (root() / template_id / "plantilla.json").is_file()


def active_id() -> str | None:
    try:
        template_id = (root() / "activa.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return template_id if exists(template_id) else None


def active_folder() -> Path:
    """The folder of the template in use; without one, a folder that does not exist (Datasofi's defaults)."""
    template_id = active_id()
    return root() / template_id if template_id else root() / "ninguna"


def datasofi_guide() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def info(template_id: str) -> dict:
    place = folder(template_id)
    try:
        data = json.loads((place / "plantilla.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TemplateError("Esa plantilla no existe") from exc
    return {"id": template_id, "nombre": str(data.get("nombre") or "Sin nombre")[:NAME_MAX],
            "cambiada": data.get("cambiada", ""), "por": data.get("por", ""), "en_uso": template_id == active_id(),
            "fija": fixed(template_id), "oculta": bool(data.get("oculta"))}


def fixed(template_id: str) -> bool:
    return template_id in BUILT_IN


def built_in_guide(template_id: str) -> str:
    return (TEMPLATE.parent / BUILT_IN[template_id][1]).read_text(encoding="utf-8")


def _refuse_fixed(template_id: str) -> None:
    if fixed(template_id):
        raise TemplateError("Esta plantilla viene con Sofibot y no se puede cambiar: duplícala y cambia la copia")


def hidden(template_id: str) -> bool:
    try:
        return info(template_id)["oculta"]
    except TemplateError:
        return False


def set_hidden(template_id: str, value: bool) -> None:
    """Hide (or show again) a template from the people who do not manage templates."""
    with _lock:
        if value and template_id == active_id():
            raise TemplateError("Es la plantilla en uso: pon otra en uso antes de ocultarla")
        path = folder(template_id) / "plantilla.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["oculta"] = bool(value)
        _write(path, json.dumps(data, ensure_ascii=False, indent=2))


def guide(template_id: str) -> str:
    if fixed(template_id):
        return built_in_guide(template_id)
    try:
        text = (folder(template_id) / "guia.md").read_text(encoding="utf-8")
    except OSError:
        return datasofi_guide()
    return text if text.strip() else datasofi_guide()


def active_guide() -> tuple[str, str]:
    """(the guide in use, the template's name); Datasofi's guide and "" without one."""
    template_id = active_id()
    if template_id is None:
        return datasofi_guide(), ""
    return guide(template_id), info(template_id)["nombre"]


def all_templates() -> list[dict]:
    """In use first, then Datasofi's, then by name."""
    if not root().is_dir():
        return []
    found = [info(p.name) for p in root().iterdir() if exists(p.name)]
    return sorted(found, key=lambda t: (not t["en_uso"], not t["fija"], t["nombre"].casefold()))


def _check_name(name: str) -> str:
    name = " ".join((name or "").split())[:NAME_MAX]
    if not name:
        raise TemplateError("Ponle un nombre a la plantilla")
    return name


def _check_guide(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").strip()
    if len(text) > GUIDE_MAX_CHARS:
        raise TemplateError(f"La guía puede tener como mucho {GUIDE_MAX_CHARS} caracteres")
    return (text or datasofi_guide().strip()) + "\n"


def _brand_files(place: Path) -> list[Path]:
    return [p for p in place.glob("logo.*") if not p.name.endswith(".tmp")] + \
           [p for p in place.glob("letra.*") if not p.name.endswith(".tmp")]


def _copy_state(source: Path, target: Path) -> None:
    """The template's own files (not its history or preview) from one folder to another."""
    target.mkdir(parents=True, exist_ok=True)
    for old in _brand_files(target):
        old.unlink()
    for name in FILES:
        if (source / name).is_file():
            shutil.copy2(source / name, target / name)
        else:
            (target / name).unlink(missing_ok=True)
    for path in _brand_files(source):
        shutil.copy2(path, target / path.name)


def create(name: str, who: str, source: str | None = None) -> str:
    """A new template: a copy of another one, or Datasofi's (source None). In use if it is the first."""
    with _lock:
        name = _check_name(name)
        template_id = secrets.token_hex(5)
        place = root() / template_id
        if source:
            if not exists(source):
                raise TemplateError("Esa plantilla no existe")
            _copy_state(folder(source), place)
            if fixed(source):  # one that comes with Sofibot: its guide is in Sofibot, not in its folder
                _write(place / "guia.md", built_in_guide(source))
            elif not (place / "guia.md").is_file():
                _write(place / "guia.md", datasofi_guide())
        else:
            place.mkdir(parents=True)
            _write(place / "guia.md", datasofi_guide())
            _write(place / "esquema.json", json.dumps(BUILT_IN_LAYOUTS[DATASOFI], ensure_ascii=False, indent=2))
        _write(place / "plantilla.json", json.dumps({"nombre": name, "creada": _now(), "cambiada": _now(), "por": who},
                                                    ensure_ascii=False, indent=2))
        if active_id() is None:
            use(template_id)
        return template_id


# Earlier versions of Datasofi's guide (sha256 of the text without surrounding blanks): a template whose
# guide is still exactly one of them was never edited, so ensure() gives it the current one.
OLD_GUIDES = {"633f395a73f0dbfeb9ba4eae8764b1ca44885db42b9896a5147c753cacb63b59",
              "03a1d495eff30fd76c5fee7dc1ea8c9207aed46396eee04f43cd382b44e9f9ca"}


def _fingerprint(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def ensure() -> None:
    """The first time: Datasofi's template, in use. Untouched copies of an earlier Datasofi guide get the
    current one (the earlier text stays in the history)."""
    with _lock:
        if not exists(DATASOFI):
            place = root() / DATASOFI
            place.mkdir(parents=True, exist_ok=True)
            _write(place / "plantilla.json", json.dumps({"nombre": DATASOFI_NAME, "creada": _now(), "cambiada": _now(),
                                                         "por": "Datasofi"}, ensure_ascii=False, indent=2))
            # The editable "Plantilla de Datasofi" earlier versions created is now a copy like any other
            for template in all_templates():
                if not template["fija"] and template["nombre"] == DATASOFI_NAME and template["por"] == "Sofibot":
                    path = folder(template["id"]) / "plantilla.json"
                    data = json.loads(path.read_text(encoding="utf-8"))
                    data["nombre"] = "Copia de la plantilla de Datasofi"
                    _write(path, json.dumps(data, ensure_ascii=False, indent=2))
            if active_id() is None:
                use(DATASOFI)
        for template_id, (name, _, brand) in BUILT_IN.items():
            place = root() / template_id
            if template_id != DATASOFI and not exists(template_id):
                place.mkdir(parents=True, exist_ok=True)
                _write(place / "plantilla.json", json.dumps({"nombre": name, "creada": _now(), "cambiada": _now(),
                                                             "por": "Datasofi"}, ensure_ascii=False, indent=2))
            if brand is not None:  # Sofibot's brand of the template, the current one after every update
                _write(place / "marca.json", json.dumps(brand, ensure_ascii=False, indent=2))
            _write(place / "esquema.json", json.dumps(BUILT_IN_LAYOUTS[template_id], ensure_ascii=False, indent=2))
        for template in all_templates():
            if template["fija"]:
                continue
            path = folder(template["id"]) / "guia.md"
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            if _fingerprint(text) in OLD_GUIDES:
                snapshot(template["id"], "Sofibot")
                _write(path, datasofi_guide())


def use(template_id: str) -> None:
    if not exists(template_id):
        raise TemplateError("Esa plantilla no existe")
    if hidden(template_id):
        raise TemplateError("Está oculta: muéstrala antes de ponerla en uso")
    _write(root() / "activa.txt", template_id + "\n")


def snapshot(template_id: str, who: str) -> None:
    """Keep the current version in the history before it changes."""
    place = folder(template_id)
    version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    target = place / "historial" / version
    _copy_state(place, target)
    _write(target / "guardada.json", json.dumps({"antes_de": _now(), "por": who}, ensure_ascii=False))
    versions = sorted((place / "historial").iterdir())
    for old in versions[:-HISTORY_KEEP]:
        shutil.rmtree(old, ignore_errors=True)


def save(template_id: str, who: str, name: str, guide_text: str, brand_change) -> None:
    """Overwrite a template, keeping the previous version. brand_change(): marca.py calls inside
    marca.using(the template's folder), so its checks run before anything is written."""
    from . import marca

    with _lock:
        if not exists(template_id):
            raise TemplateError("Esa plantilla no existe")
        _refuse_fixed(template_id)
        name, guide_text = _check_name(name), _check_guide(guide_text)
        place = folder(template_id)
        work = root() / f".{template_id}.cambio"
        shutil.rmtree(work, ignore_errors=True)
        _copy_state(place, work)  # change a copy: a refused change leaves the template as it was
        try:
            with marca.using(work):
                brand_change()
            snapshot(template_id, who)
            _write(work / "guia.md", guide_text)
            data = json.loads((place / "plantilla.json").read_text(encoding="utf-8"))
            data.update({"nombre": name, "cambiada": _now(), "por": who})
            _write(work / "plantilla.json", json.dumps(data, ensure_ascii=False, indent=2))
            _copy_state(work, place)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(place / "vista-previa", ignore_errors=True)


def save_as_new(source: str, who: str, name: str, guide_text: str, brand_change) -> str:
    """A copy of the template (as it is saved), then the changes on the copy: the original stays."""
    with _lock:
        template_id = create(name, who, source)
        try:
            save(template_id, who, name, guide_text, brand_change)
        except Exception:
            shutil.rmtree(folder(template_id), ignore_errors=True)
            raise
        shutil.rmtree(folder(template_id) / "historial", ignore_errors=True)  # a new template starts its own history
        return template_id


def delete(template_id: str) -> None:
    with _lock:
        _refuse_fixed(template_id)
        if template_id == active_id():
            raise TemplateError("No se puede borrar la plantilla en uso: pon otra en uso antes")
        if not exists(template_id):
            raise TemplateError("Esa plantilla no existe")
        shutil.rmtree(folder(template_id))


def history(template_id: str) -> list[dict]:
    """Earlier versions, newest first: {"version", "fecha" (when it stopped being current), "por", "nombre", "guia"}."""
    place = folder(template_id) / "historial"
    if not place.is_dir():
        return []
    versions = []
    for path in sorted(place.iterdir(), reverse=True):
        if not VERSION.fullmatch(path.name):
            continue
        try:
            saved = json.loads((path / "guardada.json").read_text(encoding="utf-8"))
            data = json.loads((path / "plantilla.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        guide_text = (path / "guia.md").read_text(encoding="utf-8") if (path / "guia.md").is_file() else ""
        versions.append({"version": path.name, "fecha": data.get("cambiada", ""), "hasta": saved.get("antes_de", ""),
                         "por": data.get("por", ""), "nombre": data.get("nombre", ""), "guia": guide_text})
    return versions


def restore(template_id: str, version: str, who: str) -> None:
    """Bring back an earlier version; the current one goes to the history, so nothing is lost."""
    with _lock:
        _refuse_fixed(template_id)
        if not VERSION.fullmatch(version or ""):
            raise TemplateError("Esa versión no existe")
        source = folder(template_id) / "historial" / version
        if not source.is_dir():
            raise TemplateError("Esa versión no existe")
        snapshot(template_id, who)
        _copy_state(source, folder(template_id))
        data = json.loads((folder(template_id) / "plantilla.json").read_text(encoding="utf-8"))
        data.update({"cambiada": _now(), "por": who})
        _write(folder(template_id) / "plantilla.json", json.dumps(data, ensure_ascii=False, indent=2))
        shutil.rmtree(folder(template_id) / "vista-previa", ignore_errors=True)


# --- Merge --------------------------------------------------------------------------------------

def sections(text: str) -> list[tuple[str, str]]:
    """The guide cut at its "## " headings: [(heading or "" for what comes before the first, text)]."""
    parts: list[tuple[str, str]] = []
    heading, lines = "", []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("## "):
            if heading or "".join(lines).strip():
                parts.append((heading, "\n".join(lines).strip()))
            heading, lines = line[3:].strip(), [line]
        else:
            lines.append(line)
    if heading or "".join(lines).strip():
        parts.append((heading, "\n".join(lines).strip()))
    return parts


def merge_plan(first: str, second: str) -> list[dict]:
    """Every section of either guide, in order: {"titulo", "a": text or None, "b": text or None}."""
    a, b = dict(sections(guide(first))), dict(sections(guide(second)))
    order = list(a) + [heading for heading in b if heading not in a]
    return [{"titulo": heading, "a": a.get(heading), "b": b.get(heading)} for heading in order]


def merge(first: str, second: str, choices: dict[str, str], name: str, who: str) -> str:
    """A new template from two: for each guide section and each brand part ("colores", "letra", "logo"),
    choices says "a", "b", "ambas" (sections only) or "ninguna" (sections only). Not put in use."""
    from . import marca

    with _lock:
        for template_id in (first, second):
            if not exists(template_id):
                raise TemplateError("Esa plantilla no existe")
        parts = []
        for index, section in enumerate(merge_plan(first, second)):
            pick = choices.get(f"s{index}", "a" if section["a"] is not None else "b")
            texts = {"a": [section["a"]], "b": [section["b"]], "ambas": [section["a"], section["b"]], "ninguna": []}
            chosen = [text for text in texts.get(pick, []) if text]
            if pick == "ambas" and len(chosen) == 2 and section["titulo"]:  # one heading, both bodies
                chosen[1] = chosen[1].split("\n", 1)[1].strip() if "\n" in chosen[1] else ""
            parts.extend(text for text in chosen if text)
        merged_guide = "\n\n".join(parts)
        with marca.using(folder(first)):
            brand_a = marca.load()
        with marca.using(folder(second)):
            brand_b = marca.load()
        pick = {part: brand_b if choices.get(part) == "b" else brand_a for part in ("colores", "letra", "logo")}

        def brand_change() -> None:
            marca.save(pick["logo"]["nombre"], pick["logo"]["lugar"], pick["colores"]["colores"], pick["letra"]["letra"])
            marca.remove_logo()
            if pick["logo"]["logo"] is not None:
                marca.save_logo(pick["logo"]["logo"].read_bytes())
            marca.remove_font()
            if pick["letra"]["fichero_letra"] is not None:
                marca.save_font(pick["letra"]["fichero_letra"].read_bytes())

        return save_as_new(first, who, name, merged_guide, brand_change)


# --- Preview ------------------------------------------------------------------------------------

PREVIEW_VERSION = "4"  # change it when the sample report changes: every template's preview is built again


def preview(template_id: str) -> Path:
    """index.html of a sample report with invented data in this template's brand and layout (built when missing)."""
    with _lock:
        place = folder(template_id)
        output = place / "vista-previa"
        stamp = f"{PREVIEW_VERSION}:" + "".join(p.read_text(encoding="utf-8") for p in [place / "marca.json", place / "esquema.json"]
                                                 if p.is_file())
        try:
            current = (output / ".version").read_text(encoding="utf-8") == stamp
        except OSError:
            current = False
        if current and (output / "index.html").is_file():
            return output / "index.html"
        build_sample(place, output, f"Vista previa · {info(template_id)['nombre']}")
        (output / ".version").write_text(stamp, encoding="utf-8")
        return output / "index.html"


def draft(template_id: str, brand_change) -> Path:
    """The editor's live preview: the sample report with settings not saved yet. brand_change() runs inside
    marca.using(a copy of the template), so the template itself does not change."""
    with _lock:
        place = folder(template_id)
        work = place / ".borrador"
        shutil.rmtree(work, ignore_errors=True)
        _copy_state(place, work)
        from . import marca

        with marca.using(work):
            brand_change()
        return build_sample(work, place / "borrador-vista", f"Vista previa · {info(template_id)['nombre']}")


def build_sample(place: Path, output: Path, title: str) -> Path:
    """The sample report in the brand and layout saved in place (a template's folder, or the editor's
    unsaved copy of it): one card of invented data for each card of the layout (the dashboard if it has none)."""
    from . import marca
    from .html import Report

    with marca.using(place):
        layout = ajustes.load(place)
        if layout["indicadores"] is None and not layout["tarjetas"]:
            layout = ajustes.DASHBOARD
        kpis = 4 if layout["indicadores"] is None else layout["indicadores"]
        report = Report(title, description="Datos inventados: solo para ver el estilo y la distribución de la plantilla.",
                        subtitle="01/2026 – 12/2026", lang="es", kpi_columns=min(max(kpis, 1), 4))
        for label, value, fmt, change, how, better in SAMPLE_KPIS[:kpis]:
            report.add_kpi(label, value, detail="", format=fmt, change=change, change_format=how, higher_is_better=better)
        for card in layout["tarjetas"]:
            _sample_card(report, card)
        report.add_note("Vista previa con datos inventados. Los informes de verdad siguen además la guía de estilo.")
        shutil.rmtree(output, ignore_errors=True)
        report.write(output)
    return output / "index.html"


SAMPLE_KPIS = [("Ventas", 1_844_650, "eur", 0.084, "percent", True), ("Margen", 0.312, "percent", 0.012, "pp", True),
               ("Devoluciones", 0.031, "percent", 0.004, "pp", False), ("Ticket medio", 38.4, "number", -0.015, "percent", True),
               ("Clientes", 12_480, "integer", 0.051, "percent", True), ("Pedidos", 48_120, "integer", 0.033, "percent", True),
               ("Unidades", 96_300, "integer", 0.027, "percent", True), ("Tiendas", 5, "integer", 0, "percent", True)]


def _sample_card(report, card: dict) -> None:
    """One card of invented data, of the card's type and size; titled by its purpose."""
    from .html import Chart

    months = [f"{month:02d}/2026" for month in range(1, 13)]
    sales = [118, 124, 131, 127, 140, 152, 149, 138, 155, 162, 171, 188]  # invented
    title = card["para"] or ajustes.TYPES[card["tipo"]][0]
    kind, size = card["tipo"], {"width": card["ancho"]}
    if kind == "linea":
        chart = Chart.line(title, months, sales)
    elif kind == "area":
        chart = Chart.area(title, months, [sum(sales[:i + 1]) for i in range(12)])
    elif kind == "combinada":
        chart = Chart.combo(title, months, sales, [sum(sales[:i + 1]) for i in range(12)], bar_name="Ventas", line_name="Acumulado")
    elif kind == "barras":
        chart = Chart.bar(title, ["Norte", "Sur", "Este", "Oeste", "Centro"], [727, 431, 399, 287, 215])
    elif kind == "varias":
        chart = Chart.bars(title, ["T1", "T2", "T3", "T4"], {"2025": [342, 389, 401, 455], "2026": [373, 419, 442, 521]})
    elif kind == "ranking":
        products = ["Producto de ejemplo con un nombre bastante largo", "Otro producto de ejemplo", "Producto C",
                    "Producto D de muestra", "Producto E", "Producto F", "Producto G", "Producto H",
                    "Producto I con nombre largo de ejemplo", "Producto J"]
        chart = Chart.bar(title, products[::-1], [96, 88, 75, 61, 54, 47, 40, 33, 28, 21][::-1], orientation="h", show_values=True)
    elif kind == "donut":
        chart = Chart.donut(title, ["Norte", "Sur", "Este", "Oeste"], [727, 431, 399, 287])
    elif kind == "treemap":
        chart = Chart.treemap(title, ["Norte", "Sur", "Este", "Oeste", "Centro", "Islas", "Online"], [727, 431, 399, 287, 215, 120, 98])
    elif kind == "medidor":
        chart = Chart.gauge(title, 0.312, maximum=0.5, target=0.3, format="percent")
    elif kind == "resumen":
        report.add_summary(title, [("Ventas", 521_000, "eur"), ("Periodo anterior", 442_000, "eur"),
                                   ("Crecimiento", 0.179, "change"), ("Tiendas con ventas", 5, "integer")], **size)
        return
    else:  # tabla
        stores = [("Tienda Centro", "Norte", 512_400, 0.34), ("Tienda Puerto", "Sur", 431_250, 0.31),
                  ("Tienda Avenida", "Este", 398_900, 0.29), ("Tienda Plaza", "Oeste", 287_300, 0.27),
                  ("Tienda Estación", "Norte", 214_800, 0.33)]
        report.add_table(title, ["Tienda", "Zona", "Ventas", "Margen %"], [list(row) for row in stores],
                         formats={"Ventas": "eur", "Margen %": "percent"}, filters=["Zona"], **size)
        return
    report.add_chart(chart, tall=card["filas"] == 2, **size)


# --- Who may do what ------------------------------------------------------------------------------
# Level of each person (the authors who write reports), chosen by an administrator:
#   1 uses the company's template (the one in use), 2 also chooses among the templates marked "se puede
#   elegir", 3 also writes their own adjustments (one "##" section of their own) and asks the managers for
#   changes. 4: the managers (permission "Gestionar plantillas", or administrators) create and change them.
LEVELS = {1: "Usa la plantilla de la empresa", 2: "Elige entre las plantillas permitidas",
          3: "Elige plantilla y escribe su puesta a punto"}
MANAGER = 4
DEFAULT_LEVEL = 3


def _json(name: str, default):
    try:
        return json.loads((root() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _key(email: str) -> str:
    return (email or "").strip().casefold()


def is_manager(roles) -> bool:
    from .identity import ROLE_ADMIN, ROLE_STYLE

    return ROLE_STYLE in roles or ROLE_ADMIN in roles


def levels() -> dict:
    """{"por_defecto": 1-3, "personas": {email: 1-3}}."""
    data = _json("libertad.json", {})
    default = data.get("por_defecto") if data.get("por_defecto") in LEVELS else DEFAULT_LEVEL
    people = {_key(k): v for k, v in (data.get("personas") or {}).items() if v in LEVELS and k}
    return {"por_defecto": default, "personas": people}


def _roles(email: str, roles):
    if roles:
        return roles
    from . import access

    try:
        return access.roles_of(email) or tuple(access.load_local_accounts().get(_key(email), {}).get("roles", ()))
    except Exception:  # a broken users file: the default level
        return ()


def level(email: str, roles=()) -> int:
    if is_manager(_roles(email, roles)):
        return MANAGER
    data = levels()
    return data["personas"].get(_key(email), data["por_defecto"])


def set_levels(default: int, people: dict[str, int]) -> None:
    """people: only the exceptions (a level different from the default)."""
    with _lock:
        if default not in LEVELS or any(v not in LEVELS for v in people.values()):
            raise TemplateError("Elige un nivel de la lista")
        people = {_key(k): v for k, v in people.items() if k and v != default}
        _write(root() / "libertad.json", json.dumps({"por_defecto": default, "personas": people}, ensure_ascii=False, indent=2))


def choosable(template_id: str) -> bool:
    try:
        data = json.loads((folder(template_id) / "plantilla.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TemplateError):
        return False
    return bool(data.get("elegible"))


def set_choosable(template_id: str, value: bool) -> None:
    with _lock:
        path = folder(template_id) / "plantilla.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["elegible"] = bool(value)
        _write(path, json.dumps(data, ensure_ascii=False, indent=2))


def choices_for(email: str, roles=()) -> list[dict]:
    """The templates this person may choose: managers, all of them; level 2-3, those marked; level 1, none."""
    person = level(email, roles)
    if person < 2:
        return []
    return [t for t in all_templates() if person == MANAGER or t["en_uso"] or (choosable(t["id"]) and not t["oculta"])]


def chosen(email: str) -> str | None:
    """The template this person chose and may still use (None: the company's, the one in use)."""
    entry = _json("eleccion.json", {}).get(_key(email))
    if not isinstance(entry, dict) or not exists(entry.get("id", "")):
        return None
    if entry.get("gestor") or (choosable(entry["id"]) and not hidden(entry["id"])):
        return entry["id"]
    return None


def choose(email: str, roles, template_id: str | None) -> None:
    with _lock:
        if template_id and template_id not in {t["id"] for t in choices_for(email, roles)}:
            raise TemplateError("No puedes elegir esa plantilla")
        data = _json("eleccion.json", {})
        if template_id:
            data[_key(email)] = {"id": template_id, "gestor": is_manager(_roles(email, roles))}
        else:
            data.pop(_key(email), None)
        _write(root() / "eleccion.json", json.dumps(data, ensure_ascii=False, indent=2))


def template_for(email: str | None, roles=()) -> str | None:
    """The template of this author's reports: their choice if their level allows it, otherwise None
    (the company's, the one in use at build time)."""
    if not email or level(email, roles) < 2:
        return None
    return chosen(email)


def template_guide(email: str | None, roles=()) -> tuple[str, str]:
    """(the style guide this author's reports follow, the template's name; "" for Datasofi's default)."""
    template_id = template_for(email, roles)
    if template_id is None:
        return active_guide()
    return guide(template_id), info(template_id)["nombre"]


# --- Requests to the managers ---------------------------------------------------------------------

REQUEST_MAX = 2000


def requests(email: str | None = None) -> list[dict]:
    """Newest first; only this person's when email is given."""
    items = [r for r in _json("peticiones.json", []) if isinstance(r, dict)]
    if email is not None:
        items = [r for r in items if _key(r.get("de", "")) == _key(email)]
    return sorted(items, key=lambda r: r.get("fecha", ""), reverse=True)


def ask(email: str, name: str, text: str) -> None:
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        raise TemplateError("Escribe qué te pasa o qué quieres cambiar")
    if len(text) > REQUEST_MAX:
        raise TemplateError(f"El mensaje puede tener como mucho {REQUEST_MAX} caracteres")
    with _lock:
        items = _json("peticiones.json", [])
        items.append({"id": secrets.token_hex(5), "fecha": _now(), "de": email, "nombre": name, "texto": text,
                      "plantilla": template_for(email) or active_id() or "", "estado": "abierta", "respuesta": ""})
        _write(root() / "peticiones.json", json.dumps(items[-500:], ensure_ascii=False, indent=2))


def answer(request_id: str, who: str, text: str) -> None:
    with _lock:
        items = _json("peticiones.json", [])
        for item in items:
            if item.get("id") == request_id:
                item.update({"estado": "resuelta", "respuesta": (text or "").strip()[:REQUEST_MAX],
                             "resuelta_por": who, "resuelta": _now()})
                break
        else:
            raise TemplateError("Esa petición no existe")
        _write(root() / "peticiones.json", json.dumps(items, ensure_ascii=False, indent=2))


def open_requests() -> int:
    return sum(1 for r in requests() if r.get("estado") == "abierta")


# --- What the reviewers may change in the configuration bar of Revisión (barra_revision.py) -----------

BAR_OPTIONS = {
    "tipo": "Tipo de gráfica (barras o líneas)",
    "ver": "Ocultar o mostrar gráficas, tablas e indicadores",
    "tamano": "Ancho y alto de las tarjetas",
    "etiquetas": "Ancho de las etiquetas de las gráficas",
    "filtros": "Valores de los filtros al abrir el informe",
    "orden": "Orden de las tarjetas",
}


def bar_options() -> dict[str, bool]:
    """Every option, allowed unless an administrator turned it off."""
    saved = _json("barra.json", {})
    saved = saved if isinstance(saved, dict) else {}
    return {key: saved.get(key) is not False for key in BAR_OPTIONS}


def set_bar_options(allowed: set[str]) -> None:
    with _lock:
        _write(root() / "barra.json", json.dumps({key: key in allowed for key in BAR_OPTIONS}, ensure_ascii=False, indent=2))
