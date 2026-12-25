"""Between the saved reinforcement of a member and the fibres the ACI 318 check reads.

:func:`rect_geometry` reads the rectangle and the cover of a Concrete Section
Wizard section; :func:`detail_sections` turns an ``RcBeamDetail`` (one section
per zone) or an ``RcColumnDetail`` into the ``RcSection`` the check uses, the
concrete fibres of the member's section with the designed bars in place of its
own. Shared by Design → Concrete Frame Check and Design → Concrete
Reinforcement.
"""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np

from opensees_studio.core.design.aci318 import RcSection, ShearReinforcement
from opensees_studio.core.design.rc_design import (
    Bar,
    beam_bars,
    column_bars,
    with_bars,
)
from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.rc_round import round_bars
from opensees_studio.core.design.rc_shapes import CircGeometry, RcGeometry, RectGeometry
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.sections import FiberSection
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale

#: Bars the design picks from, by system: (beams, columns, stirrups and ties).
METRIC = (
    ("φ12", "φ16", "φ20", "φ25", "φ28", "φ32"),
    ("φ16", "φ20", "φ25", "φ28", "φ32"),
    ("φ10", "φ12"),
)
US = (
    ("#4", "#5", "#6", "#7", "#8", "#9", "#10"),
    ("#5", "#6", "#7", "#8", "#9", "#10", "#11"),
    ("#3", "#4"),
)
#: Zones of a beam along its length (fractions of L): end i, middle, end j.
ZONE_BOUNDS = (0.25, 0.75)


def bar(name: str, units: UnitSystem) -> Bar:
    diameter, area = bar_size(name, units)
    return Bar(name, diameter, area)


def bar_catalog(units: UnitSystem) -> tuple[list[Bar], list[Bar], list[Bar]]:
    names = US if units in (UnitSystem.US_IN_KIP, UnitSystem.US_FT_KIP) else METRIC
    beams, columns, ties = ([bar(n, units) for n in group] for group in names)
    return beams, columns, ties


def zone_of(fraction: float) -> int:
    return 0 if fraction <= ZONE_BOUNDS[0] else 2 if fraction >= ZONE_BOUNDS[1] else 1


def _bar_points(fibre: FiberSection) -> list[tuple[float, float, float]]:
    """``(y, z, radius)`` at both ends of every layer of bars."""
    return [
        (y, z, math.sqrt(layer.bar_area / math.pi))
        for layer in fibre.layers
        for y, z in ((layer.y_start, layer.z_start), (layer.y_end, layer.z_end))
    ]


def _bands(patches: list[Any]) -> list[tuple[float, float, float, float]] | None:
    """``(y0, y1, z0, z1)`` of the rectangle at each depth, equal neighbours joined.

    None when the patches leave a gap across the width: not a solid T, L or rectangle.
    """
    boxes = [(*sorted((p.y_i, p.y_j)), *sorted((p.z_i, p.z_j))) for p in patches]
    ys = [v for box in boxes for v in box[:2]]
    tolerance = 1e-6 * (max(ys) - min(ys))
    cuts: list[float] = []
    for y in sorted(ys):
        if not cuts or y - cuts[-1] > tolerance:
            cuts.append(y)
    bands: list[tuple[float, float, float, float]] = []
    for low, high in itertools.pairwise(cuts):
        middle = (low + high) / 2.0
        spans = sorted((z0, z1) for y0, y1, z0, z1 in boxes if y0 < middle < y1)
        if not spans:
            return None
        left, right = spans[0]
        for z0, z1 in spans[1:]:
            if z0 - right > tolerance:
                return None
            right = max(right, z1)
        last = bands[-1] if bands else None
        if last and abs(last[2] - left) <= tolerance and abs(last[3] - right) <= tolerance:
            bands[-1] = (last[0], high, last[2], last[3])
        else:
            bands.append((low, high, left, right))
    return bands


def rect_geometry(fibre: FiberSection) -> RectGeometry | None:
    """The rectangle, T or L and the cover to the outside of the bars, None if it is neither."""
    patches = list(getattr(fibre, "patches", []) or [])
    if not patches or not fibre.layers or any(getattr(p, "kind", "") != "rect" for p in patches):
        return None
    bands = _bands(patches)
    if bands is None or len(bands) > 2:
        return None
    y0, y1 = bands[0][0], bands[-1][1]
    web = min(bands, key=lambda b: b[3] - b[2])
    z0, z1 = web[2], web[3]
    flange: dict[str, Any] = {}
    if len(bands) == 2:
        wide = max(bands, key=lambda b: b[3] - b[2])
        overhangs = (z0 - wide[2], wide[3] - z1)
        if min(overhangs) < -1e-9 * (y1 - y0):
            return None
        flange = {
            "hf": wide[1] - wide[0],
            "overhangs": (max(0.0, overhangs[0]), max(0.0, overhangs[1])),
            "flange_side": 1.0 if wide is bands[1] else -1.0,
        }
    points = [p for p in _bar_points(fibre) if z0 < p[1] < z1]
    covers = [min(y1 - y, y - y0, z1 - z, z - z0) - radius for y, z, radius in points]
    if not covers or min(covers) <= 0.0:
        return None
    return RectGeometry(
        h=y1 - y0,
        b=z1 - z0,
        yc=(y0 + y1) / 2.0,
        zc=(z0 + z1) / 2.0,
        cover=min(covers),
        **flange,
    )


