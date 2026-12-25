"""Draws the plans (S-1xx), elevations (S-2xx) and member schedule (S-601).

The views come from :mod:`core.drawings.framing`, in millimetres; each sheet
holds one view at the largest ISO 5455 scale whose view, with its grid bubbles,
dimension chains and level tags, fits the sheet's free area. Members are single
lines on S-BEAM / S-COLS / S-BRAC with their designation along them; a label
that would cover another one, or is longer than its member, is left out and
counted under the view title (the DXF can be finished in CAD). No Qt.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from typing import Any

from ezdxf import bbox
from ezdxf.fonts import fonts

from opensees_studio.core.drawings.framing import (
    SCHEDULE_TITLE,
    Bar,
    FramingView,
    framing_view,
    schedule,
)
from opensees_studio.core.drawings.general_notes import title_block
from opensees_studio.core.i18n import resource
from opensees_studio.core.number_format import format_number
from opensees_studio.services.drawings import template as t

_TEXT = resource("es_drawings")
"""Its Spanish words, data (``data/i18n/es_drawings.json``)."""

SCALES = (20, 50, 100, 200, 500, 1000, 2000)
"""ISO 5455 scales tried, the largest drawing first."""
TITLE_BAND = 24.0
"""Paper height under the view kept for its title, mm."""
MARGIN = 6.0
LAYERS = {"beam": "S-BEAM", "column": "S-COLS", "brace": "S-BRAC"}
TEXT = 2.5
LABEL_GAP = 1.2
"""Paper distance from a member to its label, mm."""


class DrawingError(ValueError):
    """A sheet that cannot be drawn as asked."""


def _width(text: str, height: float = TEXT) -> float:
    return float(fonts.make_font(t.FONT, height).text_width(text))


def text_box(
    center: tuple[float, float], angle: float, width: float, height: float
) -> list[tuple[float, float]]:
    c, s = math.cos(angle), math.sin(angle)
    hw, hh = width / 2.0, height / 2.0
    return [
        (center[0] + c * dx - s * dy, center[1] + s * dx + c * dy)
        for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    ]


def _separated(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """Separating axis test of two convex quadrilaterals."""
    for poly in (a, b):
        for k in range(4):
            x1, y1 = poly[k]
            x2, y2 = poly[(k + 1) % 4]
            nx, ny = y1 - y2, x2 - x1
            pa = [nx * x + ny * y for x, y in a]
            pb = [nx * x + ny * y for x, y in b]
            if max(pa) < min(pb) or max(pb) < min(pa):
                return True
    return False


CROSSING = math.radians(30.0)
"""A label may cross a member line meeting it at more than this, when nowhere is clear."""


class Labels:
    """Labels placed so far, and the member lines; a new label covers neither.

    A label is first tried where it crosses no line at all; failing that, where
    it only crosses lines at more than :data:`CROSSING` to it (a beam's name
    over a perpendicular purlin reads; along a parallel one it does not).
    """

    def __init__(self, msp: Any, esc: float) -> None:
        self.msp = msp
        self.esc = esc
        self.boxes: list[list[tuple[float, float]]] = []
        self.lines: list[tuple[float, list[tuple[float, float]]]] = []
        self.omitted = 0

    def block(self, box: list[tuple[float, float]]) -> None:
        self.boxes.append(box)

    def line(self, angle: float, box: list[tuple[float, float]]) -> None:
        self.lines.append((angle, box))

    def _clear(self, box: list[tuple[float, float]], angle: float, strict: bool) -> bool:
        if not all(_separated(box, other) for other in self.boxes):
            return False
        for line_angle, other in self.lines:
            turn = abs(math.remainder(line_angle - angle, math.pi))
            if (strict or turn < CROSSING) and not _separated(box, other):
                return False
        return True

    def place_first(self, text: str, centers: list[tuple[float, float]], angle: float) -> bool:
        """The label at the first of ``centers`` where it covers nothing; else omitted."""
        width = _width(text) * self.esc + 0.6 * self.esc
        height = TEXT * self.esc + 0.6 * self.esc
        for strict in (True, False):
            for center in centers:
                box = text_box(center, angle, width, height)
                if self._clear(box, angle, strict):
                    self.boxes.append(box)
                    t.texto(
                        self.msp,
                        text,
                        center,
                        esc=self.esc,
                        alin=t.TA.MIDDLE_CENTER,
                        rot=math.degrees(angle),
                        mayus=False,
                    )
                    return True
        self.omitted += 1
        return False


def _readable(angle: float) -> float:
    """The angle of a text along a member, turned so it reads from below or the right."""
    while angle > math.pi / 2 + 1e-9:
        angle -= math.pi
    while angle <= -math.pi / 2 + 1e-9:
        angle += math.pi
    return angle


TYPICAL = 3
"""Parallel members of one designation and span, at least this many, are labelled once."""
TYPICAL_SUFFIX = _TEXT["typical"]
ALONG = (0.5, 0.3, 0.7, 0.4, 0.6, 0.2, 0.8)
"""Where along a member its label is tried, as fractions of its length."""


def _typical(bars: list[Bar]) -> tuple[list[Bar], set[int]]:
    """The bars to label; ``TÍP.`` ones (one of each parallel family) by index."""
    families: dict[tuple[Any, ...], list[int]] = {}
    for k, bar in enumerate(bars):
        (x1, y1), (x2, y2) = bar.start, bar.end
        length = bar.length
        if length == 0.0:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0.0):
            ux, uy = -ux, -uy
        s1, s2 = sorted((ux * x1 + uy * y1, ux * x2 + uy * y2))
        key = (bar.label, bar.kind, round(ux, 4), round(uy, 4), round(s1), round(s2))
        families.setdefault(key, []).append(k)
    chosen: list[Bar] = []
    typical: set[int] = set()
    for members_ in families.values():
        if len(members_) >= TYPICAL:
            ordered = sorted(members_, key=lambda k: (bars[k].start[1], bars[k].start[0]))
            typical.add(len(chosen))
            chosen.append(bars[ordered[len(ordered) // 2]])
        else:
            chosen.extend(bars[k] for k in members_)
    return chosen, typical


def _members(view: FramingView, msp: Any, labels: Labels) -> None:
    esc = labels.esc
    thin = 0.4 * esc
    for bar in view.bars:
        msp.add_line(bar.start, bar.end, dxfattribs={"layer": LAYERS[bar.kind]})
        (x1, y1), (x2, y2) = bar.start, bar.end
        mid = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
        angle = math.atan2(y2 - y1, x2 - x1)
        labels.line(angle, text_box(mid, angle, bar.length, thin))
    half = 1.25 * esc
    for col in view.columns:
        x, y = col.at
        corners = [(x - half, y - half), (x + half, y - half), (x + half, y + half)]
        corners.append((x - half, y + half))
        msp.add_lwpolyline(corners, close=True, dxfattribs={"layer": "S-COLS"})
        labels.block(text_box(col.at, 0.0, 2 * half, 2 * half))
    to_label, typical = _typical(sorted(view.bars, key=lambda b: -b.length))
    for k, bar in enumerate(to_label):
        text = bar.label + (TYPICAL_SUFFIX if k in typical else "")
        (x1, y1), (x2, y2) = bar.start, bar.end
        angle = _readable(math.atan2(y2 - y1, x2 - x1))
        nx, ny = -math.sin(angle), math.cos(angle)
        width = _width(text) * esc
        offset = (LABEL_GAP + TEXT / 2.0) * esc
        candidates = []
        for along in ALONG:
            room = 2.0 * min(along, 1.0 - along) * bar.length - 2.0 * esc
            if width > room:
                continue
            px, py = x1 + along * (x2 - x1), y1 + along * (y2 - y1)
            for side in (1.0, -1.0):
                candidates.append((px + side * nx * offset, py + side * ny * offset))
        labels.place_first(text, candidates, angle)
    by_label: dict[str, list[tuple[float, float]]] = {}
    for col in view.columns:
        by_label.setdefault(col.label, []).append(col.at)
    for label, points in by_label.items():
        text = label + (TYPICAL_SUFFIX if len(points) >= TYPICAL else "")
        if len(points) >= TYPICAL:
            points = sorted(points, key=lambda p: (-p[1], p[0]))
        width = _width(text) * esc
        candidates = []
        for x, y in points:
            for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                cx = x + dx * (2.0 * esc + width / 2.0)
                candidates.append((cx, y + dy * 2.5 * esc))
        if len(points) >= TYPICAL:
            labels.place_first(text, candidates, 0.0)
            continue
        for k in range(len(points)):
            labels.place_first(text, candidates[4 * k : 4 * k + 4], 0.0)


def _support(msp: Any, at: tuple[float, float], fixed: bool, esc: float) -> None:
    x, y = at
    attribs = {"layer": "S-ANNO-SYMB"}
    s = 2.0 * esc
    if fixed:
        msp.add_line((x - s, y), (x + s, y), dxfattribs=attribs)
        for k in range(5):
            xx = x - s + k * s / 2.0
            msp.add_line((xx, y), (xx - 0.8 * esc, y - 0.8 * esc), dxfattribs=attribs)
        return
    msp.add_lwpolyline(
        [(x, y), (x - s, y - 1.7 * s), (x + s, y - 1.7 * s)], close=True, dxfattribs=attribs
    )


def _model_box(view: FramingView) -> tuple[float, float, float, float]:
    xmin, ymin, xmax, ymax = view.extents()
    for axis in view.axes:
        if axis.vertical:
            xmin, xmax = min(xmin, axis.at), max(xmax, axis.at)
        else:
            ymin, ymax = min(ymin, axis.at), max(ymax, axis.at)
    for level in view.levels:
        ymin, ymax = min(ymin, level.y), max(ymax, level.y)
    return xmin, ymin, xmax, ymax


def _chain(
    msp: Any, doc: Any, points: list[tuple[float, float]], dist: float, esc: float, angle: float
) -> None:
    for p1, p2 in itertools.pairwise(points):
        if math.dist(p1, p2) > 1e-6:
            t.cota(msp, doc, p1, p2, dist, esc, angle)


def annotate_view(view: FramingView, doc: Any, msp: Any, esc: float, labels: Labels) -> None:
    xmin, ymin, xmax, ymax = _model_box(view)
    plan = view.kind == "plan"
    vertical = sorted({a.at for a in view.axes if a.vertical})
    horizontal = sorted({a.at for a in view.axes if not a.vertical})
    top_dims = ymax if plan else ymin
    # Grid lines with their bubbles: at the top, and on the left in a plan.
    reach = (28.0 if plan else 10.0) * esc
    for axis in view.axes:
        if axis.vertical:
            t.eje(msp, (axis.at, ymin - 6.0 * esc), (axis.at, ymax + reach), axis.label, esc)
            c = (axis.at, ymax + reach + 5.0 * esc)
        else:
            t.eje(msp, (xmax + 6.0 * esc, axis.at), (xmin - reach, axis.at), axis.label, esc)
            c = (xmin - reach - 5.0 * esc, axis.at)
        labels.block(text_box(c, 0.0, 10.0 * esc, 10.0 * esc))
    if plan:
        points = [(x, top_dims) for x in vertical]
        _chain(msp, doc, points, 8.0, esc, 0)
        if len(points) > 2:
            _chain(msp, doc, [points[0], points[-1]], 16.0, esc, 0)
        side = [(xmin, y) for y in horizontal]
        _chain(msp, doc, side, -8.0, esc, 90)
        if len(side) > 2:
            _chain(msp, doc, [side[0], side[-1]], -16.0, esc, 90)
        return
    points = [(x, ymin) for x in vertical]
    _chain(msp, doc, points, -12.0, esc, 0)
    if len(points) > 2:
        _chain(msp, doc, [points[0], points[-1]], -20.0, esc, 0)
    levels = [(xmin, level.y) for level in view.levels]
    _chain(msp, doc, levels, -10.0, esc, 90)
    if len(levels) > 2:
        _chain(msp, doc, [levels[0], levels[-1]], -18.0, esc, 90)
    for level in view.levels:
        text = f"{level.name.upper()}  N {level.elevation:+.3f}"
        x0 = xmax + 4.0 * esc
        length = _width(text) * esc + 4.0 * esc
        attribs = {"layer": "S-ANNO-SYMB"}
        msp.add_line((x0, level.y), (x0 + length, level.y), dxfattribs=attribs)
        msp.add_solid(
            [(x0 + esc, level.y), (x0, level.y + 1.5 * esc), (x0 + 2.0 * esc, level.y + 1.5 * esc)],
            dxfattribs=attribs,
        )
        t.texto(
            msp,
            text,
            (x0 + 2.5 * esc, level.y + 1.0 * esc),
            esc=esc,
            capa="S-ANNO-SYMB",
            mayus=False,
        )
    for support in view.supports:
        _support(msp, support.at, support.fixed, esc)


def _draw_view(view: FramingView, esc: float) -> tuple[Any, Any, int]:
    doc = t.nuevo_plano()
    msp = doc.modelspace()
    labels = Labels(msp, esc)
    annotate_view(view, doc, msp, esc, labels)
    _members(view, msp, labels)
    return doc, msp, labels.omitted


def free_area(size: str) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1): the sheet inside the frame, left of the title block, mm."""
    width, height = t.FORMATOS[size]
    x1 = width - 10.0 - {"A1": 100, "A2": 80, "A3": 65}[size]
    return 20.0, 10.0, x1, height - 10.0


