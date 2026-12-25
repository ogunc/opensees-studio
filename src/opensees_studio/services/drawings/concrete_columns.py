"""Sheets S-4xx: the column schedule, each column type as its section with bars and ties.

A column type (:class:`~services.drawings.rc_members.ColumnType`) is drawn as its
section at the largest of :data:`SCALES` that fits its cell: the outline, the
hoop, the crossties (the legs beyond the hoop's two in each direction, on
interior bars) and the bars; under it its mark, the section, the bars, the ties
(with the confined end zones of a special frame), where it stands and the
splice rule. :data:`PER_SHEET` types per sheet, then the notes. No Qt.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from opensees_studio.core.design.rc_design import Bar, column_bars
from opensees_studio.core.design.rc_round import round_bars
from opensees_studio.core.design.rc_shapes import CircGeometry, RectGeometry
from opensees_studio.core.drawings.general_notes import title_block
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.bar_schedule import bar_schedule
from opensees_studio.services.drawings import template as t
from opensees_studio.services.drawings.concrete_common import (
    NOTES_WIDTH,
    bar_area,
    dot,
    mm_text,
    notes_column,
    rect,
    wrap,
)
from opensees_studio.services.drawings.framing import DrawingError, free_area
from opensees_studio.services.drawings.rc_members import ColumnType, ConcreteDrawing

PER_SHEET = 8
COLUMNS = 4
SCALES = (10, 20, 50)
LAYER_BAR = "S-COLS-RBAR"
TEXT_BAND = 55.0
"""Paper height under each section for its description, mm."""
FIRST_SHEET = 401


def column_sheet_ids(drawing: ConcreteDrawing) -> list[str]:
    count = math.ceil(len(drawing.columns) / PER_SHEET)
    return [f"S-{FIRST_SHEET + k}" for k in range(count)]


def _section(msp: Any, ctype: ColumnType, drawing: ConcreteDrawing, ox: float, oy: float) -> None:
    """The section centred at (ox, oy): z across (b), y up (h)."""
    b, h, cover = ctype.b, ctype.h, ctype.cover
    detail = ctype.detail
    dev = drawing.developments
    d = dev[detail.bar].diameter
    tie = _tie_diameter(detail.tie, drawing)
    if detail.n_round is not None:
        circle = CircGeometry(b, 0.0, 0.0, cover)
        for radius, layer in ((b / 2, "S-COLS"), (b / 2 - cover + tie / 2, LAYER_BAR)):
            msp.add_circle((ox, oy), radius, dxfattribs={"layer": layer})
        for y, z, _area in round_bars(circle, Bar(detail.bar, d, bar_area(d)), detail.n_round):
            dot(msp, (ox + z, oy + y), d, LAYER_BAR)
        return
    rect(msp, ox - b / 2, oy - h / 2, ox + b / 2, oy + h / 2, "S-COLS")
    inset = cover - tie / 2.0
    rect(
        msp,
        ox - b / 2 + inset,
        oy - h / 2 + inset,
        ox + b / 2 - inset,
        oy + h / 2 - inset,
        LAYER_BAR,
    )
    geometry = RectGeometry(h=h, b=b, yc=0.0, zc=0.0, cover=cover)
    bars = column_bars(geometry, Bar(detail.bar, d, bar_area(d)), detail.n_top, detail.n_side)
    for y, z, _area in bars:
        dot(msp, (ox + z, oy + y), d, LAYER_BAR)
    # A leg crossing the section at each supported bar: vertical ties at the bars of
    # the ±y faces, horizontal ties at the bars of the ±z faces (the hoop's are the ends).
    along_z, along_y = ctype.legs(drawing)
    zs = sorted(set(np.round(bars[:, 1], 6)))
    ys = sorted(set(np.round(bars[:, 0], 6)))
    for k in along_z:
        if 0 < k < len(zs) - 1:
            z = float(zs[k])
            msp.add_line(
                (ox + z, oy - h / 2 + inset),
                (ox + z, oy + h / 2 - inset),
                dxfattribs={"layer": LAYER_BAR},
            )
    for k in along_y:
        if 0 < k < len(ys) - 1:
            y = float(ys[k])
            msp.add_line(
                (ox - b / 2 + inset, oy + y),
                (ox + b / 2 - inset, oy + y),
                dxfattribs={"layer": LAYER_BAR},
            )


def _tie_diameter(name: str, drawing: ConcreteDrawing) -> float:
    if name in drawing.developments:
        return drawing.developments[name].diameter
    from opensees_studio.services.rc_detail_sections import bar

    units = drawing.units
    return bar(name, units).diameter / length_scale(UnitSystem.SI_MM_N, units)


def describe(ctype: ColumnType, drawing: ConcreteDrawing) -> list[str]:
    """The lines under a column type's section."""
    detail = ctype.detail
    mm = length_scale(UnitSystem.SI_MM_N, drawing.units)
    along_z, along_y = ctype.legs(drawing)
    lines = [
        f"{ctype.section}: {mm_text(ctype.b)} x {mm_text(ctype.h)}",
        f"{detail.bar_count} {detail.bar}",
        f"AROS {detail.tie} ({len(along_z)} x {len(along_y)} RAMAS)",
    ]
    if detail.n_round is not None:
        lines[0] = f"{ctype.section}: D = {mm_text(ctype.b)}"
        kind = "ESPIRAL" if detail.spiral else "AROS CIRCULARES"
        lines[2] = f"{kind} {detail.tie}"
    if detail.spacing_end is not None and detail.end_length is not None:
        lo = detail.end_length / mm
        lines.append(
            f"EXTREMOS lo = {mm_text(lo)}: 1@50, @{mm_text(detail.spacing_end / mm)}; "
            f"RESTO @{mm_text(detail.spacing / mm)}"
        )
    else:
        lines.append(f"@{mm_text(detail.spacing / mm)} EN TODA LA ALTURA")
    lines.append(f"EJES: {', '.join(ctype.places)}")
    lines.append(f"NIVELES: {', '.join(ctype.levels)}")
    lines.append(f"ALTURA LIBRE: {mm_text(ctype.clear_height)}")
    return lines


