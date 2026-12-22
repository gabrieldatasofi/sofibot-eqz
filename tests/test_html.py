from datetime import date, datetime
from decimal import Decimal
import json
import re

import pytest

from sofibot_eqz import Chart, Report
from sofibot_eqz.html import display_value, excel_value


def payloads(html: str, kind: str) -> list[dict]:
    return [json.loads(text) for text in re.findall(rf'<script type="application/json" class="{kind}">(.*?)</script>', html)]


def test_cells_are_shown_formatted_and_keep_real_values_for_excel():
    report = Report("Informe", lang="es")
    report.add_table("Tiendas", ["Tienda", "Mes", "Ventas", "Margen %", "Unidades"],
                     [["Centro", date(2026, 1, 1), Decimal("1234.5"), 0.125, 1200],
                      ["Norte", date(2026, 2, 1), None, None, 3]],
                     formats={"Mes": "month", "Ventas": "eur", "Margen %": "percent"}, filters=["Tienda"])
    data = payloads(report.render(), "explorer-data")[0]
    assert data["kinds"] == [None, "month", "eur", "percent", "integer"]
    assert data["rows"][0] == ["Centro", "ene 2026", "1.234,50 €", "12,5 %", "1.200"]
    assert data["rows"][1][2:4] == ["", ""]
    assert data["values"] == {"1": [46023, 46054], "2": [1234.5, None], "3": [0.125, None], "4": [1200, 3]}


def test_every_table_and_chart_has_an_excel_button_unless_disabled():
    report = Report("Informe", lang="es")
    report.add_table("Interactiva", ["a"], [["x"]], filters=[])
    report.add_table("Estática", ["a"], [["x"]])
    report.add_table("Sin descarga", ["a"], [["x"]], download=False)
    report.add_chart(Chart.bar("Barras", ["x"], [1]))
    report.add_chart(Chart(title="Sin descarga", traces=[], download=False))
    html = report.render()
    assert html.count("data-download-table=") == 2
    assert html.count("data-download-chart=") == 1
    assert len(payloads(html, "table-data")) == 1  # the static table carries its rows for the download


def test_text_cells_are_kept_as_they_are():
    report = Report("Informe")
    report.add_table("T", ["Tienda", "Ventas"], [["A", "1,234.50"]], filters=[])
    data = payloads(report.render(), "explorer-data")[0]
    assert data["rows"] == [["A", "1,234.50"]] and data["values"] == {}


def test_display_and_excel_values():
    assert display_value(1234.5, "usd", "en") == "$1,234.50"
    assert display_value(datetime(2026, 1, 31, 14, 30), None, "es") == "31/01/2026 14:30"
    assert display_value(float("nan"), "number", "es") == ""
    assert excel_value(datetime(1900, 1, 1, 12)) == 2.5
    assert excel_value(True) == "True"


def test_invalid_tables_are_rejected():
    with pytest.raises(ValueError):
        Report("t").add_table("T", ["a"], [[1]], formats={"a": "pesetas"})
    with pytest.raises(ValueError):
        Report("t").add_table("T", ["a", "b"], [[1]])


def test_dashboard_visuals(tmp_path):
    """Donut, gauge, treemap, combo, grouped bars, area, KPI with change and summary card."""
    from sofibot_eqz import Chart, Report

    report = Report("Cuadro", lang="es")
    report.add_kpi("Ingresos", 580450, format="integer", change=0.125)
    report.add_kpi("Gastos", 320750, format="integer", change=0.082, higher_is_better=False)
    report.add_chart(Chart.donut("Partes", ["A", "B"], [3, 1], center="4"))
    report.add_chart(Chart.gauge("Margen", 0.285, maximum=0.5, target=0.3, format="percent"))
    report.add_chart(Chart.treemap("Canales", ["Web", "Tienda"], [7, 3]))
    report.add_chart(Chart.combo("Ventas", ["Ene", "Feb"], [1, 2], [1, 3], bar_name="Ventas", line_name="Acumulado"))
    report.add_chart(Chart.bars("Años", ["T1", "T2"], {"2025": [1, 2], "2026": [2, 3]}, stacked=True))
    report.add_chart(Chart.area("Visitas", ["Ene", "Feb"], {"Europa": [1, 2]}))
    report.add_chart(Chart.bar("Top", ["x"], [1], orientation="h", show_values=True))
    report.add_summary("Trimestre", [("Actual", 180200, "eur"), ("Crecimiento", 0.123, "change"), ("Proyección", None)])
    report.write(tmp_path / "out")
    text = (tmp_path / "out" / "index.html").read_text(encoding="utf-8")
    assert "580.450" in text and "▲" in text and 'class="trend up"' in text and 'class="trend down"' in text  # costs up: red
    assert "180.200,00 €" in text and "+12,3 %" in text and "—" in text and 'class="panel table-panel summary' in text
    for kind in ('"type": "indicator"', '"type": "treemap"', '"hole": 0.6', '"yaxis": "y2"', '"barmode": "stack"', '"fill": "tozeroy"',
                 '"texttemplate"', '"separators": ",."'):
        assert kind in text or kind.replace(": ", ":") in text, kind
    import pytest
    with pytest.raises(ValueError):
        report.add_summary("Mal", [("solo nombre",)])


def test_cards_in_thirds_and_two_rows(tmp_path):
    import pytest

    from sofibot_eqz import Chart, Report

    report = Report("Cuadro", lang="es")
    report.add_chart(Chart.line("Evolución", ["a", "b"], [1, 2]), width="two_thirds")
    report.add_summary("Resumen", [("Total", 3, "integer")], width="third")
    report.add_chart(Chart.bar("Ranking", ["x"], [1], orientation="h"), width="third", tall=True)
    page = report.render()
    assert 'class="panel w-two"' in page and 'class="panel table-panel summary w-third"' in page
    assert 'class="panel w-third tall"' in page and "height:848px" in page  # 380 * 2 + 88
    with pytest.raises(ValueError):
        report.add_chart(Chart.line("x", [], []), width="quarter")
    with pytest.raises(ValueError):
        report.add_table("t", ["a"], [[1]], width="cuarto")
