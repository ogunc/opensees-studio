"""Wind on any building as storey forces: RNC-07 Título IV and ASCE 7-16 chapter 27.

Define → Wind Loads takes a model that no wizard made (a building drawn by
hand, a frame imported from elsewhere) and gives it the wind of the main
system the warehouse wizard already computes: the pressures are the ones of
:mod:`opensees_studio.core.wind`, called with the same inputs, so a height
gets the same pressure here and in the wizard.

The building is the box around the model's joints: ``width`` along X and
``length`` along Y (a 2D model, which lives in the X-Z plane, takes the
tributary width it is given as its length), its height the highest level
above the base (the lowest joint), with a flat roof. For each direction the
windward and the leeward walls push the same way (the leeward suction pulls
the building along the wind too), so the net pressure ``p_windward(z) -
p_leeward(z)`` times the width across the wind, over a band of height, is the
force of a floor. The internal pressure acts on both walls and cancels; the
side walls cancel each other. So the openings of the building and the roof
coefficients do not change a storey force, and are not asked for.

A level takes the band from half way down to the level below (the base for
the first one) to half way up to the level above; the top level takes the band
up to its own height. The lower half of the first storey goes straight to the
supports. The levels are the project's storeys (Define → Storeys), or, with
none defined, every elevation above the base that has joints.

A level's force goes where :func:`core.equivalent_lateral.nodal_forces` puts a
seismic storey force: to the retained node of a horizontal diaphragm, else
shared between the floor's joints by their mass (evenly when they carry none).

**Torsion.** ASCE 7-16 Figure 27.3-8 Case 2: 75 % of the pressures acting
``e = ±0.15 B`` off the centre (B the plan dimension across the wind), as the
cases ``WIND X +e`` and ``WIND X -e``. RNC-07 Título IV has no such case; the
same option is there with the factor and ratio the engineer types. Cases 3 and
4 of Figure 27.3-8 (both directions at once) are not generated.

Each direction gives one load pattern and static case (``WIND X``, ``WIND
Y``); the combination generators read ``WIND`` as the wind role and take each
case with both signs, which for these forces is the wind from the other side.

Not covered yet: the roof's uplift, the pressures on the cladding (shells or
facade members with their own Cp), components and cladding, and the minimum
load of ASCE 7 27.1.5 (0.77 kN/m², 16 psf, on the walls), which the preview
reports when the wall pressure is below it.

Everything here is SI inside (metres, N/m²) and converts to the project's
units on the way in and out. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from opensees_studio.core.equivalent_lateral import ElfLevel, ElfResult, nodal_forces
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.number_format import format_number
from opensees_studio.core.plane import VERTICAL_AXIS
from opensees_studio.core.storeys import (
    base_elevation,
    elevation_tolerance,
    nodes_at_elevation,
    storey_levels,
)
from opensees_studio.core.units import metres_per_unit, newtons_per_unit
from opensees_studio.core.wind import (
    ASCE7_EXPOSURES,
    ASCE7_GUST,
    ASCE7_KD,
    RNC07_ROUGHNESS,
    RNC07_TOPOGRAPHY,
    BuildingShape,
    WindCase,
    WindError,
    asce7_wind_cases,
    rnc07_regional_speed,
    rnc07_wind_cases,
)

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: The codes Define → Wind Loads offers: key -> label.
WIND_LOAD_CODES: dict[str, str] = {
    "rnc07": "RNC-07 Título IV (Nicaragua)",
    "asce7_16": "ASCE 7-16 chapter 27 (directional)",
}

#: The two horizontal axes and the wind direction each one's case is computed for.
AXES: tuple[str, ...] = ("X", "Y")

#: ASCE 7-16 Figure 27.3-8, Case 2: share of the pressures and eccentricity / B.
ASCE7_TORSION_FACTOR = 0.75
ASCE7_TORSION_RATIO = 0.15

#: ASCE 7-16 27.1.5: minimum wind pressure on the walls of the main system, N/m².
ASCE7_MINIMUM_WALL_PRESSURE = 0.77e3


@dataclass(frozen=True)
class WindLoadParameters:
    """What Define → Wind Loads asks; lengths in metres, speeds in m/s."""

    code: str = "rnc07"
    # RNC-07 Título IV
    zone: int = 1
    group: str = "B"
    roughness: str = "R2"
    topography: str = "T3"
    # ASCE 7-16
    speed: float = 50.0
    exposure: str = "C"
    kzt: float = 1.0
    kd: float = ASCE7_KD
    ke: float = 1.0
    gust: float = ASCE7_GUST
    # Both
    tributary_width: float = 0.0
    """2D only: the width of building the frame takes, in the model's length unit."""
    torsion_factor: float = ASCE7_TORSION_FACTOR
    torsion_ratio: float = ASCE7_TORSION_RATIO


@dataclass(frozen=True)
class WindLevel:
    """One level of the storey forces, in the project's units."""

    name: str
    elevation: float
    height: float
    """Above the base."""
    bottom: float
    top: float
    """The band of wall height the level takes, above the base."""
    pressure: float
    """Net pressure (windward minus leeward) averaged over the band, force / length²."""
    force: float
    nodes: tuple[int, ...]


