"""Where the confining columns and bond beams of confined masonry go, and why.

:func:`plan_confinement` takes the project's walls and a masonry code
(:mod:`.codes`) and plans, without touching anything:

* **Confining columns (castillos)** — at both ends of every confined wall, at
  every point where another wall meets it, on both edges of every opening the
  code confines, and between those wherever the code's maximum spacing would
  be exceeded (equally spaced). Two positions closer than the wall's thickness
  are one column. A column runs the full height of the wall.
* **Bond beams (dalas)** — at the top of every confined wall (the floor or the
  roof), inside the wall wherever the code's maximum spacing up the wall would
  be exceeded (equally spaced, interrupted by the openings they cross), over
  every confined opening (lintel) and under every confined window (sill). The
  base of a wall is the foundation or the floor below, which the codes count as
  confinement, so no beam is planned there.
* **Piers (machones)** — the stretches of each wall between its openings: the
  unit the strength checks will be made on.
* **Warnings** — what the code forbids or asks the engineer to justify: the
  building outside the code's scope, a wall too slender, a wall without
  transverse walls close enough, a load-bearing wall with no wall under it.

Every column and beam carries the rules that put it there (``reasons``) and the
code's clauses, so the screen and the report can say why it exists.

Lengths are the project's; the code's values are in metres and converted with
the project's unit system. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from opensees_studio.core.masonry.codes import MasonryCode, masonry_code
from opensees_studio.core.masonry.walls import MasonryWall, Opening
from opensees_studio.core.units import UnitSystem, metres_per_unit

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: Rule keys of a column, a beam or a warning (``MasonryCode.clauses`` keys).
FREE_EDGE = "free_edge"
WALL_END = "wall_end"
INTERSECTION = "intersection"
OPENING = "opening"
CASTILLO_SPACING = "castillo_spacing"
#: A column the engineer added (``MasonryWall.extra_castillos``); no clause.
MANUAL = "manual"
FLOOR_LEVEL = "floor_level"
DALA_SPACING = "dala_spacing"
SCOPE = "scope"
SLENDERNESS = "slenderness"
TRANSVERSE_WALLS = "transverse_walls"
CONTINUITY = "continuity"

#: Geometric tolerance, in metres, for points that coincide.
TOLERANCE_M = 0.005


@dataclass(frozen=True)
class Castillo:
    """A confining column: a vertical reinforced concrete element of a wall."""

    wall_id: int
    s: float
    """Distance along the wall from its start."""
    point: tuple[float, float]
    z0: float
    z1: float
    reasons: tuple[str, ...]
    clauses: tuple[str, ...]


@dataclass(frozen=True)
class Dala:
    """A bond beam: a horizontal reinforced concrete element of a wall."""

    wall_id: int
    z: float
    """Elevation (global Z) at ``s0``."""
    s0: float
    s1: float
    reasons: tuple[str, ...]
    clauses: tuple[str, ...]
    z_end: float | None = None
    """Elevation at ``s1`` of a beam that follows a sloped top; None when level."""

    def z_at(self, s: float) -> float:
        """Elevation of the beam ``s`` along the wall (between ``s0`` and ``s1``)."""
        if self.z_end is None or self.s1 <= self.s0:
            return self.z
        t = min(max((s - self.s0) / (self.s1 - self.s0), 0.0), 1.0)
        return self.z + (self.z_end - self.z) * t


@dataclass(frozen=True)
class Pier:
    """A stretch of a wall between openings (or a whole wall without any)."""

    wall_id: int
    s0: float
    s1: float
    z0: float
    z1: float

    @property
    def length(self) -> float:
        return self.s1 - self.s0


@dataclass(frozen=True)
class LayoutWarning:
    """Something the code forbids or asks to be justified."""

    rule: str
    message: str
    clause: str
    wall_id: int | None = None


@dataclass
class ConfinementLayout:
    """The planned columns, beams and piers of a set of walls, and the warnings."""

    code_key: str
    castillos: list[Castillo] = field(default_factory=list)
    dalas: list[Dala] = field(default_factory=list)
    piers: list[Pier] = field(default_factory=list)
    warnings: list[LayoutWarning] = field(default_factory=list)

    def castillos_of(self, wall_id: int) -> list[Castillo]:
        return [c for c in self.castillos if c.wall_id == wall_id]

    def dalas_of(self, wall_id: int) -> list[Dala]:
        return [d for d in self.dalas if d.wall_id == wall_id]

    def piers_of(self, wall_id: int) -> list[Pier]:
        return [p for p in self.piers if p.wall_id == wall_id]


# ───────────────────────── plan geometry ─────────────────────────


def _cross(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _overlap_in_height(a: MasonryWall, b: MasonryWall, tol: float) -> bool:
    return a.base < b.top - tol and b.base < a.top - tol


def _touches(a: MasonryWall, walls: Sequence[MasonryWall], tol: float) -> list[tuple[float, bool]]:
    """Where other walls of the same storey meet ``a``: ``(s, transverse)`` pairs.

    ``transverse`` is False for a wall that continues ``a`` in line, end to end.
    """
    found: list[tuple[float, bool]] = []
    ua = a.direction
    for b in walls:
        if b.id == a.id or not _overlap_in_height(a, b, tol):
            continue
        ub = b.direction
        denom = _cross(ua, ub)
        d = (b.start[0] - a.start[0], b.start[1] - a.start[1])
        if abs(denom) < 1e-9:
            if abs(_cross(ua, d)) > tol:
                continue  # parallel, apart
            for end in (b.start, b.end):
                s = (end[0] - a.start[0]) * ua[0] + (end[1] - a.start[1]) * ua[1]
                if abs(s) <= tol or abs(s - a.length) <= tol:
                    found.append((min(max(s, 0.0), a.length), False))
            continue
        s = _cross(d, ub) / denom
        r = _cross(d, ua) / denom
        if -tol <= s <= a.length + tol and -tol <= r <= b.length + tol:
            found.append((min(max(s, 0.0), a.length), True))
    return found


# ───────────────────────── columns ─────────────────────────


class _Positions:
    """Column positions along one wall, merged within ``merge`` of each other."""

    def __init__(self, merge: float) -> None:
        self.merge = merge
        self.items: list[tuple[float, list[str]]] = []

    def add(self, s: float, reason: str) -> None:
        for _, reasons in (item for item in self.items if abs(item[0] - s) <= self.merge):
            if reason not in reasons:
                reasons.append(reason)
            return
        self.items.append((s, [reason]))

    def sorted(self) -> list[tuple[float, list[str]]]:
        return sorted(self.items, key=lambda item: item[0])


def _opening_between(openings: Sequence[Opening], p: float, q: float, merge: float) -> bool:
    return any(abs(o.x - p) <= merge and abs(o.end - q) <= merge for o in openings)


def _castillos(
    wall: MasonryWall,
    touches: list[tuple[float, bool]],
    code: MasonryCode,
    per_m: float,
    tol: float,
) -> list[Castillo]:
    merge = max(wall.thickness, tol)
    positions = _Positions(merge)
    length = wall.length
    for end in (0.0, length):
        at_end = [transverse for s, transverse in touches if abs(s - end) <= tol]
        if any(at_end):
            positions.add(end, INTERSECTION)
        elif at_end:
            positions.add(end, WALL_END)
        else:
            positions.add(end, FREE_EDGE)
    for s, transverse in touches:
        if transverse and tol < s < length - tol:
            positions.add(s, INTERSECTION)
    confined = [o for o in wall.sorted_openings() if code.confines(wall, o)]
    for opening in confined:
        positions.add(opening.x, OPENING)
        positions.add(opening.end, OPENING)
    for s in wall.extra_castillos:
        positions.add(min(max(s, 0.0), length), MANUAL)

    spacing = code.castillo_max_spacing_m / per_m
    placed = positions.sorted()
    for (p, _), (q, _) in itertools.pairwise(placed):
        if _opening_between(confined, p, q, merge) or q - p <= spacing + tol:
            continue
        extra = math.ceil((q - p) / spacing - 1e-9) - 1
        for i in range(1, extra + 1):
            positions.add(p + (q - p) * i / (extra + 1), CASTILLO_SPACING)

    return [
        Castillo(
            wall_id=wall.id,
            s=s,
            point=wall.point_at(s),
            z0=wall.base,
            z1=wall.top_at(s),
            reasons=tuple(reasons),
            clauses=tuple(dict.fromkeys(code.clause(r) for r in reasons if code.clause(r))),
        )
        for s, reasons in positions.sorted()
    ]


# ───────────────────────── beams ─────────────────────────


def _intermediate_levels(
    wall: MasonryWall, code: MasonryCode, per_m: float, tol: float
) -> list[float]:
    """Heights over the base of the beams the maximum spacing up the wall asks for."""
    if code.dala_max_spacing_m is None:
        return []
    spacing = code.dala_max_spacing_m / per_m
    height = wall.max_height
    if height <= spacing + tol:
        return []
    extra = math.ceil(height / spacing - 1e-9) - 1
    return [height * i / (extra + 1) for i in range(1, extra + 1)]


def _free_stretches(
    wall: MasonryWall, h: float, openings: Sequence[Opening], tol: float
) -> list[tuple[float, float]]:
    """The stretches of the wall at height ``h`` that no opening cuts.

    On a sloped wall only where the wall stands higher than ``h``.
    """
    cuts = sorted((o.x, o.end) for o in openings if o.sill + tol < h < o.top - tol)
    stretches: list[tuple[float, float]] = []
    s = 0.0
    for x0, x1 in cuts:
        if x0 - s > tol:
            stretches.append((s, x0))
        s = max(s, x1)
    if wall.length - s > tol:
        stretches.append((s, wall.length))
    if not wall.sloped:
        return stretches
    low, high = _under_top(wall, h + max(wall.thickness, tol))
    clipped = [(max(a, low), min(b, high)) for a, b in stretches]
    return [(a, b) for a, b in clipped if b - a > tol]


def _under_top(wall: MasonryWall, h: float) -> tuple[float, float]:
    """The stretch ``(s0, s1)`` along a sloped wall where its top is above ``h``."""
    h0, h1 = wall.height, wall.height_end or wall.height
    if h1 == h0:
        return (0.0, wall.length) if h0 > h else (0.0, 0.0)
    cut = (h - h0) / (h1 - h0) * wall.length
    if h1 > h0:
        return (min(max(cut, 0.0), wall.length), wall.length)
    return (0.0, min(max(cut, 0.0), wall.length))


def _dalas(wall: MasonryWall, code: MasonryCode, per_m: float, tol: float) -> list[Dala]:
    merge = max(wall.thickness, tol)
    beams: list[tuple[float, float, float, list[str]]] = []
    if not wall.sloped:
        beams.append((wall.height, 0.0, wall.length, [FLOOR_LEVEL]))
    for h in _intermediate_levels(wall, code, per_m, tol):
        beams.extend(
            (h, s0, s1, [DALA_SPACING]) for s0, s1 in _free_stretches(wall, h, wall.openings, tol)
        )

    def add(h: float, s0: float, s1: float, reason: str) -> None:
        for i, (z, b0, b1, reasons) in enumerate(beams):
            if abs(z - h) <= merge and b0 <= s0 + tol and b1 >= s1 - tol:
                if reason not in reasons:
                    reasons.append(reason)
                if reasons[0] == DALA_SPACING:
                    # An intermediate beam this close to a lintel or a sill moves
                    # to it: the opening's edge is what must be confined.
                    beams[i] = (h, b0, b1, reasons)
                return
        beams.append((h, s0, s1, [reason]))

    for opening in wall.sorted_openings():
        if not code.confines(wall, opening):
            continue
        add(opening.top, opening.x, opening.end, OPENING)
        if code.confine_window_sills and opening.kind == "window" and opening.sill > merge:
            add(opening.sill, opening.x, opening.end, OPENING)

    planned = [
        Dala(
            wall_id=wall.id,
            z=wall.base + h,
            s0=s0,
            s1=s1,
            reasons=tuple(reasons),
            clauses=tuple(dict.fromkeys(code.clause(r) for r in reasons if code.clause(r))),
        )
        for h, s0, s1, reasons in sorted(beams, key=lambda b: (b[0], b[1]))
    ]
    if wall.sloped:
        # The beam on a sloped top follows it, from one end of the wall to the other.
        planned.append(
            Dala(
                wall_id=wall.id,
                z=wall.top_at(0.0),
                s0=0.0,
                s1=wall.length,
                reasons=(FLOOR_LEVEL,),
                clauses=(code.clause(FLOOR_LEVEL),) if code.clause(FLOOR_LEVEL) else (),
                z_end=wall.top_at(wall.length),
            )
        )
    return planned


def _piers(wall: MasonryWall, tol: float) -> list[Pier]:
    piers: list[Pier] = []
    s = 0.0
    for opening in wall.sorted_openings():
        if opening.x - s > tol:
            piers.append(Pier(wall.id, s, opening.x, wall.base, wall.top))
        s = max(s, opening.end)
    if wall.length - s > tol:
        piers.append(Pier(wall.id, s, wall.length, wall.base, wall.top))
    return piers


# ───────────────────────── warnings ─────────────────────────


def _slenderness(
    wall: MasonryWall, code: MasonryCode, per_m: float, tol: float
) -> LayoutWarning | None:
    if code.max_slenderness is None:
        return None
    if wall.top_braced:
        levels = [0.0, *_intermediate_levels(wall, code, per_m, tol), wall.max_height]
        h_eff = max(b - a for a, b in itertools.pairwise(levels))
    else:
        h_eff = code.unbraced_top_height_factor * wall.max_height
    ratio = h_eff / wall.thickness
    if ratio <= code.max_slenderness + 1e-9:
        return None
    return LayoutWarning(
        SLENDERNESS,
        f"Wall {wall.id}: effective height over thickness is {ratio:.1f}, "
        f"more than {code.max_slenderness:g}.",
        code.clause(SLENDERNESS),
        wall.id,
    )


def _transverse_walls(
    wall: MasonryWall,
    touches: list[tuple[float, bool]],
    code: MasonryCode,
    per_m: float,
) -> LayoutWarning | None:
    if code.transverse_wall_max_spacing_m is None or wall.top_braced:
        return None
    supports = sorted({s for s, transverse in touches if transverse})
    points = [0.0, *supports, wall.length]
    gap = max(b - a for a, b in itertools.pairwise(points))
    limit = code.transverse_wall_max_spacing_m / per_m
    if gap <= limit * (1 + 1e-9):
        return None
    bracing = code.top_bracing_max_spacing_m
    also = f"; brace its top at no more than {bracing / per_m:g}" if bracing is not None else ""
    return LayoutWarning(
        TRANSVERSE_WALLS,
        f"Wall {wall.id}: {gap:g} without a transverse wall, more than {limit:g}{also}.",
        code.clause(TRANSVERSE_WALLS),
        wall.id,
    )


def _on_segment(point: tuple[float, float], wall: MasonryWall, tol: float) -> bool:
    ux, uy = wall.direction
    dx, dy = point[0] - wall.start[0], point[1] - wall.start[1]
    s = dx * ux + dy * uy
    return -tol <= s <= wall.length + tol and abs(dx * uy - dy * ux) <= tol


def _continuity(
    wall: MasonryWall, bearing: Sequence[MasonryWall], code: MasonryCode, tol: float
) -> LayoutWarning | None:
    below = [w for w in bearing if abs(w.top - wall.base) <= tol]
    probes = (wall.start, wall.point_at(wall.length / 2), wall.end)
    if all(any(_on_segment(p, w, tol) for w in below) for p in probes):
        return None
    return LayoutWarning(
        CONTINUITY,
        f"Wall {wall.id}: load-bearing, but no load-bearing wall stands under all of it.",
        code.clause(CONTINUITY),
        wall.id,
    )


def _scope(
    bearing: Sequence[MasonryWall], code: MasonryCode, per_m: float, tol: float
) -> list[LayoutWarning]:
    if not bearing:
        return []
    warnings: list[LayoutWarning] = []
    levels: list[float] = []
    for base in sorted(w.base for w in bearing):
        if not levels or base - levels[-1] > tol:
            levels.append(base)
    if code.max_storeys is not None and len(levels) > code.max_storeys:
        warnings.append(
            LayoutWarning(
                SCOPE,
                f"{len(levels)} storeys of walls: {code.label} covers {code.max_storeys}; "
                "the strength must be justified to the authority.",
                code.clause(SCOPE),
            )
        )
    height = max(w.top for w in bearing) - min(w.base for w in bearing)
    if code.max_height_m is not None and height > code.max_height_m / per_m + tol:
        warnings.append(
            LayoutWarning(
                SCOPE,
                f"Walls {height:g} tall: {code.label} covers {code.max_height_m / per_m:g}; "
                "the strength must be justified to the authority.",
                code.clause(SCOPE),
            )
        )
    return warnings


# ───────────────────────── entry points ─────────────────────────


def plan_confinement(
    walls: Sequence[MasonryWall], code: MasonryCode, units: UnitSystem = UnitSystem.SI_M_N
) -> ConfinementLayout:
    """The columns, beams, piers and warnings of ``walls`` under ``code``."""
    per_m = metres_per_unit(units)
    tol = TOLERANCE_M / per_m
    layout = ConfinementLayout(code_key=code.key)
    bearing = [w for w in walls if w.load_bearing]
    lowest = min((w.base for w in bearing), default=0.0)
    layout.warnings.extend(_scope(bearing, code, per_m, tol))
    for wall in walls:
        touches = _touches(wall, walls, tol)
        if wall.kind == "confined":
            layout.castillos.extend(_castillos(wall, touches, code, per_m, tol))
            layout.dalas.extend(_dalas(wall, code, per_m, tol))
        layout.piers.extend(_piers(wall, tol))
        checks = [
            _slenderness(wall, code, per_m, tol),
            _transverse_walls(wall, touches, code, per_m),
        ]
        if wall.load_bearing and wall.base > lowest + tol:
            checks.append(_continuity(wall, bearing, code, tol))
        layout.warnings.extend(w for w in checks if w is not None)
    return layout


def project_confinement(project: Project, code_key: str = "mp001") -> ConfinementLayout:
    """:func:`plan_confinement` of the project's walls, in the project's units."""
    return plan_confinement(project.masonry_walls, masonry_code(code_key), project.meta.units)


__all__ = [
    "CASTILLO_SPACING",
    "CONTINUITY",
    "DALA_SPACING",
    "FLOOR_LEVEL",
    "FREE_EDGE",
    "INTERSECTION",
    "MANUAL",
    "OPENING",
    "SCOPE",
    "SLENDERNESS",
    "TRANSVERSE_WALLS",
    "WALL_END",
    "Castillo",
    "ConfinementLayout",
    "Dala",
    "LayoutWarning",
    "Pier",
    "plan_confinement",
    "project_confinement",
]
