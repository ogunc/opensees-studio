"""The design checks' own words in Spanish, for the calculation memory.

The design engine (:mod:`core.design`, :mod:`services.steel_design`) names its
limit states, its calculation steps and its notes in English. The memory prints
them in the reader's language: :func:`translate_design` rewrites one of those
strings through an exact table, then through patterns for the strings that
carry numbers, then through the phrases inside an equation name
("F2-2 inelastic LTB" → "F2-2 PLT inelástico"). Clause numbers, symbols and
formulas stay as they are; what the tables do not know stays in English, as in
:mod:`services.report_i18n`. No Qt.
"""

from __future__ import annotations

import re
from collections.abc import Callable

#: Whole strings: limit states, calculation steps, statuses.
SPANISH_DESIGN: dict[str, str] = {
    # limit states
    "Compression": "Compresión",
    "Tension": "Tracción",
    "Major flexure": "Flexión eje mayor",
    "Minor flexure": "Flexión eje menor",
    "Major shear": "Corte eje mayor",
    "Minor shear": "Corte eje menor",
    "P-M interaction": "Interacción P-M",
    "Flexure and shear": "Flexión y corte",
    "Interaction": "Interacción",
    # calculation steps
    "Available strength": "Resistencia disponible",
    "Axial ratio": "Relación axial",
    "Bending ratio": "Relación de flexión",
    "Moment ratio": "Relación de momentos",
    "Shear ratio": "Relación de corte",
    "Compression flange": "Ala comprimida",
    "Tension flange": "Ala traccionada",
    "Critical stress": "Tensión crítica",
    "Elastic buckling": "Pandeo elástico",
    "Effective area": "Área efectiva",
    "Flange area": "Área de las alas",
    "Web area": "Área del alma",
    "Leg area": "Área del ala del ángulo",
    "Flange slenderness": "Esbeltez del ala",
    "Web slenderness": "Esbeltez del alma",
    "Slenderness": "Esbeltez",
    "Globally braced flexural strength": "Resistencia a flexión con arriostramiento total",
    "Local buckling load (finite strips)": "Carga de pandeo local (bandas finitas)",
    "Local buckling moment (finite strips)": "Momento de pandeo local (bandas finitas)",
    "Distortional buckling load (finite strips)": "Carga de pandeo distorsional (bandas finitas)",
    "Distortional buckling moment (finite strips)": (
        "Momento de pandeo distorsional (bandas finitas)"
    ),
    "Nominal strength": "Resistencia nominal",
    "Plastic moment": "Momento plástico",
    "Shear coefficient": "Coeficiente de corte",
    "Shear yield": "Fluencia por corte",
    "Web plate buckling coefficient": "Coeficiente de pandeo de la placa del alma",
    "Yield load": "Carga de fluencia",
    "Yield moment": "Momento de fluencia",
    "Yield moment (flange tips in compression)": "Momento de fluencia (puntas de ala comprimidas)",
    # statuses
    "not designed": "no diseñado",
    "not checked": "no verificado",
    "clear": "libre",
    "node inside": "nodo dentro",
    # member notes
    "No load set with results.": "Ningún conjunto de carga tiene resultados.",
    "Bent about the shape's minor axis in this 2D model.": (
        "Flexión respecto al eje menor del perfil en este modelo 2D."
    ),
    "Slender element(s), fully effective at the buckling stress (E7).": (
        "Elemento(s) esbelto(s), totalmente efectivo(s) a la tensión de pandeo (E7)."
    ),
    "Web crippling (G5, H3) is not checked.": "El aplastamiento del alma (G5, H3) no se verifica.",
    "Major flexure: the sheeting braces the compression flange (Lb = 0).": (
        "Flexión eje mayor: la chapa arriostra el ala comprimida (Lb = 0)."
    ),
    "Minor flexure: the lower strength of the two senses of the moment "
    "(flange tips or web in compression).": (
        "Flexión eje menor: la menor resistencia de los dos sentidos del momento "
        "(puntas de ala o alma en compresión)."
    ),
}

