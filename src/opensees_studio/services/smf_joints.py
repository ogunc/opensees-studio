"""SMF joints and RBS connections of the steel frame check (AISC 341-22 E3, AISC 358-22 5).

Split out of :mod:`services.steel_design`, which imports every name back: the
column-beam moment ratio (E3.4a), the panel zone (E3.6e) and the continuity
plates (E3.6f) of each beam-to-column joint of a special moment frame (in 3D,
once per frame plane through the joint), and
the geometry, probable moment and checks of each reduced beam section. The
shear and face moment at the plastic hinges are :mod:`services.smf_hinges`.
No Qt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.design.aisc341 import (
    JointBeam,
    JointColumn,
    continuity_plate_thickness,
    continuity_tlim,
    joint_scwb,
    mpr,
    panel_zone_demand,
    panel_zone_strength,
)
from opensees_studio.core.design.aisc360 import IShape, Steel
from opensees_studio.core.design.calc import LimitStateCheck
from opensees_studio.core.design.connections import (
    rbs_flexure_ratio,
    rbs_geometry,
    rbs_mpe,
    rbs_mpr,
    rbs_protected_zone,
)
from opensees_studio.core.design.rbs_web import web_connection_checks
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.units import length_scale, stress_scale
from opensees_studio.services.smf_hinges import (
    column_depth_at,
    gravity_alternative,
    gravity_shear_at_hinge,
    hinge_shear,
    mechanism_column_shear,
)
from opensees_studio.services.steel_demands import STATIONS, Alternative, Field


@dataclass
class JointResult:
    """The E3.4a outcome of one beam-to-column joint."""

    node_id: int
    direction: str = ""
    """Plan direction of the frame plane in 3D (``X``, ``Y`` or an angle); empty in 2D."""
    ratio: float = 0.0
    """``sum M*pc / sum M*be``; E3-1 requires more than 1.0."""
    load_set: str = ""
    status: str = "not checked"
    columns: int = 0
    beams: int = 0
    panel_ratio: float = 0.0
    """Panel-zone demand over available strength, J10.6; must be at most 1.0."""
    panel_status: str = ""
    panel_demand: float = 0.0
    panel_capacity: float = 0.0
    continuity_required: bool = False
    continuity_status: str = ""
    continuity_tcf: float = 0.0
    continuity_tlim: float = 0.0
    continuity_plate_t: float = 0.0


@dataclass
class ConnectionResult:
    """One AISC 358 RBS connection, its geometry and probable moment."""

    connection_id: int
    beam_element_id: int
    column_element_id: int
    shape: str = ""
    a: float = 0.0
    b: float = 0.0
    c: float = 0.0
    sh: float = 0.0
    z_rbs: float = 0.0
    mpr: float = 0.0
    protected_from: float = 0.0
    protected_to: float = 0.0
    joint_node: int = 0
    zone_clear: bool = True
    vh: float = 0.0
    mf: float = 0.0
    mpe: float = 0.0
    flexure_ratio: float = 0.0
    flexure_status: str = ""
    span_ratio: float = 0.0
    span_limit: float = 0.0
    span_status: str = ""
    shear_demand: float = 0.0
    shear_capacity: float = 0.0
    shear_ratio: float = 0.0
    shear_status: str = ""
    web_ratio: float = 0.0
    web_status: str = ""
    web_checks: list[LimitStateCheck] = field(default_factory=list)
    status: str = "not checked"
    notes: list[str] = field(default_factory=list)


def joint_station(element: Any, node_id: int) -> int:
    """The station of ``element`` at ``node_id``: 0 at its first node, else the end."""
    return 0 if element.nodes[0] == node_id else STATIONS - 1


def ishape_members(
    project: Any, settings: DesignSettings, units: Any
) -> dict[int, tuple[IShape, str, float, float]]:
    """Element id -> (I-shape, role, length, depth) for the E3.4a joints."""
    from opensees_studio.services.steel_design import _member_role, shape_in_units

    sections = {s.id: s for s in project.sections}
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    out: dict[int, tuple[IShape, str, float, float]] = {}
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        overrides = settings.member(element.id)
        section = sections.get(getattr(element, "section_id", -1))
        name = overrides.shape or (getattr(section, "name", "") or "")
        try:
            shape = shape_in_units(
                name, units, settings.built_up_by_name(), settings.double_angles_by_name()
            )
        except (KeyError, ValueError):
            continue
        if not isinstance(shape, IShape):
            continue
        length = float(np.linalg.norm(coords[element.nodes[1]] - coords[element.nodes[0]]))
        out[element.id] = (shape, _member_role(project, element, settings), length, shape.d)
    return out


@dataclass(frozen=True)
class _Hinge:
    """One beam end at a joint: its probable moment and the shears at the hinge."""

    zb: float
    length: float
    mpr: float
    sh: float
    vpr: float
    gravity: float
    side: float
    vh: float


@dataclass
class _Plane:
    """The beams of one vertical frame plane through a joint, and its columns in that plane.

    ``columns`` holds ``(element, Z, depth, strong)``: the plastic modulus and the
    depth of the column for bending in the plane, and whether that is its strong
    axis (the beams frame into its flanges, so the panel zone and the continuity
    plates apply). In 2D there is one plane and every column bends about its
    strong axis.
    """

    direction: str
    axis: np.ndarray
    beams: list[Any]
    shears: dict[int, str]
    """Beam id -> its strong-axis shear component (``V2`` or ``V3``)."""
    columns: list[tuple[Any, float, float, bool]]


#: A column bends about its strong axis in a plane when its depth is within 45° of it.
_STRONG_COS = math.sqrt(0.5)
#: Two beams lie in one plane when their plan directions are within about 8°.
_SAME_PLANE_COS = 0.99


def _direction_label(axis: np.ndarray) -> str:
    for label, unit in (("X", (1.0, 0.0)), ("Y", (0.0, 1.0))):
        if abs(float(axis[0] * unit[0] + axis[1] * unit[1])) > 0.9999:
            return label
    angle = math.degrees(math.atan2(float(axis[1]), float(axis[0]))) % 180.0
    return f"{angle:.0f}°"


class _JointFrame:
    """Axes, strong-axis components and end releases of the members of the joints."""

    def __init__(
        self,
        project: Any,
        settings: DesignSettings,
        members: dict[int, tuple[IShape, str, float, float]],
    ) -> None:
        from opensees_studio.services.steel_design import _axes

        self.project = project
        self.members = members
        self.coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        sections = {s.id: s for s in project.sections}
        self.major: dict[int, tuple[str, str]] = {}
        self.depth_axis: dict[int, np.ndarray] = {}
        for element in project.elements:
            if element.id not in members:
                continue
            shape = members[element.id][0]
            m_major, v_major, _m, _v, about_major = _axes(
                project, sections.get(getattr(element, "section_id", -1)), shape
            )
            self.major[element.id] = (m_major or "M3", v_major or "V2") if about_major else ("", "")
            if project.ndm == 3:
                axes = frame_local_axes(
                    3,
                    self.coords[element.nodes[0]].tolist(),
                    self.coords[element.nodes[1]].tolist(),
                    float(getattr(element, "local_axis_angle", 0.0) or 0.0),
                )
                if axes is not None:
                    self.depth_axis[element.id] = axes[2] if m_major == "M2" else axes[1]

    def moment_beam(self, element: Any, node_id: int) -> bool:
        """A beam that carries its strong-axis moment into the joint."""
        moment = self.major.get(element.id, ("", ""))[0]
        if not moment:
            return False
        releases = getattr(element, "releases", None)
        end = None
        if releases is not None:
            end = releases.i if element.nodes[0] == node_id else releases.j
        return end is None or moment not in end.released

    def plan(self, element: Any) -> np.ndarray:
        a, b = (self.coords[int(n)] for n in element.nodes)
        v = (b - a)[:2]
        return v / float(np.linalg.norm(v))

    def planes(self, beams: list[Any], columns: list[Any]) -> list[_Plane]:
        if self.project.ndm != 3:
            cols = [(c, self.members[c.id][0].Zx, self.members[c.id][3], True) for c in columns]
            shears = {b.id: "V2" for b in beams}
            return [_Plane("", np.array([1.0, 0.0]), beams, shears, cols)]
        groups: list[tuple[np.ndarray, list[Any]]] = []
        for beam in beams:
            u = self.plan(beam)
            for axis, items in groups:
                if abs(float(np.dot(axis, u))) > _SAME_PLANE_COS:
                    items.append(beam)
                    break
            else:
                groups.append(
                    (u if u[0] > 1e-9 or (abs(u[0]) <= 1e-9 and u[1] > 0) else -u, [beam])
                )
        out = []
        for axis, items in groups:
            cols = []
            for column in columns:
                shape = self.members[column.id][0]
                depth_axis = self.depth_axis.get(column.id)
                strong = depth_axis is None or abs(
                    float(np.dot(depth_axis[:2], axis))
                ) >= _STRONG_COS * float(np.linalg.norm(depth_axis[:2]) or 1.0)
                if strong:
                    cols.append((column, shape.Zx, shape.d, True))
                else:
                    cols.append((column, shape.Zy, shape.tw, False))
            shears = {b.id: self.major[b.id][1] for b in items}
            out.append(_Plane(_direction_label(axis), axis, items, shears, cols))
        return out


def joint_hinges(
    project: Any,
    fields: dict[int, Field],
    members: dict[int, tuple[IShape, str, float, float]],
    rbs: dict[int, tuple[float, float]],
    gravity: Alternative,
    node: Any,
    beams: list[Any],
    settings: DesignSettings,
    *,
    fy: float,
    fu: float,
    axis: np.ndarray | None = None,
    shears: dict[int, str] | None = None,
) -> list[_Hinge]:
    """AISC 358-22 2.4 at each beam of a joint: an RBS at its Sh, any other beam at the face.

    ``members`` carries each column's depth in the plane of the beams; ``axis``
    is the plan direction of that plane (global X by default) and ``shears``
    the strong-axis shear of each beam (``V2`` by default).
    """
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    plan = np.array([1.0, 0.0]) if axis is None else axis
    dc_near = column_depth_at(members, project, node.id)
    out: list[_Hinge] = []
    for element in beams:
        shape, _, length, _ = members[element.id]
        component = (shears or {}).get(element.id, "V2")
        if element.id in rbs:
            probable, sh = rbs[element.id]
        else:
            probable, sh = mpr(settings.ry, fy, shape.Zx, fu=fu or None), 0.0
        far = element.nodes[1] if element.nodes[0] == node.id else element.nodes[0]
        dc_far = column_depth_at(members, project, far)
        near = gravity_shear_at_hinge(
            fields,
            gravity,
            element,
            node.id,
            length=length,
            dc_near=dc_near,
            sh=sh,
            component=component,
        )
        away = gravity_shear_at_hinge(
            fields,
            gravity,
            element,
            far,
            length=length,
            dc_near=dc_far,
            sh=sh,
            component=component,
        )
        vh = hinge_shear(
            probable,
            length=length,
            dc_near=dc_near,
            dc_far=dc_far,
            sh=sh,
            gravity_near=near,
            gravity_far=away,
        )
        run = float(np.dot((coords[far] - coords[node.id])[:2], plan))
        out.append(
            _Hinge(
                zb=shape.Zx,
                length=length,
                mpr=probable,
                sh=sh,
                vpr=vh - max(near, away),
                gravity=near,
                side=1.0 if run >= 0.0 else -1.0,
                vh=vh,
            )
        )
    return out


def strong_column_weak_beam(
    project: Any,
    fields: dict[int, Field],
    alternatives: list[tuple[str, Alternative]],
    settings: DesignSettings,
    units: Any,
    *,
    fy: float,
    fu: float,
) -> list[JointResult]:
    """E3.4a, E3.6e and E3.6f at every joint, over the load sets with results.

    A 3D joint is checked once per vertical frame plane its moment-connected
    beams lie in: the columns bend about the axis that plane gives them (Zx and
    the depth along the strong axis, Zy and the web otherwise) and only a
    column whose flanges take the beams has a panel zone and continuity plates.
    A beam pinned for its strong-axis moment at the joint takes no part. The
    smallest E3-1 ratio over the load sets is reported. The E3.4a exception for
    light columns in one-story or top-story buildings is not applied: every
    joint is checked, which is conservative.
    """
    if settings.seismic_system != "SMF" or not alternatives:
        return []
    members = ishape_members(project, settings, units)
    gravity = gravity_alternative(project, fields)
    rbs: dict[int, tuple[float, float]] = {}
    for connection in project.connections:
        if connection.beam_element_id not in members:
            continue
        shape = members[connection.beam_element_id][0]
        try:
            geometry = rbs_geometry(connection, shape)
        except ValueError:
            continue
        rbs[connection.beam_element_id] = (
            rbs_mpr(geometry, ry=settings.ry, fy=fy, fu=fu or None),
            geometry.sh,
        )
    frame = _JointFrame(project, settings, members)
    out: list[JointResult] = []
    for node in project.nodes:
        incident = [
            element
            for element in project.elements
            if isinstance(element, FRAME_ELEMENT_CLASSES) and node.id in element.nodes
        ]
        columns = [
            element
            for element in incident
            if members.get(element.id, (None, "", 0, 0))[1] == "column"
        ]
        beams = [
            element
            for element in incident
            if members.get(element.id, (None, "", 0, 0))[1] == "beam"
            and frame.moment_beam(element, node.id)
        ]
        if not columns or not beams:
            continue
        for plane in frame.planes(beams, columns):
            result = _joint_plane(
                fields, alternatives, settings, frame, rbs, gravity, node, plane, fy=fy, fu=fu
            )
            if result is not None:
                out.append(result)
    return out


def _plane_members(
    members: dict[int, tuple[IShape, str, float, float]], frame: _JointFrame, plane: _Plane
) -> dict[int, tuple[IShape, str, float, float]]:
    """``members`` with every column's depth taken in the plane (its web for the weak axis)."""
    if frame.project.ndm != 3:
        return members
    out = dict(members)
    for eid, (shape, role, length, _depth) in members.items():
        if role != "column":
            continue
        axis = frame.depth_axis.get(eid)
        strong = axis is None or abs(float(np.dot(axis[:2], plane.axis))) >= _STRONG_COS * float(
            np.linalg.norm(axis[:2]) or 1.0
        )
        out[eid] = (shape, role, length, shape.d if strong else shape.tw)
    return out


