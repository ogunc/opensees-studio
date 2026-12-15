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
    # composite beams (AISC 360-22 Chapter I)
    "Construction flexure (steel alone)": "Flexión en construcción (solo acero)",
    "Positive flexure (composite)": "Flexión positiva (compuesta)",
    "Shear (steel alone)": "Corte (solo acero)",
    "Steel anchors (ΣQn)": "Conectores de corte (ΣQn)",
    "Live load deflection": "Flecha por carga viva",
    "I3.2a(a) plastic, PNA in the slab": "I3.2a(a) plástico, EN plástico en la losa",
    "I3.2a(a) plastic, PNA in the top flange": "I3.2a(a) plástico, EN plástico en el ala superior",
    "I3.2a(a) plastic, PNA in the web": "I3.2a(a) plástico, EN plástico en el alma",
    "I3.2a(b) elastic (h/tw > 3.76 √(E/Fy))": "I3.2a(b) elástico (h/tw > 3.76 √(E/Fy))",
    "I1.3(a) concrete strength": "I1.3(a) resistencia del concreto",
    "I1.3(b) steel yield stress": "I1.3(b) fluencia del acero",
    "I3.2c(a) rib height": "I3.2c(a) altura de la nervadura",
    "I3.2c(a) rib width": "I3.2c(a) ancho de la nervadura",
    "I3.2c(c) slab above the deck": "I3.2c(c) losa sobre el steel deck",
    "I3.2c(b) stud above the deck": "I3.2c(b) conector sobre el steel deck",
    "I3.2c(b) cover over the stud": "I3.2c(b) recubrimiento sobre el conector",
    "I8.1 stud diameter": "I8.1 diámetro del conector",
    "I8.1 stud on the flange": "I8.1 conector sobre el ala",
    "I8.2 stud length": "I8.2 longitud del conector",
    "I8.2d(e) maximum spacing": "I8.2d(e) separación máxima",
    "I8.2d(d) minimum spacing": "I8.2d(d) separación mínima",
    "I8.2c studs fit in the ribs": "I8.2c los conectores caben en las nervaduras",
    "C to the top of steel": "C al borde superior del acero",
    "below the top of steel": "bajo el borde superior del acero",
    "depth of 0.85 f'c holding C": "profundidad de 0.85 f'c que equilibra C",
    "Steel in compression": "Acero comprimido",
    "Effective width": "Ancho efectivo",
    "concrete force to the top of steel": "fuerza del concreto al borde superior del acero",
    "transformed, uncracked": "transformada, no fisurada",
    "first yield, loads before hardening on the steel": (
        "primera fluencia, cargas previas al fraguado sobre el acero"
    ),
    "Composite beam: checked by Design → Composite Beams (AISC 360-22 Chapter I).": (
        "Viga compuesta: verificada en Diseño → Vigas compuestas (AISC 360-22 Capítulo I)."
    ),
    "The member is not in the model any more.": "La barra ya no está en el modelo.",
    # buckling-restrained braces (AISC 341-22 F4)
    "Buckling-restrained brace: checked by Design → BRB Braces (AISC 341-22 F4).": (
        "Riostra de pandeo restringido: verificada en Diseño → Riostras BRB (AISC 341-22 F4)."
    ),
    "The element is not in the model any more.": "El elemento ya no está en el modelo.",
    "Horizontal: no storey drift to read the deformation at.": (
        "Horizontal: no hay deriva de piso con la cual leer la deformación."
    ),
    "No design earthquake case with results: the strain is not checked.": (
        "No hay caso de sismo de diseño con resultados: no se verifica la deformación unitaria."
    ),
    "No design earthquake case with results: run the earthquake cases (ρ = 1) to check the "
    "core strain.": (
        "No hay caso de sismo de diseño con resultados: ejecute los casos de sismo (ρ = 1) "
        "para verificar la deformación unitaria del núcleo."
    ),
    "Not a horizontal beam bending in the vertical plane.": (
        "No es una viga horizontal que flexiona en el plano vertical."
    ),
    "No slab width: no neighbouring beam and no slab edge given.": (
        "Sin ancho de losa: no hay viga vecina ni borde de losa indicado."
    ),
    "The studs may lack slip capacity (Commentary I3.2d.1): span over 30 ft, less than "
    "50 % composite and under 16 kip/ft of stud strength. Evaluate the slip or add studs.": (
        "Los conectores pueden no tener capacidad de deslizamiento (Comentario I3.2d.1): luz "
        "mayor de 30 ft, menos de 50 % de acción compuesta y menos de 16 kip/ft de resistencia "
        "de conectores. Evalúe el deslizamiento o agregue conectores."
    ),
    # floor walking vibration (AISC DG11 Chapter 4)
    "S (live + slab + superimposed) + self weight": (
        "S (viva + losa + sobreimpuesta) + peso propio"
    ),
    "centroid above the steel's": "centroide sobre el del acero",
    "transformed, 1.35 Ec (3.2)": "transformada, 1.35 Ec (3.2)",
    "Lj wj/S + self weight": "Lj wj/S + peso propio",
    "Cj (Ds/Dj)^¼ Lj ≤ ⅔ floor width (4-3)": "Cj (Ds/Dj)^¼ Lj ≤ ⅔ ancho del piso (4-3)",
    "Cg (Dj/Dg)^¼ Lg ≤ ⅔ floor length (4-4)": "Cg (Dj/Dg)^¼ Lg ≤ ⅔ largo del piso (4-4)",
    "⅔ Lj (edge girder)": "⅔ Lj (viga principal de borde)",
    "Table 4-1": "Tabla 4-1",
    "The beams span less than half the girder: check the beam panel mode and the combined "
    "mode separately (DG11 4.1.2).": (
        "Las vigas salvan menos de la mitad de la viga principal: verifique por separado el "
        "modo del paño de vigas y el modo combinado (DG11 4.1.2)."
    ),
    "A joist needs its chord area, Ichords and depth.": (
        "Una vigueta necesita el área de sus cuerdas, Ichords y su peralte."
    ),
    "A girder needs its span.": "Una viga principal necesita su luz.",
    "No floor bay was checked.": "No se verificó ningún paño de piso.",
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
    "Web legs area": "Área de las alas espalda con espalda",
    "Outstanding legs area": "Área de las alas salientes",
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
    "Connector spacing a not given: E6 slenderness not modified.": (
        "Separación a de los conectores no indicada: la esbeltez no se modifica según E6."
    ),
    "Double-angle flexure: the smaller of the web legs in tension and in compression (F9).": (
        "Flexión del angular doble: la menor entre las alas espalda con espalda traccionadas "
        "y comprimidas (F9)."
    ),
    "Double angle bent about its axis of symmetry: yielding and leg local buckling; "
    "lateral-torsional buckling is not checked.": (
        "Angular doble flexionado respecto a su eje de simetría: fluencia y pandeo local del "
        "ala; el pandeo lateral-torsional no se verifica."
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
    ("web leg local buckling", "pandeo local del ala espalda con espalda"),
    ("web legs in compression", "alas espalda con espalda comprimidas"),
    ("web legs in tension", "alas espalda con espalda traccionadas"),
    ("leg local buckling", "pandeo local del ala"),
    ("flexural-torsional", "flexotorsional"),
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
    (
        re.compile(r"^\(Lc/r\)m = (.+) from \(Lc/r\)o = (.+) \((E6-\w+)\)\.$"),
        r"(Lc/r)m = \1 a partir de (Lc/r)o = \2 (\3).",
    ),
    (
        re.compile(r"^E6\.2: a/ri = (.+) exceeds 3/4 of the member's slenderness \((.+)\)\.$"),
        r"E6.2: a/ri = \1 supera 3/4 de la esbeltez de la barra (\2).",
    ),
    (
        re.compile(r"^Not a steel member: its material (.+) is not steel\.$"),
        r"No es una barra de acero: su material \1 no es acero.",
    ),
    (
        re.compile(
            r"^(\d+) member\(s\) not checked: their section's material is concrete or "
            r"masonry, not steel\.$"
        ),
        r"\1 barra(s) sin verificar: el material de su sección es hormigón o mampostería, "
        r"no acero.",
    ),
    (
        re.compile(r"^f'c = (.+) ksi, limits 3 to (.+) ksi$"),
        r"f'c = \1 ksi, límites 3 a \2 ksi",
    ),
    (re.compile(r"^average (.+)$"), r"promedio \1"),
    (re.compile(r"^Slab (.+) is not defined\.$"), r"La losa \1 no está definida."),
    (re.compile(r"^No AISC shape: (.+)$"), r"Sin perfil AISC: \1"),
    (re.compile(r"^(.+) is not an I-shape\.$"), r"\1 no es un perfil I."),
    (
        re.compile(r"^(\d+) studs per half span do not fit in (\d+) ribs at (\d+) per rib\.$"),
        r"\1 conectores por media luz no caben en \2 nervaduras a \3 por nervadura.",
    ),
    (
        re.compile(
            r"^Composite action (.+) is below 25 %: the Commentary's Iequiv does not apply\.$"
        ),
        r"La acción compuesta \1 es menor que 25 %: no se aplica la Iequiv del Comentario.",
    ),
    (
        re.compile(
            r"^fn = (.+) Hz is below 3 Hz: avoid it, or check rhythmic excitation \(DG11 Chapter 5\)\.$"
        ),
        r"fn = \1 Hz es menor que 3 Hz: evítelo, o verifique la excitación rítmica (DG11 Capítulo 5).",
    ),
    (
        re.compile(r"^fn = (.+) Hz is above 9 Hz: a high-frequency floor \(DG11 Chapter 6\)\.$"),
        r"fn = \1 Hz es mayor que 9 Hz: un piso de alta frecuencia (DG11 Capítulo 6).",
    ),
    (
        re.compile(
            r"^(\d+) floor bay\(s\) checked, (\d+) not satisfied; largest ap/ao (.+) \((.+)\)\.$"
        ),
        r"\1 paño(s) de piso verificado(s), \2 no cumplen; mayor ap/ao \3 (\4).",
    ),
    (
        re.compile(
            r"^β = (.+) > (.+): along each line the braces in tension must take 30 % to 70 % "
            r"of the force \(F4\.4c\)\.$"
        ),
        r"β = \1 > \2: en cada línea las riostras traccionadas deben tomar del 30 % al 70 % "
        r"de la fuerza (F4.4c).",
    ),
    (
        re.compile(
            r"^Core strain (.+) % beyond the (.+) % of the tests: ω and β must be taken from "
            r"tests at this strain \(F4\.2b\)\.$"
        ),
        r"Deformación unitaria del núcleo \1 % mayor que el \2 % de los ensayos: ω y β deben "
        r"tomarse de ensayos a esta deformación (F4.2b).",
    ),
    (
        re.compile(r"^Drift case (.+) is not in the project\.$"),
        r"El caso de deriva \1 no está en el proyecto.",
    ),
    (
        re.compile(r"^(.+) not used: run its cases first\.$"),
        r"\1 sin usar: ejecute antes sus casos.",
    ),
    (
        re.compile(
            r"^(\d+) brace\(s\) checked, (\d+) not satisfied; largest ratio (.+) \((.+)\)"
            r"(?:, largest core strain (.+) %)?\.$"
        ),
        lambda m: (
            f"{m[1]} riostra(s) verificada(s), {m[2]} no cumplen; mayor relación {m[3]} ({m[4]})"
            + (f", mayor deformación unitaria del núcleo {m[5]} %" if m[5] else "")
            + "."
        ),
    ),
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
