"""Subdivide frame members that use a :class:`NonprismaticSection`.

A nonprismatic section is a library template made of prismatic elastic
sections.  OpenSees has no linear tapered frame element, so the modeler
materialises the template as a chain of ordinary ``elasticBeamColumn``
elements: the member is split into ``subdivisions`` pieces, equal along each
segment and ending at every segment boundary, and each piece gets the elastic
section interpolated at its midpoint.  The original frame's loads are split
across the pieces too.

The template (and the prismatic sections it refers to) stays in
``project.sections`` so the Section Library can keep editing it, but no
element references it after materialisation.

The module is import-only: the importer calls :func:`materialize_nonprismatic`
after building the load patterns, and the GUI assignment command calls it when
a nonprismatic section is assigned to a selection.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    Group,
    Node,
    NonprismaticSection,
    NonprismaticSegment,
    PlainLoadPattern,
    PointElementLoad,
    TemperatureLoad,
    TrapezoidalElementLoad,
    UniformElementLoad,
)
from opensees_studio.core.geometry.frame_options import (
    EndRelease,
    FrameEndOffsets,
    FrameReleases,
)

if TYPE_CHECKING:
    from opensees_studio.core import Project

_VARIATION_ORDER = {"linear": 1, "parabolic": 2, "cubic": 3}
"""The root of EI that is linear along a segment."""

_EPS = 1e-12
_POSITION_DIGITS = 11
"""Positions are rounded, so a refresh finds the sections the first split made."""

NONPRISMATIC_GROUP_PREFIX = "Nonprismatic section"
"""Name prefix of the group that remembers one subdivided member.

