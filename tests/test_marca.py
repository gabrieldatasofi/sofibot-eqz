"""The company brand on reports (marca.py): logo and colours chosen by an administrator."""
import base64
import struct
import zlib

import pytest

from sofibot_eqz import Chart, Report, Workbook, drafts, marca, plantillas


@pytest.fixture
def template(folders):
    """A template in use, so that marca.save() and the rest change it."""
    return plantillas.create("Prueba", "ana")


def png(width=120, height=40) -> bytes:
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_without_a_brand_reports_keep_datasofi(folders, tmp_path):
    assert marca.load() == {"nombre": "", "lugar": "barra", "colores": marca.DATASOFI, "letra": "roboto",
                            "logo": None, "fichero_letra": None, "pagina": marca.PAGE}
    page = Report("Ventas").render()
    assert "datasofi-white.png" in page and "<span class=\"company-logo" not in page and "#2C3968" in page


def test_the_brand_changes_colours_logo_and_excel(template, tmp_path):
    marca.save("Ejemplo S.A.", "ambos", ["#112233", "#aa5500", "#00AA00", "#0000AA"])
    marca.save_logo(png())
    assert marca.load()["colores"] == ["#112233", "#AA5500", "#00AA00", "#0000AA"] and marca.custom()
    assert marca.logo_size(marca.logo()) == (120, 40)
    report = Report("Ventas")
    report.add_chart(Chart.bar("Ventas por tienda", ["A", "B"], [1, 2]))
    index = report.write(tmp_path / "out")
    page = index.read_text(encoding="utf-8")
    assert "#2C3968" not in page.upper() and "#D16B1B" not in page.upper() and "#112233" in page
    assert page.count('src="assets/marca.png"') == 2 and 'alt="Ejemplo S.A."' in page
    assert (tmp_path / "out" / "assets" / "marca.png").read_bytes() == png()
    workbook = Workbook("Ventas")
    workbook.add_sheet("Tiendas", ["Tienda"], [("A",)])
    workbook.write(tmp_path / "out" / "ventas.xlsx")  # with the logo on the Info sheet
    assert "#112233" in drafts.report_guide() and "the company logo" in drafts.report_guide()
    marca.reset()
    assert not marca.custom() and marca.logo() is None


@pytest.mark.parametrize("data", [b"<svg onload=alert(1)>", b"GIF89a", png() + b"x" * marca.LOGO_MAX_BYTES])
def test_only_small_png_or_jpg_logos(template, data):
    with pytest.raises(marca.BrandError):
        marca.save_logo(data)
    assert marca.logo() is None


def test_colours_and_places_are_checked(template):
    with pytest.raises(marca.BrandError):
        marca.save("", "barra", ["red", "#000000", "#000000", "#000000"])
    with pytest.raises(marca.BrandError):
        marca.save("", "suelo", ["#000000"] * 4)


def test_charts_make_room_for_long_labels_and_can_be_resized(folders):
    report = Report("Ventas")
    report.add_chart(Chart.bar("Ventas por producto", ["Un nombre de producto muy largo"], [1], orientation="h"))
    page = report.render()
    assert '"automargin": true' in page and 'data-size="taller"' in page and 'data-size="wider"' in page
    assert "resize:vertical" in page



def test_the_company_chooses_the_font(template, tmp_path):
    marca.save("", "barra", marca.DATASOFI, "georgia")
    report = Report("Ventas")
    report.add_chart(Chart.bar("Ventas", ["A"], [1]))
    page = report.render()
    assert "Georgia,'Times New Roman',serif" in page and "Roboto,Arial,sans-serif" not in page
    assert 'name val="Georgia"' in page and marca.excel_font() == "Georgia" and "Georgia" in drafts.report_guide()
    Workbook("Ventas").add_sheet("Tiendas", ["Tienda"], [("A",)]).write(tmp_path / "v.xlsx")


