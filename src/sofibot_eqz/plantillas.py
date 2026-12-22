"""Report style templates (Administración → Estilo de los informes).

A template is the style guide the AI follows (guia.md) plus the brand Sofibot applies by itself
(marca.json, logo, font: marca.py). There can be many; one is in use. Every save keeps the previous
version in its history. In reports/.plantillas/<id>/: no data and nothing secret.

    reports/.plantillas/activa.txt          the id of the template in use
    reports/.plantillas/<id>/plantilla.json name, who and when
    reports/.plantillas/<id>/guia.md, marca.json, logo.*, letra.*
    reports/.plantillas/<id>/historial/<when>/   earlier versions (the same files)
    reports/.plantillas/<id>/vista-previa/  a sample report with invented data
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import threading

from . import config

ID = re.compile(r"[a-z0-9]{10}")
VERSION = re.compile(r"\d{8}T\d{12}")
FILES = ("plantilla.json", "guia.md", "marca.json")
HISTORY_KEEP = 30
NAME_MAX = 80
GUIDE_MAX_CHARS = 20_000
TEMPLATE = Path(__file__).resolve().parent / "guia_de_estilo.md"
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
            "cambiada": data.get("cambiada", ""), "por": data.get("por", ""), "en_uso": template_id == active_id()}


def guide(template_id: str) -> str:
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
    """In use first, then by name."""
    if not root().is_dir():
        return []
    found = [info(p.name) for p in root().iterdir() if exists(p.name)]
    return sorted(found, key=lambda t: (not t["en_uso"], t["nombre"].casefold()))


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
        else:
            place.mkdir(parents=True)
            _write(place / "guia.md", datasofi_guide())
        _write(place / "plantilla.json", json.dumps({"nombre": name, "creada": _now(), "cambiada": _now(), "por": who},
                                                    ensure_ascii=False, indent=2))
        if active_id() is None:
            use(template_id)
        return template_id


def ensure() -> None:
    """The first time: Datasofi's template, in use."""
    with _lock:
        if not all_templates():
            create("Plantilla de Datasofi", "Sofibot")


def use(template_id: str) -> None:
    if not exists(template_id):
        raise TemplateError("Esa plantilla no existe")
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

def preview(template_id: str) -> Path:
    """index.html of a sample report with invented data in this template's brand (built when missing)."""
    from . import marca
    from .html import Chart, Report

    with _lock:
        place = folder(template_id)
        output = place / "vista-previa"
        if (output / "index.html").is_file():
            return output / "index.html"
        name = info(template_id)["nombre"]
        months = [date(2026, month, 1) for month in range(1, 13)]
        sales = [118, 124, 131, 127, 140, 152, 149, 138, 155, 162, 171, 188]  # invented
        products = ["Producto de ejemplo con un nombre bastante largo", "Otro producto de ejemplo", "Producto C",
                    "Producto D de muestra", "Producto E", "Producto F", "Producto G", "Producto H",
                    "Producto I con nombre largo de ejemplo", "Producto J"]
        values = [96, 88, 75, 61, 54, 47, 40, 33, 28, 21]
        stores = [("Tienda Centro", "Norte", 512_400, 0.34), ("Tienda Puerto", "Sur", 431_250, 0.31),
                  ("Tienda Avenida", "Este", 398_900, 0.29), ("Tienda Plaza", "Oeste", 287_300, 0.27),
                  ("Tienda Estación", "Norte", 214_800, 0.33)]
        with marca.using(place):
            report = Report(f"Vista previa · {name}", description="Datos inventados: solo para ver el estilo de la plantilla.",
                            subtitle="01/2026 – 12/2026", lang="es", kpi_columns=4)
            report.add_kpi("Ventas", "1.844.650 €", detail="12 meses")
            report.add_kpi("Margen", 0.312, detail="sobre ventas", format="percent")
            report.add_kpi("Tiendas", 5, format="integer")
            report.add_kpi("Ticket medio", "38,40 €")
            report.add_chart(Chart.line("Evolución mensual (miles de €)", [f"{m:%m/%Y}" for m in months], sales))
            report.add_chart(Chart.bar("Top 10 productos", products[::-1], values[::-1], orientation="h"))
            report.add_chart(Chart.pie("Ventas por zona", ["Norte", "Sur", "Este", "Oeste"], [727, 431, 399, 287]))
            report.add_table("Tiendas", ["Tienda", "Zona", "Ventas", "Margen %"],
                             [list(row) for row in stores], formats={"Ventas": "eur", "Margen %": "percent"},
                             filters=["Zona"])
            report.add_note("Vista previa con datos inventados. Los informes de verdad siguen además la guía de estilo.")
            shutil.rmtree(output, ignore_errors=True)
            report.write(output)
        return output / "index.html"
