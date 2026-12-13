"""Between the saved reinforcement of a member and the fibres the ACI 318 check reads.

:func:`rect_geometry` reads the rectangle and the cover of a Concrete Section
Wizard section; :func:`detail_sections` turns an ``RcBeamDetail`` (one section
per zone) or an ``RcColumnDetail`` into the ``RcSection`` the check uses, the
concrete fibres of the member's section with the designed bars in place of its
own. Shared by Design → Concrete Frame Check and Design → Concrete
Reinforcement.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from opensees_studio.core.design.aci318 import RcSection, ShearReinforcement
from opensees_studio.core.design.rc_design import (
    Bar,
    RectGeometry,
    beam_bars,
    column_bars,
    with_bars,
)
from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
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


def rect_geometry(fibre: FiberSection) -> RectGeometry | None:
    """The rectangle and the cover to the outside of the bars, or None if not a rectangle."""
    patches = list(getattr(fibre, "patches", []) or [])
    layers = list(getattr(fibre, "layers", []) or [])
    if not patches or not layers or any(getattr(p, "kind", "") != "rect" for p in patches):
        return None
    ys = [v for p in patches for v in (p.y_i, p.y_j)]
    zs = [v for p in patches for v in (p.z_i, p.z_j)]
    y0, y1, z0, z1 = min(ys), max(ys), min(zs), max(zs)
    covers = []
    for layer in layers:
        radius = math.sqrt(layer.bar_area / math.pi)
        for y, z in ((layer.y_start, layer.z_start), (layer.y_end, layer.z_end)):
            covers.append(min(y1 - y, y - y0, z1 - z, z - z0) - radius)
    cover = min(covers)
    if cover <= 0.0:
        return None
    return RectGeometry(h=y1 - y0, b=z1 - z0, yc=(y0 + y1) / 2.0, zc=(z0 + z1) / 2.0, cover=cover)


def positive_y_is_up(project: Any, element: Any) -> bool:
    """Whether the local +y axis of a frame member points up (global +Z)."""
    i, j = (project.node(n).coords for n in element.nodes[:2])
    axes = frame_local_axes(project.ndm, i, j, float(getattr(element, "local_axis_angle", 0.0)))
    return axes is None or float(axes[1][2]) >= 0.0


def detail_sections(
    rc: RcSection,
    geometry: RectGeometry,
    detail: RcBeamDetail | RcColumnDetail,
    units: UnitSystem,
) -> list[RcSection]:
    """One section per zone of a beam (end i, middle, end j), or the column's one."""
    if isinstance(detail, RcColumnDetail):
        layout = column_bars(geometry, bar(detail.bar, units), detail.n_top, detail.n_side)
        return [with_bars(rc, layout)]
    out = []
    for zone in range(3):
        top, bottom = detail.top[zone], detail.bottom[zone]
        plus, minus = (top, bottom) if detail.top_is_positive_y else (bottom, top)
        bars: np.ndarray = beam_bars(
            geometry,
            (bar(plus.bar, units), plus.n),
            (bar(minus.bar, units), minus.n),
            length_scale(UnitSystem.SI_MM_N, units),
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
    if isinstance(detail, RcColumnDetail):
        area, spacing = bar(detail.tie, units).area * detail.legs, detail.spacing
    else:
        area = bar(detail.stirrup, units).area * detail.legs
        distance = min(fraction, 1.0 - fraction) * length
        spacing = detail.spacing_end if distance <= detail.end_length else detail.spacing_middle
    return ShearReinforcement(av=area, spacing=spacing, fyt=fyt)
