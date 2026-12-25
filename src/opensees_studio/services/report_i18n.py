"""The report in Spanish: a translation of the words the report prints.

The report body is built in English (:mod:`services.report`); this module
rewrites its *text* — never tags, attributes or the embedded drawing — through
an exact-phrase table and a short list of patterns for the phrases that carry
numbers or names ("Results — DEAD", "Storey drift — limit 0.02, …"). A column
heading with a unit ("Elevation [m]") is translated without its unit.

What the table does not know stays in English, so a section added to the
report later still prints, untranslated, until its phrases are added to
:data:`SPANISH`. User data (case, pattern, section and material names) is not
in the table and is never translated.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable

SPANISH: dict[str, str] = {
    # layout
    "Calculation report": "Reporte de cálculo",
    "Contents": "Índice",
    "Page {page} of {pages}": "Página {page} de {pages}",
    "Every section is left out of this report.": "Todas las secciones quedaron fuera del reporte.",
    "Views": "Vistas",
    "Isometric view": "Vista isométrica",
    "Plan view (X-Y)": "Vista en planta (X-Y)",
    "Front elevation (X-Z)": "Elevación frontal (X-Z)",
    "Side elevation (Y-Z)": "Elevación lateral (Y-Z)",
    # project block
    "Field": "Campo",
    "Value": "Valor",
    "Author": "Autor",
    "Company": "Empresa",
    "Date": "Fecha",
    "Units": "Unidades",
    "Model": "Modelo",
    "Program": "Programa",
    "Revisions": "Revisiones",
    "Rev": "Rev",
    "By": "Por",
    "Description": "Descripción",
    # model chapters
    "Item": "Elemento",
    "Count": "Cantidad",
    "Joints": "Nodos",
    "Supported joints": "Nodos con apoyo",
    "Materials": "Materiales",
    "Sections": "Secciones",
    "Load patterns": "Patrones de carga",
    "Analysis cases": "Casos de análisis",
    "Load combinations": "Combinaciones de carga",
    "Storeys": "Pisos",
    "Groups": "Grupos",
    "Section cuts": "Cortes de sección",
    "Pier and spandrel forces": "Fuerzas en piers y spandrels",
    "Location": "Ubicación",
    "Pier": "Pier",
    "Spandrel": "Spandrel",
    "Bottom": "Abajo",
    "Top": "Arriba",
    "Left": "Izquierda",
    "Right": "Derecha",
    "P positive in compression; V2 and M3 act in the plane of the wall, about the "
    "centroid of the segment.": "P positivo en compresión; V2 y M3 actúan en el plano del "
    "muro, respecto del baricentro del segmento.",
    "Some labelled walls have no forces here: run the case again (they were labelled or "
    "meshed after it ran).": "Algunos muros etiquetados no tienen fuerzas aquí: corra el caso "
    "de nuevo (se etiquetaron o se mallaron después de correrlo).",
    "ID": "ID",
    "Name": "Nombre",
    "Type": "Tipo",
    "Values": "Valores",
    "None.": "Ninguno.",
    "Self weight": "Peso propio",
    "Loads": "Cargas",
    "ΣFx joint": "ΣFx nodal",
    "ΣFy joint": "ΣFy nodal",
    "ΣFz joint": "ΣFz nodal",
    "Patterns": "Patrones",
    "Terms": "Términos",
    # results
    "Results": "Resultados",
    "No results for the model as it is now: run the cases before exporting the report.": (
        "No hay resultados para el modelo tal como está: corré los casos antes de "
        "exportar el reporte."
    ),
    "Peak displacements (final step)": "Desplazamientos máximos (último paso)",
    "Peak combined displacements": "Desplazamientos combinados máximos",
    "Final-step reactions": "Reacciones del último paso",
    "Reactions": "Reacciones",
    "Component": "Componente",
    "Peak": "Máximo",
    "At": "En",
    "Node": "Nodo",
    "Sum": "Suma",
    "Step": "Paso",
    "Time": "Tiempo",
    "Mode": "Modo",
    "Eigenvalue": "Valor propio",
    "Mass ratio": "Fracción de masa",
    "Modal results": "Resultados modales",
    "Buckling load factors": "Factores de carga de pandeo",
    "Load factor λ": "Factor de carga λ",
    "Member axial forces": "Fuerzas axiales de las barras",
    "N reference": "N de referencia",
    "N critical, mode 1": "N crítica, modo 1",
    "IDA curve": "Curva IDA",
    "Peak storey drift ratio": "Deriva máxima de piso",
    "Peak storey drift ratio of each run": "Deriva máxima de piso de cada corrida",
    "Collapse": "Colapso",
    "Converged": "Convergió",
    "not converged": "no convergió",
    "yes": "sí",
    "ASCE 7-16 16.4.1.2 storey drift of the suite": "Deriva de piso del conjunto, ASCE 7-16 16.4.1.2",
    "Statistic": "Estadístico",
    "Energy balance": "Balance de energía",
    "Energy": "Energía",
    "End of run": "Al final",
    "Largest": "Máxima",
    "Input energy": "Energía de entrada",
    "Kinetic energy": "Energía cinética",
    "Deformation energy (strain + hysteretic)": "Energía de deformación (elástica + histerética)",
    "Damping energy": "Energía de amortiguamiento",
    "Balance error": "Error del balance",
    "Balance error / largest input [%]": "Error del balance / entrada máxima [%]",
    "Modal damping: the damping energy is what closes the balance.": (
        "Amortiguamiento modal: la energía de amortiguamiento es la que cierra el balance."
    ),
    "Modal contributions": "Contribuciones modales",
    "Accidental torsion": "Torsión accidental",
    "Torque": "Momento torsor",
    "Each floor's peak force along the excitation, combined over the modes, times the "
    "accidental eccentricity, applied as a static torque; the absolute response is added to "
    "the spectrum's peaks.": "La fuerza máxima de cada piso en la dirección del sismo, combinada "
    "entre los modos, por la excentricidad accidental, aplicada como momento torsor estático; el "
    "valor absoluto de la respuesta se suma a los máximos del espectro.",
    "Storey mode shapes": "Formas modales por piso",
    "Storey response (final step)": "Respuesta por piso (último paso)",
    "Storey response (CQC peaks)": "Respuesta por piso (máximos CQC)",
    "Storey response (SRSS peaks)": "Respuesta por piso (máximos SRSS)",
    "Storey": "Piso",
    "Elevation": "Elevación",
    "Height": "Altura",
    "Drift X": "Deriva X",
    "Drift Y": "Deriva Y",
    "Shear X": "Corte X",
    "Shear Y": "Corte Y",
    "Base shear": "Corte basal",
    "Base": "Base",
    "Mode shapes as OpenSees normalises them; shears need a spectrum.": (
        "Formas modales con la normalización de OpenSees; los cortes requieren un espectro."
    ),
    # design
    "Setting": "Parámetro",
    "Method": "Método",
    "Ratio limit": "Relación límite",
    "Seismic system": "Sistema sísmico",
    "Load sets": "Conjuntos de carga",
    "Load set": "Conjunto de carga",
    "Element": "Elemento",
    "Shape": "Perfil",
    "Ratio": "Relación",
    "Capacity": "Capacidad",
    "Status": "Estado",
    "Governs": "Controla",
    "Equation": "Ecuación",
    "Station": "Estación",
    "Drift ratio": "Deriva",
    "Ratio to limit": "Relación con el límite",
    "P-M interaction": "Interacción P-M",
    "on": "sí",
    "off": "no",
    "none": "ninguno",
    "not designed": "no diseñado",
    "not checked": "no verificado",
    "Joint": "Nodo",
    "Panel": "Panel",
    "Continuity": "Continuidad",
    "Columns": "Columnas",
    "Beams": "Vigas",
    "Connection": "Conexión",
    "Beam": "Viga",
    "Column": "Columna",
    "Protected zone": "Zona protegida",
    "Span": "Luz",
    "Shear": "Corte",
    "Web ratio": "Relación del alma",
    "Web status": "Estado del alma",
    "Check": "Verificación",
    "Demand": "Demanda",
    "Nominal": "Nominal",
    "Available": "Disponible",
    "Required": "Requerido",
    "Brace": "Riostra",
    "State": "Estado",
    "Analysis force": "Fuerza de análisis",
    "Expected strength": "Resistencia esperada",
    "Factor": "Factor",
    "Gusset": "Cartela",
    "Tension": "Tracción",
    "Compression": "Compresión",
    "Flexure": "Flexión",
    "Weld leg": "Cateto de soldadura",
    "Required leg": "Cateto requerido",
    "Weld ratio": "Relación de soldadura",
    "Weld status": "Estado de soldadura",
    "Splice": "Empalme",
    "Top column": "Columna superior",
    "Bottom column": "Columna inferior",
    "Required moment": "Momento requerido",
    "Required shear": "Corte requerido",
    "Beam moment": "Momento de viga",
    "Column moment": "Momento de columna",
    "Zones (x/L)": "Zonas (x/L)",
    "clear": "libre",
    "node inside": "nodo dentro",
    "Steel frame check — AISC 360-16": "Verificación de pórticos de acero — AISC 360-16",
    "Steel frame check — AISC 360-22": "Verificación de pórticos de acero — AISC 360-22",
    "Strong-column/weak-beam and panel zone (AISC 341-22 E3.4a, AISC 360-22 J10.6)": (
        "Columna fuerte/viga débil y zona de panel (AISC 341-22 E3.4a, AISC 360-22 J10.6)"
    ),
    "Connections (AISC 358-22)": "Conexiones (AISC 358-22)",
    "RBS beam checks (AISC 358-22 5.7 steps 1 and 9)": (
        "Verificaciones de viga RBS (AISC 358-22 5.7 pasos 1 y 9)"
    ),
    "RBS web connection (AISC 358-22 5.5)": "Conexión del alma RBS (AISC 358-22 5.5)",
    "SCBF protected zones (AISC 341-22 F2.5c)": "Zonas protegidas SCBF (AISC 341-22 F2.5c)",
    "SCBF gusset plates (AISC 341-22 F2.6c)": "Cartelas SCBF (AISC 341-22 F2.6c)",
    "SCBF brace connections (AISC 341-22 F2.6c)": (
        "Conexiones de riostras SCBF (AISC 341-22 F2.6c)"
    ),
    "Capacity design of braced frames (AISC 341-22 F2.3, F3.3, F4.3)": (
        "Diseño por capacidad de pórticos arriostrados (AISC 341-22 F2.3, F3.3, F4.3)"
    ),
    "SCBF beam-to-column connections (AISC 341-22 F2.6b)": (
        "Conexiones viga-columna SCBF (AISC 341-22 F2.6b)"
    ),
    "SCBF column splices (AISC 341-22 F2.6d)": "Empalmes de columna SCBF (AISC 341-22 F2.6d)",
    "Connection checks (AISC 360 Chapter J)": (
        "Verificaciones de conexiones (AISC 360 Capítulo J)"
    ),
    # reaction totals
    "Reaction totals (about the origin)": "Reacciones totales (respecto al origen)",
    "Per case and combination": "Por caso y combinación",
    "Case or combination": "Caso o combinación",
    "Bound": "Extremo",
    "Max": "Máx",
    "Min": "Mín",
    "Static": "Estático",
    "Response spectrum": "Espectro de respuesta",
    "Linear Add": "Suma lineal",
    "Envelope": "Envolvente",
    "Absolute Add": "Suma absoluta",
    "Response spectrum totals are combined over the modes from the inertia forces "
    "(nodal mass), not added up from the peak reaction of each joint.": (
        "Los totales del espectro de respuesta se combinan modo a modo a partir de las "
        "fuerzas de inercia (masa nodal), no sumando la reacción máxima de cada nodo."
    ),
    # material quantities
    "Material quantities": "Cantidades de materiales",
    "Material quantities by section": "Cantidades de materiales por sección",
    "Material quantities by material": "Cantidades de materiales por material",
    "Floor areas (floor load panels)": "Áreas de losa (paneles de carga de piso)",
    "Material kind": "Tipo de material",
    "Material": "Material",
    "Section": "Sección",
    "Length": "Longitud",
    "Area": "Área",
    "Volume": "Volumen",
    "Mass": "Masa",
    "Density from": "Densidad según",
    "Panels": "Paneles",
    "Total": "Total",
    "Steel": "Acero",
    "Concrete": "Concreto",
    "Masonry": "Mampostería",
    "Reinforcement": "Acero de refuerzo",
    "Other": "Otro",
    "Frame": "Barra",
    "Truss": "Barra de cercha",
    "Shell": "Lámina",
    "Plane": "Elemento plano",
    "Bars": "Varillas",
    "section": "sección",
    "material": "material",
    "nominal": "nominal",
    "Reinforcement of the designed beams and columns: every bar of the bending schedule, "
    "with laps, hooks, stirrups and ties.": (
        "Refuerzo de las vigas y columnas diseñadas: todas las barras de la planilla de doblado, "
        "con traslapes, ganchos, estribos y aros."
    ),
    "Reinforcement: the longitudinal bars of the fibre sections, without laps, hooks, "
    "stirrups or ties.": (
        "Acero de refuerzo: las varillas longitudinales de las secciones de fibras, sin "
        "traslapes, ganchos, estribos ni amarres."
    ),
    "The concrete has no bars in the model (no fibre sections): "
    "the reinforcement is not counted.": (
        "El concreto no tiene varillas en el modelo (no hay secciones de fibras): "
        "el acero de refuerzo no se cuenta."
    ),
    "Mass from a nominal density (7850 kg/m³ steel, 2400 concrete, 2000 masonry) "
    "where neither the section nor the material gives one.": (
        "Masa con una densidad nominal (7850 kg/m³ acero, 2400 concreto, 2000 mampostería) "
        "donde ni la sección ni el material dan una."
    ),
}
"""English phrase → Spanish, matched on a whole text run (or a heading without its unit)."""

_PATTERNS: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    (re.compile(r"^IM: (.+)$"), r"IM: \1"),
    (re.compile(r"^Collapse from IM = (.+)\.$"), r"Colapso desde IM = \1."),
    (
        re.compile(
            r"^No level collapsed up to a scale factor of (.+); add larger factors to find "
            r"the collapse intensity\.$"
        ),
        r"Ningún nivel colapsó hasta un factor de escala de \1; agregue factores mayores "
        r"para hallar la intensidad de colapso.",
    ),
    (
        re.compile(r"^Elements without global forces, left out: (\d+)\.$"),
        r"Elementos sin fuerzas globales, no considerados: \1.",
    ),
    (re.compile(r"^Results — (.+)$"), r"Resultados — \1"),
    (re.compile(r"^(.+); results in (.+)$"), r"\1; resultados en \2"),
    (re.compile(r"^Elements: (.+)$"), r"Elementos: \1"),
    (re.compile(r"^([FM][xyz]) from$"), r"\1 controlada por"),
    (re.compile(r"^Not counted: (.+)\.$"), r"No contados: \1."),
    (
        re.compile(r"^Without a section or material to measure: (.+)\.$"),
        r"Sin sección o material para medir: \1.",
    ),
    (
        re.compile(r"^(\d+) combination\(s\) left out, some of their cases have no results(.*)$"),
        r"\1 combinación(es) omitida(s), algunos de sus casos no tienen resultados\2",
    ),
    (re.compile(r"^(\d)D, (\d+) DOF per joint \(Z up\)$"), r"\1D, \2 GDL por nodo (Z arriba)"),
    (re.compile(r"^Pushover curve \(node (\d+)\)$"), r"Curva pushover (nodo \1)"),
    (re.compile(r"^Transient: (\d+) steps, dt = (.+)$"), r"Transitorio: \1 pasos, dt = \2"),
    (
        re.compile(
            r"^(\d+) more row\(s\) left out; export the full table from the Results panel \(CSV\)\.$"
        ),
        r"\1 fila(s) más omitida(s); exportá la tabla completa desde el panel de resultados (CSV).",
    ),
    (
        re.compile(r"^Storey drift — limit (.+), amplification (.+)$"),
        r"Deriva de piso — límite \1, amplificación \2",
    ),
    (re.compile(r"^(\d+) frame member\(s\) not designed\.$"), r"\1 barra(s) sin diseñar."),
    (
        re.compile(
            r"^(\d+) member\(s\) checked, (\d+) over the limit, (\d+) not designed"
            r"(?:; largest ratio ([\d.]+) \(element (\d+)\))?(.*)$"
        ),
        lambda m: (
            f"{m.group(1)} barra(s) verificada(s), {m.group(2)} sobre el límite, "
            f"{m.group(3)} sin diseñar"
            + (f"; mayor relación {m.group(4)} (elemento {m.group(5)})" if m.group(4) else "")
            + m.group(6)
        ),
    ),
]


def _rc_summary(m: re.Match[str]) -> str:
    """The concrete frame check's summary line."""
    text = (
        f"{m.group(1)} elemento(s) de concreto verificado(s), {m.group(2)} sobre el límite; "
        f"mayor relación {m.group(3)} ({_phrase(m.group(4))}, elemento {m.group(5)})."
    )
    if m.group(6):
        text += f" {m.group(6)} verificación(es) de nudo, {m.group(7)} sobre el límite."
    return text


