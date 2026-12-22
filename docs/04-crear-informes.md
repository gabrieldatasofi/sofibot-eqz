# 04 · Crear informes

Cada informe es una carpeta dentro de `reports/` con dos ficheros:

```
reports/
├── gold_schema.json              estructura de las tablas Gold (sofibot schema)
└── ventas-tiendas/               un proyecto de informe; el nombre de la carpeta es su "slug"
    ├── report.json               nombre, descripción y tablas Gold que lee
    └── generate.py               consultas a Gold y contenido del informe (Python)
```

`report.json`:

```json
{
  "slug": "ventas-tiendas",
  "name": "Ventas por tienda",
  "description": "Ventas y margen de los últimos 12 meses por tienda",
  "tables": ["gold.ventas_mes_tienda"]
}
```

`tables` es obligatorio: lista **todas** las tablas Gold que lee el informe. El build falla
si una consulta lee una tabla Gold que no está en la lista. Con inicio de sesión por Entra
ID, es lo que decide quién ve el informe
([09 · Inicio de sesión con Entra ID](09-inicio-sesion-entra.md)).

`sofibot build ventas-tiendas` ejecuta `generate.py` y deja el resultado en
`output/ventas-tiendas/`:

```
output/ventas-tiendas/
├── index.html                    página del informe (con gráficos y tablas interactivas)
├── ventas-tiendas.xlsx           fichero Excel, descargable desde el portal y desde la página
└── assets/, plotly.min.js        tipografías y librería de gráficos (funciona sin internet)
```

Un informe puede generar **solo la página**, **solo el Excel** o **las dos cosas**.

## 1. Crear el proyecto

```bash
docker compose run --rm sofibot sofibot new ventas-tiendas \
    --name "Ventas por tienda" --table gold.ventas_mes_tienda \
    --description "Ventas y margen de los últimos 12 meses por tienda"
```

- `slug` (`ventas-tiendas`): minúsculas, números y guiones. Es el nombre de la carpeta y de la URL.
- `--table`: la tabla Gold principal del informe. Queda en `tables` de `report.json`. Si
  el informe lee más tablas, añadirlas allí.

El proyecto creado **funciona sin tocar nada**: exporta la tabla completa a una página con
tabla filtrable y a un Excel. Pruébalo en el portal: en **Revisión**, abre el informe y pulsa
**Generar vista previa**.

Después se edita `generate.py` para darle el contenido que se quiera.

## 2. Estructura de `generate.py`

```python
from sofibot_eqz import Chart, Gold, Report, TableSource, Workbook

PROJECT = Path(__file__).resolve().parent
TABLE = "gold.ventas_mes_tienda"


def generate(output: Path) -> None:
    gold = Gold()
    with gold.connect() as con:                                       # 1. leer de Gold
        columns, rows = gold.query(
            f"SELECT tienda, SUM(ventas_eur) AS ventas FROM {TABLE} "
            "WHERE mes BETWEEN ? AND ? GROUP BY tienda ORDER BY ventas DESC",
            [date(2026, 1, 1), date(2026, 6, 1)], connection=con)

    report = Report.from_manifest(PROJECT, lang="es")                 # 2. página web
    report.add_kpi("Ventas", f"{sum(r[1] for r in rows):,.0f} €")
    report.add_chart(Chart.bar("Ventas por tienda", [r[0] for r in rows], [float(r[1]) for r in rows]))
    report.add_link("Descargar Excel", "ventas.xlsx")
    report.write(output)

    workbook = Workbook.from_manifest(PROJECT)                        # 3. Excel
    workbook.add_sheet("Tiendas", columns, rows, formats={"ventas": "eur"}, source=TABLE)
    workbook.write(output / "ventas.xlsx")
```

El final del fichero (`if __name__ == "__main__": ...`) lo deja la plantilla y no hay que tocarlo.

## 3. Leer de Gold

