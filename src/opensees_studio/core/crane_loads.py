"""Overhead travelling crane or monorail hoist on the runway beams of any 3D model.

Define → Crane Loads takes the members of the runway (two parallel lines for a
bridge crane, one for a monorail), the data of the crane and a code, and gives
one static load case per place, trolley side and sense of the horizontal forces,
plus an envelope over all of them. The envelope is what goes in the load
combinations, as one live load whose cases never act together.

**Wheel loads.** Typed from the maker's data sheet, or by statics: with the lifted
load P, trolley (and hoist) W_t, bridge W_b, rail to rail distance S, least
distance ``a`` from the hook to the rail and ``n`` wheels per rail::

    R_max = W_b/2 + (P + W_t)(S - a)/S      R_min = W_b/2 + (P + W_t) a/S

each over ``n``. A monorail carries P + W_t on its own line.

**Codes.**

* RNC-07 Arto. 10 c). Bridge crane: impact 25 % of the lifted load or 15 % of the
  wheel load, the worse; transverse 20 % of P + W_t, half on each rail;
  longitudinal 10 % of the reaction without impact. Monorail: impact 10 % (hand)
  or 25 % (electric); transverse 20 % of P + W_t. It gives no longitudinal force
  for a monorail: the 10 % is applied to it as well.
* ASCE 7-16 4.9: impact 25 % (cab or remote control, powered monorail), 10 %
  (pendant), 0 (hand geared); lateral 20 % of P + W_t, half on each rail (4.9.4
  asks for a share by lateral stiffness: equal rails); longitudinal 10 % of the
  wheel loads. Neither horizontal force for a hand-geared crane.

**Places.** The supports are the joints of the line that something else holds: a
restraint, a constraint or a member that is not of the runway. There is a place

* ``S1``, ``S2`` … at each support, with the greatest reaction of simple spans. The
  wheel over the support stands a thousandth of the span into it, on the side of
  the others, so the beam sees its greatest shear as well;
* ``V1``, ``V2`` … in each span, with the greatest moment of a simple span;
* ``E1``, ``E2`` at a free end past the last support.

A continuous runway has its extremes near those places, not exactly at them.

Case names: ``CRANE S2 A +T +L`` is the crane at support 2, trolley next to rail A,
transverse force towards +, longitudinal force towards +.

Every load acts on the axis of the runway beam: the torque of the transverse force
at the top of the rail and the eccentricity of the rail are not included.

Lengths and forces are in the project's units. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.labels import label_of
from opensees_studio.core.loads import NodalLoad, PointElementLoad
from opensees_studio.core.number_format import format_number

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

CRANE_CODES: dict[str, str] = {
    "rnc07": "RNC-07 Arto. 10 (Nicaragua)",
    "asce7_16": "ASCE 7-16 section 4.9",
}

#: How the crane is driven, which sets the impact.
OPERATIONS: dict[str, str] = {
    "cab": "Cab or remote control",
    "pendant": "Pendant",
    "hand": "Hand geared",
}
_ASCE_IMPACT = {"cab": 0.25, "pendant": 0.10, "hand": 0.0}

#: How far into its span the wheel over a support stands.
SUPPORT_OFFSET = 1e-3

DEFAULT_NAME = "CRANE"

Note = tuple[str, dict[str, str]]
"""A line for the preview: a text of the catalog and the values that go in it."""

BRIDGE_NOTE = (
    "Bridge crane on two rails {gauge} apart, {length} long, {supports} supports; rail A holds "
    "{a}, rail B {b}."
)
MONORAIL_NOTE = "Monorail on one line {length} long, {supports} supports."
WHEEL_NOTE = (
    "Wheel loads without impact: {most} (trolley near) and {least} (trolley far); with impact "
    "{most_impact} and {least_impact}."
)
SIDE_NOTE = "Transverse force {lateral} per wheel; longitudinal {long} per wheel at most."
LEVEL_NOTE = "The two rails are not at the same elevation."
NOTES = (BRIDGE_NOTE, MONORAIL_NOTE, WHEEL_NOTE, SIDE_NOTE, LEVEL_NOTE)


class CraneError(ValueError):
    """The runway or the crane's data give no loads."""


