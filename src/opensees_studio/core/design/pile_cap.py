"""Pile caps under a support: pile reactions, sectional design and strut-and-tie, ACI 318.

Everything here works in **N, mm, MPa** (:class:`PileCap`); the service converts
the project's units in and out. A cap is a slab of thickness ``h`` on ``n``
piles at ``(x, y)`` from the cap's origin, its outline a rectangle or the hull
of the piles, ``edge`` beyond the pile centres. The support stands at
``(offset_x, offset_y)`` on a footprint ``cx`` by ``cy``. The loads are the
support **reactions** (as in :mod:`.footing`); the cap takes them reversed.

**Pile reactions.** The cap is rigid and the piles are pinned to it and alike:
``Ri = N/n + a xi + b yi`` with ``a, b`` from the two moments about the group's
centroid. The horizontal force is shared equally, plus the torsion ``T r / Σr²``.

* *Service loads* with the whole weight of the cap, pedestal and fill: the
  largest compression, tension and lateral force against the allowable ones.
* *Strength loads* with 0.9 and 1.2 times that weight, whichever is worse; the
  weight on the cap is taken back from the shears and moments of each section
  (13.4.6.2: a reaction acts at the pile's centre).

**Sections** (13.4.6.3 and 13.4.6.5). A pile whose centre is ``dp/2`` outside a
critical section counts whole for shear, ``dp/2`` inside not at all, linear
between.

* One-way shear at ``d`` from the face, across the whole cap: Table 22.5.5.1 (c)
  with ``λs``. ACI 318-25 13.4.6.8 permits ``0.17 λ √f'c`` and ``λs = 1`` with
  the piles at 4 diameters or less.
* Two-way shear at ``d/2`` from the column (22.6.5.2) with the column's moment
  (8.4.4.2), and at ``d/2`` from each pile: a round perimeter, an edge or corner
  one where it is shorter, and the envelope of two piles whose perimeters
  overlap (Fig. R13.2.7.2).
* Flexure at the face (13.2.7.1), bottom bars and, with piles in tension, top bars.
* ``d ≥ 300 mm`` (13.4.6.1), ``0.0018 Ag``, spacing, development, bearing.

**Strut-and-tie** (13.2.6.5, 13.4.6.4, Chapter 23), always when ``method`` asks
for it and, on ``auto``, when a pile stands inside a critical section, where the
sections above say little (R13.4.6.5). A strut runs from the column to each pile
in compression. Its upper node is a quarter of the column from its centre, a
pile's node is at the bars' level. The upper node is as deep as its struts and
the compression between them need, which fixes the lever arm ``z``. Checked
with ``φ = 0.75``: the strut at the pile (``0.85 βc βs f'c``, ``βs = 0.60 λ``; in ACI
318-25 0.75 where Eq. (23.4.4) holds and 0.4 elsewhere), the
pile's node (``βn`` 0.6 with ties both ways, 0.8 with one), the ties
``Σ Ri hi / z`` of each side against all the bars that way, the angle ``≥ 25°``
(23.2.7) and the anchorage of the bars beyond the node (23.8.5).

Not covered: caps with several columns, piles not alike, the bending of piles
fixed to the cap, and group effects of the soil.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np

from opensees_studio.core.design import two_way_shear
from opensees_studio.core.design.footing import (
    BAR_DIAMETERS,
    DEAD_FACTOR_MIN,
    PHI_BEARING,
    PHI_SHEAR,
    BaseActions,
    FootingCheck,
    FootingLoad,
    FootingResult,
    base_actions,
    compression_development_length,
    development_length,
    flexural_strength,
    hooked_development_length,
    min_steel_ratio,
    size_effect,
    top_moments,
)
from opensees_studio.core.number_format import format_number

Point = tuple[float, float]
Method = Literal["auto", "sectional", "strut_and_tie"]
Outline = Literal["rectangle", "hull"]
PileShape = Literal["round", "square"]

MIN_CAP_DEPTH = 300.0
"""ACI 318-19 13.4.6.1: effective depth of the bottom bars, mm."""
MIN_EMBEDMENT = 75.0
MIN_EDGE = 100.0
"""ACI 318-25 13.4.6.3: embedment of a pile and concrete beyond its edge, mm."""
DEAD_FACTOR_MAX = 1.2
PHI_STM = 0.75
"""ACI 318-19 Table 21.2.1 (g)."""
MIN_STRUT_ANGLE = 25.0
BETA_STRUT = 0.60
"""βs / λ of a strut in a pile cap, ACI 318-19 13.4.6.4."""
CLOSE_PILES = 4.0
"""Spacing in pile diameters up to which ACI 318-25 13.4.6.8 applies."""


# ───────────────────────────── arrangements ─────────────────────────────
def _rows(rows: Sequence[tuple[int, float]], spacing: float) -> list[Point]:
    """``(piles in the row, y)`` rows, each centred on x = 0."""
    return [((k - (n - 1) / 2.0) * spacing, y) for n, y in rows for k in range(n)]


def arrangement(count: int, spacing: float) -> list[Point]:
    """The usual group of ``count`` piles (2 to 12) at ``spacing``, centred on its centroid.

    Rows on a square grid for 2, 4, 6, 9 and 12, staggered at 60° for 3, 7, 8, 10
    and 11, and a square with a pile in the middle for 5.
    """
    s, t = spacing, spacing * math.sqrt(3.0) / 2.0
    if count == 5:
        half = s / math.sqrt(2.0)
        return [(-half, -half), (half, -half), (0.0, 0.0), (-half, half), (half, half)]
    layouts: dict[int, list[tuple[int, float]]] = {
        2: [(2, 0.0)],
        3: [(2, -t / 3.0), (1, 2.0 * t / 3.0)],
        4: [(2, -s / 2.0), (2, s / 2.0)],
        6: [(3, -s / 2.0), (3, s / 2.0)],
        7: [(2, -t), (3, 0.0), (2, t)],
        8: [(3, -t), (2, 0.0), (3, t)],
        9: [(3, -s), (3, 0.0), (3, s)],
        10: [(3, -t), (4, 0.0), (3, t)],
        11: [(4, -t), (3, 0.0), (4, t)],
        12: [(4, -s), (4, 0.0), (4, s)],
    }
    if count not in layouts:
        raise ValueError("A pile cap has 2 to 12 piles in a standard arrangement.")
    return _rows(layouts[count], s)


# ───────────────────────────── plan geometry ─────────────────────────────
def _hull(points: Sequence[Point]) -> list[Point]:
    """Convex hull, counter-clockwise, without collinear points."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def half(ordered: Sequence[Point]) -> list[Point]:
        out: list[Point] = []
        for p in ordered:
            while (
                len(out) >= 2
                and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])
                <= 1e-9
            ):
                out.pop()
            out.append(p)
        return out[:-1]

    return half(pts) + half(pts[::-1])


