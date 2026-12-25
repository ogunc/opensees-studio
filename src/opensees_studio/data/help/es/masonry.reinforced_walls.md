---
title: Mampostería → Muros reforzados (TMS 402)
group: Design
summary: Diseño por resistencia de los muros de mampostería reforzada con la TMS 402-16: flexocompresión, cortante, diseño por capacidad de los muros especiales y límites del refuerzo.
see_also: masonry.simplified_check, define.masonry_walls
order: 828
---

Revisa cada muro de tipo **Reforzado** (Mampostería → Muros de mampostería)
con el diseño por resistencia de la TMS 402-16, capítulo 9. Las fuerzas salen
de los entrepisos de la [Revisión simplificada](masonry.simplified_check):
defina allí primero el código sísmico, las cargas y las áreas de piso. Este
diálogo no las cambia.

## Fuerzas de cada muro

- **Vu** es la parte del cortante del entrepiso que toma el muro, por área
  efectiva, como en la revisión simplificada.
- **Mu** es la misma parte del momento de vuelco de las fuerzas de piso
  respecto de la base del entrepiso (el muro es un voladizo desde su base).
- **D** y **L** son las cargas de gravedad sobre la media altura del muro. El
  sismo se revisa con **0.9 D** (la menor carga axial; también la Pu del
  cortante de la mampostería) y con **1.2 D + f1 L**, f1 el *factor de carga viva
  con sismo* (0.5 en ASCE 7 para cargas vivas comunes).

Cada muro se toma con su longitud y espesor completos. No se descuentan
puertas ni ventanas, como en la revisión simplificada; revise a mano los
machones entre aberturas grandes.

## Datos

- **Piezas**: bloque de concreto (εmu = 0.0025) o arcilla (εmu = 0.0035).
- **f'm** y **fy** en MPa (2000 psi = 13.8 MPa; grado 60 = 414 MPa).
- **Clase de muro de cortante**: reforzado ordinario, intermedio o especial
  (TMS 402 7.3.2). Fija el refuerzo máximo, la separación de las barras y,
  en los muros especiales, el diseño por capacidad del cortante.
- **Relleno**: total (γg = 1.0) o parcial (γg = 0.75).
- **Contar las barras en compresión**: suman a la resistencia a flexión. Los
  ejemplos resueltos las cuentan; desmárquelo para dejarlas fuera.
- **Barras de cada muro**: la barra vertical y su separación (las barras van
  del recubrimiento al otro extremo, a lo sumo a esa distancia), otra barra en
  los dos extremos si la hay (0 = la misma), la barra horizontal y su
  separación (vigas de amarre) y el recubrimiento al centro de la barra
  extrema. Todo en mm y mm².

## Revisiones

- **Flexocompresión**: Mu ≤ φMn con φ = 0.9, Mn por compatibilidad de
  deformaciones (bloque de 0.80 f'm sobre 0.80 c, barras elastoplásticas) con
  las dos cargas axiales y en los dos sentidos.
- **Resistencia axial** (9.3.4.1.1): Pu ≤ φPn con la reducción por esbeltez;
  la altura efectiva es el doble de la altura en un muro con el borde superior
  libre.
- **Cortante** (9.3.4.1.2): Vn = (Vnm + Vns) γg, Vnm = [4.0 − 1.75 Mu/(Vu dv)]
  An √f'm + 0.25 Pu, Vns = 0.5 (Av/s) fy dv, con el límite de 6 a 4 An √f'm γg;
  φ = 0.8, dv la longitud del muro. En un muro **especial** el cortante de
  diseño **Vu,d** es el de 1.25 Mn, a lo sumo 2.5 Vu (7.3.2.6.1.1).
- **Refuerzo máximo a flexión** (9.3.3.2): con la mampostería en εmu y la
  barra extrema en α εy, el muro debe resistir aún D + 0.75 L. Con
  Mu/(Vu dv) ≥ 1, α es 1.5 en muros ordinarios, 3 en intermedios y 4 en
  especiales (9.3.3.2.1 a 9.3.3.2.3); un muro bajo toma 1.5 sea cual sea su
  clase, porque un muro de cortante reforzado se diseña con R > 1.5
  (9.3.3.2.4).
- **Separación**: 120 in (3048 mm) en ambas direcciones en muros ordinarios
  (7.3.2.3.1); 48 in (1219 mm) para las barras verticales y 120 in para las
  horizontales en intermedios (7.3.2.5); la menor de L/3, H/3 y 48 in en
  ambas direcciones en especiales (7.3.2.6 a, b).
- **Muros especiales** (7.3.2.6 c): ρv y ρh de al menos 0.0007 cada una y
  0.002 juntas, y ρv de al menos un tercio de la cuantía horizontal que pide el
  cortante.

Las cláusulas se revisaron contra el texto de la TMS 402-16. Las fórmulas
reproducen los ejemplos resueltos de Taly (2011, ejemplos 7.16 a 7.18) y
Klingner (2010, 6.4.3), escritos para el MSJC 2008, cuyas ecuaciones conserva
la TMS 402-16.

**Guardar reporte…** escribe la memoria (PDF, HTML o Markdown) en el idioma de
la interfaz: los datos, las barras de cada muro y cada revisión.