@dataclass
class WindResult:
    """The storey forces of one direction."""

    code: str
    direction: int
    """Global axis of the loads: 0 = X, 1 = Y."""
    width: float
    """Plan dimension across the wind (B), model length unit."""
    depth: float
    """Plan dimension along the wind (L), model length unit."""
    height: float
    """Height of the box, model length unit."""
    levels: list[WindLevel]
    case: WindCase
    """The pressures of :mod:`core.wind` for this direction (SI)."""
    notes: list[str] = field(default_factory=list)

    @property
    def base_shear(self) -> float:
        return float(sum(lv.force for lv in self.levels))

    def table(self) -> list[tuple[str, float, float, float]]:
        """``(level, height, net pressure, force)`` rows, top first."""
        return [(lv.name, lv.height, lv.pressure, lv.force) for lv in reversed(self.levels)]

    def as_elf(self, factor: float = 1.0) -> ElfResult:
        """The forces times ``factor`` in the shape ``nodal_forces`` distributes."""
        return ElfResult(
            code=self.code,
            direction=self.direction,
            period=0.0,
            total_weight=0.0,
            coefficient=0.0,
            base_shear=self.base_shear * factor,
            levels=[
                ElfLevel(lv.name, lv.elevation, lv.height, 0.0, lv.force * factor, lv.nodes)
                for lv in self.levels
            ],
        )


@dataclass(frozen=True)
class _Level:
    name: str
    elevation: float
    nodes: tuple[int, ...]


def _levels(project: Project) -> list[_Level]:
    """The project's storeys, else every elevation above the base that has joints."""
    levels = storey_levels(project)
    if levels:
        return [
            _Level(lv.storey.name or f"Storey {k}", lv.storey.elevation, lv.nodes)
            for k, lv in enumerate(levels, start=1)
        ]
    base = base_elevation(project)
    tol = elevation_tolerance(project)
    elevations: list[float] = []
    for node in project.nodes:
        z = float(node.coords[VERTICAL_AXIS])
        if z > base + tol and all(abs(z - e) > tol for e in elevations):
            elevations.append(z)
    return [
        _Level(f"Level {k}", z, tuple(nodes_at_elevation(project, z)))
        for k, z in enumerate(sorted(elevations), start=1)
    ]


def plan_extent(project: Project) -> tuple[float, float]:
    """``(extent along X, extent along Y)`` of the joints, model length unit."""
    if not project.nodes:
        return 0.0, 0.0
    coords = np.array([n.coords for n in project.nodes], dtype=float)
    span = coords.max(axis=0) - coords.min(axis=0)
    return float(span[0]), float(span[1])


def wind_cases(
    shape: BuildingShape, p: WindLoadParameters, directions: Sequence[str]
) -> list[WindCase]:
    """The cases of :mod:`core.wind` for ``shape`` (metres), as the warehouse wizard asks them."""
    if p.code == "rnc07":
        if p.roughness not in RNC07_ROUGHNESS:
            raise WindError(f"Unknown terrain roughness {p.roughness!r}.")
        if p.topography not in RNC07_TOPOGRAPHY:
            raise WindError(f"Unknown topography {p.topography!r}.")
        return rnc07_wind_cases(
            shape,
            regional_speed=rnc07_regional_speed(p.zone, p.group),
            roughness=p.roughness,
            topography=p.topography,
            openings="closed",
            directions=directions,
        )
    if p.code == "asce7_16":
        if p.exposure not in ASCE7_EXPOSURES:
            raise WindError(f"Unknown exposure category {p.exposure!r}.")
        found = asce7_wind_cases(
            shape,
            speed=p.speed,
            exposure=p.exposure,
            kzt=p.kzt,
            kd=p.kd,
            ke=p.ke,
            gust=p.gust,
            openings="closed",
            directions=directions,
        )
        # Cases A and B differ in the roof and the internal pressure only: one per direction.
        return [c for c in found if c.name.endswith(" A")]
    raise WindError(f"Unknown wind code {p.code!r}.")


def building_shape(project: Project, p: WindLoadParameters) -> BuildingShape:
    """The box around the model, in metres (see the module's docstring)."""
    to_m = metres_per_unit(project.meta.units)
    lx, ly = plan_extent(project)
    if project.ndm == 2:
        if p.tributary_width <= 0.0:
            raise WindError("A 2D frame needs the width of building it takes (tributary width).")
        ly = p.tributary_width
    levels = _levels(project)
    if not levels:
        raise WindError("The model has no level above its base to take the wind.")
    height = levels[-1].elevation - base_elevation(project)
    if lx <= 0.0 or ly <= 0.0:
        raise WindError("The model has no extent in plan along X and Y.")
    return BuildingShape(
        width=lx * to_m, length=ly * to_m, eave_height=height * to_m, roof="flat", slope=0.0
    )


