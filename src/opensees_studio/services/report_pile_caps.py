"""The pile caps chapter of the report: a summary row per cap, its piles and its checks.

Printed when the project has pile caps (Design → Pile Caps).
:data:`SPANISH_PILE_CAPS` is its Spanish, which ``report_i18n`` reads.
"""

from __future__ import annotations

import html
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.pile_caps import PILE_HEADERS, check_pile_caps, pile_rows

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

SPANISH_PILE_CAPS: dict[str, str] = {
    "Pile caps — ACI 318": "Cabezales de pilotes — ACI 318",
    "Pile cap": "Cabezal",
    "Pile": "Pilote",
    "Piles": "Pilotes",
    "Plan": "Planta",
    "Pile forces (compression positive)": "Fuerzas en los pilotes (compresión positiva)",
    "Pile edge distance": "Distancia del pilote al borde",
    "Pile embedment": "Empotramiento del pilote",
    "Pile compression": "Compresión en el pilote",
    "Pile tension": "Tracción en el pilote",
    "Pile lateral force": "Fuerza lateral en el pilote",
    "Soil report (Qa)": "Estudio de suelos (Qa)",
    "Soil report (Ta)": "Estudio de suelos (Ta)",
    "Soil report (Ha)": "Estudio de suelos (Ha)",
    "Column bars into the cap": "Varillas de la columna en el cabezal",
    "Two-way shear at the column": "Punzonamiento en la columna",
    "Two-way shear at the piles": "Punzonamiento en los pilotes",
    "Bearing on the cap": "Aplastamiento sobre el cabezal",
    "Strut at the pile": "Puntal en el pilote",
    "Strut at the column": "Puntal en la columna",
    "Strut angle": "Ángulo del puntal",
    "Node on the pile": "Nodo sobre el pilote",
    "Tie (X bars)": "Tensor (varillas en X)",
    "Tie (Y bars)": "Tensor (varillas en Y)",
    "Tie anchorage (X bars)": "Anclaje del tensor (varillas en X)",
    "Tie anchorage (Y bars)": "Anclaje del tensor (varillas en Y)",
    "no section in the cap": "ninguna sección en el cabezal",
    "the column's struts do not fit in the depth of the cap": (
        "los puntales de la columna no caben en el peralte del cabezal"
    ),
    "No service load: the piles were not checked.": (
        "Sin carga de servicio: no se verificaron los pilotes."
    ),
    "Some piles are in tension: their reinforcement must be developed into the cap.": (
        "Hay pilotes en tracción: su refuerzo debe desarrollarse dentro del cabezal."
    ),
    "The piles stand in one line and the column brings a moment about it: tie beams or the "
    "piles' own bending must take it.": (
        "Los pilotes están en una línea y la columna trae un momento alrededor de ella: deben "
        "tomarlo vigas de amarre o la flexión de los propios pilotes."
    ),
    "The column's punching perimeter does not fit in the cap: one-way shear governs.": (
        "El perímetro de punzonamiento de la columna no cabe en el cabezal: gobierna el "
        "cortante en una dirección."
    ),
    "The punching perimeter reaches the edge of the cap: its shear is checked, the "
    "transfer of the column moment by eccentric shear (8.4.4.2) is not.": (
        "El perímetro de punzonamiento llega al borde del cabezal: se verifica su cortante, no "
        "la transferencia del momento de la columna por cortante excéntrico (8.4.4.2)."
    ),
}


def _e(value: object) -> str:
    return html.escape(str(value))


def pile_caps_section(project: Any, results: Mapping[int, Any], settings: Any, table: Table) -> str:
    """Design → Pile Caps: the summary, then the piles and every check of each cap."""
    if not settings.pile_caps:
        return ""
    labels = labels_for(project.meta.units)
    reports = check_pile_caps(project, results, settings)
    designs = {d.node_id: d for d in settings.pile_caps}
    out = ["<h2>Pile caps — ACI 318</h2>"]
    out.append(
        table(
            ["Pile cap", "Piles", "Plan", "Ratio", "Status", "Governs", "Load set"],
            [
                [
                    r.label,
                    len(designs[r.node_id].piles),
                    f"{format_number(r.plan[2])} × {format_number(r.plan[3])} × "
                    f"{format_number(designs[r.node_id].thickness)}",
                    ratio_text(r.ratio) if r.governing else "-",
                    r.status,
                    r.governing,
                    r.load_set,
                ]
                for r in reports
            ],
        )
    )
    for report in reports:
        if not report.checks:
            continue
        out.append(f"<h3>{_e(report.label)}</h3>")
        out.append("<h4>Pile forces (compression positive)</h4>")
        units = ["", labels.length, labels.length, *[labels.force] * 5]
        headers = [f"{h} [{u}]" if u else h for h, u in zip(PILE_HEADERS, units, strict=True)]
        out.append(table(headers, pile_rows(report)))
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


__all__ = ["SPANISH_PILE_CAPS", "pile_caps_section"]
