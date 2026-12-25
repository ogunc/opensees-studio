"""What counts as non-English text: shared by the guards of the interface language.

The interface is English until the user picks another language, and the translations
are data (``data/i18n``, ``data/help/<language>``), never literals of the source.
"""

from __future__ import annotations

import re

#: Letters of Spanish, Turkish and the other Latin alphabets that English does not use.
_FOREIGN_LETTER = re.compile(r"[áéíóúñüçâêîôûàèìòùãõäëïößğışÁÉÍÓÚÑÜÇÂÊÎÔÛÀÈÌÒÙÃÕÄËÏÖĞİŞ¿¡]")

#: Spanish words that are neither English words nor symbols of a formula.
STOP_WORDS = frozenset(
    [
        "abrir",
        "aceptar",
        "acero",
        "ahora",
        "altura",
        "anexo",
        "apoyo",
        "apoyos",
        "aqui",
        "archivo",
        "archivos",
        "ayuda",
        "barra",
        "barras",
        "borrar",
        "buscar",
        "cancelar",
        "capitulo",
        "carga",
        "cargas",
        "caso",
        "casos",
        "castillo",
        "castillos",
        "cerrar",
        "columna",
        "columnas",
        "combinaciones",
        "combinacion",
        "con",
        "conexiones",
        "cortante",
        "cumple",
        "cuando",
        "dala",
        "dalas",
        "desde",
        "deriva",
        "dibujar",
        "donde",
        "editar",
        "ejemplo",
        "eje",
        "ejes",
        "elemento",
        "elementos",
        "eliminar",
        "entre",
        "entrepiso",
        "escalerilla",
        "espesor",
        "esta",
        "este",
        "figura",
        "guardar",
        "hay",
        "hormigon",
        "las",
        "losa",
        "losas",
        "los",
        "mamposteria",
        "materiales",
        "memoria",
        "modelo",
        "momento",
        "muro",
        "muros",
        "nodo",
        "nodos",
        "norma",
        "nudo",
        "nudos",
        "nuevo",
        "obra",
        "para",
        "patrones",
        "pero",
        "peso",
        "pisos",
        "porque",
        "prueba",
        "proyecto",
        "que",
        "resultado",
        "resultados",
        "secciones",
        "seleccionar",
        "sismo",
        "suelo",
        "tabla",
        "tablas",
        "techo",
        "tiempo",
        "todos",
        "una",
        "unidades",
        "valor",
        "viento",
        "viga",
        "vigas",
        "zapata",
        "zapatas",
        "zona",
        "zonas",
    ]
)
_WORD = re.compile(r"[^\W\d_]{2,}")  # a lone letter is a symbol: the ü of M·ü

#: Proper names, taken out of a text before it is judged.
PROPER_NAMES = (
    "Español",  # the name of the language in the language switches
    "Giuffré",  # Steel02: Giuffré-Menegotto-Pinto
    "Müller-Breslau",  # the influence line principle
    "NTC-Mampostería",  # the Mexican masonry standard
    "Reglamento Nacional de la Construcción",  # RNC-07
    "León",  # municipalities and departments of Nicaragua
    "TBDY",
    "Türkiye",
    "ejemplo_iii",  # file names of RNC-07 Annex D "Ejemplo III" (examples/*ejemplo_iii*)
)


def foreign_words(text: str) -> list[str]:
    """The words of ``text`` that are not English, empty when it is clean."""
    for name in PROPER_NAMES:
        text = text.replace(name, " ")
    words = _WORD.findall(text)
    return sorted({w for w in words if _FOREIGN_LETTER.search(w) or w.lower() in STOP_WORDS})
