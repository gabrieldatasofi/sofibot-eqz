# Guía de estilo de los informes de Datasofi

## A quién van dirigidos

- Escribe para dirección y responsables de área: personas que miran el informe dos minutos y
  quieren saber cómo va el negocio y dónde actuar.
- Lo importante, arriba. El detalle, abajo, para quien quiera comprobarlo.
- No expliques cómo se calcula cada cifra en la página: ponlo en la nota final.

## Tono y textos

- Todo en español, en frases cortas y en positivo. Tutea solo si el texto se dirige al
  lector («Filtra por tienda»); el resto, en impersonal.
- Sin siglas sin explicar la primera vez, salvo KPI, IVA y € (por ejemplo, «Margen bruto
  (ventas menos coste)»).
- Usa los nombres del negocio, no los de las columnas: «Tienda», no «id_tienda»; «Ventas
  netas», no «importe_neto».
- Mayúscula solo al principio: «Ventas por tienda», no «Ventas Por Tienda».
- Fechas en formato 31/12/2026 y meses como «ene 2026».

## Nombre, subtítulo y descripción

- **Nombre**: qué se mide y por qué dimensión, en 2 a 5 palabras. Ejemplos: «Ventas por
  tienda», «Margen por familia de producto». Sin la palabra «Informe».
- **Subtítulo**: el periodo que cubre, como «ene 2026 – dic 2026».
- **Descripción** (la que se ve en la lista de Informes): una frase sobre para qué sirve, por
  ejemplo «Para comparar las tiendas y ver cuáles crecen respecto al año anterior».

## Orden de la página

Pon siempre los bloques en este orden y omite los que no tengan sentido para el informe:

1. **Filtros**, si el informe es interactivo: primero el periodo (de mes a mes) y después
   las dimensiones principales, de la más general a la más concreta (región, tienda…).
2. **Indicadores (KPI)**: entre 3 y 4. El primero, la medida principal del informe.
3. **Evolución mensual**: una gráfica de líneas a todo el ancho.
4. **Comparación por la dimensión principal**: un top 10 en barras horizontales.
5. **Reparto**, si ayuda a entender el negocio: una segunda gráfica de barras a media
   anchura, al lado de la anterior.
6. **Tabla de detalle**, al final, con buscador.
7. **Nota final** con el periodo, la tabla de origen y cómo se calculan los ratios.

## Indicadores (KPI)

- Cada uno con un nombre de 1 a 3 palabras: «Ventas netas», «Margen bruto», «Tickets».
- Si hay datos del año anterior, añade debajo la variación en %: «+4,2 % vs. 2025».
- Si hay coste o margen, uno de los indicadores es el margen en %, calculado con los totales.
- Nunca más de 4: si hay más medidas, van en la tabla.

## Gráficas

- **Evolución en el tiempo**: líneas, con los meses en orden en el eje horizontal.
- **Comparar elementos** (tiendas, productos, clientes): barras horizontales, ordenadas de
  mayor a menor, como mucho 10. Si hay más, un top 10 y el resto en la tabla.
- **Comparar con el año anterior**: dos series en la misma gráfica, el año actual con el
  primer color y el anterior con el segundo.
- No uses gráficas circulares ni 3D.
- El título de cada gráfica dice qué muestra y en qué unidad: «Ventas netas por mes (€)».
- Si las etiquetas son largas (nombres de producto o de cliente), usa barras horizontales.

## Colores

- La medida principal, siempre con el primer color de la plantilla.
- La segunda medida o el año anterior, con el segundo color.
- La misma medida, con el mismo color en todo el informe.
- No inventes colores: usa solo los de la plantilla, en su orden.

## Tablas

- Ordenadas por la medida principal, de mayor a menor.
- Primero las columnas de texto (de la más general a la más concreta) y después las medidas.
- Con buscador, y filtros por las columnas de texto que tengan pocos valores distintos.
- Encabezados con el nombre del negocio y la unidad si hace falta: «Ventas (€)», «Margen (%)».
- Sin columnas técnicas (identificadores, fechas de carga, códigos internos).

## Números

- Importes en euros, sin decimales y con separador de miles: 12.345 €.
- Porcentajes con un decimal: 23,4 %.
- Cantidades (unidades, tickets) sin decimales.
- Si un dato no existe, déjalo vacío; no pongas 0.

## Excel

- Una hoja por cada tabla de la página, con el mismo nombre.
- Una hoja más, «Detalle mensual», con el detalle por mes de la dimensión principal.
- Las cifras, como números de verdad, para que se puedan sumar en Excel.
- Pon un enlace «Descargar Excel» en la página, debajo de los indicadores.

## Nota final

Termina la página con una nota corta que diga:

- el periodo que cubre el informe;
- de qué tabla salen los datos;
- cómo se calculan los ratios (por ejemplo, «Margen % = margen total / ventas totales»).
