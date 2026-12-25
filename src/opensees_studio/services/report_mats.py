"""The mat foundations chapter of the report (Design → Mat Foundations), and its Spanish.

``report_i18n`` reads :data:`SPANISH_MATS`. No Qt.
"""

from __future__ import annotations

import html
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.mat_design import (
    NO_SHEAR,
    PUNCHING_HEADERS,
    SHEAR_HEADERS,
    SOIL_HEADERS,
    STRIP_HEADERS,
    SUPERPOSED,
    UPLIFT,
    check_mats,
    punching_rows,
    shear_rows,
    soil_rows,
    strip_rows,
)

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

SPANISH_MATS: dict[str, str] = {
    "Mat foundations — ACI 318": "Losas de fundación — ACI 318",
    "Soil under service loads": "Suelo con cargas de servicio",
    "Strip reinforcement (13.3.4, 8.6.1.1)": "Armadura de franjas (13.3.4, 8.6.1.1)",
    "One-way shear (13.2.7.2, 22.5)": "Corte en una dirección (13.2.7.2, 22.5)",
    "Two-way shear at the columns (22.6, 8.4.4.2)": (
        "Punzonamiento en las columnas (22.6, 8.4.4.2)"
    ),
    "In contact": "En contacto",
    "Settlement": "Asentamiento",
    "Spacing": "Separación",
    "Sides": "Lados",
    "Load": "Carga",
    "Strip": "Franja",
    "Face": "Cara",
    "Bottom": "Inferior",
    "Top": "Superior",
    "Station": "Estación",
    "As min": "As mín",
    "Bars": "Barras",
    "Column": "Columna",
    UPLIFT: (
        "Parte de la losa tira del suelo con cargas de servicio: los resortes son lineales. "
        "Hacelos de solo compresión (Asignar → Resortes de área) y volvé a correr."
    ),
    SUPERPOSED: (
        "Parte de la losa se levanta y la combinación suma casos separados, lo que no es exacto "
        "con resortes de solo compresión: corré la combinación como un caso estático no lineal."
    ),
    NO_SHEAR: (
        "Las cáscaras no dan corte transversal (elementos de placa delgada): no se verificó el "
        "corte en una dirección. Usá ShellMITC4."
    ),
    "No flat shells at this elevation.": "No hay cáscaras horizontales en esta elevación.",
    "No load set with static results: run the cases.": (
        "Ningún grupo de carga tiene resultados estáticos: corré los casos."
    ),
    "The mat has no area springs: the soil was not checked.": (
        "La losa no tiene resortes de área: no se verificó el suelo."
    ),
    "The covers leave no effective depth.": "Los recubrimientos no dejan peralte efectivo.",
}


def mats_section(project: Any, results: Mapping[int, Any], settings: Any, table: Table) -> str:
    """Every mat's soil, reinforcement and shear; nothing when the project has none."""
    if not settings.mats:
        return ""
    units = project.meta.units
    labels = labels_for(units)
    length, force, stress = labels.length, labels.force, labels.stress
    moment = f"{force}·{length}"
    dimensions = {
        "q,max": stress, "q,min": stress, "qa": stress, "vu": stress, "φvc": stress,
        "Settlement": length, "Station": length, "Spacing": length, "d": length, "b0": length,
        "ΣR": force, "Vu": force, "Pu": force, "φVc": force,
        "Mu": moment, "φMn": moment, "Mu,x": moment, "Mu,y": moment,
        "As req": f"{length}²", "As min": f"{length}²",
    }  # fmt: skip

    def titled(headers: Sequence[str]) -> list[str]:
        return [f"{h} [{dimensions[h]}]" if h in dimensions else h for h in headers]

    out = ["<h2>Mat foundations — ACI 318</h2>"]
    for report in check_mats(project, results, settings):
        mat = report.design
        level = f"z = {format_number(mat.elevation)} {length}"
        out.append(
            f"<h3>{html.escape(mat.name)} ({level}, h = {format_number(mat.thickness)})</h3>"
        )
        for title, headers, rows in (
            ("Soil under service loads", SOIL_HEADERS, soil_rows(report, units)),
            ("Strip reinforcement (13.3.4, 8.6.1.1)", STRIP_HEADERS, strip_rows(report, units)),
            ("One-way shear (13.2.7.2, 22.5)", SHEAR_HEADERS, shear_rows(report, units)),
            (
                "Two-way shear at the columns (22.6, 8.4.4.2)",
                PUNCHING_HEADERS,
                punching_rows(report, units),
            ),
        ):
            if rows:
                out += [f"<h4>{title}</h4>", table(titled(headers), rows)]
        out += [f"<p class='note'>{html.escape(note)}</p>" for note in report.notes]
    return "".join(out)


__all__ = ["SPANISH_MATS", "mats_section"]
