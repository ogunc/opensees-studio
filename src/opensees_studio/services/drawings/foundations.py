"""Draws the foundation plan (S-100), footing details (S-5xx) and footing schedule (S-602).

The content is :mod:`core.drawings.foundations`. The plan is one view like the
framing plans (grid bubbles and dimension chains), with each footing's outline,
its pedestals and its mark. A detail sheet holds up to two footing types, each
as its plan (both layers of bars, the cut A-A) and its section A-A (bars as
lines and dots, pedestal, anchor rods, ground line, levels) at the largest of
1:10, 1:20, 1:50 that fits its half of the sheet, with the bar call-outs. No Qt.
"""

from __future__ import annotations

import math
from typing import Any

from ezdxf import bbox

from opensees_studio.core.drawings.foundations import (
    FOOTING_SCHEDULE,
    SCHEDULE_HEADERS,
    FootingType,
    bar_count,
    detail_sheets,
    foundation_plan,
    schedule_rows,
)
from opensees_studio.core.drawings.framing import FramingView
from opensees_studio.core.drawings.general_notes import PENDING, title_block
from opensees_studio.core.i18n import resource
from opensees_studio.services.bar_schedule import footing_bars
from opensees_studio.services.drawings import template as t
from opensees_studio.services.drawings.framing import (
    DrawingError,
    Labels,
    annotate_view,
    free_area,
    place_view,
    table_sheet,
    text_box,
)

_TEXT = resource("es_drawings")
"""Its Spanish words, data (``data/i18n/es_drawings.json``)."""

DETAIL_SCALES = (10, 20, 50, 100)
DETAIL_TITLE = 30.0
"""Paper height under a detail for its title and notes, mm."""
GAP = 30.0
"""Paper gap between a footing's plan and its section, mm."""


def _rect(msp: Any, x0: float, y0: float, x1: float, y1: float, layer: str) -> None:
    msp.add_lwpolyline(
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": layer}
    )


def _dot(msp: Any, centre: tuple[float, float], diameter: float) -> None:
    """A bar in section: a filled circle (a closed polyline of two half-circle arcs)."""
    x, y = centre
    r = diameter / 4.0
    polyline = msp.add_lwpolyline(
        [(x - r, y, 0.0, 0.0, 1.0), (x + r, y, 0.0, 0.0, 1.0)],
        format="xyseb",
        close=True,
        dxfattribs={"layer": "S-FNDN-RBAR"},
    )
    polyline.dxf.const_width = diameter / 2.0


def beam_widths(project: Any) -> dict[int, float]:
    """Width of every concrete beam with a designed section (the tie beam candidates)."""
    concrete = getattr(getattr(project, "design", None), "concrete", None)
    if concrete is None:
        return {}
    from opensees_studio.services.rc_frame_geometry import rc_frame

    frame = rc_frame(project, concrete)
    return {eid: m.geometry.b for eid, m in frame.members.items() if m.kind == "beam"}


