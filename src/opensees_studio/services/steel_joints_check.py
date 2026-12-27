"""Design → Flange Plates, Gussets and HSS Joints: the saved joints over the design load sets.

For every joint of ``DesignSettings.steel_joints`` this module finds the members, their
shapes, steels and geometry in the model, reads their end forces for each alternative of the
design load sets (acting together, with their signs) and runs :mod:`core.design.flange_plates`,
:mod:`core.design.gusset_plate` or :mod:`core.design.hss_joints`. Of each limit state it keeps
the load set with the largest ratio.

End forces are taken at the joint (the member's end in the analysis), not at the face of the
support, which is on the safe side for moments. No Qt; OpenSees is not needed.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.design import flange_plates as fp
from opensees_studio.core.design import gusset_plate as gp
from opensees_studio.core.design import hss_joints as hj
from opensees_studio.core.design.aisc360 import IShape
from opensees_studio.core.design.aisc360_shapes import RectHSS, RoundHSS
from opensees_studio.core.design.joint_parts import Check, Limit
from opensees_studio.core.design.joints import end_released, major_moment, web_direction
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.shear_tab_model import BOLT_GRADES
from opensees_studio.core.design.steel_grades import grade_stresses
from opensees_studio.core.design.steel_joint_model import (
    FlangePlateJoint,
    GussetJoint,
    HssJoint,
    joint_label,
)
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.labels import element_label, node_label
from opensees_studio.core.units import length_scale, stress_scale
from opensees_studio.services.joint_connections import design_alternatives
from opensees_studio.services.member_steel import member_steel
from opensees_studio.services.steel_design import shape_family, shape_in_units, static_field

Joint = FlangePlateJoint | GussetJoint | HssJoint
Alternative = Mapping[int, float]

KINDS = {
    "flange_plate": "Flange plates",
    "gusset": "Gusset plate",
    "hss": "HSS joint",
}
#: cos of the angle under which two members are taken as one line, or a plane as parallel.
_ALIGNED = 0.996


@dataclass
class JointCheck:
    """One limit state under the load set that governs it."""

    check: Check
    load_set: str


@dataclass
class SteelJointResult:
    """One joint: its members, every limit state and the governing one."""

    joint: Joint
    label: str
    kind: str
    members: str
    checks: list[JointCheck] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    ratio_limit: float = 1.0

    @property
    def governing(self) -> JointCheck | None:
        """The strength with the largest ratio, or a limit of dimensions that is not met."""
        counted = [
            c for c in self.checks if not isinstance(c.check, Limit) or c.check.ratio > 1.0 + 1e-9
        ]
        return max(counted, key=lambda c: c.check.ratio, default=None)

    @property
    def ratio(self) -> float:
        found = self.governing
        return found.check.ratio if found is not None else 0.0

    @property
    def status(self) -> str:
        if not self.checks:
            return "Not checked"
        limits = all(c.check.ratio <= 1.0 + 1e-9 for c in self.checks if isinstance(c.check, Limit))
        return "OK" if limits and self.ratio <= self.ratio_limit else "NG"


@dataclass
class SteelJointsReport:
    """What the dialog, the report and the calculation memory show."""

    rows: list[SteelJointResult]
    method: str = "LRFD"
    notes: list[str] = field(default_factory=list)


class JointError(ValueError):
    """The model does not have what the joint needs; the text is a note for the user."""


class JointModel:
    """What the checks read of the project: members, directions, shapes and forces."""

    def __init__(self, project: Any, results: Mapping[int, Any], settings: DesignSettings) -> None:
        self.project = project
        self.settings = settings
        self.units = project.meta.units
        self.inch = length_scale(SOURCE_UNITS, self.units)
        self.ksi = stress_scale(SOURCE_UNITS, self.units)
        self.e = 29000.0 * self.ksi
        self.elements = {e.id: e for e in project.elements}
        self.sections = {s.id: s for s in project.sections}
        self.nodes = {n.id: n for n in project.nodes}
        self.coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        self.alternatives, self.skipped = design_alternatives(project, results, settings)
        self.fields = {
            cid: static_field(project, results[cid])
            for cid in {cid for _label, alt in self.alternatives for cid in alt}
        }
        self.at_node: dict[int, list[Any]] = {}
        for element in project.elements:
            nodes = getattr(element, "nodes", ())
            if len(nodes) == 2 and hasattr(element, "section_id"):
                for node in nodes:
                    self.at_node.setdefault(int(node), []).append(element)

    # ── members ──────────────────────────────────────────────────
    def element(self, element_id: int | None) -> Any:
        element = self.elements.get(element_id) if element_id is not None else None
        if element is None or len(element.nodes) != 2 or not hasattr(element, "section_id"):
            raise JointError("A member of the joint is no longer in the model.")
        return element

    def shape(self, element: Any) -> Any:
        """The member's shape, or None when the steel check has none for it."""
        section = self.sections.get(element.section_id)
        name = self.settings.member(element.id).shape or (getattr(section, "name", "") or "")
        try:
            return shape_in_units(
                name,
                self.units,
                self.settings.built_up_by_name(),
                self.settings.double_angles_by_name(),
            )
        except (KeyError, ValueError):
            return None

    def steel(self, element: Any, shape: Any) -> tuple[float, float]:
        fy, fu, _grade = member_steel(
            self.settings, shape_family(shape), self.settings.member(element.id), self.units
        )
        return fy, fu

    def i_member(self, element: Any) -> fp.SteelMember | None:
        shape = self.shape(element)
        if not isinstance(shape, IShape):
            return None
        return fp.SteelMember(shape, *self.steel(element, shape))

    # ── geometry ─────────────────────────────────────────────────
    def away(self, element: Any, node: int) -> np.ndarray:
        """Unit vector from ``node`` along the member."""
        i, j = element.nodes
        vector = self.coords[j if i == node else i] - self.coords[node]
        length = float(np.linalg.norm(vector))
        if length <= 0.0:
            raise JointError("A member of the joint has no length.")
        return np.asarray(vector / length)

    def depth_axis(self, element: Any) -> np.ndarray:
        """Global direction of the section's depth (the web of an I-shape)."""
        return web_direction(self.project, element, self.coords)

    def goes_on(self, element: Any, node: int) -> Any:
        """The member that continues ``element`` past ``node`` in a line, or None."""
        direction = self.away(element, node)
        for other in self.at_node.get(node, []):
            if other is not element and float(self.away(other, node) @ direction) < -_ALIGNED:
                return other
        return None

    # ── forces ───────────────────────────────────────────────────
    def force(self, element: Any, node: int, component: str, alternative: Alternative) -> float:
        """The member's internal force at ``node``, in the sign of the diagrams."""
        station = 0 if element.nodes[0] == node else -1
        total = 0.0
        for case, factor in alternative.items():
            values = self.fields[case].get(component, {}).get(element.id)
            if values is not None:
                total += factor * float(values[station])
        return total

    def moment_on_joint(self, element: Any, node: int, alternative: Alternative) -> np.ndarray:
        """The moment the member puts on the joint, as a global vector."""
        axes = frame_local_axes(
            self.project.ndm,
            self.coords[element.nodes[0]].tolist(),
            self.coords[element.nodes[1]].tolist(),
            float(getattr(element, "local_axis_angle", 0.0) or 0.0),
        )
        if axes is None:
            return np.zeros(3)
        moment = self.force(element, node, "M3", alternative) * axes[2]
        if self.project.ndm == 3:
            moment = moment + self.force(element, node, "M2", alternative) * axes[1]
        # The diagrams give the action on the member at its start, and minus it at its end.
        return np.asarray(-moment if element.nodes[0] == node else moment)

    # ── the envelope ─────────────────────────────────────────────
    def envelope(self, run: Callable[[Alternative], list[Check]]) -> list[JointCheck]:
        """Each limit state under the alternative with its largest ratio."""
        worst: dict[str, JointCheck] = {}
        for label, alternative in self.alternatives:
            for check in run(alternative):
                known = worst.get(check.name)
                if known is None or check.ratio > known.check.ratio:
                    worst[check.name] = JointCheck(check, label)
        return list(worst.values())

    def plate(self, grade: str) -> tuple[float, float]:
        try:
            return grade_stresses(grade, "W", self.units)
        except KeyError:
            raise JointError(f"Unknown steel grade {grade!r}.") from None

    def fnv(self, grade: str) -> float:
        return BOLT_GRADES[grade][1] * self.ksi