def _clip(polygon: Sequence[Point], axis: int, value: float, sign: float) -> list[Point]:
    """The part of a convex polygon with ``sign * (coordinate - value) >= 0``."""
    out: list[Point] = []
    for p, q in zip(polygon, [*polygon[1:], *polygon[:1]], strict=True):
        a, b = sign * (p[axis] - value), sign * (q[axis] - value)
        if a >= 0.0:
            out.append(p)
        if (a > 0.0 > b) or (a < 0.0 < b):
            t = a / (a - b)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def _area_centroid(polygon: Sequence[Point]) -> tuple[float, float, float]:
    area = sx = sy = 0.0
    for (x0, y0), (x1, y1) in zip(polygon, [*polygon[1:], *polygon[:1]], strict=True):
        cross = x0 * y1 - x1 * y0
        area += cross / 2.0
        sx += (x0 + x1) * cross / 6.0
        sy += (y0 + y1) * cross / 6.0
    if abs(area) < 1e-12:
        return 0.0, 0.0, 0.0
    return abs(area), sx / area, sy / area


@dataclass(frozen=True)
class PileCap:
    """One pile cap, in N, mm and MPa. ``x`` and ``y`` are global, from the cap's origin."""

    piles: tuple[Point, ...]
    pile_size: float
    """Diameter of a round pile, side of a square one."""
    edge: float
    """Centre of the outer piles to the edge of the cap."""
    thickness: float
    cx: float
    cy: float
    pile_shape: PileShape = "round"
    outline: Outline = "rectangle"
    offset_x: float = 0.0
    """Support centre minus the cap's origin, along X."""
    offset_y: float = 0.0
    flex_cx: float | None = None
    flex_cy: float | None = None
    pedestal_height: float = 0.0
    soil_cover: float = 0.0
    fc: float = 28.0
    fy: float = 420.0
    lam: float = 1.0
    embedment: float = 100.0
    """Pile head inside the cap."""
    bar_clearance: float = 50.0
    """Pile head to the bottom bars."""
    side_cover: float = 75.0
    """Clear cover at the sides and the top."""
    bar_x_diameter: float = 20.0
    bar_x_spacing: float = 150.0
    bar_y_diameter: float = 20.0
    bar_y_spacing: float = 150.0
    top_bar_diameter: float = 0.0
    top_bar_spacing: float = 200.0
    hooked: bool = True
    """The bottom bars end in 90° hooks."""
    concrete_weight: float = 23.6e-6
    soil_weight: float = 18.0e-6
    allowable_compression: float = 500.0e3
    allowable_tension: float = 0.0
    allowable_lateral: float = 0.0
    """0 = the lateral force of the piles is not checked."""
    method: Method = "auto"
    confinement: bool = True
    """Count ``βc`` of Table 23.4.3(b) at the piles and the column in the strut-and-tie model."""
    with_weight: bool = True
    """Count the weight of the cap and the fill in the strength loads."""
    code: str = "ACI 318-19"
    column_bar: float = 0.0
    column_bar_tension: bool = False
    support_at_base: bool = False

    # Everything in plan.
    @property
    def polygon(self) -> list[Point]:
        """The outline, counter-clockwise from the cap's origin."""
        hull = _hull(self.piles)
        if self.outline == "rectangle" or len(hull) < 3:
            xs, ys = [p[0] for p in self.piles], [p[1] for p in self.piles]
            x0, x1 = min(xs) - self.edge, max(xs) + self.edge
            y0, y1 = min(ys) - self.edge, max(ys) + self.edge
            return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        # Each side of the hull moved out by the edge distance, each corner cut
        # square to its bisector at the same distance from the pile.
        lines: list[tuple[float, float, float]] = []
        n = len(hull)
        normals = []
        for k in range(n):
            (x0, y0), (x1, y1) = hull[k], hull[(k + 1) % n]
            length = math.hypot(x1 - x0, y1 - y0)
            normals.append(((y1 - y0) / length, -(x1 - x0) / length))
        for k in range(n):
            before, after = normals[k - 1], normals[k]
            bx, by = before[0] + after[0], before[1] + after[1]
            size = math.hypot(bx, by)
            corner = (bx / size, by / size)
            for nx, ny in (corner, after):
                lines.append((nx, ny, nx * hull[k][0] + ny * hull[k][1] + self.edge))
        out: list[Point] = []
        for (a1, b1, c1), (a2, b2, c2) in zip(lines, [*lines[1:], *lines[:1]], strict=True):
            det = a1 * b2 - a2 * b1
            out.append(((c1 * b2 - c2 * b1) / det, (a1 * c2 - a2 * c1) / det))
        return out

    @property
    def area(self) -> float:
        return _area_centroid(self.polygon)[0]

    def bounds(self) -> tuple[float, float, float, float]:
        """``(x0, x1, y0, y1)`` of the outline."""
        xs, ys = zip(*self.polygon, strict=True)
        return min(xs), max(xs), min(ys), max(ys)

    @property
    def length_x(self) -> float:
        x0, x1, _y0, _y1 = self.bounds()
        return x1 - x0

    @property
    def width_y(self) -> float:
        _x0, _x1, y0, y1 = self.bounds()
        return y1 - y0

    def chord(self, direction: str, section: float) -> float:
        """Width of the cap across ``direction`` at ``section`` (0 outside it)."""
        axis = 0 if direction == "x" else 1
        cut = [
            p[1 - axis] + (section - p[axis]) / (q[axis] - p[axis]) * (q[1 - axis] - p[1 - axis])
            for p, q in zip(self.polygon, [*self.polygon[1:], *self.polygon[:1]], strict=True)
            if min(p[axis], q[axis]) <= section <= max(p[axis], q[axis]) and p[axis] != q[axis]
        ]
        return max(cut) - min(cut) if cut else 0.0

    def beyond(self, direction: str, section: float, sign: float) -> tuple[float, float]:
        """Area beyond ``section`` and its first moment about it."""
        axis = 0 if direction == "x" else 1
        part = _clip(self.polygon, axis, section, sign)
        if len(part) < 3:
            return 0.0, 0.0
        area, gx, gy = _area_centroid(part)
        return area, area * abs((gx, gy)[axis] - section)

    # Sections and steel.
    @property
    def cover(self) -> float:
        """Underside of the cap to the bottom bars."""
        return self.embedment + self.bar_clearance

    @property
    def d_x(self) -> float:
        return self.thickness - self.cover - self.bar_x_diameter / 2.0

    @property
    def d_y(self) -> float:
        return self.thickness - self.cover - self.bar_x_diameter - self.bar_y_diameter / 2.0

    @property
    def d_top(self) -> float:
        return self.thickness - self.side_cover - 1.5 * self.top_bar_diameter

    def steel(self, direction: str, width: float) -> float:
        """Bottom bars along ``direction`` over ``width``, mm²."""
        db, s = (
            (self.bar_x_diameter, self.bar_x_spacing)
            if direction == "x"
            else (self.bar_y_diameter, self.bar_y_spacing)
        )
        return math.pi * db**2 / 4.0 * width / s

    def top_steel(self, width: float) -> float:
        if self.top_bar_diameter <= 0.0:
            return 0.0
        return math.pi * self.top_bar_diameter**2 / 4.0 * width / self.top_bar_spacing

    def slab_weight(self) -> float:
        """The cap and the fill on it, N."""
        fill = max(self.area - self.cx * self.cy, 0.0) * self.soil_cover * self.soil_weight
        return self.area * self.thickness * self.concrete_weight + fill

    def weight(self) -> float:
        """The cap, the pedestal and the fill, N."""
        return self.slab_weight() + self.cx * self.cy * self.pedestal_height * self.concrete_weight

    def pile_confinement(self, pile: Point) -> float:
        """``βc = √(A2/A1) ≤ 2`` of a pile's head in the cap (Table 23.4.3(b), 22.8.3.2)."""
        if not self.confinement:
            return 1.0
        plan = 2.0 * _edge_distances(self, pile)[0] / self.pile_size
        depth = 1.0 + 4.0 * (self.thickness - self.embedment) / self.pile_size
        return min(max(min(plan, depth), 1.0), 2.0)

    def column_confinement(self) -> float:
        """``√(A2/A1) ≤ 2`` of the column's footprint on the cap."""
        x0, x1, y0, y1 = self.bounds()
        ox, oy = self.offset_x, self.offset_y
        plan = min(
            2.0 * min(x1 - ox, ox - x0) / self.cx,
            2.0 * min(y1 - oy, oy - y0) / self.cy,
            1.0 + 4.0 * self.thickness / max(self.cx, self.cy),
        )
        return min(max(plan, 1.0), 2.0)

    @property
    def pile_area(self) -> float:
        return self.pile_size**2 * (math.pi / 4.0 if self.pile_shape == "round" else 1.0)

    def min_spacing(self) -> float:
        return min((math.dist(p, q) for p, q in itertools.combinations(self.piles, 2)), default=0.0)

    @property
    def close_piles(self) -> bool:
        """ACI 318-25 13.4.6.8: no size effect with the piles at 4 diameters or less."""
        # Every pile has its nearest neighbour within four diameters.
        limit = CLOSE_PILES * self.pile_size * (1.0 + 1e-9)
        return self.code == "ACI 318-25" and all(
            min((math.dist(p, q) for q in self.piles if q != p), default=math.inf) <= limit
            for p in self.piles
        )


