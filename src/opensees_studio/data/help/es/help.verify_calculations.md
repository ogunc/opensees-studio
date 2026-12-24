---
title: Ayuda → Verificar cálculos
group: Help
summary: Resuelve el Manual de Verificación en su computadora y guarda una constancia.
see_also: help.about, options.solver, design.steel_check, file.export_report
order: 1995
---

Comprueba el programa, no su modelo: resuelve los casos del Manual de Verificación
**en esta computadora, con su motor de cálculo**, y compara cada resultado con una
solución que no es nuestra (una solución exacta, un ejemplo publicado o un cálculo
independiente). Su proyecto no se abre ni se cambia, y no hace falta tener uno
abierto.

- **Verificar** inicia la corrida, unos segundos para todos los casos. El mismo
  botón la detiene.
- La lista agrupa los casos por sección: análisis desde el estático lineal hasta el
  dinámico no lineal, diseño por material y reportes. Abra un caso para ver cada
  cantidad con su valor **calculado** y de **referencia**, el error y la tolerancia.
- Un caso **pasa** cuando todas sus cantidades están dentro de la tolerancia. La
  fila de un caso muestra la cantidad más cercana a su tolerancia.
- **Guardar constancia…** escribe un PDF con la versión del programa, el motor de
  cálculo, el sistema, la fecha, el resumen por sección y cada cantidad con su
  fuente. Sale en el idioma de la interfaz. No lleva el nombre del usuario, de la
  computadora ni de un proyecto.

# Si un caso no pasa
Mire primero el error: un caso que *no se pudo resolver* apunta a la instalación
(Opciones → Solver). Una cantidad fuera de tolerancia significa que esta
instalación no da el resultado con que se publicó la versión: guarde la constancia
y repórtela con la versión.

# Lo que no dice
La constancia cubre los casos que enumera. No revisa su modelo, sus cargas ni sus
opciones de diseño, y no reemplaza la revisión del ingeniero responsable.

El modelo, la referencia y las fuentes de cada caso están en el
[Manual de Verificación](https://github.com/marcel1983/opensees-studio/blob/main/docs/verification-manual.md);
los modelos de los casos de análisis, para abrirlos y correrlos a mano, están en la
carpeta `examples/verification` del código fuente.

Necesita OpenSeesPy instalado (Opciones → Solver).