The group lets the Section Library find the pieces again after the template is
edited and refresh their section properties without touching the topology.
"""


def _taper_group_name(template_id: int, member_id: int) -> str:
    return f"{NONPRISMATIC_GROUP_PREFIX} {template_id} member {member_id}"


@dataclass
class MaterializationReport:
    """What :func:`materialize_nonprismatic` changed in the project."""

    members: int = 0
    elements: int = 0
    nodes: int = 0
    sections: int = 0
    subdivisions: dict[int, int] = field(default_factory=dict)
    """Template section id -> number of pieces used by the first member of it."""

    def merge(self, other: MaterializationReport) -> None:
        self.members += other.members
        self.elements += other.elements
        self.nodes += other.nodes
        self.sections += other.sections
        self.subdivisions.update(other.subdivisions)


def _clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def _interp(a: float, b: float, u: float) -> float:
    return a if a == b else a + (b - a) * u


def _stiffness(
    a: float, b: float, modulus_a: float, modulus_b: float, u: float, variation: str = "linear"
) -> float:
    """The property at ``u`` whose product with the modulus follows ``variation``.

    The product's root of the variation's order is linear from ``a`` to ``b``; the
    modulus itself is linear, so the product over it is the property.
    """
    if a == b and modulus_a == modulus_b:
        return a
    n = _VARIATION_ORDER[variation]
    if modulus_a == modulus_b:
        return float(_interp(a ** (1 / n), b ** (1 / n), u) ** n)
    product = _interp((modulus_a * a) ** (1 / n), (modulus_b * b) ** (1 / n), u) ** n
    return float(product / _interp(modulus_a, modulus_b, u))


def _interp_shape(start: Any, end: Any, u: float) -> Any:
    """Interpolate two shape hints of the same kind, for the extruded view only."""
    if start is None or end is None or start.kind != end.kind:
        return start if start is not None else end
    values: dict[str, float] = {}
    for name in type(start).model_fields:
        if name == "kind":
            continue
        a = getattr(start, name)
        b = getattr(end, name)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            values[name] = _interp(float(a), float(b), u)
    try:
        return type(start)(**values)
    except (TypeError, ValueError):
        return start


def _segment_at(
    project: Project, section: NonprismaticSection, t: float
) -> tuple[NonprismaticSegment, ElasticSection, ElasticSection, float]:
    """The segment at ``t``, its two end sections and the position ``u`` within it."""
    t = _clamp01(t)
    by_id = {s.id: s for s in project.sections}
    accumulator = 0.0
    last = len(section.segments) - 1
    for index, (segment, length) in enumerate(
        zip(section.segments, section.fractions(), strict=True)
    ):
        if t <= accumulator + length + _EPS or index == last:
            start = by_id.get(segment.start_section_id)
            end = by_id.get(segment.end_section_id)
            if not isinstance(start, ElasticSection) or not isinstance(end, ElasticSection):
                raise ValueError(
                    f"Nonprismatic section {section.id}: every segment must reference an "
                    "ElasticSection."
                )
            u = 0.0 if length <= 0.0 else _clamp01((t - accumulator) / length)
            return segment, start, end, u
        accumulator += length
    raise ValueError(f"Nonprismatic section {section.id} has no segments.")


def _shear_area(
    start: float | None, end: float | None, g_start: float, g_end: float, u: float
) -> float | None:
    """The shear area at ``u``; one that is zero at an end is zero along the segment."""
    if start is None and end is None:
        return None
    if not start or not end:
        return 0.0
    return _stiffness(start, end, g_start, g_end, u)


def section_at(
    project: Project, section: NonprismaticSection, t: float, weight_at: float | None = None
) -> ElasticSection:
    """The elastic section of ``section`` at relative position ``t`` (0 = end i).

    Along a segment the bending stiffness follows the segment's variation:
    ``EI`` itself (linear), its square root (parabolic) or its cube root (cubic)
    is linear between the two ends, about each axis with its own variation. The
    axial, shear and torsional stiffness and the weight per length are always
    linear, and a shear area that is zero at one end is zero along the segment.
    With one material that is a linear area and torsion constant; two materials
    interpolate the products, and ``E`` and ``G`` are linear.

    A shape hint is interpolated when both ends use the same shape kind, so a
    subdivided member still draws as a taper; no property is taken from it.
    ``weight_at`` reads the weight per length at another position than ``t``
    (see :func:`_weight_positions`).
    """
    segment, start, end, u = _segment_at(project, section, t)
    e = _interp(start.E, end.E, u)
    g_start, g_end = start.G or end.G or 1.0, end.G or start.G or 1.0
    g = _interp(g_start, g_end, u)
    area = _stiffness(start.A, end.A, start.E, end.E, u)
    iy = start.Iy if end.Iy is None else end.Iy
    if start.Iy is not None and end.Iy is not None:
        iy = _stiffness(start.Iy, end.Iy, start.E, end.E, u, segment.variation)
    variation_iz = segment.variation_iz or segment.variation
    j = start.J if end.J is None else end.J
    if start.J is not None and end.J is not None:
        j = _stiffness(start.J, end.J, g_start, g_end, u)
    unit_weight = start.unit_weight
    if weight_at is not None or start.unit_weight != end.unit_weight or start.E != end.E:
        weights = {s.id: s.unit_weight * s.A for s in (start, end)}
        weight = _linear_at(project, section, t if weight_at is None else weight_at, weights)
        if weights[start.id] != weights[end.id] or start.A != end.A:
            unit_weight = weight / area
    return ElasticSection(
        id=1,
        name=f"{section.name or 'Nonprismatic'} @ {t:g}",
        E=e,
        G=None if start.G is None and end.G is None else g,
        A=area,
        Iz=_stiffness(start.Iz, end.Iz, start.E, end.E, u, variation_iz),
        Iy=iy,
        J=j,
        As2=_shear_area(start.As2, end.As2, g_start, g_end, u),
        As3=_shear_area(start.As3, end.As3, g_start, g_end, u),
        unit_weight=unit_weight,
        shape=_interp_shape(start.shape, end.shape, u),
    )


def _linear_at(
    project: Project, section: NonprismaticSection, t: float, values: dict[int, float] | None
) -> float:
    """What each section has per unit length (its area without ``values``), linear at ``t``."""
    _, start, end, u = _segment_at(project, section, t)
    if values is None:
        return _interp(start.A, end.A, u)
    return _interp(values.get(start.id, 0.0), values.get(end.id, 0.0), u)


def member_stations(section: NonprismaticSection, count: int) -> list[float]:
    """The ends of the pieces a member is split into, 0 to 1, over its clear length.

    A segment boundary is always the end of a piece, so a step between two
    segments and the kink of a taper fall between pieces. The ``count`` pieces
    are shared among the segments by length, at least one each.
    """
    fractions = section.fractions()
    count = max(count, len(fractions))
    pieces = [max(1, int(f * count + 1e-9)) for f in fractions]
    while sum(pieces) < count:
        k = max(range(len(pieces)), key=lambda i: fractions[i] / pieces[i])
        pieces[k] += 1
    while sum(pieces) > count:
        k = min((i for i, n in enumerate(pieces) if n > 1), key=lambda i: fractions[i] / pieces[i])
        pieces[k] -= 1
    stations = [0.0]
    start = 0.0
    for fraction, n in zip(fractions, pieces, strict=True):
        stations.extend(start + fraction * k / n for k in range(1, n + 1))
        start += fraction
    stations[-1] = 1.0
    return stations


def _weight_positions(section: NonprismaticSection, middles: list[float]) -> list[float]:
    """Where each piece reads its weight and mass per length.

    A piece carries its weight uniformly, so ``n`` equal pieces with the values
    at their middles have the weight of a linear variation but only ``1 - 1/n^2``
    of the moment its slope makes about the segment's centre. Reading them at
    ``n^2 / (n^2 - 1)`` times the distance to that centre makes both exact.
    """
    bounds, start = [], 0.0
    for fraction in section.fractions():
        bounds.append((start, fraction))
        start += fraction
    owner = [
        next((i for i, (s, f) in enumerate(bounds) if t <= s + f + _EPS), len(bounds) - 1)
        for t in middles
    ]
    positions = []
    for t, index in zip(middles, owner, strict=True):
        n = owner.count(index)
        centre = bounds[index][0] + bounds[index][1] / 2
        positions.append(t if n == 1 else centre + (t - centre) * n * n / (n * n - 1))
    return positions


def _clear_span(length: float, offset_i: float, offset_j: float) -> tuple[float, float]:
    """Where the clear length starts and how long it is, as fractions of the member.

    The properties vary along the clear length only; the first and last pieces
    also hold the end offsets.
    """
    if length <= 0.0 or offset_i + offset_j >= length:
        return 0.0, 1.0
    return offset_i / length, 1.0 - (offset_i + offset_j) / length


def _section_key(section: ElasticSection) -> tuple[Any, ...]:
    """Two sections with this in common are one: every property to 12 digits, and the shape."""
    names = ("E", "A", "Iz", "Iy", "G", "J", "As2", "As3", "unit_weight")
    values = [getattr(section, name) for name in names]
    return (
        *(None if value is None else f"{value:.12g}" for value in values),
        None if section.shape is None else section.shape.model_dump_json(),
    )


def _load_zones(
    pattern: PlainLoadPattern, element_id: int, stations: list[float], sub_ids: list[int]
) -> None:
    """Split the element loads of one frame across its pieces, which end at ``stations``."""
    if not any(
        load.element_id == element_id
        for load in (
            pattern.element_loads
            + pattern.point_loads
            + pattern.distributed_loads
            + pattern.temperature_loads
        )
    ):
        return

    def local_at(x: float, k: int) -> float:
        return _clamp01((x - stations[k]) / (stations[k + 1] - stations[k]))

    def piece_at(x: float) -> int:
        return min(max(bisect_right(stations, x + _EPS) - 1, 0), len(sub_ids) - 1)

    # Full-length uniform loads: the intensity is per unit length, so every
    # piece gets the same value.
    uniform: list[UniformElementLoad] = []
    for uniform_load in pattern.element_loads:
        if uniform_load.element_id == element_id:
            uniform.extend(
                UniformElementLoad(
                    element_id=sub_id,
                    wx=uniform_load.wx,
                    wy=uniform_load.wy,
                    wz=uniform_load.wz,
                )
                for sub_id in sub_ids
            )
        else:
            uniform.append(uniform_load)
    pattern.element_loads = uniform

    # Point loads: find the piece that contains x and keep its relative offset
    # inside that piece.
    points: list[PointElementLoad] = []
    for point_load in pattern.point_loads:
        if point_load.element_id != element_id:
            points.append(point_load)
            continue
        k = piece_at(point_load.x)
        points.append(
            PointElementLoad(
                element_id=sub_ids[k],
                px=point_load.px,
                py=point_load.py,
                pz=point_load.pz,
                x=local_at(point_load.x, k),
            )
        )
    pattern.point_loads = points

    # Trapezoidal loads: intersect the loaded interval with every piece and
    # interpolate the intensity at the overlap ends.
    distributed: list[TrapezoidalElementLoad] = []
    for distributed_load in pattern.distributed_loads:
        if distributed_load.element_id != element_id:
            distributed.append(distributed_load)
            continue
        x0, x1 = distributed_load.x_start, distributed_load.x_end
        wy0, wy1 = distributed_load.wy_start, distributed_load.wy_end
        wz0, wz1 = distributed_load.wz_start, distributed_load.wz_end
        wx0, wx1 = distributed_load.wx_start, distributed_load.wx_end
        if x1 < x0:
            x0, x1 = x1, x0
            wy0, wy1 = wy1, wy0
            wz0, wz1 = wz1, wz0
            wx0, wx1 = wx1, wx0
        span = x1 - x0
        if span <= _EPS:
            k = piece_at(x0)
            local = local_at(x0, k)
            distributed.append(
                TrapezoidalElementLoad(
                    element_id=sub_ids[k],
                    x_start=local,
                    x_end=local,
                    wy_start=wy0,
                    wy_end=wy1,
                    wz_start=wz0,
                    wz_end=wz1,
                    wx_start=wx0,
                    wx_end=wx1,
                )
            )
            continue

        def value(start: float, end: float, x: float, x0: float = x0, span: float = span) -> float:
            return start + (end - start) * ((x - x0) / span)

        for k, sub_id in enumerate(sub_ids):
            a = max(x0, stations[k])
            b = min(x1, stations[k + 1])
            if b - a <= _EPS:
                continue
            distributed.append(
                TrapezoidalElementLoad(
                    element_id=sub_id,
                    x_start=local_at(a, k),
                    x_end=local_at(b, k),
                    wy_start=value(wy0, wy1, a),
                    wy_end=value(wy0, wy1, b),
                    wz_start=value(wz0, wz1, a),
                    wz_end=value(wz0, wz1, b),
                    wx_start=value(wx0, wx1, a),
                    wx_end=value(wx0, wx1, b),
                )
            )
    pattern.distributed_loads = distributed

    # A temperature change applies to the whole member; every piece sees the
    # same uniform change and gradient.
    temperatures: list[TemperatureLoad] = []
    for temperature_load in pattern.temperature_loads:
        if temperature_load.element_id != element_id:
            temperatures.append(temperature_load)
            continue
        temperatures.extend(
            TemperatureLoad(
                element_id=sub_id,
                alpha=temperature_load.alpha,
                uniform=temperature_load.uniform,
                gradient_y=temperature_load.gradient_y,
                gradient_z=temperature_load.gradient_z,
            )
            for sub_id in sub_ids
        )
    pattern.temperature_loads = temperatures


def _replace_groups(project: Project, element_id: int, sub_ids: list[int]) -> None:
    for group in project.groups:
        if element_id not in group.element_ids:
            continue
        index = group.element_ids.index(element_id)
        group.element_ids[index : index + 1] = sub_ids


def materialize_nonprismatic(
    project: Project,
    *,
    element_ids: set[int] | None = None,
    subdivisions: int | None = None,
    masses: dict[int, float] | None = None,
) -> MaterializationReport:
    """Split every elastic frame that uses a nonprismatic section.

    ``element_ids`` limits the work to a selection (the GUI uses it);
    ``subdivisions`` overrides the template value for this call.  The original
    element id is kept for the first piece, so an existing single-element
    reference stays meaningful; the remaining pieces get new ids.

    Each piece is a prismatic beam with the properties of :func:`section_at` at
    its middle. The weight and mass of a segment and their centroid are exactly
    those of a linear variation (:func:`_weight_positions`); the stiffness
    converges with the square of the piece's length.

    ``masses`` is the mass per length of each prismatic section, when the source
    gives one (the SAP2000 import): the member's mass is then linear between
    those, and what the member has beyond its start section's (an added mass)
    stays uniform. Without it the member's ``rho`` belongs to its start section
    and follows the area.

    Raises:
        ValueError: if a target is not an ``ElasticBeamColumn`` or a template
            refers to a section that is not an ``ElasticSection``.
    """
    templates = {s.id: s for s in project.sections if isinstance(s, NonprismaticSection)}
    if not templates:
        return MaterializationReport()

    bad = [
        el.id
        for el in project.elements
        if getattr(el, "section_id", None) in templates
        and not isinstance(el, ElasticBeamColumn)
        and (element_ids is None or el.id in element_ids)
    ]
    if bad:
        raise ValueError(
            "A nonprismatic section can only be assigned to ElasticBeamColumn elements; "
            f"element(s) {', '.join(map(str, bad))} are a different frame type."
        )

    targets = [
        el
        for el in project.elements
        if isinstance(el, ElasticBeamColumn)
        and el.section_id in templates
        and (element_ids is None or el.id in element_ids)
    ]
    if not targets:
        return MaterializationReport()

    report = MaterializationReport()
    node_by_id = {n.id: n for n in project.nodes}
    next_node = max((n.id for n in project.nodes), default=0) + 1
    next_element = max((el.id for el in project.elements), default=0) + 1
    next_section = max((s.id for s in project.sections), default=0) + 1
    section_by_key: dict[tuple[Any, ...], ElasticSection] = {}
    for section in project.sections:
        if isinstance(section, ElasticSection):
            section_by_key.setdefault(_section_key(section), section)

    # Work on a copy of the list so the original order is preserved when the
    # first piece replaces the frame.
    elements = list(project.elements)
    for target in targets:
        template = templates[target.section_id]
        count = subdivisions if subdivisions is not None else template.subdivisions
        count = max(12, min(200, int(count)))
        node_i = node_by_id.get(target.nodes[0])
        node_j = node_by_id.get(target.nodes[1])
        if node_i is None or node_j is None:
            raise ValueError(f"Element {target.id} refers to a missing node.")
        p_i = node_i.coords
        p_j = node_j.coords

        clear_start, clear_length = _clear_span(
            math.dist(p_i, p_j), target.end_offsets.length_i, target.end_offsets.length_j
        )
        clear = member_stations(template, count)
        count = len(clear) - 1
        stations = [clear_start + clear_length * t for t in clear]
        stations[0], stations[-1] = 0.0, 1.0
        mass_start = _linear_at(project, template, 0.0, masses)

        middles = [round((a + b) / 2, _POSITION_DIGITS) for a, b in pairwise(clear)]
        pieces = []
        for k, (t, weight_at) in enumerate(
            zip(middles, _weight_positions(template, middles), strict=True)
        ):
            section = section_at(project, template, t, weight_at)
            mass = _linear_at(project, template, weight_at, masses)
            if masses is not None:
                rho = target.rho - mass_start + mass
            else:
                rho = target.rho if mass == mass_start else target.rho * (mass / mass_start)
            key = _section_key(section)
            existing = section_by_key.get(key)
            if existing is None:
                sid = next_section
                next_section += 1
                existing = section.model_copy(
                    update={
                        "id": sid,
                        "name": f"{template.name or 'Nonprismatic'} [{k + 1}/{count}]",
                    }
                )
                project.sections.append(existing)
                section_by_key[key] = existing
                report.sections += 1
            pieces.append((k, existing, rho))

        # Interior joints.
        interior: list[int] = [target.nodes[0]]
        for k in range(1, count):
            fraction = stations[k]
            coords = tuple(
                float(a) + (float(b) - float(a)) * fraction for a, b in zip(p_i, p_j, strict=True)
            )
            node = Node(id=next_node, coords=coords)  # type: ignore[arg-type]
            next_node += 1
            project.nodes.append(node)
            interior.append(node.id)
            report.nodes += 1
        interior.append(target.nodes[1])

        new_elements: list[ElasticBeamColumn] = []
        for k, section, rho in pieces:
            eid = target.id if k == 0 else next_element
            if k > 0:
                next_element += 1
            if k == 0 and count > 1:
                # The j end of the first piece is an interior joint: only the
                # true member end keeps the assignment.
                releases = target.releases.model_copy(update={"j": EndRelease()})
            elif k == count - 1:
                releases = target.releases.model_copy(update={"i": EndRelease()})
            else:
                releases = FrameReleases()
            offsets = target.end_offsets
            if k not in (0, count - 1):
                offsets = FrameEndOffsets()
            elif k == 0:
                offsets = offsets.model_copy(update={"length_j": 0.0})
            elif k == count - 1:
                offsets = offsets.model_copy(update={"length_i": 0.0})
            new_elements.append(
                target.model_copy(
                    update={
                        "id": eid,
                        "nodes": (interior[k], interior[k + 1]),
                        "section_id": section.id,
                        "rho": max(0.0, rho),
                        "releases": releases,
                        "end_offsets": offsets,
                    }
                )
            )

        index = next(i for i, el in enumerate(elements) if el.id == target.id)
        elements[index : index + 1] = new_elements
        sub_ids = [el.id for el in new_elements]
        for pattern in project.load_patterns:
            if isinstance(pattern, PlainLoadPattern):
                _load_zones(pattern, target.id, stations, sub_ids)
        _replace_groups(project, target.id, sub_ids)
        group_name = _taper_group_name(template.id, target.id)
        group = next((g for g in project.groups if g.name == group_name), None)
        if group is None:
            group = Group(
                id=project.next_group_id(),
                name=group_name,
                element_ids=sub_ids,
                colour="#e6194b",
            )
            project.groups.append(group)
        else:
            group.element_ids = sorted(set(group.element_ids) | set(sub_ids))

        report.members += 1
        report.elements += count
        report.subdivisions[template.id] = count

    project.elements[:] = elements
    return report


def _group_member_ids(project: Project, template_id: int) -> list[list[int]]:
    prefix = f"{NONPRISMATIC_GROUP_PREFIX} {template_id} member "
    return [
        list(group.element_ids)
        for group in project.groups
        if group.name.startswith(prefix) and group.element_ids
    ]


def _piece_middles(project: Project, pieces: list[Any]) -> list[float]:
    """Where the middle of each piece of a member is along its clear length, 0 to 1."""
    coords = {n.id: n.coords for n in project.nodes}
    lengths = [math.dist(coords[e.nodes[0]], coords[e.nodes[1]]) for e in pieces]
    offset_i = offset_j = 0.0
    if isinstance(pieces[0], ElasticBeamColumn):
        offset_i = pieces[0].end_offsets.length_i
    if isinstance(pieces[-1], ElasticBeamColumn):
        offset_j = pieces[-1].end_offsets.length_j
    if offset_i < lengths[0] and offset_j < lengths[-1]:
        lengths[0] -= offset_i
        lengths[-1] -= offset_j
    total = sum(lengths)
    middles, position = [], 0.0
    for length in lengths:
        middle = (position + length / 2) / total if total > 0.0 else 0.0
        middles.append(round(middle, _POSITION_DIGITS))
        position += length
    return middles


@dataclass
class RefreshReport:
    """What :func:`refresh_nonprismatic` changed."""

    members: int = 0
    elements: int = 0
    stale_counts: int = 0
    """Members whose piece count differs from the template's ``subdivisions``."""