# ───────────────────────────── results ─────────────────────────────
@dataclass
class PileForces:
    """The extreme forces of one pile over the load sets (compression positive), N."""

    x: float
    y: float
    service_max: float = -math.inf
    service_min: float = math.inf
    strength_max: float = -math.inf
    strength_min: float = math.inf
    lateral: float = 0.0


@dataclass
class PileCapResult(FootingResult):
    piles: list[PileForces] = field(default_factory=list)
    strut_and_tie: bool = False
    """The strut-and-tie model was checked."""


# ───────────────────────────── pile reactions ─────────────────────────────
def pile_reactions(cap: PileCap, act: BaseActions) -> tuple[np.ndarray, float]:
    """``(compression in each pile, moment the group cannot take)`` under ``act``.

    ``act`` acts at the cap's origin. Piles in one line leave the moment about
    that line: it comes back as the second value and no pile carries it.
    """
    xy = np.asarray(cap.piles, dtype=float)
    centre = xy.mean(axis=0)
    rel = xy - centre
    # ex, ey of the resultant: N ex = My, N ey = -Mx.
    demand = np.array([act.my - act.n * centre[0], -act.mx - act.n * centre[1]])
    inertia = rel.T @ rel
    solution = np.linalg.pinv(inertia, rcond=1e-9) @ demand
    lost = demand - inertia @ solution
    return act.n / len(xy) + rel @ solution, float(np.linalg.norm(lost))


def _loaded(cap: PileCap, load: FootingLoad, factor: float) -> BaseActions:
    """The load at the underside plus ``factor`` times the weight, each part where it is."""
    act = base_actions(cap, load, with_weight=False)  # type: ignore[arg-type]
    if factor == 0.0:
        return act
    slab = factor * cap.slab_weight()
    pedestal = factor * cap.weight() - slab
    _area, gx, gy = _area_centroid(cap.polygon)
    return replace(
        act,
        n=act.n + slab + pedestal,
        mx=act.mx - slab * gy - pedestal * cap.offset_y,
        my=act.my + slab * gx + pedestal * cap.offset_x,
    )


def lateral_forces(cap: PileCap, load: FootingLoad) -> np.ndarray:
    """Horizontal force of each pile: an equal share and the torsion about the centroid."""
    xy = np.asarray(cap.piles, dtype=float)
    centre = xy.mean(axis=0)
    rel = xy - centre
    hx, hy = -load.force[0], -load.force[1]
    torsion = -load.moment[2] + (cap.offset_x - centre[0]) * hy - (cap.offset_y - centre[1]) * hx
    polar = float((rel**2).sum())
    vx = hx / len(xy) - torsion * rel[:, 1] / polar
    vy = hy / len(xy) + torsion * rel[:, 0] / polar
    total: np.ndarray = np.hypot(vx, vy)
    return total


def shear_share(distance: float, pile_size: float) -> float:
    """Share of a pile's reaction that is shear, its centre ``distance`` outside (13.4.6.5)."""
    return min(max(distance / pile_size + 0.5, 0.0), 1.0)