@dataclass(frozen=True)
class CraneParameters:
    """What Define → Crane Loads asks, in the project's units."""

    capacity: float = 0.0
    """Lifted load P."""
    trolley: float = 0.0
    """Trolley and hoist W_t."""
    bridge: float = 0.0
    """Bridge without the trolley W_b (a bridge crane only)."""
    approach: float = 0.0
    """Least distance from the hook to a rail."""
    wheels: int = 2
    """Wheels on each rail (on the only rail of a monorail)."""
    wheel_base: float = 0.0
    """Distance between consecutive wheels of a rail."""
    max_wheel: float = 0.0
    """Greatest static wheel load of the data sheet; 0 computes it."""
    min_wheel: float = 0.0
    """Wheel load of the other rail at the same time; 0 computes it."""
    code: str = "rnc07"
    operation: str = "cab"
    longitudinal: bool = True
    supports: bool = True
    """Places over the supports."""
    spans: bool = True
    """Places inside the spans."""
    name: str = DEFAULT_NAME


# ─────────────────────────── the runway ───────────────────────────
@dataclass(frozen=True)
class Rail:
    """One straight line of runway beams. Distances run along ``Runway.direction``."""

    members: tuple[tuple[int, float, float], ...]
    """``(element id, distance of end i, distance of end j)``."""
    joints: tuple[tuple[int, float], ...]
    """``(node id, distance)`` in order."""
    offset: np.ndarray
    """A point of the line at distance 0."""


@dataclass(frozen=True)
class Runway:
    """The rails, along X or Y or any horizontal direction."""

    rails: tuple[Rail, ...]
    direction: np.ndarray
    across: np.ndarray
    """Horizontal, from rail A towards rail B."""
    start: float
    end: float
    """The stretch every rail covers."""
    supports: tuple[float, ...]

    @property
    def gauge(self) -> float:
        """Distance between the rails in plan; 0 for a monorail."""
        if len(self.rails) < 2:
            return 0.0
        return float((self.rails[1].offset - self.rails[0].offset) @ self.across)


def find_runway(project: Project, element_ids: Iterable[int]) -> Runway:
    """Read one or two parallel horizontal lines from the chosen members.

    Raises:
        CraneError: when they are not that.
    """
    if project.ndm != 3:
        raise CraneError("Crane loads need a 3D model.")
    wanted = set(element_ids)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    chosen = [e for e in project.elements if e.id in wanted]
    if not chosen:
        raise CraneError("Select the runway beams: two parallel lines, or one for a monorail.")
    if any(not isinstance(e, FRAME_ELEMENT_CLASSES) for e in chosen):
        raise CraneError("The runway must be made of frame members only.")
    first: Any = chosen[0]
    direction = coords[first.nodes[1]] - coords[first.nodes[0]]
    if direction[int(np.argmax(np.abs(direction)))] < 0.0:
        direction = -direction
    length = float(np.linalg.norm(direction))
    if length == 0.0:
        raise CraneError("A runway beam has no length.")
    direction = direction / length
    if abs(direction[2]) > 1e-3:
        raise CraneError("The runway beams must be horizontal.")
    tol = 1e-3 * length

    lines: list[tuple[np.ndarray, list[Any]]] = []
    for e in chosen:
        a, b = coords[e.nodes[0]], coords[e.nodes[1]]
        d = b - a
        if float(np.linalg.norm(d - (d @ direction) * direction)) > tol:
            raise CraneError("The runway beams must be straight and parallel to each other.")
        foot = a - (a @ direction) * direction
        for place, members in lines:
            if float(np.linalg.norm(foot - place)) <= tol:
                members.append(e)
                break
        else:
            lines.append((foot, [e]))
    if len(lines) > 2:
        raise CraneError(
            f"The selection has {len(lines)} parallel lines: a bridge crane runs on two."
        )

    rails = [_rail(place, members, coords, direction, tol) for place, members in lines]
    across = np.array([-direction[1], direction[0], 0.0])
    if direction[1] > direction[0]:
        across = -across  # along Y the rails go A to B towards +X
    rails.sort(key=lambda r: float(r.offset @ across))
    if len(rails) == 2 and float((rails[1].offset - rails[0].offset) @ across) <= tol:
        raise CraneError(
            "The two lines are one above the other: they are not the rails of a crane."
        )
    start = max(r.joints[0][1] for r in rails)
    end = min(r.joints[-1][1] for r in rails)
    if end - start <= tol:
        raise CraneError("The two lines do not face each other.")
    return Runway(
        rails=tuple(rails),
        direction=direction,
        across=across,
        start=start,
        end=end,
        supports=_supports(project, rails, wanted, start, end, tol),
    )