| Método | Devuelve |
|---|---|
| `gold.query(sql, [parámetros], connection=con)` | `(columnas, filas)`: lista de nombres y lista de tuplas |
| `gold.dataframe(sql, [parámetros], connection=con)` | un `pandas.DataFrame` |

Reglas:

- Abrir **una conexión por informe** (`with gold.connect() as con:`) y pasarla a cada consulta.
- Los valores variables (fechas, códigos) siempre como **parámetros `?`**, nunca pegados en el texto del SQL.
- Solo se puede leer el esquema Gold: cualquier otra tabla da error de permisos.
- Los tipos llegan como tipos Python: `date`/`datetime` para fechas, `Decimal` para
  `decimal`, `int`, `str` y `None` para `NULL`.
- Cada consulta tiene un tiempo máximo (`SQLSERVER_QUERY_TIMEOUT`, 300 s por defecto).

## 4. Página web: `Report`

```python
report = Report.from_manifest(PROJECT, subtitle="01/2026 – 06/2026", kpi_columns=4, lang="es")
```

| Método | Qué añade |
|---|---|
| `add_kpi(etiqueta, valor, detail="", format=None, change=None, higher_is_better=True)` | Tarjeta KPI. `format`: `integer`, `number`, `percent` (0,25 → 25 %), `eur` o `currency` (USD). `change`: cambio frente al periodo anterior, con flecha ▲ / ▼ en verde o rojo (`higher_is_better=False` para gastos); `change_format="pp"` en puntos porcentuales |
| `add_chart(Chart.bar(título, etiquetas, valores, orientation="v"/"h", show_values=False))` | Barras; `show_values=True` escribe el valor en cada barra |
| `add_chart(Chart.bars(título, etiquetas, {"2025": [...], "2026": [...]}, stacked=False))` | Varias series de barras, juntas o apiladas |
| `add_chart(Chart.line(...))` / `Chart.area(título, etiquetas, valores o {nombre: valores})` | Líneas; área rellena bajo la línea |
| `add_chart(Chart.combo(título, etiquetas, barras, línea, bar_name=, line_name=))` | Barras con una línea encima y su propio eje a la derecha (ventas y acumulado) |
| `add_chart(Chart.donut(título, etiquetas, valores, center=""))` / `Chart.pie` / `Chart.treemap` | Partes de un total con su porcentaje |
| `add_chart(Chart.gauge(título, valor, maximum=, target=None, format="percent"))` | Medidor: un valor frente a un objetivo |
| `add_summary(título, [(nombre, valor, formato), ...])` | Tarjeta de pares nombre–valor (trimestre actual, anterior, crecimiento) |
| `add_chart(Chart(título, trazas, views={"Ventas": trazas1, "Margen": trazas2}))` | Gráfico [Plotly](https://plotly.com/javascript/) libre, con botones para cambiar de vista |
| `add_table(título, columnas, filas, formats={...}, filters=[...], source=TableSource(TABLE, "gold"))` | Tabla. Con `filters` es interactiva: búsqueda, desplegables por columna y orden. `filters=[]` = solo búsqueda y orden |
| `add_link(texto, href)` | Enlace bajo el título, por ejemplo al Excel |
| `add_note(texto)` | Nota al final (periodo, fuente, definiciones) |

Las gráficas, tablas y resúmenes son tarjetas en una rejilla de seis columnas: un tercio
(`width="third"`), la mitad (`"half"`), dos tercios (`"two_thirds"`) o el ancho entero
(`"full"`). `report.add_chart(gráfica, width="third", tall=True)` elige el ancho y hace la
tarjeta de dos filas de alto (por ejemplo, un ranking al lado de dos donuts). Las tarjetas
rellenan solas los huecos; en pantallas estrechas, los tercios pasan a mitades y, en el móvil,
todo va en una columna.

Las celdas de las tablas se pasan como **valores reales** (números, fechas, `Decimal`), con
`formats` igual que en `Workbook` (ver la tabla de formatos del apartado 5): la página los
muestra formateados (`1.234,50 €`, `12,5 %`, `ene 2026`) y ordena por el valor real. Las
columnas sin formato lo toman de sus valores. Un texto (por ejemplo `"Sin datos"`) se
muestra tal cual.

```python
report.add_table("Tiendas", ["Tienda", "Ventas", "Margen %"],
                 [[r[0], r[1], r[2] / r[1] if r[1] else "Sin datos"] for r in filas],
                 formats={"Ventas": "eur", "Margen %": "percent"}, filters=["Tienda"])
```

### Botón Excel en cada tabla y gráfico

Cada tabla y cada gráfico lleva un botón **Excel** que descarga ese elemento solo, en un
fichero con una hoja:

- **Tabla interactiva** (con `filters`): las filas que cumplen la búsqueda y los filtros
  aplicados en ese momento (todas, no solo la página visible), en el orden de pantalla.
- **Tabla sin filtros**: todas sus filas.
- **Gráfico**: los datos de la vista que se está viendo (una columna por serie).
- Con **barra de filtros** (apartado siguiente): lo que muestra el gráfico o la tabla con los
  filtros aplicados. Así cada persona se descarga su Excel a medida.

El fichero se genera en el navegador con los datos que ya están en la página; no consulta
la base de datos. Lleva números y fechas reales con su formato, cabecera Datasofi y filtros
de Excel. Por eso solo contiene lo que la página tiene: si la tabla de la página está
recortada (por ejemplo, las 1.000 primeras filas), el botón descarga como mucho esas filas.
Los extractos grandes van en el Excel del informe (`Workbook`).

Para quitar el botón: `add_table(..., download=False)` o `Chart(..., download=False)`.

### Barra de filtros: informes interactivos

Un informe puede llevar una barra de filtros (periodo, país, tienda…) fija arriba de la
página. Al cambiar un filtro se recalculan en el navegador los KPIs, los gráficos y las
tablas que dependen de ella, y sus botones Excel descargan lo filtrado.

```python
from sofibot_eqz import Distinct, Ratio, Report, Sum

rows = gold.query(f"SELECT month, store_name, country, sales_eur, profit_eur FROM {TABLE} "
                  "WHERE month BETWEEN ? AND ?", [primero, ultimo], connection=con)[1]

report.add_dataset("ventas", ["Mes", "Tienda", "País", "Ventas", "Margen"], rows,
                   formats={"Mes": "month", "Ventas": "eur", "Margen": "eur"})
report.add_filter("Periodo", "Mes", kind="range", default=(desde, ultimo))  # desde / hasta
report.add_filter("País", "País")                                            # uno o todos

report.add_dynamic_kpi("Ventas", "ventas", Sum("Ventas"), format="eur")
report.add_dynamic_kpi("Margen %", "ventas", Ratio("Margen", "Ventas"), format="percent")
report.add_dynamic_kpi("Tiendas", "ventas", Distinct("Tienda"), format="integer")

report.add_dynamic_chart("Evolución", "ventas", {"Mes": "Mes", "Año": "Año"},   # botones de granularidad
                         [("Ventas", Sum("Ventas")), ("Margen", Sum("Margen"))], width="full")
report.add_dynamic_chart("Top 10 tiendas", "ventas", "Tienda", [("Ventas", Sum("Ventas"))],
                         kind="hbar", order="desc", top=10)

report.add_dynamic_table("Tiendas", "ventas", ["Tienda", "País"],              # agrupada
                         [("Ventas", Sum("Ventas"), "eur"), ("Margen %", Ratio("Margen", "Ventas"), "percent")])
report.add_dynamic_table("Detalle", "ventas", ["Mes", "Tienda", "Ventas"])     # filas filtradas
```

| Pieza | Qué es |
|---|---|
| `add_dataset(nombre, columnas, filas, formats=...)` | Datos **agregados** que viajan dentro de la página (por ejemplo, mes × tienda) |
| `add_filter(etiqueta, columna, kind="select"/"range", default=...)` | Filtro de la barra. Se aplica a todo lo que lee un dataset con esa columna |
| `Sum(col)`, `Ratio(num, den)`, `Distinct(col)` | Medidas. Un ratio es siempre suma / suma, nunca la media de ratios |
| `add_dynamic_kpi(etiqueta, dataset, medida, format=...)` | KPI. Formatos: `currency` (USD), `eur`, `usd`, `integer`, `number`, `percent`, `change`, `pp` |
| `add_dynamic_chart(título, dataset, x, series, kind="line"/"bar"/"hbar", order="x"/"desc", top=n)` | Gráfico. `x` puede ser `{"Mes": "Mes", "Año": "Año"}` para cambiar de granularidad. `order="desc"` ordena de mayor a menor por la **primera** serie; `"x"` (por defecto) respeta el orden del eje |
| `add_dynamic_table(título, dataset, columnas, medidas=[...])` | Tabla. Con medidas agrupa por `columnas`; sin medidas lista las filas filtradas (extracto a medida) |

Comparación con el periodo anterior: un filtro numérico con `compare=True` (por ejemplo
el año, `add_filter("Año", "Año", default=2026, compare=True)`) y las medidas
`Sum("Ventas").vs_previous()` (variación, formato `change`) o `.previous()`.

**Tamaño**: todas las filas del dataset van dentro de la página. Hay que agregarlas en SQL
(mes × tienda, mes × producto…) y limitar el periodo; decenas de miles de filas van bien,
millones no. Por ejemplo, 36 meses × tiendas va bien.

## 5. Ficheros Excel: `Workbook`

```python
workbook = Workbook.from_manifest(PROJECT, subtitle="01/2026 – 06/2026")
workbook.add_sheet("Tiendas", ["Tienda", "Ventas", "Margen %"], filas,
                   formats={"Ventas": "eur", "Margen %": "percent"}, source=TABLE)
workbook.add_query("Detalle", gold.query(sql, params, connection=con), source=TABLE)
workbook.add_dataframe("Resumen", df)
workbook.add_note("Importes sin IVA.")
workbook.write(output / "ventas-tiendas.xlsx")
```

El fichero tiene:

- una hoja **Info** con título, descripción, periodo, fecha de generación, filas y fuente de cada hoja, y las notas;
- una hoja por cada `add_sheet`/`add_query`/`add_dataframe`, con los datos como **tabla de
  Excel** (filtros, filas alternas), cabecera fija y anchos de columna ajustados.

Formatos (`formats={"columna": "formato"}`):

| Formato | Ejemplo | Formato | Ejemplo |
|---|---|---|---|
| `eur` (o `currency`) | 1.234,50 € | `date` | 31/01/2026 |
| `usd` | $1,234.50 | `datetime` | 31/01/2026 14:30 |
| `percent` | 25,0 % (valor 0,25) | `month` | ene 2026 |
| `integer` | 1.234 | `text` | texto |
| `number` | 1.234,50 | | |

Las columnas sin formato indicado lo toman de sus valores: fechas → `date`, enteros →
`integer`, decimales → `number`. **Pasar valores reales** (números, fechas), no texto
formateado, para que en Excel se puedan sumar y filtrar. Límite de Excel: 1.048.575 filas por hoja.

Las columnas pueden renombrarse en el propio SQL (`SUM(ventas_eur) AS Ventas`); con
`add_query` esos nombres pasan a ser las cabeceras del Excel.

## 6. Generar y publicar

**Desde el portal**, en **Informes**: un informe nuevo aparece como *Pendiente de generar* con el
botón **Generar ahora**, y los ya generados tienen **Actualizar ahora**. Puede pulsarlo cualquier
persona que pueda ver el informe (sus permisos cubren todas sus tablas): se genera con el login de
solo lectura del portal y lo ven igual todos los que tienen acceso. Se genera uno a la vez; si hay
otro en marcha, el portal pide esperar. Si falla, el portal solo dice que ha fallado: el motivo
queda en el log de Sofibot (`docker compose logs sofibot`), porque puede contener valores de los datos.

### Antes, la revisión

Un informe escrito o cambiado en `reports/` (a mano o con una IA en la carpeta del proyecto) **no se
genera hasta que un revisor lo publica**. El portal lo detecta y lo pone en **Revisión** como
"carpeta del proyecto"; mientras tanto, en Informes sale como *Pendiente de revisión*.

- Cualquier cambio posterior en sus ficheros necesita otra revisión. Hasta entonces se sigue viendo la
  última versión publicada, con los datos del día en que se generó.
- Los informes que ya estaban generados al actualizar Sofibot cuentan como aprobados.
- Sin abrir el portal: leer el código y ejecutar `sofibot publish <informe>`.
- Si el portal no tiene inicio de sesión por persona (`SOFIBOT_AUTH=none`), no hay revisores ni revisión.

**Desde el servidor**:

```bash
docker compose run --rm sofibot sofibot build ventas-tiendas    # uno
docker compose run --rm sofibot sofibot build --all             # todos
```

- Si `generate.py` falla, el informe anterior se conserva y el error aparece en la salida del comando.
- El portal muestra el informe en cuanto termina el build. Con inicio de sesión por Entra ID,
  solo lo ven las personas con acceso a todas sus tablas (`tables` en `report.json`), según
  `acceso/permisos.json` ([09 · Inicio de sesión con Entra ID](09-inicio-sesion-entra.md)).
- Con `SOFIBOT_BUILD_SCHEDULE` el portal regenera todos los informes cada día ([05 · Operación](05-operacion.md)).

### Estilo de la empresa: plantillas

En **Informes → Estilo** (también en **Administración → Estilo de los informes**) se decide cómo
son los informes con **plantillas**. Las crean y las cambian los **gestores de plantillas**: los
administradores y quien tenga el permiso de funcionalidad **Gestionar plantillas**
(`Sofibot.Plantillas`). Cada plantilla tiene:

- **Logo, colores y letra.** Logo (PNG o JPG, hasta 500 KB), nombre de la empresa, dónde va el
  logo (en la barra de arriba en lugar del de Datasofi, en la cabecera del informe o en los dos
  sitios) y cuatro colores: el principal (barra, cabecera y cabeceras de tablas del Excel) y
  los de las gráficas, en orden. Y el tipo de letra: Roboto (la de Datasofi), una de las
  habituales (Arial, Segoe UI, Calibri, Verdana, Trebuchet MS, Georgia) o la de la empresa,
  subiendo su fichero (.woff2, .woff, .ttf u .otf, hasta 1,5 MB; va dentro de cada informe,
  así que su licencia tiene que permitirlo; en el Excel se usa Arial). Sofibot los pone solo
  al generar cada informe, en la página y en el Excel.
- **Distribución de la página** (opcional): cuántos indicadores van arriba y qué **tarjetas**
  lleva la página, en orden: el tipo de cada una (líneas, área, barras y línea, barras, barras
  de varias series, ranking, donut, treemap, medidor, resumen o tabla), su ancho (un tercio, la
  mitad, dos tercios o entero), su alto (una o dos filas, solo las gráficas) y **para qué es**
  («el ranking de tiendas»). Es un plano de huecos, no un informe: la IA pone en cada tarjeta
  los datos del informe que le pidan. Si para una no hay datos, no la pone, lo dice y ensancha
  otra de su fila. Sin distribución, la IA sigue lo que diga la guía.
- **Guía de estilo**, en Markdown: tono, nombres, qué gráfica usar para cada cosa, formato de
  los números, hojas del Excel… La IA la recibe con la guía para escribir informes
  (`report_guide`) y la sigue.

**Los ajustes** (empresa, logo, letra, colores, página, indicadores y tarjetas) son lo mismo
visto de tres maneras, y lo que cambia en una cambia en las otras:

- en el **formulario** del editor (pestañas **Ajustes** y **Tarjetas**);
- en un **bloque al principio del Markdown**, entre dos líneas `---`:

  ```markdown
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
    - un tercio, resumen: cifras del último periodo
    - un tercio, 2 filas, ranking: los 10 primeros
  ---
  ## Tono y textos
  ...
  ```

  Al **importar** un `.md` con ese bloque, el formulario y la vista previa toman sus ajustes.
  **Descargar** baja el Markdown con el bloque, para guardarlo o llevarlo a otro Sofibot.
- con el **ratón**, sobre la **vista previa en vivo**: arrastrar ⠿ mueve una tarjeta, su borde
  derecho cambia el ancho y el de abajo el alto, × la quita, y un clic en la cabecera, una
  gráfica, una tarjeta o el fondo abre sus colores.

**Sin contradicciones.** Cada ajuste está en un solo sitio, así que el bloque y el formulario no
pueden decir cosas distintas. Lo que sí se comprueba es el texto libre de la guía contra los
ajustes: no se guarda si nombra un color que no está en los ajustes (por ejemplo `#E53935`; hay
que hablar del color por su orden, «el segundo color») o una letra distinta de la elegida. Si
habla del tamaño de las tarjetas cuando la distribución ya está en los ajustes, avisa. Los
avisos salen en la pestaña **Markdown** mientras se escribe, con la línea.

Una plantilla está **en uso**: es la de la empresa, la que se aplica a los informes de quien no
ha elegido otra. Los informes ya publicados cambian la próxima vez que se generan. Con las
plantillas se puede:

- **Crear** una nueva, desde la de Datasofi o como copia de otra; **duplicar** y **borrar**
  (menos la que está en uso).
- **Editar**: el editor ocupa la pantalla, con los ajustes, las tarjetas, el Markdown y el
  historial a la izquierda, y a la derecha la **vista previa en vivo**, un informe de ejemplo con
  datos inventados que se rehace sola con cada cambio, sin guardar. **Guardar** sobrescribe (la
  versión anterior queda en el **historial** y se puede **recuperar**); **Guardar como nueva**
  deja la original como estaba. Al salir sin guardar, el navegador avisa.
- Ver su **vista previa**: el mismo informe de ejemplo, con lo guardado (el texto libre de la
  guía solo lo aplica la IA en los informes de verdad).
- **Mezclar dos plantillas**: para cada apartado de la guía (cada título `##`) se elige el de
  A, el de B, los dos o ninguno, y lo mismo con los colores, la letra y el logo. Se crea una
  plantilla nueva, sin poner en uso.

Con Sofibot vienen tres plantillas **fijas**: no se pueden editar ni borrar, y su guía y su
estilo son siempre los de la versión de Sofibot instalada. Para cambiar una, se **duplica** y se
cambia la copia.

- **Plantilla de Datasofi**: un informe para leer de arriba abajo, con fondo claro.
- **Cuadro de mando claro**: tarjetas sobre fondo claro, 4 indicadores con su cambio y una
  visualización distinta en cada tarjeta (combinada, ranking con valores, donut, comparación
  con el año anterior, medidor, resumen).
- **Cuadro de mando oscuro**: lo mismo sobre fondo oscuro, con texto claro.

Cada plantilla tiene, además de los cuatro colores de las gráficas, los colores de **la
página**: el fondo de la página, el de las tarjetas y el del texto. Con tarjetas oscuras el
informe entero es oscuro (también las gráficas). No se guarda un texto que no se lea sobre las
tarjetas. Si el color principal es muy claro, la barra de arriba y la cabecera se oscurecen
para que se lea el texto blanco.

Cualquier plantilla, también la de Datasofi, se puede **ocultar a la empresa**: deja de verla
quien no gestiona plantillas y no se puede elegir. Los gestores la siguen viendo, agrupada en la
carpeta **Plantillas ocultas** al final de la lista; **Mostrar a la empresa** la devuelve. La
plantilla en uso no se puede ocultar: antes hay que poner otra en uso.

La primera vez que se abre la página, la de Datasofi queda en uso. Si una instalación anterior
había creado una «Plantilla de Datasofi» editable, pasa a llamarse «Copia de la plantilla de
Datasofi» y sigue como estaba (en uso, si lo estaba). Se guardan en `reports/.plantillas/` (sin
datos).

#### Cuánta libertad tiene cada autor

Cada persona que escribe informes ve en **Informes → Estilo → Mi estilo** la plantilla de sus
informes. Lo que puede hacer lo decide un administrador en **Quién puede qué**, con un nivel por
defecto y, si hace falta, uno para cada persona:

| Nivel | Qué puede hacer |
|---|---|
| 1. Usa la plantilla de la empresa | Sus informes usan la plantilla en uso. Ve su guía |
| 2. Elige entre las plantillas permitidas | Elige, entre las que el administrador marca como «se puede elegir», cuál siguen sus informes |
| 3. Elige plantilla y escribe su puesta a punto | Además escribe su **puesta a punto** y pide cambios a los gestores |
| 4. Gestiona las plantillas | No es un nivel que se elija: es el permiso **Gestionar plantillas** (o ser administrador) |

El nivel por defecto, si nadie lo cambia, es el 3.

- **Elegir plantilla.** Se aplica a los informes que la persona escriba desde ese momento:
  Sofibot apunta la plantilla en su `report.json` (`"plantilla"`), así que el informe se genera
  siempre con ella. Si un administrador deja de permitirla, vuelve a la de la empresa.
- **Puesta a punto.** Notas para su IA, para cosas pequeñas que le pasan a menudo (por
  ejemplo, «los nombres de producto son largos: usa barras horizontales»). Van bajo un único
  apartado suyo, después de la guía de la plantilla, y solo en sus informes; no la cambian: si
  algo la contradice, manda la plantilla. Se guardan en `reports/.notas-personales/`, un
  fichero por persona.
- **Pedir un cambio.** Un mensaje a los gestores de plantillas, que lo ven en **Peticiones**
  (con el número de peticiones sin resolver en la pestaña), lo marcan como resuelto y le
  contestan. La persona ve la respuesta en Mi estilo. Se guardan en
  `reports/.plantillas/peticiones.json`.

Ni la guía, ni la puesta a punto, ni las peticiones pueden cambiar las reglas sobre los datos
(meses completos, ratios con totales…), y no deben llevar datos: las lee la IA o las leen
personas que quizá no pueden ver esas tablas.

### Configurar la vista en Revisión

Al abrir la **vista previa** de un borrador enviado a revisión, el revisor ve a la derecha una
barra **«Configurar el informe»**:

- **Tarjetas, en su orden** (gráficas, tablas y resúmenes): si se ven, el ancho (un tercio, la
  mitad, dos tercios o el ancho entero), el alto en filas (una o dos) y **↑ ↓** para cambiar su
  sitio en la página. También sobre la propia página: arrastrar ⠿ mueve una tarjeta y sus bordes
  cambian el ancho y el alto. En las gráficas, además, el tipo (barras o líneas, cuando se puede), un
  ajuste fino del alto y el ancho de las etiquetas.
- **Indicadores**: si se ven.
- **Filtros al abrir**: los valores que elija en los filtros del informe son con los que se
  abrirá.

Los cambios se ven al momento. **Guardar para publicar** los guarda en `vista.json`, junto al
`report.json` del borrador; no es código, así que el borrador sigue en revisión y no hace falta
regenerar la vista previa. Al **publicar**, la vista se copia a `reports/<informe>/` y el informe
publicado se ve así, **sin la barra**: los lectores solo tienen los botones de tamaño de cada
gráfica. Para cambiar la vista de un informe publicado hay que volver a pasar por revisión.
Las vistas previas generadas antes de esta versión no tienen la barra: pulsa **Regenerar vista
previa**.

La flecha **»** de arriba a la izquierda oculta la barra; la pestaña **« Configurar** del borde
derecho la vuelve a abrir.

La IA que escribe el código ve la configuración guardada en el estado del borrador
(`draft_status`, campo `reviewer_view`), igual que ve el comentario de un rechazo: el tipo, el
tamaño y lo oculto de cada gráfica, tabla e indicador, por posición en la página. **Nunca ve los
valores de los filtros** (un año o una tienda ya son datos): solo que un filtro tiene un valor al
abrir. Como la configuración va por posición, si la IA cambia el orden de las gráficas o las
tablas avisa de que hay que revisarla.

Un administrador decide qué opciones de la barra pueden tocar los revisores, en **Informes →
Estilo de los informes → Quién puede qué → Barra de configuración de Revisión**: tipo de gráfica,
ocultar o mostrar, ancho y alto de las tarjetas, ancho de las etiquetas, filtros al abrir y orden
de las tarjetas. Por defecto
están todas permitidas. Lo que no esté permitido no sale en la barra y, si ya estaba guardado,
se queda como estaba.

### Cómo se ha hecho el informe

Al final de cada informe generado por Sofibot hay un apartado **«Cómo se ha hecho este
informe»**: quién lo creó y lo envió a revisión, quién lo revisó y lo publicó (en la vista previa
pone «pendiente de revisión», y se rellena al publicar), las fechas, la plantilla de estilo, las
tablas Gold que lee y la versión de Sofibot. No lleva datos. Un informe generado fuera de Sofibot
no lo tiene.

### Gráficas con etiquetas largas

En cada gráfica, **⇤** y **⇥** estrechan o ensanchan la zona de las etiquetas del eje de categorías
(los nombres a la izquierda de las barras horizontales): con menos ancho, cada nombre se parte en
varias líneas y la gráfica crece para que no se pisen. Las etiquetas de más de 32 caracteres
empiezan ya partidas. Como los demás botones de tamaño, solo cambia lo que ve quien lo lee.

Los ejes dejan sitio solos a las etiquetas largas. Además, quien lee el informe puede hacer
cada gráfica más alta o más baja (botones **−** y **+**, o arrastrando su esquina inferior
derecha) y ponerla a todo el ancho (**⇔**). No se guarda: es solo para esa lectura.

## 7. Buenas prácticas

- **Periodos**: usar meses completos (`WHERE mes BETWEEN ? AND ?`) e indicar el periodo en el subtítulo o en una nota.
- **Porcentajes y ratios**: calcularlos desde los totales (margen total / ventas totales), nunca como media de los porcentajes de cada fila.
- **No sumar** totales de dos tablas Gold distintas que describen las mismas ventas.
- **`NULL`** significa "sin datos", no cero: mostrar "Sin datos".
- **No imprimir datos** en `generate.py` (`print`): la salida del build queda en logs.
- Guardar la carpeta `reports/` en un repositorio git para tener historial de cambios.

## 8. Ejemplos

- `sofibot new` crea un `generate.py` de plantilla, comentado, listo para editar.
- La sección 2 muestra un informe completo (página y Excel) y la sección 4, «Barra de
  filtros», un informe interactivo con KPIs, gráficos y tablas que se recalculan.
- Los informes ya publicados en `reports/` sirven de modelo para los nuevos.

## 9. Crear informes con un asistente de IA

Un asistente de IA puede escribir el `generate.py` por vosotros a partir de
`reports/gold_schema.json`, sin ver datos. Ver [07 · Informes con IA](07-informes-con-ia.md).