# ───────────────────────────── the check ─────────────────────────────
def check_pile_cap(
    cap: PileCap, service: Sequence[FootingLoad], strength: Sequence[FootingLoad]
) -> PileCapResult:
    """The piles over ``service`` and every concrete check over ``strength``."""
    out = PileCapResult(piles=[PileForces(x, y) for x, y in cap.piles])
    _static_checks(cap, out)
    for load in service:
        _service_checks(cap, out, load)
    for load in strength:
        for factor in (DEAD_FACTOR_MIN, DEAD_FACTOR_MAX) if cap.with_weight else (0.0,):
            _strength_checks(cap, out, load, factor)
    if not service:
        out._note("No service load: the piles were not checked.")
    if not strength:
        out._note("No strength load: the concrete was not checked.")
    if any(p.service_min < 0.0 or p.strength_min < 0.0 for p in out.piles):
        out._note("Some piles are in tension: their reinforcement must be developed into the cap.")
    _cite_edition(cap, out)
    return out


def _static_checks(cap: PileCap, out: PileCapResult) -> None:
    d = min(cap.d_x, cap.d_y)
    out._keep(
        FootingCheck(
            "Minimum depth", MIN_CAP_DEPTH / d if d > 0.0 else math.inf, "ACI 318-19 13.4.6.1",
            f"d = {d:.0f} mm ≥ {MIN_CAP_DEPTH:.0f} mm",
        )
    )  # fmt: skip
    beyond = cap.edge - cap.pile_size / 2.0
    out._keep(
        FootingCheck(
            "Pile edge distance", MIN_EDGE / beyond if beyond > 0.0 else math.inf,
            "ACI 318-25 13.4.6.3", f"{beyond:.0f} mm beyond the pile ≥ {MIN_EDGE:.0f} mm",
        )
    )  # fmt: skip
    out._keep(
        FootingCheck(
            "Pile embedment",
            MIN_EMBEDMENT / cap.embedment if cap.embedment > 0.0 else math.inf,
            "ACI 318-25 13.4.6.3", f"{cap.embedment:.0f} mm ≥ {MIN_EMBEDMENT:.0f} mm",
        )
    )  # fmt: skip
    rho = min_steel_ratio(cap.fy)
    for direction in ("x", "y"):
        provided = cap.steel(direction, 1000.0)
        need = rho * 1000.0 * cap.thickness
        out._keep(
            FootingCheck(
                f"Minimum steel ({direction.upper()} bars)", need / provided,
                "ACI 318-19 8.6.1.1, 24.4.3.2",
                f"As = {provided:.0f} mm²/m, As,min = {need:.0f} mm²/m",
            )
        )  # fmt: skip
    s_max = min(3.0 * cap.thickness, 450.0)
    spacing = max(cap.bar_x_spacing, cap.bar_y_spacing)
    out._keep(
        FootingCheck(
            "Bar spacing", spacing / s_max, "ACI 318-19 7.7.2.3",
            f"s = {spacing:.0f} mm, s,max = {s_max:.0f} mm",
        )
    )  # fmt: skip
    x0, x1, y0, y1 = cap.bounds()
    for direction, lo, hi, o, c in (
        ("x", x0, x1, cap.offset_x, cap.flex_cx or cap.cx),
        ("y", y0, y1, cap.offset_y, cap.flex_cy or cap.cy),
    ):
        available = min(hi - o, o - lo) - c / 2.0 - cap.side_cover
        db = cap.bar_x_diameter if direction == "x" else cap.bar_y_diameter
        length, kind, reference = _bar_length(cap, db)
        out._keep(
            FootingCheck(
                f"Development ({direction.upper()} bars)",
                length / available if available > 0.0 else math.inf, reference,
                f"{kind} = {length:.0f} mm, available {available:.0f} mm",
            )
        )  # fmt: skip
    if cap.column_bar > 0.0:
        room = cap.thickness - cap.cover - cap.bar_x_diameter - cap.bar_y_diameter
        if cap.column_bar_tension:
            length = hooked_development_length(cap.column_bar, cap.fc, cap.fy, cap.lam, cap.code)
            kind, reference = "ldh (90° hook, tension)", "ACI 318-19 18.13.2.2, 25.4.3.1"
        else:
            length = compression_development_length(cap.column_bar, cap.fc, cap.fy, cap.lam)
            kind, reference = "ldc (compression)", "ACI 318-19 16.3.5, 25.4.9.2"
        out._keep(
            FootingCheck(
                "Column bars into the cap", length / room if room > 0.0 else math.inf, reference,
                f"Ø{format_number(cap.column_bar)}: {kind} = {length:.0f} mm, "
                f"available {room:.0f} mm",
            )
        )  # fmt: skip


def _bar_length(cap: PileCap, db: float) -> tuple[float, str, str]:
    if cap.hooked:
        length = hooked_development_length(db, cap.fc, cap.fy, cap.lam, cap.code)
        return length, "ldh (90° hook)", "ACI 318-19 25.4.3.1"
    return development_length(db, cap.fc, cap.fy, cap.lam), "ld", "ACI 318-19 25.4.2.3"


ACROSS = (
    "The piles stand in one line and the column brings a moment about it: tie beams or the "
    "piles' own bending must take it."
)


def _service_checks(cap: PileCap, out: PileCapResult, load: FootingLoad) -> None:
    act = _loaded(cap, load, 1.0)
    reactions, lost = pile_reactions(cap, act)
    if lost > 1e-6 * max(abs(act.n), 1.0) * cap.pile_size:
        out.requires_verification = ACROSS
        out._note(ACROSS)
    for pile, r in zip(out.piles, reactions, strict=True):
        pile.service_max = max(pile.service_max, float(r))
        pile.service_min = min(pile.service_min, float(r))
    top, low = float(reactions.max()), float(reactions.min())
    out._keep(
        FootingCheck(
            "Pile compression", max(top, 0.0) / cap.allowable_compression, "Soil report (Qa)",
            f"R,max = {format_number(top / 1e3)} kN, "
            f"Qa = {format_number(cap.allowable_compression / 1e3)} kN", load.label,
        )
    )  # fmt: skip
    if low < 0.0:
        allowed = cap.allowable_tension
        out._keep(
            FootingCheck(
                "Pile tension", -low / allowed if allowed > 0.0 else math.inf, "Soil report (Ta)",
                f"T = {format_number(-low / 1e3)} kN, Ta = {format_number(allowed / 1e3)} kN",
                load.label,
            )
        )  # fmt: skip
    lateral = lateral_forces(cap, load)
    for pile, h in zip(out.piles, lateral, strict=True):
        pile.lateral = max(pile.lateral, float(h))
    if cap.allowable_lateral > 0.0:
        h_max = float(lateral.max())
        out._keep(
            FootingCheck(
                "Pile lateral force", h_max / cap.allowable_lateral, "Soil report (Ha)",
                f"H = {format_number(h_max / 1e3)} kN, "
                f"Ha = {format_number(cap.allowable_lateral / 1e3)} kN", load.label,
            )
        )  # fmt: skip


