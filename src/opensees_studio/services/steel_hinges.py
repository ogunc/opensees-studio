"""ASCE 41-23 / AISC 342-22 acceptance of the hinges of steel beams and columns on a pushover.

For each frame element whose section is an AISC I-shape (W, M, S, HP or a
built-up I) and whose role is beam or column, :func:`hinge_states` takes the
pushover step at the target displacement and, at each end:

- the end rotation about the strong axis (local z) relative to the chord,
  from the node displacements of that step;
- less the elastic part ``θy |M| / MCE`` (:func:`core.design.aisc342.plastic_rotation`);
- against the IO, LS and CP rotations of AISC 342-22 Table C2.2 (beams) or
  C3.6 (columns), with ``PG`` the axial force of the first step (the gravity
  load the push starts from) and ``Fye = Ry Fy``.

Braces, HSS, channels and every other shape are left out. No Qt.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.design import aisc342
from opensees_studio.core.design.aisc360 import IShape
from opensees_studio.core.design.members import direction_role
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import element_label
from opensees_studio.core.load_axes import element_axes
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import stress_scale
from opensees_studio.services.member_steel import member_ry, member_steel
from opensees_studio.services.results import PushoverResults
from opensees_studio.services.steel_design import shape_in_units


@dataclass(frozen=True)
class HingeState:
    """One end of one member at the target displacement."""

    element_id: int
    label: str
    end: str
    role: str
    shape: str
    pg_ratio: float
    moment: float
    plastic_rotation: float
    limits: aisc342.HingeLimits

    @property
    def state(self) -> str:
        return self.limits.state(self.plastic_rotation)


def target_step(results: PushoverResults, delta_t: float) -> int:
    """The first step whose control displacement reaches ``|δt|``, else the last."""
    reached = np.nonzero(np.abs(results.control_disp) >= abs(delta_t) - 1e-12)[0]
    return int(reached[0]) if len(reached) else len(results.control_disp) - 1


def global_motion(ndm: int, values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Translation and rotation vectors of a node in global X, Y, Z."""
    if ndm == 2:
        return np.array([values[0], 0.0, values[1]]), np.array([0.0, values[2], 0.0])
    return np.asarray(values[:3], dtype=float), np.asarray(values[3:6], dtype=float)


def _moment_slots(width: int) -> tuple[int, int] | None:
    """Columns of the strong-axis end moments in an element's local forces."""
    if width == 6:
        return 2, 5
    if width == 12:
        return 5, 11
    return None


def hinge_states(
    project: Any, results: PushoverResults, settings: DesignSettings, step: int
) -> list[HingeState]:
    """Every end of every I-shaped beam and column at pushover ``step``."""
    units = project.meta.units
    sections = {s.id: s for s in project.sections}
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    e = 29000.0 * stress_scale(SOURCE_UNITS, units)  # AISC 342-22 uses the steel's E
    out: list[HingeState] = []
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES) or len(element.nodes) != 2:
            continue
        forces = results.element_forces.get(element.id)
        node_i, node_j = (int(n) for n in element.nodes)
        if forces is None or node_i not in results.node_disp or node_j not in results.node_disp:
            continue
        slots = _moment_slots(forces.shape[1])
        if slots is None or step >= len(forces):
            continue
        member = settings.member(element.id)
        role = member.role or direction_role(project, coords[node_i], coords[node_j])
        if role not in ("beam", "column"):
            continue
        section = sections.get(getattr(element, "section_id", -1))
        name = member.shape or (getattr(section, "name", "") or "")
        try:
            shape = shape_in_units(name, units, settings.built_up_by_name())
        except (KeyError, ValueError):
            continue
        if not isinstance(shape, IShape):
            continue
        axes = element_axes(project, element.id)
        if axes is None:
            continue
        _, y_axis, z_axis = axes
        length = float(np.linalg.norm(coords[node_j] - coords[node_i]))
        fy, _, _ = member_steel(settings, "W", member, units)
        fye = member_ry(settings, "W", member) * fy
        pye = fye * shape.A
        pg_ratio = float(forces[0, 0]) / pye  # local N at end i: compression positive
        mpe = fye * shape.Zx
        if role == "beam":
            mce = mpe
            theta_y = aisc342.beam_theta_y(mce, length, e, shape.Ix)
        else:
            mce = aisc342.expected_column_moment(mpe, pg_ratio)
            theta_y = aisc342.column_theta_y(mce, length, e, shape.Ix)
        elements = aisc342.section_elements(shape, role=role, e=e, fye=fye, pg_ratio=pg_ratio)
        if role == "beam":
            limits = aisc342.beam_limits(theta_y, elements)
        else:
            limits = aisc342.column_limits(
                theta_y=theta_y,
                h_tw=shape.web_ratio,
                bf_2tf=shape.flange_ratio,
                l_ry=length / shape.ry,
                pg_ratio=pg_ratio,
                elements=elements,
            )
        u_i, r_i = global_motion(project.ndm, results.node_disp[node_i][step])
        u_j, r_j = global_motion(project.ndm, results.node_disp[node_j][step])
        chord = float(np.dot(u_j - u_i, y_axis)) / length if length > 0.0 else 0.0
        for end, rotation, slot in (("i", r_i, slots[0]), ("j", r_j, slots[1])):
            relative = float(np.dot(rotation, z_axis)) - chord
            moment = float(forces[step, slot])
            out.append(
                HingeState(
                    element_id=element.id,
                    label=element_label(element),
                    end=end,
                    role=role,
                    shape=shape.name,
                    pg_ratio=pg_ratio,
                    moment=moment,
                    plastic_rotation=aisc342.plastic_rotation(relative, moment, mce, theta_y),
                    limits=limits,
                )
            )
    return out


