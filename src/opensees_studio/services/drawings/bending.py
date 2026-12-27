"""Sheets S-603…: the bar bending schedule, and the steel to buy on the last one.

The content is :mod:`services.bar_schedule`. Each row has the mark the other
sheets print, a sketch of the shape (not to scale) with its out-to-out
dimensions, the number of bars, the length to cut and the mass.
:data:`PER_SHEET` rows per sheet, so each fits on an A3; the last sheet adds the
bars up by size, with the commercial bars to order. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from opensees_studio.core.design.bar_shapes import SKETCHES, BarShape, tie_extension
from opensees_studio.core.drawings.general_notes import title_block
from opensees_studio.core.drawings.texts import TEXT as _TEXT
from opensees_studio.core.drawings.texts import current_drawing_language
from opensees_studio.core.number_format import format_number
from opensees_studio.services.bar_schedule import NOTES_ES, USES, BarRow, BarSchedule
from opensees_studio.services.drawings import template as t
from opensees_studio.services.drawings.concrete_common import mm_text, wrap
from opensees_studio.services.drawings.framing import DrawingError, free_area, table_sheet

PER_SHEET = 27
FIRST_SHEET = 603
ROW = 8.0
HEAD = 10.0
#: Widths of the columns of a sheet, mm; their titles are the text ``bending_columns``.
WIDTHS = (15.0, 12.0, 18.0, 14.0, 26.0, 13.0, 13.0, 13.0, 17.0, 17.0, 19.0, 18.0, 18.0, 60.0)
_SHAPE, _LOCATION = 4, len(WIDTHS) - 1
SKETCH_SCALE = 0.17
"""mm of paper per unit of the sketch's 100 x 40 box."""


def bending_sheet_ids(schedule: BarSchedule) -> list[str]:
    """The sheets of the schedule, the summary last."""
    if not schedule.rows:
        return []
    count = math.ceil(len(schedule.rows) / PER_SHEET) + 1
    return [f"S-{FIRST_SHEET + k}" for k in range(count)]


def bending_titles(schedule: BarSchedule) -> list[tuple[str, str]]:
    ids = bending_sheet_ids(schedule)
    pages = len(ids) - 1
    out = [
        (s, _TEXT["bending_page"].format(k=k, pages=pages)) for k, s in enumerate(ids[:-1], start=1)
    ]
    return out + [(s, _TEXT["bending_summary"]) for s in ids[-1:]]


def _own_words(text: str, spanish: Mapping[str, str]) -> str:
    """A text of the schedule (English there) in the language of the drawings."""
    return (spanish[text] if current_drawing_language() == "es" else text).upper()


def _cells(row: BarRow) -> list[str]:
    dims = [mm_text(v) for v in row.shape.dims] + ["-", "-", "-"]
    each = row.per_member
    return [
        row.member,
        str(row.members),
        row.mark,
        row.bar,
        "",
        *dims[:3],
        _TEXT["bending_varies"] if each is None else str(each),
        str(row.total),
        mm_text(row.cut_length),
        format_number(round(row.total_length / 1000.0, 1)),
        format_number(round(row.mass, 1)),
        _own_words(row.use, USES),
    ]


def _sketch(psp: Any, shape: BarShape, x: float, y: float) -> None:
    """The shape in the cell whose centre is (x, y), with its dimension letters."""
    drawn = SKETCHES[shape.kind]
    k = SKETCH_SCALE

    def at(px: float, py: float) -> tuple[float, float]:
        return (x + (px - 50.0) * k, y + (py - 20.0) * k)

    for line in drawn.lines:
        psp.add_lwpolyline([at(*p) for p in line], dxfattribs={"layer": "S-BEAM-RBAR"})
    for letter, px, py in drawn.labels:
        t.texto(psp, letter, at(px, py), h=1.5, capa="S-ANNO-SCHD", alin=t.TA.MIDDLE_CENTER)


def _hook_note(schedule: BarSchedule) -> str:
    sizes = {r.bar: r.diameter for r in schedule.rows if r.shape.extension(r.diameter) is not None}
    if not sizes:
        return ""
    listed = ", ".join(
        f"{name}: {mm_text(tie_extension(d))} mm"
        for name, d in sorted(sizes.items(), key=lambda item: item[1])
    )
    return str(_TEXT["bending_hook"]).format(listed=listed)


