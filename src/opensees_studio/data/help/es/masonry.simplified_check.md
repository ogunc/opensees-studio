---
title: Mampostería → Revisión simplificada
group: Design
summary: Revisión rápida de los muros de mampostería contra el cortante de cada entrepiso, con el método simplificado de la NTC-Mampostería 2023 y los coeficientes reducidos del RNC-07.
see_also: define.masonry_walls, tools.draw_wall, define.seismic_loads
order: 827
---

El método simplificado de la NTC-Mampostería 2023 (CDMX), inciso 12.3.2.4,
revisa una edificación chica de mampostería sin modelo de análisis: el
cortante de cada entrepiso se reparte entre sus muros en proporción a su
**área efectiva**, y cada muro tiene que resistir su parte. Es el método de la
norma para estructuras Tipo II (1.6.1: hasta 250 m² y dos niveles). La
revisión usa este método aunque la norma de mampostería del proyecto sea otra
(MP-001, por ejemplo), que sigue decidiendo los castillos y las dalas.

Con el diálogo abierto, **F1** abre esta página al lado: la ventana de ayuda
se puede usar mientras el diálogo sigue abierto.

# Cómo calcula

- **Entrepisos.** Los muros se agrupan por el nivel de su base, un entrepiso
  por base. El peso de cada piso es su losa (carga muerta más la carga viva
  con sismo, la de azotea en el último piso, por el área de piso) más la
  mitad de los muros de abajo y la mitad de los de arriba.
- **Sismo.** Por defecto el coeficiente es el **coeficiente reducido del
  método simplificado del RNC-07** (art. 31, Tabla 3): c_R según zona (sale de
  a0), suelo, altura del edificio y tipo de pieza (maciza o hueca), por 1.5
  para el Grupo A. Ya incluye las reducciones por ductilidad y
  sobrerresistencia, así que Q no actúa. Un edificio de 4 m o 7 m justos toma
  la banda más alta, y el método llega hasta 12 m (art. 30 a). Sin losas
  rígidas usa la última columna de la tabla hasta 3 m y a0·S por encima
  (ec. 8). Las fuerzas siguen Fi = c Wi hi ΣW / ΣWi hi (ec. 11). El cortante
  de un entrepiso Vu es el factor de carga por las fuerzas de arriba.
- **Muros.** Un muro cuenta en X o en Y según su dirección (uno inclinado
  cuenta en las dos, por cos² y sen² de su ángulo). Su área efectiva es
  AE = FAE · AT con FAE = (1.33 L/H)² ≤ 1 (NTC-M 12.3.2.4.2 a, RNC-07 ec. 7):
  un muro más alto que 1.33 veces su largo toma menos cortante. Su parte es
  Vu · AE / ΣAE.
- **Resistencia.** VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT (NTC-M
  12.4.3.2.1), con P la carga vertical sin factorizar a media altura,
  repartida por longitud entre los muros de carga del entrepiso. No se cuenta
  el refuerzo horizontal (VsR).
- **Relación.** Demanda entre resistencia de cada muro; la de un entrepiso y
  dirección es la mayor de sus muros.

# Los datos (lado izquierdo)

- **v'm**: resistencia de diseño a cortante de la mampostería sobre el área
  bruta, en MPa. 0.2 MPa (unos 2 kg/cm²) es el valor de la tabla 12.2.3.2.2
  de la NTC-M para las piezas usuales; usá el valor ensayado o el de tu norma.
- **FR**: factor de resistencia a cortante, 0.7 en la NTC-M.
- **Peso volumétrico de la mampostería**: muro con su repello, kN/m³ (un muro
  de bloque de 15 cm de 231 kg/m² son unos 15 kN/m³).
- **Carga muerta de piso**: losa, acabados y cielo, kPa, igual en todos los
  pisos y en la azotea.
- **Carga viva de piso con sismo** y **Carga viva de azotea con sismo**: las
  cargas vivas reducidas (RNC-07 Tabla 1: 80 kg/m² en vivienda, 40 kg/m² en
  losa de techo), kPa.
- **Áreas de piso**: un número por entrepiso en m², del más bajo al más alto,
  separados por `;`. Vacío toma el rectángulo en planta de los muros.
- **Factor de carga del sismo**: 1.0, como toma el sismo el RNC-07 (art. 15,
  C4u); las NTC Criterios piden 1.1 para estructuras Tipo II.
- **Pisos y techo son losas rígidas**: el método las necesita (NTC-M
  12.3.2.4.2 a); destildado usa los coeficientes del RNC-07 para diafragma
  flexible y marca que el método de la NTC no se aplica.
- **Norma sísmica** y sus parámetros: a0 (la zona, 0.3 g en Managua), suelo,
  grupo (A, B o C) y, solo para el método estático, Q o R y el período T.
- **Coeficiente reducido del método simplificado**: tildado, c es el de la
  Tabla 3 del RNC-07; destildado, c sale del método estático de la norma
  (como en Definir → Cargas sísmicas).
- **Piezas huecas**: la columna de la Tabla 3 para bloques huecos (c mayor).
- **Dar el coeficiente sísmico c**: escribís c directamente y no se usa la
  norma.

# El resultado (lado derecho)

- La línea de arriba: el coeficiente c y de dónde sale, el peso total W y el
  cortante basal c·W.
- **Entrepisos**: nivel del piso, peso W, cortante Vu y la relación en X y en
  Y. Una relación mayor que 1 quiere decir que los muros de ese entrepiso y
  dirección no resisten el cortante.
- **Muros**: por entrepiso, dirección y muro: largo L, altura media H, FAE,
  área efectiva AE, carga vertical P, su parte del cortante Vu, su resistencia
  VmR y la relación (en rojo si pasa de 1).
- **Condiciones**: las del inciso 12.3.2.4.2 y del Tipo II: área, número de
  niveles, altura, relación de la planta, altura entre el lado menor, muros en
  cada dirección, muros perimetrales en los dos lados y excentricidad de las
  áreas efectivas. Las que se pueden medir salen **Cumple** o **No cumple**;
  las demás (muros continuos, tamaño de los cuartos, cubo de escaleras o
  cuarto de azotea, losas rígidas) dicen **Confirmar**: revisalas en los
  planos. Si una no se cumple, el método no se aplica y hay que usar el método
  general.

# La memoria

**Guardar memoria…** escribe la memoria de cálculo en el idioma de la
interfaz, en **PDF**, **HTML** o **Markdown** (elegís el tipo en el diálogo
del archivo). Trae los datos del proyecto (nombre, descripción, autor,
empresa, fecha), el método, los datos, el sismo, la tabla por entrepiso, la
**planta de cada entrepiso** con cada muro coloreado según su relación (verde
hasta 1, rojo si pasa, gris si no es de carga), el resumen por entrepiso y
dirección, todos los muros, las condiciones y la conclusión. El Markdown
guarda cada planta como un archivo SVG al lado.

**Aceptar** guarda los datos en el proyecto; ningún resultado depende de
ellos, así que guardarlos nunca desbloquea el modelo.