def column_notes(drawing: ConcreteDrawing) -> list[str]:
    lines = [
        "SECCIONES VISTAS DESDE ARRIBA: b A LO ANCHO (EJE LOCAL z), h A LO ALTO (EJE LOCAL y).",
        "AROS CON GANCHOS DE 135° Y GRAPAS CON GANCHO DE 135° Y 90° ALTERNADOS; CADA BARRA DE ESQUINA Y ALTERNADA SOPORTADA "
        "LATERALMENTE (25.7.2.3).",
    ]
    if drawing.special:
        lines += [
            "TRASLAPES SOLO EN LA MITAD CENTRAL DE LA ALTURA LIBRE, CLASE B, CON AROS A LA "
            "SEPARACIÓN DE lo (18.7.4.3).",
            "AROS DE lo CONTINÚAN DENTRO DEL NUDO (18.8.3.1).",
        ]
    else:
        lines.append("TRASLAPES CLASE B SOBRE EL NIVEL DE PISO (10.7.5).")
    return lines


def column_sheet(project: Any, drawing: ConcreteDrawing, sheet: str, size: str) -> Any:
    """Sheet ``sheet`` of :func:`column_sheet_ids` on ``size``."""
    index = column_sheet_ids(drawing).index(sheet)
    types = drawing.columns[index * PER_SHEET : (index + 1) * PER_SHEET]
    x0, y0, x1, y1 = free_area(size)
    room_w = x1 - x0 - NOTES_WIDTH - 14.0
    cell_w = room_w / COLUMNS
    rows = math.ceil(PER_SHEET / COLUMNS)
    cell_h = (y1 - y0 - 12.0) / rows
    schedule = bar_schedule(project, drawing=drawing)
    largest = max(max(c.b, c.h) for c in types)
    for esc in SCALES:
        if largest / esc + 10.0 <= min(cell_w - 8.0, cell_h - TEXT_BAND - 14.0):
            break
    else:
        raise DrawingError(f"{sheet}: the columns do not fit on {size}: choose a larger size.")
    doc = t.nuevo_plano()
    msp = doc.modelspace()
    title = "Cuadro de columnas " + ", ".join(c.mark for c in types)
    psp, _area = t.lamina(doc, sheet, size, title_block(project, sheet, title, f"1:{esc}"))
    t.texto(psp, "CUADRO DE COLUMNAS", (x0 + 6.0, y1 - 8.0), h=5, capa="S-ANNO-TITL")
    for k, ctype in enumerate(types):
        row, col = divmod(k, COLUMNS)
        cx = x0 + 6.0 + (col + 0.5) * cell_w
        top = y1 - 12.0 - row * cell_h
        centre = (cx, top - 8.0 - (cell_h - TEXT_BAND - 8.0) / 2.0)
        start = len(msp)
        origin = (k * 1.0e5, 0.0)
        _section(msp, ctype, drawing, *origin)
        entities = list(msp)[start:]
        _w, hgt = t.vista(psp, centre, entities, esc)
        t.texto(
            psp,
            ctype.mark,
            (cx, centre[1] + hgt / 2.0 + 3.0),
            h=3.5,
            capa="S-ANNO-TITL",
            alin=t.TA.MIDDLE_CENTER,
        )
        y = centre[1] - hgt / 2.0 - 5.0
        marks = ", ".join(r.mark for r in schedule.rows if r.member == ctype.mark)
        for line in [*describe(ctype, drawing), f"PLANILLA DE DOBLADO: {marks}"]:
            for part in wrap(line, cell_w - 6.0, 2.5):
                t.texto(
                    psp, part, (cx - cell_w / 2.0 + 3.0, y), h=2.5, capa="S-ANNO-NOTE", mayus=False
                )
                y -= 4.2
    notes_column(psp, drawing, column_notes(drawing), x1 - NOTES_WIDTH - 4.0, y1 - 8.0, y0 + 4.0)
    return doc


__all__ = ["column_notes", "column_sheet", "column_sheet_ids", "describe"]
