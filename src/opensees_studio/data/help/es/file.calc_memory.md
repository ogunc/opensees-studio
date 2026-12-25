---
title: Archivo → Exportar → Memoria de cálculo
group: File
summary: Memoria de cálculo de las revisiones de acero, con fórmulas y números.
see_also: concepts.units, file.export_report, design.steel_check, design.connections, design.gussets, design.column_splices, design.chapter_j
order: 530
---

Exporta el diseño de acero como un documento:

- **Portada**: proyecto, autor, empresa, fecha, versión del programa y
  revisiones (Archivo → Información del proyecto).
- **Índice** de todas las barras con su perfil, ratio y estado.
- **Una hoja por barra**: revisión que gobierna, conjunto de cargas y estación;
  las propiedades geométricas del perfil; cada estado límite con demanda,
  capacidad y ratio **donde ese ratio es mayor**, con su conjunto de cargas y su
  estación (fracción de la longitud), así el corte de una viga simple es el del
  apoyo y no el cero del centro; y los pasos del cálculo de esa misma estación
  (fórmula, sustitución, valor).
- **Nudos y conexiones sísmicas**: la tabla de nudos SMF (E3.4a, zona de panel
  J10.6 y placas de continuidad E3.6f), las conexiones RBS de AISC 358-22 y la
  revisión 5.5 de su conexión al alma, las zonas protegidas SCBF, las placas
  gusset y las conexiones de riostras F2.6c, los nudos viga-columna F2.6b, los
  empalmes de columna F2.6d, las revisiones del Capítulo J de AISC 360 y el
  diseño por capacidad F2.3, cada uno con su demanda, capacidad, ratio y
  estado; las revisiones del Capítulo J también traen sus pasos de cálculo.
- **Idioma**: inglés o español, a elegir en el diálogo.
- **Formatos**: HTML, Markdown, LaTeX, texto OpenDocument (ODT) y PDF.
- **Barras**: todas las diseñadas, la selección actual o solo las que no
  cumplen (NG).
- **Números**: con tres decimales como máximo, o en notación científica cuando
  son muy chicos o muy grandes (ver *Unidades y el solucionador*); las
  revisiones usan los valores completos.

La memoria reproduce las revisiones hechas en esta sesión; primero hay que
correr los conjuntos de cargas.