def _one_way_vc(cap: PileCap, d: float, rho: float) -> float:
    """``vc`` of a section without stirrups, MPa."""
    root = two_way_shear.sqrt_fc(cap.fc)
    if cap.close_piles:
        return 0.17 * cap.lam * root
    return min(0.66 * size_effect(d) * float(rho ** (1.0 / 3.0)), 0.42) * cap.lam * root


def _two_way_vc(cap: PileCap, d: float, b0: float, beta: float, alpha_s: float) -> float:
    vc = two_way_shear.punching_vc(cap.fc, d, b0, beta, alpha_s, cap.lam)
    return vc / size_effect(d) if cap.close_piles else vc


def _directions(cap: PileCap) -> Iterator[tuple[str, int, float, float, float, float]]:
    """``(direction, axis, d, column side, flexure side, column centre)`` of both ways."""
    yield "x", 0, cap.d_x, cap.cx, cap.flex_cx or cap.cx, cap.offset_x
    yield "y", 1, cap.d_y, cap.cy, cap.flex_cy or cap.cy, cap.offset_y


def _strength_checks(cap: PileCap, out: PileCapResult, load: FootingLoad, factor: float) -> None:
    act = base_actions(cap, load, with_weight=False)  # type: ignore[arg-type]
    reactions, _lost = pile_reactions(cap, _loaded(cap, load, factor))
    pressure = factor * cap.slab_weight() / cap.area
    for pile, r in zip(out.piles, reactions, strict=True):
        pile.strength_max = max(pile.strength_max, float(r))
        pile.strength_min = min(pile.strength_min, float(r))
    inside = _pile_inside(cap)
    if cap.method != "strut_and_tie":
        _one_way(cap, out, reactions, pressure, load.label)
        _column_punching(cap, out, reactions, pressure, load)
    _flexure(cap, out, reactions, pressure, load.label)
    _pile_punching(cap, out, reactions, load.label)
    if cap.method == "strut_and_tie" or (cap.method == "auto" and inside):
        _strut_and_tie_checks(cap, out, reactions, load.label)
    if act.n > 0.0:
        bearing = PHI_BEARING * 0.85 * cap.fc * cap.cx * cap.cy * cap.column_confinement()
        out._keep(
            FootingCheck(
                "Bearing on the cap", act.n / bearing, "ACI 318-19 22.8",
                f"Pu = {format_number(act.n / 1e3)} kN, φBn = {format_number(bearing / 1e3)} kN",
                load.label,
            )
        )  # fmt: skip


def _pile_inside(cap: PileCap) -> bool:
    """A pile off the column whose reaction does not count whole at a critical section."""
    d = min(cap.d_x, cap.d_y)
    for x, y in cap.piles:
        ax, ay = abs(x - cap.offset_x) - cap.cx / 2.0, abs(y - cap.offset_y) - cap.cy / 2.0
        gap = max(ax, ay)
        if gap > 0.0 and gap < d + cap.pile_size / 2.0:
            return True
    return False


def _one_way(
    cap: PileCap, out: PileCapResult, reactions: np.ndarray, pressure: float, label: str
) -> None:
    for direction, axis, d, c, _flex, o in _directions(cap):
        worst = (0.0, 0.0, 0.0)
        for sign in (1.0, -1.0):
            section = o + sign * (c / 2.0 + d)
            width = cap.chord(direction, section)
            if width <= 0.0:
                continue
            shear = sum(
                float(r) * shear_share(sign * (p[axis] - section), cap.pile_size)
                for p, r in zip(cap.piles, reactions, strict=True)
            )
            shear = abs(shear - pressure * cap.beyond(direction, section, sign)[0])
            rho = cap.steel(direction, width) / (width * d)
            strength = PHI_SHEAR * _one_way_vc(cap, d, rho) * width * d
            if shear / strength >= worst[0]:
                worst = (shear / strength, shear, strength)
        ratio, shear, strength = worst
        out._keep(
            FootingCheck(
                f"One-way shear ({direction.upper()} direction)", ratio,
                "ACI 318-19 22.5.5.1, 13.4.6.5",
                f"Vu = {format_number(shear / 1e3)} kN, φVc = {format_number(strength / 1e3)} kN"
                if strength else "no section in the cap", label,
            )
        )  # fmt: skip


def _column_punching(
    cap: PileCap, out: PileCapResult, reactions: np.ndarray, pressure: float, load: FootingLoad
) -> None:
    d = (cap.d_x + cap.d_y) / 2.0
    ox, oy = cap.offset_x, cap.offset_y
    b1, b2 = cap.cx + d, cap.cy + d
    x0, x1, y0, y1 = cap.bounds()
    sides = [ox - b1 / 2.0 > x0, ox + b1 / 2.0 < x1, oy - b2 / 2.0 > y0, oy + b2 / 2.0 < y1]
    if sum(sides) < 2:
        out._note("The column's punching perimeter does not fit in the cap: one-way shear governs.")
        return
    # The length of each side inside the outline (a hull cuts it short).
    b0 = 0.0
    for k, fits in enumerate(sides):
        if not fits:
            continue
        if k < 2:
            b0 += _overlap(cap, "x", ox + (-b1 / 2.0 if k == 0 else b1 / 2.0), oy, b2)
        else:
            b0 += _overlap(cap, "y", oy + (-b2 / 2.0 if k == 2 else b2 / 2.0), ox, b1)
    if b0 <= 0.0:
        return
    shear = 0.0
    for (x, y), r in zip(cap.piles, reactions, strict=True):
        gap = max(abs(x - ox) - b1 / 2.0, abs(y - oy) - b2 / 2.0)
        shear += float(r) * shear_share(gap, cap.pile_size)
    box = cap.polygon
    for axis, centre, half in ((0, ox, b1 / 2.0), (1, oy, b2 / 2.0)):
        box = _clip(_clip(box, axis, centre - half, 1.0), axis, centre + half, -1.0)
    shear = abs(shear - pressure * (cap.area - _area_centroid(box)[0]))
    alpha_s = {4: 40.0, 3: 30.0, 2: 20.0}[sum(sides)]
    beta = max(cap.cx, cap.cy) / min(cap.cx, cap.cy)
    phi_vc = PHI_SHEAR * _two_way_vc(cap, d, b0, beta, alpha_s)
    stress = shear / (b0 * d)
    mx, my = top_moments(cap, load)  # type: ignore[arg-type]
    # A perimeter the hull cuts has no closed form for Jc: only a whole one takes the moment.
    if sum(sides) == 4 and b0 > (2.0 * (b1 + b2)) * (1.0 - 1e-9):
        for moment, span, across in ((my, b1, b2), (mx, b2, b1)):
            critical = two_way_shear.critical_section(span - d, across - d, d, "interior")
            stress += critical.gamma_v * abs(moment) * critical.c_ab / critical.jc
    elif abs(mx) + abs(my) > 1e-9 * max(abs(load.force[2]), 1.0) * max(cap.cx, cap.cy):
        out._note(
            "The punching perimeter reaches the edge of the cap: its shear is checked, the "
            "transfer of the column moment by eccentric shear (8.4.4.2) is not."
        )
    out._keep(
        FootingCheck(
            "Two-way shear at the column", stress / phi_vc, "ACI 318-19 22.6.5.2, 8.4.4.2",
            f"vu = {format_number(stress)} MPa, φvc = {format_number(phi_vc)} MPa "
            f"(b0 = {b0:.0f} mm, αs = {alpha_s:g})", load.label,
        )
    )  # fmt: skip