def circle_geometry(fibre: FiberSection) -> CircGeometry | None:
    """The solid circle and the cover to the outside of its bars, None if it is not one."""
    patches: list[Any] = list(getattr(fibre, "patches", []) or [])
    if not patches or not fibre.layers or any(getattr(p, "kind", "") != "circ" for p in patches):
        return None
    yc, zc = patches[0].y_center, patches[0].z_center
    if any(p.y_center != yc or p.z_center != zc for p in patches):
        return None
    if any(abs(p.end_angle - p.start_angle) < 360.0 - 1e-9 for p in patches):
        return None
    outer = max(p.r_outer for p in patches)
    reach = 0.0
    for p in sorted(patches, key=lambda p: p.r_inner):
        if p.r_inner > reach + 1e-9 * outer:
            return None  # hollow
        reach = max(reach, p.r_outer)
    cover = min(outer - math.hypot(y - yc, z - zc) - radius for y, z, radius in _bar_points(fibre))
    return CircGeometry(2.0 * outer, yc, zc, cover) if cover > 0.0 else None


def section_geometry(fibre: FiberSection) -> RcGeometry | None:
    """The outline of a rectangle, a T, an L or a circle, None for any other section."""
    return rect_geometry(fibre) or circle_geometry(fibre)


def detail_fits(detail: RcBeamDetail | RcColumnDetail, geometry: RcGeometry | None) -> bool:
    """Whether the saved bars belong to this shape (the section may have changed since)."""
    round_detail = isinstance(detail, RcColumnDetail) and detail.n_round is not None
    return geometry is not None and round_detail == isinstance(geometry, CircGeometry)


def positive_y_is_up(project: Any, element: Any) -> bool:
    """Whether the local +y axis of a frame member points up (global +Z)."""
    i, j = (project.node(n).coords for n in element.nodes[:2])
    axes = frame_local_axes(project.ndm, i, j, float(getattr(element, "local_axis_angle", 0.0)))
    return axes is None or float(axes[1][2]) >= 0.0


def detail_sections(
    rc: RcSection,
    geometry: RcGeometry,
    detail: RcBeamDetail | RcColumnDetail,
    units: UnitSystem,
) -> list[RcSection]:
    """One section per zone of a beam (end i, middle, end j), or the column's one."""
    if isinstance(geometry, CircGeometry):
        assert isinstance(detail, RcColumnDetail) and detail.n_round is not None
        return [with_bars(rc, round_bars(geometry, bar(detail.bar, units), detail.n_round))]
    if isinstance(detail, RcColumnDetail):
        layout = column_bars(geometry, bar(detail.bar, units), detail.n_top, detail.n_side)
        return [with_bars(rc, layout)]
    out = []
    side = (bar(detail.side.bar, units), detail.side.n) if detail.side is not None else None
    for zone in range(3):
        top, bottom = detail.top[zone], detail.bottom[zone]
        plus, minus = (top, bottom) if detail.top_is_positive_y else (bottom, top)
        bars: np.ndarray = beam_bars(
            geometry,
            (bar(plus.bar, units), plus.n),
            (bar(minus.bar, units), minus.n),
            length_scale(UnitSystem.SI_MM_N, units),
            side,
        )
        out.append(with_bars(rc, bars))
    return out


def detail_shear(
    detail: RcBeamDetail | RcColumnDetail,
    fraction: float,
    length: float,
    fyt: float,
    units: UnitSystem,
) -> ShearReinforcement:
    """The stirrups at ``fraction`` of the member (a beam's end zones are ``end_length``)."""
    area_z = None
    if isinstance(detail, RcColumnDetail):
        leg = bar(detail.tie, units).area
        area, spacing = leg * detail.legs, detail.spacing
        area_z = leg * detail.legs_z if detail.legs_z is not None else None
    else:
        area = bar(detail.stirrup, units).area * detail.legs
        distance = min(fraction, 1.0 - fraction) * length
        spacing = detail.spacing_end if distance <= detail.end_length else detail.spacing_middle
    return ShearReinforcement(av=area, spacing=spacing, fyt=fyt, legs=detail.legs, av_z=area_z)