def _rail(
    place: np.ndarray,
    members: list[Any],
    coords: dict[int, np.ndarray],
    direction: np.ndarray,
    tol: float,
) -> Rail:
    spans = []
    joints: dict[int, float] = {}
    for e in members:
        ends = [float(coords[n] @ direction) for n in e.nodes[:2]]
        spans.append((e.id, ends[0], ends[1]))
        joints.update(zip(e.nodes[:2], ends, strict=True))
    spans.sort(key=lambda s: min(s[1], s[2]))
    for (_, a0, a1), (next_id, b0, b1) in itertools.pairwise(spans):
        gap = min(b0, b1) - max(a0, a1)
        if gap > tol:
            raise CraneError(f"The runway is interrupted before element {next_id}.")
        if gap < -tol:
            raise CraneError(f"Element {next_id} lies over another beam of the runway.")
    ordered = sorted(joints.items(), key=lambda j: j[1])
    return Rail(tuple(spans), tuple(ordered), place)


def _supports(
    project: Project, rails: Sequence[Rail], wanted: set[int], start: float, end: float, tol: float
) -> tuple[float, ...]:
    """Where something other than the runway holds one of the rails."""
    held = {n for e in project.elements if e.id not in wanted for n in e.nodes}
    held |= {n.id for n in project.nodes if any(n.restraint)}
    held |= {c.constrained_node for c in project.mp_constraints}
    held |= {c.retained_node for c in project.mp_constraints}
    held |= {c.constrained_node for c in project.rigid_links}
    held |= {c.retained_node for c in project.rigid_links}
    places: list[float] = []
    for s in sorted(s for r in rails for node, s in r.joints if node in held):
        if start - tol <= s <= end + tol and (not places or s - places[-1] > tol):
            places.append(min(max(s, start), end))
    if len(places) < 2:
        raise CraneError(
            "The runway needs two supports at least: joints with a column, a bracket, a link or "
            "a restraint."
        )
    return tuple(places)


# ─────────────────────────── places of the crane ───────────────────────────
@dataclass(frozen=True)
class CranePlace:
    """Where the wheels stand: distances along the runway."""

    label: str
    wheels: tuple[float, ...]


def _span_moment(wheels: np.ndarray, a: float, b: float) -> float:
    """Greatest moment of the simple span ``a``-``b`` under unit wheels, over the length unit."""
    inside = wheels[(wheels > a) & (wheels < b)]
    if not inside.size:
        return 0.0
    left = float(np.sum(b - inside)) / (b - a)
    return max(left * (x - a) - float(np.sum(x - inside[inside < x])) for x in map(float, inside))


def _reaction(wheels: np.ndarray, before: float | None, at: float, after: float | None) -> float:
    """Reaction at a support between two simple spans under unit wheels."""
    total = 0.0
    for x in wheels:
        if x == at:
            total += 1.0
        elif before is not None and before < x < at:
            total += (x - before) / (at - before)
        elif after is not None and at < x < after:
            total += (after - x) / (after - at)
    return total


