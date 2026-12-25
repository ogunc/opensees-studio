"""What the concrete beam and column sheets share: bars in section, the notes and ld table.

No Qt. The content is :mod:`services.drawings.rc_members`.
"""

from __future__ import annotations

import math
from typing import Any

from ezdxf.fonts import fonts

from opensees_studio.core.number_format import format_number
from opensees_studio.services.drawings import template as t
from opensees_studio.services.drawings.rc_members import ConcreteDrawing

NOTES_WIDTH = 105.0
"""Paper width of the notes column, mm."""
LINE = 4.5
KG_CM2 = 0.0980665
"""One kg/cm² in MPa."""


def wrap(text: str, width: float, height: float = 2.5) -> list[str]:
    """``text`` in upper case, split on words into lines no wider than ``width`` mm."""
    font = fonts.make_font(t.FONT, height)
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and font.text_width(trial.upper()) > width:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines or [""]


def dot(msp: Any, centre: tuple[float, float], diameter: float, layer: str) -> None:
    """A bar in section: a filled circle of ``diameter`` (model units)."""
    x, y = centre
    r = diameter / 4.0
    polyline = msp.add_lwpolyline(
        [(x - r, y, 0.0, 0.0, 1.0), (x + r, y, 0.0, 0.0, 1.0)],
        format="xyseb",
        close=True,
        dxfattribs={"layer": layer},
    )
    polyline.dxf.const_width = diameter / 2.0


def rect(msp: Any, x0: float, y0: float, x1: float, y1: float, layer: str) -> None:
    msp.add_lwpolyline(
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": layer}
    )


def mm_text(value: float) -> str:
    return format_number(round(value))


def material_lines(drawing: ConcreteDrawing) -> list[str]:
    fc, fy = drawing.fc_mpa, drawing.fy_mpa
    lines = [
        f"CONCRETO: f'c = {format_number(round(fc, 1))} MPa "
        f"({format_number(round(fc / KG_CM2))} kg/cm²).",
        f"ACERO DE REFUERZO: fy = {format_number(round(fy))} MPa "
        f"({format_number(round(fy / KG_CM2))} kg/cm²).",
        "DIMENSIONES EN mm.",
    ]
    if drawing.special:
        lines.append(
            f"PÓRTICO ESPECIAL RESISTENTE A MOMENTO ({drawing.code} CAP. 18): ARO CERRADO CON "
            "GANCHOS SÍSMICOS DE 135° Y GRAPAS CON GANCHO DE 135° Y 90° ALTERNADOS (25.3.4)."
        )
    return lines


def development_rows(drawing: ConcreteDrawing) -> list[list[str]]:
    rows = [["BARRA", "ld INF.", "ld SUP.", "ldh 90°", "TRASL. INF.", "TRASL. SUP."]]
    for dev in drawing.developments.values():
        rows.append(
            [
                dev.bar,
                mm_text(dev.ld_bottom),
                mm_text(dev.ld_top),
                mm_text(dev.ldh),
                mm_text(dev.lap_bottom),
                mm_text(dev.lap_top),
            ]
        )
    return rows


def table(psp: Any, rows: list[list[str]], left: float, top: float, width: float) -> float:
    """A small table of equal columns at (left, top); returns the y under it."""
    step = width / len(rows[0])
    attribs = {"layer": "S-ANNO-SCHD"}
    row_h = 5.5
    for k, cells in enumerate(rows):
        y = top - k * row_h
        msp_line(psp, (left, y), (left + width, y), attribs)
        for j, text in enumerate(cells):
            t.texto(
                psp,
                text,
                (left + (j + 0.5) * step, y - row_h / 2.0),
                h=2.0,
                capa="S-ANNO-SCHD",
                alin=t.TA.MIDDLE_CENTER,
                mayus=False,
            )
    bottom = top - len(rows) * row_h
    msp_line(psp, (left, bottom), (left + width, bottom), attribs)
    for j in range(len(rows[0]) + 1):
        msp_line(psp, (left + j * step, top), (left + j * step, bottom), attribs)
    return bottom


def msp_line(space: Any, a: tuple[float, float], b: tuple[float, float], attribs: Any) -> None:
    space.add_line(a, b, dxfattribs=attribs)


def notes_column(
    psp: Any, drawing: ConcreteDrawing, extra: list[str], x: float, top: float, bottom: float
) -> None:
    """Materials, the ld table and ``extra`` notes in a column of :data:`NOTES_WIDTH`."""
    t.texto(psp, "NOTAS", (x, top), h=3.5, capa="S-ANNO-TITL")
    y = top - 7.0
    for line in material_lines(drawing):
        for part in wrap(line, NOTES_WIDTH):
            t.texto(psp, part, (x, y), capa="S-ANNO-NOTE", mayus=False)
            y -= LINE
    y -= 2.0
    t.texto(psp, "LONGITUDES DE DESARROLLO Y TRASLAPE (mm)", (x, y), capa="S-ANNO-NOTE")
    y = table(psp, development_rows(drawing), x, y - 2.5, NOTES_WIDTH) - 5.0
    general = [
        f"ld: {drawing.code} 25.4.2.3 SIMPLIFICADA (SEPARACIÓN LIBRE ≥ db, RECUBRIMIENTO ≥ db, "
        "ESTRIBOS ≥ MÍNIMO); SUPERIORES ψt = 1.3. TRASLAPES CLASE B = 1.3 ld (25.5.2).",
        "ldh: GANCHO ESTÁNDAR DE 90° CON EXTENSIÓN 12 db, "
        + (
            "18.8.5.1."
            if drawing.special
            else "25.4.3.1 (ψcc = ψr = 1.0)."
            if drawing.code == "ACI 318-25"
            else "25.4.3.1 (ψr = 1.6)."
        ),
        *extra,
    ]
    for line in general:
        for part in wrap(line, NOTES_WIDTH):
            if y < bottom:
                return
            t.texto(psp, part, (x, y), capa="S-ANNO-NOTE", mayus=False)
            y -= LINE
        y -= 1.5


def bar_area(diameter: float) -> float:
    return math.pi * diameter**2 / 4.0


__all__ = [
    "NOTES_WIDTH",
    "bar_area",
    "dot",
    "material_lines",
    "mm_text",
    "notes_column",
    "rect",
    "wrap",
]
