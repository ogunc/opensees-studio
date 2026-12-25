---
title: Diseño → Planilla de doblado de barras
group: Design
summary: Todas las barras de las vigas, columnas y zapatas diseñadas, con marca, forma, largo de corte y masa, y las varillas a comprar.
see_also: design.concrete_design, design.footings, file.export_drawings, display.material_quantities
order: 486
---

Lista las barras que hay que cortar y doblar. Necesita las barras que
**Diseño → Diseño del refuerzo de concreto** guardó para las vigas y columnas
(modelos 3D), o las zapatas de **Diseño → Zapatas** y **Zapatas combinadas**; no
corre ningún análisis ni cambia el diseño.

# Las dos tablas
- **Planilla de doblado**: una fila por marca. `V1-2` es la segunda barra de la
  viga `V-1`, `C3-1` la primera de la columna `C-3` y `Z2-1` la de la zapata
  `Z-2`; las láminas de vigas, columnas y zapatas de Archivo → Exportar → Planos
  llevan las mismas marcas. **Miembros** es cuántas vigas, columnas o zapatas del
  tipo tienen la barra, y **Por elemento** cuántas van en cada una (*varía* si no
  todas tienen la misma cantidad).
- **Acero por diámetro**: piezas, largo y masa por diámetro, y las varillas
  comerciales a comprar. El plan de corte acomoda primero las piezas más largas,
  cada una en la primera varilla donde cabe; **Sobrante** es lo que queda de
  esas varillas.

# Dimensiones y largo de corte
`A`, `B` y `C` se miden **por fuera**, en milímetros, como muestra el croquis. El
largo de corte sigue el eje de la barra, así que es menor que la suma de las
dimensiones. Los dobleces y ganchos son los de ACI 318:

- barras principales (Tabla 25.3.1): diámetro interior de doblado de 6 db hasta
  φ25 (#8), 8 db hasta φ36 (#11) y 10 db por encima; el gancho de 90° lleva una
  extensión recta de 12 db;
- estribos, aros y grapas (Tabla 25.3.2): 4 db hasta φ16 (#5) y 6 db por encima;
  el gancho de 135° lleva 6 db, con un mínimo de 75 mm.

Las dimensiones con gancho que tienen que caber en el concreto se redondean hacia
abajo a 10 mm, las barras con un extremo libre hacia arriba a 50 mm, y los largos
de corte hacia arriba a 10 mm.

# Traslapes
El **largo de la varilla comercial** es 12 m (40 ft en un proyecto en unidades
inglesas) hasta que lo cambiés; OK lo guarda con el proyecto, y los planos y el
reporte lo usan. Todos los traslapes son clase B.

- **Vigas**: si la viga es más larga que la varilla, las barras superiores se
  traslapan en el centro de una luz y las inferiores sobre un apoyo. En un pórtico
  especial los traslapes inferiores van fuera de los nudos y a 2 h de las caras de
  las columnas, y en todos los traslapes los estribos van al menor de d/4 y 100 mm
  (18.6.3.3); esos estribos están contados.
- **Columnas**: una pieza por piso, con el traslape sobre el nivel de piso, o en
  el centro de la altura libre en un pórtico especial (18.7.4.4). La primera pieza
  arranca sobre la parrilla inferior de la zapata con un gancho de 90° y la última
  termina con otro bajo el techo. Donde cambia el diámetro, las barras más gruesas
  cruzan el nudo.
- Los bastones sobre un apoyo interior son una sola pieza, desde L/4 + máx(d,
  12 db) de una luz hasta el mismo punto de la otra.
- Los aros de las columnas siguen dentro del nudo, a 200 mm como máximo.

# Lo que no incluye
Muros, losas, losas de fundación, cabezales de pilotes y tanques; la armadura de
un pedestal que no es una columna del modelo; los aros dentro de una zapata; los
dobleces de ajuste donde una columna se angosta; y el desperdicio de obra. Una
columna sin zapata diseñada empieza en el nivel de base, sin la parte dentro de la
cimentación. Las notas bajo la tabla dicen cuáles de estos casos se dan.

**Exportar hoja de cálculo…** escribe las dos tablas en un archivo XLSX u ODS.
También salen en Archivo → Exportar → Libro de resultados y en el reporte. Revisá
la planilla contra las condiciones de la obra antes de hacer el pedido.