def refresh_nonprismatic(project: Project, section: NonprismaticSection) -> RefreshReport:
    """Re-interpolate the pieces of members already built from ``section``.

    The Section Library calls this after a nonprismatic template is edited.
    The topology (number of pieces and the loads split across them) is kept;
    only the section properties (and the mass per length that follows them)
    are refreshed.  If the template's subdivision count changed, the existing
    members keep their old piece count and are counted in
    ``RefreshReport.stale_counts`` so the caller can ask the user to reassign
    the section.
    """
    report = RefreshReport()
    section_by_key: dict[tuple[Any, ...], ElasticSection] = {}
    sections_by_id = {s.id: s for s in project.sections}
    for existing_section in project.sections:
        if isinstance(existing_section, ElasticSection):
            section_by_key.setdefault(_section_key(existing_section), existing_section)
    elements = list(project.elements)
    elements_by_id = {el.id: i for i, el in enumerate(elements)}
    next_section = max((s.id for s in project.sections), default=0) + 1
    for member_ids in _group_member_ids(project, section.id):
        ids = [eid for eid in member_ids if eid in elements_by_id]
        if not ids:
            continue
        count = len(ids)
        if count != max(section.subdivisions, len(section.segments)):
            report.stale_counts += 1
        middles = _piece_middles(project, [elements[elements_by_id[eid]] for eid in ids])
        weights = _weight_positions(section, middles)
        for k, element_id in enumerate(ids):
            index = elements_by_id[element_id]
            element = elements[index]
            if not isinstance(element, ElasticBeamColumn):
                continue
            new_section = section_at(project, section, middles[k], weights[k])
            key = _section_key(new_section)
            existing = section_by_key.get(key)
            if existing is None:
                existing = new_section.model_copy(
                    update={
                        "id": next_section,
                        "name": f"{section.name or 'Nonprismatic'} [{k + 1}/{count}]",
                    }
                )
                next_section += 1
                project.sections.append(existing)
                sections_by_id[existing.id] = existing
                section_by_key[key] = existing
            old_section = sections_by_id.get(element.section_id)
            rho = element.rho
            if isinstance(old_section, ElasticSection) and old_section.A > 0.0:
                rho = element.rho * (existing.A / old_section.A)
            elements[index] = element.model_copy(
                update={"section_id": existing.id, "rho": max(0.0, rho)}
            )
            report.elements += 1
        report.members += 1
    project.elements[:] = elements
    return report


def nonprismatic_template_ids(project: Project) -> set[int]:
    """The ids of every :class:`NonprismaticSection` in ``project``."""
    return {s.id for s in project.sections if isinstance(s, NonprismaticSection)}


__all__ = [
    "NONPRISMATIC_GROUP_PREFIX",
    "MaterializationReport",
    "RefreshReport",
    "materialize_nonprismatic",
    "member_stations",
    "nonprismatic_template_ids",
    "refresh_nonprismatic",
    "section_at",
]
