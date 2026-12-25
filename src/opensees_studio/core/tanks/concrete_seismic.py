"""The ACI 350.3-20 earthquake of a planned rectangular concrete tank (phase T4).

:func:`plan_tank_seismic` adds to what :func:`~opensees_studio.core.tanks.concrete.plan_concrete_tank`
plans, for an earthquake along X and one along Y (each cell its own body of
liquid, ``L`` and ``B`` its inside length and width, every cell full):

* ``EQ X IMPULSIVE``: the walls' own inertia ``Ci I ε / Ri`` times their weight
  per area, as a load along X on every wall (across and along the earthquake),
  the roof's ``Ci I / Ri`` times its weight per area, and on the walls across
  the earthquake of each cell half the impulsive force ``Pi`` with the linear
  distribution of R5.3.1, spread over the cell's wall between centre lines (joint pattern
  ``EQ X impulsive pressure``), all pushing along +X;
* ``EQ X CONVECTIVE``: half ``Pc`` on the same walls the same way;
* ``EQ V`` (a combination): the vertical acceleration of 4.1.4.2, ``üv`` times
  the liquid of every cell;
* ``EQ X`` (a combination): the square root of the sum of the squares of the
  three (5.3.2), a ± peak;
* the strength combinations of ACI 350-20 9.2.1 with E: ``1.2(D + F) + 1.0EX``
  (Eq. 9-5, no L, no S) and ``0.9D + 1.2F + 1.0EX`` (Eq. 9-7), with ``+ 1.6H``
  (and ``0.6H`` where it reduces) when there is soil. 9.2.7 takes ``Sd = 1``
  for them, so they have no service combination.

With backfill (Chapter 8), per direction three more cases:

* ``EQ +X EARTH`` and ``EQ -X EARTH``: the earthquake-induced earth pressure
  of R8.1 (and the increment of the ground water) on the outer wall across
  the earthquake at the lower and at the upper end of X, pushing inwards;
  only one side at a time, since the earthquake that pushes the soil against
  one wall pulls it from the other;
* ``EQ X INERTIA``: the walls' and the roof's own inertia alone, for the
  empty tank;
* the combinations ``EQ +X`` and ``EQ -X`` (SRSS with the earth of that side,
  4.1.2) replace ``EQ X``, and ``EQ +X (empty)``, ``EQ -X (empty)`` (the
  inertia and the earth) give the empty tank of 9.2.1(e). 8.2: the liquid
  and the backfill never reduce each other, which the SRSS ensures.

``Ri`` of a partially buried tank may be interpolated between on grade and
buried (Table 4.1.1b footnote, ``interpolate_ri``), by the part of the
liquid depth below the ground. ``flexible_walls`` takes the period of
R9.2.4's cantilever walls for an open rectangular tank instead of rigid
walls.

The tank then rests on horizontal springs too (``horizontal_subgrade_modulus``
per area of the bottom slab, X and Y) instead of two held joints, so the base
shear spreads under the slab. Not included: the sloshing wave height
(Chapter 7) and the period of covered rectangular walls (they are taken as
rigid, ``Ci = SDS``).

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from opensees_studio.core.tanks.aci350_3 import (
    MIN_VERTICAL_RATIO,
    RESPONSE_MODIFICATION,
    RectangularTankForces,
    RectangularTankSeismic,
    convective_per_height,
    earth_per_height,
    earth_pressure_force,
    impulsive_per_height,
    interpolated_ri,
    rectangular_tank_forces,
    water_per_height,
)
from opensees_studio.core.tanks.roof_beams import roof_beam_inertia
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import portable, pressure_from_kpa

if TYPE_CHECKING:
    from opensees_studio.core.generated import GeneratedModel
    from opensees_studio.core.project import Project
    from opensees_studio.core.tanks.circular import CircularTankSpec
    from opensees_studio.core.tanks.concrete import (
        ConcreteTank,
        ConcreteTankLoads,
        ConcreteTankSpec,
    )

#: The cases the earthquake adds, per direction, without backfill.
SEISMIC_CASES = ("EQ X IMPULSIVE", "EQ X CONVECTIVE", "EQ Y IMPULSIVE", "EQ Y CONVECTIVE")


def seismic_case_names(backfill: bool) -> list[str]:
    """The cases of the earthquake: :data:`SEISMIC_CASES`, and with backfill per
    direction also the walls' inertia alone and the earth on either side."""
    out: list[str] = []
    for d in ("X", "Y"):
        out += [f"EQ {d} IMPULSIVE", f"EQ {d} CONVECTIVE"]
        if backfill:
            out += [f"EQ {d} INERTIA", f"EQ +{d} EARTH", f"EQ -{d} EARTH"]
    return out