def crane_places(runway: Runway, p: CraneParameters) -> list[CranePlace]:
    """The places of the module's docstring that ``p`` asks for."""
    gaps = np.arange(p.wheels) * p.wheel_base
    size = float(gaps[-1])
    lo, hi = runway.start, runway.end
    tol = 1e-9 * (hi - lo)
    if size > hi - lo + tol:
        raise CraneError("The crane is longer than its runway.")
    supports = runway.supports
    out: list[CranePlace] = []

    def fits(front: float) -> bool:
        return front >= lo - tol and front + size <= hi + tol

    def add(label: str, front: float) -> None:
        wheels = tuple(float(min(max(front + g, lo), hi)) for g in gaps)
        if all(max(abs(a - b) for a, b in zip(wheels, q.wheels, strict=True)) > tol for q in out):
            out.append(CranePlace(label, wheels))

    if p.supports:
        for k, at in enumerate(supports):
            before = supports[k - 1] if k else None
            after = supports[k + 1] if k + 1 < len(supports) else None
            options = []
            for wheel, gap in enumerate(gaps):
                if not fits(at - gap):
                    continue
                score = _reaction(at - gap + gaps, before, at, after)
                options.append((round(score, 9), -abs(2 * wheel - (p.wheels - 1)), wheel))
            if not options:
                continue
            wheel = max(options)[2]
            others_after = p.wheels - 1 - wheel
            towards = (
                1.0 if (others_after >= wheel and after is not None) or before is None else -1.0
            )
            neighbour = after if towards > 0.0 else before
            assert neighbour is not None
            shift = towards * SUPPORT_OFFSET * abs(neighbour - at)
            front = at - gaps[wheel]
            add(f"S{k + 1}", front + shift if fits(front + shift) else front)
    if p.spans:
        for k, (a, b) in enumerate(itertools.pairwise(supports)):
            middle = 0.5 * (a + b)
            fronts = [middle - g for g in gaps]
            for i, j in itertools.combinations(range(p.wheels), 2):
                centre = float(np.mean(gaps[i : j + 1]))
                fronts += [middle - 0.5 * (centre + gaps[m]) for m in range(i, j + 1)]
            fronts = [f for f in fronts if fits(f)] or [min(max(middle - size / 2, lo), hi - size)]
            best = max(fronts, key=lambda f: round(_span_moment(f + gaps, a, b), 9))
            add(f"V{k + 1}", best)
    if supports[0] - lo > 1e-3 * (hi - lo):
        add("E1", lo)
    if hi - supports[-1] > 1e-3 * (hi - lo):
        add("E2", hi - size)
    if not out:
        raise CraneError("Choose the supports, the spans, or both.")
    return out


# ─────────────────────────── the loads ───────────────────────────
@dataclass(frozen=True)
class WheelLoads:
    """Forces of one wheel: ``(rail with the trolley near, the other rail)``."""

    static: tuple[float, float]
    vertical: tuple[float, float]
    """With impact."""
    lateral: tuple[float, float]
    longitudinal: tuple[float, float]