HINGE_HEADERS = [
    "Member",
    "End",
    "Role",
    "Shape",
    "PG/Pye",
    "θy [rad]",
    "θp [rad]",
    "IO [rad]",
    "LS [rad]",
    "CP [rad]",
    "AISC 342-22",
    "Level met",
]


def hinge_rows(states: list[HingeState]) -> list[list[str]]:
    """One table row per hinge, the most rotated first."""
    ordered = sorted(states, key=lambda s: -s.plastic_rotation)
    return [
        [
            s.label,
            s.end,
            s.role.capitalize(),
            s.shape,
            format_number(s.pg_ratio),
            format_number(s.limits.theta_y),
            format_number(s.plastic_rotation),
            format_number(s.limits.io),
            format_number(s.limits.ls),
            format_number(s.limits.cp),
            s.limits.table,
            s.state,
        ]
        for s in ordered
    ]


def summary(states: Iterable[Any]) -> dict[str, int]:
    """How many hinges meet each level (``IO``, ``LS``, ``CP``, ``>CP``)."""
    counts = {"IO": 0, "LS": 0, "CP": 0, ">CP": 0}
    for s in states:
        counts[s.state] += 1
    return counts


def at_target(
    project: Any, results: Mapping[int, Any], case_id: int | None, delta_t: float
) -> list[HingeState]:
    """The hinges of the pushover ``case_id`` at the step that reaches ``δt``."""
    curve = results.get(case_id or -1)
    if not isinstance(curve, PushoverResults) or not len(curve.control_disp):
        return []
    settings = project.design if project.design is not None else DesignSettings()
    return hinge_states(project, curve, settings, target_step(curve, delta_t))


#: The report's Spanish (``report_i18n`` reads this table too).
SPANISH_HINGES: dict[str, str] = {
    "Hinges of steel beams and columns at δt — AISC 342-22": (
        "Rótulas de vigas y columnas de acero en δt — AISC 342-22"
    ),
    "Member": "Barra",
    "End": "Extremo",
    "Role": "Función",
    "Shape": "Perfil",
    "Level met": "Nivel alcanzado",
    "Beam": "Viga",
    "Column": "Columna",
    "C2.2 line 1": "C2.2 línea 1",
    "C2.2 line 2": "C2.2 línea 2",
    "C2.2 line 3 (interpolated)": "C2.2 línea 3 (interpolada)",
    "C3.6 line 1": "C3.6 línea 1",
    "C3.6 line 2": "C3.6 línea 2",
    "C3.6 line 3 (interpolated)": "C3.6 línea 3 (interpolada)",
    "C3.6 tension line 1": "C3.6 tracción línea 1",
    "C3.6 tension line 2": "C3.6 tracción línea 2",
    "C3.6 (PG/Pye > 0.6)": "C3.6 (PG/Pye > 0,6: elástica)",
}
