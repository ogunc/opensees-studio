"""Sheets S-3xx: the concrete beams, each type as an elevation with its bars and two sections.

A beam type (:class:`~services.drawings.rc_members.BeamRun`) is drawn along its
grid line from the first joint: the column stubs and grid bubbles, the beam's
outline between the column faces, and per span

* the **continuous bars** of each face (the fewest bars of its three zones),
  through the interior joints and hooked into the exterior columns (90°, ldh);
* the **added bars** of a zone that needs more: over a support from the joint to
  L/4 + max(d, 12 db) (9.7.3.3), and in the middle from L/4 - that to 3L/4 +
  that, with their count, size and length;
* the **stirrups** at their spacing, the first at 50 mm from the column face,
  closer over the end zones (2 h from the face), with the count of each zone;
* the cut marks A (end zone of the first span) and B (its middle), whose
  sections are drawn to the right at twice the scale.

:data:`PER_SHEET` types per sheet, at the largest of :data:`SCALES` that fits.
No Qt.
"""

from __future__ import annotations

import math
from typing import Any

from ezdxf import bbox

from opensees_studio.core.design.rc_design import Bar, beam_bars
from opensees_studio.core.design.rc_shapes import RectGeometry
from opensees_studio.core.drawings.general_notes import title_block
from opensees_studio.services.drawings import template as t
from opensees_studio.services.drawings.concrete_common import (
    NOTES_WIDTH,
    bar_area,
    dot,
    mm_text,
    notes_column,
    rect,
)
from opensees_studio.services.drawings.framing import DrawingError, free_area
from opensees_studio.services.drawings.rc_members import (
    BeamRun,
    ConcreteDrawing,
    Span,
    round_up,
)

PER_SHEET = 4
SCALES = (50, 100, 200)
SECTION_FACTOR = 2.0
"""Sections are drawn at this many times the elevation's scale."""
STUB = 500.0
"""Column drawn above and below the beam, mm."""
FIRST_STIRRUP = 50.0
LAYER_BAR = "S-BEAM-RBAR"
LAYER_STIRRUP = "S-DETL-PATT"
"""Stirrups in elevation: the thin pen, so the bars stay readable."""
TITLE_BAND = 22.0
FIRST_SHEET = 301


def beam_sheet_ids(drawing: ConcreteDrawing) -> list[str]:
    count = math.ceil(len(drawing.beams) / PER_SHEET)
    return [f"S-{FIRST_SHEET + k}" for k in range(count)]


def _extension(span: Span, h: float, cover: float, diameter: float) -> float:
    d = h - cover - diameter / 2.0
    return max(d, 12.0 * diameter)


