"""The company's brand on its reports: logo, name and colours (Administración → Estilo de los informes).

Saved in reports/.marca/ (marca.json and the logo): no data and nothing secret. Read when a report is
built (html.Report, excel.Workbook), so reports already published take it when they are built again.
Without a saved brand, Datasofi's.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

from . import config

DATASOFI = ["#2C3968", "#D16B1B", "#279CDB", "#5DAEAB"]  # main, second, third, fourth
PLACES = {"barra": "En la barra de arriba, en lugar del logo de Datasofi",
          "cabecera": "En la cabecera del informe, a la derecha del título",
          "ambos": "En los dos sitios"}
LOGO_MAX_BYTES = 500_000
LOGO_TYPES = (("png", b"\x89PNG\r\n\x1a\n"), ("jpg", b"\xff\xd8\xff"))  # no SVG: it can carry scripts
HEX = re.compile(r"#[0-9A-Fa-f]{6}")


class BrandError(ValueError):
    pass


def folder() -> Path:
    return config.REPORTS_DIR / ".marca"


def load() -> dict:
    """{"nombre", "lugar", "colores": [4 HEX], "logo": Path or None}; Datasofi's when nothing is saved."""
    try:
        saved = json.loads((folder() / "marca.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    colours = saved.get("colores") if isinstance(saved.get("colores"), list) else []
    colours = [c if isinstance(c, str) and HEX.fullmatch(c) else d
               for c, d in zip(colours + DATASOFI[len(colours):], DATASOFI)]
    place = saved.get("lugar") if saved.get("lugar") in PLACES else "barra"
    name = saved.get("nombre") if isinstance(saved.get("nombre"), str) else ""
    return {"nombre": name[:80], "lugar": place, "colores": [c.upper() for c in colours], "logo": logo()}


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
    return brand["logo"] is not None or brand["colores"] != DATASOFI or bool(brand["nombre"])


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def save(name: str, place: str, colours: list[str]) -> None:
    if place not in PLACES:
        raise BrandError("Elige dónde va el logo")
    if len(colours) != 4 or not all(HEX.fullmatch(c or "") for c in colours):
        raise BrandError("Los colores tienen que ser como #2C3968")
    data = {"nombre": name.strip()[:80], "lugar": place, "colores": [c.upper() for c in colours]}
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
    (folder() / "marca.json").unlink(missing_ok=True)


def shade(colour: str, white: float) -> str:
    """The colour mixed with white (0: the same, 1: white), for gradients and soft backgrounds."""
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c + (255 - c) * white):02X}" for c in (red, green, blue))


def recolour(text: str, colours: list[str]) -> str:
    """Datasofi's four colours in a style sheet or chart layout, swapped for the brand's."""
    if colours == DATASOFI:
        return text
    for old, new in zip(DATASOFI, colours):
        text = re.sub(re.escape(old), new, text, flags=re.IGNORECASE)
    return re.sub("#3b4a80", shade(colours[0], 0.12), text, flags=re.IGNORECASE)


def describe() -> str:
    """For the AI's guide: what Sofibot already applies by itself."""
    brand = load()
    names = ("main", "second", "third", "fourth")
    colours = ", ".join(f"{n} {c}" for n, c in zip(names, brand["colores"]))
    who = f' of {brand["nombre"]}' if brand["nombre"] else ""
    return (f"Sofibot applies the company brand{who} by itself when the report is built: "
            f"{'the company logo, ' if brand['logo'] else ''}header and table colours, and chart colours in this order: "
            f"{colours}. Do not set other colours unless the style below or the user asks; to colour one series, "
            "use these HEX values.")
