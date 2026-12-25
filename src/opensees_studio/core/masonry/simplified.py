"""The quick check of a masonry building: the simplified method of the NTC-M 2023.

Masonry → Simplified Check runs it on the project's walls, before (or without)
any analysis model. It follows NTC-Mampostería 2023 (CDMX) 12.3.2.4 for Type II
buildings (1.6.1) and the shear strength of 12.4.3 (confined) and 12.5.4
(reinforced), as Marcel chose (2026-11-29). The seismic coefficient is the
reduced one of RNC-07's own simplified method (Art. 31, Tabla 3:
``core.rnc07.reduced_coefficient``) by default, or the static method of a code
of :mod:`core.seismic_codes`, or a c given by hand; the forces follow
``Fi = c Wi hi ΣW / ΣWh`` (RNC-07 Ec. 11) or the code's own distribution.

* **Storeys** — the walls are grouped by their base: one storey per base
  elevation, lowest first. A storey's floor is at the highest top of its walls.
* **Weights** — each floor carries its own load (dead plus the instantaneous
  live load with the earthquake, the roof's on the top floor, per area, times
  the floor area: by default the plan rectangle of
  the walls of the storey below it) and half the weight of the walls under and
  over it. The seismic code shares ``c W`` among the floors; the storey shear
  is the sum of the forces above it times the load factor.
* **Walls** — a load-bearing wall resists along its own axis: a wall at an
  angle θ to X counts ``cos² θ`` of its area in X and ``sin² θ`` in Y.
  ``AT = t L`` (the length includes the columns), ``FAE = (1.33 L / H)² ≤ 1``
  (12.3.2.4.2.a) and ``AE = FAE AT``. The storey shear goes to the walls in
  proportion to ``AE`` (12.3.2.4.2 i), and each wall is checked with
  ``VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT`` (12.4.3.2.1, no shape
  factor), ``P`` the unfactored gravity load above the wall's mid-height (the
  same dead and instantaneous live loads as the weights) shared among the
  storey's walls in proportion to their length, ``FR = 0.7``.
* **Horizontal reinforcement** — off by default (``VsR = 0``). With
  ``horizontal_reinforcement`` on, a wall whose ``VmR`` falls short gets bars
  in its joints (:mod:`core.masonry.joint_reinforcement`): the minimum of
  6.5.3.3 and ``VsR = 0.1 FR AT`` (solid pieces) or ``0.05 FR AT`` (hollow),
  12.4.3.3.2. A wall that still falls short says so (``insufficient``).
* **Conditions** — what the method needs (12.3.2.4.2 a to h, Type II of 1.6.1)
  is checked where the walls can say it (height, storeys, plan ratios, the
  perimeter walls, the eccentricity of the effective areas, the floor area)
  and listed as the engineer's to confirm where they cannot (continuity of the
  loads, rigid floors, rooms of 4 m at most).

Lengths and forces are the project's; the settings are in SI (MPa, kN/m³, kPa)
and converted. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat

from opensees_studio.core import rnc07
from opensees_studio.core._base import omit_when_default
from opensees_studio.core.masonry.joint_reinforcement import (
    JointLayout,
    JointReinforcementError,
    check_bar,
    joint_layout,
    vsr_stress_mpa,
)
from opensees_studio.core.masonry.tms402_model import Tms402Settings
from opensees_studio.core.masonry.walls import MasonryWall
from opensees_studio.core.number_format import fill, format_number, shown_number
from opensees_studio.core.seismic_codes import ElfError, ElfParameters, seismic_code
from opensees_studio.core.units import UnitSystem, metres_per_unit, newtons_per_unit

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: FR of 12.4.3.1.2 (confined) and 12.5.4 (reinforced).
FR_SHEAR = 0.7
#: v'm of Tabla 12.2.3.2.2 for the usual pieces, MPa.
DEFAULT_VM_MPA = 0.2
#: Type II limits (1.6.1) and the method's (12.3.2.4.2).
MAX_AREA_M2 = 250.0
MAX_STOREYS = 2
MAX_HEIGHT_M = 5.5
MAX_PLAN_RATIO = 2.0
MAX_SLENDERNESS = 1.5
MAX_ECCENTRICITY = 0.10
MIN_PERIMETER_SHARE = 0.5

#: Clauses of the NTC-M 2023 behind each condition, for the screen and the memory.
CLAUSES = {
    "area": "1.6.1 a",
    "storeys": "1.6.1 b, 12.3.2.4.2 f",
    "height": "12.3.2.4.2 f",
    "plan_ratio": "12.3.2.4.2 d",
    "slenderness": "12.3.2.4.2 e",
    "perimeter": "12.3.2.4.2 c",
    "eccentricity": "12.3.2.4.2 b",
    "continuity": "12.3.2.4.2 a",
    "rooms": "12.3.2.4.2 h",
    "appendix": "12.3.2.4.2 g",
    "floors": "12.3.2.4.2 a",
    "walls": "12.3.2.4.2 c",
}


class SimplifiedCheckSettings(BaseModel):
    """What the engineer gives the quick check (``Project.masonry_check``), in SI."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    vm_mpa: PositiveFloat = DEFAULT_VM_MPA
    """v'm on the gross area, MPa (Tabla 12.2.3.2.2: 0.2 for the usual pieces)."""
    fr: PositiveFloat = FR_SHEAR
    unit_weight_kn_m3: PositiveFloat = 18.0
    """Weight of the masonry with its plaster, kN/m³."""
    floor_dead_kpa: NonNegativeFloat = 4.0
    """Dead load of every floor and the roof, kPa (slab, finishes, ceiling)."""
    floor_live_kpa: NonNegativeFloat = 0.8
    """Live load with the earthquake on the floors, kPa (RNC-07 Tabla 1, housing: 80 kg/m²)."""
    roof_live_kpa: NonNegativeFloat = 0.4
    """Live load with the earthquake on the roof, kPa (RNC-07 Tabla 1, roof slab: 40 kg/m²)."""
    floor_areas_m2: list[PositiveFloat] = Field(default_factory=list)
    """Floor area per storey, lowest first; missing ones are the plan rectangle."""
    load_factor: PositiveFloat = 1.0
    """Factor on the seismic storey shear: 1.0 in RNC-07 (Art. 15, C4u) and the
    other seismic codes here; the NTC Criterios ask 1.1 for Type II."""
    rigid_floors: bool = True
    """Slabs that tie the walls (12.3.2.4.2 a); off for a light roof."""
    seismic_code: str = "rnc07"
    coefficient: PositiveFloat | None = None
    """A seismic coefficient c given by hand, instead of the code's."""
    reduced_coefficient: bool = True
    """Take the code's reduced coefficient of its simplified method where it has
    one (RNC-07 Art. 31, Tabla 3) instead of its static method."""
    hollow_pieces: bool = False
    """Hollow pieces (Tabla 3 of RNC-07 has a column for them)."""
    a0: PositiveFloat = 0.3
    soil: str = "II"
    importance_class: str = "B"
    r: PositiveFloat = 1.5
    """RNC-07 Q (Art. 21) or the code's R."""
    period: PositiveFloat = 0.2
    sds: NonNegativeFloat = 0.0
    sd1: NonNegativeFloat = 0.0
    regularity: str = "regular"
    horizontal_reinforcement: bool = False
    """Propose bars in the joints of the walls whose masonry alone falls short
    (NTC-M 12.4.3.3)."""
    fyh_mpa: PositiveFloat = 420.0
    """Yield stress of the joint bars, MPa (at most 600, 6.5.3.1.3)."""
    bar_diameter_mm: PositiveFloat = 6.35
    """Diameter of the joint bars, mm (3.5 mm to 3/4 of the joint, 4.2.2.2)."""
    course_mm: PositiveFloat = 200.0
    """Height of one course, piece plus joint, mm."""
    joint_mm: PositiveFloat = 10.0
    """Thickness of the mortar joint hj, mm."""
    tms402: Tms402Settings | None = None
    """Masonry → Reinforced Walls: the TMS 402 design of the reinforced walls."""

    serialize_without_defaults = omit_when_default(
        "vm_mpa",
        "fr",
        "unit_weight_kn_m3",
        "floor_dead_kpa",
        "floor_live_kpa",
        "roof_live_kpa",
        "floor_areas_m2",
        "load_factor",
        "rigid_floors",
        "seismic_code",
        "coefficient",
        "reduced_coefficient",
        "hollow_pieces",
        "a0",
        "soil",
        "importance_class",
        "r",
        "period",
        "sds",
        "sd1",
        "regularity",
        "horizontal_reinforcement",
        "fyh_mpa",
        "bar_diameter_mm",
        "course_mm",
        "joint_mm",
        "tms402",
    )

    def elf_parameters(self) -> ElfParameters:
        code = seismic_code(self.seismic_code)
        return ElfParameters(
            code=self.seismic_code,
            period=self.period,
            sds=self.sds,
            sd1=self.sd1,
            r=self.r,
            a0=self.a0 if code.hazard == "a0" else 0.0,
            soil=self.soil if code.hazard == "a0" else "",
            importance_class=self.importance_class,
            regularity=self.regularity,
        )


