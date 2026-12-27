"""The frame of a steel stair: stringers, treads, a landing and its posts.

A stair climbs ``height`` in ``risers`` equal risers of ``height / risers``,
each tread ``going`` deep in plan. Flight 1 starts at ``origin`` and runs
along +X, its two stringers ``width`` apart (at y = 0 and y = width). Three
layouts:

- ``straight``: one flight of every riser, from the ground to the top.
- ``u``: flight 1 climbs half the risers (rounded up) to a landing
  ``landing_length`` deep along X; flight 2 climbs the rest back along -X,
  beside flight 1 with a ``well`` between them. The landing spans both flights,
  ``2 width + well`` across.
- ``l``: flight 1 climbs half the risers to a square landing ``width`` by
  ``width``; flight 2 turns 90° and climbs the rest along +Y.

A flight of ``r`` risers is a straight stringer line from its foot to the
landing (or the top) through the nosing of every tread: ``r - 1`` treads at
``going`` spacing, the last riser landing on the landing or the floor above.
Each tread is a member between the two stringers at its nosing, rigidly
connected (welded). The landing is framed by beams along both of its edges
and along each stringer line, rigidly connected. It stands on four ``posts``
down to the ground (pinned bases), or hangs from the building on pins at its
two outer corners (``hung``).

The foot of flight 1 is ``pinned``, ``fixed`` or ``sliding`` (free to move
along the flight, as a stair seated on a slotted plate); the top of the last
flight is pinned to the floor above. A pinned or sliding end is a fork: it
keeps the stringer from twisting about its own axis and leaves it free to turn
in its own vertical plane.

Lengths are in the project's units. Coordinates go through
:func:`opensees_studio.core.warehouse.portable` so a stair regenerates byte for
byte on every processor. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass, field

from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.warehouse import portable

#: The kinds of member of a stair, in the order their groups are listed.
STAIR_MEMBERS = ("stringer", "tread", "landing", "post")

#: Layouts: key → label.
STAIR_KINDS = {"straight": "Straight", "u": "U (half turn)", "l": "L (quarter turn)"}

#: How the foot of the first flight is held: key → label.
STAIR_BASES = {"pinned": "Pinned", "fixed": "Fixed", "sliding": "Sliding along the flight"}

#: How the landing is held: key → label.
LANDING_SUPPORTS = {"posts": "Posts to the ground", "hung": "Pinned to the building"}

_TOL = 1e-9
_FIXED = (True, True, True, True, True, True)
_PIN = (True, True, True, False, False, False)


class StairError(ValueError):
    """The numbers do not describe a stair that can be built."""


@dataclass(frozen=True)
class StairSpec:
    """The geometry of a stair, in the project's length unit."""

    height: float
    width: float
    risers: int
    going: float
    kind: str = "straight"
    landing_length: float = 0.0
    """Depth of a U landing along the flights; an L landing is ``width`` square."""
    well: float = 0.0
    """Gap between the two flights of a U stair."""
    base: str = "pinned"
    landing_support: str = "posts"
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        for name in ("height", "width", "going"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                raise StairError(f"The {name} must be positive.")
        if self.kind not in STAIR_KINDS:
            raise StairError(f"Unknown stair layout {self.kind!r}.")
        if self.base not in STAIR_BASES:
            raise StairError(f"Unknown support {self.base!r} at the foot of the stair.")
        if self.landing_support not in LANDING_SUPPORTS:
            raise StairError(f"Unknown landing support {self.landing_support!r}.")
        least = 2 if self.kind == "straight" else 4
        if self.risers < least:
            raise StairError(
                f"A {STAIR_KINDS[self.kind].lower()} stair needs at least {least} risers."
            )
        if self.kind == "u":
            if not (math.isfinite(self.landing_length) and self.landing_length > 0.0):
                raise StairError("A U stair needs the depth of its landing.")
            if not (math.isfinite(self.well) and self.well >= 0.0):
                raise StairError("The well between the flights cannot be negative.")

    @property
    def rise(self) -> float:
        """Height of one riser."""
        return self.height / self.risers

    def flight_risers(self) -> tuple[int, ...]:
        """Risers of each flight, bottom first."""
        if self.kind == "straight":
            return (self.risers,)
        first = (self.risers + 1) // 2
        return (first, self.risers - first)

    @property
    def landing_level(self) -> float:
        """Height of the landing above the foot; 0 for a straight stair."""
        return 0.0 if self.kind == "straight" else self.flight_risers()[0] * self.rise

    @property
    def across(self) -> float:
        """Width of the landing across the flights."""
        return 2.0 * self.width + self.well if self.kind == "u" else self.width

    @property
    def landing_depth(self) -> float:
        """Depth of the landing along flight 1."""
        if self.kind == "u":
            return self.landing_length
        return self.width if self.kind == "l" else 0.0

    def plan_area(self) -> float:
        """Area of the treads and the landing in plan (what the live load covers)."""
        flights = sum(r * self.going for r in self.flight_risers()) * self.width
        return flights + self.landing_depth * self.across


@dataclass
class Flight:
    """One flight: its two stringer lines and the treads between them."""

    risers: int
    stringers: list[list[int]] = field(default_factory=list)
    """Element ids of each stringer, foot to head."""
    direction: tuple[float, float] = (1.0, 0.0)
    """Horizontal unit vector the flight climbs along."""


@dataclass
class Stair:
    """The joints and members of a stair, and what each one is."""

    spec: StairSpec
    nodes: list[Node]
    elements: list[ElasticBeamColumn]
    members: dict[str, list[int]] = field(default_factory=dict)
    flights: list[Flight] = field(default_factory=list)
    landing_lines: dict[int, float] = field(default_factory=dict)
    """Landing beam along X (element id) → width of landing it carries."""


def _fork(direction: tuple[float, float]) -> tuple[bool, ...]:
    """A pinned end of a stringer along ``direction``: free to turn only in its own plane."""
    if abs(direction[0]) > abs(direction[1]):
        return (True, True, True, True, False, True)
    return (True, True, True, False, True, True)


def _sliding(direction: tuple[float, float]) -> tuple[bool, ...]:
    fork = list(_fork(direction))
    fork[0 if abs(direction[0]) > abs(direction[1]) else 1] = False
    return tuple(fork)


def build_stair(
    spec: StairSpec,
    sections: Mapping[str, int],
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
) -> Stair:
    """Joints and members of ``spec``; ``sections`` maps each member kind to a section id."""
    missing = [kind for kind in STAIR_MEMBERS if kind not in sections]
    if missing:
        raise StairError(f"No section for the {', '.join(missing)}.")
    ox, oy, oz = spec.origin
    nodes: list[Node] = []
    index: dict[tuple[float, float, float], int] = {}

    def joint(x: float, y: float, z: float) -> int:
        key = (round(x, 9), round(y, 9), round(z, 9))
        found = index.get(key)
        if found is not None:
            return found
        node = Node(
            id=first_node_id + len(nodes),
            coords=(portable(ox + x), portable(oy + y), portable(oz + z)),
        )
        nodes.append(node)
        index[key] = node.id
        return node.id

    def hold(node_id: int, restraint: tuple[bool, ...]) -> None:
        node = nodes[node_id - first_node_id]
        node.restraint = tuple(a or b for a, b in zip(node.restraint, restraint, strict=True))  # type: ignore[assignment]

    elements: list[ElasticBeamColumn] = []
    stair = Stair(spec=spec, nodes=nodes, elements=elements, members={k: [] for k in STAIR_MEMBERS})

    def member(kind: str, i: int, j: int) -> int:
        element = ElasticBeamColumn(
            id=first_element_id + len(elements),
            nodes=(i, j),
            section_id=int(sections[kind]),
            auto_mesh=False,
        )
        elements.append(element)
        stair.members[kind].append(element.id)
        return element.id

    rise, going, width = spec.rise, spec.going, spec.width
    counts = spec.flight_risers()
    # (foot x, foot y, foot z, direction, lateral offsets of the two stringers)
    layouts: list[tuple[float, float, float, tuple[float, float], tuple[float, float]]]
    if spec.kind == "straight":
        layouts = [(0.0, 0.0, 0.0, (1.0, 0.0), (0.0, width))]
    else:
        x0 = counts[0] * going
        z0 = spec.landing_level
        layouts = [(0.0, 0.0, 0.0, (1.0, 0.0), (0.0, width))]
        if spec.kind == "u":
            far = width + spec.well
            layouts.append((x0, 0.0, z0, (-1.0, 0.0), (far, far + width)))
        else:
            layouts.append((x0, width, z0, (0.0, 1.0), (0.0, width)))

    heads: list[list[int]] = []
    for (fx, fy, fz, (dx, dy), offsets), count in zip(layouts, counts, strict=True):
        flight = Flight(risers=count, direction=(dx, dy))
        lines: list[list[int]] = []
        for offset in offsets:
            if dx:  # along X: the stringer at y = offset
                points = [(fx + dx * k * going, offset, fz + k * rise) for k in range(count + 1)]
            else:  # along Y: the stringer at x = fx + offset
                points = [
                    (fx + offset, fy + dy * k * going, fz + k * rise) for k in range(count + 1)
                ]
            ids = [joint(*p) for p in points]
            lines.append(ids)
            flight.stringers.append([member("stringer", a, b) for a, b in itertools.pairwise(ids)])
        for k in range(1, count):
            member("tread", lines[0][k], lines[1][k])
        heads.append([line[-1] for line in lines])
        stair.flights.append(flight)
        if len(stair.flights) == 1:
            foot = (
                _FIXED
                if spec.base == "fixed"
                else (_sliding((dx, dy)) if spec.base == "sliding" else _fork((dx, dy)))
            )
            for line in lines:
                hold(line[0], foot)
    for node_id in heads[-1]:
        hold(node_id, _fork(stair.flights[-1].direction))

    if spec.kind != "straight":
        x0, z0 = counts[0] * going, spec.landing_level
        x1 = x0 + spec.landing_depth
        ys = sorted(
            {0.0, width, spec.across} | ({width + spec.well} if spec.kind == "u" else set())
        )
        # Beams across the landing at both of its edges...
        for x in (x0, x1):
            for a, b in itertools.pairwise(ys):
                member("landing", joint(x, a, z0), joint(x, b, z0))
        # ...and along X on every stringer line, each carrying its strip of landing.
        for k, y in enumerate(ys):
            lo = (ys[k - 1] + y) / 2.0 if k else y
            hi = (y + ys[k + 1]) / 2.0 if k < len(ys) - 1 else y
            stair.landing_lines[member("landing", joint(x0, y, z0), joint(x1, y, z0))] = hi - lo
        if spec.landing_support == "posts":
            for x in (x0, x1):
                for y in (ys[0], ys[-1]):
                    base = joint(x, y, 0.0)
                    hold(base, _PIN)
                    member("post", base, joint(x, y, z0))
        else:
            for y in (ys[0], ys[-1]):
                hold(joint(x1, y, z0), _PIN)
    return stair


__all__ = [
    "LANDING_SUPPORTS",
    "STAIR_BASES",
    "STAIR_KINDS",
    "STAIR_MEMBERS",
    "Flight",
    "Stair",
    "StairError",
    "StairSpec",
    "build_stair",
]
