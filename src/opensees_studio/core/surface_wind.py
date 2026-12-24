"""Wind on the roof and the cladding of any model, as loads on its members and shells.

Define → Wind on Roof and Cladding takes the members the cladding hangs from
(purlins, girts, rafters, columns) or the shells that are the envelope
themselves, in a model that may come from anywhere, and loads them with one of
two winds:

* ``"main"`` — the main system: the pressures of :mod:`~opensees_studio.core.wind`
  (RNC-07 Tabla 8, ASCE 7-16 chapter 27) for each direction the wind blows
  towards, **with the uplift of the roof**. The walls go on their members, or as
  the storey forces of :mod:`~opensees_studio.core.storey_wind` in the same case,
  or not at all.
* ``"cladding"`` — components and cladding (RNC-07 Arto. 58, ASCE 7-16 chapter
  30): two cases, the greatest suction and the greatest push of
  :mod:`~opensees_studio.core.cladding_wind`, by zones and by the area of each
  element.

**The envelope** is read from the model. Its plan is the box around the
joints; its roof is fitted to the chosen members (or shells) that are not on a
wall: flat, one slope or two, with the ridge along X or Y. A roof that is none
of those is refused.

**Which element carries what.** A chosen member is on a wall when both ends lie
on a face of the box, and on the roof when both ends lie on the fitted roof; it
may be on several (an eave beam, a corner column). On each surface only one
family of parallel members carries the cladding, the one with the closest
lines: purlins rather than rafters, girts rather than columns. A member takes
the strip half way to its neighbour on each side, and all of it up to the edge
of the surface where it has none; the strip under the lowest girt goes half to
the ground. The rest of what was chosen is left out and counted in the notes.

The load of a strip is the average pressure across it, constant between the
places along the member where a zone changes, normal to the surface. A shell
takes the pressure at its centre along its normal.

Cases are named ``WIND +X``, ``WIND -X`` … (``A``/``B`` for ASCE 7) and
``WIND CC SUCTION`` / ``WIND CC PUSH``; a suction has no opposite, so the
combination generator takes each with one sign
(:func:`opensees_studio.core.combinations.is_one_signed_wind`).

3D models only. SI inside, the project's units at the door. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import numpy as np

from opensees_studio.core.area_loads import shell_normal
from opensees_studio.core.cladding_wind import (
    SUCTION,
    CladdingCase,
    asce7_cladding_cases,
    asce7_edge_distance,
    asce7_roof_map,
    rnc07_cladding_cases,
    zone_names,
)
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES, SHELL_ELEMENT_CLASSES
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.geometry.quadrature import face_tributary_areas
from opensees_studio.core.loads import (
    NodalLoad,
    SurfaceLoad,
    TrapezoidalElementLoad,
    UniformElementLoad,
)
from opensees_studio.core.number_format import format_number
from opensees_studio.core.storey_wind import (
    WindLoadParameters,
    storey_wind_forces,
    wind_nodal_forces,
)
from opensees_studio.core.storeys import base_elevation
from opensees_studio.core.units import metres_per_unit, newtons_per_unit
from opensees_studio.core.wind import (
    DIRECTIONS,
    BuildingShape,
    Surface,
    WindCase,
    WindError,
    asce7_wind_cases,
    rnc07_regional_speed,
    rnc07_wind_cases,
)

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

MAIN, CLADDING = "main", "cladding"

#: What happens to the walls in the main action.
WALLS_ON_MEMBERS, WALLS_AS_STOREYS, WALLS_NONE = "members", "storeys", "none"

ROOF = "roof"

Note = tuple[str, dict[str, str]]
"""A line for the preview: a text of the catalog and the values that go in it."""

FLAT_NOTE = "Flat roof at {eave} m, {x} x {y} m in plan."
GABLE_NOTE = (
    "Gable roof with the ridge along {axis}, {angle}°, eaves at {eave} m, ridge at {top} m, "
    "{x} x {y} m in plan."
)
MONO_NOTE = (
    "Single-pitched roof, level along {axis}, {angle}°, from {eave} m to {top} m, "
    "{x} x {y} m in plan."
)
LEFT_NOTE = (
    "{n} chosen element(s) take no load: they are not on the surfaces asked for, or a closer "
    "family of members carries the cladding there."
)
ASCE_ZONES_NOTE = "ASCE 7-16 Figures {figures}: zones {zones}; a = {a} m."
RNC_ZONES_NOTE = "RNC-07 Tabla 16: zones {zones}; edge strip b/10 = {strip} m."
NOTES = (FLAT_NOTE, GABLE_NOTE, MONO_NOTE, LEFT_NOTE, ASCE_ZONES_NOTE, RNC_ZONES_NOTE)


@dataclass(frozen=True)
class SurfaceWindParameters:
    """What Define → Wind on Roof and Cladding asks."""

    wind: WindLoadParameters = field(default_factory=WindLoadParameters)
    """Code, speed, exposure and factors, as in Define → Wind Loads."""
    action: str = MAIN
    roof: bool = True
    walls: str = WALLS_ON_MEMBERS
    openings: str = "closed"
    """``core.wind.OPENINGS``; a wall by its global face (``x0`` is the smallest X)."""
    directions: tuple[str, ...] = DIRECTIONS
    """Global directions the wind blows towards (main action)."""
    area: float = 0.0
    """Cladding: the effective wind area of every element, in the project's
    length²; 0 takes each element's own."""