@dataclass(frozen=True)
class WallCheck:
    """One wall of one storey in one direction."""

    wall_id: int
    name: str
    direction: int
    """0 = X, 1 = Y."""
    length: float
    height: float
    share: float
    """cos² θ or sin² θ: how much of the wall acts in the direction."""
    at: float
    fae: float
    ae: float
    p: float
    demand: float
    capacity: float
    """VR = VmR + VsR."""
    vsr: float = 0.0
    """Strength of the horizontal reinforcement (0 without it)."""
    reinforcement: JointLayout | None = None
    """The bars proposed in the wall's joints, or None."""

    @property
    def vmr(self) -> float:
        return self.capacity - self.vsr

    @property
    def ratio(self) -> float:
        return self.demand / self.capacity if self.capacity > 0.0 else math.inf

    @property
    def masonry_ratio(self) -> float:
        """The ratio with the masonry alone, before any reinforcement."""
        vmr = self.vmr
        return self.demand / vmr if vmr > 0.0 else math.inf


@dataclass(frozen=True)
class StoreyCheck:
    """One storey: its weight and shear, and the walls of each direction."""

    index: int
    base: float
    floor: float
    """Elevation of the floor over the storey."""
    floor_area: float
    weight: float
    """Weight of the floor at the top of the storey (slab and half the walls)."""
    force: float
    shear: float
    """Factored storey shear (load factor included)."""
    walls: tuple[WallCheck, ...]

    def in_direction(self, direction: int) -> list[WallCheck]:
        return [w for w in self.walls if w.direction == direction]

    def ratio(self, direction: int) -> float:
        walls = self.in_direction(direction)
        return max((w.ratio for w in walls), default=math.inf)

    def strength(self, direction: int) -> float:
        """The storey shear at which the first wall reaches its strength."""
        ratio = self.ratio(direction)
        return self.shear / ratio if ratio > 0.0 and math.isfinite(ratio) else 0.0