def place_view(
    project: Any,
    sheet: str,
    size: str,
    title: str,
    draw: Callable[[float], tuple[Any, Any, int]],
    scales: tuple[int, ...] = SCALES,
) -> tuple[Any, int]:
    """The sheet of one view: drawn by ``draw(esc)`` at the largest scale that fits.

    ``draw`` returns (document, model space, labels left out). Returns the
    document with its sheet, title block and view title, and the labels left out.
    """
    x0, y0, x1, y1 = free_area(size)
    room_w = x1 - x0 - 2 * MARGIN
    room_h = y1 - y0 - TITLE_BAND - 2 * MARGIN
    for esc in scales:
        doc, msp, omitted = draw(esc)
        box = bbox.extents(msp)
        if box.size.x / esc + 8.0 <= room_w and box.size.y / esc + 8.0 <= room_h:
            break
    else:
        raise DrawingError(f"{sheet} does not fit on {size} even at 1:{scales[-1]}.")
    data = title_block(project, sheet, title, f"1:{esc}")
    psp, (ax0, ay0, ax1, ay1) = t.lamina(doc, sheet, size, data)
    centre = ((ax0 + ax1) / 2.0, (ay0 + TITLE_BAND + ay1) / 2.0)
    w, h = t.vista(psp, centre, list(msp), esc)
    title_at = (centre[0] - w / 2.0 + 6.0, centre[1] - h / 2.0 - 10.0)
    t.titulo_vista(psp, title_at, "1", title, esc)
    if omitted:
        note = f"{omitted} DESIGNACIONES OMITIDAS POR FALTA DE ESPACIO: VER CUADRO S-601"
        t.texto(psp, note, (title_at[0] + 3.0, title_at[1] - 10.0), capa="S-ANNO-NOTE")
    return doc, omitted