@dataclass(frozen=True)
class ConcreteTankSeismic:
    """The site and the tank's type for ACI 350.3-20 (SI)."""

    sds: float = 1.0
    sd1: float = 0.6
    tl: float = 8.0
    """Long-period transition period TL, s."""
    importance: float = 1.25
    """Table 4.1.1a: 1.0 (risk category I, II), 1.25 (III), 1.5 (IV)."""
    structure: str = "fixed or hinged base"
    """A key of :data:`~opensees_studio.core.tanks.aci350_3.RESPONSE_MODIFICATION`."""
    vertical_ratio: float = MIN_VERTICAL_RATIO
    horizontal_subgrade_modulus: float | None = None
    """kN/m³ along X and Y under the bottom slab; ``None`` takes the vertical one."""
    flexible_walls: bool = False
    """Rectangular open tank: Ti of R9.2.4's cantilever walls instead of rigid walls."""
    interpolate_ri: bool = False
    """Partially buried: Ri linear between on grade and buried (Table 4.1.1b footnote)."""
    yielding_walls: bool = False
    """Chapter 8: the walls move enough for the active pressure (R8.1a, 3/8); else at rest."""

    def factors(self, buried_fraction: float) -> tuple[float, float]:
        """``(Ri, Rc)`` of Table 4.1.1b for the part of the liquid depth below the ground.

        Buried (1 or more): the liquid's surface at rest at or below the ground.
        A partly buried tank takes the on-grade Ri (the smaller one), or with
        ``interpolate_ri`` the linear interpolation the footnote allows.
        """
        on_grade, under, rc = RESPONSE_MODIFICATION[self.structure]
        if buried_fraction >= 1.0:
            return under, rc
        if self.interpolate_ri and buried_fraction > 0.0:
            return interpolated_ri(on_grade, under, buried_fraction), rc
        return on_grade, rc


@dataclass
class TankSeismicSummary:
    """The forces of each direction, for the wizard and the notes."""

    forces: dict[str, RectangularTankForces]
    ri: float
    rc: float
    earth: float = 0.0
    """Chapter 8: Peq of the soil and the ground water, kN per metre of wall."""
    earth_height: float = 0.0
    """Height of its resultant above the middle of the bottom slab, m."""


def buried_fraction(spec: ConcreteTankSpec | CircularTankSpec) -> float:
    """The part of the liquid depth below the ground (1: buried)."""
    if spec.water_depth <= 0.0:
        return 0.0
    return spec.backfill_height / spec.water_depth


@dataclass(frozen=True)
class EarthIncrement:
    """Chapter 8 on the walls: the soil's and the ground water's ``Peq``, kN/m."""

    soil: float
    water: float
    height: float
    """H, the backfill, m."""
    water_depth: float
    """hw, the ground water above the middle of the slab, m."""

    @property
    def total(self) -> float:
        return self.soil + self.water

    @property
    def moment(self) -> float:
        """About the base, kN·m per metre: soil at 0.6 H, water at hw/3 (8.1)."""
        return self.soil * 0.6 * self.height + self.water * self.water_depth / 3.0

    def pressure(self, y: float) -> float:
        """kPa at ``y`` m above the middle of the bottom slab."""
        return earth_per_height(self.soil, self.height, y) + water_per_height(
            self.water, self.water_depth, y
        )


def earth_increment(
    spec: ConcreteTankSpec | CircularTankSpec,
    loads: ConcreteTankLoads,
    seismic: ConcreteTankSeismic,
    ri: float,
    metres: float,
) -> EarthIncrement:
    """R8.1: ``Peq`` of the backfill, with ``γ`` above the ground water and the
    buoyant ``γsat - γw`` below it (weighted over H), and of the ground water,
    ``γw hw²``: with the water at grade their sum is R8.1c, d (``Khw γb = γs``)."""
    h = spec.backfill_height * metres
    hw = spec.groundwater_height * metres
    if h <= 0.0:
        return EarthIncrement(0.0, 0.0, 0.0, 0.0)
    buoyant = loads.saturated_unit_weight - loads.groundwater_unit_weight
    gamma = (loads.soil_unit_weight * (h - hw) + buoyant * hw) / h
    args = (seismic.importance, ri, seismic.yielding_walls)
    soil = earth_pressure_force(seismic.sds, gamma, h, *args)
    water = earth_pressure_force(seismic.sds, loads.groundwater_unit_weight, hw, *args)
    return EarthIncrement(soil=soil, water=water, height=h, water_depth=hw)


