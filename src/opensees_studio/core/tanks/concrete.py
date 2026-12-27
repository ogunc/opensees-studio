"""Rectangular reinforced concrete tanks on the ground, one cell or several (ACI 350-20).

:func:`plan_concrete_tank` changes nothing; it returns a
:class:`~opensees_studio.core.generated.GeneratedModel` that
``commands.generated.insert_generated`` inserts as one undo step, or that a
script applies with ``GeneratedModel.apply``.

The tank (plan §9b, phase T1):

* a rectangle ``length`` (along X) by ``width`` (along Y) between the centre
  lines of the outer walls, ``wall_height`` from the middle of the bottom slab
  to the middle of the roof (or the top of the walls when it is open);
* ``cells_x`` by ``cells_y`` cells, equal or with the partitions where
  ``partitions_x`` and ``partitions_y`` put them: the interior partition walls are the
  same shells on both sides, so a cell full next to an empty one bends them;
* walls, partitions, bottom slab and roof are ``ShellMITC4`` elements of an
  elastic plate section (``E = 4700 √f'c`` MPa, ACI 318-19 19.2.2.1(b), and
  ``ν = 0.2``), meshed at ``mesh_size`` or finer so that every wall, every
  partition and the water line fall on element edges;
* the bottom slab rests on a spring bed (Winkler, ``subgrade_modulus`` per area
  of slab, vertical, both ways: a linear model, so the combinations add up);
  two joints of the slab are held horizontally (one in X and Y, one in Y), the
  least that stops the tank sliding and turning; the water and the weight
  give no horizontal resultant, so those reactions stay zero. With the
  earthquake (``loads.seismic``) the slab rests on horizontal springs instead.

The loads (service level; each a case of its own):

* ``DEAD``: the self weight of the shells (``unit_weight · h``) and the
  superimposed dead load on the roof;
* the water (role ``F``): one case per cell (``WATER`` for a single cell,
  ``WATER C1`` … otherwise, cells numbered along X first), the hydrostatic
  pressure ``γw (depth - z)`` on the bottom and on every wall around the cell,
  pushing outwards, from one joint pattern ``Water depth`` (the depth below the
  water line at each joint) times ``γw``;
* ``LIVE ROOF``: the live load on the roof, when there is a roof and a load.

The combinations (ACI 350-20 9.2.1, every cell full and the tank empty, as
9.2.1(e) asks): ``1.4(D + F)`` and ``1.4D`` (Eq. 9-1), ``1.2(D + F) + 1.6Lr``
and ``1.2D + 1.6Lr`` (Eq. 9-3 with no L and no W) when the roof has a live
load, and the service combination of each (``D + F (service)`` …), all of
whose factors are 1: the durability factor ``Sd`` of 9.2.6 is applied by
:mod:`opensees_studio.services.concrete_tank_design` through them (R9.2.6).

A buried or semi-buried tank (``backfill_height``, ``groundwater_height``;
phase T2) also gets ``SOIL`` and ``GROUND WATER`` (role H of 9.2.1): the at-rest
earth pressure ``K0 (s'v + q)`` and the water pressure ``γw (hw - z)`` on the
outer walls, pushing in, each a joint pattern of the pressure at every joint
(:func:`ground_pressures`), and the uplift ``γw (hw + t/2)`` under the bottom
slab; the combinations with H (Eqs. 9-2, 9-6 and 9-7 with no L, W or E, and
``0.6H`` with the tank full, 9.2.1(d)); and the ratio of the empty tank's weight
to the uplift (:attr:`ConcreteTankSummary.flotation_ratio`). The soil's weight
on the roof is not modelled; on the projection of the bottom slab beyond the
walls (``slab_projection``) it is a dead load and holds the empty tank down.

Buttresses (``buttresses``): vertical plates square to the outer walls, the
full height, ``buttress_thickness`` thick, standing ``buttress_projection``
beyond the wall's outer face, at the partitions and every
``buttress_spacing`` at most, sharing the wall's joints; they rest on the
slab's projection where it reaches them.

With several cells, each partial filling of :func:`fill_patterns` (phase T3)
gets its own combinations: ``D + F[C1] (service)``, ``1.4(D + F[C1])``, and the
``Lr`` and ``H`` ones of a partly full tank.

A circular tank (:class:`~opensees_studio.core.tanks.circular.CircularTankSpec`,
phase T5) is planned by the same function: the spec answers ``build``,
``areas``, ``plan_area``, ``outer_area`` and ``describe`` for it.

``loads.seismic`` adds the earthquake of ACI 350.3-20 (phase T4,
:mod:`opensees_studio.core.tanks.concrete_seismic`).

Not generated: haunches,
interior columns, openings, and the eccentricity of walls of different
thickness (the model is on the centre lines).

No Qt, no OpenSees.
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.number_format import format_number
from opensees_studio.core.tanks.partial_partitions import (
    PartialPartition,
    check_partial_partitions,
    partial_area,
    partial_lines,
)
from opensees_studio.core.tanks.roof_beams import (
    check_roof_beams,
    roof_beam_element,
    roof_beam_length,
    roof_beam_lines,
    roof_beam_section,
    stem_area,
)
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import portable, pressure_from_kpa

if TYPE_CHECKING:
    from opensees_studio.core.project import Project
    from opensees_studio.core.tanks.circular import CircularTankSpec
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic, TankSeismicSummary

#: Shell groups: key -> label (translated by the caller).
CONCRETE_TANK_GROUPS: dict[str, str] = {
    "walls": "Walls",
    "partitions": "Partition walls",
    "bottom": "Bottom slab",
    "roof": "Roof slab",
    "buttresses": "Buttresses",
    "roof_beams": "Roof beams",
}
CONCRETE_TANK_GROUP_COLOURS: dict[str, str] = {
    "bottom": "#7f6000",
    "walls": "#1f4e79",
    "partitions": "#548235",
    "roof": "#7f7f7f",
    "buttresses": "#843c0c",
    "roof_beams": "#bf9000",
}

#: Poisson's ratio of the concrete.
CONCRETE_POISSON = 0.2

#: The most shells a plan makes; a finer mesh is refused.
MAX_SHELLS = 40_000

_FREE: Restraint6 = (False, False, False, False, False, False)
_HOLD_XY: Restraint6 = (True, True, False, False, False, False)
_HOLD_Y: Restraint6 = (False, True, False, False, False, False)
_TOL = 1e-9


class ConcreteTankError(ValueError):
    """The tank or its loads cannot be planned."""


def concrete_modulus_mpa(fc_mpa: float) -> float:
    """``Ec = 4700 √f'c`` (MPa) of normalweight concrete, ACI 318-19 19.2.2.1(b)."""
    if fc_mpa <= 0.0:
        raise ConcreteTankError("f'c must be positive.")
    return 4700.0 * math.sqrt(fc_mpa)