def _overlap(cap: PileCap, direction: str, section: float, centre: float, length: float) -> float:
    """Length of a perimeter side at ``section`` inside the outline."""
    axis = 0 if direction == "x" else 1
    cut = [
        p[1 - axis] + (section - p[axis]) / (q[axis] - p[axis]) * (q[1 - axis] - p[1 - axis])
        for p, q in zip(cap.polygon, [*cap.polygon[1:], *cap.polygon[:1]], strict=True)
        if min(p[axis], q[axis]) <= section <= max(p[axis], q[axis]) and p[axis] != q[axis]
    ]
    if not cut:
        return 0.0
    return max(min(max(cut), centre + length / 2.0) - max(min(cut), centre - length / 2.0), 0.0)


def _flexure(
    cap: PileCap, out: PileCapResult, reactions: np.ndarray, pressure: float, label: str
) -> None:
    for direction, axis, d, _c, flex, o in _directions(cap):
        for sign in (1.0, -1.0):
            section = o + sign * flex / 2.0
            width = cap.chord(direction, section)
            if width <= 0.0:
                continue
            moment = sum(
                float(r) * max(sign * (p[axis] - section), 0.0)
                for p, r in zip(cap.piles, reactions, strict=True)
            )
            moment -= pressure * cap.beyond(direction, section, sign)[1]
            if moment >= 0.0:
                steel, depth, name = (
                    cap.steel(direction, width),
                    d,
                    f"Flexure ({direction.upper()} bars)",
                )
            else:
                steel, depth, name = cap.top_steel(width), cap.d_top, "Flexure (top bars)"
            demand = abs(moment)
            if moment < 0.0 and steel <= 0.0:
                out._keep(
                    FootingCheck(
                        name, math.inf, "ACI 318-19 13.2.7.1",
                        f"Mu = {format_number(demand / 1e6)} kN·m hogging, no top bars", label,
                    )
                )  # fmt: skip
                continue
            strength, phi = flexural_strength(steel, width, depth, cap.fc, cap.fy)
            out._keep(
                FootingCheck(
                    name, demand / strength if strength > 0.0 else math.inf,
                    "ACI 318-19 13.2.7.1, 22.2",
                    f"Mu = {format_number(demand / 1e6)} kN·m, "
                    f"φMn = {format_number(strength / 1e6)} kN·m (φ = {phi:.2f})", label,
                )
            )  # fmt: skip


def _edge_distances(cap: PileCap, pile: Point) -> list[float]:
    """Distance from a pile's centre to each side of the outline, nearest first."""
    polygon = cap.polygon
    out = []
    for (x0, y0), (x1, y1) in zip(polygon, [*polygon[1:], *polygon[:1]], strict=True):
        length = math.hypot(x1 - x0, y1 - y0)
        if length > 1e-9:
            out.append(((x1 - x0) * (pile[1] - y0) - (y1 - y0) * (pile[0] - x0)) / length)
    return sorted(out)


def pile_perimeter(cap: PileCap, pile: Point, d: float) -> tuple[float, float]:
    """``(b0, αs)`` at ``d/2`` around a pile: whole, or cut by one or two edges, the shortest."""
    size = cap.pile_size + d
    whole = math.pi * size if cap.pile_shape == "round" else 4.0 * size
    near = _edge_distances(cap, pile)
    options = [(whole, 40.0), (whole / 2.0 + 2.0 * near[0], 30.0)]
    options.append((whole / 4.0 + near[0] + near[1], 20.0))
    return min(options)


def _pile_punching(cap: PileCap, out: PileCapResult, reactions: np.ndarray, label: str) -> None:
    d = (cap.d_x + cap.d_y) / 2.0
    size = cap.pile_size + d
    whole = math.pi * size if cap.pile_shape == "round" else 4.0 * size
    worst: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def consider(force: float, b0: float, alpha_s: float) -> None:
        nonlocal worst
        strength = PHI_SHEAR * _two_way_vc(cap, d, b0, 1.0, alpha_s) * b0 * d
        ratio = abs(force) / strength
        if ratio > worst[0]:
            worst = (ratio, abs(force), strength, b0)

    for pile, r in zip(cap.piles, reactions, strict=True):
        consider(float(r), *pile_perimeter(cap, pile, d))
    for i, j in itertools.combinations(range(len(cap.piles)), 2):
        p, q = cap.piles[i], cap.piles[j]
        gap = math.dist(p, q)
        if gap >= size:
            continue
        force = float(reactions[i] + reactions[j])
        near_p, near_q = _edge_distances(cap, p), _edge_distances(cap, q)
        consider(force, whole + 2.0 * gap, 40.0)
        # Along an edge: half the ring, one side between the piles, both runs to the edge.
        consider(force, whole / 2.0 + gap + near_p[0] + near_q[0], 30.0)
        ends = min(near_p[1] + near_q[0], near_q[1] + near_p[0])
        consider(force, whole / 4.0 + gap + ends, 20.0)
    ratio, force, strength, b0 = worst
    out._keep(
        FootingCheck(
            "Two-way shear at the piles", ratio, "ACI 318-19 22.6.5.2, R13.2.7.2",
            f"Vu = {format_number(force / 1e3)} kN, φVc = {format_number(strength / 1e3)} kN "
            f"(b0 = {b0:.0f} mm)", label,
        )
    )  # fmt: skip


