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
    STRIP_HEADERS,
    check_slab,
    deflection_rows,
    punching_rows,
    strip_rows,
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
        if report.punching:
            out.append("<h4>Two-way shear (ACI 318-19 22.6, 8.4.4.2)</h4>")
            out.append(table(PUNCHING_HEADERS, punching_rows(report, units)))
        if report.deflections:
            out.append("<h4>Deflection (ACI 318-19 24.2)</h4>")
            out.append(table(DEFLECTION_HEADERS, deflection_rows(report, units)))
        out += [f"<p class='note'>{note}</p>" for note in report.notes]
    return "".join(out)


__all__ = ["SPANISH_SLABS", "slabs_section"]
