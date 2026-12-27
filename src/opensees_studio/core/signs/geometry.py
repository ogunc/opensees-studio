"""The frame of a sign: posts, and a panel of horizontal rails and vertical studs.

A sign stands in the global **X-Z plane** (its face looks along ±Y) at
``origin``. Its panel is ``panel_width`` (``B``) wide and ``panel_height``
(``s``) high, its bottom ``clearance`` above the ground, so its top is at
``h = clearance + s``. It stands on one post (a monopole: the panel centred on
it, or off to one side by ``panel_offset``, a "flag" sign when the post falls
outside the panel) or on two posts ``post_spacing`` apart, under the panel's
centre.

The panel is framed by ``rails`` horizontal members (at least the top and the
bottom one, evenly spaced) carried by the posts, and by vertical studs at both
edges and ``studs`` more in between, evenly spaced. The rails run from end to
end of the frame, through the posts, continuous; a rail reaches past the panel
to a post that stands outside it. The studs are pinned at each rail (moments
released, torsion kept), so they only tie the rails together and carry their
own share of the face; the posts are continuous from the base, which is fixed,
to the top rail.

Lengths are in the project's units. Coordinates go through
:func:`opensees_studio.core.warehouse.portable` so a sign regenerates byte for
byte on every processor. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass, field

from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.warehouse import portable

#: The kinds of member of a sign, in the order their groups are listed.
SIGN_MEMBERS = ("post", "rail", "stud")

#: A stud: no moments at either end, torsion kept so it cannot spin.
STUD_RELEASES = FrameReleases(
    i=EndRelease(released=("M2", "M3")), j=EndRelease(released=("M2", "M3"))
)

_FIXED = (True, True, True, True, True, True)
_TOL = 1e-9


class SignError(ValueError):
    """The numbers do not describe a sign that can be built."""


@dataclass(frozen=True)
class SignSpec:
    """The geometry of a sign, in the project's length unit."""

    panel_width: float
    panel_height: float
    clearance: float
    posts: int = 1
    post_spacing: float = 0.0
    """Distance between the two posts (two-post signs only)."""
    panel_offset: float = 0.0
    """Horizontal distance from the post to the centre of the panel (one post only)."""
    rails: int = 3
    studs: int = 0
    """Vertical studs between the two edge studs."""
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        for name in ("panel_width", "panel_height"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                raise SignError(f"The {name.replace('_', ' ')} must be positive.")
        if not (math.isfinite(self.clearance) and self.clearance >= 0.0):
            raise SignError("The clearance under the panel cannot be negative.")
        if self.posts not in (1, 2):
            raise SignError("A sign stands on one post or on two.")
        if self.posts == 2:
            if not 0.0 < self.post_spacing <= self.panel_width + _TOL:
                raise SignError("Two posts stand under the panel, closer than its width.")
            if self.panel_offset:
                raise SignError("Only a one-post sign can carry its panel off centre.")
        if self.rails < 2:
            raise SignError("A panel needs at least a top and a bottom rail.")
        if self.studs < 0:
            raise SignError("The number of studs cannot be negative.")

    @property
    def top(self) -> float:
        """``h``: the top of the panel above the ground."""
        return self.clearance + self.panel_height

    @property
    def panel_left(self) -> float:
        """x of the panel's left edge, from the origin."""
        centre = self.panel_offset if self.posts == 1 else 0.0
        return centre - self.panel_width / 2.0

    @property
    def panel_right(self) -> float:
        return self.panel_left + self.panel_width

    def post_xs(self) -> list[float]:
        if self.posts == 1:
            return [0.0]
        return [-self.post_spacing / 2.0, self.post_spacing / 2.0]

    def rail_zs(self) -> list[float]:
        step = self.panel_height / (self.rails - 1)
        return [self.clearance + k * step for k in range(self.rails)]

    def stud_xs(self) -> list[float]:
        """The studs: both edges and the ones between, less those on a post."""
        step = self.panel_width / (self.studs + 1)
        xs = [self.panel_left + k * step for k in range(self.studs + 2)]
        posts = self.post_xs()
        return [x for x in xs if all(abs(x - p) > _TOL for p in posts)]


@dataclass
class Sign:
    """The joints and members of a sign, and what each one is."""

    spec: SignSpec
    nodes: list[Node]
    elements: list[ElasticBeamColumn]
    members: dict[str, list[int]] = field(default_factory=dict)
    """Element ids of each kind of :data:`SIGN_MEMBERS`."""
    rail_level: dict[int, int] = field(default_factory=dict)
    """Rail element id → index of its rail, from the bottom."""
    post_elements: dict[int, int] = field(default_factory=dict)
    """Post element id → index of its post (:meth:`SignSpec.post_xs`)."""
    base_nodes: list[int] = field(default_factory=list)


def build_sign(
    spec: SignSpec,
    sections: Mapping[str, int],
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
) -> Sign:
    """Joints and members of ``spec``; ``sections`` maps each member kind to a section id."""
    missing = [kind for kind in SIGN_MEMBERS if kind not in sections]
    if missing:
        raise SignError(f"No section for the {', '.join(missing)}.")
    ox, oy, oz = spec.origin
    nodes: list[Node] = []
    index: dict[tuple[float, float], int] = {}

    def joint(x: float, z: float, *, fixed: bool = False) -> int:
        key = (round(x, 9), round(z, 9))
        found = index.get(key)
        if found is not None:
            return found
        node = Node(
            id=first_node_id + len(nodes),
            coords=(portable(ox + x), portable(oy), portable(oz + z)),
            restraint=_FIXED if fixed else (False,) * 6,
        )
        nodes.append(node)
        index[key] = node.id
        return node.id

    elements: list[ElasticBeamColumn] = []
    sign = Sign(spec=spec, nodes=nodes, elements=elements, members={k: [] for k in SIGN_MEMBERS})

    def member(kind: str, i: int, j: int, **extra: object) -> int:
        element = ElasticBeamColumn(
            id=first_element_id + len(elements),
            nodes=(i, j),
            section_id=int(sections[kind]),
            auto_mesh=False,
            **extra,  # type: ignore[arg-type]
        )
        elements.append(element)
        sign.members[kind].append(element.id)
        return element.id

    levels = spec.rail_zs()
    posts = spec.post_xs()
    for k, x in enumerate(posts):
        below = joint(x, 0.0, fixed=True)
        sign.base_nodes.append(below)
        for z in levels:
            if z <= _TOL:
                continue
            above = joint(x, z)
            sign.post_elements[member("post", below, above)] = k
            below = above
    studs = spec.stud_xs()
    stations = sorted({*posts, *studs, spec.panel_left, spec.panel_right})
    for level, z in enumerate(levels):
        for a, b in itertools.pairwise(stations):
            sign.rail_level[member("rail", joint(a, z), joint(b, z))] = level
    for x in studs:
        for z0, z1 in itertools.pairwise(levels):
            member("stud", joint(x, z0), joint(x, z1), releases=STUD_RELEASES)
    return sign


__all__ = [
    "SIGN_MEMBERS",
    "STUD_RELEASES",
    "Sign",
    "SignError",
    "SignSpec",
    "build_sign",
]