# ── flange plates ────────────────────────────────────────────────────
def _flange_plates(model: JointModel, joint: FlangePlateJoint, result: SteelJointResult) -> None:
    beam_element = model.element(joint.beam_element_id)
    column_element = model.element(joint.column_element_id)
    result.members = f"{element_label(beam_element)} / {element_label(column_element)}"
    shared = set(beam_element.nodes) & set(column_element.nodes)
    if len(shared) != 1:
        raise JointError("The beam and the column do not share a joint.")
    node = int(shared.pop())
    beam, column = model.i_member(beam_element), model.i_member(column_element)
    if beam is None or column is None:
        raise JointError("The beam and the column must both be I-shapes.")
    direction = model.away(beam_element, node)
    along = model.away(column_element, node)
    if abs(float(direction @ along)) > 0.1:
        raise JointError("The beam is not square to the column: flange plates are not checked.")
    if model.project.ndm == 3 and abs(float(direction @ model.depth_axis(column_element))) < 0.7:
        raise JointError(
            "The beam frames into the column web: only connections to the flange are checked."
        )
    moment = major_moment(model.project, beam_element)
    shear = "V2" if moment == "M3" else "V3"
    opposite = model.goes_on(beam_element, node)
    if opposite is not None and end_released(
        model.project, opposite, "i" if opposite.nodes[0] == node else "j"
    ):
        opposite = None
    normal = np.cross(direction, along)
    normal = normal / float(np.linalg.norm(normal))
    column_ends = model.goes_on(column_element, node) is None
    site = fp.ColumnSite(
        end_distance=0.0 if column_ends else 1.0e3 * column.shape.d, opposite=opposite is not None
    )
    if column_ends:
        result.notes.append(
            "The column ends at the joint: its flange and web are checked at the end of a member."
        )
    plate_steel, fnv = model.plate(joint.plate_grade), model.fnv(joint.bolt_grade)
    beams = [beam_element] + ([opposite] if opposite is not None else [])

    def run(alternative: Alternative) -> list[Check]:
        both = sum(model.moment_on_joint(e, node, alternative) for e in beams)
        forces = fp.FlangePlateForces(
            m=model.force(beam_element, node, moment, alternative),
            v=model.force(beam_element, node, shear, alternative),
            n=model.force(beam_element, node, "N", alternative),
            m_joint=float(np.asarray(both) @ normal),
            n_column=model.force(column_element, node, "N", alternative),
        )
        return fp.flange_plate_checks(
            joint,
            beam,
            column,
            forces,
            site,
            plate_steel=plate_steel,
            fnv=fnv,
            e=model.e,
            inch=model.inch,
            method=model.settings.method,
        )

    result.checks = model.envelope(run)
    if joint.continuity_thickness <= 0.0 and fp.continuity_plates_needed(
        [c.check for c in result.checks]
    ):
        result.notes.append("The column needs continuity plates at the flange plates (J10.8).")