#: Phrases inside an equation or a step name, after its clause number. Longest first.
_PHRASES: tuple[tuple[str, str], ...] = (
    ("lateral-torsional buckling stress", "tensión de pandeo lateral-torsional"),
    ("lateral-torsional buckling", "pandeo lateral-torsional"),
    ("global buckling stress", "tensión de pandeo global"),
    ("local-global buckling", "pandeo local-global"),
    ("flange local buckling", "pandeo local del ala"),
    ("web local buckling", "pandeo local del alma"),
    ("distortional buckling", "pandeo distorsional"),
    ("distortional slenderness", "esbeltez distorsional"),
    ("local slenderness", "esbeltez local"),
    ("global buckling", "pandeo global"),
    ("shear buckling", "pandeo por corte"),
    ("shear strength", "resistencia a corte"),
    ("flange shear", "corte en el ala"),
    ("web shear", "corte en el alma"),
    ("inelastic LTB", "PLT inelástico"),
    ("elastic LTB", "PLT elástico"),
    ("effective area", "área efectiva"),
    ("slenderness", "esbeltez"),
    ("flexural", "flexional"),
    ("yielding", "fluencia"),
    ("rupture", "rotura"),
    ("LTB", "PLT"),
)
_PHRASE = re.compile(
    r"\b(" + "|".join(re.escape(en) for en, _ in _PHRASES) + r")\b",
)
_PHRASE_ES = dict(_PHRASES)
_ABOUT = re.compile(r"\babout ([xyz])\b")
_FROM = re.compile(r"^(\S+) from ")
_TO = re.compile(r"\b([A-Z]\d[\w.-]*) to ([A-Z]\d[\w.-]*)")

_PATTERNS: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    (
        re.compile(r"^Slender element\(s\): effective area (.+) Ag\.$"),
        r"Elemento(s) esbelto(s): área efectiva \1 Ag.",
    ),
    (
        re.compile(r"^Tensile rupture \((.+)\) needs the net area and is not checked\.$"),
        r"La rotura por tracción (\1) requiere el área neta y no se verifica.",
    ),
    (
        re.compile(
            r"^Major flexure: the sheeting is on the tension flange and I6\.2\.1 does not "
            r"apply \(flange width (.+) < (.+)\): lateral-torsional buckling over Lb\.$"
        ),
        r"Flexión eje mayor: la chapa está en el ala traccionada y I6.2.1 no se aplica "
        r"(ancho del ala \1 < \2): pandeo lateral-torsional sobre Lb.",
    ),
    (
        re.compile(r"^Minor shear: the two flanges as webs of G2\.1 \((.+)\)\.$"),
        r"Corte eje menor: las dos alas como almas de G2.1 (\1).",
    ),
    (
        re.compile(r"^K = (.+) / (.+) entered; the direct analysis method uses K = 1\.$"),
        r"K = \1 / \2 ingresado; el método de análisis directo usa K = 1.",
    ),
    (
        re.compile(r"^The analysis section's area differs from (.+)'s by (.+)\.$"),
        r"El área de la sección de análisis difiere de la de \1 en \2.",
    ),
    (
        re.compile(r"^No AISC shape to check with: (.+)$"),
        r"No hay perfil AISC con el cual verificar: \1",
    ),
    (re.compile(r"^Not checked by (.+?): (.+)$"), r"No verificado según \1: \2"),
    (re.compile(r"^Combination (.+)$"), r"Combinación \1"),
    (re.compile(r"^Case (.+)$"), r"Caso \1"),
]


def _phrases(text: str) -> str:
    """``text`` with its known phrases, ``about x`` and a leading ``from`` in Spanish."""
    out = _PHRASE.sub(lambda m: _PHRASE_ES[m.group(1)], text)
    out = _ABOUT.sub(r"respecto a \1", out)
    out = _TO.sub(r"\1 a \2", out)
    return _FROM.sub(r"\1 según ", out)


def translate_design(text: str, language: str = "en") -> str:
    """One string of the design engine in ``language`` (unchanged in English)."""
    if language != "es" or not text:
        return text
    if text in SPANISH_DESIGN:
        return SPANISH_DESIGN[text]
    for pattern, repl in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(repl, text)
    if " - " in text:  # "Major flexure - F2-1 yielding": each side on its own
        return " - ".join(translate_design(part, language) for part in text.split(" - "))
    return _phrases(text)


__all__ = ["SPANISH_DESIGN", "translate_design"]