def foundation_plan_sheet(project: Any, size: str) -> tuple[Any, list[str]]:
    """Sheet S-100."""
    plan = foundation_plan(project, beam_widths(project))
    if not plan.footings:
        raise DrawingError("S-100: no footing designed.")
    view = FramingView("S-100", plan.title, "plan", axes=list(plan.axes))
    view.outline = [p for f in plan.footings for p in f.corners]

    def draw(esc: float) -> tuple[Any, Any, int]:
        doc = t.nuevo_plano()
        msp = doc.modelspace()
        labels = Labels(msp, esc)
        annotate_view(view, doc, msp, esc, labels)
        for footing in plan.footings:
            msp.add_lwpolyline(footing.corners, close=True, dxfattribs={"layer": "S-FNDN"})
            for k, a in enumerate(footing.corners):
                b = footing.corners[(k + 1) % 4]
                angle = math.atan2(b[1] - a[1], b[0] - a[0])
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                labels.line(angle, text_box(mid, angle, math.dist(a, b), 0.4 * esc))
            for pedestal in footing.pedestals:
                msp.add_lwpolyline(pedestal, close=True, dxfattribs={"layer": "S-FNDN"})
                xs = [p[0] for p in pedestal]
                ys = [p[1] for p in pedestal]
                labels.block(
                    [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]
                )
        for tie in plan.ties:
            msp.add_lwpolyline(tie.corners, close=True, dxfattribs={"layer": "S-FNDN"})
            labels.block(tie.corners)
        for tie in plan.ties:
            a, b = tie.corners[0], tie.corners[1]
            angle = tie.angle
            if math.cos(angle) < -1e-9 or (abs(math.cos(angle)) <= 1e-9 and math.sin(angle) < 0):
                angle += math.pi
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            off = math.dist(tie.corners[1], tie.corners[2]) / 2.0 + 2.0 * esc
            normal = (-math.sin(angle) * off, math.cos(angle) * off)
            labels.place_first(
                tie.name,
                [
                    (mid[0] + normal[0], mid[1] + normal[1]),
                    (mid[0] - normal[0], mid[1] - normal[1]),
                ],
                angle,
            )
        for footing in plan.footings:
            xs = [p[0] for p in footing.corners]
            ys = [p[1] for p in footing.corners]
            cx, cy = footing.centre
            width = (len(footing.mark) * 2.0 + 2.0) * esc
            candidates = [
                (min(xs) + width / 2.0 + 1.0 * esc, max(ys) - 3.0 * esc),
                (max(xs) - width / 2.0 - 1.0 * esc, max(ys) - 3.0 * esc),
                (min(xs) + width / 2.0 + 1.0 * esc, min(ys) + 3.0 * esc),
                (cx, max(ys) - 3.0 * esc),
                (cx, min(ys) + 3.0 * esc),
                (min(xs) + 6.0 * esc, cy),
                (cx, max(ys) + 3.0 * esc),
                (cx, min(ys) - 3.0 * esc),
            ]
            labels.place_first(footing.mark, candidates, 0.0)
        return doc, msp, labels.omitted

    doc, omitted = place_view(project, "S-100", size, plan.title, draw)
    notes = [f"S-100: {omitted} marcas omitidas por falta de espacio"] if omitted else []
    return doc, notes