# ─────────────────────────── the envelope ───────────────────────────
@dataclass(frozen=True)
class Envelope:
    """The box and the roof of a model, and the way back to global axes.

    ``u`` runs across the ridge from the low edge, ``v`` along it, both in
    metres from a corner of the plan; heights are from the base.
    """

    shape: BuildingShape
    origin: tuple[float, float, float]
    """The corner u = v = 0 at the base, model units."""
    across: int
    """Global axis of u: 0 = X, 1 = Y."""
    mirrored: bool
    """u runs against its global axis (a single slope that falls with it)."""
    metres: float

    def local(self, point: Sequence[float] | np.ndarray) -> np.ndarray:
        """``(u, v, height)`` of a global point, metres."""
        d = (np.asarray(point, dtype=float) - np.asarray(self.origin)) * self.metres
        u = -d[self.across] if self.mirrored else d[self.across]
        return np.array([u, d[1 - self.across], d[2]])

    def world(self, vector: Sequence[float] | np.ndarray) -> np.ndarray:
        """A ``(u, v, z)`` vector in global axes."""
        out = np.zeros(3)
        out[self.across] = -vector[0] if self.mirrored else vector[0]
        out[1 - self.across] = vector[1]
        out[2] = vector[2]
        return out

    def wall(self, name: str) -> str:
        """The face of :attr:`shape` a global face is, and the other way round."""
        axis, end = "xy".index(name[0]), int(name[1])
        if axis == self.across:
            return f"x{1 - end if self.mirrored else end}"
        return f"y{end}"

    def global_wall(self, name: str) -> str:
        """The global face (``x0`` …) of a face of :attr:`shape`."""
        end = int(name[1])
        if name[0] == "x":
            return f"{'xy'[self.across]}{1 - end if self.mirrored else end}"
        return f"{'xy'[1 - self.across]}{end}"

    def direction(self, name: str) -> str:
        """A global wind direction as one of :attr:`shape`."""
        sign, axis = name[0], "XY".index(name[1])
        if axis != self.across:
            return f"{sign}Y"
        if self.mirrored:
            sign = "-" if sign == "+" else "+"
        return f"{sign}X"

    def describe(self) -> Note:
        """One line for the preview."""
        s = self.shape
        values = {
            "x": format_number(s.width if self.across == 0 else s.length),
            "y": format_number(s.length if self.across == 0 else s.width),
            "eave": format_number(s.eave_height),
        }
        if s.is_flat:
            return FLAT_NOTE, values
        values |= {
            "axis": "XY"[1 - self.across],
            "angle": format_number(s.roof_angle),
            "top": format_number(s.ridge_height),
        }
        return (GABLE_NOTE if s.roof == "gable" else MONO_NOTE), values


@dataclass(frozen=True)
class _Item:
    """A chosen member or shell in global coordinates, model units."""

    element_id: int
    points: np.ndarray
    angle: float
    is_shell: bool

    @property
    def vertical(self) -> bool:
        if self.is_shell:
            return bool(abs(shell_normal(self.points)[2]) < 0.1)
        d = self.points[1] - self.points[0]
        return bool(abs(d[2]) > 0.99 * np.linalg.norm(d))


def _items(project: Project, element_ids: Iterable[int]) -> tuple[list[_Item], int]:
    """The chosen frames and shells, and how many others were chosen."""
    wanted = set(element_ids)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    out: list[_Item] = []
    other = 0
    for e in project.elements:
        if e.id not in wanted:
            continue
        if isinstance(e, FRAME_ELEMENT_CLASSES):
            points = np.array([coords[n] for n in e.nodes[:2]])
            if float(np.linalg.norm(points[1] - points[0])) > 0.0:
                out.append(_Item(e.id, points, float(e.local_axis_angle), False))
        elif isinstance(e, SHELL_ELEMENT_CLASSES):
            out.append(_Item(e.id, np.array([coords[n] for n in e.nodes]), 0.0, True))
        else:
            other += 1
    return out, other


