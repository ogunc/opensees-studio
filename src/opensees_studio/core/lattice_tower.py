"""Lattice towers: legs, bracing faces and horizontals, panel by panel.

A lattice tower here is a stack of **panels** between levels, on 3 or 4 legs.
Its plan is a square (4 legs) or an equilateral triangle (3 legs) centred on
the origin, as wide as ``base_width`` at the ground and narrowing linearly to
``top_width`` at ``taper_height``; above that it is straight. Every face of a
panel is braced with one :class:`Bracing` pattern:

* **X** - two diagonals crossing; they are joined where they cross, so each
  half is a member of its own length (the usual bolted crossing);
* **single** - one diagonal, alternating its direction from panel to panel (a
  Warren face);
* **K down** - from the two bottom leg joints up to the middle of the top
  horizontal (a chevron);
* **K up** - from the two top leg joints down to the middle of the bottom
  horizontal;
* **diamond** - from the middle of the bottom horizontal to the middle of each
  leg, and on to the middle of the top horizontal.

A level carries horizontals when a pattern of a panel next to it needs one,
when ``horizontals`` asks for them at every level, and always at the top.

The members are frames. The legs are continuous; a diagonal or a horizontal is
pinned at a leg (moments released, torsion kept so it cannot spin) and
continuous through a crossing or a mid joint, so every joint keeps a rotational
stiffness and the model is never singular. Nothing is cut again by Run's auto
mesh (``auto_mesh`` off on every member): the crossings and mid joints are
already joints, and a second cut would only add joints.

The geometry is written through :func:`opensees_studio.core.warehouse.portable`
(12 significant digits), so a tower regenerates byte for byte on every
processor. Z is up; the tower stands at ``origin``.

Telecom towers (TIA-222), transmission towers (ASCE 10) and the tower of an
elevated tank build on this. Pure: no Qt, no OpenSeesPy.
"""

from __future__ import annotations

import enum
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.warehouse import portable


class Bracing(enum.Enum):
    X = "x"
    SINGLE = "single"
    K_DOWN = "k_down"
    K_UP = "k_up"
    DIAMOND = "diamond"


#: (label, pattern) in the order a wizard offers them.
BRACING_LABELS: list[tuple[str, Bracing]] = [
    ("X bracing", Bracing.X),
    ("Single diagonal", Bracing.SINGLE),
    ("K bracing, down", Bracing.K_DOWN),
    ("K bracing, up", Bracing.K_UP),
    ("Diamond", Bracing.DIAMOND),
]

#: Member groups: key -> label.
GROUPS: dict[str, str] = {
    "legs": "Legs",
    "diagonals": "Diagonals",
    "horizontals": "Horizontals",
}

#: Colours of the groups in a preview.
GROUP_COLOURS: dict[str, str] = {
    "legs": "#1f4e79",
    "diagonals": "#c55a11",
    "horizontals": "#548235",
}

_FREE: Restraint6 = (False, False, False, False, False, False)
_FIXED: Restraint6 = (True, True, True, True, True, True)
_PINNED_BASE: Restraint6 = (True, True, True, False, False, False)
_PINNED = EndRelease(released=("M2", "M3"))


class LatticeTowerError(ValueError):
    """The specification cannot describe a lattice tower."""


@dataclass(frozen=True)
class Panel:
    """One panel: its height and how its faces are braced."""

    height: float
    bracing: Bracing = Bracing.X