def test_the_company_uploads_its_own_font(template, tmp_path):
    marca.save("", "barra", marca.DATASOFI, "propia")
    assert marca.load()["letra"] == "roboto"  # without its file, Roboto
    marca.save_font(b"wOF2" + b"\x00" * 100)
    report = Report("Ventas")
    page = report.render()
    assert "@font-face{font-family:SofibotEmpresa;src:url('assets/letra.woff2') format('woff2')" in page
    report.write(tmp_path / "out")
    assert (tmp_path / "out" / "assets" / "letra.woff2").is_file() and marca.excel_font() == "Arial"
    for wrong in (b"<script>", b"wOF2" + b"x" * marca.FONT_MAX_BYTES):
        with pytest.raises(marca.BrandError):
            marca.save_font(wrong)
    with pytest.raises(marca.BrandError):
        marca.save("", "barra", marca.DATASOFI, "comic-sans")
    marca.reset()
    assert marca.font_file() is None and marca.load()["letra"] == "roboto"


def test_untouched_copies_of_an_earlier_datasofi_guide_get_the_current_one(folders):
    import subprocess

    first = plantillas.create("Antigua", "test")
    edited = plantillas.create("Cambiada", "test")
    try:
        old = subprocess.run(["git", "show", "55ed81a:src/sofibot_eqz/guia_de_estilo.md"], capture_output=True,
                             check=True, cwd=plantillas.TEMPLATE.parents[2]).stdout.decode("utf-8")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("needs the git history of the earlier guide")
    (plantillas.folder(first) / "guia.md").write_text(old, encoding="utf-8")
    (plantillas.folder(edited) / "guia.md").write_text(old + "\n- Una línea nuestra.\n", encoding="utf-8")
    plantillas.ensure()
    assert plantillas.guide(first) == plantillas.datasofi_guide()
    assert plantillas.history(first)  # the earlier text stays in its history
    assert "Una línea nuestra" in plantillas.guide(edited)  # edited by someone: left as it is
    plantillas.ensure()
    assert len(plantillas.history(first)) == 1


def test_datasofi_template_cannot_change_and_can_be_hidden(folders):
    plantillas.ensure()
    assert plantillas.active_id() == plantillas.DATASOFI and plantillas.info(plantillas.DATASOFI)["fija"]
    assert plantillas.guide(plantillas.DATASOFI) == plantillas.datasofi_guide()
    for change in (lambda: plantillas.save(plantillas.DATASOFI, "x", "Otra", "## A", lambda: None),
                   lambda: plantillas.delete(plantillas.DATASOFI),
                   lambda: plantillas.set_hidden(plantillas.DATASOFI, True)):  # in use: cannot be hidden
        with pytest.raises(plantillas.TemplateError):
            change()
    copy = plantillas.create("Nuestra", "x", plantillas.DATASOFI)
    assert plantillas.guide(copy) == plantillas.datasofi_guide() and not plantillas.info(copy)["fija"]
    plantillas.use(copy)
    plantillas.set_choosable(plantillas.DATASOFI, True)
    plantillas.set_hidden(plantillas.DATASOFI, True)
    assert plantillas.DATASOFI not in {t["id"] for t in plantillas.choices_for("ana@empresa.test", ("Sofibot.Autor",))}
    assert plantillas.DATASOFI in {t["id"] for t in plantillas.choices_for("gema@empresa.test", ("Sofibot.Plantillas",))}
    with pytest.raises(plantillas.TemplateError):
        plantillas.use(plantillas.DATASOFI)  # hidden: show it first
    plantillas.set_hidden(plantillas.DATASOFI, False)
    plantillas.use(plantillas.DATASOFI)
    plantillas.set_hidden(copy, True)  # any template, not only Datasofi's
    assert plantillas.hidden(copy) and copy not in {t["id"] for t in plantillas.choices_for("ana@empresa.test", ("Sofibot.Autor",))}


def test_the_editable_copy_earlier_versions_made_is_renamed(folders):
    earlier = plantillas.create(plantillas.DATASOFI_NAME, "Sofibot")
    plantillas.ensure()
    assert plantillas.info(earlier)["nombre"] == "Copia de la plantilla de Datasofi"
    assert plantillas.active_id() == earlier  # what was in use stays in use



