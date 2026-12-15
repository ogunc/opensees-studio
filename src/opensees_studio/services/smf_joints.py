"""SMF joints and RBS connections of the steel frame check (AISC 341-22 E3, AISC 358-22 5).

Split out of :mod:`services.steel_design`, which imports every name back: the
column-beam moment ratio (E3.4a), the panel zone (E3.6e) and the continuity
plates (E3.6f) of each beam-to-column joint of a 2D special moment frame, and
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
) -> list[_Hinge]:
    """AISC 358-22 2.4 at each beam of a joint: an RBS at its Sh, any other beam at the face."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    dc_near = column_depth_at(members, project, node.id)
    out: list[_Hinge] = []
    for element in beams:
        shape, _, length, _ = members[element.id]
        if element.id in rbs:
            probable, sh = rbs[element.id]
        else:
            probable, sh = mpr(settings.ry, fy, shape.Zx, fu=fu or None), 0.0
        far = element.nodes[1] if element.nodes[0] == node.id else element.nodes[0]
        dc_far = column_depth_at(members, project, far)
        near = gravity_shear_at_hinge(
            fields, gravity, element, node.id, length=length, dc_near=dc_near, sh=sh
        )
        away = gravity_shear_at_hinge(
            fields, gravity, element, far, length=length, dc_near=dc_far, sh=sh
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
        out.append(
            _Hinge(
                zb=shape.Zx,
                length=length,
                mpr=probable,
                sh=sh,
                vpr=vh - max(near, away),
                gravity=near,
                side=1.0 if float(coords[far][0] - coords[node.id][0]) >= 0.0 else -1.0,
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
    """E3.4a at every joint of a 2D frame, over the load sets with results.

    The smallest E3-1 ratio over the load sets is reported. The E3.4a
    exception for light columns in one-story or top-story buildings is not
    applied: every joint is checked, which is conservative.
    """
    if project.ndm != 2 or settings.seismic_system != "SMF" or not alternatives:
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
        ]
        if not columns or not beams:
            continue
        result = JointResult(node_id=node.id, columns=len(columns), beams=len(beams))
        beam_shapes = [members[element.id][0] for element in beams]
        column_shapes = [members[element.id][0] for element in columns]
        result.continuity_tcf = min(shape.tf for shape in column_shapes)
        result.continuity_tlim = continuity_tlim(max(shape.bf for shape in beam_shapes))
        result.continuity_required = result.continuity_tcf < result.continuity_tlim
        result.continuity_plate_t = continuity_plate_thickness(
            [shape.tf for shape in beam_shapes], two_sided=len(beams) >= 2
        )
        result.continuity_status = "required" if result.continuity_required else "check E3.6f.1(a)"
        hinges = joint_hinges(
            project, fields, members, rbs, gravity, node, beams, settings, fy=fy, fu=fu
        )
        dc = max(members[element.id][3] for element in columns)
        deepest = max(beams, key=lambda element: members[element.id][0].d)
        db = members[deepest.id][0].d
        tbf = members[deepest.id][0].tf
        # E3.6e.1: the face moments projected from Mpr, both ways of sway.
        sum_mf = max(
            sum(h.mpr + (h.vpr + sign * h.side * h.gravity) * h.sh for h in hinges)
            for sign in (1.0, -1.0)
        )
        column_lengths = [members[element.id][2] for element in columns]
        demand = panel_zone_demand(sum_mf, db, tbf, mechanism_column_shear(sum_mf, column_lengths))
        for label, alt in alternatives:
            joint_columns = []
            for element in columns:
                shape, _, _, depth = members[element.id]
                pr = 0.0
                for cid, factor in alt.items():
                    values = fields.get(cid, {}).get("N", {}).get(element.id)
                    if values is not None:
                        pr += factor * float(values[joint_station(element, node.id)])
                joint_columns.append(JointColumn(shape.Zx, fy, shape.A, max(0.0, pr), depth))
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
                panel_zone_strength(
                    fy,
                    members[element.id][0].d,
                    members[element.id][0].tw,
                    members[element.id][0].bf,
                    members[element.id][0].tf,
                    db,
                    column.pr,
                    fy * members[element.id][0].A,
                    method=settings.method,
                    inelastic=True,
                    seismic=True,
                )
                for element, column in zip(columns, joint_columns, strict=True)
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
            continue
        result.status = "OK" if result.ratio > 1.0 else "NG"
        result.panel_status = "OK" if result.panel_ratio <= 1.0 else "NG"
        out.append(result)
    return out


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