def _joint_plane(
    fields: dict[int, Field],
    alternatives: list[tuple[str, Alternative]],
    settings: DesignSettings,
    frame: _JointFrame,
    rbs: dict[int, tuple[float, float]],
    gravity: Alternative,
    node: Any,
    plane: _Plane,
    *,
    fy: float,
    fu: float,
) -> JointResult | None:
    """E3.4a, the panel zone and the continuity plates of one joint in one frame plane."""
    project = frame.project
    members = _plane_members(frame.members, frame, plane)
    beams, columns = plane.beams, plane.columns
    result = JointResult(
        node_id=node.id, columns=len(columns), beams=len(beams), direction=plane.direction
    )
    beam_shapes = [members[element.id][0] for element in beams]
    strong = [(element, members[element.id][0]) for element, _z, _d, s in columns if s]
    if strong:
        result.continuity_tcf = min(shape.tf for _e, shape in strong)
        result.continuity_tlim = continuity_tlim(max(shape.bf for shape in beam_shapes))
        result.continuity_required = result.continuity_tcf < result.continuity_tlim
        result.continuity_plate_t = continuity_plate_thickness(
            [shape.tf for shape in beam_shapes], two_sided=len(beams) >= 2
        )
        result.continuity_status = "required" if result.continuity_required else "check E3.6f.1(a)"
    hinges = joint_hinges(
        project,
        fields,
        members,
        rbs,
        gravity,
        node,
        beams,
        settings,
        fy=fy,
        fu=fu,
        axis=plane.axis,
        shears=plane.shears,
    )
    dc = max(depth for _e, _z, depth, _s in columns)
    deepest = max(beams, key=lambda element: members[element.id][0].d)
    db = members[deepest.id][0].d
    tbf = members[deepest.id][0].tf
    # E3.6e.1: the face moments projected from Mpr, both ways of sway.
    sum_mf = max(
        sum(h.mpr + (h.vpr + sign * h.side * h.gravity) * h.sh for h in hinges)
        for sign in (1.0, -1.0)
    )
    column_lengths = [members[element.id][2] for element, _z, _d, _s in columns]
    demand = panel_zone_demand(sum_mf, db, tbf, mechanism_column_shear(sum_mf, column_lengths))
    for label, alt in alternatives:
        joint_columns = []
        for element, z, depth, _s in columns:
            shape = members[element.id][0]
            pr = 0.0
            for cid, factor in alt.items():
                values = fields.get(cid, {}).get("N", {}).get(element.id)
                if values is not None:
                    # The diagram is tension positive; Pr is the compression.
                    pr -= factor * float(values[joint_station(element, node.id)])
            joint_columns.append(JointColumn(z, fy, shape.A, max(0.0, pr), depth))
        # E3.4a: Mv is Vh over the distance from the hinge to the column centre line.
        joint_beams = [
            JointBeam(h.zb, fy, h.length, h.vh, h.mpr, h.vh * (h.sh + dc / 2.0)) for h in hinges
        ]
        pair = joint_scwb(
            joint_columns,
            joint_beams,
            ry=settings.ry,
            fu=fu,
            method=settings.method,
        )
        capacity = min(
            (
                panel_zone_strength(
                    fy,
                    shape.d,
                    shape.tw,
                    shape.bf,
                    shape.tf,
                    db,
                    column.pr,
                    fy * shape.A,
                    method=settings.method,
                    inelastic=True,
                    seismic=True,
                )
                for (element, _z, _d, s), column in zip(columns, joint_columns, strict=True)
                if s
                for shape in [members[element.id][0]]
            ),
            default=0.0,
        )
        if capacity > 0.0:
            panel_ratio = demand / capacity
            if panel_ratio > result.panel_ratio:
                result.panel_ratio = panel_ratio
                result.panel_demand = demand
                result.panel_capacity = capacity
        if pair is None:
            continue
        mpc, mbe = pair
        if mbe <= 0.0:
            continue
        ratio = mpc / mbe
        if result.ratio <= 0.0 or ratio < result.ratio:
            result.ratio = ratio
            result.load_set = label
    if result.ratio <= 0.0:
        return None
    result.status = "OK" if result.ratio > 1.0 else "NG"
    if strong:
        result.panel_status = "OK" if result.panel_ratio <= 1.0 else "NG"
    return result