def framing_sheet(project: Any, sheet: str, size: str) -> tuple[Any, list[str]]:
    """The DXF document of plan or elevation ``sheet`` and its notes for the user."""
    view = framing_view(project, sheet)
    if not view.bars and not view.columns:
        raise DrawingError(f"{sheet}: no members to draw.")
    doc, omitted = place_view(project, sheet, size, view.title, lambda esc: _draw_view(view, esc))
    notes = []
    if omitted:
        notes.append(f"{sheet}: {omitted} designaciones omitidas por falta de espacio")
    return doc, notes


HEADERS = (
    _TEXT["designation"],
    "GRADO",
    _TEXT["bar_count"],
    "LONGITUD (m)",
    _TEXT["weight_per_length"],
    _TEXT["weight"],
)
ROW = 7.0


def table_sheet(
    project: Any,
    sheet: str,
    size: str,
    title: str,
    cells: list[list[str]],
    notes: list[str],
    left_columns: int = 2,
) -> Any:
    """A sheet holding one table: ``cells[0]`` is the header row; ``notes`` go under it."""
    widths = [max(_width(c[k]) for c in cells) + 6.0 for k in range(len(cells[0]))]
    doc = t.nuevo_plano()
    data = title_block(project, sheet, title, "SIN ESCALA")
    psp, (x0, y0, x1, y1) = t.lamina(doc, sheet, size, data)
    left = x0 + 10.0
    top = y1 - 22.0
    if left + sum(widths) > x1 - 5.0 or top - ROW * len(cells) < y0 + 20.0:
        raise DrawingError(f"{sheet}: the table does not fit on this sheet: choose a larger size.")
    t.texto(psp, title.upper(), (left, y1 - 12.0), h=5, capa="S-ANNO-TITL")
    attribs = {"layer": "S-ANNO-SCHD"}
    right = left + sum(widths)
    for k, row_cells in enumerate(cells):
        y = top - k * ROW
        psp.add_line((left, y), (right, y), dxfattribs=attribs)
        x = left
        for j, text in enumerate(row_cells):
            align = t.TA.MIDDLE_LEFT if j < left_columns else t.TA.MIDDLE_RIGHT
            px = x + 3.0 if j < left_columns else x + widths[j] - 3.0
            t.texto(psp, text, (px, y - ROW / 2.0), capa="S-ANNO-SCHD", alin=align, mayus=False)
            x += widths[j]
    bottom = top - len(cells) * ROW
    psp.add_line((left, bottom), (right, bottom), dxfattribs=attribs)
    x = left
    for w in [*widths, 0.0]:
        psp.add_line((x, top), (x, bottom), dxfattribs=attribs)
        x += w
    for k, line in enumerate(notes):
        t.texto(psp, line, (left, bottom - 8.0 - k * 4.5), capa="S-ANNO-NOTE", mayus=False)
    return doc


def schedule_sheet(project: Any, size: str) -> tuple[Any, list[str]]:
    """Sheet S-601: the member schedule."""
    table = schedule(project)
    cells = [list(HEADERS)]
    for row in table.rows:
        cells.append(
            [
                row.designation,
                row.grade,
                str(row.count),
                format_number(round(row.length, 2)),
                "-" if row.unit_weight is None else format_number(round(row.unit_weight, 1)),
                "-" if row.weight is None else format_number(round(row.weight)),
            ]
        )
    total = format_number(round(table.total_weight))
    cells.append(["TOTAL", "", str(sum(r.count for r in table.rows)), "", "", total])
    lines = [
        _TEXT["framing_lengths_note"],
        _TEXT["framing_weight_note"],
    ]
    if any(row.unit_weight is None for row in table.rows):
        lines.append(_TEXT["framing_no_weight_note"])
    doc = table_sheet(project, "S-601", size, SCHEDULE_TITLE, cells, lines)
    return doc, list(table.undefined)


__all__ = [
    "SCALES",
    "DrawingError",
    "Labels",
    "annotate_view",
    "framing_sheet",
    "free_area",
    "place_view",
    "schedule_sheet",
    "table_sheet",
    "text_box",
]