def storey_wind_forces(project: Project, direction: int, p: WindLoadParameters) -> WindResult:
    """Storey forces of the wind blowing towards +X (``direction`` 0) or +Y (1).

    Raises:
        WindError: on a model or an input that gives no wind load.
    """
    if project.ndm == 2 and direction != 0:
        raise WindError("A 2D model takes lateral loads along X only (it lives in the X-Z plane).")
    units = project.meta.units
    to_m = metres_per_unit(units)
    to_n = newtons_per_unit(units)
    shape = building_shape(project, p)
    axis = AXES[direction]
    (case,) = wind_cases(shape, p, (f"+{axis}",))
    near, far = f"{axis.lower()}0", f"{axis.lower()}1"  # windward, leeward for +axis
    across_m = shape.length if direction == 0 else shape.width
    along_m = shape.width if direction == 0 else shape.length
    levels = _levels(project)
    base = base_elevation(project)
    heights = [(lv.elevation - base) * to_m for lv in levels]
    tops = [0.5 * (a + b) for a, b in itertools.pairwise(heights)] + [heights[-1]]
    bottoms = [0.5 * (a + b) for a, b in zip([0.0, *heights], heights, strict=False)]
    out: list[WindLevel] = []
    for lv, h, lo, hi in zip(levels, heights, bottoms, tops, strict=True):
        net = case.walls[near].mean(lo, hi) - case.walls[far].mean(lo, hi) if hi > lo else 0.0
        force = net * across_m * (hi - lo)
        out.append(
            WindLevel(
                name=lv.name,
                elevation=lv.elevation,
                height=h / to_m,
                bottom=lo / to_m,
                top=hi / to_m,
                pressure=net * to_m**2 / to_n,
                force=force / to_n,
                nodes=lv.nodes,
            )
        )
    notes = [_speed_note(p, shape)]
    if p.code == "asce7_16":
        smallest = min(
            (case.walls[near].mean(lo, hi) - case.walls[far].mean(lo, hi))
            for lo, hi in zip(bottoms, tops, strict=True)
            if hi > lo
        )
        if smallest < ASCE7_MINIMUM_WALL_PRESSURE:
            notes.append(
                f"The wall pressure falls below the 0.77 kN/m² minimum of 27.1.5 "
                f"({format_number(smallest / 1e3)} kN/m²): check that load case."
            )
    return WindResult(
        code=p.code,
        direction=direction,
        width=across_m / to_m,
        depth=along_m / to_m,
        height=shape.eave_height / to_m,
        levels=out,
        case=case,
        notes=notes,
    )


def _speed_note(p: WindLoadParameters, shape: BuildingShape) -> str:
    """The wind's own numbers, for the preview."""
    if p.code == "rnc07":
        vr = rnc07_regional_speed(p.zone, p.group)
        return (
            f"RNC-07: zone {p.zone}, group {p.group}, VR = {format_number(vr)} m/s, "
            f"{p.roughness}, {p.topography}; box {format_number(shape.width)} x "
            f"{format_number(shape.length)} x {format_number(shape.eave_height)} m."
        )
    return (
        f"ASCE 7-16: V = {format_number(p.speed)} m/s, exposure {p.exposure}, "
        f"Kzt {format_number(p.kzt)}, Kd {format_number(p.kd)}, G {format_number(p.gust)}; box "
        f"{format_number(shape.width)} x {format_number(shape.length)} x "
        f"{format_number(shape.eave_height)} m."
    )


def wind_pattern_names(axis: str, torsion: bool) -> list[tuple[str, int]]:
    """``(pattern name, eccentricity sign)`` written for one direction."""
    names = [(f"WIND {axis}", 0)]
    if torsion:
        names += [(f"WIND {axis} +e", 1), (f"WIND {axis} -e", -1)]
    return names


def wind_nodal_forces(
    project: Project,
    result: WindResult,
    eccentricity_sign: int = 0,
    p: WindLoadParameters | None = None,
    *,
    masses: dict[int, np.ndarray] | None = None,
) -> dict[int, tuple[float, float, float, float, float, float]]:
    """The storey forces as global nodal loads; a torsion case (sign ±1) takes ``p``'s factor and ratio."""
    p = p or WindLoadParameters()
    if masses is None:
        masses = effective_nodal_masses(project)
    factor = p.torsion_factor if eccentricity_sign else 1.0
    return nodal_forces(
        project,
        result.as_elf(factor),
        eccentricity_sign,
        p.torsion_ratio,
        masses=masses,
    )


__all__ = [
    "ASCE7_MINIMUM_WALL_PRESSURE",
    "ASCE7_TORSION_FACTOR",
    "ASCE7_TORSION_RATIO",
    "AXES",
    "WIND_LOAD_CODES",
    "WindError",
    "WindLevel",
    "WindLoadParameters",
    "WindResult",
    "building_shape",
    "plan_extent",
    "storey_wind_forces",
    "wind_cases",
    "wind_nodal_forces",
    "wind_pattern_names",
]