def rbs_hinge_shear(
    project: Any,
    fields: dict[int, Field],
    members: dict[int, tuple[IShape, str, float, float]],
    gravity: Alternative,
    beam: Any,
    joint: int,
    length: float,
    result: ConnectionResult,
) -> float:
    """AISC 358-22 Eq. 2.4-3 at the RBS next to ``joint``: hinge to hinge, plus gravity."""
    far = beam.nodes[1] if beam.nodes[0] == joint else beam.nodes[0]
    dc_near = column_depth_at(members, project, joint)
    dc_far = column_depth_at(members, project, far)
    near = gravity_shear_at_hinge(
        fields, gravity, beam, joint, length=length, dc_near=dc_near, sh=result.sh
    )
    away = gravity_shear_at_hinge(
        fields, gravity, beam, far, length=length, dc_near=dc_far, sh=result.sh
    )
    if not gravity:
        result.notes.append("No DEAD, LIVE or SNOW case: Vh has no gravity shear.")
    return hinge_shear(
        result.mpr,
        length=length,
        dc_near=dc_near,
        dc_far=dc_far,
        sh=result.sh,
        gravity_near=near,
        gravity_far=away,
    )


def connection_results(
    project: Any,
    settings: DesignSettings,
    units: Any,
    *,
    fy: float,
    fu: float,
    fields: dict[int, Field],
    alternatives: list[tuple[str, Alternative]],
) -> list[ConnectionResult]:
    """The AISC 358 RBS connections with their checked geometry."""
    from opensees_studio.services.steel_design import shape_in_units

    sections = {s.id: s for s in project.sections}
    elements = {e.id: e for e in project.elements}
    members = ishape_members(project, settings, units)
    gravity = gravity_alternative(project, fields)
    out: list[ConnectionResult] = []
    for connection in project.connections:
        result = ConnectionResult(
            connection_id=connection.id,
            beam_element_id=connection.beam_element_id,
            column_element_id=connection.column_element_id,
        )
        beam = elements.get(connection.beam_element_id)
        if beam is None:
            result.status = "invalid"
            result.notes.append("The beam element does not exist.")
            out.append(result)
            continue
        section = sections.get(getattr(beam, "section_id", -1))
        name = getattr(section, "name", "") or ""
        try:
            shape = shape_in_units(
                name, units, settings.built_up_by_name(), settings.double_angles_by_name()
            )
        except (KeyError, ValueError) as exc:
            result.status = "invalid"
            result.notes.append(f"No AISC shape for the beam: {exc}")
            out.append(result)
            continue
        if not isinstance(shape, IShape):
            result.status = "invalid"
            result.notes.append("RBS connections require an I-shaped beam.")
            out.append(result)
            continue
        result.shape = shape.name
        result.a, result.b, result.c = connection.a, connection.b, connection.c
        try:
            geometry = rbs_geometry(connection, shape)
        except ValueError as exc:
            result.status = "invalid"
            result.notes.append(str(exc))
            out.append(result)
            continue
        result.sh = geometry.sh
        result.z_rbs = geometry.z_rbs
        result.mpr = rbs_mpr(geometry, ry=settings.ry, fy=fy, fu=fu or None)
        result.protected_from, result.protected_to = rbs_protected_zone(geometry)
        column = elements.get(connection.column_element_id)
        joint = 0
        beam_length = 0.0
        if column is not None:
            shared = set(beam.nodes) & set(column.nodes)
            if shared:
                joint = min(shared)
                result.joint_node = joint
                coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
                start = coords[joint]
                far = coords[beam.nodes[1] if beam.nodes[0] == joint else beam.nodes[0]]
                direction = far - start
                beam_length = float(np.linalg.norm(direction))
                if beam_length > 0.0:
                    direction = direction / beam_length
                    for node in project.nodes:
                        if node.id in beam.nodes:
                            continue
                        relative = coords[node.id] - start
                        along = float(np.dot(relative, direction))
                        perpendicular = float(np.linalg.norm(relative - along * direction))
                        if 0.0 < along <= result.protected_to and perpendicular <= 1e-6 * max(
                            1.0, beam_length
                        ):
                            result.zone_clear = False
                            support = " (restrained)" if any(node.restraint) else ""
                            result.notes.append(
                                f"Node {node.id} lies inside the protected zone{support}."
                            )
        result.mpe = rbs_mpe(settings.ry, fy, shape.Zx)
        e = float(getattr(section, "E", 0.0) or 0.0) or 29000.0 * stress_scale(SOURCE_UNITS, units)
        g = float(getattr(section, "G", 0.0) or 0.0) or e / 2.6
        steel = Steel(Fy=fy, E=e, G=g, Fu=fu or None)
        if joint and beam_length > 0.0:
            result.vh = rbs_hinge_shear(
                project, fields, members, gravity, beam, joint, beam_length, result
            )
            result.mf = result.mpr + result.vh * result.sh
            result.flexure_ratio = rbs_flexure_ratio(result.mf, result.mpe, method=settings.method)
            result.flexure_status = "OK" if result.flexure_ratio <= 1.0 else "NG"
            result.shear_demand = result.vh
            result.shear_capacity = shape.shear_major(
                steel, settings.method, length=beam_length
            ).available
            result.shear_ratio = (
                result.shear_demand / result.shear_capacity
                if result.shear_capacity > 0.0
                else math.inf
            )
            result.shear_status = "OK" if result.shear_ratio <= 1.0 else "NG"
            if settings.seismic_system in ("SMF", "IMF"):
                result.span_limit = 7.0 if settings.seismic_system == "SMF" else 5.0
                if column is not None:
                    column_section = sections.get(getattr(column, "section_id", -1))
                    column_name = getattr(column_section, "name", "") or ""
                    try:
                        column_shape = shape_in_units(
                            column_name,
                            units,
                            settings.built_up_by_name(),
                            settings.double_angles_by_name(),
                        )
                    except (KeyError, ValueError):
                        column_shape = None
                    column_depth = float(getattr(column_shape, "d", 0.0) or 0.0)
                    if column_depth > 0.0 and shape.d > 0.0:
                        clear_span = max(0.0, beam_length - column_depth)
                        result.span_ratio = clear_span / shape.d
                        result.span_status = (
                            "OK" if result.span_ratio >= result.span_limit else "NG"
                        )
            else:
                result.notes.append("AISC 358 RBS is prequalified for SMF and IMF systems only.")
            result.notes.append(
                "AISC 358 2.4.4 and 2.5: Vu is taken as Vh = 2 Mpr / Lh + Vgravity, "
                "Lh between the hinges (L less half of each column depth and 2 Sh), "
                "Vgravity of 1.2D + 0.5L + 0.2S at the hinge; the gravity load "
                "between the hinge and the face is left out."
            )
            if connection.web_plate_thickness is not None:
                plate_height = connection.web_plate_height
                bolted = connection.web_connection_type == "bolted"
                missing = bolted and (
                    plate_height is None
                    or connection.web_bolt_count is None
                    or connection.web_bolt_diameter is None
                )
                if missing:
                    result.notes.append(
                        "AISC 358 5.5: the web connection is not checked; complete "
                        "the plate height and the bolt data."
                    )
                else:
                    min_thickness = 0.375 * length_scale(SOURCE_UNITS, units)
                    hole_allowance = 0.0625 * length_scale(SOURCE_UNITS, units)
                    bolt_fnv = connection.web_bolt_fnv or 54.0 * stress_scale(SOURCE_UNITS, units)
                    weld_fexx = connection.web_weld_fexx or 70.0 * stress_scale(SOURCE_UNITS, units)
                    checks, web_notes = web_connection_checks(
                        vu=result.shear_demand,
                        plate_thickness=connection.web_plate_thickness,
                        plate_height=plate_height or 1.0,
                        bolt_count=connection.web_bolt_count or 1,
                        bolt_diameter=connection.web_bolt_diameter or 1.0,
                        bolt_fnv=bolt_fnv,
                        hole_allowance=hole_allowance,
                        weld_leg=connection.web_weld_leg,
                        weld_fexx=weld_fexx,
                        fy=fy,
                        fu=fu,
                        min_thickness=min_thickness,
                        method=settings.method,
                        connection_type=connection.web_connection_type,
                    )
                    result.web_checks = checks
                    result.web_ratio = max(check.ratio for check in checks)
                    result.web_status = "OK" if result.web_ratio <= 1.0 else "NG"
                    result.notes.extend(web_notes)
                    result.notes.append(
                        "AISC 358 5.5: the web connection is checked for the "
                        "provided plate, bolts and weld."
                    )
            else:
                result.notes.append(
                    "AISC 358 5.5: the web connection is not checked; set the "
                    "plate thickness/height and the bolt data."
                )
            result.notes.append(
                "AISC 358 5.3(7): supplemental lateral bracing near the RBS is "
                "required; the model does not check it."
            )
            depth_limit = 44.0 * length_scale(SOURCE_UNITS, units)
            if shape.d > depth_limit:
                result.notes.append(
                    f"AISC 358 5.3(2): the beam depth {shape.d:g} exceeds the W44 "
                    f"limit {depth_limit:g}."
                )
            result.notes.append(
                "AISC 358 5.3: the beam weight (408 lb/ft), flange thickness and "
                "built-up-member limits are not in the shape table."
            )
        result.status = "checked"
        out.append(result)
    return out