# ── gussets ──────────────────────────────────────────────────────────
def _depth(shape: Any) -> float:
    for name in ("d", "H", "D", "web"):
        value = getattr(shape, name, None)
        if value:
            return float(value)
    return 0.0


def _brace_runner(
    model: JointModel, joint: GussetJoint, element: Any, node: int
) -> Callable[[Alternative], tuple[float, list[Check]]]:
    shape = model.shape(element)
    if shape is None:
        raise JointError("The brace has no AISC shape.")
    brace = gp.brace_end(shape, joint.thickness)
    if brace is None:
        raise JointError("The brace must be a HSS, an angle, a double angle, a tee or a channel.")
    if brace.hollow and joint.attachment == "bolted":
        raise JointError("A HSS brace is slotted and welded to the gusset, not bolted.")
    steel, plate = model.steel(element, shape), model.plate(joint.plate_grade)
    fnv, label = model.fnv(joint.bolt_grade), element_label(element)

    def run(alternative: Alternative) -> tuple[float, list[Check]]:
        p = model.force(element, node, "N", alternative)
        return p, gp.brace_checks(
            joint,
            brace,
            p,
            label=label,
            brace_steel=steel,
            plate_steel=plate,
            fnv=fnv,
            e=model.e,
            inch=model.inch,
            method=model.settings.method,
        )

    return run


