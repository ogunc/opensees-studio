"""Sheets S-3xx: the concrete beams, each type as an elevation with its bars and two sections.

A beam type (:class:`~services.drawings.rc_members.BeamRun`) is drawn along its
grid line from the first joint: the column stubs and grid bubbles, the beam's
outline between the column faces, and per span

* the **continuous bars** of each face (the fewest bars of its three zones),
  through the interior joints and hooked into the exterior columns (90°, ldh),
  in pieces a commercial bar gives, with their laps;
* the **added bars** of a zone that needs more: over a support to
  L/4 + max(d, 12 db) of each span (9.7.3.3), and in the middle from L/4 - that
  to 3L/4 + that. The pieces are those of :mod:`services.bar_schedule`, each
  with its mark, count, size and the length to cut;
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

from opensees_studio.core.design.bar_shapes import hook_leg
from opensees_studio.core.design.rc_design import Bar, beam_bars
from opensees_studio.core.design.rc_shapes import RectGeometry
from opensees_studio.core.drawings.general_notes import title_block
from opensees_studio.services.bar_schedule import (
    FIRST_STIRRUP,
    BeamBars,
    Piece,
    beam_bars_of,
    joints_of,
    lap_ranges,
    stock_length,
    tie_diameter,
)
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
)

PER_SHEET = 4
SCALES = (50, 100, 200)
SECTION_FACTOR = 2.0
"""Sections are drawn at this many times the elevation's scale."""
STUB = 500.0
"""Column drawn above and below the beam, mm."""
LABEL_ROWS_TOP = (4.0, 8.0, 17.0, 21.0)
LABEL_ROWS_BOTTOM = (4.0, 8.0, 26.0, 30.0)
"""Paper distance from the beam to the rows of bar labels, mm: a label takes the first free one."""
TEXT_WIDTH = 1.7
"""Paper width of a character of 2 mm text, mm, on the safe side."""
LAYER_BAR = "S-BEAM-RBAR"
LAYER_STIRRUP = "S-DETL-PATT"
"""Stirrups in elevation: the thin pen, so the bars stay readable."""
TITLE_BAND = 22.0
FIRST_SHEET = 301


def beam_sheet_ids(drawing: ConcreteDrawing) -> list[str]:
    count = math.ceil(len(drawing.beams) / PER_SHEET)
    return [f"S-{FIRST_SHEET + k}" for k in range(count)]