# ───────────────────────────── strut-and-tie ─────────────────────────────
@dataclass(frozen=True)
class Strut:
    """The strut from the column to one pile in compression."""

    pile: int
    reaction: float
    hx: float
    """Horizontal run along X, signed from the column to the pile, mm."""
    hy: float
    angle: float
    """With the horizontal, degrees."""
    force: float
    width: float
    """Across the strut at the pile: dp sin θ + wt cos θ, mm."""
    area: float
    strength: float
    """``φ fce Acs`` at the pile, N."""


@dataclass(frozen=True)
class StrutAndTie:
    """The three-dimensional truss of one strength load."""

    z: float
    """Lever arm between the bars and the middle of the upper node, mm."""
    node_depth: float
    struts: tuple[Strut, ...]
    tie_x: float
    """The larger tie force of the two sides of the column, N."""
    tie_y: float


def strut_and_tie(
    cap: PileCap,
    reactions: Sequence[float] | np.ndarray,
    *,
    node: Point | None = None,
    z: float | None = None,
    beta: float | None = None,
) -> StrutAndTie | None:
    """The truss under ``reactions``; None when the column cannot carry its struts.

    ``node`` is the upper node of a corner strut from the column's centre (a
    quarter of the column by default) and ``z`` fixes the lever arm instead of
    finding it. ``beta`` is ``βs``, ``0.60 λ`` by default.
    """
    nx, ny = node or (cap.cx / 4.0, cap.cy / 4.0)
    runs: list[tuple[int, float, float, float]] = []
    for k, ((x, y), r) in enumerate(zip(cap.piles, reactions, strict=True)):
        if r <= 0.0:
            continue
        dx, dy = x - cap.offset_x, y - cap.offset_y
        hx = math.copysign(max(abs(dx) - nx, 0.0), dx)
        hy = math.copysign(max(abs(dy) - ny, 0.0), dy)
        runs.append((k, float(r), hx, hy))
    if not runs:
        return None
    beta_s = BETA_STRUT * cap.lam if beta is None else beta
    pile_stress = PHI_STM * 0.85 * beta_s * cap.fc
    strut_stress = pile_stress * (cap.column_confinement() if cap.confinement else 1.0)
    boundary = PHI_STM * 0.85 * cap.fc
    direct = sum(r for _k, r, hx, hy in runs if hx == 0.0 and hy == 0.0)
    inclined = sum(r for _k, r, hx, hy in runs if hx != 0.0 or hy != 0.0)
    column = cap.cx * cap.cy - direct / strut_stress
    if inclined > 0.0 and column <= 0.0:
        return None
    d = (cap.d_x + cap.d_y) / 2.0

    def ties(arm: float) -> tuple[float, float]:
        out = []
        for axis in (2, 3):
            sides = [
                sum(run[1] * abs(run[axis]) for run in runs if s * run[axis] > 0.0) for s in (1, -1)
            ]
            out.append(max(sides) / arm)
        return out[0], out[1]

    depth = 0.0
    arm = z if z is not None else d
    if z is None:
        # The upper node grows with its struts and the struts with its depth.
        for _ in range(200):
            arm = d - depth / 2.0
            if arm <= 0.05 * d:
                return None
            tx, ty = ties(arm)
            need = max(tx / (boundary * cap.cy), ty / (boundary * cap.cx))
            for _k, r, hx, hy in runs:
                run = math.hypot(hx, hy)
                if run == 0.0:
                    continue
                theta = math.atan2(arm, run)
                side = math.sqrt(r / math.sin(theta) / strut_stress)
                bearing = column * r / inclined / side
                need = max(need, (side - bearing * math.sin(theta)) / math.cos(theta))
            if abs(need - depth) < 1e-6 * d:
                break
            depth = 0.5 * (depth + need)
    tie_depth = 2.0 * (cap.bar_clearance + (cap.bar_x_diameter + cap.bar_y_diameter) / 2.0)
    struts = []
    for k, r, hx, hy in runs:
        theta = math.atan2(arm, math.hypot(hx, hy))
        width = cap.pile_size * math.sin(theta) + tie_depth * math.cos(theta)
        shape = math.pi / 4.0 if cap.pile_shape == "round" else 1.0
        area = shape * cap.pile_size * width
        strength = pile_stress * cap.pile_confinement(cap.piles[k]) * area
        struts.append(
            Strut(k, r, hx, hy, math.degrees(theta), r / math.sin(theta), width, area, strength)
        )
    tx, ty = ties(arm)
    return StrutAndTie(arm, depth, tuple(struts), tx, ty)


STM_REFERENCE = "ACI 318-19 13.4.6.4, 23.4"


def _model_318_25(cap: PileCap, reactions: np.ndarray) -> StrutAndTie | None:
    """ACI 318-25 13.4.6.6: ``βs`` is 0.75 where Eq. (23.4.4) holds, else 0.4."""
    model = strut_and_tie(cap, reactions, beta=0.75)
    if model is None:
        return strut_and_tie(cap, reactions, beta=0.4)
    slope = min(math.tan(math.radians(min(s.angle, 89.0))) for s in model.struts)
    for direction, axis, d, c, _flex, o in _directions(cap):
        for sign in (1.0, -1.0):
            section = o + sign * c / 2.0
            shear = sum(
                float(r) for p, r in zip(cap.piles, reactions, strict=True)
                if sign * (p[axis] - section) > 0.0
            )  # fmt: skip
            limit = (
                PHI_STM * 0.42 * slope * cap.lam * size_effect(d) * two_way_shear.sqrt_fc(cap.fc)
            )
            if shear > limit * cap.chord(direction, section) * d:
                return strut_and_tie(cap, reactions, beta=0.4)
    return model


#: Clauses of 318-19 Chapter 13 that 318-25 renumbered.
_CLAUSES_25 = {"13.4.6.1": "13.4.6.2", "13.4.6.4": "13.4.6.6", "13.4.6.5": "13.4.6.7"}


def _cite_edition(cap: PileCap, out: PileCapResult) -> None:
    if cap.code != "ACI 318-25":
        return
    for check in out.checks:
        reference = check.reference.replace("ACI 318-19", "ACI 318-25")
        if "318-19" in check.reference:
            for old, new in _CLAUSES_25.items():
                if old in reference:
                    reference = reference.replace(old, new)
                    break
        check.reference = reference