def wheel_loads(p: CraneParameters, gauge: float) -> WheelLoads:
    """The wheel loads of ``p`` on rails ``gauge`` apart (0: a monorail).

    Raises:
        CraneError: on data that give no load.
    """
    if p.code not in CRANE_CODES:
        raise CraneError(f"Unknown code {p.code!r}.")
    if p.operation not in OPERATIONS:
        raise CraneError(f"Unknown operation {p.operation!r}.")
    if p.capacity <= 0.0:
        raise CraneError("Give the capacity of the crane.")
    if min(p.trolley, p.bridge, p.approach, p.max_wheel, p.min_wheel) < 0.0:
        raise CraneError("Weights and distances cannot be negative.")
    if p.wheels < 1:
        raise CraneError("The crane needs one wheel per rail at least.")
    if p.wheels > 1 and p.wheel_base <= 0.0:
        raise CraneError("Give the distance between the wheels of a rail.")
    monorail = gauge <= 0.0
    if monorail:
        near, far = 1.0, 0.0
        bridge = 0.0
    else:
        if p.approach >= 0.5 * gauge:
            raise CraneError(
                "The approach of the hook must be less than half the distance between rails."
            )
        near, far = (gauge - p.approach) / gauge, p.approach / gauge
        bridge = 0.5 * p.bridge
    n = p.wheels
    most = p.max_wheel or (bridge + (p.capacity + p.trolley) * near) / n
    least = 0.0 if monorail else p.min_wheel or (bridge + (p.capacity + p.trolley) * far) / n
    if least > most:
        raise CraneError("The greatest wheel load is less than that of the other rail.")
    lifted = (p.capacity * near / n, p.capacity * far / n)
    static = (most, least)
    hand = p.operation == "hand"
    if p.code == "rnc07":
        if monorail:
            factor = 0.10 if hand else 0.25
            vertical = (most * (1.0 + factor), 0.0)
        else:
            a, b = (max(w + 0.25 * q, 1.15 * w) for w, q in zip(static, lifted, strict=True))
            vertical = (a, b)
        no_side = False
    else:
        factor = _ASCE_IMPACT[p.operation]
        if monorail and not hand:
            factor = 0.25
        vertical = (most * (1.0 + factor), least * (1.0 + factor))
        no_side = hand
    side = 0.0 if no_side else 0.20 * (p.capacity + p.trolley) / n
    lateral = (side, 0.0) if monorail else (0.5 * side, 0.5 * side)
    along = 0.0 if no_side or not p.longitudinal else 0.10
    return WheelLoads(static, vertical, lateral, (along * most, along * least))


@dataclass
class CraneCase:
    """One load case, ready for a Plain pattern."""

    name: str
    nodal_loads: list[NodalLoad] = field(default_factory=list)
    point_loads: list[PointElementLoad] = field(default_factory=list)
    resultant: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def lists(self) -> dict[str, list[Any]]:
        """The lists of a ``PlainLoadPattern`` this case fills."""
        return {"nodal_loads": list(self.nodal_loads), "point_loads": list(self.point_loads)}


@dataclass
class CraneResult:
    """Every case of one crane."""

    runway: Runway
    wheels: WheelLoads
    places: list[CranePlace]
    cases: list[CraneCase]
    notes: list[Note]


def _signs(value: float) -> tuple[float, ...]:
    return (1.0, -1.0) if value > 0.0 else (0.0,)