@dataclass(frozen=True)
class ConcreteTankSpec:
    """The geometry of a rectangular tank, in project units."""

    length: float = 12.0
    """Along X, between the centre lines of the outer walls."""
    width: float = 8.0
    """Along Y, between the centre lines of the outer walls."""
    wall_height: float = 4.0
    """From the middle of the bottom slab to the middle of the roof (or the top of the walls)."""
    water_depth: float = 3.5
    """Depth of water at the maximum level, above the middle of the bottom slab."""
    cells_x: int = 1
    """Cells along X: ``cells_x - 1`` partition walls parallel to Y."""
    cells_y: int = 1
    """Cells along Y: ``cells_y - 1`` partition walls parallel to X."""
    partitions_x: tuple[float, ...] = ()
    """X of the partitions parallel to Y, from the centre line of the wall at the
    origin, ascending (``cells_x - 1`` of them); empty: equal cells."""
    partitions_y: tuple[float, ...] = ()
    """Y of the partitions parallel to X, as ``partitions_x``; empty: equal cells."""
    partial_partitions: tuple[PartialPartition, ...] = ()
    """Partitions that do not run the whole way across: they do not divide the
    liquid (:mod:`opensees_studio.core.tanks.partial_partitions`)."""
    wall_thickness: float = 0.30
    partition_thickness: float = 0.25
    bottom_thickness: float = 0.35
    roof_thickness: float = 0.20
    """0 for an open tank."""
    mesh_size: float = 0.5
    """The longest side of a shell."""
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    """The corner at the smallest X and Y, on the middle of the bottom slab."""
    backfill_height: float = 0.0
    """Height of the soil against the outer walls, above the middle of the bottom slab
    (0: a tank standing free on the ground)."""
    groundwater_height: float = 0.0
    """Height of the ground water level above the middle of the bottom slab (0: none)."""
    buttresses: bool = False
    """Buttresses (contrafuertes) outside the outer walls, the full height of the walls."""
    buttress_thickness: float = 0.30
    buttress_projection: float = 0.50
    """How far a buttress stands out beyond the outer face of its wall."""
    buttress_spacing: float = 0.0
    """Largest distance between buttresses along a wall (they also stand at the
    partitions and never at the corners); 0: at the partitions only."""
    slab_projection: float = 0.0
    """How far the bottom slab reaches beyond the outer face of the walls (toe)."""
    roof_beams: str = ""
    """Beams under the roof slab: ``"X"`` parallel to X, ``"Y"`` parallel to Y, ``""``
    none (:mod:`opensees_studio.core.tanks.roof_beams`)."""
    roof_beam_width: float = 0.30
    roof_beam_depth: float = 0.60
    """The whole depth of a roof beam, from the top of the roof slab."""
    roof_beam_spacing: float = 0.0
    """Largest distance between roof beams (and from a beam to a wall) within a cell."""

    @property
    def covered(self) -> bool:
        return self.roof_thickness > 0.0

    @property
    def cells(self) -> int:
        return self.cells_x * self.cells_y

    @property
    def has_partitions(self) -> bool:
        return self.cells > 1 or bool(self.partial_partitions)

    def check(self) -> None:
        if min(self.length, self.width, self.wall_height) <= 0.0:
            raise ConcreteTankError("The length, the width and the wall height must be positive.")
        if not 1 <= self.cells_x <= 20 or not 1 <= self.cells_y <= 20:
            raise ConcreteTankError("The tank takes 1 to 20 cells in each direction.")
        if not 0.0 < self.water_depth <= self.wall_height:
            raise ConcreteTankError("The water depth must be positive and within the walls.")
        if min(self.wall_thickness, self.bottom_thickness) <= 0.0:
            raise ConcreteTankError("The walls and the bottom slab need a thickness.")
        if self.has_partitions and self.partition_thickness <= 0.0:
            raise ConcreteTankError("The partition walls need a thickness.")
        if not 0.0 <= self.backfill_height <= self.wall_height:
            raise ConcreteTankError("The backfill must be within the height of the walls.")
        if not 0.0 <= self.groundwater_height <= self.backfill_height:
            raise ConcreteTankError(
                "The ground water level must be at or below the top of the backfill."
            )
        if self.roof_thickness < 0.0:
            raise ConcreteTankError("The roof thickness cannot be negative (0 is an open tank).")
        if self.mesh_size <= 0.0:
            raise ConcreteTankError("The mesh size must be positive.")
        if self.slab_projection < 0.0:
            raise ConcreteTankError("The slab projection cannot be negative.")
        if self.buttresses:
            if self.buttress_thickness <= 0.0 or self.buttress_projection <= 0.0:
                raise ConcreteTankError("A buttress needs a thickness and a projection.")
            if self.buttress_spacing < 0.0:
                raise ConcreteTankError("The buttress spacing cannot be negative.")
            if not self.buttress_lines_x() and not self.buttress_lines_y():
                raise ConcreteTankError(
                    "No buttress to place: a single cell needs a buttress spacing."
                )
        for given, cells, span, axis in (
            (self.partitions_x, self.cells_x, self.length, "X"),
            (self.partitions_y, self.cells_y, self.width, "Y"),
        ):
            if given and len(given) != cells - 1:
                raise ConcreteTankError(
                    f"{cells} cells along {axis} need {cells - 1} partition position(s)."
                )
            if given and not all(a < b for a, b in itertools.pairwise([0.0, *given, span])):
                raise ConcreteTankError(
                    f"The partitions along {axis} must be inside the tank, in ascending order."
                )
        why = check_roof_beams(self) or check_partial_partitions(self)
        if why:
            raise ConcreteTankError(why)
        thickest = max(self.wall_thickness, self.partition_thickness)
        spans = [b - a for a, b in itertools.pairwise(self.wall_lines_x())]
        spans += [b - a for a, b in itertools.pairwise(self.wall_lines_y())]
        if min(spans) <= thickest:
            raise ConcreteTankError("A cell must be wider than its walls are thick.")
        if self.shell_count() > MAX_SHELLS:
            raise ConcreteTankError(
                f"The mesh would make more than {MAX_SHELLS} shells: take a larger mesh size."
            )

    # ── the lines of the mesh ────────────────────────────────────────
    def wall_lines_x(self) -> list[float]:
        """X of the walls parallel to Y (the outer two and the partitions), from 0."""
        if self.partitions_x:
            return [0.0, *self.partitions_x, self.length]
        return [self.length * k / self.cells_x for k in range(self.cells_x + 1)]

    def wall_lines_y(self) -> list[float]:
        """Y of the walls parallel to X, from 0."""
        if self.partitions_y:
            return [0.0, *self.partitions_y, self.width]
        return [self.width * k / self.cells_y for k in range(self.cells_y + 1)]

    def _divided(self, stops: list[float]) -> list[float]:
        out = [stops[0]]
        for a, b in itertools.pairwise(stops):
            n = max(1, math.ceil((b - a) / self.mesh_size - _TOL))
            out += [a + (b - a) * k / n for k in range(1, n + 1)]
        out[-1] = stops[-1]
        return out

    def _buttress_lines(self, walls: list[float]) -> list[float]:
        if not self.buttresses:
            return []
        out = list(walls[1:-1])
        if self.buttress_spacing > 0.0:
            for a, b in itertools.pairwise(walls):
                n = max(1, math.ceil((b - a) / self.buttress_spacing - _TOL))
                out += [a + (b - a) * k / n for k in range(1, n)]
        return sorted(out)

    def buttress_lines_x(self) -> list[float]:
        """X of the buttresses on the walls parallel to X (y = 0 and y = width)."""
        return self._buttress_lines(self.wall_lines_x())

    def buttress_lines_y(self) -> list[float]:
        """Y of the buttresses on the walls parallel to Y (x = 0 and x = length)."""
        return self._buttress_lines(self.wall_lines_y())

    @property
    def buttress_reach(self) -> float:
        """From the walls' centre line to the outer edge of a buttress (0: none)."""
        if not self.buttresses:
            return 0.0
        return self.wall_thickness / 2.0 + self.buttress_projection

    @property
    def slab_reach(self) -> float:
        """From the walls' centre line to the edge of the bottom slab outside them."""
        if self.slab_projection <= 0.0:
            return 0.0
        return self.wall_thickness / 2.0 + self.slab_projection

    def _outwards(self) -> list[float]:
        """Distances out of the outer walls' centre line where the mesh has a line."""
        stops = {0.0}
        if self.slab_reach > 0.0:
            stops |= {self.wall_thickness / 2.0, self.slab_reach}
        if self.buttress_reach > 0.0:
            stops.add(self.buttress_reach)
        return self._divided(sorted(stops))[1:]

    def _with_outside(self, inside: list[float], end: float) -> list[float]:
        out = self._outwards()
        return [-d for d in reversed(out)] + inside + [end + d for d in out]

    def mesh_x(self) -> list[float]:
        beams = roof_beam_lines(self) if self.roof_beams == "Y" else []
        beams += partial_lines(self, "x")
        inside = self._divided(sorted({*self.wall_lines_x(), *self.buttress_lines_x(), *beams}))
        return self._with_outside(inside, self.length)

    def mesh_y(self) -> list[float]:
        beams = roof_beam_lines(self) if self.roof_beams == "X" else []
        beams += partial_lines(self, "y")
        inside = self._divided(sorted({*self.wall_lines_y(), *self.buttress_lines_y(), *beams}))
        return self._with_outside(inside, self.width)

    def mesh_z(self) -> list[float]:
        """Levels from the bottom slab to the top: the liquid, backfill and ground water lines
        are among them."""
        stops = [0.0, self.wall_height]
        for level in (self.water_depth, self.backfill_height, self.groundwater_height):
            if _TOL < level < self.wall_height - _TOL and all(abs(level - s) > _TOL for s in stops):
                stops.append(level)
        return self._divided(sorted(stops))

    def shell_count(self) -> int:
        nx = math.ceil(self.length / self.mesh_size)
        ny = math.ceil(self.width / self.mesh_size)
        nz = len(self.mesh_z()) - 1
        walls = nz * ((self.cells_x + 1) * ny + (self.cells_y + 1) * nx)
        slabs = nx * ny * (2 if self.covered else 1)
        out = math.ceil(max(self.slab_reach, self.buttress_reach) / self.mesh_size)
        fins = 2 * (self.cells_x + self.cells_y) * out * nz if self.buttresses else 0
        if self.buttresses and self.buttress_spacing > 0.0:
            along = math.ceil(2.0 * (self.length + self.width) / self.buttress_spacing)
            fins += along * out * nz
        toe = 2 * out * (nx + ny + 2 * out) if self.slab_reach > 0.0 else 0
        partial = sum(math.ceil(p.length / self.mesh_size) for p in self.partial_partitions) * nz
        return walls + slabs + fins + toe + partial

    def cell_bounds(self, cell: int) -> tuple[float, float, float, float]:
        """``(x0, x1, y0, y1)`` of ``cell`` (from 0, along X first), from the origin."""
        xs, ys = self.wall_lines_x(), self.wall_lines_y()
        i, j = cell % self.cells_x, cell // self.cells_x
        return xs[i], xs[i + 1], ys[j], ys[j + 1]

    def capacity(self, metres: float) -> float:
        """Water volume between the centre lines of the walls, m³."""
        return self.length * self.width * self.water_depth * metres**3

    # ── what the planner reads (a circular tank answers the same) ─────
    def plan_area(self) -> float:
        """Between the centre lines of the outer walls, project units²."""
        return self.length * self.width

    def outer_area(self) -> float:
        """Inside the outer faces of the walls, or the edge of the slab beyond them,
        project units²."""
        out = max(self.wall_thickness / 2.0, self.slab_reach)
        return (self.length + 2.0 * out) * (self.width + 2.0 * out)

    def toe_area(self) -> float:
        """The bottom slab beyond the outer faces of the walls, project units²."""
        if self.slab_reach <= 0.0:
            return 0.0
        t = self.wall_thickness
        return self.outer_area() - (self.length + t) * (self.width + t)

    def buttress_count(self) -> int:
        return 2 * (len(self.buttress_lines_x()) + len(self.buttress_lines_y()))

    def areas(self) -> dict[str, float]:
        """Area of each group (walls, partitions, bottom, roof, buttresses), project units²."""
        r = self.slab_reach
        return {
            "walls": 2.0 * (self.length + self.width) * self.wall_height,
            "partitions": (
                (self.cells_x - 1) * self.width + (self.cells_y - 1) * self.length
            ) * self.wall_height + partial_area(self),
            "bottom": (self.length + 2.0 * r) * (self.width + 2.0 * r),
            "roof": self.plan_area() if self.covered else 0.0,
            "buttresses": self.buttress_count() * self.buttress_reach * self.wall_height,
        }  # fmt: skip

    def describe(self) -> str:
        text = (
            f"Concrete tank {format_number(self.length)} x {format_number(self.width)} x "
            f"{format_number(self.wall_height)}, {self.cells_x} x {self.cells_y} cell(s)"
        )
        if self.buttresses:
            text += (
                f", {self.buttress_count()} buttresses {format_number(self.buttress_thickness)}"
                f" x {format_number(self.buttress_projection)}"
            )
        if self.slab_projection > 0.0:
            text += f", slab projecting {format_number(self.slab_projection)}"
        return text

    def build(
        self,
        sections: Mapping[str, int],
        *,
        first_node_id: int = 1,
        first_element_id: int = 1,
        hold_horizontally: bool = True,
    ) -> ConcreteTank:
        return build_concrete_tank(
            self,
            sections,
            first_node_id=first_node_id,
            first_element_id=first_element_id,
            hold_horizontally=hold_horizontally,
        )


