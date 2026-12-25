---
title: Definir → Losa con huecos
group: Define
summary: Una losa horizontal de cualquier contorno, con huecos y zonas de otro espesor, mallada alrededor de sus columnas, vigas y muros.
see_also: define.create_shell, analyze.auto_mesh, assign.surface_load, design.slabs, define.ribbed_slab, define.section_library
order: 892
---

Arma una losa horizontal de cáscaras a partir de su contorno en planta. El
contorno puede ser en L, oblicuo o curvo, y puede tener huecos (escaleras,
ductos) y zonas con otra sección de cáscara (un ábaco, una franja más gruesa).

# Tres maneras de empezar
- **Con nudos seleccionados** (de un mismo nivel): el contorno los rodea. Una
  selección no tiene orden, así que una losa con esquina entrante necesita que
  agregues esa esquina en la tabla.
- **Con cáscaras seleccionadas**: el contorno, los huecos y las zonas se leen de
  la malla. Cambialos y la malla nueva **reemplaza** a las cáscaras
  seleccionadas; así se abre un hueco en una losa que ya existe.
- **Sin selección**: un cuadrado de 6 × 6 m para editar.

# Losa
- **Elevación**, **sección de cáscara** y **tamaño máximo de celda**.
- **Formulación**: ShellMITC4, ShellDKGQ (losas delgadas) o ShellNLDKGQ. Los pocos
  triángulos que pide un borde oblicuo o curvo son de la misma familia.
- **Apoyar los nudos nuevos entre dos nudos apoyados de un borde**: un nudo nuevo
  en un borde recto entre dos nudos apoyados toma las restricciones que ambos
  tienen. Dejalo sin marcar si la losa descansa en apoyos separados.
- **Nervios (eje local 1) desde X**: la dirección que sigue el eje local 1 de las
  cáscaras. Importa en una sección más rígida en un sentido (losa nervada, losa
  sobre lámina), cuyos nervios van por ese eje; cada cáscara empieza en la esquina
  que más se acerca.
- **Grupo**: una losa nueva recibe un grupo con este nombre, para asignarle cargas
  con Seleccionar → Por grupo.

# Contorno
Las esquinas en orden, en cualquier sentido. **Insertar esquina** agrega una en la
mitad del borde que sigue a la fila actual; después escribí dónde va.

# Huecos y zonas
**Agregar hueco** pone uno en el centro de la losa. En cada fila:

- **Parte**: un hueco, o la sección de cáscara de la zona.
- **Forma**: un rectángulo paralelo a X e Y, un círculo o un polígono.
- **X, Y** es el centro; **lado X o diámetro** y **lado Y**, el tamaño. Un
  polígono lleva sus esquinas en la última columna: `0, 0; 2, 0; 1, 2`.

Un hueco que llega al borde es una entrada del contorno, y dos huecos que se tocan
son uno solo. Si dos zonas se superponen, vale la de la fila de abajo.

**Agregar macizos** pone una zona cuadrada de la sección elegida en cada columna que
termina en la losa: los macizos de una losa reticular, o ábacos. Un macizo en el
borde termina ahí. Si se aprieta otra vez con otro lado, los reemplaza.

# La malla
El dibujo la muestra mientras escribís; los puntos rojos son los nudos del modelo
que usa.

- Todo **nudo** a la elevación de la losa que algo use (una columna, el extremo de
  una viga, un apoyo, una carga) es un nudo de la malla.
- Las celdas siguen a las **vigas** que están en el plano de la losa, y al
  analizar esas vigas se dividen en los nudos nuevos.
- Los bordes de los **muros** y de otras losas conservan sus nudos: mallá antes el
  muro, o dale un tamaño de celda con Asignar → Barra → Mallado automático…
- Una losa de esquinas rectas queda hecha solo de rectángulos.

Cuando la losa reemplaza cáscaras, sus cargas, grupos y resortes de área pasan a
las cáscaras nuevas que quedan encima, se borran los nudos que ya nada usa, y un
diafragma que los listaba pasa a listar los nuevos. Conviene revisar los resortes
de borde. Es un solo paso de deshacer.

# Los huecos en el diseño
Diseño → Losas integra los momentos de las cáscaras, así que una franja que cruza
un hueco cuenta solo la losa que hay (ACI 318-19 8.5.4.1 permite huecos de
cualquier tamaño si el análisis demuestra la resistencia y las flechas).