def _on_face(item: _Item, axis: int, value: float, tol: float) -> bool:
    return bool(np.all(np.abs(item.points[:, axis] - value) <= tol))


def _roof_fit(
    points: np.ndarray, lo: np.ndarray, size: np.ndarray, base: float
) -> tuple[str, int, bool, float, float]:
    """``(roof, across axis, mirrored, eave height, slope)`` of the points, model units."""
    # A truss gives points one above another: the roof is the top one.
    tops: dict[tuple[int, int], np.ndarray] = {}
    grain = 1e-3 * float(size.min())
    for p in points:
        key = (round(float(p[0]) / grain), round(float(p[1]) / grain))
        if key not in tops or p[2] > tops[key][2]:
            tops[key] = p
    top = np.array(list(tops.values()))
    z = top[:, 2] - base
    tight, loose = 1e-3 * float(size.min()), 1e-2 * float(size.min())
    found: list[tuple[float, str, int, bool, float, float]] = [
        (float(np.max(np.abs(z - z.mean()))), "flat", 0, False, float(z.mean()), 0.0)
    ]
    for axis in (0, 1):
        run = top[:, axis] - lo[axis]
        for roof, s in (("mono", run), ("gable", np.minimum(run, size[axis] - run))):
            if float(np.ptp(s)) <= tight:
                continue
            matrix = np.column_stack([np.ones_like(s), s])
            (eave, slope), *_ = np.linalg.lstsq(matrix, z, rcond=None)
            error = float(np.max(np.abs(matrix @ np.array([eave, slope]) - z)))
            mirrored = roof == "mono" and slope < 0.0
            if mirrored:
                eave, slope = eave + slope * size[axis], -slope
            if slope < 0.0:
                continue  # a valley
            found.append((error, roof, axis, mirrored, float(eave), float(slope)))
    fits = [f for f in found if f[0] <= tight] or sorted(
        (f for f in found if f[0] <= loose), key=lambda f: f[0]
    )
    if not fits:
        raise WindError(
            "The chosen members that are not on a wall do not lie on a flat, single-pitched or "
            "gable roof. Choose only the members (or shells) the roof and the cladding rest on."
        )
    _error, roof, axis, mirrored, eave, slope = fits[0]
    return roof, axis, mirrored, eave, slope


def find_envelope(project: Project, element_ids: Iterable[int]) -> Envelope:
    """The envelope of ``project`` with the roof the chosen elements lie on.

    Raises:
        WindError: for a 2D model, or when no box or roof can be read.
    """
    if project.ndm != 3:
        raise WindError("The wind on roof and cladding needs a 3D model.")
    items, _other = _items(project, element_ids)
    if not items:
        raise WindError("Choose the members or shells that carry the roof or the cladding.")
    coords = np.array([n.coords for n in project.nodes], dtype=float)
    lo, hi = coords.min(axis=0), coords.max(axis=0)
    size = (hi - lo)[:2]
    if float(size.min()) <= 0.0:
        raise WindError("The model has no extent in plan along X and Y.")
    base = base_elevation(project)
    tol = 1e-2 * float(size.min())
    sloped = [i for i in items if not i.vertical]
    inside = [
        i
        for i in sloped
        if not any(_on_face(i, axis, end[axis], tol) for axis in (0, 1) for end in (lo, hi))
    ]
    chosen = inside or sloped
    metres = metres_per_unit(project.meta.units)
    if chosen:
        points = np.vstack([i.points for i in chosen])
        roof, across, mirrored, eave, slope = _roof_fit(points, lo, size, base)
    else:
        roof, across, mirrored, eave, slope = "flat", 0, False, float(hi[2]) - base, 0.0
    if eave <= 0.0:
        raise WindError("The model has no height above its base to take the wind.")
    origin = [float(lo[0]), float(lo[1]), base]
    if mirrored:
        origin[across] = float(hi[across])
    shape = BuildingShape(
        width=float(size[across]) * metres,
        length=float(size[1 - across]) * metres,
        eave_height=eave * metres,
        roof=roof,
        slope=slope,
    )
    return Envelope(shape, (origin[0], origin[1], origin[2]), across, mirrored, metres)


