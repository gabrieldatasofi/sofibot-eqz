"""The company's brand on its reports: logo, name, colours and font (Administración → Estilo de los informes).

Part of each style template (plantillas.py): marca.json, logo.* and letra.* in the template's folder.
Read when a report is built (html.Report, excel.Workbook) from the template in use, so reports already
published take it when they are built again. Without a template in use, Datasofi's.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import re

from . import plantillas

DATASOFI = ["#2C3968", "#D16B1B", "#279CDB", "#5DAEAB"]  # main, second, third, fourth
# The page: its background, the cards' (KPIs, charts, tables) and the text. Dark cards: a dark page (page_css)
PAGE = {"pagina": "#F4F7FB", "tarjeta": "#FFFFFF", "texto": "#2C3968"}
PLACES = {"barra": "En la barra de arriba, en lugar del logo de Datasofi",
          "cabecera": "En la cabecera del informe, a la derecha del título",
          "ambos": "En los dos sitios"}
# Type: key -> (what the administrator reads, CSS font stack, font name in Excel). Roboto travels with every
# report; the others are on almost every computer (with fallbacks); "propia" is a font file the company uploads.
FONTS = {
    "roboto": ("Roboto (la de Datasofi)", "Roboto,Arial,sans-serif", "Roboto"),
    "arial": ("Arial", "Arial,Helvetica,sans-serif", "Arial"),
    "segoe": ("Segoe UI", "'Segoe UI',system-ui,Arial,sans-serif", "Segoe UI"),
    "calibri": ("Calibri", "Calibri,Carlito,Arial,sans-serif", "Calibri"),
    "verdana": ("Verdana", "Verdana,Geneva,sans-serif", "Verdana"),
    "trebuchet": ("Trebuchet MS", "'Trebuchet MS',Arial,sans-serif", "Trebuchet MS"),
    "georgia": ("Georgia (con serifa)", "Georgia,'Times New Roman',serif", "Georgia"),
    "propia": ("La de la empresa (subir el fichero)", "SofibotEmpresa,Arial,sans-serif", "Arial"),
}
FONT_TYPES = (("woff2", b"wOF2"), ("woff", b"wOFF"), ("ttf", b"\x00\x01\x00\x00"), ("otf", b"OTTO"))
FONT_MAX_BYTES = 1_500_000
LOGO_MAX_BYTES = 500_000
LOGO_TYPES = (("png", b"\x89PNG\r\n\x1a\n"), ("jpg", b"\xff\xd8\xff"))  # no SVG: it can carry scripts
HEX = re.compile(r"#[0-9A-Fa-f]{6}")


class BrandError(ValueError):
    pass


_where: ContextVar[Path | None] = ContextVar("marca_where", default=None)


def folder() -> Path:
    """The template being edited or previewed (using()); when a report is built, the one its author chose
    (SOFIBOT_PLANTILLA, set by projects.run from report.json); otherwise the template in use."""
    where = _where.get()
    if where is not None:
        return where
    chosen = os.environ.get("SOFIBOT_PLANTILLA", "")
    return plantillas.folder(chosen) if plantillas.exists(chosen) else plantillas.active_folder()


@contextmanager
def using(place: Path):
    token = _where.set(place)
    try:
        yield
    finally:
        _where.reset(token)


def load() -> dict:
    """{"nombre", "lugar", "colores": [4 HEX], "letra", "logo": Path or None, "fichero_letra": Path or None};
    Datasofi's when nothing is saved. A company font without its file is Roboto."""
    try:
        saved = json.loads((folder() / "marca.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    colours = saved.get("colores") if isinstance(saved.get("colores"), list) else []
    colours = [c if isinstance(c, str) and HEX.fullmatch(c) else d
               for c, d in zip(colours + DATASOFI[len(colours):], DATASOFI)]
    place = saved.get("lugar") if saved.get("lugar") in PLACES else "barra"
    name = saved.get("nombre") if isinstance(saved.get("nombre"), str) else ""
    font_path = font_file()
    font = saved.get("letra") if saved.get("letra") in FONTS else "roboto"
    if font == "propia" and font_path is None:
        font = "roboto"
    page = {key: (saved.get(key) if isinstance(saved.get(key), str) and HEX.fullmatch(saved.get(key)) else value).upper()
            for key, value in PAGE.items()}
    return {"nombre": name[:80], "lugar": place, "colores": [c.upper() for c in colours], "letra": font,
            "logo": logo(), "fichero_letra": font_path, "pagina": page}


def font_file() -> Path | None:
    for kind, _ in FONT_TYPES:
        path = folder() / f"letra.{kind}"
        if path.is_file():
            return path
    return None


def save_font(data: bytes) -> None:
    if len(data) > FONT_MAX_BYTES:
        raise BrandError(f"El fichero de la letra puede pesar como mucho {FONT_MAX_BYTES // 1000} KB")
    kind = next((kind for kind, start in FONT_TYPES if data.startswith(start)), None)
    if kind is None:
        raise BrandError("La letra tiene que ser un fichero .woff2, .woff, .ttf u .otf")
    remove_font()
    _write(folder() / f"letra.{kind}", data)


def remove_font() -> None:
    for kind, _ in FONT_TYPES:
        (folder() / f"letra.{kind}").unlink(missing_ok=True)


def logo() -> Path | None:
    for kind, _ in LOGO_TYPES:
        path = folder() / f"logo.{kind}"
        if path.is_file():
            return path
    return None


def logo_size(path: Path) -> tuple[int, int] | None:
    """(width, height) of a PNG or JPG logo, or None if it cannot be read."""
    data = path.read_bytes()
    if data.startswith(LOGO_TYPES[0][1]) and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    index = 2
    while index + 9 < len(data) and data[index] == 0xFF:
        marker, length = data[index + 1], int.from_bytes(data[index + 2:index + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(data[index + 7:index + 9], "big"), int.from_bytes(data[index + 5:index + 7], "big")
        index += 2 + length
    return None


def custom() -> bool:
    brand = load()
    return (brand["logo"] is not None or brand["colores"] != DATASOFI or bool(brand["nombre"])
            or brand["letra"] != "roboto" or brand["fichero_letra"] is not None or brand["pagina"] != PAGE)


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def save(name: str, place: str, colours: list[str], font: str = "roboto", page: dict | None = None) -> None:
    """page: {"pagina", "tarjeta", "texto"} in HEX; None keeps the saved ones (Datasofi's if none)."""
    if place not in PLACES:
        raise BrandError("Elige dónde va el logo")
    if len(colours) != 4 or not all(HEX.fullmatch(c or "") for c in colours):
        raise BrandError("Los colores tienen que ser como #2C3968")
    if font not in FONTS:
        raise BrandError("Elige un tipo de letra de la lista")
    page = load()["pagina"] if page is None else page
    if set(page) != set(PAGE) or not all(HEX.fullmatch(page[key] or "") for key in PAGE):
        raise BrandError("Los colores de la página tienen que ser como #F4F7FB")
    if contrast(page["texto"], page["tarjeta"]) < 4.5:
        raise BrandError("El texto no se leería sobre las tarjetas: elige un texto más claro o más oscuro")
    data = {"nombre": name.strip()[:80], "lugar": place, "colores": [c.upper() for c in colours], "letra": font,
            **{key: page[key].upper() for key in PAGE}}
    _write(folder() / "marca.json", json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def save_logo(data: bytes) -> None:
    if len(data) > LOGO_MAX_BYTES:
        raise BrandError(f"El logo puede pesar como mucho {LOGO_MAX_BYTES // 1000} KB")
    kind = next((kind for kind, start in LOGO_TYPES if data.startswith(start)), None)
    if kind is None:
        raise BrandError("El logo tiene que ser una imagen PNG o JPG")
    remove_logo()
    _write(folder() / f"logo.{kind}", data)
    if not logo_size(folder() / f"logo.{kind}"):
        remove_logo()
        raise BrandError("No se puede leer el logo: prueba a guardarlo otra vez como PNG")


def remove_logo() -> None:
    for kind, _ in LOGO_TYPES:
        (folder() / f"logo.{kind}").unlink(missing_ok=True)


def reset() -> None:
    """Back to Datasofi's brand."""
    remove_logo()
    remove_font()
    (folder() / "marca.json").unlink(missing_ok=True)


def shade(colour: str, white: float) -> str:
    """The colour mixed with white (0: the same, 1: white), for gradients and soft backgrounds."""
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c + (255 - c) * white):02X}" for c in (red, green, blue))


def _luminance(colour: str) -> float:
    def channel(value: int) -> float:
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    red, green, blue = (channel(int(colour[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    """WCAG contrast ratio (1 to 21); 4.5 or more reads well."""
    light, dark = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def dark(brand: dict) -> bool:
    return _luminance(brand["pagina"]["tarjeta"]) < 0.25


def mix(colour: str, other: str, amount: float) -> str:
    """colour moved towards other (0: the same, 1: other)."""
    one = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    two = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(a + (b - a) * amount):02X}" for a, b in zip(one, two))


def page_css(brand: dict) -> str:
    """The page's own colours over the report's style sheet (html.REPORT_CSS). Nothing for Datasofi's."""
    page, main = brand["pagina"], brand["colores"][0]
    # The top bar and the title band carry white text: on a dark page, or with a light main colour, darker ones
    bands = ""
    if dark(brand):
        bar = mix(page["pagina"], "#000000", 0.3)
        bands = (f".topbar{{background:{bar}}}.report-head{{background:linear-gradient(120deg,{page['tarjeta']} 0%,"
                 f"{mix(page['tarjeta'], main, 0.35)} 140%);border:1px solid {mix(page['tarjeta'], page['texto'], 0.16)}}}")
    elif contrast("#FFFFFF", main) < 3:
        bar = mix(main, "#000000", 0.55)
        bands = (f".topbar{{background:{bar}}}.report-head{{background:linear-gradient(120deg,{bar} 0%,"
                 f"{mix(bar, main, 0.5)} 140%)}}")
    if page == PAGE:
        return bands
    card, text, back = page["tarjeta"], page["texto"], page["pagina"]
    line, muted, soft = mix(card, text, 0.16), mix(text, card, 0.35), mix(card, text, 0.06)
    css = (f":root{{--line:{line};--muted:{muted};--soft:{back}}}"
           f"body{{background:{back};color:{text}}}a{{color:{text}}}"
           f".kpi,.panel,.notes,.filters,.table-dialog{{background:{card};border-color:{line};color:{text}}}"
           f".kpi strong,.panel h2,.notes h2,.notes li,.making-of dd,td,.summary-rows dd,.chart-header h2{{color:{text}}}"
           f".chart-size button,.button,.dialog-close,.filter input,.filter select,.dialog-tools input,.chart-controls button,"
           f".source-strip code{{background:{soft};color:{text};border-color:{line}}}"
           f".chart-size button:hover,.chart-size button[aria-pressed=true]{{background:{text};color:{card}}}"
           f"thead th,tbody tr:hover td{{background:{soft}}}th,td{{border-color:{line}}}")
    css += bands
    if dark(brand):
        css += (":root{--ok:#5FD394;--bad:#FF8A80;--shadow:0 10px 30px #0000004d}"
                f".source-strip{{background:{soft};border-color:{line};color:{text}}}.source-link{{color:{text}}}")
    return css


def chart_colours(brand: dict) -> dict:
    """What the charts take from the page: background, text and grid (html.Report)."""
    page = brand["pagina"]
    return {"fondo": page["tarjeta"], "texto": page["texto"], "rejilla": mix(page["tarjeta"], page["texto"], 0.1),
            "linea": mix(page["tarjeta"], page["texto"], 0.2)}


def recolour(text: str, colours: list[str]) -> str:
    """Datasofi's four colours in a style sheet or chart layout, swapped for the brand's."""
    if colours == DATASOFI:
        return text
    for old, new in zip(DATASOFI, colours):
        text = re.sub(re.escape(old), new, text, flags=re.IGNORECASE)
    return re.sub("#3b4a80", shade(colours[0], 0.12), text, flags=re.IGNORECASE)


def restyle(text: str, brand: dict) -> str:
    """recolour() and the company font instead of Roboto, in a style sheet or chart layout."""
    text = recolour(text, brand["colores"])
    stack = FONTS[brand["letra"]][1]
    if brand["letra"] == "roboto":
        return text
    return text.replace("Roboto,Arial,sans-serif", stack).replace("Roboto, Arial, sans-serif", stack)


def font_face(brand: dict) -> str:
    """@font-face for the company's own font, copied next to the report as assets/letra.<ext>."""
    path = brand["fichero_letra"]
    if brand["letra"] != "propia" or path is None:
        return ""
    kind = {"ttf": "truetype", "otf": "opentype"}.get(path.suffix[1:], path.suffix[1:])
    return (f"@font-face{{font-family:SofibotEmpresa;src:url('assets/letra{path.suffix}') format('{kind}');"
            "font-weight:100 900;font-display:swap}")


def excel_font(brand: dict | None = None) -> str:
    return FONTS[(brand or load())["letra"]][2]


def describe() -> str:
    """For the AI's guide: what Sofibot already applies by itself."""
    brand = load()
    names = ("main", "second", "third", "fourth")
    colours = ", ".join(f"{n} {c}" for n, c in zip(names, brand["colores"]))
    who = f' of {brand["nombre"]}' if brand["nombre"] else ""
    page = brand["pagina"]
    shade_note = (f" The page is dark (background {page['pagina']}, cards {page['tarjeta']}, text {page['texto']}): "
                  "Sofibot paints it; never set white backgrounds or dark text in the charts." if dark(brand) else "")
    return (shade_note.strip() + (" " if shade_note else "") + f"Sofibot applies the company brand{who} by itself when the report is built: "
            f"{'the company logo, ' if brand['logo'] else ''}the font ({FONTS[brand['letra']][0]}), header and table "
            "colours, and chart colours in this order: "
            f"{colours}. Do not set other colours unless the style below or the user asks; to colour one series, "
            "use these HEX values.")
