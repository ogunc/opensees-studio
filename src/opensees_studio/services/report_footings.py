"""The footings chapter of the report: a summary row per footing, then its checks.

Printed when the project has footings (Design → Footings): isolated and
combined, the soil with the service load sets and the concrete (ACI 318-19)
with the strength ones. :data:`SPANISH_FOOTING` is its Spanish, which
``report_i18n`` reads.
"""

from __future__ import annotations

import html
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.number_format import format_number
from opensees_studio.services.footings import all_footing_reports, footing_load_sets
from opensees_studio.services.steel_design import load_set_label

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

#: The chapter's words in the report's Spanish.
SPANISH_FOOTING: dict[str, str] = {
    "Footings — ACI 318-19 and the soil": "Zapatas — ACI 318-19 y el suelo",
    "Footing": "Zapata",
    "Nodes": "Nodos",
    "L × B": "L × B",
    "q,max (service)": "q,máx (servicio)",
    "Governs": "Gobierna",
    "Load set": "Combinación",
    "Values": "Valores",
    "Reference": "Referencia",
    "Requires verification": "Requiere verificación",
    "Minimum depth": "Peralte mínimo",
    "Minimum steel (X bars)": "Acero mínimo (varillas en X)",
    "Minimum steel (Y bars)": "Acero mínimo (varillas en Y)",
    "Bar spacing": "Separación de varillas",
    "Development (X bars)": "Desarrollo (varillas en X)",
    "Development (Y bars)": "Desarrollo (varillas en Y)",
    "Column bars into the footing": "Varillas de la columna en la zapata",
    "Soil bearing": "Presión sobre el suelo",
    "Soil contact": "Contacto con el suelo",
    "Soil report (qa)": "Estudio de suelos (qa)",
    "Soil report": "Estudio de suelos",
    "Sliding": "Deslizamiento",
    "Overturning about X": "Volteo alrededor de X",
    "Overturning about Y": "Volteo alrededor de Y",
    "Uplift of the footing": "Levantamiento de la zapata",
    "Uplift under strength loads": "Levantamiento bajo cargas últimas",
    "Under some strength loads the column's reaction alone falls outside the footing: "
    "the factored pressure includes 0.9 × the weight of the footing, pedestal and fill, "
    "which loads the slab back.": (
        "Bajo algunas cargas últimas la reacción de la columna sola cae fuera de la zapata: "
        "la presión mayorada incluye 0.9 × el peso de la zapata, el pedestal y el relleno, "
        "que vuelve a cargar la losa."
    ),
    "Sliding of the tied footings": "Deslizamiento de las zapatas unidas por vigas de amarre",
    "A strength load pulls the column up (net tension): the footing is held down by "
    "0.9 × its weight and the fill (Uplift under strength loads), but its top "
    "reinforcement is not designed. Requires verification.": (
        "Una carga última tira de la columna hacia arriba (tracción neta): la zapata la "
        "retiene con 0.9 × su peso y el del relleno (Levantamiento bajo cargas últimas), "
        "pero su refuerzo superior no se diseña. Requiere verificación."
    ),
    "Equilibrium": "Equilibrio",
    "Factored soil pressure": "Presión mayorada del suelo",
    "One-way shear (X direction)": "Cortante en una dirección (dirección X)",
    "One-way shear (Y direction)": "Cortante en una dirección (dirección Y)",
    "Two-way shear (punching)": "Cortante en dos direcciones (punzonamiento)",
    "Flexure (X bars)": "Flexión (varillas en X)",
    "Flexure (Y bars)": "Flexión (varillas en Y)",
    "Short-direction band (X bars)": "Franja de la dirección corta (varillas en X)",
    "Short-direction band (Y bars)": "Franja de la dirección corta (varillas en Y)",
    "Bearing on the footing": "Aplastamiento sobre la zapata",
    "No service load: the soil was not checked.": (
        "Sin carga de servicio: no se verificó el suelo."
    ),
    "No strength load: the concrete was not checked.": (
        "Sin carga última: no se verificó el concreto."
    ),
    "The punching perimeter reaches the footing's edge: its shear is checked, the "
    "transfer of the column moment by eccentric shear (8.4.4.2) is not.": (
        "El perímetro de punzonamiento llega al borde de la zapata: se verifica su "
        "cortante, no la transferencia del momento de la columna por cortante excéntrico "
        "(8.4.4.2)."
    ),
    "The punching perimeter does not fit in the footing: one-way shear governs.": (
        "El perímetro de punzonamiento no cabe en la zapata: gobierna el cortante en una dirección."
    ),
    "No service (ASD) combination: the soil is checked with the strength loads, "
    "which is conservative. Name service combinations ASD or SLS, or pick them.": (
        "Sin combinaciones de servicio (ASD): el suelo se verifica con las cargas últimas, "
        "lo que es conservador. Nombrá las combinaciones de servicio ASD o SLS, o elegilas."
    ),
    "No load set with static results: run the cases first.": (
        "Ninguna combinación tiene resultados estáticos: corré los casos primero."
    ),
}


def _e(value: object) -> str:
    return html.escape(str(value))


def footings_section(project: Any, results: Mapping[int, Any], settings: Any, table: Table) -> str:
    """Design → Footings: a summary row per footing, then every check of each one."""
    if not settings.footings and not settings.combined_footings:
        return ""
    reports = all_footing_reports(project, results, settings)
    service, strength, _notes = footing_load_sets(project, settings)
    out = [
        "<h2>Footings — ACI 318-19 and the soil</h2>",
        "<p>Soil with the service load sets ("
        + _e(", ".join(load_set_label(project, s) for s in service) or "none")
        + "); concrete with the strength load sets ("
        + _e(", ".join(load_set_label(project, s) for s in strength) or "none")
        + ").</p>",
    ]
    rows = [
        [
            r.label,
            ", ".join(map(str, r.node_ids)),
            f"{format_number(r.plan[2])} × {format_number(r.plan[3])}",
            f"{format_number(r.q_max)}" if r.pressure is not None else "-",
            ratio_text(r.ratio) if r.governing else "-",
            r.status,
            r.governing,
            r.load_set,
        ]
        for r in reports
    ]
    out.append(
        table(
            [
                "Footing", "Nodes", "L × B", "q,max (service)", "Ratio", "Status", "Governs",
                "Load set",
            ],
            rows,
        )
    )  # fmt: skip
    for report in reports:
        if not report.checks:
            continue
        out.append(f"<h3>Footing {_e(report.label)}</h3>")
        out.append(
            table(
                ["Check", "Ratio", "Values", "Reference", "Load set"],
                [
                    [c.name, ratio_text(c.ratio), c.value, c.reference, c.load]
                    for c in sorted(report.checks, key=lambda c: -c.ratio)
                ],
            )
        )
        out += [f"<p class='note'>{_e(note)}</p>" for note in report.notes]
    return "".join(out)