@dataclass(frozen=True)
class ConcreteTankLoads:
    """The materials, the ground and the loads (SI: MPa, kN/m³, kN/m², as labelled)."""

    fc: float = 28.0
    """Specified compressive strength f'c, MPa."""
    concrete_unit_weight: float = 24.0
    """kN/m³."""
    water_unit_weight: float = 9.81
    """γw of the liquid, kN/m³ (9.81 for water; more for a heavier liquid)."""
    subgrade_modulus: float = 20_000.0
    """Winkler modulus of the ground under the bottom slab, kN/m³."""
    allowable_bearing: float = 0.0
    """qa, kPa: when positive the modulus is Bowles' ``40 FS qa`` instead (:attr:`vertical_modulus`)."""
    bearing_safety_factor: float = 3.0
    """FS of ``qa`` in Bowles' estimate (the factor that took qa from the ultimate)."""
    compression_only: bool = False
    """The springs under the slab let go where it lifts: each combination becomes a
    Newton case of its own. Not with the earthquake (its SRSS does not superpose)."""
    roof_dead: float = 0.0
    """Superimposed dead load on the roof, kN/m²."""
    roof_live: float = 1.0
    """Live load on the roof, kN/m²."""
    soil_unit_weight: float = 18.0
    """γ of the backfill above the ground water, kN/m³."""
    saturated_unit_weight: float = 20.0
    """γsat of the backfill below the ground water, kN/m³."""
    at_rest_coefficient: float = 0.5
    """K0, the lateral earth pressure coefficient (at rest: the walls do not yield)."""
    surcharge: float = 0.0
    """Uniform load on the ground around the tank, kN/m²."""
    groundwater_unit_weight: float = 9.81
    """γw of the ground water, kN/m³."""
    flotation_safety_factor: float = 1.25
    """The least weight of the empty tank over the uplift. Not a value of ACI 350-20
    (it gives none); 1.25 is a usual one in practice."""
    seismic: ConcreteTankSeismic | None = None
    """The ACI 350.3-20 earthquake (phase T4); ``None``: no earthquake."""

    @property
    def vertical_modulus(self) -> float:
        """kN/m³: ``subgrade_modulus``, or from ``allowable_bearing`` when it is given."""
        if self.allowable_bearing > 0.0:
            return bowles_subgrade_modulus(self.allowable_bearing, self.bearing_safety_factor)
        return self.subgrade_modulus


def bowles_subgrade_modulus(qa: float, safety_factor: float = 3.0) -> float:
    """Bowles' estimate ``ks = 40 FS qa`` (kN/m³ for ``qa`` in kPa): the pressure
    ``FS qa`` (the ultimate) at a settlement of 25 mm. An estimate for when the
    geotechnical report gives no modulus."""
    return 40.0 * safety_factor * qa


@dataclass
class ConcreteTank:
    """The joints and shells of the tank."""

    nodes: list[Node]
    elements: list[Any]
    """Shells, and the roof beams (``ElasticBeamColumn``) when there are any."""
    members: dict[str, list[int]]
    """Group key -> element ids."""
    bottom: list[int]
    """Shells of the bottom slab."""
    cell_walls: dict[int, list[tuple[int, int]]]
    """Cell -> ``(shell id, +1 or -1)`` of the walls around it: the sign of a
    pressure along the shell's normal that pushes away from the cell."""
    cell_bottom: dict[int, list[int]]
    """Cell -> shells of the bottom slab under it."""
    outline: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]]
    """``(group, start, end)`` of the edges of every wall and slab, for a preview."""


