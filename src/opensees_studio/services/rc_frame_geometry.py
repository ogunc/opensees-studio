"""How the RC members of a frame meet: joints, clear spans, and which way a column bends.

Chapter 18 of ACI 318-19 looks at a member with its neighbours: the clear span
of a beam between the column faces, the clear height of a column below the
beams, the beams and columns at each joint for the strong-column rule and the
joint shear. This module finds them from the model: a horizontal RC member is a
beam (along X or Y, by its larger plan component), a vertical one a column.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design.aci318 import RcSection
from opensees_studio.core.design.rc_shapes import RcGeometry
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.services.concrete_design import design_fibre_section, rc_section
from opensees_studio.services.rc_detail_sections import section_geometry

#: Within this many degrees of the vertical a member is a column, of the horizontal a beam.
TOLERANCE_DEG = 10.0


@dataclass
class RcMember:
    element: Any
    kind: str
    """``beam`` or ``column``."""
    length: float
    axis: np.ndarray
    """Unit vector from node i to node j."""
    local_y: np.ndarray
    local_z: np.ndarray
    geometry: RcGeometry
    rc: RcSection
    name: str
    direction: str = ""
    """A beam's plan direction, ``X`` or ``Y``."""

    def depth_along(self, direction: np.ndarray) -> float:
        """The column's dimension along the horizontal ``direction`` (its h or its b)."""
        along_y = abs(float(self.local_y @ direction))
        along_z = abs(float(self.local_z @ direction))
        return self.geometry.h if along_y >= along_z else self.geometry.b

    def curve_for(self, direction: np.ndarray) -> str:
        """The interaction curve of a column bent by beams along ``direction``.

        Curve ``y`` has its lever arm along local y (moment M3), curve ``z`` along z.
        """
        along_y = abs(float(self.local_y @ direction))
        along_z = abs(float(self.local_z @ direction))
        return "y" if along_y >= along_z else "z"


@dataclass
class Joint:
    node_id: int
    below: list[int] = field(default_factory=list)
    above: list[int] = field(default_factory=list)
    beams: dict[str, list[int]] = field(default_factory=lambda: {"X": [], "Y": []})


@dataclass
class RcFrame:
    members: dict[int, RcMember]
    joints: dict[int, Joint]

    def beam_clear_span(self, element_id: int) -> float:
        """L less half the depth along the beam of the column at each end."""
        beam = self.members[element_id]
        out = beam.length
        for node in beam.element.nodes[:2]:
            joint = self.joints.get(node)
            if joint is None:
                continue
            depths = [self.members[c].depth_along(beam.axis) for c in joint.below + joint.above]
            out -= max(depths, default=0.0) / 2.0
        return max(out, 1e-9)

    def column_clear_height(self, element_id: int) -> float:
        """L less the deepest beam at the top joint (the bottom is a footing or a slab)."""
        column = self.members[element_id]
        top = column.element.nodes[1] if column.axis[2] > 0 else column.element.nodes[0]
        joint = self.joints.get(top)
        beams = [b for ids in joint.beams.values() for b in ids] if joint else []
        deepest = max((self.members[b].geometry.h for b in beams), default=0.0)
        return max(column.length - deepest, 1e-9)

    def column_ends(self, element_id: int) -> tuple[int, int]:
        """``(bottom node, top node)`` of a column."""
        column = self.members[element_id]
        i, j = column.element.nodes[:2]
        return (i, j) if column.axis[2] > 0 else (j, i)


def _kind(axis: np.ndarray) -> str | None:
    vertical = float(np.degrees(np.arcsin(min(1.0, abs(float(axis[2]))))))
    if vertical >= 90.0 - TOLERANCE_DEG:
        return "column"
    if vertical <= TOLERANCE_DEG:
        return "beam"
    return None


def rc_frame(project: Any, concrete: ConcreteDesign) -> RcFrame:
    """The RC frame members (rectangle, T, L or circle) of ``project`` and the joints between them."""
    sections = {s.id: s for s in project.sections}
    members: dict[int, RcMember] = {}
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        fibre = design_fibre_section(project, sections.get(getattr(element, "section_id", -1)))
        if fibre is None:
            continue
        geometry = section_geometry(fibre)
        rc = rc_section(project, fibre, concrete) if geometry is not None else None
        if geometry is None or rc is None:
            continue
        i, j = (np.asarray(project.node(n).coords, dtype=float) for n in element.nodes[:2])
        axes = frame_local_axes(
            project.ndm, i.tolist(), j.tolist(), float(getattr(element, "local_axis_angle", 0.0))
        )
        if axes is None:
            continue
        x, y, z = axes
        kind = _kind(x)
        if kind is None:
            continue
        member = RcMember(
            element,
            kind,
            float(np.linalg.norm(j - i)),
            np.asarray(x),
            np.asarray(y),
            np.asarray(z),
            geometry,
            rc,
            fibre.name or f"#{fibre.id}",
        )
        if kind == "beam":
            member.direction = "X" if abs(float(x[0])) >= abs(float(x[1])) else "Y"
        members[element.id] = member
    joints: dict[int, Joint] = {}
    for member in members.values():
        i, j = member.element.nodes[:2]
        if member.kind == "beam":
            for node in (i, j):
                joints.setdefault(node, Joint(node)).beams[member.direction].append(
                    member.element.id
                )
            continue
        bottom, top = (i, j) if member.axis[2] > 0 else (j, i)
        joints.setdefault(top, Joint(top)).below.append(member.element.id)
        joints.setdefault(bottom, Joint(bottom)).above.append(member.element.id)
    return RcFrame(members, joints)


#: A unit vector per plan direction.
DIRECTIONS = {"X": np.array([1.0, 0.0, 0.0]), "Y": np.array([0.0, 1.0, 0.0])}