#: The text of each condition, with the values it shows; the interface and the
#: memory translate the template, then fill it.
TEMPLATES = {
    "area": "Floor area {area} m² (at most 250 m²).",
    "storeys": "{n} storey(s) of walls (at most 2).",
    "height": "Height {h} m (at most 5.5 m).",
    "plan_ratio": "Plan {a} × {b} m: ratio {r} (at most 2).",
    "slenderness": "Height over the smaller plan side {r} (at most 1.5).",
    "walls": "Storey {i}: no load-bearing wall along {d}.",
    "perimeter": "Storey {i}, {d}: perimeter walls on side {side} are {l} long; half the plan side is {half}.",
    "eccentricity": "Storey {i}, {d}: eccentricity of the effective areas {e}, 0.1 B = {limit}.",
    "floors": "Floors and roof are slabs that tie the walls together and are rigid in shear.",
    "flexible": "A light (flexible) roof or floor: the simplified method does not apply.",
    "continuity": "At least 75 % of the vertical load on walls continuous from the foundation.",
    "rooms": "Rooms about rectangular, short side at most 4 m.",
    "appendix": "A stair or roof room at most 15 % of the top floor.",
}


def _g(value: float) -> str:
    return shown_number(0.0 if abs(value) < 1e-9 else value)


@dataclass(frozen=True)
class Condition:
    """A condition of the method: met, not met, or the engineer's to confirm."""

    key: str
    status: str
    """``"ok"``, ``"fails"`` or ``"confirm"``."""
    values: tuple[tuple[str, str], ...] = ()

    @property
    def template(self) -> str:
        return TEMPLATES[self.key]

    @property
    def message(self) -> str:
        return fill(self.template, **dict(self.values))

    @property
    def clause(self) -> str:
        return CLAUSES.get("floors" if self.key == "flexible" else self.key, "")


