"""Beams under the roof slab of a rectangular concrete tank.

A beam is an ``ElasticBeamColumn`` on a line of the roof's mesh, sharing the
roof's joints, from one outer wall to the other (it runs through the
partitions it crosses). ``roof_beam_depth`` is the whole depth, from the top
of the slab; the member's axis is moved down from the slab's middle plane to
the beam's centroid by a rigid insertion offset (``offset_3``: local 3 of a
horizontal member points up), so the slab and the beam work together as a T
beam. The flange is in both (the slab's shells and the rectangle ``b × h``),
as in the usual shell-and-frame model; the beam's unit weight is scaled to the
stem below the slab, so the weight is counted once.

The beams stand within each cell, equally spaced between its walls (or
partitions) at no more than ``roof_beam_spacing``; ``roof_beams`` ``"X"``
makes beams parallel to X (spanning the length), ``"Y"`` parallel to Y.
"""

from __future__ import annotations

import itertools
import math
from typing import TYPE_CHECKING, Any, Literal

from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import portable, pressure_from_kpa

if TYPE_CHECKING:
    from opensees_studio.core.project import Project
    from opensees_studio.core.tanks.concrete import ConcreteTankLoads, ConcreteTankSpec

_TOL = 1e-9


def roof_beam_lines(spec: ConcreteTankSpec) -> list[float]:
    """Where the beams stand, across their span: Y of beams parallel to X (``"X"``),
    X of beams parallel to Y (``"Y"``), from the origin; none without beams."""
    if spec.roof_beams not in ("X", "Y") or spec.roof_beam_spacing <= 0.0:
        return []
    walls = spec.wall_lines_y() if spec.roof_beams == "X" else spec.wall_lines_x()
    out = []
    for a, b in itertools.pairwise(walls):
        n = max(1, math.ceil((b - a) / spec.roof_beam_spacing - _TOL))
        out += [a + (b - a) * k / n for k in range(1, n)]
    return out


def roof_beam_length(spec: ConcreteTankSpec) -> float:
    """Total length of the beams, project units."""
    span = spec.length if spec.roof_beams == "X" else spec.width
    return len(roof_beam_lines(spec)) * span


def stem_area(spec: ConcreteTankSpec) -> float:
    """Area of a beam below the slab, project units²."""
    return spec.roof_beam_width * (spec.roof_beam_depth - spec.roof_thickness)


def check_roof_beams(spec: ConcreteTankSpec) -> str | None:
    """Why the beams cannot be built, or None."""
    if not spec.roof_beams:
        return None
    if spec.roof_beams not in ("X", "Y"):
        return "Roof beams run along X or Y."
    if not spec.covered:
        return "Roof beams need a roof slab."
    if min(spec.roof_beam_width, spec.roof_beam_spacing) <= 0.0:
        return "A roof beam needs a width and a spacing."
    if spec.roof_beam_depth <= spec.roof_thickness:
        return "A roof beam must be deeper than the roof slab."
    if (
        spec.roof_beam_depth
        > spec.wall_height - spec.water_depth + spec.roof_thickness / 2.0 + _TOL
    ):
        return "The roof beams would reach into the liquid: take less depth or less liquid."
    if not roof_beam_lines(spec):
        return "No roof beam to place: the spacing is wider than the cells."
    return None


def roof_beam_section(
    project: Project,
    section_id: int,
    name: str,
    spec: ConcreteTankSpec,
    loads: ConcreteTankLoads,
) -> Any:
    """The elastic rectangle ``b × h`` of the beams, its unit weight that of the stem."""
    from opensees_studio.core.sections import ElasticSection, RectShape
    from opensees_studio.core.tanks.concrete import CONCRETE_POISSON, concrete_modulus_mpa
    from opensees_studio.core.units import stress_scale

    units = project.meta.units
    b, h = spec.roof_beam_width, spec.roof_beam_depth
    e = concrete_modulus_mpa(loads.fc) * 1e6 * stress_scale(UnitSystem.SI_M_N, units)
    gamma = pressure_from_kpa(loads.concrete_unit_weight, units) / length_scale(
        UnitSystem.SI_M_N, units
    )
    short, long = min(b, h), max(b, h)
    torsion = 1.0 / 3.0 - 0.21 * short / long * (1.0 - short**4 / (12.0 * long**4))
    mm = 1000.0 * length_scale(units, UnitSystem.SI_M_N)
    return ElasticSection(
        id=section_id,
        name=f"{name} {format_number(b * mm)}x{format_number(h * mm)} mm",
        E=portable(e),
        G=portable(e / (2.0 * (1.0 + CONCRETE_POISSON))),
        A=portable(b * h),
        Iy=portable(b * h**3 / 12.0),
        Iz=portable(h * b**3 / 12.0),
        J=portable(torsion * long * short**3),
        shape=RectShape(d=h, b=b),
        unit_weight=portable(gamma * stem_area(spec) / (b * h)),
    )


def roof_beam_element(element_id: int, nodes: tuple[int, int], section_id: int, drop: float) -> Any:
    """A beam between two roof joints, its axis ``drop`` below them."""
    from opensees_studio.core.geometry.elements import ElasticBeamColumn
    from opensees_studio.core.geometry.frame_options import FrameInsertion

    return ElasticBeamColumn(
        id=element_id,
        nodes=nodes,
        section_id=section_id,
        insertion=FrameInsertion(offset_3=portable(-drop)),
        auto_mesh=False,
    )


def roof_beam_inertia(
    spec: ConcreteTankSpec,
    loads: ConcreteTankLoads,
    units: UnitSystem,
    beams: list[int],
    k: float,
    direction: Literal["X", "Y"],
    metres: float,
) -> list[Any]:
    """The stems' own inertia, ``Ci I/Ri`` (``k``) times their weight, along ``direction``
    (local x of a beam along X is +X and local y is +Y; along Y, +Y and -X)."""
    from opensees_studio.core.loads import UniformElementLoad

    # kN/m of stem, then project force per length (a pressure times one metre).
    kn_per_m = loads.concrete_unit_weight * stem_area(spec) * metres**2 * k
    w = portable(pressure_from_kpa(kn_per_m, units) * length_scale(UnitSystem.SI_M_N, units))
    along = spec.roof_beams == direction
    items = []
    for e in beams:
        if along:
            items.append(UniformElementLoad(element_id=e, wx=w))
        elif spec.roof_beams == "X":
            items.append(UniformElementLoad(element_id=e, wy=w))
        else:
            items.append(UniformElementLoad(element_id=e, wy=-w))
    return items


__all__ = [
    "check_roof_beams",
    "roof_beam_element",
    "roof_beam_inertia",
    "roof_beam_length",
    "roof_beam_lines",
    "roof_beam_section",
    "stem_area",
]