def _support(
    model: JointModel, element: Any, result: SteelJointResult
) -> tuple[fp.SteelMember | None, float]:
    """The I-shape behind the gusset (None: its web is not checked) and half its depth."""
    member = model.i_member(element)
    if member is not None:
        return member, member.shape.d / 2.0
    shape = model.shape(element)
    if shape is None:
        raise JointError("A support of the gusset has no AISC shape.")
    result.notes.append("A support that is not an I-shape is not checked under the gusset.")
    return None, _depth(shape) / 2.0


def _gusset(model: JointModel, joint: GussetJoint, result: SteelJointResult) -> None:
    brace = model.element(joint.brace_element_id)
    beam = model.element(joint.beam_element_id)
    node = int(brace.nodes[0] if joint.end == "i" else brace.nodes[1])
    names = [element_label(brace)]
    if joint.support == "corner":
        column = model.element(joint.column_element_id)
        names += [element_label(beam), element_label(column)]
        result.members = " / ".join(names)
        for element in (beam, column):
            if node not in element.nodes:
                raise JointError("The members of the gusset do not meet at the brace's joint.")
        _corner_gusset(model, joint, result, brace, beam, column, node)
    else:
        braces = [brace]
        if joint.second_brace_element_id is not None:
            braces.append(model.element(joint.second_brace_element_id))
            names.append(element_label(braces[1]))
        result.members = " / ".join([*names, element_label(beam)])
        if any(node not in element.nodes for element in (beam, *braces)):
            raise JointError("The members of the gusset do not meet at the brace's joint.")
        _single_gusset(model, joint, result, braces, beam, node)
    if model.settings.seismic_system == "SCBF":
        result.notes.append(
            "Special concentrically braced frame: use Design → Steel Connections → Gussets for "
            "SCBF for the capacity design of AISC 341."
        )


def _corner_gusset(
    model: JointModel,
    joint: GussetJoint,
    result: SteelJointResult,
    brace: Any,
    beam: Any,
    column: Any,
    node: int,
) -> None:
    to_brace, to_beam = model.away(brace, node), model.away(beam, node)
    up = model.away(column, node)
    if abs(float(to_beam @ up)) > 0.1:
        raise JointError("The beam and the column are not square: the gusset is not checked.")
    across, along = abs(float(to_brace @ to_beam)), abs(float(to_brace @ up))
    if math.hypot(across, along) < _ALIGNED:
        raise JointError("The brace is not in the plane of the beam and the column.")
    if min(across, along) < 0.05:
        raise JointError("The brace is in line with the beam or the column.")
    theta = math.atan2(across, along)
    beam_member, eb = _support(model, beam, result)
    column_member, ec = _support(model, column, result)
    if (
        column_member is not None
        and model.project.ndm == 3
        and abs(float(to_beam @ model.depth_axis(column))) < 0.7
    ):
        ec, column_member = 0.0, None
        result.notes.append(
            "The gusset is welded to the column web (ec = 0): the bending of the web is not checked."
        )
    alpha_bar = joint.clip + joint.beam_length / 2.0
    beta = joint.clip + joint.column_length / 2.0
    # The column's end counts when the brace runs back along the column from it.
    ends = [c for c in (column, model.goes_on(column, node)) if c is not None]
    same_side = any(float(model.away(c, node) @ to_brace) > 0.0 for c in ends)
    column_end = eb + beta if len(ends) == 1 and same_side else 1.0e3 * max(eb, ec, beta)
    if not same_side:
        raise JointError("The brace leaves the joint where the column has no length.")
    run_brace = _brace_runner(model, joint, brace, node)
    common: dict[str, Any] = {
        "plate_steel": model.plate(joint.plate_grade),
        "e": model.e,
        "inch": model.inch,
        "method": model.settings.method,
    }

    def run(alternative: Alternative) -> list[Check]:
        p, checks = run_brace(alternative)
        f = gp.uniform_force(p, theta, eb=eb, ec=ec, alpha_bar=alpha_bar, beta=beta)
        checks += gp.interface_checks(
            joint,
            label="Beam",
            shear=f.hb,
            normal=f.vb,
            moment=f.mb,
            length=joint.beam_length,
            leg=joint.beam_weld_leg,
            support=beam_member,
            end_distance=alpha_bar,
            **common,
        )
        return checks + gp.interface_checks(
            joint,
            label="Column",
            shear=f.vc,
            normal=f.hc,
            moment=0.0,
            length=joint.column_length,
            leg=joint.column_weld_leg,
            support=column_member,
            end_distance=column_end,
            **common,
        )

    result.checks = model.envelope(run)
    result.notes.append(
        "The beam to column connection must also carry the beam's shear with the gusset forces "
        "Hc and Vb (uniform force method)."
    )


