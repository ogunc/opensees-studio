---
title: Definir → Asistente de losa nervada
group: Define
summary: Losas nervadas, reticulares y de vigueta y bovedilla como una sección de cáscara con la rigidez de sus nervios en cada dirección.
see_also: define.slab_outline, define.steel_deck, design.slabs, define.section_library
order: 1021
---

Una capa delgada sobre nervios trabaja sobre todo a lo largo de los nervios. El
asistente calcula la rigidez de la losa en cada dirección y arma una sección de
cáscara que la tiene, con los materiales que necesita, en un solo paso de
deshacer. Después se dibuja la losa con esa sección, por ejemplo con Definir →
Losa con huecos.

# Tipos
- **Nervada en una dirección**: nervios paralelos con encofrado que se retira.
- **Reticular, nervios en dos direcciones**: la segunda puede tener su propio
  ancho y separación.
- **Vigueta y bovedilla**: viguetas prefabricadas o coladas con bloques que quedan
  en la losa. Los bloques pesan y no dan rigidez.

# Datos
- **Espesor de la capa de compresión**, **altura del nervio bajo la capa**, **ancho
  del nervio** abajo y junto a la capa (nervios trapeciales) y **separación** entre
  ejes.
- **Los nervios van según** el eje local 1 o 2 de cada cáscara. Definir → Losa con
  huecos gira las cáscaras para que su eje 1 siga el ángulo que se pide ahí.
- **Concreto**: su E, ν y densidad.
- **Peso específico del relleno**: el peso medio de los bloques o casetones que
  quedan, sobre todo el espacio que ocupan. Los bloques huecos de concreto
  empiezan en 8 kN/m³; conviene escribir el dato del fabricante. Cero si el
  encofrado se retira.
- **Bloques tan resistentes como las viguetas**: los rellenos estructurales de ACI
  318-19 8.8.2 y 9.8.2, que permiten una capa más delgada.

# Qué calcula, por unidad de ancho, sin fisurar
- **A lo largo de los nervios**: la sección T de una separación, respecto de su
  propio centroide.
- **Transversal a los nervios** de una losa en una dirección: solo la capa.
- **Torsión**: la de la capa más la de los nervios, mucho menor que la de una losa
  maciza.
- **Peso y masa**: capa, nervios (los cruces una sola vez) y rellenos.

El plano de la cáscara está en los nudos tanto en la parte nervada como en la
maciza, como en toda cáscara del programa: la excentricidad entre las dos no se
modela.

# Los límites de la norma
El asistente compara la losa con ACI 318-19 8.8 (reticular) y 9.8 (una dirección):
nervios de al menos 100 mm de ancho y de altura bajo la capa hasta 3,5 veces su
ancho, separación libre hasta 750 mm, y una capa de al menos 1/12 de la separación
libre y 50 mm (40 mm sobre rellenos estructurales). Dentro de ellos se puede tomar
un Vc 10 % mayor; fuera, se diseña como losas y vigas.

# Macizos en las columnas
**También una sección maciza** agrega una placa común del mismo peralte, para las
zonas alrededor de las columnas: Definir → Losa con huecos tiene **Agregar
macizos**, que pone un cuadrado de esa sección en cada columna.