_PATTERNS += [
    (re.compile(r"^Footing (.+)$"), r"Zapata \1"),
    (
        re.compile(r"^Commercial bars of (.+) m, cut the longest pieces first\.$"),
        r"Varillas comerciales de \1 m; se cortan primero las piezas más largas.",
    ),
    (
        re.compile(
            r"^Soil with the service load sets \((.*)\); concrete with the strength load "
            r"sets \((.*)\)\.$"
        ),
        r"Suelo con las combinaciones de servicio (\1); concreto con las combinaciones "
        r"últimas (\2).",
    ),
    (
        re.compile(
            r"^(\d+) RC member\(s\) checked, (\d+) over the limit; largest ratio ([\d.]+) "
            r"\((.+), member (\d+)\)\.(?: (\d+) joint check\(s\), (\d+) over the limit\.)?$"
        ),
        _rc_summary,
    ),
    (
        re.compile(
            r"^Shear reinforcement: (.+) \(project units\) for every member without designed "
            r"bars; slenderness \(6\.6\.4\) is not checked\.$"
        ),
        r"Refuerzo transversal: \1 (unidades del proyecto) en cada elemento sin refuerzo "
        r"diseñado; no se verifica la esbeltez (6.6.4).",
    ),
]


# Design → Slabs.
_PATTERNS += [
    (
        re.compile(r"^(.+): the strip is (\d+)° away from the ribs it is designed with\.$"),
        r"\1: la franja está a \2° de los nervios con los que se diseña.",
    ),
    (
        re.compile(
            r"^(.+): the ribs reach the column\. Two-way shear is checked as if it had a solid "
            r"head: add one \(Define → Slab with Openings\)\.$"
        ),
        r"\1: los nervios llegan a la columna. El punzonamiento se verifica como si tuviera "
        r"macizo: conviene agregarlo (Definir → Losa con huecos).",
    ),
    (
        re.compile(
            r"^Shear of the ribs not checked in (.+): only ShellMITC4 quadrilaterals give the "
            r"shear of a cut\.$"
        ),
        r"Cortante de los nervios sin verificar en \1: solo los cuadriláteros ShellMITC4 dan el "
        r"cortante de un corte.",
    ),
    (
        re.compile(
            r"^(.+): The openings leave nothing of the critical section around the column\.$"
        ),
        r"\1: los huecos no dejan nada de la sección crítica alrededor de la columna.",
    ),
]