# ─────────────────────────── strips ───────────────────────────
@dataclass(frozen=True)
class Strip:
    """A strip of one surface a member carries.

    The surface's coordinates are ``(u, v)`` on the roof and ``(position along
    the wall, height)`` on a wall. The member runs along coordinate ``along``
    (0 or 1) from ``start`` to ``end``; the strip covers ``a`` to ``b`` of the other.
    """

    element_id: int
    surface: str
    along: int
    start: float
    end: float
    a: float
    b: float
    width: float
    """Width measured on the surface, metres."""
    normal: tuple[float, float, float]
    """Outward normal, global axes."""

    def mean(self, pressure: Surface, r0: float, r1: float) -> float:
        """Average pressure between two fractions of the member."""
        c0 = self.start + r0 * (self.end - self.start)
        c1 = self.start + r1 * (self.end - self.start)
        if self.along == 0:
            return pressure.mean(min(c0, c1), max(c0, c1), self.a, self.b)
        return pressure.mean(self.a, self.b, min(c0, c1), max(c0, c1))

    def cuts(self, pressure: Surface) -> list[float]:
        """Fractions of the member where a zone changes."""
        breaks = pressure.breaks_s if self.along == 0 else pressure.breaks_t
        span = self.end - self.start
        if abs(span) < 1e-9:
            return []
        return [r for r in ((c - self.start) / span for c in breaks) if 1e-6 < r < 1.0 - 1e-6]


@dataclass(frozen=True)
class Panel:
    """A shell of the envelope: the point its pressure is read at."""

    element_id: int
    surface: str
    s: float
    t: float
    area: float
    """m²."""
    normal: tuple[float, float, float]
    """Outward normal, global axes."""
    sign: float
    """+1 when the shell's own normal points outwards."""


@dataclass
class Layout:
    """What each chosen element carries."""

    envelope: Envelope
    strips: dict[int, list[Strip]]
    panels: list[Panel]
    lengths: dict[int, float]
    """Member id -> its length, metres."""
    notes: list[Note] = field(default_factory=list)

    def surfaces(self) -> set[str]:
        """The surfaces that get a load."""
        return {s.surface for strips in self.strips.values() for s in strips} | {
            p.surface for p in self.panels
        }


@dataclass(frozen=True)
class _Line:
    """A member on a surface: its place across the family and its range along it."""

    element_id: int
    at: float
    start: float
    end: float


def _spacing(lines: Sequence[_Line], extent: float, tol: float) -> float:
    """The usual distance between neighbouring lines of a family; the extent for one line."""
    places: list[float] = []
    for at in sorted(line.at for line in lines):
        if not places or at - places[-1] > tol:
            places.append(at)
    if len(places) < 2:
        return extent
    return float(np.median(np.diff(places)))


def _half_strips(
    lines: Sequence[_Line], limits: Callable[[float], tuple[float, float]], ground: bool, tol: float
) -> list[tuple[_Line, float, float]]:
    """``(line, from, to)`` across the family: half way to each neighbour, all of it to the edge.

    ``limits`` gives the ends of the surface at a place along the family;
    ``ground`` leaves the lower half of the lowest strip to the ground.
    """
    at = np.array([line.at for line in lines])
    first = np.array([min(line.start, line.end) for line in lines])
    last = np.array([max(line.start, line.end) for line in lines])
    out = []
    for line in lines:
        middle = 0.5 * (line.start + line.end)
        beside = at[(first <= middle) & (middle <= last)]
        below, above = beside[beside < line.at - tol], beside[beside > line.at + tol]
        lo, hi = limits(middle)
        if below.size:
            a = 0.5 * (line.at + float(below.max()))
        else:
            a = 0.5 * (line.at + lo) if ground else lo
        b = 0.5 * (line.at + float(above.min())) if above.size else hi
        out.append((line, min(a, line.at), max(b, line.at)))
    return out


def _wall_length(shape: BuildingShape, wall: str) -> float:
    return shape.length if wall[0] == "x" else shape.width


def _wall_normal(wall: str) -> tuple[float, float, float]:
    sign = 1.0 if wall[1] == "1" else -1.0
    return (sign, 0.0, 0.0) if wall[0] == "x" else (0.0, sign, 0.0)


def _wall_top(shape: BuildingShape, wall: str, s: float) -> float:
    if wall[0] == "y":
        return shape.roof_height(s)
    return shape.roof_height(0.0 if wall == "x0" else shape.width)