def _single_gusset(
    model: JointModel,
    joint: GussetJoint,
    result: SteelJointResult,
    braces: list[Any],
    support: Any,
    node: int,
) -> None:
    along = model.away(support, node)
    directions = [model.away(b, node) for b in braces]
    normal = directions[0] - float(directions[0] @ along) * along
    size = float(np.linalg.norm(normal))
    if size < 0.05:
        raise JointError("The brace is in line with its support.")
    normal = normal / size
    for direction in directions:
        in_plane = math.hypot(float(direction @ along), float(direction @ normal))
        if in_plane < _ALIGNED or float(direction @ normal) <= 0.05:
            raise JointError("The two braces are not on the same side and plane of the support.")
    member, half = _support(model, support, result)
    runners = [_brace_runner(model, joint, b, node) for b in braces]
    through = model.goes_on(support, node) is not None
    end_distance = 1.0e3 * half if through else joint.beam_length / 2.0

    def run(alternative: Alternative) -> list[Check]:
        checks: list[Check] = []
        shear = pull = 0.0
        for direction, runner in zip(directions, runners, strict=True):
            p, found = runner(alternative)
            checks += found
            shear += p * float(direction @ along)
            pull += p * float(direction @ normal)
        return checks + gp.interface_checks(
            joint,
            label="Support",
            shear=shear,
            normal=pull,
            moment=shear * half,
            length=joint.beam_length,
            leg=joint.beam_weld_leg,
            support=member,
            end_distance=end_distance,
            plate_steel=model.plate(joint.plate_grade),
            e=model.e,
            inch=model.inch,
            method=model.settings.method,
        )

    result.checks = model.envelope(run)


# ── HSS joints ───────────────────────────────────────────────────────
def _tube(model: JointModel, element: Any, normal: np.ndarray) -> hj.Tube | None:
    """The HSS seen from the joint's plane, of unit ``normal``; None for another shape."""
    shape = model.shape(element)
    if isinstance(shape, RoundHSS):
        fy, fu = model.steel(element, shape)
        return hj.Tube(True, shape.D, shape.D, shape.t, shape.A, shape.S, fy, fu)
    if isinstance(shape, RectHSS):
        fy, fu = model.steel(element, shape)
        flat = model.project.ndm == 3 and abs(float(model.depth_axis(element) @ normal)) > 0.7
        h, b, s = (shape.B, shape.H, shape.Sy) if flat else (shape.H, shape.B, shape.Sx)
        return hj.Tube(False, h, b, shape.t, shape.A, s, fy, fu)
    return None