@dataclass
class ConcreteTankSummary:
    """What the plan computed, for the wizard's last page and the notes."""

    capacity: float = 0.0
    """m³."""
    water_weight: float = 0.0
    """kN, every cell full."""
    concrete_weight: float = 0.0
    """kN, the shells' self weight."""
    ec: float = 0.0
    """MPa."""
    shells: int = 0
    seismic: TankSeismicSummary | None = None
    uplift: float = 0.0
    """kN, the ground water under the bottom slab (outer plan)."""
    empty_weight: float = 0.0
    """kN, the concrete, the roof dead load and the soil on the slab's projection:
    what holds the empty tank down."""
    toe_soil_weight: float = 0.0
    """kN, the backfill standing on the bottom slab beyond the walls."""
    flotation_required: float = 1.25
    """The safety factor the ratio is checked against."""

    @property
    def flotation_ratio(self) -> float:
        """Weight of the empty tank over the uplift (infinite without ground water)."""
        return self.empty_weight / self.uplift if self.uplift > 0.0 else math.inf

    @property
    def floats(self) -> bool:
        """Whether the empty tank falls short of the flotation safety factor."""
        return self.flotation_ratio < self.flotation_required - 1e-9


@dataclass
class ConcreteTankPlan:
    """The tank and what the project gains with it."""

    tank: ConcreteTank
    model: GeneratedModel
    summary: ConcreteTankSummary = field(default_factory=ConcreteTankSummary)


def build_concrete_tank(
    spec: ConcreteTankSpec,
    sections: Mapping[str, int],
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
    hold_horizontally: bool = True,
) -> ConcreteTank:
    """Joints and shells of ``spec`` (section id by :data:`CONCRETE_TANK_GROUPS` key)."""
    spec.check()
    ox, oy, oz = spec.origin
    xs, ys, zs = spec.mesh_x(), spec.mesh_y(), spec.mesh_z()
    walls_x = {_index(xs, x) for x in spec.wall_lines_x()}
    walls_y = {_index(ys, y) for y in spec.wall_lines_y()}
    # Inside the outer walls' centre lines, under the slab, out to the buttresses.
    ix0, ix1 = _index(xs, 0.0), _index(xs, spec.length)
    iy0, iy1 = _index(ys, 0.0), _index(ys, spec.width)
    reach = spec.slab_reach
    sx0, sx1 = _index(xs, -reach), _index(xs, spec.length + reach)
    sy0, sy1 = _index(ys, -reach), _index(ys, spec.width + reach)
    outer_x = {ix0, ix1}
    outer_y = {iy0, iy1}
    ids: dict[tuple[int, int, int], int] = {}
    nodes: list[Node] = []
    elements: list[Any] = []
    members: dict[str, list[int]] = {key: [] for key in CONCRETE_TANK_GROUPS}
    counter = {"node": first_node_id, "element": first_element_id}
    shell_side: dict[int, tuple[str, int, int, int]] = {}
    """Shell id -> (plane, index of its wall line, lower index, upper index along the wall)."""

    def node(i: int, j: int, k: int) -> int:
        key = (i, j, k)
        if key not in ids:
            ids[key] = counter["node"]
            counter["node"] += 1
            point = (portable(ox + xs[i]), portable(oy + ys[j]), portable(oz + zs[k]))
            nodes.append(Node(id=ids[key], coords=point, restraint=_FREE))
        return ids[key]

    def shell(group: str, corners: tuple[int, int, int, int]) -> int:
        element_id = counter["element"]
        counter["element"] += 1
        elements.append(
            ShellMITC4Element(id=element_id, nodes=corners, section_id=int(sections[group]))
        )
        members[group].append(element_id)
        return element_id

    cell_bottom: dict[int, list[int]] = {c: [] for c in range(spec.cells)}
    for j in range(sy0, sy1):
        for i in range(sx0, sx1):
            sid = shell(
                "bottom",
                (node(i, j, 0), node(i + 1, j, 0), node(i + 1, j + 1, 0), node(i, j + 1, 0)),
            )
            if ix0 <= i < ix1 and iy0 <= j < iy1:
                cell_bottom[
                    _cell_at(spec, (xs[i] + xs[i + 1]) / 2.0, (ys[j] + ys[j + 1]) / 2.0)
                ].append(sid)
    top = len(zs) - 1
    for i in sorted(walls_x):
        group = "walls" if i in outer_x else "partitions"
        for k in range(top):
            for j in range(iy0, iy1):
                # Normal +X: Y then Z.
                sid = shell(
                    group,
                    (node(i, j, k), node(i, j + 1, k), node(i, j + 1, k + 1), node(i, j, k + 1)),
                )
                shell_side[sid] = ("x", i, j, k)
    for j in sorted(walls_y):
        group = "walls" if j in outer_y else "partitions"
        for k in range(top):
            for i in range(ix0, ix1):
                # Normal +Y: Z then X.
                sid = shell(
                    group,
                    (node(i, j, k), node(i, j, k + 1), node(i + 1, j, k + 1), node(i + 1, j, k)),
                )
                shell_side[sid] = ("y", j, i, k)
    # Partial partitions: the same shells as a partition, no cell's wall (no liquid).
    for part in spec.partial_partitions:
        if part.axis == "x":
            i = _index(xs, part.position)
            for k in range(top):
                for j in range(_index(ys, part.start), _index(ys, part.end)):
                    shell(
                        "partitions",
                        (node(i, j, k), node(i, j + 1, k), node(i, j + 1, k + 1),
                         node(i, j, k + 1)),
                    )  # fmt: skip
        else:
            j = _index(ys, part.position)
            for k in range(top):
                for i in range(_index(xs, part.start), _index(xs, part.end)):
                    shell(
                        "partitions",
                        (node(i, j, k), node(i, j, k + 1), node(i + 1, j, k + 1),
                         node(i + 1, j, k)),
                    )  # fmt: skip
    if spec.buttresses:
        # Each a vertical plate square to its wall, from the wall's centre line out.
        bx0, bx1 = _index(xs, -spec.buttress_reach), _index(xs, spec.length + spec.buttress_reach)
        by0, by1 = _index(ys, -spec.buttress_reach), _index(ys, spec.width + spec.buttress_reach)
        for j in (_index(ys, y) for y in spec.buttress_lines_y()):
            for start, stop in ((bx0, ix0), (ix1, bx1)):
                for i in range(start, stop):
                    for k in range(top):
                        shell(
                            "buttresses",
                            (node(i, j, k), node(i, j, k + 1), node(i + 1, j, k + 1),
                             node(i + 1, j, k)),
                        )  # fmt: skip
        for i in (_index(xs, x) for x in spec.buttress_lines_x()):
            for start, stop in ((by0, iy0), (iy1, by1)):
                for j in range(start, stop):
                    for k in range(top):
                        shell(
                            "buttresses",
                            (node(i, j, k), node(i, j + 1, k), node(i, j + 1, k + 1),
                             node(i, j, k + 1)),
                        )  # fmt: skip
    if spec.covered:
        for j in range(iy0, iy1):
            for i in range(ix0, ix1):
                shell(
                    "roof",
                    (
                        node(i, j, top),
                        node(i + 1, j, top),
                        node(i + 1, j + 1, top),
                        node(i, j + 1, top),
                    ),
                )
        # Beams under the roof: their axis at their centroid, below the slab's middle.
        drop = (spec.roof_beam_depth - spec.roof_thickness) / 2.0
        for line in roof_beam_lines(spec):
            if spec.roof_beams == "X":
                j = _index(ys, line)
                pairs = [((i, j), (i + 1, j)) for i in range(ix0, ix1)]
            else:
                i = _index(xs, line)
                pairs = [((i, j), (i, j + 1)) for j in range(iy0, iy1)]
            for head, tail in pairs:
                element_id = counter["element"]
                counter["element"] += 1
                elements.append(
                    roof_beam_element(
                        element_id,
                        (node(*head, top), node(*tail, top)),
                        int(sections["roof_beams"]),
                        drop,
                    )
                )
                members["roof_beams"].append(element_id)

    cell_walls: dict[int, list[tuple[int, int]]] = {c: [] for c in range(spec.cells)}
    for sid, (plane, line, along, _k) in shell_side.items():
        if plane == "x":
            wall, mid = xs[line], (ys[along] + ys[along + 1]) / 2.0
        else:
            wall, mid = ys[line], (xs[along] + xs[along + 1]) / 2.0
        for cell in range(spec.cells):
            x0, x1, y0, y1 = spec.cell_bounds(cell)
            lo, hi, a, b = (x0, x1, y0, y1) if plane == "x" else (y0, y1, x0, x1)
            if not a - _TOL < mid < b + _TOL:
                continue
            if abs(wall - hi) < _TOL:
                cell_walls[cell].append((sid, 1))
            elif abs(wall - lo) < _TOL:
                cell_walls[cell].append((sid, -1))

    # Without them (an earthquake), horizontal springs under the slab hold the tank.
    held = {node(ix0, iy0, 0): _HOLD_XY, node(ix1, iy0, 0): _HOLD_Y}
    for k, n in enumerate(nodes):
        if hold_horizontally and n.id in held:
            nodes[k] = n.model_copy(update={"restraint": held[n.id]})

    return ConcreteTank(
        nodes=nodes,
        elements=elements,
        members=members,
        bottom=list(members["bottom"]),
        cell_walls=cell_walls,
        cell_bottom=cell_bottom,
        outline=tank_outline(spec),
    )