def plan_layout(project: Project, element_ids: Iterable[int], *, roof: bool, walls: bool) -> Layout:
    """Share the roof and the walls between the chosen elements (see the module's docstring).

    Raises:
        WindError: when no envelope can be read or no chosen element is on it.
    """
    ids = list(element_ids)
    env = find_envelope(project, ids)
    shape = env.shape
    items, other = _items(project, ids)
    tol = 1e-2 * min(shape.width, shape.length)
    strips: dict[int, list[Strip]] = {}
    panels: list[Panel] = []
    lengths: dict[int, float] = {}
    families: dict[str, dict[int, list[_Line]]] = {}
    placed: set[int] = set()

    for item in items:
        local = np.array([env.local(p) for p in item.points])
        faces: list[str] = []
        if walls:
            for name, axis, value in (
                ("x0", 0, 0.0),
                ("x1", 0, shape.width),
                ("y0", 1, 0.0),
                ("y1", 1, shape.length),
            ):
                if np.all(np.abs(local[:, axis] - value) <= tol):
                    faces.append(name)
        heights = np.array([shape.roof_height(float(p[0])) for p in local])
        if roof and not item.vertical and np.all(np.abs(local[:, 2] - heights) <= tol):
            faces.append(ROOF)
        if item.is_shell:
            if not faces:
                continue
            area = float(np.sum(face_tributary_areas(item.points))) * env.metres**2
            centre = local.mean(axis=0)
            face = faces[0]
            if face == ROOF:
                outward = env.world(_roof_normal(shape, float(centre[0])))
                s, t = float(centre[0]), float(centre[1])
            else:
                outward = env.world(_wall_normal(face))
                s, t = float(centre[1 if face[0] == "x" else 0]), float(centre[2])
            sign = 1.0 if float(shell_normal(item.points) @ outward) >= 0.0 else -1.0
            nx, ny, nz = (float(c) for c in outward)
            panels.append(Panel(item.element_id, face, s, t, area, (nx, ny, nz), sign))
            placed.add(item.element_id)
            continue
        lengths[item.element_id] = float(np.linalg.norm(local[1] - local[0]))
        for face in faces:
            pair = local[:, [0, 1]] if face == ROOF else local[:, [1 if face[0] == "x" else 0, 2]]
            for along in (0, 1):
                if (
                    abs(pair[1, 1 - along] - pair[0, 1 - along])
                    <= tol
                    < abs(pair[1, along] - pair[0, along])
                ):
                    families.setdefault(face, {}).setdefault(along, []).append(
                        _Line(
                            item.element_id,
                            float(pair[:, 1 - along].mean()),
                            float(pair[0, along]),
                            float(pair[1, along]),
                        )
                    )

    for face, by_axis in families.items():
        if face == ROOF:
            extents = (shape.length, shape.width)  # across a family along u is v, and back
            prefer = 1  # purlins, along the ridge
        else:
            extents = (_wall_top(shape, face, 0.5 * shape.width), _wall_length(shape, face))
            prefer = 1  # columns and studs
        gap = {along: _spacing(lines, extents[along], tol) for along, lines in by_axis.items()}
        along = min(gap, key=lambda k: (round(gap[k], 6), k != prefer))
        lines = by_axis[along]

        def limits(
            at: float,
            face: str = face,
            along: int = along,
            extents: tuple[float, float] = extents,
        ) -> tuple[float, float]:
            if face != ROOF and along == 0:
                return 0.0, _wall_top(shape, face, at)
            return 0.0, extents[along]

        ground = face != ROOF and along == 0
        for line, a, b in _half_strips(lines, limits, ground, tol):
            placed.add(line.element_id)
            for part_a, part_b, normal, stretch in _parts(shape, face, along, line, a, b):
                if part_b - part_a <= 1e-9:
                    continue
                nx, ny, nz = (float(c) for c in env.world(normal))
                strips.setdefault(line.element_id, []).append(
                    Strip(
                        line.element_id,
                        face,
                        along,
                        line.start,
                        line.end,
                        part_a,
                        part_b,
                        (part_b - part_a) * stretch,
                        (nx, ny, nz),
                    )
                )
    if not strips and not panels:
        raise WindError("None of the chosen elements lies on the roof or the walls asked for.")
    notes = [env.describe()]
    left = len(items) - len(placed) + other
    if left:
        notes.append((LEFT_NOTE, {"n": str(left)}))
    return Layout(env, strips, panels, lengths, notes)


def _roof_normal(shape: BuildingShape, u: float) -> tuple[float, float, float]:
    if shape.is_flat:
        return (0.0, 0.0, 1.0)
    rise = -1.0 if shape.roof == "gable" and u > 0.5 * shape.width else 1.0
    size = math.hypot(1.0, shape.slope)
    return (-rise * shape.slope / size, 0.0, 1.0 / size)