def notes_text(schedule: BarSchedule) -> list[str]:
    hook = _hook_note(schedule)
    return [_own_words(n, NOTES_ES) for n in schedule.notes] + ([hook] if hook else [])


def bending_sheet(project: Any, schedule: BarSchedule, sheet: str, size: str) -> Any:
    """Sheet ``sheet`` of :func:`bending_sheet_ids` on ``size``."""
    ids = bending_sheet_ids(schedule)
    index = ids.index(sheet)
    title = dict(bending_titles(schedule))[sheet]
    if index == len(ids) - 1:
        return _summary_sheet(project, schedule, sheet, size, title)
    rows = schedule.rows[index * PER_SHEET : (index + 1) * PER_SHEET]
    x0, y0, x1, y1 = free_area(size)
    width = sum(WIDTHS)
    left, top = x0 + 8.0, y1 - 18.0
    if left + width > x1 - 4.0 or top - HEAD - ROW * PER_SHEET < y0 + 4.0:
        raise DrawingError(f"{sheet}: the bending schedule does not fit on {size}.")
    doc = t.nuevo_plano()
    psp, _area = t.lamina(
        doc, sheet, size, title_block(project, sheet, title, _TEXT["bending_no_scale"])
    )
    heading = _TEXT["bending_heading"].format(title=title.upper())
    t.texto(psp, heading, (left, y1 - 11.0), h=5, capa="S-ANNO-TITL", mayus=False)
    attribs = {"layer": "S-ANNO-SCHD"}

    def text(value: str, x: float, y: float, w: float, column: int) -> None:
        align = t.TA.MIDDLE_LEFT if column == _LOCATION else t.TA.MIDDLE_CENTER
        px = x + 2.0 if column == _LOCATION else x + w / 2.0
        t.texto(psp, value, (px, y), h=2.0, capa="S-ANNO-SCHD", alin=align, mayus=False)

    bottom = top - HEAD - ROW * len(rows)
    x = left
    for column, (name, w) in enumerate(zip(_TEXT["bending_columns"], WIDTHS, strict=True)):
        psp.add_line((x, top), (x, bottom), dxfattribs=attribs)
        text(name, x, top - HEAD / 2.0, w, column)
        x += w
    psp.add_line((x, top), (x, bottom), dxfattribs=attribs)
    psp.add_line((left, top), (left + width, top), dxfattribs=attribs)
    for k, row in enumerate(rows):
        y = top - HEAD - k * ROW
        psp.add_line((left, y), (left + width, y), dxfattribs=attribs)
        x = left
        for column, (w, value) in enumerate(zip(WIDTHS, _cells(row), strict=True)):
            if column == _SHAPE:
                _sketch(psp, row.shape, x + w / 2.0, y - ROW / 2.0)
            else:
                text(value, x, y - ROW / 2.0, w, column)
            x += w
    psp.add_line((left, bottom), (left + width, bottom), dxfattribs=attribs)
    return doc


def _summary_sheet(project: Any, schedule: BarSchedule, sheet: str, size: str, title: str) -> Any:
    stock = format_number(round(schedule.stock / 1000.0, 2))
    cells = [
        [
            *_TEXT["bending_summary_columns"][:4],
            _TEXT["bending_stock"].format(stock=stock),
            *_TEXT["bending_summary_columns"][4:],
        ]
    ]
    for total in schedule.sizes():
        order = total.order
        cells.append(
            [
                total.bar,
                str(total.count),
                format_number(round(total.length / 1000.0, 1)),
                format_number(round(total.mass, 1)),
                str(order.pieces) if order.pieces else "-",
                format_number(round(100.0 * order.waste(schedule.stock), 1))
                if order.pieces
                else "-",
            ]
        )
    pieces = sum(r.total for r in schedule.rows)
    length = format_number(round(sum(r.total_length for r in schedule.rows) / 1000.0, 1))
    cells.append(["TOTAL", str(pieces), length, format_number(round(schedule.mass, 1)), "", ""])
    x0, _y0, x1, _y1 = free_area(size)
    notes = [
        part
        for line in [
            *notes_text(schedule),
            _TEXT["bending_stock_note"],
        ]
        for part in wrap(line, x1 - x0 - 25.0)
    ]
    return table_sheet(project, sheet, size, title, cells, notes, 1)


__all__ = [
    "PER_SHEET",
    "bending_sheet",
    "bending_sheet_ids",
    "bending_titles",
]