def _cell_sizes(spec: ConcreteTankSpec, direction: str) -> dict[int, tuple[float, float, float]]:
    """``(L, B, b)`` of each cell for an earthquake along ``direction`` (project units):
    ``L`` and ``B`` inside the walls (half of each bounding wall or partition taken
    off), ``b`` across between centre lines (what the pressure spreads over)."""

    def spans(lines: list[float]) -> list[tuple[float, float]]:
        out = []
        for k, (a, b) in enumerate(itertools.pairwise(lines)):
            left = spec.wall_thickness if k == 0 else spec.partition_thickness
            right = spec.wall_thickness if k == len(lines) - 2 else spec.partition_thickness
            out.append((b - a - (left + right) / 2.0, b - a))
        return out

    xs, ys = spans(spec.wall_lines_x()), spans(spec.wall_lines_y())
    sizes = {}
    for cell in range(spec.cells):
        (lx, cx), (ly, cy) = xs[cell % spec.cells_x], ys[cell // spec.cells_x]
        sizes[cell] = (lx, ly, cy) if direction == "X" else (ly, lx, cx)
    return sizes


def _inertia_items(
    loads: ConcreteTankLoads,
    units: UnitSystem,
    walls: list[int],
    roof: list[int],
    thickness: dict[int, float],
    k: float,
    epsilon: float,
    direction: Literal["X", "Y"],
    metres: float,
) -> list[Any]:
    """The walls' (``Ci I ε/Ri``) and the roof's (``Ci I/Ri``) own inertia along
    ``direction``; ``k`` is ``Ci I/Ri``."""
    from opensees_studio.core.loads import SurfaceLoad

    items = []
    for e in walls:
        w = loads.concrete_unit_weight * thickness[e] * metres * epsilon * k
        items.append(
            SurfaceLoad(
                element_id=e, value=portable(pressure_from_kpa(w, units)), direction=direction
            )
        )
    for e in roof:
        w = (loads.concrete_unit_weight * thickness[e] * metres + loads.roof_dead) * k
        items.append(
            SurfaceLoad(
                element_id=e, value=portable(pressure_from_kpa(w, units)), direction=direction
            )
        )
    return items


def _earth_pattern(
    name: str,
    values_of: dict[int, float],
    scratch: Project,
    model: GeneratedModel,
) -> int:
    """A joint pattern of the earth's pressure (already in project units); its id."""
    from opensees_studio.core.joint_patterns import JointPattern
    from opensees_studio.core.tanks.concrete import _unique_pattern_name

    pattern = JointPattern(
        id=scratch.next_joint_pattern_id() + len(model.joint_patterns),
        name=_unique_pattern_name(scratch, name),
        values=values_of,
    )
    model.joint_patterns.append(pattern)
    return pattern.id


def plan_tank_seismic(
    spec: ConcreteTankSpec,
    loads: ConcreteTankLoads,
    seismic: ConcreteTankSeismic,
    units: UnitSystem,
    tank: ConcreteTank,
    scratch: Project,
    model: GeneratedModel,
    patterns: dict[str, int],
    thickness: dict[int, float],
) -> TankSeismicSummary:
    """Loads of the earthquake cases (pattern ids by case name in ``patterns``).

    ``thickness`` is the plate thickness of each shell (project units).
    """
    from opensees_studio.core.joint_patterns import JointPattern
    from opensees_studio.core.loads import SurfaceLoad
    from opensees_studio.core.tanks.concrete import (
        ConcreteTankError,
        _unique_pattern_name,
        concrete_modulus_mpa,
    )

    metres = length_scale(units, UnitSystem.SI_M_N)
    ri, rc = seismic.factors(buried_fraction(spec))
    if seismic.flexible_walls and spec.covered:
        raise ConcreteTankError(
            "R9.2.4's period is for cantilever walls, free at the top: a covered tank "
            "takes rigid walls."
        )
    ec = concrete_modulus_mpa(loads.fc) if seismic.flexible_walls else None
    earth = earth_increment(spec, loads, seismic, ri, metres)
    coords = {n.id: n.coords for n in tank.nodes}
    elements = {e.id: e for e in tank.elements}
    walls = set(tank.members["walls"]) | set(tank.members["partitions"])
    fins = set(tank.members.get("buttresses", []))
    perimeter = set(tank.members["walls"])
    roof = list(tank.members["roof"])
    forces: dict[str, RectangularTankForces] = {}
    z0 = spec.origin[2]
    earth_pattern = 0
    if earth.total > 0.0:
        values = {}
        for nid, c in coords.items():
            p = earth.pressure((c[2] - z0) * metres)
            if p > 0.0:
                values[nid] = portable(pressure_from_kpa(p, units))
        earth_pattern = _earth_pattern("EQ earth pressure", values, scratch, model)
    directions: tuple[tuple[Literal["X", "Y"], int], ...] = (("X", 0), ("Y", 1))
    for direction, axis in directions:
        sizes = _cell_sizes(spec, direction)
        if min(min(v[:2]) for v in sizes.values()) <= 0.0:
            raise ConcreteTankError("The walls leave no room inside the cells.")
        # One set of forces per size of cell; the walls across the earthquake take
        # the pressure of the cell on each side (a partition, both). Spread over the
        # modelled wall (between centre lines), so the walls get the whole force:
        # the inside width B only enters Wi and Wc.
        kinds = sorted(set(sizes.values()), key=lambda v: (-v[0], -v[1], v[2]))
        by_kind = {}
        for length, width, b_across in kinds:
            by_kind[(length, width, b_across)] = rectangular_tank_forces(
                RectangularTankSeismic(
                    length=length * metres,
                    width=width * metres,
                    liquid_depth=spec.water_depth * metres,
                    wall_height=spec.wall_height * metres,
                    wall_thickness=spec.wall_thickness * metres,
                    sds=seismic.sds,
                    sd1=seismic.sd1,
                    tl=seismic.tl,
                    importance=seismic.importance,
                    ri=ri,
                    rc=rc,
                    vertical_ratio=seismic.vertical_ratio,
                    concrete_unit_weight=loads.concrete_unit_weight,
                    liquid_unit_weight=loads.water_unit_weight,
                    roof_weight=0.0,
                    ec=ec,
                    earth_force=earth.total * b_across * metres,
                    earth_moment=earth.moment * b_across * metres,
                )
            )
        # The longest cell along the earthquake is the one reported.
        f = by_kind[kinds[0]]
        forces[direction] = f
        depth = spec.water_depth * metres
        k = max(g.ci for g in by_kind.values()) * seismic.importance / ri
        epsilon = max(g.epsilon for g in by_kind.values())
        inertia = _inertia_items(
            loads, units, sorted(walls | fins), roof, thickness, k, epsilon, direction, metres
        )
        beam_inertia = roof_beam_inertia(
            spec, loads, units, tank.members["roof_beams"], k, direction, metres
        )
        # The walls across the earthquake: every node at the same X (or Y).
        # (Only below the liquid's surface: the pressure stops there, and a joint
        # on the surface would carry it into the shell above.)
        top = z0 + spec.water_depth + 1e-9
        across = [
            e
            for e in sorted(walls)
            if len({round(coords[n][axis], 9) for n in elements[e].nodes}) == 1
            and max(coords[n][2] for n in elements[e].nodes) <= top
        ]
        across_set = set(across)
        cells_of: dict[int, list[int]] = {}
        for cell, cell_shells in tank.cell_walls.items():
            for s, _ in cell_shells:
                if s in across_set:
                    cells_of.setdefault(s, []).append(cell)
        for kind, per in (
            ("IMPULSIVE", impulsive_per_height),
            ("CONVECTIVE", convective_per_height),
        ):
            pattern_of = {}
            for order, size in enumerate(kinds):
                g = by_kind[size]
                force, height = (g.pi, g.hi) if kind == "IMPULSIVE" else (g.pc, g.hc)
                b = size[2] * metres
                values = {}
                for nid, c in coords.items():
                    y = (c[2] - z0) * metres
                    p = per(force, depth, height, y) / b
                    if p != 0.0:
                        values[nid] = portable(pressure_from_kpa(p, units))
                pattern = JointPattern(
                    id=scratch.next_joint_pattern_id() + len(model.joint_patterns),
                    name=_unique_pattern_name(
                        scratch,
                        f"EQ {direction} {kind.lower()} pressure"
                        + (f" {order + 1}" if order else ""),
                    ),
                    values=values,
                )
                model.joint_patterns.append(pattern)
                pattern_of[size] = pattern.id
            items = []
            for e in across:
                # Each cell on either side of a partition pushes it the same way.
                count: dict[int, int] = {}
                for cell in cells_of.get(e, []):
                    pid = pattern_of[sizes[cell]]
                    count[pid] = count.get(pid, 0) + 1
                items += [
                    SurfaceLoad(
                        element_id=e,
                        value=float(n),
                        direction=direction,
                        joint_pattern_id=pid,
                    )
                    for pid, n in count.items()
                ]
            if kind == "IMPULSIVE":
                items += inertia
                if beam_inertia:
                    model.pattern_loads.append(
                        (patterns[f"EQ {direction} {kind}"], "element_loads", beam_inertia)
                    )
            model.pattern_loads.append((patterns[f"EQ {direction} {kind}"], "surface_loads", items))
        if earth_pattern:
            model.pattern_loads.append(
                (patterns[f"EQ {direction} INERTIA"], "surface_loads", inertia)
            )
            if beam_inertia:
                model.pattern_loads.append(
                    (patterns[f"EQ {direction} INERTIA"], "element_loads", beam_inertia)
                )
            # The outer wall at the lower end pushed along +X, the upper one along -X,
            # below the ground only (a joint on that line would load the shell above).
            ground = z0 + spec.backfill_height + 1e-9
            ends = [
                e
                for e in sorted(perimeter)
                if len({round(coords[n][axis], 9) for n in elements[e].nodes}) == 1
                and max(coords[n][2] for n in elements[e].nodes) <= ground
            ]
            lowest = spec.origin[axis]
            for sign, at_lower in ((1.0, True), (-1.0, False)):
                chosen = [
                    e
                    for e in ends
                    if (abs(coords[elements[e].nodes[0]][axis] - lowest) < 1e-9) == at_lower
                ]
                model.pattern_loads.append(
                    (
                        patterns[f"EQ {'+' if sign > 0 else '-'}{direction} EARTH"],
                        "surface_loads",
                        [
                            SurfaceLoad(
                                element_id=e,
                                value=sign,
                                direction=direction,
                                joint_pattern_id=earth_pattern,
                            )
                            for e in chosen
                        ],
                    )
                )
    return TankSeismicSummary(
        forces=forces,
        ri=ri,
        rc=rc,
        earth=earth.total,
        earth_height=earth.moment / earth.total if earth.total > 0.0 else 0.0,
    )


def plan_circular_seismic(
    spec: CircularTankSpec,
    loads: ConcreteTankLoads,
    seismic: ConcreteTankSeismic,
    units: UnitSystem,
    tank: ConcreteTank,
    scratch: Project,
    model: GeneratedModel,
    patterns: dict[str, int],
    thickness: dict[int, float],
) -> TankSeismicSummary:
    """The earthquake of a circular tank (ACI 350.3-20 9.3 and 5.3.3).

    On the wall below the liquid's surface, the impulsive and the convective
    pressure normal to it, ``(2 Piy / π r) cos θ`` (R5.3.3, ``Piy`` the R5.3.1
    linear distribution of half the force; ``θ`` from the earthquake's
    direction), outwards on the leading half and inwards on the trailing one,
    so the wall takes ``Pi`` (and ``Pc``) in all, as 5.3.3 asks. The
    convective pressure takes the same ``cos θ`` shape and total.
    The walls' and the roof's own inertia as for a rectangular tank.
    The earth (Chapter 8) presses inwards on one half, ``(4/π) p |cos θ|``
    with ``p`` the pressure of R8.1 per metre of wall, so it adds up to ``p``
    times the diameter, as on a rectangular wall as wide as the tank.
    """
    from opensees_studio.core.joint_patterns import JointPattern
    from opensees_studio.core.loads import SurfaceLoad
    from opensees_studio.core.tanks.aci350_3_circular import (
        CircularTankSeismic,
        circular_tank_forces,
    )
    from opensees_studio.core.tanks.concrete import (
        ConcreteTankError,
        _unique_pattern_name,
        concrete_modulus_mpa,
    )

    metres = length_scale(units, UnitSystem.SI_M_N)
    ri, rc = seismic.factors(buried_fraction(spec))
    rigid = seismic.structure != "fixed or hinged base"
    inside = (spec.diameter - spec.wall_thickness) * metres
    if inside <= 0.0:
        raise ConcreteTankError("The wall leaves no room inside the tank.")
    earth = earth_increment(spec, loads, seismic, ri, metres)
    outer = spec.diameter * metres  # the centre line, where the model is
    f = circular_tank_forces(
        CircularTankSeismic(
            diameter=inside,
            liquid_depth=spec.water_depth * metres,
            wall_height=spec.wall_height * metres,
            wall_thickness=spec.wall_thickness * metres,
            sds=seismic.sds,
            sd1=seismic.sd1,
            tl=seismic.tl,
            importance=seismic.importance,
            ri=ri,
            rc=rc,
            vertical_ratio=seismic.vertical_ratio,
            concrete_unit_weight=loads.concrete_unit_weight,
            liquid_unit_weight=loads.water_unit_weight,
            ec=None if rigid else concrete_modulus_mpa(loads.fc),
        )
    )
    if earth.total > 0.0:
        peg = earth.total * outer
        f = replace(
            f,
            base_shear=math.hypot(f.base_shear, peg),
            moment_ebp=math.hypot(f.moment_ebp, earth.moment * outer),
            moment_ibp=math.hypot(f.moment_ibp, earth.moment * outer),
        )
    coords = {n.id: n.coords for n in tank.nodes}
    elements = {e.id: e for e in tank.elements}
    walls = sorted(tank.members["walls"])
    roof = list(tank.members["roof"])
    depth = spec.water_depth * metres
    r_model = spec.radius * metres
    ox, oy, z0 = spec.origin
    top = z0 + spec.water_depth + 1e-9
    wet = [e for e in walls if max(coords[n][2] for n in elements[e].nodes) <= top]
    ground = z0 + spec.backfill_height + 1e-9
    buried = [e for e in walls if max(coords[n][2] for n in elements[e].nodes) <= ground]
    k = f.ci * seismic.importance / ri
    directions: tuple[tuple[Literal["X", "Y"], int], ...] = (("X", 0), ("Y", 1))
    for direction, axis in directions:
        centre = (ox, oy)[axis]
        inertia = _inertia_items(
            loads, units, walls, roof, thickness, k, f.epsilon, direction, metres
        )
        for kind, force, height, per in (
            ("IMPULSIVE", f.pi, f.hi, impulsive_per_height),
            ("CONVECTIVE", f.pc, f.hc, convective_per_height),
        ):
            values = {}
            for nid, c in coords.items():
                cos = (c[axis] - centre) / spec.radius
                y = (c[2] - z0) * metres
                p = 2.0 * per(force, depth, height, y) / (math.pi * r_model) * cos
                if abs(p) > 0.0:
                    values[nid] = portable(pressure_from_kpa(p, units))
            pattern = JointPattern(
                id=scratch.next_joint_pattern_id() + len(model.joint_patterns),
                name=_unique_pattern_name(scratch, f"EQ {direction} {kind.lower()} pressure"),
                values=values,
            )
            model.joint_patterns.append(pattern)
            items = [
                SurfaceLoad(
                    element_id=e, value=1.0, direction="normal", joint_pattern_id=pattern.id
                )
                for e in wet
            ]
            if kind == "IMPULSIVE":
                items += inertia
            model.pattern_loads.append((patterns[f"EQ {direction} {kind}"], "surface_loads", items))
        if earth.total > 0.0:
            model.pattern_loads.append(
                (patterns[f"EQ {direction} INERTIA"], "surface_loads", inertia)
            )
            values = {}
            for nid, c in coords.items():
                cos = abs(c[axis] - centre) / spec.radius
                p = 4.0 / math.pi * earth.pressure((c[2] - z0) * metres) * cos
                if p > 0.0:
                    values[nid] = portable(pressure_from_kpa(p, units))
            pattern_id = _earth_pattern(f"EQ {direction} earth pressure", values, scratch, model)
            for sign in (1.0, -1.0):
                # +X: the soil pushes on the half at the lower end of X (cos θ ≤ 0).
                half = [
                    e
                    for e in buried
                    if all(sign * (coords[n][axis] - centre) <= 1e-9 for n in elements[e].nodes)
                ]
                model.pattern_loads.append(
                    (
                        patterns[f"EQ {'+' if sign > 0 else '-'}{direction} EARTH"],
                        "surface_loads",
                        [
                            SurfaceLoad(
                                element_id=e,
                                value=-1.0,
                                direction="normal",
                                joint_pattern_id=pattern_id,
                            )
                            for e in half
                        ],
                    )
                )
    return TankSeismicSummary(
        forces={"X": f, "Y": f},
        ri=ri,
        rc=rc,
        earth=earth.total,
        earth_height=earth.moment / earth.total if earth.total > 0.0 else 0.0,
    )


def seismic_combinations(
    model: GeneratedModel,
    first_id: int,
    taken: set[str],
    *,
    dead: list[int],
    water: list[int],
    cases: dict[str, int],
    soil: list[int],
    vertical_acceleration: float,
) -> None:
    """``EQ V``, ``EQ X``, ``EQ Y`` and the strength combinations of 9.2.1 with E.

    With the earth cases of Chapter 8 (in ``cases``), ``EQ +X``, ``EQ -X`` and
    their empty-tank ``(empty)`` ones instead of ``EQ X``. Ids continue from
    ``first_id`` past the combinations ``model`` already has.
    """
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination

    def add(name: str, terms: list[Any], kind: str = "LinearAdd") -> int | None:
        if name in taken:
            return None
        combo = LoadCombination(
            id=first_id + len(model.combinations),
            name=name,
            combination_type=kind,  # type: ignore[arg-type]
            terms=terms,
        )
        model.combinations.append(combo)
        return combo.id

    def combo(name: str, d: float, f: float, h: float, eq: int) -> None:
        t = [CombinationTerm(ref_id=i, factor=d) for i in dead]
        t += [CombinationTerm(ref_id=i, factor=f) for i in water if f]
        t += [CombinationTerm(ref_id=i, factor=h) for i in soil if h]
        t.append(CombinationTerm(ref_id=eq, source="combination"))
        add(name, t)

    vertical = add(
        "EQ V",
        [CombinationTerm(ref_id=w, factor=portable(vertical_acceleration)) for w in water],
    )
    for direction in ("X", "Y"):
        terms = [
            CombinationTerm(ref_id=cases[f"EQ {direction} IMPULSIVE"]),
            CombinationTerm(ref_id=cases[f"EQ {direction} CONVECTIVE"]),
        ]
        if vertical is not None:
            terms.append(CombinationTerm(ref_id=vertical, source="combination"))
        if f"EQ +{direction} EARTH" not in cases:
            eq = add(f"EQ {direction}", terms, "SRSS")
            if eq is None:
                continue
            e = f"1.0E{direction}"
            if soil:
                combo(f"1.2(D + F) + {e} + 1.6H", 1.2, 1.2, 1.6, eq)
                combo(f"1.2(D + F) + {e} + 0.6H", 1.2, 1.2, 0.6, eq)
                combo(f"0.9D + 1.2F + {e} + 1.6H", 0.9, 1.2, 1.6, eq)
            else:
                combo(f"1.2(D + F) + {e}", 1.2, 1.2, 0.0, eq)
                combo(f"0.9D + 1.2F + {e}", 0.9, 1.2, 0.0, eq)
            continue
        for sign in ("+", "-"):
            earth = CombinationTerm(ref_id=cases[f"EQ {sign}{direction} EARTH"])
            name = f"EQ {sign}{direction}"
            e = f"1.0E{sign}{direction}"
            eq = add(name, [*terms, earth], "SRSS")
            if eq is not None:
                combo(f"1.2(D + F) + {e} + 1.6H", 1.2, 1.2, 1.6, eq)
                combo(f"1.2(D + F) + {e} + 0.6H", 1.2, 1.2, 0.6, eq)
                combo(f"0.9D + 1.2F + {e} + 1.6H", 0.9, 1.2, 1.6, eq)
            inertia = CombinationTerm(ref_id=cases[f"EQ {direction} INERTIA"])
            empty = add(f"{name} (empty)", [inertia, earth], "SRSS")
            if empty is not None:
                combo(f"1.2D + {e} (empty) + 1.6H", 1.2, 0.0, 1.6, empty)
                combo(f"0.9D + {e} (empty) + 1.6H", 0.9, 0.0, 1.6, empty)


__all__ = [
    "SEISMIC_CASES",
    "ConcreteTankSeismic",
    "EarthIncrement",
    "TankSeismicSummary",
    "buried_fraction",
    "earth_increment",
    "plan_circular_seismic",
    "plan_tank_seismic",
    "seismic_case_names",
    "seismic_combinations",
]