class _Elevation:
    """Draws one beam type in model space with its origin at (ox, oy)."""

    def __init__(
        self, msp: Any, doc: Any, run: BeamRun, drawing: ConcreteDrawing, esc: float
    ) -> None:
        self.msp, self.doc, self.run, self.drawing, self.esc = msp, doc, run, drawing, esc
        self.dev = drawing.developments

    def text(self, s: str, at: tuple[float, float], align: Any = t.TA.MIDDLE_CENTER) -> None:
        t.texto(self.msp, s, at, h=2.0, esc=self.esc, capa="S-ANNO-NOTE", alin=align, mayus=False)

    def line(self, a: tuple[float, float], b: tuple[float, float], layer: str = LAYER_BAR) -> None:
        self.msp.add_line(a, b, dxfattribs={"layer": layer})

    def diameter(self, name: str) -> float:
        return self.dev[name].diameter

    def draw(self) -> None:
        run, esc = self.run, self.esc
        h = run.h
        joints = [s.start for s in run.spans] + [run.spans[-1].start + run.spans[-1].length]
        widths = [run.spans[0].left_column] + [s.right_column for s in run.spans]
        for k, (x, c) in enumerate(zip(joints, widths, strict=True)):
            if c > 0.0:
                for side in (-1.0, 1.0):
                    self.line((x + side * c / 2, -STUB), (x + side * c / 2, h + STUB), "S-COLS")
            name = run.axes[k] if k < len(run.axes) else ""
            if name:
                t.eje(self.msp, (x, -STUB - 18.0 * esc), (x, h + STUB + 4.0 * esc), name, esc)
        for k in range(len(joints) - 1):
            t.cota(self.msp, self.doc, (joints[k], -STUB), (joints[k + 1], -STUB), -10.0, esc)
        for index, span in enumerate(run.spans):
            self.span(index, span, joints, widths)
        self.cut_marks(run.spans[0], widths[0])

    def span(self, index: int, span: Span, joints: list[float], widths: list[float]) -> None:
        run, esc = self.run, self.esc
        h, cover = run.h, run.cover
        x_l, x_r = joints[index], joints[index + 1]
        f_l, f_r = x_l + widths[index] / 2.0, x_r - widths[index + 1] / 2.0
        first, last = index == 0, index == len(run.spans) - 1
        for y in (0.0, h):
            self.line((f_l, y), (f_r, y), "S-BEAM")
        for groups, sign in ((span.top, 1.0), (span.bottom, -1.0)):
            name = next((b for n, b in groups if n), groups[1][1])
            db = self.diameter(name)
            y = h - cover - db / 2.0 if sign > 0 else cover + db / 2.0
            continuous = min(n for n, _b in groups)
            start = x_l - widths[index] / 2.0 + cover if first else x_l
            end = x_r + widths[index + 1] / 2.0 - cover if last else x_r
            self.line((start, y), (end, y))
            hook = self.dev[name].hook
            for at, exterior in ((start, first), (end, last)):
                if exterior:
                    self.line((at, y), (at, y - sign * hook))
            label = f"{continuous} {name}" + (" CONT." if len(self.run.spans) > 1 else "")
            text_y = h + 4.0 * esc if sign > 0 else -4.0 * esc
            self.text(label, ((f_l + f_r) / 2.0, text_y))
            ext = _extension(span, h, cover, db)
            inner = y - sign * (db + max(25.0, db))
            for zone, (n, bar_name) in enumerate(groups):
                extra = n - continuous
                if extra <= 0:
                    continue
                if zone == 1:
                    a, b = x_l + 0.25 * span.length - ext, x_l + 0.75 * span.length + ext
                    a, b = max(a, f_l), min(b, f_r)
                    where = (f_l + f_r) / 2.0
                elif zone == 0:
                    a = x_l - widths[index] / 2.0 + cover if first else x_l
                    b = x_l + 0.25 * span.length + ext
                    where = (f_l + b) / 2.0
                else:
                    a = x_r - 0.25 * span.length - ext
                    b = x_r + widths[index + 1] / 2.0 - cover if last else x_r
                    where = (a + f_r) / 2.0
                self.line((a, inner), (b, inner))
                if (zone == 0 and first) or (zone == 2 and last):
                    at = a if zone == 0 else b
                    self.line((at, inner), (at, inner - sign * self.dev[bar_name].hook))
                length = round_up(b - a)
                label = f"+{extra} {bar_name} L={mm_text(length)}"
                offset = 8.0 * esc if sign > 0 else -8.0 * esc
                self.text(label, (where, (h if sign > 0 else 0.0) + offset))
        if span.side is not None:
            n, name = span.side
            for k in range(1, n + 1):
                y = cover + k * (h - 2.0 * cover) / (n + 1)
                self.line((x_l, y), (x_r, y))
            if span.side != self.run.spans[0].side:  # the sections show the first span's
                self.text(f"2 x {n} {name} LATERALES", ((f_l + f_r) / 2.0, -16.0 * esc))
        self.stirrups(span, f_l, f_r)

    def stirrups(self, span: Span, f_l: float, f_r: float) -> None:
        run, esc = self.run, self.esc
        h, cover = run.h, run.cover
        ds = self.diameter(span.stirrup) if span.stirrup in self.dev else 10.0
        y0, y1 = cover - ds / 2.0, h - cover + ds / 2.0
        clear = f_r - f_l
        zone = min(span.end_length, clear / 2.0)
        positions: list[float] = []
        count_end = 0
        x = FIRST_STIRRUP
        while x <= zone + 1e-6:
            positions.append(x)
            count_end += 1
            x += span.spacing_end
        middle_start = positions[-1] if positions else 0.0
        count_mid = 0
        x = middle_start + span.spacing_middle
        while x < clear - middle_start - 1e-6:
            positions.append(x)
            count_mid += 1
            x += span.spacing_middle
        mirrored = [clear - p for p in positions[:count_end]]
        for p in positions + mirrored:
            self.line((f_l + p, y0), (f_l + p, y1), LAYER_STIRRUP)
        legs = f"{span.legs} RAMAS" if span.legs != 2 else ""
        text = (
            f"E {span.stirrup}{' ' + legs if legs else ''}: 1@{mm_text(FIRST_STIRRUP)}, "
            f"{max(count_end - 1, 0)}@{mm_text(span.spacing_end)} C/EXTREMO, "
            f"RESTO @{mm_text(span.spacing_middle)} (EXTREMO {mm_text(span.end_length)})"
        )
        self.text(text, ((f_l + f_r) / 2.0, -12.0 * esc))

    def cut_marks(self, span: Span, left_column: float) -> None:
        esc, h = self.esc, self.run.h
        f_l = left_column / 2.0
        for letter, x in (("A", f_l + 0.1 * span.length), ("B", 0.4 * span.length)):
            for y0, y1 in ((h + 11.0 * esc, h + 15.0 * esc), (-15.0 * esc, -19.0 * esc)):
                self.msp.add_line(
                    (x, y0), (x, y1), dxfattribs={"layer": "S-ANNO-SYMB", "lineweight": 50}
                )
                t.texto(
                    self.msp,
                    letter,
                    (x + 2.0 * esc, (y0 + y1) / 2.0),
                    h=2.5,
                    esc=esc,
                    capa="S-ANNO-SYMB",
                    alin=t.TA.MIDDLE_LEFT,
                )


