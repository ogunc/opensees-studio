"""The live load reduction table of the report and the calculation memory, and its Spanish. No Qt."""

from __future__ import annotations

import html
from collections.abc import Callable, Sequence
from typing import Any

from opensees_studio.core import Project
from opensees_studio.core.labels import label_maps
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.live_load_reduction import (
    MemberReduction,
    ReductionReport,
    live_load_reductions,
)

KIND_LABELS = {"beam": "Beam", "cantilever": "Cantilever", "column": "Column"}

TITLE = "Live load reduction"
INTRO = (
    "Tributary area AT of each beam span and column storey and the factor its design takes "
    "on the live load. Slabs, deflections, reactions and foundations keep the full live load."
)

SPANISH_LIVE_LOAD: dict[str, str] = {
    TITLE: "Reducción de carga viva",
    INTRO: (
        "Área tributaria AT de cada tramo de viga y columna de piso, y el factor que su diseño "
        "toma sobre la carga viva. Losas, deflexiones, reacciones y fundaciones conservan la "
        "carga viva completa."
    ),
    "Members": "Barras",
    "Live case": "Caso de carga viva",
    "Cantilever": "Voladizo",
    "Beam": "Viga",
    "Column": "Columna",
    "Floors": "Pisos",
    "Live load": "Carga viva",
    "Clause": "Artículo",
    "typed": "manual",
}


def member_names(ids: Sequence[int], names: dict[int, str]) -> str:
    """``B4`` or ``B4 … B7`` for the elements of a span."""
    shown = [names.get(i, str(i)) for i in ids]
    return shown[0] if len(shown) == 1 else f"{shown[0]} … {shown[-1]}"


def reduction_columns(project: Project) -> list[str]:
    units = labels_for(project.meta.units)
    return [
        "Members",
        "Live case",
        "Type",
        f"AT [{units.length}²]",
        "KLL",
        "Floors",
        f"Live load [{units.stress}]",
        "Factor",
        "Clause",
    ]


def reduction_row(row: MemberReduction, names: dict[int, str]) -> list[str]:
    return [
        member_names(row.element_ids, names),
        row.case_name,
        KIND_LABELS[row.kind],
        format_number(row.area),
        format_number(row.k),
        str(row.floors),
        format_number(row.pressure),
        format_number(row.factor),
        row.clause or "typed",
    ]


def project_reductions(project: Project) -> ReductionReport | None:
    """The reductions of the project's design settings, None without any."""
    chosen = project.design.live_load_reduction if project.design is not None else None
    if chosen is None or not chosen.cases:
        return None
    report = live_load_reductions(project, chosen)
    return report if report.members else None


def live_load_section(
    project: Project, table: Callable[[Sequence[str], Sequence[Sequence[Any]]], str]
) -> str:
    """The report's ``<h2>`` chapter; '' when the live load is not reduced."""
    report = project_reductions(project)
    if report is None:
        return ""
    names = label_maps(project)[1]
    out = [
        f"<h2>{TITLE}</h2>",
        f'<p class="note">{INTRO}</p>',
        f"<p>{html.escape(report.code)}</p>",
        table(reduction_columns(project), [reduction_row(m, names) for m in report.members]),
    ]
    out += [f'<p class="note">{html.escape(n)}</p>' for n in report.notes]
    return "".join(out)


__all__ = [
    "KIND_LABELS",
    "SPANISH_LIVE_LOAD",
    "live_load_section",
    "member_names",
    "project_reductions",
    "reduction_columns",
    "reduction_row",
]