def _parts(
    shape: BuildingShape, face: str, along: int, line: _Line, a: float, b: float
) -> list[tuple[float, float, tuple[float, float, float], float]]:
    """``(from, to, outward normal, surface per plan width)``: a strip over the ridge is two."""
    if face != ROOF:
        return [(a, b, _wall_normal(face), 1.0)]
    if along == 0:  # a rafter: its strip runs along the ridge, one slope
        return [(a, b, _roof_normal(shape, 0.5 * (line.start + line.end)), 1.0)]
    stretch = math.hypot(1.0, shape.slope) if not shape.is_flat else 1.0
    cuts = [a, b]
    half = 0.5 * shape.width
    if shape.roof == "gable" and a < half < b:
        cuts = [a, half, b]
    return [
        (p, q, _roof_normal(shape, 0.5 * (p + q)), stretch) for p, q in itertools.pairwise(cuts)
    ]


# ─────────────────────────── cases ───────────────────────────
@dataclass
class SurfaceWindCase:
    """One load case, ready for a Plain pattern, in the project's units."""

    name: str
    element_loads: list[UniformElementLoad] = field(default_factory=list)
    distributed_loads: list[TrapezoidalElementLoad] = field(default_factory=list)
    surface_loads: list[SurfaceLoad] = field(default_factory=list)
    nodal_loads: list[NodalLoad] = field(default_factory=list)
    resultant: tuple[float, float, float] = (0.0, 0.0, 0.0)
    """Global force of the whole case."""
    pressures: dict[str, tuple[float, float]] = field(default_factory=dict)
    """``"roof"`` and ``"walls"`` -> least and greatest net pressure, force / length²."""

    def lists(self) -> dict[str, list[Any]]:
        """The lists of a ``PlainLoadPattern`` this case fills."""
        return {
            "nodal_loads": list(self.nodal_loads),
            "element_loads": list(self.element_loads),
            "distributed_loads": list(self.distributed_loads),
            "surface_loads": list(self.surface_loads),
        }


@dataclass
class SurfaceWindResult:
    """Every case of one run of the dialog."""

    layout: Layout
    cases: list[SurfaceWindCase]
    notes: list[Note]


PressureOf = Callable[[str, float], Surface]
"""``(surface of the envelope, element area in m²) -> pressure over it, N/m²``."""


def _main_pressure(case: WindCase, shape: BuildingShape) -> PressureOf:
    def pressure(surface: str, _area: float) -> Surface:
        if surface != ROOF:
            zones = case.wall_zones.get(surface)
            if zones is not None:
                return zones
            profile = case.walls[surface]
            return Surface(lambda _s, z: profile.at(z), (), profile.breaks)

        def fn(u: float, v: float) -> float:
            load = case.roof_load_at(u)
            if load.zones is not None:
                return load.zones.at(u, v)
            return load.profile.at(u if load.axis == "x" else v)

        breaks_u: set[float] = {0.5 * shape.width} if shape.roof == "gable" else set()
        breaks_v: set[float] = set()
        for load in case.roof:
            if load.zones is not None:
                breaks_u.update(load.zones.breaks_s)
                breaks_v.update(load.zones.breaks_t)
            else:
                (breaks_u if load.axis == "x" else breaks_v).update(load.profile.breaks)
        return Surface(fn, tuple(sorted(breaks_u)), tuple(sorted(breaks_v)))

    return pressure


def _cladding_pressure(case: CladdingCase) -> PressureOf:
    return lambda surface, area: case.roof(area) if surface == ROOF else case.wall(surface, area)