@dataclass(frozen=True)
class LatticeTowerSpec:
    """Everything a tower is built from. Lengths in project units, Z up."""

    legs: int
    base_width: float
    top_width: float
    taper_height: float
    """Height where the taper ends and the straight part begins (0: straight from the base)."""
    panels: tuple[Panel, ...]
    """From the base up; their heights add up to the height of the tower."""
    horizontals: bool = False
    """A horizontal at every level, not only where a pattern needs one and at the top."""
    fixed_base: bool = False
    """Legs fixed at the base; pinned otherwise (the usual anchor bolts)."""
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)

    @property
    def height(self) -> float:
        return sum(p.height for p in self.panels)

    def levels(self) -> list[float]:
        """The height of every level, from 0 at the base."""
        out = [0.0]
        for panel in self.panels:
            out.append(portable(out[-1] + panel.height))
        return out

    def width_at(self, z: float) -> float:
        """The width of a face at height ``z``: the side of the square or triangle."""
        if self.taper_height <= 0.0 or z >= self.taper_height:
            return self.top_width
        return portable(
            self.base_width + (self.top_width - self.base_width) * z / self.taper_height
        )

    def check(self) -> None:
        if self.legs not in (3, 4):
            raise LatticeTowerError("A lattice tower has 3 or 4 legs.")
        if not self.panels:
            raise LatticeTowerError("Give the tower at least one panel.")
        if any(p.height <= 0.0 for p in self.panels):
            raise LatticeTowerError("Every panel must have a positive height.")
        if self.base_width <= 0.0 or self.top_width <= 0.0:
            raise LatticeTowerError("The base and top widths must be positive.")
        if self.taper_height < 0.0 or self.taper_height > self.height + 1e-9:
            raise LatticeTowerError("The taper must end between the base and the top of the tower.")
        if self.taper_height == 0.0 and not math.isclose(self.base_width, self.top_width):
            raise LatticeTowerError(
                "A tower without a taper is straight: give it the same base and top width."
            )


def uniform_panels(height: float, count: int, bracing: Bracing = Bracing.X) -> tuple[Panel, ...]:
    """``count`` panels of equal height adding up to ``height``."""
    if count < 1:
        raise LatticeTowerError("Give the tower at least one panel.")
    return tuple(Panel(portable(height / count), bracing) for _ in range(count))


@dataclass
class LatticeTower:
    """The built tower: models ready to insert, and what each element is."""

    spec: LatticeTowerSpec
    nodes: list[Node]
    elements: list[ElasticBeamColumn]
    members: dict[str, list[int]]
    """Group key (see :data:`GROUPS`) -> element ids."""
    leg_nodes: list[list[int]]
    """Per level, from the base: the joint of each leg."""
    unbraced: dict[int, float] = field(default_factory=dict)
    """Element id -> its length between the joints that hold it (its own length)."""
    face_of: dict[int, tuple[int, int]] = field(default_factory=dict)
    """Diagonal or horizontal element id -> ``(panel or level, face)``."""

    @property
    def base_node_ids(self) -> list[int]:
        return list(self.leg_nodes[0])

    def summary(self) -> str:
        spec = self.spec
        return (
            f"Lattice tower {spec.height:g} high on {spec.legs} legs, "
            f"{len(spec.panels)} panels: {len(self.nodes)} joints, "
            f"{len(self.elements)} members."
        )


def leg_positions(legs: int, width: float) -> list[tuple[float, float]]:
    """Plan position of each leg of a face ``width`` wide, centred on the origin.

    Square: counter-clockwise from (-w/2, -w/2). Triangle: the first face
    parallel to X on the -Y side, then counter-clockwise.
    """
    half = width / 2.0
    if legs == 4:
        return [(-half, -half), (half, -half), (half, half), (-half, half)]
    radius = width / math.sqrt(3.0)
    return [
        (radius * math.cos(math.radians(a)), radius * math.sin(math.radians(a)))
        for a in (210.0, 330.0, 90.0)
    ]


def _needs_bottom_horizontal(bracing: Bracing) -> bool:
    return bracing in (Bracing.K_UP, Bracing.DIAMOND)


def _needs_top_horizontal(bracing: Bracing) -> bool:
    return bracing in (Bracing.K_DOWN, Bracing.DIAMOND)