class _Elevation:
    """Draws one beam type in model space with its origin at (ox, oy)."""

    def __init__(
        self,
        msp: Any,
        doc: Any,
        run: BeamRun,
        drawing: ConcreteDrawing,
        bars: BeamBars,
        esc: float,
    ) -> None:
        self.msp, self.doc, self.run, self.drawing, self.esc = msp, doc, run, drawing, esc
        self.dev = drawing.developments
        self.bars = bars

    def text(self, s: str, at: tuple[float, float], align: Any = t.TA.MIDDLE_CENTER) -> None:
        t.texto(self.msp, s, at, h=2.0, esc=self.esc, capa="S-ANNO-NOTE", alin=align, mayus=False)

    def line(self, a: tuple[float, float], b: tuple[float, float], layer: str = LAYER_BAR) -> None:
        self.msp.add_line(a, b, dxfattribs={"layer": layer})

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
        self.pieces()
        self.cut_marks(run.spans[0], widths[0])

    def span(self, index: int, span: Span, joints: list[float], widths: list[float]) -> None:
        run, esc = self.run, self.esc
        h = run.h
        x_l, x_r = joints[index], joints[index + 1]
        f_l, f_r = x_l + widths[index] / 2.0, x_r - widths[index + 1] / 2.0
        for y in (0.0, h):
            self.line((f_l, y), (f_r, y), "S-BEAM")
        if span.side is not None:
            n, name = span.side
            if span.side != self.run.spans[0].side:  # the sections show the first span's
                self.text(f"2 x {n} {name} LATERALES", ((f_l + f_r) / 2.0, -16.0 * esc))
        self.stirrups(index, span, f_l, f_r)

    def pieces(self) -> None:
        """Every longitudinal bar, piece by piece, with its mark and the length to cut."""
        run, esc = self.run, self.esc
        h, cover = run.h, run.cover
        taken: dict[tuple[bool, float], list[tuple[float, float]]] = {}
        laps = {b: b - a for a, b in lap_ranges(self.bars.pieces)}
        through = 0
        for piece in self.bars.pieces:
            db = piece.diameter
            if piece.face == "side":
                self.side_bars(piece)
                continue
            top = piece.face == "top"
            sign = 1.0 if top else -1.0
            y = h - cover - db / 2.0 if top else cover + db / 2.0
            if piece.added:
                y -= sign * (db + max(25.0, db))
            else:  # lapped pieces side by side
                y -= sign * db * (through % 2)
                through += 1
            self.line((piece.a, y), (piece.b, y))
            for at, hooked in ((piece.a, piece.hook_a), (piece.b, piece.hook_b)):
                if hooked:
                    self.line((at, y), (at, y - sign * hook_leg(db)))
            shape = piece.shape()
            label = f"{'+' if piece.added else ''}{piece.n} {piece.bar} {piece.mark}"
            label += f" L={mm_text(shape.cut_length(db))}"
            if not piece.added and piece.b in laps:
                label += f" TRASL. {mm_text(laps[piece.b])}"
            where = (piece.a + piece.b) / 2.0
            half = 0.5 * TEXT_WIDTH * len(label) * esc
            where = self.clear_of_columns(where, half)
            for row in LABEL_ROWS_TOP if top else LABEL_ROWS_BOTTOM:
                used = taken.setdefault((top, row), [])
                if all(where + half < a or where - half > b for a, b in used):
                    break
            used.append((where - half, where + half))
            self.text(label, (where, h + row * esc if top else -row * esc))

    def clear_of_columns(self, at: float, half: float) -> float:
        """``at`` moved so a label of half width ``half`` does not cross a column."""
        x, w = joints_of(self.run)
        gap = 1.5 * self.esc
        for k, (joint, width) in enumerate(zip(x, w, strict=True)):
            reach = width / 2.0 + half + gap
            if width > 0.0 and abs(at - joint) < reach:
                to_right = k == 0 or (k < len(x) - 1 and at >= joint)
                return joint + reach if to_right else joint - reach
        return at

    def side_bars(self, piece: Piece) -> None:
        """Torsion bars: those of the face that is seen."""
        run, esc = self.run, self.esc
        n = piece.n // 2
        for k in range(1, n + 1):
            y = run.cover + k * (run.h - 2.0 * run.cover) / (n + 1)
            self.line((piece.a, y), (piece.b, y))
        text = f"{piece.n} {piece.bar} {piece.mark} LAT. L={mm_text(piece.shape().cut_length(piece.diameter))}"
        self.text(text, ((piece.a + piece.b) / 2.0, run.h / 2.0 + 1.5 * esc))

    def stirrups(self, index: int, span: Span, f_l: float, f_r: float) -> None:
        run, esc = self.run, self.esc
        h, cover = run.h, run.cover
        ds = tie_diameter(span.stirrup, self.drawing)
        y0, y1 = cover - ds / 2.0, h - cover + ds / 2.0
        layout = self.bars.stirrups[index]
        for p in layout.positions:
            self.line((f_l + p, y0), (f_l + p, y1), LAYER_STIRRUP)
        legs = f"{span.legs} RAMAS" if span.legs != 2 else ""
        text = (
            f"E {span.stirrup}{' ' + legs if legs else ''} {self.bars.stirrup_marks[index]}: "
            f"1@{mm_text(FIRST_STIRRUP)}, "
            f"{max(layout.end - 1, 0)}@{mm_text(span.spacing_end)} C/EXTREMO, "
            f"RESTO @{mm_text(span.spacing_middle)} (EXTREMO {mm_text(span.end_length)})"
        )
        self.text(text, ((f_l + f_r) / 2.0, -12.0 * esc))
        if layout.lap is not None:
            lap = f"EN TRASLAPES @{mm_text(layout.lap[1])}: {len(layout.positions)} EN TOTAL"
            self.text(lap, ((f_l + f_r) / 2.0, -22.0 * esc))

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


def _draw_type(
    msp: Any, doc: Any, run: BeamRun, drawing: ConcreteDrawing, bars: BeamBars, esc: float
) -> list[Any]:
    start = len(msp)
    _Elevation(msp, doc, run, drawing, bars, esc).draw()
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
    stock = stock_length(project)
    bars = {run.mark: beam_bars_of(run, drawing, stock) for run in runs}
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
            entities = _draw_type_at(msp, doc, run, drawing, bars[run.mark], esc, offset)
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
    msp: Any,
    doc: Any,
    run: BeamRun,
    drawing: ConcreteDrawing,
    bars: BeamBars,
    esc: float,
    offset: float,
) -> list[Any]:
    entities = _draw_type(msp, doc, run, drawing, bars, esc)
    if offset:
        for entity in entities:
            entity.translate(0.0, offset, 0.0)
    return entities


def beam_notes(drawing: ConcreteDrawing) -> list[str]:
    lines = [
        "BARRAS ADICIONALES (+) SOBRE APOYOS: UNA PIEZA, HASTA L/4 + máx(d, 12 db) DEL EJE EN CADA LUZ; EN EL "
        "CENTRO: DE L/4 - máx(d, 12 db) A 3L/4 + máx(d, 12 db) (ACI 318-19 9.7.3.3). L = LUZ ENTRE EJES.",
        "BARRAS CORRIDAS: TRASLAPES CLASE B; LAS SUPERIORES EN EL CENTRO DE LA LUZ Y LAS INFERIORES "
        + (
            "FUERA DE LOS NUDOS, A 2h O MÁS DE LA CARA DE LA COLUMNA."
            if drawing.special
            else "SOBRE LOS APOYOS."
        ),
        "MARCAS (V1-1) Y LARGOS DE CORTE L: VER PLANILLA DE DOBLADO.",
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
