---
title: Unidades y el solucionador
group: Mechanics
summary: OpenSees no tiene unidades; la aplicación nunca convierte a escondidas.
see_also: concepts.model, analyze.run
order: 40
---

Cada número que se escribe está en **el** sistema de unidades del proyecto, de
forma consistente: si las longitudes son metros, las fuerzas son newtons y los
esfuerzos pascales; si las longitudes son milímetros, las fuerzas son newtons y
los esfuerzos megapascales. El solucionador suma y multiplica números sin
revisarlos, así que lo único que importa es usar un solo sistema en todo el
modelo.

- El proyecto guarda dos cosas: las **unidades del modelo**, en las que se
  escriben sus valores, y las **unidades de visualización**, en las que se
  muestran los resultados (Opciones → Unidades de visualización). Cambiar las
  unidades de visualización convierte los números de diagramas, tablas y
  gráficos; nunca reescribe el modelo ni reinterpreta lo que se escribió.
- **g** vale 9.80665 m/s² en SI, 9806.65 mm/s² en milímetros y 32.174 ft/s² en
  unidades inglesas; la aplicación elige la que corresponde al sistema cuando un
  diálogo la necesita.
- Cuando un valor se convierte (un perfil en pulgadas dentro de un proyecto SI,
  por ejemplo), el diálogo muestra el valor publicado y el convertido, y lo
  indica.

El error clásico es mezclarlas: una masa en kg con una rigidez en N/mm da un
período errado por un factor de 1000. No hay verificación de unidades que lo
detecte; solo una revisión de cordura del período, que informa el caso modal.

# Cómo escribir números
Todo campo decimal acepta un número simple, notación científica (`1e-10`,
`2.9e4`) u operaciones básicas: `+`, `-`, `*`, `/` y paréntesis, por ejemplo
`6.5/2`, `3*4.2 + 0.15` o `(12 - 0.3)/4`. La expresión se calcula al pulsar
Enter o al salir del campo, y el campo muestra el resultado. Un valor fuera del
rango del campo, una división entre cero o una expresión incompleta no se
acepta: el campo vuelve a su último valor válido. Las unidades no forman parte
de la expresión, así que `2*3` en un campo de longitud es 6 en la unidad de
longitud del modelo.

# Cómo se muestran los números
Los campos, tablas, paneles y reportes muestran un número con **tres decimales
como máximo**, o en **notación científica** cuando es muy chico o muy grande:

- un valor que necesita tres decimales o menos se muestra tal cual: `0.05`,
  `6.5`, `29000`;
- desde `0.1` hasta un millón, el valor se redondea a tres decimales: `3.33333`
  se muestra `3.333`;
- un valor menor que `0.1` que perdería dígitos, o un valor de un millón o más,
  se muestra en notación científica con tres decimales en la mantisa:
  `0.000123456` se muestra `1.235e-4` y `200000000` se muestra `2e8`.

Solo se acorta el texto: el modelo, el análisis y todos los cálculos conservan
el valor completo. Cuando un campo muestra un valor **redondeado**, su fondo se
pone **levemente amarillo** y su información emergente da el valor exacto; al
hacer clic en el campo vuelven a verse todos los dígitos, listos para editar.
Salir del campo sin escribir conserva el valor exacto, nunca el redondeado. Las
memorias de cálculo y los reportes imprimen cada número con la misma regla, así
que un valor del reporte también puede estar redondeado.