@dataclass
class SimplifiedCheck:
    """The result of :func:`simplified_check`."""

    code_note: str
    coefficient: float
    total_weight: float
    base_shear: float
    storeys: list[StoreyCheck]
    conditions: list[Condition] = field(default_factory=list)
    reinforcement_error: JointReinforcementError | None = None
    """Why no bars could be proposed (the bar breaks the code), or None."""

    @property
    def reinforced(self) -> list[tuple[StoreyCheck, WallCheck]]:
        """The rows that got horizontal reinforcement."""
        return [(s, w) for s in self.storeys for w in s.walls if w.reinforcement is not None]

    @property
    def insufficient(self) -> list[tuple[StoreyCheck, WallCheck]]:
        """Reinforced rows that still do not resist: the wall must change."""
        return [(s, w) for s, w in self.reinforced if w.ratio > 1.0 + 1e-9]

    @property
    def passes(self) -> bool:
        return all(s.ratio(d) <= 1.0 + 1e-9 for s in self.storeys for d in (0, 1))

    @property
    def method_applies(self) -> bool:
        return all(c.status != "fails" for c in self.conditions)


class SimplifiedCheckError(ValueError):
    """The walls cannot be checked (none load-bearing, a 2D model…)."""


# ───────────────────────── geometry ─────────────────────────


def _storey_bases(walls: Sequence[MasonryWall], tol: float) -> list[float]:
    bases: list[float] = []
    for base in sorted(w.base for w in walls):
        if not bases or base - bases[-1] > tol:
            bases.append(base)
    return bases


def _bbox(walls: Sequence[MasonryWall]) -> tuple[float, float, float, float]:
    xs = [p[0] for w in walls for p in (w.start, w.end)]
    ys = [p[1] for w in walls for p in (w.start, w.end)]
    return (min(xs), max(xs), min(ys), max(ys))


def _mean_height(wall: MasonryWall) -> float:
    return 0.5 * (wall.height + wall.height_at(wall.length))


def fae(length: float, height: float) -> float:
    """Factor of effective area of 12.3.2.4.2.a: (1.33 L / H)² ≤ 1."""
    if height <= 0.0:
        return 1.0
    return min(1.0, (1.33 * length / height) ** 2)


# ───────────────────────── the check ─────────────────────────


