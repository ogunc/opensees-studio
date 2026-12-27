"""First sizes for a flange-plated connection, a gusset or a HSS joint.

The dialog fills its form with them; they are common details that fit the members (bolts at
3 in, 7/8 in A325-N, plates as thick as the flange they replace), not a design: the check
says what they can carry. Lengths come in the project's units. No Qt.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from opensees_studio.core.design.aisc360 import IShape
from opensees_studio.core.design.aisc360_shapes import RectHSS, RoundHSS
from opensees_studio.core.design.gusset_plate import brace_end
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.steel_joint_model import (
    FlangePlateJoint,
    GussetJoint,
    HssJoint,
)
from opensees_studio.services.steel_joints_check import JointError, JointModel


def _up(value: float, step: float) -> float:
    return math.ceil(value / step - 1e-6) * step


def _down(value: float, step: float) -> float:
    return math.floor(value / step + 1e-6) * step


def propose_flange_plates(
    project: Any, beam_element_id: int, column_element_id: int, joint_id: int = 1
) -> FlangePlateJoint:
    """Bolted flange plates for a beam of the project.

    Raises:
        JointError: the beam is not an I-shape.
    """
    model = JointModel(project, {}, project.design or DesignSettings())
    beam = model.i_member(model.element(beam_element_id))
    if beam is None:
        raise JointError("The beam and the column must both be I-shapes.")
    return _flange_plate_sizes(beam.shape, model, beam_element_id, column_element_id, joint_id)


def _flange_plate_sizes(
    beam: IShape, model: JointModel, beam_id: int, column_id: int, joint_id: int
) -> FlangePlateJoint:
    inch = model.inch
    bf = beam.bf / inch
    gage = 5.5 if bf >= 10.0 else 4.0 if bf >= 7.0 else 3.5 if bf >= 5.9 else 2.75
    diameter = 0.875 if bf >= 5.9 else 0.75
    width = max(_down(bf, 0.5), gage + 3.0)
    # As much area as the flange, past the two holes.
    net = bf * beam.tf / inch / (width - 2.0 * (diameter + 0.125))
    thickness = max(_up(net, 0.125), 0.375)
    bolts = int(max(2, min(12, (beam.d / inch - 2.0 * beam.tf / inch - 5.0) // 3.0 + 1)))
    return FlangePlateJoint(
        id=joint_id,
        beam_element_id=beam_id,
        column_element_id=column_id,
        top_width=width * inch,
        top_thickness=thickness * inch,
        bottom_width=width * inch,
        bottom_thickness=thickness * inch,
        setback=0.5 * inch,
        bolt_diameter=diameter * inch,
        bolt_rows=4,
        bolt_spacing=3.0 * inch,
        gage=gage * inch,
        edge=1.5 * inch,
        first_bolt=2.0 * inch,
        web_thickness=0.375 * inch,
        web_bolts=bolts,
        web_spacing=3.0 * inch,
        web_edge_vertical=1.5 * inch,
        web_edge_horizontal=2.0 * inch,
        web_weld_leg=0.25 * inch,
        fexx=70.0 * model.ksi,
    )


def propose_gusset(project: Any, brace_element_id: int, end: str, joint_id: int = 1) -> GussetJoint:
    """A 1/2 in gusset for one end of a brace, on the beam and the column (or the one member)
    the brace meets there.

    Raises:
        JointError: the brace's shape is not covered, or nothing holds the gusset.
    """
    model = JointModel(project, {}, project.design or DesignSettings())
    inch = model.inch
    element = model.element(brace_element_id)
    shape = model.shape(element)
    brace = brace_end(shape, 0.5 * inch) if shape is not None else None
    if brace is None:
        raise JointError("The brace must be a HSS, an angle, a double angle, a tee or a channel.")
    node = int(element.nodes[0] if end == "i" else element.nodes[1])
    beam, column, other = _supports(model, element, node)
    width = brace.width / inch
    lines = 2 if width >= 6.0 and not brace.hollow else 1
    side = 1.5
    gage = max(3.0, _down((width - 2.0 * side) / max(lines - 1, 1), 0.5)) if lines > 1 else 3.0
    if brace.kind == "leg" and lines > 1:
        gage = 3.0 if width >= 7.0 else 2.5
        side = width - gage - (3.0 if width >= 7.0 else 2.25)
    elif brace.kind == "leg":
        side = max(width / 2.0, 1.0)
    weld_length = max(6.0, _up(1.25 * width, 0.5))
    connection = weld_length if brace.hollow else 9.0
    edge_length = _up(connection + width + 4.0, 1.0)
    corner = beam is not None and column is not None
    support = beam if beam is not None else column
    assert support is not None  # _supports raises when nothing holds the gusset
    return GussetJoint(
        id=joint_id,
        brace_element_id=brace_element_id,
        end="i" if end == "i" else "j",
        second_brace_element_id=other if not corner else None,
        support="corner" if corner else "single",
        beam_element_id=support,
        column_element_id=column if corner else None,
        thickness=0.5 * inch,
        attachment="welded" if brace.hollow else "bolted",
        bolt_diameter=0.875 * inch,
        bolt_lines=lines,
        bolt_rows=4,
        bolt_spacing=3.0 * inch,
        gage=gage * inch,
        edge=1.5 * inch,
        side_edge=side * inch,
        brace_weld_leg=0.25 * inch,
        brace_weld_length=weld_length * inch,
        buckling_length=8.0 * inch,
        beam_length=(edge_length if corner else 2.0 * edge_length) * inch,
        beam_weld_leg=0.25 * inch,
        column_length=edge_length * inch,
        column_weld_leg=0.25 * inch,
        clip=0.75 * inch,
        fexx=70.0 * model.ksi,
    )


def _supports(
    model: JointModel, brace: Any, node: int
) -> tuple[int | None, int | None, int | None]:
    """``(beam, column, another brace)`` that meet the brace at ``node``."""
    direction = model.away(brace, node)
    beam: int | None = None
    column: int | None = None
    other: int | None = None
    best = 0.0
    for element in model.at_node.get(node, []):
        if element is brace:
            continue
        along = model.away(element, node)
        if abs(along[2]) > 0.95:
            # The column on the brace's side of the joint.
            if column is None or along[2] * direction[2] > 0.0:
                column = element.id
        elif abs(along[2]) < 0.2:
            # The beam nearest to the brace's plane, on its side.
            flat = float(along @ direction)
            if beam is None or flat > best:
                beam, best = element.id, flat
        elif other is None:
            other = element.id
    if beam is not None and column is not None:
        if best <= 0.05:  # no beam on the brace's side
            beam = None
        else:
            return beam, column, None
    if beam is None and column is None:
        raise JointError("No beam or column meets the brace at this end.")
    if other is not None and not _same_side(model, brace, other, beam or column, node):
        other = None
    return beam, column if beam is None else None, other


def _same_side(model: JointModel, brace: Any, other: int, support: Any, node: int) -> bool:
    along = model.away(model.element(support), node)
    first, second = model.away(brace, node), model.away(model.element(other), node)
    normal = first - float(first @ along) * along
    size = float(np.linalg.norm(normal))
    if size < 0.05:
        return False
    normal = normal / size
    out = np.linalg.norm(second - float(second @ along) * along - float(second @ normal) * normal)
    return float(second @ normal) > 0.05 and float(out) < 0.09


def propose_hss(project: Any, node_id: int, joint_id: int = 1) -> HssJoint:
    """The joint of a HSS truss at a node: the chord is the widest HSS that goes through it.

    Raises:
        JointError: fewer than two HSS members meet there.
    """
    model = JointModel(project, {}, project.design or DesignSettings())
    found = []
    for element in model.at_node.get(node_id, []):
        shape = model.shape(element)
        if isinstance(shape, (RectHSS, RoundHSS)):
            width = shape.D if isinstance(shape, RoundHSS) else shape.B
            through = model.goes_on(element, node_id) is not None
            found.append((through, width, -element.id, element.id))
    if len(found) < 2:
        raise JointError("Fewer than two HSS members meet at the joint.")
    return HssJoint(
        id=joint_id, node_id=node_id, chord_element_id=max(found)[3], fexx=70.0 * model.ksi
    )


__all__ = ["propose_flange_plates", "propose_gusset", "propose_hss"]
