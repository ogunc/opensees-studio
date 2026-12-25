"""The report's chapter on slabs (Design → Slabs), and its Spanish.

One section per slab of ``DesignSettings.slabs``: the strip reinforcement, the
two-way shear at each column and the cracked long-term deflection beside its
limit (:mod:`services.slab_design`). No Qt.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.slab_design import (
    DEFLECTION_HEADERS,
    PUNCHING_HEADERS,
    RIB_SHEAR_HEADERS,
    STRIP_HEADERS,
    check_slab,
    deflection_rows,
    punching_rows,
    rib_shear_rows,
    strip_rows,
)
from opensees_studio.services.slab_opening_checks import OPENING_HEADERS, opening_table

OPENING_NOTE = (
    "Half of the interrupted bars go on each side of the opening, bottom + top. Beyond the "
    "limit of 8.5.4.2 the opening rests on this analysis (8.5.4.1)."
)

#: The report's Spanish (``report_i18n`` reads this table too).
SPANISH_SLABS: dict[str, str] = {
    "Slabs — ACI 318-19": "Losas — ACI 318-19",
    "Strip reinforcement (ACI 318-19 8.5 to 8.7)": "Armadura de franjas (ACI 318-19 8.5 a 8.7)",
    "Two-way shear (ACI 318-19 22.6, 8.4.4.2)": "Punzonamiento (ACI 318-19 22.6, 8.4.4.2)",
    "Deflection (ACI 318-19 24.2)": "Flecha (ACI 318-19 24.2)",
    "Strip": "Franja",
    "Face": "Cara",
    "Bottom": "Inferior",
    "Top": "Superior",
    "Station": "Estación",
    "As req": "As req",
    "As min": "As mín",
    "Bars": "Barras",
    "Ratio": "Relación",
    "Load": "Carga",
    "Column": "Columna",
    "Δ live": "Δ viva",
    "Δ long-term": "Δ diferida",
    "Limit": "Límite",
    "Net width": "Ancho neto",
    "b0 lost": "b0 perdido",
    "Per rib": "Por nervio",
    "Shear of the ribs (ACI 318-19 22.5, 8.8, 9.8)": "Cortante de los nervios (ACI 318-19 22.5, 8.8, 9.8)",
    "Vu per rib": "Vu por nervio",
    "Openings (ACI 318-19 8.5.4)": "Huecos (ACI 318-19 8.5.4)",
    "Opening": "Hueco",
    "Centre": "Centro",
    "Size": "Tamaño",
    "Interrupted": "Interrumpido",
    "8.5.4.2 limit": "Límite 8.5.4.2",
    "Bottom bars cut": "Barras inferiores cortadas",
    "Top bars cut": "Barras superiores cortadas",
    "Add each side": "Agregar a cada lado",
    "Half of the interrupted bars go on each side of the opening, bottom + top. Beyond the "
    "limit of 8.5.4.2 the opening rests on this analysis (8.5.4.1).": "La mitad de las barras "
    "interrumpidas va a cada lado del hueco, inferiores + superiores. Más allá del límite de "
    "8.5.4.2 el hueco se justifica con este análisis (8.5.4.1).",
}


def slabs_section(
    project: Any,
    results: Mapping[int, Any],
    table: Callable[[list[str], list[list[str]]], str],
) -> str:
    """Every slab's checks, or nothing when the project defines none."""
    design = getattr(project, "design", None)
    slabs = list(getattr(design, "slabs", []) or [])
    if not slabs or not results:
        return ""
    units = project.meta.units
    length = labels_for(units).length
    out = ["<h2>Slabs — ACI 318-19</h2>"]
    for slab in slabs:
        report = check_slab(project, results, slab)
        out.append(f"<h3>{slab.name} (z = {format_number(slab.elevation)} {length})</h3>")
        out.append("<h4>Strip reinforcement (ACI 318-19 8.5 to 8.7)</h4>")
        out.append(table(STRIP_HEADERS, strip_rows(report, units)))
        if report.openings:
            out.append("<h4>Openings (ACI 318-19 8.5.4)</h4>")
            out.append(table(OPENING_HEADERS, opening_table(report.openings)))
            out.append(f"<p class='note'>{OPENING_NOTE}</p>")
        if report.rib_shear:
            out.append("<h4>Shear of the ribs (ACI 318-19 22.5, 8.8, 9.8)</h4>")
            out.append(table(RIB_SHEAR_HEADERS, rib_shear_rows(report, units)))
        if report.punching:
            out.append("<h4>Two-way shear (ACI 318-19 22.6, 8.4.4.2)</h4>")
            out.append(table(PUNCHING_HEADERS, punching_rows(report, units)))
        if report.deflections:
            out.append("<h4>Deflection (ACI 318-19 24.2)</h4>")
            out.append(table(DEFLECTION_HEADERS, deflection_rows(report, units)))
        out += [f"<p class='note'>{note}</p>" for note in report.notes]
    return "".join(out)


__all__ = ["SPANISH_SLABS", "slabs_section"]