def _strut_and_tie_checks(
    cap: PileCap, out: PileCapResult, reactions: np.ndarray, label: str
) -> None:
    out.strut_and_tie = True
    if float(reactions.max()) <= 0.0:
        return
    model = strut_and_tie(cap, reactions)
    if cap.code == "ACI 318-25":
        model = _model_318_25(cap, reactions)
    if model is None:
        out._keep(
            FootingCheck(
                "Strut at the column", math.inf, STM_REFERENCE,
                "the column's struts do not fit in the depth of the cap", label,
            )
        )  # fmt: skip
        return
    for strut in model.struts:
        out._keep(
            FootingCheck(
                "Strut at the pile", strut.force / strut.strength, STM_REFERENCE,
                f"Fu = {format_number(strut.force / 1e3)} kN, "
                f"φFns = {format_number(strut.strength / 1e3)} kN "
                f"(θ = {strut.angle:.1f}°)", label,
            )
        )  # fmt: skip
        out._keep(
            FootingCheck(
                "Strut angle", MIN_STRUT_ANGLE / strut.angle, "ACI 318-19 23.2.7",
                f"θ = {strut.angle:.1f}° ≥ {MIN_STRUT_ANGLE:.0f}°", label,
            )
        )  # fmt: skip
        ties = (strut.hx != 0.0) + (strut.hy != 0.0)
        beta_n = {0: 1.0, 1: 0.8, 2: 0.6}[ties]
        node = PHI_STM * 0.85 * beta_n * cap.fc * cap.pile_area
        node *= cap.pile_confinement(cap.piles[strut.pile])
        out._keep(
            FootingCheck(
                "Node on the pile", strut.reaction / node, "ACI 318-19 23.9.2",
                f"Ru = {format_number(strut.reaction / 1e3)} kN, "
                f"φFnn = {format_number(node / 1e3)} kN (βn = {beta_n:g})", label,
            )
        )  # fmt: skip
    for direction, _axis, _d, _c, _flex, o in _directions(cap):
        tie = model.tie_x if direction == "x" else model.tie_y
        if tie <= 0.0:
            continue
        width = cap.chord(direction, o)
        strength = PHI_STM * cap.steel(direction, width) * cap.fy
        out._keep(
            FootingCheck(
                f"Tie ({direction.upper()} bars)", tie / strength, "ACI 318-19 23.7.2",
                f"Tu = {format_number(tie / 1e3)} kN, φAs fy = {format_number(strength / 1e3)} kN",
                label,
            )
        )  # fmt: skip
        # From where the bars leave the node over the pile to their end, 23.8.5.
        db = cap.bar_x_diameter if direction == "x" else cap.bar_y_diameter
        length, kind, _reference = _bar_length(cap, db)
        room = cap.edge - cap.side_cover + cap.pile_size / 2.0
        flattest = min(s.angle for s in model.struts)
        layer = cap.bar_clearance + (cap.bar_x_diameter + cap.bar_y_diameter) / 2.0
        room += layer / math.tan(math.radians(flattest))
        out._keep(
            FootingCheck(
                f"Tie anchorage ({direction.upper()} bars)",
                length / room if room > 0.0 else math.inf, "ACI 318-19 23.8.5",
                f"{kind} = {length:.0f} mm, available {room:.0f} mm", label,
            )
        )  # fmt: skip


# ───────────────────────────── sizing ─────────────────────────────
_PILE_CHECKS = ("Pile compression", "Pile tension", "Pile lateral force")
_STEEL_PREFIXES = ("Flexure", "Minimum steel", "Bar spacing", "Tie (")


def _fits(result: PileCapResult, limit: float, *, steel: bool) -> bool:
    """The checks the bars decide (``steel``) or the thickness does, within ``limit``."""
    return all(
        c.ratio <= limit
        for c in result.checks
        if c.name not in _PILE_CHECKS and c.name.startswith(_STEEL_PREFIXES) == steel
    )


def size_pile_cap(
    cap: PileCap,
    service: Sequence[FootingLoad],
    strength: Sequence[FootingLoad],
    *,
    spacing: float,
    limit: float = 1.0,
    step: float = 50.0,
    max_thickness: float = 3000.0,
    keep_piles: bool = False,
) -> PileCap | None:
    """The fewest piles of a standard arrangement, then the thinnest cap and its bars.

    ``keep_piles`` sizes the thickness and the bars only. None when 12 piles or
    ``max_thickness`` are not enough.
    """

    def bars(base: PileCap) -> PileCap | None:
        for top in (0.0, *BAR_DIAMETERS):
            for db in BAR_DIAMETERS:
                for s in range(300, 99, -25):
                    trial = replace(
                        base, bar_x_diameter=db, bar_y_diameter=db, bar_x_spacing=float(s),
                        bar_y_spacing=float(s), top_bar_diameter=top, top_bar_spacing=float(s),
                    )  # fmt: skip
                    if _fits(check_pile_cap(trial, [], strength), limit, steel=True):
                        return trial
            if not any(p.strength_min < 0.0 for p in check_pile_cap(base, [], strength).piles):
                return None  # no pile pulls: top bars would not help
        return None

    counts = [0] if keep_piles else list(range(2, 13))
    for count in counts:
        group = cap if keep_piles else replace(cap, piles=tuple(arrangement(count, spacing)))
        thickness = max(math.ceil((MIN_CAP_DEPTH + cap.cover + 50.0) / step) * step, 2.0 * step)
        if not keep_piles:
            first = check_pile_cap(replace(group, thickness=thickness), service, [])
            if first.requires_verification or any(
                first.ratio(name) > limit for name in _PILE_CHECKS
            ):
                continue
        while thickness <= max_thickness:
            trial = replace(group, thickness=thickness)
            thickness += step
            # The shear strength grows with the steel: try with plenty of it first.
            rich = replace(
                trial, bar_x_diameter=25.0, bar_y_diameter=25.0, bar_x_spacing=100.0,
                bar_y_spacing=100.0,
            )  # fmt: skip
            piles = check_pile_cap(trial, service, [])
            if not keep_piles and any(piles.ratio(name) > limit for name in _PILE_CHECKS):
                break  # the heavier cap overloads the piles: one more
            depth = check_pile_cap(rich, [], strength)
            if any(
                depth.ratio(n) > limit
                for n in ("Two-way shear at the column", "Two-way shear at the piles",
                          "One-way shear (X direction)", "One-way shear (Y direction)")
            ):  # fmt: skip
                continue
            found = bars(trial)
            if found is not None and _fits(
                check_pile_cap(found, service, strength), limit, steel=False
            ):
                return found
    return None


__all__ = [
    "PileCap",
    "PileCapResult",
    "PileForces",
    "Strut",
    "StrutAndTie",
    "arrangement",
    "check_pile_cap",
    "lateral_forces",
    "pile_perimeter",
    "pile_reactions",
    "shear_share",
    "size_pile_cap",
    "strut_and_tie",
]