def _outline(msp: Any, run: BeamRun, ox: float, k: float) -> None:
    """The concrete of the section, with the flange of a T or an L."""
    b, h, hf = run.b * k, run.h * k, run.hf * k
    if hf <= 0.0:
        rect(msp, ox, 0.0, ox + b, h, "S-BEAM")
        return
    left, right = ox - run.overhangs[0] * k, ox + b + run.overhangs[1] * k
    points = [(ox, 0.0), (ox + b, 0.0), (ox + b, h - hf), (right, h - hf)]
    points += [(right, h), (left, h), (left, h - hf), (ox, h - hf)]
    if not run.flange_on_top:
        points = [(x, h - y) for x, y in points]
    msp.add_lwpolyline(points, close=True, dxfattribs={"layer": "S-BEAM"})


def _section(
    msp: Any,
    run: BeamRun,
    drawing: ConcreteDrawing,
    zone: int,
    ox: float,
    esc: float,
    title: str,
) -> None:
    """The section of the first span at ``zone``, scaled up by :data:`SECTION_FACTOR`."""
    k = SECTION_FACTOR
    span = run.spans[0]
    b, h, cover = run.b, run.h, run.cover
    if run.hf > 0.0:
        ox += run.overhangs[0] * k
    _outline(msp, run, ox, k)
    dev = drawing.developments
    ds = dev[span.stirrup].diameter if span.stirrup in dev else 10.0
    inset = (cover - ds / 2.0) * k
    rect(msp, ox + inset, inset, ox + b * k - inset, h * k - inset, LAYER_BAR)
    geometry = RectGeometry(h=h, b=b, yc=0.0, zc=0.0, cover=cover)
    top, bottom = span.top[zone], span.bottom[zone]

    def as_bar(group: tuple[int, str]) -> tuple[Bar, int]:
        n, name = group
        d = dev[name].diameter if name in dev else 16.0
        return Bar(name, d, bar_area(d)), n

    side = None if span.side is None else as_bar(span.side)
    bars = beam_bars(geometry, as_bar(top), as_bar(bottom), 1.0, side)
    for y, z, area in bars:
        d = math.sqrt(4.0 * area / math.pi)
        dot(msp, (ox + (z + b / 2.0) * k, (y + h / 2.0) * k), d * k, LAYER_BAR)
    # Legs beyond the hoop's two: vertical ties at interior bars of the top face.
    extra = span.legs - 2
    if extra > 0:
        for j in range(extra):
            z = -b / 2.0 + (j + 1) * b / (extra + 1)
            msp.add_line(
                (ox + (z + b / 2.0) * k, inset),
                (ox + (z + b / 2.0) * k, h * k - inset),
                dxfattribs={"layer": LAYER_BAR},
            )

    def small(text: str, at: tuple[float, float], align: Any) -> None:
        t.texto(msp, text, at, h=2.0, esc=esc, capa="S-ANNO-NOTE", alin=align, mayus=False)

    small(title, (ox + b * k / 2.0, h * k + 8.0 * esc), t.TA.MIDDLE_CENTER)
    right, flange = ox + b * k + 3.0 * esc, run.overhangs[1] * k if run.hf > 0.0 else 0.0
    x_top, x_bottom = (right + flange, right) if run.flange_on_top else (right, right + flange)
    small(f"{top[0]} {top[1]}", (x_top, h * k - inset), t.TA.MIDDLE_LEFT)
    small(f"{bottom[0]} {bottom[1]}", (x_bottom, inset), t.TA.MIDDLE_LEFT)
    if span.side is not None:
        small(f"2 x {span.side[0]} {span.side[1]} LAT.", (right, h * k / 2.0), t.TA.MIDDLE_LEFT)
    small(f"{mm_text(b)} x {mm_text(h)}", (ox + b * k / 2.0, -5.0 * esc), t.TA.MIDDLE_CENTER)


def _draw_type(msp: Any, doc: Any, run: BeamRun, drawing: ConcreteDrawing, esc: float) -> list[Any]:
    start = len(msp)
    _Elevation(msp, doc, run, drawing, esc).draw()
    end = run.length + run.spans[-1].right_column / 2.0
    ox = end + 25.0 * esc
    _section(msp, run, drawing, 0, ox, esc, "A-A")
    width = (run.b + sum(run.overhangs)) * SECTION_FACTOR
    _section(msp, run, drawing, 1, ox + width + 25.0 * esc, esc, "B-B")
    return list(msp)[start:]


