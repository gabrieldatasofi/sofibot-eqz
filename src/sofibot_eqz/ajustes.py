"""A template's settings, one thing seen three ways: the form of the template editor, a block at the top of
its Markdown guide, and the live preview where cards are dragged. Each setting lives in one place only:
the brand in marca.json (marca.py) and the page layout in esquema.json (here); the guide keeps only the
free text (guia.md). The block is written from them when the editor shows the guide, and read back when
it is saved, so the guide and the form never say different things.

The block:

    ---
    empresa: Nombre de la empresa
    logo: barra
    letra: roboto
    colores: #2C3968, #D16B1B, #279CDB, #5DAEAB
    fondo: #F4F7FB
    fondo_tarjetas: #FFFFFF
    texto: #2C3968
    indicadores: 4
    tarjetas:
      - dos tercios, combinada: la evolución de la medida principal
      - un tercio, 2 filas, ranking: los 10 primeros
    ---

The layout is a plan of cards with their purpose, not a report: the AI fills each card with the data of the
report it writes (describe() is what it reads). No data here: only choices of the template's managers.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from . import marca

FILE = "esquema.json"
MAX_CARDS = 16
MAX_PURPOSE = 140
MAX_KPIS = 8

# Card types: key -> (name for people, how the AI makes it)
TYPES = {
    "linea": ("Líneas (evolución)", "Chart.line"),
    "area": ("Área (evolución acumulada)", "Chart.area"),
    "combinada": ("Barras y línea (con segundo eje)", "Chart.combo"),
    "barras": ("Barras", "Chart.bar"),
    "varias": ("Barras de varias series (comparar años)", "Chart.bars"),
    "ranking": ("Ranking (barras horizontales con valor)", 'Chart.bar(..., orientation="h", show_values=True)'),
    "donut": ("Donut (reparto en pocas partes)", "Chart.donut"),
    "treemap": ("Treemap (reparto en muchas partes)", "Chart.treemap"),
    "medidor": ("Medidor (frente a un objetivo)", "Chart.gauge"),
    "resumen": ("Resumen (cifras sueltas)", "report.add_summary"),
    "tabla": ("Tabla de detalle", "report.add_table"),
}
CHART_TYPES = {key for key in TYPES if key not in ("resumen", "tabla")}  # only charts can be two rows high
WIDTHS = {"third": "un tercio", "half": "la mitad", "two_thirds": "dos tercios", "full": "entero"}  # html.WIDTHS
WIDTH_WORDS = {"un tercio": "third", "tercio": "third", "la mitad": "half", "mitad": "half", "media": "half",
               "dos tercios": "two_thirds", "entero": "full", "ancho entero": "full", "todo el ancho": "full"}
PLACE_WORDS = {"barra": "barra", "cabecera": "cabecera", "ambos": "ambos", "los dos": "ambos"}
PAGE_KEYS = {"fondo": "pagina", "fondo_tarjetas": "tarjeta", "texto": "texto"}  # block key -> marca.PAGE key

# The layout of Sofibot's own templates (plantillas.BUILT_IN) and of a new template, which starts from Datasofi's
DASHBOARD = {"indicadores": 4, "tarjetas": [
    {"tipo": "combinada", "ancho": "two_thirds", "filas": 1, "para": "La evolución en el tiempo de la medida principal (con su acumulado o el margen)"},
    {"tipo": "resumen", "ancho": "third", "filas": 1, "para": "Cifras del último periodo: actual, anterior y crecimiento"},
    {"tipo": "donut", "ancho": "third", "filas": 1, "para": "Reparto de la medida principal por la dimensión principal"},
    {"tipo": "ranking", "ancho": "third", "filas": 2, "para": "Los 10 primeros de la dimensión principal"},
    {"tipo": "medidor", "ancho": "third", "filas": 1, "para": "Un ratio frente a su objetivo, si el objetivo está en las tablas"},
    {"tipo": "donut", "ancho": "third", "filas": 1, "para": "Otro reparto: por canal, tipo de cliente o similar"},
    {"tipo": "varias", "ancho": "third", "filas": 1, "para": "Comparación con el año anterior"},
    {"tipo": "tabla", "ancho": "full", "filas": 1, "para": "El detalle, con buscador"},
]}
DATASOFI = {"indicadores": 4, "tarjetas": [
    {"tipo": "linea", "ancho": "full", "filas": 1, "para": "La evolución mensual de la medida principal"},
    {"tipo": "ranking", "ancho": "half", "filas": 1, "para": "El top 10 de la dimensión principal"},
    {"tipo": "barras", "ancho": "half", "filas": 1, "para": "Un reparto que ayude a entender el negocio"},
    {"tipo": "tabla", "ancho": "full", "filas": 1, "para": "El detalle, con buscador"},
]}
EMPTY = {"indicadores": None, "tarjetas": []}


class SettingsError(ValueError):
    pass


# --- The layout ----------------------------------------------------------------------------------

def clean(data) -> dict:
    """The layout, checked: {"indicadores": 0-8 or None, "tarjetas": [{"tipo", "ancho", "filas", "para"}]}."""
    if not isinstance(data, dict):
        raise SettingsError("La distribución tiene que ser un objeto")
    kpis = data.get("indicadores")
    if kpis is not None and (not isinstance(kpis, int) or isinstance(kpis, bool) or not 0 <= kpis <= MAX_KPIS):
        raise SettingsError(f"Los indicadores tienen que ser un número del 0 al {MAX_KPIS}")
    cards = data.get("tarjetas") or []
    if not isinstance(cards, list) or len(cards) > MAX_CARDS:
        raise SettingsError(f"Como mucho {MAX_CARDS} tarjetas")
    result = []
    for number, card in enumerate(cards, 1):
        if not isinstance(card, dict) or card.get("tipo") not in TYPES:
            raise SettingsError(f"Tarjeta {number}: tipo desconocido")
        if card.get("ancho") not in WIDTHS:
            raise SettingsError(f"Tarjeta {number}: el ancho tiene que ser un tercio, la mitad, dos tercios o entero")
        rows = card.get("filas", 1)
        if rows not in (1, 2) or isinstance(rows, bool):
            raise SettingsError(f"Tarjeta {number}: el alto tiene que ser 1 o 2 filas")
        if rows == 2 and card["tipo"] not in CHART_TYPES:
            raise SettingsError(f"Tarjeta {number}: solo las gráficas pueden tener 2 filas de alto")
        purpose = card.get("para") or ""
        if not isinstance(purpose, str):
            raise SettingsError(f"Tarjeta {number}: el propósito tiene que ser un texto")
        purpose = " ".join(purpose.split())[:MAX_PURPOSE]
        result.append({"tipo": card["tipo"], "ancho": card["ancho"], "filas": rows, "para": purpose})
    return {"indicadores": kpis, "tarjetas": result}


def load(place: Path | None = None) -> dict:
    """The layout saved in a template's folder (marca.folder() by default); EMPTY without one or if broken."""
    try:
        return clean(json.loads(((place or marca.folder()) / FILE).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {"indicadores": None, "tarjetas": []}


def save(layout: dict, place: Path | None = None) -> None:
    layout = clean(layout)
    path = (place or marca.folder()) / FILE
    if layout["indicadores"] is None and not layout["tarjetas"]:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


# --- The block at the top of the guide ------------------------------------------------------------

def _settings(brand: dict, layout: dict) -> dict:
    return {"empresa": brand["nombre"], "logo": brand["lugar"], "letra": brand["letra"], "colores": list(brand["colores"]),
            "pagina": dict(brand["pagina"]), "indicadores": layout["indicadores"], "tarjetas": layout["tarjetas"]}


def current() -> dict:
    """The settings of the template marca.folder() points at: the brand and the layout together."""
    return _settings(marca.load(), load())


def block(settings: dict) -> str:
    """The block for the top of the guide, from the settings (current() or parse())."""
    lines = ["---", "# Ajustes de la plantilla: son los mismos que los del formulario. Cámbialos aquí o allí.",
             f"empresa: {settings['empresa']}".rstrip(), f"logo: {settings['logo']}", f"letra: {settings['letra']}",
             "colores: " + ", ".join(settings["colores"])]
    lines += [f"{key}: {settings['pagina'][page]}" for key, page in PAGE_KEYS.items()]
    if settings["indicadores"] is not None:
        lines.append(f"indicadores: {settings['indicadores']}")
    if settings["tarjetas"]:
        lines.append("tarjetas:")
        for card in settings["tarjetas"]:
            size = WIDTHS[card["ancho"]] + (", 2 filas" if card["filas"] == 2 else "")
            lines.append(f"  - {size}, {card['tipo']}" + (f": {card['para']}" if card["para"] else ""))
    return "\n".join(lines + ["---"]) + "\n"


def split(text: str) -> tuple[str | None, str]:
    """(the block's lines without the ---, or None if the guide has none; the rest, the free text)."""
    text = (text or "").replace("\r\n", "\n").lstrip("\ufeff")
    if not text.startswith("---\n"):
        return None, text
    end = re.search(r"^---[ \t]*$", text[4:], re.M)
    if end is None:
        raise SettingsError("El bloque de ajustes empieza con --- pero no termina: cierra con otra línea ---")
    return text[4:4 + end.start()], text[4 + end.end():].lstrip("\n")


def parse(lines: str, base: dict) -> dict:
    """The settings the block says, on top of base (current()): what it leaves out stays as it is."""
    settings = json.loads(json.dumps(base))
    cards: list | None = None
    for number, raw in enumerate(lines.split("\n"), 2):  # line 1 is the opening ---
        line = raw.strip()
        if not line or line == "#" or line.startswith("# "):
            continue
        wrong = lambda what: SettingsError(f"Línea {number} de los ajustes: {what}")  # noqa: E731
        if line.startswith("- "):
            if cards is None:
                raise wrong("las tarjetas van después de «tarjetas:»")
            cards.append(_card(line[2:], wrong))
            continue
        key, colon, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon:
            raise wrong(f"falta «:» en «{line[:40]}»")
        cards = None
        if key == "empresa":
            settings["empresa"] = value[:80]
        elif key == "logo":
            if value.lower() not in PLACE_WORDS:
                raise wrong("el logo va en barra, cabecera o ambos")
            settings["logo"] = PLACE_WORDS[value.lower()]
        elif key == "letra":
            if value.lower() not in marca.FONTS:
                raise wrong("la letra tiene que ser una de estas: " + ", ".join(marca.FONTS))
            settings["letra"] = value.lower()
        elif key == "colores":
            colours = [c.strip().upper() for c in value.split(",") if c.strip()]
            if len(colours) != 4 or not all(marca.HEX.fullmatch(c) for c in colours):
                raise wrong("pon 4 colores separados por comas, como #2C3968")
            settings["colores"] = colours
        elif key in PAGE_KEYS:
            if not marca.HEX.fullmatch(value):
                raise wrong("el color tiene que ser como #F4F7FB")
            settings["pagina"][PAGE_KEYS[key]] = value.upper()
        elif key == "indicadores":
            if value in ("", "-"):
                settings["indicadores"] = None
            elif not value.isdigit() or int(value) > MAX_KPIS:
                raise wrong(f"los indicadores son un número del 0 al {MAX_KPIS}")
            else:
                settings["indicadores"] = int(value)
        elif key == "tarjetas":
            cards = []
            settings["tarjetas"] = cards
            if value:
                raise wrong("pon cada tarjeta en su línea, debajo de «tarjetas:», empezando por «- »")
        else:
            raise wrong(f"«{key}» no es un ajuste (son: empresa, logo, letra, colores, {', '.join(PAGE_KEYS)}, "
                        "indicadores y tarjetas)")
    try:
        clean({"indicadores": settings["indicadores"], "tarjetas": settings["tarjetas"]})
    except SettingsError as exc:
        raise SettingsError(f"En los ajustes: {exc}") from exc
    return settings


def _card(text: str, wrong) -> dict:
    """«dos tercios, 2 filas, combinada: para qué» -> a card."""
    size, _, purpose = text.partition(":")
    card = {"ancho": None, "filas": 1, "tipo": None, "para": " ".join(purpose.split())[:MAX_PURPOSE]}
    for word in (w.strip().lower() for w in size.split(",") if w.strip()):
        if word in WIDTH_WORDS:
            card["ancho"] = WIDTH_WORDS[word]
        elif re.fullmatch(r"[12] filas?", word):
            card["filas"] = int(word[0])
        elif word in TYPES:
            card["tipo"] = word
        else:
            raise wrong(f"no se entiende «{word}»: el ancho es un tercio, la mitad, dos tercios o entero; el alto, "
                        f"1 fila o 2 filas; el tipo, uno de estos: {', '.join(TYPES)}")
    if card["tipo"] is None or card["ancho"] is None:
        raise wrong("cada tarjeta lleva su ancho y su tipo, por ejemplo «- un tercio, donut: reparto por zona»")
    if card["filas"] == 2 and card["tipo"] not in CHART_TYPES:
        raise wrong("solo las gráficas pueden tener 2 filas de alto")
    return card


def layout_of(settings: dict) -> dict:
    return clean({"indicadores": settings["indicadores"], "tarjetas": settings["tarjetas"]})


def from_form(value, base: dict) -> dict:
    """The settings sent by the editor's form (value(name) -> str), on top of base."""
    settings = json.loads(json.dumps(base))
    if value("lugar"):
        settings["logo"] = value("lugar")
    settings["empresa"] = value("empresa")
    if value("letra"):
        settings["letra"] = value("letra")
    if all(value(f"color{i}") for i in range(1, 5)):
        settings["colores"] = [value(f"color{i}").upper() for i in range(1, 5)]
    for key in marca.PAGE:
        if value(key):
            settings["pagina"][key] = value(key).upper()
    if value("esquema"):
        try:
            layout = clean(json.loads(value("esquema")))
        except ValueError as exc:
            raise SettingsError(str(exc)) from exc
        settings["indicadores"], settings["tarjetas"] = layout["indicadores"], layout["tarjetas"]
    return settings


# --- What the guide says against the settings -------------------------------------------------------

LAYOUT_WORDS = re.compile(r"width\s*=|tall\s*=|\bdos tercios\b|\bun tercio\b|\bmedia anchura\b|\btodo el ancho\b|\bancho completo\b", re.I)
FONT_WORDS = re.compile(r"\b(letra|fuente|tipograf[ií]a)\b", re.I)


def check(body: str, settings: dict) -> tuple[list[str], list[str]]:
    """(contradictions, which stop the guide from being saved; warnings). By line of the free text."""
    errors, warnings = [], []
    allowed = {c.upper() for c in settings["colores"]} | {c.upper() for c in settings["pagina"].values()}
    names = {key: label.split(" (")[0] for key, (label, _, _) in marca.FONTS.items() if key != "propia"}
    for number, line in enumerate(body.split("\n"), 1):
        for colour in marca.HEX.findall(line):
            if colour.upper() not in allowed:
                errors.append(f"Línea {number} de la guía: dice {colour}, que no es ninguno de los colores de los ajustes. "
                              "Habla del color por su orden («el segundo color») o añádelo a los colores.")
        if FONT_WORDS.search(line):
            for key, name in names.items():
                if key != settings["letra"] and re.search(rf"\b{re.escape(name)}\b", line, re.I):
                    errors.append(f"Línea {number} de la guía: habla de la letra {name}, pero en los ajustes la letra es "
                                  f"{marca.FONTS[settings['letra']][0]}. La letra se elige en los ajustes.")
        if settings["tarjetas"] and LAYOUT_WORDS.search(line):
            warnings.append(f"Línea {number} de la guía: habla del tamaño de las tarjetas, que ya está en los ajustes. "
                            "Quítalo o asegúrate de que dice lo mismo.")
    return errors, warnings


# --- For the AI -----------------------------------------------------------------------------------

def describe(layout: dict) -> str:
    """The layout in words for the AI's guide (drafts.report_guide); "" when the template fixes none."""
    layout = clean(layout)
    if layout["indicadores"] is None and not layout["tarjetas"]:
        return ""
    lines = ["### Distribución de la página (ajustes de la plantilla)", "",
             "La fijan los ajustes de la plantilla: síguela salvo que el usuario pida otra cosa."]
    if layout["indicadores"] is not None:
        lines.append(f"- Indicadores arriba: {layout['indicadores']}" + (" (ninguno)." if layout["indicadores"] == 0 else
                     ", o menos si las tablas no tienen datos para todos."))
    if layout["tarjetas"]:
        lines.append("- Tarjetas, en este orden, en la rejilla de seis columnas:")
        for number, card in enumerate(layout["tarjetas"], 1):
            size = f'width="{card["ancho"]}"' + (", tall=True" if card["filas"] == 2 else "")
            lines.append(f"  {number}. {TYPES[card['tipo']][0]} con {TYPES[card['tipo']][1]}, {WIDTHS[card['ancho']]} ({size})"
                         + (f": {card['para']}" if card["para"] else "") + ".")
        lines.append("- Los filtros van arriba y la nota final al final: no son tarjetas. Si para una tarjeta no hay datos en "
                     "las tablas, no la pongas ni la rellenes con otra cosa: dile al usuario qué dato falta y ensancha otra "
                     "tarjeta de su fila para que no quede hueco.")
    return "\n".join(lines) + "\n"