def _detail(msp: Any, doc: Any, ftype: FootingType, units: Any, esc: float, ox: float) -> None:
    """Plan of ``ftype`` centred at (ox, 0) and its section A-A to the right."""
    L, B, h, c = ftype.length, ftype.width, ftype.thickness, ftype.cover
    # Plan.
    _rect(msp, ox - L / 2, -B / 2, ox + L / 2, B / 2, "S-FNDN")
    for p in ftype.pedestals:
        _rect(
            msp,
            ox + p.x - p.size_x / 2,
            p.y - p.size_y / 2,
            ox + p.x + p.size_x / 2,
            p.y + p.size_y / 2,
            "S-FNDN",
        )
    dx, sx = ftype.bar_x
    dy, sy = ftype.bar_y
    for k in range(bar_count(B, c, sx)):
        y = -B / 2 + c + k * sx
        msp.add_line((ox - L / 2 + c, y), (ox + L / 2 - c, y), dxfattribs={"layer": "S-FNDN-RBAR"})
    for k in range(bar_count(L, c, sy)):
        x = ox - L / 2 + c + k * sy
        msp.add_line((x, -B / 2 + c), (x, B / 2 - c), dxfattribs={"layer": "S-FNDN-RBAR"})
    t.cota(msp, doc, (ox - L / 2, -B / 2), (ox + L / 2, -B / 2), -10.0, esc)
    t.cota(msp, doc, (ox - L / 2, -B / 2), (ox - L / 2, B / 2), -10.0, esc, 90)
    # The cut A-A along X.
    for side, x in ((-1, ox - L / 2 - 22.0 * esc), (1, ox + L / 2 + 8.0 * esc)):
        end = x - side * 5.0 * esc
        msp.add_line((x, 0.0), (end, 0.0), dxfattribs={"layer": "S-ANNO-SYMB", "lineweight": 70})
        t.texto(
            msp,
            "A",
            (x + side * 2.5 * esc, 0.0),
            h=3.5,
            esc=esc,
            capa="S-ANNO-SYMB",
            alin=t.TA.MIDDLE_CENTER,
        )
    t.texto(
        msp,
        "PLANTA",
        (ox, B / 2 + 6.0 * esc),
        h=3.5,
        esc=esc,
        capa="S-ANNO-TITL",
        alin=t.TA.MIDDLE_CENTER,
    )
    # Section A-A: the footing's top at y = 0.
    sx0 = ox + L / 2 + GAP * esc + L / 2
    _rect(msp, sx0 - L / 2, -h, sx0 + L / 2, 0.0, "S-FNDN")
    top = 0.0
    for p in ftype.pedestals:
        if p.height > 0.0:
            _rect(msp, sx0 + p.x - p.size_x / 2, 0.0, sx0 + p.x + p.size_x / 2, p.height, "S-FNDN")
            top = max(top, p.height)
    y_x = -h + c + dx / 2
    msp.add_line(
        (sx0 - L / 2 + c, y_x), (sx0 + L / 2 - c, y_x), dxfattribs={"layer": "S-FNDN-RBAR"}
    )
    for k in range(bar_count(L, c, sy)):
        _dot(msp, (sx0 - L / 2 + c + k * sy, -h + c + dx + dy / 2), dy)
    if ftype.top_bar is not None:
        dt, st = ftype.top_bar
        msp.add_line(
            (sx0 - L / 2 + c, -c - dt / 2),
            (sx0 + L / 2 - c, -c - dt / 2),
            dxfattribs={"layer": "S-FNDN-RBAR"},
        )
        if ftype.kind == "isolated":  # the Y top bars, cut, under the X ones
            for k in range(bar_count(L, c, st)):
                _dot(msp, (sx0 - L / 2 + c + k * st, -c - dt - dt / 2), dt)
    if ftype.anchors is not None and ftype.pedestals:
        p = ftype.pedestals[0]
        a = ftype.anchors
        for side in (-1, 1):
            x = sx0 + p.x + side * a.offset
            msp.add_line((x, p.height), (x, p.height - a.embedment), dxfattribs={"layer": "S-ABLT"})
    if ftype.soil_cover > 0.0:
        ground = ftype.soil_cover
        msp.add_line(
            (sx0 - L / 2 - 40.0 * esc, ground),
            (sx0 + L / 2 + 5.0 * esc, ground),
            dxfattribs={"layer": "S-ANNO-SYMB"},
        )
        t.texto(
            msp,
            "NIVEL DE TERRENO",
            (sx0 - L / 2 - 40.0 * esc, ground + 1.5 * esc),
            esc=esc,
            capa="S-ANNO-SYMB",
            alin=t.TA.BOTTOM_LEFT,
        )
    t.cota(msp, doc, (sx0 - L / 2, -h), (sx0 + L / 2, -h), -10.0, esc)
    t.cota(msp, doc, (sx0 + L / 2, -h), (sx0 + L / 2, 0.0), 10.0, esc, 90)
    if top > 0.0:
        t.cota(msp, doc, (sx0 + L / 2, 0.0), (sx0 + L / 2, top), 10.0, esc, 90)
    t.texto(
        msp,
        "CORTE A-A",
        (sx0, max(top, ftype.soil_cover) + 6.0 * esc),
        h=3.5,
        esc=esc,
        capa="S-ANNO-TITL",
        alin=t.TA.MIDDLE_CENTER,
    )
    marks = [row.mark for row in footing_bars(ftype, units)]
    groups = [marks[:1], marks[1:2], marks[2:]]  # X, Y, and the top mat's together
    lines = [
        f"{text} ({', '.join(group)})" if group else text
        for text, group in zip(ftype.callouts(units), groups, strict=False)
    ]
    lines.append(f"REC. {c:.0f}")
    if ftype.anchors is not None:
        lines.append(ftype.anchors.callout(units))
        lines.append(_TEXT["anchor_projection_line_short"].format(PENDING))
    lines.append(f"N.S.Z. {ftype.top_level:+.3f}   N.F.Z. {ftype.bottom_level:+.3f}")
    y = -h - 20.0 * esc
    for line in lines:
        t.texto(msp, line, (sx0 - L / 2, y), esc=esc, capa="S-ANNO-NOTE", mayus=False)
        y -= 4.5 * esc