def simplified_check(
    walls: Sequence[MasonryWall],
    settings: SimplifiedCheckSettings,
    units: UnitSystem = UnitSystem.SI_M_N,
) -> SimplifiedCheck:
    """The quick check of ``walls`` with ``settings``, in the project's units."""
    if not walls:
        raise SimplifiedCheckError("There are no masonry walls to check.")
    m = metres_per_unit(units)
    kn = 1000.0 / newtons_per_unit(units)  # one kN in project forces
    tol = 0.005 / m
    stress = settings.vm_mpa * 1e6 / newtons_per_unit(units) * m**2
    gamma = settings.unit_weight_kn_m3 * kn * m**3
    floor_load = (settings.floor_dead_kpa + settings.floor_live_kpa) * kn * m**2
    roof_load = (settings.floor_dead_kpa + settings.roof_live_kpa) * kn * m**2
    bases = _storey_bases(walls, tol)
    groups = [[w for w in walls if abs(w.base - b) <= tol] for b in bases]

    # Weights of the floors: the slab and half the walls under and over it.
    wall_weight = [sum(gamma * w.thickness * w.length * _mean_height(w) for w in g) for g in groups]
    areas: list[float] = []
    for k, group in enumerate(groups):
        if k < len(settings.floor_areas_m2):
            areas.append(settings.floor_areas_m2[k] / m**2)
        else:
            x0, x1, y0, y1 = _bbox(group)
            areas.append((x1 - x0) * (y1 - y0))
    weights = []
    for k in range(len(groups)):
        roof = k + 1 == len(groups)
        above = 0.0 if roof else wall_weight[k + 1]
        load = roof_load if roof else floor_load
        weights.append(load * areas[k] + 0.5 * wall_weight[k] + 0.5 * above)
    floors = [max(w.top for w in g) for g in groups]
    lowest = bases[0]
    heights = [f - lowest for f in floors]

    params = settings.elf_parameters()
    reduced = (
        settings.coefficient is None
        and settings.reduced_coefficient
        and settings.seismic_code in REDUCED_CODES
    )
    if settings.coefficient is not None or reduced:
        if settings.coefficient is not None:
            c = settings.coefficient
            note = f"c = {format_number(c)} given by hand"
        else:
            c, note = _rnc07_reduced(settings, heights[-1] * m)
        total = float(sum(weights))
        moments = [w * h for w, h in zip(weights, heights, strict=True)]
        forces = [c * total * s / sum(moments) for s in moments]
    else:
        code = seismic_code(params.code)
        code.check_hazard(params)
        found = code.base_shear(params, weights, heights)
        forces = [float(f) for f in found.forces]
        c, note = found.coefficient, found.note
    total_weight = float(sum(weights))
    base_shear = float(sum(forces))

    storeys: list[StoreyCheck] = []
    by_id = {w.id: w for w in walls}
    stress_unit = 1e6 / newtons_per_unit(units) * m**2  # one MPa in project stresses
    reinforcement_error: JointReinforcementError | None = None
    if settings.horizontal_reinforcement:
        try:
            check_bar(settings.bar_diameter_mm, settings.fyh_mpa, settings.joint_mm)
        except JointReinforcementError as exc:
            reinforcement_error = exc
    for k, group in enumerate(groups):
        shear = settings.load_factor * float(sum(forces[k:]))
        # Gravity on the storey's walls at mid-height: the floors above, and the
        # upper half of the storey's own walls.
        gravity = float(sum(weights[k:]))
        bearing = [w for w in group if w.load_bearing]
        total_length = sum(w.length for w in bearing) or 1.0
        checks: list[WallCheck] = []
        for direction in (0, 1):
            rows = []
            for wall in bearing:
                ux, uy = wall.direction
                share = ux * ux if direction == 0 else uy * uy
                if share < 1e-6:
                    continue
                height = _mean_height(wall)
                at = wall.thickness * wall.length * share
                factor = fae(wall.length, height)
                p = gravity * wall.length / total_length * share
                vmr = settings.fr * (0.5 * stress * at + 0.3 * p)
                vmr = min(vmr, 1.5 * settings.fr * stress * at)
                rows.append((wall, share, height, at, factor, at * factor, p, vmr))
            ae_total = sum(r[5] for r in rows)
            for wall, share, height, at, factor, ae, p, vmr in rows:
                demand = shear * ae / ae_total if ae_total > 0.0 else 0.0
                checks.append(
                    WallCheck(
                        wall.id,
                        wall.name or f"Wall {wall.id}",
                        direction,
                        wall.length,
                        height,
                        share,
                        at,
                        factor,
                        ae,
                        p,
                        demand,
                        vmr,
                    )
                )
        if settings.horizontal_reinforcement and reinforcement_error is None:
            try:
                checks = _reinforce(checks, by_id, settings, stress_unit, m)
            except JointReinforcementError as exc:
                reinforcement_error = exc
        storeys.append(
            StoreyCheck(
                k + 1,
                bases[k],
                floors[k],
                areas[k],
                weights[k],
                forces[k],
                shear,
                tuple(checks),
            )
        )
    result = SimplifiedCheck(note, c, total_weight, base_shear, storeys)
    result.reinforcement_error = reinforcement_error
    result.conditions = _conditions(groups, storeys, areas, heights, settings, m)
    return result


