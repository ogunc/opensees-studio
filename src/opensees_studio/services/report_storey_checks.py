"""The seismic storey checks chapter of the report, and its Spanish.

Printed when the project has storeys and the results of its equivalent lateral
force cases (:mod:`services.storey_checks`): the spectrum scaling, then one
table per direction with its notes. :data:`SPANISH_STOREY` and
:data:`STOREY_PATTERNS` are its Spanish, which ``report_i18n`` reads; the
Results panel's Seismic checks tab uses them too (:func:`translated_table`).

No Qt.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

from opensees_studio.core import Project
from opensees_studio.services.result_tables import ResultTable

Pattern = tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]

#: The chapter's words in the report's Spanish.
SPANISH_STOREY: dict[str, str] = {
    "Seismic storey checks": "Chequeos sísmicos por piso",
    "Spectrum scaling": "Escalado del espectro",
    "Direction": "Dirección",
    "Spectrum case": "Caso espectral",
    "V ELF": "V FLE",
    "Target": "Objetivo",
    "Vt": "Vt",
    "Scale factor": "Factor de escala",
    "Needed": "Requerido",
    "Status": "Estado",
    "Scale": "Escalar",
    "OK": "OK",
    "Storey": "Piso",
    "h": "h",
    "V": "V",
    "V / Vb": "V / Vb",
    "Δe": "Δe",
    "Δe / h": "Δe / h",
    "k": "k",
    "W": "W",
    "P": "P",
    "θ": "θ",
    "Δ P / (V H)": "Δ P / (V H)",
    "Δmax / Δavg": "Δmáx / Δprom",
    "Ax": "Ax",
    "es / b": "es / b",
    "Perimeter bays": "Vanos perimetrales",
    "Irregularities": "Irregularidades",
    "ASCE 7-16 12.9.1.4.1: Vt raised to 100 % of the ELF base shear V.": (
        "ASCE 7-16 12.9.1.4.1: Vt se lleva al 100 % del cortante basal V de la FLE."
    ),
    "NSCM 8.2.2.7, Ec. 8.2-14: Vt raised to 100 % of the static Vb.": (
        "NSCM 8.2.2.7, Ec. 8.2-14: Vt se lleva al 100 % del Vb estático."
    ),
    "RNC-07 Art. 33 a: V0 raised to 0.8 a W0 / (Ω Q'), 80 % of the static base shear "
    "with the period (Ec. 13).": (
        "RNC-07 Art. 33 a: V0 se lleva a 0.8 a W0 / (Ω Q'), el 80 % del cortante basal "
        "estático con el período (Ec. 13)."
    ),
    "Not evaluated (judgement or storey strength): horizontal types 2 to 5, vertical "
    "types 4, 5a and 5b.": (
        "No evaluadas (criterio o resistencia de piso): horizontales tipos 2 a 5, "
        "verticales tipos 4, 5a y 5b."
    ),
    "Not evaluated (judgement or storey strength): plan types 2 to 4, elevation type 4 "
    "and extreme types 2Ex, 4Ex and 5Ex.": (
        "No evaluadas (criterio o resistencia de piso): en planta tipos 2 a 4, en "
        "elevación tipo 4 y extremas tipos 2Ex, 4Ex y 5Ex."
    ),
    "Not evaluated (judgement or storey strength): Art. 23 a 1, 4, 5, 6, 9 and 11.": (
        "No evaluadas (criterio o resistencia de piso): Art. 23 a 1, 4, 5, 6, 9 y 11."
    ),
    "No ±e cases: the torsion ratios are without accidental eccentricity.": (
        "Sin casos ±e: las relaciones de torsión no incluyen la excentricidad accidental."
    ),
    "No gravity case found: P is the seismic weight at and above each storey.": (
        "No se encontró caso de gravedad: P es el peso sísmico del piso y los de arriba."
    ),
    "Extreme soft storey (3Ex) in category C or D: NSCM 5.4.3 requires removing it.": (
        "Piso flexible extremo (3Ex) en categoría C o D: la NSCM 5.4.3 exige suprimirlo."
    ),
    "Extreme torsional irregularity (1b) is not permitted in category E or F (12.3.3.1).": (
        "La irregularidad torsional extrema (1b) no se permite en categoría E o F (12.3.3.1)."
    ),
    "Extreme soft storey (1b) is not permitted in category E or F (12.3.3.1).": (
        "El piso blando extremo (1b) no se permite en categoría E o F (12.3.3.1)."
    ),
    "Without both ±e cases the static eccentricity es is not evaluated.": (
        "Sin los dos casos ±e no se evalúa la excentricidad estática es."
    ),
    # irregularities
    "Torsional (Table 12.3-1 1a)": "Torsional (Tabla 12.3-1 1a)",
    "Extreme torsional (Table 12.3-1 1b)": "Torsional extrema (Tabla 12.3-1 1b)",
    "Soft storey (Table 12.3-2 1a)": "Piso blando (Tabla 12.3-2 1a)",
    "Extreme soft storey (Table 12.3-2 1b)": "Piso blando extremo (Tabla 12.3-2 1b)",
    "Weight (mass) (Table 12.3-2 2)": "Peso (masa) (Tabla 12.3-2 2)",
    "Vertical geometric (Table 12.3-2 3)": "Geométrica vertical (Tabla 12.3-2 3)",
    "Torsional (Tabla 5.4.2 Tipo 1)": "Torsional (Tabla 5.4.2 Tipo 1)",
    "Extreme torsional (Tabla 5.4.4 Tipo 1Ex)": "Torsional extrema (Tabla 5.4.4 Tipo 1Ex)",
    "Soft storey (Tabla 5.4.3 Tipo 1)": "Piso flexible (Tabla 5.4.3 Tipo 1)",
    "Extreme soft storey (Tabla 5.4.4 Tipo 3Ex)": "Piso flexible extremo (Tabla 5.4.4 Tipo 3Ex)",
    "Mass (Tabla 5.4.3 Tipo 2)": "Distribución de masa (Tabla 5.4.3 Tipo 2)",
    "Geometric (Tabla 5.4.3 Tipo 3)": "Geométrica (Tabla 5.4.3 Tipo 3)",
    "Weight vs storey below (Art. 23 a 7)": "Peso respecto del piso inferior (Art. 23 a 7)",
    "Floor area vs storey below (Art. 23 a 8)": "Área respecto del piso inferior (Art. 23 a 8)",
    "Stiffness vs storey below (Art. 23 a 10)": "Rigidez respecto del entrepiso inferior (Art. 23 a 10)",
    "Static eccentricity > 0.1 b (Art. 23 a 12)": "Excentricidad estática > 0.1 b (Art. 23 a 12)",
    "Static eccentricity > 0.2 b (Art. 23 c 1)": "Excentricidad estática > 0.2 b (Art. 23 c 1)",
    "Stiffness > 2 × storey below (Art. 23 c 2)": "Rigidez > 2 × entrepiso inferior (Art. 23 c 2)",
    # RNC-07 regularity classes
    "Regular (Art. 23 a)": "Regular (Art. 23 a)",
    "One condition of Art. 23 a not met (Q' × 0.9)": "No cumple una condición del Art. 23 a (Q' × 0.9)",
    "Two or more conditions not met (Q' × 0.8)": "No cumple dos o más condiciones (Q' × 0.8)",
    "Strongly irregular, Art. 23 c (Q' × 0.7)": "Fuertemente irregular, Art. 23 c (Q' × 0.7)",
    # exemptions and redundancy
    "One storey (Exception 2).": "Un solo piso (Excepción 2).",
    "No storey drift ratio exceeds 130 % of the storey above (Exception 1).": (
        "Ninguna deriva de piso supera el 130 % de la del piso superior (Excepción 1)."
    ),
    "As set in the storey check settings.": "Según la configuración de los chequeos por piso.",
    "Extreme torsional irregularity (1b): 12.3.4.2.": "Irregularidad torsional extrema (1b): 12.3.4.2.",
    "12.3.4.2 b: no torsional irregularity and at least two framed perimeter bays per side "
    "in every storey above 35 % of V (confirm plan types 2 to 5 and that the bays belong to "
    "the seismic force-resisting system).": (
        "12.3.4.2 b: sin irregularidad torsional y con al menos dos vanos aporticados en cada "
        "lado del perímetro en todo piso que toma más del 35 % de V (confirmar los tipos en "
        "planta 2 a 5 y que los vanos son del sistema sismorresistente)."
    ),
    "P-delta need not be considered": "no hace falta considerar el efecto P-Δ",
    "amplify by 1/(1 - θ)": "amplificar por 1/(1 - θ)",
    "potentially unstable: redesign": "potencialmente inestable: rediseñar",
    "torsional irregularity": "irregularidad torsional",
    "fewer than two perimeter bays": "menos de dos vanos perimetrales",
}


def _es(text: str) -> str:
    return SPANISH_STOREY.get(text, text)


#: The phrases that carry numbers or names.
STOREY_PATTERNS: list[Pattern] = [
    (
        re.compile(r"^Storey checks ([XY]) — (.+), case '(.*)'$"),
        lambda m: f"Chequeos por piso {m.group(1)} — {m.group(2)}, caso '{m.group(3)}'",
    ),
    (
        re.compile(
            r"^Ec\. 16: second-order effects may be neglected where Δ/H <= 0\.08 V/P "
            r"\(Δ = Q Ω Δe, Q = (.+)\); largest (.+)\.$"
        ),
        r"Ec. 16: los efectos de segundo orden pueden despreciarse donde Δ/H <= 0.08 V/P "
        r"(Δ = Q Ω Δe, Q = \1); máximo \2.",
    ),
    (
        re.compile(r"^θ = P Δe / \(V h\), largest (.+); θmax = 0\.5 / \(β Cd\) = (.+?): (.+)\.$"),
        lambda m: (
            f"θ = P Δe / (V h), máximo {m.group(1)}; θmáx = 0.5 / (β Cd) = {m.group(2)}: "
            f"{_es(m.group(3))}."
        ),
    ),
    (
        re.compile(r"^Vertical irregularities 1 and 2 do not apply: (.+)$"),
        lambda m: f"Las irregularidades verticales 1 y 2 no aplican: {_exemption(m.group(1))}",
    ),
    (
        re.compile(r"^(H1a|H1b|V1a|V1b|V2|V3|P1|P1Ex|E1|E3Ex|E2|E3|A7|A8|A10|A12|C1|C2): (.+)\.$"),
        lambda m: f"{m.group(1)}: {_es(m.group(2))}.",
    ),
    (
        re.compile(r"^ρ = (.+?): (.+)$"),
        lambda m: f"ρ = {m.group(1)}: {_redundancy(m.group(2))}",
    ),
    (
        re.compile(r"^ΦP = (.+), ΦE = (.+) \(Tabla 5\.4\.1\): Ro = R × (.+)\.$"),
        r"ΦP = \1, ΦE = \2 (Tabla 5.4.1): Ro = R × \3.",
    ),
    (
        re.compile(r"^Art\. 23 d: (.+)\.$"),
        lambda m: f"Art. 23 d: {_es(m.group(1))}.",
    ),
    (re.compile(r"^P from: (.+)\.$"), r"P de: \1."),
    (
        re.compile(r"^([XY]): no results of the ELF case '(.*)'\.$"),
        r"\1: no hay resultados del caso FLE '\2'.",
    ),
]


def _exemption(text: str) -> str:
    two = re.match(r"^Two storeys in category (.) \(Exception 2\)\.$", text)
    if two:
        return f"Dos pisos en categoría {two.group(1)} (Excepción 2)."
    return _es(text)


def _redundancy(text: str) -> str:
    category = re.match(r"^Category (.): 12\.3\.4\.1 item 1\.$", text)
    if category:
        return f"Categoría {category.group(1)}: 12.3.4.1 inciso 1."
    needs = re.match(
        r"^12\.3\.4\.2: (.+); 1\.0 needs Table 12\.3-3 shown to hold \(set it in the settings\)\.$",
        text,
    )
    if needs:
        return (
            f"12.3.4.2: {_es(needs.group(1))}; 1.0 exige demostrar la Tabla 12.3-3 "
            "(indicarlo en la configuración)."
        )
    return _es(text)


def storey_phrase(text: str) -> str | None:
    """``text`` in Spanish when it is one of this chapter's phrases, else None."""
    if text in SPANISH_STOREY:
        return SPANISH_STOREY[text]
    for pattern, repl in STOREY_PATTERNS:
        if pattern.match(text):
            return pattern.sub(repl, text)
    return None


def translated_table(table: ResultTable, language: str) -> ResultTable:
    """``table`` with its title, columns, notes and words in ``language``."""
    from opensees_studio.services.report_i18n import translate

    if language != "es":
        return table
    return ResultTable(
        translate(table.title, language),
        [translate(c, language) for c in table.columns],
        [[translate(v, language) if isinstance(v, str) else v for v in row] for row in table.rows],
        [translate(n, language) for n in table.notes],
    )


def storey_checks_section(
    project: Project,
    results: Mapping[int, Any],
    result_table: Callable[[ResultTable], str],
) -> str:
    """``<h2>`` with the scaling and the per-direction tables; '' when nothing applies."""
    from opensees_studio.services.storey_checks import storey_check_tables

    tables = storey_check_tables(project, results)
    if not tables:
        return ""
    return "<h2>Seismic storey checks</h2>" + "".join(result_table(t) for t in tables)


__all__ = [
    "SPANISH_STOREY",
    "STOREY_PATTERNS",
    "storey_checks_section",
    "storey_phrase",
    "translated_table",
]