def crane_loads(project: Project, element_ids: Iterable[int], p: CraneParameters) -> CraneResult:
    """The load cases of the crane ``p`` on the runway ``element_ids``.

    Raises:
        CraneError: when the runway or the data give no loads.
    """
    if p.name.split()[:1] != [DEFAULT_NAME]:
        raise CraneError(f"The name must start with the word {DEFAULT_NAME}.")
    runway = find_runway(project, element_ids)
    loads = wheel_loads(p, runway.gauge)
    places = crane_places(runway, p)
    prefix = " ".join(p.name.split())
    two = len(runway.rails) == 2
    coords = {n.id: n.coords for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    cases = []
    for place in places:
        for near in (0, 1) if two else (0,):
            for t, l_ in itertools.product(_signs(loads.lateral[0]), _signs(loads.longitudinal[0])):
                name = f"{prefix} {place.label}"
                if two:
                    name += f" {'AB'[near]}"
                name += f" {'+' if t > 0 else '-'}T" if t else ""
                name += f" {'+' if l_ > 0 else '-'}L" if l_ else ""
                case = CraneCase(name)
                total = np.zeros(3)
                for k, rail in enumerate(runway.rails):
                    side = 0 if k == near else 1
                    force = (
                        np.array([0.0, 0.0, -loads.vertical[side]])
                        + t * loads.lateral[side] * runway.across
                        + l_ * loads.longitudinal[side] * runway.direction
                    )
                    for s in place.wheels:
                        _put(case, rail, s, force, elements, coords)
                        total += force
                x, y, z = (float(c) for c in total)
                case.resultant = (x, y, z)
                cases.append(case)
    return CraneResult(runway, loads, places, cases, _notes(project, runway, loads))


def _put(
    case: CraneCase,
    rail: Rail,
    s: float,
    force: np.ndarray,
    elements: dict[int, Any],
    coords: dict[int, Any],
) -> None:
    """One wheel at distance ``s``: on the joint it stands on, else on the member."""
    size = rail.joints[-1][1] - rail.joints[0][1]
    for node_id, at in rail.joints:
        if abs(at - s) <= 1e-9 * size:
            fx, fy, fz = (float(c) for c in force)
            case.nodal_loads.append(NodalLoad(node_id=node_id, forces=(fx, fy, fz, 0.0, 0.0, 0.0)))
            return
    element_id, a, b = next(m for m in rail.members if min(m[1], m[2]) <= s <= max(m[1], m[2]))
    element = elements[element_id]
    axes = frame_local_axes(
        3, coords[element.nodes[0]], coords[element.nodes[1]], element.local_axis_angle
    )
    assert axes is not None  # find_runway refuses members without length
    biggest = float(np.abs(force).max())
    px, py, pz = (float(axis @ force) for axis in axes)
    px, py, pz = (0.0 if abs(v) < 1e-12 * biggest else v for v in (px, py, pz))
    case.point_loads.append(
        PointElementLoad(element_id=element_id, px=px, py=py, pz=pz, x=(s - a) / (b - a))
    )


def _notes(project: Project, runway: Runway, loads: WheelLoads) -> list[Note]:
    size = {
        "length": format_number(runway.end - runway.start),
        "supports": str(len(runway.supports)),
    }
    notes: list[Note] = []
    if len(runway.rails) == 2:
        a, b = runway.rails
        size |= {
            "gauge": format_number(runway.gauge),
            "a": label_of(project, "element", a.members[0][0]),
            "b": label_of(project, "element", b.members[0][0]),
        }
        notes.append((BRIDGE_NOTE, size))
        if abs(float(a.offset[2] - b.offset[2])) > 1e-3 * runway.gauge:
            notes.append((LEVEL_NOTE, {}))
    else:
        notes.append((MONORAIL_NOTE, size))
    notes.append(
        (
            WHEEL_NOTE,
            {
                "most": format_number(loads.static[0]),
                "least": format_number(loads.static[1]),
                "most_impact": format_number(loads.vertical[0]),
                "least_impact": format_number(loads.vertical[1]),
            },
        )
    )
    notes.append(
        (
            SIDE_NOTE,
            {
                "lateral": format_number(loads.lateral[0]),
                "long": format_number(loads.longitudinal[0]),
            },
        )
    )
    return notes


# ─────────────────────────── the envelope in the combinations ───────────────────────────
def crane_envelopes(project: Project) -> list[LoadCombination]:
    """The envelopes Define → Crane Loads made: ``CRANE``, ``CRANE 2`` …"""
    return [
        c
        for c in project.combinations
        if c.combination_type == "Envelope" and (c.name or "").split()[:1] == [DEFAULT_NAME]
    ]


#: Added to the id of an envelope where the combination generator wants a case id.
ENVELOPE_ID_BASE = 1_000_000_000


def with_envelopes(terms: Iterable[CombinationTerm]) -> list[CombinationTerm]:
    """The generator's terms, with the ids over :data:`ENVELOPE_ID_BASE` as combinations."""
    return [
        CombinationTerm(source="combination", ref_id=t.ref_id - ENVELOPE_ID_BASE, factor=t.factor)
        if t.source == "case" and t.ref_id > ENVELOPE_ID_BASE
        else t
        for t in terms
    ]


__all__ = [
    "BRIDGE_NOTE",
    "CRANE_CODES",
    "DEFAULT_NAME",
    "ENVELOPE_ID_BASE",
    "MONORAIL_NOTE",
    "NOTES",
    "OPERATIONS",
    "CraneCase",
    "CraneError",
    "CraneParameters",
    "CranePlace",
    "CraneResult",
    "Rail",
    "Runway",
    "WheelLoads",
    "crane_envelopes",
    "crane_loads",
    "crane_places",
    "find_runway",
    "wheel_loads",
    "with_envelopes",
]