def partition_positions(text: str) -> tuple[float, ...]:
    """The partition positions written as ``"3.1 6.2"`` or ``"3,1; 6,2"``: separated by
    spaces or ``;``, a comma read as the decimal point (a trailing one ignored)."""
    out = []
    for token in text.replace(";", " ").split():
        token = token.rstrip(",")
        if not token:
            continue
        try:
            out.append(float(token.replace(",", ".")))
        except ValueError:
            raise ConcreteTankError(
                f"'{token}' is not a partition position: write numbers separated by spaces."
            ) from None
    return tuple(out)


def _index(values: list[float], value: float) -> int:
    return min(range(len(values)), key=lambda k: abs(values[k] - value))


def _cell_at(spec: ConcreteTankSpec, x: float, y: float) -> int:
    xs, ys = spec.wall_lines_x(), spec.wall_lines_y()
    i = min(bisect.bisect_right(xs, x) - 1, spec.cells_x - 1)
    j = min(bisect.bisect_right(ys, y) - 1, spec.cells_y - 1)
    return max(j, 0) * spec.cells_x + max(i, 0)


def tank_outline(
    spec: ConcreteTankSpec | CircularTankSpec,
) -> list[tuple[str, tuple[float, float, float], tuple[float, float, float]]]:
    """``(group, start, end)`` of the edges of every wall and slab of ``spec``."""
    if not isinstance(spec, ConcreteTankSpec):
        from opensees_studio.core.tanks.circular import circular_outline

        return circular_outline(spec)
    ox, oy, oz = spec.origin
    h = spec.wall_height
    lines: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]] = []

    def p(x: float, y: float, z: float) -> tuple[float, float, float]:
        return (ox + x, oy + y, oz + z)

    xs, ys = spec.wall_lines_x(), spec.wall_lines_y()
    corners = [(0.0, 0.0), (spec.length, 0.0), (spec.length, spec.width), (0.0, spec.width)]
    for (xa, ya), (xb, yb) in zip(corners, corners[1:] + corners[:1], strict=True):
        lines.append(("bottom", p(xa, ya, 0.0), p(xb, yb, 0.0)))
        lines.append(("roof" if spec.covered else "walls", p(xa, ya, h), p(xb, yb, h)))
        lines.append(("walls", p(xa, ya, 0.0), p(xa, ya, h)))
    for x in xs[1:-1]:
        for z in (0.0, h):
            lines.append(("partitions", p(x, 0.0, z), p(x, spec.width, z)))
    for y in ys[1:-1]:
        for z in (0.0, h):
            lines.append(("partitions", p(0.0, y, z), p(spec.length, y, z)))
    for part in spec.partial_partitions:
        c, a, b = part.position, part.start, part.end
        ends = ((c, a), (c, b)) if part.axis == "x" else ((a, c), (b, c))
        for z in (0.0, h):
            lines.append(("partitions", p(*ends[0], z), p(*ends[1], z)))
        for end in ends:
            lines.append(("partitions", p(*end, 0.0), p(*end, h)))
    if spec.covered:
        for c in roof_beam_lines(spec):
            if spec.roof_beams == "X":
                lines.append(("roof_beams", p(0.0, c, h), p(spec.length, c, h)))
            else:
                lines.append(("roof_beams", p(c, 0.0, h), p(c, spec.width, h)))
    r = spec.slab_reach
    if r > 0.0:
        toe = [
            (-r, -r),
            (spec.length + r, -r),
            (spec.length + r, spec.width + r),
            (-r, spec.width + r),
        ]
        for (xa, ya), (xb, yb) in zip(toe, toe[1:] + toe[:1], strict=True):
            lines.append(("bottom", p(xa, ya, 0.0), p(xb, yb, 0.0)))
    e = spec.buttress_reach
    fins = [((0.0, y), (-e, y)) for y in spec.buttress_lines_y()]
    fins += [((spec.length, y), (spec.length + e, y)) for y in spec.buttress_lines_y()]
    fins += [((x, 0.0), (x, -e)) for x in spec.buttress_lines_x()]
    fins += [((x, spec.width), (x, spec.width + e)) for x in spec.buttress_lines_x()]
    for (xa, ya), (xb, yb) in fins:
        for z in (0.0, h):
            lines.append(("buttresses", p(xa, ya, z), p(xb, yb, z)))
        lines.append(("buttresses", p(xb, yb, 0.0), p(xb, yb, h)))
    return lines


def _plate_section(
    project: Project, section_id: int, name: str, thickness: float, loads: ConcreteTankLoads
) -> Any:
    from opensees_studio.core.sections import ElasticMembranePlateSection
    from opensees_studio.core.units import stress_scale

    units = project.meta.units
    millimetres = thickness * length_scale(units, UnitSystem.SI_M_N) * 1000.0
    e = concrete_modulus_mpa(loads.fc) * 1e6 * stress_scale(UnitSystem.SI_M_N, units)
    gamma = pressure_from_kpa(loads.concrete_unit_weight, units) / length_from_metres(units)
    return ElasticMembranePlateSection(
        id=section_id,
        name=f"{name} {format_number(millimetres)} mm",
        E=portable(e),
        nu=CONCRETE_POISSON,
        h=portable(thickness),
        unit_weight=portable(gamma),
    )