def detail_sheet(project: Any, sheet: str, size: str) -> tuple[Any, list[str]]:
    """A footing detail sheet S-5xx (up to two types)."""
    groups = dict(detail_sheets(project))
    if sheet not in groups:
        raise KeyError(sheet)
    types = groups[sheet]
    units = project.meta.units
    x0, y0, x1, y1 = free_area(size)
    cell_h = (y1 - y0) / len(types)
    doc = t.nuevo_plano()
    msp = doc.modelspace()
    placed: list[tuple[int, list[Any], int, FootingType]] = []
    origin = 0.0
    for ftype in types:
        for esc in DETAIL_SCALES:
            start = len(msp)
            _detail(msp, doc, ftype, units, esc, origin)
            entities = list(msp)[start:]
            box = bbox.extents(entities)
            fits_w = box.size.x / esc + 8.0 <= x1 - x0 - 12.0
            fits_h = box.size.y / esc + 8.0 <= cell_h - DETAIL_TITLE - 6.0
            if fits_w and fits_h:
                placed.append((start, entities, esc, ftype))
                origin = box.extmax.x + 1.0e5
                break
            for entity in entities:
                msp.delete_entity(entity)
        else:
            raise DrawingError(f"{sheet}: footing {ftype.mark} does not fit on {size}.")
    scales = sorted({esc for _, _, esc, _ in placed})
    scale = f"1:{scales[0]:g}" if len(scales) == 1 else "VARIAS"
    title = _TEXT["footing_details_upper"] + ", ".join(ft.mark for ft in types)
    psp, _area = t.lamina(doc, sheet, size, title_block(project, sheet, title, scale))
    for k, (_start, entities, esc, ftype) in enumerate(placed):
        top = y1 - k * cell_h
        centre = ((x0 + x1) / 2.0, top - (cell_h - DETAIL_TITLE) / 2.0)
        w, hgt = t.vista(psp, centre, entities, esc)
        title_at = (centre[0] - w / 2.0 + 6.0, centre[1] - hgt / 2.0 - 10.0)
        name = f" ({ftype.name})" if ftype.name else ""
        t.titulo_vista(
            psp, title_at, str(k + 1), _TEXT["footing_heading"].format(ftype.mark, name), esc
        )
        nodes = ", ".join(f"N{n}" for n in ftype.nodes[:12])
        if len(ftype.nodes) > 12:
            nodes += ", ..."
        info = _TEXT["footing_supports_line"].format(nodes, ftype.fc, ftype.fy, ftype.bearing)
        t.texto(psp, info, (title_at[0] + 3.0, title_at[1] - 10.0), capa="S-ANNO-NOTE", mayus=False)
    undefined = [
        _TEXT["anchor_projection"].format(ft.mark) for ft in types if ft.anchors is not None
    ]
    return doc, undefined


def footing_schedule_sheet(project: Any, size: str) -> tuple[Any, list[str]]:
    """Sheet S-602: the footing schedule."""
    cells = [list(SCHEDULE_HEADERS), *schedule_rows(project)]
    notes = [
        _TEXT["footing_schedule_legend"],
        _TEXT["footing_bottom_level"],
    ]
    doc = table_sheet(
        project, FOOTING_SCHEDULE, size, _TEXT["footing_schedule_title"], cells, notes, 1
    )
    return doc, []


__all__ = ["detail_sheet", "footing_schedule_sheet", "foundation_plan_sheet"]