def _reinforce(
    checks: list[WallCheck],
    walls: dict[int, MasonryWall],
    settings: SimplifiedCheckSettings,
    mpa: float,
    m: float,
) -> list[WallCheck]:
    """Bars in the joints of every wall of ``checks`` whose masonry falls short.

    A wall that falls short in one direction gets the bars along its whole
    length, so they count in both directions (12.4.3.3.2 on its ``AT`` there).
    """
    short = {c.wall_id for c in checks if c.ratio > 1.0 + 1e-9}
    if not short:
        return checks
    stress = vsr_stress_mpa(settings.hollow_pieces) * mpa
    layouts: dict[float, JointLayout] = {}
    out = []
    for c in checks:
        if c.wall_id not in short:
            out.append(c)
            continue
        t_mm = round(walls[c.wall_id].thickness * m * 1000.0, 6)
        if t_mm not in layouts:
            layouts[t_mm] = joint_layout(
                t_mm,
                settings.bar_diameter_mm,
                settings.fyh_mpa,
                settings.course_mm,
                settings.joint_mm,
            )
        vsr = settings.fr * stress * c.at
        out.append(replace(c, capacity=c.capacity + vsr, vsr=vsr, reinforcement=layouts[t_mm]))
    return out


#: Seismic codes with reduced coefficients for their own simplified method.
REDUCED_CODES = frozenset({"rnc07"})


def _rnc07_reduced(settings: SimplifiedCheckSettings, height_m: float) -> tuple[float, str]:
    """c_R of RNC-07 Art. 31 for a building ``height_m`` tall."""
    try:
        return rnc07.reduced_coefficient(
            rnc07.zone_for_a0(settings.a0),
            settings.soil,
            height_m,
            hollow=settings.hollow_pieces,
            group=settings.importance_class,
            rigid=settings.rigid_floors,
            a0=settings.a0,
        )
    except rnc07.Rnc07Error as exc:
        raise SimplifiedCheckError(str(exc)) from exc


def project_simplified_check(project: Project) -> SimplifiedCheck:
    """:func:`simplified_check` of the project's walls with its settings."""
    if project.ndm != 3:
        raise SimplifiedCheckError("The simplified check needs a 3D model.")
    settings = project.masonry_check or SimplifiedCheckSettings()
    try:
        return simplified_check(project.masonry_walls, settings, project.meta.units)
    except ElfError as exc:
        raise SimplifiedCheckError(str(exc)) from exc


# ───────────────────────── conditions ─────────────────────────