def plan_concrete_tank(
    project: Project,
    spec: ConcreteTankSpec | CircularTankSpec,
    *,
    loads: ConcreteTankLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> ConcreteTankPlan:
    """Plan ``spec`` for ``project`` without changing it.

    Raises:
        ConcreteTankError: when the project is not a 3D model with six DOFs per
            joint or the numbers do not describe a tank.
    """
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.joint_patterns import JointPattern
    from opensees_studio.core.loads import SurfaceLoad
    from opensees_studio.core.member_groups import section_groups
    from opensees_studio.core.support_springs import AreaSpring
    from opensees_studio.core.towers.plan import add_planned_case, dead_pattern, unique_names

    if (project.ndm, project.ndf) != (3, 6):
        raise ConcreteTankError(
            "A concrete tank needs a 3D model with shells (ndm = 3, ndf = 6); this project "
            f"is ndm = {project.ndm}, ndf = {project.ndf}."
        )
    spec.check()
    loads = loads or ConcreteTankLoads()
    if loads.concrete_unit_weight < 0.0 or loads.water_unit_weight <= 0.0:
        raise ConcreteTankError("The unit weights must be positive.")
    if loads.flotation_safety_factor <= 0.0:
        raise ConcreteTankError("The flotation safety factor must be positive.")
    if loads.compression_only and loads.seismic is not None:
        raise ConcreteTankError(
            "Compression-only springs make every combination a nonlinear case of its own, "
            "which the earthquake's square-root combinations cannot be: use linear springs "
            "and the soil check of Design → Concrete Tank Reinforcement."
        )
    if loads.allowable_bearing < 0.0 or loads.bearing_safety_factor <= 0.0:
        raise ConcreteTankError("qa cannot be negative and its safety factor must be positive.")
    if loads.vertical_modulus <= 0.0:
        raise ConcreteTankError("The subgrade modulus must be positive.")
    if loads.roof_dead < 0.0 or loads.roof_live < 0.0:
        raise ConcreteTankError("The roof loads cannot be negative.")
    if spec.backfill_height > 0.0 and (
        min(loads.soil_unit_weight, loads.at_rest_coefficient, loads.surcharge) < 0.0
        or loads.saturated_unit_weight < loads.groundwater_unit_weight
        or loads.groundwater_unit_weight <= 0.0
    ):
        raise ConcreteTankError(
            "The soil needs non-negative unit weight, K0 and surcharge, and a saturated unit "
            "weight no less than that of the ground water."
        )
    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    scratch = project.model_copy(deep=True)
    thickness = {
        "walls": spec.wall_thickness,
        "partitions": spec.partition_thickness,
        "bottom": spec.bottom_thickness,
        "roof": spec.roof_thickness,
        "buttresses": getattr(spec, "buttress_thickness", 0.0),
    }
    partitioned = spec.cells > 1 or bool(getattr(spec, "partial_partitions", ()))
    wanted = ["walls", "bottom"] + (["partitions"] if partitioned else [])
    wanted += ["roof"] if spec.covered else []
    wanted += ["buttresses"] if getattr(spec, "buttresses", False) else []
    beams = bool(getattr(spec, "roof_beams", ""))
    names = {**CONCRETE_TANK_GROUPS, **(group_names or {})}
    section_ids: dict[str, int] = {}
    new_sections: list[Any] = []
    for key in CONCRETE_TANK_GROUPS:
        if key == "roof_beams" and beams and isinstance(spec, ConcreteTankSpec):
            section = roof_beam_section(project, scratch.next_section_id(), names[key], spec, loads)
        elif key not in wanted:
            continue
        else:
            section = _plate_section(
                project, scratch.next_section_id(), names[key], thickness[key], loads
            )
        scratch.sections.append(section)
        new_sections.append(section)
        section_ids[key] = section.id
    tank = spec.build(
        section_ids,
        first_node_id=project.next_node_id(),
        first_element_id=project.next_element_id(),
        hold_horizontally=loads.seismic is None,
    )
    model = GeneratedModel(
        sections=new_sections, nodes=tank.nodes, elements=tank.elements, workspace="tank"
    )
    scratch.nodes.extend(tank.nodes)
    scratch.elements.extend(tank.elements)
    groups = section_groups(
        {k: v for k, v in tank.members.items() if v},
        elements=tank.elements,
        sections=[],
        names=names,
        colours=CONCRETE_TANK_GROUP_COLOURS,
        taken={g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    scratch.groups.extend(groups)
    model.groups.extend(groups)

    ks = pressure_from_kpa(loads.vertical_modulus, units) / length_from_metres(units)
    model.area_springs = [
        AreaSpring(
            element_id=e,
            stiffness=portable(ks),
            direction="Z",
            side="negative",
            behaviour="compression" if loads.compression_only else "both",
        )
        for e in tank.bottom
    ]
    if loads.seismic is not None:
        kh = loads.seismic.horizontal_subgrade_modulus or loads.vertical_modulus
        if kh <= 0.0:
            raise ConcreteTankError("The horizontal subgrade modulus must be positive.")
        kh_model = portable(pressure_from_kpa(kh, units) / length_from_metres(units))
        model.area_springs += [
            AreaSpring(element_id=e, stiffness=kh_model, direction=axis, side="negative")
            for axis in ("X", "Y")
            for e in tank.bottom
        ]

    summary = ConcreteTankSummary(
        capacity=spec.capacity(metres),
        ec=concrete_modulus_mpa(loads.fc),
        shells=len(tank.elements) - len(tank.members["roof_beams"]),
    )
    summary.water_weight = summary.capacity * loads.water_unit_weight
    area = spec.areas()
    summary.concrete_weight = sum(
        area[k] * thickness[k] * metres**3 * loads.concrete_unit_weight for k in wanted
    )
    if beams and isinstance(spec, ConcreteTankSpec):
        stems = roof_beam_length(spec) * stem_area(spec) * metres**3
        summary.concrete_weight += stems * loads.concrete_unit_weight
    plan = ConcreteTankPlan(tank=tank, model=model, summary=summary)

    dead = dead_pattern(project, scratch, model)
    roof = tank.members["roof"]
    if roof and loads.roof_dead > 0.0:
        q = -portable(pressure_from_kpa(loads.roof_dead, units))
        model.pattern_loads.append(
            (
                dead.id,
                "surface_loads",
                [SurfaceLoad(element_id=e, value=q, direction="Z") for e in roof],
            )
        )
    toe = _toe_soil(spec, loads, tank, units)
    if toe:
        summary.toe_soil_weight = sum(w for _e, w in toe.values())
        model.pattern_loads.append(
            (
                dead.id,
                "surface_loads",
                [
                    SurfaceLoad(element_id=e, value=-q, direction="Z")
                    for e, (q, _w) in sorted(toe.items())
                ],
            )
        )
    water_bases = ["WATER"] if spec.cells == 1 else [f"WATER C{c + 1}" for c in range(spec.cells)]
    bases = list(water_bases)
    if roof and loads.roof_live > 0.0:
        bases.append("LIVE ROOF")
    soil_bases = (["SOIL"] if spec.backfill_height > 0.0 else []) + (
        ["GROUND WATER"] if spec.groundwater_height > 0.0 else []
    )
    bases += soil_bases
    if loads.seismic is not None:
        from opensees_studio.core.tanks.concrete_seismic import seismic_case_names

        bases += seismic_case_names(spec.backfill_height > 0.0)
    case_names = unique_names(scratch, bases)
    series, patterns, cases = make_load_cases(scratch, case_names)
    by_base: dict[str, tuple[int, int]] = {}
    for base, one_series, pattern, case in zip(bases, series, patterns, cases, strict=True):
        add_planned_case(scratch, model, one_series, pattern, case)
        by_base[base] = (pattern.id, case.id)

    depth = JointPattern(
        id=scratch.next_joint_pattern_id(),
        name=_unique_pattern_name(project, "Water depth"),
        values={
            n.id: portable(spec.water_depth - (n.coords[2] - spec.origin[2]))
            for n in tank.nodes
            if n.coords[2] - spec.origin[2] < spec.water_depth - _TOL
        },
    )
    model.joint_patterns.append(depth)
    gamma_w = portable(
        pressure_from_kpa(loads.water_unit_weight, units) / length_from_metres(units)
    )
    for cell, base in enumerate(water_bases):
        items = [
            SurfaceLoad(element_id=e, value=-gamma_w, direction="Z", joint_pattern_id=depth.id)
            for e in tank.cell_bottom[cell]
        ]
        items += [
            SurfaceLoad(
                element_id=e, value=sign * gamma_w, direction="normal", joint_pattern_id=depth.id
            )
            for e, sign in tank.cell_walls[cell]
        ]
        model.pattern_loads.append((by_base[base][0], "surface_loads", items))
    if "LIVE ROOF" in by_base:
        q = -portable(pressure_from_kpa(loads.roof_live, units))
        model.pattern_loads.append(
            (
                by_base["LIVE ROOF"][0],
                "surface_loads",
                [SurfaceLoad(element_id=e, value=q, direction="Z") for e in roof],
            )
        )

    if soil_bases:
        _add_ground_loads(spec, loads, units, tank, scratch, model, by_base, summary)
    if loads.seismic is not None:
        from opensees_studio.core.tanks.concrete_seismic import (
            plan_circular_seismic,
            plan_tank_seismic,
        )

        by_group_thickness = {
            e: thickness[key]
            for key, members in tank.members.items()
            if key in thickness
            for e in members
        }
        plan_seismic = (
            plan_tank_seismic if isinstance(spec, ConcreteTankSpec) else plan_circular_seismic
        )
        summary.seismic = plan_seismic(
            spec,  # type: ignore[arg-type]
            loads,
            loads.seismic,
            units,
            tank,
            scratch,
            model,
            {name: by_base[name][0] for name in by_base},
            by_group_thickness,
        )

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead.id in getattr(c, "pattern_ids", ())
    ]
    used = {c.name for c in project.combinations}
    next_id = scratch.next_combination_id()

    def combine(name: str, dead: float, parts: list[tuple[float, list[str]]]) -> None:
        if name in used:
            return
        terms = [CombinationTerm(ref_id=i, factor=dead) for i in dead_cases]
        terms += [
            CombinationTerm(ref_id=by_base[b][1], factor=factor)
            for factor, names in parts
            for b in names
        ]
        model.combinations.append(
            LoadCombination(id=next_id + len(model.combinations), name=name, terms=terms)
        )

    # ACI 350-20 9.2.1: Eq. (9-1), and (9-3) with L = 0 and W = 0, each with the
    # tank full and empty (9.2.1(e)); (9-2) never exceeds them when only D, F
    # and Lr act. Each service combination is the unfactored one of a factored
    # combination, for the durability check of 9.2.6 (R9.2.6).
    combine("D + F (service)", 1.0, [(1.0, water_bases)])
    combine("D (service)", 1.0, [])
    combine("1.4(D + F)", 1.4, [(1.4, water_bases)])
    combine("1.4D", 1.4, [])
    if "LIVE ROOF" in by_base:
        combine("D + F + Lr (service)", 1.0, [(1.0, water_bases), (1.0, ["LIVE ROOF"])])
        combine("D + Lr (service)", 1.0, [(1.0, ["LIVE ROOF"])])
        combine("1.2(D + F) + 1.6Lr", 1.2, [(1.2, water_bases), (1.6, ["LIVE ROOF"])])
        combine("1.2D + 1.6Lr", 1.2, [(1.6, ["LIVE ROOF"])])
    if soil_bases:
        # Eq. (9-2) with L = 0, (9-6) and (9-7) with W = 0 and E = 0, the tank full
        # and empty; 9.2.1(d): 0.6H where H reduces the effect of F (the full tank).
        full, h = water_bases, soil_bases
        combine("D + F + H (service)", 1.0, [(1.0, full), (1.0, h)])
        combine("D + H (service)", 1.0, [(1.0, h)])
        combine("1.2(D + F) + 1.6H", 1.2, [(1.2, full), (1.6, h)])
        combine("1.2(D + F) + 0.6H", 1.2, [(1.2, full), (0.6, h)])
        combine("1.2D + 1.6H", 1.2, [(1.6, h)])
        combine("0.9D + 1.2F + 1.6H", 0.9, [(1.2, full), (1.6, h)])
        combine("0.9D + 1.6H", 0.9, [(1.6, h)])
        if "LIVE ROOF" in by_base:
            lr = ["LIVE ROOF"]
            combine("D + F + H + Lr (service)", 1.0, [(1.0, full), (1.0, h), (1.0, lr)])
            combine("D + H + Lr (service)", 1.0, [(1.0, h), (1.0, lr)])
            combine("1.2(D + F) + 1.6H + 0.5Lr", 1.2, [(1.2, full), (1.6, h), (0.5, lr)])
            combine("1.2(D + F) + 0.6H + 0.5Lr", 1.2, [(1.2, full), (0.6, h), (0.5, lr)])
            combine("1.2D + 1.6H + 0.5Lr", 1.2, [(1.6, h), (0.5, lr)])
    if summary.seismic is not None:
        from opensees_studio.core.tanks.concrete_seismic import seismic_combinations

        seismic_combinations(
            model,
            next_id,
            used,
            dead=dead_cases,
            water=[by_base[b][1] for b in water_bases],
            cases={name: by_base[name][1] for name in by_base},
            soil=[by_base[b][1] for b in soil_bases],
            vertical_acceleration=summary.seismic.forces["X"].vertical_acceleration,
        )
    # Phase T3: some cells full and the others empty (the partitions bend).
    for label, cells in fill_patterns(spec):
        some = [water_bases[c] for c in cells]
        f = f"F[{label}]"
        combine(f"D + {f} (service)", 1.0, [(1.0, some)])
        combine(f"1.4(D + {f})", 1.4, [(1.4, some)])
        if "LIVE ROOF" in by_base:
            lr = ["LIVE ROOF"]
            combine(f"D + {f} + Lr (service)", 1.0, [(1.0, some), (1.0, lr)])
            combine(f"1.2(D + {f}) + 1.6Lr", 1.2, [(1.2, some), (1.6, lr)])
        if soil_bases:
            h = soil_bases
            combine(f"D + {f} + H (service)", 1.0, [(1.0, some), (1.0, h)])
            combine(f"1.2(D + {f}) + 1.6H", 1.2, [(1.2, some), (1.6, h)])
            combine(f"1.2(D + {f}) + 0.6H", 1.2, [(1.2, some), (0.6, h)])
            combine(f"0.9D + 1.2{f} + 1.6H", 0.9, [(1.2, some), (1.6, h)])

    model.notes.append(
        f"{spec.describe()}, {format_number(summary.capacity)} m³: {len(tank.elements)} shells "
        f"(ShellMITC4, mesh {format_number(spec.mesh_size)}), Ec = "
        f"{format_number(summary.ec)} MPa (ACI 318-19 19.2.2.1), bottom on springs of "
        f"{format_number(loads.vertical_modulus)} kN/m³"
        + (
            f" (Bowles: 40 x {format_number(loads.bearing_safety_factor)} x qa "
            f"{format_number(loads.allowable_bearing)} kPa)."
            if loads.allowable_bearing > 0.0
            else "."
        )
    )
    model.notes.append(
        "Combinations of ACI 350-20 9.2.1 (tank full and empty) and their service ones for "
        "the durability of 9.2.6: Design → Concrete Tank Reinforcement."
        + ("" if summary.seismic is not None else " No earthquake (ACI 350.3) was asked for.")
    )
    if loads.compression_only:
        _analyse_each_combination(scratch, model, by_base, summary, dead_cases, spec.cells)
    if summary.uplift > 0.0:
        model.notes.append(
            f"Flotation, tank empty: weight {format_number(summary.empty_weight)} kN "
            f"against an uplift of {format_number(summary.uplift)} kN, ratio "
            f"{format_number(summary.flotation_ratio)}, required "
            f"{format_number(summary.flotation_required)}: "
            + ("NOT ENOUGH." if summary.floats else "OK.")
        )
    return plan


#: Above this many cells only the two checkerboards are generated, not one per cell.
MAX_CELLS_ONE_BY_ONE = 12


def fill_patterns(spec: ConcreteTankSpec | CircularTankSpec) -> list[tuple[str, list[int]]]:
    """``(label, full cells)`` of the partial fillings of a tank of several cells.

    Each cell full alone, each cell empty alone (the others full), and the two
    checkerboards; never every cell full or every cell empty (those are the
    plain combinations), and no filling twice. Cells count from 0, labelled
    ``C1`` … as their cases. Up to :data:`MAX_CELLS_ONE_BY_ONE` cells; above it,
    the checkerboards only.
    """
    n = spec.cells
    if n < 2:
        return []
    every = set(range(n))
    candidates: list[set[int]] = []
    if n <= MAX_CELLS_ONE_BY_ONE:
        candidates += [{c} for c in range(n)]
        candidates += [every - {c} for c in range(n)]
    for parity in (0, 1):
        candidates.append(
            {c for c in range(n) if (c % spec.cells_x + c // spec.cells_x) % 2 == parity}
        )
    out: list[tuple[str, list[int]]] = []
    seen: set[frozenset[int]] = set()
    for cells in candidates:
        key = frozenset(cells)
        if not cells or key == every or key in seen:
            continue
        seen.add(key)
        ordered = sorted(cells)
        out.append(("+".join(f"C{c + 1}" for c in ordered), ordered))
    return out


def ground_pressures(
    spec: ConcreteTankSpec | CircularTankSpec,
    loads: ConcreteTankLoads,
    height: float,
    metres: float = 1.0,
) -> tuple[float, float]:
    """``(soil, water)`` horizontal pressure (kPa) on the outer walls at ``height`` (m)
    above the middle of the bottom slab; ``metres`` is one length unit of ``spec`` in m.

    The soil: ``K0`` times the effective vertical stress plus the surcharge
    (``γ`` above the ground water, ``γsat - γw`` below it); the water:
    ``γw`` times the depth below the ground water level.
    """
    hb, hw = spec.backfill_height * metres, spec.groundwater_height * metres
    if height > hb + 1e-9:
        return 0.0, 0.0
    above = hb - max(height, hw)
    below = max(hw - height, 0.0)
    effective = (
        loads.soil_unit_weight * above
        + (loads.saturated_unit_weight - loads.groundwater_unit_weight) * below
    )
    soil = loads.at_rest_coefficient * (effective + loads.surcharge)
    return soil, loads.groundwater_unit_weight * below


def _add_ground_loads(
    spec: ConcreteTankSpec | CircularTankSpec,
    loads: ConcreteTankLoads,
    units: UnitSystem,
    tank: ConcreteTank,
    scratch: Project,
    model: GeneratedModel,
    by_base: dict[str, tuple[int, int]],
    summary: ConcreteTankSummary,
) -> None:
    """``SOIL`` and ``GROUND WATER`` (role H): pressures on the outer walls pushing in,
    each a joint pattern of the pressure at every joint, and the uplift on the slab."""
    from opensees_studio.core.joint_patterns import JointPattern
    from opensees_studio.core.loads import SurfaceLoad

    metres = length_scale(units, UnitSystem.SI_M_N)
    perimeter = set(tank.members["walls"])
    outward = {e: sign for walls in tank.cell_walls.values() for e, sign in walls if e in perimeter}
    elevation = {n.id: n.coords[2] for n in tank.nodes}
    tops = {e.id: max(elevation[n] for n in e.nodes) for e in tank.elements if e.id in outward}
    for index, base in enumerate(("SOIL", "GROUND WATER")):
        if base not in by_base:
            continue
        level = spec.backfill_height if base == "SOIL" else spec.groundwater_height
        values: dict[int, float] = {}
        for n in tank.nodes:
            z = (n.coords[2] - spec.origin[2]) * metres
            p = ground_pressures(spec, loads, z, metres)[index]
            if p > 0.0:
                values[n.id] = portable(pressure_from_kpa(p, units))
        pattern = JointPattern(
            id=scratch.next_joint_pattern_id() + len(model.joint_patterns),
            name=_unique_pattern_name(
                scratch, "Soil pressure" if base == "SOIL" else "Ground water pressure"
            ),
            values=values,
        )
        model.joint_patterns.append(pattern)
        items = [
            SurfaceLoad(
                element_id=e, value=-float(sign), direction="normal", joint_pattern_id=pattern.id
            )
            for e, sign in sorted(outward.items())
            # Only below the ground (or the water): a surcharge's pressure stops
            # there, and a joint on that line would carry it into the shell above.
            if tops[e] <= (spec.origin[2] + level) + 1e-9
        ]
        if base == "GROUND WATER":
            # At the underside of the slab, half its thickness below its middle.
            head = (spec.groundwater_height + spec.bottom_thickness / 2.0) * metres
            uplift = loads.groundwater_unit_weight * head
            items += [
                SurfaceLoad(
                    element_id=e, value=portable(pressure_from_kpa(uplift, units)), direction="Z"
                )
                for e in tank.bottom
            ]
            summary.uplift = uplift * spec.outer_area() * metres**2
            roof = loads.roof_dead * spec.plan_area() * metres**2 if spec.covered else 0.0
            summary.empty_weight = summary.concrete_weight + roof + summary.toe_soil_weight
            summary.flotation_required = loads.flotation_safety_factor
        model.pattern_loads.append((by_base[base][0], "surface_loads", items))


def _analyse_each_combination(
    scratch: Project,
    model: GeneratedModel,
    by_base: dict[str, tuple[int, int]],
    summary: ConcreteTankSummary,
    dead_cases: list[int],
    cells: int,
) -> None:
    """Compression-only springs: each combination a Newton case of its own.

    SOIL and GROUND WATER alone push nothing down, so the slab would float off
    its springs: their cases go (their patterns stay, in the combinations'
    cases). A combination whose factored uplift exceeds its factored weight has
    no equilibrium on such springs either: it is left out and named.
    """
    from opensees_studio.core.combination_cases import analysed_combinations

    water = {by_base[b][1] for b in by_base if b.startswith("WATER")}
    uplift_case = by_base.get("GROUND WATER", (0, 0))[1]
    dead = set(dead_cases)
    roof = summary.empty_weight - summary.concrete_weight - summary.toe_soil_weight
    weight = summary.concrete_weight + summary.toe_soil_weight + max(roof, 0.0)
    kept: list[Any] = []
    floating: list[Any] = []
    for combo in model.combinations:
        down = sum(t.factor for t in combo.terms if t.ref_id in dead) * weight
        down += sum(t.factor for t in combo.terms if t.ref_id in water) * (
            summary.water_weight / cells
        )
        up = sum(t.factor for t in combo.terms if t.ref_id == uplift_case) * summary.uplift
        (floating if up > down else kept).append(combo)
    analysed = analysed_combinations(
        scratch.analyses, kept, first_case_id=scratch.next_analysis_id()
    )
    model.cases.extend(analysed.cases)
    model.combinations = analysed.combinations
    model.notes.extend(analysed.notes)
    alone = {by_base[b][1] for b in ("SOIL", "GROUND WATER") if b in by_base}
    model.cases = [c for c in model.cases if c.id not in alone]
    model.notes.append(
        "Compression-only springs under the slab: each combination is a Newton case of its "
        "own (Comb: …), so the slab may lift where the load does."
        + (
            " SOIL and GROUND WATER have no case alone (they would float the slab); their "
            "patterns act in the combinations."
            if alone
            else ""
        )
    )
    if floating:
        model.notes.append(
            "Left out, the factored uplift exceeds the factored weight (the tank floats, no "
            "equilibrium on compression-only springs): " + ", ".join(c.name for c in floating) + "."
        )


def _toe_soil(
    spec: ConcreteTankSpec | CircularTankSpec,
    loads: ConcreteTankLoads,
    tank: ConcreteTank,
    units: UnitSystem,
) -> dict[int, tuple[float, float]]:
    """The backfill's weight on the bottom slab beyond the outer faces of the walls:
    shell id -> (pressure in project units, weight in kN). Dead load (ACI 350-20
    counts the soil's weight in D): ``γ`` above the ground water, ``γsat`` below
    it, from the top of the slab to the top of the backfill."""
    if not isinstance(spec, ConcreteTankSpec) or spec.slab_reach <= 0.0:
        return {}
    metres = length_scale(units, UnitSystem.SI_M_N)
    top = spec.bottom_thickness / 2.0
    hb, hw = spec.backfill_height, spec.groundwater_height
    if hb <= top:
        return {}
    wet = max(hw - top, 0.0)
    q = (loads.soil_unit_weight * (hb - max(hw, top)) + loads.saturated_unit_weight * wet) * metres
    coords = {n.id: n.coords for n in tank.nodes}
    elements = {e.id: e for e in tank.elements}
    half = spec.wall_thickness / 2.0
    ox, oy, _oz = spec.origin
    out: dict[int, tuple[float, float]] = {}
    for e in tank.bottom:
        nodes = [coords[n] for n in elements[e].nodes]
        cx = sum(c[0] for c in nodes) / 4.0 - ox
        cy = sum(c[1] for c in nodes) / 4.0 - oy
        if -half < cx < spec.length + half and -half < cy < spec.width + half:
            continue
        xs = [c[0] for c in nodes]
        ys = [c[1] for c in nodes]
        area = (max(xs) - min(xs)) * (max(ys) - min(ys)) * metres**2
        out[e] = (portable(pressure_from_kpa(q, units)), q * area)
    return out


def length_from_metres(units: UnitSystem) -> float:
    """One metre in the length of ``units``."""
    return length_scale(UnitSystem.SI_M_N, units)


def _unique_pattern_name(project: Project, base: str) -> str:
    taken = {p.name for p in project.joint_patterns}
    name, k = base, 2
    while name in taken:
        name, k = f"{base} ({k})", k + 1
    return name


__all__ = [
    "CONCRETE_TANK_GROUPS",
    "CONCRETE_TANK_GROUP_COLOURS",
    "ConcreteTank",
    "ConcreteTankError",
    "ConcreteTankLoads",
    "ConcreteTankPlan",
    "ConcreteTankSpec",
    "ConcreteTankSummary",
    "bowles_subgrade_modulus",
    "build_concrete_tank",
    "concrete_modulus_mpa",
    "fill_patterns",
    "ground_pressures",
    "partition_positions",
    "plan_concrete_tank",
    "tank_outline",
]
