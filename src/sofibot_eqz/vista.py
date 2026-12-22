"""How a report is shown, as a reviewer set it in Revisión (the configuration bar of the preview).

Only display choices, never data or code: per chart its type, visibility, height, full width and
label width; whether each table and the indicators are shown; the starting value of each filter.
Saved as vista.json next to report.json (in the draft, then in reports/<slug>/ on publishing);
projects.run passes it to generate.py as SOFIBOT_VISTA and html.Report applies it in the page.
Published reports have no bar: they stay as the reviewer left them.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

FILE = "vista.json"
CHART = re.compile(r"chart-\d{1,3}")
TABLE = re.compile(r"table-\d{1,3}")
FILTER = re.compile(r"\d{1,3}")
TYPES = ("bar", "hbar", "line")
WIDTHS = ("third", "half", "two_thirds", "full")  # html.WIDTHS
WIDTH_NAMES = {"third": "un tercio", "half": "la mitad", "two_thirds": "dos tercios", "full": "el ancho entero"}
ORDER_MAX = 200
MAX_BYTES = 20_000


def clean(data) -> dict:
    """The configuration, checked: unknown keys and wrong values are refused (ValueError)."""
    if not isinstance(data, dict):
        raise ValueError("La configuración tiene que ser un objeto")
    result: dict = {}
    charts = data.get("graficas") or {}
    if not isinstance(charts, dict):
        raise ValueError("graficas tiene que ser un objeto")
    for key, chart in charts.items():
        if not CHART.fullmatch(str(key)) or not isinstance(chart, dict):
            raise ValueError(f"Gráfica desconocida: {key}")
        item = {}
        if chart.get("tipo") is not None:
            if chart["tipo"] not in TYPES:
                raise ValueError(f"Tipo de gráfica desconocido: {chart['tipo']}")
            item["tipo"] = chart["tipo"]
        if chart.get("oculta"):
            item["oculta"] = True
        if (width := _width(chart.get("ancho"))) is not None:
            item["ancho"] = width
        if chart.get("filas") is not None:
            if chart["filas"] not in (1, 2) or isinstance(chart["filas"], bool):
                raise ValueError("filas tiene que ser 1 o 2")
            item["filas"] = chart["filas"]
        for name, low, high in (("alto", 200, 1600), ("etiquetas", 6, 200)):
            value = chart.get(name)
            if value is not None:
                if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                    raise ValueError(f"{name} tiene que ser un número entre {low} y {high}")
                item[name] = value
        if item:
            result.setdefault("graficas", {})[key] = item
    tables = data.get("tablas") or {}
    if not isinstance(tables, dict):
        raise ValueError("tablas tiene que ser un objeto")
    for key, table in tables.items():
        if not TABLE.fullmatch(str(key)) or not isinstance(table, dict):
            raise ValueError(f"Tabla desconocida: {key}")
        item = {"oculta": True} if table.get("oculta") else {}
        if (width := _width(table.get("ancho"))) is not None:
            item["ancho"] = width
        if item:
            result.setdefault("tablas", {})[key] = item
    kpis = data.get("indicadores") or {}
    if not isinstance(kpis, dict):
        raise ValueError("indicadores tiene que ser un objeto")
    if kpis.get("oculta"):
        result["indicadores"] = {"oculta": True}
    filters = data.get("filtros") or {}
    if not isinstance(filters, dict):
        raise ValueError("filtros tiene que ser un objeto")
    for key, values in filters.items():
        if (not FILTER.fullmatch(str(key)) or not isinstance(values, list) or not 1 <= len(values) <= 2
                or not all(isinstance(v, str) and (v == "" or v.isdigit()) and len(v) <= 6 for v in values)):
            raise ValueError(f"Filtro desconocido: {key}")
        result.setdefault("filtros", {})[str(key)] = values
    order = data.get("orden")
    if order is not None:
        if (not isinstance(order, list) or len(order) > ORDER_MAX or len(set(map(str, order))) != len(order)
                or not all(isinstance(key, str) and (CHART.fullmatch(key) or TABLE.fullmatch(key)) for key in order)):
            raise ValueError("orden tiene que ser una lista de tarjetas sin repetir")
        if order:
            result["orden"] = order
    if len(json.dumps(result)) > MAX_BYTES:
        raise ValueError("La configuración es demasiado grande")
    return result


def _width(value):
    """The width of a card: one of WIDTHS; True (earlier versions: "full width") is "full"."""
    if value is None or value is False:
        return None
    if value is True:
        return "full"
    if value not in WIDTHS:
        raise ValueError(f"Ancho desconocido: {value}")
    return value


def read(folder: Path) -> dict:
    """The configuration saved in a report's folder ({} without one or if it is broken)."""
    try:
        return clean(json.loads((folder / FILE).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def save(folder: Path, data) -> dict:
    data = clean(data)
    path = folder / FILE
    if not data:
        path.unlink(missing_ok=True)
        return data
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return data


def from_environment() -> dict:
    """What projects.run passed to generate.py, for html.Report."""
    try:
        return clean(json.loads(os.environ.get("SOFIBOT_VISTA") or "{}"))
    except ValueError:
        return {}


# Which chart settings each option of the bar covers (plantillas.BAR_OPTIONS)
CHART_FIELDS = {"tipo": ("tipo",), "ver": ("oculta",), "tamano": ("alto", "ancho", "filas"), "etiquetas": ("etiquetas",)}


def restrict(new: dict, old: dict, allowed: dict[str, bool]) -> dict:
    """The new configuration, keeping the old values of what the reviewers may not change."""
    new, old = clean(new), clean(old)
    charts = {}
    for key in set(new.get("graficas", {})) | set(old.get("graficas", {})):
        item = dict(new.get("graficas", {}).get(key, {}))
        before = old.get("graficas", {}).get(key, {})
        for option, fields in CHART_FIELDS.items():
            if not allowed.get(option, True):
                for field in fields:
                    item.pop(field, None)
                    if field in before:
                        item[field] = before[field]
        if item:
            charts[key] = item
    result = {key: value for key, value in new.items() if key != "graficas"}
    if charts:
        result["graficas"] = charts
    tables = {}
    for key in set(new.get("tablas", {})) | set(old.get("tablas", {})):
        item = dict(new.get("tablas", {}).get(key, {}))
        before = old.get("tablas", {}).get(key, {})
        for option, field in (("ver", "oculta"), ("tamano", "ancho")):
            if not allowed.get(option, True):
                item.pop(field, None)
                if field in before:
                    item[field] = before[field]
        if item:
            tables[key] = item
    result.pop("tablas", None)
    if tables:
        result["tablas"] = tables
    for option, keys in (("ver", ("indicadores",)), ("filtros", ("filtros",)), ("orden", ("orden",))):
        if not allowed.get(option, True):
            for key in keys:
                result.pop(key, None)
                if key in old:
                    result[key] = old[key]
    return clean(result)


TYPE_NAMES = {"bar": "barras verticales", "hbar": "barras horizontales", "line": "líneas"}


def for_the_ai(data: dict) -> list[str]:
    """The reviewer's view in words for the AI that writes the code (draft_status). Never the values of
    the filters: a starting value (a year, a store) is client data; only that a filter has one."""
    data = clean(data)
    lines = []
    number = lambda key: int(key.split("-")[1]) + 1  # chart-N / table-N: the N-th thing the code adds (html.py)
    for key, item in sorted(data.get("graficas", {}).items(), key=lambda pair: number(pair[0])):
        said = []
        if item.get("oculta"):
            said.append("oculta")
        if item.get("tipo"):
            said.append(TYPE_NAMES[item["tipo"]])
        if item.get("ancho"):
            said.append(f"ancho: {WIDTH_NAMES[item['ancho']]}")
        if item.get("filas"):
            said.append(f"{item['filas']} fila{'s' if item['filas'] == 2 else ''} de alto")
        if item.get("alto"):
            said.append(f"alto {item['alto']} px")
        if item.get("etiquetas"):
            said.append(f"etiquetas de {item['etiquetas']} caracteres por línea")
        if said:
            lines.append(f"Elemento {number(key)} (una gráfica): " + ", ".join(said))
    for key, item in sorted(data.get("tablas", {}).items(), key=lambda pair: number(pair[0])):
        said = (["oculta"] if item.get("oculta") else []) + ([f"ancho: {WIDTH_NAMES[item['ancho']]}"] if item.get("ancho") else [])
        if said:
            lines.append(f"Elemento {number(key)} (una tabla o un resumen): " + ", ".join(said))
    if data.get("orden"):
        lines.append("Orden de las tarjetas en la página: elementos " + ", ".join(str(number(key)) for key in data["orden"]))
    if data.get("indicadores", {}).get("oculta"):
        lines.append("Indicadores (KPI): ocultos")
    for key in sorted(data.get("filtros", {}), key=int):
        lines.append(f"Filtro {int(key) + 1}: el revisor eligió con qué valor se abre (el valor no se muestra)")
    if lines:
        lines.insert(0, "Elemento N = lo N-ésimo que añade el código (gráficas, tablas y notas, en orden). "
                        "Si cambias ese orden o añades o quitas elementos, díselo al revisor: tendrá que revisar esta configuración.")
    return lines
