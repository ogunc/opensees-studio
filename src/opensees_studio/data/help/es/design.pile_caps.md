---
title: Diseño → Cabezales de pilotes (ACI 318)
group: Design
summary: Un cabezal sobre pilotes bajo un apoyo: fuerza en los pilotes, espesor, varillas y puntal y tensor.
see_also: design.footings, design.concrete_piles, assign.pile_springs, design.base_plates
order: 432
---

Una fila por **apoyo restringido en Uz** que no esté en una zapata combinada.
Marcá la primera columna para apoyarlo sobre pilotes: deja de tener zapata en
Diseño → Zapatas, y la vista 3D dibuja el cabezal con un tramo de cada pilote.
Los grupos de carga son los de Diseño → Zapatas: los de **servicio** verifican
los pilotes y los de **resistencia**, el concreto.

# Los pilotes
- **Disposición** llena el grupo usual de 2 a 12 pilotes con la **separación**.
  *Posiciones de la tabla* acepta cualquier grupo: escribí X e Y de cada pilote
  desde el origen del cabezal.
- **Compresión, tracción y fuerza lateral admisibles** son por pilote, del
  estudio de suelos. Un pilote traccionado con tracción admisible 0 no cumple.
  Con fuerza lateral 0 no se verifica.
- El cabezal es rígido y los pilotes son iguales y articulados en él:
  `R = N/n + M x/Σx²` en ambas direcciones, más la torsión para la fuerza
  lateral. Las cargas de servicio incluyen todo el peso del cabezal, el pedestal
  y el relleno.

Los pilotes en una sola línea no pueden tomar un momento alrededor de ella. La
ventana lo avisa y pide vigas de amarre o la flexión de los pilotes.

# El cabezal
Las varillas inferiores descansan sobre las cabezas de los pilotes:
`d = h − empotramiento − cabeza del pilote a las varillas − media varilla`. El
**contorno** es un rectángulo o sigue a los pilotes (un triángulo con las
esquinas cortadas para tres). La **excentricidad** corre el apoyo respecto al
centro del grupo. Con **Apoyo en la cara inferior** el nodo del apoyo es el
fondo del cabezal y el pedestal es una barra del modelo.

# Verificaciones del concreto
- `d ≥ 300 mm` (13.4.6.1), acero mínimo, separación, desarrollo de las varillas
  inferiores y de las de la columna. El concreto más allá del pilote ≥ 100 mm y
  el empotramiento ≥ 75 mm vienen de ACI 318-25 13.4.6.3.
- **Corte en una dirección** a `d` y **punzonamiento** a `d/2` de la columna, con
  su momento. Un pilote cuenta entero si su centro está medio diámetro fuera de
  la sección, nada si está medio diámetro dentro, y lineal entre ambos
  (13.4.6.5).
- **Punzonamiento en los pilotes**: uno solo, de borde o esquina, o dos cuyos
  perímetros se superponen.
- **Flexión** en la cara de la columna (13.2.7.1), y las varillas superiores
  cuando hay pilotes traccionados. **Aplastamiento** de la columna.

# Puntal y tensor
Los pilotes cercanos a la columna quedan dentro de las secciones críticas, y
esas secciones dicen poco. La primera opción de **Método** agrega en ese caso el
modelo de puntal y tensor (13.2.6.5, Capítulo 23). *Solo secciones* lo omite y
*Puntal y tensor en lugar de las secciones de corte* lo usa en vez del corte en
la columna.

Va un puntal de cada cuarto de la columna a cada pilote. Se verifica el ángulo
(25° o más), el puntal en el pilote (`0.85 βc βs f'c` con `βs = 0.60 λ`), los nodos,
los tensores contra todas las varillas de cada dirección y su anclaje más allá
del pilote. El **confinamiento βc** cuenta el concreto que rodea la cabeza del
pilote (Tabla 23.4.3(b)); desmarcalo para quedar del lado seguro.

Con **ACI 318-25** en el diseño de concreto, el puntal usa 0.75 o 0.4 según
23.4.3, y los pilotes a 4 diámetros o menos no tienen efecto de tamaño
(13.4.6.8).

# Dimensionado
**Dimensionar pilotes y cabezal** conserva la separación, el pilote y los
materiales, y busca la menor cantidad de pilotes (hasta 12), luego el cabezal más
delgado en pasos de 50 mm y luego sus varillas. **Dimensionar el cabezal,
conservar los pilotes** no toca el grupo. **Aplicar a los apoyos seleccionados**
solo guarda lo escrito. **Aceptar** guarda los cabezales en el proyecto en un
paso que se puede deshacer; no cambian el análisis.

# No se calcula
Cabezales con varias columnas, pilotes distintos entre sí, la flexión de pilotes
empotrados en el cabezal, asentamientos ni el efecto de grupo del suelo. El
pilote mismo se verifica en Diseño → Pilotes de concreto.