def build_lattice_tower(
    spec: LatticeTowerSpec,
    sections: Mapping[str, int],
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
) -> LatticeTower:
    """Joints and members of the tower ``spec`` describes.

    ``sections`` gives the section id of each group of :data:`GROUPS`.

    Raises:
        LatticeTowerError: when ``spec`` does not describe a tower.
    """
    spec.check()
    missing = [g for g in GROUPS if g not in sections]
    if missing:
        raise LatticeTowerError(f"No section for: {', '.join(missing)}.")
    ox, oy, oz = spec.origin
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    members: dict[str, list[int]] = {g: [] for g in GROUPS}
    counters = {"node": first_node_id, "element": first_element_id}
    coords: dict[int, tuple[float, float, float]] = {}

    def add_node(x: float, y: float, z: float, restraint: Restraint6 = _FREE) -> int:
        node_id = counters["node"]
        counters["node"] += 1
        point = (portable(ox + x), portable(oy + y), portable(oz + z))
        nodes.append(Node(id=node_id, coords=point, restraint=restraint))
        coords[node_id] = (x, y, z)
        return node_id

    def length(i: int, j: int) -> float:
        return portable(math.dist(coords[i], coords[j]))

    def add_element(group: str, i: int, j: int, *, pin_i: bool = False, pin_j: bool = False) -> int:
        element_id = counters["element"]
        counters["element"] += 1
        extra: dict[str, Any] = {"auto_mesh": False}
        if pin_i or pin_j:
            extra["releases"] = FrameReleases(
                i=_PINNED if pin_i else EndRelease(), j=_PINNED if pin_j else EndRelease()
            )
        elements.append(
            ElasticBeamColumn(id=element_id, nodes=(i, j), section_id=int(sections[group]), **extra)
        )
        members[group].append(element_id)
        unbraced[element_id] = length(i, j)
        return element_id

    def between(a: int, b: int, t: float) -> tuple[float, float, float]:
        pa, pb = coords[a], coords[b]
        return (
            pa[0] + (pb[0] - pa[0]) * t,
            pa[1] + (pb[1] - pa[1]) * t,
            pa[2] + (pb[2] - pa[2]) * t,
        )

    unbraced: dict[int, float] = {}
    face_of: dict[int, tuple[int, int]] = {}
    levels = spec.levels()
    n = spec.legs
    base = _FIXED if spec.fixed_base else _PINNED_BASE
    leg_nodes: list[list[int]] = []
    for k, z in enumerate(levels):
        restraint = base if k == 0 else _FREE
        leg_nodes.append(
            [add_node(x, y, z, restraint) for x, y in leg_positions(n, spec.width_at(z))]
        )

    # Where a horizontal is, and the joints that split it (the middle of a face).
    top = len(levels) - 1
    horizontal_at = {k: spec.horizontals or k == top for k in range(len(levels))}
    for p, panel in enumerate(spec.panels):
        if _needs_bottom_horizontal(panel.bracing):
            horizontal_at[p] = True
        if _needs_top_horizontal(panel.bracing):
            horizontal_at[p + 1] = True
    face_mid: dict[tuple[int, int], int] = {}
    leg_mid: dict[tuple[int, int], int] = {}

    def mid_of_face(level: int, face: int) -> int:
        key = (level, face)
        if key not in face_mid:
            a, b = leg_nodes[level][face], leg_nodes[level][(face + 1) % n]
            face_mid[key] = add_node(*between(a, b, 0.5))
        return face_mid[key]

    def mid_of_leg(panel: int, leg: int) -> int:
        key = (panel, leg)
        if key not in leg_mid:
            a, b = leg_nodes[panel][leg], leg_nodes[panel + 1][leg]
            leg_mid[key] = add_node(*between(a, b, 0.5))
        return leg_mid[key]

    # Faces: diagonals first, so the joints a horizontal or a leg passes are known.
    for p, panel in enumerate(spec.panels):
        for f in range(n):
            a0, b0 = leg_nodes[p][f], leg_nodes[p][(f + 1) % n]
            a1, b1 = leg_nodes[p + 1][f], leg_nodes[p + 1][(f + 1) % n]
            added: list[int] = []
            if panel.bracing is Bracing.X:
                w0, w1 = spec.width_at(levels[p]), spec.width_at(levels[p + 1])
                cross = add_node(*between(a0, b1, w0 / (w0 + w1)))
                added += [
                    add_element("diagonals", a0, cross, pin_i=True),
                    add_element("diagonals", cross, b1, pin_j=True),
                    add_element("diagonals", b0, cross, pin_i=True),
                    add_element("diagonals", cross, a1, pin_j=True),
                ]
            elif panel.bracing is Bracing.SINGLE:
                start, end = (a0, b1) if p % 2 == 0 else (b0, a1)
                added.append(add_element("diagonals", start, end, pin_i=True, pin_j=True))
            elif panel.bracing is Bracing.K_DOWN:
                m = mid_of_face(p + 1, f)
                added += [
                    add_element("diagonals", a0, m, pin_i=True, pin_j=True),
                    add_element("diagonals", b0, m, pin_i=True, pin_j=True),
                ]
            elif panel.bracing is Bracing.K_UP:
                m = mid_of_face(p, f)
                added += [
                    add_element("diagonals", m, a1, pin_i=True, pin_j=True),
                    add_element("diagonals", m, b1, pin_i=True, pin_j=True),
                ]
            else:  # diamond
                bottom, upper = mid_of_face(p, f), mid_of_face(p + 1, f)
                la, lb = mid_of_leg(p, f), mid_of_leg(p, (f + 1) % n)
                added += [
                    add_element("diagonals", bottom, la, pin_i=True, pin_j=True),
                    add_element("diagonals", la, upper, pin_i=True, pin_j=True),
                    add_element("diagonals", bottom, lb, pin_i=True, pin_j=True),
                    add_element("diagonals", lb, upper, pin_i=True, pin_j=True),
                ]
            for element_id in added:
                face_of[element_id] = (p, f)

    # Legs: continuous, through the joints a diamond puts at their middle.
    for leg in range(n):
        for p in range(len(spec.panels)):
            path = [leg_nodes[p][leg]]
            if (p, leg) in leg_mid:
                path.append(leg_mid[(p, leg)])
            path.append(leg_nodes[p + 1][leg])
            for i, j in itertools.pairwise(path):
                add_element("legs", i, j)

    # Horizontals: pinned at the legs, continuous through the middle of the face.
    for k in range(len(levels)):
        if not horizontal_at[k]:
            continue
        for f in range(n):
            a, b = leg_nodes[k][f], leg_nodes[k][(f + 1) % n]
            if (k, f) in face_mid:
                m = face_mid[(k, f)]
                ids = [
                    add_element("horizontals", a, m, pin_i=True),
                    add_element("horizontals", m, b, pin_j=True),
                ]
            else:
                ids = [add_element("horizontals", a, b, pin_i=True, pin_j=True)]
            for element_id in ids:
                face_of[element_id] = (k, f)

    return LatticeTower(
        spec=spec,
        nodes=nodes,
        elements=elements,
        members=members,
        leg_nodes=leg_nodes,
        unbraced=unbraced,
        face_of=face_of,
    )


def faces(legs: int) -> Sequence[tuple[int, int]]:
    """The legs of each face, in order: ``(0, 1), (1, 2), …, (n-1, 0)``."""
    return [(f, (f + 1) % legs) for f in range(legs)]


__all__ = [
    "BRACING_LABELS",
    "GROUPS",
    "GROUP_COLOURS",
    "Bracing",
    "LatticeTower",
    "LatticeTowerError",
    "LatticeTowerSpec",
    "Panel",
    "build_lattice_tower",
    "faces",
    "leg_positions",
    "uniform_panels",
]
