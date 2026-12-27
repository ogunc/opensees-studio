---
title: Diseño → Losas de fundación (ACI 318)
group: Design
summary: Una losa de cáscaras sobre resortes de suelo: presiones, asentamiento, barras de cada franja, corte y punzonamiento.
see_also: assign.area_springs, design.footings, design.slabs, design.pile_caps
order: 434
---

Una losa de fundación son las **cáscaras horizontales sobre resortes de área** de
una elevación. Dibujala con cáscaras de cuatro nudos, dale el suelo con
**Asignar → Resortes de área** (el módulo de reacción, fuerza por volumen; con
**solo compresión** la losa puede levantarse), corré los casos y abrí esta
ventana. Cada elevación es una losa de la lista.

Los conjuntos de carga son los de **Diseño → Zapatas**: los de **servicio**
verifican el suelo y los de **resistencia**, el hormigón.

# Losa y suelo
Espesor, materiales, recubrimientos libres, un diámetro de barra por cara, la
**presión admisible qa** bruta y un asentamiento admisible si lo tenés. Poné el
espesor de las cáscaras: la ventana avisa si no coinciden.

**Conservar el efecto de tamaño λs**: ACI 318-19 13.2.6.2 permite omitir λs en las
resistencias a corte de una losa de fundación. ACI 318-25 lo mantiene solo para
elementos lo bastante rígidos para repartir la carga. Marcado es lo seguro.

# Franjas y columnas
**Generar desde la grilla de columnas** toma los nudos de la losa con una columna
o con carga propia. Pone una franja de columna en cada línea, un cuarto de la luz
menor a cada lado y hasta el borde en las líneas exteriores, y una franja central
entre dos de ellas. Las dos tablas se pueden editar: una franja va de su inicio a
su final, con izquierda y derecha vistas desde el inicio. Escribí la huella de
cada columna o pedestal.

# Qué se verifica
- **Suelo**: `q = k u` en cada nudo contra `qa`, la parte de la losa **en
  contacto**, el mayor **asentamiento** y la reacción total. Avisa si hay resortes
  lineales que tiran: pasalos a solo compresión.
- **Armadura de franjas** (13.3.4.1, Capítulo 8): los momentos de las cáscaras a
  través de la franja, hasta la cara de sus columnas (13.2.7.1). Las barras
  **inferiores** toman el momento bajo las columnas y las **superiores** el de los
  vanos. Cada cara lleva al menos 8.6.1.1, a no más de 2h ni 450 mm.
- **Corte en una dirección** a `d` de las columnas (13.2.7.2), en el ancho de cada
  línea de columnas con media franja central a cada lado, contra 22.5.5.1 (c) con
  las barras de la cara más liviana.
- **Punzonamiento** a `d/2` de cada columna (22.6). La fuerza es la de la columna
  menos la presión del suelo dentro de la sección, a la que se le resta 1.2 veces
  el peso del hormigón. Cerca de un borde o una esquina la sección puede quedar de
  tres o dos lados, la que sea más corta, y el momento se toma respecto de su
  centroide (8.4.4.2).

**Espesor necesario** busca la losa más delgada cuyo hormigón cumple con las
fuerzas en memoria, en pasos de 50 mm. Las fuerzas cambian con la rigidez: dales
ese espesor a las cáscaras y volvé a correr.

# Suelo de solo compresión
Sumar casos es exacto solo mientras la losa sigue en contacto. Si una parte se
levanta, una nota pide correr la combinación como un caso estático no lineal (un
caso con todos los patrones y sus factores).

# No se calcula
El punzonamiento de muros sobre la losa (su efecto en las franjas sí cuenta), la
armadura de corte, el ancho de fisuras, las franjas sobre cáscaras de tres nudos,
el asentamiento del terreno más allá de sus resortes, ni el deslizamiento.