def _conditions(
    groups: list[list[MasonryWall]],
    storeys: list[StoreyCheck],
    areas: list[float],
    heights: list[float],
    settings: SimplifiedCheckSettings,
    m: float,
) -> list[Condition]:
    out: list[Condition] = []

    def check(key: str, ok: bool, **values: str) -> None:
        out.append(Condition(key, "ok" if ok else "fails", tuple(values.items())))

    area_m2 = sum(areas) * m * m
    check("area", area_m2 <= MAX_AREA_M2 + 1e-6, area=_g(area_m2))
    check("storeys", len(groups) <= MAX_STOREYS, n=str(len(groups)))
    height_m = heights[-1] * m
    check("height", height_m <= MAX_HEIGHT_M + 1e-6, h=_g(height_m))
    x0, x1, y0, y1 = _bbox(groups[0])
    small, large = min(x1 - x0, y1 - y0), max(x1 - x0, y1 - y0)
    ratio = large / small if small > 0.0 else math.inf
    check(
        "plan_ratio",
        ratio <= MAX_PLAN_RATIO + 1e-9,
        a=_g(large * m),
        b=_g(small * m),
        r=shown_number(ratio),
    )
    slender = heights[-1] / small if small > 0.0 else math.inf
    check("slenderness", slender <= MAX_SLENDERNESS + 1e-9, r=shown_number(slender))
    for storey, group in zip(storeys, groups, strict=True):
        bearing = [w for w in group if w.load_bearing]
        for direction, label in ((0, "X"), (1, "Y")):
            walls = storey.in_direction(direction)
            if not walls:
                check("walls", False, i=str(storey.index), d=label)
                continue
            out.extend(_perimeter(storey.index, bearing, direction, label))
            out.append(_eccentricity(storey.index, bearing, walls, direction, label))
    if settings.rigid_floors:
        out.append(Condition("floors", "confirm"))
    else:
        out.append(Condition("flexible", "fails"))
    out.extend(Condition(key, "confirm") for key in ("continuity", "rooms", "appendix"))
    return out


def _perimeter(index: int, walls: list[MasonryWall], direction: int, label: str) -> list[Condition]:
    """12.3.2.4.2 c: two parallel perimeter walls, each at least half the plan side."""
    x0, x1, y0, y1 = _bbox(walls)
    side = (x1 - x0) if direction == 0 else (y1 - y0)
    across = 1 if direction == 0 else 0
    lo, hi = (y0, y1) if direction == 0 else (x0, x1)
    tol = max(w.thickness for w in walls)
    other = "Y" if direction == 0 else "X"
    found: list[Condition] = []
    for edge in (lo, hi):
        length = 0.0
        for w in walls:
            a, b = w.start[across], w.end[across]
            ux, uy = w.direction
            along = ux * ux if direction == 0 else uy * uy
            if along > 0.98 and abs(a - edge) <= tol and abs(b - edge) <= tol:
                length += w.length
        ok = side > 0.0 and length >= MIN_PERIMETER_SHARE * side - 1e-9
        values = {
            "i": str(index),
            "d": label,
            "side": f"{other} = {_g(edge)}",
            "l": _g(length),
            "half": _g(0.5 * side),
        }
        found.append(Condition("perimeter", "ok" if ok else "fails", tuple(values.items())))
    return found


def _eccentricity(
    index: int,
    walls: list[MasonryWall],
    checks: list[WallCheck],
    direction: int,
    label: str,
) -> Condition:
    """12.3.2.4.2 b: es = |Σ AE x| / Σ AE ≤ 0.1 B, about the centre of the plan."""
    x0, x1, y0, y1 = _bbox(walls)
    across = 1 if direction == 0 else 0
    centre = 0.5 * (y0 + y1) if direction == 0 else 0.5 * (x0 + x1)
    b = (y1 - y0) if direction == 0 else (x1 - x0)
    by_id = {w.id: w for w in walls}
    total = sum(c.ae for c in checks)
    moment = 0.0
    for c in checks:
        wall = by_id[c.wall_id]
        mid = wall.point_at(wall.length / 2)
        moment += c.ae * (mid[across] - centre)
    es = abs(moment) / total if total > 0.0 else 0.0
    ok = b > 0.0 and es <= MAX_ECCENTRICITY * b + 1e-9
    values = {"i": str(index), "d": label, "e": _g(es), "limit": _g(MAX_ECCENTRICITY * b)}
    return Condition("eccentricity", "ok" if ok else "fails", tuple(values.items()))


__all__ = [
    "CLAUSES",
    "DEFAULT_VM_MPA",
    "FR_SHEAR",
    "TEMPLATES",
    "Condition",
    "SimplifiedCheck",
    "SimplifiedCheckError",
    "SimplifiedCheckSettings",
    "StoreyCheck",
    "WallCheck",
    "fae",
    "project_simplified_check",
    "simplified_check",
]