_WORDS = re.compile(r"\b(\d+) (joint|member|area|imposed)\b")
_WORD_ES = {
    "joint": "nodal(es)",
    "member": "en barras",
    "area": "de área",
    "imposed": "impuesta(s)",
}
_LIST_PREFIX = re.compile(r"\b(Combination|Case|case)\b")
_LIST_ES = {"Combination": "Combinación", "Case": "Caso", "case": "caso"}
_UNIT = re.compile(r"^(.+?) (\[[^\]]*\])$")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)?\xa0\xa0)(.+)$", re.DOTALL)
"""A numbered heading or contents row ("2.1  Peaks"): the number stays, the title is translated."""
_PAREN = re.compile(r"^(.+) \((supports)\)$")


_CLAUSE = re.compile(r"^(AISI S100-16 )?[A-J]\d[\w.\-]*( |$)")
"""An equation name of the design checks ("F2-1 yielding", "H1-1b")."""


def _phrase(text: str) -> str:
    from opensees_studio.services.bar_schedule_tables import SPANISH_BARS
    from opensees_studio.services.design_i18n import SPANISH_DESIGN, translate_design
    from opensees_studio.services.moment_connection_check import SPANISH_MOMENT_CONNECTIONS
    from opensees_studio.services.nsp_check import SPANISH_NSP
    from opensees_studio.services.report_concrete import SPANISH_RC
    from opensees_studio.services.report_footings import SPANISH_FOOTING
    from opensees_studio.services.report_live_load import SPANISH_LIVE_LOAD
    from opensees_studio.services.report_mats import SPANISH_MATS
    from opensees_studio.services.report_pile_caps import SPANISH_PILE_CAPS
    from opensees_studio.services.report_slabs import SPANISH_SLABS
    from opensees_studio.services.report_storey_checks import SPANISH_STOREY, storey_phrase
    from opensees_studio.services.steel_joints_i18n import joint_phrase
    from opensees_studio.services.wall_i18n import wall_phrase

    if text in SPANISH:
        return SPANISH[text]
    if text in SPANISH_RC:
        return SPANISH_RC[text]
    if text in SPANISH_NSP:
        return SPANISH_NSP[text]
    if text in SPANISH_MOMENT_CONNECTIONS:
        return SPANISH_MOMENT_CONNECTIONS[text]
    if text in SPANISH_SLABS:
        return SPANISH_SLABS[text]
    wall = wall_phrase(text)
    if wall is not None:
        return wall
    joint = joint_phrase(text)
    if joint is not None:
        return joint
    if text in SPANISH_PILE_CAPS:
        return SPANISH_PILE_CAPS[text]
    if text in SPANISH_MATS:
        return SPANISH_MATS[text]
    if text in SPANISH_FOOTING:
        return SPANISH_FOOTING[text]
    if text in SPANISH_LIVE_LOAD:
        return SPANISH_LIVE_LOAD[text]
    if text in SPANISH_DESIGN:
        return SPANISH_DESIGN[text]
    if text in SPANISH_BARS:
        return SPANISH_BARS[text]
    storey = storey_phrase(text)
    if storey is not None:
        return storey
    if _CLAUSE.match(text):
        return translate_design(text, "es")
    for pattern, repl in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(repl, text)
    unit = _UNIT.match(text)
    if unit and unit.group(1) in SPANISH:
        return f"{SPANISH[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_STOREY:
        return f"{SPANISH_STOREY[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_MATS:
        return f"{SPANISH_MATS[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_LIVE_LOAD:
        return f"{SPANISH_LIVE_LOAD[unit.group(1)]} {unit.group(2)}"
    if unit and unit.group(1) in SPANISH_BARS:
        return f"{SPANISH_BARS[unit.group(1)]} {unit.group(2)}"
    paren = _PAREN.match(text)
    if paren:
        return f"{_phrase(paren.group(1))} (apoyos)"
    if _WORDS.search(text):
        return _WORDS.sub(lambda m: f"{m.group(1)} {_WORD_ES[m.group(2)]}", text)
    if _LIST_PREFIX.search(text) and ("'" in text or "Combination " in text or "Case " in text):
        return _LIST_PREFIX.sub(lambda m: _LIST_ES[m.group(1)], text)
    return text


def translate(text: str, language: str = "en") -> str:
    """One phrase in ``language`` (unchanged in English or when the table does not know it)."""
    if language != "es":
        return text
    stripped = text.strip()
    if not stripped:
        return text
    numbered = _NUMBERED.match(stripped)
    out = numbered.group(1) + _phrase(numbered.group(2)) if numbered else _phrase(stripped)
    return text.replace(stripped, out) if out != stripped else text


_TEXT = re.compile(r"(<style\b.*?</style>)|>([^<>]+)<", re.DOTALL | re.IGNORECASE)


def translate_html(page: str, language: str = "en") -> str:
    """``page`` with every text run between tags translated; tags and styles untouched."""
    if language != "es":
        return page

    def run(match: re.Match[str]) -> str:
        if match.group(1):
            return match.group(1)
        raw = match.group(2)
        text = html.unescape(raw)
        out = translate(text, language)
        return match.group(0) if out == text else f">{html.escape(out, quote=False)}<"

    return _TEXT.sub(run, page)
