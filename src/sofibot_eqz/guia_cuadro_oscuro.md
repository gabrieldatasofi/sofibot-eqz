# Guía de estilo: cuadro de mando oscuro

## Para qué es

- Un cuadro de mando para mirar de un vistazo: cabe casi entero en una pantalla y cada
  tarjeta responde a una pregunta del negocio.
- Lo importante, arriba. Sin párrafos en la página: las explicaciones van en la nota final.

## Tono y textos

- Todo en español, en frases cortas. Mayúscula solo al principio.
- Usa los nombres del negocio, no los de las columnas: «Tienda», no «id_tienda».
- El título de cada tarjeta dice qué muestra y en qué unidad: «Ventas por mes (€)».

## Nombre y subtítulo

- **Nombre**: qué se mide, en 2 a 5 palabras, sin la palabra «Informe».
- **Subtítulo**: el periodo, como «ene 2026 – dic 2026».

## Distribución de la página

Pon los bloques en este orden y omite los que no tengan datos:

1. **Filtros**, si el informe es interactivo: el periodo y una o dos dimensiones.
2. **Indicadores**: exactamente 4 si hay datos para ellos (si no, 3), cada uno con su cambio
   frente al periodo anterior (`change=`). En los gastos y las devoluciones, `higher_is_better=False`.
3. **Fila principal**: la evolución en el tiempo, a dos tercios (`width="two_thirds"`), y al
   lado, en un tercio, la tarjeta de resumen o el medidor. Si hay una medida y su
   acumulado, o ventas y margen, usa la gráfica combinada (`Chart.combo`).
4. **Tarjetas de un tercio** (`width="third"`), de tres en tres, cada una con una
   visualización distinta; el ranking, alto (`tall=True`) al lado de dos tarjetas de un tercio
   (por ejemplo, dos donuts). Cada fila llena: tres tercios, o dos tercios y un tercio:
   - ranking de la dimensión principal: barras horizontales con el valor escrito
     (`show_values=True`), como mucho 10;
   - reparto de un total en pocas partes (hasta 6): donut (`Chart.donut`); con más partes,
     treemap (`Chart.treemap`);
   - comparación con el año anterior: barras de dos series (`Chart.bars`);
   - un ratio frente a su objetivo, solo si el objetivo está en las tablas Gold: medidor
     (`Chart.gauge`);
   - cifras sueltas de un periodo (este trimestre, el anterior, crecimiento): tarjeta de
     resumen (`add_summary`).
5. **Tabla de detalle**, al final, a todo el ancho y con buscador.
6. **Nota final** con el periodo, las tablas de origen y cómo se calculan los ratios.

Si las tablas no tienen datos para una tarjeta, no la pongas ni la rellenes con otra cosa:
dile al usuario qué dato falta, y ensancha otra tarjeta de la fila para que no quede hueco.

## Colores

- La medida principal, con el primer color de la plantilla; la segunda o el año anterior,
  con el segundo.
- La misma medida, con el mismo color en todo el informe.
- No pongas colores de fondo ni de texto: Sofibot pinta la página y las tarjetas de oscuro
  y el texto de claro. Nunca uses blanco ni negro en las series.

## Números

- Importes en euros sin decimales (12.345 €), porcentajes con un decimal (23,4 %).
- Si un dato no existe, déjalo vacío; no pongas 0.
- Los cambios y los ratios, siempre calculados con los totales de periodos completos.

## Excel

- Una hoja por cada tabla de la página, con las cifras como números de verdad.