def _load_case(
    project: Project, layout: Layout, name: str, pressure: PressureOf, areas: dict[int, float]
) -> SurfaceWindCase:
    """One case: ``pressure`` over every strip and panel of ``layout``."""
    units = project.meta.units
    metre, newton = metres_per_unit(units), newtons_per_unit(units)
    line_unit = metre / newton  # N/m -> force/length
    area_unit = metre**2 / newton
    coords = {n.id: n.coords for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    out = SurfaceWindCase(name)
    total = np.zeros(3)
    ranges: dict[str, list[float]] = {}
    for element_id, strips in sorted(layout.strips.items()):
        element: Any = elements[element_id]
        axes = frame_local_axes(
            3, coords[element.nodes[0]], coords[element.nodes[1]], element.local_axis_angle
        )
        assert axes is not None  # _items leaves zero-length members out
        surfaces = [pressure(s.surface, areas[element_id]) for s in strips]
        cuts = {0.0, 1.0}
        for strip, surface in zip(strips, surfaces, strict=True):
            cuts.update(round(c, 9) for c in strip.cuts(surface))
        pieces: list[tuple[float, float, np.ndarray]] = []
        for r0, r1 in itertools.pairwise(sorted(cuts)):
            force = np.zeros(3)
            for strip, surface in zip(strips, surfaces, strict=True):
                value = strip.mean(surface, r0, r1)
                key = ROOF if strip.surface == ROOF else "walls"
                ranges.setdefault(key, []).append(value)
                force -= value * strip.width * np.array(strip.normal)
            total += force * layout.lengths[element_id] * (r1 - r0)
            if pieces and np.allclose(pieces[-1][2], force, rtol=1e-9, atol=1e-9):
                pieces[-1] = (pieces[-1][0], r1, force)
            else:
                pieces.append((r0, r1, force))
        for r0, r1, force in pieces:
            wx, wy, wz = (float(axis @ force) * line_unit for axis in axes)
            size = max(abs(wx), abs(wy), abs(wz))
            if size == 0.0:
                continue
            wx, wy, wz = (0.0 if abs(w) < 1e-12 * size else w for w in (wx, wy, wz))
            if len(pieces) == 1:
                out.element_loads.append(
                    UniformElementLoad(element_id=element_id, wx=wx, wy=wy, wz=wz)
                )
                continue
            out.distributed_loads.append(
                TrapezoidalElementLoad(
                    element_id=element_id,
                    x_start=r0,
                    x_end=r1,
                    wx_start=wx,
                    wx_end=wx,
                    wy_start=wy,
                    wy_end=wy,
                    wz_start=wz,
                    wz_end=wz,
                )
            )
    for panel in layout.panels:
        value = pressure(panel.surface, areas[panel.element_id]).at(panel.s, panel.t)
        ranges.setdefault(ROOF if panel.surface == ROOF else "walls", []).append(value)
        total -= value * panel.area * np.array(panel.normal)
        out.surface_loads.append(
            SurfaceLoad(
                element_id=panel.element_id,
                value=-value * panel.sign * area_unit,
                direction="normal",
            )
        )
    noise = 1e-9 * float(np.abs(total).max())  # sides that cancel
    fx, fy, fz = (0.0 if abs(c) <= noise else float(c) / newton for c in total)
    out.resultant = (fx, fy, fz)
    out.pressures = {k: (min(v) * area_unit, max(v) * area_unit) for k, v in ranges.items()}
    return out


def element_areas(layout: Layout, *, asce: bool) -> dict[int, float]:
    """The effective wind area of each element, m².

    Its length times the width it carries (the widest of its surfaces); ASCE 7-16
    26.2 lets that width be no less than a third of the span. A shell is its
    own area.
    """
    out = {p.element_id: p.area for p in layout.panels}
    for element_id, strips in layout.strips.items():
        widths: dict[str, float] = {}
        for strip in strips:
            widths[strip.surface] = widths.get(strip.surface, 0.0) + strip.width
        width = float(max(widths.values()))
        length = layout.lengths[element_id]
        out[element_id] = length * (max(width, length / 3.0) if asce else width)
    return out


def _check(p: SurfaceWindParameters) -> None:
    if p.action not in (MAIN, CLADDING):
        raise WindError(f"Unknown wind action {p.action!r}.")
    if p.walls not in (WALLS_ON_MEMBERS, WALLS_AS_STOREYS, WALLS_NONE):
        raise WindError(f"Unknown treatment of the walls {p.walls!r}.")
    if p.wind.code not in ("rnc07", "asce7_16"):
        raise WindError(f"Unknown wind code {p.wind.code!r}.")
    if p.action == MAIN and not p.directions:
        raise WindError("Choose at least one wind direction.")
    if not p.roof and p.walls != WALLS_ON_MEMBERS:
        raise WindError("Choose the roof, the walls on their members, or both.")


def surface_wind(
    project: Project, element_ids: Iterable[int], p: SurfaceWindParameters
) -> SurfaceWindResult:
    """The wind of ``p`` on the chosen elements, one :class:`SurfaceWindCase` per load case.

    Raises:
        WindError: on a model, a choice of elements or an input that gives no wind load.
    """
    _check(p)
    layout = plan_layout(project, element_ids, roof=p.roof, walls=p.walls == WALLS_ON_MEMBERS)
    env, shape, w = layout.envelope, layout.envelope.shape, p.wind
    openings = env.wall(p.openings) if p.openings[1:] in ("0", "1") else p.openings
    asce = w.code == "asce7_16"
    notes = list(layout.notes)
    cases: list[SurfaceWindCase] = []
    if p.action == CLADDING:
        states = (
            asce7_cladding_cases(
                shape,
                speed=w.speed,
                exposure=w.exposure,
                kzt=w.kzt,
                kd=w.kd,
                ke=w.ke,
                openings=openings,
            )
            if asce
            else rnc07_cladding_cases(
                shape,
                regional_speed=rnc07_regional_speed(w.zone, w.group),
                roughness=w.roughness,
                topography=w.topography,
                openings=openings,
            )
        )
        if p.area > 0.0:
            area = p.area * env.metres**2
            areas = dict.fromkeys([*layout.strips, *(q.element_id for q in layout.panels)], area)
        else:
            areas = element_areas(layout, asce=asce)
        for state in states:
            name = "WIND CC SUCTION" if state.state == SUCTION else "WIND CC PUSH"
            cases.append(_load_case(project, layout, name, _cladding_pressure(state), areas))
        notes.append(_zone_note(layout, states[0], asce))
        return SurfaceWindResult(layout, cases, notes)

    directions = [env.direction(d) for d in p.directions]
    back = dict(zip(directions, p.directions, strict=True))
    found = (
        asce7_wind_cases(
            shape,
            speed=w.speed,
            exposure=w.exposure,
            kzt=w.kzt,
            kd=w.kd,
            ke=w.ke,
            gust=w.gust,
            openings=openings,
            directions=directions,
        )
        if asce
        else rnc07_wind_cases(
            shape,
            regional_speed=rnc07_regional_speed(w.zone, w.group),
            roughness=w.roughness,
            topography=w.topography,
            openings=openings,
            directions=directions,
        )
    )
    no_area = dict.fromkeys([*layout.strips, *(q.element_id for q in layout.panels)], 0.0)
    for case in found:
        towards = back[case.direction]
        name = f"WIND {towards}" + (case.name[-2:] if asce else "")
        loaded = _load_case(project, layout, name, _main_pressure(case, shape), no_area)
        if p.walls == WALLS_AS_STOREYS:
            _add_storey_forces(project, loaded, towards, replace(w, tributary_width=0.0))
        cases.append(loaded)
    return SurfaceWindResult(layout, cases, notes)


def _add_storey_forces(
    project: Project, case: SurfaceWindCase, towards: str, p: WindLoadParameters
) -> None:
    axis = "XY".index(towards[1])
    sign = 1.0 if towards[0] == "+" else -1.0
    result = storey_wind_forces(project, axis, p)
    for node_id, forces in sorted(wind_nodal_forces(project, result, 0, p).items()):
        f = [sign * v for v in forces]
        case.nodal_loads.append(
            NodalLoad(node_id=node_id, forces=(f[0], f[1], f[2], f[3], f[4], f[5]))
        )
    total = list(case.resultant)
    total[axis] += sign * result.base_shear
    case.resultant = (total[0], total[1], total[2])


def _zone_note(layout: Layout, case: CladdingCase, asce: bool) -> Note:
    """The zones the chosen elements fall in, for the preview."""
    roof: set[str] = set()
    walls: set[str] = set()
    for strip in itertools.chain.from_iterable(layout.strips.values()):
        zones = case.roof_zones if strip.surface == ROOF else case.wall_zones(strip.surface)
        c = sorted((strip.start, strip.end))
        box = (*c, strip.a, strip.b) if strip.along == 0 else (strip.a, strip.b, *c)
        (roof if strip.surface == ROOF else walls).update(zone_names(zones, *box))
    for panel in layout.panels:
        zones = case.roof_zones if panel.surface == ROOF else case.wall_zones(panel.surface)
        (roof if panel.surface == ROOF else walls).add(zones.zone(panel.s, panel.t))
    shape = layout.envelope.shape
    names = ", ".join(sorted(walls) + sorted(roof))
    if asce:
        figures = (["30.3-1"] if walls else []) + ([asce7_roof_map(shape)[2]] if roof else [])
        a = format_number(asce7_edge_distance(shape))
        return ASCE_ZONES_NOTE, {"figures": ", ".join(figures), "zones": names, "a": a}
    strip_width = format_number(min(shape.width, shape.length) / 10.0)
    return RNC_ZONES_NOTE, {"zones": names, "strip": strip_width}


__all__ = [
    "CLADDING",
    "MAIN",
    "NOTES",
    "ROOF",
    "WALLS_AS_STOREYS",
    "WALLS_NONE",
    "WALLS_ON_MEMBERS",
    "Envelope",
    "Layout",
    "Panel",
    "Strip",
    "SurfaceWindCase",
    "SurfaceWindParameters",
    "SurfaceWindResult",
    "element_areas",
    "find_envelope",
    "plan_layout",
    "surface_wind",
]
