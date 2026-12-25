"""The bar bending schedule as tables: its window, the report chapter and the workbook sheets.

Built from :mod:`services.bar_schedule`; the drawings have their own layout
(:mod:`services.drawings.bending`). Dimensions and cut lengths are in
millimetres, totals in metres and kilograms, whatever the project's units.

No Qt.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from opensees_studio.core.design.bar_shapes import NAMES
from opensees_studio.core.number_format import format_number
from opensees_studio.services.bar_schedule import (
    NOTES_ES,
    USES,
    BarSchedule,
    bar_schedule,
    has_bar_schedule,
)
from opensees_studio.services.result_tables import Cell, ResultTable

BENDING_TITLE = "Bar bending schedule"
STEEL_TITLE = "Reinforcing steel by bar size"
SHAPE_COLUMN = 4
"""Column of :data:`BENDING_COLUMNS` the window draws the shape's sketch in."""
BENDING_COLUMNS = (
    "Member",
    "Members",
    "Mark",
    "Bar",
    "Shape",
    "A [mm]",
    "B [mm]",
    "C [mm]",
    "Per member",
    "Total",
    "Cut length [mm]",
    "Total length [m]",
    "Mass [kg]",
    "Bar position",
)
STEEL_COLUMNS = (
    "Bar",
    "Pieces",
    "Total length [m]",
    "Mass [kg]",
    "Commercial bars",
    "Left over [%]",
)
VARIES = "varies"
STOCK_NOTE = "Commercial bars of {length} m, cut the longest pieces first."

#: The chapter in the report's Spanish (``report_i18n`` reads it); the window uses the catalog.
SPANISH_BARS: dict[str, str] = {
    BENDING_TITLE: "Planilla de doblado de barras",
    STEEL_TITLE: "Acero de refuerzo por diámetro",
    "Bending schedule": "Planilla de doblado",
    "Member": "Elemento",
    "Members": "N.º de elementos",
    "Mark": "Marca",
    "Bar": "Barra",
    "Shape": "Forma",
    "Per member": "Por elemento",
    "Total": "Total",
    "Cut length": "Largo de corte",
    "Total length": "Largo total",
    "Mass": "Masa",
    "Bar position": "Ubicación",
    "Pieces": "Piezas",
    "Commercial bars": "Varillas comerciales",
    "Left over": "Sobrante",
    VARIES: "varía",
    "Straight": "Recta",
    "90° hook at one end": "Gancho de 90° en un extremo",
    "90° hooks at both ends": "Ganchos de 90° en ambos extremos",
    "Closed stirrup, 135° hooks": "Estribo cerrado, ganchos de 135°",
    "Crosstie, 135° and 90° hooks": "Grapa, ganchos de 135° y 90°",
    "Circular tie, 135° hooks": "Aro circular, ganchos de 135°",
    "Spiral": "Espiral",
    **USES,
    **NOTES_ES,
}


def _same(text: str) -> str:
    return text


def bending_table(schedule: BarSchedule, tr: Callable[[str], str] = _same) -> ResultTable:
    """One row per mark. ``tr`` translates the words (the window passes the interface's)."""
    table = ResultTable(tr(BENDING_TITLE), [tr(c) for c in BENDING_COLUMNS])
    table.notes = [tr(n) for n in schedule.notes]
    for row in schedule.rows:
        dims: list[Cell] = [round(v, 1) for v in row.shape.dims]
        each = row.per_member
        table.rows.append(
            [
                row.member,
                row.members,
                row.mark,
                row.bar,
                tr(NAMES[row.shape.kind]),
                *[*dims, "", "", ""][:3],
                tr(VARIES) if each is None else each,
                row.total,
                row.cut_length,
                row.total_length / 1000.0,
                row.mass,
                tr(row.use),
            ]
        )
    return table


def steel_table(schedule: BarSchedule, tr: Callable[[str], str] = _same) -> ResultTable:
    """The bars added up by size, with the commercial bars to order, and the total."""
    table = ResultTable(tr(STEEL_TITLE), [tr(c) for c in STEEL_COLUMNS])
    table.notes = [tr(STOCK_NOTE).format(length=format_number(schedule.stock / 1000.0))]
    for size in schedule.sizes():
        order = size.order
        table.rows.append(
            [
                size.bar,
                size.count,
                size.length / 1000.0,
                size.mass,
                order.pieces if order.pieces else "",
                100.0 * order.waste(schedule.stock) if order.pieces else "",
            ]
        )
    if table.rows:
        length = sum(r.total_length for r in schedule.rows) / 1000.0
        pieces = sum(r.total for r in schedule.rows)
        table.rows.append([tr("Total"), pieces, length, schedule.mass, "", ""])
    return table


def bar_tables(project: Any) -> list[tuple[str, ResultTable]]:
    """``(sheet name, table)`` of the results workbook; empty without designed bars."""
    schedule = bar_schedule(project) if has_bar_schedule(project) else BarSchedule()
    if not schedule.rows:
        return []
    return [
        ("Bar bending schedule", bending_table(schedule)),
        ("Reinforcing steel", steel_table(schedule)),
    ]


def reinforcement_totals(project: Any) -> list[tuple[str, str, int, float, float, float]]:
    """``(kind of member, bar, pieces, length m, volume m³, mass kg)`` for the quantities.

    Only beams and columns: their own fibre section's bars are what these replace.
    """
    design = getattr(project, "design", None)
    concrete = getattr(design, "concrete", None) if design is not None else None
    if concrete is None or not concrete.members or project.ndm != 3:
        return []
    kinds = {"V": "Beams", "C": "Columns"}
    totals: dict[tuple[str, str], list[float]] = {}
    for row in bar_schedule(project).rows:
        kind = kinds.get(row.member.split("-")[0])
        if kind is None:
            continue
        entry = totals.setdefault((kind, row.bar), [0.0, 0.0, 0.0])
        entry[0] += row.total
        entry[1] += row.total_length / 1000.0
        entry[2] += row.mass
    return [
        (kind, bar, int(n), length, mass / 7850.0, mass)
        for (kind, bar), (n, length, mass) in totals.items()
    ]


__all__ = [
    "BENDING_COLUMNS",
    "SHAPE_COLUMN",
    "SPANISH_BARS",
    "bar_tables",
    "bending_table",
    "reinforcement_totals",
    "steel_table",
]