def _hss(model: JointModel, joint: HssJoint, result: SteelJointResult) -> None:
    chord = model.element(joint.chord_element_id)
    node = joint.node_id
    result.members = element_label(chord)
    if node not in chord.nodes:
        raise JointError("The chord does not reach the joint.")
    result.members = f"{node_label(model.nodes[node])}: {element_label(chord)}"
    along = model.away(chord, node)
    second = model.goes_on(chord, node)
    others = [e for e in model.at_node.get(node, []) if e is not chord and e is not second]
    normal, across = _joint_plane(model, others, along, node)
    tube = _tube(model, chord, normal)
    if tube is None:
        raise JointError("The chord must be a round, square or rectangular HSS.")
    found: list[tuple[Any, hj.Branch]] = []
    left_out: list[str] = []
    for element in others:
        direction = model.away(element, node)
        branch = _tube(model, element, normal)
        in_line = float(direction @ along)
        if branch is None or branch.round != tube.round or abs(float(direction @ normal)) > 0.09:
            left_out.append(element_label(element))
            continue
        found.append(
            (
                element,
                hj.Branch(
                    label=element_label(element),
                    tube=branch,
                    theta=math.degrees(math.acos(min(abs(in_line), 1.0))),
                    side=1 if float(direction @ across) > 0.0 else -1,
                    lean=1 if in_line >= 0.0 else -1,
                    p=0.0,
                ),
            )
        )
    if not found:
        raise JointError("No HSS branch of the chord's kind (round or rectangular) at the joint.")
    result.members += " / " + ", ".join(b.label for _e, b in found)
    if left_out:
        result.notes.append(
            f"Left out (not a HSS as the chord, or out of its plane): {', '.join(left_out)}."
        )
    sides = [chord] + ([second] if second is not None else [])
    if second is None:
        end = max(b.footprint for _e, b in found) / 2.0
        if not joint.capped:
            result.notes.append(
                "The chord ends at the joint without a cap plate: K1.4 halves its strength."
            )
    else:
        end = math.inf

    def run(alternative: Alternative) -> list[Check]:
        state = hj.ChordState(
            sides=tuple(
                (
                    model.force(e, node, "N", alternative),
                    float(model.moment_on_joint(e, node, alternative) @ normal),
                )
                for e in sides
            ),
            end_distance=end,
            capped=joint.capped,
        )
        branches = [replace(b, p=model.force(e, node, "N", alternative)) for e, b in found]
        return hj.hss_joint_checks(
            tube,
            branches,
            state,
            eccentricity=joint.eccentricity,
            weld_leg=joint.weld_leg,
            fexx=joint.fexx,
            e=model.e,
            inch=model.inch,
            ksi=model.ksi,
            method=model.settings.method,
        )

    result.checks = model.envelope(run)
    if joint.weld_leg <= 0.0:
        result.notes.append("Welds: taken as able to develop the walls of the branches (K5).")


def _joint_plane(
    model: JointModel, others: list[Any], along: np.ndarray, node: int
) -> tuple[np.ndarray, np.ndarray]:
    """``(normal of the joint's plane, direction across the chord in it)``.

    The plane of the chord and of the first member that is not in line with it.
    """
    for element in others:
        direction = model.away(element, node)
        across = direction - float(direction @ along) * along
        size = float(np.linalg.norm(across))
        if size > 0.09:
            across = across / size
            return np.cross(along, across), across
    raise JointError("No branch reaches the chord at the joint.")


# ── the report ───────────────────────────────────────────────────────
def steel_joints_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> SteelJointsReport:
    """Every flange plate, gusset and HSS joint of the project, checked."""
    settings = settings or project.design or DesignSettings()
    report = SteelJointsReport(rows=[], method=settings.method)
    if not settings.steel_joints:
        return report
    model = JointModel(project, results, settings)
    if not model.alternatives:
        report.notes.append("No load set with static results: run the cases first.")
    elif model.skipped:
        report.notes.append(
            "Not in the envelope (no static results or signed demands): "
            f"{', '.join(model.skipped)}."
        )
    for joint in settings.steel_joints:
        result = SteelJointResult(
            joint, joint_label(joint), KINDS[joint.type], "", ratio_limit=settings.ratio_limit
        )
        report.rows.append(result)
        try:
            if isinstance(joint, FlangePlateJoint):
                _flange_plates(model, joint, result)
            elif isinstance(joint, GussetJoint):
                _gusset(model, joint, result)
            else:
                _hss(model, joint, result)
        except JointError as exc:
            result.checks = []
            result.notes.append(str(exc))
        result.notes = list(dict.fromkeys(result.notes))
    return report


__all__ = [
    "KINDS",
    "JointCheck",
    "JointError",
    "JointModel",
    "SteelJointResult",
    "SteelJointsReport",
    "steel_joints_check",
]