def test_dashboard_templates_come_with_sofibot(folders):
    """A light and a dark dashboard template: fixed like Datasofi's, with their page colours and guide."""
    from sofibot_eqz import plantillas
    from sofibot_eqz.html import Chart

    plantillas.ensure()
    assert plantillas.fixed("panelclaro") and plantillas.fixed("panelnoche")
    assert "Chart.treemap" in plantillas.guide("panelclaro") and "oscuro" in plantillas.guide("panelnoche")
    from sofibot_eqz import ajustes

    assert ajustes.load(plantillas.folder("panelclaro")) == ajustes.DASHBOARD  # the layout, in the settings
    with marca.using(plantillas.folder("panelnoche")):
        brand = marca.load()
        assert marca.dark(brand) and marca.contrast(brand["pagina"]["texto"], brand["pagina"]["tarjeta"]) >= 4.5
        report = Report("Cuadro", lang="es")
        report.add_chart(Chart.bar("x", ["a"], [1]))
        page = report.render()
    assert "#222D4A" in page and "body{background:#18213A" in page and '"paper_bgcolor": "#222D4A"' in page.replace('":"', '": "')
    with pytest.raises(plantillas.TemplateError):
        plantillas.save("panelnoche", "nadie", "Otro", "x", lambda: None)
    copy = plantillas.create("Mi cuadro", "gema", source="panelnoche")
    assert "oscuro" in plantillas.guide(copy) and not plantillas.fixed(copy)
    with marca.using(plantillas.folder(copy)):
        with pytest.raises(marca.BrandError):  # dark text on dark cards does not read
            marca.save("", "barra", marca.DATASOFI, "roboto", {"pagina": "#18213A", "tarjeta": "#222D4A", "texto": "#2C3968"})
    index = plantillas.preview("panelclaro")
    assert index.is_file() and "Un ratio frente a su objetivo" in index.read_text(encoding="utf-8")



def test_the_settings_are_a_block_of_the_guide(folders):
    """Form and block are the same settings: written from marca.json and esquema.json, read back on save."""
    from sofibot_eqz import ajustes, plantillas

    plantillas.ensure()
    with marca.using(plantillas.folder(plantillas.DATASOFI)):
        base = ajustes.current()
    assert base["tarjetas"] == ajustes.DATASOFI["tarjetas"]
    block = ajustes.block(base)
    lines, body = ajustes.split(block + "## Tono\n\nCercano.\n")
    assert ajustes.parse(lines, base) == base and body == "## Tono\n\nCercano.\n"
    changed = ajustes.parse("letra: georgia\ncolores: #111111, #222222, #333333, #444444\nindicadores: 3\ntarjetas:\n"
                            "  - dos tercios, 2 filas, linea: evolución\n  - un tercio, resumen: cifras", base)
    assert changed["letra"] == "georgia" and changed["indicadores"] == 3 and changed["pagina"] == base["pagina"]
    assert changed["tarjetas"] == [{"tipo": "linea", "ancho": "two_thirds", "filas": 2, "para": "evolución"},
                                   {"tipo": "resumen", "ancho": "third", "filas": 1, "para": "cifras"}]
    for wrong in ("colores: rojo", "letra: comic", "tarjetas:\n  - un tercio, 2 filas, tabla", "otra: cosa", "  - un tercio, donut"):
        with pytest.raises(ajustes.SettingsError, match="ajustes"):
            ajustes.parse(wrong, base)
    with pytest.raises(ajustes.SettingsError):
        ajustes.split("---\nletra: arial\nsin cerrar")
    errors, warnings = ajustes.check("Los negativos en #E53935.\nEl primero en #2C3968.\nLetra Georgia en los títulos.\n"
                                     "El ranking a dos tercios.", base)
    assert len(errors) == 2 and "Línea 1" in errors[0] and "Línea 3" in errors[1] and "Línea 4" in warnings[0]
    words = ajustes.describe(base)
    assert 'width="full"' in words and "Chart.bar(..., orientation=\"h\", show_values=True)" in words
    assert ajustes.describe(ajustes.EMPTY) == ""