def beam_sheet(project: Any, drawing: ConcreteDrawing, sheet: str, size: str) -> Any:
    """Sheet ``sheet`` of :func:`beam_sheet_ids` on ``size``."""
    index = beam_sheet_ids(drawing).index(sheet)
    runs = drawing.beams[index * PER_SHEET : (index + 1) * PER_SHEET]
    x0, y0, x1, y1 = free_area(size)
    room_w = x1 - x0 - NOTES_WIDTH - 20.0
    cell_h = (y1 - y0) / PER_SHEET
    for esc in SCALES:
        doc = t.nuevo_plano()
        msp = doc.modelspace()
        groups = []
        offset = 0.0
        fits = True
        for run in runs:
            entities = _draw_type_at(msp, doc, run, drawing, esc, offset)
            box = bbox.extents(entities)
            if box.size.x / esc + 8.0 > room_w or box.size.y / esc + 8.0 > cell_h - TITLE_BAND:
                fits = False
                break
            groups.append((run, entities))
            offset = box.extmin.y - 1.0e5
        if fits:
            break
    else:
        raise DrawingError(f"{sheet}: the beams do not fit on {size}: choose a larger size.")
    marks = ", ".join(run.mark for run in runs)
    title = f"Detalle de vigas {marks}"
    psp, _area = t.lamina(doc, sheet, size, title_block(project, sheet, title, f"1:{esc}"))
    for k, (run, entities) in enumerate(groups):
        top = y1 - k * cell_h
        centre = (x0 + 6.0 + room_w / 2.0, top - (cell_h - TITLE_BAND) / 2.0)
        w, hgt = t.vista(psp, centre, entities, esc)
        title_at = (centre[0] - w / 2.0 + 6.0, centre[1] - hgt / 2.0 - 7.0)
        name = f"VIGA {run.mark} ({run.section})"
        t.titulo_vista(psp, title_at, str(index * PER_SHEET + k + 1), name, esc)
        where = "; ".join(run.places)
        note = f"SECCIONES ESC. 1:{esc / SECTION_FACTOR:g}. UBICACIÓN: {where}"
        t.texto(psp, note, (title_at[0] + 9.0, title_at[1] - 9.0), h=2.0, capa="S-ANNO-NOTE")
    notes_column(psp, drawing, beam_notes(drawing), x1 - NOTES_WIDTH - 4.0, y1 - 8.0, y0 + 4.0)
    return doc


def _draw_type_at(
    msp: Any, doc: Any, run: BeamRun, drawing: ConcreteDrawing, esc: float, offset: float
) -> list[Any]:
    entities = _draw_type(msp, doc, run, drawing, esc)
    if offset:
        for entity in entities:
            entity.translate(0.0, offset, 0.0)
    return entities


def beam_notes(drawing: ConcreteDrawing) -> list[str]:
    lines = [
        "BARRAS ADICIONALES (+) SOBRE APOYOS: DESDE EL EJE HASTA L/4 + máx(d, 12 db); EN EL "
        "CENTRO: DE L/4 - máx(d, 12 db) A 3L/4 + máx(d, 12 db) (ACI 318-19 9.7.3.3). L = LUZ ENTRE EJES.",
        "BARRAS CONTINUAS: TRASLAPAR LAS SUPERIORES EN EL CENTRO DE LA LUZ Y LAS INFERIORES "
        "SOBRE LOS APOYOS, CLASE B.",
        "EN APOYOS EXTREMOS LAS BARRAS TERMINAN CON GANCHO DE 90° DENTRO DEL NÚCLEO DE LA COLUMNA.",
        "ESTRIBOS: EL PRIMERO A 50 mm DE LA CARA DE LA COLUMNA; ZONA DE EXTREMO LA INDICADA (2h O L/4) DESDE LA CARA.",
    ]
    if any(span.side is not None for run in drawing.beams for span in run.spans):
        lines.append(
            "VIGAS CON TORSIÓN: ESTRIBOS CERRADOS CON GANCHOS DE 135° (25.7.1.6) Y BARRAS "
            "LATERALES CONTINUAS, ANCLADAS EN LOS APOYOS (9.7.5.3, 9.7.5.4)."
        )
    if drawing.special:
        lines.append(
            "SIN TRASLAPES DENTRO DE LOS NUDOS NI A MENOS DE 2h DE LA CARA DE LA COLUMNA; "
            "TRASLAPES CONFINADOS CON AROS A ≤ mín(d/4, 100 mm) (18.6.3.3)."
        )
    return lines


__all__ = ["beam_notes", "beam_sheet", "beam_sheet_ids"]
